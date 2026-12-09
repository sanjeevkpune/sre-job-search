from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.main import create_app
from app.notify import Notifier
from app.policy import Schedule, classify
from fastapi.testclient import TestClient

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)

SCHEDULE = {
    "rotation": {"name": "test", "start": "2026-12-07T00:00:00+00:00", "shift_days": 7,
                 "members": ["asha", "ben", "chen"]},
    "overrides": [{"user": "zed", "role": "primary", "start": "2026-12-25T00:00:00+00:00",
                   "end": "2026-12-26T00:00:00+00:00"}],
    "escalation": [{"after_minutes": 0, "notify": "primary"}, {"after_minutes": 5, "notify": "secondary"},
                   {"after_minutes": 15, "notify": "engineering-manager"}],
}


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


def alert(name="ShopServiceDown", status="firing", severity="page", service="catalog", fp="f1", **labels):
    return {"status": status, "fingerprint": fp,
            "labels": {"alertname": name, "severity": severity, "service": service, **labels},
            "annotations": {"summary": f"{name} on {service}", "runbook_url": f"https://runbooks/{name}.md"},
            "startsAt": (T0 - timedelta(minutes=3)).isoformat().replace("+00:00", "Z"),
            "endsAt": "0001-01-01T00:00:00Z"}


def payload(*alerts, group_key="{}:{alertname=\"ShopServiceDown\"}", status=None):
    status = status or ("firing" if any(a["status"] == "firing" for a in alerts) else "resolved")
    common = alerts[0]["labels"] if len(alerts) == 1 else {"service": alerts[0]["labels"]["service"]}
    return {"version": "4", "groupKey": group_key, "status": status, "receiver": "oncall-page",
            "commonLabels": common, "commonAnnotations": {}, "alerts": list(alerts)}


@pytest.fixture
def env():
    clock = Clock()
    notifier = Notifier()
    app = create_app("sqlite://", schedule=Schedule(SCHEDULE), notifier=notifier, clock=clock)
    return TestClient(app), clock, notifier


def test_classify():
    assert classify({"severity": "page"}) == "SEV2"
    assert classify({"severity": "page", "slo": "checkout-availability"}) == "SEV1"
    assert classify({"severity": "page", "alertname": "ShopServiceDown", "service": "frontend"}) == "SEV1"
    assert classify({"severity": "ticket"}) == "SEV3"
    assert classify({"severity": "info"}) == "SEV4"
    assert classify({"severity": "ticket", "sev": "SEV1"}) == "SEV1"


def test_schedule_rotation_override_and_escalation():
    s = Schedule(SCHEDULE)
    assert s.at(datetime(2026, 12, 8, tzinfo=UTC)).primary == "asha"
    week2 = s.at(datetime(2026, 12, 15, tzinfo=UTC))
    assert (week2.primary, week2.secondary) == ("ben", "chen")
    assert s.at(datetime(2026, 12, 25, 12, tzinfo=UTC)).primary == "zed"
    when = datetime(2026, 12, 8, tzinfo=UTC)
    assert s.escalation_target(2, when) == "asha"
    assert s.escalation_target(6, when) == "ben"
    assert s.escalation_target(20, when) == "engineering-manager"


def test_alert_creates_incident_with_commander_and_notification(env):
    c, clock, notifier = env
    r = c.post("/webhook/alertmanager", json=payload(alert()))
    assert r.json() == {"incident": "INC-0001", "status": "triggered", "severity": "SEV2"}
    inc = c.get("/incidents/1").json()
    assert inc["commander"] == "asha"
    assert inc["started_at"].startswith("2026-12-09T09:57")  # impact start = alert startsAt, not now
    assert inc["escalate_to"] == "asha"
    assert "INC-0001 [SEV2]" in notifier.sent[-1] and "runbooks/ShopServiceDown.md" in notifier.sent[-1]


def test_repeated_webhook_is_deduplicated(env):
    c, _, _ = env
    for _ in range(3):
        c.post("/webhook/alertmanager", json=payload(alert()))
    assert len(c.get("/incidents").json()) == 1
    assert 'incident_alerts_total{outcome="duplicate"} 2.0' in c.get("/metrics").text


def test_related_alert_joins_open_incident_and_raises_severity(env):
    c, _, _ = env
    c.post("/webhook/alertmanager", json=payload(alert()))
    burn = alert("SLOErrorBudgetBurn", fp="f2", slo="checkout-availability")
    r = c.post("/webhook/alertmanager", json=payload(burn, group_key="other-group"))
    assert r.json()["incident"] == "INC-0001"
    inc = c.get("/incidents/1").json()
    assert inc["severity"] == "SEV1"
    assert [a["alertname"] for a in inc["alerts"]] == ["ShopServiceDown", "SLOErrorBudgetBurn"]
    texts = [e["text"] for e in inc["timeline"]]
    assert "Severity raised SEV2 -> SEV1" in texts


