#!/usr/bin/env python3
"""Fail a Terraform plan that creates or updates AWS resources without the required tags.

Tags you forget today are cost you cannot attribute next month, so check them before
apply, in CI, not in the bill.

    terraform -chdir=infra/envs/lab plan -out=tf.plan
    terraform -chdir=infra/envs/lab show -json tf.plan > plan.json
    python3 finops/tag_check.py plan.json

Reads `tags_all` (resource tags merged with provider default_tags), so a tag set once in
default_tags counts everywhere. Resources whose type has no tags at all are skipped.
Exit code 1 if anything is missing: wire it into the pipeline before `terraform apply`.
"""
from __future__ import annotations

import argparse
import json
import sys

REQUIRED = ["Project", "Environment", "Owner", "CostCenter"]

# Known values, so "Owner=me" or "Environment=Prod" typos are caught too. Empty set = any value.
ALLOWED = {
    "Environment": {"lab", "dev", "staging", "prod"},
}


def check(plan: dict, required: list[str]) -> list[str]:
    problems = []
    for rc in plan.get("resource_changes", []):
        actions = rc.get("change", {}).get("actions", [])
        if not ({"create", "update"} & set(actions)):
            continue
        if rc.get("mode") != "managed" or not rc.get("type", "").startswith("aws_"):
            continue
        after = rc["change"].get("after") or {}
        if "tags_all" not in after and "tags" not in after:
            continue  # this resource type cannot be tagged
        tags = after.get("tags_all") or after.get("tags") or {}
        unknown = rc["change"].get("after_unknown", {}).get("tags_all")
        if unknown is True:
            continue  # computed at apply time; cannot judge from the plan
        missing = [k for k in required if not tags.get(k)]
        if missing:
            problems.append(f"{rc['address']}: missing {', '.join(missing)}")
        for key, allowed in ALLOWED.items():
            if key in tags and tags[key] and allowed and tags[key] not in allowed:
                problems.append(f"{rc['address']}: {key}={tags[key]!r} is not one of {sorted(allowed)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", help="output of `terraform show -json <planfile>`")
    ap.add_argument("--require", default=",".join(REQUIRED), help="comma-separated tag keys")
    args = ap.parse_args(argv)
    with open(args.plan) as f:
        plan = json.load(f)
    problems = check(plan, [k.strip() for k in args.require.split(",") if k.strip()])
    checked = sum(1 for rc in plan.get("resource_changes", []) if rc.get("type", "").startswith("aws_"))
    if problems:
        print(f"{len(problems)} tagging problem(s) in {checked} AWS resource changes:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"OK: {checked} AWS resource changes carry {', '.join(args.require.split(','))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
