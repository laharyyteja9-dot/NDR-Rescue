# Discovery note: NDR Rescue pilot

Source: client brief, kick-off call, 2,000 NDR events and 300 sample chats. Anything that is our assumption says so.

## Users
| Who | What they need |
|---|---|
| Customer (often Hinglish, Hindi script or Tamil) | Fix a failed delivery in one short chat, in their own language |
| NDR desk, 40 people in Gurugram (Fatima) | See every chat, jump in, get only the cases that need a person |
| Head of Last-Mile (Ritu) | Fewer returns, no broken promises, cost per rescue |
| Courier | A right address and slot, and never the same parcel twice |
| Brand, Legal | No money promises; no phone or address in AI logs; STOP obeyed |

## Today
A courier attempt fails and the TMS logs an NDR. The desk calls from a spreadsheet and reaches about 35% of customers, usually after the parcel is already marked for return. Each return costs the brand Rs 150-200.

What the 2,000 events show: not reachable 757 (38%), address issue 462 (23%), asked for later 270 (14%), refused 266 (13%), cash not ready 245 (12%). In 613 events (31%) the TMS has no preferred language, so the bot must detect it.

## Success
| Metric | Today | Target | How we measure it |
|---|---|---|---|
| RTO rate, pilot brands | 31% | under 24% in 4 weeks | Returned / shipped, from the TMS, against similar brands not in the pilot |
| Re-attempt success | not given | above 70% | Delivered on our booked slot / re-attempts we booked |
| Median time to resolve | not given | under 2 hours | First message to confirmed outcome (on the console) |
| Contacted within 30 min | not given | every NDR | Failed attempt to first message (on the console) |
| Double bookings | happened last quarter | 0 | Two bookings for one failed attempt |
| Cost per rescue | not given | under Rs 10 | All running costs / rescued shipments |

The console cannot show RTO rate or re-attempt success. Both need delivery results that the sandbox does not document. "Rescued" on screen means a confirmed fix, not a delivered parcel.

## In scope
- Chat in English, Hinglish, Hindi and Tamil for all five failure reasons
- New slot, corrected address, switch to online payment, return, opt-out, each confirmed by the customer first
- Verified write-back, timeline, console with takeover, metrics, brand rules
- One reminder, then a voice call if the brand allows it, then the desk

## Out of scope for the pilot
- Real WhatsApp Business (needs approval and message templates), courier app changes, collecting payments, refunds, exchanges
- Changing a booking after it is confirmed: this goes to the desk, because double booking is the client's biggest fear

## Risks
| Risk | What we do |
|---|---|
| TMS loses the answer to a write that worked | Save the write first, read the shipment back, resend only with the same key |
| 30 calls a minute per key | Shared limiter at 27; live chats go ahead of sync |
| Bot misreads a customer | Always repeat the plan and wait for a yes |
| Money promises | Fixed replies, plus a check on every message, including the desk's |
| Private data in AI logs | Addresses are read locally; prompts and logs are masked |
| Hindi and Tamil wording | Native review before real customers |

## Contradictions and open questions for Ritu's team
1. **RTO is 31% but only 18% of orders fail the first attempt.** Returns cannot exceed failures on the same base. Are pilot brands worse than average, or is 31% a share of NDRs? The target depends on this.
2. The brief says anyone who says STOP must not be messaged again; the sample data expects one confirmation. We send one, then nothing.
3. "One reminder, then my team" leaves no room for a voice call. We made calls a per-brand switch. Does Legal accept calls?
4. After an address fix, does the courier retry automatically, or must we also book a slot? The samples write only the address, so we do that and offer a day.
5. What hours do morning, afternoon and evening mean? We assume a slot closes for today at 9:00, 12:00 and 16:00.
6. Can a confirmed booking be changed safely in the TMS?
7. What does a desk agent cost per hour? It is needed for a true cost per rescue.
