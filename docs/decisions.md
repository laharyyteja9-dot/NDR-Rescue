# Decisions and trade-offs

| Decision | Why | What we gave up |
|---|---|---|
| **Rules read first; the LLM helps only when rules are unsure** | Most replies are short ("kal shaam", "STOP"). Rules are instant, free, private and testable. If the LLM is down, core flows still work. | More word lists to maintain |
| **The LLM only labels messages** | It returns intent, day, slot and language from fixed lists. Code checks them and decides. It never writes a reply or calls the TMS. | Replies sound less varied |
| **Every reply is a fixed template** | A sentence that was never written cannot promise a refund. | Four translations per sentence |
| **"Yes" counts only for the exact plan shown** | We store a fingerprint of the plan. "Yes, but evening" changes it, so we ask again. | Sometimes one more message |
| **Repeating "I never ordered it" counts as yes to a return** | Ritu: "If they insist, we mark RTO. Don't fight." | - |
| **One delivery decision per failed attempt, enforced by the database** | A unique column covers both re-attempt and return, so two quick messages or a restart cannot double book. | Changing a booking needs the desk |
| **After an unclear write: read, then resend** | Two protections: we do not resend until a read shows it did not happen, and every resend has the same Idempotency-Key. A chaos test found that we once resent without a successful read; now we never do. | A slower answer when the TMS is bad |
| **No confirmation means we say so** | The customer hears "being processed", ops sees a flag, and a worker keeps trying. | Less satisfying reply |
| **27 calls a minute, 10 kept for live chat** | Leaves room under 30. Judges reading the TMS with the same key share that limit. | Slower bulk sync |
| **Webhook is only a hint** | Karan said it drops events. We re-read the NDR and poll anyway. | Extra calls |
| **Opt-out follows the phone, not the parcel** | One STOP covers every shipment for that number under that key. We block locally first, then tell the TMS. | - |
| **Anger is not an opt-out** | "Stop wasting my time" closes politely; "stop messaging me" opts out. This matches the sample answers. | - |
| **Voice uses the keypad only** | No speech goes to a third party, and digits work the same in every language. | Cannot fix an address by phone |
| **Calls go only to one test number** | Numbers in the data may belong to real people. | - |
| **One server process** | The limiter and locks stay simple and correct. Data is in Postgres, so restarts are safe. | To scale out, move both to Postgres or Redis |
| **Polling every 3-4 seconds in chat and console** | Simple and survives reconnects. | Slight delay |

## What the live TMS taught us (25 Dec 2026)
The docs page has no response formats, so we probed the sandbox (`scripts/probe_tms.py`).

| Finding | What we did |
|---|---|
| A second booking with a new key is **accepted** and overwrites the first | Confirms the client's fear. Our one-decision rule must live on our side. |
| Switching to prepaid shows as `PREPAID_PENDING` | Read-back first missed it; fixed |
| Rejections carry a code (`SUNDAY`, `NOT_SERVICEABLE`) | A refused pincode now leads to a new question, not a dead end |
| The pincode check returns no city | Small postal prefix table for the ten pilot cities |
| Bookings made during a sync shift later pages, so a forward sync missed 16 of 2,000 NDRs | Sync reads the last page first |
| A sync used up the shared limit and one "yes" took 23.7s | Sync slows to 4 calls a minute while anyone is chatting; the same test then took 0.5s |

Still an assumption: slot hours. We close today's slots at 9:00, 12:00 and 16:00 IST.

## Pincode check (B2)
We use the TMS endpoint `GET /v1/pincodes/{pincode}`, so no separate dataset is needed. It runs before every address write, on the customer's new pincode or on the one already on record. If the TMS cannot answer, we continue: the TMS also rejects pincodes it does not serve.

## Which AI model
The deployed app uses `openai/gpt-oss-120b` on Groq's free plan, through the OpenAI-compatible adapter. We did not use Gemini's free tier because Google may use free-tier content to improve its products, and Legal is strict about customer data. Prompts are masked either way. Anthropic is also supported by changing settings only.

## Cost per rescue
Ritu asked for a figure and set Rs 10 as the line. We estimate about **Rs 0.90 per contacted customer**, so the cost per rescue depends on how many are rescued: about Rs 2.60 at 35%, Rs 4.50 at 20%, Rs 9 at 10%. The table and its assumptions are in [eval_report.md](eval_report.md), and the prices sit at the top of `evals/run.py`.
Not included: hosting, any WhatsApp provider's platform fee, voice calls, and building the system.

## Offering Monday when a customer asks for Sunday
We say there is no Sunday delivery and offer Monday in the same message. It saves a turn, and nothing is booked until the customer says yes.
