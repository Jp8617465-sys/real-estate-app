"""Slice F (#92): brands and teams within one agency.

An agency can run more than one brand, each with its own team. An enquiry for a brand lands in that brand,
boards and reports can be filtered by brand, the agency-wide view shows all, and agencies stay isolated.
Observed through the HTTP API; synthetic material.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def brands(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/v1/agency/brands")
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


def add(client: TestClient, key: str, name: str, members: list[str] | None = None) -> Any:
    return client.post("/api/v1/agency/brands", json={"key": key, "name": name, "members": members or []})


def two_brands(client: TestClient) -> None:
    assert add(client, "main", "Main Buyers", ["Ana", "Ben"]).status_code == 201
    assert add(client, "second", "Second Brand", ["Cy"]).status_code == 201


def enquire(client: TestClient, n: int, brand: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {"source": "website form", "name": f"Person {n}", "email": f"p{n}@example.test"}
    if brand:
        body["brand"] = brand
    response = client.post("/api/v1/enquiries", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def board_ids(client: TestClient, **params: str) -> set[str]:
    columns = client.get("/api/v1/pipeline", params=params).json()["columns"]
    return {e["id"] for c in columns for e in c["engagements"]}


def test_an_agency_starts_with_no_brands_and_can_add_brands_with_team_members(client: TestClient) -> None:
    assert brands(client) == []

    two_brands(client)

    listed = brands(client)
    assert [(b["key"], b["name"], b["members"], b["active"]) for b in listed] == [("main", "Main Buyers", ["Ana", "Ben"], True), ("second", "Second Brand", ["Cy"], True)]


def test_bad_brands_are_refused(client: TestClient) -> None:
    two_brands(client)

    assert add(client, "main", "Duplicate").status_code == 409
    assert add(client, "Bad Key!", "Bad").status_code == 422
    assert add(client, "third", "  ").status_code == 422
    assert client.put("/api/v1/agency/brands/nope", json={"name": "X", "members": [], "active": True}).status_code == 404


def test_an_enquiry_for_the_second_brand_lands_in_that_brand_and_not_on_the_first_brands_board(client: TestClient) -> None:
    two_brands(client)
    first = enquire(client, 1, "Main Buyers")
    second = enquire(client, 2, "second")

    assert client.get(f"/api/v1/engagements/{second['engagement_id']}").json()["brand"] == "second"
    assert client.get(f"/api/v1/engagements/{first['engagement_id']}").json()["brand"] == "main"
    assert board_ids(client, brand="main") == {first["engagement_id"]}
    assert board_ids(client, brand="second") == {second["engagement_id"]}
    assert board_ids(client) == {first["engagement_id"], second["engagement_id"]}
    listed = client.get("/api/v1/engagements", params={"brand": "second"}).json()
    assert [e["id"] for e in listed] == [second["engagement_id"]]


def test_an_enquiry_for_an_unknown_brand_is_still_received_and_says_so(client: TestClient) -> None:
    two_brands(client)

    result = enquire(client, 1, "Mystery Brand")

    assert result["outcome"] == "opportunity_opened" and "brand" in result["reason"].lower() and "not recognised" in result["reason"].lower()
    assert client.get(f"/api/v1/engagements/{result['engagement_id']}").json()["brand"] is None


def test_a_repeat_enquiry_for_another_brand_does_not_move_an_open_engagement(client: TestClient) -> None:
    two_brands(client)
    first = enquire(client, 1, "main")

    again = enquire(client, 1, "second")

    assert again["outcome"] == "logged_on_open_engagement" and again["engagement_id"] == first["engagement_id"]
    assert client.get(f"/api/v1/engagements/{first['engagement_id']}").json()["brand"] == "main"


def test_setting_an_engagements_brand_is_logged_and_unknown_brands_are_refused(client: TestClient) -> None:
    two_brands(client)
    engagement_id = new_opportunity(client)

    moved = client.put(f"/api/v1/engagements/{engagement_id}/brand", json={"brand": "second"})
    again = client.put(f"/api/v1/engagements/{engagement_id}/brand", json={"brand": "second"})
    unknown = client.put(f"/api/v1/engagements/{engagement_id}/brand", json={"brand": "nope"})
    cleared = client.put(f"/api/v1/engagements/{engagement_id}/brand", json={"brand": None})

    assert moved.status_code == 200 and moved.json()["brand"] == "second" and again.status_code == 200
    assert unknown.status_code == 422 and cleared.json()["brand"] is None
    log = [c for c in client.get(f"/api/v1/engagements/{engagement_id}/changes").json() if c["field"] == "brand"]
    assert [(c["earlier_value"], c["new_value"]) for c in log] == [(None, "second"), ("second", None)]


def test_filtering_by_an_unknown_brand_is_refused(client: TestClient) -> None:
    two_brands(client)

    assert client.get("/api/v1/pipeline", params={"brand": "nope"}).status_code == 422
    assert client.get("/api/v1/engagements", params={"brand": "nope"}).status_code == 422
    assert client.get("/api/v1/funnel", params={"brand": "nope"}).status_code == 422
    assert client.get("/api/v1/capacity", params={"brand": "nope"}).status_code == 422


def test_the_funnel_and_capacity_can_be_reported_by_brand(client: TestClient) -> None:
    two_brands(client)
    a = enquire(client, 1, "main")
    enquire(client, 2, "second")
    enquire(client, 3, "second")
    for eid in (a["engagement_id"],):
        client.put(f"/api/v1/engagements/{eid}/owner", json={"owner": "Ana"})

    main = client.get("/api/v1/funnel", params={"brand": "main"}).json()
    second = client.get("/api/v1/funnel", params={"brand": "second"}).json()
    everyone = client.get("/api/v1/funnel").json()

    assert [s["count"] for s in main["steps"]][:1] == [1] and [s["count"] for s in second["steps"]][:1] == [2]
    assert [s["count"] for s in everyone["steps"]][:1] == [3] and main["brand"] == "main"
    cap = client.get("/api/v1/capacity", params={"brand": "second"}).json()
    assert sum(a["active"] for a in cap["advisers"]) == 2 and cap["brand"] == "second"
    assert sum(a["active"] for a in client.get("/api/v1/capacity").json()["advisers"]) == 3


def test_a_brand_can_be_renamed_and_switched_off_and_a_switched_off_brand_takes_no_new_enquiries(client: TestClient) -> None:
    two_brands(client)

    edited = client.put("/api/v1/agency/brands/second", json={"name": "Second Brand Pty", "members": ["Cy", "Di"], "active": False})

    assert edited.status_code == 200 and edited.json()["members"] == ["Cy", "Di"] and edited.json()["active"] is False
    result = enquire(client, 1, "second")
    assert client.get(f"/api/v1/engagements/{result['engagement_id']}").json()["brand"] is None and "not recognised" in result["reason"].lower()
    assert client.put("/api/v1/engagements/" + new_opportunity(client) + "/brand", json={"brand": "second"}).status_code == 422


def test_brands_survive_a_restart_and_each_agency_has_its_own(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    two_brands(client)
    enquire(client, 1, "main")

    restarted = app_client()
    elsewhere = app_client(another_agency)

    assert [b["key"] for b in brands(restarted)] == ["main", "second"]
    assert brands(elsewhere) == []
    assert add(elsewhere, "main", "Their own main").status_code == 201
    assert board_ids(elsewhere, brand="main") == set()
    assert len(board_ids(restarted, brand="main")) == 1
