#!/usr/bin/env bash
# Block until the services are READY — not merely started — and fail if they are
# not within the timeout. Called by wt right after up.sh, with the SAME arguments
# and the same WT_SUPPRESS, so `targets` yields the same list here: never widen
# it, or this waits for a tier nobody has started and reports it as never ready.
set -uo pipefail
cd "$(dirname "$0")/../.." && . scripts/services/_common.sh

TIMEOUT="${WT_WAIT_TIMEOUT:-120}"
rc=0
for s in $(targets "$@"); do
  if [ "$s" = mail ]; then
    # up.sh opens it synchronously: either it is open by now, or it is not configured, or
    # up.sh already said why it failed. Nothing to wait for.
    if [ ! -f "$RUN/mail.opened" ] && [ -n "$(mail_cmd open)" ]; then
      echo "mail: not open (log: $RUN/mail.log)" >&2
      rc=1
    fi
    continue
  fi
  for ((i = 0; i < TIMEOUT; i++)); do
    # Ready = alive and already said "watching" (it read its config and found the mailbox). Dead
    # before that = it will not start: the rest of the timeout is not waited for.
    if [ -f "$RUN/$s.pid" ] && kill -0 "$(cat "$RUN/$s.pid")" 2>/dev/null; then
      grep -q '^watching ' "$RUN/$s.log" 2>/dev/null && continue 2
    elif [ -f "$RUN/$s.pid" ]; then
      echo "$s: exited on startup; its log ($RUN/$s.log):" >&2
      tail -n 5 "$RUN/$s.log" >&2
      rc=1
      continue 2
    fi
    sleep 1
  done
  echo "$s: not ready after ${TIMEOUT} s" >&2
  rc=1
done
exit $rc
