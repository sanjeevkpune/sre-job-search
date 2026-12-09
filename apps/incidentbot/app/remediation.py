"""Runbook automation (auto-remediation) with guardrails.

Alert rules opt in with a label `remediation: "<rule name>"`; Alertmanager sends those alerts to
POST /webhook/remediation. A rule in remediation.yaml says what to do and how carefully:

  mode: auto      run immediately (only for actions that are always safe and reversible)
  mode: approval  record a pending action; a human approves it (inc.py remediations / approve)
  mode: suggest   only post the runbook step into the incident timeline

Guardrails (the part that matters in interviews):
  * opt-in twice: label on the alert AND a rule with the same name and matching labels
  * global kill switch (REMEDIATION_ENABLED=false) and dry-run mode
  * rate limits: max_per_hour and cooldown per rule + target, so a flapping alert can't
    restart a service in a loop (automation must not become the outage)
  * allowed_hosts for HTTP actions, namespaced RBAC for Kubernetes actions
  * every decision is audited: log line, metric, incident timeline, GET /remediations
"""
from __future__ import annotations

import fnmatch
import logging
import os
import re
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

log = logging.getLogger("remediation")

SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")


_LABEL = re.compile(r"(?<!\$)\{(\w+)\}")


def _label(match: re.Match, labels: dict) -> str:
    if match.group(1) not in labels:
        raise KeyError(f"label {match.group(1)!r} missing on the alert")
    return str(labels[match.group(1)])


def render(value, labels: dict):
    """Fill {label} placeholders from alert labels and ${ENV} from the environment."""
    if isinstance(value, str):
        return os.path.expandvars(_LABEL.sub(lambda m: _label(m, labels), value))
    if isinstance(value, dict):
        return {k: render(v, labels) for k, v in value.items()}
    return value


@dataclass
class Rule:
    name: str
    match: dict
    action: dict
    mode: str = "suggest"
    description: str = ""
    max_per_hour: int = 1
    cooldown_minutes: float = 15

    def matches(self, labels: dict) -> bool:
        return labels.get("remediation") == self.name and all(labels.get(k) == v for k, v in self.match.items())


@dataclass
class Attempt:
    id: str
    rule: str
    target: str
    result: str          # executed | failed | dry-run | needs-approval | suggested | rate-limited | cooldown | disabled | blocked
    detail: str
    at: datetime
    labels: dict = field(default_factory=dict)
    approved_by: str | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "rule": self.rule, "target": self.target, "result": self.result,
                "detail": self.detail, "at": self.at.isoformat(), "approved_by": self.approved_by,
                "service": self.labels.get("service") or self.labels.get("job")}


class Executor:
    """Performs actions. Kubernetes calls use the pod's service account (in-cluster)."""

    def __init__(self, allowed_hosts: list[str], transport: httpx.BaseTransport | None = None,
                 k8s_api: str | None = None, k8s_token: str | None = None):
        self.allowed_hosts = allowed_hosts
        self.http = httpx.Client(timeout=5.0, transport=transport)
        host = os.getenv("KUBERNETES_SERVICE_HOST")
        self.k8s_api = k8s_api or (f"https://{host}:{os.getenv('KUBERNETES_SERVICE_PORT', '443')}" if host else None)
        self.k8s_token = k8s_token
        self.k8s = httpx.Client(timeout=5.0, transport=transport,
                                verify=str(SA_DIR / "ca.crt") if (SA_DIR / "ca.crt").exists() else True)

    def _token(self) -> str:
        if self.k8s_token:
            return self.k8s_token
        return (SA_DIR / "token").read_text().strip()

    def run(self, action: dict) -> str:
        kind = action["type"]
        if kind == "http":
            host = urlparse(action["url"]).hostname or ""
            if not any(fnmatch.fnmatch(host, pattern) for pattern in self.allowed_hosts):
                raise PermissionError(f"host {host!r} not in allowed_hosts")
            r = self.http.request(action.get("method", "POST"), action["url"], headers=action.get("headers"),
                                  json=action.get("json"))
            r.raise_for_status()
            return f"{action.get('method', 'POST')} {action['url']} -> {r.status_code}"
        if kind in ("k8s_rollout_restart", "k8s_scale"):
            if not self.k8s_api:
                raise RuntimeError("not running in Kubernetes (no KUBERNETES_SERVICE_HOST)")
            ns, name = action["namespace"], action["deployment"]
            base = f"{self.k8s_api}/apis/apps/v1/namespaces/{ns}/deployments/{name}"
            headers = {"authorization": f"Bearer {self._token()}",
                       "content-type": "application/strategic-merge-patch+json"}
            if kind == "k8s_rollout_restart":
                # Exactly what `kubectl rollout restart` does: change a pod template annotation.
                body = {"spec": {"template": {"metadata": {"annotations": {
                    "kubectl.kubernetes.io/restartedAt": datetime.now(UTC).isoformat()}}}}}
                r = self.k8s.patch(base, headers=headers, json=body)
            else:
                replicas = int(action["replicas"])
                if replicas > int(action.get("max_replicas", 10)):
                    raise PermissionError(f"replicas {replicas} above max_replicas")
                headers["content-type"] = "application/merge-patch+json"
                r = self.k8s.patch(f"{base}/scale", headers=headers, json={"spec": {"replicas": replicas}})
            r.raise_for_status()
            return f"{kind} {ns}/{name} -> {r.status_code}"
        raise ValueError(f"unknown action type {kind!r}")


