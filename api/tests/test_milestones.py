"""Slice A (#87): milestone dates and values on an engagement, and the computed delayed ID-check deadline.

Observed through the HTTP API with synthetic material. The deadline rule is AML/CTF Rules 2025 s 6-32(4):
the earlier of 28 days after exchange and 3 days before the initially agreed settlement day. Not legal advice.
"""
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def record(client: TestClient, engagement_id: str, kind: str, on: str, **extra: Any) -> Any:
    return client.put(f"/api/v1/engagements/{engagement_id}/milestones/{kind}", json={"occurred_on": on, **extra})


def view(client: TestClient, engagement_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/engagements/{engagement_id}/milestones")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def by_kind(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {m["kind"]: m for m in body["milestones"]}


def test_a_new_engagement_lists_every_milestone_kind_as_not_yet_recorded_in_order(client: TestClient) -> None:
    body = view(client, new_opportunity(client))

    assert [m["kind"] for m in body["milestones"]] == [
        "retainer_received",
        "agreement_signed",
        "exchange",
        "settlement",
        "closure",
    ]
    assert all(m["occurred_on"] is None and m["value_aud"] is None for m in body["milestones"])
    assert body["milestones"][0]["label"] == "Retainer received"


def test_exchange_and_settlement_give_the_earlier_of_exchange_plus_28_and_settlement_minus_3(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "exchange", "2026-12-01")
    record(client, engagement_id, "settlement", "2026-12-20")

    deadline = view(client, engagement_id)["id_check_deadline"]

    assert deadline["date"] == "2026-12-17"
    assert deadline["basis"] == "settlement_minus_3"
    assert deadline["computed"] is True
    assert "6-32(4)" in deadline["rule"]
    assert "not legal advice" in deadline["note"].lower()


def test_when_exchange_is_the_earlier_limit_it_is_the_basis(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "exchange", "2026-12-01")
    record(client, engagement_id, "settlement", "2027-03-01")

    deadline = view(client, engagement_id)["id_check_deadline"]

    assert deadline["date"] == "2026-12-29"
    assert deadline["basis"] == "exchange_plus_28"


def test_with_only_one_date_the_deadline_uses_that_date(client: TestClient) -> None:
    exchange_only = new_opportunity(client)
    record(client, exchange_only, "exchange", "2026-12-01")
    settlement_only = new_opportunity(client)
    record(client, settlement_only, "settlement", "2026-12-20")

    assert view(client, exchange_only)["id_check_deadline"]["date"] == "2026-12-29"
    assert view(client, settlement_only)["id_check_deadline"]["date"] == "2026-12-17"


def test_with_neither_date_no_deadline_is_shown_and_the_reason_is_stated(client: TestClient) -> None:
    deadline = view(client, new_opportunity(client))["id_check_deadline"]

    assert deadline["date"] is None
    assert deadline["basis"] is None
    assert "exchange" in deadline["reason"] and "settlement" in deadline["reason"]


def test_a_retainer_value_stays_on_the_retainer_and_is_never_settlement_or_closure_value(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "retainer_received", "2026-11-30", value_aud=5500, source="bank statement")

    milestones = by_kind(view(client, engagement_id))

    assert milestones["retainer_received"]["value_aud"] == 5500
    assert milestones["retainer_received"]["source"] == "bank statement"
    assert milestones["settlement"]["value_aud"] is None
    assert milestones["closure"]["value_aud"] is None


def test_the_source_defaults_to_entered_by_hand(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "agreement_signed", "2026-11-25")

    assert by_kind(view(client, engagement_id))["agreement_signed"]["source"] == "entered by hand"


def test_changing_a_date_replaces_the_current_one_keeps_the_earlier_and_is_logged(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "exchange", "2026-12-01")

    changed = record(client, engagement_id, "exchange", "2026-12-04")

    assert changed.status_code == 200
    exchange = by_kind(view(client, engagement_id))["exchange"]
    assert exchange["occurred_on"] == "2026-12-04"
    assert [h["occurred_on"] for h in exchange["history"]] == ["2026-12-01"]
    log = client.get(f"/api/v1/engagements/{engagement_id}/milestones/changes").json()
    assert [(e["field"], e["earlier_value"], e["new_value"], e["changed_by"]) for e in log] == [
        ("milestone.exchange", None, "2026-12-01", "Local agent"),
        ("milestone.exchange", "2026-12-01", "2026-12-04", "Local agent"),
    ]


def test_recording_the_same_date_again_changes_nothing_and_logs_nothing(client: TestClient) -> None:
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "exchange", "2026-12-01")

    again = record(client, engagement_id, "exchange", "2026-12-01")

    assert again.status_code == 200
    assert by_kind(view(client, engagement_id))["exchange"]["history"] == []
    assert len(client.get(f"/api/v1/engagements/{engagement_id}/milestones/changes").json()) == 1


def test_bad_input_is_refused_with_a_reason(client: TestClient) -> None:
    engagement_id = new_opportunity(client)

    assert record(client, engagement_id, "bogus", "2026-12-01").status_code == 404
    assert record(client, engagement_id, "exchange", "not-a-date").status_code == 422
    assert record(client, engagement_id, "retainer_received", "2026-12-01", value_aud=-5).status_code == 422
    record(client, engagement_id, "exchange", "2026-12-10")
    early = record(client, engagement_id, "settlement", "2026-12-01")
    assert early.status_code == 422
    assert "after exchange" in early.json()["detail"]


def test_an_unknown_engagement_is_a_404(client: TestClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"

    assert client.get(f"/api/v1/engagements/{missing}/milestones").status_code == 404
    assert record(client, missing, "exchange", "2026-12-01").status_code == 404


def test_milestones_survive_a_restart(app_client: ClientFactory) -> None:
    first = app_client()
    engagement_id = new_opportunity(first)
    record(first, engagement_id, "exchange", "2026-12-01")
    record(first, engagement_id, "settlement", "2026-12-20")

    restarted = app_client()

    body = view(restarted, engagement_id)
    assert by_kind(body)["exchange"]["occurred_on"] == "2026-12-01"
    assert body["id_check_deadline"]["date"] == "2026-12-17"


def test_milestones_belong_to_their_agency(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    engagement_id = new_opportunity(client)
    record(client, engagement_id, "exchange", "2026-12-01")

    elsewhere = app_client(another_agency)

    assert elsewhere.get(f"/api/v1/engagements/{engagement_id}/milestones").status_code == 404
    assert record(elsewhere, engagement_id, "exchange", "2026-12-09").status_code == 404
    assert by_kind(view(client, engagement_id))["exchange"]["occurred_on"] == "2026-12-01"
