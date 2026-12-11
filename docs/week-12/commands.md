# Week 12 command reference: AI tools and capstone

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, the `capstone/` scripts, `capstone/README.md`, the root README and the CI workflow.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md) ·
[7](../week-07/commands.md) · [8](../week-08/commands.md) · [9](../week-09/commands.md) ·
[10](../week-10/commands.md) · [11](../week-11/commands.md).

- Everything runs on sample data without a cluster or an API key. `LIVE=1` / `--live` calls Claude (a few cents).
- Install once: `pip install -r capstone/requirements.txt` (MCP SDK 2.x, PyYAML, Anthropic SDK).

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make capstone-test` | Tests the RAG bot, triage bot and MCP server. No API calls. | `python3 -m pytest -q capstone/tests` |
| `make rag Q="<question>"` | Searches runbooks, KB articles, the incident playbook, postmortems and troubleshooting guides, and lists the best sections with scores. | `python3 capstone/ragbot.py search "<Q>"` |
| `make rag-ask Q="<question>"` | Answers from those documents with citations. Dry run by default (shows the sources and request); `LIVE=1` calls Claude. | `python3 capstone/ragbot.py ask "<Q>" [--live]` |
| `make rag-eval` | Measures retrieval on 26 test questions (hit@1, hit@3, MRR) and writes the report. | `python3 capstone/eval_rag.py` → `capstone/reports/rag-eval.md` |
| `make triage` | Turns an Alertmanager payload into triage notes. Uses sample evidence by default; `LIVE=1` reads Prometheus and git. `PAYLOAD=` picks another file. | `python3 capstone/triage.py <payload> --evidence capstone/samples/evidence.json --changes capstone/samples/changes.json` (or `--prom <PROM> --changes-from-git`) |
| `make triage-serve` | Runs the triage bot as an Alertmanager webhook receiver on port 8095. `BOT=` also posts each note to the incident bot. | `python3 capstone/triage.py serve --port 8095 --prom <PROM> [--post <BOT>]` |
| `make mcp` | Runs the `sre-ops` MCP server on stdio (what Claude Code starts). | `python3 capstone/mcp_server.py` |
| `make mcp-smoke` | Starts the MCP server the way a client does and calls its tools on sample data. | `OPS_OFFLINE=1 python3 capstone/mcp_smoke.py` |

Examples: `make rag Q="pods stay pending and karpenter launches nothing"`, `make rag-ask Q="catalog pods are OOMKilled, how do I mitigate?" LIVE=1`, `make triage-serve BOT=http://localhost:8090`, `make capstone-test rag-eval mcp-smoke`.

---

## 2. Runbook RAG bot (`capstone/ragbot.py`, `capstone/eval_rag.py`)

| Command | What it does |
|---|---|
| `python3 capstone/ragbot.py sources` | What's indexed: each file and how many sections it was split into. |
| `python3 capstone/ragbot.py search "<query>" -k 5` | The top `k` sections with scores and their first line. |
| `python3 capstone/ragbot.py ask "<question>" [-k 5] [--live]` | Sends the top sections as numbered sources and asks for an answer with citations. Rejects answers that cite a source it never sent. |
| `python3 capstone/eval_rag.py --stdout` | Prints the eval instead of writing the report. |
| `ant auth login` | Signs in for live calls (or set `ANTHROPIC_API_KEY`). |

## 3. Triage bot (`capstone/triage.py`)

| Command | What it does |
|---|---|
| `python3 capstone/triage.py capstone/samples/alertmanager-webhook.json --evidence capstone/samples/evidence.json --changes capstone/samples/changes.json` | The sample: 9 alerts → 3 incidents, catalog as likely root cause, evidence table, the suspect change, runbook steps. |
| `python3 capstone/triage.py <payload.json> --prom http://localhost:9090 --changes-from-git` | Live evidence: five PromQL checks per service at the incident start, and commits to `deploy/` and `k8s/` in the 2 hours before. |
| `... --summary [--live]` | Adds a 4-line channel update written by Claude from the note (dry run without `--live`). |
| `... --post http://localhost:8090` | Adds the note to the open incident in the incident bot. |
| `python3 capstone/triage.py serve --port 8095 --prom <url> --post <bot-url>` | Webhook receiver: Alertmanager posts to it, it triages and posts notes. |
| `git log -- deploy k8s` | What `--changes-from-git` reads: in GitOps, this is the production change log. Run `git pull` first so it's current. |
| `make compose-up obs-up` | Starts the shop and monitoring locally for the live run. |
| `make fault ...` then `make triage LIVE=1` | Breaks something, waits for alerts, then triages the real thing. |
| `make am-test` | After adding the `triage-bot` receiver (with `continue: true`) to Alertmanager, checks routing still works. |
| `kubectl -n monitoring port-forward svc/kps-prometheus 9090` | On EKS, gives the bot and the MCP server a local Prometheus URL. |

## 4. MCP ops server (`capstone/mcp_server.py`)

| Command | What it does |
|---|---|
| `python3 capstone/mcp_server.py` | Starts the server on stdio. Reads `PROM_URL`, `ALERTMANAGER_URL`, `INCIDENTBOT_URL`; `OPS_OFFLINE=1` serves sample data. |
| `claude mcp add sre-ops -e PROM_URL=http://localhost:9090 -e ALERTMANAGER_URL=http://localhost:9093 -e INCIDENTBOT_URL=http://localhost:8090 -- python3 /path/to/capstone/mcp_server.py` | Registers the server with Claude Code. `-e` sets environment variables for it; everything after `--` is the command Claude Code runs. Use absolute paths. |
| `claude mcp add sre-ops -e OPS_OFFLINE=1 -- python3 capstone/mcp_server.py` | The offline version, for demos without a cluster. |
| `claude mcp list` | Registered servers and whether they connect. |
| `claude mcp get sre-ops` | One server's command and environment, to check paths and variables. |
| `npx @modelcontextprotocol/inspector python3 capstone/mcp_server.py` | The MCP Inspector: a web UI to call each tool and see the raw messages. |
| `python3 capstone/mcp_smoke.py` | Python client that starts the server over stdio, lists the 10 tools and calls the read tools. |

## 5. Portfolio clean-up (before you share the repo)

| Command | What it does |
|---|---|
| `git log -p \| grep -i -E 'AKIA\|secret\|password'` | Searches the whole history for AWS access keys and words that suggest secrets. |
| `git log -p \| grep -E 'AKIA\|[0-9]{12}'` | Also catches 12-digit AWS account IDs. |
| `gitleaks detect` | A dedicated secret scanner, more thorough than grep. |
| `make cost` / `make down` | Make sure nothing is left running before you publish a repo that tells others how to build it. |

---

## 6. CI (`validate.yml`, new `capstone` job)

| Command | What it does |
|---|---|
| `pip install -r capstone/requirements.txt pytest ruff` | Installs the MCP SDK and test tools. |
| `ruff check capstone` | Lints the code. |
| `pytest -q capstone/tests` | Tests, including "retrieval hit@3 is at least 90%" and "the eval report is current". |
| `OPS_OFFLINE=1 timeout 120 python3 capstone/mcp_smoke.py > /dev/null` | Starts the MCP server and talks to it over stdio, like a real client. `timeout` stops a hung server from blocking CI. |
| `python3 capstone/triage.py capstone/samples/alertmanager-webhook.json --evidence ... --changes ... > /dev/null` | The triage bot still runs end to end on the sample. |
