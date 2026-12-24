#!/usr/bin/env bash
# Check a running copy on Cloud Run from outside, with no sign-in and no AI model call.
#   bash scripts/check_live.sh https://ADDRESS [REVISION]
set -euo pipefail
url=${1%/} revision=${2:-}
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$@" || true; }

health=""
for _ in {1..20}; do
  if [[ $(code "$url/health") == 403 ]]; then
    echo "::warning::This service is closed to the public, so only its start was checked, not its pages."
    exit 0
  fi
  health=$(curl -fsS --max-time 30 "$url/health" 2>/dev/null || true)
  [[ $health == *'"status":"ok"'* && $health == *"\"version\":\"$revision"* ]] && break
  sleep 3
done
[[ $health == *'"status":"ok"'* && $health == *"\"version\":\"$revision"* ]] || { echo "The new version does not answer"; exit 1; }

want() {
  local got
  got=$(code "${@:3}")
  [[ $got == "$2" ]] || { echo "$1: got $got, want $2"; exit 1; }
  echo "$1: $got"
}
json=(-H 'Content-Type: application/json')
want "Page" 200 "$url/"
want "Privacy page" 200 "$url/privacy"
want "Question without sign-in" 401 "${json[@]}" -d '{"text":"PNR status for 2342"}' "$url/api/ask"
want "Staff part without sign-in" 401 "$url/api/parts"
want "MCP server without sign-in" 401 "${json[@]}" -d '{}' "$url/mcp"
curl -fsS "$url/api/start" | grep -q '"stand_in":false' || { echo "The stand-in sign-in is open"; exit 1; }
echo "All live checks passed"
