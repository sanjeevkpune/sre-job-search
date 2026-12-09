#!/usr/bin/env python3
"""sre-ops MCP server: give an AI assistant (Claude Code, Claude Desktop, any MCP client) safe,
read-mostly access to the lab's operational data (week 12 capstone).

The Model Context Protocol (MCP) is a standard way for an LLM app to call tools and read
resources from a server you control. Instead of pasting `kubectl` output into a chat, the assistant
calls `service_health("orders")` and gets the same five checks the triage bot uses.

Tools (all read-only except add_incident_note, which a client asks you to approve):
  search_runbooks   BM25 search over runbooks, KB, playbook, postmortems, troubleshooting
  get_runbook       one runbook by alert name
  list_alerts       firing alerts from Alertmanager
  service_health    up / error ratio / p95 / restarts / circuit breaker for one service
  triage_alerts     the triage bot on the currently firing alerts
  prom_query        an instant PromQL query, with guardrails (length, range, no admin APIs)
  cost_by_service   monthly cost per service from the week-9 cost model
  error_budget      SLO budget arithmetic (allowed downtime, remaining, time to exhaustion)
  list_incidents    open incidents from the incident bot
  add_incident_note write a note to an incident's timeline (the only write)
Resource:
  runbook://{name}  a runbook as a resource the client can attach

Run:
  python3 capstone/mcp_server.py                      # stdio, what Claude Code / Desktop start
  claude mcp add sre-ops -e PROM_URL=http://localhost:9090 -- python3 capstone/mcp_server.py
  OPS_OFFLINE=1 python3 capstone/mcp_server.py        # sample data, no lab needed

Config (env): PROM_URL, ALERTMANAGER_URL, INCIDENTBOT_URL. Unset or OPS_OFFLINE=1 -> samples.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "capstone"))
sys.path.insert(0, str(ROOT / "slo"))

import budget  # noqa: E402
import ragbot  # noqa: E402
import triage as tri  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.types import ToolAnnotations  # noqa: E402

SAMPLES = ROOT / "capstone" / "samples"
MAX_QUERY = 500
MAX_RANGE_HOURS = 24
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


def cfg(name: str) -> str | None:
    if os.environ.get("OPS_OFFLINE") == "1":
        return None
    return os.environ.get(name) or None


def get_json(url: str, timeout: float = 10.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def sample_payload() -> dict:
    return json.loads((SAMPLES / "alertmanager-webhook.json").read_text())


def sample_evidence() -> dict:
    return json.loads((SAMPLES / "evidence.json").read_text())


# ------------------------------------------------------------------ guardrails
RANGE = re.compile(r"\[(\d+)([smhdwy])(?::[^\]]*)?\]")
HOURS = {"s": 1 / 3600, "m": 1 / 60, "h": 1, "d": 24, "w": 168, "y": 8760}


def check_promql(q: str) -> str | None:
    """Why a query is refused, or None. The assistant gets the reason and can fix the query."""
    if not q.strip():
        return "empty query"
    if len(q) > MAX_QUERY:
        return f"query longer than {MAX_QUERY} characters"
    for n, unit in RANGE.findall(q):
        if int(n) * HOURS[unit] > MAX_RANGE_HOURS:
            return f"range [{n}{unit}] is over {MAX_RANGE_HOURS}h: use a recording rule or a shorter range"
    if re.search(r'__name__\s*=~\s*"\.[*+]"', q):
        return "selects every series in Prometheus"
    return None


# ------------------------------------------------------------------ server
mcp = MCPServer(
    "sre-ops",
    instructions=(
        "Operational data for the sre-shop lab (frontend, orders, catalog, postgres, incidentbot). "
        "Start an investigation with list_alerts or triage_alerts, check services with service_health, "
        "and look up what to do with search_runbooks. Quote runbook steps exactly; do not invent "
        "commands. Only add_incident_note writes, and only to the incident timeline."
    ),
)


@mcp.tool(annotations=READ)
def search_runbooks(query: str, k: int = 5) -> list[dict]:
    """Search runbooks, KB articles, the incident playbook, postmortems and troubleshooting guides.
    Returns the best sections with a ref (file#section) and an excerpt. Use the words on-call would
    type: an alert name, an error message, a symptom."""
    k = max(1, min(k, 10))
    return [{"ref": c.ref, "title": c.title, "section": c.heading, "score": s, "excerpt": c.text[:600]}
            for s, c in ragbot.index().search(query, k)]


@mcp.tool(annotations=READ)
def get_runbook(alertname: str) -> str:
    """The full runbook for an alert, e.g. ShopServiceDown. Lists the available names if not found."""
    if not re.fullmatch(r"[A-Za-z0-9]+", alertname):
        return "alertname must be letters and digits only, e.g. ShopServiceDown"
    path = ROOT / "runbooks" / f"{alertname}.md"
    if not path.exists():
        names = sorted(p.stem for p in (ROOT / "runbooks").glob("*.md") if p.stem not in ("README", "_template"))
        return f"No runbook named {alertname}. Available: {', '.join(names)}"
    return path.read_text()


@mcp.resource("runbook://{alertname}", mime_type="text/markdown")
def runbook_resource(alertname: str) -> str:
    """A runbook as a resource."""
    return get_runbook(alertname)


@mcp.tool(annotations=READ)
def list_alerts(service: str = "") -> list[dict]:
    """Firing alerts (name, service, severity, since, summary). Optionally only one service."""
    am = cfg("ALERTMANAGER_URL")
    if am:
        raw = get_json(f"{am.rstrip('/')}/api/v2/alerts?active=true&silenced=false&inhibited=false")
    else:
        raw = sample_payload()["alerts"]
    out = [{"alertname": a["labels"].get("alertname"), "service": a["labels"].get("service", ""),
            "severity": a["labels"].get("severity", ""), "since": a.get("startsAt"),
            "summary": a.get("annotations", {}).get("summary", "")} for a in raw]
    return [a for a in out if not service or a["service"] == service]


@mcp.tool(annotations=READ)
def service_health(service: str) -> dict:
    """Five checks for one service: up, error_ratio, p95_s, restarts_1h, breaker. Each value comes
    with what it means and whether it is out of range."""
    prom = cfg("PROM_URL")
    values = tri.prom_evidence(prom, [service])[service] if prom else sample_evidence().get(service, {})
    if not values:
        return {"service": service, "error": "unknown service or no data"}
    return {"service": service, "source": "prometheus" if prom else "sample",
            "checks": {c: {"value": values.get(c), "meaning": tri.CHECKS[c][1], "bad": tri.is_bad(c, values.get(c))}
                       for c in tri.CHECKS}}


@mcp.tool(annotations=READ)
def triage_alerts() -> str:
    """Run the triage bot on the firing alerts: incidents, likely root cause, evidence, recent
    changes and the runbook's first steps, as Markdown."""
    am, prom = cfg("ALERTMANAGER_URL"), cfg("PROM_URL")
    if am:
        alerts = get_json(f"{am.rstrip('/')}/api/v2/alerts?active=true&silenced=false&inhibited=false")
        payload = {"alerts": [{**a, "status": "firing"} for a in alerts]}
        results = tri.triage(payload, prom=prom, use_git=True)
    else:
        changes = tri.load_changes(SAMPLES / "changes.json")
        results = tri.triage(sample_payload(), evidence=sample_evidence(), changes=changes)
    if not results:
        return "No firing alerts."
    return "\n\n".join(tri.render(t) for t in results)


@mcp.tool(annotations=READ)
def prom_query(query: str) -> dict:
    """Instant PromQL query against the lab Prometheus. Ranges over 24h and very long queries are
    refused. Prefer recording rules: service:http_errors:ratio_rate5m,
    service:http_request_duration_seconds:p95_5m, service:cost_total:usd_per_month."""
    why = check_promql(query)
    if why:
        return {"error": f"refused: {why}"}
    prom = cfg("PROM_URL")
    if not prom:
        return {"error": "PROM_URL is not set (offline mode). Use service_health for sample data."}
    data = get_json(f"{prom.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": query}))
    rows = data.get("data", {}).get("result", [])
    return {"result": [{"labels": r.get("metric", {}), "value": r.get("value", [None, None])[1]} for r in rows[:50]],
            "truncated": len(rows) > 50}


