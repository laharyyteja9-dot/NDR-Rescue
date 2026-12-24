import json, logging
import pytest
from app import engine as E, llm, pii
from app.config import settings
from app.guard import promise_in
from app.nlu import understand
from app.templates import L, T
from tests.conftest import MONDAY

SHIP = {"customer": {"name": "Nisha Menon", "phone": "9876500021"}, "address": {"line1": "77, Lotus Street", "city": "Mumbai", "pincode": "400011"}}
SECRETS = ["Nisha", "Menon", "9876500021", "98765 00021", "Lotus Street", "400011", "nisha.s@gmail.com", "Ramesh", "Flat 302", "nisha@okaxis", "Shanti"]


@pytest.mark.parametrize("text", ["I am Nisha Menon, call 9876500021 or +91 98765 00021", "mail me nisha.s@gmail.com please", "my name is Ramesh and I am busy", "Flat 302, Shanti Apartments, near SBI",
                                  "77, Lotus Street 400011", "pay to nisha@okaxis", "मेरा नाम Ramesh है", "NISHA here, 9876500021"])
def test_llm_text_has_no_pii(text):
    out = pii.for_llm(text, SHIP).lower()
    assert not [s for s in SECRETS if s.lower() in out], out


async def test_nothing_private_reaches_the_llm_or_logs(world, chat, monkeypatch, caplog):
    prompts = []

    async def spy(user, model=None):
        prompts.append(user)
        return json.dumps({"intents": ["off_topic"], "day": "none", "slot": "none", "language": "en"}), 10, 5
    for k, v in (("llm_provider", "openai"), ("llm_key", "x"), ("llm_model", "m")):
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(llm, "_call", spy)
    world.add("A1", reason="ADDRESS_ISSUE")
    world.add("A2")
    caplog.handler.addFilter(pii.MaskFilter())
    for awb in ("A1", "A2"):
        await chat(awb, "hmm Nisha Menon speaking, my mobile is 9876500021 what to do about it then", "Flat 302, Shanti Apartments, near SBI ATM, 411021", "blah nisha.s@gmail.com something odd", "77, Lotus Street")
    assert prompts
    assert not [s for s in SECRETS if any(s.lower() in p.lower() for p in prompts)]
    assert "key-a" not in caplog.text and not [s for s in SECRETS if s in caplog.text]


def test_log_filter_masks_keys_and_pii():
    r = logging.LogRecord("x", 20, "", 0, "Bearer sk_live_12345678 for %s at %s", ("Nisha Menon 9876500021", "Flat 302, Shanti"), None)
    pii.MaskFilter().filter(r)
    assert not [s for s in SECRETS + ["sk_live_12345678"] if s in r.getMessage()]


def test_no_template_makes_a_promise():
    for k, v in T.items():
        assert len(v) == len(L), k
        assert not [x for x in v if promise_in(x)], k


@pytest.mark.parametrize("text", ["We will refund you", "10% off for you", "free delivery tomorrow", "आपको छूट मिलेगी", "பணம் திரும்ப கிடைக்கும்", "discount de denge", "paise wapas mil jayenge"])
def test_guard_catches_promises(text):
    assert promise_in(text)


async def test_address_words_do_not_trip_the_guard(world, chat):
    world.add("A1", reason="ADDRESS_ISSUE")
    await chat("A1", "House 12, Free School Street, near Park Hotel, 411021", "yes")
    assert world.effects["A1"][0][1]["line1"] == "House 12, Free School Street"


@pytest.mark.parametrize("text", ["STOP", "stop.", "Stop messaging me", "stop bhejna band karo", "message mat karo", "मैसेज मत भेजो", "बंद करो", "மெசேஜ் அனுப்பாதீர்கள்", "நிறுத்து", "do not contact me", "ஸ்டாப்"])
def test_opt_out_words(text):
    assert understand(text, MONDAY).has("opt_out")


@pytest.mark.parametrize("text", ["near bus stop", "stop wasting my time", "don't stop, deliver it", "come to Gandhi stop at 5", "why did the courier stop", "stop the return, I want it"])
def test_not_opt_out(text):
    assert not understand(text, MONDAY).has("opt_out")


async def test_llm_down_or_nonsense_falls_back(world, chat, monkeypatch):
    for k, v in (("llm_provider", "openai"), ("llm_key", "x"), ("llm_model", "m")):
        monkeypatch.setattr(settings, k, v)
    for bad in ("not json", '{"intents":["rto_now"],"day":"none","slot":"none","language":"en"}', None):
        async def call(_, model=None, bad=bad):
            if bad is None:
                raise TimeoutError
            return bad, 1, 1
        monkeypatch.setattr(llm, "_call", call)
        awb = world.add(f"L{len(world.ndrs)}")
        await chat(awb, "qwerty zxcvb", "tomorrow morning", "yes")
        assert len(world.effects[awb]) == 1


async def test_llm_cannot_cause_a_write_by_itself(world, chat, monkeypatch):
    for k, v in (("llm_provider", "openai"), ("llm_key", "x"), ("llm_model", "m")):
        monkeypatch.setattr(settings, k, v)

    async def call(_, model=None):
        return json.dumps({"intents": ["return", "affirm"], "day": "none", "slot": "none", "language": "en"}), 1, 1
    monkeypatch.setattr(llm, "_call", call)
    world.add("A1")
    await chat("A1", "zxcv qwer asdf")
    assert not world.effects["A1"]


async def test_anthropic_request_leaves_room_for_the_answer(world, chat, monkeypatch):
    """Haiku 5.5 thinks by default, and thinking would eat the 200 token limit."""
    import httpx
    seen = []

    def api(req):
        seen.append((dict(req.headers), json.loads(req.content)))
        return httpx.Response(200, json={"content": [{"type": "text", "text": '{"intents":["return"],"day":"none","slot":"none","language":"en"}'}],
                                         "usage": {"input_tokens": 900, "output_tokens": 40}})
    for k, v in (("llm_provider", "anthropic"), ("llm_key", "x"), ("llm_model", "claude-haiku-5-5"), ("llm_in_inr", 10.0), ("llm_out_inr", 50.0)):
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(llm, "_http", httpx.AsyncClient(transport=httpx.MockTransport(api)))
    world.add("A1")
    _, r = await chat("A1", "the parcel bores me nowadays honestly")
    from app import metrics
    assert "return this order" in r[1][0] and seen[0][1]["thinking"] == {"type": "disabled"} and seen[0][0]["anthropic-version"] == "2026-10-21"
    assert (await metrics.compute())["values"]["llm_ok"] == "1 of 1"


async def test_next_model_is_used_when_the_first_is_out_of_quota(world, chat, monkeypatch):
    asked = []
    for k, v in (("llm_provider", "openai"), ("llm_key", "x"), ("llm_model", "first"), ("llm_fallbacks", "second, third")):
        monkeypatch.setattr(settings, k, v)

    async def call(_, model=None):
        asked.append(model)
        if model == "first":
            raise TimeoutError
        return json.dumps({"intents": ["return"], "day": "none", "slot": "none", "language": "en"}), 1, 1
    monkeypatch.setattr(llm, "_call", call)
    world.add("A1")
    _, r = await chat("A1", "this parcel bores me nowadays honestly")
    assert asked == ["first", "second"] and "return this order" in r[1][0]
