"""Engagement milestones and the delayed ID-check deadline they drive (#87).

Retainer received, agreement signed, exchange, settlement and closure are separate facts with their own
date, value and source. A retainer is never settlement or closed revenue. The deadline is computed from
AML/CTF Rules 2025 s 6-32(4); it is information for the agent and their adviser, not legal advice.
"""
import json
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from buyers_desk.engagements import LOCAL_AGENT, Conn, _read
from buyers_desk.schemas import ChangeLogEntry

router = APIRouter(prefix="/api/v1", tags=["milestones"])

KINDS: list[tuple[str, str]] = [
    ("retainer_received", "Retainer received"),
    ("agreement_signed", "Agreement signed"),
    ("exchange", "Exchange of contracts"),
    ("settlement", "Settlement"),
    ("closure", "Closure"),
]
LABELS = dict(KINDS)
DEFAULT_SOURCE = "entered by hand"
RULE = "AML/CTF Rules 2025 s 6-32(4): the earlier of 28 days after exchange and 3 days before the initially agreed settlement day"
NOTE = "Computed from the dates recorded here. Information only, not legal advice: confirm with your adviser."


class MilestoneRecord(BaseModel):
    occurred_on: date
    value_aud: int | None = Field(default=None, ge=0)
    source: str | None = None


class MilestoneVersion(BaseModel):
    occurred_on: date
    value_aud: int | None
    source: str
    recorded_at: datetime


class MilestoneView(BaseModel):
    kind: str
    label: str
    occurred_on: date | None
    value_aud: int | None
    source: str | None
    recorded_at: datetime | None
    history: list[MilestoneVersion]


class IdCheckDeadline(BaseModel):
    date: date | None
    basis: str | None
    computed: bool
    rule: str
    note: str
    reason: str | None


class Milestones(BaseModel):
    milestones: list[MilestoneView]
    id_check_deadline: IdCheckDeadline


def id_check_deadline(exchange: date | None, settlement: date | None) -> IdCheckDeadline:
    """Earlier of exchange + 28 days and settlement - 3 days, using whichever dates exist."""
    options: list[tuple[date, str]] = []
    if exchange is not None:
        options.append((exchange + timedelta(days=28), "exchange_plus_28"))
    if settlement is not None:
        options.append((settlement - timedelta(days=3), "settlement_minus_3"))
    if not options:
        return IdCheckDeadline(
            date=None, basis=None, computed=False, rule=RULE, note=NOTE,
            reason="Record the exchange or settlement date to see the deadline.",
        )
    when, basis = min(options)
    return IdCheckDeadline(date=when, basis=basis, computed=True, rule=RULE, note=NOTE, reason=None)


def _rows(conn: Any, engagement_id: UUID) -> list[Any]:
    return list(
        conn.execute(
            text(
                "SELECT kind, occurred_on, value_aud, source, recorded_at, superseded_at FROM engagement_milestones "
                "WHERE engagement_id = :e ORDER BY recorded_at, id"
            ),
            {"e": engagement_id},
        ).mappings()
    )


def _view(conn: Any, engagement_id: UUID) -> Milestones:
    rows = _rows(conn, engagement_id)
    out: list[MilestoneView] = []
    current_dates: dict[str, date] = {}
    for kind, label in KINDS:
        mine = [r for r in rows if r["kind"] == kind]
        current = next((r for r in mine if r["superseded_at"] is None), None)
        history = [MilestoneVersion(occurred_on=r["occurred_on"], value_aud=r["value_aud"], source=r["source"], recorded_at=r["recorded_at"]) for r in mine if r["superseded_at"] is not None]
        if current is not None:
            current_dates[kind] = current["occurred_on"]
        out.append(
            MilestoneView(
                kind=kind, label=label,
                occurred_on=current["occurred_on"] if current else None,
                value_aud=current["value_aud"] if current else None,
                source=current["source"] if current else None,
                recorded_at=current["recorded_at"] if current else None,
                history=history,
            )
        )
    return Milestones(milestones=out, id_check_deadline=id_check_deadline(current_dates.get("exchange"), current_dates.get("settlement")))


