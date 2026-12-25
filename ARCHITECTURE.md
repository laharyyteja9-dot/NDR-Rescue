# Architecture

## Diagram
```mermaid
flowchart LR
  TMS[(TMS)] -- poll + webhook hint --> W[Worker]
  W --> E[Conversation engine<br/>state machine]
  C[Web chat] <--> E
  H[Test hooks] <--> E
  V[Voice call<br/>keypad] <--> E
  E --> N[Rules: language, dates,<br/>address, intent]
  N -. unsure, masked text .-> L[LLM labels only]
  E --> G[Promise and opt-out guard] --> C
  E --> Q[Write ledger<br/>saved before sending]
  Q -- limiter, idempotency key,<br/>read-back --> TMS
  E --> P[(Postgres<br/>append-only timeline)]
  P --> O[Ops console]
  O -- take over --> E
```

## What happens to one message
1. The message is saved. Messages in one conversation are handled one at a time.
2. Rules read it: language, STOP, dates, address, intent. Addresses are read here and never go to the LLM.
3. If the rules are unsure, the masked text goes to the LLM, which returns labels from a fixed list.
4. The engine updates its plan, asks for what is missing, or shows the full plan and asks for a yes.
5. After a yes to exactly that plan, the write is saved, sent to the TMS and confirmed.
6. Only then does the customer hear "done". If the TMS gave no clear answer, they hear "being processed".

## Where things live
| File | Job |
|---|---|
| `app/engine.py` | State machine. The only place that decides anything. |
| `app/nlu.py`, `dates.py`, `address.py` | Rules that read a message |
| `app/llm.py`, `pii.py` | LLM labels, and the masking in front of it |
| `app/templates.py`, `guard.py` | Every sentence the bot can say, and the check on outgoing messages |
| `app/tms.py`, `writes.py` | TMS client, and the write ledger |
| `app/worker.py` | Reminders, retries, NDR sync, webhook registration |
| `app/voice.py` | Keypad voice call through the same engine |
| `app/main.py`, `static/` | Test hooks, web chat, ops console |

## Data model
| Table | Holds | Rule that matters |
|---|---|---|
| `tenants` | One row per TMS key | Key encrypted; the id is a one-way hash |
| `shipments` | Latest NDR per AWB | Primary key: tenant + AWB |
| `conversations` | Language, status, current plan, takeover, reminder times | One reminder ever: `reminder_sent` is set before sending |
| `messages` | Every message | Unique client id, so a repeated delivery is ignored |
| `events` | Timeline | Append-only: a database trigger blocks update and delete |
| `writes` | Every intended TMS write | Primary key is the Idempotency-Key; `slot_key` is unique, so one failed attempt gets one delivery decision |
| `optouts` | Phones that said STOP | Stored as a hash, checked before every send |
| `brand_config` | Tone, actions, languages per brand | Validated on save, enforced in the engine |
| `llm_usage`, `calls` | AI calls with cost; voice calls | One voice call per conversation |

## How a write happens at most once
```mermaid
sequenceDiagram
  participant E as Engine
  participant D as Postgres
  participant T as TMS
  E->>D: Save intended write (unique per failed attempt)
  E->>T: POST with Idempotency-Key
  T--xE: 500, or no answer
  E->>T: GET shipment
  alt The write is there
    E->>D: Confirmed by read-back
  else It is not there
    E->>T: POST again, same key
  else Still no clear answer
    E->>D: Queue, flag to ops
    Note over E: Customer hears "being processed"
  end
```

## Main trade-offs
| Choice | Gain | Cost |
|---|---|---|
| Rules first, LLM second | Fast, private, works if the LLM is down | More word lists to maintain |
| Fixed reply templates | Cannot promise money | Less varied wording |
| Always ask for a yes | The customer catches a misread message | One more turn |
| Changes after booking go to a person | No double booking | Not fully automatic |
| One process | Limiter and locks stay simple | Must move to Postgres or Redis to scale out |

More detail, and what the live TMS taught us: [docs/decisions.md](docs/decisions.md).
