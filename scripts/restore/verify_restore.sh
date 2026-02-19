#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
API_KEY="${API_KEY:-}"

curl -fsS "${BASE_URL}/v1/health" > /tmp/cortex-restore-health.json
cat /tmp/cortex-restore-health.json

if [[ -n "${API_KEY}" ]]; then
  curl -fsS -X POST "${BASE_URL}/v1/memory/query" \
    -H "Authorization: Bearer ${API_KEY}" \
    -H "Content-Type: application/json" \
    -d '{"query":"restore verification","agent_id":"restore-check","top_k":1}' \
    > /tmp/cortex-restore-query.json
  cat /tmp/cortex-restore-query.json
fi

echo "Restore verification completed"
