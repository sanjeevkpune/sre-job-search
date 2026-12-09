import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tickets"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_tickets as analyze  # noqa: E402
import generate_tickets as generate  # noqa: E402


def dataset(tmp_path, n=600, seed=7):
    rows = generate.generate(n, seed)
    path = tmp_path / "t.csv"
    import csv
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return analyze.parse(path)


def test_generator_is_deterministic():
    assert generate.generate(50, 1) == generate.generate(50, 1)
    assert generate.generate(50, 1) != generate.generate(50, 2)


def test_generated_rows_are_consistent(tmp_path):
    for r in dataset(tmp_path):
        assert r["first_response_at"] >= r["opened_at"]
        if r["resolved_at"]:
            assert r["resolved_at"] >= r["first_response_at"]
        assert r["priority"] in analyze.PRIORITIES
        if r["channel"] == "alert":
            assert r["category"] in ("disk-full-batch-host", "certificate-expiring", "checkout-failed")


def test_analysis_shapes(tmp_path):
    a = analyze.analyze(dataset(tmp_path))
    assert a["n"] == 600
    assert abs(sum(c["share"] for c in a["pareto"]) - 1) < 1e-9
    assert a["pareto"][-1]["cumulative"] == 1
    shares = [c["n"] for c in a["pareto"]]
    assert shares == sorted(shares, reverse=True)
    assert {c["category"] for c in a["automation"]} <= {c["category"] for c in a["pareto"] if c["procedural"] >= 0.6}
    assert "password-reset" in {c["category"] for c in a["automation"]}
    for s in a["sla"].values():
        assert 0 <= s["response_met"] <= 1 and 0 <= s["resolution_met"] <= 1


def test_report_renders(tmp_path):
    md = analyze.render(analyze.analyze(dataset(tmp_path)), "t.csv")
    for heading in ("## SLA attainment", "## Pareto", "## Automation candidates", "## Shift-left", "## Backlog"):
        assert heading in md
