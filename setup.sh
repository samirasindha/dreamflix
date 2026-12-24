#!/usr/bin/env bash
# Setup for DreamFlix on a Mac. Safe to run again after each update.
# Needs: Docker Desktop running, Homebrew python3.12, ffmpeg, Node 20+.
set -euo pipefail
cd "$(dirname "$0")"

for cmd in docker python3.12 ffmpeg ffprobe npm; do
  command -v "$cmd" >/dev/null || { echo "Missing: $cmd"; exit 1; }
done

echo "1/8 Starting Postgres (dreamflix-db on port 5434)"
docker compose up -d --wait

echo "2/8 Python packages"
[ -d .venv ] || python3.12 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r backend/requirements.txt
[ -f .env ] || cp .env.example .env

echo "3/8 Clips"
if [ "$(ls media/clips/*.mp4 2>/dev/null | wc -l | tr -d ' ')" -ge 6 ]; then
  echo "Clips already made (delete media/clips to remake them)."
else
  ./scripts/make_clips.sh
fi

echo "4/8 Migrating and seeding"
.venv/bin/python scripts/migrate.py
.venv/bin/python scripts/seed.py

echo "5/8 Schema checks"
.venv/bin/python scripts/check_db.py

echo "6/8 API, MCP and live-update tests"
(cd backend && ../.venv/bin/python -m pytest -q)

echo "7/8 Frontend packages"
(cd frontend && npm install --no-audit --no-fund --silent)

echo "8/8 Browser for the Playwright tests (one-time download)"
.venv/bin/python -m playwright install chromium

echo
echo "All set."
echo "  Run the app:        ./scripts/dev.sh   then open http://localhost:3000"
echo "  Browser tests:      ./scripts/e2e.sh"
echo "  Load test:          .venv/bin/python scripts/load_test.py   (with the app running)"
