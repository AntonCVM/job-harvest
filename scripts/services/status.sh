#!/usr/bin/env bash
# One line per service, FOUR fields, TAB separated:
#   <name>  up|starting|down|unknown  <detail>  <endpoint>
#
# `detail` is your own word for it — wt passes it through untranslated, and the
# difference between "exited 1" and "stopped" is the whole story. Report
# `unknown` when you genuinely could not tell; never round it down to `down`.
#
# `endpoint` is the URL a person opens for this service, or `-` if it has none.
# It is yours to state — wt never builds one from a port number — so build it
# from the same variables the service itself listens on.
set -uo pipefail
cd "$(dirname "$0")/../.." && . scripts/services/_common.sh
[ -f .env.worktree ] && . ./.env.worktree

# TODO: one line per service that has a URL. Same fallback as the run script.
endpoint() {
  case "$1" in
    # app) echo "http://localhost:${APP_PORT:-4300}" ;;
    *) echo "-" ;;
  esac
}

for s in "${SERVICES[@]}"; do
  if [ "$s" = mail ]; then
    # What this project knows: whether up.sh opened it. Whether the mirror is open for some
    # other reason is the mail tool's to say ([mail] status in the profile).
    if [ -f "$RUN/mail.opened" ]; then
      printf 'mail\tup\topened by up.sh\t-\n'
    elif [ -z "$(mail_cmd open)" ]; then
      printf 'mail\tdown\tno [mail] open in the profile\t-\n'
    else
      printf 'mail\tdown\tnot opened by up.sh\t-\n'
    fi
    continue
  fi
  if [ -f "$RUN/$s.pid" ] && kill -0 "$(cat "$RUN/$s.pid")" 2>/dev/null; then
    printf '%s\tup\tpid %s\t%s\n' "$s" "$(cat "$RUN/$s.pid")" "$(endpoint "$s")"
  elif [ -f "$RUN/$s.pid" ]; then
    printf '%s\tdown\texited (log: .services/%s.log)\t-\n' "$s" "$s"
  else
    printf '%s\tdown\tnot running\t-\n' "$s"
  fi
done
