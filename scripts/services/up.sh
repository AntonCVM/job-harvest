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

for s in $(targets "$@"); do
  if [ -f "$RUN/$s.pid" ] && kill -0 "$(cat "$RUN/$s.pid")" 2>/dev/null; then continue; fi
  case "$s" in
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
