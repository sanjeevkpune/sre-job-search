# Week 7 command reference: incident management, on-call, postmortems

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `scripts/inc.py`, `scripts/incident-drill.sh`, `incident/README.md` and the CI workflows.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md).

- The incident bot runs at http://localhost:8090 with `make obs-up` (API docs at http://localhost:8090/docs).
- `scripts/inc.py` talks to it. Set `INCIDENT_BOT_URL` to use another address, such as a port-forward.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make incidents` | Lists incidents from the local incident bot. | `python3 scripts/inc.py list` |
| `make oncall` | Shows who is on call now (primary and secondary) from the rotation. | `python3 scripts/inc.py oncall` |
| `make incident-drill` | End-to-end drill (about 10 minutes): injects a fault, waits for the alert to page, the bot opens an incident, then prints the steps to work it. | `./scripts/incident-drill.sh start` |
| `make am-test` | Checks the Alertmanager config, and that pages, tooling alerts and tickets go to the right receivers. Needs amtool. | `amtool check-config ...` and three `amtool config routes test ... --verify.receivers=<name>` |

---

## 2. The incident CLI (`scripts/inc.py`)

| Command | What it does |
|---|---|
| `python3 scripts/inc.py oncall` | Who is on call right now. |
| `python3 scripts/inc.py list [--open]` | All incidents, or only open ones. |
| `python3 scripts/inc.py declare "Checkout errors reported by support" --sev SEV2 --service orders --by you` | Declares an incident by hand (for problems a customer or colleague reports before any alert). |
| `python3 scripts/inc.py show 1` | One incident with its full timeline. |
| `python3 scripts/inc.py ack 1 --by you` | Acknowledges it: stops escalation to the secondary at 5 minutes. |
| `python3 scripts/inc.py note 1 "Rolled back catalog to the previous image" --by you [--kind comms\|action]` | Adds a timeline entry. `--kind` marks it as communication or an action taken, which the postmortem uses. |
| `python3 scripts/inc.py commander 1 <name> --by you` | Hands the incident commander role to someone else, recorded on the timeline. |
| `python3 scripts/inc.py mitigate 1 --by you --note "error rate back to baseline"` | Marks the impact as stopped. Time to mitigate is measured to here. |
| `python3 scripts/inc.py resolve 1 --by you` | Closes the incident once the cause is fixed. |
| `python3 scripts/inc.py status-update 1 [--state Identified]` | Drafts a status-page update from the incident's state. |
| `python3 scripts/inc.py postmortem 1 > incident/postmortems/<date>-INC-0001.md` | Writes a postmortem draft with the timeline and durations filled in. |

### Inside `scripts/incident-drill.sh`

| Command | What it does |
|---|---|
| `curl -fsS "$BOT/healthz"` | Checks the incident bot is up before starting. |
| `curl -fsS -X PUT localhost:8001/admin/faults -H "x-admin-token: drill-token" -d '{...}'` | Injects the drill's fault into catalog. |
| `curl -fsS "$BOT/incidents?status=open"` | Polls until the alert has opened an incident. |
| `python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["id"] if d else "")'` | Pulls the newest incident's ID out of the JSON. |

---

## 3. Testing the incident bot and its alerts

| Command | What it does |
|---|---|
| `cd apps/incidentbot && pytest -q` | The bot's unit tests (severity policy, grouping, escalation, timeline). |
| `curl -XPOST localhost:8090/webhook/alertmanager -H 'content-type: application/json' -d @apps/incidentbot/tests/sample-alert.json` | Sends a fake Alertmanager notification to the bot, so you can test it without breaking anything. `-d @file` sends a file as the body. |
| `make load RPS=5 DURATION=3600` | An hour of traffic so the SLO alerts can fire during the drill. |
| `make test` / `make rules-test` | All service tests, and the alert rule tests. |

---

## 4. Alertmanager routing (amtool)

| Command | What it does |
|---|---|
| `amtool check-config observability/alertmanager/alertmanager.yml` | Validates the config file. |
| `amtool config routes test --config.file=observability/alertmanager/alertmanager.yml severity=page alertname=X` | Which receiver an alert with these labels reaches. |
| `amtool config routes test ... --verify.receivers=oncall-page severity=page alertname=ShopServiceDown` | Same, but fails unless the receiver is the one you expect. That turns routing into a test. |
| `amtool config routes test --verify.receivers=fallback notify=fallback severity=page` | Alerts about the incident tooling must skip the bot and go to the fallback channel. |
| `amtool alert query --alertmanager.url=http://localhost:9093` | Alerts firing now. |
| `amtool silence add <matchers> --duration=<d> --comment="<why>"` | Silences an alert during planned work. |
| `docker compose ... logs alertmanager \| grep -i webhook` | Errors delivering notifications to the bot. |
| `docker compose ... logs incidentbot` | What the bot received and did. |

---

## 5. On Kubernetes

| Command | What it does |
|---|---|
| `kubectl -n shop port-forward svc/incidentbot 8090:80` | Reaches the in-cluster bot at localhost:8090, so `inc.py` works against it. |
| `kubectl -n shop logs deploy/incidentbot` | The bot's logs on the cluster. |

---

## 6. CI

| Command | Where | What it does |
|---|---|---|
| `am() { docker run --rm -v "$PWD/observability/alertmanager:/c:ro" --entrypoint amtool prom/alertmanager:v0.35.1 "$@"; }` | `validate.yml`, `alertmanager` job | Defines a shell function that runs amtool from the official image, so CI needs no install. `:ro` mounts the config read-only. |
| `am check-config /c/alertmanager.yml` and four `am config routes test ... --verify.receivers=...` | same | The `make am-test` checks, plus "info alerts go nowhere" (`--verify.receivers=null severity=info`). |
| `pytest -q` in `apps/incidentbot` | `ci.yml` | The bot is a fourth service in the build matrix, so it's tested, built and deployed like the others. |
