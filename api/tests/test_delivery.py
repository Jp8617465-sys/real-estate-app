"""Slice G (#93): delivery clarity. One page answers: what did we agree to find, what work has been done,
what is blocking progress, and who must act next. Uses the brief, shortlist, milestones and owner.
Specialist checks are tracked as items, never as advice. Observed through the HTTP API; synthetic material.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def delivery(client: TestClient, engagement_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/engagements/{engagement_id}/delivery")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def set_brief(client: TestClient, engagement_id: str, field: str, value: str) -> None:
    assert client.put(f"/api/v1/engagements/{engagement_id}/brief/{field}", json={"value": value}).status_code == 200


def prop(client: TestClient, address: str) -> str:
    return str(client.post("/api/v1/properties", json={"address_line": address}).json()["id"])


def attach(client: TestClient, engagement_id: str, address: str, status: str, reasons: str | None = None) -> str:
    property_id = prop(client, address)
    response = client.post(f"/api/v1/engagements/{engagement_id}/properties", json={"property_id": property_id, "status": status})
    assert response.status_code == 201, response.text
    link_id = str(response.json()["id"])
    if reasons is not None:
        patched = client.patch(f"/api/v1/engagements/{engagement_id}/properties/{link_id}", json={"reasons": reasons})
        assert patched.status_code == 200, patched.text
    return link_id


def test_an_engagement_with_no_delivery_owner_is_flagged_and_changing_the_owner_is_logged(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    assert "No delivery owner" in delivery(client, engagement_id)["owner_flag"]

    changed = client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "Cleo Closer"})
    again = client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "Dana Closer"})

    assert changed.status_code == 200 and changed.json()["owner"] == "Cleo Closer" and again.status_code == 200
    body = delivery(client, engagement_id)
    assert body["owner"] == "Dana Closer" and body["owner_flag"] is None
    log = [c for c in client.get(f"/api/v1/engagements/{engagement_id}/appointments/changes").json() if c["field"] == "owner"]
    assert [(c["earlier_value"], c["new_value"], c["changed_by"]) for c in log] == [(None, "Cleo Closer", "Local agent"), ("Cleo Closer", "Dana Closer", "Local agent")]
    assert client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "  "}).status_code == 422
    assert client.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "Dana Closer"}).json()["owner"] == "Dana Closer"
    assert len([c for c in client.get(f"/api/v1/engagements/{engagement_id}/appointments/changes").json() if c["field"] == "owner"]) == 2


def test_the_next_purchase_milestone_is_the_first_one_not_yet_recorded(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    assert delivery(client, engagement_id)["next_milestone"]["key"] == "agreement_signed"

    client.put(f"/api/v1/engagements/{engagement_id}/milestones/agreement_signed", json={"occurred_on": "2026-11-20"})
    client.put(f"/api/v1/engagements/{engagement_id}/milestones/retainer_received", json={"occurred_on": "2026-11-21"})
    assert delivery(client, engagement_id)["next_milestone"]["key"] == "exchange"

    client.put(f"/api/v1/engagements/{engagement_id}/milestones/exchange", json={"occurred_on": "2026-12-01"})
    client.put(f"/api/v1/engagements/{engagement_id}/milestones/settlement", json={"occurred_on": "2026-12-20"})
    assert delivery(client, engagement_id)["next_milestone"] is None


def test_specialist_checks_are_four_named_items_that_start_outstanding_and_are_not_advice(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    body = delivery(client, engagement_id)
    assert [(c["kind"], c["status"]) for c in body["specialist_checks"]] == [("building", "outstanding"), ("pest", "outstanding"), ("finance", "outstanding"), ("legal", "outstanding")]
    assert body["outstanding_checks"] == 4 and "not advice" in body["specialist_note"].lower()

    done = client.put(f"/api/v1/engagements/{engagement_id}/specialist-checks/building", json={"status": "done", "note": "Report received"})

    assert done.status_code == 200
    body = delivery(client, engagement_id)
    assert body["outstanding_checks"] == 3
    assert next(c for c in body["specialist_checks"] if c["kind"] == "building")["note"] == "Report received"
    assert client.put(f"/api/v1/engagements/{engagement_id}/specialist-checks/astrology", json={"status": "done"}).status_code == 404
    assert client.put(f"/api/v1/engagements/{engagement_id}/specialist-checks/pest", json={"status": "later"}).status_code == 422


def test_brief_changes_are_flagged_until_someone_named_approves_them(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    assert delivery(client, engagement_id)["brief"]["flag"] is None
    set_brief(client, engagement_id, "bedrooms", "3")
    set_brief(client, engagement_id, "bedrooms", "3 or 4")

    body = delivery(client, engagement_id)["brief"]

    assert body["last_approval"] is None and "not been approved" in body["flag"]
    assert [v["field"] for v in body["unapproved_changes"]] == ["bedrooms", "bedrooms"]
    assert [v["value"] for v in body["current_values"]] == ["3 or 4"]

    approved = client.post(f"/api/v1/engagements/{engagement_id}/brief/approvals", json={"approved_by": "Tash Kumar", "via": "client", "note": "Agreed on the phone"})
    assert approved.status_code == 201
    after = delivery(client, engagement_id)["brief"]
    assert after["flag"] is None and after["unapproved_changes"] == []
    assert (after["last_approval"]["approved_by"], after["last_approval"]["via"]) == ("Tash Kumar", "client")

    set_brief(client, engagement_id, "bedrooms", "4")
    assert [v["value"] for v in delivery(client, engagement_id)["brief"]["unapproved_changes"]] == ["4"]


def test_an_approval_needs_a_name_and_a_known_way(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    assert client.post(f"/api/v1/engagements/{engagement_id}/brief/approvals", json={"approved_by": " ", "via": "client"}).status_code == 422
    assert client.post(f"/api/v1/engagements/{engagement_id}/brief/approvals", json={"approved_by": "Tash", "via": "telepathy"}).status_code == 422
    ok = client.post(f"/api/v1/engagements/{engagement_id}/brief/approvals", json={"approved_by": "Cleo Closer", "via": "agent_on_instruction"})
    assert ok.status_code == 201


def test_each_shortlisted_or_excluded_property_shows_its_reason_and_a_missing_one_is_flagged(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    attach(client, engagement_id, "1 Good St", "shortlisted", "Meets the must-haves")
    attach(client, engagement_id, "2 Busy Rd", "passed", "Main road noise")
    attach(client, engagement_id, "3 Silent Ave", "passed")
    attach(client, engagement_id, "4 Early Pl", "considering")

    body = delivery(client, engagement_id)["properties"]

    assert [(p["address"], p["reason"]) for p in body["shortlisted"]] == [("1 Good St", "Meets the must-haves")]
    assert [(p["address"], p["reason"], p["needs_reason"]) for p in body["excluded"]] == [("2 Busy Rd", "Main road noise", False), ("3 Silent Ave", None, True)]
    assert [p["address"] for p in body["considering"]] == ["4 Early Pl"] and body["reviewed_count"] == 4


def test_a_client_ready_summary_covers_what_was_reviewed_and_why_others_were_excluded_with_no_purchase(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    attach(client, engagement_id, "1 Good St", "shortlisted", "Meets the must-haves")
    attach(client, engagement_id, "2 Busy Rd", "passed", "Main road noise")

    summary = delivery(client, engagement_id)["client_summary"]

    text = " ".join(summary)
    assert "2 properties" in text and "1 Good St" in text and "2 Busy Rd" in text and "Main road noise" in text
    assert "No purchase has been made yet." in text


def test_written_instructions_are_recorded_with_who_gave_them_and_when_and_never_edited(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    property_id = prop(client, "9 Bid St")

    given = client.post(f"/api/v1/engagements/{engagement_id}/instructions", json={"instruction": "Bid up to $1.05m at auction", "given_by": "Tash Kumar", "via": "client", "property_id": property_id})
    bad = client.post(f"/api/v1/engagements/{engagement_id}/instructions", json={"instruction": "  ", "given_by": "Tash", "via": "client"})
    nobody = client.post(f"/api/v1/engagements/{engagement_id}/instructions", json={"instruction": "Bid", "given_by": "", "via": "client"})

    assert given.status_code == 201 and bad.status_code == 422 and nobody.status_code == 422
    body = given.json()
    assert (body["given_by"], body["via"], body["property_id"]) == ("Tash Kumar", "client", property_id) and body["given_at"]
    listed = client.get(f"/api/v1/engagements/{engagement_id}/instructions").json()
    assert [i["instruction"] for i in listed] == ["Bid up to $1.05m at auction"]
    assert [i["instruction"] for i in delivery(client, engagement_id)["instructions"]] == ["Bid up to $1.05m at auction"]
    assert client.put(f"/api/v1/instructions/{body['id']}", json={"instruction": "x"}).status_code in (404, 405)


def test_who_acts_next_lists_the_open_tasks_with_their_owner_and_due_date(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    client.post("/api/v1/tasks", json={"title": "Book the building inspection", "engagement_id": engagement_id, "owner": "Cleo Closer", "due_on": "2026-12-05"})
    done = client.post("/api/v1/tasks", json={"title": "Old job", "engagement_id": engagement_id, "owner": "Cleo Closer"}).json()
    client.post(f"/api/v1/tasks/{done['id']}/done")

    acts = delivery(client, engagement_id)["who_acts_next"]

    assert [(a["title"], a["owner"], a["due_on"]) for a in acts] == [("Book the building inspection", "Cleo Closer", "2026-12-05")]


def test_delivery_belongs_to_its_agency_and_survives_a_restart(app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    first = app_client()
    engagement_id = new_opportunity(first)
    first.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "Cleo Closer"})
    first.put(f"/api/v1/engagements/{engagement_id}/specialist-checks/pest", json={"status": "done"})
    first.post(f"/api/v1/engagements/{engagement_id}/instructions", json={"instruction": "Hold", "given_by": "Tash", "via": "client"})

    restarted = app_client()
    elsewhere = app_client(another_agency)

    body = delivery(restarted, engagement_id)
    assert body["owner"] == "Cleo Closer" and body["outstanding_checks"] == 3 and len(body["instructions"]) == 1
    assert elsewhere.get(f"/api/v1/engagements/{engagement_id}/delivery").status_code == 404
    assert elsewhere.put(f"/api/v1/engagements/{engagement_id}/owner", json={"owner": "X"}).status_code == 404
    assert elsewhere.post(f"/api/v1/engagements/{engagement_id}/instructions", json={"instruction": "x", "given_by": "y", "via": "client"}).status_code == 404
