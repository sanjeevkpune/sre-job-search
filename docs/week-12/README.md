# Week 12: AI tools and capstone

> **Goal for Saturday:** a portfolio repo and a blog post. The repo shows a production-style
> platform you built and operated over 12 weeks; this week adds three AI tools that use it:
> a **runbook RAG bot** that answers on-call questions with citations, a **triage bot** that turns an
> alert storm into a triage note in under a second, and an **MCP ops server** that lets an AI
> assistant look at alerts, health, runbooks and cost safely. The blog post tells the story.

| | |
|---|---|
| **Branch** | `week-12` (built on `week-11`) |
| **New** | `capstone/` (ragbot.py, eval_rag.py, triage.py, mcp_server.py, mcp_smoke.py, evals, samples, reports, blog post draft, tests) |
| **Changed** | CI job `capstone`; Make targets `capstone-test rag rag-ask rag-eval triage triage-serve mcp mcp-smoke`; chart 0.12.0; root README |
| **Deliverable** | the repo on `main` + [capstone/blog/from-support-to-sre.md](../../capstone/blog/from-support-to-sre.md) published |
| **Runs free locally** | everything except `--live` LLM calls |

## The idea in one picture

```
               runbooks, KB, playbook, postmortems, troubleshooting guides (weeks 1-11)
                                   │
                          ragbot.py: chunk + BM25 ──── eval: hit@3 96%
                                   │
 Alertmanager ──webhook──► triage.py ──► triage note ──► incident bot timeline
                              │  (correlate, 5 checks, git changes, runbook)
                              │
 Claude Code ──── MCP ────► mcp_server.py: 9 read tools + 1 note tool
```

Design rule for the week: **deterministic core, LLM at the edge, read before write.**

---

## Monday: retrieval for runbooks

**Study:** [tutorials/rag-for-runbooks.md](tutorials/rag-for-runbooks.md).

1. `pip install -r capstone/requirements.txt`, then `make capstone-test`.
2. `python3 capstone/ragbot.py sources`: what's indexed? About 270 sections from 30 files.
3. `make rag Q="pods stay pending and karpenter launches nothing"`. Try five questions from your own
   on-call memory. Which miss?
4. `make rag-eval` and read [capstone/reports/rag-eval.md](../../capstone/reports/rag-eval.md). Why does the
   body-only index lose 30 points of hit@1?

## Tuesday: answers with citations

1. `make rag-ask Q="catalog pods are OOMKilled, how do I mitigate?"`: read the dry-run request. Find
   the numbered sources, the rules in the system prompt, the cache marker and the schema.
2. With credentials (`ant auth login`, or an API key): `make rag-ask Q="..." LIVE=1`. Check every cited
   step against the runbook. Ask something the runbooks don't cover: does it say so?
3. Fix the miss in the eval (`ShopDependencyFailing`, rank 7) by editing the **runbook**. Re-run `make rag-eval`.

## Wednesday: the triage bot

**Study:** [tutorials/triage-bot.md](tutorials/triage-bot.md).

1. `make triage`. Compare the note with [capstone/reports/triage-sample.md](../../capstone/reports/triage-sample.md).
   Why is catalog the root cause? Which change is the suspect?
2. Lab running (`make compose-up obs-up`): `make fault` from week 3/6, wait for alerts, then
   `make triage LIVE=1`. Then run it as a receiver: `make triage-serve BOT=http://localhost:8090` and add
   the `triage-bot` receiver from the tutorial to Alertmanager.
3. Add a sixth check (CPU throttling) with a test.

## Thursday: the MCP ops server

**Study:** [tutorials/mcp-ops-server.md](tutorials/mcp-ops-server.md).

1. `make mcp-smoke`: the server starts over stdio and answers a real client.
2. `claude mcp add sre-ops -e OPS_OFFLINE=1 -- python3 capstone/mcp_server.py`, then ask Claude Code:
   "What's firing, what's the likely cause, and what should I do first?" Note which tools it calls.
3. Try to make it misbehave: ask for 30 days of raw data, or for a runbook called `../../etc/passwd`.
4. Add the `recent_deploys` tool from the tutorial's exercise.

## Friday: interview practice and portfolio

[interview-questions.md](interview-questions.md), [troubleshooting.md](troubleshooting.md),
[tutorials/portfolio-and-blog.md](tutorials/portfolio-and-blog.md).
Prepare a 2-minute walk-through of each tool, with one number in each.

## Saturday: deliverable

1. Merge `week-12` into `main` (or make `week-12` the default branch), check CI is green, add badges.
2. Rewrite the root README top section for a reviewer: one-line pitch, architecture, results with numbers.
3. Finish the blog post draft with your own incident stories, publish it, link it from the README and LinkedIn.
4. Record a 3-minute demo: `make triage`, `make rag Q=...`, and Claude Code using the MCP server offline.

## Done when

- [ ] `make capstone-test rag-eval mcp-smoke` pass; CI green on `main`
- [ ] You can explain chunking, BM25 and hit@k, and when you'd add embeddings
- [ ] You can explain why the triage bot is deterministic and where the LLM sits
- [ ] You can list the MCP server's guardrails and why each exists
- [ ] Repo pinned, README tells the story in two minutes, blog post published

## Files changed this week

```
capstone/ ragbot.py eval_rag.py triage.py mcp_server.py mcp_smoke.py requirements.txt README.md
          evals/rag-questions.jsonl samples/ reports/ blog/from-support-to-sre.md tests/
docs/week-12/
.github/workflows/validate.yml (capstone job), Makefile, deploy/helm/sre-shop/Chart.yaml, README.md
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
