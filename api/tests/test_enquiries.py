"""Slice E (#91): enquiry intake port with duplicate handling.

An enquiry from an upstream system keeps its source and brand, opens an opportunity or is logged on the
client's open engagement, never overwrites an existing record, and incomplete submissions go to review.
The CRM-shaped input is a synthetic sample, not a live connection. Observed through the HTTP API.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def enquire(client: TestClient, **extra: Any) -> Any:
    body = {"source": "website form", "brand": "Main brand", "name": "Ava Buyer", "email": "ava@example.test", "mobile": "0400 000 111", **extra}
    return client.post("/api/v1/enquiries", json={k: v for k, v in body.items() if v is not None})


def sent(client: TestClient, **extra: Any) -> dict[str, Any]:
    response = enquire(client, **extra)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def engagements(client: TestClient) -> list[dict[str, Any]]:
    body: list[dict[str, Any]] = client.get("/api/v1/engagements").json()
    return body


def test_a_new_person_opens_an_opportunity_and_the_source_and_brand_are_preserved(client: TestClient) -> None:
    result = sent(client, budget_aud=900000, external_id="crm-1", message="Looking in the inner west")

    assert result["outcome"] == "opportunity_opened"
    assert result["duplicate_delivery"] is False
    engagement = client.get(f"/api/v1/engagements/{result['engagement_id']}").json()
    assert engagement["stage"] == "enquiry" and engagement["budget_aud"] == 900000
    assert engagement["client_names"] == ["Ava Buyer"]
    listed = client.get(f"/api/v1/engagements/{result['engagement_id']}/enquiries").json()
    assert [(e["source"], e["brand"], e["message"], e["external_id"]) for e in listed] == [
        ("website form", "Main brand", "Looking in the inner west", "crm-1")
    ]


def test_the_same_person_enquiring_again_is_logged_on_their_open_engagement_and_nothing_is_overwritten(client: TestClient) -> None:
    first = sent(client)

    again = sent(client, email="AVA@Example.Test", name="A. Buyer", mobile="0499 999 999", source="phone call", brand="Second brand")

    assert again["outcome"] == "logged_on_open_engagement"
    assert again["engagement_id"] == first["engagement_id"] and again["person_id"] == first["person_id"]
    assert len(engagements(client)) == 1
    person = client.get(f"/api/v1/people/{first['person_id']}").json()
    assert person["name"] == "Ava Buyer" and person["mobile"] == "0400 000 111"
    listed = client.get(f"/api/v1/engagements/{first['engagement_id']}/enquiries").json()
    assert [e["source"] for e in listed] == ["website form", "phone call"]


def test_a_match_on_a_formatted_mobile_number_counts(client: TestClient) -> None:
    first = sent(client, email=None, mobile="0400 000 111")

    again = sent(client, email=None, mobile="+61 400-000-111", name="Ava B")

    assert again["outcome"] == "logged_on_open_engagement" and again["person_id"] == first["person_id"]


def test_a_returning_client_with_no_open_engagement_opens_a_new_opportunity_in_their_household(client: TestClient) -> None:
    first = sent(client)
    closed = client.post(f"/api/v1/engagements/{first['engagement_id']}/stage", json={"stage": "closed", "reason": "did not proceed"})
    assert closed.status_code == 200

    again = sent(client, source="referral")

    assert again["outcome"] == "opportunity_opened" and "returning" in again["reason"].lower()
    assert again["person_id"] == first["person_id"] and again["engagement_id"] != first["engagement_id"]
    assert len(engagements(client)) == 2
    assert len(client.get("/api/v1/people").json()) == 1


def test_an_incomplete_enquiry_creates_nothing_and_is_surfaced_for_review(client: TestClient) -> None:
    no_contact = sent(client, email=None, mobile=None)
    no_name = sent(client, name=None, email="x@example.test")

    assert no_contact["outcome"] == "needs_review" and "contact" in no_contact["reason"].lower()
    assert no_name["outcome"] == "needs_review" and "name" in no_name["reason"].lower()
    assert engagements(client) == [] and client.get("/api/v1/people").json() == []
    review = client.get("/api/v1/enquiries", params={"outcome": "needs_review"}).json()
    assert {r["id"] for r in review} == {no_contact["id"], no_name["id"]}
    assert client.get("/api/v1/enquiries", params={"outcome": "opportunity_opened"}).json() == []


def test_the_same_delivery_twice_changes_nothing(client: TestClient) -> None:
    first = sent(client, external_id="crm-77")

    again = enquire(client, external_id="crm-77", name="Changed Name")

    assert again.status_code == 200
    assert again.json()["id"] == first["id"] and again.json()["duplicate_delivery"] is True
    assert len(engagements(client)) == 1
    assert len(client.get("/api/v1/enquiries").json()) == 1
    other_source = sent(client, external_id="crm-77", source="other feed", email="b@example.test", mobile=None, name="Bea Other")
    assert other_source["duplicate_delivery"] is False


def test_an_idempotency_key_replays_the_first_answer(client: TestClient) -> None:
    headers = {"Idempotency-Key": "delivery-1"}
    body = {"source": "website form", "name": "Cy Buyer", "email": "cy@example.test"}

    first = client.post("/api/v1/enquiries", json=body, headers=headers)
    second = client.post("/api/v1/enquiries", json=body, headers=headers)

    assert first.status_code == 201 and second.status_code == 201
    assert second.json() == first.json() and second.headers.get("Idempotent-Replay") == "true"
    assert len(engagements(client)) == 1


def test_a_crm_shaped_payload_is_mapped_and_labelled_as_a_synthetic_sample(client: TestClient) -> None:
    payload = {
        "id": "sample-crm-9",
        "properties": {"firstname": "Dee", "lastname": "Sample", "email": "dee@example.test", "phone": "0400 000 222", "source": "paid social", "brand": "Second brand", "message": "Hi"},
    }

    response = client.post("/api/v1/enquiries/from-crm", json=payload)

    assert response.status_code == 201, response.text
    result = response.json()
    assert result["outcome"] == "opportunity_opened"
    listed = client.get(f"/api/v1/engagements/{result['engagement_id']}/enquiries").json()
    assert [(e["source"], e["brand"], e["external_id"]) for e in listed] == [("paid social", "Second brand", "sample-crm-9")]
    assert client.get(f"/api/v1/engagements/{result['engagement_id']}").json()["client_names"] == ["Dee Sample"]
    feeds = client.get("/api/v1/enquiries/feeds").json()
    crm = next(f for f in feeds if f["key"] == "crm_webhook")
    assert crm["live"] is False and "synthetic" in crm["label"].lower()


def test_a_missing_source_or_a_bad_budget_is_refused(client: TestClient) -> None:
    assert client.post("/api/v1/enquiries", json={"name": "No Source", "email": "n@example.test"}).status_code == 422
    assert enquire(client, source="  ").status_code == 422
    assert enquire(client, budget_aud=-5).status_code == 422
    assert engagements(client) == []


def test_the_enquiry_list_is_paged_newest_first(client: TestClient) -> None:
    for n in range(3):
        sent(client, email=f"p{n}@example.test", mobile=None, name=f"Person {n}")

    page = client.get("/api/v1/enquiries", params={"limit": 2})

    assert page.headers["X-Total-Count"] == "3" and len(page.json()) == 2
    assert page.json()[0]["name"] == "Person 2"


def test_enquiries_survive_a_restart(app_client: ClientFactory) -> None:
    first = app_client()
    result = sent(first)

    restarted = app_client()

    listed = restarted.get(f"/api/v1/engagements/{result['engagement_id']}/enquiries").json()
    assert [e["id"] for e in listed] == [result["id"]]
    assert sent(restarted)["outcome"] == "logged_on_open_engagement"


def test_enquiries_belong_to_their_agency(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    result = sent(client)
    new_opportunity(client)

    elsewhere = app_client(another_agency)

    assert elsewhere.get("/api/v1/enquiries").json() == []
    assert elsewhere.get(f"/api/v1/engagements/{result['engagement_id']}/enquiries").status_code == 404
    mine = sent(elsewhere)
    assert mine["outcome"] == "opportunity_opened" and mine["person_id"] != result["person_id"]
