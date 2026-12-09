import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import budget  # noqa: E402
import generate  # noqa: E402


def test_allowed_downtime():
    assert round(budget.allowed_downtime_minutes(99.9, 30), 1) == 43.2
    assert round(budget.allowed_downtime_minutes(99.5, 30)) == 216


def test_budget_remaining():
    # 99.5% -> budget 0.5%. 0.25% errors = half the budget used.
    assert budget.budget_remaining(99.5, bad=250, total=100_000) == pytest.approx(0.5)
    assert budget.budget_remaining(99.5, bad=1000, total=100_000) < 0


def test_hours_to_exhaustion_matches_workbook():
    # 14.4x burn spends 2% of a 30-day budget in 1 hour -> whole budget in 50 hours
    assert budget.hours_to_exhaustion(14.4) == pytest.approx(50)


def test_add_matcher_and_rename():
    sel = 'http_request_duration_seconds{service="frontend"}'
    assert generate.add_matcher(generate.rename(sel, "_bucket"), 'le="0.3"') == \
        'http_request_duration_seconds_bucket{service="frontend", le="0.3"}'
    assert generate.add_matcher("x", 'le="1"') == 'x{le="1"}'


def test_generated_rules_cover_every_slo_and_window():
    spec = generate.load_specs()
    rules = generate.build(spec)
    recording = rules["groups"][0]["rules"]
    alerts = rules["groups"][1]["rules"]
    names = {s["name"] for s in spec["slos"]}
    for slo in names:
        recorded = {r["record"] for r in recording if r["labels"]["slo"] == slo}
        for w in generate.WINDOWS + ["30d"]:
            assert f"slo:sli_error:ratio_rate{w}" in recorded
        assert len([a for a in alerts if a["labels"]["slo"] == slo]) == 4


def test_burn_thresholds():
    spec = {"window_days": 30, "slos": [{
        "name": "x", "service": "s", "objective": 0.999, "description": "d",
        "sli": {"type": "ratio", "total": "t", "bad": 'b{a="1"}'},
    }]}
    alerts = generate.build(spec)["groups"][1]["rules"]
    fast = alerts[0]
    assert "> 0.0144" in fast["expr"] and "ratio_rate1h" in fast["expr"] and "ratio_rate5m" in fast["expr"]
    assert fast["labels"]["severity"] == "page"


def test_objective_validation():
    with pytest.raises(ValueError):
        generate.build({"slos": [{"name": "bad", "service": "s", "objective": 99.9, "description": "d",
                                  "sli": {"type": "ratio", "total": "t", "bad": "b"}}]})


def test_committed_rules_are_up_to_date():
    assert generate.OUT.read_text() == generate.render(generate.load_specs()), "run: python3 slo/generate.py"
