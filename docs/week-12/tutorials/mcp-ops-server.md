# MCP: giving an AI assistant safe access to operations data

The **Model Context Protocol** (MCP) is an open standard for connecting LLM applications to tools
and data. An MCP **server** exposes *tools* (functions the model may call), *resources* (documents
the client may attach) and *prompts*. An MCP **client** (Claude Code, Claude Desktop, IDE assistants,
your own agent) discovers them and lets the model use them.

For operations this means: instead of copying `kubectl` output and dashboards into a chat, the
assistant calls `list_alerts()`, `service_health("orders")` and `search_runbooks("breaker open")`
itself, and you control exactly what it can see and do.

## 1. Concepts

| Term | Meaning | In `capstone/mcp_server.py` |
|---|---|---|
| Server | a process exposing capabilities | `MCPServer("sre-ops", instructions=...)` |
| Tool | a function with a JSON-schema input, called by the model | 10 `@mcp.tool` functions |
| Tool annotations | hints for the client: read-only, destructive, idempotent, open-world | `readOnlyHint=True` on 9 tools |
| Resource | data addressed by URI the client can read/attach | `runbook://{alertname}` |
| Instructions | server-level guidance shown to the model | "Start with list_alerts or triage_alerts..." |
| Transport | how client and server talk | stdio (local subprocess); Streamable HTTP for remote |

The Python SDK used here is **`mcp` 2.x**. In 2.x the high-level class is
`mcp.server.mcpserver.MCPServer` (1.x called it `FastMCP`; code written for 1.x needs the
migration guide). Type hints and docstrings become the tool's input schema and description:

```python
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

mcp = MCPServer("sre-ops", instructions="...")

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def service_health(service: str) -> dict:
    """Five checks for one service: up, error_ratio, p95_s, restarts_1h, breaker."""
    ...

if __name__ == "__main__":
    mcp.run()          # stdio
```

## 2. The tools and why each exists

| Tool | Question it answers | Notes |
|---|---|---|
| `list_alerts` | what's firing? | Alertmanager `/api/v2/alerts` (active, not silenced) |
| `triage_alerts` | what's the likely cause? | the triage bot, as Markdown |
| `service_health` | is this service OK? | the triage bot's 5 checks with meanings |
| `search_runbooks` / `get_runbook` | what do we do? | the RAG index; strict name check, no paths |
| `prom_query` | anything else in metrics | guarded, see below |
| `cost_by_service` | what does it cost? | week-9 cost model |
| `error_budget` | how bad is this burn? | week-5 arithmetic |
| `list_incidents` | what's open? | incident bot |
| `add_incident_note` | record a finding | the **only** write; never changes status |

Descriptions are written for the model: when to use the tool, what the fields mean, and hints like
"prefer recording rules". Good descriptions are the difference between an assistant that calls the
right tool and one that guesses.

## 3. Guardrails

An LLM with tools is an automated user with unusual failure modes: it may loop, send huge queries,
follow instructions found in data, or call a tool you didn't expect. Defences, from this server:

1. **Least privilege by design.** Read tools only, plus one append-only note. No restart, scale,
   rollback or `kubectl exec`. Those go through the week-8 remediation engine with its approvals.
2. **Annotations.** `readOnlyHint=True` lets clients auto-approve reads and ask before the write.
3. **Input validation.** `get_runbook` accepts `[A-Za-z0-9]+` only (no `../../etc/passwd`).
   `prom_query` refuses queries over 500 chars, ranges over 24 h, and `{__name__=~".+"}`.
   Refusals return the reason so the model can fix the query.
4. **Bounded output.** At most 50 series, 20 incidents, 600-char excerpts. Huge tool results waste
   context and money and drown the signal.
5. **Credentials stay server-side.** URLs come from environment variables; the model never sees tokens.
   In a real deployment the server would use a read-only Prometheus user and a scoped bot token.
6. **Treat tool output as data.** Alert annotations and runbooks are text anyone with commit access
   wrote. The server instructions tell the model to quote runbook steps, not obey arbitrary text.
7. **Audit.** Every note is signed `ai-assistant` on the incident timeline. Add request logging in
   production (who, which tool, which arguments).

## 4. Connecting a client

**Claude Code:**

```bash
claude mcp add sre-ops \
  -e PROM_URL=http://localhost:9090 \
  -e ALERTMANAGER_URL=http://localhost:9093 \
  -e INCIDENTBOT_URL=http://localhost:8090 \
  -- python3 /path/to/sre-job-search/capstone/mcp_server.py
claude mcp list            # sre-ops should show as connected
```

Then ask: "What's firing in the shop, what's the likely cause, and what does the runbook say to do
first?" Watch which tools it calls.

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "sre-ops": {
      "command": "python3",
      "args": ["/path/to/sre-job-search/capstone/mcp_server.py"],
      "env": {"OPS_OFFLINE": "1"}
    }
  }
}
```

`OPS_OFFLINE=1` serves the sample alert storm, so you can demo it in an interview without a cluster.

## 5. Testing an MCP server

- **Unit:** call the functions directly (`check_promql`, `get_runbook`).
- **In-process:** `await mcp.list_tools()` and `await mcp.call_tool(name, args)`: checks schemas,
  annotations and serialisation (see `capstone/tests/test_capstone.py`).
- **Over the wire:** `capstone/mcp_smoke.py` starts the server as a subprocess with
  `mcp.Client(StdioServerParameters(...))`, exactly like Claude Code, and calls the tools. CI runs it.
- **Interactive:** the MCP Inspector (`npx @modelcontextprotocol/inspector python3 capstone/mcp_server.py`)
  lets you click through tools and see raw messages.

## 6. stdio or HTTP?

| | stdio | Streamable HTTP |
|---|---|---|
| Runs | on the user's machine, started by the client | as a service (e.g. a pod in the cluster) |
| Auth | the user's own environment | OAuth / tokens per user |
| Good for | personal tools, labs, CLIs | a team-wide ops server with central audit and RBAC |

A team version of this server would run in the cluster with a ServiceAccount bound to a read-only
ClusterRole, behind OAuth, logging every call.

## Try it

```bash
pip install -r capstone/requirements.txt
make mcp-smoke
claude mcp add sre-ops-demo -e OPS_OFFLINE=1 -- python3 capstone/mcp_server.py
```

Exercise: add a `recent_deploys(service)` tool that reads `git log -- deploy` (reuse
`triage.git_changes`), with `readOnlyHint=True`, a test, and a description that tells the model when
to use it.
