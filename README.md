# DreamFlix

[![CI](https://github.com/samirasindha/dreamflix/actions/workflows/ci.yml/badge.svg)](https://github.com/samirasindha/dreamflix/actions/workflows/ci.yml)

A small streaming site where some of the shows don't exist yet, and where an AI assistant can browse and manage your list right alongside you.

![DreamFlix demo: browsing, playing a clip, searching, then Claude adds two cozy titles to My list and they appear live](docs/dreamflix-demo.gif)

*In the demo I browse, play a clip and search, then ask Claude (through DreamFlix's MCP server) to find something cozy. The titles show up in My list on their own, with no reload.*

## What it is

DreamFlix looks like a normal streaming site: rows of short clips, search, a player, accounts and a watchlist. Two things make it different:

1. **Some tiles are "dreams."** They're concepts with a prompt ("a cat runs a tiny bakery in Paris") instead of a video. The plan is for a click to have an AI video model generate the clip. The database and job system for that are already built and tested; the generation itself is the next step (see [What's next](#whats-next)).
2. **AI agents can use it.** It ships an MCP server, so an assistant like Claude can search the catalog and change your list for you, with its own revocable token. Every open tab updates live when it does.

I built it as the full-stack project in my portfolio, next to two machine learning projects. The idea came from a project brief, and I know "AI Netflix" already exists at funded startups. The point here is the engineering underneath it.

## What I built

- **Website** (Next.js, React, TypeScript): home rows with a "Tonight's pick" video, search as you type, a title page with a player, My list, sign up and log in. Original look: late-night indigo, gold buttons, lilac for dreams.
- **API** (FastAPI, fully async): accounts, browsing, full-text search, watchlist, video streaming with seeking, personal API tokens, live updates.
- **Database** (PostgreSQL 16): users, sessions, titles, videos, watchlists, API tokens, and generation jobs, with numbered migrations.
- **MCP server** (Python MCP SDK): six tools (`search_titles`, `list_tags`, `get_title`, `get_watchlist`, `add_to_watchlist`, `remove_from_watchlist`). It's a thin client of the public API, so an assistant can only do what your account can.
- **Live updates**: Server-Sent Events push every list change to all of your open tabs, with a toast when it was your assistant.
- **Tests and CI**: 19 schema checks, 24 backend tests, 8 Playwright browser tests and a load test, all run by GitHub Actions on every push.

The six seed clips are generated with ffmpeg's built-in fractal and Game of Life sources, so there's nothing to license.

## How it works

```
browser    ->  Next.js (3000)  ->  /api and /media passed to FastAPI (8000)  ->  Postgres
assistant  ->  MCP server (stdio)  ->  FastAPI with a Bearer token
FastAPI    ->  every open tab of that user: Server-Sent Events at /api/events
```

The browser only ever talks to Next.js, which forwards `/api` and `/media` to FastAPI. That keeps the login cookie on one site, so there's no CORS setup to get wrong.

## The parts I'm proudest of

**One click never pays for two videos.** Generating a video will cost real money, so double charges can't be possible. Instead of trusting the app code, Postgres enforces it: a partial unique index allows only one queued or running job per title, and every click carries a unique key so a retried request gets the original job back. `check_db.py` fires two "generate" clicks at the same concept at the same instant from two connections and checks that exactly one job exists. A second check makes sure two workers grabbing jobs at once (with `FOR UPDATE SKIP LOCKED`) never take the same one.

**My own login, built carefully.** Passwords are hashed with argon2id. The session cookie is HttpOnly and SameSite=Lax, and the database stores only a SHA-256 of the session token, so a leaked database can't be used to log in. Every request that changes something needs a custom header, which other sites can't send, so forged requests fail. A wrong email and a wrong password get the same answer in the same time, so the form doesn't reveal who has an account, and repeated failures get rate limited.

**Agent access that stays in your control.** API tokens are shown once, stored hashed, and revocable from the Assistant page. A token can't create more tokens, and if a request sends a bad token, the API refuses it instead of falling back to your cookie. The Assistant page also generates the exact Claude Desktop config with your paths filled in.

**The load test found a deadlock.** My first backend used regular (sync) endpoints. At 50 simulated visitors it froze: every worker thread was waiting for a database connection, and every connection was held by a request that needed a free thread to finish. Requests hung for 30 seconds and then failed. I rewrote the backend to be fully async with psycopg's async pool, and moved the slow argon2 hashing onto a worker thread so it can't block everything else.

| Load test (one server process, small 2-core Linux machine) | Before | After |
|---|---|---|
| 50 visitors at once, 15 s | Froze: 30 s timeouts | ~400 to 500 requests/s, 0 errors |
| 200 visitors at once, 15 s | Not tried | 0 errors, but slower (one process maxes out the CPU) |

## Testing

| What | How many | What it proves |
|---|---|---|
| Schema checks (`scripts/check_db.py`) | 19 | The database itself enforces the rules: unique emails ignoring case, prompts on concepts, one active job per title, race-safe clicks and workers |
| Backend tests (`backend/tests/`) | 24 | Auth security (hashed passwords and tokens, logout really logs out, CSRF header, rate limit), private watchlists, search, video range requests, tokens, live events reaching only the right user, all six MCP tools against a running server |
| Browser tests (`e2e/`, Playwright) | 8 | A real browser signs up, watches and seeks a video, searches, manages the list, and sees an "assistant" change appear live; also a phone-sized layout |
| Load test (`scripts/load_test.py`) | 1 | Many visitors at once, with response times per endpoint |

The browser tests run against a production build on separate ports (`./scripts/e2e.sh`). I learned that the hard way: the Next.js dev server compiles each page the first time you visit it, and that was resetting forms halfway through a test.

CI caught a bug my Mac never showed. FastAPI saves a request's database changes after it has already sent the response, so on GitHub's slower machines a test sometimes used a brand-new API token a split second before it was saved, and got "unauthorized." I reproduced it by adding an artificial 0.3 second delay to the save step, then made every endpoint that creates a session or token save before it answers. The full test suite now passes even with that delay switched on. The same CI run then caught a timing problem in a browser test (it typed into the login page in the instant before the sign-up page replaced it). Now `E2E_CPU_THROTTLE=4 ./scripts/e2e.sh` runs the browser tests on a slowed-down CPU, so I can catch that kind of thing on my own laptop.

## Run it yourself

You need Docker, Python 3.12, Node 20+ and ffmpeg.

```
git clone https://github.com/samirasindha/dreamflix.git
cd dreamflix
./setup.sh          # database, clips, migrations, seed data, all tests
./scripts/dev.sh    # then open http://localhost:3000
```

To connect Claude Desktop, log in, open **Assistant**, make a token and follow the steps on that page. Then ask Claude to "find me something cozy on DreamFlix and add it to my list." [SETUP.md](SETUP.md) has the details.

## What's next

- **Real AI video.** Wire the "Dream it" button to a video model (fal.ai): a background worker, "Generating..." status over the same live-update channel, retries with backoff, per-user daily quotas, and a cost log per clip. The schema and its race tests are already in place.
- **More than one server process.** The live-update broker and login rate limiter live in memory. Moving them to Postgres LISTEN/NOTIFY or Redis would let it run on several processes and handle more visitors.
- **Deploy it** with HTTPS and secure cookies, and host the MCP server over HTTP so assistants can reach it without running anything locally.

## Q&A

**Why build your own login instead of using a service?**
Because this is my full-stack project and I wanted to show I understand what an auth service does for you: hashing, sessions, CSRF, enumeration, rate limits. In a real product I'd still think hard about using a provider.

**Why does the MCP server call the API instead of the database?**
So there's one set of rules. Whatever the API allows a user, the assistant gets exactly that, through the same checks and tests. It also means the live updates fire the same way whether a change came from the website or from Claude.

**Why Server-Sent Events and not WebSockets?**
Updates only go one way (server to browser), SSE works through the Next.js proxy as plain HTTP, and the browser reconnects automatically. WebSockets would have been more moving parts for no benefit here.

**How did you find the deadlock?**
I wrote the load test expecting to report a requests-per-second number. Instead the server stopped answering, and its log was full of connection pool timeouts. Working out why taught me more about FastAPI's thread pool than anything else in the project.

**What would you do differently?**
Start async from day one, and write the load test before the frontend. I'd also run browser tests against a production build from the start instead of finding out about the dev server's behaviour mid-test.

## Repo layout

```
backend/app/        FastAPI app: main.py (routes), auth.py, events.py (live updates), db.py
backend/tests/      API, token, live-update and MCP tests
mcp_server/         The MCP server for AI assistants
frontend/           Next.js site: app/ pages, components/, lib/api.ts
db/migrations/      Numbered SQL migrations
seed/, scripts/     Catalog, clip maker, migrate, seed, schema checks, dev/e2e runners, load test
e2e/                Playwright browser tests
docs/               Demo GIF
```

Built by Samira Sindha. [LinkedIn](https://www.linkedin.com/in/samirasindha/)
