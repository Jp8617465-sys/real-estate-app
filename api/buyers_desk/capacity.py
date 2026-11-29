"""Adviser capacity and stalled mandates (#98).

Active engagements per adviser (the engagement owner), time since the last meaningful client update (a
logged communication or note), paused engagements with a reason, and agreement-to-settlement time.
Thresholds are the agency's: nothing is flagged unless one is given. These are management measures, not
benchmarks; profit and time tracking are out of scope.
"""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import text

from buyers_desk import brands
from buyers_desk.engagements import LOCAL_AGENT, Conn, _read

router = APIRouter(prefix="/api/v1", tags=["capacity"])

REASONS = ("finance", "expectations", "supply", "client_unresponsive", "other")
NO_OWNER = "No owner"
THIN_BELOW = 5
DEFINITIONS = [
    "Active means not closed and not paused. The adviser is the engagement owner.",
    "A meaningful client update is a logged communication or note on the engagement. Changing a record does not count.",
    "Agreement to settlement is the days between the recorded agreement-signed date and settlement date, for engagements that have both.",
    "These are management measures, not benchmarks. Profit and fee less cost are not measured here until effort and cost are defined with an agency.",
    "Nothing is flagged unless you set a threshold: the agency decides what is too many or too long.",
]


class PauseRequest(BaseModel):
    reason: str
    note: str | None = None


class PauseView(BaseModel):
    id: UUID
    engagement_id: UUID
    reason: str
    note: str | None
    paused_by: str
    paused_at: datetime
    resumed_at: datetime | None


class Adviser(BaseModel):
    owner: str
    active: int
    paused: int
    over_threshold: bool


class EngagementLine(BaseModel):
    engagement_id: UUID
    household_name: str
    owner: str
    stage: str
    days_since_update: int | None


class StaleLine(BaseModel):
    engagement_id: UUID
    household_name: str
    owner: str
    days_since_update: int | None
    detail: str


class PausedLine(BaseModel):
    engagement_id: UUID
    household_name: str
    owner: str
    reason: str
    note: str | None
    paused_days: int


class Duration(BaseModel):
    n: int
    mean_days: float | None
    thin: bool


class Thresholds(BaseModel):
    max_active: int | None
    stale_days: int | None


class Capacity(BaseModel):
    as_of: date
    brand: str | None
    thresholds: Thresholds
    definitions: list[str]
    advisers: list[Adviser]
    engagements: list[EngagementLine]
    stale: list[StaleLine]
    paused: list[PausedLine]
    agreement_to_settlement: Duration


@router.post("/engagements/{engagement_id}/pause", status_code=201, response_model=PauseView)
def pause(engagement_id: UUID, body: PauseRequest, request: Request, conn: Conn) -> PauseView:
    engagement = _read(conn, engagement_id)
    if body.reason not in REASONS:
        raise HTTPException(status_code=422, detail=f"Reason must be one of: {', '.join(REASONS)}")
    if engagement.stage == "closed":
        raise HTTPException(status_code=409, detail="A closed engagement cannot be paused")
    if conn.execute(text("SELECT 1 FROM engagement_pauses WHERE engagement_id = :e AND resumed_at IS NULL"), {"e": engagement_id}).first():
        raise HTTPException(status_code=409, detail="This engagement is already paused")
    row = conn.execute(
        text(
            "INSERT INTO engagement_pauses (agency_id, engagement_id, reason, note, paused_by) VALUES (:a, :e, :r, :n, :by) "
            "RETURNING id, engagement_id, reason, note, paused_by, paused_at, resumed_at"
        ),
        {"a": request.app.state.settings.agency_id, "e": engagement_id, "r": body.reason, "n": (body.note or "").strip() or None, "by": LOCAL_AGENT},
    ).mappings().one()
    return PauseView(**row)


