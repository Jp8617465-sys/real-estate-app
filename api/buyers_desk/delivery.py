"""Delivery clarity (#93): one page that answers what we agreed to find, what work has been done, what is
blocking progress, and who must act next.

It reads what exists (the brief, the shortlist, milestones, tasks) and adds only what was missing: a named
delivery owner, specialist checks tracked as items (never advice), written bidding instructions and who
approved brief changes.
"""
import json
from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk.engagements import LOCAL_AGENT, Conn, _read
from buyers_desk.milestones import LABELS
from buyers_desk.schemas import Engagement

router = APIRouter(prefix="/api/v1", tags=["delivery"])

CHECKS: list[tuple[str, str]] = [("building", "Building inspection"), ("pest", "Pest inspection"), ("finance", "Finance"), ("legal", "Legal / contract review")]
CHECK_LABEL = dict(CHECKS)
CHECK_STATUSES = ("outstanding", "done", "not_needed")
SPECIALIST_NOTE = "These are items to track, not advice: the agency does not give building, finance, legal or tax advice. The specialist does."
PURCHASE_ORDER = ["agreement_signed", "retainer_received", "exchange", "settlement"]
VIAS = ("client", "agent_on_instruction")
SHORTLISTED = ("shortlisted", "inspecting", "held", "offered", "purchased")
EXCLUDED = ("passed", "missed")


def _named(v: str) -> str:
    if not v.strip():
        raise ValueError("a name is required")
    return v.strip()


class OwnerChoice(BaseModel):
    owner: str

    @field_validator("owner")
    @classmethod
    def named(cls, v: str) -> str:
        return _named(v)


class CheckUpdate(BaseModel):
    status: str
    note: str | None = None


class NewApproval(BaseModel):
    approved_by: str
    via: str
    note: str | None = None

    @field_validator("approved_by")
    @classmethod
    def named(cls, v: str) -> str:
        return _named(v)

    @field_validator("via")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in VIAS:
            raise ValueError("via must be client or agent_on_instruction")
        return v


class NewInstruction(BaseModel):
    instruction: str
    given_by: str
    via: str
    property_id: UUID | None = None

    @field_validator("instruction", "given_by")
    @classmethod
    def named(cls, v: str) -> str:
        return _named(v)

    @field_validator("via")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in VIAS:
            raise ValueError("via must be client or agent_on_instruction")
        return v


class Instruction(BaseModel):
    id: UUID
    engagement_id: UUID
    property_id: UUID | None
    instruction: str
    given_by: str
    via: str
    given_at: datetime


class Approval(BaseModel):
    id: UUID
    approved_by: str
    via: str
    note: str | None
    approved_at: datetime


class SpecialistCheck(BaseModel):
    kind: str
    label: str
    status: str
    note: str | None
    updated_at: datetime | None


class NextMilestone(BaseModel):
    key: str
    label: str


class BriefValueNow(BaseModel):
    field: str
    subject: str | None
    value: str
    source: str | None
    recorded_at: datetime


class BriefChange(BaseModel):
    field: str
    value: str
    recorded_at: datetime


class BriefState(BaseModel):
    current_values: list[BriefValueNow]
    last_approval: Approval | None
    unapproved_changes: list[BriefChange]
    flag: str | None


class PropertyLine(BaseModel):
    address: str
    status: str
    reason: str | None
    needs_reason: bool


class Properties(BaseModel):
    shortlisted: list[PropertyLine]
    excluded: list[PropertyLine]
    considering: list[PropertyLine]
    reviewed_count: int


class NextAction(BaseModel):
    title: str
    owner: str
    due_on: date | None
    due_text: str | None


class Delivery(BaseModel):
    owner: str | None
    owner_flag: str | None
    next_milestone: NextMilestone | None
    specialist_checks: list[SpecialistCheck]
    outstanding_checks: int
    specialist_note: str
    brief: BriefState
    properties: Properties
    who_acts_next: list[NextAction]
    instructions: list[Instruction]
    client_summary: list[str]


def _log_owner(conn: Connection, agency: UUID | None, engagement_id: UUID, new: str, earlier: str | None) -> None:
    conn.execute(
        text(
            "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
            "VALUES (:a, 'engagement', :i, 'owner', CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
        ),
        {"a": agency, "i": engagement_id, "n": json.dumps(new), "o": json.dumps(earlier) if earlier else None, "s": json.dumps({"kind": "entered_by_hand"}), "by": LOCAL_AGENT},
    )


