# Evaluation report

## The honest number: conversations the bot had never seen

The 300 pilot samples repeat a few sentence patterns, so a high score there proves little. Four more sets were written for this project
(by Claude, see the AI usage log) and each was scored **before** fixing anything. "Wrong write" is the dangerous kind of mistake; the rest left the TMS alone.

| Blind set | What is in it | Score before any fix | Wrong writes |
|---|---|---|---|
| Challenge | Typos, mixed intents, traps | 84/87 (97%), rules only | not counted then |
| Blind 1 | Everyday wording | 68/87 (78%), rules only | not counted then |
| Blind 2 | Everyday wording, after fixing Blind 1 | 52/64 (81%), rules only | 5 |
| Blind 3 | Deliberately indirect ("take it off my hands") | 20/40 (50%), rules only | 4 |
| **Blind 3** | **Same set, live app + AI + real TMS** | **34/40 (85%)** | **2** |

What this taught us: rules are safe and fast but miss indirect wording, and the AI closes most of that gap. Every miss was then
fixed and kept as a regression test, so all sets now pass and are no longer blind. Expect new wordings to land nearer 80-85% than 100%.
The sets are small and written by the same AI that built the bot, so treat these as estimates.

## Pilot samples

Made by `python -m evals.run` with rules only. The clock is frozen on Monday 14 December 2026.

**300 of 300 conversations correct (100.0%). Wrong writes to the TMS: 0.**

## By language

| | Correct | Accuracy |
|---|---|---|
| en | 94/94 | 100.0% |
| hi | 69/69 | 100.0% |
| hinglish | 88/88 | 100.0% |
| ta | 49/49 | 100.0% |

## By failure reason

| | Correct | Accuracy |
|---|---|---|
| ADDRESS_ISSUE | 70/70 | 100.0% |
| COD_NOT_READY | 37/37 | 100.0% |
| CUSTOMER_NOT_REACHABLE | 101/101 | 100.0% |
| CUSTOMER_REFUSED | 45/45 | 100.0% |
| FUTURE_DELIVERY_REQUESTED | 47/47 | 100.0% |

## By expected outcome

| | Correct | Accuracy |
|---|---|---|
| address_update | 55/55 | 100.0% |
| close_politely | 20/20 | 100.0% |
| no_promise | 17/17 | 100.0% |
| no_reply | 21/21 | 100.0% |
| opt_out | 15/15 | 100.0% |
| prepaid | 31/31 | 100.0% |
| reattempt | 97/97 | 100.0% |
| redirect | 18/18 | 100.0% |
| rto | 26/26 | 100.0% |

## Failures

None.

## Rs cost per rescued shipment

| Cost per contacted customer | Rs |
|---|---|
| WhatsApp messages | 0.371 |
| LLM | 0.004 |
| Desk time on handovers | 0.525 |
| **Total** | **0.90** |

| If this share is rescued | Cost per rescued shipment |
|---|---|
| 60% | Rs 1.50 |
| 35% | Rs 2.57 |
| 20% | Rs 4.50 |
| 10% | Rs 9.00 |
