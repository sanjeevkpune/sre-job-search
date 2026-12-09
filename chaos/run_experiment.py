#!/usr/bin/env python3
"""Chaos experiment runner for the sre-shop (standard library + PyYAML).

An experiment is a scientific test, not "break things and see":

  1. STEADY STATE   send probe traffic, measure success ratio and latency (baseline)
  2. HYPOTHESIS     "while catalog is down, browsing still works and checkout fails fast"
  3. INJECT         turn the fault on (fault API, docker, kubectl, any shell command)
  4. OBSERVE        keep probing; abort and roll back early if users are hurt too much
  5. ROLL BACK      always, even on Ctrl-C or a crash in the runner
  6. VERIFY         recovery phase: does the system return to steady state by itself?
  7. REPORT         markdown report in chaos/reports/ with the verdict per hypothesis check

    python3 chaos/run_experiment.py chaos/experiments/catalog-errors.yaml
    python3 chaos/run_experiment.py chaos/experiments/catalog-errors.yaml --dry-run

Experiment file format: see chaos/experiments/README.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shlex
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PHASES = ("baseline", "inject", "recovery")


# --------------------------------------------------------------------------- probing
@dataclass
class Sample:
    phase: str
    probe: str
    t: float
    status: int
    latency_ms: float
    ok: bool
    stale: bool = False


def http_probe(probe: dict, timeout: float) -> tuple[int, float, bool]:
    """One request. Returns (status, latency_ms, served_stale). Status 0 = no response."""
    data = json.dumps(probe["json"]).encode() if "json" in probe else None
    req = urllib.request.Request(probe["url"], data=data, method=probe.get("method", "GET"),
                                 headers={"content-type": "application/json"} if data else {})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            status, stale = resp.status, resp.headers.get("x-served-stale") == "true"
    except urllib.error.HTTPError as exc:
        status, stale = exc.code, False
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        status, stale = 0, False
    return status, (time.perf_counter() - start) * 1000, stale


class Prober:
    """Sends each probe at `rps` in the background and records samples tagged with the phase."""

    def __init__(self, probes: list[dict], rps: float, timeout: float, send=http_probe):
        self.probes, self.rps, self.timeout, self.send = probes, rps, timeout, send
        self.samples: list[Sample] = []
        self.phase = "baseline"
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []

    def _loop(self, probe: dict) -> None:
        interval = 1.0 / self.rps
        while not self._stop.is_set():
            started, phase = time.monotonic(), self.phase
            status, latency, stale = self.send(probe, self.timeout)
            ok = status in probe.get("ok_status", [200])
            with self._lock:
                self.samples.append(Sample(phase, probe["name"], time.time(), status, latency, ok, stale))
            self._stop.wait(max(0.0, interval - (time.monotonic() - started)))

    def start(self) -> None:
        for p in self.probes:
            t = threading.Thread(target=self._loop, args=(p,), daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=self.timeout + 1)

    def recent(self, probe: str, seconds: float) -> list[Sample]:
        cutoff = time.time() - seconds
        with self._lock:
            return [s for s in self.samples if s.probe == probe and s.t >= cutoff and s.phase == "inject"]


# --------------------------------------------------------------------------- statistics
@dataclass
class Stats:
    count: int = 0
    success: float = 1.0
    p50_ms: float = 0.0
    p95_ms: float = 0.0
    stale: int = 0
    statuses: dict = field(default_factory=dict)


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


def summarize(samples: list[Sample]) -> Stats:
    if not samples:
        return Stats()
    lat = [s.latency_ms for s in samples]
    statuses: dict[str, int] = {}
    for s in samples:
        statuses[str(s.status or "no response")] = statuses.get(str(s.status or "no response"), 0) + 1
    return Stats(
        count=len(samples),
        success=sum(s.ok for s in samples) / len(samples),
        p50_ms=percentile(lat, 50),
        p95_ms=percentile(lat, 95),
        stale=sum(s.stale for s in samples),
        statuses=dict(sorted(statuses.items())),
    )


def stats_by(samples: list[Sample]) -> dict[str, dict[str, Stats]]:
    """{phase: {probe: Stats}}"""
    out: dict[str, dict[str, Stats]] = {}
    for phase in PHASES:
        probes = sorted({s.probe for s in samples})
        out[phase] = {p: summarize([s for s in samples if s.phase == phase and s.probe == p]) for p in probes}
    return out


# --------------------------------------------------------------------------- hypothesis
@dataclass
class Check:
    phase: str
    probe: str
    metric: str
    limit: float
    actual: float
    passed: bool

    def describe(self) -> str:
        names = {"success_min": ("success", ">=", "{:.1%}"), "p95_ms_max": ("p95", "<=", "{:.0f} ms"),
                 "stale_min": ("stale responses", ">=", "{:.0f}")}
        label, op, fmt = names[self.metric]
        return f"{self.probe} {label} {op} {fmt.format(self.limit)} (actual {fmt.format(self.actual)})"


def evaluate(hypothesis: dict, stats: dict[str, dict[str, Stats]]) -> list[Check]:
    """hypothesis: {phase: {probe: {success_min: 0.99, p95_ms_max: 300, stale_min: 1}}}"""
    checks = []
    for phase, probes in (hypothesis or {}).items():
        for probe, limits in probes.items():
            st = stats.get(phase, {}).get(probe, Stats())
            for metric, limit in limits.items():
                if metric == "success_min":
                    actual, passed = st.success, st.success >= limit
                elif metric == "p95_ms_max":
                    actual, passed = st.p95_ms, st.p95_ms <= limit
                elif metric == "stale_min":
                    actual, passed = st.stale, st.stale >= limit
                else:
                    raise ValueError(f"unknown hypothesis metric {metric!r}")
                checks.append(Check(phase, probe, metric, limit, actual, passed and st.count > 0))
    return checks


def should_abort(rule: dict | None, recent: list[Sample]) -> bool:
    """abort_if: {probe: browse, success_below: 0.5, window_s: 5} - stop hurting users."""
    if not rule or len(recent) < 3:
        return False
    return sum(s.ok for s in recent) / len(recent) < rule["success_below"]


# --------------------------------------------------------------------------- actions
def run_action(action: dict, dry_run: bool, log: list[str]) -> None:
    """type: fault  -> PUT/DELETE {target}/admin/faults (week-4 fault API)
       type: shell  -> run a command (docker stop, kubectl apply, aws fis start-experiment ...)"""
    kind = action["type"]
    if kind == "fault":
        method = "DELETE" if action.get("clear") else "PUT"
        desc = f"{method} {action['target']}/admin/faults {json.dumps(action.get('body', {}))}"
        log.append(f"{time.strftime('%H:%M:%S')} {desc}")
        if dry_run:
            return
        data = None if method == "DELETE" else json.dumps(action.get("body", {})).encode()
        req = urllib.request.Request(f"{action['target']}/admin/faults", data=data, method=method, headers={
            "x-admin-token": action.get("token", "drill-token"), "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read()
    elif kind == "shell":
        log.append(f"{time.strftime('%H:%M:%S')} $ {action['cmd']}")
        if not dry_run:
            subprocess.run(shlex.split(action["cmd"]), check=True, timeout=action.get("timeout", 60))
    elif kind == "sleep":
        log.append(f"{time.strftime('%H:%M:%S')} sleep {action['seconds']}s")
        if not dry_run:
            time.sleep(action["seconds"])
    else:
        raise ValueError(f"unknown action type {kind!r}")


# --------------------------------------------------------------------------- report
def render_report(exp: dict, stats: dict, checks: list[Check], log: list[str], aborted: bool,
                  started: dt.datetime, finished: dt.datetime) -> str:
    verdict = "ABORTED" if aborted else ("PASSED" if checks and all(c.passed for c in checks) else "FAILED")
    lines = [
        f"# Chaos experiment report: {exp['name']}",
        "",
        "| | |", "|---|---|",
        f"| **Verdict** | **{verdict}** |",
        f"| **Run** | {started:%Y-%m-%d %H:%M:%S} → {finished:%H:%M:%S} ({(finished - started).seconds} s) |",
        f"| **Environment** | {exp.get('environment', 'local docker compose')} |",
        f"| **Blast radius** | {exp.get('blast_radius', 'not stated')} |",
        "",
        "## Hypothesis",
        "",
        exp.get("hypothesis", "").strip(),
        "",
        "## Method",
        "",
        f"Baseline {exp['durations']['baseline_s']} s → inject {exp['durations']['inject_s']} s → "
        f"recovery {exp['durations']['recovery_s']} s, probing each endpoint at {exp.get('rps', 5)} req/s.",
        "",
        "```",
        *log,
        "```",
        "",
        "## Results",
        "",
        "| Phase | Probe | Requests | Success | p50 | p95 | Stale | Status codes |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for phase in PHASES:
        for probe, st in stats.get(phase, {}).items():
            codes = ", ".join(f"{k}×{v}" for k, v in st.statuses.items())
            lines.append(f"| {phase} | {probe} | {st.count} | {st.success:.1%} | {st.p50_ms:.0f} ms | "
                         f"{st.p95_ms:.0f} ms | {st.stale} | {codes} |")
    lines += ["", "## Hypothesis checks", ""]
    for c in checks:
        lines.append(f"- [{'x' if c.passed else ' '}] **{c.phase}**: {c.describe()}")
    if aborted:
        lines += ["", "> The abort condition fired: the fault was rolled back early to protect users."]
    lines += [
        "",
        "## Observations",
        "",
        *[f"- {o}" for o in exp.get("observe", ["What did the dashboards, alerts and traces show?"])],
        "",
        "## Follow-up actions",
        "",
        "| Action | Owner | Ticket |",
        "|---|---|---|",
        "| _fill in_ | | |",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- main
def run(exp: dict, dry_run: bool = False, out_dir: Path | None = None, send=http_probe) -> tuple[str, bool]:
    d = exp["durations"]
    log: list[str] = []
    prober = Prober(exp["probes"], exp.get("rps", 5), exp.get("timeout_s", 5), send=send)
    started = dt.datetime.now()
    aborted, injected = False, False
    if not dry_run:
        prober.start()
    try:
        print(f"[1/3] baseline {d['baseline_s']} s")
        if not dry_run:
            time.sleep(d["baseline_s"])
        base = stats_by(prober.samples)["baseline"]
        for name, st in base.items():
            if not dry_run and st.success < exp.get("steady_state_min", 0.95):
                raise SystemExit(f"steady state not met for {name} ({st.success:.1%}): fix the system first")
        print("[2/3] inject")
        prober.phase = "inject"
        for action in exp["inject"]:
            run_action(action, dry_run, log)
        injected = True
        deadline = time.monotonic() + d["inject_s"]
        rule = exp.get("abort_if")
        while not dry_run and time.monotonic() < deadline:
            time.sleep(1)
            if rule and should_abort(rule, prober.recent(rule["probe"], rule.get("window_s", 5))):
                print("!! abort condition met, rolling back")
                log.append(f"{time.strftime('%H:%M:%S')} ABORT: {rule['probe']} success < {rule['success_below']}")
                aborted = True
                break
    finally:
        if injected or not dry_run:
            for action in exp.get("rollback", []):
                try:
                    run_action(action, dry_run, log)
                except Exception as exc:  # keep rolling back the rest
                    log.append(f"rollback step failed: {exc}")
                    print(f"!! rollback step failed: {exc} - CHECK MANUALLY", file=sys.stderr)
    print(f"[3/3] recovery {d['recovery_s']} s")
    prober.phase = "recovery"
    if not dry_run:
        time.sleep(d["recovery_s"])
        prober.stop()
    finished = dt.datetime.now()
    stats = stats_by(prober.samples)
    checks = evaluate(exp.get("hypothesis_checks"), stats)
    report = render_report(exp, stats, checks, log, aborted, started, finished)
    passed = not aborted and bool(checks) and all(c.passed for c in checks)
    if out_dir and not dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{started:%Y-%m-%d-%H%M}-{exp['name']}.md"
        path.write_text(report)
        print(f"report: {path}")
    return report, passed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiment", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="print the plan, send nothing")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "reports")
    args = ap.parse_args()
    exp = yaml.safe_load(args.experiment.read_text())
    report, passed = run(exp, args.dry_run, args.out)
    if args.dry_run:
        print(report)
    print("PASSED" if passed else "FAILED / ABORTED")
    return 0 if passed or args.dry_run else 1


if __name__ == "__main__":
    sys.exit(main())
