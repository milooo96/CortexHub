#!/bin/sh
set -eu

APP_USER="${APP_USER:-cortex}"
APP_UID="${APP_UID:-1000}"
APP_GID="${APP_GID:-1000}"

WRITABLE_DIRS="/app/.fastembed_cache /app/data /app/data/uploads"

for d in $WRITABLE_DIRS; do
    mkdir -p "$d"
done

if [ "$(id -u)" = "0" ]; then
    chown -R "${APP_UID}:${APP_GID}" /app/.fastembed_cache /app/data
    exec gosu "$APP_USER" "$@"
fi

exec "$@"
