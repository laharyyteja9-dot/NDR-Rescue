"""The conversation state machine. Rules and the LLM say what the customer meant; this file decides."""
import asyncio, hashlib, json, logging, secrets
from collections import defaultdict
from datetime import date, datetime, timedelta
from sqlalchemy.exc import IntegrityError
from . import brands, llm, pii, writes as W
from .address import has_house_number
from .clock import now_ist, ts
from .config import settings
from .dates import open_days, open_slots
from .db import add_event, conversations as C, messages, one, optouts, rows, run, shipments, tenants, upsert
from .guard import promise_in
from .nlu import Understanding, understand
from .security import digest, encrypt
from .templates import fmt_date, fmt_slot, join_and, join_or, t
from .textnorm import clean
from .tms import pool
import re

log = logging.getLogger("engine")
_locks = defaultdict(asyncio.Lock)
FINAL = {"resolved", "returned", "opted_out", "closed", "wrong_person"}
ORDER = ["address", "prepaid", "reattempt", "rto"]


class NotFound(Exception):
    pass


# ---------------------------------------------------------------- storage helpers
async def tenant_for(key: str, pilot=False) -> str:
    tid = digest("tenant", key)
    if not await one(tenants.select().where(tenants.c.id == tid)):
        await run(upsert(tenants).values(id=tid, key_enc=encrypt(key), is_pilot=pilot, created=ts(), sync_page=1).on_conflict_do_nothing())
    if pilot:
        await run(tenants.update().where(tenants.c.id == tid).values(is_pilot=True))
    return tid


