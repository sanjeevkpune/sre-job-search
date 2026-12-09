#!/usr/bin/env python3
"""Monthly AWS cost estimate for a lab scenario, from finops/prices.yaml (week 10).

    python3 finops/estimate.py finops/scenarios/before.yaml
    python3 finops/estimate.py finops/scenarios/before.yaml finops/scenarios/after.yaml   # compare

This is a model, not the bill: it covers the lines that move when you change the
architecture (nodes, control plane, NAT, EBS, logs). Check it against Cost Explorer
(`make cost-report`) after a week on each configuration.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
FULL_MONTH = 730


@dataclass
class Line:
    item: str
    usd: float
    detail: str
    verified: str


def load(path: str | Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def estimate(scn: dict, prices: dict) -> list[Line]:
    h = scn["hours_per_month"]
    lines: list[Line] = []
    for n in scn["nodes"]:
        table = prices["ec2_spot_hourly"] if n["capacity"] == "spot" else prices["ec2_on_demand_hourly"]
        if n["type"] not in table:
            raise KeyError(f"no {n['capacity']} price for {n['type']} in prices.yaml")
        p = table[n["type"]]
        lines.append(Line(
            f"EC2 {n['count']} x {n['type']} {n['capacity']}", n["count"] * p["price"] * h,
            f"{n['count']} x ${p['price']}/h x {h} h ({n.get('role', '')})", p["verified"],
        ))
    cp = prices["eks_control_plane_hourly"][scn.get("control_plane", "standard")]
    lines.append(Line(f"EKS control plane ({scn.get('control_plane', 'standard')} support)",
                      cp["price"] * h, f"${cp['price']}/h x {h} h", cp["verified"]))
    nat_h, nat_gb = prices["nat_gateway_hourly"], prices["nat_gateway_per_gb"]
    k = scn.get("nat_gateways", 0)
    if k:
        lines.append(Line(f"NAT gateway hours ({k})", k * nat_h["price"] * h, f"{k} x ${nat_h['price']}/h x {h} h",
                          nat_h["verified"]))
        gb = scn.get("nat_gb_per_month", 0) * h / FULL_MONTH
        lines.append(Line("NAT data processed", gb * nat_gb["price"], f"{gb:.0f} GB x ${nat_gb['price']}/GB",
                          nat_gb["verified"]))
    ebs = prices["ebs_gp3_gb_month"]
    gbm = scn.get("ebs_gb", 0) * h / FULL_MONTH  # volumes exist only while nodes do
    lines.append(Line("EBS gp3", gbm * ebs["price"], f"{gbm:.0f} GB-month x ${ebs['price']}", ebs["verified"]))
    logs = prices["cloudwatch_logs_ingest_gb"]
    lgb = scn.get("logs_gb_per_month", 0)
    lines.append(Line("CloudWatch Logs ingest (control plane)", lgb * logs["price"], f"{lgb} GB x ${logs['price']}/GB",
                      logs["verified"]))
    return lines


def total(lines: list[Line]) -> float:
    return sum(x.usd for x in lines)


def render_one(scn: dict, lines: list[Line]) -> str:
    out = [f"### {scn['name']}", "", "| Item | $/month | How | Price verified |", "|---|---:|---|---|"]
    out += [f"| {x.item} | {x.usd:,.2f} | {x.detail} | {x.verified} |" for x in lines]
    out += [f"| **Total** | **{total(lines):,.2f}** | | |", ""]
    return "\n".join(out)


def render_compare(scenarios: list[tuple[dict, list[Line]]], target: float = 0.30) -> str:
    base_scn, base = scenarios[0]
    def key(x: Line) -> str:
        return x.item.split(" (")[0] if x.item.startswith(("EKS", "NAT gateway hours")) else x.item

    seen = list(dict.fromkeys(key(x) for _, ls in scenarios for x in ls))
    items = [i for i in seen if i.startswith("EC2")] + [i for i in seen if not i.startswith("EC2")]

    head = "| Item | " + " | ".join(s["name"] for s, _ in scenarios) + " |"
    out = [head, "|---|" + "---:|" * len(scenarios)]
    for it in items:
        cells = []
        for _, ls in scenarios:
            v = sum(x.usd for x in ls if key(x) == it)
            cells.append(f"{v:,.2f}" if v else "-")
        out.append(f"| {it} | " + " | ".join(cells) + " |")
    out.append("| **Total $/month** | " + " | ".join(f"**{total(ls):,.2f}**" for _, ls in scenarios) + " |")
    cut_cells = []
    for _, ls in scenarios:
        cut = 1 - total(ls) / total(base)
        cut_cells.append("baseline" if ls is base else f"**{cut:.0%} less** {'✅' if cut >= target else '❌'}")
    out.append("| **vs before** | " + " | ".join(cut_cells) + " |")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="+")
    ap.add_argument("--prices", default=str(HERE / "prices.yaml"))
    args = ap.parse_args(argv)
    prices = load(args.prices)
    results = [(s, estimate(s, prices)) for s in map(load, args.scenarios)]
    if len(results) == 1:
        print(render_one(*results[0]))
    else:
        print(render_compare(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
