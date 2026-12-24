"""Browser tests. They need the app running (./scripts/dev.sh) and click
through it like a person would.

    .venv/bin/python -m pytest e2e            # headless
    .venv/bin/python -m pytest e2e --headed --slowmo 300   # watch it
"""
import os
import sys
import uuid
from pathlib import Path

import httpx
import psycopg
import pytest
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

SITE = os.environ.get("E2E_SITE_URL", "http://localhost:3000")
API = os.environ.get("E2E_API_URL", "http://localhost:8000")
PASSWORD = "correct horse battery"


def pytest_configure(config):
    try:
        httpx.get(f"{SITE}/api/health", timeout=3).raise_for_status()
    except Exception:
        sys.exit(f"\nThe app isn't running at {SITE}. Start it with ./scripts/dev.sh first.\n")


@pytest.fixture(scope="session")
def base_url():
    return SITE


@pytest.fixture(scope="session", autouse=True)
def cleanup_accounts():
    yield
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        c.execute("DELETE FROM users WHERE email LIKE 'e2e-%%@example.com'")


@pytest.fixture
def new_email():
    return f"e2e-{uuid.uuid4().hex[:10]}@example.com"


@pytest.fixture
def signed_in(page, new_email):
    """A page whose browser is logged in as a brand new account."""
    page.goto("/signup")
    page.get_by_label("Name").fill("Tester")
    page.get_by_label("Email").fill(new_email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign up").click()
    page.get_by_text("Hi, Tester").wait_for()
    return page
