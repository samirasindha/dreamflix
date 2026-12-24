"""API tokens, live updates (SSE) and the MCP server, against a real running
API server started on a spare port for this module.

    cd backend && ../.venv/bin/python -m pytest -q
"""
import asyncio
import json
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import psycopg
import pytest
import uvicorn

from app.db import DATABASE_URL
from app.main import app

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp_server"))
from dreamflix_mcp import make_server  # noqa: E402
from mcp import Client  # noqa: E402

H = {"X-DreamFlix": "1"}
PASSWORD = "correct horse battery"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def base_url():
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/api/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield url
    server.should_exit = True
    thread.join(timeout=5)
    with psycopg.connect(DATABASE_URL) as c:
        c.execute("DELETE FROM users WHERE email LIKE 'pytest-tok-%%@example.com'")


def web_user(base_url) -> httpx.Client:
    c = httpx.Client(base_url=base_url)
    r = c.post("/api/auth/signup", json={"email": f"pytest-tok-{uuid.uuid4().hex[:8]}@example.com",
                                         "password": PASSWORD}, headers=H)
    assert r.status_code == 201
    return c


def make_token(web: httpx.Client, name="Claude Desktop") -> str:
    r = web.post("/api/tokens", json={"name": name}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()["token"]


# ---------- tokens ----------

def test_token_works_without_csrf_header_and_is_stored_hashed(base_url):
    web = web_user(base_url)
    token = make_token(web)
    assert token.startswith("dfk_")
    bot = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {token}"})
    assert bot.put("/api/watchlist/tea-robot").status_code == 204
    assert [t["slug"] for t in bot.get("/api/watchlist").json()["titles"]] == ["tea-robot"]
    with psycopg.connect(DATABASE_URL) as c:
        assert c.execute("SELECT count(*) FROM api_tokens WHERE token_hash = %s", (token,)).fetchone()[0] == 0
    listed = web.get("/api/tokens").json()["tokens"]
    assert len(listed) == 1 and "token" not in listed[0] and listed[0]["last_used_at"] is not None


def test_revoked_or_fake_token_is_rejected_and_never_falls_back_to_cookie(base_url):
    web = web_user(base_url)
    token = make_token(web)
    token_id = web.get("/api/tokens").json()["tokens"][0]["id"]
    assert web.delete(f"/api/tokens/{token_id}", headers=H).status_code == 204
    bot = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {token}"})
    assert bot.get("/api/watchlist").status_code == 401
    # Logged-in cookie plus a bad token: the bad token wins, request refused.
    assert web.get("/api/watchlist", headers={"Authorization": "Bearer dfk_fake"}).status_code == 401
    assert web.delete("/api/tokens/not-a-uuid", headers=H).status_code == 404


def test_tokens_cannot_manage_tokens(base_url):
    web = web_user(base_url)
    bot = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {make_token(web)}"})
    assert bot.get("/api/tokens").status_code == 403
    assert bot.post("/api/tokens", json={"name": "sneaky"}).status_code == 403


def test_users_cannot_revoke_each_others_tokens(base_url):
    alice, bob = web_user(base_url), web_user(base_url)
    make_token(alice)
    alice_token_id = alice.get("/api/tokens").json()["tokens"][0]["id"]
    assert bob.delete(f"/api/tokens/{alice_token_id}", headers=H).status_code == 404
    assert len(alice.get("/api/tokens").json()["tokens"]) == 1


# ---------- live updates ----------

def read_events(base_url, cookies, n, timeout=5.0):
    """Collect n SSE events in a background thread."""
    events, ready = [], threading.Event()

    def run():
        try:
            with httpx.Client(base_url=base_url, cookies=cookies, timeout=timeout) as c:
                with c.stream("GET", "/api/events") as r:
                    assert r.status_code == 200
                    for line in r.iter_lines():
                        if line.startswith(": connected"):
                            ready.set()
                        if line.startswith("data: "):
                            events.append(json.loads(line[6:]))
                            if len(events) >= n:
                                return
        except httpx.ReadTimeout:
            pass  # expected when we're checking that nothing arrives

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(timeout), "event stream didn't connect"
    return events, t


def test_assistant_change_reaches_open_tab_and_only_that_user(base_url):
    alice, bob = web_user(base_url), web_user(base_url)
    alice_events, t1 = read_events(base_url, alice.cookies, 2)
    bob_events, _ = read_events(base_url, bob.cookies, 1, timeout=2)
    bot = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {make_token(alice)}"})
    bot.put("/api/watchlist/snail-courier")
    bot.put("/api/watchlist/snail-courier")      # no change, so no event
    alice.delete("/api/watchlist/snail-courier", headers=H)
    t1.join(timeout=5)
    assert [(e["action"], e["slug"], e["source"]) for e in alice_events] == [
        ("added", "snail-courier", "assistant"),
        ("removed", "snail-courier", "web"),
    ]
    assert alice_events[0]["name"] == "Express Delivery"
    time.sleep(0.3)
    assert bob_events == []


def test_event_stream_needs_login(base_url):
    assert httpx.get(base_url + "/api/events").status_code == 401


# ---------- MCP server ----------

def data(result):
    """Tool output: lists come wrapped as {"result": [...]}, dicts come as is."""
    sc = result.structured_content
    if sc is None:
        return json.loads(result.content[0].text)
    return sc["result"] if set(sc) == {"result"} else sc


def test_mcp_tools_end_to_end(base_url):
    web = web_user(base_url)
    token = make_token(web)

    async def run():
        http = httpx.AsyncClient(base_url=base_url, headers={"Authorization": f"Bearer {token}"})
        async with Client(make_server(http)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert names == {"search_titles", "list_tags", "get_title", "get_watchlist",
                             "add_to_watchlist", "remove_from_watchlist"}

            tags = data(await client.call_tool("list_tags", {}))
            assert tags["cozy"] == 4

            cozy = data(await client.call_tool("search_titles", {"tag": "cozy"}))
            assert {t["slug"] for t in cozy} >= {"cat-bakery-paris", "tea-robot"}
            assert all(t["link"].endswith(t["slug"]) for t in cozy)

            detail = data(await client.call_tool("get_title", {"slug": "cat-bakery-paris"}))
            assert "Paris" in detail["prompt"]

            msg = await client.call_tool("add_to_watchlist", {"slug": "cat-bakery-paris"})
            assert "The Tiny Bakery" in msg.content[0].text
            mine = data(await client.call_tool("get_watchlist", {}))
            assert [t["slug"] for t in mine] == ["cat-bakery-paris"] and mine[0]["on_my_list"]

            bad = await client.call_tool("get_title", {"slug": "nope"})
            assert bad.is_error and "search_titles" in bad.content[0].text

            await client.call_tool("remove_from_watchlist", {"slug": "cat-bakery-paris"})
            assert data(await client.call_tool("get_watchlist", {})) == []
        await http.aclose()

    asyncio.run(run())
    # The website sees what the assistant did (and undid).
    assert web.get("/api/watchlist").json()["titles"] == []


def test_mcp_with_bad_token_gives_a_clear_error(base_url):
    async def run():
        http = httpx.AsyncClient(base_url=base_url, headers={"Authorization": "Bearer dfk_wrong"})
        async with Client(make_server(http)) as client:
            r = await client.call_tool("get_watchlist", {})
            assert r.is_error and "token" in r.content[0].text
        await http.aclose()

    asyncio.run(run())
