# The list of services, in one place, so the three scripts cannot disagree.
# watcher: `harvest ingest --watch`, which ingests the new captures in the mailbox.
SERVICES=(watcher)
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
