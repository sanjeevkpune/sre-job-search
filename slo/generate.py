#!/usr/bin/env python3
"""Generate Prometheus SLO rules from slo/specs/*.yaml.

    python3 slo/generate.py                      # writes deploy/helm/sre-shop/files/prometheus/shop-slo.yml
    python3 slo/generate.py --check              # exit 1 if the committed file is out of date (CI)

For every SLO it produces:
  * error-ratio recording rules over 5m, 30m, 1h, 2h, 6h, 1d, 3d and the full window
  * error-budget-remaining and burn-rate recording rules for dashboards
  * multi-window, multi-burn-rate alerts (Google SRE Workbook, chapter 5):

      severity  burn rate  long window  short window  budget used when it fires
      page      14.4x      1h           5m            2% in 1 hour
      page      6x         6h           30m           5% in 6 hours
      ticket    3x         1d           2h            10% in 1 day
      ticket    1x         3d           6h            10% in 3 days

The long window makes an alert significant; the short window makes it reset
quickly once the problem is fixed.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "slo" / "specs"
OUT = ROOT / "deploy" / "helm" / "sre-shop" / "files" / "prometheus" / "shop-slo.yml"
RUNBOOK = "https://github.com/sanjeevkpune/sre-job-search/blob/main/runbooks/SLOBurnRate.md"

WINDOWS = ["5m", "30m", "1h", "2h", "6h", "1d", "3d"]


@dataclass(frozen=True)
class BurnAlert:
    severity: str
    burn_rate: float
    long: str
    short: str
    for_: str


BURN_ALERTS = [
    BurnAlert("page", 14.4, "1h", "5m", "2m"),
    BurnAlert("page", 6.0, "6h", "30m", "15m"),
    BurnAlert("ticket", 3.0, "1d", "2h", "1h"),
    BurnAlert("ticket", 1.0, "3d", "6h", "3h"),
]


def add_matcher(selector: str, matcher: str) -> str:
    """http_x{a="b"} + le="0.3" -> http_x{a="b", le="0.3"}"""
    m = re.fullmatch(r"\s*([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(\{(.*)\})?\s*", selector)
    if not m:
        raise ValueError(f"not a simple selector: {selector!r}")
    name, inner = m.group(1), (m.group(3) or "").strip()
    return f"{name}{{{inner + ', ' if inner else ''}{matcher}}}"


def rename(selector: str, suffix: str) -> str:
    name, rest = re.match(r"\s*([a-zA-Z_:][a-zA-Z0-9_:]*)(.*)", selector).groups()
    return f"{name}{suffix}{rest.strip()}"


def error_ratio_expr(slo: dict, window: str) -> str:
    sli = slo["sli"]
    if sli["type"] == "ratio":
        bad = f'sum(rate({sli["bad"]}[{window}]))'
        total = f'sum(rate({sli["total"]}[{window}]))'
        return f"(\n  {bad}\n  or vector(0)\n)\n/\n{total}"
    if sli["type"] == "latency":
        hist = sli["histogram"]
        le = f'le="{sli["threshold_seconds"]}"'
        fast = f"sum(rate({add_matcher(rename(hist, '_bucket'), le)}[{window}]))"
        total = f"sum(rate({rename(hist, '_count')}[{window}]))"
        return f"1 - (\n  {fast}\n  /\n  {total}\n)"
    raise ValueError(f"unknown SLI type {sli['type']}")


def window_label(days: int) -> str:
    return f"{days}d"


def build(spec: dict) -> dict:
    days = int(spec.get("window_days", 30))
    full = window_label(days)
    recording, alerts = [], []
    for slo in spec["slos"]:
        name, obj = slo["name"], float(slo["objective"])
        if not 0 < obj < 1:
            raise ValueError(f"{name}: objective must be between 0 and 1")
        labels = {"slo": name, "service": slo["service"], "objective": str(obj)}
        budget = round(1 - obj, 6)

        for w in WINDOWS + [full]:
            recording.append({"record": f"slo:sli_error:ratio_rate{w}", "expr": error_ratio_expr(slo, w), "labels": labels})

        sel = f'{{slo="{name}"}}'
        recording += [
            {"record": "slo:objective:ratio", "expr": f"vector({obj})", "labels": labels},
            {"record": "slo:error_budget:ratio", "expr": f"vector({budget})", "labels": labels},
            {
                "record": "slo:error_budget_remaining:ratio",
                "expr": f"1 - (slo:sli_error:ratio_rate{full}{sel} / {budget})",
                "labels": {"slo": name, "service": slo["service"]},
            },
            {
                "record": "slo:burn_rate:1h",
                "expr": f"slo:sli_error:ratio_rate1h{sel} / {budget}",
                "labels": {"slo": name, "service": slo["service"]},
            },
            {
                "record": "slo:burn_rate:6h",
                "expr": f"slo:sli_error:ratio_rate6h{sel} / {budget}",
                "labels": {"slo": name, "service": slo["service"]},
            },
        ]

        for a in BURN_ALERTS:
            threshold = round(a.burn_rate * budget, 8)
            alerts.append({
                "alert": "SLOErrorBudgetBurn",
                "expr": (
                    f"slo:sli_error:ratio_rate{a.long}{sel} > {threshold}\n"
                    f"and\nslo:sli_error:ratio_rate{a.short}{sel} > {threshold}"
                ),
                "for": a.for_,
                "labels": {
                    "severity": a.severity, "team": slo.get("owner", "unknown"), "slo": name,
                    "service": slo["service"], "burn_rate": str(a.burn_rate), "long_window": a.long,
                },
                "annotations": {
                    "summary": f"{name}: burning error budget {a.burn_rate}x too fast ({a.long}/{a.short} windows)",
                    "description": (
                        f"{slo['description'].strip()} Error ratio over {a.long} is "
                        "{{ $value | humanizePercentage }} (budget "
                        f"{budget:.3%}). At this rate the {days}-day budget is gone in "
                        f"{days * 24 / a.burn_rate:.0f} hours."
                    ),
                    "runbook_url": RUNBOOK,
                },
            })

    return {"groups": [
        {"name": "slo-recording.rules", "interval": "30s", "rules": recording},
        {"name": "slo-burn-rate.alerts", "rules": alerts},
    ]}


class _Dumper(yaml.SafeDumper):
    """Readable output: no &anchors, multi-line PromQL as | blocks."""

    def ignore_aliases(self, data):
        return True


def _str(dumper, value):
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _str)


def render(spec: dict) -> str:
    header = "# GENERATED by slo/generate.py from slo/specs/*.yaml. Do not edit by hand.\n"
    return header + yaml.dump(build(spec), Dumper=_Dumper, sort_keys=False, width=200)


def load_specs() -> dict:
    merged = {"window_days": None, "slos": []}
    for f in sorted(SPECS.glob("*.yaml")):
        spec = yaml.safe_load(f.read_text())
        merged["window_days"] = merged["window_days"] or spec.get("window_days", 30)
        merged["slos"] += spec["slos"]
    return merged


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if the generated file is stale")
    args = ap.parse_args()
    text = render(load_specs())
    if args.check:
        if not OUT.exists() or OUT.read_text() != text:
            print(f"{OUT} is out of date: run python3 slo/generate.py", file=sys.stderr)
            return 1
        print("SLO rules up to date")
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
