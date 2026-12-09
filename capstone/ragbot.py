#!/usr/bin/env python3
"""Runbook RAG bot: answer on-call questions from *our* runbooks, KB articles, playbook,
postmortems and troubleshooting guides, with citations (week 12 capstone).

    python3 capstone/ragbot.py search "orders circuit breaker open what do I do"
    python3 capstone/ragbot.py ask "catalog pods are OOMKilled, how do I mitigate?"          # dry run
    python3 capstone/ragbot.py ask "..." --live                                             # calls Claude
    python3 capstone/ragbot.py sources                                                      # what is indexed

How it works (retrieval-augmented generation, the boring way on purpose):

  1. load    every Markdown file in CORPUS, split at `##`/`###` headings into chunks.
             Each chunk keeps its document title and heading, so "Mitigate" in the
             ShopServiceDown runbook is not confused with "Mitigate" in ShopHighLatency.
  2. index   BM25 over the words (stdlib only, no vector DB, rebuilt in ~50 ms). For a few
             hundred pages of runbooks, keyword search with good chunking beats an embedding
             model you have to host, and you can explain every result.
  3. answer  the top-k chunks go to Claude as numbered sources; the system prompt says
             "answer only from the sources, cite them, say when they don't cover it". The
             answer is structured JSON so the bot can check the citations exist.

Retrieval quality is measured, not assumed: `capstone/eval_rag.py` (hit@1, hit@3, MRR).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "aiops"))

from llm import LLMError, ask  # noqa: E402

CORPUS = [
    "runbooks/*.md",
    "support/kb/*.md",
    "incident/playbook/*.md",
    "incident/postmortems/*.md",
    "docs/week-*/troubleshooting.md",
]
SKIP = {"README.md", "_template.md"}

STOP = set("""a an and are as at be but by can do does for from has have how i if in into is it its
me my no not of on or our so than that the their then there these this to was we what when where
which who why will with you your should would could after before about up out all any""".split())

SYSTEM = """You are the on-call assistant for the sre-shop platform (frontend, orders, catalog,
postgres, incidentbot on EKS). You answer an on-call engineer's question using ONLY the numbered
sources in the message: our runbooks, KB articles, incident playbook, postmortems and
troubleshooting guides.

Rules:
- Every step you give must come from a source. Cite it as [n]. Do not add steps from general
  knowledge; if the sources don't cover something, say so in missing_info.
- Order matters during an incident: mitigation before diagnosis. Lead with what to do now.
- Copy commands and PromQL exactly as the sources write them. Never invent a command.
- Never suggest a destructive action (deleting data, dropping tables, force-pushing, scaling to 0
  in production) unless a source says to, and then say a human must confirm it.
- If the sources disagree, say so and cite both.
- confidence: high if a runbook covers the exact case, medium if you combined sources, low if
  the sources only touch the topic."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "Markdown, numbered steps, with [n] citations"},
        "citations": {"type": "array", "items": {"type": "integer"}},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "missing_info": {"type": "string", "description": "What the sources don't cover; empty if nothing"},
    },
    "required": ["answer", "citations", "confidence", "missing_info"],
    "additionalProperties": False,
}


@dataclass
class Chunk:
    path: str        # repo-relative file
    title: str       # document H1
    heading: str     # section heading ("" for the intro)
    text: str

    @property
    def ref(self) -> str:
        anchor = re.sub(r"[^a-z0-9 -]", "", self.heading.lower()).strip().replace(" ", "-")
        return f"{self.path}#{anchor}" if anchor else self.path


def stem(word: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(word) > len(suf) + 3 and word.endswith(suf):
            return word[: -len(suf)]
    return word


def tokens(text: str) -> list[str]:
    # split CamelCase alert names so "ShopServiceDown" also matches "service down"
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1]


def split_markdown(path: str, text: str) -> list[Chunk]:
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), Path(path).stem)
    chunks: list[Chunk] = []
    heading, buf = "", []

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            chunks.append(Chunk(path, title, heading, body))

    in_code = False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        if not in_code and re.match(r"^#{2,3} ", line):
            flush()
            heading, buf = line.lstrip("#").strip(), []
        elif not in_code and line.startswith("# "):
            continue
        else:
            buf.append(line)
    flush()
    return chunks


