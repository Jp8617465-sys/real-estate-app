# Handoff: Product v1, P3 is next (2026-11-29)

**Objective.** James approved everything and gave full authority: turn the ten slices into a product (plan on #86).

**Done.** P1 Today (PR #110): landing page of what needs a person, grouped menu, enquiry resolution, Review page for acceptance; #109 stays open until James uses it. P2 export and restore (PR #112, issue #111): download, `make backup`, `make restore`, runbook `docs/ops/backup-and-restore.md`. Both merged, both CI jobs green on the merged head. 290 API tests.

**Decisions.** Red-team reordered the plan (see #86). Security review reshaped P3: `docs/adr/0005-sign-in-and-tenancy.md` (proposed). P3 is four phases, hardening first. P2 started before P1's acceptance because it is independent and synthetic; recorded on #111.

**Next action (P3a, no sign-in yet).** Tests first, then: a catalogue test that every table with `agency_id` has row-level security enabled and forced, an `agency_only` policy and no DELETE grant; `FORCE ROW LEVEL SECURITY` migration (the restore tool in `api/buyers_desk/backup.py` must then set `app.agency_id`; conftest truncates as owner, which FORCE does not block); startup guard in `create_app` refusing a superuser, `rolbypassrls` or table-owner app role; strip `input` and `ctx` from validation errors (`api/buyers_desk/contract.py`); `no-store` and security headers on `/api`; idempotency TTL; exclude future credential tables from export and refuse them on restore. Then P3b to P3d per the ADR.

**Waiting on James.** Accept slices #87 to #98 and P1 (#109) in the app (Review page); the Buy Well questions (setting vs closing, setter credit, success date); a PR for `research/market-teardown`; the real-data decision, hosting and spend, MFA provider, legal review (list in the ADR).

**Not verified.** AUSTRAC and OAIC wording (AUSTRAC times out, OAIC is bot-checked: do not bypass); the ID-check deadline follows the Rules text only; the security review is advice, not an audit.

**Cloud quirks.** Postgres stops on worker restart: `bash /home/user/pgup.sh`, or start the cluster, set `trust` in `pg_hba.conf` and create a superuser role for the OS user. A compound bash command mixing a heredoc with other steps was once refused by a safety check; use the file tools.

**Context.** Unavailable; one bounded phase per fresh chat. Open a fresh chat, run `/arbi`, read live issue state first.
