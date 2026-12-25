# Dellivery NDR Rescue

When a cash-on-delivery parcel fails, this agent chats with the customer in English, Hinglish, Hindi or Tamil, agrees a fix, and writes it to the transport management system (TMS) exactly once.

**Live:** https://ndr-rescue-kiyi.onrender.com (judge demo) · [Ops console](https://ndr-rescue-kiyi.onrender.com/ops)

## Test logins
| What | Where | Login |
|---|---|---|
| Play a customer | https://ndr-rescue-kiyi.onrender.com | None. Paste your own TMS sandbox key. |
| Ops console | https://ndr-rescue-kiyi.onrender.com/login | Username `judge`, password `ndr-judge-2026` |

The console login is public on purpose: the site holds sandbox data only, and this login can take over chats but only view brand rules. Changing them needs the private `ops` login; `tests/test_agent.py` shows the rules being enforced. The first request may take up to a minute while the free server wakes up.

## Feature status
| Item | Status | Evidence |
|---|---|---|
| Test hooks | Live | `scripts/live_check.py` |
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md) |
| M2 TMS integration | Live | `tests/test_tms.py`: 500s, 429s, timeouts, lost responses |
| M3 Conversation agent | Live | [docs/eval_report.md](docs/eval_report.md) |
| M4 Write-back and timeline | Live | `app/writes.py`, console timeline |
| M5 Ops console | Live | `/ops` |
| M6 Safety | Live | `tests/test_safety.py` |
| G1 Eval harness, cost per rescue | Done | [docs/eval_report.md](docs/eval_report.md) |
| G2 Brand rules | Live | Console, "Brand rules" |
| Bonus: Hindi and Tamil script | Live | Reply in either script |
| Bonus: pincode serviceability | Live | TMS pincode endpoint, before every address write |
| Bonus: outbound voice call | **Built and tested in code, not live** | `app/voice.py`; needs a paid Twilio account |

## Architecture
The bot reads a message with rules, asks the LLM only when unsure, repeats the plan, waits for a yes, and writes to the TMS exactly once. Diagram, data model and trade-offs: [ARCHITECTURE.md](ARCHITECTURE.md).

## Run it
```bash
cp .env.example .env            # fill APP_SECRET and OPS_PASSWORD
docker compose up --build       # http://localhost:8000
```
Without Docker (uses SQLite):
```bash
pip install -r requirements-dev.txt
python -m scripts.serve_fake_tms &       # local TMS with random errors; keys key-a, key-b; AWBs DEMO000-DEMO039
TMS_BASE_URL=http://127.0.0.1:9100 EVAL_HOOKS_ENABLED=true OPS_PASSWORD=choose-a-password uvicorn app.main:app
```

## Test and evaluate
```bash
python -m pytest                                        # includes 500s, 429s, timeouts and lost responses
python -m evals.run evals/challenge.jsonl evals/blind.jsonl evals/blind2.jsonl evals/blind3.jsonl
python -m evals.live https://your-app evals/blind3.jsonl  # through the deployed app and the real TMS
python -m evals.run /path/to/sample_conversations.jsonl # pilot pack, kept out of this repo
python -m scripts.probe_tms                             # learn the real TMS's behaviour
python -m scripts.live_check https://your-app           # four languages through the live hooks, then checks the TMS
```
Results on 25 Dec 2026, rules only, fake TMS:

| Set | Score before any fix | Now |
|---|---|---|
| Pilot samples (300) | 299/300 on the first full run | 300/300 |
| Challenge (87) | 84/87 | 87/87 |
| Blind 1 (87) | 68/87 | 87/87 |
| Blind 2 (64) | 52/64 | 64/64 |
| Blind 3, deliberately indirect (40) | 20/40 rules only, **34/40 live with AI** | 40/40 |

"Now" is only a regression check. The first column is the honest one. Full breakdown by language and reason, wrong writes, and the cost per rescue: [docs/eval_report.md](docs/eval_report.md).

Results against the **real TMS sandbox**, same day, app running locally unless noted:

| Check | Result |
|---|---|
| `live_check`: English address, Hinglish re-attempt, Hindi prepaid, Tamil return, Hindi opt-out | 5/5, exactly one write each |
| Same `live_check` against the deployed site | 5/5, exactly one write each; slowest reply 0.6s |
| AI on the deployed site: four indirect replies the rules cannot read ("the seller can keep this parcel"), one per language | 4/4 understood in about 1s; nothing written before the customer confirms |
| 16 bookings in four languages during a full sync, with real 500s | 16/16 booked exactly once; slowest "yes" 0.5s; 2,000 of 2,000 NDRs synced |

## Test hooks (`EVAL_HOOKS_ENABLED=true`)
- `POST /api/eval/conversations` with `{"awb", "tms_api_key"}` returns `{"conversation_id", "messages": [{"text"}]}`
- `POST /api/eval/conversations/{id}/messages` with `{"text"}` returns `{"messages": [{"text"}]}` after any TMS write has finished

Keys are encrypted in the database, never logged, and each has its own data and rate limiter. An empty `messages` list means the bot is silent on purpose: opt-out, human takeover, or repeated abuse. If the TMS has not confirmed a write within `WRITE_DEADLINE_S`, the reply says so.

## Deploy
1. Create a Postgres database and copy its connection string.
2. On Render, create a Blueprint from this repo (`render.yaml`) and fill in the secrets it asks for.
3. Set `PUBLIC_URL`, open `/healthz`, then run `scripts.probe_tms` and `scripts.live_check`.

Keep exactly one instance. Render's free plan sleeps after 15 idle minutes, and waking takes about a minute, so use a paid instance, or open the site a few minutes before a demo. The background worker keeps the database awake: a free Neon project (100 compute hours a month) lasts roughly 16 days at the smallest size.

Every setting is explained in [.env.example](.env.example).

## AI usage log
**Building it.** Built with Claude (Anthropic), working from Lahari's written specification.

| Work | Who |
|---|---|
| Requirements, scope and priorities | Lahari |
| Code, tests, eval sets and first drafts of the docs | Claude, in one long guided session on 24-25 December 2026 |
| Accounts, deployment and settings | Lahari |
| Trying the live chat and console by hand | Lahari |
| Automated tests and live checks against the TMS sandbox | Claude |
| Hindi and Tamil wording | Drafted by Claude, then checked by readers of each language |

**Running it.** The live app uses `openai/gpt-oss-120b` on Groq to label messages the rules cannot read. It sees masked text only. It never writes replies and never touches the TMS.

## Known limits
- The TMS docs do not describe the webhook body, so we only look for an AWB in it and read everything else from the API.
- The pincode check returns no city. We know the city for the ten pilot cities; elsewhere the city on record is kept.
- The Hindi and Tamil replies were read through before submission. A real rollout should also have them approved by the client. Tamil typed in Roman letters is understood, but answered in Tamil script.
- A confirmed booking cannot be changed in chat; it goes to the desk.
- Masking catches known names, common names, phones, emails and addresses. An unusual third person's name could pass.
- Voice is keypad only and calls a single test number. It is tested in code; no real call has been placed.
- The live demo uses Groq's free plan (about 100 AI calls a day). When a model runs out, the app tries two backup models, then the rules carry on alone.
- One process only. See [docs/decisions.md](docs/decisions.md).

More: [discovery](docs/discovery.md) · [decisions](docs/decisions.md) · [walkthrough](docs/walkthrough.md)
