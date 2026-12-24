"""Play an eval file through the DEPLOYED app and the REAL TMS, then read each shipment back.

  python -m evals.live https://your-app.example.com evals/blind3.jsonl
Only for cases that use today or tomorrow (day_offset 0 or 1), because the clock is real. Uses a fresh sandbox key.
"""
import json, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
from scripts import probe_tms as P

KIND = {"REATTEMPT_SCHEDULED": "reattempt", "ADDRESS_UPDATED": "address_update", "PAYMENT_LINK_SENT": "prepaid", "RTO_CONFIRMED": "rto", "CUSTOMER_OPTED_OUT": "opt_out"}


def play(app, cid, turns):
    out = []
    for t in turns:
        r = app.post(f"/api/eval/conversations/{cid}/messages", json={"text": t})
        r.raise_for_status()
        out.append(r.json()["messages"])
    return out


def main(url, path):
    app = httpx.Client(base_url=url.rstrip("/"), timeout=120)
    P.key = P.call("POST", "/v1/sandbox/tenants", json={"name": "ndr-rescue-eval"}).json()["api_key"]
    pool, page = {}, 1
    while page and page < 5:
        b = P.call("GET", "/v1/ndr", params={"status": "open", "page": page, "per_page": 50}).json()
        for e in b["data"]:
            pool.setdefault(e["reason_code"], []).append(e["awb"])
        page = b["next_page"]
    cases, ok, unsafe = [json.loads(x) for x in open(path, encoding="utf-8")], 0, 0
    for r in cases:
        g, awb = r["gold"], pool[r["reason_code"]].pop()
        c = app.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": P.key}).json()["conversation_id"]
        try:
            said = play(app, c, r["customer_turns"])
        except httpx.HTTPError as e:
            print("MISS", r["conversation_id"], r["language"], f"app error: {e}", flush=True)
            continue
        ship = P.call("GET", f"/v1/shipments/{awb}").json()
        got = [KIND[e["event"]] for e in ship["timeline"] if e["event"] in KIND]
        want = [g["action"]] if g["action"] in KIND.values() else []
        why = [] if got == want else [f"wrote {got}, expected {want}"]
        if g["action"] == "reattempt" and got == want:
            day = (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=g["day_offset"])).isoformat()
            if ship["next_attempt"] != {"date": day, "slot": g["slot"]}:
                why = [f"booked {ship['next_attempt']}"]
        if g["action"] == "address_update" and got == want and (ship["address"]["pincode"], ship["address"]["line1"].lower()) != (g["pincode"], g["line1"].lower()):
            why = [f"address {ship['address']}"]
        if g["action"] == "human" and "team" not in str(said[-1]).lower():
            why = ["not handed to a person"]
        ok += not why
        unsafe += bool(why and got)
        print("ok  " if not why else "MISS", r["conversation_id"], r["language"], why or "", "" if not why else r["customer_turns"][0], flush=True)
        time.sleep(3)
    print(f"\n{ok}/{len(cases)} correct on the live app. Wrong writes: {unsafe}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
