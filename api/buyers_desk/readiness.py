"""Engagement readiness checklist (#97): what should be in place before and while the agent works.

A per-agency template (so states and agencies can differ), per-engagement status with who, when and an
evidence reference, and third-party benefits with disclosure. It is a coordination record: it never says an
agency is compliant, and the ID-check deadline is slice A's computed date. Sensitive ID-check notes appear
only here, never in the delivery view or the client-facing summary.
"""
import json
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk.engagements import LOCAL_AGENT, Conn, _read
from buyers_desk.milestones import IdCheckDeadline
from buyers_desk.milestones import _view as milestone_view

router = APIRouter(prefix="/api/v1", tags=["readiness"])

DEFAULT_ITEMS: list[tuple[str, str]] = [
    ("appointment_signed", "Written appointment signed, with an accessible copy"),
    ("scope_agreed", "Scope and restrictions agreed"),
    ("fees_agreed", "Fee structure and payment dates agreed"),
    ("authority_to_bid", "Authority to negotiate or bid recorded"),
    ("benefits_disclosed", "Expected third-party benefits disclosed and acknowledged"),
    ("id_check", "ID-check status recorded (reviewer, what is outstanding)"),
]
DEFAULT_KEYS = [k for k, _ in DEFAULT_ITEMS]
SENSITIVE = {"id_check"}
STATUSES = ("not_done", "done", "not_applicable")
CUSTOM = re.compile(r"^custom:[a-z0-9_]{1,40}$")
NOTE = (
    "This is a coordination record and not advice: it shows what has been recorded, not whether the agency "
    "meets any legal requirement. Confirm requirements for your state and service with your adviser."
)
SEARCH_STAGES = ("searching", "due_diligence", "purchasing")
SHORTLISTED = ("shortlisted", "inspecting", "held", "offered", "purchased")


class TemplateItem(BaseModel):
    key: str
    label: str
    enabled: bool = True


class TemplateView(TemplateItem):
    default: bool


class TemplateEdit(BaseModel):
    items: list[TemplateItem]


class ItemUpdate(BaseModel):
    status: str
    evidence_ref: str | None = None
    reviewer: str | None = None
    note: str | None = None


class ItemView(BaseModel):
    key: str
    label: str
    status: str
    evidence_ref: str | None
    reviewer: str | None
    note: str | None
    sensitive: bool
    updated_by: str | None
    updated_at: datetime | None


class NewBenefit(BaseModel):
    provider: str
    benefit: str
    disclosed: bool
    acknowledged: bool
    client_chose_freely: bool

    @field_validator("provider", "benefit")
    @classmethod
    def present(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("this is required")
        return v.strip()


class Benefit(NewBenefit):
    id: UUID
    recorded_by: str
    recorded_at: datetime


class Readiness(BaseModel):
    items: list[ItemView]
    ready: bool
    not_ready_flag: str | None
    id_check_deadline: IdCheckDeadline
    benefits: list[Benefit]
    benefits_needing_attention: int
    note: str


def _clean(v: str | None) -> str | None:
    return (v or "").strip() or None


def _template(conn: Connection) -> list[TemplateView]:
    rows = conn.execute(text("SELECT key, label, enabled FROM readiness_template_items ORDER BY position, key")).mappings().all()
    if not rows:
        return [TemplateView(key=k, label=label, enabled=True, default=True) for k, label in DEFAULT_ITEMS]
    return [TemplateView(key=r["key"], label=r["label"], enabled=r["enabled"], default=r["key"] in DEFAULT_KEYS) for r in rows]


@router.get("/agency/readiness-template", response_model=list[TemplateView])
def get_template(conn: Conn) -> list[TemplateView]:
    return _template(conn)


@router.put("/agency/readiness-template", response_model=list[TemplateView])
def put_template(body: TemplateEdit, request: Request, conn: Conn) -> list[TemplateView]:
    keys = [i.key for i in body.items]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="Each checklist item can appear only once")
    missing = [k for k in DEFAULT_KEYS if k not in keys]
    if missing:
        raise HTTPException(status_code=422, detail=f"Send every standard item; missing {missing[0]!r}. Switch an item off instead of leaving it out")
    for i in body.items:
        if i.key not in DEFAULT_KEYS and not CUSTOM.match(i.key):
            raise HTTPException(status_code=422, detail=f"A custom item key looks like custom:referral_check, not {i.key!r}")
        if not i.label.strip() or len(i.label.strip()) > 120:
            raise HTTPException(status_code=422, detail="Give every item a label of 1 to 120 characters")
    existing = {t.key for t in _template(conn)}
    gone = [k for k in existing if k not in keys]
    if gone:
        raise HTTPException(status_code=422, detail=f"Custom item {gone[0]!r} can be switched off but not removed")
    agency = request.app.state.settings.agency_id
    earlier = [t.model_dump(exclude={"default"}) for t in _template(conn)]
    for position, i in enumerate(body.items):
        conn.execute(
            text(
                "INSERT INTO readiness_template_items (agency_id, key, label, position, enabled) VALUES (:a, :k, :l, :p, :e) "
                "ON CONFLICT (agency_id, key) DO UPDATE SET label = :l, position = :p, enabled = :e"
            ),
            {"a": agency, "k": i.key, "l": i.label.strip(), "p": position, "e": i.enabled},
        )
    new = [t.model_dump(exclude={"default"}) for t in _template(conn)]
    if new != earlier:
        conn.execute(
            text(
                "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
                "VALUES (:a, 'agency', :a, 'readiness_template', CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
            ),
            {"a": agency, "n": json.dumps(new), "o": json.dumps(earlier), "s": json.dumps({"kind": "entered_by_hand"}), "by": LOCAL_AGENT},
        )
    return _template(conn)


