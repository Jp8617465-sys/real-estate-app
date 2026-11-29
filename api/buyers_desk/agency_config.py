"""Per-agency configuration (#88): a starting profile, then edits to stage labels, order and use, roles and
appointment outcomes. The core objects and the catalogue of stage, role and outcome keys stay fixed so that
reports, audit and integrations mean the same thing in every agency; an agency tailors labels and use.
"""
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import Connection

from buyers_desk.engagements import LOCAL_AGENT, Conn
from buyers_desk.schemas import ChangeLogEntry

router = APIRouter(prefix="/api/v1", tags=["agency"])

# (key, default label, phase). The order here is the default order.
STAGE_CATALOGUE: list[tuple[str, str, str]] = [
    ("enquiry", "Enquiry", "sales"),
    ("qualified", "Qualified", "sales"),
    ("consultation", "Discovery call", "sales"),
    ("proposal", "Proposal", "sales"),
    ("agreed", "Agreement signed", "buying"),
    ("searching", "Searching", "buying"),
    ("due_diligence", "Due diligence", "buying"),
    ("purchasing", "Purchasing", "buying"),
    ("settled", "Settled", "buying"),
    ("aftercare", "Aftercare", "after"),
    ("closed", "Closed", "closed"),
]
PHASE_ORDER = {"sales": 0, "buying": 1, "after": 2, "closed": 3}
PHASE_OF = {k: g for k, _, g in STAGE_CATALOGUE}
DEFAULT_LABEL = {k: label for k, label, _ in STAGE_CATALOGUE}
ALWAYS_ON = ("enquiry", "closed")

ROLE_CATALOGUE: list[tuple[str, str]] = [("agent", "Agent"), ("admin", "Admin"), ("setter", "Setter"), ("closer", "Closer")]
OUTCOME_CATALOGUE: list[tuple[str, str]] = [("held", "Held"), ("no_show", "No-show"), ("cancelled", "Cancelled"), ("rescheduled", "Rescheduled")]
ROLE_LABEL = dict(ROLE_CATALOGUE)
OUTCOME_LABEL = dict(OUTCOME_CATALOGUE)

PROFILES: list[tuple[str, str, str]] = [
    ("solo", "Solo agent", "One agent does everything: no setter or closer roles."),
    ("small_team", "Small team", "An agent and an admin share the work."),
    ("setter_closer", "Setter and closer team", "Setters qualify and book; closers hold the appointment and take ownership."),
]
PROFILE_ROLES = {
    "solo": ["agent"],
    "small_team": ["agent", "admin"],
    "setter_closer": ["agent", "setter", "closer", "admin"],
}
DEFAULT_PROFILE = "solo"
ALL_OUTCOMES = [k for k, _ in OUTCOME_CATALOGUE]


class StageSetting(BaseModel):
    key: str
    label: str
    enabled: bool


class StageView(StageSetting):
    group: str


class Named(BaseModel):
    key: str
    label: str


class ProfileInfo(Named):
    description: str


class ConfigEdit(BaseModel):
    stages: list[StageSetting]
    roles: list[str]
    appointment_outcomes: list[str]


class ProfileChoice(BaseModel):
    profile: str


class AgencyConfig(BaseModel):
    profile: str
    customised: bool
    profiles: list[ProfileInfo]
    stages: list[StageView]
    roles: list[Named]
    available_roles: list[Named]
    appointment_outcomes: list[Named]
    available_outcomes: list[Named]


def template(profile: str) -> dict[str, Any]:
    return {
        "stages": [{"key": k, "label": label, "enabled": True} for k, label, _ in STAGE_CATALOGUE],
        "roles": list(PROFILE_ROLES[profile]),
        "appointment_outcomes": list(ALL_OUTCOMES),
    }


def load(conn: Connection) -> tuple[str, dict[str, Any]]:
    row = conn.execute(text("SELECT profile, config FROM agency_config")).mappings().first()
    if row is None:
        return DEFAULT_PROFILE, template(DEFAULT_PROFILE)
    return str(row["profile"]), dict(row["config"])


def enabled_stages(conn: Connection) -> list[tuple[str, str, str]]:
    """The agency's pipeline: (key, label, phase) for the stages in use, in the agency's order."""
    _, config = load(conn)
    return [(s["key"], s["label"], PHASE_OF[s["key"]]) for s in config["stages"] if s["enabled"]]


def _view(profile: str, config: dict[str, Any]) -> AgencyConfig:
    return AgencyConfig(
        profile=profile,
        customised=config != template(profile),
        profiles=[ProfileInfo(key=k, label=label, description=d) for k, label, d in PROFILES],
        stages=[StageView(key=s["key"], label=s["label"], enabled=s["enabled"], group=PHASE_OF[s["key"]]) for s in config["stages"]],
        roles=[Named(key=k, label=ROLE_LABEL[k]) for k in config["roles"]],
        available_roles=[Named(key=k, label=label) for k, label in ROLE_CATALOGUE],
        appointment_outcomes=[Named(key=k, label=OUTCOME_LABEL[k]) for k in config["appointment_outcomes"]],
        available_outcomes=[Named(key=k, label=label) for k, label in OUTCOME_CATALOGUE],
    )


