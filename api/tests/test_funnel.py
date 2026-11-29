"""Slice H (#95): the conversion funnel and its exceptions, from enquiry to settlement.

Counts distinct engagements opened by enquiries in a period; rates are step to step. Retainer received is
counted as a paying client and settlement separately; nothing here is revenue or cash. Observed through the
HTTP API; synthetic material.
"""
from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory


def enquire(client: TestClient, n: int, source: str = "website form") -> dict[str, Any]:
    response = client.post("/api/v1/enquiries", json={"source": source, "name": f"Person {n}", "email": f"p{n}@example.test"})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def book(client: TestClient, engagement_id: str, host: str = "Cleo Closer", at: str = "2026-12-03T10:00:00+11:00") -> dict[str, Any]:
    response = client.post(f"/api/v1/engagements/{engagement_id}/appointments", json={"booked_by": "Sam Setter", "host": host, "scheduled_at": at})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def outcome(client: TestClient, appointment_id: str, value: str) -> None:
    assert client.put(f"/api/v1/appointments/{appointment_id}/outcome", json={"outcome": value}).status_code == 200


def milestone(client: TestClient, engagement_id: str, kind: str, on: str = "2026-12-01") -> None:
    assert client.put(f"/api/v1/engagements/{engagement_id}/milestones/{kind}", json={"occurred_on": on}).status_code == 200


def funnel(client: TestClient, **params: Any) -> dict[str, Any]:
    today = date.today()
    query = {"from": (today - timedelta(days=1)).isoformat(), "to": (today + timedelta(days=1)).isoformat(), **params}
    response = client.get("/api/v1/funnel", params=query)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def steps(body: dict[str, Any]) -> dict[str, int]:
    return {s["key"]: s["count"] for s in body["steps"]}


def populate(client: TestClient) -> list[str]:
    """10 enquiries: 6 booked, 4 held, 2 signed (one with a retainer), 1 settled. Source: 6 website, 4 referral."""
    ids = [enquire(client, n, "website form" if n < 6 else "referral")["engagement_id"] for n in range(10)]
    appts = [book(client, ids[n]) for n in range(6)]
    for n in range(4):
        outcome(client, appts[n]["id"], "held")
    outcome(client, appts[4]["id"], "no_show")
    milestone(client, ids[0], "agreement_signed")
    milestone(client, ids[1], "agreement_signed")
    milestone(client, ids[0], "retainer_received", "2026-12-02")
    milestone(client, ids[0], "settlement", "2027-02-01")
    return ids


def test_the_funnel_counts_each_step_and_the_rates_between_steps(client: TestClient) -> None:
    populate(client)

    body = funnel(client)

    assert steps(body) == {"opened": 10, "booked": 6, "held": 4, "agreement_signed": 2, "retainer_received": 1, "settled": 1}
    rates = {s["key"]: s["rate_from_previous"] for s in body["steps"]}
    assert rates["opened"] is None and rates["booked"] == 0.6 and rates["held"] == round(4 / 6, 4) and rates["agreement_signed"] == 0.5
    assert body["base"] == 10 and body["thin"] is False


def test_a_source_filter_changes_the_counts(client: TestClient) -> None:
    populate(client)

    body = funnel(client, source="referral")

    assert steps(body) == {"opened": 4, "booked": 0, "held": 0, "agreement_signed": 0, "retainer_received": 0, "settled": 0}
    assert body["base"] == 4 and body["thin"] is True and "fewer than 5" in body["thin_note"]
    assert {s["rate_from_previous"] for s in body["steps"][2:]} == {None}
    assert steps(funnel(client, source="website form"))["booked"] == 6