def _epoch(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


async def save_ndr(tid, e):
    vals = dict(ndr_id=str(e.get("ndr_id") or e.get("id") or ""), brand=e.get("brand") or "", reason=e.get("reason_code") or "OTHER", remark=e.get("courier_remark") or "",
                attempt_no=e.get("attempt_no"), attempted_at=_epoch(e.get("attempted_at")), payment_mode=e.get("payment_mode") or "COD",
                cod_amount=e.get("cod_amount"), customer=e.get("customer") or {"name": e.get("customer_name")}, address=e.get("address") or {},
                items=e.get("items") or [], ndr_status=str(e.get("status") or "open"), updated=ts())
    key = (shipments.c.tenant_id == tid) & (shipments.c.awb == e["awb"])
    old = await one(shipments.select().where(key))
    await run(upsert(shipments).values(tenant_id=tid, awb=e["awb"], **vals).on_conflict_do_update(index_elements=["tenant_id", "awb"], set_=vals))
    if not old or old["ndr_id"] != vals["ndr_id"]:
        await add_event(tid, e["awb"], "ndr_received", "tms", reason=vals["reason"], attempt_no=vals["attempt_no"], ndr_id=vals["ndr_id"])
    return {"tenant_id": tid, "awb": e["awb"], **vals}


async def ship_of(conv):
    return await one(shipments.select().where(shipments.c.tenant_id == conv["tenant_id"], shipments.c.awb == conv["awb"]))


async def conv_by_id(cid):
    return await one(C.select().where(C.c.id == cid))


async def patch(cid, **kw):
    await run(C.update().where(C.c.id == cid).values(updated=ts(), **kw))


async def is_opted_out(tid, phone_hash):
    return bool(phone_hash and await one(optouts.select().where(optouts.c.tenant_id == tid, optouts.c.phone_hash == phone_hash)))


async def say(conv, text, sender="bot", customer_words=(), final=False):
    """The only way a message leaves the system. Checks opt-out and money promises every time."""
    if not final and (conv["status"] == "opted_out" or await is_opted_out(conv["tenant_id"], conv["phone_hash"])):
        await add_event(conv["tenant_id"], conv["awb"], "message_blocked", "guard", conv["id"], why="customer opted out")
        return None
    bad = promise_in(text, customer_words)
    if bad:
        await add_event(conv["tenant_id"], conv["awb"], "message_blocked", "guard", conv["id"], why="money promise", words=bad)
        if sender != "bot":
            return None
        text = t("no_promise", conv["lang"]) + " " + t("np_options", conv["lang"])
    await run(messages.insert().values(conv_id=conv["id"], sender=sender, text=text, created=ts()))
    await add_event(conv["tenant_id"], conv["awb"], "message_sent", sender, conv["id"])
    return text


async def flag_ops(conv, why):
    await patch(conv["id"], needs_ops=True, ops_reason=why)
    conv.update(needs_ops=True, ops_reason=why)
    await add_event(conv["tenant_id"], conv["awb"], "flagged_to_ops", "bot", conv["id"], why=why)


# ---------------------------------------------------------------- start
def pick_lang(pref, cfg):
    allowed = cfg["languages"]
    if pref in allowed:
        return pref
    if pref == "hi" and "hinglish" in allowed:
        return "hinglish"
    return "en" if "en" in allowed else allowed[0]


async def start(key: str, awb: str, source="eval"):
    """Read the NDR from the TMS with this key and open the conversation."""
    tid = await tenant_for(key)
    e = await pool.get(key).find_ndr(awb)
    if not e:
        raise NotFound(awb)
    return await open_conversation(tid, await save_ndr(tid, e), source)


async def open_conversation(tid, ship, source):
    async with _locks[f"{tid}:{ship['awb']}"]:
        old = await one(C.select().where(C.c.tenant_id == tid, C.c.awb == ship["awb"], C.c.ndr_id == ship["ndr_id"]).order_by(C.c.created.desc()))
        if old and old["status"] not in FINAL and not old["customer_replied"]:
            return old["id"], [m["text"] for m in await rows(messages.select().where(messages.c.conv_id == old["id"], messages.c.sender == "bot"))]
        cfg = await brands.get(ship["brand"])
        cust = ship["customer"] or {}
        ph = digest("phone", re.sub(r"\D", "", str(cust.get("phone") or ""))[-10:]) if cust.get("phone") else None
        lang = pick_lang(cust.get("preferred_language"), cfg)
        conv = dict(id="c_" + secrets.token_urlsafe(16), tenant_id=tid, awb=ship["awb"], ndr_id=ship["ndr_id"], brand=ship["brand"], reason=ship["reason"],
                    phone_hash=ph, lang=lang, status="open", draft={"act": [], "ask": "want", "strikes": 0}, outcome=[], takeover=False, needs_ops=False,
                    customer_replied=False, reminder_due=ts() + settings.reminder_delay, created=ts(), updated=ts(), contacted_at=ts())
        if await is_opted_out(tid, ph):
            conv.update(status="opted_out", contacted_at=None, reminder_due=None)
            await run(C.insert().values(**conv))
            await add_event(tid, ship["awb"], "contact_skipped", "bot", conv["id"], why="customer opted out")
            return conv["id"], []
        done = await W.history(tid, ship["awb"], ship["ndr_id"])
        decided = [w for w in done if w["kind"] in ("reattempt", "rto") and w["state"] == "confirmed"]
        if decided:
            conv.update(status="returned" if decided[0]["kind"] == "rto" else "resolved", reminder_due=None, resolved_at=ts(),
                        outcome=[{"kind": w["kind"], **w["payload"]} for w in decided])
        await run(C.insert().values(**conv))
        await add_event(tid, ship["awb"], "conversation_started", "bot", conv["id"], source=source, language=lang)
        text = t("already_booked", lang, summary=summary(conv["outcome"], conv)) if decided else opener(ship, lang, cfg)
        await say(conv, text, customer_words=[ship["brand"]])
        return conv["id"], [text]


def opener(ship, lang, cfg):
    name = ((ship["customer"] or {}).get("name") or "").split(" ")[0]
    item = (ship["items"] or [{}])[0].get("name") or {"en": "parcel", "hinglish": "parcel", "hi": "पार्सल", "ta": "பார்சல்"}[lang]
    why = "why_" + (ship["reason"] if ship["reason"] in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "COD_NOT_READY", "CUSTOMER_REFUSED", "ADDRESS_ISSUE") else "OTHER")
    body = t(why, lang)
    if ship["reason"] == "ADDRESS_ISSUE":
        body += " " + t("ask_address", lang, fields=join_and([t("ask_" + f, lang) for f in ("line1", "landmark", "pincode")], lang))
    hi = t("open_" + cfg["tone"], lang, name=name).replace(" !", "!").replace("  ", " ")
    return f"{hi} {t('open_id', lang, brand=ship['brand'], item=item)} {body}\n{t('footer', lang)}"


