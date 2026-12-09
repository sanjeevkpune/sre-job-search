import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ce_report  # noqa: E402
import showback  # noqa: E402
import tag_check  # noqa: E402

SAMPLES = ROOT / "samples"


# ---------------------------------------------------------------- showback
def test_showback_parses_snapshot_and_ranks_by_cost():
    services, scalars = showback.parse(json.loads((SAMPLES / "prometheus-snapshot.json").read_text()))
    assert set(services) == {"frontend", "catalog", "orders"}
    report = showback.render(services, scalars, "test")
    first_row = [line for line in report.splitlines() if line.startswith("| ") and "$0." in line][0]
    assert first_row.startswith("| orders")  # the most expensive service is listed first


def test_showback_flags_overprovisioned_and_bursting_services():
    services = {
        "lazy": showback.Service("lazy", {"cpu_usage": 0.01, "cpu_requests": 0.5, "idle": 0.01}),
        "busy": showback.Service("busy", {"cpu_usage": 0.4, "cpu_requests": 0.2, "idle": 0.0}),
    }
    recs = " ".join(showback.recommendations(services))
    assert "**lazy** uses 2% of its CPU request" in recs
    assert "**busy** uses 200%" in recs


def test_showback_without_kubernetes_skips_cluster_section():
    snap = json.loads((SAMPLES / "prometheus-snapshot.json").read_text())
    snap.pop("nodes")
    services, scalars = showback.parse(snap)
    assert "The whole cluster" not in showback.render(services, scalars, "compose")


def test_showback_main_fails_cleanly_on_empty_snapshot(tmp_path, capsys):
    empty = tmp_path / "empty.json"
    empty.write_text("{}")
    assert showback.main(["--sample", str(empty)]) == 1
    assert "No cost series" in capsys.readouterr().err


# ---------------------------------------------------------------- Cost Explorer
def test_ce_request_covers_whole_months_and_excludes_credits():
    req = ce_report.build_request("tag:Component", 3, date(2026, 2, 15))
    assert req["TimePeriod"] == {"Start": "2025-12-01", "End": "2026-02-16"}
    assert req["GroupBy"] == [{"Type": "TAG", "Key": "Component"}]
    assert req["Filter"]["Not"]["Dimensions"]["Values"] == ["Credit", "Refund"]
    assert ce_report.build_request("service", 1, date(2026, 2, 15))["GroupBy"][0]["Key"] == "SERVICE"


def test_ce_empty_tag_value_means_untagged():
    assert ce_report.label("Component$") == ce_report.UNTAGGED
    assert ce_report.label("Component$network") == "network"
    assert ce_report.label("Amazon Elastic Compute Cloud - Compute") == "Amazon Elastic Compute Cloud - Compute"


def test_ce_report_from_sample():
    periods, costs = ce_report.table(json.loads((SAMPLES / "ce-by-component.json").read_text()))
    assert periods == ["2026-10", "2026-11", "2026-12"]
    assert costs["cluster"] == [31.20, 48.65, 12.40]
    report = ce_report.render(periods, costs, "tag:Component")
    assert "Untagged share in 2026-12: **6%**" in report
    assert "- cluster: $48.65 -> $12.40" in report


# ---------------------------------------------------------------- tag check
def test_tag_check_finds_missing_and_invalid_tags():
    plan = json.loads((SAMPLES / "plan-missing-tags.json").read_text())
    problems = tag_check.check(plan, tag_check.REQUIRED)
    assert problems == [
        "aws_instance.debug_box: missing Environment, CostCenter",
        "aws_s3_bucket.scratch: Environment='Prod' is not one of ['dev', 'lab', 'prod', 'staging']",
    ]


