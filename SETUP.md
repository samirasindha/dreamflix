# DreamFlix: local setup

Step 1: database plus six playable seed clips.
Step 2: FastAPI backend with accounts, Next.js website (browse, search,
watch, watchlist). AI generation comes in step 3.

## First time, or after unzipping an update

Docker Desktop must be open (`open -a Docker`).

```
cd ~/Code/dreamflix
chmod +x setup.sh scripts/*.sh
./setup.sh
```

It starts Postgres in Docker (`dreamflix-db`, port 5434, so it doesn't clash
with `pagewise-db` on 5433), makes the clips if needed, applies migrations,
seeds the catalog, runs the 19 schema checks and 16 API tests, and installs
the frontend packages.

## Run the app

```
./scripts/dev.sh
```

Open http://localhost:3000. Ctrl+C stops both servers.

Look inside the database: `docker exec -it dreamflix-db psql -U dreamflix`

## How it fits together

```
browser -> Next.js (3000) -> /api and /media are passed to FastAPI (8000) -> Postgres (5434)
```

The browser only talks to Next.js, so the login cookie stays on one site and
no CORS setup is needed.

## Layout

- `db/migrations/` numbered SQL files, applied once each by `scripts/migrate.py`
- `seed/titles.json` starter catalog; `scripts/seed.py` loads it (safe to rerun)
- `scripts/make_clips.sh` generates clips with ffmpeg's fractal and Game of Life sources
- `scripts/check_db.py` schema rule checks
- `backend/app/` FastAPI: `main.py` routes, `auth.py` accounts and sessions, `db.py` connection pool
- `backend/tests/` API tests (`cd backend && ../.venv/bin/python -m pytest -q`)
- `frontend/` Next.js app: `app/` pages, `components/`, `lib/api.ts`
- `media/` clips and posters (not committed)

## Accounts and security

- Passwords hashed with argon2id. Only the hash is stored.
- Log-in sessions: a random token in an HttpOnly, SameSite=Lax cookie. The
  database stores only the token's SHA-256, and logging out deletes it.
- Every request that changes something must send the `X-DreamFlix: 1`
  header. Other sites can't add custom headers without CORS permission,
  which this API never gives, so forged requests fail (CSRF protection).
- Wrong password and unknown email get the same answer and take the same
  time, so the login form doesn't reveal who has an account.
- 8 failed log-ins for one email in 15 minutes blocks it for a while
  (kept in memory, so one server process only).
- `?next=` after login only goes to pages on this site.
- Set `COOKIE_SECURE=1` in `.env` once the site runs on HTTPS.

## Schema rules worth knowing

- A title is `ready` (has a video) or a `concept` (must have a prompt).
- `one_active_job_per_title`: only one queued or running generation job per
  title. This is what stops double charges.
- `idempotency_key` is unique: a retried click returns the original job.
- Workers will claim jobs with `FOR UPDATE SKIP LOCKED`, so two workers never
  take the same job.
