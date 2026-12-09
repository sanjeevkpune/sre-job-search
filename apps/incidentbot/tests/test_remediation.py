
import httpx
import pytest
from app.main import create_app
from app.notify import Notifier
from app.policy import Schedule
from app.remediation import Executor, Remediator, Rule, render
from fastapi.testclient import TestClient

from tests.test_incidentbot import SCHEDULE, Clock, alert, payload

FAULT_LABELS = {"alertname": "ShopFaultInjectionLeftOn", "remediation": "clear-forgotten-fault",
                "instance": "catalog:8080", "job": "catalog", "severity": "ticket"}


class Recorder:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, str(request.url), dict(request.headers), request.content))
        return httpx.Response(self.status, json={})


def make(rec=None, clock=None, **kw):
    rec = rec or Recorder()
    clock = clock or Clock()
    r = Remediator.load("app/remediation.yaml", transport=httpx.MockTransport(rec), clock=clock)
    for k, v in kw.items():
        setattr(r, k, v)
    return r, rec, clock


def test_render_labels_and_env(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    out = render({"url": "http://{instance}/x", "h": {"t": "${ADMIN_TOKEN}"}}, {"instance": "a:1"})
    assert out == {"url": "http://a:1/x", "h": {"t": "s3cret"}}
    with pytest.raises(KeyError):
        render("http://{missing}/", {})


def test_needs_both_label_and_rule():
    r, rec, _ = make()
    assert r.handle({**FAULT_LABELS, "remediation": ""}) == []          # alert didn't opt in
    assert r.handle({**FAULT_LABELS, "alertname": "Other"}) == []        # rule doesn't match


def test_auto_rule_executes_with_token(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "drill-token")
    r, rec, _ = make()
    [a] = r.handle(FAULT_LABELS)
    assert a.result == "executed"
    method, url, headers, _ = rec.calls[0]
    assert (method, url, headers["x-admin-token"]) == ("DELETE", "http://catalog:8080/admin/faults", "drill-token")


def test_cooldown_and_rate_limit():
    r, rec, clock = make()
    assert r.handle(FAULT_LABELS)[0].result == "executed"
    assert r.handle(FAULT_LABELS)[0].result == "cooldown"          # 10 min cooldown
    clock.advance(minutes=11)
    assert r.handle(FAULT_LABELS)[0].result == "executed"
    clock.advance(minutes=11)
    assert r.handle(FAULT_LABELS)[0].result == "executed"          # 3rd in the hour
    clock.advance(minutes=11)
    assert r.handle(FAULT_LABELS)[0].result == "rate-limited"      # max_per_hour: 3
    assert len(rec.calls) == 3
    clock.advance(minutes=40)
    assert r.handle(FAULT_LABELS)[0].result == "executed"          # window moved on


def test_kill_switch_and_dry_run():
    r, rec, _ = make(enabled=False)
    assert r.handle(FAULT_LABELS)[0].result == "disabled"
    r, rec, _ = make(dry_run=True)
    assert r.handle(FAULT_LABELS)[0].result == "dry-run"
    assert rec.calls == []


def test_allowed_hosts_block_unexpected_targets():
    r, rec, _ = make()
    [a] = r.handle({**FAULT_LABELS, "instance": "evil.example.com:80"})
    assert a.result == "blocked" and rec.calls == []


def test_failed_action_is_reported_not_raised():
    r, rec, _ = make(rec=Recorder(status=500))
    assert r.handle(FAULT_LABELS)[0].result == "failed"


def test_suggest_rule():
    r, rec, _ = make()
    [a] = r.handle({"alertname": "SLOErrorBudgetBurn", "slo": "shop-latency", "remediation": "check-hpa-at-max"})
    assert a.result == "suggested" and "kubectl -n shop get hpa" in a.detail and rec.calls == []


def test_approval_flow_runs_k8s_rollout_restart():
    rec = Recorder()
    clock = Clock()
    rule = Rule(name="restart-on-memory-leak", match={"alertname": "ShopMemoryNearLimit"}, mode="approval",
                action={"type": "k8s_rollout_restart", "namespace": "shop", "deployment": "{container}"})
    ex = Executor([], transport=httpx.MockTransport(rec), k8s_api="https://k8s", k8s_token="tok")
    r = Remediator([rule], ex, clock=clock)
    [pending] = r.handle({"alertname": "ShopMemoryNearLimit", "remediation": "restart-on-memory-leak",
                          "container": "orders", "service": "orders"})
    assert pending.result == "needs-approval" and rec.calls == []
    done = r.approve(pending.id, "asha")
    assert done.result == "executed" and done.approved_by == "asha"
    method, url, headers, body = rec.calls[0]
    assert method == "PATCH" and url == "https://k8s/apis/apps/v1/namespaces/shop/deployments/orders"
    assert headers["authorization"] == "Bearer tok" and b"restartedAt" in body
    with pytest.raises(LookupError):
        r.approve(pending.id, "asha")  # can't approve twice


def test_k8s_scale_is_capped():
    ex = Executor([], transport=httpx.MockTransport(Recorder()), k8s_api="https://k8s", k8s_token="t")
    with pytest.raises(PermissionError):
        ex.run({"type": "k8s_scale", "namespace": "shop", "deployment": "x", "replicas": 50, "max_replicas": 10})


def test_webhook_records_on_incident_timeline(monkeypatch):
    rec = Recorder()
    clock = Clock()
    rem, _, _ = make(rec=rec, clock=clock)
    c = TestClient(create_app("sqlite://", schedule=Schedule(SCHEDULE), notifier=Notifier(), clock=clock, remediator=rem))
    c.post("/webhook/alertmanager", json=payload(alert(service="catalog")))
    body = {"alerts": [{"status": "firing", "labels": {**FAULT_LABELS, "service": "catalog"}}]}
    [d] = c.post("/webhook/remediation", json=body).json()
    assert d["result"] == "executed" and d["incident"] == "INC-0001"
    timeline = [e["text"] for e in c.get("/incidents/1").json()["timeline"]]
    assert any(t.startswith("Auto-remediation clear-forgotten-fault: executed") for t in timeline)
    assert c.get("/remediations").json()[0]["rule"] == "clear-forgotten-fault"
    assert 'remediation_attempts_total{result="executed",rule="clear-forgotten-fault"} 1.0' in c.get("/metrics").text
    assert c.post("/remediations/nope/approve", json={"by": "x"}).status_code == 404
