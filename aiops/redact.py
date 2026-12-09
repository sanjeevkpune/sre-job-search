#!/usr/bin/env python3
"""Remove secrets and personal data from text before it goes to an LLM (week 11).

Logs, tickets and alerts carry things that must not leave your boundary: customer emails and
phone numbers, card numbers, API keys, passwords in URLs, bearer tokens, internal IPs. Even
with a vendor that doesn't train on your data, send the minimum. This runs *before* every
prompt is built (aiops/llm.py) and is unit-tested.

Replacements are stable within one text ("<EMAIL_1>" is the same person everywhere), so the
model can still reason about "the same customer retried three times".

    python3 aiops/redact.py < some.log
"""
from __future__ import annotations

import re
import sys

# Order matters: the most specific patterns first. Patterns with a named group "v" replace only it.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("TOKEN", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,})")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("BEARER", re.compile(r"(?i)(?<=bearer )[A-Za-z0-9._~+/=-]{12,}")),
    ("URL_PASSWORD", re.compile(r"://[^/\s:@]+:(?P<v>[^/\s@]+)@")),
    ("SECRET", re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api_key|apikey|token)[\"']?\s*[=:]\s*[\"']?(?P<v>[^\s\"',;&]{4,})")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("CARD", re.compile(r"\b\d(?:[ -]?\d){12,18}\b")),
    # International numbers with a leading +, or the 3-3-4 format. Bare 10-digit numbers are left
    # alone: they look exactly like order ids and epoch timestamps. Regex redaction is a floor.
    ("PHONE", re.compile(r"(?<![\w+])\+\d{1,3}[ -]?\d{2,5}[ -]?\d{3,5}(?:[ -]?\d{2,5})?(?!\w)|\b\d{3}[- ]\d{3}[- ]\d{4}\b")),
    ("IP", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")),
]


def luhn_ok(digits: str) -> bool:
    nums = [int(c) for c in digits][::-1]
    total = sum(n if i % 2 == 0 else (n * 2 - 9 if n * 2 > 9 else n * 2) for i, n in enumerate(nums))
    return total % 10 == 0


def redact(text: str, keep_ips: bool = False) -> tuple[str, dict[str, int]]:
    """Return the redacted text and a count per kind (for audit logs; never the values)."""
    counts: dict[str, int] = {}
    seen: dict[tuple[str, str], str] = {}

    for kind, pattern in PATTERNS:
        if kind == "IP" and keep_ips:
            continue

        def repl(m: re.Match, kind=kind) -> str:
            # Patterns with a named group "v" keep their context ("password=") and replace only the value.
            value = m.group("v") if "v" in m.re.groupindex else m.group(0)
            if kind == "CARD":
                digits = re.sub(r"\D", "", value)
                if not (13 <= len(digits) <= 19 and luhn_ok(digits)):
                    return value  # order numbers and timestamps are long digit strings too
            key = (kind, value)
            if key not in seen:
                counts[kind] = counts.get(kind, 0) + 1
                seen[key] = f"<{kind}_{counts[kind]}>"
            if "v" in m.re.groupindex:
                start, end = m.span("v")
                return m.group(0)[: start - m.start()] + seen[key] + m.group(0)[end - m.start():]
            return seen[key]

        text = pattern.sub(repl, text)
    return text, counts


def main() -> int:
    out, counts = redact(sys.stdin.read())
    sys.stdout.write(out)
    print(f"\n[redacted: {counts}]", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
