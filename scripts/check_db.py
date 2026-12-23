"""Checks that the schema enforces the rules DreamFlix depends on.
Runs against the real database but undoes everything it writes.

    .venv/bin/python scripts/check_db.py
"""
import os
import sys
import threading
import uuid
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
URL = os.environ["DATABASE_URL"]

results = []


def check(name, ok):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name)


def rejects(conn, sql, params=()):
    """True if the statement violates a constraint (checked in a savepoint)."""
    try:
        with conn.transaction():
            conn.execute(sql, params)
        return False
    except psycopg.errors.IntegrityError:
        return True


def main() -> int:
    tag = uuid.uuid4().hex[:8]
    conn = psycopg.connect(URL)
    try:
        with conn.transaction(force_rollback=True):
            # Seed data is there and searchable.
            n_ready = conn.execute("SELECT count(*) FROM titles t JOIN videos v ON v.title_id = t.id WHERE t.status = 'ready'").fetchone()[0]
            check("every seeded ready title has a video (6)", n_ready == 6)
            hits = [r[0] for r in conn.execute(
                "SELECT slug FROM titles WHERE search @@ websearch_to_tsquery('english', %s) "
                "ORDER BY ts_rank(search, websearch_to_tsquery('english', %s)) DESC", ("bakery", "bakery"))]
            check("search 'bakery' finds the cat bakery concept", hits[:1] == ["cat-bakery-paris"])
            hits = [r[0] for r in conn.execute(
                "SELECT slug FROM titles WHERE search @@ websearch_to_tsquery('english', 'triangles')")]
            check("search 'triangles' matches 'Triangle Garden' (stemming)", "triangle-garden" in hits)
            cozy = conn.execute("SELECT count(*) FROM titles WHERE tags @> ARRAY['cozy']").fetchone()[0]
            check("tag filter 'cozy' returns 4 titles", cozy == 4)

            # Users.
            uid = conn.execute("INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
                               (f"Sam{tag}@Example.com",)).fetchone()[0]
            check("email is unique ignoring case",
                  rejects(conn, "INSERT INTO users (email, password_hash) VALUES (%s, 'x')", (f"sam{tag}@example.com",)))

            # Titles.
            check("a concept without a prompt is rejected",
                  rejects(conn, "INSERT INTO titles (slug, name, logline, duration_seconds, status) "
                                "VALUES (%s, 'X', 'Y', 5, 'concept')", (f"no-prompt-{tag}",)))
            check("a bad slug is rejected",
                  rejects(conn, "INSERT INTO titles (slug, name, logline, prompt, duration_seconds, status) "
                                "VALUES ('Bad Slug!', 'X', 'Y', 'p', 5, 'concept')"))
            check("a 60-second clip is rejected (max 20)",
                  rejects(conn, "INSERT INTO titles (slug, name, logline, prompt, duration_seconds, status) "
                                "VALUES (%s, 'X', 'Y', 'p', 60, 'concept')", (f"too-long-{tag}",)))

            # Generation jobs.
            tid = conn.execute("SELECT id FROM titles WHERE slug = 'tea-robot'").fetchone()[0]
            job1 = conn.execute("INSERT INTO generation_jobs (title_id, requested_by, idempotency_key) "
                                "VALUES (%s, %s, %s) RETURNING id", (tid, uid, f"k1-{tag}")).fetchone()[0]
            check("same idempotency key cannot create a second job",
                  rejects(conn, "INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s)", (tid, f"k1-{tag}")))
            check("second active job for the same title is rejected",
                  rejects(conn, "INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s)", (tid, f"k2-{tag}")))
            again = conn.execute(
                "INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING RETURNING id", (tid, f"k1-{tag}")).fetchone()
            existing = conn.execute("SELECT id FROM generation_jobs WHERE idempotency_key = %s", (f"k1-{tag}",)).fetchone()[0]
            check("retried click gets the original job back (ON CONFLICT pattern)", again is None and existing == job1)
            check("attempts above max_attempts are rejected",
                  rejects(conn, "UPDATE generation_jobs SET attempts = 4 WHERE id = %s", (job1,)))
            conn.execute("UPDATE generation_jobs SET status = 'failed', finished_at = now() WHERE id = %s", (job1,))
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s)", (tid, f"k3-{tag}"))
                ok = True
            except psycopg.errors.IntegrityError:
                ok = False
            check("after a job fails, a new job for that title is allowed", ok)

            # Videos.
            check("a generated video with no job is rejected",
                  rejects(conn, "INSERT INTO videos (title_id, storage_key, source) VALUES (%s, 'x.mp4', 'generated')", (tid,)))

            # Watchlist.
            conn.execute("INSERT INTO watchlist_items (user_id, title_id) VALUES (%s, %s)", (uid, tid))
            check("adding the same title to a watchlist twice is rejected",
                  rejects(conn, "INSERT INTO watchlist_items (user_id, title_id) VALUES (%s, %s)", (uid, tid)))
            conn.execute("DELETE FROM users WHERE id = %s", (uid,))
            left = conn.execute("SELECT count(*) FROM watchlist_items WHERE user_id = %s", (uid,)).fetchone()[0]
            check("deleting a user removes their watchlist", left == 0)

            # updated_at trigger.
            conn.execute("UPDATE titles SET updated_at = '2000-01-01' WHERE id = %s", (tid,))
            after = conn.execute("SELECT updated_at FROM titles WHERE id = %s", (tid,)).fetchone()[0]
            check("updated_at trigger overwrites manual values with now()", after.year > 2000)
    finally:
        conn.close()

    race_check()
    skip_locked_check()

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    return 1 if failed else 0