def _log(conn: Any, agency: UUID | None, engagement_id: UUID, field: str, new: Any, earlier: Any) -> None:
    conn.execute(
        text(
            "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
            "VALUES (:a, 'engagement', :i, :f, CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
        ),
        {
            "a": agency, "i": engagement_id, "f": field, "n": json.dumps(new),
            "o": json.dumps(earlier) if earlier is not None else None,
            "s": json.dumps({"kind": "entered_by_hand"}), "by": LOCAL_AGENT,
        },
    )


@router.get("/engagements/{engagement_id}/milestones", response_model=Milestones)
def get_milestones(engagement_id: UUID, conn: Conn) -> Milestones:
    _read(conn, engagement_id)
    return _view(conn, engagement_id)


@router.put("/engagements/{engagement_id}/milestones/{kind}", response_model=Milestones)
def record_milestone(engagement_id: UUID, kind: str, body: MilestoneRecord, request: Request, conn: Conn) -> Milestones:
    if kind not in LABELS:
        raise HTTPException(status_code=404, detail=f"No such milestone {kind!r}")
    _read(conn, engagement_id)
    agency = request.app.state.settings.agency_id
    source = (body.source or "").strip() or DEFAULT_SOURCE
    current = {r["kind"]: r for r in _rows(conn, engagement_id) if r["superseded_at"] is None}
    if kind == "settlement" and "exchange" in current and body.occurred_on < current["exchange"]["occurred_on"]:
        raise HTTPException(status_code=422, detail="Settlement must be on or after exchange of contracts")
    if kind == "exchange" and "settlement" in current and body.occurred_on > current["settlement"]["occurred_on"]:
        raise HTTPException(status_code=422, detail="Exchange of contracts must be on or before settlement (it is recorded as after exchange today)")
    earlier = current.get(kind)
    if earlier is not None and (earlier["occurred_on"], earlier["value_aud"], earlier["source"]) == (body.occurred_on, body.value_aud, source):
        return _view(conn, engagement_id)
    if earlier is not None:
        conn.execute(
            text("UPDATE engagement_milestones SET superseded_at = now() WHERE engagement_id = :e AND kind = :k AND superseded_at IS NULL"),
            {"e": engagement_id, "k": kind},
        )
    conn.execute(
        text(
            "INSERT INTO engagement_milestones (agency_id, engagement_id, kind, occurred_on, value_aud, source) "
            "VALUES (:a, :e, :k, :d, :v, :s)"
        ),
        {"a": agency, "e": engagement_id, "k": kind, "d": body.occurred_on, "v": body.value_aud, "s": source},
    )
    if earlier is None or earlier["occurred_on"] != body.occurred_on:
        _log(conn, agency, engagement_id, f"milestone.{kind}", body.occurred_on.isoformat(), earlier["occurred_on"].isoformat() if earlier else None)
    if (earlier["value_aud"] if earlier else None) != body.value_aud:
        _log(conn, agency, engagement_id, f"milestone.{kind}.value", body.value_aud, earlier["value_aud"] if earlier else None)
    return _view(conn, engagement_id)


@router.get("/engagements/{engagement_id}/milestones/changes", response_model=list[ChangeLogEntry])
def milestone_changes(engagement_id: UUID, conn: Conn) -> list[ChangeLogEntry]:
    _read(conn, engagement_id)
    rows = conn.execute(
        text(
            "SELECT entity, entity_id, field, new_value, earlier_value, source, changed_by, changed_at FROM change_log "
            "WHERE entity = 'engagement' AND entity_id = :id AND field LIKE 'milestone.%' ORDER BY id"
        ),
        {"id": engagement_id},
    ).mappings()
    return [ChangeLogEntry(**r) for r in rows]
