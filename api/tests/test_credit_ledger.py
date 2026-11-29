"""Slice D (#90): a credit ledger kept separate from ownership.

Append-only entries (qualified, booked, held) credited to the person who did the work. The app produces a
reviewable list per period; it does not calculate pay. Only agencies with a setter role keep credit.
Observed through the HTTP API; synthetic material.
"""
from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity

WHEN = "2026-12-03T10:00:00+11:00"


def team(client: TestClient) -> None:
    assert client.put("/api/v1/agency/profile", json={"profile": "setter_closer"}).status_code == 200


def appointment(client: TestClient, engagement_id: str, **extra: Any) -> dict[str, Any]:
    body = {"booked_by": "Sam Setter", "host": "Cleo Closer", "scheduled_at": WHEN, **extra}
    response = client.post(f"/api/v1/engagements/{engagement_id}/appointments", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def outcome(client: TestClient, appointment_id: str, value: str) -> Any:
    return client.put(f"/api/v1/appointments/{appointment_id}/outcome", json={"outcome": value})


def credits(client: TestClient, engagement_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/engagements/{engagement_id}/credits")
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


def manual(client: TestClient, engagement_id: str, kind: str, credited_to: str = "Sam Setter", **extra: Any) -> Any:
    return client.post(f"/api/v1/engagements/{engagement_id}/credits", json={"kind": kind, "credited_to": credited_to, **extra})


def kinds(entries: list[dict[str, Any]]) -> list[tuple[str, str, bool]]:
    return [(e["kind"], e["credited_to"], e["is_reversal"]) for e in entries]


def test_an_agency_without_a_setter_role_keeps_no_credit(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    booked = appointment(client, engagement_id)
    outcome(client, booked["id"], "held")

    assert credits(client, engagement_id) == []
    refused = manual(client, engagement_id, "qualified")
    assert refused.status_code == 409 and "does not" in refused.json()["detail"]


def test_booking_and_holding_credit_the_person_who_booked(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)

    booked = appointment(client, engagement_id)
    assert kinds(credits(client, engagement_id)) == [("booked", "Sam Setter", False)]
    outcome(client, booked["id"], "held")

    entries = credits(client, engagement_id)
    assert kinds(entries) == [("booked", "Sam Setter", False), ("held", "Sam Setter", False)]
    assert entries[1]["appointment_id"] == booked["id"] and entries[1]["reversed"] is False


def test_reassigning_the_engagement_later_does_not_change_who_is_credited(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    booked = appointment(client, engagement_id)

    outcome(client, booked["id"], "held")

    assert client.get(f"/api/v1/engagements/{engagement_id}").json()["owner"] == "Cleo Closer"
    assert [e["credited_to"] for e in credits(client, engagement_id)] == ["Sam Setter", "Sam Setter"]


def test_correcting_a_held_appointment_reverses_its_credit_and_holding_it_again_credits_it_again(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    booked = appointment(client, engagement_id)
    outcome(client, booked["id"], "held")

    outcome(client, booked["id"], "no_show")
    after_correction = credits(client, engagement_id)
    held_entry = next(e for e in after_correction if e["kind"] == "held" and not e["is_reversal"])
    reversal = next(e for e in after_correction if e["is_reversal"])
    assert held_entry["reversed"] is True and reversal["reverses"] == held_entry["id"]
    assert "outcome" in reversal["reason"].lower()

    outcome(client, booked["id"], "held")
    active_held = [e for e in credits(client, engagement_id) if e["kind"] == "held" and not e["is_reversal"] and not e["reversed"]]
    assert len(active_held) == 1


def test_a_cancelled_or_no_show_appointment_cannot_be_credited_as_held(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    gone = appointment(client, engagement_id)
    outcome(client, gone["id"], "no_show")

    refused = manual(client, engagement_id, "held", appointment_id=gone["id"])

    assert refused.status_code == 422 and "held" in refused.json()["detail"]


def test_a_duplicate_held_credit_for_the_same_appointment_is_refused(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    held = appointment(client, engagement_id)
    outcome(client, held["id"], "held")

    again = manual(client, engagement_id, "held", appointment_id=held["id"])

    assert again.status_code == 409 and "already" in again.json()["detail"]
    assert len([e for e in credits(client, engagement_id) if e["kind"] == "held"]) == 1


def test_qualified_is_credited_once_per_engagement_and_needs_a_name(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)

    first = manual(client, engagement_id, "qualified")
    again = manual(client, engagement_id, "qualified", credited_to="Someone Else")
    blank = manual(client, engagement_id, "qualified", credited_to="  ")

    assert first.status_code == 201 and first.json()["credited_to"] == "Sam Setter"
    assert again.status_code == 409
    assert blank.status_code == 422
    assert manual(client, engagement_id, "bogus").status_code == 422


def test_an_entry_can_only_be_reversed_with_a_reason_and_only_once_and_never_edited(client: TestClient) -> None:
    team(client)
    engagement_id = new_opportunity(client)
    entry = manual(client, engagement_id, "qualified").json()

    no_reason = client.post(f"/api/v1/credits/{entry['id']}/reverse", json={"reason": "  "})
    reversed_ = client.post(f"/api/v1/credits/{entry['id']}/reverse", json={"reason": "Entered against the wrong enquiry"})
    twice = client.post(f"/api/v1/credits/{entry['id']}/reverse", json={"reason": "again"})
    of_reversal = client.post(f"/api/v1/credits/{reversed_.json()['id']}/reverse", json={"reason": "undo the undo"})

    assert no_reason.status_code == 422
    assert reversed_.status_code == 201 and reversed_.json()["is_reversal"] is True and reversed_.json()["reverses"] == entry["id"]
    assert twice.status_code == 409
    assert of_reversal.status_code == 422
    assert client.put(f"/api/v1/credits/{entry['id']}", json={"credited_to": "Other"}).status_code in (404, 405)
    assert client.delete(f"/api/v1/credits/{entry['id']}").status_code in (404, 405)
    assert [e["reversed"] for e in credits(client, engagement_id) if not e["is_reversal"]] == [True]
    assert client.post("/api/v1/credits/00000000-0000-0000-0000-000000000000/reverse", json={"reason": "x"}).status_code == 404


def test_the_period_report_lists_entries_and_counts_each_held_appointment_once(client: TestClient) -> None:
    team(client)
    first, second = new_opportunity(client), new_opportunity(client)
    a = appointment(client, first)
    b = appointment(client, second, booked_by="Sam Setter", scheduled_at="2026-12-04T10:00:00+11:00")
    c = appointment(client, second, booked_by="Pat Setter", scheduled_at="2026-12-05T10:00:00+11:00")
    outcome(client, a["id"], "held")
    outcome(client, b["id"], "no_show")
    outcome(client, c["id"], "held")
    today = date.today()

    report = client.get("/api/v1/credits", params={"from": (today - timedelta(days=1)).isoformat(), "to": (today + timedelta(days=1)).isoformat()}).json()

    assert [e["appointment_id"] for e in report["eligible_held"]] == [a["id"], c["id"]]
    assert {(r["credited_to"], r["held"]) for r in report["totals"]} == {("Sam Setter", 1), ("Pat Setter", 1)}
    assert "once" in report["definition"].lower() and "reversed" in report["definition"].lower()
    assert len(report["entries"]) == 3 + 2  # three bookings and two held entries
    assert "amount" not in str(report).lower() and "pay" not in report
    outside = client.get("/api/v1/credits", params={"from": "2020-01-01", "to": "2020-01-31"}).json()
    assert outside["entries"] == [] and outside["eligible_held"] == []
    assert client.get("/api/v1/credits", params={"from": "2026-12-31", "to": "2026-01-01"}).status_code == 422


def test_credit_survives_a_restart_and_belongs_to_its_agency(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    team(client)
    engagement_id = new_opportunity(client)
    booked = appointment(client, engagement_id)
    outcome(client, booked["id"], "held")

    restarted = app_client()
    elsewhere = app_client(another_agency)

    assert len(credits(restarted, engagement_id)) == 2
    assert elsewhere.get(f"/api/v1/engagements/{engagement_id}/credits").status_code == 404
    assert elsewhere.get("/api/v1/credits").json()["entries"] == []
