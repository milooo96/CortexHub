#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups/latest}"

scripts/restore/restore_postgres.sh
scripts/restore/restore_qdrant.sh
scripts/restore/restore_neo4j.sh
scripts/restore/verify_restore.sh

echo "Restore completed from ${BACKUP_DIR}"
