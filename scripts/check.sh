#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
mkdir -p .runtime
export D01_RUNTIME="$(mktemp -d "$PWD/.runtime/acceptance-XXXXXXXX")"
unset D01_SOCKET D01_OBJECTS
. scripts/env.sh
export PYTHONPATH="$PWD/services/core"
logs="${D01_TEST_LOGS:-$D01_RUNTIME/logs}"
export D01_SCREENSHOTS="${D01_SCREENSHOTS:-$D01_RUNTIME/screenshots}"
mkdir -p "$logs" "$D01_SCREENSHOTS"
printf 'Test receipts: %s\n' "$logs"
start(){
 ./scripts/start.sh >> "$logs/services.txt" 2>&1 &
 runner=$!
 for i in $(seq 1 80); do
   kill -0 "$runner" || { cat "$logs/services.txt"; exit 1; }
   if curl -fsS --max-time 2 http://127.0.0.1:48210/studio-api/health > "$logs/health.json" 2>/dev/null; then return; fi
   sleep 1
 done
 exit 1
}
stop(){
 if [ -n "${runner:-}" ]; then kill -TERM "$runner" 2>/dev/null || true; wait "$runner" || true; runner=""; fi
}
trap stop EXIT
start
python -m pytest -v acceptance/test_api.py > "$logs/api.txt" 2>&1 || { cat "$logs/api.txt"; exit 1; }
python acceptance/browser.py before > "$logs/browser.txt" 2>&1 || { cat "$logs/browser.txt"; exit 1; }
python services/core/db.py > "$logs/populated-migration.txt"
stop
start
python acceptance/browser.py after > "$logs/restart.txt" 2>&1 || { cat "$logs/restart.txt"; exit 1; }
cat "$logs/api.txt" "$logs/browser.txt" "$logs/restart.txt"
