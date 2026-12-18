#!/usr/bin/env bash
# Stop services. Idempotent: stopping what is not running succeeds quietly.
# Reports only what it checked: "stopped" once the process is gone; if it is still alive after
# the timeout, it says so and exits with an error.
set -euo pipefail
cd "$(dirname "$0")/../.." && . scripts/services/_common.sh

rc=0
list=("$@")
[ $# -eq 0 ] && list=("${SERVICES[@]}")
for s in "${list[@]}"; do
  [ -f "$RUN/$s.pid" ] || continue
  pid=$(cat "$RUN/$s.pid")
  kill "$pid" 2>/dev/null || true
  for ((i = 0; i < 50; i++)); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.2
  done
  if kill -0 "$pid" 2>/dev/null; then
    echo "$s: STILL alive (pid $pid) after 10 s" >&2
    rc=1
  else
    rm -f "$RUN/$s.pid"
    echo "$s: stopped"
  fi
done
exit $rc
