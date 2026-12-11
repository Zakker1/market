"""A small load test for the read paths people hit most: home, catalog, search, a listing, the bot parser.

No extra tools: httpx with asyncio. Run against a running server (not the test database):
    .venv\\Scripts\\python scripts\\load_test.py --url http://127.0.0.1:8010 --users 50 --seconds 30
Prints requests per second, latency percentiles and errors per endpoint. Rate limits (SMS, chat) are not
touched: only anonymous reads are sent.
"""
from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import time
from collections import defaultdict

import httpx

QUERIES = ["iphone", "айфон", "ноутбук lenovo", "диван", "ps5", "телевизор samsung", "шины"]
BOT = ["Куплю 15 ноутбуков ThinkPad до 2,7 млн в Алматы", "PS5 сатып аламын 270 000 дейін", "Ищу iPhone 15 Pro до 470 000"]


async def user(client: httpx.AsyncClient, until: float, ids: list[str], stats: dict) -> None:
    while time.perf_counter() < until:
        name, method, url, body = random.choice([
            ("home", "GET", "/", None),
            ("catalog", "GET", "/catalog", None),
            ("search_api", "GET", f"/api/v1/search?q={random.choice(QUERIES)}", None),
            ("search_page", "GET", f"/catalog?q={random.choice(QUERIES)}", None),
            ("listing", "GET", f"/listing/{random.choice(ids)}", None),
            ("listing_api", "GET", f"/api/v1/listings/{random.choice(ids)}", None),
            ("bot_parse", "POST", "/api/v1/bot/parse", {"text": random.choice(BOT)}),
        ])
        start = time.perf_counter()
        try:
            r = await client.request(method, url, json=body)
            ok = r.status_code < 400
        except httpx.HTTPError:
            ok = False
        stats[name].append((time.perf_counter() - start) * 1000 if ok else None)


def pct(values: list[float], p: float) -> float:
    return statistics.quantiles(values, n=100)[int(p) - 1] if len(values) > 1 else (values[0] if values else 0)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8010")
    ap.add_argument("--users", type=int, default=30)
    ap.add_argument("--seconds", type=int, default=20)
    args = ap.parse_args()
    async with httpx.AsyncClient(base_url=args.url, timeout=30,
                                 limits=httpx.Limits(max_connections=args.users)) as client:
        ids = [x["id"] for x in (await client.get("/api/v1/search")).json()][:50]
        stats: dict[str, list] = defaultdict(list)
        until = time.perf_counter() + args.seconds
        started = time.perf_counter()
        await asyncio.gather(*(user(client, until, ids, stats) for _ in range(args.users)))
        took = time.perf_counter() - started
    total = sum(len(v) for v in stats.values())
    errors = sum(1 for v in stats.values() for x in v if x is None)
    print(f"{args.users} users, {took:.0f} s: {total} requests, {total / took:.1f} req/s, errors {errors}")
    print(f"{'endpoint':12} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'err':>5}")
    for name, values in sorted(stats.items()):
        ok = [x for x in values if x is not None]
        print(f"{name:12} {len(values):>6} {pct(ok, 50):>8.0f} {pct(ok, 95):>8.0f} {pct(ok, 99):>8.0f} "
              f"{len(values) - len(ok):>5}")


if __name__ == "__main__":
    asyncio.run(main())
