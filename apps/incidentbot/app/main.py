"""incident-bot: turns Alertmanager pages into incidents and keeps the record.

  Alertmanager ──webhook──► /webhook/alertmanager ──► incident (deduplicated, correlated)
                                                      ├─ severity from labels (policy.py)
                                                      ├─ commander = on-call primary (oncall.yaml)
                                                      ├─ timeline: every alert, status change, note
                                                      └─ chat message (Slack webhook or log)
  Humans:  POST /incidents/{id}/ack | mitigate | resolve | notes | commander
  Outputs: GET  /incidents/{id}/status-update   customer-facing text
           GET  /incidents/{id}/postmortem      blameless postmortem draft (markdown)
           GET  /metrics                        incidents_total, open incidents, TTA/TTR histograms
"""
from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Gauge, Histogram
from pydantic import BaseModel, Field
from shopcommon.config import env
from shopcommon.health import health_router
from shopcommon.logging import setup_logging
from shopcommon.metrics import get_metrics, instrument
from shopcommon.middleware import RequestLogMiddleware
from shopcommon.tracing import instrument_fastapi, setup_tracing
from sqlalchemy import select

from . import documents
from .db import Incident, TimelineEvent, aware, db_ok, make_engine, make_session_factory, now
from .notify import Notifier, format_message
from .policy import SEVERITIES, Schedule, classify, higher
from .remediation import Remediator

SERVICE = "incidentbot"
VERSION = os.getenv("APP_VERSION", "dev")
log = setup_logging(SERVICE, os.getenv("LOG_LEVEL", "INFO"))
setup_tracing(SERVICE, VERSION)

_reg = get_metrics().registry
INCIDENTS = Counter("incidents_total", "Incidents declared", ["severity", "source"], registry=_reg)
OPEN = Gauge("incidents_open", "Open incidents", ["severity", "status"], registry=_reg)
ALERTS = Counter("incident_alerts_total", "Alert notifications received", ["outcome"], registry=_reg)
_BUCKETS = (60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 43200, 86400)
TTA = Histogram("incident_time_to_acknowledge_seconds", "Declared -> acknowledged", ["severity"],
                buckets=_BUCKETS, registry=_reg)
REMEDIATIONS = Counter("remediation_attempts_total", "Auto-remediation decisions", ["rule", "result"], registry=_reg)
TTM = Histogram("incident_time_to_mitigate_seconds", "Impact start -> mitigated", ["severity"],
                buckets=_BUCKETS, registry=_reg)

STATUS_ORDER = ("triggered", "acknowledged", "mitigated", "resolved")


class Actor(BaseModel):
    by: str = Field(min_length=1, max_length=64)
    note: str | None = Field(None, max_length=2000)


