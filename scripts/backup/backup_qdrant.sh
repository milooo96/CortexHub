#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="${BACKUP_DIR:-./backups/${TIMESTAMP}}"
mkdir -p "${BACKUP_DIR}"

QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
COLLECTIONS_JSON="${BACKUP_DIR}/qdrant-collections.json"

curl -fsS "${QDRANT_URL}/collections" -o "${COLLECTIONS_JSON}"

python - <<'PY' "${COLLECTIONS_JSON}" "${QDRANT_URL}" "${BACKUP_DIR}"
import json
import pathlib
import sys
import urllib.request

collections_file = pathlib.Path(sys.argv[1])
qdrant_url = sys.argv[2]
backup_dir = pathlib.Path(sys.argv[3])

payload = json.loads(collections_file.read_text())
collections = payload.get("result", {}).get("collections", [])

for collection in collections:
    name = collection.get("name")
    if not name:
        continue
    req = urllib.request.Request(
        f"{qdrant_url}/collections/{name}/snapshots",
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        response_data = json.loads(resp.read().decode("utf-8"))

    snapshot_name = response_data.get("result", {}).get("name")
    if not snapshot_name:
        continue

    snapshot_path = backup_dir / f"qdrant-{name}-{snapshot_name}"
    with urllib.request.urlopen(
        f"{qdrant_url}/collections/{name}/snapshots/{snapshot_name}"
    ) as resp:
        snapshot_path.write_bytes(resp.read())

print("Qdrant snapshots completed")
PY

echo "Qdrant backup completed in ${BACKUP_DIR}"
