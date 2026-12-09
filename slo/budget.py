#!/usr/bin/env python3
"""Error budget calculator.

    python3 slo/budget.py 99.9                       # what does 99.9% allow?
    python3 slo/budget.py 99.5 --window-days 30 --bad 1200 --total 500000
    python3 slo/budget.py 99.9 --burn 14.4           # how long until the budget is gone at 14.4x?

Useful in reviews and interviews: turn a percentage into minutes people understand.
"""
from __future__ import annotations

import argparse


def allowed_downtime_minutes(objective_pct: float, window_days: int = 30) -> float:
    return (1 - objective_pct / 100) * window_days * 24 * 60


def budget_remaining(objective_pct: float, bad: int, total: int) -> float:
    """Fraction of error budget left (1.0 = untouched, 0 = spent, negative = SLO breached)."""
    if total <= 0:
        return 1.0
    budget = 1 - objective_pct / 100
    return 1 - (bad / total) / budget


def hours_to_exhaustion(burn_rate: float, window_days: int = 30) -> float:
    """At a constant burn rate, how many hours until a full budget is spent."""
    return window_days * 24 / burn_rate


def fmt_minutes(m: float) -> str:
    h, mins = divmod(round(m), 60)
    d, h = divmod(h, 24)
    parts = [f"{d}d" if d else "", f"{h}h" if h else "", f"{mins}m"]
    return " ".join(p for p in parts if p)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("objective", type=float, help="SLO in percent, e.g. 99.9")
    ap.add_argument("--window-days", type=int, default=30)
    ap.add_argument("--bad", type=int, help="bad events so far in the window")
    ap.add_argument("--total", type=int, help="valid events so far in the window")
    ap.add_argument("--burn", type=float, help="current burn rate (1 = exactly on budget)")
    a = ap.parse_args()

    allowed = allowed_downtime_minutes(a.objective, a.window_days)
    print(f"SLO {a.objective}% over {a.window_days} days")
    print(f"  error budget          : {100 - a.objective:.3f}% of events")
    print(f"  full-outage equivalent: {fmt_minutes(allowed)} per {a.window_days} days")
    print(f"                          {fmt_minutes(allowed / a.window_days * 7)} per week, "
          f"{fmt_minutes(allowed / a.window_days)} per day")
    if a.bad is not None and a.total:
        rem = budget_remaining(a.objective, a.bad, a.total)
        state = "OK" if rem > 0.25 else ("LOW: slow down risky changes" if rem > 0 else "EXHAUSTED: freeze features")
        print(f"  budget remaining      : {rem:.1%}  [{state}]")
    if a.burn:
        print(f"  at {a.burn}x burn rate   : budget gone in {hours_to_exhaustion(a.burn, a.window_days):.1f} hours")


if __name__ == "__main__":
    main()
