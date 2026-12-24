import os
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:////tmp/ndr_test.db")
os.environ.update(EVAL_HOOKS_ENABLED="true", OPS_PASSWORD="test-password-123", APP_SECRET="test-secret-123456", WORKER_ENABLED="false", LLM_PROVIDER="none", APP_ENV="test")
from datetime import datetime
import httpx, pytest, pytest_asyncio
from app import clock, db, engine as E, tms
from app.config import settings
from tests.fake_tms import FakeTms

MONDAY = datetime(2026, 12, 14, 8, 0, tzinfo=clock.IST)


@pytest_asyncio.fixture
async def world(monkeypatch):
    """Fresh database, fake TMS, clock frozen at Monday 14 Dec 2026, 8:00 IST."""
    await db.reset_engine()
    if "sqlite" in settings.database_url:
        for ext in ("", "-wal", "-shm"):
            if os.path.exists("/tmp/ndr_test.db" + ext):
                os.remove("/tmp/ndr_test.db" + ext)
    else:
        async with db.engine().begin() as c:
            await c.run_sync(db.md.drop_all)
    await db.init()
    clock.freeze(MONDAY)
    monkeypatch.setattr(tms, "settings_backoff_base", 0.002)
    monkeypatch.setattr(settings, "tms_rpm", 100000)
    monkeypatch.setattr(settings, "write_deadline", 3.0)
    E._locks.clear()
    fake = FakeTms()
    tms.pool.clients.clear()
    tms.pool.http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    yield fake
    await tms.pool.close()
    clock.freeze(None)
    await db.reset_engine()


@pytest_asyncio.fixture
async def web(world):
    from app.main import app
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        c.fake = world
        yield c


@pytest.fixture
def chat(world):
    async def go(awb, *turns, key="key-a"):
        cid, out = await E.start(key, awb)
        replies = [out]
        for x in turns:
            replies.append(await E.handle(cid, x))
        return cid, replies
    return go
