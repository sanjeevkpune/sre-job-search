"""Chat notifications. Slack incoming webhook when SLACK_WEBHOOK_URL is set, otherwise the
message is only logged (lab default). Notification failures never break incident handling."""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger("notify")

EMOJI = {"SEV1": ":rotating_light:", "SEV2": ":red_circle:", "SEV3": ":large_orange_circle:", "SEV4": ":white_circle:"}


def format_message(incident: dict, headline: str) -> str:
    lines = [
        f"{EMOJI.get(incident['severity'], '')} *{incident['ref']} [{incident['severity']}] {incident['title']}*",
        f"{headline}",
        f"Status: *{incident['status']}* | Commander: {incident['commander'] or 'unassigned'} | Service: {incident['service'] or '-'}",
    ]
    for a in incident.get("alerts", [])[:3]:
        if a.get("runbook_url"):
            lines.append(f"Runbook ({a['alertname']}): {a['runbook_url']}")
    return "\n".join(lines)


class Notifier:
    def __init__(self, webhook_url: str | None = None, transport: httpx.BaseTransport | None = None):
        self.webhook_url = webhook_url
        self._client = httpx.Client(timeout=3.0, transport=transport)
        self.sent: list[str] = []  # last messages, for tests and the /debug view

    def send(self, text: str) -> None:
        self.sent = (self.sent + [text])[-50:]
        log.info("notification", extra={"text": text})
        if not self.webhook_url:
            return
        try:
            self._client.post(self.webhook_url, json={"text": text}).raise_for_status()
        except httpx.HTTPError as exc:
            log.error("chat notification failed", extra={"error": str(exc)})
