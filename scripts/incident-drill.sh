#!/usr/bin/env bash
# End-to-end incident drill on the local stack (make obs-up + make load running).
#
#   1. injects a real fault (catalog product list 50% errors)
#   2. waits for the SLO burn-rate page -> Alertmanager -> incident-bot creates an incident
#   3. tells you what to do as incident commander, step by step
#
#   ./scripts/incident-drill.sh start      # inject and wait for the incident (5-10 min)
#   ./scripts/incident-drill.sh mitigate   # remove the fault (you decide when)
#   ./scripts/incident-drill.sh finish     # write the postmortem draft for the latest incident
set -euo pipefail
INC="python3 $(dirname "$0")/inc.py"
BOT="${INCIDENT_BOT_URL:-http://localhost:8090}"

first_id() {  # first incident id from a JSON list on stdin, or empty
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["id"] if d else "")'
}

case "${1:-}" in
  start)
    curl -fsS "$BOT/healthz" >/dev/null || { echo "incident-bot not reachable at $BOT: run make obs-up"; exit 1; }
    curl -fsS -X PUT localhost:8001/admin/faults -H "x-admin-token: drill-token" \
      -H 'content-type: application/json' -d '{"error_rate":0.5,"route":"/products"}' >/dev/null
    echo "$(date +%H:%M:%S) Fault injected: catalog /products fails 50%. Is 'make load' running? It must be."
    echo "Waiting for the burn-rate page to become an incident (needs ~5 min of errors + for: 2m)..."
    for _ in $(seq 1 90); do
      id=$(curl -fsS "$BOT/incidents?status=open" | first_id)
      if [[ -n "$id" ]]; then
        echo; $INC show "$id"; echo
        cat <<STEPS
You are the incident commander. Work the playbook (incident/playbook/incident-response-playbook.md):
  $INC ack $id
  $INC note $id "Impact: product list failing for ~50% of requests"
  $INC status-update $id                  # post this to the 'status page'
  ... find the cause with Grafana (SLO, Overview, Explore logs/traces) ...
  ./scripts/incident-drill.sh mitigate    # = the fix
  $INC mitigate $id --note "fault removed, error ratio back to baseline"
  $INC resolve $id
  ./scripts/incident-drill.sh finish
STEPS
        exit 0
      fi
      sleep 10; printf '.'
    done
    echo; echo "No incident after 15 min: check Prometheus alerts (:9090/alerts), Alertmanager (:9093), docker compose logs incidentbot"
    exit 1 ;;
  mitigate)
    make -s fault-clear
    echo "$(date +%H:%M:%S) Fault removed. Watch the 5m burn rate drop on the SLO dashboard." ;;
  finish)
    id=$(curl -fsS "$BOT/incidents" | first_id)
    [[ -n "$id" ]] || { echo "no incidents"; exit 1; }
    mkdir -p incident/postmortems
    out="incident/postmortems/$(date +%F)-INC-$(printf %04d "$id")-drill.md"
    $INC postmortem "$id" > "$out"
    echo "Postmortem draft: $out  (fill in summary, impact, contributing factors, actions)" ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
