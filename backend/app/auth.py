"""Email + password accounts with server-side sessions.

- Passwords: argon2id (argon2-cffi defaults).
- Sessions: 32 random bytes in an HttpOnly, SameSite=Lax cookie. Only the
  SHA-256 of the token is stored.
- CSRF: every state-changing request must carry the X-DreamFlix header.
  A cross-site page can't add custom headers without a CORS preflight, and
  this API allows no cross-origin requests, so forged requests fail.
"""
import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response

from .db import COOKIE_SECURE, get_conn

COOKIE_NAME = "df_session"
SESSION_DAYS = 30
CSRF_HEADER = "x-dreamflix"

_hasher = PasswordHasher()
# Verified against when the email doesn't exist, so a wrong email takes as
# long as a wrong password and response time doesn't reveal which accounts exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(conn, response: Response, user_id) -> None:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    conn.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at < now()", (user_id,))
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
        (_token_hash(token), user_id, expires),
    )
    response.set_cookie(
        COOKIE_NAME, token,
        max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=COOKIE_SECURE, path="/",
    )


def end_session(conn, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_token_hash(token),))
    response.delete_cookie(COOKIE_NAME, path="/")


def current_user_optional(request: Request, conn=Depends(get_conn)) -> dict | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    return conn.execute(
        """SELECT u.id, u.email, u.display_name
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = %s AND s.expires_at > now()""",
        (_token_hash(token),),
    ).fetchone()


def current_user(user=Depends(current_user_optional)) -> dict:
    if user is None:
        raise HTTPException(401, "Please log in.")
    return user


def require_csrf_header(request: Request) -> None:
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
