#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
    install -d -o artworkiq -g artworkiq "$ARTWORKIQ_DATA"
    exec gosu artworkiq bash "$0"
fi

python -m uvicorn artworkiq.api:app --app-dir backend --host 127.0.0.1 --port 8000 &
backend_pid=$!
HOSTNAME=0.0.0.0 PORT="${PORT:-3000}" node /app/frontend/server.js &
frontend_pid=$!

stop_services() {
    kill -TERM "$backend_pid" "$frontend_pid" 2>/dev/null || true
    wait "$backend_pid" "$frontend_pid" 2>/dev/null || true
}

trap stop_services EXIT
trap 'exit 0' INT TERM
wait -n
