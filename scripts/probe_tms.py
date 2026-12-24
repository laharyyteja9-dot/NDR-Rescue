"""Learn how the real TMS behaves. Creates its own sandbox key, prints field names and types, never values or keys.

  python -m scripts.probe_tms          uses about 25 requests, so it takes a minute or two
"""
import json, os, sys, time, uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx

BASE = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
http, key = httpx.Client(base_url=BASE, timeout=20), None


def call(method, path, **kw):
    headers = kw.pop("headers", {})
    if key:
        headers["Authorization"] = f"Bearer {key}"
    for n in range(12):
        try:
            r = http.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as e:
            print(f"    ({type(e).__name__} on {method} {path}, trying again)")
            continue
        if r.status_code == 429:
            time.sleep(float(r.headers.get("Retry-After", 5)))
        elif r.status_code >= 500:
            print(f"    (HTTP {r.status_code} on {method} {path}, trying again)")
            time.sleep(1)
        else:
            return r
    sys.exit("The TMS did not answer after 12 tries.")


def shape(o, depth=0):
    if isinstance(o, dict):
        return {k: shape(v, depth + 1) for k, v in o.items()} if depth < 5 else "object"
    if isinstance(o, list):
        return [shape(o[0], depth + 1), f"x{len(o)}"] if o else []
    return type(o).__name__


def show(title, r, enums=("status", "type", "event", "action", "payment_mode", "serviceable", "opted_out", "error", "message", "code")):
    try:
        body = r.json()
    except ValueError:
        body = {}
    found = {}

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in enums and isinstance(v, (str, bool)):
                    found.setdefault(k, set()).add(str(v)[:120])
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(body)
    print(f"\n## {title}: HTTP {r.status_code}\n{json.dumps(shape(body), ensure_ascii=False)}")
    if found:
        print("values:", {k: sorted(v)[:12] for k, v in found.items()})
    return body


def main():
    global key
    from app.tms import _dicts, items_of, shows
    r = call("POST", "/v1/sandbox/tenants", json={"name": "ndr-rescue-probe"})
    body = show("Create key", r)
    key = next((str(d[k]) for d in _dicts(body) for k in ("api_key", "key", "token", "tms_api_key") if d.get(k)), None)
    if not key:
        sys.exit("Could not find the key field. Look at the shape above and update this script.")
    page = show("NDR list", call("GET", "/v1/ndr", params={"status": "open", "page": 1, "per_page": 50}))
    awbs = [e["awb"] for e in items_of(page)]
    show("NDR by AWB", call("GET", "/v1/ndr", params={"awb": awbs[0]}))
    show("Shipment before", call("GET", f"/v1/shipments/{awbs[0]}"))
    show("Good pincode", call("GET", "/v1/pincodes/560038"))
    show("Bad pincode", call("GET", "/v1/pincodes/999999"))
    d = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    d += timedelta(days=d.weekday() == 6)
    sunday = d + timedelta(days=(6 - d.weekday()) % 7)
    body = {"date": d.isoformat(), "slot": "morning", "note": "probe"}
    idem = {"Idempotency-Key": str(uuid.uuid4())}
    checks = [("Re-attempt", awbs[0], "reattempt", body, idem), ("Same key again", awbs[0], "reattempt", body, idem),
              ("Second booking, new key", awbs[0], "reattempt", {**body, "slot": "evening"}, {"Idempotency-Key": str(uuid.uuid4())}),
              ("Sunday", awbs[1], "reattempt", {**body, "date": sunday.isoformat()}, {}), ("Bad pincode address", awbs[1], "address", {"line1": "1 Test Road", "landmark": "Test", "city": "Pune", "pincode": "999999"}, {}),
              ("Address", awbs[2], "address", {"line1": "1 Test Road", "landmark": "Test", "city": "Bengaluru", "pincode": "560038"}, {"Idempotency-Key": str(uuid.uuid4())}),
              ("Prepaid", awbs[3], "payment-mode", {"mode": "prepaid"}, {"Idempotency-Key": str(uuid.uuid4())}), ("Return", awbs[4], "rto", {"reason": "probe"}, {"Idempotency-Key": str(uuid.uuid4())}),
              ("Opt out", awbs[5], "opt-out", {}, {"Idempotency-Key": str(uuid.uuid4())})]
    for title, awb, path, b, h in checks:
        show(title, call("POST", f"/v1/shipments/{awb}/{path}", json=b, headers=dict(h)))
    print("\n# Can our read-back recognise each write?")
    for kind, awb, p in (("reattempt", awbs[0], body), ("address", awbs[2], checks[5][3]), ("prepaid", awbs[3], {}), ("rto", awbs[4], {}), ("opt_out", awbs[5], {})):
        s = show(f"Shipment after {kind}", call("GET", f"/v1/shipments/{awb}"))
        print(">>", kind, "OK" if shows(s, kind, p) else "NOT RECOGNISED: adjust app/tms.py shows()")
    s = call("GET", f"/v1/shipments/{awbs[6]}").json()
    print(">> untouched shipment shows a write:", [k for k, p in (("reattempt", body), ("prepaid", {}), ("rto", {}), ("opt_out", {})) if shows(s, k, p)] or "none, good")
    show("Sandbox NDR", call("POST", "/v1/sandbox/ndr", json={"reason_code": "COD_NOT_READY", "language": "ta", "customer_name": "Probe"}))


if __name__ == "__main__":
    main()
