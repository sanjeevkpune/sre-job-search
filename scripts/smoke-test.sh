#!/usr/bin/env bash
# End-to-end smoke test: the shop answers, lists products and takes an order.
# Usage: ./scripts/smoke-test.sh [base_url]   (default http://localhost:8080)
set -euo pipefail
BASE="${1:-http://localhost:8080}"

pass() { printf "  [pass] %s\n" "$1"; }
fail() { printf "  [FAIL] %s\n" "$1"; exit 1; }

echo "Smoke test against $BASE"
curl -fsS "$BASE/healthz" >/dev/null && pass "frontend /healthz" || fail "frontend /healthz"
count=$(curl -fsS "$BASE/api/products" | python3 -c 'import sys,json; print(len(json.load(sys.stdin)))') \
  && [ "$count" -gt 0 ] && pass "catalog returns $count products" || fail "catalog products"
order=$(curl -fsS -X POST "$BASE/api/orders" -H 'content-type: application/json' \
  -d '{"items":[{"product_id":"p-104","quantity":1}]}') || fail "place order"
id=$(echo "$order" | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')
pass "order $id placed"
curl -fsS "$BASE/api/orders/$id" >/dev/null && pass "order $id readable" || fail "read order"
echo "All smoke tests passed."