@router.put("/engagements/{engagement_id}/owner", response_model=Engagement)
def set_owner(engagement_id: UUID, body: OwnerChoice, request: Request, conn: Conn) -> Engagement:
    current = _read(conn, engagement_id)
    if current.owner != body.owner:
        conn.execute(text("UPDATE engagements SET owner = :o WHERE id = :e"), {"o": body.owner, "e": engagement_id})
        _log_owner(conn, request.app.state.settings.agency_id, engagement_id, body.owner, current.owner)
    return _read(conn, engagement_id)


@router.put("/engagements/{engagement_id}/specialist-checks/{kind}", response_model=list[SpecialistCheck])
def set_specialist_check(engagement_id: UUID, kind: str, body: CheckUpdate, request: Request, conn: Conn) -> list[SpecialistCheck]:
    _read(conn, engagement_id)
    if kind not in CHECK_LABEL:
        raise HTTPException(status_code=404, detail=f"No such specialist check {kind!r}")
    if body.status not in CHECK_STATUSES:
        raise HTTPException(status_code=422, detail="Status must be outstanding, done or not_needed")
    conn.execute(
        text(
            "INSERT INTO specialist_checks (agency_id, engagement_id, kind, status, note, updated_by) VALUES (:a, :e, :k, :s, :n, :by) "
            "ON CONFLICT (engagement_id, kind) DO UPDATE SET status = :s, note = :n, updated_by = :by, updated_at = now()"
        ),
        {"a": request.app.state.settings.agency_id, "e": engagement_id, "k": kind, "s": body.status, "n": (body.note or "").strip() or None, "by": LOCAL_AGENT},
    )
    return _checks(conn, engagement_id)


def _checks(conn: Connection, engagement_id: UUID) -> list[SpecialistCheck]:
    rows = {r["kind"]: r for r in conn.execute(text("SELECT kind, status, note, updated_at FROM specialist_checks WHERE engagement_id = :e"), {"e": engagement_id}).mappings()}
    return [
        SpecialistCheck(kind=k, label=label, status=rows[k]["status"] if k in rows else "outstanding", note=rows[k]["note"] if k in rows else None, updated_at=rows[k]["updated_at"] if k in rows else None)
        for k, label in CHECKS
    ]


@router.post("/engagements/{engagement_id}/brief/approvals", status_code=201, response_model=Approval)
def approve_brief(engagement_id: UUID, body: NewApproval, request: Request, conn: Conn) -> Approval:
    _read(conn, engagement_id)
    row = conn.execute(
        text("INSERT INTO brief_approvals (agency_id, engagement_id, approved_by, via, note) VALUES (:a, :e, :by, :v, :n) RETURNING id, approved_by, via, note, approved_at"),
        {"a": request.app.state.settings.agency_id, "e": engagement_id, "by": body.approved_by, "v": body.via, "n": (body.note or "").strip() or None},
    ).mappings().one()
    return Approval(**row)


@router.post("/engagements/{engagement_id}/instructions", status_code=201, response_model=Instruction)
def add_instruction(engagement_id: UUID, body: NewInstruction, request: Request, conn: Conn) -> Instruction:
    _read(conn, engagement_id)
    if body.property_id is not None and conn.execute(text("SELECT 1 FROM properties WHERE id = :p"), {"p": body.property_id}).first() is None:
        raise HTTPException(status_code=422, detail="That property is not known to this agency")
    row = conn.execute(
        text(
            "INSERT INTO bidding_instructions (agency_id, engagement_id, property_id, instruction, given_by, via) VALUES (:a, :e, :p, :i, :g, :v) "
            "RETURNING id, engagement_id, property_id, instruction, given_by, via, given_at"
        ),
        {"a": request.app.state.settings.agency_id, "e": engagement_id, "p": body.property_id, "i": body.instruction, "g": body.given_by, "v": body.via},
    ).mappings().one()
    return Instruction(**row)


def _instructions(conn: Connection, engagement_id: UUID) -> list[Instruction]:
    rows = conn.execute(
        text("SELECT id, engagement_id, property_id, instruction, given_by, via, given_at FROM bidding_instructions WHERE engagement_id = :e ORDER BY given_at, id"),
        {"e": engagement_id},
    ).mappings()
    return [Instruction(**r) for r in rows]


@router.get("/engagements/{engagement_id}/instructions", response_model=list[Instruction])
def list_instructions(engagement_id: UUID, conn: Conn) -> list[Instruction]:
    _read(conn, engagement_id)
    return _instructions(conn, engagement_id)


