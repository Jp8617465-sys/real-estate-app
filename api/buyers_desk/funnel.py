"""Conversion funnel and exceptions (#95): enquiry, booked, held, signed, paying client, settled.

Counts distinct engagements opened by enquiries in the period, so a duplicated booking counts once. Each
step is counted on its own, with the rate from the step before. A retainer counts as a paying client and
settlement is counted separately; nothing here is revenue or cash. Exceptions are things a person must look at.
"""
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from buyers_desk import brands
from buyers_desk.engagements import Conn

router = APIRouter(prefix="/api/v1", tags=["funnel"])

STEPS: list[tuple[str, str]] = [
    ("opened", "Opportunity opened from an enquiry"),
    ("booked", "Appointment booked"),
    ("held", "Appointment held"),
    ("agreement_signed", "Agreement signed"),
    ("retainer_received", "Paying client (retainer received)"),
    ("settled", "Settled"),
]
THIN_BELOW = 5
NOTES = [
    "Each step is counted on its own from the records, so a step can exceed the one before it (for example a signed agreement with no held appointment recorded).",
    "A retainer is counted as a paying client. Settlement is counted separately. Neither is revenue or cash collected, and this page gives no accounting figure.",
    "Counts are engagements, not appointments: an appointment logged twice counts once and appears under exceptions.",
]


class Step(BaseModel):
    key: str
    label: str
    count: int
    rate_from_previous: float | None


class EnquiryCounts(BaseModel):
    received: int
    opened: int
    logged_on_open_engagement: int
    needs_review: int


class ExceptionItem(BaseModel):
    kind: str
    engagement_id: UUID | None
    household_name: str | None
    detail: str


class Funnel(BaseModel):
    period_start: date
    period_end: date
    source: str | None
    brand: str | None
    base: int
    thin: bool
    thin_note: str | None
    steps: list[Step]
    enquiries: EnquiryCounts
    exceptions: list[ExceptionItem]
    notes: list[str]


@router.get("/funnel", response_model=Funnel)
def get_funnel(
    conn: Conn,
    start: date | None = Query(None, alias="from"),
    end: date | None = Query(None, alias="to"),
    source: str | None = None,
    brand: str | None = None,
    stalled_days: int = Query(14, ge=0, le=365),
) -> Funnel:
    end = end or date.today()
    start = start or end - timedelta(days=30)
    if start > end:
        raise HTTPException(status_code=422, detail="The period starts after it ends")
    src = (source or "").strip() or None
    brand_key = brands.filter_key(conn, brand)
    names = [brand_key.lower(), brands.name_of(conn, brand_key).lower()] if brand_key else None
    window = {"s": start, "e": end, "src": src, "bn": names}

    counts = {
        r["outcome"]: r["n"]
        for r in conn.execute(
            text("SELECT outcome, count(*) AS n FROM enquiries WHERE received_at::date BETWEEN :s AND :e AND (CAST(:src AS text) IS NULL OR source = :src) AND (CAST(:bn AS text[]) IS NULL OR lower(brand) = ANY(CAST(:bn AS text[]))) GROUP BY outcome"),
            window,
        ).mappings()
    }
    enquiries = EnquiryCounts(
        received=sum(counts.values()),
        opened=counts.get("opportunity_opened", 0),
        logged_on_open_engagement=counts.get("logged_on_open_engagement", 0),
        needs_review=counts.get("needs_review", 0),
    )

    cohort: list[UUID] = [
        r[0]
        for r in conn.execute(
            text(
                "SELECT DISTINCT q.engagement_id FROM enquiries q JOIN engagements en ON en.id = q.engagement_id WHERE q.outcome = 'opportunity_opened' AND q.engagement_id IS NOT NULL "
                "AND q.received_at::date BETWEEN :s AND :e AND (CAST(:src AS text) IS NULL OR q.source = :src) AND (CAST(:bk AS text) IS NULL OR en.brand = :bk)"
            ),
            {**window, "bk": brand_key},
        )
    ]

    def distinct(sql: str) -> int:
        return int(conn.execute(text(sql), {"ids": cohort}).scalar_one()) if cohort else 0

    measured = {
        "opened": len(cohort),
        "booked": distinct("SELECT count(DISTINCT engagement_id) FROM appointments WHERE engagement_id = ANY(:ids)"),
        "held": distinct("SELECT count(DISTINCT engagement_id) FROM appointments WHERE outcome = 'held' AND engagement_id = ANY(:ids)"),
        "agreement_signed": distinct("SELECT count(DISTINCT engagement_id) FROM engagement_milestones WHERE kind = 'agreement_signed' AND superseded_at IS NULL AND engagement_id = ANY(:ids)"),
        "retainer_received": distinct("SELECT count(DISTINCT engagement_id) FROM engagement_milestones WHERE kind = 'retainer_received' AND superseded_at IS NULL AND engagement_id = ANY(:ids)"),
        "settled": distinct("SELECT count(DISTINCT engagement_id) FROM engagement_milestones WHERE kind = 'settlement' AND superseded_at IS NULL AND engagement_id = ANY(:ids)"),
    }
    steps: list[Step] = []
    previous: int | None = None
    for key, label in STEPS:
        count = measured[key]
        rate = round(count / previous, 4) if previous else None
        steps.append(Step(key=key, label=label, count=count, rate_from_previous=rate))
        previous = count

    base = len(cohort)
    thin = base < THIN_BELOW
    return Funnel(
        period_start=start,
        period_end=end,
        source=src,
        brand=brand_key,
        base=base,
        thin=thin,
        thin_note=f"Thin evidence: fewer than {THIN_BELOW} opportunities in this period, so rates will swing a lot." if thin else None,
        steps=steps,
        enquiries=enquiries,
        exceptions=_exceptions(conn, cohort if (src or brand_key) else None, window, stalled_days),
        notes=NOTES,
    )


