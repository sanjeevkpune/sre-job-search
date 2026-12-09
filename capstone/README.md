# capstone/: AI tools for operations (week 12)

Three tools that put the previous eleven weeks to work during an incident. Each one is small
enough to read in one sitting, runs free on sample data, and is tested in CI.

| Tool | What it does | Run it |
|---|---|---|
| [ragbot.py](ragbot.py) | Runbook RAG bot: answers on-call questions from our runbooks, KB, playbook, postmortems and troubleshooting guides, with citations | `make rag Q="orders breaker open"`, `make rag-ask Q="..."` |
| [triage.py](triage.py) | Triage bot: Alertmanager webhook in, triage note out (grouped incidents, likely root cause, evidence, recent changes, runbook steps) | `make triage`, `make triage-serve` |
| [mcp_server.py](mcp_server.py) | `sre-ops` MCP server: lets Claude Code / Claude Desktop query alerts, health, runbooks, cost and SLO budgets safely | `make mcp-smoke`, `claude mcp add ...` |

```
                     ┌───────────── runbooks/ support/kb/ incident/ docs/*/troubleshooting.md
                     │                          │
                     │                    ragbot.py (BM25 over chunks) ── eval_rag.py (hit@3 96%)
                     │                          │
 Alertmanager ──► triage.py ──► triage note ──► incident bot timeline (week 7)
   (webhook)         │   ▲
                     │   └── Prometheus (5 checks), git log deploy/ (changes), aiops/correlate.py
                     │
 Claude Code ──MCP──► mcp_server.py ── same functions, read-only tools + one note-writing tool
```

## Quick start (no lab, no API key)

```bash
pip install -r capstone/requirements.txt
make capstone-test          # 24+ tests
make rag Q="catalog pods OOMKilled"
make rag-eval               # -> reports/rag-eval.md
make triage                 # sample alert storm -> reports/triage-sample.md shape
make mcp-smoke              # starts the MCP server over stdio and calls the tools
```

With the lab running (`make compose-up obs-up`, or EKS + port-forwards):

```bash
make triage LIVE=1                                        # evidence from Prometheus, changes from git
make triage-serve BOT=http://localhost:8090               # Alertmanager receiver; notes -> incident bot
claude mcp add sre-ops -e PROM_URL=http://localhost:9090 \
  -e ALERTMANAGER_URL=http://localhost:9093 -e INCIDENTBOT_URL=http://localhost:8090 \
  -- python3 capstone/mcp_server.py
```

LLM calls (`make rag-ask LIVE=1`, `triage.py --summary --live`) go through `aiops/llm.py`: inputs
are redacted, the system prompt is cached, output is schema-checked, and nothing is sent without
`--live`. Credentials: `ant auth login` (or set `ANTHROPIC_API_KEY`).

## Design rules (and why)

1. **Read first, write last.** Every tool reads. The only write is a note on an incident timeline.
   Restarts, rollbacks and scaling stay with a human or with the guarded remediation engine (week 8).
2. **Deterministic core, LLM at the edge.** Grouping, root cause, evidence and runbook lookup are
   plain code you can test. The LLM only phrases things (an answer from sources, a channel update).
3. **Cite or say "not covered".** The RAG bot refuses citations to sources it never sent.
4. **Measure retrieval.** `eval_rag.py` runs in CI; a new runbook that breaks retrieval fails the build.
5. **Samples for every input.** Each tool runs offline, so CI and interviews don't need a cluster.

## Files

```
ragbot.py        chunking, BM25 index, answer() with citations
eval_rag.py      retrieval eval -> reports/rag-eval.md
triage.py        triage pipeline, Markdown note, incident-bot poster, webhook receiver
mcp_server.py    MCP server (mcp SDK v2, MCPServer), 10 tools + runbook:// resource
mcp_smoke.py     stdio client that exercises the server like Claude Code would
evals/           rag-questions.jsonl (26 on-call questions + the file that answers each)
samples/         alertmanager-webhook.json, evidence.json, changes.json
reports/         rag-eval.md, triage-sample.md
blog/            the week-12 blog post draft
tests/           test_capstone.py
```
