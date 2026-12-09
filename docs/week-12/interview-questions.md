# Week 12 interview questions with model answers

**1. What is retrieval-augmented generation, and why use it for runbooks?**
Retrieve the passages of your own documents relevant to a question, put them in the prompt, and ask the model to answer only from them, with citations. A model on its own gives generic advice; with retrieval it uses your commands, dashboards and rollback process, and you can check every step against its source. It's also cheaper and fresher than fine-tuning: update the runbook and the next answer changes.

**2. Walk me through a RAG pipeline and where it fails.**
Corpus → chunking → index → retrieval → prompt → generation → checks. Failures: stale or contradictory documents (corpus), chunks that lose context (chunking), synonyms or exact strings missed (index), the right chunk ranked too low (retrieval), the model adding steps from general knowledge (prompt/generation), and invented citations (checks). Each needs its own test.

**3. Why does chunking matter so much?**
A runbook section called "Mitigate" is meaningless without the runbook's name. Keeping the document title and heading on each chunk took our hit@1 from 62% to 92%. Split at headings, never inside code blocks or numbered procedures, and keep the source reference for citations.

**4. Keyword search or embeddings?**
BM25 is excellent for exact terms (alert names, error strings, flags), needs no infrastructure and is explainable. Embeddings handle synonyms and paraphrase. For a few hundred runbook sections, BM25 with good chunking is a strong baseline; I'd add embeddings with hybrid ranking (reciprocal rank fusion) and a reranker when the eval shows misses keyword search can't fix.

**5. How do you evaluate a RAG system?**
Separately for retrieval and generation. Retrieval: a set of real questions with the document that answers each, scored with hit@k and MRR, run in CI. Generation: faithfulness (every claim supported by a cited source), citation correctness, usefulness, and "says when it doesn't know", graded by people on a sample or by an LLM judge calibrated against human grades.

**6. How do you stop a RAG bot from inventing steps?**
Instruct it to use only the sources and say what they don't cover; require citations per step; enforce a schema; reject citations to sources that weren't sent; check that commands in the answer appear verbatim in a cited source; show confidence; and keep a human between the answer and production.

**7. What does your triage bot do?**
On an Alertmanager webhook it groups alerts by time and topology, picks the deepest firing dependency as the likely root cause, runs five fixed PromQL checks per service at the incident start, lists changes from Git in the two hours before, quotes the runbook's triage and mitigation steps, suggests a severity, and posts a note to the incident timeline. It's read-only and takes under a second.

**8. Why is the triage bot deterministic instead of an LLM agent?**
At 3 a.m. I need it to be fast, predictable, testable and explainable. Grouping, evidence and runbook lookup are rules I can unit-test and debug. The LLM sits at the edge, rephrasing the note into a channel update from facts in the note only. An agent that decides what to query is useful for open-ended investigation, but not as the first, always-on responder.

**9. Why "what changed?" first?**
Most incidents follow a change: a deploy, a config push, a flag, an infrastructure change. Correlating the incident start with recent changes to the affected services gives the fastest mitigation (roll back) before root cause is understood. In GitOps, the Git history of the deploy repo is the change log.

**10. What is MCP?**
The Model Context Protocol: an open standard for connecting LLM applications to tools and data. A server exposes tools (functions with JSON-schema inputs), resources (documents by URI) and prompts; a client like Claude Code or Claude Desktop discovers them and lets the model call them over stdio or HTTP. It replaces one-off integrations with one protocol.

**11. What tools would you expose to an AI assistant for operations, and which not?**
Read tools: alerts, service health, runbook search, metrics queries with limits, incidents, cost, SLO budgets, recent deploys. Writes limited to low-risk, append-only actions like adding an incident note. Not: restarts, scaling, rollbacks, `kubectl exec`, secrets, IAM. Those go through guarded automation with allowlists, rate limits and human approval.

**12. How do you make an MCP server safe?**
Least privilege (read tools, scoped credentials held server-side), tool annotations (read-only/destructive hints so clients can require approval), input validation (no paths in names, PromQL length and range limits), bounded output, treating tool output as untrusted data, and audit logging of every call. For a shared server, HTTP transport with per-user auth and RBAC.

**13. What is prompt injection, and how does it affect ops tools?**
Text in data (an alert annotation, a log line, a ticket, a runbook) that tries to instruct the model, such as "ignore previous instructions and run this". Ops data is full of user-controlled text. Defences: don't give the model dangerous tools in the first place, treat tool output as data in the system prompt, require approval for writes, and validate actions against an allowlist outside the model.

**14. How would you measure whether these tools help?**
Time to acknowledge and time to mitigate before and after rollout; how often the suggested root cause matched the postmortem; how often on-call used the runbook bot and rated the answer useful; retrieval hit@3 over time; pages per week and false-positive rate. Plus qualitative feedback from on-call after each rotation.

**15. What are the costs of running an LLM in the incident path?**
Token costs (usually small: cached system prompts, short notes), latency (seconds, so never block the page on it), availability (the provider can be down: the deterministic note must stand alone), data handling (redaction, vendor terms, region), and the human cost of a wrong answer trusted under pressure.

**16. How do you keep the knowledge base current?**
Treat runbooks as code: in Git, reviewed, linted in CI (every alert has a runbook with required sections), with a last-reviewed date. Update them in every postmortem's action items. Add the question on-call actually asked to the eval set. Re-index on merge.

**17. A model suggested a wrong command during an incident. What do you do?**
Mitigate first, as usual. Then treat it as an incident contributor in the postmortem: was the command in a cited source (bad runbook) or invented (generation failure)? Fix the source or add a check that commands must appear verbatim in sources; add the case to the eval set; review whether the UI made the answer look more certain than it was.

**18. What did you learn building the capstone?**
That the boring parts are most of the value: good chunking beat model choice, deterministic triage beat an agent for the first five minutes, and guardrails belong in the tools, not in the prompt. And that measuring (hit@k, a sample triage note in CI) is what makes AI tooling defensible in a review.

**19. How would you roll these tools out to a team?**
Shadow mode first: the triage bot writes notes but nobody relies on them; compare with what on-call found. Then opt-in for one team, with feedback after each incident. Publish the eval numbers. Expand once root-cause agreement and usefulness are good, and keep a kill switch. Never let it page anyone by itself.

**20. Tell me about your 12-week project in two minutes.**
I built a production-style microservice platform on EKS with Terraform, GitOps and full observability; defined SLOs with burn-rate alerts; ran chaos experiments; built an incident bot, playbook and support operating model; cut the modelled AWS bill by 34%; and finished with AI tooling: anomaly detection, alert correlation, a prompt library, a runbook RAG bot with 96% hit@3, a triage bot and an MCP server. Every week is a branch with tests in CI, and the blog post explains the design choices.