def summary(outcome, conv):
    out, lang = [], conv["lang"]
    for o in outcome or []:
        if o["kind"] == "reattempt":
            out.append(t("l_reattempt", lang, date=fmt_date(date.fromisoformat(o["date"]), lang), slot=fmt_slot(o["slot"], lang))[2:] + ".")
        elif o["kind"] == "rto":
            out.append(t("done_rto", lang, brand=conv["brand"]).split(". ", 1)[-1].split("। ", 1)[-1])
        elif o["kind"] == "address":
            out.append(t("done_address", lang).split(". ", 1)[-1].split("। ", 1)[-1])
        elif o["kind"] == "prepaid":
            out.append(t("done_prepaid", lang).split(". ", 1)[-1].split("। ", 1)[-1])
    return " ".join(out)


# ---------------------------------------------------------------- one customer message
async def handle(cid: str, text: str, client_id=None, understood: Understanding | None = None) -> list[str]:
    async with _locks[cid]:                      # messages in one conversation are handled one at a time
        conv = await conv_by_id(cid)
        if not conv:
            raise NotFound(cid)
        text = clean(text)[:2000]
        try:
            await run(messages.insert().values(conv_id=cid, sender="customer", text=text, client_id=client_id, created=ts()))
        except IntegrityError:
            return []                             # same delivery twice from the channel
        await add_event(conv["tenant_id"], conv["awb"], "message_received", "customer", cid)
        await patch(cid, customer_replied=True)
        conv["customer_replied"] = True
        turn = Turn(conv, await ship_of(conv), await brands.get(conv["brand"]))
        try:
            return await turn.run(text, understood)
        finally:
            await turn.schedule()


