"""Phase P1 (#109): Today, one page that gathers what needs a person across the slices.

Every item is computed from existing records and links to its engagement. A clean agency says so. Stale
update flags appear only when a number of days is given. Observed through the HTTP API; synthetic material.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def today(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/v1/today", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def group(body: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next((g for g in body["groups"] if g["key"] == key), None)


def items(body: dict[str, Any], key: str) -> list[dict[str, Any]]:
    g = group(body, key)
    return g["items"] if g else []


def enquire(client: TestClient, n: int, **extra: Any) -> dict[str, Any]:
    body = {"source": "website form", "name": f"Person {n}", "email": f"p{n}@example.test", **extra}
    response = client.post("/api/v1/enquiries", json={k: v for k, v in body.items() if v is not None})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def book(client: TestClient, engagement_id: str, at: datetime, host: str = "Cleo Closer") -> dict[str, Any]:
    response = client.post(f"/api/v1/engagements/{engagement_id}/appointments", json={"booked_by": "Sam Setter", "host": host, "scheduled_at": at.isoformat()})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def move(client: TestClient, engagement_id: str, stage: str) -> None:
    assert client.post(f"/api/v1/engagements/{engagement_id}/stage", json={"stage": stage}).status_code == 200


def test_a_clean_agency_says_nothing_needs_attention(client: TestClient) -> None:
    body = today(client)

    assert body["total"] == 0 and body["groups"] == [] and body["coming_up"] == []
    assert "nothing needs attention" in body["message"].lower()


def test_an_incomplete_enquiry_is_listed_until_it_is_completed_or_dismissed(client: TestClient) -> None:
    held = enquire(client, 1, email=None)
    other = enquire(client, 2, email=None, name="Other Person")
    assert held["outcome"] == "needs_review"

    assert [i["title"] for i in items(today(client), "enquiry_needs_review")] == ["Person 1", "Other Person"]

    completed = client.post(f"/api/v1/enquiries/{held['id']}/resolve", json={"email": "p1@example.test"})
    dismissed = client.post(f"/api/v1/enquiries/{other['id']}/resolve", json={"dismiss": True, "reason": "Spam"})

    assert completed.status_code == 200 and completed.json()["outcome"] == "opportunity_opened"
    assert dismissed.status_code == 200
    assert group(today(client), "enquiry_needs_review") is None
    assert client.post(f"/api/v1/enquiries/{held['id']}/resolve", json={"email": "again@example.test"}).status_code == 409


def test_resolving_needs_something_to_resolve_it_with(client: TestClient) -> None:
    held = enquire(client, 1, email=None)

    nothing = client.post(f"/api/v1/enquiries/{held['id']}/resolve", json={})
    still_incomplete = client.post(f"/api/v1/enquiries/{held['id']}/resolve", json={"name": "New Name"})
    no_reason = client.post(f"/api/v1/enquiries/{held['id']}/resolve", json={"dismiss": True})

    assert nothing.status_code == 422 and no_reason.status_code == 422
    assert still_incomplete.status_code == 422 and "contact" in still_incomplete.json()["detail"].lower()
    assert client.post("/api/v1/enquiries/00000000-0000-0000-0000-000000000000/resolve", json={"dismiss": True, "reason": "x"}).status_code == 404
    assert len(items(today(client), "enquiry_needs_review")) == 1


def test_a_past_appointment_with_no_outcome_needs_one_and_a_future_one_is_coming_up(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    past = book(client, engagement_id, datetime.now(timezone.utc) - timedelta(days=2))
    soon = book(client, engagement_id, datetime.now(timezone.utc) + timedelta(days=2), host="Dana Closer")

    body = today(client)

    needs = items(body, "appointment_needs_outcome")
    assert [i["engagement_id"] for i in needs] == [engagement_id] and "no outcome" in needs[0]["detail"].lower()
    assert [c["appointment_id"] for c in body["coming_up"]] == [soon["id"]]
    client.put(f"/api/v1/appointments/{past['id']}/outcome", json={"outcome": "cancelled"})
    assert group(today(client), "appointment_needs_outcome") is None


def test_held_with_no_signed_agreement_a_no_show_and_a_double_booking_are_listed_and_clear_when_dealt_with(client: TestClient) -> None:
    held_id, missed_id, double_id = new_opportunity(client), new_opportunity(client), new_opportunity(client)
    held = book(client, held_id, datetime.now(timezone.utc) - timedelta(days=1))
    client.put(f"/api/v1/appointments/{held['id']}/outcome", json={"outcome": "held"})
    missed = book(client, missed_id, datetime.now(timezone.utc) - timedelta(days=1))
    client.put(f"/api/v1/appointments/{missed['id']}/outcome", json={"outcome": "no_show"})
    at = datetime.now(timezone.utc) + timedelta(days=3)
    book(client, double_id, at, "Cleo Closer")
    book(client, double_id, at, "Dana Closer")

    body = today(client, stalled_days=0)

    assert [i["engagement_id"] for i in items(body, "held_not_signed")] == [held_id]
    assert [i["engagement_id"] for i in items(body, "no_show_without_followup")] == [missed_id]
    assert [i["engagement_id"] for i in items(body, "duplicate_booking")] == [double_id]
    assert group(today(client), "held_not_signed") is None  # the default is 14 days
    client.put(f"/api/v1/engagements/{held_id}/milestones/agreement_signed", json={"occurred_on": date.today().isoformat()})
    book(client, missed_id, datetime.now(timezone.utc) + timedelta(days=5))
    after = today(client, stalled_days=0)
    assert group(after, "held_not_signed") is None and group(after, "no_show_without_followup") is None


def test_a_search_with_missing_readiness_items_unapproved_brief_changes_and_no_owner_is_listed(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    move(client, engagement_id, "searching")
    client.put(f"/api/v1/engagements/{engagement_id}/brief/bedrooms", json={"value": "3"})

    body = today(client)

    assert [i["engagement_id"] for i in items(body, "not_ready")] == [engagement_id] and "not ready" in items(body, "not_ready")[0]["detail"].lower()
    assert [i["engagement_id"] for i in items(body, "brief_unapproved")] == [engagement_id]
    assert [i["engagement_id"] for i in items(body, "no_owner")] == [engagement_id]
    client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "Cleo Closer"})
    client.post(f"/api/v1/engagements/{engagement_id}/brief/approvals", json={"approved_by": "Tash Kumar", "via": "client"})
    for key in ("appointment_signed", "scope_agreed", "fees_agreed", "authority_to_bid", "benefits_disclosed", "id_check"):
        client.put(f"/api/v1/engagements/{engagement_id}/readiness/{key}", json={"status": "done"})
    assert today(client)["groups"] == []


def test_an_id_check_deadline_within_14_days_is_listed_until_the_id_check_is_recorded(client: TestClient) -> None:
    soon, far = new_opportunity(client), new_opportunity(client)
    client.put(f"/api/v1/engagements/{soon}/milestones/settlement", json={"occurred_on": (date.today() + timedelta(days=10)).isoformat()})
    client.put(f"/api/v1/engagements/{far}/milestones/settlement", json={"occurred_on": (date.today() + timedelta(days=90)).isoformat()})

    listed = items(today(client), "id_check_due")

    assert [i["engagement_id"] for i in listed] == [soon]
    assert listed[0]["due_on"] == (date.today() + timedelta(days=7)).isoformat() and listed[0]["overdue"] is False
    assert "not legal advice" in listed[0]["detail"].lower()
    client.put(f"/api/v1/engagements/{soon}/readiness/id_check", json={"status": "done"})
    assert group(today(client), "id_check_due") is None


def test_an_overdue_id_check_is_marked_overdue(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    client.put(f"/api/v1/engagements/{engagement_id}/milestones/settlement", json={"occurred_on": (date.today() + timedelta(days=1)).isoformat()})

    listed = items(today(client), "id_check_due")

    assert listed[0]["overdue"] is True and listed[0]["due_on"] == (date.today() - timedelta(days=2)).isoformat()


def test_overdue_tasks_are_listed_with_their_owner(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    client.post("/api/v1/tasks", json={"title": "Send the contract", "engagement_id": engagement_id, "owner": "Cleo Closer", "due_on": (date.today() - timedelta(days=3)).isoformat()})
    client.post("/api/v1/tasks", json={"title": "Future job", "engagement_id": engagement_id, "owner": "Cleo Closer", "due_on": (date.today() + timedelta(days=3)).isoformat()})

    listed = items(today(client), "overdue_tasks")

    assert [(i["title"], i["engagement_id"]) for i in listed] == [("Send the contract", engagement_id)] and "Cleo Closer" in listed[0]["detail"]


def test_stale_updates_appear_only_when_a_number_of_days_is_given_and_paused_engagements_are_information_only(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    client.post(f"/api/v1/engagements/{engagement_id}/pause", json={"reason": "finance", "note": "Waiting on pre-approval"})
    other = new_opportunity(client)

    default = today(client)
    flagged = today(client, stale_days=14)

    assert group(default, "stale_update") is None
    assert [i["engagement_id"] for i in items(flagged, "stale_update")] == [other]
    paused = group(default, "paused")
    assert paused is not None and paused["informational"] is True and "finance" in paused["items"][0]["detail"].lower()
    assert default["total"] == 0 and "nothing needs attention" in default["message"].lower()


def test_each_item_links_to_its_engagement_and_the_total_counts_only_things_that_need_a_person(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    move(client, engagement_id, "searching")
    enquire(client, 9, email=None)

    body = today(client)

    assert body["total"] == sum(g["count"] for g in body["groups"] if not g["informational"])
    assert all(i["engagement_id"] for g in body["groups"] for i in g["items"] if g["key"] != "enquiry_needs_review")
    assert all(i["household_name"] for g in body["groups"] for i in g["items"] if i["engagement_id"])
    assert "need" in body["message"].lower() and str(body["total"]) in body["message"]


def test_closed_engagements_are_ignored(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    move(client, engagement_id, "searching")
    client.post(f"/api/v1/engagements/{engagement_id}/stage", json={"stage": "closed", "reason": "did not proceed"})

    assert today(client)["groups"] == []


def test_bad_thresholds_are_refused(client: TestClient) -> None:
    assert client.get("/api/v1/today", params={"stale_days": -1}).status_code == 422
    assert client.get("/api/v1/today", params={"stalled_days": 400}).status_code == 422


def test_today_belongs_to_its_agency(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    engagement_id = new_opportunity(client)
    move(client, engagement_id, "searching")
    enquire(client, 1, email=None)

    elsewhere = app_client(another_agency)

    assert today(elsewhere)["groups"] == []
    held = enquire(client, 5, email=None)
    assert elsewhere.post(f"/api/v1/enquiries/{held['id']}/resolve", json={"dismiss": True, "reason": "x"}).status_code == 404
