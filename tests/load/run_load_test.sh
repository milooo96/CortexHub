#!/usr/bin/env bash
set -euo pipefail

HOST="${HOST:-http://localhost:8000}"
USERS="${USERS:-50}"
SPAWN_RATE="${SPAWN_RATE:-10}"
RUN_TIME="${RUN_TIME:-5m}"

locust \
  -f tests/load/locustfile.py \
  --headless \
  --host "${HOST}" \
  --users "${USERS}" \
  --spawn-rate "${SPAWN_RATE}" \
  --run-time "${RUN_TIME}" \
  --only-summary
