# Buy Well trial: a 15-minute walkthrough

For a buyers agent trying the prototype on **synthetic** clients. Nothing here is real: every person, property and agency is invented, and no real client data should be entered. Extraction and integrations are stand-ins, labelled on screen. Treat everything you see as a prototype to react to.

## Start it

On the Mac running it: `make demo`, then open http://127.0.0.1:8000. (This erases the local demo database and loads synthetic data. `make reset` empties it; `make seed` loads data into an empty app.)

## The walk

1. **Pipeline** (left menu). Eight engagements across the stages. Open a card. Are these the right stages for how you work? (They are provisional.)
2. **Clients.** Search "Nguyen" or a mobile number typed with spaces. Open Linh Nguyen: households, partner relationship, the buying opportunity. Try adding a client with an email that already exists and see the warning.
3. **The Nguyen-Hall engagement.** Read the brief: each value shows where it came from, and replaced values stay in its history. Change the bedrooms and look at the history.
4. **Shortlist.** Three properties with assessments and ticks against the brief. Press "Look up details (synthetic data)" on 12 Example St and see what it fills, and what it will not overwrite. Try a drive time to Chermside.
5. **A real call.** Open "Tash and Rhys (call 03)". The values in its brief came from a discovery-call transcript you can open from the engagement; each has the quote beside it. In a fresh engagement, upload one of the transcripts in `testdata/intake-consultations` and run the review yourself: match the speakers, notice what is flagged, accept the rest, finish.
6. **Professionals, tasks, timeline.** The broker and conveyancer are one record used on several engagements. Tick a task done; look at the timeline.
7. **Book a discovery call** on the Kim enquiry: propose times, book one, download the invitation. It sends nothing.
8. **Feedback** (left menu): write down what was confusing and what is missing.

### The agency toolset (added later; the demo is set up as a team with setters and closers)

These are general tools an agency tailors to its own way of working. Tell us which you would turn off.

9. **Settings** (left menu). The agency is on the "Setter and closer team" profile. Switch to "Solo agent" and see the setter and closer roles disappear, then switch back. Rename a stage, switch off an unused one, add your own readiness checklist item, and look at Brands and teams (two synthetic brands).
10. **Enquiries.** Three arrived from a website form or a phone call: one opened an opportunity, the same person again was logged on their open engagement without overwriting anything, and one with no contact details is held for review. Log one yourself.
11. **Appointments and Credit.** On the engagement in the proposal stage, an appointment was booked by Sam Setter for the closer. Booking changed nothing; marking it held handed the engagement to Cleo Closer. Open **Credit**: Sam Setter is credited for the held appointment, separate from who owns the engagement. Try reversing an entry with and without a reason. The page is a list for review, not a payment calculation.
12. **Milestones.** On the engagement in due diligence, enter or change the exchange and settlement dates and watch the ID-check deadline move. A retainer is its own milestone and never counts as settlement. (The deadline follows the AML/CTF Rules text; it is information, not legal advice.)
13. **Delivery and Readiness** (same engagement). Who owns delivery, the next milestone, specialist checks (items to track, never advice), brief changes waiting for approval, written instructions, and a client-ready summary of properties reviewed. The readiness checklist shows what is recorded, never that the agency is compliant.
14. **Conversion and Capacity** (left menu). How enquiries became booked, held and signed clients, and what needs a person; who is carrying how much and what is paused and why. Set your own thresholds: nothing is flagged until you do. These are small synthetic numbers, so the pages say when evidence is thin.

## What to tell us

- Which step would you do daily? Which would you never use?
- What do you track that is not here?
- Do you separate setting appointments from closing? How is a setter credited, and when is it final?
- Which date do you count as a win: retainer, signed agreement or settlement?
- What would you need to trust it with a real client?

## What is not real

- Property data, maps, mail and calendar, and identity checks are synthetic stand-ins (see the Integrations page). No provider is connected.
- Call extraction replays recorded answers for these transcripts; a language-model option exists but is not enabled.
- There is no login: whoever has the screen can change anything.
- Real client conversations must not be used: the language-model path runs outside Australia, and identity-check requirements are not settled.
