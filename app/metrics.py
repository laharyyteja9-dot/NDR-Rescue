import statistics
from sqlalchemy import case, func, select
from .db import conversations as C, llm_usage, one, rows, shipments as S, writes as W

DEFS = {
    "contacted": "Conversations where we sent the first message. Opted-out customers are not contacted, so not counted.",
    "replied": "Contacted customers who sent at least one message.",
    "resolved": "Conversations that ended with an outcome: a confirmed TMS update (including returns), an opt-out, a polite close, or a wrong number.",
    "rescued": "Conversations with a new delivery, corrected address or switch to online payment CONFIRMED in the TMS. Returns do not count. This is a rescued attempt, not a proven delivery.",
    "rescued_pct": "Rescued divided by contacted.",
    "rescued_of_replied": "Rescued divided by customers who replied. This shows how well the chat works; the one above also depends on how many people answer.",
    "saved": "Rescued shipments times Rs 150 to 200, the return cost in the client brief. An upper limit: it assumes every rescued parcel is then delivered.",
    "median_minutes": "Median minutes from our first message to the outcome, for resolved conversations.",
    "within_30": "Contacted within 30 minutes of the failed attempt, divided by contacted.",
    "needs_ops": "Conversations waiting for a person right now.",
    "unconfirmed": "Updates the TMS has not confirmed yet. Customers were told 'being processed', never 'done'.",
    "llm_ok": "Messages the rules could not read, where the AI model gave a usable answer, out of all times we asked it. If the first number is 0, check the LLM key.",
    "cost": "LLM cost in rupees divided by rescued conversations. Excludes hosting, WhatsApp and call charges.",
}


def table(con, saved, key):
    ids, out = {c["id"] for c in saved}, {}
    for c in con:
        r = out.setdefault(c[key] or "", [0, 0, 0])
        r[0] += 1
        r[1] += bool(c["customer_replied"])
        r[2] += c["id"] in ids
    return sorted(([k, *v] for k, v in out.items()), key=lambda r: (-r[3], -r[2], -r[1]))


async def compute(brand=None):
    q = select(C, S.c.attempted_at).join(S, (S.c.tenant_id == C.c.tenant_id) & (S.c.awb == C.c.awb), isouter=True)
    if brand:
        q = q.where(C.c.brand == brand)
    cs = await rows(q)
    con = [c for c in cs if c["contacted_at"]]
    res = [c for c in con if c["status"] in ("resolved", "returned", "opted_out", "closed", "wrong_person")]
    saved = [c for c in con if any(o["kind"] in ("reattempt", "address", "prepaid") for o in c["outcome"] or []) and c["status"] != "returned"]
    mins = [(c["resolved_at"] - c["contacted_at"]) / 60 for c in res if c["resolved_at"]]
    fast = [c for c in con if c["attempted_at"] and c["contacted_at"] - c["attempted_at"] <= 1800]
    cost = (await one(select(func.coalesce(func.sum(llm_usage.c.inr), 0).label("n"))))["n"]
    pend = (await one(select(func.count().label("n")).select_from(W).where(W.c.state.in_(["queued", "pending"]))))["n"]
    ask = await one(select(func.count().label("n"), func.coalesce(func.sum(case((llm_usage.c.ok.is_(True), 1), else_=0)), 0).label("ok")).select_from(llm_usage))
    pct = lambda a, b: round(100 * len(a) / len(b), 1) if b else None
    return {"values": {"contacted": len(con), "replied": sum(bool(c["customer_replied"]) for c in con), "resolved": len(res), "rescued": len(saved),
                       "rescued_pct": pct(saved, con), "rescued_of_replied": pct(saved, [c for c in con if c["customer_replied"]]), "saved": f"{len(saved) * 150:,}–{len(saved) * 200:,}", "median_minutes": round(statistics.median(mins), 1) if mins else None, "within_30": pct(fast, con),
                       "needs_ops": sum(bool(c["needs_ops"]) for c in cs), "unconfirmed": pend, "llm_ok": f"{ask['ok']} of {ask['n']}" if ask["n"] and not brand else None,
                       "cost": round(cost / len(saved), 3) if saved and not brand else None}, "definitions": DEFS, "breakdown": {k: table(con, saved, k) for k in ("reason", "lang", "brand")}}
