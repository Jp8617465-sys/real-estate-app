"""Credit ledger kept separate from ownership (#90).

Entries are append-only. Booking credits the person who booked; holding an appointment credits that same
person. Who owns the engagement later does not matter. A mistake is corrected by a reversal with a reason.
The report is a list for review: it does not calculate pay. Only agencies with a setter role keep credit.
"""
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk.agency_config import load
from buyers_desk.engagements import LOCAL_AGENT, Conn, _read

router = APIRouter(prefix="/api/v1", tags=["credit"])

KINDS = ("qualified", "booked", "held")
DEFINITION = (
    "A held appointment counts once, credited to the person who booked it, unless its entry is reversed. "
    "This is a list for review, not a payment calculation."
)
VIEW = (
    "c.id, c.engagement_id, c.appointment_id, c.kind, c.credited_to, c.reverses, c.reason, c.created_at, c.created_by, "
    "(c.reverses IS NOT NULL) AS is_reversal, "
    "EXISTS (SELECT 1 FROM credit_entries r WHERE r.reverses = c.id) AS reversed"
)


class NewCredit(BaseModel):
    kind: str
    credited_to: str
    appointment_id: UUID | None = None

    @field_validator("credited_to")
    @classmethod
    def named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("say who is credited")
        return v.strip()


