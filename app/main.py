import asyncio, contextlib, hmac, json, logging, time
from pathlib import Path
from fastapi import Body, Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from . import brands, engine as E, metrics, pii, voice, worker
from .clock import ts
from .config import settings
from .db import calls, conversations as C, engine as db_engine, events, init, messages, one, rows, shipments as S, tenants, writes
from .guard import promise_in
from .security import make_session, read_session
from .tms import Rejected, Unavailable, pool

pii.setup_logging()
log = logging.getLogger("app")
STATIC = Path(__file__).parent / "static"


@contextlib.asynccontextmanager
async def lifespan(_):
    pii.setup_logging()
    settings.check()
    await init()
    if settings.pilot_key:
        await E.tenant_for(settings.pilot_key, pilot=True)
    tasks = worker.launch() if settings.worker_enabled else []
    yield
    for x in tasks:
        x.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await pool.close()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(req: Request, nxt):
    r = await nxt(req)
    r.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                      "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:"})
    return r


@app.exception_handler(Unavailable)
async def _down(_, e):
    return JSONResponse({"error": "The TMS did not answer in time. Please try again."}, 503)


@app.exception_handler(Rejected)
async def _rejected(_, e):
    return JSONResponse({"error": "The TMS did not accept this key." if e.status in (401, 403) else "The TMS rejected the request."}, 401 if e.status in (401, 403) else 502)


@app.exception_handler(E.NotFound)
async def _missing(_, e):
    return JSONResponse({"error": "Not found"}, 404)


from fastapi.exceptions import RequestValidationError


@app.exception_handler(Exception)
async def _unexpected(_, e):
    log.error("unexpected %s", type(e).__name__)
    return JSONResponse({"error": "Something went wrong on our side. Please try again."}, 500)


@app.exception_handler(RequestValidationError)
async def _invalid(_, e):
    # The default handler echoes the request body, which could contain a TMS key.
    return JSONResponse({"error": "Invalid request", "fields": [".".join(map(str, x["loc"][1:])) for x in e.errors()]}, 422)


@app.get("/healthz")
async def healthz():
    async with db_engine().connect() as c:
        await c.execute(select(1))
    return {"ok": True}


# ------------------------------------------------------------------ test hooks
class StartBody(BaseModel):
    awb: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_-]+$")
    tms_api_key: str = Field(min_length=4, max_length=300, pattern=r"^[\x21-\x7e]+$")


class TextBody(BaseModel):
    text: str = Field(max_length=4000)


def hooks_on():
    if not settings.eval_hooks:
        raise HTTPException(404)


def wrap(texts):
    return [{"text": x} for x in texts]


@app.post("/api/eval/conversations", dependencies=[Depends(hooks_on)])
async def eval_start(b: StartBody):
    cid, texts = await E.start(b.tms_api_key, b.awb)
    return {"conversation_id": cid, "messages": wrap(texts)}


@app.post("/api/eval/conversations/{cid}/messages", dependencies=[Depends(hooks_on)])
async def eval_message(cid: str, b: TextBody):
    return {"messages": wrap(await E.handle(cid, b.text))}


class NdrBody(BaseModel):
    tms_api_key: str = Field(min_length=4, max_length=300, pattern=r"^[\x21-\x7e]+$")
    reason_code: str = Field(pattern=r"^[A-Z_]{3,40}$")
    language: str = Field(pattern=r"^[a-z]{2}$")
    customer_name: str = Field(min_length=1, max_length=60)


@app.post("/api/demo/ndr", dependencies=[Depends(hooks_on)])
async def demo_ndr(b: NdrBody):
    """Create a fresh failed delivery in the caller's own sandbox (POST /v1/sandbox/ndr)."""
    body = await pool.get(b.tms_api_key)._once("POST", "/v1/sandbox/ndr", 0, time.monotonic() + 20,
                                              json={"reason_code": b.reason_code, "language": b.language, "customer_name": b.customer_name})
    from .tms import _dicts
    return {"awb": next((d["awb"] for d in _dicts(body) if d.get("awb")), None)}


# ------------------------------------------------------------------ web chat (the conversation id is the secret link)
class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_id: str = Field(min_length=6, max_length=60)


QUICK = {"en": ["Yes", "Change it"], "hinglish": ["Haan", "Badalna hai"], "hi": ["हाँ", "बदलना है"], "ta": ["ஆம்", "மாற்ற வேண்டும்"]}


@app.get("/api/chat/{cid}")
async def chat_read(cid: str):
    c = await E.conv_by_id(cid)
    if not c:
        raise HTTPException(404)
    ms = await rows(messages.select().where(messages.c.conv_id == cid).order_by(messages.c.id))
    return {"brand": c["brand"], "closed": c["status"] == "opted_out", "quick": QUICK.get(c["lang"], []) if c["status"] == "confirming" and not c["takeover"] else [], "messages": [{"id": m["id"], "from": m["sender"], "text": m["text"], "at": m["created"]} for m in ms]}


