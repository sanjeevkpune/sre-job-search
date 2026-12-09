import asyncio
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "aiops"))

import eval_rag  # noqa: E402
import llm  # noqa: E402
import ragbot  # noqa: E402
import triage  # noqa: E402

SAMPLES = HERE / "samples"


# ---------------------------------------------------------------- RAG bot
def test_chunks_keep_title_and_heading_and_skip_code_headings():
    md = "# ShopX\n\nintro\n\n## Mitigate\nroll back\n```\n## not a heading\n```\n### Deep\nmore\n"
    chunks = ragbot.split_markdown("runbooks/ShopX.md", md)
    assert [(c.title, c.heading) for c in chunks] == [("ShopX", ""), ("ShopX", "Mitigate"), ("ShopX", "Deep")]
    assert "## not a heading" in chunks[1].text
    assert chunks[1].ref == "runbooks/ShopX.md#mitigate"


def test_tokens_split_alert_names_and_stem():
    assert ragbot.tokens("ShopServiceDown nodes restarting") == ["shop", "service", "down", "node", "restart"]


def test_search_finds_the_right_runbook():
    hits = ragbot.index().search("orders circuit breaker to catalog is open", 3)
    assert hits[0][1].path == "runbooks/ShopCircuitBreakerOpen.md"


def test_corpus_skips_readmes_and_templates():
    paths = {c.path for c in ragbot.index().chunks}
    assert not any(p.endswith(("README.md", "_template.md")) for p in paths)
    assert "support/kb/order-status.md" in paths


def test_retrieval_eval_is_good_and_report_is_current():
    m, _ = eval_rag.score(ragbot.index(), eval_rag.load())
    assert m["hit@3"] >= 0.9 and m["mrr"] >= 0.85
    assert eval_rag.render(eval_rag.load()) == eval_rag.REPORT.read_text(), "run: make rag-eval"


def test_answer_dry_run_sends_numbered_sources_redacted_and_cached():
    out = ragbot.answer("orders breaker open, ping me at oncall.person@example.com")
    assert out["dry_run"] and out["sources"][0]["n"] == 1
    req = out["request"]
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert req["output_config"]["format"]["schema"] == ragbot.SCHEMA
    assert "example.com" not in req["messages"][0]["content"]
    assert '<source n="1"' in req["messages"][0]["content"]


def test_answer_rejects_citations_of_sources_never_sent(monkeypatch):
    fake = llm.Result(text="", data={"answer": "x [9]", "citations": [9], "confidence": "high", "missing_info": ""},
                      dry_run=False)
    monkeypatch.setattr(ragbot, "ask", lambda *a, **k: fake)
    with pytest.raises(llm.LLMError, match="unknown sources"):
        ragbot.answer("catalog down", live=True)


def test_answer_without_matches_says_so():
    out = ragbot.answer("zzzz qqqq")
    assert out["sources"] == [] and "No runbook" in out["missing_info"]


# ---------------------------------------------------------------- triage bot
def run_sample():
    payload = json.loads((SAMPLES / "alertmanager-webhook.json").read_text())
    ev = json.loads((SAMPLES / "evidence.json").read_text())
    return triage.triage(payload, evidence=ev, changes=triage.load_changes(SAMPLES / "changes.json"))


def test_triage_groups_the_storm_and_finds_catalog():
    results = run_sample()
    assert [t.incident.root for t in results] == ["catalog", "incidentbot", "catalog"]
    first = results[0]
    assert first.severity == "SEV2" and len(first.incident.alerts) == 7
    assert first.runbook == "runbooks/ShopServiceDown.md"
    assert any(s.startswith("Mitigate:") for s in first.runbook_steps)


def test_triage_change_window_and_suspect_line():
    first = run_sample()[0]
    # the 08:15 frontend flag is 1h45 before 10:00: in; nothing older than 2 h
    assert [c.service for c in first.changes] == ["frontend", "catalog", "all"]
    note = triage.render(first)
    assert "Suspect the latest change to catalog" in note
    assert "**0**" in note and "orders breaker=open" in note


def test_triage_ignores_resolved_alerts():
    payload = {"alerts": [{"status": "resolved", "labels": {"alertname": "ShopServiceDown", "service": "catalog"},
                           "startsAt": "2026-12-14T10:00:00+05:30"}]}
    assert triage.triage(payload) == []


def test_compact_note_fits_the_incident_bot():
    for t in run_sample():
        assert len(triage.render(t, compact=True)) <= triage.NOTE_LIMIT


def test_unknown_alert_falls_back_to_search():
    ref, steps = triage.runbook_for("KubePodCrashLooping", "catalog")
    assert ref and steps


# ---------------------------------------------------------------- MCP server
mcp_server = pytest.importorskip("mcp_server", reason="pip install -r capstone/requirements.txt")


@pytest.mark.parametrize("query,refused", [
    ("service:http_errors:ratio_rate5m", None),
    ("rate(http_requests_total[5m])", None),
    ("increase(orders_total[1d])", None),
    ("rate(http_requests_total[30d])", "over 24h"),
    ("max_over_time(up[2w:5m])", "over 24h"),
    ('count({__name__=~".+"})', "every series"),
    ("x" * 600, "longer than"),
    ("  ", "empty"),
])
def test_promql_guardrails(query, refused):
    why = mcp_server.check_promql(query)
    assert (why is None) if refused is None else (refused in why)


def call(name, args):
    res = asyncio.run(mcp_server.mcp.call_tool(name, args))
    return "\n".join(c.text for c in res.content)


def test_mcp_tools_are_read_only_except_the_note(monkeypatch):
    tools = asyncio.run(mcp_server.mcp.list_tools())
    writers = [t.name for t in tools if not (t.annotations and t.annotations.read_only_hint)]
    assert len(tools) == 10 and writers == ["add_incident_note"]
    assert all(t.description for t in tools)


def test_mcp_offline_tools(monkeypatch):
    monkeypatch.setenv("OPS_OFFLINE", "1")
    assert "catalog" in call("triage_alerts", {})
    assert '"bad": true' in call("service_health", {"service": "catalog"})
    assert "ShopCircuitBreakerOpen" in call("list_alerts", {"service": "orders"})
    assert "nothing written" in call("add_incident_note", {"incident_id": 1, "text": "x"})
    assert "offline" in call("prom_query", {"query": "up"})


def test_get_runbook_refuses_paths():
    assert "letters and digits" in mcp_server.get_runbook("../../etc/passwd")
    assert "Available:" in mcp_server.get_runbook("NoSuchAlert")
    assert mcp_server.get_runbook("ShopServiceDown").startswith("# ShopServiceDown")
