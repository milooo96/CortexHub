#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="${BACKUP_DIR:-./backups/${TIMESTAMP}}"
mkdir -p "${BACKUP_DIR}"

scripts/backup/backup_postgres.sh
scripts/backup/backup_qdrant.sh
scripts/backup/backup_neo4j.sh

if [[ -n "${S3_BUCKET:-}" ]]; then
  aws s3 cp "${BACKUP_DIR}" "s3://${S3_BUCKET}/cortexhub/${TIMESTAMP}/" --recursive
  echo "Uploaded backups to s3://${S3_BUCKET}/cortexhub/${TIMESTAMP}/"
fi
