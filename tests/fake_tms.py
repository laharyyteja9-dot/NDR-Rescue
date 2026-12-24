"""A fake TMS built from the public docs page, with faults on demand.

The live response shapes are not documented, so bodies here are our assumption. scripts/probe_tms.py checks them.
"""
import asyncio, json, random
from collections import defaultdict
from datetime import date, timedelta
import httpx
from app.clock import now_ist

SERVED = {"400011": "Mumbai", "560038": "Bengaluru", "400021": "Mumbai", "411021": "Pune", "110016": "Delhi", "226010": "Lucknow", "500032": "Hyderabad", "600020": "Chennai", "641012": "Coimbatore",
          "800012": "Patna", "302017": "Jaipur"}


class FakeTms:
    def __init__(self, dedupe=True):
        self.ndrs, self.ships, self.seen, self.effects = {}, {}, {}, defaultdict(list)
        self.faults, self.log, self.dedupe, self.random_500, self.keys = [], [], dedupe, 0.0, {"key-a", "key-b"}
        self.rng = random.Random(7)

    def add(self, awb, reason="CUSTOMER_NOT_REACHABLE", lang="en", remark="", brand="Plum", phone=None, city="Mumbai", **kw):
        self.ndrs[awb] = {"ndr_id": "N" + awb, "awb": awb, "brand": brand, "reason_code": reason, "courier_remark": remark, "attempt_no": 1, "attempted_at": "2026-12-14T02:00:00.000Z",
                          "payment_mode": "COD", "cod_amount": 499, "customer": {"name": "Nisha Menon", "phone": phone or f"9{abs(hash(awb)) % 10**9:09d}", "preferred_language": lang},
                          "address": {"line1": "77, Lotus Street", "city": city, "pincode": "400011"}, "items": [{"sku": "S1", "name": "Kurta", "qty": 1}], "status": "open", **kw}
        self.ships[awb] = {"awb": awb, "status": "ndr", "payment_mode": "COD", "address": dict(self.ndrs[awb]["address"]), "timeline": []}
        return awb

    def fail_next(self, *kinds, on="POST"):
        """Kinds: 500, 429, timeout (not applied), lost (applied, response never arrives), lost500 (applied, then 500)."""
        self.faults += [(on, k) for k in kinds]

    def _fault(self, method):
        for i, (m, k) in enumerate(self.faults):
            if m == method:
                return self.faults.pop(i)[1]
        return "500" if self.rng.random() < self.random_500 else None

    async def __call__(self, req: httpx.Request):
        await asyncio.sleep(0)
        self.log.append((req.method, req.url.path, req.headers.get("Idempotency-Key")))
        if req.headers.get("Authorization", "").removeprefix("Bearer ") not in self.keys:
            return httpx.Response(401, json={"error": "unauthorized"})
        f = self._fault(req.method)
        if f == "429":
            return httpx.Response(429, headers={"Retry-After": "0.05"}, json={})
        if f == "500":
            return httpx.Response(500, json={})
        if f == "timeout":
            raise httpx.ReadTimeout("t")
        r = self.route(req)
        if f == "lost":
            raise httpx.ReadTimeout("t")
        return httpx.Response(500, json={}) if f == "lost500" else r

    def route(self, req):
        p, q = req.url.path.split("/")[2:], req.url.params
        if req.method == "GET" and p == ["ndr"]:
            items = [n for n in self.ndrs.values() if (not q.get("awb") or n["awb"] == q["awb"]) and (not q.get("status") or n["status"] == q["status"])]
            page, per = int(q.get("page", 1)), int(q.get("per_page", 50))
            return httpx.Response(200, json={"data": items[(page - 1) * per: page * per], "next_page": page + 1 if page * per < len(items) else None})
        if req.method == "GET" and p[0] == "pincodes":
            return httpx.Response(200, json={"pincode": p[1], "serviceable": p[1] in SERVED, "city": SERVED.get(p[1])})
        s = self.ships.get(p[1]) if p[0] == "shipments" else None
        if not s:
            return httpx.Response(404, json={})
        if req.method == "GET":
            return httpx.Response(200, json=s)
        key, body, kind = req.headers.get("Idempotency-Key"), json.loads(req.content or b"{}"), p[2]
        if self.dedupe and key and key in self.seen:
            return httpx.Response(200, json=self.seen[key])
        if kind == "reattempt":
            d, t = date.fromisoformat(body["date"]), now_ist().date()
            if not t <= d <= t + timedelta(days=3) or d.weekday() == 6 or body["slot"] not in ("morning", "afternoon", "evening"):
                return httpx.Response(422, json={"error": "invalid slot"})
            s["status"] = "reattempt_scheduled"
        elif kind == "address":
            if body["pincode"] not in SERVED:
                return httpx.Response(422, json={"error": "pincode"})
            s["address"] = body
        elif kind == "payment-mode":
            s["payment_mode"] = body["mode"]
        elif kind == "rto":
            s["status"] = "rto"
        elif kind == "opt-out":
            s["opted_out"] = True
        s["timeline"].append({"type": kind, **body})
        self.effects[p[1]].append((kind, body))
        if key:
            self.seen[key] = {"ok": True}
        return httpx.Response(200, json={"ok": True})
