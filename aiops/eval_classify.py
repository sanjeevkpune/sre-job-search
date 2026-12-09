#!/usr/bin/env python3
"""Measure the ticket-classification prompt before trusting it (week 11).

An LLM prompt is a model you didn't train: measure it like one. This runs a labelled set of
48 tickets (aiops/evals/tickets.jsonl, 4 per category, worded the way customers write) through:

  baseline   keyword rules, the "before AI" classifier every service desk already has (offline)
  llm        the ticket-classification prompt from the library (needs --live and credentials;
             48 requests at effort low; costs cents, check with --dry-run first)

and prints accuracy, per-category recall and the confusion pairs.

    python3 aiops/eval_classify.py                                  # baseline only
    python3 aiops/eval_classify.py --report aiops/reports/ticket-eval.md
    python3 aiops/eval_classify.py --llm --dry-run                  # shows one request, sends nothing
    python3 aiops/eval_classify.py --llm --live                     # runs the prompt on all 48
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

EVAL = HERE / "evals" / "tickets.jsonl"

# First matching rule wins. Exactly the kind of rules a service desk tool has.
KEYWORDS: list[tuple[str, str]] = [
    ("disk-full-batch-host", r"disk|no space|volume .*full|\d+% full"),
    ("certificate-expiring", r"certificate|\bcert\b|tls|ssl"),
    ("api-rate-limited", r"\b429\b|rate limit|throttl"),
    ("access-request", r"\baccess\b|permission"),
    ("report-export-failed", r"export|report"),
    ("refund-request", r"refund"),
    ("checkout-failed", r"checkout|payment|charged|place order"),
    ("stock-mismatch", r"stock|inventory"),
    ("product-page-slow", r"slow|timeout|times out|load"),
    ("password-reset", r"password|log ?in|locked out|reset"),
    ("order-status-query", r"where is|tracking|deliver|ship|order"),
    ("how-to-question", r"how (do|can)|possible"),
]


def baseline(text: str) -> str:
    t = text.lower()
    for cat, pattern in KEYWORDS:
        if re.search(pattern, t):
            return cat
    return "how-to-question"


def load() -> list[dict]:
    return [json.loads(line) for line in EVAL.read_text().splitlines() if line.strip()]


def score(rows: list[dict], preds: list[str]) -> dict:
    labels = sorted({r["label"] for r in rows})
    correct = sum(p == r["label"] for r, p in zip(rows, preds, strict=True))
    per = {c: (sum(1 for r, p in zip(rows, preds, strict=True) if r["label"] == c and p == c),
               sum(1 for r in rows if r["label"] == c)) for c in labels}
    confusions = Counter((r["label"], p) for r, p in zip(rows, preds, strict=True) if p != r["label"])
    misses = [(r["id"], r["text"], r["label"], p) for r, p in zip(rows, preds, strict=True) if p != r["label"]]
    return {"accuracy": correct / len(rows), "per": per, "confusions": confusions, "misses": misses}


def llm_predict(rows: list[dict], live: bool) -> list[str]:
    import llm
    import promptlib

    p = promptlib.load_all()["ticket-classification"]
    preds = []
    for i, r in enumerate(rows):
        user = p.render({"ticket": r["text"], "channel": "portal"})
        res = llm.ask(p.spec["system"], user, schema=p.spec["output_schema"], effort=p.spec["effort"],
                      max_tokens=4000, live=live)
        if res.dry_run:
            print(json.dumps(res.request, indent=2)[:1500])
            print(f"... dry run: would send {len(rows)} requests like this one. Add --live to run.")
            sys.exit(0)
        preds.append(res.data["category"])
        print(f"{i + 1}/{len(rows)} {r['id']} -> {preds[-1]}", file=sys.stderr)
    return preds


def render(name: str, s: dict) -> str:
    lines = [f"### {name}: accuracy {s['accuracy']:.0%}", "", "| Category | Correct |", "|---|---:|"]
    lines += [f"| {c} | {ok}/{n} |" for c, (ok, n) in s["per"].items()]
    if s["misses"]:
        lines += ["", "Misses:", ""]
        lines += [f"- {i} \"{t}\": expected **{lab}**, got {p}" for i, t, lab, p in s["misses"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llm", action="store_true", help="also run the LLM prompt")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", help="write a Markdown report here")
    args = ap.parse_args(argv)
    rows = load()
    sections = ["# Ticket classification eval", "",
                f"{len(rows)} labelled tickets in `aiops/evals/tickets.jsonl`, 4 per category, written the way "
                "customers and monitoring tools write (not the canned summaries in the week 8 dataset).", ""]
    base = score(rows, [baseline(r["text"]) for r in rows])
    sections.append(render("Keyword baseline", base))
    sections += ["Caution: the keyword rules were written while looking at these same tickets, so this number is "
                 "optimistic (the rules are fitted to the test set). On new tickets keyword rules usually do worse, "
                 "and they break whenever customers find new words. Keep a second, unseen set for any approach "
                 "you tune, including prompts.", ""]
    if args.llm:
        preds = llm_predict(rows, live=args.live and not args.dry_run)
        sections.append(render("LLM prompt (ticket-classification)", score(rows, preds)))
    else:
        sections += ["### LLM prompt", "",
                     "Not run in CI (needs credentials, costs money). Run `make ai-eval LIVE=1` and paste the "
                     "result here. Adopt the prompt only if it beats the baseline on every category that matters "
                     "for routing, and re-run after every prompt change.", ""]
    report = "\n".join(sections)
    if args.report:
        Path(args.report).write_text(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
