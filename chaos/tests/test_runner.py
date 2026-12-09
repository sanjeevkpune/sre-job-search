"""Unit tests for the chaos runner (no network: probes and actions are faked)."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_experiment as rx  # noqa: E402

EXPERIMENTS = sorted((Path(__file__).resolve().parents[1] / "experiments").glob("*.yaml"))


def s(phase, probe, ok=True, ms=10.0, stale=False, status=200):
    return rx.Sample(phase, probe, 0.0, status if ok else 503, ms, ok, stale)


def test_summarize_and_percentiles():
    st = rx.summarize([s("inject", "b", ms=float(i)) for i in range(1, 101)] + [s("inject", "b", ok=False)])
    assert st.count == 101
    assert st.success == pytest.approx(100 / 101)
    assert 94 <= st.p95_ms <= 96
    assert st.statuses == {"200": 100, "503": 1}


def test_evaluate_pass_and_fail():
    stats = rx.stats_by([s("inject", "browse", stale=True)] * 10 + [s("inject", "checkout", ok=False)] * 10)
    checks = rx.evaluate({"inject": {"browse": {"success_min": 0.99, "stale_min": 1},
                                     "checkout": {"success_min": 0.9}}}, stats)
    assert [c.passed for c in checks] == [True, True, False]
    assert "checkout success >= 90.0% (actual 0.0%)" in checks[2].describe()


def test_check_without_samples_fails():
    checks = rx.evaluate({"recovery": {"browse": {"success_min": 0.5}}}, rx.stats_by([]))
    assert not checks[0].passed


def test_unknown_metric_is_an_error():
    with pytest.raises(ValueError):
        rx.evaluate({"inject": {"b": {"p99_ms_max": 1}}}, rx.stats_by([s("inject", "b")]))


def test_abort_rule():
    rule = {"probe": "b", "success_below": 0.5}
    assert rx.should_abort(rule, [s("inject", "b", ok=False)] * 5)
    assert not rx.should_abort(rule, [s("inject", "b")] * 5)
    assert not rx.should_abort(rule, [s("inject", "b", ok=False)] * 2)  # too few samples to judge
    assert not rx.should_abort(None, [])


@pytest.mark.parametrize("path", EXPERIMENTS, ids=lambda p: p.stem)
def test_experiment_files_are_valid(path):
    exp = yaml.safe_load(path.read_text())
    for key in ("name", "hypothesis", "durations", "probes", "inject", "rollback", "hypothesis_checks"):
        assert key in exp, f"{path.name}: missing {key}"
    assert exp["name"] == path.stem
    probes = {p["name"] for p in exp["probes"]}
    for phase, checks in exp["hypothesis_checks"].items():
        assert phase in rx.PHASES
        assert set(checks) <= probes
    report, _ = rx.run(exp, dry_run=True)  # dry run renders the plan without sending anything
    assert exp["name"] in report


def test_rollback_runs_even_when_inject_fails(monkeypatch):
    done = []

    def fake_action(action, dry_run, log):
        done.append(action["type"])
        if action.get("explode"):
            raise RuntimeError("inject failed")

    monkeypatch.setattr(rx, "run_action", fake_action)
    monkeypatch.setattr(rx.time, "sleep", lambda _: None)
    exp = {"name": "x", "durations": {"baseline_s": 0, "inject_s": 0, "recovery_s": 0},
           "probes": [], "inject": [{"type": "shell", "explode": True}], "rollback": [{"type": "fault"}]}
    with pytest.raises(RuntimeError):
        rx.run(exp, send=lambda p, t: (200, 1.0, False))
    assert done == ["shell", "fault"]
