"""Email + password accounts with server-side sessions.

- Passwords: argon2id (argon2-cffi defaults).
- Sessions: 32 random bytes in an HttpOnly, SameSite=Lax cookie. Only the
  SHA-256 of the token is stored.
- CSRF: every state-changing request must carry the X-DreamFlix header.
  A cross-site page can't add custom headers without a CORS preflight, and
  this API allows no cross-origin requests, so forged requests fail.
"""
import asyncio
import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response

from .db import COOKIE_SECURE, get_conn, one

COOKIE_NAME = "df_session"
SESSION_DAYS = 30
CSRF_HEADER = "x-dreamflix"

_hasher = PasswordHasher()
# Verified against when the email doesn't exist, so a wrong email takes as
# long as a wrong password and response time doesn't reveal which accounts exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def _verify(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


# argon2 is deliberately slow (~0.1 s of CPU), so it runs in a worker thread
# instead of blocking every other request on the event loop.
async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(stored_hash: str | None, password: str) -> bool:
    return await asyncio.to_thread(_verify, stored_hash, password)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def start_session(conn, response: Response, user_id) -> None:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    await conn.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at < now()", (user_id,))
    await conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
        (_token_hash(token), user_id, expires),
    )
    await conn.commit()   # saved before the browser gets the cookie (see db.get_conn)
    response.set_cookie(
        COOKIE_NAME, token,
        max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=COOKIE_SECURE, path="/",
    )


async def end_session(conn, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_token_hash(token),))
        await conn.commit()   # logged out for real before we answer
    response.delete_cookie(COOKIE_NAME, path="/")


API_TOKEN_PREFIX = "dfk_"


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None


async def lookup_user(conn, request: Request) -> dict | None:
    """Who is making this request? A personal API token (used by the MCP
    server) wins over the cookie; if a token is sent but is bad, we do NOT
    fall back to the cookie."""
    token = bearer_token(request)
    if token is not None:
        user = await one(
            conn,
            """UPDATE api_tokens t SET last_used_at = now()
               FROM users u
               WHERE t.token_hash = %s AND t.revoked_at IS NULL AND u.id = t.user_id
               RETURNING u.id, u.email, u.display_name""",
            (_token_hash(token),),
        )
        return {**user, "via": "token"} if user else None
    cookie = request.cookies.get(COOKIE_NAME)
    if not cookie:
        return None
    user = await one(
        conn,
        """SELECT u.id, u.email, u.display_name
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = %s AND s.expires_at > now()""",
        (_token_hash(cookie),),
    )
    return {**user, "via": "cookie"} if user else None


async def current_user_optional(request: Request, conn=Depends(get_conn)) -> dict | None:
    return await lookup_user(conn, request)


async def current_user(user=Depends(current_user_optional)) -> dict:
    if user is None:
        raise HTTPException(401, "Please log in.")
    return user


async def current_web_user(user=Depends(current_user)) -> dict:
    """Signed in through the website. Used for managing API tokens, so a
    leaked token can't be used to make more tokens."""
    if user["via"] != "cookie":
        raise HTTPException(403, "Manage API tokens from the website.")
    return user


def new_api_token() -> tuple[str, str, str]:
    """Returns (token to show once, hash to store, prefix for the UI)."""
    token = API_TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, _token_hash(token), token[:12]


async def require_csrf_header(request: Request) -> None:
    # Browsers never attach an Authorization header on their own, so
    # token-authenticated calls can't be forged cross-site; no header needed.
    if bearer_token(request) is not None:
        return
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "Missing X-DreamFlix header.")


class LoginLimiter:
    """At most `limit` failed log-ins per email per window. In memory, so it
    resets on restart and only covers one server process; fine for a
    portfolio deployment, would move to Postgres or Redis with more servers."""

    def __init__(self, limit: int = 8, window_seconds: int = 900):
        self.limit = limit
        self.window = window_seconds
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = Lock()

    def _trim(self, q: deque, now: float) -> None:
        while q and now - q[0] > self.window:
            q.popleft()

    def blocked(self, key: str) -> bool:
        with self._lock:
            q = self._fails[key]
            self._trim(q, time.monotonic())
            return len(q) >= self.limit

    def fail(self, key: str) -> None:
        with self._lock:
            self._fails[key].append(time.monotonic())

    def clear(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


login_limiter = LoginLimiter()
