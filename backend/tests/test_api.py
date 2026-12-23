"""API tests against the real local database (run scripts/seed.py first).
Every account they create is deleted afterwards.

    cd backend && ../.venv/bin/python -m pytest -q
"""
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import login_limiter
from app.db import DATABASE_URL
from app.main import app

H = {"X-DreamFlix": "1"}
PASSWORD = "correct horse battery"


@pytest.fixture(scope="module", autouse=True)
def app_running():
    # Start the app (and its connection pool) once for the whole module.
    with TestClient(app):
        yield
    with psycopg.connect(DATABASE_URL) as c:
        c.execute("DELETE FROM users WHERE email LIKE 'pytest-%%@example.com'")


class Client(TestClient):
    """A separate browser (own cookies). Entering it doesn't restart the app."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def new_client() -> Client:
    return Client(app)


def email() -> str:
    return f"pytest-{uuid.uuid4().hex[:10]}@example.com"


def signed_up(client=None):
    client = client or new_client()
    e = email()
    r = client.post("/api/auth/signup", json={"email": e, "password": PASSWORD, "display_name": "Tester"}, headers=H)
    assert r.status_code == 201, r.text
    return client, e


# ---------- auth ----------

def test_signup_logs_you_in_and_cookie_is_httponly():
    with new_client() as c:
        e = email()
        r = c.post("/api/auth/signup", json={"email": e, "password": PASSWORD}, headers=H)
        assert r.status_code == 201
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie
        assert c.get("/api/auth/me").json()["email"] == e


def test_password_is_stored_hashed():
    with new_client() as c:
        _, e = signed_up(c)
    with psycopg.connect(DATABASE_URL) as conn:
        stored = conn.execute("SELECT password_hash FROM users WHERE email = %s", (e,)).fetchone()[0]
    assert stored.startswith("$argon2id$") and PASSWORD not in stored


def test_session_token_is_stored_hashed():
    with new_client() as c:
        signed_up(c)
        token = c.cookies.get("df_session")
    with psycopg.connect(DATABASE_URL) as conn:
        found = conn.execute("SELECT count(*) FROM sessions WHERE token_hash = %s", (token,)).fetchone()[0]
    assert found == 0


def test_duplicate_email_any_case_is_rejected():
    with new_client() as c:
        _, e = signed_up(c)
        r = c.post("/api/auth/signup", json={"email": e.upper(), "password": PASSWORD}, headers=H)
        assert r.status_code == 409


def test_short_password_and_bad_email_are_rejected():
    with new_client() as c:
        assert c.post("/api/auth/signup", json={"email": email(), "password": "short"}, headers=H).status_code == 422
        assert c.post("/api/auth/signup", json={"email": "not-an-email", "password": PASSWORD}, headers=H).status_code == 422


def test_login_logout_cycle():
    _, e = signed_up()
    with new_client() as c:
        assert c.get("/api/auth/me").status_code == 401
        assert c.post("/api/auth/login", json={"email": e.upper(), "password": PASSWORD}, headers=H).status_code == 200
        assert c.get("/api/auth/me").status_code == 200
        old_token = c.cookies.get("df_session")
        assert c.post("/api/auth/logout", headers=H).status_code == 204
        assert c.get("/api/auth/me").status_code == 401
        # The old token no longer works even if someone kept a copy.
        c.cookies.set("df_session", old_token)
        assert c.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_get_the_same_answer():
    _, e = signed_up()
    with new_client() as c:
        a = c.post("/api/auth/login", json={"email": e, "password": "wrong password"}, headers=H)
        b = c.post("/api/auth/login", json={"email": email(), "password": "wrong password"}, headers=H)
        assert a.status_code == b.status_code == 401
        assert a.json() == b.json()


def test_too_many_failed_logins_are_blocked():
    _, e = signed_up()
    with new_client() as c:
        for _ in range(login_limiter.limit):
            c.post("/api/auth/login", json={"email": e, "password": "nope nope"}, headers=H)
        r = c.post("/api/auth/login", json={"email": e, "password": PASSWORD}, headers=H)
        assert r.status_code == 429
    login_limiter.clear(e.lower())


def test_state_changing_requests_need_the_csrf_header():
    with new_client() as c:
        assert c.post("/api/auth/signup", json={"email": email(), "password": PASSWORD}).status_code == 403
        signed_up(c)
        assert c.put("/api/watchlist/tea-robot").status_code == 403
        assert c.post("/api/auth/logout").status_code == 403


# ---------- browsing ----------

def test_home_has_ready_and_dream_rows():
    with new_client() as c:
        sections = {s["id"]: s for s in c.get("/api/home").json()["sections"]}
        assert len(sections["ready"]["titles"]) >= 6
        assert all(t["poster_url"] for t in sections["ready"]["titles"])
        assert all(t["status"] == "concept" for t in sections["dreams"]["titles"])
        assert "my-list" not in sections


def test_search_full_text_and_partial_words():
    with new_client() as c:
        assert c.get("/api/titles", params={"q": "bakery"}).json()["results"][0]["slug"] == "cat-bakery-paris"
        assert "triangle-garden" in [t["slug"] for t in c.get("/api/titles", params={"q": "triangles"}).json()["results"]]
        assert "triangle-garden" in [t["slug"] for t in c.get("/api/titles", params={"q": "tria"}).json()["results"]]
        assert c.get("/api/titles", params={"q": "zzzzqqq"}).json()["results"] == []
        cozy = c.get("/api/titles", params={"tag": "cozy"}).json()["results"]
        assert cozy and all("cozy" in t["tags"] for t in cozy)


def test_search_input_is_not_sql():
    with new_client() as c:
        r = c.get("/api/titles", params={"q": "'; DROP TABLE titles; --"})
        assert r.status_code == 200
        assert c.get("/api/titles/into-the-spiral").status_code == 200


def test_detail_ready_and_concept():
    with new_client() as c:
        ready = c.get("/api/titles/into-the-spiral").json()
        assert ready["video"]["url"] == "/media/clips/into-the-spiral.mp4"
        assert ready["video"]["width"] == 1280
        assert ready["more_like_this"] and all(t["slug"] != "into-the-spiral" for t in ready["more_like_this"])
        concept = c.get("/api/titles/cat-bakery-paris").json()
        assert concept["video"] is None and concept["prompt"]
        assert c.get("/api/titles/does-not-exist").status_code == 404


def test_video_supports_range_requests():
    with new_client() as c:
        r = c.get("/media/clips/dusk-drift.mp4", headers={"Range": "bytes=0-99"})
        assert r.status_code == 206
        assert len(r.content) == 100
        assert r.headers["content-range"].startswith("bytes 0-99/")


# ---------- watchlist ----------

def test_watchlist_needs_login():
    with new_client() as c:
        assert c.get("/api/watchlist").status_code == 401
        assert c.put("/api/watchlist/tea-robot", headers=H).status_code == 401


def test_watchlist_add_remove_is_idempotent_and_private():
    alice, _ = signed_up()
    bob, _ = signed_up()
    with alice, bob:
        assert alice.put("/api/watchlist/tea-robot", headers=H).status_code == 204
        assert alice.put("/api/watchlist/tea-robot", headers=H).status_code == 204
        assert alice.put("/api/watchlist/dusk-drift", headers=H).status_code == 204
        mine = [t["slug"] for t in alice.get("/api/watchlist").json()["titles"]]
        assert mine == ["dusk-drift", "tea-robot"]          # newest first
        assert bob.get("/api/watchlist").json()["titles"] == []
        sections = {s["id"]: s for s in alice.get("/api/home").json()["sections"]}
        assert [t["slug"] for t in sections["my-list"]["titles"]] == ["dusk-drift", "tea-robot"]
        assert alice.get("/api/titles/tea-robot").json()["in_watchlist"] is True
        assert bob.get("/api/titles/tea-robot").json()["in_watchlist"] is False
        assert alice.delete("/api/watchlist/tea-robot", headers=H).status_code == 204
        assert alice.delete("/api/watchlist/tea-robot", headers=H).status_code == 204
        assert [t["slug"] for t in alice.get("/api/watchlist").json()["titles"]] == ["dusk-drift"]
        assert alice.put("/api/watchlist/nope", headers=H).status_code == 404