class Remediator:
    def __init__(self, rules: list[Rule], executor: Executor, enabled: bool = True, dry_run: bool = False,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.rules, self.executor, self.enabled, self.dry_run, self.clock = rules, executor, enabled, dry_run, clock
        self.history: deque[Attempt] = deque(maxlen=200)
        self._runs: dict[str, list[datetime]] = {}

    @classmethod
    def load(cls, path: str | Path, transport: httpx.BaseTransport | None = None, **kw) -> Remediator:
        data = yaml.safe_load(Path(path).read_text())
        rules = [Rule(**r) for r in data.get("rules", [])]
        enabled = data.get("enabled", True) and os.getenv("REMEDIATION_ENABLED", "true").lower() != "false"
        dry_run = data.get("dry_run", False) or os.getenv("REMEDIATION_DRY_RUN", "false").lower() == "true"
        return cls(rules, Executor(data.get("allowed_hosts", []), transport=transport), enabled, dry_run, **kw)

    def _record(self, rule: Rule, target: str, result: str, detail: str, labels: dict) -> Attempt:
        a = Attempt(uuid.uuid4().hex[:8], rule.name, target, result, detail, self.clock(), labels)
        self.history.append(a)
        log.warning("remediation", extra={"rule": rule.name, "target": target, "result": result, "detail": detail})
        return a

    def _guard(self, rule: Rule, key: str) -> str | None:
        now = self.clock()
        runs = [t for t in self._runs.get(key, []) if now - t < timedelta(hours=1)]
        self._runs[key] = runs
        if runs and now - runs[-1] < timedelta(minutes=rule.cooldown_minutes):
            return "cooldown"
        if len(runs) >= rule.max_per_hour:
            return "rate-limited"
        return None

    def _execute(self, rule: Rule, action: dict, target: str, labels: dict) -> Attempt:
        key = f"{rule.name}|{target}"
        blocked = self._guard(rule, key)
        if blocked:
            return self._record(rule, target, blocked, f"{rule.max_per_hour}/h, cooldown {rule.cooldown_minutes} min", labels)
        self._runs.setdefault(key, []).append(self.clock())
        if self.dry_run:
            return self._record(rule, target, "dry-run", f"would run {action['type']}", labels)
        try:
            return self._record(rule, target, "executed", self.executor.run(action), labels)
        except PermissionError as exc:
            return self._record(rule, target, "blocked", str(exc), labels)
        except Exception as exc:  # report, never crash the webhook
            return self._record(rule, target, "failed", f"{type(exc).__name__}: {exc}", labels)

    def handle(self, labels: dict) -> list[Attempt]:
        out = []
        for rule in (r for r in self.rules if r.matches(labels)):
            try:
                action = render(rule.action, labels)
            except KeyError as exc:
                out.append(self._record(rule, "?", "failed", str(exc), labels))
                continue
            target = action.get("url") or f"{action.get('namespace', '')}/{action.get('deployment', '')}"
            if rule.mode == "suggest" or action["type"] == "suggest":
                out.append(self._record(rule, target, "suggested", action.get("text", rule.description), labels))
            elif not self.enabled:
                out.append(self._record(rule, target, "disabled", "kill switch: REMEDIATION_ENABLED=false", labels))
            elif rule.mode == "approval":
                a = self._record(rule, target, "needs-approval", rule.description, labels)
                a.labels = {**labels, "_action": action}
                out.append(a)
            else:
                out.append(self._execute(rule, action, target, labels))
        return out

    def approve(self, attempt_id: str, by: str) -> Attempt:
        pending = next((a for a in self.history if a.id == attempt_id), None)
        if pending is None or pending.result != "needs-approval":
            raise LookupError("no pending remediation with that id")
        rule = next(r for r in self.rules if r.name == pending.rule)
        labels = {k: v for k, v in pending.labels.items() if k != "_action"}
        pending.result, pending.approved_by = "approved", by
        if not self.enabled:
            return self._record(rule, pending.target, "disabled", "kill switch: REMEDIATION_ENABLED=false", labels)
        result = self._execute(rule, pending.labels["_action"], pending.target, labels)
        result.approved_by = by
        return result
