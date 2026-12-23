import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Request
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATABASE_URL = os.environ["DATABASE_URL"]
MEDIA_DIR = (ROOT / os.environ.get("MEDIA_DIR", "media")).resolve()
# Set COOKIE_SECURE=1 once the site is served over HTTPS.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def make_pool() -> ConnectionPool:
    return ConnectionPool(
        DATABASE_URL, min_size=1, max_size=10,
        kwargs={"row_factory": dict_row}, open=False,
    )


def get_conn(request: Request):
    """FastAPI dependency: one pooled connection per request, committed at
    the end (or rolled back if the request raised)."""
    with request.app.state.pool.connection() as conn:
        yield conn
