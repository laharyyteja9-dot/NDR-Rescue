"""Background loop: reminders, escalation, unconfirmed writes, NDR polling and outreach. All state is in the database."""
import asyncio, logging
from sqlalchemy import and_, exists, select
from . import brands, engine as E, voice, writes as W
from .clock import ts
from .config import settings
from .db import add_event, conversations as C, rows, run, shipments as S, tenants
from .templates import t
from .tms import Rejected, Unavailable, pool

log = logging.getLogger("worker")
LIVE = ["open", "confirming"]


async def reminders():
    for c in await rows(C.select().where(C.c.reminder_due <= ts(), C.c.reminder_sent.is_(None)).limit(50)):
        async with E._locks[c["id"]]:
            # Claim first, send second: a crash can lose the reminder, but can never send two.
            won = await run(C.update().where(C.c.id == c["id"], C.c.reminder_sent.is_(None), C.c.reminder_due <= ts(), C.c.takeover.is_(False),
                                             C.c.status.in_(LIVE)).values(reminder_sent=ts(), reminder_due=None, escalate_due=ts() + settings.escalate_delay))
            if won:
                await E.say(c, t("reminder", c["lang"], brand=c["brand"]), customer_words=[c["brand"]])
                await add_event(c["tenant_id"], c["awb"], "reminder_sent", "bot", c["id"])
            else:
                await run(C.update().where(C.c.id == c["id"]).values(reminder_due=None))


async def escalations():
    for c in await rows(C.select().where(C.c.escalate_due <= ts(), C.c.status.in_(LIVE), C.c.takeover.is_(False)).limit(50)):
        if not c["customer_replied"] and (await brands.get(c["brand"]))["voice_calls"]:
            result = await voice.place_call(c)
            if result == "called":
                await E.patch(c["id"], escalate_due=ts() + 900)
                continue
            if result == "wait":                  # outside 9 am to 9 pm IST
                await E.patch(c["id"], escalate_due=ts() + 1800)
                continue
        await E.patch(c["id"], escalate_due=None, **({} if c["customer_replied"] else {"status": "no_reply"}))
        await E.flag_ops(c, "customer went quiet" if c["customer_replied"] else "no reply after one reminder")


async def retry_writes():
    for w in await W.due():
        async with E._locks[w["conv_id"]]:
            conv = await E.conv_by_id(w["conv_id"])
            if await W.expired(w):
                # The day has passed. Look once more; if it never landed, a person must decide.
                try:
                    from .tms import shows
                    landed = shows(await (await W.client_for(w["tenant_id"])).shipment(w["awb"]), w["kind"], w["payload"])
                except (Unavailable, Rejected):
                    landed = False
                if not landed:
                    await W.mark_failed(w, "slot passed before the TMS confirmed")
                    await E.patch(conv["id"], status="open")
                    await E.flag_ops(conv, "slot passed before the TMS confirmed")
                    await E.say(conv, t("rejected", conv["lang"]))
                    continue
            state, _ = await W.attempt(w, budget=30, maybe_done=True)
            if state == "confirmed":
                outcome = [*(conv["outcome"] or []), {"kind": w["kind"], **w["payload"]}]
                kw = {} if w["kind"] == "opt_out" else {"outcome": outcome}
                left = [x for x in await W.history(w["tenant_id"], w["awb"], conv["ndr_id"]) if x["state"] != "confirmed"]
                if not left:
                    kw.update(needs_ops=False, ops_reason=None)
                    if conv["status"] == "processing":
                        kw.update(status="returned" if w["kind"] == "rto" else "resolved", resolved_at=ts(), draft={"act": [], "ask": "done", "strikes": 0})
                await E.patch(conv["id"], **kw)
                if w["kind"] != "opt_out" and not conv["takeover"]:
                    await E.say(conv, E.done_text(w["kind"], w["payload"], conv), customer_words=[conv["brand"]])
            elif state == "rejected" and w["kind"] != "opt_out":
                await E.patch(conv["id"], status="open", draft={"act": [], "ask": "want", "strikes": 0})
                await E.flag_ops(conv, f"TMS rejected the {w['kind']} update")
                await E.say(conv, t("rejected", conv["lang"]))


async def sync():
    """Poll open NDRs for pilot keys, last page first. The page number is saved, so a restart resumes."""
    for ten in await rows(tenants.select().where(tenants.c.is_pilot.is_(True))):
        if ten["last_sync"] and ten["last_sync"] > ts() - settings.sync_interval:
            continue
        client, page = await W.client_for(ten["id"]), ten["sync_page"] or 1

        async def load(n):
            items, _, last = await client.ndr_page(n)
            for e in items:
                if e.get("awb"):
                    await E.save_ndr(ten["id"], e)
            return last
        try:
            # Last page first. When a booking closes an NDR, later items move to EARLIER pages, so walking
            # forwards skips some. Walking backwards can only see an item twice, which is harmless.
            if page <= 1:
                page = max(1, await load(1))
            while page >= 1:
                await load(page)
                page -= 1
                await run(tenants.update().where(tenants.c.id == ten["id"]).values(sync_page=max(1, page), sync_error=None))
            await run(tenants.update().where(tenants.c.id == ten["id"]).values(last_sync=ts()))
        except (Unavailable, Rejected) as e:
            await run(tenants.update().where(tenants.c.id == ten["id"]).values(sync_error=str(e)))
            log.warning("NDR sync paused: %s", e)


async def register_webhook():
    """Tell the TMS where to send ndr.created. A bonus on top of polling, so a failure is harmless."""
    from .db import events, one
    from .security import digest
    if not (settings.public_url.startswith("https://") and settings.webhook_secret and settings.pilot_key):
        return
    url = f"{settings.public_url}/webhooks/tms/{settings.webhook_secret}"
    tid, mark = await E.tenant_for(settings.pilot_key, pilot=True), digest("webhook", url)
    if await one(events.select().where(events.c.tenant_id == tid, events.c.type == "webhook_registered", events.c.awb == mark)):
        return
    try:
        await pool.get(settings.pilot_key)._once("POST", "/v1/webhooks", 1, None, json={"url": url})
        await add_event(tid, mark, "webhook_registered")
    except (Unavailable, Rejected) as e:
        log.warning("Webhook not registered yet: %s", e)


async def outreach():
    """Open conversations for new NDRs, newest failures first, to meet the 30 minute goal."""
    has = exists().where(and_(C.c.tenant_id == S.c.tenant_id, C.c.awb == S.c.awb, C.c.ndr_id == S.c.ndr_id))
    pilots = select(tenants.c.id).where(tenants.c.is_pilot.is_(True))
    for s in await rows(S.select().where(S.c.tenant_id.in_(pilots), S.c.ndr_status == "open", ~has).order_by(S.c.attempted_at.desc()).limit(settings.outreach_per_tick)):
        await E.open_conversation(s["tenant_id"], s, "outreach")


async def forever(fn, every):
    while True:
        try:
            await fn()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.error("%s failed: %s", fn.__name__, type(e).__name__)
        await asyncio.sleep(every)


def launch():
    n = settings.worker_interval
    return [asyncio.create_task(forever(register_webhook, 600)), *[asyncio.create_task(forever(f, n)) for f in (reminders, escalations, retry_writes, sync, outreach)]]
