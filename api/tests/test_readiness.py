"""Slice I (#97): engagement readiness checklist.

A per-agency template of what should be in place (signed appointment, scope, fees, authority to bid, third-party
benefits disclosed, ID-check status). It is a coordination record: it never says an agency is compliant and
the ID-check deadline reuses slice A. Sensitive ID-check notes stay out of ordinary views. Observed through
the HTTP API; synthetic material.
"""
import json
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity

DEFAULTS = ["appointment_signed", "scope_agreed", "fees_agreed", "authority_to_bid", "benefits_disclosed", "id_check"]


def readiness(client: TestClient, engagement_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/engagements/{engagement_id}/readiness")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def mark(client: TestClient, engagement_id: str, key: str, status: str = "done", **extra: Any) -> Any:
    return client.put(f"/api/v1/engagements/{engagement_id}/readiness/{key}", json={"status": status, **extra})


def template(client: TestClient) -> list[dict[str, Any]]:
    body: list[dict[str, Any]] = client.get("/api/v1/agency/readiness-template").json()
    return body


def move(client: TestClient, engagement_id: str, stage: str) -> None:
    assert client.post(f"/api/v1/engagements/{engagement_id}/stage", json={"stage": stage}).status_code == 200


def test_a_new_engagement_lists_the_template_items_as_not_done(client: TestClient) -> None:
    body = readiness(client, new_opportunity(client))

    assert [i["key"] for i in body["items"]] == DEFAULTS
    assert {i["status"] for i in body["items"]} == {"not_done"}
    assert body["ready"] is False and body["not_ready_flag"] is None
    assert "coordination record" in body["note"].lower() and "not advice" in body["note"].lower()


def test_marking_an_item_done_records_who_when_and_an_evidence_reference(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    done = mark(client, engagement_id, "appointment_signed", evidence_ref="Signed PDF in the client folder")

    assert done.status_code == 200
    item = next(i for i in readiness(client, engagement_id)["items"] if i["key"] == "appointment_signed")
    assert item["status"] == "done" and item["evidence_ref"] == "Signed PDF in the client folder"
    assert item["updated_by"] == "Local agent" and item["updated_at"]


def test_a_search_under_way_without_the_signed_appointment_or_authority_shows_a_not_ready_flag_naming_them(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    move(client, engagement_id, "searching")

    flag = readiness(client, engagement_id)["not_ready_flag"]

    assert "not ready" in flag.lower() and "Written appointment signed" in flag and "Authority to negotiate or bid" in flag
    for key in DEFAULTS:
        mark(client, engagement_id, key, "not_applicable" if key == "benefits_disclosed" else "done")
    body = readiness(client, engagement_id)
    assert body["not_ready_flag"] is None and body["ready"] is True


def test_a_shortlisted_property_counts_as_a_search_under_way(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    property_id = client.post("/api/v1/properties", json={"address_line": "1 Test St"}).json()["id"]
    client.post(f"/api/v1/engagements/{engagement_id}/properties", json={"property_id": property_id, "status": "shortlisted"})

    assert readiness(client, engagement_id)["not_ready_flag"] is not None


def test_the_template_is_per_agency_and_switching_an_item_off_removes_it_from_the_count(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    items = [{"key": i["key"], "label": i["label"], "enabled": i["enabled"]} for i in template(client)]
    items[0]["label"] = "Signed agency agreement"
    items[3]["enabled"] = False
    items.append({"key": "custom:referral_check", "label": "Referral source confirmed", "enabled": True})

    saved = client.put("/api/v1/agency/readiness-template", json={"items": items})

    assert saved.status_code == 200
    engagement_id = new_opportunity(client)
    keys = [i["key"] for i in readiness(client, engagement_id)["items"]]
    assert "authority_to_bid" not in keys and "custom:referral_check" in keys
    assert readiness(client, engagement_id)["items"][0]["label"] == "Signed agency agreement"
    elsewhere = app_client(another_agency)
    other_id = new_opportunity(elsewhere)
    assert [i["key"] for i in readiness(elsewhere, other_id)["items"]] == DEFAULTS
    assert readiness(elsewhere, other_id)["items"][0]["label"] != "Signed agency agreement"


def test_an_invalid_template_is_refused_and_changes_nothing(client: TestClient) -> None:
    good = [{"key": i["key"], "label": i["label"], "enabled": True} for i in template(client)]

    cases = {
        "missing default": client.put("/api/v1/agency/readiness-template", json={"items": good[1:]}),
        "duplicate": client.put("/api/v1/agency/readiness-template", json={"items": good + [good[0]]}),
        "blank label": client.put("/api/v1/agency/readiness-template", json={"items": [{**good[0], "label": " "}, *good[1:]]}),
        "bad custom key": client.put("/api/v1/agency/readiness-template", json={"items": good + [{"key": "oops", "label": "Bad", "enabled": True}]}),
    }

    for name, response in cases.items():
        assert response.status_code == 422, name
    assert [i["key"] for i in template(client)] == DEFAULTS


def test_an_unknown_item_or_status_is_refused(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    assert mark(client, engagement_id, "telepathy").status_code == 404
    assert mark(client, engagement_id, "scope_agreed", "maybe").status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/v1/engagements/{missing}/readiness").status_code == 404


def test_id_check_status_records_reviewer_and_outstanding_and_reuses_the_computed_deadline_without_claiming_compliance(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    client.put(f"/api/v1/engagements/{engagement_id}/milestones/exchange", json={"occurred_on": "2026-12-01"})
    client.put(f"/api/v1/engagements/{engagement_id}/milestones/settlement", json={"occurred_on": "2026-12-20"})

    mark(client, engagement_id, "id_check", "not_done", reviewer="Compliance officer", note="Passport sighted; PEP check pending")

    body = readiness(client, engagement_id)
    item = next(i for i in body["items"] if i["key"] == "id_check")
    assert item["reviewer"] == "Compliance officer" and item["note"] == "Passport sighted; PEP check pending" and item["sensitive"] is True
    assert body["id_check_deadline"]["date"] == "2026-12-17" and body["id_check_deadline"]["computed"] is True
    assert "compliant" not in json.dumps(body).lower().replace("not compliant", "")


def test_a_sensitive_id_check_note_never_appears_in_the_delivery_view(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    mark(client, engagement_id, "id_check", "not_done", note="Passport sighted; PEP check pending")

    assert "PEP check pending" not in json.dumps(client.get(f"/api/v1/engagements/{engagement_id}/delivery").json())
    assert "PEP check pending" not in json.dumps(client.get(f"/api/v1/engagements/{engagement_id}").json())


def test_a_third_party_benefit_records_provider_benefit_disclosure_and_whether_the_client_chose_freely(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    added = client.post(f"/api/v1/engagements/{engagement_id}/benefits", json={"provider": "Acme Conveyancing", "benefit": "$300 referral fee", "disclosed": True, "acknowledged": False, "client_chose_freely": True})
    blank = client.post(f"/api/v1/engagements/{engagement_id}/benefits", json={"provider": " ", "benefit": "x", "disclosed": True, "acknowledged": True, "client_chose_freely": True})

    assert added.status_code == 201 and blank.status_code == 422
    body = readiness(client, engagement_id)
    assert [(b["provider"], b["benefit"], b["disclosed"], b["acknowledged"], b["client_chose_freely"]) for b in body["benefits"]] == [("Acme Conveyancing", "$300 referral fee", True, False, True)]
    assert body["benefits_needing_attention"] == 1
    client.post(f"/api/v1/engagements/{engagement_id}/benefits", json={"provider": "Beta Inspections", "benefit": "none", "disclosed": True, "acknowledged": True, "client_chose_freely": True})
    assert readiness(client, engagement_id)["benefits_needing_attention"] == 1


def test_readiness_survives_a_restart_and_belongs_to_its_agency(app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    first = app_client()
    engagement_id = new_opportunity(first)
    mark(first, engagement_id, "scope_agreed", evidence_ref="Section 2 of the agreement")

    restarted = app_client()
    elsewhere = app_client(another_agency)

    assert next(i for i in readiness(restarted, engagement_id)["items"] if i["key"] == "scope_agreed")["status"] == "done"
    assert elsewhere.get(f"/api/v1/engagements/{engagement_id}/readiness").status_code == 404
    assert mark(elsewhere, engagement_id, "scope_agreed").status_code == 404