def test_lifecycle_durations_and_metrics(env):
    c, clock, _ = env
    c.post("/webhook/alertmanager", json=payload(alert()))
    clock.advance(minutes=4)
    assert c.get("/incidents/1").json()["status"] == "triggered"
    c.post("/incidents/1/ack", json={"by": "asha"})
    clock.advance(minutes=10)
    c.post("/incidents/1/notes", json={"by": "asha", "text": "rolled back catalog to previous image"})
    c.post("/incidents/1/mitigate", json={"by": "asha", "note": "error rate back to normal"})
    clock.advance(minutes=30)
    inc = c.post("/incidents/1/resolve", json={"by": "asha"}).json()
    assert inc["time_to_acknowledge_s"] == 240
    assert inc["time_to_mitigate_s"] == (3 + 4 + 10) * 60
    assert inc["time_to_resolve_s"] == (3 + 4 + 10 + 30) * 60
    assert c.post("/incidents/1/ack", json={"by": "asha"}).status_code == 409
    m = c.get("/metrics").text
    assert 'incidents_open{severity="SEV2",status="triggered"} 0.0' in m
    assert 'incident_time_to_acknowledge_seconds_count{severity="SEV2"} 1.0' in m


def test_escalation_when_nobody_acks(env):
    c, clock, _ = env
    c.post("/webhook/alertmanager", json=payload(alert()))
    clock.advance(minutes=6)
    assert c.get("/incidents/1").json()["escalate_to"] == "ben"
    clock.advance(minutes=10)
    assert c.get("/incidents/1").json()["escalate_to"] == "engineering-manager"


def test_resolved_alerts_mitigate_but_do_not_resolve(env):
    c, clock, _ = env
    c.post("/webhook/alertmanager", json=payload(alert()))
    clock.advance(minutes=5)
    c.post("/webhook/alertmanager", json=payload(alert(status="resolved")))
    inc = c.get("/incidents/1").json()
    assert inc["status"] == "mitigated"
    assert inc["time_to_mitigate_s"] == 8 * 60
    assert len(c.get("/incidents?status=open").json()) == 1


def test_resolve_skipping_steps_fills_timestamps(env):
    c, _, _ = env
    c.post("/webhook/alertmanager", json=payload(alert()))
    inc = c.post("/incidents/1/resolve", json={"by": "ben"}).json()
    assert inc["acknowledged_at"] and inc["mitigated_at"] and inc["resolved_at"]


def test_manual_declare_handover_status_update_postmortem(env):
    c, clock, _ = env
    r = c.post("/incidents", json={"title": "Customers report slow checkout", "severity": "SEV3",
                                   "service": "orders", "by": "support-desk"})
    assert r.status_code == 201
    c.post("/incidents/1/commander", json={"by": "asha", "commander": "ben"})
    upd = c.get("/incidents/1/status-update").json()
    assert upd["state"] == "Investigating" and "checkouts" in upd["text"] and upd["public"] is False
    assert c.get("/incidents/1/status-update?state=Bogus").status_code == 422
    c.post("/incidents/1/resolve", json={"by": "ben", "note": "DB index added"})
    pm = c.get("/incidents/1/postmortem").text
    assert pm.startswith("# Postmortem: INC-0001 Customers report slow checkout")
    assert "Commander handover asha -> ben" in pm
    assert "## Action items" in pm and "Blameless" in pm


def test_validation_and_404(env):
    c, _, _ = env
    assert c.post("/incidents", json={"title": "x", "severity": "SEV9", "by": "me"}).status_code == 422
    assert c.get("/incidents/99").status_code == 404
    assert c.post("/webhook/alertmanager", json=payload(alert(status="resolved"))).json() == {"incident": None}


def test_slack_failure_does_not_break_incident(env):
    def boom(request):
        return httpx.Response(500)

    notifier = Notifier("https://hooks.slack.invalid/x", transport=httpx.MockTransport(boom))
    c = TestClient(create_app("sqlite://", schedule=Schedule(SCHEDULE), notifier=notifier, clock=Clock()))
    assert c.post("/webhook/alertmanager", json=payload(alert())).status_code == 200


def test_oncall_endpoint(env):
    c, _, _ = env
    assert c.get("/oncall").json()["primary"] == "asha"
