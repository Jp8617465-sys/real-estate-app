# Handoff: general agency toolset built (2026-11-29, dark session)

**Objective.** James approved the general agency toolset (#86) and said arbi runs it. All nine slices are built, checked and merged (or in the last PR). James still has to accept them in the app; every slice issue stays open until he does.

**Merged to main (each a merge commit pinned to the checked head, `verify` and `full` green):**
- A #87 milestones and the computed ID-check deadline (PR #94). B #88 agency configuration and profiles (#99). C #89 appointments, held handoff (#100). E #91 enquiry intake port (#101). D #90 credit ledger (#102). H #95 conversion funnel and exceptions (#103). G #93 delivery clarity (#104). I #97 readiness checklist (#105). J #98 capacity and paused mandates (#106).
- F #92 brands and teams: PR #107. Trial-kit refresh (demo seed now shows the toolset; walkthrough steps 9 to 14): PR in the same batch.
- Migrations 0013 to 0021, all expand-only, row-level security, no DELETE grants. 267 API tests plus mypy strict, client drift and front-end build. Every UI slice was driven in a real browser; defects found that way were fixed.

**Decisions** (DECISION/TAKING/REVERSAL on #86): configuration is data per agency over fixed core objects; credit is a review list, never pay; trust accounting and compliance claims stay out; checklist items are templates, not a legal list.

**Not verified.** AUSTRAC and OAIC wording (AUSTRAC times out, OAIC is behind a bot-check; do not try to bypass). The deadline rule is from the AML/CTF Rules text only; the Act was not read. Not legal advice anywhere. Setter pay and which date counts as a win are unknown.

**Waiting on James.**
1. Accept each slice in the app (`make demo`, walkthrough steps 9 to 14) or reorder, cut or change it.
2. Ask Buy Well: do they separate setting from closing, how is a setter credited and when is it final, which date counts as a win, which tools stay outside.
3. Whether to open a PR for the research branch (`research/market-teardown`).
4. Provider, spend and permitted use for any real data feed (nothing is connected).
5. Obtain REA, Domain, Pricefinder and Cotality terms; get legal review (list in `docs/research/market-synthesis-2026-11-19.md`).

**Cloud quirks.** Postgres stops on worker restart: `bash /home/user/pgup.sh`. A compound bash command mixing a heredoc and other steps was once refused by a safety check; use the file tools or plain steps.

**Next action.** Fresh chat, `/arbi`. Read live issue state first. If James has changed or accepted slices, act on that. Otherwise the highest-leverage next work depends on his answers: tailor the defaults (stage names, outcomes, checklist) to Buy Well's reply, then a first real integration choice. Candidate not started: call consent record, decision-use tag on AI outputs, retention schedule (see the synthesis).
