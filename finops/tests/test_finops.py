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
