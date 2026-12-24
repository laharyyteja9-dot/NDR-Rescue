"""TMS client: one shared rate limiter per key, retries, pagination, idempotent verified writes.

Only endpoints on the TMS docs page are used. Response shapes were checked against the live sandbox on
25 Dec 2026 with scripts/probe_tms.py; the readers stay tolerant in case fields move.
"""
import asyncio, logging, random, re, time
from collections import deque
import httpx
from .config import settings
from .security import digest

log = logging.getLogger("tms")
LIVE, BULK = 0, 1
# The pincode endpoint does not return a city, so a customer who moves would keep the old one.
# First three digits of the postal code for the ten pilot cities; other areas keep the city on record.
CITY = {"400": "Mumbai", "110": "Delhi", "560": "Bengaluru", "302": "Jaipur", "411": "Pune", "641": "Coimbatore",
        "226": "Lucknow", "500": "Hyderabad", "600": "Chennai", "800": "Patna"}


class TmsError(Exception):
    def __init__(self, msg, status=None, body=None):
        err = body.get("error") if isinstance(body, dict) else None
        self.code = err.get("code") if isinstance(err, dict) else None      # e.g. SUNDAY, NOT_SERVICEABLE
        super().__init__(f"{msg} {self.code}" if self.code else msg)
        self.status, self.body = status, body


class Unavailable(TmsError):
    """No definite answer: timeout, 5xx, or out of time. For a write, it MAY have happened."""


class Rejected(TmsError):
    """The TMS definitely said no (4xx)."""


class RateLimiter:
    """Sliding 60s window. Live chat goes first; bulk sync may never use the last `reserve` calls."""

    TRICKLE = 4

    def __init__(self, limit=None, reserve=None, window=60.0):
        self.limit = limit or settings.tms_rpm
        self.reserve = settings.tms_live_reserve if reserve is None else reserve
        self.window, self.calls, self.live_waiting, self.blocked_until = window, deque(), 0, 0.0
        self.last_live, self.bulk_calls = -1e9, deque()

    def _wait_time(self, prio):
        now = time.monotonic()
        while self.calls and self.calls[0] <= now - self.window:
            self.calls.popleft()
        if now < self.blocked_until:
            return self.blocked_until - now
        if prio == BULK and self.live_waiting:
            return 0.05
        if prio == BULK and now - self.last_live < self.window / 3:
            # Someone is chatting right now: sync slows to a trickle but never stops.
            while self.bulk_calls and self.bulk_calls[0] <= now - self.window:
                self.bulk_calls.popleft()
            if len(self.bulk_calls) >= self.TRICKLE:
                return max(0.01, min(self.last_live + self.window / 3, self.bulk_calls[0] + self.window) - now)
        cap = self.limit if prio == LIVE else max(1, self.limit - self.reserve)
        if len(self.calls) < cap:
            return 0
        return max(0.01, self.calls[len(self.calls) - cap] + self.window - now)

    async def acquire(self, prio, deadline=None):
        if prio == LIVE:
            self.live_waiting += 1
        try:
            while True:
                w = self._wait_time(prio)
                if w == 0:
                    now = time.monotonic()
                    self.calls.append(now)
                    if prio == LIVE:
                        self.last_live = now
                    else:
                        self.bulk_calls.append(now)
                    return
                if deadline is not None and time.monotonic() + w > deadline:
                    raise Unavailable("rate limit wait would pass the deadline")
                await asyncio.sleep(min(w, 0.5))
        finally:
            if prio == LIVE:
                self.live_waiting -= 1

    def penalise(self, seconds):
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)


