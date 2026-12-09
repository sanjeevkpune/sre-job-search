#!/usr/bin/env python3
"""Support ticket analytics: the numbers an operating model is managed by.

Reads a ticket CSV (support/tickets/generate_tickets.py format, or your own export with the same
columns) and writes a markdown report:

  1. volume and trends (month, channel, priority)
  2. SLA attainment per priority, business hours and on-hold aware (support/sla.py)
  3. resolution times, first-contact resolution, escalation and reopen rates
  4. Pareto of categories: the few that make most of the work
  5. automation candidates (toil): repetitive, procedural, high-effort-in-total
  6. shift-left candidates: tickets resolved at L2/L3 although a KB article exists
  7. backlog: open tickets and their age

    python3 support/tickets/analyze_tickets.py support/data/tickets.csv --out support/reports/ticket-analysis.md
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sla import SLA, elapsed_minutes  # noqa: E402

PRIORITIES = ("P1", "P2", "P3", "P4")


def parse(path: Path) -> list[dict]:
    rows = []
    with path.open() as f:
        for r in csv.DictReader(f):
            for k in ("opened_at", "first_response_at", "resolved_at", "on_hold_start", "on_hold_end"):
                r[k] = datetime.fromisoformat(r[k]) if r.get(k) else None
            r["handle_minutes"] = int(r["handle_minutes"])
            rows.append(r)
    return rows


def pauses(r: dict) -> list:
    return [(r["on_hold_start"], r["on_hold_end"])] if r["on_hold_start"] else []


def sla_used(r: dict, kind: str, now: datetime) -> float:
    cal = SLA[r["priority"]][0]
    end = r["first_response_at"] if kind == "response" else (r["resolved_at"] or now)
    return elapsed_minutes(r["opened_at"], end, cal, pauses(r) if kind == "resolution" else [])


def pct(a: float, b: float) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


def hours(m: float) -> str:
    return f"{m / 60:.1f} h"


def median(xs):
    return statistics.median(xs) if xs else 0


def p90(xs):
    return statistics.quantiles(xs, n=10)[-1] if len(xs) >= 10 else (max(xs) if xs else 0)


def analyze(rows: list[dict], now: datetime | None = None) -> dict:
    now = now or max(r["opened_at"] for r in rows)
    out: dict = {"n": len(rows), "now": now}
    out["by_month"] = Counter(r["opened_at"].strftime("%Y-%m") for r in rows)
    out["by_channel"] = Counter(r["channel"] for r in rows)
    out["by_priority"] = Counter(r["priority"] for r in rows)

    sla = {}
    for p in PRIORITIES:
        rs = [r for r in rows if r["priority"] == p]
        if not rs:
            continue
        cal, resp_t, res_t = SLA[p]
        resp_ok = sum(sla_used(r, "response", now) <= resp_t for r in rs)
        done = [r for r in rs if r["resolved_at"]]
        res_ok = sum(sla_used(r, "resolution", now) <= res_t for r in done)
        ttr = [sla_used(r, "resolution", now) for r in done]
        sla[p] = {"n": len(rs), "response_target": resp_t, "resolution_target": res_t,
                  "calendar": "24x7" if cal is None else "business hours",
                  "response_met": resp_ok / len(rs), "resolution_met": res_ok / len(done) if done else 1.0,
                  "ttr_median": median(ttr), "ttr_p90": p90(ttr)}
    out["sla"] = sla

    out["fcr"] = sum(r["resolved_tier"] == "L1" and r["escalated"] == "no" for r in rows) / len(rows)
    out["escalation_rate"] = sum(r["escalated"] == "yes" for r in rows) / len(rows)
    out["reopen_rate"] = sum(r["reopened"] == "yes" for r in rows) / len(rows)
    out["by_tier"] = Counter(r["resolved_tier"] for r in rows)

    # Pareto by volume, with total handling effort
    cat = defaultdict(list)
    for r in rows:
        cat[r["category"]].append(r)
    pareto, cum = [], 0
    for name, rs in sorted(cat.items(), key=lambda kv: -len(kv[1])):
        cum += len(rs)
        codes = Counter(r["resolution_code"] for r in rs)
        pareto.append({
            "category": name, "n": len(rs), "share": len(rs) / len(rows), "cumulative": cum / len(rows),
            "effort_h": sum(r["handle_minutes"] for r in rs) / 60,
            "procedural": codes.get("standard procedure", 0) / len(rs),
            "top_code": codes.most_common(1)[0][0],
            "kb": rs[0]["kb_article"] == "yes",
            "l1_share": sum(r["resolved_tier"] == "L1" for r in rs) / len(rs),
            "reopen": sum(r["reopened"] == "yes" for r in rs) / len(rs),
        })
    out["pareto"] = pareto
    months = max(len(out["by_month"]), 1)

    # Automation candidates: mostly resolved by a fixed procedure, enough volume to matter.
    auto = [c for c in pareto if c["procedural"] >= 0.6 and c["n"] >= 0.02 * len(rows)]
    for c in auto:
        c["hours_per_month"] = c["effort_h"] / months
    out["automation"] = sorted(auto, key=lambda c: -c["effort_h"])

    # Shift-left: L2/L3 resolved tickets that have a KB article (could be L1 with training/runbook)
    shift = Counter(r["category"] for r in rows if r["resolved_tier"] != "L1" and r["kb_article"] == "yes")
    out["shift_left"] = shift.most_common(5)
    out["shift_left_total"] = sum(shift.values())

    open_ = [r for r in rows if not r["resolved_at"]]
    out["backlog"] = sorted(((now - r["opened_at"]).days, r["id"], r["priority"], r["category"]) for r in open_)
    out["total_effort_h"] = sum(r["handle_minutes"] for r in rows) / 60
    out["months"] = months
    return out


def render(a: dict, source: str) -> str:
    L = [
        "# Support ticket analysis",
        "",
        f"Source: `{source}`, {a['n']} tickets, {a['months']} months, report as of {a['now']:%Y-%m-%d}.",
        "Generated by `support/tickets/analyze_tickets.py`. SLA clock: `support/sla.py` (business hours IST, holidays, on-hold excluded).",
        "",
        "## Headline numbers",
        "",
        "| KPI | Value | Target (operating model) |",
        "|---|---:|---|",
        f"| Tickets per month | {a['n'] / a['months']:.0f} | trend down (problem mgmt, self-service) |",
        f"| First-contact resolution (L1, no escalation) | {pct(a['fcr'], 1)} | ≥ 60% |",
        f"| Escalation rate | {pct(a['escalation_rate'], 1)} | ≤ 35% |",
        f"| Reopen rate | {pct(a['reopen_rate'], 1)} | ≤ 5% |",
        f"| Handling effort | {a['total_effort_h'] / a['months']:.0f} h/month | toil ≤ 50% of team time |",
        "",
        "## SLA attainment",
        "",
        "| Priority | Tickets | Clock | Response target | Met | Resolution target | Met | Median TTR | p90 TTR |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for p, s in a["sla"].items():
        L.append(f"| {p} | {s['n']} | {s['calendar']} | {hours(s['response_target'])} | {pct(s['response_met'], 1)} | "
                 f"{hours(s['resolution_target'])} | {pct(s['resolution_met'], 1)} | {hours(s['ttr_median'])} | {hours(s['ttr_p90'])} |")
    L += ["", "TTR = SLA time used (working time for P3/P4, minus on-hold).", "",
          "## Volume", "", "| Month | Tickets |", "|---|---:|"]
    L += [f"| {m} | {n} |" for m, n in sorted(a["by_month"].items())]
    L += ["", "| Channel | Tickets | Share |", "|---|---:|---:|"]
    L += [f"| {c} | {n} | {pct(n, a['n'])} |" for c, n in a["by_channel"].most_common()]
    L += ["", "## Pareto: where the work is", "",
          "| Category | Tickets | Share | Cumulative | Effort | Resolved at L1 | Procedural | Reopen |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in a["pareto"]:
        mark = " ◀ 80%" if c["cumulative"] >= 0.8 and c["cumulative"] - c["share"] < 0.8 else ""
        L.append(f"| {c['category']} | {c['n']} | {pct(c['share'], 1)} | {pct(c['cumulative'], 1)}{mark} | "
                 f"{c['effort_h']:.0f} h | {pct(c['l1_share'], 1)} | {pct(c['procedural'], 1)} | {pct(c['reopen'], 1)} |")
    L += ["", "## Automation candidates (toil)", "",
          "Mostly resolved by a fixed procedure (≥ 60% 'standard procedure') and ≥ 2% of volume.", "",
          "| Category | Tickets | Effort / month | Idea |", "|---|---:|---:|---|"]
    ideas = {
        "password-reset": "self-service reset link; chatbot deflection",
        "report-export-failed": "auto-retry the job with backoff; alert only after the 3rd failure",
        "disk-full-batch-host": "log rotation + lifecycle policy; auto-clean via remediation rule",
        "certificate-expiring": "cert-manager / ACM auto-renewal; alert at 14 days only if renewal failed",
        "access-request": "access via SSO groups + request workflow with approval",
        "refund-request": "refund status in the customer portal; automated refund for cancelled orders",
    }
    for c in a["automation"]:
        L.append(f"| {c['category']} | {c['n']} | {c['hours_per_month']:.1f} h | {ideas.get(c['category'], 'runbook automation')} |")
    saved = sum(c["hours_per_month"] for c in a["automation"])
    L += ["", f"Automating these removes up to **{saved:.0f} h/month** of handling effort "
              f"({pct(saved, a['total_effort_h'] / a['months'])} of all ticket work), before counting faster resolution for users.", "",
          "## Shift-left candidates", "",
          f"{a['shift_left_total']} tickets were resolved at L2/L3 although a KB article exists. "
          "With a runbook and access, L1 could resolve them:", "",
          "| Category | L2/L3 tickets with KB |", "|---|---:|"]
    L += [f"| {c} | {n} |" for c, n in a["shift_left"]]
    L += ["", "## Backlog", ""]
    if a["backlog"]:
        L += ["| Ticket | Priority | Category | Age (days) |", "|---|---|---|---:|"]
        L += [f"| {i} | {p} | {c} | {d} |" for d, i, p, c in sorted(a["backlog"], reverse=True)[:15]]
    else:
        L.append("No open tickets.")
    L.append("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    report = render(analyze(parse(a.csv)), a.csv.name)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(report)
        print(f"wrote {a.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()
