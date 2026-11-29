# Handoff: general agency toolset, slice A merged (2026-11-29)

**Objective.** James approved building a general agency toolset that each agency configures (issue #86), and said arbi runs it as a dark session. Fixed core objects, per-agency configuration as data, starting profiles. Not a CRM replacement, not marketing automation.

**Done.**
- Slice A (#87) merged: PR #94, merge commit 36438dc, pinned to head 645ab48; `verify` and `full` green. Milestones (retainer received, agreement signed, exchange, settlement, closure) with date, value, source and history; computed ID-check deadline (earlier of exchange + 28 days and settlement - 3 days, AML/CTF Rules 2025 s 6-32(4), information only). Migration 0013, `api/buyers_desk/milestones.py`, `web/src/pages/MilestonesPanel.tsx`, 13 tests.
- Tickets created under #86: B #88 (configuration and profiles, labelled ready-for-agent), C #89 appointments, D #90 credit ledger, E #91 enquiry intake port, F #92 brands and teams, G #93 delivery clarity, H #95 conversion funnel and exceptions.
- Research on branch `research/market-teardown` (not a PR): incumbents and data access, AI-agent era, legislation, primary-source check of the Rules, operating-model pattern (anonymised). Comment trail on #85 and #86.

**Decisions (DECISION/TAKING/REVERSAL are on #86).** Configuration stored per agency as data with fixed core objects. Order: A, B, C, E, D, H, F, G. Credit ledger produces a review list, never pay. Prospecting tactics and account-specific details from the source material stay out of the repo.

**Verification.** `make check` green (169 tests). Real-browser tour of the milestones panel passed. Not verified: AUSTRAC and OAIC wording (AUSTRAC times out, OAIC is behind a bot-check; do not try to bypass); the Act itself was not read.

**Open for James.** Acceptance of #87 in the app (issue stays open). Does Buy Well separate setting from closing, and which date counts as success. Whether to open a PR for the research branch. Real data provider, spend and permitted use remain his.

**Cloud quirks.** Postgres stops on worker restart: `bash /home/user/pgup.sh`. A compound bash command containing a heredoc plus other steps was once refused by a safety check; split into plain steps or use the file tools.

**Next action.** Fresh chat: `/arbi`, then build slice B (#88) with tests first at the HTTP seam; expand-only migration; regenerate the client; browser tour; `make check`; PR with Refs; merge a merge commit pinned to the checked head. Then C (#89, label it ready first).