class TmsClient:
    def __init__(self, key, http: httpx.AsyncClient, limiter=None):
        self._key, self.http, self.limiter = key, http, limiter or RateLimiter()
        self.pins: dict[str, dict] = {}

    async def _once(self, method, path, prio, deadline, idem=None, **kw):
        await self.limiter.acquire(prio, deadline)
        headers = {"Authorization": f"Bearer {self._key}"}
        if idem:
            headers["Idempotency-Key"] = idem
        timeout = settings.tms_timeout
        if deadline is not None:
            timeout = max(0.5, min(timeout, deadline - time.monotonic()))
        try:
            r = await self.http.request(method, settings.tms_base + path, headers=headers, timeout=timeout, **kw)
        except httpx.HTTPError as e:
            raise Unavailable(type(e).__name__) from None
        if r.status_code == 429:
            try:
                wait = float(r.headers.get("Retry-After", "5"))
            except ValueError:
                wait = 5.0
            self.limiter.penalise(min(max(wait, 0.05), 60))
            raise Unavailable("rate limited", 429)
        if r.status_code >= 500 or r.status_code == 408:
            raise Unavailable(f"HTTP {r.status_code}", r.status_code)
        try:
            body = r.json() if r.content else {}
        except ValueError:
            body = {}
            if r.status_code < 400:
                raise Unavailable("unreadable response", r.status_code)
        if r.status_code >= 400:
            raise Rejected(f"HTTP {r.status_code}", r.status_code, body)
        return body

    async def get(self, path, prio=LIVE, budget=25.0, **params):
        """Reads are always safe to retry."""
        deadline = time.monotonic() + budget
        attempt = 0
        while True:
            try:
                return await self._once("GET", path, prio, deadline, params=params or None)
            except Unavailable as e:
                attempt += 1
                pause = 0 if e.status == 429 else backoff(attempt)
                if attempt >= 10 or time.monotonic() + pause >= deadline:
                    raise
                await asyncio.sleep(pause)

    # ---- reads -------------------------------------------------------------------------------
    async def find_ndr(self, awb):
        """Direct lookup: GET /v1/ndr?awb=. One request, no pagination."""
        body = await self.get("/v1/ndr", awb=awb)
        found = [e for e in items_of(body) if e.get("awb") == awb]
        # Newest attempt first if the shipment failed more than once.
        found.sort(key=lambda e: (str(e.get("status", "")).lower() != "closed", e.get("attempt_no") or 0,
                                  str(e.get("attempted_at") or "")), reverse=True)
        return found[0] if found else None

    async def ndr_page(self, page, per_page=50, status="open"):
        body = await self.get("/v1/ndr", BULK, 600, status=status, page=page, per_page=per_page)
        return items_of(body), body.get("next_page"), -(-int(body.get("total") or 0) // per_page)

    async def shipment(self, awb, prio=LIVE, budget=15.0):
        return await self.get(f"/v1/shipments/{awb}", prio, budget)

    async def pincode(self, pin):
        """-> {"serviceable": True/False/None, "city": str|None}. None means the TMS could not tell us."""
        if pin in self.pins:
            return self.pins[pin]
        try:
            body = await self.get(f"/v1/pincodes/{pin}", budget=20)
            data = body.get("data") if isinstance(body.get("data"), dict) else body
            flag = data.get("serviceable", data.get("is_serviceable"))
            res = {"serviceable": flag if isinstance(flag, bool) else None, "city": data.get("city") or CITY.get(pin[:3])}
        except Rejected as e:
            if e.status in (401, 403):
                raise
            res = {"serviceable": False, "city": None}
        except Unavailable:
            return {"serviceable": None, "city": None}
        self.pins[pin] = res
        return res

    # ---- writes ------------------------------------------------------------------------------
    PATHS = {"reattempt": "reattempt", "address": "address", "prepaid": "payment-mode", "rto": "rto", "opt_out": "opt-out"}

    async def write(self, kind, awb, payload, key, budget=None, maybe_done=False, on_attempt=None):
        """Send one write so that it happens at most once. Returns how it was confirmed: 'response' or 'readback'.

        After any unclear result we must READ the shipment successfully before sending again. Every
        resend also carries the same Idempotency-Key, so there are two independent protections.
        """
        deadline = time.monotonic() + (budget or settings.write_deadline)
        attempt = 0
        while True:
            if maybe_done:
                # No successful read, no resend: this raises Unavailable and the write is queued instead.
                if shows(await self.shipment(awb, budget=max(0.1, deadline - time.monotonic())), kind, payload):
                    return "readback"
            attempt += 1
            if on_attempt:
                await on_attempt()
            err = None
            try:
                await self._once("POST", f"/v1/shipments/{awb}/{self.PATHS[kind]}", LIVE, deadline, idem=key, json=payload)
                return "response"
            except Unavailable as e:
                maybe_done = maybe_done or e.status != 429 and "deadline" not in str(e)
                err = e
            except Rejected as e:
                # e.g. 409 because our own earlier, unanswered attempt already went through
                if maybe_done or e.status == 409:
                    if shows(await self.shipment(awb, budget=10), kind, payload):
                        return "readback"
                raise
            pause = 0 if err.status == 429 else backoff(attempt)
            if time.monotonic() + pause >= deadline:
                raise err
            await asyncio.sleep(pause)


def backoff(attempt):
    return random.uniform(0.5, 1.0) * min(8.0, settings_backoff_base * 2 ** (attempt - 1))


settings_backoff_base = 0.5


def items_of(body):
    if isinstance(body, list):
        return [e for e in body if isinstance(e, dict)]
    for k in ("data", "items", "results", "ndrs", "ndr", "events"):
        if isinstance(body.get(k), list):
            return [e for e in body[k] if isinstance(e, dict)]
    return [body] if body.get("awb") else []


def _dicts(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _dicts(v)
    elif isinstance(o, list):
        for v in o:
            yield from _dicts(v)


def _flat(d):
    return " ".join(str(v).lower() for v in d.values() if isinstance(v, (str, int, float)) and not isinstance(v, bool))


def shows(body, kind, payload) -> bool:
    """Does the shipment prove this exact write landed? Unknown shapes return False (then we resend with the same key)."""
    for d in _dicts(body):
        flat = _flat(d)
        if kind == "reattempt" and payload["date"] in flat and payload["slot"] in flat:
            return True
        if kind == "address" and str(d.get("pincode")) == payload["pincode"] and \
                str(d.get("line1", "")).strip().lower() == payload["line1"].strip().lower():
            return True
        if kind == "prepaid" and str(d.get("payment_mode", "")).upper().startswith("PREPAID"):   # really PREPAID_PENDING until paid
            return True
        if kind == "rto" and re.search(r"\brto|return_to_origin", " ".join(
                str(d.get(k, "")) for k in ("status", "type", "event", "action", "state")).lower().replace("-", "_")):
            return True
        if kind == "opt_out" and (d.get("opted_out") is True or d.get("opt_out") is True or
                                  re.search(r"opt(ed)?[_-]?out", _flat({k: d[k] for k in ("status", "type", "event", "action") if k in d}))):
            return True
    return False


class Pool:
    """One client, and therefore one rate limiter, per TMS key."""

    def __init__(self):
        self.clients, self.http = {}, None

    def get(self, key) -> TmsClient:
        if self.http is None:
            self.http = httpx.AsyncClient()
        tid = digest("tenant", key)
        if tid not in self.clients:
            self.clients[tid] = TmsClient(key, self.http)
        return self.clients[tid]

    async def close(self):
        if self.http:
            await self.http.aclose()
        self.http, self.clients = None, {}


pool = Pool()
