#!/usr/bin/env python3
"""Cost per microservice, as a showback report (week 9 Saturday deliverable).

Reads the cost recording rules from deploy/helm/sre-shop/files/prometheus/shop-cost.yml,
either live from Prometheus or from a saved snapshot, and prints a Markdown report:
cost per service per hour and per month, share of the bill, request efficiency,
idle (reserved but unused) cost, and unit economics.

    python3 finops/showback.py --prometheus http://localhost:9090
    python3 finops/showback.py --sample finops/samples/prometheus-snapshot.json
    python3 finops/showback.py --prometheus http://localhost:9090 --save-snapshot snap.json

Stdlib only, so it runs anywhere Python does.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

HOURS_PER_MONTH = 730

# name in report -> PromQL. Every query returns one value per `service` label,
# except the scalar ones at the bottom.
QUERIES = {
    "cpu_usage": "service:cpu_usage:cores",
    "cpu_requests": "service:cpu_requests:cores",
    "mem_usage": "service:memory_usage:gib",
    "mem_requests": "service:memory_requests:gib",
    "allocated": "service:cost_allocated:usd_per_hour",
    "idle": "service:cost_idle:usd_per_hour",
    "total": "service:cost_total:usd_per_hour",
}
SCALARS = {
    "shared": "cost:shared_fixed:usd_per_hour",
    "per_1k_orders": "cost:usd_per_1k_orders:1h",
    "per_1m_requests": "cost:usd_per_1m_requests:1h",
    "nodes": "cost:node_capacity:usd_per_hour",
    "unallocated": "cost:cluster_unallocated:usd_per_hour",
    "orders_per_hour": 'sum(increase(orders_total{result="placed"}[1h]))',
}


@dataclass
class Service:
    name: str
    values: dict[str, float] = field(default_factory=dict)

    def get(self, key: str) -> float:
        return self.values.get(key, 0.0)

    @property
    def cpu_efficiency(self) -> float | None:
        req = self.get("cpu_requests")
        return self.get("cpu_usage") / req if req else None

    @property
    def mem_efficiency(self) -> float | None:
        req = self.get("mem_requests")
        return self.get("mem_usage") / req if req else None


def prom_query(base: str, promql: str, timeout: float = 10.0) -> list[dict]:
    url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": promql})
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        body = json.load(resp)
    if body.get("status") != "success":
        raise RuntimeError(f"query failed: {promql}: {body}")
    return body["data"]["result"]


def fetch_snapshot(base: str) -> dict:
    """Run every query once and keep the raw Prometheus results (same shape as the sample)."""
    return {name: prom_query(base, q) for name, q in {**QUERIES, **SCALARS}.items()}


def parse(snapshot: dict) -> tuple[dict[str, Service], dict[str, float]]:
    services: dict[str, Service] = {}
    for key in QUERIES:
        for row in snapshot.get(key, []):
            svc = row["metric"].get("service", "unknown")
            services.setdefault(svc, Service(svc)).values[key] = float(row["value"][1])
    scalars = {}
    for key in SCALARS:
        rows = snapshot.get(key, [])
        scalars[key] = float(rows[0]["value"][1]) if rows else float("nan")
    return services, scalars


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def money(x: float, digits: int = 2) -> str:
    return "n/a" if x != x else f"${x:,.{digits}f}"  # x != x is the NaN test


def recommendations(services: dict[str, Service]) -> list[str]:
    out = []
    for s in sorted(services.values(), key=lambda s: -s.get("idle")):
        eff = s.cpu_efficiency
        if eff is not None and eff < 0.3 and s.get("idle") > 0:
            out.append(
                f"**{s.name}** uses {pct(eff)} of its CPU request. Idle cost is "
                f"{money(s.get('idle') * HOURS_PER_MONTH)}/month. Right-size the request (week 10)."
            )
        if eff is not None and eff > 1.0:
            out.append(
                f"**{s.name}** uses {pct(eff)} of its CPU request: it bursts above what it reserved, so it is "
                "under-charged and at risk of CPU throttling. Raise the request."
            )
    return out


def render(services: dict[str, Service], scalars: dict[str, float], source: str) -> str:
    rows = sorted(services.values(), key=lambda s: -s.get("total"))
    total_hour = sum(s.get("total") for s in rows)
    alloc_hour = sum(s.get("allocated") for s in rows)
    lines = [
        "# Cost per microservice (showback)",
        "",
        f"Source: {source}. Prices and the allocation model are in "
        "`deploy/helm/sre-shop/files/prometheus/shop-cost.yml` (see docs/week-09/tutorials/kubernetes-cost-allocation.md).",
        "",
        "| Service | $/hour | $/month | Share | CPU used / requested | Memory used / requested | Idle $/month |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in rows:
        share = s.get("total") / total_hour if total_hour else 0
        lines.append(
            f"| {s.name} | {money(s.get('total'), 4)} | {money(s.get('total') * HOURS_PER_MONTH)} | {share:.0%} "
            f"| {s.get('cpu_usage'):.3f} / {s.get('cpu_requests'):.3f} cores ({pct(s.cpu_efficiency)}) "
            f"| {s.get('mem_usage'):.2f} / {s.get('mem_requests'):.2f} GiB ({pct(s.mem_efficiency)}) "
            f"| {money(s.get('idle') * HOURS_PER_MONTH)} |"
        )
    lines += [
        f"| **Total** | **{money(total_hour, 4)}** | **{money(total_hour * HOURS_PER_MONTH)}** | 100% | | "
        f"| **{money(sum(s.get('idle') for s in rows) * HOURS_PER_MONTH)}** |",
        "",
        f"Shared costs spread over the services above (EKS control plane, NAT): "
        f"{money(scalars['shared'], 3)}/hour = {money(scalars['shared'] * HOURS_PER_MONTH)}/month.",
        "",
    ]
    if scalars["nodes"] == scalars["nodes"]:  # Kubernetes only
        lines += [
            "## The whole cluster",
            "",
            "| Line | $/hour | $/month |",
            "|---|---:|---:|",
            f"| Worker nodes (capacity priced at the same unit prices) | {money(scalars['nodes'], 4)} "
            f"| {money(scalars['nodes'] * HOURS_PER_MONTH)} |",
            f"| of which allocated to shop services | {money(alloc_hour, 4)} | {money(alloc_hour * HOURS_PER_MONTH)} |",
            f"| of which system pods, monitoring and free capacity | {money(scalars['unallocated'], 4)} "
            f"| {money(scalars['unallocated'] * HOURS_PER_MONTH)} |",
            f"| Shared fixed (control plane, NAT) | {money(scalars['shared'], 4)} "
            f"| {money(scalars['shared'] * HOURS_PER_MONTH)} |",
            "",
            f"Shop services are allocated {alloc_hour / scalars['nodes']:.0%} of what the nodes cost. "
            "The rest is the platform and empty space: a cost to shrink in week 10, not to bill to a team.",
            "",
        ]
    lines += [
        "## Unit economics",
        "",
        f"- Orders in the last hour: {scalars['orders_per_hour']:.0f}",
        f"- Cost per 1,000 orders: {money(scalars['per_1k_orders'], 4)}",
        f"- Cost per 1 million requests: {money(scalars['per_1m_requests'], 4)}",
        "",
    ]
    recs = recommendations(services)
    if recs:
        lines += ["## What to look at first", ""] + [f"- {r}" for r in recs] + [""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--prometheus", help="Prometheus base URL, e.g. http://localhost:9090")
    src.add_argument("--sample", help="saved snapshot JSON (offline)")
    ap.add_argument("--save-snapshot", help="also write the raw query results here")
    ap.add_argument("--out", help="write the report here instead of stdout")
    args = ap.parse_args(argv)

    if args.prometheus:
        snapshot = fetch_snapshot(args.prometheus)
        source = f"live Prometheus at {args.prometheus}"
    else:
        with open(args.sample) as f:
            snapshot = json.load(f)
        source = f"snapshot {args.sample}"
    if args.save_snapshot:
        with open(args.save_snapshot, "w") as f:
            json.dump(snapshot, f, indent=1)

    services, scalars = parse(snapshot)
    if not services:
        print("No cost series found. Are the shop-cost rules loaded and has Prometheus evaluated them yet?",
              file=sys.stderr)
        return 1
    report = render(services, scalars, source)
    if args.out:
        with open(args.out, "w") as f:
            f.write(report)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
