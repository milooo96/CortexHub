#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups/latest}"
NEO4J_CONTAINER="${NEO4J_CONTAINER:-neo4j}"

backup_file="${NEO4J_BACKUP_FILE:-}"
if [[ -z "${backup_file}" ]]; then
  latest=$(ls -1 "${BACKUP_DIR}"/neo4j-*.dump 2>/dev/null | tail -n 1 || true)
  backup_file="${latest}"
fi

if [[ -z "${backup_file}" || ! -f "${backup_file}" ]]; then
  echo "Neo4j dump file not found"
  exit 1
fi

docker cp "${backup_file}" "${NEO4J_CONTAINER}:/tmp/neo4j.dump"
docker exec "${NEO4J_CONTAINER}" neo4j-admin database load neo4j --from-path=/tmp --overwrite-destination=true

echo "Neo4j restore complete"
