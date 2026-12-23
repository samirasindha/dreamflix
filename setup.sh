#!/usr/bin/env bash
# One-time setup for DreamFlix step 1 on a Mac.
# Needs: Docker Desktop running, Homebrew python3.12, ffmpeg (brew install ffmpeg).
set -euo pipefail
cd "$(dirname "$0")"

for cmd in docker python3.12 ffmpeg ffprobe; do
  command -v "$cmd" >/dev/null || { echo "Missing: $cmd"; exit 1; }
done

echo "1/5 Starting Postgres (dreamflix-db on port 5434)"
docker compose up -d --wait

echo "2/5 Python venv"
[ -d .venv ] || python3.12 -m venv .venv
.venv/bin/pip install -q -r backend/requirements.txt
[ -f .env ] || cp .env.example .env

echo "3/5 Making clips"
./scripts/make_clips.sh

echo "4/5 Migrating and seeding"
.venv/bin/python scripts/migrate.py
.venv/bin/python scripts/seed.py

echo "5/5 Checking the schema"
.venv/bin/python scripts/check_db.py
