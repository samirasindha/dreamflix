import asyncio
from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from .auth import (
    current_user, current_user_optional, current_web_user, end_session, hash_password,
    login_limiter, lookup_user, new_api_token, require_csrf_header, start_session,
    verify_password,
)
from .events import broker, sse
from .db import MEDIA_DIR, ROOT, all_rows, get_conn, make_pool, one


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = make_pool()
    await app.state.pool.open(wait=True)
    broker.start()
    yield
    await app.state.pool.close()


app = FastAPI(title="DreamFlix API", lifespan=lifespan)
# Starlette's file responses honour Range headers, which browsers (Safari
# especially) need to seek in and play video.
app.mount("/media", StaticFiles(directory=MEDIA_DIR, check_dir=False), name="media")

csrf = [Depends(require_csrf_header)]


# ---------- models ----------

class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=40)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class UserOut(BaseModel):
    email: str
    display_name: str | None


# ---------- helpers ----------

TITLE_COLUMNS = """
    t.id, t.slug, t.name, t.logline, t.tags, t.duration_seconds, t.status::text AS status,
    v.poster_key, v.storage_key
"""


def title_out(row: dict, watchlist: set) -> dict:
    return {
        "slug": row["slug"],
        "name": row["name"],
        "logline": row["logline"],
        "tags": row["tags"],
        "duration_seconds": row["duration_seconds"],
        "status": row["status"],
        "poster_url": f"/media/{row['poster_key']}" if row.get("poster_key") else None,
        "in_watchlist": row["id"] in watchlist,
    }


async def watchlist_ids(conn, user) -> set:
    if user is None:
        return set()
    rows = await all_rows(conn, "SELECT title_id FROM watchlist_items WHERE user_id = %s", (user["id"],))
    return {r["title_id"] for r in rows}


async def get_title_row(conn, slug: str) -> dict:
    row = await one(
        conn,
        f"SELECT {TITLE_COLUMNS}, t.prompt, v.duration_seconds AS video_seconds, v.width, v.height "
        "FROM titles t LEFT JOIN videos v ON v.title_id = t.id WHERE t.slug = %s",
        (slug,),
    )
    if row is None:
        raise HTTPException(404, "Title not found.")
    return row


# ---------- auth ----------

@app.post("/api/auth/signup", status_code=201, dependencies=csrf)
async def signup(body: SignupIn, response: Response, conn=Depends(get_conn)) -> UserOut:
    password_hash = await hash_password(body.password)
    try:
        async with conn.transaction():
            user = await one(
                conn,
                "INSERT INTO users (email, password_hash, display_name) VALUES (%s, %s, %s) "
                "RETURNING id, email, display_name",
                (body.email.strip(), password_hash, (body.display_name or "").strip() or None),
            )
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "An account with that email already exists.")
    await start_session(conn, response, user["id"])
    return UserOut(email=user["email"], display_name=user["display_name"])


@app.post("/api/auth/login", dependencies=csrf)
async def login(body: LoginIn, response: Response, conn=Depends(get_conn)) -> UserOut:
    key = body.email.strip().lower()
    if login_limiter.blocked(key):
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    user = await one(
        conn, "SELECT id, email, display_name, password_hash FROM users WHERE lower(email) = %s", (key,)
    )
    if not await verify_password(user["password_hash"] if user else None, body.password):
        login_limiter.fail(key)
        raise HTTPException(401, "Email or password is incorrect.")
    login_limiter.clear(key)
    await start_session(conn, response, user["id"])
    return UserOut(email=user["email"], display_name=user["display_name"])


@app.post("/api/auth/logout", status_code=204, dependencies=csrf)
async def logout(request: Request, response: Response, conn=Depends(get_conn)):
    await end_session(conn, request, response)
    response.status_code = 204
    return response


@app.get("/api/auth/me")
async def me(user=Depends(current_user)) -> UserOut:
    return UserOut(email=user["email"], display_name=user["display_name"])


# ---------- browsing ----------

ROW_TAGS = ["cozy", "calm", "abstract", "animals", "life", "ambient", "adventure", "retro", "robots"]


