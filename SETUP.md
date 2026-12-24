# DreamFlix: local setup

Step 1: database plus six playable seed clips.
Step 2: FastAPI backend with accounts, Next.js website (browse, search,
watch, watchlist).
Step 4: MCP server for AI assistants, live updates, Playwright browser
tests, load test, GitHub Actions CI. (Step 3, AI generation, comes later.)

## First time, or after unzipping an update

Docker Desktop must be open (`open -a Docker`).

```
cd ~/Code/dreamflix
chmod +x setup.sh scripts/*.sh
./setup.sh
```

It starts Postgres in Docker (`dreamflix-db`, port 5434, so it doesn't clash
with `pagewise-db` on 5433), makes the clips if needed, applies migrations,
seeds the catalog, runs the 19 schema checks and 24 backend tests, installs
the frontend packages, and downloads the browser Playwright uses.

## Run the app

```
./scripts/dev.sh
```

Open http://localhost:3000. Ctrl+C stops both servers.

Look inside the database: `docker exec -it dreamflix-db psql -U dreamflix`

## Tests

- `./scripts/e2e.sh` browser tests. Builds the site and runs its own copy on
  ports 8100/3100, so it works whether or not dev.sh is running.
  Add `--headed --slowmo 300` to watch the browser click through.
  `E2E_CPU_THROTTLE=4 ./scripts/e2e.sh` slows the browser's CPU 4x, like CI's slower machines.
- `cd backend && ../.venv/bin/python -m pytest -q` API, MCP and live-update tests.
- `.venv/bin/python scripts/check_db.py` schema rules.
- `.venv/bin/python scripts/load_test.py` load test (app must be running);
  saves a report in `results/`.
- GitHub Actions runs all of these on every push (`.github/workflows/ci.yml`).

## Connect an AI assistant (MCP)

1. Run the app and log in. Open **Assistant** in the header.
2. Make a token. The page shows the exact Claude Desktop config with your
   paths and token filled in.
3. In Claude Desktop: Settings, Developer, Edit Config, paste, restart.
4. Ask: "Find me something cozy on DreamFlix and add it to my list." Any
   open DreamFlix tab updates live and shows a toast.

Tools: `search_titles`, `list_tags`, `get_title`, `get_watchlist`,
`add_to_watchlist`, `remove_from_watchlist`. The MCP server
(`mcp_server/dreamflix_mcp.py`) only calls the public REST API with your
token, so it can do exactly what your account can and nothing more.
`DEMO.md` has a shot list for recording the demo.

## How it fits together

```
browser   -> Next.js (3000) -> /api and /media passed to FastAPI (8000) -> Postgres (5434)
assistant -> MCP server (stdio) -> FastAPI with a Bearer token
FastAPI   -> open browser tabs: Server-Sent Events at /api/events
```

The browser only talks to Next.js, so the login cookie stays on one site and
no CORS setup is needed. The backend is fully async (psycopg async pool).

## Layout

- `db/migrations/` numbered SQL files, applied once each by `scripts/migrate.py`
- `seed/titles.json` starter catalog; `scripts/seed.py` loads it (safe to rerun)
- `scripts/make_clips.sh` generates clips with ffmpeg's fractal and Game of Life sources
- `scripts/check_db.py` schema rule checks
- `backend/app/` FastAPI: `main.py` routes, `auth.py` accounts and sessions, `db.py` connection pool
- `backend/app/events.py` live updates (in-memory broker + SSE)
- `backend/tests/` API, token, live-update and MCP tests
- `mcp_server/dreamflix_mcp.py` MCP server
- `e2e/` Playwright browser tests
- `scripts/load_test.py` load test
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
- API tokens (`dfk_...`) are shown once, stored as SHA-256, revocable, can't
  create more tokens, and a bad token never falls back to the cookie.
- Token requests skip the CSRF header: browsers never add an Authorization
  header by themselves, so they can't be forged cross-site.
- Login limiter and live-update broker live in memory, so they cover one
  server process. With more processes they'd move to Postgres or Redis.

## Load test findings

- The first version (sync endpoints, sync connection pool) deadlocked under
  50 visitors: every worker thread waited for a pooled connection while the
  connections were held by requests that needed a free thread to finish.
  Requests hung until the 30 s pool timeout. Fixed by making the backend
  fully async; argon2 hashing runs in a worker thread so it doesn't block.
- After the fix (2-core cloud machine, one server process): 50 visitors,
  about 400 to 500 requests per second, 0 errors. At 200 visitors still 0
  errors, but response times climb because one process is CPU-bound
  (argon2 signups dominate). Next step would be more server processes.

## Schema rules worth knowing

- A title is `ready` (has a video) or a `concept` (must have a prompt).
- `one_active_job_per_title`: only one queued or running generation job per
  title. This is what stops double charges.
- `idempotency_key` is unique: a retried click returns the original job.
- Workers will claim jobs with `FOR UPDATE SKIP LOCKED`, so two workers never
  take the same job.
