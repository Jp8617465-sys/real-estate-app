"""Slice J (#98): adviser capacity and stalled mandates.

Active engagements per adviser, time since the last meaningful client update, paused engagements with a
reason, and agreement-to-settlement time. Thresholds are set by the agency, never by us; nothing is flagged
unless one is given. Definitions are on the page. These are management measures, not benchmarks.
Observed through the HTTP API; synthetic material.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def engagement(client: TestClient, owner: str | None = None) -> str:
    engagement_id = new_opportunity(client)
    if owner:
        assert client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": owner}).status_code == 200
    return engagement_id


def capacity(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/capacity", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def advisers(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {a["owner"]: a for a in body["advisers"]}


def talk(client: TestClient, engagement_id: str, days_ago: int = 0, channel: str = "call") -> None:
    body: dict[str, Any] = {"direction": "out", "channel": channel, "subject": "Update"}
    if days_ago:
        body["occurred_at"] = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    assert client.post(f"/api/v1/engagements/{engagement_id}/communications", json=body).status_code == 201


def test_active_engagements_are_counted_per_adviser_and_nobody_is_flagged_without_a_threshold(client: TestClient) -> None:
    for owner, n in (("Ana", 5), ("Ben", 2), ("Cy", 8)):
        for _ in range(n):
            engagement(client, owner)

    body = capacity(client)

    assert {o: a["active"] for o, a in advisers(body).items()} == {"Ana": 5, "Ben": 2, "Cy": 8}
    assert all(a["over_threshold"] is False for a in body["advisers"]) and body["thresholds"]["max_active"] is None
    flagged = capacity(client, max_active=6)
    assert [o for o, a in advisers(flagged).items() if a["over_threshold"]] == ["Cy"]
    assert flagged["thresholds"]["max_active"] == 6


def test_closed_engagements_are_not_active_and_unowned_ones_are_grouped(client: TestClient) -> None:
    open_one = engagement(client, "Ana")
    closed = engagement(client, "Ana")
    engagement(client)
    client.post(f"/api/v1/engagements/{closed}/stage", json={"stage": "closed", "reason": "did not proceed"})

    body = capacity(client)

    assert advisers(body)["Ana"]["active"] == 1 and advisers(body)["No owner"]["active"] == 1
    assert open_one in [e["engagement_id"] for e in body["engagements"]] and closed not in [e["engagement_id"] for e in body["engagements"]]


def test_a_logged_communication_is_a_meaningful_update_but_a_record_change_is_not(client: TestClient) -> None:
    never = engagement(client, "Ana")
    recent = engagement(client, "Ana")
    old = engagement(client, "Ana")
    talk(client, recent, 0)
    talk(client, old, 20, "note")
    client.put(f"/api/v1/engagements/{never}/owner", json={"owner": "Ana"})
    client.put(f"/api/v1/engagements/{never}/brief/bedrooms", json={"value": "3"})

    body = capacity(client, stale_days=14)

    days = {e["engagement_id"]: e["days_since_update"] for e in body["engagements"]}
    assert days[never] is None and days[recent] == 0 and days[old] == 20
    assert {s["engagement_id"] for s in body["stale"]} == {never, old}
    never_row = next(s for s in body["stale"] if s["engagement_id"] == never)
    assert "no update" in never_row["detail"].lower()
    assert capacity(client)["stale"] == []
    assert {s["engagement_id"] for s in capacity(client, stale_days=0)["stale"]} == {never, old, recent}


def test_pausing_needs_a_reason_from_a_fixed_list_and_paused_engagements_leave_the_active_count(client: TestClient) -> None:
    kept = engagement(client, "Ana")
    paused = engagement(client, "Ana")

    bad = client.post(f"/api/v1/engagements/{paused}/pause", json={"reason": "bored"})
    missing = client.post(f"/api/v1/engagements/{paused}/pause", json={})
    ok = client.post(f"/api/v1/engagements/{paused}/pause", json={"reason": "finance", "note": "Waiting on the pre-approval"})
    again = client.post(f"/api/v1/engagements/{paused}/pause", json={"reason": "supply"})

    assert bad.status_code == 422 and missing.status_code == 422 and ok.status_code == 201 and again.status_code == 409
    body = capacity(client)
    assert advisers(body)["Ana"]["active"] == 1 and advisers(body)["Ana"]["paused"] == 1
    assert [(p["engagement_id"], p["reason"], p["note"], p["paused_days"]) for p in body["paused"]] == [(paused, "finance", "Waiting on the pre-approval", 0)]
    assert kept not in [p["engagement_id"] for p in body["paused"]]


def test_resuming_returns_it_to_active_and_resuming_an_unpaused_engagement_is_refused(client: TestClient) -> None:
    engagement_id = engagement(client, "Ana")
    client.post(f"/api/v1/engagements/{engagement_id}/pause", json={"reason": "expectations"})

    resumed = client.post(f"/api/v1/engagements/{engagement_id}/resume")
    again = client.post(f"/api/v1/engagements/{engagement_id}/resume")

    assert resumed.status_code == 200 and again.status_code == 409
    body = capacity(client)
    assert advisers(body)["Ana"]["active"] == 1 and body["paused"] == []
    client.post(f"/api/v1/engagements/{engagement_id}/pause", json={"reason": "supply"})
    assert [p["reason"] for p in capacity(client)["paused"]] == ["supply"]


def test_agreement_to_settlement_time_is_shown_with_how_many_records_it_rests_on(client: TestClient) -> None:
    for signed, settled in (("2026-10-01", "2026-11-10"), ("2026-10-05", "2026-11-04")):
        engagement_id = engagement(client, "Ana")
        client.put(f"/api/v1/engagements/{engagement_id}/milestones/agreement_signed", json={"occurred_on": signed})
        client.put(f"/api/v1/engagements/{engagement_id}/milestones/settlement", json={"occurred_on": settled})
    unfinished = engagement(client, "Ana")
    client.put(f"/api/v1/engagements/{unfinished}/milestones/agreement_signed", json={"occurred_on": "2026-10-01"})

    stat = capacity(client)["agreement_to_settlement"]

    assert stat["n"] == 2 and stat["mean_days"] == 35.0 and stat["thin"] is True


def test_the_definitions_say_these_are_management_measures_not_benchmarks(client: TestClient) -> None:
    text = " ".join(capacity(client)["definitions"]).lower()

    assert "not benchmarks" in text and "meaningful" in text and "profit" in text


def test_bad_thresholds_are_refused(client: TestClient) -> None:
    assert client.get("/api/v1/capacity", params={"max_active": 0}).status_code == 422
    assert client.get("/api/v1/capacity", params={"stale_days": -1}).status_code == 422


def test_capacity_survives_a_restart_and_belongs_to_its_agency(app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    first = app_client()
    engagement_id = engagement(first, "Ana")
    first.post(f"/api/v1/engagements/{engagement_id}/pause", json={"reason": "finance"})

    restarted = app_client()
    elsewhere = app_client(another_agency)

    assert [p["reason"] for p in capacity(restarted)["paused"]] == ["finance"]
    assert capacity(elsewhere)["advisers"] == [] and capacity(elsewhere)["paused"] == []
    assert elsewhere.post(f"/api/v1/engagements/{engagement_id}/pause", json={"reason": "supply"}).status_code == 404
