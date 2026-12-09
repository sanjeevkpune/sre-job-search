#!/usr/bin/env python3
"""Anomaly detection on metric time series, from scratch (week 11).

Five detectors, from naive to seasonal, all stdlib and readable:

  static    value outside a fixed band                       (what most alerting does)
  zscore    distance from the rolling mean, in std devs      (assumes no trend, no seasonality)
  mad       distance from the rolling median, in MADs        (robust: one spike doesn't move the baseline)
  ewma      distance from an exponentially weighted mean     (adapts fast, forgets fast)
  seasonal  residual after subtracting the same time 1 day ago, scored with MAD
            (knows that 20:00 is always busier than 04:00)

    python3 aiops/anomaly.py --report aiops/reports/anomaly-detection.md   # synthetic benchmark
    python3 aiops/anomaly.py --prometheus http://localhost:9090 \
        --query 'sum(service:http_requests:rate5m{service="frontend"})' --detector seasonal

The benchmark generates two weeks of 5-minute request rates with daily and weekly
seasonality, injects five labelled incidents, and scores each detector on events found
(recall), alerts that were real (precision), and false alerts per day.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

STEP_MIN = 5
PER_DAY = 24 * 60 // STEP_MIN  # 288 points


# ---------------------------------------------------------------- detectors
# Each returns a list of anomaly scores (same length as the series; None while warming up).
# A point is anomalous when |score| > threshold.

def static(series: list[float], low: float, high: float) -> list[float | None]:
    return [(-1.0 if v < low else 1.0 if v > high else 0.0) * 10 for v in series]


def zscore(series: list[float], window: int = 12) -> list[float | None]:
    out: list[float | None] = []
    for i, v in enumerate(series):
        past = series[max(0, i - window):i]
        if len(past) < window:
            out.append(None)
            continue
        sd = statistics.pstdev(past) or 1e-9
        out.append((v - statistics.fmean(past)) / sd)
    return out


def mad_score(value: float, past: list[float]) -> float:
    med = statistics.median(past)
    mad = statistics.median(abs(x - med) for x in past) * 1.4826 or 1e-9  # 1.4826: MAD -> std for normal data
    return (value - med) / mad


def mad(series: list[float], window: int = 12) -> list[float | None]:
    return [None if i < window else mad_score(v, series[i - window:i]) for i, v in enumerate(series)]


def ewma(series: list[float], alpha: float = 0.1, warmup: int = 12) -> list[float | None]:
    out: list[float | None] = []
    mean, var = series[0], 0.0
    for i, v in enumerate(series):
        sd = math.sqrt(var) or 1e-9
        out.append(None if i < warmup else (v - mean) / sd)
        diff = v - mean
        mean += alpha * diff
        var = (1 - alpha) * (var + alpha * diff * diff)
    return out


def seasonal(series: list[float], period: int = PER_DAY, window: int = 12, history: int = 3) -> list[float | None]:
    """Expected value = median of the same time on the last `history` periods (robust to a bad day).
    Score the residual against the recent residuals with MAD."""
    residuals: list[float | None] = []
    for i, v in enumerate(series):
        same_time = [series[i - k * period] for k in range(1, history + 1) if i - k * period >= 0]
        residuals.append(None if not same_time else v - statistics.median(same_time))
    out: list[float | None] = []
    for i, r in enumerate(residuals):
        past = [x for x in residuals[max(0, i - window * 12):i] if x is not None]
        out.append(None if r is None or len(past) < window else mad_score(r, past))
    return out


# ---------------------------------------------------------------- alerting on scores
def alerts(scores: list[float | None], threshold: float, for_points: int = 2) -> list[tuple[int, int]]:
    """Turn scores into alert windows [start, end): `for_points` consecutive anomalous points,
    like Prometheus `for:`. Consecutive anomalous points belong to one alert."""
    windows, run_start, run = [], None, 0
    for i, s in enumerate(scores + [None]):
        hit = s is not None and abs(s) > threshold
        if hit:
            run_start = i if run == 0 else run_start
            run += 1
        else:
            if run >= for_points:
                windows.append((run_start, i))
            run = 0
    return windows


# ---------------------------------------------------------------- synthetic benchmark
@dataclass
class Incident:
    name: str
    start: int
    end: int


def synthetic(days: int = 14, seed: int = 7) -> tuple[list[float], list[Incident]]:
    rng = random.Random(seed)
    s = []
    for i in range(days * PER_DAY):
        day, minute = divmod(i, PER_DAY)
        hour = minute * STEP_MIN / 60
        daily = 0.55 + 0.45 * math.sin((hour - 9) / 24 * 2 * math.pi)  # trough ~03:00, peak ~15:00
        weekly = 0.7 if day % 7 in (5, 6) else 1.0                      # quieter weekends
        evening_peak = 0.35 if 19 <= hour < 21 else 0.0                   # a real, daily, *normal* spike
        s.append(max(0.0, 20 * weekly * (daily + evening_peak) + rng.gauss(0, 0.8)))
    d = PER_DAY
    incidents = [
        Incident("outage: traffic drops to near zero for 30 min", 9 * d + 130, 9 * d + 136),
        Incident("bot spike: traffic x2.5 for 20 min at night", 10 * d + 30, 10 * d + 34),
        Incident("partial outage: -40% for 1 h at mid-day", 11 * d + 150, 11 * d + 162),
        Incident("missing evening peak (campaign email failed)", 12 * d + 228, 12 * d + 252),
        Incident("slow leak: traffic -15% for 4 h", 13 * d + 120, 13 * d + 168),
    ]
    incidents = [inc for inc in incidents if inc.end <= len(s)]  # shorter series: only the incidents that fit
    for inc in incidents:
        for i in range(inc.start, inc.end):
            if inc.name.startswith("outage"):
                s[i] = rng.uniform(0, 0.5)
            elif inc.name.startswith("bot"):
                s[i] *= 2.5
            elif inc.name.startswith("partial"):
                s[i] *= 0.6
            elif inc.name.startswith("missing"):
                hour = (i % PER_DAY) * STEP_MIN / 60
                if 19 <= hour < 21:
                    s[i] /= 1 + 0.35 / (0.55 + 0.45 * math.sin((hour - 9) / 24 * 2 * math.pi))
            elif inc.name.startswith("slow"):
                s[i] *= 0.85
    return s, incidents


@dataclass
class Score:
    detector: str
    found: list[str]
    missed: list[str]
    alerts: int
    true_alerts: int
    false_per_day: float

    @property
    def recall(self) -> float:
        return len(self.found) / (len(self.found) + len(self.missed))

    @property
    def precision(self) -> float:
        return self.true_alerts / self.alerts if self.alerts else 0.0


def evaluate(name: str, windows: list[tuple[int, int]], incidents: list[Incident], days: float,
             grace: int = 6) -> Score:
    def overlaps(w, inc):
        return w[0] < inc.end + grace and w[1] > inc.start

    found = [inc.name for inc in incidents if any(overlaps(w, inc) for w in windows)]
    missed = [inc.name for inc in incidents if inc.name not in found]
    true_alerts = sum(1 for w in windows if any(overlaps(w, inc) for inc in incidents))
    return Score(name, found, missed, len(windows), true_alerts, (len(windows) - true_alerts) / days)


DETECTORS = {
    # name: (function, threshold). Thresholds come from the sweep in the report: the point with
    # the best recall before false alerts climb. On real data, tune on past incidents and keep
    # some incidents back to check the result (the same idea as a train/test split).
    "static (alert below 3 or above 40 req/s)": (lambda s: static(s, 3, 40), 5),
    "zscore (1 h window, |z| > 3)": (lambda s: zscore(s, 12), 3),
    "mad (1 h window, |score| > 4)": (lambda s: mad(s, 12), 4),
    "ewma (alpha 0.1, |z| > 4)": (lambda s: ewma(s, 0.1), 4),
    "seasonal (vs same time last 3 days, |score| > 4)": (lambda s: seasonal(s), 4),
}
SWEEP = {"zscore": lambda s: zscore(s, 12), "mad": lambda s: mad(s, 12),
         "ewma": lambda s: ewma(s, 0.1), "seasonal": lambda s: seasonal(s)}


def benchmark(seed: int = 7) -> tuple[list[Score], list[Incident], list[tuple[str, float, Score]]]:
    series, incidents = synthetic(seed=seed)
    days = len(series) / PER_DAY - 3  # the first 3 days are the seasonal detector's warm-up; score the rest
    start = 3 * PER_DAY

    def scored(fn):
        return [None] * start + fn(series)[start:]

    results = [evaluate(name, alerts(scored(fn), thr), incidents, days) for name, (fn, thr) in DETECTORS.items()]
    sweep = []
    for name, fn in SWEEP.items():
        sc = scored(fn)
        for thr in (3, 4, 5, 6):
            sweep.append((name, thr, evaluate(name, alerts(sc, thr), incidents, days)))
    return results, incidents, sweep


def render(results: list[Score], incidents: list[Incident], sweep: list[tuple[str, float, Score]]) -> str:
    lines = [
        "# Anomaly detection benchmark",
        "",
        "Generated by `python3 aiops/anomaly.py --report aiops/reports/anomaly-detection.md` (seed 7, deterministic).",
        "Series: 14 days of request rate every 5 minutes with a daily cycle, quieter weekends and a normal",
        "evening peak (19:00-21:00). Five labelled incidents on days 10-14. Days 1-3 are warm-up; scored over 11 days.",
        "An alert needs 2 consecutive anomalous points (10 minutes), like `for: 10m`.",
        "",
        "| Detector | Incidents found (of 5) | Alerts | Precision | False alerts / day |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(f"| {r.detector} | {len(r.found)} | {r.alerts} | {r.precision:.0%} | {r.false_per_day:.1f} |")
    lines += [
        "",
        "## What this shows",
        "",
        "- **Static thresholds** fire every night (quiet hours dip below the floor) and still miss anything that stays",
        "  inside the band. Most noisy paging comes from this.",
        "- **Rolling z-score and EWMA learn the incident as normal.** The first anomalous point inflates the",
        "  standard deviation, so the second point no longer looks unusual and the 10-minute `for:` never completes.",
        "  EWMA at alpha 0.1 finds nothing. Fixes: freeze the baseline while anomalous, or use robust statistics.",
        "- **MAD** (median based) resists that, but without seasonality it flags every normal daily ramp.",
        "- **Seasonal** compares with the same time on previous days, so the evening peak and weekend dip are",
        "  expected. Best precision by far. It still misses the **slow leak** (-15% over 4 hours): slow",
        "  degradation is a job for SLO burn-rate alerts (week 5) and week-over-week dashboards, not point anomalies.",
        "- None of this replaces SLO alerts. Anomaly alerts are tickets that say \"look at this\", not pages.",
    ]
    lines += ["", "## Which incidents each detector missed", ""]
    for r in results:
        lines.append(f"- **{r.detector}**: " + ("none" if not r.missed else "; ".join(r.missed)))
    lines += ["", "## Threshold sweep: the precision / recall trade-off", "",
              "| Detector | Threshold | Found (of 5) | Alerts | Precision | False alerts / day |",
              "|---|---:|---:|---:|---:|---:|"]
    for name, thr, r in sweep:
        lines.append(f"| {name} | {thr} | {len(r.found)} | {r.alerts} | {r.precision:.0%} | {r.false_per_day:.1f} |")
    lines += ["", "## Incidents", ""] + [f"- {i.name}" for i in incidents] + [""]
    return "\n".join(lines)


# ---------------------------------------------------------------- live mode
def prom_range(base: str, query: str, hours: int) -> list[float]:
    end = time.time()
    params = {"query": query, "start": end - hours * 3600, "end": end, "step": f"{STEP_MIN * 60}"}
    url = f"{base.rstrip('/')}/api/v1/query_range?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        res = json.load(r)["data"]["result"]
    return [float(v) for _, v in res[0]["values"]] if res else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", help="run the synthetic benchmark and write the Markdown report here ('-' = stdout)")
    ap.add_argument("--prometheus")
    ap.add_argument("--query", default='sum(service:http_requests:rate5m{service="frontend"})')
    ap.add_argument("--hours", type=int, default=96)
    ap.add_argument("--detector", default="seasonal", choices=["zscore", "mad", "ewma", "seasonal"])
    ap.add_argument("--threshold", type=float, default=5)
    args = ap.parse_args(argv)

    if args.prometheus:
        series = prom_range(args.prometheus, args.query, args.hours)
        if not series:
            print("query returned no data", file=sys.stderr)
            return 1
        scores = {"zscore": zscore, "mad": mad, "ewma": ewma, "seasonal": seasonal}[args.detector](series)
        for start, end in alerts(scores, args.threshold):
            ago = (len(series) - start) * STEP_MIN
            print(f"anomaly {ago} min ago, lasting {(end - start) * STEP_MIN} min, peak score "
                  f"{max(abs(s) for s in scores[start:end] if s is not None):.1f}")
        return 0

    report = render(*benchmark())
    if args.report and args.report != "-":
        with open(args.report, "w") as f:
            f.write(report)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
