"""Load test: many simulated visitors browsing at once.

Each visitor loops: open the home page, search, open a title, and (for
signed-in visitors) check and change their list. Reports requests per
second and response times per endpoint.

    .venv/bin/python scripts/load_test.py                 # 50 visitors, 20 s
    .venv/bin/python scripts/load_test.py --users 200 --seconds 30
    .venv/bin/python scripts/load_test.py --url http://localhost:3000   # through Next.js

Writes a markdown summary to results/load-<timestamp>.md.
"""
import argparse
import asyncio
import os
import random
import statistics
import time
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx
import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SEARCHES = ["cat", "cozy", "spiral", "tria", "rain", "robot", "boat", "life", "zzz"]
H = {"X-DreamFlix": "1"}


async def visitor(base: str, stop_at: float, signed_in: bool, slugs: list[str], stats: dict, errors: dict):
    async with httpx.AsyncClient(base_url=base, timeout=10) as c:
        if signed_in:
            t0 = time.perf_counter()
            try:
                r = await c.post("/api/auth/signup", headers=H, json={
                    "email": f"load-{uuid.uuid4().hex[:10]}@example.com", "password": "load test password"})
                ok = r.status_code == 201
            except httpx.HTTPError:
                ok = False
            stats["POST /api/auth/signup"].append(time.perf_counter() - t0)
            if not ok:
                errors["POST /api/auth/signup"] += 1
                return

        async def hit(name, method, path, **kw):
            t0 = time.perf_counter()
            try:
                r = await c.request(method, path, **kw)
                ok = r.status_code < 400
            except httpx.HTTPError:
                ok = False
            stats[name].append(time.perf_counter() - t0)
            if not ok:
                errors[name] += 1

        while time.monotonic() < stop_at:
            await hit("GET /api/home", "GET", "/api/home")
            await hit("GET /api/titles?q=", "GET", "/api/titles", params={"q": random.choice(SEARCHES)})
            slug = random.choice(slugs)
            await hit("GET /api/titles/{slug}", "GET", f"/api/titles/{slug}")
            if signed_in:
                await hit("PUT /api/watchlist/{slug}", "PUT", f"/api/watchlist/{slug}", headers=H)
                await hit("GET /api/watchlist", "GET", "/api/watchlist")
                await hit("DELETE /api/watchlist/{slug}", "DELETE", f"/api/watchlist/{slug}", headers=H)


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    k = min(len(values) - 1, max(0, round(p / 100 * (len(values) - 1))))
    return values[k] * 1000


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--signed-in-share", type=float, default=0.3)
    args = ap.parse_args()

    async with httpx.AsyncClient(base_url=args.url) as c:
        slugs = [t["slug"] for t in (await c.get("/api/titles")).json()["results"]]

    stats: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    n_signed = int(args.users * args.signed_in_share)
    print(f"{args.users} visitors ({n_signed} signed in) for {args.seconds}s against {args.url} ...")
    start = time.monotonic()
    stop_at = start + args.seconds
    await asyncio.gather(*[
        visitor(args.url, stop_at, i < n_signed, slugs, stats, errors) for i in range(args.users)
    ])
    elapsed = time.monotonic() - start

    total = sum(len(v) for v in stats.values())
    total_err = sum(errors.values())
    lines = [
        f"# Load test, {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- Target: {args.url}",
        f"- Visitors: {args.users} at once ({n_signed} signed in), {args.seconds} s",
        f"- Requests: {total} ({total / elapsed:.0f} per second), errors: {total_err} "
        f"({100 * total_err / max(total, 1):.2f}%)",
        "",
        "| Endpoint | Requests | p50 ms | p95 ms | p99 ms | Errors |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in sorted(stats):
        v = stats[name]
        lines.append(f"| {name} | {len(v)} | {pct(v, 50):.0f} | {pct(v, 95):.0f} | {pct(v, 99):.0f} | {errors[name]} |")
    all_times = [x for v in stats.values() for x in v]
    lines.append(f"| **All** | {total} | {pct(all_times, 50):.0f} | {pct(all_times, 95):.0f} | "
                 f"{pct(all_times, 99):.0f} | {total_err} |")
    report = "\n".join(lines)
    print("\n" + report)

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    path = out / f"load-{datetime.now():%Y%m%d-%H%M%S}.md"
    path.write_text(report + "\n")
    print(f"\nSaved {path.relative_to(ROOT)}")

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("DELETE FROM users WHERE email LIKE 'load-%%@example.com'")


if __name__ == "__main__":
    asyncio.run(main())
