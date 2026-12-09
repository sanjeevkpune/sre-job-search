# aiops/: AIOps and LLMs for production support (week 11)

| File | What it does | Runs offline? |
|---|---|---|
| `anomaly.py` | Five anomaly detectors (static, z-score, MAD, EWMA, seasonal) and a labelled benchmark → [reports/anomaly-detection.md](reports/anomaly-detection.md) | yes |
| `../deploy/helm/sre-shop/files/prometheus/shop-anomaly.yml` | The winning seasonal detector in PromQL + `ShopTrafficAnomaly` (ticket) | promtool tests |
| `correlate.py`, `topology.yaml` | Alert storm → incidents with a likely root cause, by time + dependency graph (or Tempo's service graph) | yes |
| `redact.py` | Strips emails, cards, keys, tokens, passwords, phones, IPs before anything goes to an LLM | yes |
| `llm.py` | Claude API wrapper: redaction, prompt caching, structured outputs, refusal fallback, dry run by default | dry run |
| `prompts/` | **The prompt library** (Saturday deliverable): 12 support prompts with schemas, guardrails, evaluation checklists, examples → [prompts/README.md](prompts/README.md) | render / dry run |
| `promptlib.py` | list / show / render / run / check the library | yes |
| `eval_classify.py`, `evals/tickets.jsonl` | Measures the classification prompt against a keyword baseline → [reports/ticket-eval.md](reports/ticket-eval.md) | baseline yes, LLM needs `--live` |

```bash
make ai-test                         # all tests, no API calls
make ai-anomaly ai-correlate         # benchmark and correlation demo
make prompts                         # the library
make prompt NAME=incident-summary    # show + dry run (the exact request, redacted)
make prompt NAME=incident-summary LIVE=1   # call Claude: `ant auth login` or ANTHROPIC_API_KEY first
make ai-eval LIVE=1                  # run the classification eval through the LLM (48 small requests)
```

Live calls need `pip install -r aiops/requirements.txt` and credentials (`ant auth login`, or set
`ANTHROPIC_API_KEY`). The default model is `claude-opus-5-5`; set `AIOPS_MODEL` to change it.

Ground rules used everywhere here: redact first, dry run by default, schema for anything a program
reads, a human approves anything that reaches customers or changes systems, and measure a prompt
before you trust it.