class Declare(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    severity: str = Field(pattern="^SEV[1-4]$")
    service: str | None = None
    by: str = Field(min_length=1, max_length=64)
    commander: str | None = None


class Note(BaseModel):
    by: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    kind: str = Field("note", pattern="^(note|comms|action)$")


class Commander(BaseModel):
    by: str
    commander: str


def _alert_summary(alert: dict) -> dict:
    labels, ann = alert.get("labels", {}), alert.get("annotations", {})
    return {"alertname": labels.get("alertname", "unknown"), "fingerprint": alert.get("fingerprint"),
            "summary": ann.get("summary", ""), "runbook_url": ann.get("runbook_url")}


def _parse_ts(value: str | None) -> datetime | None:
    if not value or value.startswith("0001-"):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def create_app(database_url: str | None = None, schedule: Schedule | None = None,
               notifier: Notifier | None = None, clock=now, remediator: Remediator | None = None) -> FastAPI:
    engine = make_engine(database_url or env("DATABASE_URL", "sqlite:///./incidents.db"))
    Session = make_session_factory(engine)
    schedule = schedule or Schedule.load(env("ONCALL_SCHEDULE", str(Path(__file__).with_name("oncall.yaml"))))
    notifier = notifier or Notifier(env("SLACK_WEBHOOK_URL"))
    remediator = remediator or Remediator.load(env("REMEDIATION_RULES", str(Path(__file__).with_name("remediation.yaml"))),
                                               clock=clock)

    app = FastAPI(title="incident-bot", version=VERSION)
    app.state.notifier = notifier
    app.add_middleware(RequestLogMiddleware)
    instrument(app, SERVICE, VERSION)
    instrument_fastapi(app)
    app.include_router(health_router({"database": lambda: db_ok(engine)}))

    def refresh_open_gauge(session) -> None:
        for sev in SEVERITIES:
            for st in STATUS_ORDER[:-1]:
                OPEN.labels(sev, st).set(0)
        for inc in session.scalars(select(Incident).where(Incident.status != "resolved")):
            OPEN.labels(inc.severity, inc.status).inc()

    def add_event(inc: Incident, kind: str, text: str, author: str = "incident-bot") -> None:
        inc.events.append(TimelineEvent(kind=kind, text=text, author=author, at=clock()))

    def get(session, incident_id: int) -> Incident:
        inc = session.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="incident not found")
        return inc

    def find_related(session, group_key: str, service: str | None) -> Incident | None:
        """Dedup: same Alertmanager group -> same incident. Correlation: another alert for a
        service that already has an open incident joins it instead of opening a second one."""
        open_q = select(Incident).where(Incident.status != "resolved").order_by(Incident.id.desc())
        inc = session.scalars(open_q.where(Incident.group_key == group_key)).first()
        if inc or not service:
            return inc
        return session.scalars(open_q.where(Incident.service == service)).first()

    # ------------------------------------------------------------------ Alertmanager
    @app.post("/webhook/alertmanager")
    def alertmanager(payload: dict) -> dict:
        """Alertmanager webhook (version 4). Idempotent: Alertmanager re-sends groups."""
        group_key = payload.get("groupKey", "")
        common = payload.get("commonLabels", {})
        alerts = payload.get("alerts", [])
        firing = [a for a in alerts if a.get("status") == "firing"]
        service = common.get("service") or common.get("job") or (firing[0]["labels"].get("service") if firing else None)
        with Session() as session:
            inc = find_related(session, group_key, service)
            if firing:
                severity = classify({**common, **firing[0].get("labels", {})})
                for a in firing[1:]:
                    severity = higher(severity, classify(a.get("labels", {})))
                summaries = [_alert_summary(a) for a in firing]
                if inc is None:
                    starts = [t for t in (_parse_ts(a.get("startsAt")) for a in firing) if t]
                    oncall = schedule.at(clock())
                    title = firing[0].get("annotations", {}).get("summary") or common.get("alertname", "alert")
                    inc = Incident(title=title[:200], severity=severity, service=service, group_key=group_key,
                                   commander=oncall.primary, alerts=summaries, source="alert",
                                   started_at=min(starts) if starts else clock(), declared_at=clock())
                    session.add(inc)
                    add_event(inc, "alert", f"Declared from alert(s): {', '.join(s['alertname'] for s in summaries)}")
                    add_event(inc, "role", f"Incident commander: {oncall.primary} (on-call primary, "
                                           f"secondary {oncall.secondary})")
                    session.commit()
                    INCIDENTS.labels(severity, "alert").inc()
                    ALERTS.labels("new_incident").inc()
                    notifier.send(format_message(inc.to_dict(), f"New incident. {oncall.primary}, please acknowledge."))
                else:
                    known = {a.get("fingerprint") for a in inc.alerts}
                    new = [s for s in summaries if s["fingerprint"] not in known]
                    if new:
                        inc.alerts = inc.alerts + new
                        add_event(inc, "alert", f"Related alert(s) joined: {', '.join(s['alertname'] for s in new)}")
                        ALERTS.labels("correlated").inc()
                    else:
                        ALERTS.labels("duplicate").inc()
                    if higher(severity, inc.severity) != inc.severity:
                        add_event(inc, "status", f"Severity raised {inc.severity} -> {severity}")
                        inc.severity = severity
                        notifier.send(format_message(inc.to_dict(), f"Severity raised to {severity}."))
                    session.commit()
            elif inc is not None:
                # All alerts of the group resolved. Humans decide when the incident is resolved,
                # but we record it and move a still-open incident to mitigated.
                add_event(inc, "alert", "All alerts in the group resolved")
                if inc.status in ("triggered", "acknowledged"):
                    inc.status = "mitigated"
                    inc.mitigated_at = clock()
                    TTM.labels(inc.severity).observe(inc.durations()["time_to_mitigate_s"] or 0)
                    add_event(inc, "status", "Status -> mitigated (alerts cleared)")
                session.commit()
                ALERTS.labels("resolved").inc()
            else:
                ALERTS.labels("resolved_unknown").inc()
                return {"incident": None}
            refresh_open_gauge(session)
            return {"incident": inc.ref, "status": inc.status, "severity": inc.severity}

    # ------------------------------------------------------------------ humans
    @app.post("/incidents", status_code=201)
    def declare(body: Declare) -> dict:
        """Manual declaration: anyone may declare; it is cheaper to downgrade than to be late."""
        oncall = schedule.at(clock())
        with Session() as session:
            inc = Incident(title=body.title, severity=body.severity, service=body.service, source="manual",
                           commander=body.commander or oncall.primary, alerts=[],
                           started_at=clock(), declared_at=clock())
            session.add(inc)
            add_event(inc, "status", f"Declared manually as {body.severity}", body.by)
            add_event(inc, "role", f"Incident commander: {inc.commander}", body.by)
            session.commit()
            INCIDENTS.labels(body.severity, "manual").inc()
            refresh_open_gauge(session)
            notifier.send(format_message(inc.to_dict(), f"Declared by {body.by}."))
            return inc.to_dict()

    @app.get("/incidents")
    def list_incidents(status: str | None = None) -> list[dict]:
        with Session() as session:
            q = select(Incident).order_by(Incident.id.desc())
            if status == "open":
                q = q.where(Incident.status != "resolved")
            elif status:
                q = q.where(Incident.status == status)
            return [i.to_dict() for i in session.scalars(q)]

    @app.get("/incidents/{incident_id}")
    def show(incident_id: int) -> dict:
        with Session() as session:
            inc = get(session, incident_id)
            d = inc.to_dict(with_events=True)
            if inc.status == "triggered":
                waited = (clock() - aware(inc.declared_at)).total_seconds() / 60
                d["escalate_to"] = schedule.escalation_target(waited, clock())
            return d

    def transition(incident_id: int, to: str, body: Actor) -> dict:
        with Session() as session:
            inc = get(session, incident_id)
            if STATUS_ORDER.index(to) <= STATUS_ORDER.index(inc.status):
                raise HTTPException(status_code=409, detail=f"incident is already {inc.status}")
            ts = clock()
            # Skipping steps fills them in: resolving an unacknowledged incident acknowledges it too.
            newly_set = []
            for step in STATUS_ORDER[STATUS_ORDER.index(inc.status) + 1: STATUS_ORDER.index(to) + 1]:
                field = {"acknowledged": "acknowledged_at", "mitigated": "mitigated_at", "resolved": "resolved_at"}[step]
                if getattr(inc, field) is None:
                    setattr(inc, field, ts)
                    newly_set.append(field)
            inc.status = to
            durations = inc.durations()
            if "acknowledged_at" in newly_set:
                TTA.labels(inc.severity).observe(durations["time_to_acknowledge_s"])
            if "mitigated_at" in newly_set:
                TTM.labels(inc.severity).observe(durations["time_to_mitigate_s"])
            add_event(inc, "status", f"Status -> {to}" + (f": {body.note}" if body.note else ""), body.by)
            session.commit()
            refresh_open_gauge(session)
            notifier.send(format_message(inc.to_dict(), f"{body.by}: status -> {to}."
                                         + (f" {body.note}" if body.note else "")))
            return inc.to_dict()

    @app.post("/incidents/{incident_id}/ack")
    def ack(incident_id: int, body: Actor) -> dict:
        return transition(incident_id, "acknowledged", body)

    @app.post("/incidents/{incident_id}/mitigate")
    def mitigate(incident_id: int, body: Actor) -> dict:
        return transition(incident_id, "mitigated", body)

    @app.post("/incidents/{incident_id}/resolve")
    def resolve(incident_id: int, body: Actor) -> dict:
        return transition(incident_id, "resolved", body)

    @app.post("/incidents/{incident_id}/notes", status_code=201)
    def note(incident_id: int, body: Note) -> dict:
        with Session() as session:
            inc = get(session, incident_id)
            add_event(inc, body.kind, body.text, body.by)
            session.commit()
            return inc.events[-1].to_dict()

    @app.post("/incidents/{incident_id}/commander")
    def handover(incident_id: int, body: Commander) -> dict:
        """Explicit IC handover: the timeline must always say who is in charge."""
        with Session() as session:
            inc = get(session, incident_id)
            old, inc.commander = inc.commander, body.commander
            add_event(inc, "role", f"Commander handover {old} -> {body.commander}", body.by)
            session.commit()
            notifier.send(format_message(inc.to_dict(), f"{body.commander} is now incident commander."))
            return inc.to_dict()

    @app.get("/incidents/{incident_id}/status-update")
    def status_update(incident_id: int, state: str | None = None) -> dict:
        if state and state not in documents.STATUS_PAGE_TEXT:
            raise HTTPException(status_code=422, detail=f"state must be one of {list(documents.STATUS_PAGE_TEXT)}")
        with Session() as session:
            return documents.status_update(get(session, incident_id).to_dict(), state)

    @app.get("/incidents/{incident_id}/postmortem", response_class=PlainTextResponse)
    def postmortem(incident_id: int) -> str:
        with Session() as session:
            return documents.postmortem(get(session, incident_id), datetime.now(UTC))

    # ------------------------------------------------------------------ runbook automation
    def audit(attempt) -> dict:
        """Metric + chat + timeline of a related open incident, for every decision."""
        REMEDIATIONS.labels(attempt.rule, attempt.result).inc()
        d = attempt.to_dict()
        with Session() as session:
            inc = None
            if d["service"]:
                inc = session.scalars(select(Incident).where(Incident.status != "resolved",
                                                             Incident.service == d["service"])
                                      .order_by(Incident.id.desc())).first()
            if inc:
                who = attempt.approved_by or "remediation"
                add_event(inc, "action", f"Auto-remediation {attempt.rule}: {attempt.result} ({attempt.detail})", who)
                session.commit()
                d["incident"] = inc.ref
        if attempt.result in ("executed", "failed", "needs-approval", "blocked"):
            notifier.send(f":robot_face: remediation *{attempt.rule}* on {attempt.target}: *{attempt.result}*"
                          f" - {attempt.detail}" + (f" (approve: inc.py approve {attempt.id})"
                                                     if attempt.result == "needs-approval" else ""))
        return d

    @app.post("/webhook/remediation")
    def remediation_webhook(payload: dict) -> list[dict]:
        """Alertmanager receiver for alerts labelled `remediation`. Resolved alerts do nothing."""
        out = []
        for alert in payload.get("alerts", []):
            if alert.get("status") == "firing":
                out += [audit(a) for a in remediator.handle(alert.get("labels", {}))]
        return out

    @app.get("/remediations")
    def remediations() -> list[dict]:
        return [a.to_dict() for a in reversed(remediator.history)]

    @app.post("/remediations/{attempt_id}/approve")
    def approve(attempt_id: str, body: Actor) -> dict:
        try:
            return audit(remediator.approve(attempt_id, body.by))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/oncall")
    def oncall() -> dict:
        return schedule.at(clock()).to_dict()

    return app


app = create_app() if os.getenv("INCIDENTBOT_SKIP_AUTOCREATE") != "1" else None
