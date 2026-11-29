"""Appointments with a held outcome and a logged ownership handoff (#89).

Who booked, who hosts and whether it was held are separate facts. Booking never changes the engagement
owner. On an agency with both setter and closer roles, marking an appointment held hands the engagement to
its host and logs it; other agencies do not hand off.
"""
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk import credits
from buyers_desk.agency_config import OUTCOME_LABEL, load
from buyers_desk.engagements import LOCAL_AGENT, Conn, _read
from buyers_desk.schemas import ChangeLogEntry

router = APIRouter(prefix="/api/v1", tags=["appointments"])

COLUMNS = (
    "id, engagement_id, kind, booked_by, host, attendee, scheduled_at, outcome, outcome_changed_by, "
    "outcome_changed_at, created_at"
)


def _aware(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("give the time with its timezone, for example 2026-12-03T10:00:00+11:00")
    return v


class NewAppointment(BaseModel):
    booked_by: str
    host: str
    attendee: str | None = None
    scheduled_at: datetime
    kind: str = "discovery_call"

    @field_validator("booked_by", "host")
    @classmethod
    def named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a name is required")
        return v.strip()

    @field_validator("scheduled_at")
    @classmethod
    def aware(cls, v: datetime) -> datetime:
        return _aware(v)


class Reschedule(BaseModel):
    scheduled_at: datetime

    @field_validator("scheduled_at")
    @classmethod
    def aware(cls, v: datetime) -> datetime:
        return _aware(v)


class OutcomeChoice(BaseModel):
    outcome: str


class Appointment(BaseModel):
    id: UUID
    engagement_id: UUID
    kind: str
    booked_by: str
    host: str
    attendee: str | None
    scheduled_at: datetime
    outcome: str | None
    status: str
    outcome_changed_by: str | None
    outcome_changed_at: datetime | None
    created_at: datetime
    handed_off_to: str | None = None


def _utc(v: datetime) -> datetime:
    return v.astimezone(timezone.utc)


def _view(row: Any, handed_off_to: str | None = None) -> Appointment:
    data = dict(row)
    data["scheduled_at"] = _utc(data["scheduled_at"])
    return Appointment(**data, status=data["outcome"] or "scheduled", handed_off_to=handed_off_to)


def _row(conn: Connection, appointment_id: UUID) -> Any:
    row = conn.execute(text(f"SELECT {COLUMNS} FROM appointments WHERE id = :id"), {"id": appointment_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="No such appointment")
    return row


def _log(conn: Connection, agency: UUID | None, entity: str, entity_id: UUID, field: str, new: Any, earlier: Any, source: dict[str, Any] | None = None) -> None:
    conn.execute(
        text(
            "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
            "VALUES (:a, :e, :i, :f, CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
        ),
        {
            "a": agency, "e": entity, "i": entity_id, "f": field, "n": json.dumps(new),
            "o": json.dumps(earlier) if earlier is not None else None,
            "s": json.dumps(source or {"kind": "entered_by_hand"}), "by": LOCAL_AGENT,
        },
    )


@router.post("/engagements/{engagement_id}/appointments", status_code=201, response_model=Appointment)
def book(engagement_id: UUID, body: NewAppointment, request: Request, conn: Conn) -> Appointment:
    _read(conn, engagement_id)
    agency = request.app.state.settings.agency_id
    clash = conn.execute(
        text(
            "SELECT 1 FROM appointments WHERE engagement_id = :e AND host = :h AND scheduled_at = :t "
            "AND outcome IS DISTINCT FROM 'cancelled'"
        ),
        {"e": engagement_id, "h": body.host, "t": body.scheduled_at},
    ).first()
    if clash:
        raise HTTPException(status_code=409, detail=f"{body.host} is already booked for this engagement at that time")
    row = conn.execute(
        text(
            "INSERT INTO appointments (agency_id, engagement_id, kind, booked_by, host, attendee, scheduled_at) "
            f"VALUES (:a, :e, :k, :b, :h, :at, :t) RETURNING {COLUMNS}"
        ),
        {"a": agency, "e": engagement_id, "k": body.kind, "b": body.booked_by, "h": body.host, "at": (body.attendee or "").strip() or None, "t": body.scheduled_at},
    ).mappings().one()
    _log(conn, agency, "appointment", row["id"], "booked", {"booked_by": body.booked_by, "host": body.host, "scheduled_at": _utc(body.scheduled_at).isoformat()}, None)
    credits.record_booked(conn, agency, engagement_id, row["id"], body.booked_by)
    return _view(row)


@router.get("/engagements/{engagement_id}/appointments", response_model=list[Appointment])
def list_appointments(engagement_id: UUID, conn: Conn) -> list[Appointment]:
    _read(conn, engagement_id)
    rows = conn.execute(text(f"SELECT {COLUMNS} FROM appointments WHERE engagement_id = :e ORDER BY scheduled_at, id"), {"e": engagement_id}).mappings()
    return [_view(r) for r in rows]


@router.put("/appointments/{appointment_id}/outcome", response_model=Appointment)
def set_outcome(appointment_id: UUID, body: OutcomeChoice, request: Request, conn: Conn) -> Appointment:
    row = _row(conn, appointment_id)
    agency = request.app.state.settings.agency_id
    profile_roles, outcomes = _agency_roles_and_outcomes(conn)
    if body.outcome not in OUTCOME_LABEL:
        raise HTTPException(status_code=422, detail=f"Unknown appointment outcome {body.outcome!r}")
    if body.outcome == "rescheduled":
        raise HTTPException(status_code=422, detail="A rescheduled appointment keeps its place: use reschedule with the new time")
    if body.outcome not in outcomes:
        raise HTTPException(status_code=422, detail=f"This agency does not use the outcome {body.outcome!r}")
    if row["outcome"] == body.outcome:
        raise HTTPException(status_code=409, detail=f"This appointment is already {OUTCOME_LABEL[body.outcome].lower()}")
    conn.execute(
        text("UPDATE appointments SET outcome = :o, outcome_changed_by = :by, outcome_changed_at = now() WHERE id = :id"),
        {"o": body.outcome, "by": LOCAL_AGENT, "id": appointment_id},
    )
    _log(conn, agency, "appointment", appointment_id, "outcome", body.outcome, row["outcome"])
    if body.outcome == "held":
        credits.record_held(conn, agency, row["engagement_id"], appointment_id, row["booked_by"])
    elif row["outcome"] == "held":
        credits.reverse_held(conn, agency, row["engagement_id"], appointment_id, f"Appointment outcome changed from held to {body.outcome.replace('_', ' ')}")
    handed_off_to: str | None = None
    if body.outcome == "held" and "setter" in profile_roles and "closer" in profile_roles:
        owner = conn.execute(text("SELECT owner FROM engagements WHERE id = :e"), {"e": row["engagement_id"]}).scalar_one()
        if owner != row["host"]:
            conn.execute(text("UPDATE engagements SET owner = :h WHERE id = :e"), {"h": row["host"], "e": row["engagement_id"]})
            _log(conn, agency, "engagement", row["engagement_id"], "owner", row["host"], owner, {"kind": "appointment_held", "appointment_id": str(appointment_id)})
            handed_off_to = row["host"]
    return _view(_row(conn, appointment_id), handed_off_to)


@router.post("/appointments/{appointment_id}/reschedule", response_model=Appointment)
def reschedule(appointment_id: UUID, body: Reschedule, request: Request, conn: Conn) -> Appointment:
    row = _row(conn, appointment_id)
    _, outcomes = _agency_roles_and_outcomes(conn)
    if "rescheduled" not in outcomes:
        raise HTTPException(status_code=422, detail="This agency does not use rescheduling: cancel and book again")
    if row["outcome"] is not None:
        raise HTTPException(status_code=409, detail=f"A {OUTCOME_LABEL[row['outcome']].lower()} appointment cannot be rescheduled")
    clash = conn.execute(
        text("SELECT 1 FROM appointments WHERE engagement_id = :e AND host = :h AND scheduled_at = :t AND id <> :id AND outcome IS DISTINCT FROM 'cancelled'"),
        {"e": row["engagement_id"], "h": row["host"], "t": body.scheduled_at, "id": appointment_id},
    ).first()
    if clash:
        raise HTTPException(status_code=409, detail=f"{row['host']} is already booked for this engagement at that time")
    if _utc(row["scheduled_at"]) != _utc(body.scheduled_at):
        conn.execute(text("UPDATE appointments SET scheduled_at = :t WHERE id = :id"), {"t": body.scheduled_at, "id": appointment_id})
        _log(conn, request.app.state.settings.agency_id, "appointment", appointment_id, "scheduled_at", _utc(body.scheduled_at).isoformat(), _utc(row["scheduled_at"]).isoformat())
    return _view(_row(conn, appointment_id))


@router.get("/engagements/{engagement_id}/appointments/changes", response_model=list[ChangeLogEntry])
def appointment_changes(engagement_id: UUID, conn: Conn) -> list[ChangeLogEntry]:
    _read(conn, engagement_id)
    rows = conn.execute(
        text(
            "SELECT entity, entity_id, field, new_value, earlier_value, source, changed_by, changed_at FROM change_log "
            "WHERE (entity = 'appointment' AND entity_id IN (SELECT id FROM appointments WHERE engagement_id = :e)) "
            "OR (entity = 'engagement' AND entity_id = :e AND field = 'owner') ORDER BY id"
        ),
        {"e": engagement_id},
    ).mappings()
    return [ChangeLogEntry(**r) for r in rows]


def _agency_roles_and_outcomes(conn: Connection) -> tuple[list[str], list[str]]:
    _, config = load(conn)
    return list(config["roles"]), list(config["appointment_outcomes"])
