"""Final acceptance check: play a customer in four languages through the live hooks, then read the TMS.

  python -m scripts.live_check https://your-app.example.com
Uses a fresh sandbox key (or TMS_KEY if set). Never prints the key.
"""
import os, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
from app.tms import _dicts, items_of, shows
from scripts import probe_tms as P

EVENT = {"address": "ADDRESS_UPDATED", "reattempt": "REATTEMPT_SCHEDULED", "prepaid": "PAYMENT_LINK_SENT", "rto": "RTO_CONFIRMED", "opt_out": "CUSTOMER_OPTED_OUT"}
app = httpx.Client(base_url=sys.argv[1].rstrip("/"), timeout=120)


def main():
    P.key = os.getenv("TMS_KEY")
    if not P.key:
        b = P.call("POST", "/v1/sandbox/tenants", json={"name": "ndr-rescue-live-check"}).json()
        P.key = next(str(d[k]) for d in _dicts(b) for k in ("api_key", "key", "token", "tms_api_key") if d.get(k))
    ndrs = items_of(P.call("GET", "/v1/ndr", params={"status": "open", "page": 1, "per_page": 50}).json())

    def pick(reason):
        i = next(i for i, e in enumerate(ndrs) if e["reason_code"] == reason)
        return ndrs.pop(i)["awb"]
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    day += timedelta(days=day.weekday() == 6)
    dm = f"{day.day}/{day.month}/{day.year}"
    cases = [("English", "ADDRESS_ISSUE", ["Flat 12, Rose Villa, MG Road, near City Mall, pincode 560038", "Yes, correct"], "address", {"line1": "Flat 12, Rose Villa, MG Road", "pincode": "560038"}),
             ("Hinglish", "CUSTOMER_NOT_REACHABLE", [f"Haan chahiye, {dm} ko shaam mein aa jao", "haan sahi hai"], "reattempt", {"date": day.isoformat(), "slot": "evening"}),
             ("Hindi", "COD_NOT_READY", ["नकद नहीं था, ऑनलाइन भुगतान कर सकता हूँ?", "हाँ, सही है"], "prepaid", {}),
             ("Tamil", "CUSTOMER_REFUSED", ["இது என் ஆர்டர் இல்லை, கேன்சல் பண்ணுங்க", "ஆம், சரி"], "rto", {}),
             ("Hindi STOP", "CUSTOMER_NOT_REACHABLE", ["मुझे मैसेज मत भेजो"], "opt_out", {})]
    failed = 0
    for name, reason, turns, kind, want in cases:
        awb = pick(reason)
        r = app.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": P.key})
        r.raise_for_status()
        cid, last, slow = r.json()["conversation_id"], "", 0
        for x in turns + (["yes"] if kind != "opt_out" else ["hello"]):       # one extra message: must not write again
            t = time.time()
            m = app.post(f"/api/eval/conversations/{cid}/messages", json={"text": x}).json()["messages"]
            slow = max(slow, time.time() - t)
        ship = P.call("GET", f"/v1/shipments/{awb}").json()
        ok = shows(ship, kind, want)
        written = [e["event"] for e in ship["timeline"] if e["event"] in EVENT.values()]
        n, ok = len(written), ok and written == [EVENT[kind]]      # exactly this write, and no other
        failed += not ok
        print(f"{name:<11} {kind:<10} in TMS: {'yes' if ok else 'NO':<4} writes: {n}  slowest reply: {slow:.1f}s")
    print("\nFAILED" if failed else "\nAll good")
    return failed


if __name__ == "__main__":
    sys.exit(bool(main()))