def _exceptions(conn: Any, scope: list[UUID] | None, window: dict[str, Any], stalled_days: int) -> list[ExceptionItem]:
    items: list[ExceptionItem] = []
    scoped = scope is not None
    ids = scope or []
    filter_sql = "AND a.engagement_id = ANY(:ids)" if scoped else ""
    params: dict[str, Any] = {"ids": ids, "days": stalled_days}

    if not scoped:
        for r in conn.execute(
            text("SELECT name, reason FROM enquiries WHERE outcome = 'needs_review' AND received_at::date BETWEEN :s AND :e ORDER BY received_at, id"), window
        ).mappings():
            items.append(ExceptionItem(kind="enquiry_needs_review", engagement_id=None, household_name=None, detail=f"{r['name'] or 'No name given'}: {r['reason']}"))

    for r in conn.execute(
        text(
            "SELECT a.engagement_id, h.name AS household, a.scheduled_at, count(*) AS n FROM appointments a "
            "JOIN engagements e ON e.id = a.engagement_id JOIN households h ON h.id = e.household_id "
            f"WHERE a.outcome IS DISTINCT FROM 'cancelled' {filter_sql} GROUP BY a.engagement_id, h.name, a.scheduled_at HAVING count(*) > 1 ORDER BY a.scheduled_at"
        ),
        params,
    ).mappings():
        items.append(ExceptionItem(kind="duplicate_booking", engagement_id=r["engagement_id"], household_name=r["household"], detail=f"{r['n']} appointments are booked for the same time; keep one and cancel the other."))

    for r in conn.execute(
        text(
            "SELECT DISTINCT a.engagement_id, h.name AS household FROM appointments a "
            "JOIN engagements e ON e.id = a.engagement_id JOIN households h ON h.id = e.household_id "
            f"WHERE a.outcome = 'no_show' {filter_sql} AND NOT EXISTS (SELECT 1 FROM appointments b WHERE b.engagement_id = a.engagement_id "
            "AND b.outcome IS NULL AND b.scheduled_at > a.scheduled_at) ORDER BY 1"
        ),
        params,
    ).mappings():
        items.append(ExceptionItem(kind="no_show_without_followup", engagement_id=r["engagement_id"], household_name=r["household"], detail="Missed appointment and nothing booked after it."))

    for r in conn.execute(
        text(
            "SELECT DISTINCT a.engagement_id, h.name AS household, "
            "(current_date - a.outcome_changed_at::date) AS days FROM appointments a "
            "JOIN engagements e ON e.id = a.engagement_id JOIN households h ON h.id = e.household_id "
            f"WHERE a.outcome = 'held' {filter_sql} AND e.stage <> 'closed' AND (current_date - a.outcome_changed_at::date) >= :days "
            "AND NOT EXISTS (SELECT 1 FROM engagement_milestones m WHERE m.engagement_id = a.engagement_id AND m.kind = 'agreement_signed' AND m.superseded_at IS NULL) ORDER BY 1"
        ),
        params,
    ).mappings():
        items.append(ExceptionItem(kind="held_not_signed", engagement_id=r["engagement_id"], household_name=r["household"], detail=f"Held {r['days']} days ago with no signed agreement recorded."))
    return items
