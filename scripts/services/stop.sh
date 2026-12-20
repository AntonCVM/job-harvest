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
  if [ "$s" = mail ]; then
    # Only what up.sh opened. [mail] close is expected to verify (mailkit's and paddock's do).
    [ -f "$RUN/mail.opened" ] || continue
    cmd=$(mail_cmd close)
    if [ -z "$cmd" ]; then
      echo "mail: no [mail] close in the profile; left open" >&2
      rc=1
    elif sh -c "$cmd" >>"$RUN/mail.log" 2>&1; then
      rm -f "$RUN/mail.opened"
      echo "mail: closed"
    else
      echo "mail: [mail] close failed; STILL open (log: .services/mail.log)" >&2
      rc=1
    fi
    continue
  fi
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
