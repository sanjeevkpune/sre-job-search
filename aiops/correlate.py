#!/usr/bin/env python3
"""Alert correlation: turn an alert storm into a few incidents with a likely root cause (week 11).

Three rules, the core of what commercial AIOps tools call "event correlation":

  1. time       alerts that start within WINDOW of each other may be related
  2. topology   ...but only if their services are connected in the dependency graph
                (frontend -> orders -> catalog). Unconnected alerts at the same time are
                separate incidents.
  3. causality  in a group, the root-cause candidate is the firing service none of whose
                dependencies is firing (the deepest one). Its callers' alerts are symptoms.

    python3 aiops/correlate.py aiops/samples/alert-storm.json
    python3 aiops/correlate.py alerts.json --topology-from http://localhost:9090   # Tempo service graph

It suggests; it doesn't decide. The incident bot (week 7) can attach the suggestion to the
incident, and a human confirms it.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
WINDOW = timedelta(minutes=5)


@dataclass
class Alert:
    name: str
    service: str
    severity: str
    starts: datetime
    labels: dict

    @classmethod
    def from_am(cls, a: dict) -> Alert:
        lb = a["labels"]
        return cls(lb["alertname"], lb.get("service", "unknown"), lb.get("severity", "none"),
                   datetime.fromisoformat(a["startsAt"]), lb)


@dataclass
class Incident:
    alerts: list[Alert] = field(default_factory=list)
    root: str = ""
    reason: str = ""

    @property
    def services(self) -> set[str]:
        return {a.service for a in self.alerts}

    @property
    def started(self) -> datetime:
        return min(a.starts for a in self.alerts)


def load_topology(path: Path) -> dict[str, set[str]]:
    with open(path) as f:
        return {k: set(v or []) for k, v in yaml.safe_load(f)["depends_on"].items()}


def topology_from_prometheus(base: str) -> dict[str, set[str]]:
    """Edges from Tempo's metrics generator: traces_service_graph_request_total{client, server}."""
    q = "sum by (client, server) (rate(traces_service_graph_request_total[1h])) > 0"
    url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": q})
    with urllib.request.urlopen(url, timeout=15) as r:
        rows = json.load(r)["data"]["result"]
    graph: dict[str, set[str]] = {}
    for row in rows:
        c, s = row["metric"].get("client"), row["metric"].get("server")
        if c and s:
            graph.setdefault(c, set()).add(s)
            graph.setdefault(s, set())
    return graph


def reachable(graph: dict[str, set[str]], start: str) -> set[str]:
    """All services `start` depends on, directly or transitively."""
    seen, todo = set(), [start]
    while todo:
        for dep in graph.get(todo.pop(), ()):
            if dep not in seen:
                seen.add(dep)
                todo.append(dep)
    return seen


def related(graph: dict[str, set[str]], a: str, b: str) -> bool:
    return a == b or b in reachable(graph, a) or a in reachable(graph, b)


def correlate(alerts: list[Alert], graph: dict[str, set[str]], window: timedelta = WINDOW) -> list[Incident]:
    incidents: list[Incident] = []
    for alert in sorted(alerts, key=lambda a: a.starts):
        home = None
        for inc in incidents:
            last = max(a.starts for a in inc.alerts)
            if alert.starts - last <= window and any(related(graph, alert.service, s) for s in inc.services):
                home = inc
                break
        if home is None:
            home = Incident()
            incidents.append(home)
        home.alerts.append(alert)
    for inc in incidents:
        pick_root(inc, graph)
    return incidents


def pick_root(inc: Incident, graph: dict[str, set[str]]) -> None:
    firing = inc.services
    # deepest firing services: none of their (transitive) dependencies is also firing
    candidates = [s for s in firing if not (reachable(graph, s) & firing)]
    if not candidates:  # a cycle, or unknown services: fall back to the first alert
        first = min(inc.alerts, key=lambda a: a.starts)
        inc.root, inc.reason = first.service, "first alert (no topology match)"
        return
    first_seen = {s: min(a.starts for a in inc.alerts if a.service == s) for s in candidates}
    inc.root = min(candidates, key=lambda s: first_seen[s])
    callers = sorted(s for s in firing if s != inc.root)
    if callers:
        inc.reason = (f"{inc.root} is the deepest firing service; {', '.join(callers)} depend on it "
                      f"and alerted after it")
        if any(first_seen[inc.root] > a.starts for a in inc.alerts if a.service != inc.root):
            inc.reason += " (but a caller alerted first: check the timeline)"
    else:
        inc.reason = "only service alerting in this group"


def render(incidents: list[Incident], total: int) -> str:
    out = [f"{total} alerts -> {len(incidents)} incidents "
           f"({100 * (1 - len(incidents) / total):.0f}% fewer notifications)", ""]
    for i, inc in enumerate(incidents, 1):
        pages = sum(1 for a in inc.alerts if a.severity == "page")
        out.append(f"Incident {i}: started {inc.started:%H:%M}, {len(inc.alerts)} alerts ({pages} paging), "
                   f"likely root cause: {inc.root}")
        out.append(f"  why: {inc.reason}")
        for a in sorted(inc.alerts, key=lambda a: a.starts):
            tag = "ROOT " if a.service == inc.root else "     "
            out.append(f"  {tag}{a.starts:%H:%M:%S} {a.severity:<6} {a.name} ({a.service})")
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("alerts", help="JSON with an 'alerts' list (Alertmanager webhook shape)")
    ap.add_argument("--topology", default=str(HERE / "topology.yaml"))
    ap.add_argument("--topology-from", help="Prometheus URL with Tempo service-graph metrics")
    ap.add_argument("--window-min", type=float, default=5)
    args = ap.parse_args(argv)
    with open(args.alerts) as f:
        alerts = [Alert.from_am(a) for a in json.load(f)["alerts"]]
    graph = topology_from_prometheus(args.topology_from) if args.topology_from else load_topology(Path(args.topology))
    incidents = correlate(alerts, graph, timedelta(minutes=args.window_min))
    print(render(incidents, len(alerts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
