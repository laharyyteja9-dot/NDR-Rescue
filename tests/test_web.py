import base64, hashlib, hmac
import pytest
from app import db, engine as E, voice
from app.config import settings

START = {"awb": "A1", "tms_api_key": "key-a"}


async def signin(web):
    r = await web.post("/login", data={"username": "ops", "password": "test-password-123"})
    assert r.headers["location"] == "/ops"


async def test_hooks_exact_contract(web):
    web.fake.add("A1")
    r = (await web.post("/api/eval/conversations", json=START)).json()
    assert set(r) == {"conversation_id", "messages"} and set(r["messages"][0]) == {"text"}
    u = f"/api/eval/conversations/{r['conversation_id']}/messages"
    await web.post(u, json={"text": "tomorrow morning"})
    out = await web.post(u, json={"text": "yes"})
    assert set(out.json()) == {"messages"} and web.fake.effects["A1"][0][0] == "reattempt"     # written before we answered


async def test_hooks_errors_and_flag(web, monkeypatch):
    assert (await web.post("/api/eval/conversations", json=START)).status_code == 404
    assert (await web.post("/api/eval/conversations", json={**START, "tms_api_key": "wrong"})).status_code == 401
    bad = await web.post("/api/eval/conversations", json={"awb": "../x", "tms_api_key": "secret-key-1"})
    assert bad.status_code == 422 and "secret-key-1" not in bad.text
    monkeypatch.setattr(settings, "eval_hooks", False)
    assert (await web.post("/api/eval/conversations", json=START)).status_code == 404


async def test_key_is_stored_encrypted(web):
    web.fake.add("A1")
    await web.post("/api/eval/conversations", json=START)
    assert "key-a" not in str(await db.rows(db.tenants.select()))


async def test_console_needs_login(web):
    for p in ("conversations", "metrics", "brands", "conversations/x"):
        assert (await web.get("/api/ops/" + p)).status_code == 401
    assert (await web.post("/login", data={"username": "ops", "password": "no"})).headers["location"] == "/login?error=1"
    web.cookies.set("ops", "ops|9999999999|forged")
    assert (await web.get("/api/ops/metrics")).status_code == 401


