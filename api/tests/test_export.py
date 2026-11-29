"""Phase P2: an agency can take its own data out and put it back.

The export is the agency's records as one JSON document (what it holds, not what it did over the wire). A restore
puts an export back into an empty workspace, all or nothing, and refuses to pile onto existing data. Observed
through the HTTP API and the restore tool, against real PostgreSQL; synthetic material only.
"""
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from buyers_desk.backup import RestoreRefused, restore_document
from buyers_desk.seed import seed
from buyers_desk.settings import Settings
from tests.conftest import ClientFactory
from tests.helpers import new_opportunity


def take(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/v1/export")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def normalised(document: dict[str, Any]) -> dict[str, list[str]]:
    return {name: sorted(json.dumps(row, sort_keys=True) for row in rows) for name, rows in document["tables"].items()}


def wipe(settings: Settings) -> None:
    engine = create_engine(settings.owner_url)
    with engine.begin() as conn:
        tables = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename NOT IN ('agencies', 'alembic_version')")
        ).scalars().all()
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    engine.dispose()


def count(settings: Settings, table: str) -> int:
    engine = create_engine(settings.owner_url)
    with engine.connect() as conn:
        n = conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()  # noqa: S608
    engine.dispose()
    return int(n)


def test_the_export_is_a_json_download_that_says_what_it_is_and_what_it_holds(client: TestClient) -> None:
    seed(client)

    response = client.get("/api/v1/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"] and "buyers-desk-export" in response.headers["content-disposition"]
    document = response.json()
    assert document["format"] == "buyers-desk-export" and document["version"] == 1 and document["exported_at"]
    assert document["agency"]["name"] and document["agency"]["id"]
    assert {"persons", "engagements", "change_log", "appointments", "credit_entries", "enquiries"} <= set(document["tables"])
    assert document["counts"] == {name: len(rows) for name, rows in document["tables"].items()}
    assert document["counts"]["persons"] >= 9 and document["counts"]["engagements"] >= 8
    assert "synthetic" in document["note"].lower() or "real client data" in document["note"].lower()


def test_the_export_leaves_out_delivery_plumbing_and_other_agencies(client: TestClient, app_client: ClientFactory, another_agency) -> None:  # type: ignore[no-untyped-def]
    new_opportunity(client)
    elsewhere = app_client(another_agency)
    elsewhere.post("/api/v1/engagements", json={"household_name": "Other agency household", "client": {"name": "Zed Elsewhere", "mobile": "0400 123 456"}})

    document = take(client)

    assert "idempotency_keys" not in document["tables"]
    assert "Zed Elsewhere" not in json.dumps(document) and "Other agency household" not in json.dumps(document)
    assert "Zed Elsewhere" in json.dumps(take(elsewhere))


def test_exporting_changes_nothing(client: TestClient) -> None:
    seed(client)
    first = take(client)

    second = take(client)

    assert normalised(first) == normalised(second)


def test_an_export_restores_into_an_empty_workspace_exactly(client: TestClient, settings: Settings) -> None:
    seed(client)
    original = take(client)
    wipe(settings)
    assert take(client)["counts"]["persons"] == 0

    restore_document(create_engine(settings.owner_url), original)

    assert normalised(take(client)) == normalised(original)
    people = client.get("/api/v1/people", params={"limit": 200}).json()
    assert len(people) == original["counts"]["persons"]
    first_engagement = client.get("/api/v1/engagements").json()[0]["id"]
    assert client.get(f"/api/v1/engagements/{first_engagement}/milestones").status_code == 200


def test_a_restore_refuses_to_pile_onto_existing_data(client: TestClient, settings: Settings) -> None:
    new_opportunity(client)
    document = take(client)

    with pytest.raises(RestoreRefused, match="not empty"):
        restore_document(create_engine(settings.owner_url), document)

    assert len(client.get("/api/v1/engagements").json()) == 1


def test_a_document_that_is_not_an_export_or_is_from_a_newer_version_is_refused(client: TestClient, settings: Settings) -> None:
    engine = create_engine(settings.owner_url)

    with pytest.raises(RestoreRefused, match="not a Buyers desk export"):
        restore_document(engine, {"format": "something else"})
    with pytest.raises(RestoreRefused, match="newer"):
        restore_document(engine, {"format": "buyers-desk-export", "version": 99})
    with pytest.raises(RestoreRefused, match="unknown table"):
        restore_document(engine, {"format": "buyers-desk-export", "version": 1, "agency": {"id": "00000000-0000-4000-8000-000000000001", "name": "x"}, "tables": {"no_such_table": [{"a": 1}]}})


def test_a_restore_that_fails_part_way_changes_nothing(client: TestClient, settings: Settings) -> None:
    seed(client)
    document = take(client)
    wipe(settings)
    broken = json.loads(json.dumps(document))
    broken["tables"]["engagements"][0]["household_id"] = "11111111-1111-4111-8111-111111111111"

    with pytest.raises(Exception):  # noqa: B017, PT011 - a foreign-key failure, whatever the driver calls it
        restore_document(create_engine(settings.owner_url), broken)

    assert count(settings, "persons") == 0 and count(settings, "engagements") == 0 and count(settings, "change_log") == 0


def test_the_restored_workspace_keeps_working(client: TestClient, settings: Settings) -> None:
    seed(client)
    original = take(client)
    wipe(settings)
    restore_document(create_engine(settings.owner_url), original)

    created = client.post("/api/v1/engagements", json={"household_name": "After restore", "client": {"name": "New Client", "mobile": "0400 000 999"}})

    assert created.status_code == 201
    changes = client.get(f"/api/v1/engagements/{created.json()['id']}/changes").json()
    assert changes and changes[0]["changed_by"] == "Local agent"
    assert take(client)["counts"]["change_log"] > original["counts"]["change_log"]