@mcp.tool(annotations=READ)
def cost_by_service() -> dict:
    """Monthly cost per service in USD from the week-9 cost model (usage + share of idle)."""
    prom = cfg("PROM_URL")
    if prom:
        data = get_json(f"{prom.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode(
            {"query": "sum by (service) (service:cost_total:usd_per_month)"}))
        rows = {r["metric"].get("service", "?"): round(float(r["value"][1]), 2) for r in data["data"]["result"]}
        return {"source": "prometheus", "usd_per_month": rows}
    snap = json.loads((ROOT / "finops" / "samples" / "prometheus-snapshot.json").read_text())
    # the snapshot holds service:cost_total:usd_per_hour as "total"; a month is 730 hours
    rows = {r["metric"]["service"]: round(float(r["value"][1]) * 730, 2) for r in snap["total"]}
    return {"source": "sample (finops/samples/prometheus-snapshot.json)", "usd_per_month": rows}


@mcp.tool(annotations=READ)
def error_budget(objective_pct: float, bad_events: int, total_events: int, burn_rate: float = 1.0,
                 window_days: int = 30) -> dict:
    """SLO arithmetic: allowed downtime for the objective, budget remaining given bad/total events,
    and hours until the budget is gone at a burn rate."""
    return {
        "allowed_downtime_minutes": round(budget.allowed_downtime_minutes(objective_pct, window_days), 1),
        "budget_remaining_pct": round(budget.budget_remaining(objective_pct, bad_events, total_events) * 100, 1),
        "hours_to_exhaustion": round(budget.hours_to_exhaustion(burn_rate, window_days), 1),
    }


@mcp.tool(annotations=READ)
def list_incidents(status: str = "open") -> list[dict]:
    """Incidents from the incident bot: open (default), triggered, acknowledged, mitigated, resolved."""
    bot = cfg("INCIDENTBOT_URL")
    if not bot:
        return [{"error": "INCIDENTBOT_URL is not set (offline mode)"}]
    rows = get_json(f"{bot.rstrip('/')}/incidents?" + urllib.parse.urlencode({"status": status}))
    keep = ("id", "ref", "title", "severity", "status", "service", "commander", "started_at")
    return [{k: r.get(k) for k in keep} for r in rows[:20]]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
def add_incident_note(incident_id: int, text: str) -> str:
    """Add a note to an incident's timeline, signed 'ai-assistant'. Use it to record findings,
    never to change status: humans acknowledge, mitigate and resolve."""
    bot = cfg("INCIDENTBOT_URL")
    if not bot:
        return "INCIDENTBOT_URL is not set (offline mode): nothing written"
    body = json.dumps({"by": "ai-assistant", "kind": "note", "text": text[:2000]}).encode()
    req = urllib.request.Request(f"{bot.rstrip('/')}/incidents/{int(incident_id)}/notes", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10):
        pass
    return f"note added to incident {incident_id}"


if __name__ == "__main__":
    mcp.run()  # stdio transport
