#!/usr/bin/env python3
"""Week 10 Saturday deliverable: the before/after cost report.

Combines:
  - the AWS estimate for before / after / after + office hours (estimate.py, prices.yaml)
  - a lever-by-lever walk from before to after, so each saving has a cause and an owner
  - a sensitivity check: what if Spot is unavailable, or the cluster slips into extended support
  - the in-cluster right-sizing table (rightsize.py)

    python3 finops/savings_report.py --out finops/reports/before-after.md
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import estimate  # noqa: E402
import rightsize  # noqa: E402

TARGET = 0.30


def steps(before: dict, after: dict) -> list[tuple[str, dict]]:
    """Apply one lever at a time, so each line of savings has a cause."""
    s1 = copy.deepcopy(before)
    s1["name"] = "1. Right-size requests, consolidate onto 1 Graviton node + 1 small node (on-demand)"
    s1["nodes"] = [
        {"type": "t4g.large", "count": 1, "capacity": "on-demand"},
        {"type": "t3.medium", "count": 1, "capacity": "on-demand"},
    ]
    s2 = copy.deepcopy(s1)
    s2["name"] = "2. Shop node on Spot via Karpenter"
    s2["nodes"] = copy.deepcopy(after["nodes"])
    s3 = copy.deepcopy(s2)
    s3["name"] = "3. Audit-only control-plane logs, image pulls off the NAT"
    s3["logs_gb_per_month"] = after["logs_gb_per_month"]
    s3["nat_gb_per_month"] = after["nat_gb_per_month"]
    return [("Before", before), (s1["name"], s1), (s2["name"], s2), (s3["name"], s3)]


def lever_table(before: dict, after: dict, prices: dict) -> str:
    rows = ["| Step | $/month | Saved by this step | Cumulative cut |", "|---|---:|---:|---:|"]
    base = prev = None
    for name, scn in steps(before, after):
        t = estimate.total(estimate.estimate(scn, prices))
        if base is None:
            base = prev = t
            rows.append(f"| {name} | {t:,.2f} | | |")
            continue
        rows.append(f"| {name} | {t:,.2f} | {prev - t:,.2f} | {1 - t / base:.0%} |")
        prev = t
    return "\n".join(rows)


def sensitivity(before: dict, after: dict, prices: dict) -> str:
    base = estimate.total(estimate.estimate(before, prices))
    cases = []

    no_spot = copy.deepcopy(after)
    for n in no_spot["nodes"]:
        n["capacity"] = "on-demand"
    cases.append(("Spot unavailable all month (Karpenter falls back to on-demand)", no_spot))

    extended = copy.deepcopy(after)
    extended["control_plane"] = "extended"
    cases.append(("Kubernetes version left to slip into extended support", extended))

    nat_per_az = copy.deepcopy(after)
    nat_per_az["nat_gateways"] = 3
    cases.append(("One NAT gateway per AZ (production-style HA)", nat_per_az))

    rows = ["| What if | After $/month | Cut vs before | Meets 30%? |", "|---|---:|---:|---|"]
    t = estimate.total(estimate.estimate(after, prices))
    rows.append(f"| As planned | {t:,.2f} | {1 - t / base:.0%} | {'yes' if 1 - t / base >= TARGET else 'no'} |")
    for name, scn in cases:
        t = estimate.total(estimate.estimate(scn, prices))
        cut = 1 - t / base
        rows.append(f"| {name} | {t:,.2f} | {cut:.0%} | {'yes' if cut >= TARGET else '**no**'} |")
    return "\n".join(rows)


def build(prices_path: Path, scen_dir: Path, usage_sample: Path) -> str:
    prices = estimate.load(prices_path)
    before = estimate.load(scen_dir / "before.yaml")
    after = estimate.load(scen_dir / "after.yaml")
    office = estimate.load(scen_dir / "after-office-hours.yaml")
    results = [(s, estimate.estimate(s, prices)) for s in (before, after, office)]
    b, a, o = (estimate.total(ls) for _, ls in results)
    with open(usage_sample) as f:
        recs = rightsize.build(json.load(f))

    unverified = sorted({x.item for _, ls in results for x in ls if x.verified != "yes" and x.usd > 0})
    return "\n".join([
        "# Week 10: before/after cost report",
        "",
        f"**Result:** the always-on lab drops from **${b:,.0f}** to **${a:,.0f}** a month "
        f"(**{1 - a / b:.0%} less**, target 30%). Run only during study hours and it is **${o:,.0f}** "
        f"(**{1 - o / b:.0%} less**). Same shop, same SLOs, same alerts.",
        "",
        f"Prices: `finops/prices.yaml`, {prices['region']}, checked {prices['checked']}. "
        "This is a model of the lines the architecture changes. Confirm it with Cost Explorer "
        "(`make cost-report`) after a week on each configuration and replace the estimate with the bill.",
        "",
        "## Before and after",
        "",
        estimate.render_compare(results, TARGET),
        "",
        "## Where the savings come from",
        "",
        lever_table(before, after, prices),
        "",
        "The big lever is the nodes: two x86 on-demand nodes that were mostly empty (week 9: the shop "
        "was allocated 7% of node cost) become one Graviton node for the platform and one small Spot "
        "node for the shop. Right-sizing pod requests matters because it is what lets the shop fit on one "
        "small node. On its own it moves only a few dollars.",
        "",
        "What did not change: the EKS control plane ($73) and the NAT gateway ($41) are fixed per cluster. "
        "At this size they are now over two thirds of the bill. The only lever left for them is time: "
        "`make down` when you are not using the lab (third column).",
        "",
        "## Sensitivity: does the 30% survive bad luck?",
        "",
        sensitivity(before, after, prices),
        "",
        "Two lessons. Spot is a bonus, not the plan: without it the cut is still close to 30%, and "
        "the design (PDBs, spread, Karpenter interruption queue) keeps the shop up when Spot is reclaimed. "
        "And extended support costs six times the standard control-plane price: an upgrade you postpone "
        "wipes out every other saving. Keeping Kubernetes current is a cost control.",
        "",
        "## Right-sizing (pod requests)",
        "",
        rightsize.render(recs, "7d"),
        "",
        "Right-sizing is about accuracy, not only cuts: orders was bursting to 180% of its CPU request and "
        "gets a raise. Applied in `deploy/helm/sre-shop/values.yaml`.",
        "",
        "## Reliability checks after the change",
        "",
        "Run these on the optimised cluster before calling the saving real:",
        "",
        "- [ ] `make slo-test` and the SLO dashboard: no burn-rate alert over a day of `make load`",
        "- [ ] `make chaos EXP=catalog-down`: hypothesis still holds (week 6)",
        "- [ ] Spot interruption drill: `kubectl drain` the Spot node (or use FIS `aws:ec2:send-spot-instance-interruptions`); "
        "pods move, no 5xx burst beyond the error budget",
        "- [ ] `make nodes`: platform pods on the Graviton node, shop pods on the Karpenter node; postgres not on Spot",
        "- [ ] `make showback`: allocated-to-shop share of node cost went up from 7%",
        "",
        "## Prices not yet confirmed for this region",
        "",
        "These lines use prices marked `partial` or `assumed` in prices.yaml. Check them on the AWS pricing "
        "pages before you quote this report: " + ", ".join(unverified) + ".",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prices", default=str(HERE / "prices.yaml"))
    ap.add_argument("--scenarios", default=str(HERE / "scenarios"))
    ap.add_argument("--usage", default=str(HERE / "samples" / "usage-7d.json"))
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    report = build(Path(args.prices), Path(args.scenarios), Path(args.usage))
    if args.out:
        Path(args.out).write_text(report)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
