#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
API_KEY="${API_KEY:-}"

if [[ -z "${API_KEY}" ]]; then
  echo "API_KEY is required for staging validation"
  exit 1
fi

echo "[1/6] Running migrations"
alembic upgrade head

echo "[2/6] Checking health endpoint"
curl -fsS "${BASE_URL}/v1/health" > /tmp/cortex-health.json
cat /tmp/cortex-health.json

echo "[3/6] Running memory smoke test"
STORE_PAYLOAD='{"text":"staging smoke memory","agent_id":"staging-agent","project_id":"staging-project"}'
QUERY_PAYLOAD='{"query":"staging smoke","agent_id":"staging-agent","project_id":"staging-project","top_k":3}'

curl -fsS -X POST "${BASE_URL}/v1/memory/store" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "${STORE_PAYLOAD}" > /tmp/cortex-store.json

curl -fsS -X POST "${BASE_URL}/v1/memory/query" \
  -H "Authorization: Bearer ${API_KEY}" \
  -H "Content-Type: application/json" \
  -d "${QUERY_PAYLOAD}" > /tmp/cortex-query.json

cat /tmp/cortex-query.json

echo "[4/6] Validating Celery availability"
celery -A workers.celery_app.celery_app inspect ping

echo "[5/6] Running backup scripts"
./scripts/backup/backup_all.sh

echo "[6/6] Done"
echo "Staging validation completed successfully"
