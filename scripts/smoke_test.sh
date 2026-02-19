#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
NAMESPACE="${NAMESPACE:-dev-namespace}"

curl -fsS "${BASE_URL}/v1/health" > /tmp/cortex-smoke-health.json
cat /tmp/cortex-smoke-health.json

KEY_RESP=$(curl -fsS -X POST "${BASE_URL}/v1/auth/keys" \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"smoke\",\"namespace_id\":\"${NAMESPACE}\"}")
API_KEY=$(echo "${KEY_RESP}" | python -c "import json,sys; print(json.load(sys.stdin).get('key',''))")

echo "Created API key"

STORE_RESP=$(curl -fsS -X POST "${BASE_URL}/v1/memory/store" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"text":"smoke memory","agent_id":"smoke-agent","project_id":"smoke-project"}')

echo "${STORE_RESP}" > /tmp/cortex-smoke-store.json
MEMORY_ID=$(echo "${STORE_RESP}" | python -c "import json,sys; print(json.load(sys.stdin).get('memory_id',''))")

curl -fsS -X POST "${BASE_URL}/v1/memory/query" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"query":"smoke","agent_id":"smoke-agent","project_id":"smoke-project","top_k":3}' \
  > /tmp/cortex-smoke-query.json

curl -fsS -X DELETE "${BASE_URL}/v1/memory/${MEMORY_ID}" \
  -H "Authorization: Bearer ${API_KEY}" > /tmp/cortex-smoke-delete.json

echo "Smoke test completed"
