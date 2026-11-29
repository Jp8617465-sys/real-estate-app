# Backup and restore

Two layers, for two jobs. While the product holds **synthetic material only**, both are for practice: the point is that the procedure works before any real client data is allowed (ADR 0004: real client data only in Australia, and James decides when).

## 1. The agency's own export (portability)

What an agency can take out and check for itself. One JSON document of every record the agency holds (people, households, engagements, briefs, appointments, credit, milestones, enquiries, settings and the change log). Delivery plumbing (idempotency keys) is left out. It is read-only: taking an export changes nothing.

- In the app: **Settings > Your data > Download an export**.
- From a terminal: `make backup` (writes `buyers-desk-export.json`; `make backup FILE=name.json` to choose a name).
- Exports are in `.gitignore`. They hold personal information once real data is allowed, so keep them where you keep other client records, in Australia.

**Restore** puts an export back into an empty workspace, all or nothing:

    make reset                          # a fresh, empty local database (this ERASES the local data)
    make restore FILE=buyers-desk-export.json

It refuses when the workspace is not empty, when the file is not a Buyers desk export, when it is from a newer version, when it names an unknown table, or when any row belongs to a different agency. A failure part-way changes nothing.

Practise it: `make demo` loads synthetic data, `make backup`, `make reset`, `make restore`, then open the app and check the engagement counts match.

## 2. A whole-database backup (disaster recovery)

For a hosted install. The export above does not replace this: it carries the agency's records, not the database roles, row-level-security policies or migration history.

- Take a logical backup with `pg_dump --format=custom --no-owner "$DATABASE" > backup.dump` and restore with `pg_restore --no-owner --dbname "$NEW_DATABASE" backup.dump`, then run `python -m buyers_desk.provision` to re-create the restricted application role and confirm migrations are at head.
- Schedule it at least daily; keep several generations; **store the backups in an Australian region** (ADR 0004).
- Test a restore on a schedule. A backup you have not restored is a guess.
- Hosting, storage choice and spend are James's decisions. Nothing here provisions or pays for anything.

## What is not covered yet

- Removing or correcting one person's record on request, and a retention schedule (see `docs/research/market-synthesis-2026-11-19.md`).
- Who viewed what (an access log): comes with sign-in (phase P3).
