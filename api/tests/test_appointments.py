"""Slice C (#89): appointments with a held outcome and a logged ownership handoff.

Booking never changes who owns the engagement. On an agency with both setter and closer roles, marking an
appointment held hands the engagement to its host and logs it. Observed through the HTTP API; synthetic.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity

WHEN = "2026-12-03T10:00:00+11:00"


def book(client: TestClient, engagement_id: str, **extra: Any) -> Any:
    body = {"booked_by": "Sam Setter", "host": "Cleo Closer", "attendee": "Tash Kumar", "scheduled_at": WHEN, **extra}
    return client.post(f"/api/v1/engagements/{engagement_id}/appointments", json=body)


def booked(client: TestClient, engagement_id: str, **extra: Any) -> dict[str, Any]:
    response = book(client, engagement_id, **extra)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def outcome(client: TestClient, appointment_id: str, value: str) -> Any:
    return client.put(f"/api/v1/appointments/{appointment_id}/outcome", json={"outcome": value})


def owner(client: TestClient, engagement_id: str) -> Any:
    return client.get(f"/api/v1/engagements/{engagement_id}").json()["owner"]


def changes(client: TestClient, engagement_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/engagements/{engagement_id}/appointments/changes")
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


def team(client: TestClient) -> None:
    assert client.put("/api/v1/agency/profile", json={"profile": "setter_closer"}).status_code == 200


def test_booking_records_who_booked_who_hosts_and_when_and_leaves_ownership_alone(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)

    appointment = booked(client, engagement_id)

    assert appointment["booked_by"] == "Sam Setter"
    assert appointment["host"] == "Cleo Closer"
    assert appointment["attendee"] == "Tash Kumar"
    assert appointment["scheduled_at"].startswith("2026-12-02T23:00:00")
    assert appointment["outcome"] is None and appointment["status"] == "scheduled"
    assert owner(client, engagement_id) is None
    listed = client.get(f"/api/v1/engagements/{engagement_id}/appointments").json()
    assert [a["id"] for a in listed] == [appointment["id"]]


def test_marking_held_on_a_setter_closer_agency_hands_the_engagement_to_the_host_and_logs_it(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)

    held = outcome(client, appointment["id"], "held")

    assert held.status_code == 200
    body = held.json()
    assert body["outcome"] == "held" and body["status"] == "held"
    assert body["outcome_changed_by"] == "Local agent" and body["outcome_changed_at"]
    assert body["handed_off_to"] == "Cleo Closer"
    assert owner(client, engagement_id) == "Cleo Closer"
    handoff = [c for c in changes(client, engagement_id) if c["field"] == "owner"]
    assert [(c["earlier_value"], c["new_value"], c["source"]["kind"]) for c in handoff] == [(None, "Cleo Closer", "appointment_held")]
    assert handoff[0]["source"]["appointment_id"] == appointment["id"]


def test_marking_held_on_a_solo_agency_does_not_hand_off(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)

    held = outcome(client, appointment["id"], "held")

    assert held.status_code == 200 and held.json()["handed_off_to"] is None
    assert owner(client, engagement_id) is None


def test_held_twice_is_refused_and_a_correction_from_no_show_is_allowed_and_logged(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)
    assert outcome(client, appointment["id"], "no_show").status_code == 200

    corrected = outcome(client, appointment["id"], "held")
    again = outcome(client, appointment["id"], "held")

    assert corrected.status_code == 200 and corrected.json()["handed_off_to"] == "Cleo Closer"
    assert again.status_code == 409
    assert "already" in again.json()["detail"]
    log = [(c["field"], c["earlier_value"], c["new_value"]) for c in changes(client, engagement_id) if c["field"] == "outcome"]
    assert log == [("outcome", None, "no_show"), ("outcome", "no_show", "held")]


def test_a_handoff_to_the_same_host_is_not_logged_twice(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    first = booked(client, engagement_id)
    second = booked(client, engagement_id, scheduled_at="2026-12-10T10:00:00+11:00")

    outcome(client, first["id"], "held")
    outcome(client, second["id"], "held")

    assert [c["new_value"] for c in changes(client, engagement_id) if c["field"] == "owner"] == ["Cleo Closer"]


def test_an_outcome_the_agency_does_not_use_is_refused_and_rescheduled_is_not_an_outcome_to_set(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)
    current = client.get("/api/v1/agency/config").json()
    client.put(
        "/api/v1/agency/config",
        json={
            "stages": [{"key": s["key"], "label": s["label"], "enabled": s["enabled"]} for s in current["stages"]],
            "roles": ["agent"],
            "appointment_outcomes": ["held", "cancelled"],
        },
    )

    refused = outcome(client, appointment["id"], "no_show")
    unknown = outcome(client, appointment["id"], "ghosted")
    resched = outcome(client, appointment["id"], "rescheduled")

    assert refused.status_code == 422 and "does not use" in refused.json()["detail"]
    assert unknown.status_code == 422
    assert resched.status_code == 422 and "reschedule" in resched.json()["detail"].lower()
    assert outcome(client, appointment["id"], "cancelled").status_code == 200


def test_rescheduling_keeps_one_appointment_and_logs_the_old_and_new_time(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)

    moved = client.post(f"/api/v1/appointments/{appointment['id']}/reschedule", json={"scheduled_at": "2026-12-04T15:30:00+11:00"})

    assert moved.status_code == 200
    assert moved.json()["id"] == appointment["id"] and moved.json()["outcome"] is None
    assert len(client.get(f"/api/v1/engagements/{engagement_id}/appointments").json()) == 1
    log = [c for c in changes(client, engagement_id) if c["field"] == "scheduled_at"]
    assert len(log) == 1 and log[0]["earlier_value"].startswith("2026-12-02T23:00") and log[0]["new_value"].startswith("2026-12-04T04:30")


def test_a_held_or_cancelled_appointment_cannot_be_rescheduled(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)
    outcome(client, appointment["id"], "held")

    refused = client.post(f"/api/v1/appointments/{appointment['id']}/reschedule", json={"scheduled_at": "2026-12-04T15:30:00+11:00"})

    assert refused.status_code == 409


def test_booking_the_same_engagement_host_and_time_twice_is_refused(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    booked(client, engagement_id)

    again = book(client, engagement_id)

    assert again.status_code == 409 and "already booked" in again.json()["detail"]
    assert book(client, engagement_id, host="Someone Else").status_code == 201


def test_bad_booking_input_is_refused_with_a_reason(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    assert book(client, engagement_id, host="  ").status_code == 422
    assert book(client, engagement_id, booked_by="").status_code == 422
    assert book(client, engagement_id, scheduled_at="soon").status_code == 422
    assert book(client, "00000000-0000-0000-0000-000000000000").status_code == 404
    assert outcome(client, "00000000-0000-0000-0000-000000000000", "held").status_code == 404


def test_appointments_survive_a_restart(app_client: ClientFactory) -> None:
    first = app_client()
    team(first)
    engagement_id = new_opportunity(first)
    appointment = booked(first, engagement_id)
    outcome(first, appointment["id"], "held")

    restarted = app_client()

    listed = restarted.get(f"/api/v1/engagements/{engagement_id}/appointments").json()
    assert [(a["id"], a["outcome"]) for a in listed] == [(appointment["id"], "held")]
    assert owner(restarted, engagement_id) == "Cleo Closer"


def test_appointments_belong_to_their_agency(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    engagement_id = new_opportunity(client)
    appointment = booked(client, engagement_id)

    elsewhere = app_client(another_agency)

    assert elsewhere.get(f"/api/v1/engagements/{engagement_id}/appointments").status_code == 404
    assert outcome(elsewhere, appointment["id"], "held").status_code == 404
    assert book(elsewhere, engagement_id).status_code == 404
