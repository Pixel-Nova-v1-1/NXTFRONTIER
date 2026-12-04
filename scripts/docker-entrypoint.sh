#!/bin/sh
mkdir -p "${NOVA_STUDY_DATA_DIR:-/app/data}/uploads" 2>/dev/null || true
echo "[entrypoint] Starting Nova Study..."
exec "$@"
