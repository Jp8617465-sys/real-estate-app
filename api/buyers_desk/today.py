"""Today (#109): one page that gathers what needs a person across the slices.

Every item is computed from existing records (nothing new is stored) and links to its engagement. Groups with
nothing in them are left out. Stale-update flags appear only when a number of days is given: the agency decides.
"""
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from buyers_desk.delivery import _brief
from buyers_desk.engagements import Conn
from buyers_desk.funnel import _exceptions
from buyers_desk.milestones import _view as milestone_view
from buyers_desk.readiness import SEARCH_STAGES
from buyers_desk.readiness import _view as readiness_view

router = APIRouter(prefix="/api/v1", tags=["today"])

GROUPS: list[tuple[str, str, bool]] = [
    ("enquiry_needs_review", "Enquiries held for review", False),
    ("appointment_needs_outcome", "Appointments with no outcome", False),
    ("held_not_signed", "Held, no signed agreement", False),
    ("no_show_without_followup", "Missed, nothing booked after", False),
    ("duplicate_booking", "Booked twice for the same time", False),
    ("not_ready", "Search under way, not ready", False),
    ("id_check_due", "ID check due (computed)", False),
    ("brief_unapproved", "Brief changes not approved", False),
    ("no_owner", "No delivery owner", False),
    ("overdue_tasks", "Overdue tasks", False),
    ("stale_update", "No recent client update", False),
    ("paused", "Paused (for information)", True),
]
ID_CHECK_DAYS = 14
COMING_UP_DAYS = 7


class Item(BaseModel):
    kind: str
    engagement_id: UUID | None
    household_name: str | None
    title: str
    detail: str
    due_on: date | None = None
    overdue: bool = False


class Group(BaseModel):
    key: str
    title: str
    informational: bool
    count: int
    items: list[Item]


class ComingUp(BaseModel):
    appointment_id: UUID
    engagement_id: UUID
    household_name: str
    host: str
    scheduled_at: datetime


class Thresholds(BaseModel):
    stale_days: int | None
    stalled_days: int


class Today(BaseModel):
    as_of: date
    total: int
    message: str
    thresholds: Thresholds
    groups: list[Group]
    coming_up: list[ComingUp]


