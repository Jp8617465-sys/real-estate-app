"""Export and restore an agency's records (P2).

The export is one JSON document holding every agency-owned table (delivery plumbing such as idempotency keys is
left out). A restore puts an export back into an empty workspace, all or nothing. Tables are discovered from the
database, so a new agency-owned table is exported without changing this file.

Run as `python -m buyers_desk.backup export FILE` or `python -m buyers_desk.backup restore FILE`.
"""
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from buyers_desk.settings import Settings

FORMAT = "buyers-desk-export"
VERSION = 1
EXCLUDED = {"idempotency_keys"}
NOTE = (
    "Everything here is this agency's own records. While the product is a prototype it holds synthetic material "
    "only: real client data may be added only once James has decided, and only stored in Australia (ADR 0004)."
)


class RestoreRefused(Exception):
    """The document cannot be restored here, and nothing was changed."""


def agency_tables(conn: Connection) -> list[str]:
    names = conn.execute(
        text("SELECT DISTINCT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name = 'agency_id' ORDER BY table_name")
    ).scalars().all()
    return [n for n in names if n not in EXCLUDED]


def export_document(conn: Connection, agency_id: UUID) -> dict[str, Any]:
    """The agency's records. `conn` must already be confined to the agency (row-level security)."""
    agency = conn.execute(text("SELECT id, name FROM agencies WHERE id = :a"), {"a": agency_id}).mappings().one()
    tables: dict[str, list[Any]] = {}
    for name in agency_tables(conn):
        tables[name] = conn.execute(
            text(f'SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text), \'[]\'::jsonb) FROM "{name}" t')  # noqa: S608
        ).scalar_one()
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "note": NOTE,
        "agency": {"id": str(agency["id"]), "name": agency["name"]},
        "counts": {name: len(rows) for name, rows in tables.items()},
        "tables": tables,
    }


def _dependency_order(conn: Connection, names: list[str]) -> list[str]:
    wanted = set(names)
    parents: dict[str, set[str]] = defaultdict(set)
    for child, parent in conn.execute(
        text(
            "SELECT c.conrelid::regclass::text, c.confrelid::regclass::text FROM pg_constraint c "
            "WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace"
        )
    ):
        child, parent = child.strip('"'), parent.strip('"')
        if child in wanted and parent in wanted and child != parent:
            parents[child].add(parent)
    ordered: list[str] = []
    remaining = list(names)
    while remaining:
        ready = [n for n in remaining if parents[n] <= set(ordered)]
        if not ready:  # a cycle: keep going in name order rather than loop forever
            ready = [remaining[0]]
        ordered.extend(ready)
        remaining = [n for n in remaining if n not in ready]
    return ordered


def restore_document(engine: Engine, document: dict[str, Any]) -> dict[str, int]:
    """Put an export into an empty workspace. Runs as the database owner, in one transaction."""
    if document.get("format") != FORMAT:
        raise RestoreRefused("That file is not a Buyers desk export.")
    if int(document.get("version", 0)) > VERSION:
        raise RestoreRefused(f"That export is from a newer version ({document.get('version')}); this one reads up to {VERSION}.")
    agency = document.get("agency") or {}
    try:
        agency_id = UUID(str(agency["id"]))
    except (KeyError, ValueError) as error:
        raise RestoreRefused("The export does not say which agency it belongs to.") from error
    tables: dict[str, list[dict[str, Any]]] = document.get("tables") or {}

    with engine.begin() as conn:
        known = agency_tables(conn)
        for name in tables:
            if name not in known:
                raise RestoreRefused(f"The export has an unknown table {name!r}.")
        for name, rows in tables.items():
            for row in rows:
                if str(row.get("agency_id")) != str(agency_id):
                    raise RestoreRefused(f"A row in {name!r} belongs to a different agency; nothing was restored.")
        conn.execute(
            text("INSERT INTO agencies (id, name) VALUES (:id, :name) ON CONFLICT (id) DO NOTHING"),
            {"id": agency_id, "name": agency.get("name") or "Restored agency"},
        )
        for name in known:
            held = conn.execute(text(f'SELECT count(*) FROM "{name}" WHERE agency_id = :a'), {"a": agency_id}).scalar_one()  # noqa: S608
            if held:
                raise RestoreRefused(f"The workspace is not empty ({name!r} already has rows). Restore into a fresh database.")
        identity = set(
            conn.execute(text("SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND is_identity = 'YES'")).scalars().all()
        )
        restored: dict[str, int] = {}
        for name in _dependency_order(conn, [n for n in known if tables.get(n)]):
            rows = tables[name]
            override = "OVERRIDING SYSTEM VALUE " if name in identity else ""
            conn.execute(
                text(f'INSERT INTO "{name}" {override}SELECT * FROM jsonb_populate_recordset(NULL::"{name}", CAST(:rows AS jsonb))'),  # noqa: S608
                {"rows": json.dumps(rows)},
            )
            if name in identity:
                conn.execute(text(f"SELECT setval(pg_get_serial_sequence('\"{name}\"', 'id'), (SELECT max(id) FROM \"{name}\"))"))  # noqa: S608
            restored[name] = len(rows)
    return restored


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in {"export", "restore"}:
        print(__doc__)
        return 2
    action, path = argv
    settings = Settings()
    if action == "export":
        engine = create_engine(settings.app_url)
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": str(settings.agency_id)})
            assert settings.agency_id is not None
            document = export_document(conn, settings.agency_id)
        Path(path).write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
        print(f"Exported {sum(document['counts'].values())} rows in {len(document['counts'])} tables to {path}")
        return 0
    try:
        restored = restore_document(create_engine(settings.owner_url), json.loads(Path(path).read_text(encoding="utf-8")))
    except RestoreRefused as refusal:
        print(f"Not restored: {refusal}")
        return 1
    print(f"Restored {sum(restored.values())} rows in {len(restored)} tables from {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