@app.post("/api/chat/{cid}")
async def chat_send(cid: str, b: ChatBody):
    await E.handle(cid, b.text, b.client_id)
    return await chat_read(cid)


# ------------------------------------------------------------------ TMS webhook: only a hint, the poll is the truth
@app.post("/webhooks/tms/{secret}")
async def tms_webhook(secret: str, body: dict = Body(...)):
    if not settings.webhook_secret or not hmac.compare_digest(secret, settings.webhook_secret) or not settings.pilot_key:
        raise HTTPException(404)
    from .tms import _dicts
    awb = next((str(d["awb"]) for d in _dicts(body) if d.get("awb")), None)
    if awb and awb.replace("-", "").replace("_", "").isalnum():
        e = await pool.get(settings.pilot_key).find_ndr(awb)      # re-read it, never trust the payload
        if e:
            await E.save_ndr(await E.tenant_for(settings.pilot_key, pilot=True), e)
    return {"ok": True}


# ------------------------------------------------------------------ voice
@app.post("/voice/{call_id}/{stage}")
async def voice_step(call_id: str, stage: str, req: Request, x_twilio_signature: str = Header("")):
    form = {k: str(v) for k, v in (await req.form()).items()}
    if not settings.twilio_token or not voice.signed(f"{settings.public_url}/voice/{call_id}/{stage}", form, x_twilio_signature):
        raise HTTPException(403)
    if stage == "status":
        await voice.status(call_id, form.get("CallStatus", ""))
        return Response(status_code=204)
    return Response(await voice.step(call_id, stage, form.get("Digits", "")), media_type="application/xml")


# ------------------------------------------------------------------ ops console
_fails: dict[str, list[float]] = {}


def user(req: Request) -> str:
    u = read_session(req.cookies.get("ops"))
    if not u:
        raise HTTPException(401)
    if req.method != "GET" and "application/json" not in req.headers.get("content-type", ""):
        raise HTTPException(415)                  # a cross-site form cannot send JSON
    return u


@app.post("/login")
async def login(req: Request, username: str = Form(), password: str = Form()):
    ip = req.client.host if req.client else "?"
    recent = [x for x in _fails.get(ip, []) if x > time.time() - 300]
    if len(recent) >= 10:
        raise HTTPException(429, "Too many attempts. Wait five minutes.")
    accounts = [(settings.ops_user, settings.ops_password), ("judge", settings.judge_password)]
    good = any([bool(p) and hmac.compare_digest(username.encode(), n.encode()) & hmac.compare_digest(password.encode(), p.encode()) for n, p in accounts])
    if not good:
        _fails[ip] = recent + [time.time()]
        return RedirectResponse("/login?error=1", 303)
    r = RedirectResponse("/ops", 303)
    r.set_cookie("ops", make_session(username), max_age=12 * 3600, httponly=True, samesite="strict", secure=settings.env == "production")
    return r


@app.post("/logout")
async def logout():
    r = RedirectResponse("/login", 303)
    r.delete_cookie("ops")
    return r


@app.get("/api/ops/conversations")
async def ops_list(status: str = "", reason: str = "", lang: str = "", brand: str = "", q: str = "", offset: int = 0, _=Depends(user)):
    where = []
    if status == "needs_ops":
        where.append(C.c.needs_ops.is_(True))
    elif status == "takeover":
        where.append(C.c.takeover.is_(True))
    elif status == "replied":
        where.append(C.c.customer_replied.is_(True))
    elif status:
        where.append(C.c.status == status)
    for col, v in ((C.c.reason, reason), (C.c.lang, lang), (C.c.brand, brand)):
        if v:
            where.append(col == v)
    if q:
        where.append(C.c.awb.icontains(q[:60], autoescape=True))
    total = (await one(select(func.count().label("n")).select_from(C).where(*where)))["n"]
    items = await rows(select(C.c.id, C.c.awb, C.c.brand, C.c.reason, C.c.lang, C.c.status, C.c.takeover, C.c.needs_ops, C.c.ops_reason, C.c.updated, C.c.created, S.c.customer)
                       .join(S, (S.c.tenant_id == C.c.tenant_id) & (S.c.awb == C.c.awb), isouter=True).where(*where)
                       .order_by(C.c.needs_ops.desc(), C.c.updated.desc()).limit(50).offset(max(0, offset)))
    for i in items:
        i["customer"] = (i["customer"] or {}).get("name")
    return {"total": total, "items": items, "brands": [r["brand"] for r in await rows(select(S.c.brand).distinct().order_by(S.c.brand))]}


async def _conv(cid):
    c = await E.conv_by_id(cid)
    if not c:
        raise HTTPException(404)
    return c