@router.get("/today", response_model=Today)
def get_today(
    conn: Conn,
    stale_days: int | None = Query(None, ge=0, le=365),
    stalled_days: int = Query(14, ge=0, le=365),
) -> Today:
    today = date.today()
    engagements = {
        r["id"]: dict(r)
        for r in conn.execute(
            text("SELECT e.id, e.stage, e.owner, h.name AS household_name FROM engagements e JOIN households h ON h.id = e.household_id WHERE e.stage <> 'closed' ORDER BY e.created_at, e.id")
        ).mappings()
    }
    found: dict[str, list[Item]] = {key: [] for key, _, _ in GROUPS}

    def add(kind: str, engagement_id: UUID | None, title: str, detail: str, due_on: date | None = None, overdue: bool = False) -> None:
        household = engagements[engagement_id]["household_name"] if engagement_id in engagements else None
        found[kind].append(Item(kind=kind, engagement_id=engagement_id, household_name=household, title=title, detail=detail, due_on=due_on, overdue=overdue))

    for r in conn.execute(text("SELECT id, name, reason FROM enquiries WHERE outcome = 'needs_review' AND resolved_at IS NULL ORDER BY received_at, id")).mappings():
        add("enquiry_needs_review", None, r["name"] or "No name given", r["reason"])

    for r in conn.execute(
        text("SELECT engagement_id, host, scheduled_at FROM appointments WHERE outcome IS NULL AND scheduled_at < now() ORDER BY scheduled_at, id")
    ).mappings():
        if r["engagement_id"] in engagements:
            add("appointment_needs_outcome", r["engagement_id"], f"Appointment with {r['host']}", f"Scheduled for {r['scheduled_at'].date().isoformat()} and no outcome recorded.")

    for ex in _exceptions(conn, None, {"s": date(2000, 1, 1), "e": date(2999, 12, 31)}, stalled_days):
        if ex.kind in found and ex.engagement_id in engagements:
            add(ex.kind, ex.engagement_id, ex.household_name or "", ex.detail)

    for eid, e in engagements.items():
        ready = readiness_view(conn, eid)
        if ready.not_ready_flag:
            add("not_ready", eid, e["household_name"], ready.not_ready_flag)
        brief = _brief(conn, eid)
        if brief.flag:
            add("brief_unapproved", eid, e["household_name"], brief.flag)
        if e["stage"] in SEARCH_STAGES and not e["owner"]:
            add("no_owner", eid, e["household_name"], "A search is under way and no one is named as responsible for it.")
        deadline = milestone_view(conn, eid).id_check_deadline
        id_item = next((i for i in ready.items if i.key == "id_check"), None)
        if deadline.date and deadline.date <= today + timedelta(days=ID_CHECK_DAYS) and (id_item is None or id_item.status == "not_done"):
            late = deadline.date < today
            add("id_check_due", eid, e["household_name"], f"{'Overdue: computed ' if late else 'Computed '}ID-check date {deadline.date.isoformat()} from exchange and settlement. Information only, not legal advice.", deadline.date, late)

    for r in conn.execute(text("SELECT title, owner, due_on, engagement_id FROM tasks WHERE done_at IS NULL AND due_on < current_date ORDER BY due_on, created_at, id")).mappings():
        if r["engagement_id"] is None or r["engagement_id"] in engagements:
            add("overdue_tasks", r["engagement_id"], r["title"], f"{r['owner']} · due {r['due_on'].isoformat()}", r["due_on"], True)

    paused = {r["engagement_id"]: dict(r) for r in conn.execute(text("SELECT engagement_id, reason, note, (current_date - paused_at::date) AS days FROM engagement_pauses WHERE resumed_at IS NULL")).mappings()}
    for eid, p in paused.items():
        if eid in engagements:
            note = f" · {p['note']}" if p["note"] else ""
            add("paused", eid, engagements[eid]["household_name"], f"Paused for {p['days']} day(s): {p['reason'].replace('_', ' ')}{note}")

    if stale_days is not None:
        for r in conn.execute(text("SELECT e.id, (current_date - (SELECT max(c.occurred_at) FROM communications c WHERE c.engagement_id = e.id)::date) AS days FROM engagements e WHERE e.stage <> 'closed' ORDER BY e.created_at, e.id")).mappings():
            if r["id"] in paused:
                continue
            if r["days"] is None or r["days"] >= stale_days:
                add("stale_update", r["id"], engagements[r["id"]]["household_name"], "No update has been recorded for this engagement." if r["days"] is None else f"{r['days']} days since the last update.")

    groups = [Group(key=key, title=title, informational=info, count=len(found[key]), items=found[key]) for key, title, info in GROUPS if found[key]]
    total = sum(g.count for g in groups if not g.informational)
    coming: list[dict[str, Any]] = [
        dict(r)
        for r in conn.execute(
            text(
                "SELECT a.id AS appointment_id, a.engagement_id, h.name AS household_name, a.host, a.scheduled_at FROM appointments a "
                "JOIN engagements e ON e.id = a.engagement_id JOIN households h ON h.id = e.household_id "
                "WHERE a.outcome IS NULL AND a.scheduled_at >= now() AND a.scheduled_at < now() + make_interval(days => :d) AND e.stage <> 'closed' ORDER BY a.scheduled_at, a.id"
            ),
            {"d": COMING_UP_DAYS},
        ).mappings()
    ]
    return Today(
        as_of=today,
        total=total,
        message="Nothing needs attention right now." if total == 0 else f"{total} thing{'s' if total != 1 else ''} need a person.",
        thresholds=Thresholds(stale_days=stale_days, stalled_days=stalled_days),
        groups=groups,
        coming_up=[ComingUp(**c) for c in coming],
    )
