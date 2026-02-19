#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups/latest}"
QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"

shopt -s nullglob
files=("${BACKUP_DIR}"/qdrant-*)
if (( ${#files[@]} == 0 )); then
  echo "No Qdrant snapshot files found in ${BACKUP_DIR}"
  exit 1
fi

for file in "${files[@]}"; do
  base="$(basename "${file}")"
  # Expected backup name: qdrant-<collection>-<snapshot>
  collection="$(echo "${base}" | sed -E 's/^qdrant-([^\-]+)-.*$/\1/')"
  if [[ -z "${collection}" ]]; then
    continue
  fi

  curl -fsS -X PUT \
    -H "Content-Type: application/octet-stream" \
    --data-binary "@${file}" \
    "${QDRANT_URL}/collections/${collection}/snapshots/upload"
done

echo "Qdrant restore complete"
