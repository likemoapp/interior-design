#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
. scripts/env.sh
umask 077
# Refuse to interfere with a running studio.
python - <<'PY'
import socket
for port in (48210,48211):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        s.bind(("127.0.0.1",port))
PY
./scripts/db.sh start
python services/core/db.py sweep
python -m uvicorn main:app --app-dir services/core --host 127.0.0.1 --port 48211 --no-access-log &
api=$!
web=""
cleanup(){
 trap - EXIT INT TERM
 if [ -n "$web" ]; then kill "$web" 2>/dev/null || true; wait "$web" 2>/dev/null || true; fi
 kill "$api" 2>/dev/null || true
 wait "$api" 2>/dev/null || true
 ./scripts/db.sh stop
}
trap 'exit 0' INT TERM
trap cleanup EXIT
for i in $(seq 1 60); do
 if curl -fsS --max-time 1 http://127.0.0.1:48211/health >/dev/null 2>&1; then break; fi
 kill -0 "$api"
 sleep 1
done
curl -fsS --max-time 2 http://127.0.0.1:48211/health >/dev/null
(cd apps/web && exec node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 48210) &
web=$!
while kill -0 "$api" 2>/dev/null && kill -0 "$web" 2>/dev/null; do sleep 1; done
exit 1
