"""Brands and teams within one agency (#92).

An agency can run more than one brand, each with its own team of advisers. An engagement belongs to at most
one brand; enquiries for a brand land in it; boards and reports can be filtered by brand and the agency-wide
view shows all. Brands can be switched off, not removed.
"""
import json
import re
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk.engagements import LOCAL_AGENT, Conn, _read
from buyers_desk.schemas import Engagement

router = APIRouter(prefix="/api/v1", tags=["brands"])

KEY = re.compile(r"^[a-z0-9_]{1,40}$")


def _clean_members(v: list[str]) -> list[str]:
    return list(dict.fromkeys(m.strip() for m in v if m.strip()))


class NewBrand(BaseModel):
    key: str
    name: str
    members: list[str] = []

    @field_validator("name")
    @classmethod
    def named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a brand needs a name")
        return v.strip()

    @field_validator("key")
    @classmethod
    def slug(cls, v: str) -> str:
        if not KEY.match(v):
            raise ValueError("the key is lower-case letters, digits and underscores, for example main_brand")
        return v


class BrandEdit(BaseModel):
    name: str
    members: list[str]
    active: bool

    @field_validator("name")
    @classmethod
    def named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a brand needs a name")
        return v.strip()


class BrandView(BaseModel):
    key: str
    name: str
    members: list[str]
    active: bool


class BrandChoice(BaseModel):
    brand: str | None


def _brands(conn: Connection) -> list[BrandView]:
    rows = conn.execute(text("SELECT key, name, members, active FROM brands ORDER BY created_at, key")).mappings()
    return [BrandView(key=r["key"], name=r["name"], members=list(r["members"]), active=r["active"]) for r in rows]


def resolve(conn: Connection, label: str | None) -> str | None:
    """The key of the active brand a name or key refers to, or None."""
    wanted = (label or "").strip().lower()
    if not wanted:
        return None
    for b in _brands(conn):
        if b.active and wanted in (b.key.lower(), b.name.lower()):
            return b.key
    return None


def has_brands(conn: Connection) -> bool:
    return conn.execute(text("SELECT 1 FROM brands LIMIT 1")).first() is not None


def filter_key(conn: Connection, brand: str | None) -> str | None:
    """Validate a brand used as a filter (a switched-off brand still has engagements, so it is allowed)."""
    if brand is None or not brand.strip():
        return None
    if brand not in {b.key for b in _brands(conn)}:
        raise HTTPException(status_code=422, detail=f"Unknown brand {brand!r}")
    return brand


def name_of(conn: Connection, key: str) -> str:
    return next((b.name for b in _brands(conn) if b.key == key), key)


@router.get("/agency/brands", response_model=list[BrandView])
def list_brands(conn: Conn) -> list[BrandView]:
    return _brands(conn)


@router.post("/agency/brands", status_code=201, response_model=BrandView)
def add_brand(body: NewBrand, request: Request, conn: Conn) -> BrandView:
    if any(b.key == body.key for b in _brands(conn)):
        raise HTTPException(status_code=409, detail=f"A brand with the key {body.key!r} already exists")
    conn.execute(
        text("INSERT INTO brands (agency_id, key, name, members) VALUES (:a, :k, :n, :m)"),
        {"a": request.app.state.settings.agency_id, "k": body.key, "n": body.name, "m": _clean_members(body.members)},
    )
    return next(b for b in _brands(conn) if b.key == body.key)


@router.put("/agency/brands/{key}", response_model=BrandView)
def edit_brand(key: str, body: BrandEdit, conn: Conn) -> BrandView:
    if not any(b.key == key for b in _brands(conn)):
        raise HTTPException(status_code=404, detail=f"No such brand {key!r}")
    conn.execute(
        text("UPDATE brands SET name = :n, members = :m, active = :ac WHERE key = :k"),
        {"n": body.name, "m": _clean_members(body.members), "ac": body.active, "k": key},
    )
    return next(b for b in _brands(conn) if b.key == key)


@router.put("/engagements/{engagement_id}/brand", response_model=Engagement)
def set_brand(engagement_id: UUID, body: BrandChoice, request: Request, conn: Conn) -> Engagement:
    current = _read(conn, engagement_id)
    new: str | None = None
    if body.brand is not None and body.brand.strip():
        new = resolve(conn, body.brand)
        if new is None:
            raise HTTPException(status_code=422, detail=f"Unknown or switched-off brand {body.brand!r}")
    if current.brand != new:
        assign(conn, request.app.state.settings.agency_id, engagement_id, new, current.brand)
    return _read(conn, engagement_id)


def assign(conn: Connection, agency: UUID | None, engagement_id: UUID, new: str | None, earlier: str | None, source: dict[str, Any] | None = None) -> None:
    conn.execute(text("UPDATE engagements SET brand = :b WHERE id = :e"), {"b": new, "e": engagement_id})
    conn.execute(
        text(
            "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
            "VALUES (:a, 'engagement', :e, 'brand', CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
        ),
        {"a": agency, "e": engagement_id, "n": json.dumps(new), "o": json.dumps(earlier) if earlier else None, "s": json.dumps(source or {"kind": "entered_by_hand"}), "by": LOCAL_AGENT},
    )
