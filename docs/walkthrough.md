# Walkthrough notes

## (a) Explaining a wrong reschedule to Ritu
> **What happened.** AWB ___ was booked for ___, but the customer asked for ___. The timeline shows the customer's message, how the bot read it, the plan it repeated, and the yes it got.
>
> **Impact.** One customer waited on the wrong day and one courier trip was wasted. We searched every booking made by the same rule and found ___ more. Your desk has the list.
>
> **Fix.** We corrected this shipment with the courier. The wording that confused the bot is now a test case, and the fix is live.
>
> **Prevention.** The bot always repeats the exact date and slot before booking. We now review a daily sample of bookings where the customer complained or changed their mind.

Start with the customer, not the code. Do not say "the AI got confused". Give the number affected, even if it is not final.

## (b) What we scoped and why
- **Did first:** safe writes. A vendor's double booking is why this client is nervous.
- **Kept simple:** web chat instead of WhatsApp, because approval takes longer than the placement.
- **Sent to people:** changes after booking, damaged goods, "already paid", wrong numbers. They are rare and expensive to get wrong.
- **Said no to:** any reply about refunds or discounts beyond a clear "I cannot offer that".

## (c) Week 1 of a real rollout
1. Double bookings and money promises: both must be zero, checked daily.
2. Share of NDRs contacted within 30 minutes.
3. Reply rate by language and hour.
4. Outcome accuracy: the desk reviews 50 chats a day.
5. Re-attempt success by reason, as soon as deliveries land.
6. Desk handovers: how many, why, how long they wait.
7. Opt-out rate. If it rises, stop and fix the first message.
8. Cost per rescue, including message fees and desk time.

Start with two brands and keep similar brands outside the pilot for comparison.

## (d) Likely questions
**How do you know you never double book?** Three layers: the database allows one decision per failed attempt; we read the shipment before any resend; every resend carries the same Idempotency-Key. A test runs 100 chats at once with 25% errors, lost responses and the TMS's own duplicate check switched off.

**What if the TMS says 500 but the write worked?** We read the shipment. If the booking is there, we confirm it and do not resend.

**What if it stays down?** The customer hears "being processed, not confirmed yet". The write is saved, ops sees it, and a worker finishes it, even after a restart.

**Where is the AI?** It labels messages the rules cannot read. It cannot write replies or touch the TMS. That is deliberate: a wrong label costs one extra question, not a wrong booking.

**100% on your samples. Really?** The samples repeat a few patterns, so that proves little. We wrote four new sets and scored each before fixing anything. On the hardest one, rules alone got 20 of 40; the live app with AI got 34 of 40. That is the honest number. We also count wrong writes separately, because writing the wrong thing is worse than asking again.

**What was the worst bug you found?** "Not in the morning, tomorrow evening" was booked for the morning. The customer still had to say yes to the wrong time, but people skim. Now a rejected time is never chosen, and when a message contains a "not", the AI gives a second opinion.

**What did the real TMS teach you that your tests did not?** Bookings made during a sync move later pages up, so we were missing shipments: 16 of 2,000. We now read the last page first. We found it only by running a full sync and live chats together.

**What happens with "parso" on a Friday?** That is a Sunday. The bot says there is no Sunday delivery and offers real days.

**Does private data reach the LLM?** Addresses are read locally and removed. Known names, phones, emails and long numbers are masked. Limit: an unusual third person's name in free text could slip through.

**What does a rescue cost?** About Rs 0.90 per contacted customer: messages about Rs 0.37 at Meta's India rate, desk time about Rs 0.53, AI under one paisa. If 35% are rescued, that is about Rs 2.60 each, under Ritu's Rs 10. It crosses Rs 10 only if fewer than about 9% are rescued. The desk rate (Rs 150 an hour, 3 minutes a case) is our assumption, so we would check it with her first.

**What breaks at 2,000 brands?** One process and one key's 30 calls a minute. Next step: shared limiter and locks, one key per brand, and a higher limit from the TMS team.

**Why can't customers change a booking in chat?** Karan's story. Until the TMS team confirms a safe way, a person does it.

## (e) Three-minute demo
| Time | Show | Say |
|---|---|---|
| 0:00 | Metrics page | "Each return costs Rs 150-200, and today the desk reaches 35% of customers, usually too late." |
| 0:20 | New address NDR in Hinglish, with a 5-digit pincode | "It catches the bad pincode, checks the new one, repeats the plan, and only then writes." |
| 1:00 | TMS updates panel | "Confirmed in the TMS. Say yes again and nothing is sent twice." |
| 1:20 | Tamil chat: "tomorrow", then "Monday" | "Same rules, their language, their script." |
| 1:45 | "Give me 20% off", then "We will refund you" typed by an agent | "Nobody can promise money. Not the bot, and not the desk." |
| 2:10 | Take over, reply, release | "Bot goes silent, person helps, bot resumes." |
| 2:30 | STOP | "One goodbye, then silence. Also across this customer's other parcels." |
| 2:45 | Fault tests running | "We break the TMS on purpose. One booking, every time." |

Before the demo: open the app early so it is awake, use a fresh sandbox key, and check today's date for a Sunday.
