"""The write ledger. Every TMS write is stored here first, then sent, then confirmed.

slot_key is UNIQUE, so the database itself refuses a second delivery decision (re-attempt or return)
for the same NDR, even if two messages race or the process restarts half way.
"""
import hashlib, json, logging
from datetime import date
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from .clock import now_ist, ts
from .db import add_event, one, rows, run, tenants, writes
from .dates import open_slots
from .security import decrypt
from .tms import Rejected, Unavailable, pool

log = logging.getLogger("writes")
EVENT = {"reattempt": "reattempt_scheduled", "address": "address_updated", "prepaid": "switched_to_prepaid", "rto": "rto_confirmed", "opt_out": "opted_out_in_tms"}


async def client_for(tenant_id):
    r = await one(tenants.select().where(tenants.c.id == tenant_id))
    return pool.get(decrypt(r["key_enc"]))


def _keys(tenant_id, awb, ndr_id, kind, payload):
    h = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    lane = {"reattempt": "decision", "rto": "decision", "address": f"address:{h}"}.get(kind, kind)
    base = f"{tenant_id[:12]}:{awb}:{ndr_id}"
    return f"ndr-{hashlib.sha256(f'{base}:{kind}:{h}'.encode()).hexdigest()[:32]}", f"{base}:{lane}"


async def history(tenant_id, awb, ndr_id=None):
    """Writes for this NDR that are confirmed or may still happen."""
    rs = await rows(writes.select().where(writes.c.tenant_id == tenant_id, writes.c.awb == awb,
                                          writes.c.state.in_(["confirmed", "queued", "pending"])).order_by(writes.c.created))
    return [r for r in rs if ndr_id is None or f":{ndr_id}:" in (r["slot_key"] or "")]


async def submit(conv, kind, payload, budget=None) -> tuple[str, str | None]:
    """-> (confirmed | queued | rejected | duplicate, error)"""
    key, slot = _keys(conv["tenant_id"], conv["awb"], conv["ndr_id"], kind, payload)
    try:
        await run(writes.insert().values(key=key, tenant_id=conv["tenant_id"], awb=conv["awb"], conv_id=conv["id"], kind=kind, slot_key=slot,
                                         payload=payload, state="pending", attempts=0, created=ts(), next_at=ts() + 120))
    except IntegrityError:
        prev = await one(writes.select().where(or_(writes.c.key == key, writes.c.slot_key == slot)))
        if prev["key"] == key and prev["state"] == "confirmed":
            return "confirmed", None            # same request again: already true, nothing to send
        if prev["key"] == key and prev["state"] in ("rejected", "failed"):
            await run(writes.update().where(writes.c.key == key).values(state="pending", slot_key=slot, next_at=ts() + 120))
        else:
            return ("queued" if prev["key"] == key else "duplicate"), None
    await add_event(conv["tenant_id"], conv["awb"], "write_intended", "bot", conv["id"], kind=kind, idempotency_key=key)
    return await attempt(await one(writes.select().where(writes.c.key == key)), budget)


async def attempt(w, budget=None, maybe_done=False):
    c, key = await client_for(w["tenant_id"]), w["key"]

    async def count():
        await run(writes.update().where(writes.c.key == key).values(attempts=writes.c.attempts + 1))
    try:
        via = await c.write(w["kind"], w["awb"], w["payload"], key, budget, maybe_done, count)
    except Rejected as e:
        await run(writes.update().where(writes.c.key == key).values(state="rejected", slot_key=None, last_error=str(e)))
        await add_event(w["tenant_id"], w["awb"], "write_rejected", "tms", w["conv_id"], kind=w["kind"], error=str(e))
        return "rejected", e.code or str(e.status)
    except Unavailable as e:
        n = (await one(select(writes.c.attempts).where(writes.c.key == key)))["attempts"]
        await run(writes.update().where(writes.c.key == key).values(state="queued", last_error=str(e), next_at=ts() + min(1800, 15 * 2 ** min(n, 8))))
        await add_event(w["tenant_id"], w["awb"], "write_unconfirmed", "tms", w["conv_id"], kind=w["kind"], error=str(e))
        return "queued", str(e)
    await run(writes.update().where(writes.c.key == key).values(state="confirmed", confirmed_via=via, confirmed_at=ts(), last_error=None))
    await add_event(w["tenant_id"], w["awb"], EVENT[w["kind"]], "tms", w["conv_id"], via=via,
                    **({k: w["payload"][k] for k in ("date", "slot") if k in w["payload"]}))
    return "confirmed", None


async def due():
    """Queued writes, plus any left 'pending' by a crash. Both may already have happened in the TMS."""
    return await rows(writes.select().where(and_(writes.c.state.in_(["queued", "pending"]), writes.c.next_at <= ts())).limit(10))


async def expired(w):
    if w["kind"] != "reattempt" or w["payload"]["slot"] in open_slots(date.fromisoformat(w["payload"]["date"]), now_ist()):
        return False
    return True


async def mark_failed(w, why):
    await run(writes.update().where(writes.c.key == w["key"]).values(state="failed", last_error=why))
    await add_event(w["tenant_id"], w["awb"], "write_failed", "system", w["conv_id"], kind=w["kind"], error=why)
