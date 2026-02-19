#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="${BACKUP_DIR:-./backups/${TIMESTAMP}}"
mkdir -p "${BACKUP_DIR}"

NEO4J_CONTAINER="${NEO4J_CONTAINER:-neo4j}"
BACKUP_FILE="neo4j-${TIMESTAMP}.dump"

docker exec "${NEO4J_CONTAINER}" neo4j-admin database dump neo4j --to-path=/tmp
CONTAINER_PATH="/tmp/${BACKUP_FILE}"
docker cp "${NEO4J_CONTAINER}:${CONTAINER_PATH}" "${BACKUP_DIR}/${BACKUP_FILE}" || {
  # Neo4j may use a fixed dump filename on some versions.
  docker cp "${NEO4J_CONTAINER}:/tmp/neo4j.dump" "${BACKUP_DIR}/${BACKUP_FILE}"
}

echo "Neo4j backup complete: ${BACKUP_DIR}/${BACKUP_FILE}"
