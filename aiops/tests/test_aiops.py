import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import anomaly  # noqa: E402
import correlate  # noqa: E402
import eval_classify  # noqa: E402
import llm  # noqa: E402
import promptlib  # noqa: E402
from redact import redact  # noqa: E402


# ---------------------------------------------------------------- anomaly detection
def test_seasonal_ignores_the_daily_peak_but_static_does_not():
    series, _ = anomaly.synthetic(days=5)
    start = 3 * anomaly.PER_DAY
    seasonal = anomaly.alerts([None] * start + anomaly.seasonal(series)[start:], 4)
    static = anomaly.alerts([None] * start + anomaly.static(series, 3, 40)[start:], 5)
    assert seasonal == []          # no incidents in the first 5 days: no alerts
    assert len(static) >= 2        # quiet nights dip under the floor every night


def test_mad_is_robust_to_one_outlier_in_the_window():
    past = [10, 10.2, 9.9, 10.1, 500, 10, 9.8, 10.1]
    assert abs(anomaly.mad_score(10.3, past)) < 3


def test_alerts_need_consecutive_points():
    assert anomaly.alerts([0, 9, 0, 9, 9, 9, 0], threshold=5, for_points=2) == [(3, 6)]


def test_benchmark_report_is_current():
    assert anomaly.render(*anomaly.benchmark()) == (ROOT / "reports" / "anomaly-detection.md").read_text(), \
        "run: make ai-anomaly"


def test_seasonal_wins_the_benchmark():
    results, _, _ = anomaly.benchmark()
    best = max(results, key=lambda r: (r.precision, len(r.found)))
    assert best.detector.startswith("seasonal") and len(best.found) >= 4


# ---------------------------------------------------------------- correlation
def test_storm_becomes_three_incidents_with_catalog_as_root():
    data = json.loads((ROOT / "samples" / "alert-storm.json").read_text())
    alerts = [correlate.Alert.from_am(a) for a in data["alerts"]]
    graph = correlate.load_topology(ROOT / "topology.yaml")
    incidents = correlate.correlate(alerts, graph)
    assert len(incidents) == 3
    assert incidents[0].root == "catalog" and len(incidents[0].alerts) == 7
    assert {i.root for i in incidents[1:]} == {"incidentbot", "catalog"}


def test_unrelated_services_at_the_same_time_stay_separate():
    graph = {"a": {"b"}, "b": set(), "c": set()}
    t = correlate.Alert.from_am
    alerts = [t({"labels": {"alertname": "X", "service": "a"}, "startsAt": "2026-01-01T10:00:00+00:00"}),
              t({"labels": {"alertname": "Y", "service": "c"}, "startsAt": "2026-01-01T10:00:30+00:00"})]
    assert len(correlate.correlate(alerts, graph)) == 2


def test_window_splits_late_alerts():
    graph = {"a": {"b"}, "b": set()}
    t = correlate.Alert.from_am
    alerts = [t({"labels": {"alertname": "X", "service": "b"}, "startsAt": "2026-01-01T10:00:00+00:00"}),
              t({"labels": {"alertname": "Y", "service": "a"}, "startsAt": "2026-01-01T10:20:00+00:00"})]
    assert len(correlate.correlate(alerts, graph, timedelta(minutes=5))) == 2
    assert len(correlate.correlate(alerts, graph, timedelta(minutes=30))) == 1


# ---------------------------------------------------------------- redaction
@pytest.mark.parametrize("text,kind", [
    ("mail jane.doe@example.com now", "EMAIL"),
    ("card 4111 1111 1111 1111 used", "CARD"),
    ("key AKIAABCDEFGHIJKLMNOP", "AWS_KEY"),
    ("Authorization: Bearer abcdefghijklmnop12345", "BEARER"),
    ("postgresql://shop:s3cret@db:5432/x", "URL_PASSWORD"),
    ("password=hunter22 rest", "SECRET"),
    ("call +91 98765 43210 today", "PHONE"),
    ("from 10.0.3.17", "IP"),
    ("token ghp_abcdefghijklmnopqrstuvwxyz0123", "TOKEN"),
])
def test_redacts(text, kind):
    out, counts = redact(text)
    assert counts.get(kind) == 1, (out, counts)
    assert f"<{kind}_1>" in out


def test_keeps_ids_timestamps_and_context():
    text = "order 1765267200123 at 2026-12-14T10:00:30 latency 1234567890123ms user=shop"
    assert redact(text)[0] == text
    assert redact("postgresql://shop:s3cret@db")[0] == "postgresql://shop:<URL_PASSWORD_1>@db"


def test_same_value_same_placeholder():
    out, counts = redact("a@b.io wrote, then a@b.io again, and c@d.io")
    assert out == "<EMAIL_1> wrote, then <EMAIL_1> again, and <EMAIL_2>"
    assert counts == {"EMAIL": 2}


# ---------------------------------------------------------------- prompt library
PROMPTS = promptlib.load_all()


def test_library_has_the_core_support_prompts():
    assert len(PROMPTS) >= 12
    for name in ("incident-summary", "status-page-update", "postmortem-draft", "ticket-classification"):
        assert name in PROMPTS


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_prompt_is_well_formed_and_example_renders(name):
    p = PROMPTS[name]
    assert p.problems() == []
    rendered = p.render(p.spec["example"])
    assert not any("{" + ph + "}" in rendered for ph in p.placeholders)  # every placeholder filled


def test_customer_facing_prompts_forbid_internal_details():
    system = PROMPTS["status-page-update"].spec["system"].lower()
    assert "no internal names" in system and "no blame" in system


def test_schema_checker_catches_open_objects():
    bad = {"type": "object", "properties": {"a": {"type": "string"}}, "required": []}
    assert len(promptlib.schema_problems(bad)) == 2


def test_catalogue_is_current():
    assert promptlib.catalogue(PROMPTS) + "\n" == (ROOT / "prompts" / "README.md").read_text(), \
        "run: python3 aiops/promptlib.py catalogue > aiops/prompts/README.md"


def test_dry_run_redacts_and_sends_nothing():
    res = llm.ask("system " * 50, "ticket from jane@example.com", schema={"type": "object"}, live=False)
    assert res.dry_run and res.redactions == {"EMAIL": 1}
    req = res.request
    assert req["model"] == llm.MODEL
    assert "jane@example.com" not in json.dumps(req)
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert req["output_config"]["format"]["type"] == "json_schema"


def test_validate_matches_schema():
    schema = PROMPTS["ticket-classification"].spec["output_schema"]
    good = {"category": "refund-request", "priority": "P3", "queue": "service-desk", "confidence": 0.9, "reason": "x"}
    assert llm.validate(good, schema) == []
    assert llm.validate({**good, "category": "other"}, schema)
    assert llm.validate({"category": "refund-request"}, schema)


# ---------------------------------------------------------------- eval
def test_baseline_eval_runs_and_report_is_current():
    rows = eval_classify.load()
    assert len(rows) == 48 and len({r["label"] for r in rows}) == 12
    s = eval_classify.score(rows, [eval_classify.baseline(r["text"]) for r in rows])
    assert 0.5 < s["accuracy"] <= 1
    assert "accuracy 88%" in (ROOT / "reports" / "ticket-eval.md").read_text()