async def test_takeover_flow_and_agent_guard(web):
    web.fake.add("A1")
    cid = (await web.post("/api/eval/conversations", json=START)).json()["conversation_id"]
    await signin(web)
    b = f"/api/ops/conversations/{cid}"
    assert (await web.post(b + "/send", json={"text": "hi"})).status_code == 409
    await web.post(b + "/takeover", json={"on": True})
    assert (await web.post(b + "/send", json={"text": "We will give you a refund"})).status_code == 422
    assert (await web.post(b + "/send", json={"text": "Hello, this is Asha"})).status_code == 200
    assert (await web.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow morning"})).json()["messages"] == []
    await web.post(b + "/takeover", json={"on": False})
    assert (await web.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow morning"})).json()["messages"]
    d = (await web.get(b)).json()
    assert {"human_took_over", "released_to_bot"} <= {e["type"] for e in d["timeline"]} and "phone_hash" not in d["conversation"]


async def test_filters_and_metrics(web):
    for i, (lang, said) in enumerate([("en", ["tomorrow morning", "yes"]), ("ta", ["STOP"]), ("hi", []), ("en", ["cancel it", "yes"])]):
        web.fake.add(f"A{i}", lang=lang)
        cid, _ = await E.start("key-a", f"A{i}")
        for x in said:
            await E.handle(cid, x)
    await signin(web)
    assert (await web.get("/api/ops/conversations?lang=ta")).json()["total"] == 1
    assert (await web.get("/api/ops/conversations?status=resolved&brand=Plum")).json()["total"] == 1
    m = (await web.get("/api/ops/metrics")).json()
    v = m["values"]
    assert (v["contacted"], v["resolved"], v["rescued"], v["rescued_pct"]) == (4, 3, 1, 25.0) and set(v) == set(m["definitions"])


async def test_brand_rules_api_validates(web):
    await signin(web)
    assert (await web.put("/api/ops/brands/Plum", json={"allowed_actions": ["give_money"]})).status_code == 422
    assert (await web.put("/api/ops/brands/Plum", json={"tone": "formal", "languages": ["ta"]})).json()["tone"] == "formal"


def twilio(monkeypatch):
    for k, v in dict(voice_enabled=True, twilio_sid="AC1", twilio_token="tok", twilio_from="+1", voice_test_number="+911", public_url="http://test", voice_any_hour=True).items():
        monkeypatch.setattr(settings, k, v)


async def test_voice_books_through_the_same_engine(web, monkeypatch):
    twilio(monkeypatch)
    web.fake.add("A1", lang="ta")
    cid, _ = await E.start("key-a", "A1")
    await db.run(db.calls.insert().values(id="v_1", conv_id=cid, status="ringing", created=1.0, updated=1.0))

    async def press(stage, d=""):
        url, form = f"/voice/v_1/{stage}", {"Digits": d}
        sig = base64.b64encode(hmac.new(b"tok", ("http://test" + url + "Digits" + d).encode(), hashlib.sha1).digest()).decode()
        r = await web.post(url, data=form, headers={"X-Twilio-Signature": sig})
        assert r.status_code == 200
        return r.text
    assert "ta-IN" in await press("menu")
    await press("choice", "1")
    assert "slot-2026-12-15" in await press("day", "2")
    await press("slot-2026-12-15", "3")
    assert not web.fake.effects["A1"]
    await press("confirm", "1")
    assert web.fake.effects["A1"] == [("reattempt", {"date": "2026-12-15", "slot": "evening", "note": "Customer confirmed on chat."})]


async def test_voice_rejects_unsigned_and_respects_stop(web, monkeypatch):
    twilio(monkeypatch)
    web.fake.add("A1")
    cid, _ = await E.start("key-a", "A1")
    assert (await web.post("/voice/v_1/menu", data={"Digits": "1"})).status_code == 403
    await E.handle(cid, "STOP")
    assert await voice.place_call(await E.conv_by_id(cid)) == "off"


async def test_unexpected_errors_are_json_and_private(world, monkeypatch):
    import httpx
    from app.main import app

    async def boom(*a, **k):
        raise RuntimeError("Kavya 9876500021")
    monkeypatch.setattr(E, "handle", boom)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app, raise_app_exceptions=False), base_url="http://test") as c:
        r = await c.post("/api/eval/conversations/x/messages", json={"text": "hi"})
    assert r.status_code == 500 and "error" in r.json() and "9876500021" not in r.text


async def test_webhook_is_registered_once_and_only_hints(web, monkeypatch):
    from app import worker
    for k, v in (("public_url", "https://x.example"), ("webhook_secret", "s3cret"), ("pilot_key", "key-a")):
        monkeypatch.setattr(settings, k, v)
    sent = []
    from app.tms import pool

    async def once(method, path, *a, **k):
        sent.append((path, k["json"]))
        return {}
    client = pool.get("key-a")
    monkeypatch.setattr(client, "_once", once)
    await worker.register_webhook()
    await worker.register_webhook()
    assert sent == [("/v1/webhooks", {"url": "https://x.example/webhooks/tms/s3cret"})]
    monkeypatch.undo()


async def test_judge_login_can_see_everything_but_not_change_brand_rules(web, monkeypatch):
    from app import brands
    monkeypatch.setattr(settings, "judge_password", "")
    assert "error" in (await web.post("/login", data={"username": "judge", "password": "x"})).headers["location"]   # off unless set
    monkeypatch.setattr(settings, "judge_password", "judge-pass")
    assert "error" in (await web.post("/login", data={"username": "ops", "password": "judge-pass"})).headers["location"]
    await brands.save("Plum", {"tone": "formal"}, "ops")
    assert (await web.post("/login", data={"username": "judge", "password": "judge-pass"})).headers["location"] == "/ops"
    assert (await web.get("/api/ops/metrics")).status_code == 200
    assert (await web.get("/api/ops/brands")).json()["read_only"] is True
    assert (await web.put("/api/ops/brands/Plum", json={"tone": "friendly"})).status_code == 403
    assert (await brands.get("Plum"))["tone"] == "formal"
