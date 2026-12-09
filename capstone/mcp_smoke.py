#!/usr/bin/env python3
"""Start the sre-ops MCP server over stdio, exactly as Claude Code would, and call every read tool.

    OPS_OFFLINE=1 python3 capstone/mcp_smoke.py      # sample data
    PROM_URL=http://localhost:9090 python3 capstone/mcp_smoke.py

If this works and your assistant can't see the tools, the problem is the client config, not the server.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

SERVER = Path(__file__).resolve().parent / "mcp_server.py"

CALLS = [
    ("list_alerts", {"service": "orders"}),
    ("service_health", {"service": "catalog"}),
    ("search_runbooks", {"query": "circuit breaker open", "k": 2}),
    ("error_budget", {"objective_pct": 99.5, "bad_events": 120, "total_events": 100000, "burn_rate": 14.4}),
    ("cost_by_service", {}),
    ("prom_query", {"query": "rate(http_requests_total[30d])"}),
]


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env={**os.environ})
    async with Client(params) as client:
        tools = await client.list_tools()
        print(f"{len(tools.tools)} tools: " + ", ".join(
            t.name + ("" if t.annotations and t.annotations.read_only_hint else " (writes)") for t in tools.tools))
        for name, args in CALLS:
            res = await client.call_tool(name, args)
            text = res.content[0].text if res.content else ""
            print(f"\n## {name} {args}\n{text[:400]}")
        r = await client.read_resource("runbook://ShopServiceDown")
        print("\n## resource runbook://ShopServiceDown\n" + r.contents[0].text.splitlines()[0])
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