def _log(conn: Connection, agency: UUID | None, field: str, new: Any, earlier: Any) -> None:
    conn.execute(
        text(
            "INSERT INTO change_log (agency_id, entity, entity_id, field, new_value, earlier_value, source, changed_by) "
            "VALUES (:a, 'agency', :a, :f, CAST(:n AS jsonb), CAST(:o AS jsonb), CAST(:s AS jsonb), :by)"
        ),
        {
            "a": agency, "f": field, "n": json.dumps(new),
            "o": json.dumps(earlier) if earlier is not None else None,
            "s": json.dumps({"kind": "entered_by_hand"}), "by": LOCAL_AGENT,
        },
    )


def _save(conn: Connection, agency: UUID | None, profile: str, config: dict[str, Any]) -> None:
    conn.execute(
        text(
            "INSERT INTO agency_config (agency_id, profile, config) VALUES (:a, :p, CAST(:c AS jsonb)) "
            "ON CONFLICT (agency_id) DO UPDATE SET profile = :p, config = CAST(:c AS jsonb), updated_at = now()"
        ),
        {"a": agency, "p": profile, "c": json.dumps(config)},
    )


def _validate(conn: Connection, edit: ConfigEdit) -> dict[str, Any]:
    keys = [s.key for s in edit.stages]
    catalogue = [k for k, _, _ in STAGE_CATALOGUE]
    unknown = [k for k in keys if k not in catalogue]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown stage {unknown[0]!r}")
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="Each stage can appear only once")
    missing = [k for k in catalogue if k not in keys]
    if missing:
        raise HTTPException(status_code=422, detail=f"Send every stage; missing {missing[0]!r}. Switch a stage off instead of leaving it out")
    for s in edit.stages:
        if not s.label.strip() or len(s.label.strip()) > 60:
            raise HTTPException(status_code=422, detail=f"Give {DEFAULT_LABEL[s.key]!r} a label of 1 to 60 characters")
    phases = [PHASE_ORDER[PHASE_OF[k]] for k in keys]
    if phases != sorted(phases):
        raise HTTPException(status_code=422, detail="Stages must stay in their phase order: sales, buying, after, closed")
    for s in edit.stages:
        if not s.enabled:
            count = conn.execute(text("SELECT count(*) FROM engagements WHERE stage = :k"), {"k": s.key}).scalar_one()
            if count:
                noun = "engagement is" if count == 1 else "engagements are"
                raise HTTPException(status_code=409, detail=f"{count} {noun} at {DEFAULT_LABEL[s.key]!r}; move them before switching it off")
    for always in ALWAYS_ON:
        if not next(s for s in edit.stages if s.key == always).enabled:
            raise HTTPException(status_code=422, detail=f"{DEFAULT_LABEL[always]!r} must stay on: every engagement starts or ends there")
    for r in edit.roles:
        if r not in ROLE_LABEL:
            raise HTTPException(status_code=422, detail=f"Unknown role {r!r}")
    if "agent" not in edit.roles:
        raise HTTPException(status_code=422, detail="The agent role is required")
    for o in edit.appointment_outcomes:
        if o not in OUTCOME_LABEL:
            raise HTTPException(status_code=422, detail=f"Unknown appointment outcome {o!r}")
    if "held" not in edit.appointment_outcomes:
        raise HTTPException(status_code=422, detail="The 'held' outcome is required: it is how a meeting counts as having happened")
    return {
        "stages": [{"key": s.key, "label": s.label.strip(), "enabled": s.enabled} for s in edit.stages],
        "roles": list(dict.fromkeys(edit.roles)),
        "appointment_outcomes": list(dict.fromkeys(edit.appointment_outcomes)),
    }


@router.get("/agency/config", response_model=AgencyConfig)
def get_config(conn: Conn) -> AgencyConfig:
    profile, config = load(conn)
    return _view(profile, config)


@router.put("/agency/profile", response_model=AgencyConfig)
def choose_profile(body: ProfileChoice, request: Request, conn: Conn) -> AgencyConfig:
    if body.profile not in PROFILE_ROLES:
        raise HTTPException(status_code=422, detail=f"Unknown profile {body.profile!r}; choose one of {', '.join(PROFILE_ROLES)}")
    agency = request.app.state.settings.agency_id
    earlier_profile, earlier = load(conn)
    fresh = template(body.profile)
    if earlier_profile != body.profile:
        _log(conn, agency, "config.profile", body.profile, earlier_profile)
    elif earlier != fresh:
        _log(conn, agency, "config.reset", body.profile, earlier_profile)
    if earlier_profile != body.profile or earlier != fresh:
        _save(conn, agency, body.profile, fresh)
    return _view(body.profile, fresh)


@router.put("/agency/config", response_model=AgencyConfig)
def edit_config(body: ConfigEdit, request: Request, conn: Conn) -> AgencyConfig:
    agency = request.app.state.settings.agency_id
    profile, earlier = load(conn)
    new = _validate(conn, body)
    for section in ("stages", "roles", "appointment_outcomes"):
        if new[section] != earlier[section]:
            _log(conn, agency, f"config.{section}", new[section], earlier[section])
    if new != earlier:
        _save(conn, agency, profile, new)
    return _view(profile, new)


@router.get("/agency/config/changes", response_model=list[ChangeLogEntry])
def config_changes(conn: Conn) -> list[ChangeLogEntry]:
    rows = conn.execute(
        text(
            "SELECT entity, entity_id, field, new_value, earlier_value, source, changed_by, changed_at FROM change_log "
            "WHERE entity = 'agency' AND field LIKE 'config.%' ORDER BY id"
        )
    ).mappings()
    return [ChangeLogEntry(**r) for r in rows]
