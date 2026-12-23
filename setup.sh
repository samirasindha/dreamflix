#!/usr/bin/env bash
# Setup for DreamFlix on a Mac. Safe to run again after each update.
# Needs: Docker Desktop running, Homebrew python3.12, ffmpeg, Node 20+.
set -euo pipefail
cd "$(dirname "$0")"

for cmd in docker python3.12 ffmpeg ffprobe npm; do
  command -v "$cmd" >/dev/null || { echo "Missing: $cmd"; exit 1; }
done

echo "1/7 Starting Postgres (dreamflix-db on port 5434)"
docker compose up -d --wait

echo "2/7 Python packages"
[ -d .venv ] || python3.12 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r backend/requirements.txt
[ -f .env ] || cp .env.example .env

echo "3/7 Clips"
if [ "$(ls media/clips/*.mp4 2>/dev/null | wc -l | tr -d ' ')" -ge 6 ]; then
  echo "Clips already made (delete media/clips to remake them)."
else
  ./scripts/make_clips.sh
fi

echo "4/7 Migrating and seeding"
.venv/bin/python scripts/migrate.py
.venv/bin/python scripts/seed.py

echo "5/7 Schema checks"
.venv/bin/python scripts/check_db.py

echo "6/7 API tests"
(cd backend && ../.venv/bin/python -m pytest -q)

echo "7/7 Frontend packages"
(cd frontend && npm install --no-audit --no-fund --silent)

echo
echo "All set. Start the app with: ./scripts/dev.sh  then open http://localhost:3000"
