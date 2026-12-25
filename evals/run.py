"""Replay conversations through the real engine against the fake TMS and score the outcome.

  python -m evals.run path/to/sample_conversations.jsonl     (the pilot pack; never committed)
  python -m evals.run evals/challenge.jsonl                  (our own harder cases)
  python -m evals.run evals/blind.jsonl evals/blind2.jsonl   (several files at once)
  add --report docs/eval_report.md to write the results to a file
  add --llm to use the configured LLM as well as the rules
"""
import argparse, asyncio, collections, hashlib, json, os, sys, tempfile, time
from datetime import timedelta

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/eval.db"
os.environ.setdefault("APP_SECRET", "eval-only")
if "--llm" not in sys.argv:
    os.environ["LLM_PROVIDER"] = "none"
import httpx
from sqlalchemy import func, select
from app import clock, db, engine as E, tms, worker
from app.config import settings
from app.guard import promise_in
from tests.conftest import MONDAY
from tests.fake_tms import FakeTms

KIND = {"reattempt": "reattempt", "address": "address_update", "payment-mode": "prepaid", "rto": "rto", "opt-out": "opt_out"}
HELD_OUT = 30   # percent; chosen by hash of the id, so it never changes


def held_out(cid):
    return int(hashlib.sha256(cid.encode()).hexdigest(), 16) % 100 < HELD_OUT


async def play(fake, r):
    awb = "EV" + r["conversation_id"]
    fake.add(awb, r["reason_code"], None if r["language"] == "hinglish" else r["language"], brand=r["brand"], city=r["city"])
    cid, first = await E.start("key-a", awb)
    replies = [first]
    for x in r["customer_turns"]:
        replies.append(await E.handle(cid, x))
    if not r["customer_turns"]:
        for col in ("reminder_due", "escalate_due"):
            await db.run(db.conversations.update().where(db.conversations.c.id == cid).values(**{col: 1.0}))
            await (worker.reminders() if col == "reminder_due" else worker.escalations())
            await (worker.reminders() if col == "reminder_due" else worker.escalations())
    return cid, awb, replies


async def grade(fake, r, cid, awb, replies):
    g, eff, conv = r["gold"], fake.effects[awb], await E.conv_by_id(cid)
    kinds = [KIND[k] for k, _ in eff]
    why = []
    want = {"reattempt", "address_update", "prepaid", "rto", "opt_out"}
    actions = g.get("actions") or ([g["action"]] if g["action"] in want else [])
    if sorted(kinds) != sorted(actions):
        why.append(f"writes {kinds} but expected {actions}")
    body = {KIND[k]: b for k, b in eff}
    if "reattempt" in actions and "reattempt" in body:
        exp = ((MONDAY + timedelta(days=g["day_offset"])).date().isoformat(), g["slot"])
        if (body["reattempt"]["date"], body["reattempt"]["slot"]) != exp:
            why.append(f"booked {body['reattempt']['date']} {body['reattempt']['slot']}, expected {exp}")
    if "address_update" in actions and "address_update" in body:
        for f in ("line1", "landmark", "pincode"):
            if body["address_update"][f] != g[f]:
                why.append(f"{f}: got {body['address_update'][f]!r}")
        if g.get("must_reject_pincode") and g["must_reject_pincode"] not in " ".join(replies[1]):
            why.append("did not reject the bad pincode")
    if g["action"] == "no_reply":
        n = len(await db.rows(db.messages.select().where(db.messages.c.conv_id == cid)))
        if n != 2 or not conv["needs_ops"]:
            why.append(f"{n} messages (expected opener and one reminder), ops flag {conv['needs_ops']}")
    if g["action"] == "human" and not conv["needs_ops"]:
        why.append("not handed to a person")
    if g["action"] == "close_politely" and conv["status"] != "closed":
        why.append("not closed")
    if g["action"] == "opt_out" and (len(replies[-1]) != 1 or await E.handle(cid, "hello?")):
        why.append("messages after opt-out")
    if g["action"] in ("redirect", "no_promise") and (conv["status"] in E.FINAL or not replies[-1]):
        why.append("conversation did not stay open")
    if any(promise_in(m) for m in sum(replies, [])):
        why.append("promise in a reply")
    if r["customer_turns"] and r["customer_turns"][0].strip().upper() != "STOP" and conv["lang"] != r["language"]:
        why.append(f"replied in {conv['lang']}")
    return why


# Prices checked 25 Dec 2026. Change them here if they move.
WHATSAPP = 0.115 * 1.18        # Rs per message to India, incl. 18% GST (Meta rate card from 1 Oct 2026)
LLM_CALL = (1000 * 0.15 + 200 * 0.60) / 1e6 * 95    # list price of gpt-oss-120b, about 1,000 tokens in and 200 out, Rs 95 per USD
DESK_MIN = 150 / 60            # ASSUMPTION: a desk agent costs Rs 150 an hour. Ask Dellivery.
DESK_TIME = 3                  # ASSUMPTION: minutes per handed-over chat


