#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="${BACKUP_DIR:-./backups/${TIMESTAMP}}"
mkdir -p "${BACKUP_DIR}"

POSTGRES_URL="${POSTGRES_DSN:-postgresql://cortex:${POSTGRES_PASSWORD:-cortex}@localhost:5432/cortexhub}"
pg_dump "${POSTGRES_URL}" -Fc -f "${BACKUP_DIR}/postgres.dump"

echo "Postgres backup complete: ${BACKUP_DIR}/postgres.dump"