@router.post("/engagements/{engagement_id}/resume", response_model=PauseView)
def resume(engagement_id: UUID, conn: Conn) -> PauseView:
    _read(conn, engagement_id)
    row = conn.execute(
        text(
            "UPDATE engagement_pauses SET resumed_at = now() WHERE engagement_id = :e AND resumed_at IS NULL "
            "RETURNING id, engagement_id, reason, note, paused_by, paused_at, resumed_at"
        ),
        {"e": engagement_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=409, detail="This engagement is not paused")
    return PauseView(**row)


@router.get("/capacity", response_model=Capacity)
def get_capacity(
    conn: Conn,
    max_active: int | None = Query(None, ge=1, le=1000),
    stale_days: int | None = Query(None, ge=0, le=365),
    brand: str | None = None,
) -> Capacity:
    brand_key = brands.filter_key(conn, brand)
    rows: list[dict[str, Any]] = [
        dict(r)
        for r in conn.execute(
            text(
                "SELECT e.id AS engagement_id, h.name AS household_name, coalesce(e.owner, :none) AS owner, e.stage, "
                "(p.id IS NOT NULL) AS paused, p.reason, p.note, (current_date - p.paused_at::date) AS paused_days, "
                "(current_date - (SELECT max(c.occurred_at) FROM communications c WHERE c.engagement_id = e.id)::date) AS days_since_update "
                "FROM engagements e JOIN households h ON h.id = e.household_id "
                "LEFT JOIN engagement_pauses p ON p.engagement_id = e.id AND p.resumed_at IS NULL "
                "WHERE e.stage <> 'closed' AND (CAST(:brand AS text) IS NULL OR e.brand = :brand) ORDER BY e.created_at, e.id"
            ),
            {"none": NO_OWNER, "brand": brand_key},
        ).mappings()
    ]
    active = [r for r in rows if not r["paused"]]
    paused = [r for r in rows if r["paused"]]
    owners = sorted({r["owner"] for r in rows})
    advisers = []
    for owner in owners:
        n_active = sum(1 for r in active if r["owner"] == owner)
        advisers.append(Adviser(owner=owner, active=n_active, paused=sum(1 for r in paused if r["owner"] == owner), over_threshold=max_active is not None and n_active > max_active))

    stale: list[StaleLine] = []
    if stale_days is not None:
        for r in active:
            days = r["days_since_update"]
            if days is None or days >= stale_days:
                detail = "No update has been recorded for this engagement." if days is None else f"{days} days since the last update."
                stale.append(StaleLine(engagement_id=r["engagement_id"], household_name=r["household_name"], owner=r["owner"], days_since_update=days, detail=detail))
        stale.sort(key=lambda s: (s.days_since_update is not None, -(s.days_since_update or 0)))

    span = conn.execute(
        text(
            "SELECT count(*) AS n, avg(s.occurred_on - a.occurred_on) AS mean FROM engagement_milestones a "
            "JOIN engagement_milestones s ON s.engagement_id = a.engagement_id AND s.kind = 'settlement' AND s.superseded_at IS NULL "
            "WHERE a.kind = 'agreement_signed' AND a.superseded_at IS NULL"
        )
    ).mappings().one()
    n = int(span["n"])
    return Capacity(
        as_of=date.today(),
        brand=brand_key,
        thresholds=Thresholds(max_active=max_active, stale_days=stale_days),
        definitions=DEFINITIONS,
        advisers=advisers,
        engagements=[EngagementLine(engagement_id=r["engagement_id"], household_name=r["household_name"], owner=r["owner"], stage=r["stage"], days_since_update=r["days_since_update"]) for r in active],
        stale=stale,
        paused=[PausedLine(engagement_id=r["engagement_id"], household_name=r["household_name"], owner=r["owner"], reason=r["reason"], note=r["note"], paused_days=r["paused_days"]) for r in paused],
        agreement_to_settlement=Duration(n=n, mean_days=round(float(span["mean"]), 1) if span["mean"] is not None else None, thin=n < THIN_BELOW),
    )