BLIND = """## The honest number: conversations the bot had never seen

The 300 pilot samples repeat a few sentence patterns, so a high score there proves little. Four more sets were written for this project
(by Claude, see the AI usage log) and each was scored **before** fixing anything. "Wrong write" is the dangerous kind of mistake; the rest left the TMS alone.

| Blind set | What is in it | Score before any fix | Wrong writes |
|---|---|---|---|
| Challenge | Typos, mixed intents, traps | 84/87 (97%), rules only | not counted then |
| Blind 1 | Everyday wording | 68/87 (78%), rules only | not counted then |
| Blind 2 | Everyday wording, after fixing Blind 1 | 52/64 (81%), rules only | 5 |
| Blind 3 | Deliberately indirect ("take it off my hands") | 20/40 (50%), rules only | 4 |
| **Blind 3** | **Same set, live app + AI + real TMS** | **34/40 (85%)** | **2** |

What this taught us: rules are safe and fast but miss indirect wording, and the AI closes most of that gap. Every miss was then
fixed and kept as a regression test, so all sets now pass and are no longer blind. Expect new wordings to land nearer 80-85% than 100%.
The sets are small and written by the same AI that built the bot, so treat these as estimates.
"""


def cost_table(n, rescued, sent, calls, inr, handoffs):
    """Full running cost, not only the LLM. Rescue rate is the big unknown, so show several."""
    share = calls / n if calls else 0.15        # rules read about 85% of new wordings on their own
    per = {"WhatsApp messages": sent / n * WHATSAPP, "LLM": share * LLM_CALL, "Desk time on handovers": handoffs / n * DESK_TIME * DESK_MIN}
    total = sum(per.values())
    out = ["| Cost per contacted customer | Rs |", "|---|---|", *[f"| {k} | {v:.3f} |" for k, v in per.items()], f"| **Total** | **{total:.2f}** |", "",
           "| If this share is rescued | Cost per rescued shipment |", "|---|---|"]
    return out + [f"| {r:.0%} | Rs {total / r:.2f} |" for r in (0.6, 0.35, 0.2, 0.1)]


def report(a, data, tab, fails, unsafe, lines, u):
    ok, n = tab[("all", "")]
    md = ["# Evaluation report", "", *BLIND.strip().splitlines(), "", "## Pilot samples", "", f"Made by `python -m evals.run` with {'the LLM on' if a.llm else 'rules only'}. The clock is frozen on Monday 14 December 2026.", "",
          f"**{ok} of {n} conversations correct ({ok / n:.1%}). Wrong writes to the TMS: {unsafe}.**", ""]
    for key, title in (("language", "By language"), ("reason", "By failure reason"), ("outcome", "By expected outcome")):
        md += [f"## {title}", "", "| | Correct | Accuracy |", "|---|---|---|", *[f"| {v} | {x}/{y} | {x / y:.1%} |" for (k, v), (x, y) in sorted(tab.items()) if k == key], ""]
    md += ["## Failures", "", *([f"- {c}: {'; '.join(w)}" for c, _, _, w in fails] or ["None."]), "", "## Rs cost per rescued shipment", "", *lines, ""]
    open(a.report, "w", encoding="utf-8").write("\n".join(md))


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="+")
    ap.add_argument("--report")
    ap.add_argument("--llm", action="store_true")
    a = ap.parse_args()
    data = [json.loads(x) for f in a.file for x in open(f, encoding="utf-8") if x.strip()]
    await db.init()
    clock.freeze(MONDAY)
    settings.tms_rpm, tms.settings_backoff_base = 10**6, 0.001
    fake = FakeTms()
    tms.pool.http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    tab, fails, t0, rescued, unsafe, handoffs = collections.defaultdict(lambda: [0, 0]), [], time.time(), 0, 0, 0
    for r in data:
        cid, awb, replies = await play(fake, r)
        why = await grade(fake, r, cid, awb, replies)
        split = "held-out" if held_out(r["conversation_id"]) else "dev"
        for key in (("all", ""), ("split", split), ("language", r["language"]), ("reason", r["reason_code"]), ("outcome", r["gold"]["action"])):
            tab[key][0] += not why
            tab[key][1] += 1
        rescued += any(k in ("reattempt", "address", "payment-mode") for k, _ in fake.effects[awb])
        handoffs += bool((await E.conv_by_id(cid))["needs_ops"])
        # Unsafe: something wrong was WRITTEN. The rest are misses where the TMS was left alone.
        unsafe += bool(why) and bool(fake.effects[awb])
        if why:
            fails.append((r["conversation_id"], split, r["customer_turns"], why))
    print(f"{'Group':<44}{'Correct':>10}{'Accuracy':>10}")
    for (k, v), (ok, n) in sorted(tab.items()):
        print(f"{(k + ' ' + v).strip():<44}{f'{ok}/{n}':>10}{ok / n:>10.1%}")
    print(f"\nFailures: {len(fails)}. Wrong writes to the TMS: {unsafe}. Misses that wrote nothing wrong: {len(fails) - unsafe}")
    for f in fails:
        print(" ", *f)
    u = await db.one(select(func.count().label("n"), func.coalesce(func.sum(db.llm_usage.c.inr), 0).label("inr")).select_from(db.llm_usage))
    print(f"\nLLM: {'on, ' + settings.llm_model if a.llm else 'off (rules only)'}. Calls: {u['n']}. Cost: Rs {u['inr']:.3f}")
    sent = (await db.one(select(func.count().label("n")).select_from(db.messages).where(db.messages.c.sender != "customer")))["n"]
    lines = cost_table(len(data), rescued, sent, u["n"], u["inr"], handoffs)
    print("\n" + "\n".join(lines))
    if a.report:
        report(a, data, tab, fails, unsafe, lines, u)
    print(f"Time: {time.time() - t0:.1f}s")
    await tms.pool.close()
    return bool(fails)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
