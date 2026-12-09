#!/usr/bin/env python3
"""Triage bot: from an Alertmanager webhook to a first triage note in seconds (week 12 capstone).

What a good on-call engineer does in the first five minutes, done by a script before the human
has opened their laptop:

  1. group     correlate the firing alerts into incidents (time + topology, aiops/correlate.py)
  2. root      pick the likely root-cause service (deepest firing dependency)
  3. evidence  run the same PromQL every time for the root and its callers: up, error ratio,
               p95, restarts, circuit breakers (from Prometheus, or a saved snapshot)
  4. changes   anything deployed to those services in the 2 hours before the first alert
               (a change file, or `git log` of deploy/ and k8s/ in this repo)
  5. runbook   the runbook for the root alert: its Triage and Mitigate steps, or the best RAG hit
  6. note      a Markdown triage note: what we know, what we suspect, what to do first

    python3 capstone/triage.py capstone/samples/alertmanager-webhook.json \\
        --evidence capstone/samples/evidence.json --changes capstone/samples/changes.json
    python3 capstone/triage.py payload.json --prom http://localhost:9090 --changes-from-git
    python3 capstone/triage.py payload.json ... --post http://localhost:8090      # note -> incident bot
    python3 capstone/triage.py payload.json ... --summary [--live]                # + LLM summary
    python3 capstone/triage.py serve --port 8095 --prom http://localhost:9090     # Alertmanager receiver

It never acts on the system. It reads, writes a note, and leaves the decision to a human.
Steps 1-6 are deterministic and free; the LLM summary is optional and dry-run by default.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "aiops"))
sys.path.insert(0, str(ROOT / "capstone"))

import correlate as corr  # noqa: E402
import ragbot  # noqa: E402
from llm import ask  # noqa: E402

CHANGE_WINDOW = timedelta(hours=2)
NOTE_LIMIT = 2000  # the incident bot's note field limit

# name -> (PromQL with {svc}, how to read it). is_bad() says when a value is out of range.
CHECKS: dict[str, tuple[str, str]] = {
    "up": ('min(up{{job="{svc}"}})', "1 = scraped, 0 = down"),
    "error_ratio": ('service:http_errors:ratio_rate5m{{service="{svc}"}}', "share of 5xx, last 5 min"),
    "p95_s": ('service:http_request_duration_seconds:p95_5m{{service="{svc}"}}', "p95 latency, seconds"),
    "restarts_1h": ('sum(increase(kube_pod_container_status_restarts_total{{namespace="shop",container="{svc}"}}[1h]))',
                    "container restarts, last hour"),
    "breaker": ('max(circuit_breaker_state{{service="{svc}"}})', "worst circuit breaker: 0 closed, 1 half-open, 2 open"),
}


def is_bad(check: str, v: float | None) -> bool:
    if v is None:
        return False
    return {"up": v < 1, "error_ratio": v > 0.05, "p95_s": v > 0.5,
            "restarts_1h": v >= 1, "breaker": v >= 2}.get(check, False)


@dataclass
class Change:
    at: datetime
    what: str
    service: str = "all"
    by: str = ""


@dataclass
class Triage:
    incident: corr.Incident
    evidence: dict[str, dict[str, float | None]] = field(default_factory=dict)
    changes: list[Change] = field(default_factory=list)
    runbook: str = ""
    runbook_steps: list[str] = field(default_factory=list)
    severity: str = ""


# ------------------------------------------------------------------ inputs
def firing_alerts(payload: dict) -> list[corr.Alert]:
    return [corr.Alert.from_am(a) for a in payload.get("alerts", []) if a.get("status", "firing") == "firing"]


def prom_evidence(base: str, services: list[str], at: datetime | None = None) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    for svc in services:
        out[svc] = {}
        for name, (q, _) in CHECKS.items():
            params = {"query": q.format(svc=svc)}
            if at:
                params["time"] = at.isoformat()
            url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode(params)
            try:
                with urllib.request.urlopen(url, timeout=10) as r:
                    rows = json.load(r)["data"]["result"]
                out[svc][name] = float(rows[0]["value"][1]) if rows else None
            except (OSError, ValueError, KeyError, IndexError):
                out[svc][name] = None
    return out


def load_changes(path: Path) -> list[Change]:
    rows = json.loads(path.read_text())
    return [Change(datetime.fromisoformat(r["at"]), r["what"], r.get("service", "all"), r.get("by", ""))
            for r in rows]


def git_changes(since: datetime, until: datetime) -> list[Change]:
    """Commits to deploy/ or k8s/ in the window. In GitOps, that *is* the change log."""
    fmt = "%cI%x09%an%x09%s"
    cmd = ["git", "-C", str(ROOT), "log", f"--since={since.isoformat()}", f"--until={until.isoformat()}",
           f"--format={fmt}", "--", "deploy", "k8s"]
    try:
        lines = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []
    changes = []
    for line in lines:
        at, by, subject = line.split("\t", 2)
        svc = next((s for s in ("frontend", "orders", "catalog", "incidentbot") if s in subject.lower()), "all")
        changes.append(Change(datetime.fromisoformat(at), subject, svc, by))
    return changes


def runbook_for(alertname: str, service: str) -> tuple[str, list[str]]:
    path = ROOT / "runbooks" / f"{alertname}.md"
    if path.exists():
        chunks = ragbot.split_markdown(str(path.relative_to(ROOT)), path.read_text())
        picked = [c for c in chunks if c.heading.lower() in ("triage", "mitigate")]
        steps = []
        for c in picked:
            steps += [f"{c.heading}: {ln.strip()[2:] if ln.strip().startswith('- ') else ln.strip()}"
                      for ln in c.text.splitlines() if re.match(r"^\s*(\d+\.|-)\s", ln)][:4]
        return str(path.relative_to(ROOT)), steps
    hits = ragbot.index().search(f"{alertname} {service}", 1)
    if hits:
        c = hits[0][1]
        return c.ref, [ln.strip() for ln in c.text.splitlines() if ln.strip()][:4]
    return "", []


def suggest_severity(inc: corr.Incident, ev: dict[str, dict[str, float | None]]) -> str:
    """Mirror of the incident policy (week 7): user-facing + paging = SEV2, checkout down = SEV1."""
    pages = [a for a in inc.alerts if a.severity == "page"]
    front = ev.get("frontend", {})
    if any(a.name == "SLOErrorBudgetBurn" for a in pages) and (front.get("error_ratio") or 0) > 0.5:
        return "SEV1"
    if pages:
        return "SEV2"
    return "SEV3"


# ------------------------------------------------------------------ the work
def triage(payload: dict, *, evidence: dict | None = None, prom: str | None = None,
           changes: list[Change] | None = None, use_git: bool = False) -> list[Triage]:
    alerts = firing_alerts(payload)
    graph = corr.load_topology(ROOT / "aiops" / "topology.yaml")
    out = []
    for inc in corr.correlate(alerts, graph):
        services = [inc.root] + sorted(s for s in inc.services if s != inc.root)
        if evidence is not None:
            ev = {s: evidence.get(s, {}) for s in services}
        elif prom:
            ev = prom_evidence(prom, services, inc.started)
        else:
            ev = {}
        start = inc.started
        pool = list(changes or [])
        if use_git:
            pool += git_changes(start - CHANGE_WINDOW, start)
        recent = sorted((c for c in pool if start - CHANGE_WINDOW <= c.at <= start
                         and (c.service in inc.services or c.service == "all")), key=lambda c: c.at)
        root_alert = min((a for a in inc.alerts if a.service == inc.root), key=lambda a: a.starts)
        rb, steps = runbook_for(root_alert.name, inc.root)
        t = Triage(inc, ev, recent, rb, steps)
        t.severity = suggest_severity(inc, ev)
        out.append(t)
    return out


def fmt(v: float | None, check: str) -> str:
    if v is None:
        return "n/a"
    if check == "error_ratio":
        return f"{v:.0%}"
    if check == "p95_s":
        return f"{v * 1000:.0f} ms"
    if check == "breaker":
        return {0: "closed", 1: "half-open", 2: "open"}.get(int(v), f"{v:g}")
    return f"{v:g}"


def render(t: Triage, compact: bool = False) -> str:
    inc = t.incident
    names = sorted({f"{a.name}({a.service})" for a in inc.alerts})
    lines = [f"## Triage: {inc.root} ({t.severity} suggested)", "",
             f"**First alert:** {inc.started:%Y-%m-%d %H:%M %Z}  **Alerts:** {len(inc.alerts)}: {', '.join(names)}",
             f"**Likely root cause:** {inc.root}. {inc.reason}.", ""]
    if t.evidence:
        bad = [f"{s} {c}={fmt(v, c)}" for s, checks in t.evidence.items() for c, v in checks.items() if is_bad(c, v)]
        lines.append("**Evidence:** " + ("; ".join(bad) if bad else "no check is out of range (check the alert itself)"))
        if not compact:
            lines += ["", "| Service | " + " | ".join(CHECKS) + " |", "|---" * (len(CHECKS) + 1) + "|"]
            for s, checks in t.evidence.items():
                cells = [("**" + fmt(checks.get(c), c) + "**") if is_bad(c, checks.get(c)) else fmt(checks.get(c), c)
                         for c in CHECKS]
                lines.append(f"| {s} | " + " | ".join(cells) + " |")
    lines.append("")
    if t.changes:
        lines.append("**Changes in the 2 h before:** " + "; ".join(
            f"{c.at:%H:%M} {c.service}: {c.what}" + (f" ({c.by})" if c.by else "") for c in t.changes))
        if any(c.service == inc.root for c in t.changes):
            lines.append(f"Suspect the latest change to {inc.root} first: rolling it back is the fastest mitigation.")
    else:
        lines.append("**Changes in the 2 h before:** none found.")
    lines += ["", f"**Runbook:** `{t.runbook or 'none found'}`"]
    lines += [f"- {s}" for s in t.runbook_steps]
    lines += ["", "_Triage bot: suggestions from alerts, metrics and the change log. A human decides._"]
    text = "\n".join(lines)
    return text[: NOTE_LIMIT - 20] + "\n[...]" if compact and len(text) > NOTE_LIMIT else text


SUMMARY_SYSTEM = """You turn an automated triage note into a 4-line update for the incident channel:
1) what users see, 2) likely cause and the evidence for it, 3) the next action and who should take it,
4) what we don't know yet. Use only facts in the note. Say "suspected", not "confirmed", for causes.
No blame, no speculation beyond the note, no commands that change anything."""


def summary(note: str, live: bool = False) -> str:
    res = ask(SUMMARY_SYSTEM, note, effort="low", max_tokens=1000, live=live)
    return res.text if not res.dry_run else f"(dry run: {len(note)} chars would be sent; add --live)"


def post_note(bot: str, note: str, service: str) -> str:
    """Attach the note to the open incident for this service in the incident bot (week 7)."""
    with urllib.request.urlopen(f"{bot.rstrip('/')}/incidents?status=open", timeout=10) as r:
        open_incs = json.load(r)
    match = next((i for i in open_incs if i.get("service") == service), open_incs[0] if open_incs else None)
    if not match:
        return "no open incident to attach the note to"
    body = json.dumps({"by": "triage-bot", "kind": "note", "text": note[:NOTE_LIMIT]}).encode()
    req = urllib.request.Request(f"{bot.rstrip('/')}/incidents/{match['id']}/notes", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10):
        pass
    return f"note added to incident {match.get('ref', match['id'])}"


# ------------------------------------------------------------------ receiver
def serve(port: int, prom: str | None, bot: str | None) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 (http.server API)
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            notes = []
            for t in triage(payload, prom=prom, use_git=True):
                note = render(t, compact=True)
                notes.append(note)
                print(note, flush=True)
                if bot:
                    try:
                        print(post_note(bot, note, t.incident.root), flush=True)
                    except OSError as e:
                        print(f"could not reach the incident bot: {e}", flush=True)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"incidents": len(notes)}).encode())

    print(f"triage bot listening on :{port} (Alertmanager webhook_configs url: http://<host>:{port}/)")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["serve"]:
        sp = argparse.ArgumentParser(prog="triage.py serve")
        sp.add_argument("--port", type=int, default=8095)
        sp.add_argument("--prom")
        sp.add_argument("--post", metavar="INCIDENTBOT_URL")
        a = sp.parse_args(argv[1:])
        serve(a.port, a.prom, a.post)
        return 0
    ap = argparse.ArgumentParser(description="Triage an Alertmanager webhook payload")
    ap.add_argument("payload", type=Path)
    ap.add_argument("--evidence", type=Path, help="saved evidence JSON instead of --prom")
    ap.add_argument("--prom", help="Prometheus base URL, e.g. http://localhost:9090")
    ap.add_argument("--changes", type=Path, help="change log JSON [{at, service, what, by}]")
    ap.add_argument("--changes-from-git", action="store_true", help="commits to deploy/ and k8s/")
    ap.add_argument("--post", metavar="INCIDENTBOT_URL", help="attach the note to the open incident")
    ap.add_argument("--summary", action="store_true", help="add an LLM channel update (dry run unless --live)")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)

    payload = json.loads(a.payload.read_text())
    ev = json.loads(a.evidence.read_text()) if a.evidence else None
    changes = load_changes(a.changes) if a.changes else []
    results = triage(payload, evidence=ev, prom=a.prom, changes=changes, use_git=a.changes_from_git)
    for t in results:
        note = render(t)
        print(note + "\n")
        if a.summary:
            print("### Channel update (LLM draft, review before posting)\n" + summary(note, a.live) + "\n")
        if a.post:
            print(post_note(a.post, render(t, compact=True), t.incident.root) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
