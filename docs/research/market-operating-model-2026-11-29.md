# Operating-model pattern: a scaled buyers agency on a horizontal CRM (issue #85)

2026-11-29. Anonymised on purpose: no company, people, links or commercial terms from the source. The source was a reconstruction (not a configuration audit) of one buyers agency's use of a general-purpose CRM and marketing platform, assembled from historical account notes. Treat everything here as one example, not a market statistic.

Evidence labels, borrowed from the source: **documented** (described in history, may be stale), **stated requirement** (the customer said it, implementation unknown), **reconstruction** (plausible, unverified), **recommended** (our design choice).

## The pattern

Acquisition, capture, nurture, phone qualification by a setter (SDR), appointment booked into a closer's calendar, **held-meeting handoff**, commercial opportunity, client delivery, feedback.

The setter is paid a flat amount per qualified appointment **held**. Ownership of the buyer should pass to the closer when the appointment is held, not when it is booked, and the setter's credit must survive that transfer.

## Where a horizontal CRM strains (all stated requirement or documented unless noted)

1. **Booked is not held.** Booking, hosting, ownership and attendance are four different facts. The source warns that organiser, host and booking creator are not always the same person, and that ownership must not move on booking.
2. **Credit is not ownership.** Setter pay cannot be derived from who owns the buyer today. It needs its own record of who qualified, who booked, and whether the meeting was held, with rules for cancellation, no-show, reschedule, duplicates and repeat meetings.
3. **Milestones get conflated.** Retainer received, agreement signed, settlement and closure are separate dates and values. The source records a mismatch between a retainer-based measure of success and later closure recognition.
4. **Delivery is thin.** After the sale, the platform was used mainly for surveys. No evidence of a connected delivery process (search, negotiation, purchase support).
5. **Automation overlap.** Several automations may overwrite the same owner or lifecycle value; duplicate and repeat enquiries need rules.
6. **Multiple brands.** A parent and sister brand need separate routing and nurture; rules unverified.
7. **Third-party glue.** Texting via an integration; meeting-link behaviour differing by booking method.

## What this means for our workspace (interpretation)

A scaled agency will keep its marketing platform for acquisition and nurture. The opening is the downstream half, which the general CRM does badly and which is specific to buying for a client.

Our pipeline has provisional stages (enquiry, qualified, discovery call, proposal, agreement signed, searching, due diligence, purchasing, settled, aftercare, closed). It has no appointment object, no attribution ledger and no milestone dates beyond stage moves. Candidate work, none started:

1. **Appointment record** with separate fields: booked by, host, attendee, scheduled time, outcome (held / no-show / cancelled / rescheduled), outcome changed by and when. Ownership transfer is a deliberate, logged step, not a side effect of booking.
2. **Attribution ledger** (setter credit) kept apart from ownership, append-only, with an explicit eligible-appointment definition and duplicate prevention. It produces a payout dataset for human review; the app does not calculate pay on its own.
3. **Milestone dates and values on the engagement:** retainer received, agreement signed, exchange, settlement, closure, each with its own value and source. These feed the delayed customer-due-diligence deadline already identified in `market-legislation-verification-2026-11-24.md` (earlier of exchange plus 28 days and settlement minus 3 days).
4. **Delivery record:** search brief, shortlist, offers, negotiation, purchase milestones with an assigned owner. Much of this exists (brief, shortlist, tasks); the gap is milestone and owner clarity.
5. **Lead intake port:** accept an enquiry from an upstream system (webhook or import) with source and brand preserved, duplicate detection, and no overwrite of an active relationship. Labelled synthetic until a real feed is chosen. We do not build marketing automation.
6. **Brand and team scoping:** one agency, more than one brand or team, routing and reporting by each. Today the model is one agency.

Tension to decide: our current principle is single small agency. A setter/closer model with payouts is a different customer (a scaled agency). Whether Buy Well resembles it is unknown and is the first thing to ask them.

## Questions for the trial agency

- Do you separate setting from closing? Who books, who holds, who owns after?
- What do you pay on, and when is it final?
- Which dates do you treat as success: retainer, signed, settlement?
- Where is active buyer work tracked today?
- Which tools stay (marketing, scheduling, texting)?

## Source method worth copying

The source separates documented, stated, reconstructed and recommended claims and lists validation steps (trace one enquiry end to end; confirm who changes appointment outcomes; confirm attribution survives reassignment). We should hold our own claims to the same labels.
