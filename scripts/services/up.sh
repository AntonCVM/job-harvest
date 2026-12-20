#!/usr/bin/env bash
# Start services. Idempotent.
#
# NO ARGUMENTS = start EVERYTHING, one copy. That is what somebody who clones
# this repo with none of our tooling will run, so it has to be the default.
# WT_SUPPRESS is an override `wt svc up` sets for the multi-worktree case; with
# it unset, nothing is skipped.
set -euo pipefail
cd "$(dirname "$0")/../.." && . scripts/services/_common.sh
mkdir -p "$RUN"

rc=0
for s in $(targets "$@"); do
  if [ -f "$RUN/$s.pid" ] && kill -0 "$(cat "$RUN/$s.pid")" 2>/dev/null; then continue; fi
  case "$s" in
    mail)
      # Already opened by an earlier up.sh: nothing to do. Without [mail] open in the profile
      # there is no mirror to open, and that is not an error. A failed open (a locked keyring,
      # say) is reported and not retried; the log says why.
      [ -f "$RUN/mail.opened" ] && continue
      cmd=$(mail_cmd open)
      if [ -z "$cmd" ]; then
        echo "mail: no [mail] open in the profile; nothing to open"
      elif sh -c "$cmd" >"$RUN/mail.log" 2>&1; then
        : >"$RUN/mail.opened"
      else
        echo "mail: [mail] open failed (log: .services/mail.log)" >&2
        rc=1
      fi
      continue
      ;;
    watcher)
      # The venv's binary, not `uv run`: the pid must be harvest's, since it is the one that
      # gets stop.sh's SIGTERM and exits cleanly. The log starts empty on every start:
      # wait.sh looks in it for the "watching" line.
      [ -x .venv/bin/harvest ] || uv sync --frozen --quiet
      : >"$RUN/$s.log"
      .venv/bin/harvest ingest --watch >>"$RUN/$s.log" 2>&1 &
      ;;
  esac
  echo $! >"$RUN/$s.pid"
done
exit $rc
