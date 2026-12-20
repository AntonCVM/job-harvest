# The list of services, in one place, so the three scripts cannot disagree.
# watcher: `harvest ingest --watch`, which ingests the new captures in the mailbox.
# mail: the mailbox mirror, opened (and synced) with the profile's [mail] open and closed with
#   its [mail] close. Not a process: a marker in $RUN says up.sh opened it, so stop.sh closes
#   only what up.sh opened — a mirror that was already open may be in use by someone.
SERVICES=(watcher mail)
# The worktree root, absolute. The scripts cd here before sourcing this file, but
# every path handed to another process — data dirs, sockets, pid files — must
# still be derived from $ROOT: not every program resolves a relative path against
# the cwd (MariaDB resolves --datadir against its basedir, which under Nix is
# inside /nix/store).
ROOT="$(pwd)"
# Runtime state. Gitignored, inside the worktree, so it dies with the worktree.
RUN="$ROOT/.services"
# STATE="$ROOT/.dev-state"        # data a service must keep between runs
# DB_DIR="$STATE/mariadb"
# DB_SOCKET="$STATE/mariadb.sock"

# The same environment as run.sh: CAPTURES_DIR, HARVEST_DATA… from the user's .env.local.
for f in .env.local .env.worktree; do
  if [ -f "$f" ]; then
    set -a
    . "./$f"
    set +a
  fi
done

# A command of the profile's [mail] (open, close…), as written there; empty if it is not set
# or the profile cannot be read. Through harvest itself, so it is the same profile it uses.
mail_cmd() {
  [ -x .venv/bin/harvest ] || return 0
  .venv/bin/harvest profile --json 2>/dev/null \
    | .venv/bin/python -c 'import json, sys; print(json.load(sys.stdin)["mail"].get(sys.argv[1], ""))' "$1" 2>/dev/null \
    || true
}

# Which services a call is about: the names given, or every service minus the
# ones in $WT_SUPPRESS. ONE function, used by up.sh and wait.sh alike, because
# wt calls wait.sh with exactly the arguments it gave up.sh — a wait.sh that
# computes its own list waits for services nobody started.
targets() {
  local list=("$@") s
  [ $# -eq 0 ] && list=("${SERVICES[@]}")
  for s in "${list[@]}"; do
    case " ${WT_SUPPRESS:-} " in *" $s "*) continue ;; esac
    echo "$s"
  done
}
