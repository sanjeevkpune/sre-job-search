#!/usr/bin/env python3
"""Right-size container requests from what they actually used (week 10).

For each shop container, over a window (default 7 days):
  CPU request    = p95 of per-pod CPU usage  x headroom (1.2), at least a floor (10m)
  memory request = max of per-pod working set x headroom (1.3), at least a floor (32Mi)
  memory limit   = 2 x the new memory request (OOM protection without hoarding)
CPU limits stay unset (throttling hurts latency more than it saves; week 6).

Prints a table with the monthly saving at the week-9 unit prices and a Helm values
snippet you can paste into deploy/helm/sre-shop/values.yaml.

    python3 finops/rightsize.py --prometheus http://localhost:9090 --window 7d
    python3 finops/rightsize.py --sample finops/samples/usage-7d.json

Rules of thumb built in:
  - never recommend from less than 24 h of data (weekly peaks!);
  - memory uses max, not p95: running out of memory kills the pod, running out of CPU only slows it;
  - changes smaller than 10% are skipped (churn for nothing).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass

CPU_PRICE = 0.0291  # $/core-hour, same as shop-cost.yml
MEM_PRICE = 0.0039  # $/GiB-hour
HOURS = 730
MI = 2**20

QUERIES = {
    "cpu_p95": 'max by (container) (quantile_over_time(0.95, '
    'rate(container_cpu_usage_seconds_total{{namespace="shop",container=~"{c}"}}[5m])[{w}:5m]))',
    "mem_max": 'max by (container) (max_over_time('
    'container_memory_working_set_bytes{{namespace="shop",container=~"{c}"}}[{w}]))',
    "cpu_req": 'max by (container) (kube_pod_container_resource_requests{{namespace="shop",container=~"{c}",resource="cpu"}})',
    "mem_req": 'max by (container) (kube_pod_container_resource_requests{{namespace="shop",container=~"{c}",resource="memory"}})',
    "replicas": 'count by (container) (kube_pod_container_info{{namespace="shop",container=~"{c}"}})',
    "hours_of_data": 'min by (container) ((time() - container_start_time_seconds{{namespace="shop",container=~"{c}"}}) / 3600)',
}
CONTAINERS = "frontend|catalog|orders|incidentbot"


@dataclass
class Recommendation:
    container: str
    replicas: int
    cpu_now: float  # cores per pod
    cpu_new: float
    mem_now: float  # bytes per pod
    mem_new: float
    cpu_p95: float
    mem_max: float
    note: str = ""

    @property
    def monthly_saving(self) -> float:
        cpu = (self.cpu_now - self.cpu_new) * CPU_PRICE
        mem = (self.mem_now - self.mem_new) / 2**30 * MEM_PRICE
        return (cpu + mem) * HOURS * self.replicas


def round_cpu(cores: float, floor: float = 0.01) -> float:
    """Round up to the next 5m, never below the floor."""
    return max(floor, math.ceil(cores * 1000 / 5) * 5 / 1000)


def round_mem(b: float, floor: float = 32 * MI) -> float:
    """Round up to the next 16Mi, never below the floor."""
    return max(floor, math.ceil(b / (16 * MI)) * 16 * MI)


def recommend(
    name: str, cpu_p95: float, mem_max: float, cpu_now: float, mem_now: float, replicas: int,
    hours_of_data: float, cpu_headroom: float = 1.2, mem_headroom: float = 1.3,
) -> Recommendation:
    cpu_new = round_cpu(cpu_p95 * cpu_headroom)
    mem_new = round_mem(mem_max * mem_headroom)
    notes = []
    if hours_of_data < 24:
        notes.append(f"only {hours_of_data:.0f} h of data: keep current")
        cpu_new, mem_new = cpu_now, mem_now
    else:
        if cpu_now and abs(cpu_new - cpu_now) / cpu_now < 0.10:
            cpu_new = cpu_now
        if mem_now and abs(mem_new - mem_now) / mem_now < 0.10:
            mem_new = mem_now
        if cpu_new > cpu_now:
            notes.append("CPU request too low: raise (bursting, throttling risk)")
        if mem_new > mem_now:
            notes.append("memory request too low: raise (eviction/OOM risk)")
    return Recommendation(name, replicas, cpu_now, cpu_new, mem_now, mem_new, cpu_p95, mem_max, "; ".join(notes))


def prom(base: str, q: str) -> dict[str, float]:
    url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": q})
    with urllib.request.urlopen(url, timeout=30) as r:
        body = json.load(r)
    return {row["metric"].get("container", ""): float(row["value"][1]) for row in body["data"]["result"]}


def fetch(base: str, window: str) -> dict[str, dict[str, float]]:
    return {k: prom(base, q.format(c=CONTAINERS, w=window)) for k, q in QUERIES.items()}


def build(data: dict[str, dict[str, float]], **kw) -> list[Recommendation]:
    out = []
    for c in sorted(data["cpu_p95"]):
        out.append(recommend(
            c, data["cpu_p95"][c], data["mem_max"].get(c, 0.0),
            data["cpu_req"].get(c, 0.0), data["mem_req"].get(c, 0.0),
            int(data["replicas"].get(c, 1)), data["hours_of_data"].get(c, 0.0), **kw,
        ))
    return out


def m(cores: float) -> str:
    return f"{round(cores * 1000)}m"


def mi(b: float) -> str:
    return f"{round(b / MI)}Mi"


def render(recs: list[Recommendation], window: str) -> str:
    lines = [
        "| Container | Replicas | CPU p95 / request now -> new | Memory max / request now -> new | $/month saved | Note |",
        "|---|---:|---|---|---:|---|",
    ]
    for r in recs:
        lines.append(
            f"| {r.container} | {r.replicas} | {m(r.cpu_p95)} / {m(r.cpu_now)} -> **{m(r.cpu_new)}** "
            f"| {mi(r.mem_max)} / {mi(r.mem_now)} -> **{mi(r.mem_new)}** | {r.monthly_saving:+.2f} | {r.note} |"
        )
    total = sum(r.monthly_saving for r in recs)
    verdict = (f"saves **${total:.2f}/month**" if total >= 0
               else f"costs **${-total:.2f}/month more**: the raises buy reliability, the cuts pay for them")
    lines += ["", f"Window: {window}. Applying every recommendation {verdict}."]
    return "\n".join(lines)


def values_snippet(recs: list[Recommendation]) -> str:
    lines = ["services:"]
    for r in recs:
        lines += [
            f"  {r.container}:",
            "    resources:",
            f"      requests: {{ cpu: {m(r.cpu_new)}, memory: {mi(r.mem_new)} }}",
            f"      limits: {{ memory: {mi(2 * r.mem_new)} }}",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--prometheus")
    src.add_argument("--sample")
    ap.add_argument("--window", default="7d")
    ap.add_argument("--cpu-headroom", type=float, default=1.2)
    ap.add_argument("--mem-headroom", type=float, default=1.3)
    args = ap.parse_args(argv)
    if args.prometheus:
        data = fetch(args.prometheus, args.window)
    else:
        with open(args.sample) as f:
            data = json.load(f)
    recs = build(data, cpu_headroom=args.cpu_headroom, mem_headroom=args.mem_headroom)
    if not recs:
        print("No usage data. Is the shop running in namespace 'shop' and scraped by Prometheus?", file=sys.stderr)
        return 1
    print(render(recs, args.window))
    print("\nHelm values:\n\n```yaml\n" + values_snippet(recs) + "\n```")
    return 0


if __name__ == "__main__":
    sys.exit(main())
