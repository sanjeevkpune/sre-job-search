#!/usr/bin/env bash
# Mystery drill: injects one random hidden fault into the local shop and starts a
# timer. Find it using only Grafana (metrics, logs, traces), then reveal.
#
#   ./scripts/mystery-drill.sh start     # pick and inject a fault, start the clock
#   ./scripts/mystery-drill.sh reveal    # show what it was and how long you took
#   ./scripts/mystery-drill.sh clear     # remove all faults
#
# Needs the compose stack with observability (make obs-up) and traffic (make load).
set -euo pipefail
STATE="${TMPDIR:-/tmp}/sre-shop-mystery-drill"
TOKEN="drill-token"

put() {  # port json
  curl -fsS -X PUT "localhost:$1/admin/faults" -H "x-admin-token: $TOKEN" \
    -H 'content-type: application/json' -d "$2" >/dev/null
}

clear_all() {
  for p in 8080 8001 8002; do
    curl -fsS -X DELETE "localhost:$p/admin/faults" -H "x-admin-token: $TOKEN" >/dev/null || true
  done
}

case "${1:-}" in
  start)
    clear_all
    scenarios=(
      "8001|{\"latency_ms\":1200,\"latency_rate\":0.5,\"route\":\"/products/{product_id}/reserve\"}|catalog: half of stock reservations take 1.2 s (slow dependency for orders)"
      "8002|{\"error_rate\":0.3,\"route\":\"/orders\"}|orders: 30% of POST /orders fail with 500 (its own bug)"
      "8001|{\"error_rate\":0.5,\"route\":\"/products\"}|catalog: half of product-list calls fail (frontend shows 5xx to users)"
      "8080|{\"latency_ms\":800,\"latency_rate\":0.2}|frontend: 20% of all requests delayed 800 ms (the gateway itself)"
      "8002|{\"latency_ms\":2500,\"latency_rate\":0.2,\"route\":\"/orders\"}|orders: 20% of orders take 2.5 s (tail latency, p50 looks fine)"
    )
    pick="${scenarios[$((RANDOM % ${#scenarios[@]}))]}"
    IFS='|' read -r port body answer <<<"$pick"
    put "$port" "$body"
    printf '%s\n%s\n' "$(date +%s)" "$answer" >"$STATE"
    echo "A fault is now active somewhere in the shop. Clock started at $(date +%H:%M:%S)."
    echo "Find: which service, which route, what kind of failure, and the evidence (a trace id)."
    ;;
  reveal)
    [ -f "$STATE" ] || { echo "no drill running"; exit 1; }
    start=$(head -1 "$STATE"); answer=$(tail -1 "$STATE")
    mins=$(( ($(date +%s) - start) / 60 ))
    echo "Answer: $answer"
    echo "Your time: ${mins} min. Write it up: docs/week-04/README.md, Saturday deliverable."
    ;;
  clear)
    clear_all
    : >"$STATE"
    echo "faults cleared"
    ;;
  *)
    echo "usage: $0 start|reveal|clear"; exit 2 ;;
esac
