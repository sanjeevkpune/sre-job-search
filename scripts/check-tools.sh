#!/usr/bin/env bash
# Checks that every tool the lab needs is installed, and prints its version.
# Usage: ./scripts/check-tools.sh
set -uo pipefail

missing=0
check() {
  local name="$1"; shift
  if command -v "$name" >/dev/null 2>&1; then
    printf "  [ok]      %-10s %s\n" "$name" "$("$@" 2>&1 | head -1)"
  else
    printf "  [MISSING] %-10s\n" "$name"
    missing=$((missing + 1))
  fi
}

echo "Required tools:"
check git       git --version
check aws       aws --version
check terraform terraform version
check kubectl   kubectl version --client
check jq        jq --version
check make      make --version

echo "Needed from week 2 onwards:"
check docker    docker --version
check helm      helm version --short
check python3   python3 --version

echo "Optional but handy:"
check k9s       k9s version --short
check kind      kind version

if [ "$missing" -gt 0 ]; then
  echo
  echo "$missing tool(s) missing. See docs/week-01/README.md, 'Sunday: laptop setup'."
  exit 1
fi
echo
echo "All good."
