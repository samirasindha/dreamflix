#!/usr/bin/env bash
# Runs the API (port 8000) and the website (port 3000) together.
# Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."

docker start dreamflix-db >/dev/null

(cd backend && ../.venv/bin/python -m uvicorn app.main:app --reload --port 8000) &
API=$!
(cd frontend && NEXT_TELEMETRY_DISABLED=1 npm run dev -- --port 3000) &
WEB=$!
trap 'kill $API $WEB 2>/dev/null' INT TERM EXIT
echo "API on http://localhost:8000  |  site on http://localhost:3000"
wait
