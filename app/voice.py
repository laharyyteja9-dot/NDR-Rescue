"""Outbound voice for customers who never replied. Twilio, keypad only.

Keypad only on purpose: no customer speech is sent to a third party (the client's legal rule), and digits
are more reliable than speech recognition across four languages. The digits become the same
Understanding objects as chat, so the same engine confirms and writes the outcome.
"""
import base64, hashlib, hmac, logging, secrets
from xml.sax.saxutils import escape
import httpx
from . import engine as E
from .clock import now_ist, ts
from .config import settings
from .dates import When, open_days, open_slots
from .db import add_event, calls, one, run
from .nlu import Understanding
from .templates import fmt_date, fmt_slot, t

log = logging.getLogger("voice")
TTS = {"en": "en-IN", "hinglish": "hi-IN", "hi": "hi-IN", "ta": "ta-IN"}


def ready():
    s = settings
    return bool(s.voice_enabled and s.twilio_sid and s.twilio_token and s.twilio_from and s.voice_test_number and s.public_url)


async def place_call(conv) -> str:
    """-> called | wait | off. Every call goes to VOICE_TEST_NUMBER, never to a number from the data."""
    if not ready() or await E.is_opted_out(conv["tenant_id"], conv["phone_hash"]) or conv["status"] == "opted_out":
        return "off"
    if await one(calls.select().where(calls.c.conv_id == conv["id"])):
        return "off"                              # one call per conversation
    if not settings.voice_any_hour and not 9 <= now_ist().hour < 21:
        return "wait"
    cid = "v_" + secrets.token_urlsafe(16)
    await run(calls.insert().values(id=cid, conv_id=conv["id"], status="placing", created=ts(), updated=ts()))
    try:
        async with httpx.AsyncClient(timeout=15) as h:
            r = await h.post(f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_sid}/Calls.json", auth=(settings.twilio_sid, settings.twilio_token),
                             data={"To": settings.voice_test_number, "From": settings.twilio_from, "Url": f"{settings.public_url}/voice/{cid}/menu",
                                   "StatusCallback": f"{settings.public_url}/voice/{cid}/status"})
            r.raise_for_status()
        await run(calls.update().where(calls.c.id == cid).values(provider_id=r.json().get("sid"), status="ringing", updated=ts()))
    except httpx.HTTPError as e:
        await run(calls.update().where(calls.c.id == cid).values(status="failed", updated=ts()))
        await add_event(conv["tenant_id"], conv["awb"], "voice_call_failed", "system", conv["id"], error=type(e).__name__)
        return "off"
    await add_event(conv["tenant_id"], conv["awb"], "voice_call_placed", "bot", conv["id"])
    return "called"


def signed(url, form, signature):
    """Twilio request signature: HMAC-SHA1 over the URL plus sorted form fields."""
    msg = url + "".join(k + form[k] for k in sorted(form))
    want = base64.b64encode(hmac.new(settings.twilio_token.encode(), msg.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(want, signature or "")


def _xml(body):
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


def _say(text, lang):
    clean = "".join(ch for ch in text.replace("•", "") if ord(ch) < 0x1F000)
    return f'<Say language="{TTS[lang]}">{escape(clean)}</Say>'


def _gather(text, lang, action):
    return _xml(f'<Gather input="dtmf" numDigits="1" timeout="8" action="{escape(action)}">{_say(text, lang)}</Gather>{_say(t("v_bye", lang), lang)}<Hangup/>')


async def step(call_id, stage, digit):
    call = await one(calls.select().where(calls.c.id == call_id))
    conv = await E.conv_by_id(call["conv_id"]) if call else None
    if not conv or conv["status"] == "opted_out":
        return _xml("<Hangup/>")
    lang, base, now = conv["lang"], f"/voice/{call_id}", now_ist()
    menu = lambda: _gather(t("v_menu", lang, brand=conv["brand"]), lang, f"{base}/choice")
    end = lambda msgs: _xml(_say(" ".join(msgs) or t("v_bye", lang), lang) + "<Hangup/>")
    days = open_days(now)

    async def feed(label, u):
        return await E.handle(conv["id"], label, understood=u)

    async def confirm(msgs):
        """Read back the engine's own summary and ask for 1 = yes."""
        c = await E.conv_by_id(conv["id"])
        if c["status"] != "confirming":
            return end(msgs)
        text = " ".join(msgs).replace("\n", " ")
        return _gather(text + " " + t("v_yes", lang), lang, f"{base}/confirm")

    if stage == "menu":
        return menu()
    if stage == "choice":
        if digit == "9":
            return end(await feed("[keypad: 9]", Understanding({"opt_out"})))
        if digit == "2":
            return await confirm(await feed("[keypad: 2]", Understanding({"return"})))
        if digit == "3":
            return await confirm(await feed("[keypad: 3]", Understanding({"prepaid"})))
        if digit == "1":
            # The courier's address problem cannot be fixed on a keypad: record the wish, and ops follows up.
            opts = ", ".join(f"{i} {fmt_date(d, lang)}" for i, d in enumerate(days, 1))
            return _gather(t("v_day", lang, opts=opts), lang, f"{base}/day")
        return menu()
    if stage == "day":
        if digit.isdigit() and 1 <= int(digit) <= len(days):
            d = days[int(digit) - 1]
            opts = ", ".join(f"{i} {fmt_slot(s, lang)}" for i, s in enumerate(open_slots(d, now), 1))
            return _gather(t("v_slot", lang, opts=opts), lang, f"{base}/slot-{d.isoformat()}")
        return menu()
    if stage.startswith("slot-"):
        from datetime import date
        d = date.fromisoformat(stage[5:])
        slots = open_slots(d, now)
        if digit.isdigit() and 1 <= int(digit) <= len(slots):
            return await confirm(await feed(f"[keypad: {d}, {slots[int(digit) - 1]}]", Understanding({"want_delivery"}, When(date=d, slot=slots[int(digit) - 1]))))
        return menu()
    if stage == "confirm":
        if digit == "1":
            return end(await feed("[keypad: yes]", Understanding({"affirm"})))
        return menu()
    return _xml("<Hangup/>")


async def status(call_id, value):
    call = await one(calls.select().where(calls.c.id == call_id))
    if not call:
        return
    await run(calls.update().where(calls.c.id == call_id).values(status=value[:30], updated=ts()))
    conv = await E.conv_by_id(call["conv_id"])
    await add_event(conv["tenant_id"], conv["awb"], "voice_call_status", "system", conv["id"], status=value[:30])