def race_check():
    """Two users click 'generate' on the same concept at the same moment.
    Exactly one job must be created."""
    with psycopg.connect(URL) as c:
        tid = c.execute("SELECT id FROM titles WHERE slug = 'paper-boat'").fetchone()[0]
    barrier = threading.Barrier(2)
    outcome = []

    def click(key):
        with psycopg.connect(URL) as c:
            barrier.wait()
            row = c.execute("INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s) "
                            "ON CONFLICT DO NOTHING RETURNING id", (tid, key)).fetchone()
            outcome.append(row is not None)

    keys = [f"race-a-{uuid.uuid4().hex}", f"race-b-{uuid.uuid4().hex}"]
    threads = [threading.Thread(target=click, args=(k,)) for k in keys]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with psycopg.connect(URL) as c:
        n = c.execute("SELECT count(*) FROM generation_jobs WHERE idempotency_key = ANY(%s)", (keys,)).fetchone()[0]
        c.execute("DELETE FROM generation_jobs WHERE idempotency_key = ANY(%s)", (keys,))
    check("two simultaneous clicks on one concept create exactly one job", sorted(outcome) == [False, True] and n == 1)


def skip_locked_check():
    """Two workers grab jobs at the same time and never get the same one."""
    keys = [f"w-{uuid.uuid4().hex}" for _ in range(2)]
    with psycopg.connect(URL) as c:
        tids = [r[0] for r in c.execute("SELECT id FROM titles WHERE slug IN ('rainy-train', 'snail-courier')")]
        for tid, k in zip(tids, keys):
            c.execute("INSERT INTO generation_jobs (title_id, idempotency_key) VALUES (%s, %s)", (tid, k))
    claim = """
        UPDATE generation_jobs SET status = 'running', started_at = now(), attempts = attempts + 1
        WHERE id = (SELECT id FROM generation_jobs
                    WHERE status = 'queued' AND next_attempt_at <= now() AND idempotency_key = ANY(%s)
                    ORDER BY next_attempt_at FOR UPDATE SKIP LOCKED LIMIT 1)
        RETURNING id"""
    a, b = psycopg.connect(URL), psycopg.connect(URL)
    try:
        ja = a.execute(claim, (keys,)).fetchone()   # a holds its lock (not committed yet)
        jb = b.execute(claim, (keys,)).fetchone()
        a.commit()
        b.commit()
        ok = ja is not None and jb is not None and ja[0] != jb[0]
    finally:
        a.close()
        b.close()
        with psycopg.connect(URL) as c:
            c.execute("DELETE FROM generation_jobs WHERE idempotency_key = ANY(%s)", (keys,))
    check("two workers claim different jobs (FOR UPDATE SKIP LOCKED)", ok)


if __name__ == "__main__":
    sys.exit(main())
