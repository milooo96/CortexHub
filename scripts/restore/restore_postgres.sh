#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups/latest}"
POSTGRES_DSN="${POSTGRES_DSN:-postgresql://cortex:${POSTGRES_PASSWORD:-cortex}@localhost:5432/cortexhub}"
BACKUP_FILE="${POSTGRES_BACKUP_FILE:-${BACKUP_DIR}/postgres.dump}"

if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "Postgres backup file not found: ${BACKUP_FILE}"
  exit 1
fi

pg_restore --clean --if-exists --no-owner --dbname="${POSTGRES_DSN}" "${BACKUP_FILE}"
echo "Postgres restore complete"
