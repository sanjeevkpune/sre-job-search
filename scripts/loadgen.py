#!/usr/bin/env python3
"""Steady synthetic traffic for the shop (standard library only).

    python3 scripts/loadgen.py --base http://localhost:8080 --rps 5 --duration 300

Traffic mix (roughly what a real shop sees):
    70% browse product list, 15% view one product, 10% place an order,
     5% junk (unknown product / bad input) so 4xx shows up on dashboards.
--duration 0 runs forever. Prints a summary line every 10 seconds.
"""
from __future__ import annotations

import argparse
import json
import random
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

PRODUCTS = ["p-100", "p-101", "p-102", "p-103", "p-104", "p-105"]


def call(base: str, timeout: float) -> tuple[str, int]:
    r = random.random()
    if r < 0.70:
        name, req = "list", urllib.request.Request(f"{base}/api/products")
    elif r < 0.85:
        name, req = "get", urllib.request.Request(f"{base}/api/products/{random.choice(PRODUCTS)}")
    elif r < 0.95:
        body = json.dumps({"items": [{"product_id": random.choice(PRODUCTS), "quantity": 1}]}).encode()
        name, req = "order", urllib.request.Request(f"{base}/api/orders", data=body, headers={"content-type": "application/json"})
    else:
        name, req = "junk", urllib.request.Request(f"{base}/api/products/nope-{random.randint(1, 9)}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return name, resp.status
    except urllib.error.HTTPError as exc:
        return name, exc.code
    except Exception:
        return name, 0  # timeout / connection error


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8080")
    ap.add_argument("--rps", type=float, default=5.0)
    ap.add_argument("--duration", type=int, default=60, help="seconds; 0 = forever")
    ap.add_argument("--timeout", type=float, default=5.0)
    args = ap.parse_args()

    stats: Counter = Counter()
    lock = threading.Lock()
    stop = time.time() + args.duration if args.duration else float("inf")

    def worker():
        name, status = call(args.base, args.timeout)
        with lock:
            stats[f"{name}:{status}"] += 1

    last = time.time()
    while time.time() < stop:
        threading.Thread(target=worker, daemon=True).start()
        time.sleep(random.expovariate(args.rps))  # Poisson arrivals, like real users
        if time.time() - last >= 10:
            with lock:
                total = sum(stats.values())
                errors = sum(v for k, v in stats.items() if k.endswith((":0",)) or k.split(":")[1].startswith("5"))
                print(f"{time.strftime('%H:%M:%S')} total={total} errors={errors} {dict(sorted(stats.items()))}", flush=True)
            last = time.time()


if __name__ == "__main__":
    main()
