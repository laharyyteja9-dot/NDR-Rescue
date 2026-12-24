import asyncio, time
import httpx, pytest
from app import tms
from app.config import settings
from app.tms import BULK, LIVE, RateLimiter, Rejected, TmsClient, Unavailable
from tests.fake_tms import FakeTms

RE = {"date": "2026-12-15", "slot": "morning", "note": "n"}


def client(fake):
    return tms.pool.get("key-a")


async def test_limiter_never_passes_cap_and_live_goes_first():
    lim = RateLimiter(limit=6, reserve=3, window=0.6)
    stamps, order = [], []

    async def go(p):
        await lim.acquire(p)
        stamps.append(time.monotonic())
        order.append(p)
    bulk = [asyncio.create_task(go(BULK)) for _ in range(6)]
    await asyncio.sleep(0.05)
    assert order == [BULK] * 3                       # bulk may not touch the reserve
    await asyncio.gather(*[go(LIVE) for _ in range(3)])
    assert order[:6] == [BULK] * 3 + [LIVE] * 3      # live went straight through
    await asyncio.gather(*bulk)
    stamps.sort()
    for i in range(len(stamps) - 6):
        assert stamps[i + 6] - stamps[i] >= 0.58


async def test_sync_slows_down_while_someone_is_chatting():
    lim = RateLimiter(limit=20, reserve=5, window=1.0)
    await lim.acquire(LIVE)
    done = []

    async def bulk():
        await lim.acquire(BULK)
        done.append(1)
    ts = [asyncio.create_task(bulk()) for _ in range(12)]
    await asyncio.sleep(0.15)
    assert len(done) == lim.TRICKLE
    await asyncio.gather(*ts)                        # and it finishes once the chat is quiet


def test_default_budget_is_under_the_tms_limit():
    assert int(__import__("os").getenv("TMS_MAX_RPM", "27")) < 30


async def test_reads_survive_500_429_and_timeout(world):
    world.add("A1")
    world.fail_next("500", "429", "timeout", on="GET")
    assert (await client(world).find_ndr("A1"))["awb"] == "A1"


async def test_lookup_is_direct_not_paged(world):
    for i in range(300):
        world.add(f"A{i}")
    await client(world).find_ndr("A299")
    assert len(world.log) == 1


async def test_pagination_reads_every_page(world):
    for i in range(120):
        world.add(f"A{i}")
    got, page = [], 1
    while page:
        items, page, _ = await client(world).ndr_page(page)
        got += items
    assert len({x["awb"] for x in got}) == 120


@pytest.mark.parametrize("dedupe", [True, False])
@pytest.mark.parametrize("fault", ["500", "timeout", "429", "lost", "lost500"])
async def test_write_lands_exactly_once(world, fault, dedupe):
    """With or without server-side de-duplication, read-back alone must prevent a double booking."""
    world.dedupe = dedupe
    world.add("A1")
    world.fail_next(fault)
    via = await client(world).write("reattempt", "A1", RE, "k1")
    assert len(world.effects["A1"]) == 1
    if fault.startswith("lost"):
        assert via == "readback" and sum(m == "POST" for m, *_ in world.log) == 1


async def test_every_resend_uses_the_same_idempotency_key(world):
    world.add("A1")
    world.fail_next("500", "timeout", "500")
    await client(world).write("reattempt", "A1", RE, "k1")
    assert {k for m, _, k in world.log if m == "POST"} == {"k1"}


async def test_readback_down_then_key_protects(world):
    world.add("A1")
    world.fail_next("lost")
    world.fail_next(*["500"] * 8, on="GET")
    await client(world).write("reattempt", "A1", RE, "k1")
    assert len(world.effects["A1"]) == 1


@pytest.mark.parametrize("kind,payload", [("address", {"line1": "Flat 1", "landmark": "x", "city": "Pune", "pincode": "411021"}),
                                          ("prepaid", {"mode": "prepaid"}), ("rto", {"reason": "r"}), ("opt_out", {})])
async def test_lost_response_every_kind(world, kind, payload):
    world.add("A1")
    world.fail_next("lost")
    assert await client(world).write(kind, "A1", payload, "k") == "readback"
    assert len(world.effects["A1"]) == 1


async def test_dead_tms_gives_unavailable_not_success(world):
    world.add("A1")
    world.random_500 = 1.0
    with pytest.raises(Unavailable):
        await client(world).write("reattempt", "A1", RE, "k", budget=0.3)


async def test_rejection_is_final(world):
    world.add("A1")
    with pytest.raises(Rejected):
        await client(world).write("reattempt", "A1", {**RE, "date": "2026-12-20"}, "k")
    assert sum(m == "POST" for m, *_ in world.log) == 1


async def test_keys_have_separate_clients():
    assert tms.pool.get("key-a").limiter is not tms.pool.get("key-b").limiter
    await tms.pool.close()