class Turn:
    def __init__(self, conv, ship, cfg):
        self.c, self.ship, self.cfg = conv, ship, cfg
        self.d = dict(conv["draft"] or {})
        self.d.setdefault("act", [])
        self.now = now_ist()
        self.out, self.notes = [], []

    @property
    def lang(self):
        return self.c["lang"]

    def T(self, key, **kw):
        return t(key, self.lang, **kw)

    async def send(self, *parts, final=False):
        text = " ".join(p for p in [*self.notes, *parts] if p).replace(" \n", "\n")
        self.notes = []
        a = self.address() if "address" in self.d["act"] else {}
        sent = await say(self.c, text, customer_words=[a.get("line1"), a.get("landmark"), self.c["brand"], (self.ship["items"] or [{}])[0].get("name")], final=final)
        if sent:
            self.out.append(sent)

    async def set(self, **kw):
        self.c.update(kw)
        await patch(self.c["id"], **kw)

    async def schedule(self):
        """One reminder per conversation, ever. After that, silence goes to the ops team."""
        c = await conv_by_id(self.c["id"])
        live = c["status"] in ("open", "confirming") and not c["takeover"] and not c["needs_ops"]
        kw = {"draft": self.d, "reminder_due": None, "escalate_due": None}
        if live and c["reminder_sent"] is None:
            kw["reminder_due"] = ts() + settings.reminder_delay
        elif live:
            kw["escalate_due"] = ts() + settings.escalate_delay
        await patch(c["id"], **kw)

    # ------------------------------------------------------------ understanding
    async def read(self, text) -> Understanding:
        d = self.d
        expecting = d.get("ask") == "address" or "address" in d["act"] or \
            self.ship["reason"] == "ADDRESS_ISSUE" and not d.get("addr_ok") and not self.did("address")
        u = understand(text, self.now, self.ship["brand"], expecting, (self.ship["address"] or {}).get("city"))
        name = re.escape(((self.ship["customer"] or {}).get("name") or "").split(" ")[0])
        if name and re.search(rf"(?i)\bnot\s+{name}\b|\b{name}\s+(?:nahi|does ?n'?t|does not|is not|नहीं|இல்லை)|\b(?:no|koi)\s+{name}\b", text):
            u.intents.add("wrong_person")
        if d.get("ask") == "address" and not u.intents - {"off_topic"} and not u.actionable() and "?" not in text:
            missing = self.missing_address()
            if missing[:1] == ["landmark"] and 2 < len(text) <= 80:
                u.addr.landmark = re.sub(r"(?i)^(?:near(?: to)?|the)\s+", "", text.strip(" ."))
                u.intents.discard("off_topic")
            return u                              # probably address text: never send it to the LLM
        if not u.sure and not u.addr.any():
            masked = pii.for_llm(text, self.ship)
            if re.sub(r"\[\w+\]|\W", "", masked):
                res = await llm.classify(masked, d.get("ask") or "", self.c["id"])
                if res:
                    u = llm.merge(u, res, self.now)
        return u

    def did(self, kind):
        return next((o for o in self.c["outcome"] or [] if o["kind"] == kind), None)

    # ------------------------------------------------------------ the decision
    async def run(self, text, u=None):
        c, d = self.c, self.d
        if c["status"] == "opted_out":
            return []
        given = u is not None
        u = u or await self.read(text)
        if u.has("opt_out"):
            if u.lang and u.lang in self.cfg["languages"]:
                await self.set(lang=u.lang)
            return await self.opt_out()
        if c["takeover"]:
            return []                             # a person is handling it, the bot stays silent
        if u.lang_explicit:
            d["lang_lock"] = True
        roman_haan = self.lang in ("hi", "ta") and u.lang == "hinglish" and (d.get("lang_lock") or len(text.split()) == 1)
        if u.lang and u.lang != self.lang and u.lang in self.cfg["languages"] and not roman_haan:
            await self.set(lang=u.lang)
        if not u.addr.line1 and re.search(r"(?i)(?:pin ?code|\bpin)\s+(?:is\s+|was\s+)?(?:wrong|incorrect|galat)|(?:wrong|galat|incorrect)\s+pin|पिन ?कोड\s+गलत|பின்கோடு\s+(?:தவறு|தப்பு)", text):
            d["only_pin"] = True                  # they told us exactly what is wrong; do not ask for the rest
        if u.call_first:
            d["call_first"] = True
        if u.no_call:
            d["no_call"] = True
        await add_event(c["tenant_id"], c["awb"], "understood", "bot", c["id"], intents=sorted(u.intents), source="keypad" if given else u.source)

        if u.has("wrong_person") and not u.has("not_ordered"):
            await self.set(status="wrong_person", resolved_at=ts())
            await self.send(self.T("wrong_person"))
            await flag_ops(c, "wrong person: phone number needs checking")
            return self.out
        if u.has("human"):
            await flag_ops(c, "customer asked for a person")
            await self.send(self.T("human"))
            return self.out
        if u.has("already_paid", "already_received", "product_issue") and not u.has("return"):
            await flag_ops(c, "customer says: " + ", ".join(sorted(u.intents & {"already_paid", "already_received", "product_issue"})).replace("_", " "))
            await self.send(self.T("team_check"))
            return self.out
        real = u.when.date or u.when.slot or u.when.issue or u.addr.any() or u.has("return", "not_ordered", "prepaid", "want_delivery", "affirm", "address_ok", "address_wrong", "no_cash", "cash_ready")
        if u.has("abuse") and not real and not u.has("discount", "refund"):
            if c["status"] == "closed":
                return []
            if c["status"] not in FINAL and not await W.history(c["tenant_id"], c["awb"], c["ndr_id"]):
                await self.set(status="closed", resolved_at=ts())
            await add_event(c["tenant_id"], c["awb"], "closed_politely", "bot", c["id"], why="abusive message")
            await self.send(self.T("abuse"))
            return self.out
        if c["status"] == "no_reply":
            await self.set(status="open", needs_ops=False, ops_reason=None)      # late replies are welcome
        if c["status"] in ("closed", "wrong_person"):
            if not real:
                return []
            await self.set(status="open", resolved_at=None)     # calmed down and wants delivery after all

        if u.has("discount", "refund"):
            self.notes.append(self.T("no_promise"))
        if u.has("who", "amount"):
            item = (self.ship["items"] or [{}])[0].get("name") or "parcel"
            self.notes.append(self.T("order_info", brand=c["brand"], item=item, amount=int(self.ship["cod_amount"] or 0), mode=self.ship["payment_mode"]))

        hist = await W.history(c["tenant_id"], c["awb"], c["ndr_id"])
        if hist and (stop := await self.after_write(u, hist)):
            return self.out

        changed = await self.absorb(u)
        return await self.move(u, changed)

    async def after_write(self, u, hist):
        """Something is already written, or may be. Protect against double booking."""
        c, d, want = self.c, self.d, set()
        if any(w["state"] != "confirmed" for w in hist):
            await self.send(self.T("processing"))
            return True
        kinds = {w["kind"] for w in hist}
        decided = next((w for w in hist if w["kind"] in ("reattempt", "rto")), None)
        w = u.when
        if u.has("return", "not_ordered"):
            want.add("rto")
        if w.date or w.slot or w.issue or w.night:
            want.add("reattempt")
        if u.addr.any() or u.has("address_wrong"):
            want.add("address")
        if u.has("prepaid"):
            want.add("prepaid")
        in_progress = bool(d["act"])
        if decided:
            p = decided["payload"]
            same = decided["kind"] == "reattempt" and want == {"reattempt"} and not w.issue and \
                (not w.date or w.date.isoformat() == p["date"]) and (not w.slot or w.slot == p["slot"]) or decided["kind"] == "rto" and want == {"rto"}
            if same:
                await self.send(self.T("already_booked", summary=summary(c["outcome"], c)))
                return True
            if "reattempt" in want or "rto" in want or decided["kind"] == "rto" and want:
                await flag_ops(c, "customer wants to change a confirmed " + ("return" if decided["kind"] == "rto" else "re-attempt"))
                await self.send(self.T("no_double"))
                return True
        if want == {"prepaid"} and "prepaid" in kinds:
            await self.send(self.T("already_booked", summary=summary(c["outcome"], c)))
            return True
        if not want and not in_progress:
            if u.has("want_delivery") and not decided:
                return False
            if u.has("thanks"):
                await self.send(self.T("welcome"))
            elif u.has("off_topic"):
                await self.send(self.T("redirect"), summary(c["outcome"], c))
            else:
                await self.send(self.T("already_booked", summary=summary(c["outcome"], c)))
            return True
        return False

    async def absorb(self, u) -> bool:
        """Fold the message into the draft. Returns True if the draft changed."""
        d, w, a = self.d, u.when, u.addr
        before = json.dumps(d, sort_keys=True, default=str)
        act = set(d["act"])
        timed = bool(w.date or w.slot or w.issue or w.night or w.any_slot)
        if u.has("return", "not_ordered"):
            d["not_ordered"] = u.has("not_ordered") or act == {"rto"} and bool(d.get("not_ordered"))
            act = {"rto"}
        else:
            if act == {"rto"} and (timed or a.any() or u.has("want_delivery", "prepaid", "address_wrong")):
                act = set()                       # change of mind: wants it after all
            if u.has("address_ok"):
                d["addr_ok"] = True
                act.discard("address")
                act.add("reattempt")
            if a.any() or u.has("address_wrong"):
                act.add("address")
            if u.has("prepaid"):
                act.add("prepaid")
            if u.has("cash_ready"):
                act.discard("prepaid")
                act.add("reattempt")
            if timed:
                act.add("reattempt")
            if not act:
                addr_first = self.ship["reason"] == "ADDRESS_ISSUE" and not d.get("addr_ok") and not self.did("address")
                pay = "prepaid" if "prepaid" in self.cfg["allowed_actions"] else "reattempt"
                if u.has("no_cash"):
                    act.add(pay)                  # the summary itself asks "change from cash to online?"
                elif u.has("want_delivery") or u.has("affirm") and d.get("ask") in ("want", "when"):
                    if self.ship["reason"] == "COD_NOT_READY" and not u.has("want_delivery"):
                        act.add(pay)
                    else:
                        act.add("address" if addr_first else "reattempt")
                elif u.has("deny") and d.get("ask") in ("want", "when"):
                    act = {"rto"}
            elif "reattempt" in act and self.ship["reason"] == "ADDRESS_ISSUE" and not d.get("addr_ok") and not self.did("address"):
                act.add("address")                # no point sending the courier to an address we know is wrong

        if timed and "rto" not in act:
            self.absorb_when(w)
        if a.any() and "rto" not in act:
            await self.absorb_address(a)
        d["act"] = [k for k in ORDER if k in act]
        return before != json.dumps(d, sort_keys=True, default=str)

    def absorb_when(self, w):
        d = self.d
        if w.issue:
            d.pop("date", None)
            self.notes.append(self.T({"sunday": "no_sunday"}.get(w.issue, w.issue)))
            nxt = w.wanted + timedelta(days=1) if w.wanted else None
            if nxt and open_slots(nxt, self.now):
                d["date"] = nxt.isoformat()       # offer Monday; it still needs the customer's yes
        if w.date:
            d["date"] = w.date.isoformat()
        if w.night:
            self.notes.append(self.T("no_night"))
            d.pop("slot", None)
        if w.slot:
            d["slot"] = w.slot
            d.pop("any_slot", None)
        elif w.any_slot:
            d["any_slot"] = True
        if d.get("date"):
            day = date.fromisoformat(d["date"])
            free = open_slots(day, self.now)
            if not free:                          # e.g. "today" at 8 pm
                self.notes.append(self.T("slot_gone", slot=fmt_slot(d.get("slot") or "evening", self.lang), date=fmt_date(day, self.lang)))
                d.pop("date")
            elif d.get("slot") and d["slot"] not in free:
                self.notes.append(self.T("slot_gone", slot=fmt_slot(d["slot"], self.lang), date=fmt_date(day, self.lang)))
                d.pop("slot")
            elif d.get("any_slot") and not d.get("slot"):
                d["slot"] = free[0]

    async def absorb_address(self, a):
        d = self.d
        rec = (self.ship["address"] or {}).get("line1") or ""
        if a.line1:
            if a.house_only and has_house_number(a.line1):
                base = d.get("street") or re.sub(r"^\s*#?\w{0,3}[-/]?\d+\w?\s*,\s*", "", d.get("line1") or rec)
                full = d.get("street") or d.get("line1")
                d["line1"] = f"{a.line1}, {base}" if base else a.line1
                d["partial"] = not full           # house number added to the address on record
            elif has_house_number(a.line1):
                d.update(line1=a.line1, partial=False)
                d.pop("street", None)
            else:
                d["street"] = a.line1             # street but no house number yet
                d.pop("line1", None)
        if a.line1:
            d.pop("only_pin", None)
        if a.landmark:
            d["landmark"] = a.landmark
        if a.no_landmark:
            d["landmark"] = ""
        if a.same_pin:
            d["pincode"] = (self.ship["address"] or {}).get("pincode")
        if a.bad_pincode:
            d.pop("pincode", None)
            self.notes.append(self.T("bad_pin", pin=a.bad_pincode))
        if a.pincode:
            await self.check_pin(a.pincode)

    async def check_pin(self, pin):
        d = self.d
        info = await (await W.client_for(self.c["tenant_id"])).pincode(pin or "")
        await add_event(self.c["tenant_id"], self.c["awb"], "pincode_checked", "tms", self.c["id"], serviceable=info["serviceable"])
        if info["serviceable"] is False:
            d.pop("pincode", None)
            d["ask_pin"] = True
            self.notes.append(self.T("unserved_pin", pin=pin))
        else:
            d["pincode"] = pin
            if info["city"]:
                d["city"] = str(info["city"])

    # ------------------------------------------------------------ what is still missing
    def missing_address(self):
        d, remark = self.d, (self.ship["remark"] or "").lower()
        flagged = ["pincode"] if "pincode" in remark else ["landmark"] if "landmark" in remark else ["line1"] if "house" in remark else ["line1", "landmark", "pincode"]
        if d.get("only_pin"):
            flagged = ["pincode"]
        elif d.get("street") or d.get("line1") and not d.get("partial") or self.ship["reason"] != "ADDRESS_ISSUE":
            flagged = ["line1", "landmark", "pincode"]          # a whole new address needs all three
        # A pincode we rejected must be replaced, whatever the courier's remark was.
        if d.get("ask_pin") and "pincode" not in flagged:
            flagged.append("pincode")
        return [f for f in flagged if d.get(f) is None]

    def address(self):
        d, rec = self.d, self.ship["address"] or {}
        return {"line1": d.get("line1") or rec.get("line1") or "", "landmark": d.get("landmark") or rec.get("landmark") or "",
                "city": d.get("city") or rec.get("city") or "", "pincode": d.get("pincode") or rec.get("pincode") or ""}

    def days(self):
        return join_or([fmt_date(x, self.lang) for x in open_days(self.now)], self.lang)

    def payload(self, kind):
        d = self.d
        if kind == "reattempt":
            return {"date": d["date"], "slot": d["slot"], "note": "Customer confirmed on chat." + (" Do not call." if d.get("no_call") else " Call before arriving." if d.get("call_first") else "")}
        if kind == "address":
            return self.address()
        if kind == "prepaid":
            return {"mode": "prepaid"}
        return {"reason": "Customer says not ordered" if d.get("not_ordered") else "Customer refused, confirmed on chat"}

    def signature(self):
        return hashlib.sha256(json.dumps([[k, self.payload(k)] for k in self.d["act"]], sort_keys=True).encode()).hexdigest()[:16]

    async def move(self, u, changed):
        """Ask for what is missing, or show the summary, or write once the customer has agreed."""
        d, c = self.d, self.c
        blocked = [k for k in d["act"] if k not in self.cfg["allowed_actions"]]
        if blocked:
            d["act"] = [k for k in d["act"] if k not in blocked]
            await flag_ops(c, "brand rules block: " + ", ".join(blocked))
            await self.send(self.T("not_allowed", brand=c["brand"]))
            return self.out
        if any("pincode" in n.lower() or "पिनकोड" in n or "பின்கோடு" in n for n in self.notes):
            d["ask_pin"] = True

        if d["act"] and u.has("deny") and not changed and not self.notes:
            if d["act"] == ["rto"]:
                d.update(act=["reattempt"], ask="when")
                self.notes.append(self.T("keep_order"))
            elif d["act"] == ["prepaid"]:
                d.update(act=["reattempt"], ask="when")     # keeps cash, so pick a new day
            elif d.get("proposed"):
                d.pop("proposed", None)
                await self.set(status="open")
                await self.send(self.T("what_change"))
                return self.out

        if not d["act"]:
            return await self.nothing_yet(u)
        d["strikes"] = 0

        if "address" in d["act"] and not self.missing_address() and not d.get("pincode"):
            await self.check_pin((self.ship["address"] or {}).get("pincode"))      # the pincode on record may be the problem
        if "address" in d["act"] and d.get("street") and d.get("line1") is None:
            if d.get("asked_house") and not u.addr.line1:
                d["line1"] = d["street"]          # asked once already: some homes have no number
            d["asked_house"] = True
        if "address" in d["act"] and (miss := self.missing_address()):
            d["ask"] = "address"
            await self.set(status="open")
            await self.send(self.T("ask_address", fields=join_and([self.T("ask_" + f) for f in miss], self.lang)))
            return self.out
        if "reattempt" in d["act"]:
            if d.get("date") and d.get("slot") not in (None, *open_slots(date.fromisoformat(d["date"]), self.now)):
                self.notes.append(self.T("slot_gone", slot=fmt_slot(d["slot"], self.lang), date=fmt_date(date.fromisoformat(d["date"]), self.lang)))
                d.pop("date")
            if not d.get("date") or not d.get("slot"):
                d["ask"] = "when"
                await self.set(status="open")
                if d.get("date"):
                    day = date.fromisoformat(d["date"])
                    q = self.T("ask_slot", date=fmt_date(day, self.lang), slots=join_or([fmt_slot(s, self.lang) for s in open_slots(day, self.now)], self.lang))
                else:
                    q = self.T("ask_day" if d.get("slot") else "ask_when", days=self.days())
                await self.send(q)
                return self.out

        sig = self.signature()
        # Repeating "cancel it" or "I never ordered it" after we asked is insisting. The client's rule: don't fight.
        insists = d["act"] == ["rto"] and u.source == "rules" and u.has("return", "not_ordered")
        if (u.has("affirm") or insists) and d.get("proposed") == sig and not u.has("deny", "discount", "refund"):
            return await self.commit()
        # Show it (again). Only a clear yes to exactly this summary leads to a write.
        d.update(proposed=sig, ask="confirm")
        await self.set(status="confirming")
        if not changed and not self.notes and not u.has("affirm", "greeting") and not u.actionable():
            self.notes.append(self.T("redirect" if u.has("off_topic") else "not_clear"))
        if d["act"] == ["rto"]:
            if d.get("not_ordered") and changed:
                self.notes.append(self.T("not_ordered"))
            await self.send(self.T("confirm_rto", brand=c["brand"]))
        else:
            await self.send(self.T("confirm", lines="\n".join(self.line(k) for k in d["act"])))
        return self.out

    def line(self, k):
        if k == "reattempt":
            return self.T("l_reattempt", date=fmt_date(date.fromisoformat(self.d["date"]), self.lang), slot=fmt_slot(self.d["slot"], self.lang))
        if k == "address":
            a = self.address()
            return self.T("l_address", address=", ".join(x for x in (a["line1"], a["landmark"], a["city"], a["pincode"]) if x))
        return self.T("l_prepaid")

    async def nothing_yet(self, u):
        """No action chosen yet: answer, steer back, and after three misses offer a person."""
        d = self.d
        if u.has("discount", "refund"):
            d["ask"] = "when"
            await self.send(self.T("np_options"))
            return self.out
        if u.has("status"):
            self.notes.append(self.T("status_info"))
        elif not self.notes and not u.has("greeting", "thanks", "affirm") and not u.lang_explicit:
            d["strikes"] = d.get("strikes", 0) + 1
            self.notes.append(self.T("redirect" if u.has("off_topic") else "not_clear"))
        if d.get("strikes", 0) >= 3:
            self.notes.append(self.T("offer_human"))
            if d["strikes"] == 3:
                await flag_ops(self.c, "bot did not understand three messages")
        if self.ship["reason"] == "ADDRESS_ISSUE" and not d.get("addr_ok") and not self.did("address"):
            d["ask"] = "address"
            q = self.T("ask_address", fields=join_and([self.T("ask_" + f) for f in ("line1", "landmark", "pincode") if d.get(f) is None] or [self.T("ask_pincode")], self.lang))
        else:
            q = self.T("why_" + self.ship["reason"]) if self.ship["reason"] in ("CUSTOMER_REFUSED", "COD_NOT_READY") else self.T("ask_when", days=self.days())
            d["ask"] = "want"
        await self.send(q)
        return self.out

    # ------------------------------------------------------------ writing
    async def commit(self):
        c, d = self.c, self.d
        results, code, budget = {}, None, settings.write_deadline / len(d["act"])
        await self.set(status="processing")
        for k in d["act"]:
            p = self.payload(k)
            state, err = await W.submit(c, k, p, budget)
            results[k] = state
            code = err if state == "rejected" else code
            if state == "confirmed":
                c["outcome"] = [*(c["outcome"] or []), {"kind": k, **p}]
                await self.set(outcome=c["outcome"])
            elif state in ("rejected", "duplicate"):
                break                             # do not send a courier to an address the TMS refused
        ok = [k for k, s in results.items() if s == "confirmed"]
        parts = [done_text(k, d, c) for k in ok]
        if "rejected" in results.values():
            bad = next(k for k, s in results.items() if s == "rejected")
            d["rejects"] = d.get("rejects", 0) + 1
            d.pop("proposed", None)
            await self.set(status="open")
            if bad == "address" and code == "NOT_SERVICEABLE":
                pin = d.pop("pincode", None)
                d.update(act=[k for k in d["act"] if k not in ok], ask="address", ask_pin=True)
                parts += [self.T("unserved_pin", pin=pin), self.T("ask_address", fields=self.T("ask_pincode"))]
            elif bad == "reattempt" and d["rejects"] < 2:
                d.update(act=["reattempt"], ask="when")
                d.pop("date", None), d.pop("slot", None)
                parts.append(self.T("rejected_retry", days=self.days()))
            else:
                d["act"] = []
                await flag_ops(c, f"TMS rejected the {bad} update")
                parts.append(self.T("rejected"))
        elif "duplicate" in results.values():
            await flag_ops(c, "customer wants to change a confirmed decision")
            await self.set(status="resolved", resolved_at=ts())
            parts.append(self.T("no_double"))
        elif "queued" in results.values():
            await flag_ops(c, "TMS has not confirmed the update yet")
            parts.append(self.T("processing"))
        else:
            await self.set(status="returned" if "rto" in ok else "resolved", resolved_at=ts())
            if not {"rto", "reattempt"} & set(ok) and "reattempt" in self.cfg["allowed_actions"]:
                parts.append(self.T("more_day"))
            self.d = {"act": [], "ask": "done", "strikes": 0}
        await self.send(*parts)
        return self.out

    async def opt_out(self):
        c = self.c
        # Block locally first: even if the TMS is down, nothing more goes out.
        if c["phone_hash"]:
            await run(upsert(optouts).values(tenant_id=c["tenant_id"], phone_hash=c["phone_hash"], created=ts()).on_conflict_do_nothing())
            others = await rows(C.select().where(C.c.tenant_id == c["tenant_id"], C.c.phone_hash == c["phone_hash"], C.c.id != c["id"]))
            for o in others:
                await patch(o["id"], status="opted_out", reminder_due=None, escalate_due=None)
        await self.set(status="opted_out", resolved_at=ts(), reminder_due=None, escalate_due=None)
        await add_event(c["tenant_id"], c["awb"], "customer_opted_out", "customer", c["id"])
        state, _ = await W.submit(c, "opt_out", {})
        if state != "confirmed":
            await flag_ops(c, "opt-out is active here but not yet confirmed in the TMS")
        await self.send(self.T("opt_out"), final=True)      # the single goodbye
        return self.out


def done_text(kind, p, conv):
    lang = conv["lang"]
    if kind == "reattempt":
        return t("done_reattempt", lang, date=fmt_date(date.fromisoformat(p["date"]), lang), slot=fmt_slot(p["slot"], lang))
    return t("done_" + kind, lang, **({"brand": conv["brand"]} if kind == "rto" else {}))
