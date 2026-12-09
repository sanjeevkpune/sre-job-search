# IncidentBotDown

| | |
|---|---|
| **Severity** | page (via the **fallback** route, not through the bot) |
| **Dashboard** | sre-shop / Incidents |

## What it means
Prometheus cannot scrape incident-bot for 2 minutes. Alertmanager still sends pages, but the bot
won't create incidents, pick a commander or keep the timeline.

## Immediately
1. Check for active pages in Alertmanager (`:9093`, or `kubectl -n monitoring port-forward svc/kps-alertmanager 9093`).
   Any page there is an incident: **declare by hand** in Slack and keep the timeline in a doc.
2. Then fix the bot.

## Triage
- Compose: `docker compose ... ps incidentbot`, `docker compose ... logs --tail 100 incidentbot`.
- Kubernetes: `kubectl -n shop get pods -l app=incidentbot`, `kubectl -n shop logs deploy/incidentbot --tail 100`,
  `kubectl -n shop describe pod -l app=incidentbot` (events: image pull, OOM, probes).
- `/readyz` false → database: the bot uses the shop's PostgreSQL (`DATABASE_URL` from Secret `orders-db`).

## Mitigate
Restart/roll back the bot (Argo CD history). Once it's back, Alertmanager re-sends firing groups
every `repeat_interval` (1 h for pages): to get incidents immediately, resolve and re-fire is not
possible, so declare the open ones with `inc.py declare` and note the time the bot was down.

## Why this alert bypasses the bot
A paging system that reports its own failure through itself reports nothing. The route
`notify="fallback"` sends this alert (and `IncidentUnacknowledged`) to a separate receiver.
