# Week 12 troubleshooting scenarios

### 1. `ModuleNotFoundError: No module named 'mcp'`
- `pip install -r capstone/requirements.txt` in the same Python you run (`python3 -m pip ...`, or the venv).
- Claude Code starts the server with the command you gave it: use the venv's absolute path
  (`/path/.venv/bin/python capstone/mcp_server.py`), not a bare `python3` that lacks the package.

### 2. `No module named 'mcp.server.fastmcp'`
- That's code written for the MCP SDK 1.x. In 2.x `FastMCP` is `mcp.server.mcpserver.MCPServer` and other
  APIs changed. Port the code (see the SDK's v2 migration guide) or pin `mcp<2` for the old code.
  This repo targets `mcp>=2.3,<3`.

### 3. Claude Code shows the server as failed / no tools
- Run `make mcp-smoke`. If that works, the server is fine and the client config is wrong: check `claude mcp list`,
  the absolute paths, and the env vars (`claude mcp get sre-ops`).
- Anything printed to **stdout** breaks the stdio protocol. Log to stderr only. A stray `print()` in an imported
  module is the usual culprit.
- Relative paths: the client may start the server from another directory. The server resolves files from
  its own location (`ROOT = Path(__file__)...`), keep it that way.

### 4. MCP tools return "offline mode" with the lab running
- `PROM_URL` / `ALERTMANAGER_URL` / `INCIDENTBOT_URL` aren't set in the server's environment (pass them with `-e`
  in `claude mcp add`), or `OPS_OFFLINE=1` is still set.
- On EKS, the URLs need port-forwards (`kubectl -n monitoring port-forward svc/kps-prometheus 9090`).

### 5. `prom_query` refuses a query
- That's the guardrail: ranges over 24 h, queries over 500 characters, and `{__name__=~".+"}` are refused.
  Use a recording rule (`service:http_errors:ratio_rate5m`) or a shorter range. Change `MAX_RANGE_HOURS`
  only if Prometheus can take it.

### 6. The RAG bot returns the wrong runbook
- `make rag Q="..."` shows the ranked sections with scores. Does the right document use the words in the
  question? Add the symptom or error message to the runbook (it helps humans too).
- A new file isn't indexed: is it in a `CORPUS` glob and not named `README.md` / `_template.md`?
  `python3 capstone/ragbot.py sources` lists what's in.
- Add the question to `capstone/evals/rag-questions.jsonl` so it stays fixed.

### 7. `test_retrieval_eval_is_good_and_report_is_current` fails in CI
- You changed a runbook, KB article or troubleshooting guide, so the ranks changed. Run `make rag-eval` and
  commit `capstone/reports/rag-eval.md`. If hit@3 dropped below 90%, fix the documents before merging.

### 8. `ragbot ask --live` errors with "answer cites unknown sources"
- The model cited a source number that wasn't sent. That's the check working: retry once; if it repeats,
  lower `-k` noise or look for a source whose text contains `[n]`-style references that confuse it.

### 9. Live calls fail: authentication, rate limits, network
- "no valid credentials": `ant auth login`, or set `ANTHROPIC_API_KEY`.
- "rate limited": the SDK already retried; wait, or batch less.
- "could not reach the API": proxy or egress rules. The deterministic parts don't need the network.

### 10. Triage note says `n/a` for every check
- Prometheus unreachable or wrong URL (`--prom`), or the recording rules aren't loaded (week 3: `make rules-test`,
  check Status → Rules). Query one by hand: `service:http_errors:ratio_rate5m`.
- On EKS the container label differs: `kube_pod_container_status_restarts_total` needs kube-state-metrics (kps installs it).

### 11. Triage picks the wrong root cause
- Read the `reason` line. Check `aiops/topology.yaml`: a missing edge splits incidents, a wrong edge blames the
  wrong service. Generate it from Tempo (`--topology-from`) if the declared graph is stale.
- Shared hidden dependencies (DNS, a node, the database) make callers look like causes. That's why it says "likely".

### 12. Triage shows no changes although we deployed
- `--changes-from-git` reads commits to `deploy/` and `k8s/` in **this clone**: `git pull` first, or the deploy went
  around Git (a manual `kubectl` change, which is the real finding).
- Timezones: commit times and alert times are compared as aware datetimes; a change file needs offsets (`+05:30`).

### 13. Triage notes don't appear in the incident bot
- `--post` needs an open incident; the bot attaches to the one for the root service, else the newest open one.
- Note text over 2000 characters is rejected by the bot's API: the compact render trims it; custom notes must too.
- The receiver must be reachable from Alertmanager: in compose, use `host.docker.internal:8095` (Linux:
  add `extra_hosts: ["host.docker.internal:host-gateway"]`).

### 14. Alertmanager sends to the triage bot but the incident bot stops getting pages
- The triage route lacks `continue: true`, so routing stops there. Add it and run `make am-test`.

### 15. The blog post or README leaks something
- Before publishing: search history for keys and account IDs (`gitleaks detect`, or `git log -p | grep -E 'AKIA|[0-9]{12}'`),
  replace real names and employer details with placeholders, and remove screenshots that show account IDs,
  internal hostnames or customer data. If a secret was ever pushed, rotate it; rewriting history is not enough.
