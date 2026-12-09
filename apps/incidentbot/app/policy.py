"""Incident policy: severity from alert labels, and who is on call.

Severity matrix (docs: incident/playbook/incident-response-playbook.md):
  SEV1  checkout or the whole shop down / SLO page on checkout   all hands, status page, exec comms
  SEV2  a user-facing service degraded (any severity=page alert)  on-call + IC, status page if > 30 min
  SEV3  limited impact, workaround exists (severity=ticket)       on-call, business hours
  SEV4  no user impact (severity=info)                            ticket
An alert can force a level with the label `sev: SEV1`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

SEVERITIES = ("SEV1", "SEV2", "SEV3", "SEV4")
SEV1_SLOS = {"checkout-availability"}
SEV1_SERVICES_DOWN = {"frontend"}  # frontend down = whole shop down


def classify(labels: dict) -> str:
    if labels.get("sev") in SEVERITIES:
        return labels["sev"]
    severity = labels.get("severity", "")
    if severity == "page":
        if labels.get("slo") in SEV1_SLOS:
            return "SEV1"
        if labels.get("alertname") == "ShopServiceDown" and labels.get("service", labels.get("job")) in SEV1_SERVICES_DOWN:
            return "SEV1"
        return "SEV2"
    if severity == "ticket":
        return "SEV3"
    return "SEV4"


def higher(a: str, b: str) -> str:
    """The more severe of two levels (SEV1 > SEV2 ...)."""
    return min(a, b, key=SEVERITIES.index)


@dataclass
class OnCall:
    primary: str
    secondary: str
    rotation: str
    shift_ends: datetime
    escalation: list[dict]

    def to_dict(self) -> dict:
        return {"rotation": self.rotation, "primary": self.primary, "secondary": self.secondary,
                "shift_ends": self.shift_ends.isoformat(), "escalation": self.escalation}


class Schedule:
    """Weekly follow-the-rota schedule with overrides (swaps, holidays)."""

    def __init__(self, data: dict):
        r = data["rotation"]
        self.name = r["name"]
        self.start = datetime.fromisoformat(str(r["start"]))
        if self.start.tzinfo is None:
            self.start = self.start.replace(tzinfo=UTC)
        self.shift = timedelta(days=r.get("shift_days", 7))
        self.members: list[str] = r["members"]
        self.overrides = [
            {**o, "start": _dt(o["start"]), "end": _dt(o["end"])} for o in data.get("overrides", [])
        ]
        self.escalation: list[dict] = data.get("escalation", [])
        if len(self.members) < 2:
            raise ValueError("a rotation needs at least 2 people (primary + secondary)")

    @classmethod
    def load(cls, path: str | Path) -> Schedule:
        return cls(yaml.safe_load(Path(path).read_text()))

    def at(self, when: datetime | None = None) -> OnCall:
        when = when or datetime.now(UTC)
        n = int((when - self.start) / self.shift)
        primary = self.members[n % len(self.members)]
        secondary = self.members[(n + 1) % len(self.members)]
        for o in self.overrides:
            if o["start"] <= when < o["end"]:
                if o.get("role", "primary") == "primary":
                    primary = o["user"]
                else:
                    secondary = o["user"]
        return OnCall(primary, secondary, self.name, self.start + self.shift * (n + 1), self.escalation)

    def escalation_target(self, unacked_minutes: float, when: datetime | None = None) -> str:
        """Who should be engaged now for an incident nobody has acknowledged yet."""
        oc = self.at(when)
        target = oc.primary
        for step in self.escalation:
            if unacked_minutes >= step["after_minutes"]:
                target = {"primary": oc.primary, "secondary": oc.secondary}.get(step["notify"], step["notify"])
        return target


def _dt(v) -> datetime:
    d = datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=UTC)
