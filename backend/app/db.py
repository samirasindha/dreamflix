import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Request
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ["DATABASE_URL"]
MEDIA_DIR = (ROOT / os.environ.get("MEDIA_DIR", "media")).resolve()
# Set COOKIE_SECURE=1 once the site is served over HTTPS.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def make_pool() -> AsyncConnectionPool:
    return AsyncConnectionPool(
        DATABASE_URL, min_size=2, max_size=10, timeout=10,
        kwargs={"row_factory": dict_row}, open=False,
    )


async def get_conn(request: Request):
    """FastAPI dependency: one pooled connection per request, committed at
    the end (or rolled back if the request raised).

    Everything is async. An earlier version used sync endpoints, and the
    load test found a deadlock: under load every worker thread sat waiting
    for a pooled connection while the connections were held by requests
    that needed a free thread to finish.

    Note: FastAPI runs the end of this dependency (the commit) AFTER the
    response has been sent. Any endpoint whose change the client may use
    straight away (a new session, a new token) must `await conn.commit()`
    itself before returning. CI caught this: on GitHub's slower machines a
    freshly made token was sometimes used before it was saved."""
    async with request.app.state.pool.connection() as conn:
        yield conn


async def one(conn, sql: str, params=None) -> dict | None:
    return await (await conn.execute(sql, params)).fetchone()


async def all_rows(conn, sql: str, params=None) -> list[dict]:
    return await (await conn.execute(sql, params)).fetchall()
