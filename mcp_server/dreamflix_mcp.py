"""DreamFlix MCP server: lets an AI assistant browse DreamFlix and manage
your list for you.

It is a thin client of the REST API. It signs in with a personal API token
(make one on the website under Settings), so the assistant can only do what
your account can do, and you can revoke it any time.

Run by an MCP client (for example Claude Desktop) over stdio:
    DREAMFLIX_TOKEN=dfk_... python mcp_server/dreamflix_mcp.py
"""
import logging
import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

API_URL = os.environ.get("DREAMFLIX_API_URL", "http://localhost:8000")
SITE_URL = os.environ.get("DREAMFLIX_SITE_URL", "http://localhost:3000")

INSTRUCTIONS = """DreamFlix is a small streaming site of short clips (5 to 20 seconds).
Some titles are ready to watch; others are concepts ("not dreamed yet") that
only have a prompt. Use search_titles to find things (by words, by tag, or
with no arguments to list everything), get_title for details, and the
watchlist tools to change the user's list. Always refer to titles by name
when talking to the user, and include the link so they can open it."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def _summary(t: dict) -> dict:
    return {
        "slug": t["slug"],
        "name": t["name"],
        "logline": t["logline"],
        "tags": t["tags"],
        "seconds": t["duration_seconds"],
        "status": "ready to watch" if t["status"] == "ready" else "not dreamed yet (concept)",
        "on_my_list": t["in_watchlist"],
        "link": f"{SITE_URL}/title/{t['slug']}",
    }


def make_server(http: httpx.AsyncClient) -> MCPServer:
    server = MCPServer(name="DreamFlix", instructions=INSTRUCTIONS, version="0.4.0")

    async def call(method: str, path: str, **kw) -> httpx.Response:
        try:
            r = await http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise ToolError(f"Couldn't reach DreamFlix at {API_URL} ({e.__class__.__name__}). Is the app running?")
        if r.status_code == 401:
            raise ToolError("DreamFlix rejected the API token. Make a new one under Settings on the website.")
        if r.status_code == 404:
            raise ToolError("No title with that slug. Use search_titles to find the right one.")
        if r.status_code >= 400:
            detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
            raise ToolError(f"DreamFlix said: {detail}")
        return r

    @server.tool(annotations=READ)
    async def search_titles(query: str = "", tag: str | None = None) -> list[dict]:
        """Search DreamFlix titles by words in the name or description, and/or
        filter by a tag such as "cozy", "calm", "animals" or "abstract".
        Call with no arguments to list every title."""
        params = {"q": query}
        if tag:
            params["tag"] = tag.strip().lower()
        r = await call("GET", "/api/titles", params=params)
        return [_summary(t) for t in r.json()["results"]]

    @server.tool(annotations=READ)
    async def list_tags() -> dict[str, int]:
        """All tags in the catalog with how many titles have each. Useful for
        mood requests ("something cozy") before calling search_titles."""
        r = await call("GET", "/api/titles")
        counts: dict[str, int] = {}
        for t in r.json()["results"]:
            for tag in t["tags"]:
                counts[tag] = counts.get(tag, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    @server.tool(annotations=READ)
    async def get_title(slug: str) -> dict:
        """Full details for one title: description, tags, the prompt for a
        concept, and similar titles."""
        t = (await call("GET", f"/api/titles/{slug}")).json()
        out = _summary(t)
        out["prompt"] = t["prompt"]
        out["more_like_this"] = [{"slug": m["slug"], "name": m["name"]} for m in t["more_like_this"]]
        return out

    @server.tool(annotations=READ)
    async def get_watchlist() -> list[dict]:
        """The user's list, newest first."""
        r = await call("GET", "/api/watchlist")
        return [_summary(t) for t in r.json()["titles"]]

    @server.tool(annotations=WRITE)
    async def add_to_watchlist(slug: str) -> str:
        """Add a title to the user's list. Adding one that's already there is fine.
        Any open DreamFlix tab updates right away."""
        await call("PUT", f"/api/watchlist/{slug}")
        name = (await call("GET", f"/api/titles/{slug}")).json()["name"]
        return f'Added "{name}" to the list.'

    @server.tool(annotations=WRITE)
    async def remove_from_watchlist(slug: str) -> str:
        """Remove a title from the user's list. Removing one that isn't there is fine."""
        await call("DELETE", f"/api/watchlist/{slug}")
        name = (await call("GET", f"/api/titles/{slug}")).json()["name"]
        return f'Removed "{name}" from the list.'

    return server


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)  # keep the assistant's log readable
    token = os.environ.get("DREAMFLIX_TOKEN")
    if not token:
        raise SystemExit("Set DREAMFLIX_TOKEN (make one on the website under Settings).")
    http = httpx.AsyncClient(base_url=API_URL, headers={"Authorization": f"Bearer {token}"}, timeout=10)
    make_server(http).run("stdio")


if __name__ == "__main__":
    main()