@app.get("/api/home")
async def home(conn=Depends(get_conn), user=Depends(current_user_optional)):
    rows = await all_rows(
        conn, f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id ORDER BY t.name"
    )
    wl = await watchlist_ids(conn, user)
    items = [title_out(r, wl) for r in rows]
    by_slug = {i["slug"]: i for i in items}

    sections = []
    if user is not None and wl:
        mine = await all_rows(
            conn,
            "SELECT t.slug FROM watchlist_items w JOIN titles t ON t.id = w.title_id "
            "WHERE w.user_id = %s ORDER BY w.added_at DESC", (user["id"],)
        )
        sections.append({"id": "my-list", "label": "My list", "titles": [by_slug[r["slug"]] for r in mine]})
    sections.append({"id": "ready", "label": "Ready to watch",
                     "titles": [i for i in items if i["status"] == "ready"]})
    sections.append({"id": "dreams", "label": "Waiting to be dreamed",
                     "titles": [i for i in items if i["status"] != "ready"]})
    for tag in ROW_TAGS:
        tagged = [i for i in items if tag in i["tags"]]
        if len(tagged) >= 3:
            sections.append({"id": f"tag-{tag}", "label": tag.capitalize(), "titles": tagged})
    return {"sections": sections}


@app.get("/api/titles")
async def search(
    q: str = Query(default="", max_length=100),
    tag: str | None = Query(default=None, max_length=30),
    conn=Depends(get_conn),
    user=Depends(current_user_optional),
):
    q = q.strip()
    where, params = ["TRUE"], {"q": q, "like": f"%{q}%", "tag": tag}
    if q:
        # Full-text match ("triangles" finds "Triangle Garden") or a plain
        # substring match on the name, so half-typed words still find things.
        where.append("(t.search @@ websearch_to_tsquery('english', %(q)s) OR t.name ILIKE %(like)s)")
    if tag:
        where.append("%(tag)s = ANY(t.tags)")
    rank = "ts_rank(t.search, websearch_to_tsquery('english', %(q)s)) DESC, " if q else ""
    rows = await all_rows(
        conn,
        f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id "
        f"WHERE {' AND '.join(where)} ORDER BY {rank}t.name LIMIT 50",
        params,
    )
    wl = await watchlist_ids(conn, user)
    return {"results": [title_out(r, wl) for r in rows]}


@app.get("/api/titles/{slug}")
async def title_detail(slug: str, conn=Depends(get_conn), user=Depends(current_user_optional)):
    row = await get_title_row(conn, slug)
    wl = await watchlist_ids(conn, user)
    out = title_out(row, wl)
    out["prompt"] = row["prompt"]
    out["video"] = None
    if row["storage_key"]:
        out["video"] = {
            "url": f"/media/{row['storage_key']}",
            "poster_url": out["poster_url"],
            "duration_seconds": float(row["video_seconds"]) if row["video_seconds"] else None,
            "width": row["width"],
            "height": row["height"],
        }
    similar = await all_rows(
        conn,
        f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id "
        "WHERE t.slug <> %s AND t.tags && %s "
        "ORDER BY cardinality(ARRAY(SELECT unnest(t.tags) INTERSECT SELECT unnest(%s::text[]))) DESC, t.name "
        "LIMIT 6",
        (slug, row["tags"], row["tags"]),
    )
    out["more_like_this"] = [title_out(r, wl) for r in similar]
    return out


# ---------- watchlist ----------

@app.get("/api/watchlist")
async def get_watchlist(conn=Depends(get_conn), user=Depends(current_user)):
    rows = await all_rows(
        conn,
        f"SELECT {TITLE_COLUMNS} FROM watchlist_items w JOIN titles t ON t.id = w.title_id "
        "LEFT JOIN videos v ON v.title_id = t.id WHERE w.user_id = %s ORDER BY w.added_at DESC",
        (user["id"],),
    )
    ids = {r["id"] for r in rows}
    return {"titles": [title_out(r, ids) for r in rows]}


async def watchlist_changed(conn, user, row, action: str) -> None:
    # Commit first, so a tab that refreshes on this event sees the change.
    await conn.commit()
    broker.publish(user["id"], {
        "type": "watchlist", "action": action, "slug": row["slug"], "name": row["name"],
        "source": "assistant" if user["via"] == "token" else "web",
    })


