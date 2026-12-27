#!/usr/bin/env bash
# Runs the built app for the browser tests: a fresh database, the API and the worker.
set -euo pipefail
cd "$(dirname "$0")/../../backend"
export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+psycopg://kshetra:kshetra@localhost:5432/kshetra_test}"
export WEATHER_ENABLED=false SATELLITE_ENABLED=false GEMINI_ENABLED=false STORAGE=local MODEL_DIR=
MEDIA_DIR="$(mktemp -d)"; export MEDIA_DIR
export FRONTEND_DIST="$PWD/../frontend/dist"
python - <<'PY'
from sqlalchemy import text
from app.db import engine
assert "test" in engine.url.database, "the browser tests empty the database, so its name must contain 'test'"
with engine.begin() as c:
    c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
PY
alembic upgrade head
STAFF_PASSWORD=browser-tests python -m app.manage add-staff --role reviewer --login reviewer --speciality entomology
STAFF_PASSWORD=browser-tests python -m app.manage add-staff --role reviewer --login practice --speciality practice --practice
STAFF_PASSWORD=browser-tests python -m app.manage add-staff --role curator --login curator
python -m app.manage load-sources
python -m app.worker &
trap 'kill $!' EXIT
uvicorn app.main:app --port 8077 --log-level warning
