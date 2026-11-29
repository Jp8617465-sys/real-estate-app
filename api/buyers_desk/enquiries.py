"""Enquiry intake port (#91).

An enquiry from an upstream system (a website form, a phone note or a CRM) keeps its source and brand. It
opens an opportunity, or is logged on the client's open engagement, and never overwrites an existing record.
Incomplete enquiries are held for review. The CRM-shaped input is a synthetic sample, not a live connection.
Uses the glossary term Enquiry, not lead.
"""
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk import brands
from buyers_desk.engagements import LOCAL_AGENT, Conn, _read, create_buying_opportunity
from buyers_desk.paging import PageDep, paginate
from buyers_desk.people import open_opportunity
from buyers_desk.schemas import HouseholdOpportunity, NewBuyingOpportunity, NewClient

router = APIRouter(prefix="/api/v1", tags=["enquiries"])

OUTCOMES = ("opportunity_opened", "logged_on_open_engagement", "needs_review")
COLUMNS = (
    "id, received_at, source, brand, external_id, name, email, mobile, message, budget_aud, outcome, reason, "
    "person_id, engagement_id, resolved_at, resolution"
)


def _clean(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


class NewEnquiry(BaseModel):
    source: str
    brand: str | None = None
    external_id: str | None = None
    name: str | None = None
    email: str | None = None
    mobile: str | None = None
    message: str | None = None
    budget_aud: int | None = Field(default=None, gt=0)

    @field_validator("source")
    @classmethod
    def has_a_source(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("say where the enquiry came from")
        return v.strip()


class CrmProperties(BaseModel):
    firstname: str | None = None
    lastname: str | None = None
    email: str | None = None
    phone: str | None = None
    mobilephone: str | None = None
    source: str | None = None
    brand: str | None = None
    message: str | None = None


class CrmPayload(BaseModel):
    id: str | None = None
    properties: CrmProperties


class EnquiryView(BaseModel):
    id: UUID
    received_at: datetime
    source: str
    brand: str | None
    external_id: str | None
    name: str | None
    email: str | None
    mobile: str | None
    message: str | None
    budget_aud: int | None
    outcome: str
    reason: str
    person_id: UUID | None
    engagement_id: UUID | None
    resolved_at: datetime | None = None
    resolution: str | None = None
    duplicate_delivery: bool = False


class Feed(BaseModel):
    key: str
    label: str
    live: bool


FEEDS = [
    Feed(key="generic", label="Generic enquiry (any source posting this shape)", live=False),
    Feed(key="crm_webhook", label="CRM webhook shape (synthetic sample, not a live connection)", live=False),
]


def _find_person(conn: Connection, email: str | None, mobile: str | None) -> UUID | None:
    row = conn.execute(
        text(
            "SELECT id FROM persons WHERE (CAST(:e AS text) IS NOT NULL AND lower(email) = lower(CAST(:e AS text))) "
            "OR (normalize_mobile(CAST(:m AS text)) <> '' AND normalize_mobile(mobile) = normalize_mobile(CAST(:m AS text))) "
            "ORDER BY created_at, id LIMIT 1"
        ),
        {"e": email, "m": mobile},
    ).first()
    return UUID(str(row[0])) if row else None


def _open_engagement(conn: Connection, person_id: UUID) -> UUID | None:
    row = conn.execute(
        text(
            "SELECT e.id FROM engagements e JOIN engagement_clients ec ON ec.engagement_id = e.id "
            "WHERE ec.person_id = :p AND e.stage <> 'closed' ORDER BY e.created_at DESC, e.id LIMIT 1"
        ),
        {"p": person_id},
    ).first()
    return UUID(str(row[0])) if row else None


def _household_of(conn: Connection, agency: UUID | None, person_id: UUID, name: str) -> UUID:
    row = conn.execute(
        text("SELECT household_id FROM household_members WHERE person_id = :p AND ended_on IS NULL ORDER BY started_on DESC, household_id LIMIT 1"),
        {"p": person_id},
    ).first()
    if row:
        return UUID(str(row[0]))
    household_id = conn.execute(
        text("INSERT INTO households (agency_id, name) VALUES (:a, :n) RETURNING id"), {"a": agency, "n": name}
    ).scalar_one()
    conn.execute(
        text("INSERT INTO household_members (agency_id, household_id, person_id) VALUES (:a, :h, :p)"),
        {"a": agency, "h": household_id, "p": person_id},
    )
    return UUID(str(household_id))


def _route_brand(conn: Connection, agency: UUID | None, engagement_id: UUID, brand: str | None) -> str:
    """Put a new opportunity in the brand the enquiry named. Says so when the brand is not recognised."""
    if not brands.has_brands(conn) or not brand:
        return ""
    key = brands.resolve(conn, brand)
    if key is None:
        return f" The brand {brand!r} was not recognised, so it was left without a brand."
    brands.assign(conn, agency, engagement_id, key, None, {"kind": "enquiry", "brand": brand})
    return f" It was placed in the {brands.name_of(conn, key)} brand."


def _view(row: Any, duplicate: bool = False) -> EnquiryView:
    return EnquiryView(**dict(row), duplicate_delivery=duplicate)


def _receive(conn: Connection, request: Request, response: Response, body: NewEnquiry) -> EnquiryView:
    agency = request.app.state.settings.agency_id
    source, brand, external_id = body.source, _clean(body.brand), _clean(body.external_id)
    name, email, mobile, message = _clean(body.name), _clean(body.email), _clean(body.mobile), _clean(body.message)
    if external_id:
        seen = conn.execute(text(f"SELECT {COLUMNS} FROM enquiries WHERE source = :s AND external_id = :x"), {"s": source, "x": external_id}).mappings().first()
        if seen:
            response.status_code = 200
            return _view(seen, duplicate=True)

    person_id: UUID | None = None
    engagement_id: UUID | None = None
    problems = []
    if not name:
        problems.append("a name")
    if not email and not mobile:
        problems.append("contact details (an email or a mobile)")
    if problems:
        outcome, reason = "needs_review", "Held for review: missing " + " and ".join(problems) + ". Nothing was created."
    else:
        assert name is not None
        person_id = _find_person(conn, email, mobile)
        if person_id is None:
            opened = create_buying_opportunity(
                NewBuyingOpportunity(household_name=name, client=NewClient(name=name, email=email, mobile=mobile), budget_aud=body.budget_aud), request, conn
            )
            engagement_id = opened.id
            person_id = opened.clients[0].id
            outcome, reason = "opportunity_opened", "New person: an opportunity was opened."
            reason += _route_brand(conn, agency, engagement_id, brand)
        else:
            engagement_id = _open_engagement(conn, person_id)
            if engagement_id is not None:
                outcome, reason = "logged_on_open_engagement", "Known client with an open engagement: the enquiry was logged on it and nothing was overwritten."
            else:
                household_id = _household_of(conn, agency, person_id, name)
                opened = open_opportunity(household_id, HouseholdOpportunity(budget_aud=body.budget_aud), request, conn)
                engagement_id = opened.id
                outcome, reason = "opportunity_opened", "Returning client: a new opportunity was opened in their household."
                reason += _route_brand(conn, agency, engagement_id, brand)

    row = conn.execute(
        text(
            "INSERT INTO enquiries (agency_id, source, brand, external_id, name, email, mobile, message, budget_aud, outcome, reason, person_id, engagement_id) "
            f"VALUES (:a, :s, :b, :x, :n, :e, :m, :msg, :bud, :o, :r, :p, :eng) RETURNING {COLUMNS}"
        ),
        {"a": agency, "s": source, "b": brand, "x": external_id, "n": name, "e": email, "m": mobile, "msg": message, "bud": body.budget_aud, "o": outcome, "r": reason, "p": person_id, "eng": engagement_id},
    ).mappings().one()
    return _view(row)


@router.post("/enquiries", status_code=201, response_model=EnquiryView)
def receive_enquiry(body: NewEnquiry, request: Request, response: Response, conn: Conn) -> EnquiryView:
    return _receive(conn, request, response, body)


@router.post("/enquiries/from-crm", status_code=201, response_model=EnquiryView)
def receive_crm_enquiry(body: CrmPayload, request: Request, response: Response, conn: Conn) -> EnquiryView:
    p = body.properties
    name = " ".join(part.strip() for part in (p.firstname, p.lastname) if part and part.strip())
    return _receive(
        conn,
        request,
        response,
        NewEnquiry(
            source=(p.source or "").strip() or "crm webhook",
            brand=p.brand,
            external_id=body.id,
            name=name or None,
            email=p.email,
            mobile=p.phone or p.mobilephone,
            message=p.message,
        ),
    )


class Resolve(BaseModel):
    name: str | None = None
    email: str | None = None
    mobile: str | None = None
    dismiss: bool = False
    reason: str | None = None


@router.post("/enquiries/{enquiry_id}/resolve", response_model=EnquiryView)
def resolve_enquiry(enquiry_id: UUID, body: Resolve, request: Request, response: Response, conn: Conn) -> EnquiryView:
    """Complete an enquiry that was held for review (a new enquiry is recorded with the missing details), or dismiss it."""
    row = conn.execute(text(f"SELECT {COLUMNS} FROM enquiries WHERE id = :id"), {"id": enquiry_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="No such enquiry")
    if row["outcome"] != "needs_review" or row["resolved_at"] is not None:
        raise HTTPException(status_code=409, detail="This enquiry is not waiting for review")
    if body.dismiss:
        reason = _clean(body.reason)
        if reason is None:
            raise HTTPException(status_code=422, detail="Say why it is dismissed (for example spam or a duplicate)")
        conn.execute(
            text("UPDATE enquiries SET resolved_at = now(), resolved_by = :by, resolution = :r WHERE id = :id"),
            {"by": LOCAL_AGENT, "r": f"Dismissed: {reason}", "id": enquiry_id},
        )
        return _view(conn.execute(text(f"SELECT {COLUMNS} FROM enquiries WHERE id = :id"), {"id": enquiry_id}).mappings().one())
    name, email, mobile = _clean(body.name) or row["name"], _clean(body.email) or row["email"], _clean(body.mobile) or row["mobile"]
    if not any((_clean(body.name), _clean(body.email), _clean(body.mobile))):
        raise HTTPException(status_code=422, detail="Give the missing details, or dismiss the enquiry with a reason")
    missing = []
    if not name:
        missing.append("a name")
    if not email and not mobile:
        missing.append("contact details (an email or a mobile)")
    if missing:
        raise HTTPException(status_code=422, detail="Still missing " + " and ".join(missing) + ". Add them or dismiss the enquiry")
    result = _receive(
        conn, request, response,
        NewEnquiry(source=row["source"], brand=row["brand"], external_id=None, name=name, email=email, mobile=mobile, message=row["message"], budget_aud=row["budget_aud"]),
    )
    conn.execute(
        text("UPDATE enquiries SET resolved_at = now(), resolved_by = :by, resolution = :r WHERE id = :id"),
        {"by": LOCAL_AGENT, "r": f"Completed: {result.outcome.replace('_', ' ')} (enquiry {result.id})", "id": enquiry_id},
    )
    return result


@router.get("/enquiries/feeds", response_model=list[Feed])
def feeds() -> list[Feed]:
    return FEEDS


@router.get("/enquiries", response_model=list[EnquiryView])
def list_enquiries(conn: Conn, response: Response, page: PageDep, outcome: str | None = None) -> list[EnquiryView]:
    if outcome is not None and outcome not in OUTCOMES:
        raise HTTPException(status_code=422, detail=f"Unknown outcome {outcome!r}")
    rows = conn.execute(
        text(f"SELECT {COLUMNS} FROM enquiries WHERE (CAST(:o AS text) IS NULL OR outcome = :o) ORDER BY received_at DESC, id"),
        {"o": outcome},
    ).mappings().all()
    return [_view(r) for r in paginate(list(rows), response, page)]


@router.get("/engagements/{engagement_id}/enquiries", response_model=list[EnquiryView])
def engagement_enquiries(engagement_id: UUID, conn: Conn) -> list[EnquiryView]:
    _read(conn, engagement_id)
    rows = conn.execute(
        text(f"SELECT {COLUMNS} FROM enquiries WHERE engagement_id = :e ORDER BY received_at, id"), {"e": engagement_id}
    ).mappings()
    return [_view(r) for r in rows]
