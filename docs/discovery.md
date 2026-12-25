# Discovery note: NDR Rescue pilot

Sources: client brief, kick-off call, 2,000 NDR events, 300 sample chats. Our own assumptions are marked.

## Users
- **Customer:** fix a failed delivery in one short chat, in Hinglish, Hindi, Tamil or English.
- **NDR desk (Fatima, 40 people):** see every chat, take over, handle only the cases that need a person.
- **Last-mile head (Ritu):** fewer returns, no broken promises, cost per rescue.
- **Courier:** right address and slot, never the same parcel twice.
- **Brands and Legal:** no money promises, no private data in AI logs, STOP obeyed.

## Today
The desk calls from a spreadsheet and reaches about 35% of customers, usually after the parcel is marked for return. Each return costs the brand Rs 150-200. In the 2,000 events: not reachable 38%, address issue 23%, asked for later 14%, refused 13%, cash not ready 12%. In 31% the TMS has no preferred language, so the bot must detect it.

## Success
| Metric | Today | Target | Measured by |
|---|---|---|---|
| RTO rate, pilot brands | 31% | under 24% in 4 weeks | Returned / shipped, against similar brands |
| Re-attempt success | unknown | above 70% | Delivered / re-attempts we booked |
| Median time to resolve | unknown | under 2 hours | First message to confirmed outcome |
| Contacted within 30 min | unknown | every NDR | Failed attempt to first message |
| Double bookings | seen last quarter | 0 | Bookings per failed attempt |
| Cost per rescue | unknown | under Rs 10 | All running costs / rescues |

The first two need delivery results, which the sandbox does not document. On the console, "rescued" means a confirmed fix, not a delivered parcel.

## Scope
**In:** chat for all five failure reasons; new slot, address fix, online payment, return and opt-out, each agreed first; verified write-back; timeline; console with takeover; brand rules; one reminder, then an optional call, then the desk.

**Out:** real WhatsApp (needs approval), courier app changes, collecting payments, refunds, exchanges, and changing a confirmed booking (goes to the desk).

## Risks
- **TMS loses the answer to a write that worked:** save first, read back, resend only with the same key.
- **30 calls a minute per key:** shared limiter at 27, live chats first.
- **Bot misreads a customer:** repeat the plan and wait for a yes.
- **Money promises:** fixed replies, and a check on every message, the desk's included.
- **Private data in AI logs:** read addresses locally, mask prompts and logs.
- **Hindi and Tamil wording:** checked by readers of each language; the client should approve it before real customers.

## Contradictions and open questions
1. **RTO is 31%, yet only 18% of orders fail the first attempt.** Returns cannot exceed failures on the same base. Are pilot brands worse, or is 31% a share of NDRs? The target depends on this.
2. After STOP, the brief says no more messages; the samples expect one confirmation. We send one, then nothing.
3. "One reminder, then my team" leaves no room for a call. Does Legal accept calls? They are a per-brand switch.
4. After an address fix, does the courier retry automatically? We write the address and offer a day.
5. What hours are the slots? We assume today's close at 9:00, 12:00 and 16:00.
6. Can a confirmed booking be changed safely in the TMS?
7. What does desk time cost per hour? A true cost per rescue needs it.