@router.put("/engagements/{engagement_id}/readiness/{key}", response_model=Readiness)
def set_item(engagement_id: UUID, key: str, body: ItemUpdate, request: Request, conn: Conn) -> Readiness:
    _read(conn, engagement_id)
    if key not in {t.key for t in _template(conn)}:
        raise HTTPException(status_code=404, detail=f"No such checklist item {key!r}")
    if body.status not in STATUSES:
        raise HTTPException(status_code=422, detail="Status must be not_done, done or not_applicable")
    agency = request.app.state.settings.agency_id
    earlier = conn.execute(text("SELECT status FROM engagement_readiness WHERE engagement_id = :e AND item_key = :k"), {"e": engagement_id, "k": key}).scalar()
    conn.execute(
        text(
            "INSERT INTO engagement_readiness (agency_id, engagement_id, item_key, status, evidence_ref, reviewer, note, updated_by) "
            "VALUES (:a, :e, :k, :s, :ev, :r, :n, :by) "
            "ON CONFLICT (engagement_id, item_key) DO UPDATE SET status = :s, evidence_ref = :ev, reviewer = :r, note = :n, updated_by = :by, updated_at = now()"
        ),
        {"a": agency, "e": engagement_id, "k": key, "s": body.status, "ev": _clean(body.evidence_ref), "r": _clean(body.reviewer), "n": _clean(body.note), "by": LOCAL_AGENT},
    )
    if earlier != body.status:
        conn.execute(
            text(
                "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
                "VALUES (:a, 'engagement', :e, :f, CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
            ),
            {"a": agency, "e": engagement_id, "f": f"readiness.{key}", "n": json.dumps(body.status), "o": json.dumps(earlier) if earlier else None, "s": json.dumps({"kind": "entered_by_hand"}), "by": LOCAL_AGENT},
        )
    return _view(conn, engagement_id)


@router.post("/engagements/{engagement_id}/benefits", status_code=201, response_model=Benefit)
def add_benefit(engagement_id: UUID, body: NewBenefit, request: Request, conn: Conn) -> Benefit:
    _read(conn, engagement_id)
    row = conn.execute(
        text(
            "INSERT INTO third_party_benefits (agency_id, engagement_id, provider, benefit, disclosed, acknowledged, client_chose_freely, recorded_by) "
            "VALUES (:a, :e, :p, :b, :d, :ak, :c, :by) RETURNING id, provider, benefit, disclosed, acknowledged, client_chose_freely, recorded_by, recorded_at"
        ),
        {"a": request.app.state.settings.agency_id, "e": engagement_id, "p": body.provider, "b": body.benefit, "d": body.disclosed, "ak": body.acknowledged, "c": body.client_chose_freely, "by": LOCAL_AGENT},
    ).mappings().one()
    return Benefit(**row)


@router.get("/engagements/{engagement_id}/readiness", response_model=Readiness)
def get_readiness(engagement_id: UUID, conn: Conn) -> Readiness:
    _read(conn, engagement_id)
    return _view(conn, engagement_id)


def _view(conn: Connection, engagement_id: UUID) -> Readiness:
    recorded: dict[str, Any] = {r["item_key"]: r for r in conn.execute(text("SELECT item_key, status, evidence_ref, reviewer, note, updated_by, updated_at FROM engagement_readiness WHERE engagement_id = :e"), {"e": engagement_id}).mappings()}
    items = [
        ItemView(
            key=t.key, label=t.label,
            status=recorded[t.key]["status"] if t.key in recorded else "not_done",
            evidence_ref=recorded[t.key]["evidence_ref"] if t.key in recorded else None,
            reviewer=recorded[t.key]["reviewer"] if t.key in recorded else None,
            note=recorded[t.key]["note"] if t.key in recorded else None,
            sensitive=t.key in SENSITIVE,
            updated_by=recorded[t.key]["updated_by"] if t.key in recorded else None,
            updated_at=recorded[t.key]["updated_at"] if t.key in recorded else None,
        )
        for t in _template(conn)
        if t.enabled
    ]
    missing = [i.label for i in items if i.status == "not_done"]
    stage = conn.execute(text("SELECT stage FROM engagements WHERE id = :e"), {"e": engagement_id}).scalar_one()
    shortlisted = conn.execute(text("SELECT 1 FROM engagement_properties WHERE engagement_id = :e AND status = ANY(:s) LIMIT 1"), {"e": engagement_id, "s": list(SHORTLISTED)}).first()
    under_way = stage in SEARCH_STAGES or shortlisted is not None
    flag = f"Not ready: a search is under way but these are not recorded: {'; '.join(missing)}." if under_way and missing else None
    benefits = [
        Benefit(**r)
        for r in conn.execute(
            text("SELECT id, provider, benefit, disclosed, acknowledged, client_chose_freely, recorded_by, recorded_at FROM third_party_benefits WHERE engagement_id = :e ORDER BY recorded_at, id"),
            {"e": engagement_id},
        ).mappings()
    ]
    return Readiness(
        items=items,
        ready=not missing,
        not_ready_flag=flag,
        id_check_deadline=milestone_view(conn, engagement_id).id_check_deadline,
        benefits=benefits,
        benefits_needing_attention=sum(1 for b in benefits if not (b.disclosed and b.acknowledged)),
        note=NOTE,
    )