def test_tag_check_skips_untaggable_deleted_and_unknown():
    plan = {"resource_changes": [
        {"address": "a", "mode": "managed", "type": "aws_iam_role_policy_attachment",
         "change": {"actions": ["create"], "after": {"role": "x"}}},
        {"address": "b", "mode": "managed", "type": "aws_instance",
         "change": {"actions": ["delete"], "after": None}},
        {"address": "c", "mode": "managed", "type": "aws_instance",
         "change": {"actions": ["create"], "after": {"tags": None}, "after_unknown": {"tags_all": True}}},
        {"address": "d", "mode": "data", "type": "aws_ami",
         "change": {"actions": ["read"], "after": {"tags": {}}}},
    ]}
    assert tag_check.check(plan, ["Project"]) == []


# ---------------------------------------------------------------- week 10: right-sizing, estimate, report
import estimate  # noqa: E402
import rightsize  # noqa: E402
import savings_report  # noqa: E402

MI = 2**20


def test_rightsize_cuts_overprovisioned_cpu_with_headroom():
    r = rightsize.recommend("catalog", cpu_p95=0.011, mem_max=66 * MI, cpu_now=0.05, mem_now=96 * MI,
                            replicas=2, hours_of_data=168)
    assert r.cpu_new == 0.015            # 11m x 1.2 = 13.2m -> next 5m
    assert r.mem_new == 96 * MI          # 66Mi x 1.3 = 85.8 -> 96Mi, equal to now
    assert r.monthly_saving > 0 and r.note == ""


def test_rightsize_raises_bursting_service():
    r = rightsize.recommend("orders", cpu_p95=0.09, mem_max=118 * MI, cpu_now=0.05, mem_now=128 * MI,
                            replicas=2, hours_of_data=168)
    assert r.cpu_new == 0.11 and r.mem_new == 160 * MI
    assert r.monthly_saving < 0 and "raise" in r.note


def test_rightsize_refuses_with_too_little_data_and_ignores_small_changes():
    r = rightsize.recommend("x", 0.001, 1 * MI, 0.05, 96 * MI, 1, hours_of_data=6)
    assert (r.cpu_new, r.mem_new) == (0.05, 96 * MI) and "only 6 h" in r.note
    r = rightsize.recommend("y", cpu_p95=0.0435, mem_max=70 * MI, cpu_now=0.05, mem_now=96 * MI, replicas=1,
                            hours_of_data=48)
    assert r.cpu_new == 0.05  # 0.0435 x 1.2 = 52.2m -> 55m, under 10% change: keep


def test_rightsize_floors():
    assert rightsize.round_cpu(0.0001) == 0.01
    assert rightsize.round_mem(1) == 32 * MI


def test_estimate_before_matches_hand_calculation():
    prices = estimate.load(ROOT / "prices.yaml")
    lines = estimate.estimate(estimate.load(ROOT / "scenarios" / "before.yaml"), prices)
    ec2 = next(x for x in lines if x.item.startswith("EC2"))
    assert round(ec2.usd, 2) == round(2 * 0.0896 * 730, 2)
    assert any(x.item.startswith("EKS") and round(x.usd, 2) == 73.0 for x in lines)


def test_estimate_unknown_instance_type_is_an_error():
    prices = estimate.load(ROOT / "prices.yaml")
    scn = {"hours_per_month": 1, "nodes": [{"type": "x9.huge", "count": 1, "capacity": "spot"}]}
    try:
        estimate.estimate(scn, prices)
    except KeyError as e:
        assert "x9.huge" in str(e)
    else:
        raise AssertionError("expected KeyError")


def test_after_meets_the_30_percent_target():
    prices = estimate.load(ROOT / "prices.yaml")
    b = estimate.total(estimate.estimate(estimate.load(ROOT / "scenarios" / "before.yaml"), prices))
    a = estimate.total(estimate.estimate(estimate.load(ROOT / "scenarios" / "after.yaml"), prices))
    assert 1 - a / b >= 0.30


def test_report_regenerates_identically():
    built = savings_report.build(ROOT / "prices.yaml", ROOT / "scenarios", SAMPLES / "usage-7d.json")
    assert built == (ROOT / "reports" / "before-after.md").read_text(), "run: make savings-report"
