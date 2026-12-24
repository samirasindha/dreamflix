#!/usr/bin/env bash
# Builds the site, starts a separate copy of the app on ports 8100/3100
# (so it doesn't clash with ./scripts/dev.sh), runs the browser tests,
# and stops everything. Extra arguments go to pytest, e.g. --headed.
set -euo pipefail
cd "$(dirname "$0")/.."

API_PORT=8100
WEB_PORT=3100
docker start dreamflix-db >/dev/null 2>&1 || true

echo "Building the site..."
(cd frontend && API_ORIGIN="http://localhost:$API_PORT" NEXT_TELEMETRY_DISABLED=1 NEXT_DIST_DIR=.next-e2e npx next build > /tmp/dreamflix-e2e-build.log 2>&1) \
  || { echo "Build failed, see /tmp/dreamflix-e2e-build.log"; exit 1; }

(cd backend && ../.venv/bin/python -m uvicorn app.main:app --port $API_PORT --log-level warning) &
API=$!
(cd frontend && NEXT_TELEMETRY_DISABLED=1 NEXT_DIST_DIR=.next-e2e npx next start -p $WEB_PORT > /dev/null 2>&1) &
WEB=$!
trap 'kill $API $WEB 2>/dev/null; pkill -f "next start -p $WEB_PORT" 2>/dev/null || true' EXIT

for _ in $(seq 1 60); do
  curl -sf "http://localhost:$WEB_PORT/api/health" >/dev/null && break
  sleep 0.5
done

E2E_SITE_URL="http://localhost:$WEB_PORT" E2E_API_URL="http://localhost:$API_PORT" \
  .venv/bin/python -m pytest e2e -c e2e/pytest.ini "$@"