@app.put("/api/watchlist/{slug}", status_code=204, dependencies=csrf)
async def add_to_watchlist(slug: str, conn=Depends(get_conn), user=Depends(current_user)):
    row = await get_title_row(conn, slug)
    cur = await conn.execute(
        "INSERT INTO watchlist_items (user_id, title_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (user["id"], row["id"]),
    )
    if cur.rowcount:
        await watchlist_changed(conn, user, row, "added")
    return Response(status_code=204)


@app.delete("/api/watchlist/{slug}", status_code=204, dependencies=csrf)
async def remove_from_watchlist(slug: str, conn=Depends(get_conn), user=Depends(current_user)):
    row = await get_title_row(conn, slug)
    cur = await conn.execute("DELETE FROM watchlist_items WHERE user_id = %s AND title_id = %s", (user["id"], row["id"]))
    if cur.rowcount:
        await watchlist_changed(conn, user, row, "removed")
    return Response(status_code=204)


# ---------- API tokens (for the MCP server) ----------

@app.get("/api/tokens")
async def list_tokens(conn=Depends(get_conn), user=Depends(current_web_user)):
    rows = await all_rows(
        conn,
        "SELECT id, name, prefix, created_at, last_used_at FROM api_tokens "
        "WHERE user_id = %s AND revoked_at IS NULL ORDER BY created_at DESC",
        (user["id"],),
    )
    return {"tokens": rows}


@app.post("/api/tokens", status_code=201, dependencies=csrf)
async def create_token(body: TokenIn, conn=Depends(get_conn), user=Depends(current_web_user)):
    active = (await one(
        conn, "SELECT count(*) AS n FROM api_tokens WHERE user_id = %s AND revoked_at IS NULL", (user["id"],)
    ))["n"]
    if active >= 10:
        raise HTTPException(400, "You already have 10 tokens. Revoke one first.")
    token, token_hash, prefix = new_api_token()
    row = await one(
        conn,
        "INSERT INTO api_tokens (user_id, name, token_hash, prefix) VALUES (%s, %s, %s, %s) "
        "RETURNING id, name, prefix, created_at",
        (user["id"], body.name.strip(), token_hash, prefix),
    )
    await conn.commit()   # usable the moment the client sees it (see db.get_conn)
    return {**row, "token": token}   # the only time the full token is shown


@app.delete("/api/tokens/{token_id}", status_code=204, dependencies=csrf)
async def revoke_token(token_id: str, conn=Depends(get_conn), user=Depends(current_web_user)):
    try:
        cur = await conn.execute(
            "UPDATE api_tokens SET revoked_at = now() WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
            (token_id, user["id"]),
        )
    except psycopg.errors.InvalidTextRepresentation:
        raise HTTPException(404, "Token not found.")
    if cur.rowcount == 0:
        raise HTTPException(404, "Token not found.")
    await conn.commit()   # revoked for real before we answer
    return Response(status_code=204)


@app.get("/api/mcp-config")
async def mcp_config(user=Depends(current_web_user)):
    """Paths for the Claude Desktop config snippet on the Settings page.
    Only meaningful while the API runs on your own computer."""
    return {
        "command": str(ROOT / ".venv" / "bin" / "python"),
        "script": str(ROOT / "mcp_server" / "dreamflix_mcp.py"),
    }


# ---------- live updates ----------

@app.get("/api/events")
async def events(request: Request):
    # Look the user up with a short-lived connection, so a tab left open
    # doesn't hold a database connection for hours.
    async with request.app.state.pool.connection() as conn:
        user = await lookup_user(conn, request)
    if user is None:
        raise HTTPException(401, "Please log in.")
    queue = broker.subscribe(user["id"])

    async def stream():
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                    yield sse(event)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keep-alive\n\n"   # stops proxies from closing an idle stream
        finally:
            broker.unsubscribe(user["id"], queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
    })


@app.get("/api/health")
async def health(conn=Depends(get_conn)):
    await conn.execute("SELECT 1")
    return {"ok": True}