@app.get("/api/ops/conversations/{cid}")
async def ops_one(cid: str, _=Depends(user)):
    c = await _conv(cid)
    ship = await E.ship_of(c)
    return {"can_call": voice.ready() and c["status"] in worker.LIVE + ["no_reply"], "conversation": {k: v for k, v in c.items() if k not in ("tenant_id", "phone_hash", "draft")},
            "shipment": {k: v for k, v in (ship or {}).items() if k != "tenant_id"},
            "messages": await rows(messages.select().where(messages.c.conv_id == cid).order_by(messages.c.id)),
            "timeline": await rows(select(events.c.id, events.c.type, events.c.actor, events.c.detail, events.c.created)
                                   .where(events.c.tenant_id == c["tenant_id"], events.c.awb == c["awb"]).order_by(events.c.id)),
            "writes": await rows(select(writes.c.kind, writes.c.payload, writes.c.state, writes.c.attempts, writes.c.last_error, writes.c.confirmed_via, writes.c.confirmed_at)
                                 .where(writes.c.tenant_id == c["tenant_id"], writes.c.awb == c["awb"]).order_by(writes.c.created))}


@app.post("/api/ops/conversations/{cid}/takeover")
async def ops_takeover(cid: str, on: bool = Body(embed=True), u=Depends(user)):
    async with E._locks[cid]:                     # waits for the bot's current turn to end
        c = await _conv(cid)
        if c["takeover"] == on:
            return {"ok": True}
        live = not on and c["status"] in worker.LIVE
        await E.patch(cid, takeover=on, takeover_by=u if on else None, reminder_due=None, escalate_due=ts() + settings.escalate_delay if live else None,
                      **({} if on else {"needs_ops": False, "ops_reason": None}))
        await E.add_event(c["tenant_id"], c["awb"], "human_took_over" if on else "released_to_bot", u, cid)
    return {"ok": True}


@app.post("/api/ops/conversations/{cid}/send")
async def ops_send(cid: str, text: str = Body(embed=True, min_length=1, max_length=2000), u=Depends(user)):
    async with E._locks[cid]:
        c = await _conv(cid)
        if not c["takeover"]:
            raise HTTPException(409, "Take over the conversation first.")
        if c["status"] == "opted_out":
            raise HTTPException(409, "This customer opted out. Nothing more can be sent.")
        if bad := promise_in(text):
            await E.add_event(c["tenant_id"], c["awb"], "message_blocked", u, cid, why="money promise", words=bad)
            raise HTTPException(422, f"Not sent: “{bad}” sounds like a promise about money, which brands do not allow.")
        if not await E.say(c, text, sender="agent"):
            raise HTTPException(409, "This customer opted out. Nothing more can be sent.")
    return {"ok": True}


@app.post("/api/ops/conversations/{cid}/done")
async def ops_done(cid: str, note: str = Body("", embed=True, max_length=500), u=Depends(user)):
    async with E._locks[cid]:
        c = await _conv(cid)
        await E.patch(cid, needs_ops=False, ops_reason=None)
        await E.add_event(c["tenant_id"], c["awb"], "ops_marked_done", u, cid, note=note)
    return {"ok": True}


@app.post("/api/ops/conversations/{cid}/call")
async def ops_call(cid: str, _: dict = Body(default={}), u=Depends(user)):
    c = await _conv(cid)
    if not voice.ready():
        raise HTTPException(409, "Voice is not set up on this server.")
    if not (await brands.get(c["brand"]))["voice_calls"]:
        raise HTTPException(409, "This brand has voice calls switched off.")
    r = await voice.place_call(c)
    if r != "called":
        raise HTTPException(409, "Calls are allowed from 9 am to 9 pm IST." if r == "wait" else "Not called: opted out, already called, or the provider refused.")
    return {"ok": True}


@app.get("/api/ops/metrics")
async def ops_metrics(brand: str = "", _=Depends(user)):
    sync = await rows(select(tenants.c.last_sync, tenants.c.sync_error).where(tenants.c.is_pilot.is_(True)))
    return {**await metrics.compute(brand or None), "sync": sync, "voice": voice.ready()}


@app.get("/api/ops/brands")
async def ops_brands(u=Depends(user)):
    names = {r["brand"] for r in await rows(select(S.c.brand).distinct())} | set(await brands.all_saved())
    return {"brands": {n: await brands.get(n) for n in sorted(names)}, "actions": brands.ACTIONS, "languages": brands.LANGS, "tones": brands.TONES, "read_only": u == "judge"}


@app.put("/api/ops/brands/{brand}")
async def ops_brand_save(brand: str, cfg: dict = Body(...), u=Depends(user)):
    if u == "judge":
        raise HTTPException(403, "The judge login can view brand rules but not change them.")
    try:
        return await brands.save(brand[:80], cfg, u)
    except ValueError as e:
        raise HTTPException(422, str(e))


# ------------------------------------------------------------------ pages
@app.get("/")
async def home():
    return FileResponse(STATIC / ("demo.html" if settings.eval_hooks else "login.html"))


@app.get("/login")
async def login_page():
    return FileResponse(STATIC / "login.html")


@app.get("/ops")
async def ops_page(req: Request):
    return FileResponse(STATIC / "ops.html") if read_session(req.cookies.get("ops")) else RedirectResponse("/login")


@app.get("/chat/{cid}")
async def chat_page(cid: str):
    return FileResponse(STATIC / "chat.html")


@app.get("/static/app.css")
async def css():
    return FileResponse(STATIC / "app.css")
