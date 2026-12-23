"""Load seed/titles.json into the database. Ready titles get a video row,
with size and length read from the clip by ffprobe. Safe to run again:
existing slugs are updated, not duplicated.

    .venv/bin/python scripts/seed.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    info = json.loads(out.stdout)
    stream = info["streams"][0]
    return {
        "width": stream["width"],
        "height": stream["height"],
        "duration": round(float(info["format"]["duration"]), 2),
    }


UPSERT_TITLE = """
INSERT INTO titles (slug, name, logline, prompt, tags, duration_seconds, status)
VALUES (%(slug)s, %(name)s, %(logline)s, %(prompt)s, %(tags)s, %(duration_seconds)s, %(status)s)
ON CONFLICT (slug) DO UPDATE SET
    name = EXCLUDED.name, logline = EXCLUDED.logline, prompt = EXCLUDED.prompt,
    tags = EXCLUDED.tags, duration_seconds = EXCLUDED.duration_seconds,
    status = EXCLUDED.status
RETURNING id
"""

UPSERT_VIDEO = """
INSERT INTO videos (title_id, storage_key, poster_key, duration_seconds, width, height, source)
VALUES (%s, %s, %s, %s, %s, %s, 'seed')
ON CONFLICT (title_id) DO UPDATE SET
    storage_key = EXCLUDED.storage_key, poster_key = EXCLUDED.poster_key,
    duration_seconds = EXCLUDED.duration_seconds,
    width = EXCLUDED.width, height = EXCLUDED.height
"""


def main() -> int:
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set (copy .env.example to .env)")
        return 1
    media = ROOT / os.environ.get("MEDIA_DIR", "media")
    data = json.loads((ROOT / "seed" / "titles.json").read_text())

    missing = [t["slug"] for t in data["ready"]
               if not (media / "clips" / f"{t['slug']}.mp4").exists()]
    if missing:
        print("Missing clips (run scripts/make_clips.sh first):", ", ".join(missing))
        return 1

    with psycopg.connect(url) as conn, conn.transaction():
        for t in data["ready"]:
            title_id = conn.execute(UPSERT_TITLE, {**t, "prompt": None, "status": "ready"}).fetchone()[0]
            clip = media / "clips" / f"{t['slug']}.mp4"
            info = probe(clip)
            conn.execute(UPSERT_VIDEO, (
                title_id, f"clips/{t['slug']}.mp4", f"posters/{t['slug']}.jpg",
                info["duration"], info["width"], info["height"],
            ))
        for t in data["concepts"]:
            conn.execute(UPSERT_TITLE, {**t, "status": "concept"})

        ready, concepts = conn.execute(
            "SELECT count(*) FILTER (WHERE status = 'ready'), "
            "count(*) FILTER (WHERE status = 'concept') FROM titles"
        ).fetchone()
    print(f"Seeded: {ready} ready titles with videos, {concepts} concepts.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
