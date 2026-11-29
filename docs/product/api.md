# Product API, version 1

The documented API the app itself uses. The machine-readable contract is `web/openapi.json` (served live at `/openapi.json`, interactive at `/docs`); a front-end type check fails if the app drifts from it. Public third-party access is a separate future decision (north star): today this is for the app, tests and trusted integrations.

## Basics

- **Base path and version:** `/api/v1`. `GET /api/v1` describes the API; `GET /api/v1/health` is an open health check. A breaking change gets a new prefix.
- **Agency scoping:** every resource belongs to an agency, enforced in the database (ADR 0002). One local agency exists today; there is no login yet (decided on the spec issue).
- **Authentication:** none by default. Set `BUYERS_DESK_API_TOKENS` (comma-separated) and every call except `/api/v1` and `/api/v1/health` needs `Authorization: Bearer <token>`; otherwise `401` with `code: unauthorized`. The bundled web app does not send a token, so token mode is for an API-only deployment until logins exist.
- **Errors:** always `{ "detail": ..., "code": ... }`. Codes: `bad_request`, `unauthorized`, `forbidden`, `not_found`, `conflict`, `validation_error`, `idempotency_key_reuse`. A `409` that is a possible duplicate carries `detail.matches`.
- **Paging:** list endpoints take `limit` (1 to 200, default 50) and `offset`, and return the full match count in `X-Total-Count`.
- **Idempotent creates:** send `Idempotency-Key: <unique>` on a `POST`. The same key with the same request replays the first response with `Idempotent-Replay: true`; the same key with a different request is `422 idempotency_key_reuse`. Keys are kept per agency.
- **History:** every created or changed value writes an append-only change-log entry (field, new value, earlier value, source, who, when). Nothing is deleted through the API; removals retire a value and stay in the history.
- **Duplicates are never merged silently:** creating or editing a person, professional or property that matches an existing one by email, mobile or address returns `409` with the matches until the caller resends with `confirm_duplicate: true`.

## Resources

| Area | Paths |
|---|---|
| Clients and households | `/people`, `/people/{id}`, `/people/{id}/relationships`, `/households`, `/households/{id}/members`, `/households/{id}/opportunities` |
| Engagements and pipeline | `/engagements`, `/engagements/{id}`, `/engagements/{id}/stage`, `/pipeline`, `/pipeline/stages` |
| Milestones | `/engagements/{id}/milestones`, `PUT /engagements/{id}/milestones/{kind}`, `/engagements/{id}/milestones/changes`. Kinds: retainer_received, agreement_signed, exchange, settlement, closure. The response carries a computed `id_check_deadline` (AML/CTF Rules 2025 s 6-32(4); information only, not legal advice) |
| Agency configuration | `GET /agency/config`, `PUT /agency/profile`, `PUT /agency/config`, `/agency/config/changes`. Profiles: solo, small_team, setter_closer. An agency edits stage labels, order within a phase and use, roles and appointment outcomes; keys stay fixed |
| Appointments | `POST/GET /engagements/{id}/appointments`, `PUT /appointments/{id}/outcome`, `POST /appointments/{id}/reschedule`, `/engagements/{id}/appointments/changes`. Booking never changes the engagement `owner`; on an agency with setter and closer roles, marking an appointment held hands the engagement to its host and logs it |
| Enquiries | `POST /enquiries` (any source), `POST /enquiries/from-crm` (synthetic sample shape, not a live connection), `GET /enquiries?outcome=`, `GET /enquiries/feeds`, `GET /engagements/{id}/enquiries`. Keeps source and brand; opens an opportunity or logs on the client's open engagement; never overwrites; incomplete enquiries are held for review; the same `source` + `external_id` twice changes nothing |
| Credit | `POST /engagements/{id}/credits`, `GET /engagements/{id}/credits`, `POST /credits/{id}/reverse`, `GET /credits?from=&to=`. Append-only; kept only by agencies with a setter role; booking and holding credit the person who booked; entries are reversed with a reason, never edited; the report is a list for review, not a payment calculation |
| Conversion | `GET /funnel?from=&to=&source=&stalled_days=`. Counts engagements opened by enquiries in the period at each step (opened, booked, held, agreement signed, retainer received, settled) with the rate from the step before, a thin-evidence flag under 5, and an exceptions list. Not revenue or cash |
| Delivery | `GET /engagements/{id}/delivery` (owner and flag, next purchase milestone, specialist checks, brief state with unapproved changes, properties with reasons, who acts next, instructions, client-ready summary), `PUT /engagements/{id}/owner`, `PUT /engagements/{id}/specialist-checks/{kind}` (building, pest, finance, legal: items, never advice), `POST /engagements/{id}/brief/approvals`, `POST/GET /engagements/{id}/instructions` |
| Readiness | `GET /engagements/{id}/readiness`, `PUT /engagements/{id}/readiness/{key}`, `POST /engagements/{id}/benefits`, `GET/PUT /agency/readiness-template`. A per-agency checklist (signed appointment, scope, fees, authority to bid, third-party benefits, ID-check status) with who, when and an evidence reference. A coordination record, not advice; it never states compliance. Sensitive ID-check notes appear only here |
| Capacity | `GET /capacity?max_active=&stale_days=`, `POST /engagements/{id}/pause` (reason: finance, expectations, supply, client_unresponsive, other), `POST /engagements/{id}/resume`. Active engagements per adviser (the owner), time since the last logged communication, paused engagements with a reason, agreement-to-settlement days. Nothing is flagged unless the agency sets a threshold; management measures, not benchmarks. `POST /engagements/{id}/communications` now accepts an optional `occurred_at` |
| Brands and teams | `GET/POST /agency/brands`, `PUT /agency/brands/{key}` (name, team members, active; a brand can be switched off, not removed), `PUT /engagements/{id}/brand`. An enquiry naming a brand places a new opportunity in it. `brand=` filters `/pipeline`, `/engagements`, `/funnel` and `/capacity`; the agency-wide view shows all |
| Today | `GET /today?stale_days=&stalled_days=`. What needs a person across the slices, computed from existing records and linked to each engagement; empty groups are left out; stale-update flags only when a number of days is given. `POST /enquiries/{id}/resolve` completes an enquiry held for review with the missing details, or dismisses it with a reason |
| Export | `GET /export`. Every record the agency holds as one JSON download (not idempotency keys, not other agencies); read-only. `make backup` writes it from a terminal and `make restore` puts it into an empty workspace (all or nothing); see `docs/ops/backup-and-restore.md` |
| Brief | `/engagements/{id}/brief`, `/engagements/{id}/brief/{field}` |
| Properties and shortlist | `/properties`, `/engagements/{id}/properties`, `.../checks` |
| Professionals | `/professionals`, `/engagements/{id}/professionals` |
| Tasks and timeline | `/tasks`, `/tasks/summary`, `/engagements/{id}/timeline` |
| Discovery calls | `/engagements/{id}/intakes`, `/intakes/{id}` and its speaker, decision and finish actions |
| Integrations | `/integrations` and the property, mail and calendar, maps and identity ports (slice 8) |

## Known limits

Provisional pipeline stages; list endpoints count and slice in memory (prototype scale); no rate limiting; no webhooks; no per-user permissions. Real client data stays out of scope until Australian hosting and the AML/CTF rules are decided.
