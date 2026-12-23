from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from .auth import (
    current_user, current_user_optional, end_session, hash_password,
    login_limiter, require_csrf_header, start_session, verify_password,
)
from .db import MEDIA_DIR, get_conn, make_pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = make_pool()
    app.state.pool.open(wait=True)
    yield
    app.state.pool.close()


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


def watchlist_ids(conn, user) -> set:
    if user is None:
        return set()
    rows = conn.execute("SELECT title_id FROM watchlist_items WHERE user_id = %s", (user["id"],))
    return {r["title_id"] for r in rows}


def get_title_row(conn, slug: str) -> dict:
    row = conn.execute(
        f"SELECT {TITLE_COLUMNS}, t.prompt, v.duration_seconds AS video_seconds, v.width, v.height "
        "FROM titles t LEFT JOIN videos v ON v.title_id = t.id WHERE t.slug = %s",
        (slug,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Title not found.")
    return row


# ---------- auth ----------

@app.post("/api/auth/signup", status_code=201, dependencies=csrf)
def signup(body: SignupIn, response: Response, conn=Depends(get_conn)) -> UserOut:
    try:
        with conn.transaction():
            user = conn.execute(
                "INSERT INTO users (email, password_hash, display_name) VALUES (%s, %s, %s) "
                "RETURNING id, email, display_name",
                (body.email.strip(), hash_password(body.password), (body.display_name or "").strip() or None),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "An account with that email already exists.")
    start_session(conn, response, user["id"])
    return UserOut(email=user["email"], display_name=user["display_name"])


@app.post("/api/auth/login", dependencies=csrf)
def login(body: LoginIn, response: Response, conn=Depends(get_conn)) -> UserOut:
    key = body.email.strip().lower()
    if login_limiter.blocked(key):
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    user = conn.execute(
        "SELECT id, email, display_name, password_hash FROM users WHERE lower(email) = %s", (key,)
    ).fetchone()
    if not verify_password(user["password_hash"] if user else None, body.password):
        login_limiter.fail(key)
        raise HTTPException(401, "Email or password is incorrect.")
    login_limiter.clear(key)
    start_session(conn, response, user["id"])
    return UserOut(email=user["email"], display_name=user["display_name"])


@app.post("/api/auth/logout", status_code=204, dependencies=csrf)
def logout(request: Request, response: Response, conn=Depends(get_conn)):
    end_session(conn, request, response)
    response.status_code = 204
    return response


@app.get("/api/auth/me")
def me(user=Depends(current_user)) -> UserOut:
    return UserOut(email=user["email"], display_name=user["display_name"])


# ---------- browsing ----------

ROW_TAGS = ["cozy", "calm", "abstract", "animals", "life", "ambient", "adventure", "retro", "robots"]


@app.get("/api/home")
def home(conn=Depends(get_conn), user=Depends(current_user_optional)):
    rows = conn.execute(
        f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id ORDER BY t.name"
    ).fetchall()
    wl = watchlist_ids(conn, user)
    items = [title_out(r, wl) for r in rows]
    by_slug = {i["slug"]: i for i in items}

    sections = []
    if user is not None and wl:
        mine = conn.execute(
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
def search(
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
    rows = conn.execute(
        f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id "
        f"WHERE {' AND '.join(where)} ORDER BY {rank}t.name LIMIT 50",
        params,
    ).fetchall()
    wl = watchlist_ids(conn, user)
    return {"results": [title_out(r, wl) for r in rows]}


@app.get("/api/titles/{slug}")
def title_detail(slug: str, conn=Depends(get_conn), user=Depends(current_user_optional)):
    row = get_title_row(conn, slug)
    wl = watchlist_ids(conn, user)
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
    similar = conn.execute(
        f"SELECT {TITLE_COLUMNS} FROM titles t LEFT JOIN videos v ON v.title_id = t.id "
        "WHERE t.slug <> %s AND t.tags && %s "
        "ORDER BY cardinality(ARRAY(SELECT unnest(t.tags) INTERSECT SELECT unnest(%s::text[]))) DESC, t.name "
        "LIMIT 6",
        (slug, row["tags"], row["tags"]),
    ).fetchall()
    out["more_like_this"] = [title_out(r, wl) for r in similar]
    return out


# ---------- watchlist ----------

@app.get("/api/watchlist")
def get_watchlist(conn=Depends(get_conn), user=Depends(current_user)):
    rows = conn.execute(
        f"SELECT {TITLE_COLUMNS} FROM watchlist_items w JOIN titles t ON t.id = w.title_id "
        "LEFT JOIN videos v ON v.title_id = t.id WHERE w.user_id = %s ORDER BY w.added_at DESC",
        (user["id"],),
    ).fetchall()
    ids = {r["id"] for r in rows}
    return {"titles": [title_out(r, ids) for r in rows]}


@app.put("/api/watchlist/{slug}", status_code=204, dependencies=csrf)
def add_to_watchlist(slug: str, conn=Depends(get_conn), user=Depends(current_user)):
    row = get_title_row(conn, slug)
    conn.execute(
        "INSERT INTO watchlist_items (user_id, title_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (user["id"], row["id"]),
    )
    return Response(status_code=204)


@app.delete("/api/watchlist/{slug}", status_code=204, dependencies=csrf)
def remove_from_watchlist(slug: str, conn=Depends(get_conn), user=Depends(current_user)):
    row = get_title_row(conn, slug)
    conn.execute("DELETE FROM watchlist_items WHERE user_id = %s AND title_id = %s", (user["id"], row["id"]))
    return Response(status_code=204)


@app.get("/api/health")
def health(conn=Depends(get_conn)):
    conn.execute("SELECT 1")
    return {"ok": True}