def test_a_retainer_is_a_paying_client_and_settlement_is_counted_separately_and_nothing_is_revenue(client: TestClient) -> None:
    ids = populate(client)
    milestone(client, ids[2], "retainer_received", "2026-12-02")

    body = funnel(client)

    assert steps(body)["retainer_received"] == 2 and steps(body)["settled"] == 1
    labels = {s["key"]: s["label"] for s in body["steps"]}
    assert labels["retainer_received"] == "Paying client (retainer received)" and labels["settled"] == "Settled"
    text = " ".join(body["notes"]).lower()
    assert "revenue" in text and "cash" in text and "not" in text


def test_enquiries_that_did_not_open_an_opportunity_are_counted_apart(client: TestClient) -> None:
    first = enquire(client, 1)
    client.post("/api/v1/enquiries", json={"source": "website form", "name": "Again", "email": "p1@example.test"})
    client.post("/api/v1/enquiries", json={"source": "website form", "name": "No contact"})

    body = funnel(client)

    assert body["enquiries"] == {"received": 3, "opened": 1, "logged_on_open_engagement": 1, "needs_review": 1}
    assert steps(body)["opened"] == 1 and first["outcome"] == "opportunity_opened"


def test_an_appointment_logged_twice_counts_once_in_the_funnel_and_appears_once_in_exceptions(client: TestClient) -> None:
    engagement_id = enquire(client, 1)["engagement_id"]
    book(client, engagement_id, host="Cleo Closer")
    book(client, engagement_id, host="Dana Closer")

    body = funnel(client)

    assert steps(body)["booked"] == 1
    duplicates = [e for e in body["exceptions"] if e["kind"] == "duplicate_booking"]
    assert len(duplicates) == 1 and duplicates[0]["engagement_id"] == engagement_id


def test_a_held_appointment_with_no_signed_agreement_after_the_agreed_days_is_an_exception(client: TestClient) -> None:
    engagement_id = enquire(client, 1)["engagement_id"]
    outcome(client, book(client, engagement_id)["id"], "held")

    fresh = funnel(client, stalled_days=14)
    stalled = funnel(client, stalled_days=0)

    assert [e for e in fresh["exceptions"] if e["kind"] == "held_not_signed"] == []
    found = [e for e in stalled["exceptions"] if e["kind"] == "held_not_signed"]
    assert len(found) == 1 and found[0]["engagement_id"] == engagement_id and "no signed agreement" in found[0]["detail"].lower()
    milestone(client, engagement_id, "agreement_signed")
    assert [e for e in funnel(client, stalled_days=0)["exceptions"] if e["kind"] == "held_not_signed"] == []


def test_a_missed_appointment_with_no_later_booking_and_a_held_for_review_enquiry_are_exceptions(client: TestClient) -> None:
    engagement_id = enquire(client, 1)["engagement_id"]
    missed = book(client, engagement_id)
    outcome(client, missed["id"], "no_show")
    client.post("/api/v1/enquiries", json={"source": "website form", "name": "No contact"})

    kinds = {e["kind"] for e in funnel(client)["exceptions"]}

    assert {"no_show_without_followup", "enquiry_needs_review"} <= kinds
    book(client, engagement_id, at="2026-12-10T10:00:00+11:00")
    assert "no_show_without_followup" not in {e["kind"] for e in funnel(client)["exceptions"]}


def test_a_period_with_nothing_is_empty_not_an_error_and_a_backwards_period_is_refused(client: TestClient) -> None:
    populate(client)

    empty = client.get("/api/v1/funnel", params={"from": "2020-01-01", "to": "2020-01-31"})

    assert empty.status_code == 200 and steps(empty.json())["opened"] == 0 and empty.json()["thin"] is True
    assert client.get("/api/v1/funnel", params={"from": "2026-12-31", "to": "2026-01-01"}).status_code == 422
    assert client.get("/api/v1/funnel", params={"stalled_days": -1}).status_code == 422


def test_another_agencys_records_never_appear(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    populate(client)

    elsewhere = app_client(another_agency)

    body = elsewhere.get("/api/v1/funnel").json()
    assert steps(body)["opened"] == 0 and body["exceptions"] == []