class Reversal(BaseModel):
    reason: str

    @field_validator("reason")
    @classmethod
    def has_reason(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a reversal needs a reason")
        return v.strip()


class CreditEntry(BaseModel):
    id: UUID
    engagement_id: UUID
    appointment_id: UUID | None
    kind: str
    credited_to: str
    reverses: UUID | None
    reason: str | None
    created_at: datetime
    created_by: str
    is_reversal: bool
    reversed: bool


class EligibleHeld(BaseModel):
    entry_id: UUID
    appointment_id: UUID
    engagement_id: UUID
    household_name: str
    credited_to: str
    scheduled_at: datetime
    recorded_at: datetime


class Total(BaseModel):
    credited_to: str
    qualified: int
    booked: int
    held: int


class Period(BaseModel):
    start: date
    end: date


class CreditReport(BaseModel):
    period: Period
    definition: str
    entries: list[CreditEntry]
    eligible_held: list[EligibleHeld]
    totals: list[Total]


def uses_credit(conn: Connection) -> bool:
    _, config = load(conn)
    return "setter" in config["roles"]


def _active(conn: Connection, appointment_id: UUID | None, engagement_id: UUID, kind: str) -> bool:
    row = conn.execute(
        text(
            "SELECT 1 FROM credit_entries c WHERE c.kind = :k AND c.reverses IS NULL "
            "AND ((CAST(:a AS uuid) IS NOT NULL AND c.appointment_id = :a) OR (CAST(:a AS uuid) IS NULL AND c.engagement_id = :e AND c.appointment_id IS NULL)) "
            "AND NOT EXISTS (SELECT 1 FROM credit_entries r WHERE r.reverses = c.id)"
        ),
        {"k": kind, "a": appointment_id, "e": engagement_id},
    ).first()
    return row is not None


def _insert(conn: Connection, agency: UUID | None, engagement_id: UUID, appointment_id: UUID | None, kind: str, credited_to: str, reverses: UUID | None = None, reason: str | None = None) -> CreditEntry:
    entry_id = conn.execute(
        text(
            "INSERT INTO credit_entries (agency_id, engagement_id, appointment_id, kind, credited_to, reverses, reason, created_by) "
            "VALUES (:a, :e, :ap, :k, :c, :rv, :rs, :by) RETURNING id"
        ),
        {"a": agency, "e": engagement_id, "ap": appointment_id, "k": kind, "c": credited_to, "rv": reverses, "rs": reason, "by": LOCAL_AGENT},
    ).scalar_one()
    return _entry(conn, entry_id)


def _entry(conn: Connection, entry_id: UUID) -> CreditEntry:
    row = conn.execute(text(f"SELECT {VIEW} FROM credit_entries c WHERE c.id = :id"), {"id": entry_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="No such credit entry")
    return CreditEntry(**row)


def record_booked(conn: Connection, agency: UUID | None, engagement_id: UUID, appointment_id: UUID, booked_by: str) -> None:
    if uses_credit(conn) and not _active(conn, appointment_id, engagement_id, "booked"):
        _insert(conn, agency, engagement_id, appointment_id, "booked", booked_by)


def record_held(conn: Connection, agency: UUID | None, engagement_id: UUID, appointment_id: UUID, booked_by: str) -> None:
    if uses_credit(conn) and not _active(conn, appointment_id, engagement_id, "held"):
        _insert(conn, agency, engagement_id, appointment_id, "held", booked_by)


def reverse_held(conn: Connection, agency: UUID | None, engagement_id: UUID, appointment_id: UUID, reason: str) -> None:
    row = conn.execute(
        text(
            "SELECT c.id, c.credited_to FROM credit_entries c WHERE c.appointment_id = :a AND c.kind = 'held' AND c.reverses IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM credit_entries r WHERE r.reverses = c.id)"
        ),
        {"a": appointment_id},
    ).first()
    if row is not None:
        _insert(conn, agency, engagement_id, appointment_id, "held", row[1], reverses=row[0], reason=reason)


@router.post("/engagements/{engagement_id}/credits", status_code=201, response_model=CreditEntry)
def add_credit(engagement_id: UUID, body: NewCredit, request: Request, conn: Conn) -> CreditEntry:
    _read(conn, engagement_id)
    if not uses_credit(conn):
        raise HTTPException(status_code=409, detail="This agency does not keep setter credit: add the setter role in Settings first")
    if body.kind not in KINDS:
        raise HTTPException(status_code=422, detail=f"Unknown credit kind {body.kind!r}; use qualified, booked or held")
    agency = request.app.state.settings.agency_id
    appointment_id = body.appointment_id if body.kind != "qualified" else None
    if body.kind != "qualified":
        if appointment_id is None:
            raise HTTPException(status_code=422, detail=f"A {body.kind} credit needs the appointment it is for")
        found = conn.execute(text("SELECT engagement_id, outcome FROM appointments WHERE id = :id"), {"id": appointment_id}).first()
        if found is None or found[0] != engagement_id:
            raise HTTPException(status_code=422, detail="That appointment does not belong to this engagement")
        if body.kind == "held" and found[1] != "held":
            raise HTTPException(status_code=422, detail="Only an appointment marked held can be credited as held")
    if _active(conn, appointment_id, engagement_id, body.kind):
        raise HTTPException(status_code=409, detail=f"A {body.kind} credit is already recorded for this {'appointment' if appointment_id else 'engagement'}")
    return _insert(conn, agency, engagement_id, appointment_id, body.kind, body.credited_to)


@router.get("/engagements/{engagement_id}/credits", response_model=list[CreditEntry])
def engagement_credits(engagement_id: UUID, conn: Conn) -> list[CreditEntry]:
    _read(conn, engagement_id)
    rows = conn.execute(text(f"SELECT {VIEW} FROM credit_entries c WHERE c.engagement_id = :e ORDER BY c.created_at, c.id"), {"e": engagement_id}).mappings()
    return [CreditEntry(**r) for r in rows]


@router.post("/credits/{credit_id}/reverse", status_code=201, response_model=CreditEntry)
def reverse(credit_id: UUID, body: Reversal, request: Request, conn: Conn) -> CreditEntry:
    original = _entry(conn, credit_id)
    if original.is_reversal:
        raise HTTPException(status_code=422, detail="A reversal cannot be reversed: add a new credit instead")
    if original.reversed:
        raise HTTPException(status_code=409, detail="That entry is already reversed")
    return _insert(conn, request.app.state.settings.agency_id, original.engagement_id, original.appointment_id, original.kind, original.credited_to, reverses=original.id, reason=body.reason)


@router.get("/credits", response_model=CreditReport)
def report(conn: Conn, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to")) -> CreditReport:
    end = end or date.today()
    start = start or end - timedelta(days=30)
    if start > end:
        raise HTTPException(status_code=422, detail="The period starts after it ends")
    window = {"s": start, "e": end}
    entries = [
        CreditEntry(**r)
        for r in conn.execute(
            text(f"SELECT {VIEW} FROM credit_entries c WHERE c.created_at::date BETWEEN :s AND :e ORDER BY c.created_at, c.id"), window
        ).mappings()
    ]
    held: list[dict[str, Any]] = [
        dict(r)
        for r in conn.execute(
            text(
                "SELECT c.id AS entry_id, c.appointment_id, c.engagement_id, h.name AS household_name, c.credited_to, "
                "a.scheduled_at, c.created_at AS recorded_at FROM credit_entries c "
                "JOIN appointments a ON a.id = c.appointment_id JOIN engagements e ON e.id = c.engagement_id "
                "JOIN households h ON h.id = e.household_id "
                "WHERE c.kind = 'held' AND c.reverses IS NULL AND c.created_at::date BETWEEN :s AND :e "
                "AND NOT EXISTS (SELECT 1 FROM credit_entries r WHERE r.reverses = c.id) ORDER BY a.scheduled_at, c.id"
            ),
            window,
        ).mappings()
    ]
    tallies: dict[str, dict[str, int]] = {}
    for e in entries:
        if e.is_reversal or e.reversed:
            continue
        t = tallies.setdefault(e.credited_to, {"qualified": 0, "booked": 0, "held": 0})
        t[e.kind] += 1
    totals = [Total(credited_to=name, **counts) for name, counts in sorted(tallies.items())]
    return CreditReport(period=Period(start=start, end=end), definition=DEFINITION, entries=entries, eligible_held=[EligibleHeld(**h) for h in held], totals=totals)