def load_corpus(root: Path = ROOT) -> list[Chunk]:
    chunks: list[Chunk] = []
    for pattern in CORPUS:
        for p in sorted(root.glob(pattern)):
            if p.name in SKIP:
                continue
            chunks += split_markdown(str(p.relative_to(root)), p.read_text())
    return chunks


class Index:
    """Okapi BM25. k1 controls term-frequency saturation, b length normalisation."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.6, context: bool = True):
        self.chunks, self.k1, self.b = chunks, k1, b
        # title and heading count twice: "Mitigate" under "ShopServiceDown" should match both words.
        # context=False indexes the body only (the eval shows what that costs).
        meta = (lambda c: f"{c.title} {c.heading} {c.title} {c.heading} ") if context else (lambda c: "")
        self.docs = [Counter(tokens(meta(c) + c.text)) for c in chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.lengths) / max(len(self.lengths), 1)
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        q = set(tokens(query))
        scored = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in q:
                tf = d.get(t, 0)
                if tf:
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avg))
            if s > 0:
                scored.append((s, i))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [(round(s, 3), self.chunks[i]) for s, i in scored[:k]]


_INDEX: Index | None = None


def index() -> Index:
    global _INDEX
    if _INDEX is None:
        _INDEX = Index(load_corpus())
    return _INDEX


def render_sources(hits: list[tuple[float, Chunk]], max_chars: int = 1800) -> str:
    parts = []
    for n, (_, c) in enumerate(hits, 1):
        body = c.text if len(c.text) <= max_chars else c.text[:max_chars] + "\n[...truncated]"
        parts.append(f'<source n="{n}" ref="{c.ref}" title="{c.title} / {c.heading}">\n{body}\n</source>')
    return "\n\n".join(parts)


def answer(question: str, *, k: int = 5, live: bool = False) -> dict:
    hits = index().search(question, k)
    if not hits:
        return {"answer": "", "citations": [], "confidence": "low", "sources": [],
                "missing_info": "No runbook, KB article or guide matches this question.", "dry_run": not live}
    user = f"{render_sources(hits)}\n\nQuestion from on-call: {question}"
    res = ask(SYSTEM, user, schema=SCHEMA, effort="medium", max_tokens=4000, live=live)
    sources = [{"n": n, "ref": c.ref, "score": s} for n, (s, c) in enumerate(hits, 1)]
    if res.dry_run:
        return {"dry_run": True, "sources": sources, "request": res.request, "redactions": res.redactions}
    data = res.data or {}
    bad = [n for n in data.get("citations", []) if not 1 <= n <= len(hits)]
    if bad:  # the model cited a source we never sent: don't trust the answer
        raise LLMError(f"answer cites unknown sources {bad}")
    return {**data, "sources": sources, "usage": res.usage, "dry_run": False}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="show the chunks that match")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    a = sub.add_parser("ask", help="answer with citations (dry run unless --live)")
    a.add_argument("question")
    a.add_argument("-k", type=int, default=5)
    a.add_argument("--live", action="store_true")
    sub.add_parser("sources", help="files and chunk counts in the index")
    args = ap.parse_args(argv)

    if args.cmd == "sources":
        counts = Counter(c.path for c in index().chunks)
        for path, n in sorted(counts.items()):
            print(f"{n:3d}  {path}")
        print(f"{sum(counts.values())} chunks from {len(counts)} files")
    elif args.cmd == "search":
        for n, (score, c) in enumerate(index().search(args.query, args.k), 1):
            first = c.text.strip().splitlines()[0][:100]
            print(f"[{n}] {score:6.2f}  {c.ref}\n           {first}")
    else:
        try:
            out = answer(args.question, k=args.k, live=args.live)
        except LLMError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        if out.get("dry_run"):
            print("DRY RUN (add --live to call Claude). Sources that would be sent:")
            for src in out["sources"]:
                print(f"  [{src['n']}] {src['ref']}  (score {src['score']})")
            print(f"\nRequest size: {len(json.dumps(out.get('request', {})))} chars")
        else:
            print(out["answer"])
            print(f"\nconfidence: {out['confidence']}")
            if out["missing_info"]:
                print(f"not covered: {out['missing_info']}")
            for src in out["sources"]:
                if src["n"] in out["citations"]:
                    print(f"  [{src['n']}] {src['ref']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
