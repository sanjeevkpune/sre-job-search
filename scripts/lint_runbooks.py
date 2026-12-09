#!/usr/bin/env python3
"""Runbook linter: knowledge management as code (week 8).

Fails if
  * an alert rule has no runbook_url, or it points to a file/anchor that doesn't exist in this repo
  * a runbook lacks the required parts (Severity row, What it means, Triage, Mitigate)
  * a runbook isn't listed in runbooks/README.md
  * a runbook is not referenced by any alert and not marked Retired (dead documentation)

    python3 scripts/lint_runbooks.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RULE_FILES = sorted((ROOT / "deploy/helm/sre-shop/files/prometheus").glob("*.yml"))
RUNBOOKS = ROOT / "runbooks"
REPO_URL = re.compile(r"^https://github\.com/[^/]+/[^/]+/blob/[^/]+/(?P<path>[^#]+)(#(?P<anchor>.+))?$")
REQUIRED = [r"\*\*Severity\*\*", r"^## What it means", r"^## Triage", r"^## Mitigate"]


def anchors(md: str) -> set[str]:
    """GitHub-style heading anchors."""
    out = set()
    for h in re.findall(r"^#{1,6}\s+(.+)$", md, re.M):
        a = re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-")
        out.add(a)
    return out


def main() -> int:
    errors: list[str] = []
    referenced: set[str] = set()
    for f in RULE_FILES:
        for group in yaml.safe_load(f.read_text()).get("groups", []):
            for rule in group.get("rules", []):
                if "alert" not in rule:
                    continue
                name = rule["alert"]
                url = rule.get("annotations", {}).get("runbook_url")
                if not url:
                    errors.append(f"{f.name}: alert {name} has no runbook_url")
                    continue
                m = REPO_URL.match(url)
                if not m:
                    errors.append(f"{f.name}: alert {name}: runbook_url is not a link into this repo: {url}")
                    continue
                path = ROOT / m["path"]
                if not path.exists():
                    errors.append(f"{f.name}: alert {name}: {m['path']} does not exist")
                    continue
                referenced.add(path.name)
                if m["anchor"] and m["anchor"] not in anchors(path.read_text()):
                    errors.append(f"{f.name}: alert {name}: anchor #{m['anchor']} not found in {m['path']}")

    index = (RUNBOOKS / "README.md").read_text()
    for rb in sorted(RUNBOOKS.glob("*.md")):
        if rb.name in ("README.md", "_template.md"):
            continue
        text = rb.read_text()
        retired = "Retired" in text.splitlines()[0] if text else False
        for pattern in REQUIRED:
            if not re.search(pattern, text, re.M):
                errors.append(f"runbooks/{rb.name}: missing {pattern.replace(chr(92), '').replace('^', '')}")
        if f"({rb.name})" not in index:
            errors.append(f"runbooks/{rb.name}: not listed in runbooks/README.md")
        if rb.name not in referenced and not retired:
            errors.append(f"runbooks/{rb.name}: no alert links to it and it is not marked Retired")

    for e in errors:
        print(f"ERROR {e}")
    print(f"{len(RULE_FILES)} rule files, {len(list(RUNBOOKS.glob('*.md'))) - 2} runbooks, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
