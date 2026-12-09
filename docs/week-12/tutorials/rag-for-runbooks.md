# RAG for runbooks: answering on-call questions from your own documents

Retrieval-augmented generation (RAG) means: before asking the model, **retrieve** the passages of
your own documents that are relevant, put them in the prompt, and tell the model to answer only from
them. The model brings language; your runbooks bring the facts. Without retrieval, a model answering
"orders says the circuit breaker to catalog is open, what now?" gives generic advice that ignores
your dashboards, your commands and your rollback process.

This tutorial follows `capstone/ragbot.py` and `capstone/eval_rag.py`.

## 1. The pipeline

```
documents ──► chunk ──► index ──► search(question) ──► top-k chunks ──► prompt ──► answer + citations
                                       ▲                                              │
                                  eval questions ◄──── measure hit@k ────────────────┘ (check citations)
```

Every step can fail on its own, so each is a separate function you can test:

| Step | Our choice | Common alternative | Failure it causes when wrong |
|---|---|---|---|
| Corpus | runbooks, KB, playbook, postmortems, troubleshooting guides | wiki export, tickets, Slack | stale or contradictory answers |
| Chunking | split at `##`/`###`, keep doc title + heading | fixed 500-token windows | "Mitigate" with no idea which alert |
| Index | BM25 (keyword), stdlib | embeddings + vector DB | misses on synonyms (BM25) or exact error strings (embeddings) |
| k | 5 | 3-20 | too few: answer missing; too many: noise, cost |
| Prompt | numbered `<source>` tags, "only from sources", JSON with citations | free text | uncited, invented steps |
| Check | citations must be 1..k | none | the model cites a source it never saw |

## 2. Chunking is most of the quality

A runbook section like

```markdown
## Mitigate
- CrashLoopBackOff after a deploy → roll back ...
```

means nothing alone: *which* runbook? `split_markdown()` keeps the document title (`ShopServiceDown`)
and the heading (`Mitigate`) on every chunk and the index counts them twice. The eval shows the effect:

| Index | hit@1 | hit@3 | MRR |
|---|---:|---:|---:|
| chunks with title + heading | 92% | 96% | 0.95 |
| chunk body only | 62% | 85% | 0.73 |

Other chunking rules that matter for operational docs:

- **Never split inside a code block.** A `## ` inside a fenced block is not a heading (`in_code`).
- **Keep tables and numbered steps whole.** A half-procedure is worse than none.
- **Keep the source reference** (`file#section`) on each chunk, so answers can link back.

## 3. BM25 in ten lines

BM25 scores a chunk for a query by summing, over the query words:

```
idf(word) × tf × (k1 + 1) / (tf + k1 × (1 − b + b × len/avg_len))
```

- **idf**: rare words (`OOMKilled`, `Karpenter`) matter more than common ones (`service`).
- **tf saturation (k1)**: the 10th mention of a word adds little.
- **length normalisation (b)**: long chunks don't win just by being long.

`tokens()` lowercases, drops stop words, crudely stems (`restarting` → `restart`) and splits CamelCase
alert names, so `ShopServiceDown` also matches "service down".

### Keyword or embeddings?

| | BM25 | Embeddings |
|---|---|---|
| Exact error strings, alert names, flags | excellent | can miss |
| Synonyms ("OOM" vs "out of memory") | misses unless written | good |
| Infra | none | model + vector store |
| Explainability | you can see the matching words | opaque |
| Cost | free | per-token embedding + hosting |

For a few hundred runbook sections, BM25 with good chunking is a strong baseline. Production systems
often use **hybrid search** (BM25 + embeddings, merged with reciprocal rank fusion) and a **reranker**.
Add those when the eval shows misses that keyword search can't fix, not before.

## 4. The prompt

`ragbot.SYSTEM` is written for incidents:

- only steps from the sources, each cited as `[n]`;
- mitigation before diagnosis;
- copy commands exactly, never invent one;
- no destructive actions unless a source says so, and then flag human confirmation;
- say what the sources don't cover (`missing_info`);
- a `confidence` enum the UI can show.

Sources go in XML-style tags with their number and reference, and the question goes **after** the
sources (models use long context best when the question comes last). The system prompt is cached, so
repeated questions pay full price only for the sources and the question.

## 5. Checking the answer

The output is JSON (`SCHEMA`) enforced by structured outputs. `answer()` then rejects any citation
outside `1..k`. That catches the most dangerous failure: a confident step with a made-up source. Other
checks worth adding in production: every command in the answer appears verbatim in a cited source,
and answers with `confidence: low` are shown with a warning.

## 6. Measuring retrieval

`capstone/evals/rag-questions.jsonl` has 26 questions written the way on-call types them, each with
the file that answers it. `make rag-eval` reports:

- **hit@1**: right file first;
- **hit@3**: right file in the top 3;
- **MRR** (mean reciprocal rank): 1 for first, 0.5 for second, 0.33 for third, 0 for a miss.

CI fails if hit@3 drops below 90%. When a question misses (our `ShopDependencyFailing` question ranks 7),
first fix the **document**: add the words people use (the error message, the symptom) to the runbook.
That improves both the bot and humans searching the wiki.

Measure generation separately (is the answer faithful to the sources, does it cite them, is it useful),
with a small human-graded set or an LLM judge checked against human grades.

## 7. Keeping it current

- Re-index on every merge (it takes milliseconds here; a CI job for larger corpora).
- Add a `Last reviewed:` line to each runbook and down-rank stale ones.
- After every incident, add the question on-call actually asked to the eval set.
- Postmortems are sources too: "has this happened before?" is the most valuable on-call question.

## Try it

```bash
make rag Q="pods stay pending and karpenter launches nothing"
make rag-ask Q="catalog pods are OOMKilled, how do I mitigate?"       # dry run: see the sources and request
make rag-ask Q="..." LIVE=1                                          # with credentials
make rag-eval
```

Exercise: add a question that misses, then fix it by editing the runbook (not the code). Re-run the eval.
