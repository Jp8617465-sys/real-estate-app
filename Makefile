.PHONY: setup run check check-factory generate-client prototype score-keys reset seed demo backup restore

PG_BIN := $(shell brew --prefix postgresql@17 2>/dev/null)/bin
export PATH := $(PG_BIN):$(PATH)

# One-off, repeatable: pinned dependencies, local PostgreSQL 17, database, migrations, built front end.
setup:
	@pg_isready -q || brew services start postgresql@17
	@for i in 1 2 3 4 5 6 7 8 9 10; do pg_isready -q && break; sleep 1; done; pg_isready -q
	cd api && uv sync --frozen
	cd api && uv run python -m buyers_desk.provision
	cd web && npm ci
	cd web && npm run build

# The whole app on http://127.0.0.1:8000 (API and built front end). Run `make setup` first.
run:
	cd web && npm run build
	cd api && uv run python -m buyers_desk.provision
	cd api && uv run uvicorn buyers_desk.app:create_app --factory --host 127.0.0.1 --port 8000

check: check-factory
	cd api && uv run mypy
	cd api && uv run pytest -q
	python3 scripts/check_api_client.py
	cd web && npm run build

check-factory:
	python3 scripts/upstream_skills.py verify
	python3 scripts/check_factory.py

# After changing the API: refresh the OpenAPI document and the typed client generated from it.
generate-client:
	cd api && uv run python -m buyers_desk.openapi > ../web/openapi.json
	cd web && npm run generate

# Working hybrid. Open http://127.0.0.1:8765/buyers-desk-hybrid.html
prototype:
	python3 -m http.server 8765 --bind 127.0.0.1 --directory prototypes

# No cost: replay James's approved answer keys through the scorer. It must pass the bar.
# A paid run for one model: cd api && uv run python -m buyers_desk.scored_run --model claude-sonnet-5-5
score-keys:
	cd api && uv run python -m buyers_desk.scored_run --replay-keys

# THE TRIAL. Erases the local buyers_desk database, rebuilds it with synthetic Buy Well-style data
# through the real API, and runs the app on http://127.0.0.1:8000. See docs/trial/buy-well-walkthrough.md.
demo:
	@echo "make demo erases the LOCAL buyers_desk database and loads synthetic data."
	cd api && uv run python -m buyers_desk.provision --recreate
	cd web && npm run build
	cd api && uv run python -m buyers_desk.demo

# Start again from an empty database (erases local data).
reset:
	cd api && uv run python -m buyers_desk.provision --recreate

# Load synthetic data into a running, empty app (refuses if it already has people).
seed:
	cd api && uv run python -m buyers_desk.seed

# Write this agency's records to a JSON file (default buyers-desk-export.json). Keep it where you keep backups.
backup:
	cd api && uv run python -m buyers_desk.backup export ../$(or $(FILE),buyers-desk-export.json)

# Put an export back into an EMPTY workspace: `make reset` first, then `make restore FILE=...`.
restore:
	cd api && uv run python -m buyers_desk.backup restore ../$(or $(FILE),buyers-desk-export.json)