def _brief(conn: Connection, engagement_id: UUID) -> BriefState:
    current = [
        BriefValueNow(field=r["field"], subject=r["subject"], value=r["value"], source=r["label"], recorded_at=r["created_at"])
        for r in conn.execute(
            text("SELECT field, subject, value, source->>'label' AS label, created_at FROM record_values WHERE engagement_id = :e AND current ORDER BY created_at, id"),
            {"e": engagement_id},
        ).mappings()
    ]
    approval_row = conn.execute(
        text("SELECT id, approved_by, via, note, approved_at FROM brief_approvals WHERE engagement_id = :e ORDER BY approved_at DESC, id DESC LIMIT 1"), {"e": engagement_id}
    ).mappings().first()
    approval = Approval(**approval_row) if approval_row else None
    since = approval.approved_at if approval else None
    changes = [
        BriefChange(field=r["field"], value=r["value"], recorded_at=r["created_at"])
        for r in conn.execute(
            text("SELECT field, value, created_at FROM record_values WHERE engagement_id = :e AND (CAST(:t AS timestamptz) IS NULL OR created_at > :t) ORDER BY created_at, id"),
            {"e": engagement_id, "t": since},
        ).mappings()
    ]
    flag = None
    if changes:
        n = len(changes)
        noun = "brief change has" if n == 1 else "brief changes have"
        flag = f"{n} {noun} not been approved by a client or on their instruction" + (" since the last approval." if approval else " yet.")
    return BriefState(current_values=current, last_approval=approval, unapproved_changes=changes, flag=flag)


def _properties(conn: Connection, engagement_id: UUID) -> Properties:
    rows = conn.execute(
        text(
            "SELECT p.address_line, ep.status, NULLIF(btrim(coalesce(ep.reasons, '')), '') AS reason FROM engagement_properties ep "
            "JOIN properties p ON p.id = ep.property_id WHERE ep.engagement_id = :e ORDER BY ep.created_at, ep.id"
        ),
        {"e": engagement_id},
    ).mappings().all()

    def line(r: Any) -> PropertyLine:
        return PropertyLine(address=r["address_line"], status=r["status"], reason=r["reason"], needs_reason=r["reason"] is None)

    return Properties(
        shortlisted=[line(r) for r in rows if r["status"] in SHORTLISTED],
        excluded=[line(r) for r in rows if r["status"] in EXCLUDED],
        considering=[line(r) for r in rows if r["status"] == "considering"],
        reviewed_count=len(rows),
    )


def _summary(p: Properties) -> list[str]:
    if p.reviewed_count == 0:
        return ["No properties have been reviewed yet."]
    noun = "property" if p.reviewed_count == 1 else "properties"
    lines = [f"We have reviewed {p.reviewed_count} {noun} for you."]

    def render(items: list[PropertyLine]) -> str:
        return "; ".join(f"{i.address} ({i.reason or 'no reason recorded'})" for i in items)

    if p.shortlisted:
        lines.append(f"Shortlisted: {render(p.shortlisted)}.")
    if p.excluded:
        lines.append(f"Not taken forward: {render(p.excluded)}.")
    if p.considering:
        lines.append(f"Still being considered: {', '.join(i.address for i in p.considering)}.")
    bought = [i for i in p.shortlisted if i.status == "purchased"]
    lines.append(f"A purchase has been recorded: {', '.join(i.address for i in bought)}." if bought else "No purchase has been made yet.")
    return lines


@router.get("/engagements/{engagement_id}/delivery", response_model=Delivery)
def get_delivery(engagement_id: UUID, conn: Conn) -> Delivery:
    engagement = _read(conn, engagement_id)
    recorded = {r[0] for r in conn.execute(text("SELECT kind FROM engagement_milestones WHERE engagement_id = :e AND superseded_at IS NULL"), {"e": engagement_id})}
    next_key = next((k for k in PURCHASE_ORDER if k not in recorded), None)
    checks = _checks(conn, engagement_id)
    properties = _properties(conn, engagement_id)
    actions = [
        NextAction(**r)
        for r in conn.execute(
            text("SELECT title, owner, due_on, due_text FROM tasks WHERE engagement_id = :e AND done_at IS NULL ORDER BY due_on NULLS LAST, created_at, id LIMIT 5"),
            {"e": engagement_id},
        ).mappings()
    ]
    return Delivery(
        owner=engagement.owner,
        owner_flag=None if engagement.owner else "No delivery owner is set: name who is responsible for this buyer's search and purchase.",
        next_milestone=NextMilestone(key=next_key, label=LABELS[next_key]) if next_key else None,
        specialist_checks=checks,
        outstanding_checks=sum(1 for c in checks if c.status == "outstanding"),
        specialist_note=SPECIALIST_NOTE,
        brief=_brief(conn, engagement_id),
        properties=properties,
        who_acts_next=actions,
        instructions=_instructions(conn, engagement_id),
        client_summary=_summary(properties),
    )
