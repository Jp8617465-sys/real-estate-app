"""Slice B (#88): per-agency configuration and starting profiles.

Core objects stay fixed; an agency chooses a profile and edits stage labels, order and use, roles and
appointment outcomes. Observed through the HTTP API with synthetic material.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def config(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/v1/agency/config")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def role_keys(body: dict[str, Any]) -> list[str]:
    return [r["key"] for r in body["roles"]]


def set_profile(client: TestClient, profile: str) -> Any:
    return client.put("/api/v1/agency/profile", json={"profile": profile})


def edit(client: TestClient, **changes: Any) -> Any:
    """Send the current configuration with the given sections replaced."""
    current = config(client)
    body = {
        "stages": [{"key": s["key"], "label": s["label"], "enabled": s["enabled"]} for s in current["stages"]],
        "roles": role_keys(current),
        "appointment_outcomes": [o["key"] for o in current["appointment_outcomes"]],
    }
    body.update(changes)
    return client.put("/api/v1/agency/config", json=body)


def with_stage(client: TestClient, key: str, **fields: Any) -> list[dict[str, Any]]:
    return [{**{"key": s["key"], "label": s["label"], "enabled": s["enabled"]}, **(fields if s["key"] == key else {})} for s in config(client)["stages"]]


def test_a_new_agency_starts_as_a_solo_agent_with_todays_stages(client: TestClient) -> None:
    body = config(client)

    assert body["profile"] == "solo"
    assert body["customised"] is False
    assert role_keys(body) == ["agent"]
    assert [s["key"] for s in body["stages"]][:3] == ["enquiry", "qualified", "consultation"]
    assert all(s["enabled"] for s in body["stages"])
    assert [p["key"] for p in body["profiles"]] == ["solo", "small_team", "setter_closer"]
    assert {r["key"] for r in body["available_roles"]} == {"agent", "admin", "setter", "closer"}


def test_a_solo_agency_has_no_setter_or_closer_anywhere_and_a_setter_closer_agency_has_both(client: TestClient) -> None:
    assert "setter" not in role_keys(config(client)) and "closer" not in role_keys(config(client))

    applied = set_profile(client, "setter_closer")

    assert applied.status_code == 200
    body = config(client)
    assert body["profile"] == "setter_closer"
    assert role_keys(body) == ["agent", "setter", "closer", "admin"]
    assert set_profile(client, "small_team").status_code == 200
    assert role_keys(config(client)) == ["agent", "admin"]


def test_an_unknown_profile_is_refused(client: TestClient) -> None:
    refused = set_profile(client, "enterprise")

    assert refused.status_code == 422
    assert config(client)["profile"] == "solo"


def test_renaming_a_stage_changes_the_pipeline_everywhere(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    changed = edit(client, stages=with_stage(client, "consultation", label="Intro call"))

    assert changed.status_code == 200
    assert next(s for s in client.get("/api/v1/pipeline/stages").json() if s["key"] == "consultation")["label"] == "Intro call"
    columns = client.get("/api/v1/pipeline").json()["columns"]
    assert next(c for c in columns if c["stage"] == "consultation")["label"] == "Intro call"
    assert client.get(f"/api/v1/engagements/{engagement_id}").json()["stage"] == "enquiry"
    assert config(client)["customised"] is True


def test_reordering_within_a_phase_is_kept_and_reordering_across_phases_is_refused(client: TestClient) -> None:
    stages = config(client)["stages"]
    keys = [s["key"] for s in stages]
    swapped = list(stages)
    a, b = keys.index("qualified"), keys.index("consultation")
    swapped[a], swapped[b] = swapped[b], swapped[a]

    ok = edit(client, stages=[{"key": s["key"], "label": s["label"], "enabled": s["enabled"]} for s in swapped])

    assert ok.status_code == 200
    assert [s["key"] for s in client.get("/api/v1/pipeline/stages").json()][:3] == ["enquiry", "consultation", "qualified"]
    across = list(config(client)["stages"])
    across[0], across[5] = across[5], across[0]  # a buying-phase stage ahead of enquiry
    refused = edit(client, stages=[{"key": s["key"], "label": s["label"], "enabled": s["enabled"]} for s in across])
    assert refused.status_code == 422
    assert "phase" in refused.json()["detail"]


def test_an_unused_stage_can_be_switched_off_and_then_no_engagement_can_move_into_it(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    changed = edit(client, stages=with_stage(client, "proposal", enabled=False))

    assert changed.status_code == 200
    assert "proposal" not in [s["key"] for s in client.get("/api/v1/pipeline/stages").json()]
    assert "proposal" not in [c["stage"] for c in client.get("/api/v1/pipeline").json()["columns"]]
    refused = client.post(f"/api/v1/engagements/{engagement_id}/stage", json={"stage": "proposal"})
    assert refused.status_code == 422
    assert "not in use" in refused.json()["detail"]


def test_a_stage_that_engagements_still_use_cannot_be_switched_off(client: TestClient) -> None:
    new_opportunity(client)
    new_opportunity(client)

    refused = edit(client, stages=with_stage(client, "enquiry", enabled=False))

    assert refused.status_code == 409
    assert "2 engagements" in refused.json()["detail"]
    assert next(s for s in config(client)["stages"] if s["key"] == "enquiry")["enabled"] is True


def test_the_first_and_last_stages_cannot_be_switched_off(client: TestClient) -> None:
    for key in ("enquiry", "closed"):
        refused = edit(client, stages=with_stage(client, key, enabled=False))
        assert refused.status_code in (409, 422)
    assert all(s["enabled"] for s in config(client)["stages"])


def test_invalid_configurations_are_refused_with_a_reason_and_change_nothing(client: TestClient) -> None:
    stages = [{"key": s["key"], "label": s["label"], "enabled": s["enabled"]} for s in config(client)["stages"]]

    cases = {
        "missing stage": edit(client, stages=stages[:-1]),
        "unknown stage": edit(client, stages=stages + [{"key": "bogus", "label": "Bogus", "enabled": True}]),
        "duplicate stage": edit(client, stages=stages + [stages[0]]),
        "blank label": edit(client, stages=with_stage(client, "qualified", label="  ")),
        "unknown role": edit(client, roles=["agent", "wizard"]),
        "no agent role": edit(client, roles=["admin"]),
        "no held outcome": edit(client, appointment_outcomes=["no_show"]),
        "unknown outcome": edit(client, appointment_outcomes=["held", "ghosted"]),
    }

    for name, response in cases.items():
        assert response.status_code == 422, name
        assert response.json()["detail"], name
    assert config(client)["customised"] is False


def test_roles_and_appointment_outcomes_can_be_edited(client: TestClient) -> None:
    changed = edit(client, roles=["agent", "setter"], appointment_outcomes=["held", "no_show"])

    assert changed.status_code == 200
    body = config(client)
    assert role_keys(body) == ["agent", "setter"]
    assert [o["key"] for o in body["appointment_outcomes"]] == ["held", "no_show"]
    assert [o["label"] for o in body["appointment_outcomes"]] == ["Held", "No-show"]


def test_choosing_a_profile_again_resets_customisations(client: TestClient) -> None:
    edit(client, stages=with_stage(client, "consultation", label="Intro call"))

    set_profile(client, "solo")

    body = config(client)
    assert body["customised"] is False
    assert next(s for s in body["stages"] if s["key"] == "consultation")["label"] == "Discovery call"


def test_every_change_is_logged_with_who_and_when(client: TestClient) -> None:
    set_profile(client, "setter_closer")
    edit(client, stages=with_stage(client, "consultation", label="Intro call"))

    log = client.get("/api/v1/agency/config/changes").json()

    assert [e["field"] for e in log] == ["config.profile", "config.stages"]
    assert log[0]["earlier_value"] == "solo" and log[0]["new_value"] == "setter_closer"
    assert all(e["changed_by"] == "Local agent" and e["changed_at"] for e in log)


def test_saving_the_same_configuration_again_logs_nothing(client: TestClient) -> None:
    edit(client)
    set_profile(client, "solo")

    assert client.get("/api/v1/agency/config/changes").json() == []


def test_the_configuration_survives_a_restart(app_client: ClientFactory) -> None:
    first = app_client()
    set_profile(first, "setter_closer")
    edit(first, stages=with_stage(first, "consultation", label="Intro call"))

    restarted = app_client()

    body = config(restarted)
    assert body["profile"] == "setter_closer"
    assert next(s for s in body["stages"] if s["key"] == "consultation")["label"] == "Intro call"


def test_two_agencies_keep_their_own_configuration(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    set_profile(client, "setter_closer")

    elsewhere = app_client(another_agency)

    assert config(elsewhere)["profile"] == "solo"
    assert role_keys(config(elsewhere)) == ["agent"]
    set_profile(elsewhere, "small_team")
    assert config(client)["profile"] == "setter_closer"
    assert app_client(None).get("/api/v1/agency/config").status_code == 403
