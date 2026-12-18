#!/usr/bin/env bash
# Entry point. Works with only Python + uv installed; Nix/direnv are optional.
set -euo pipefail
cd "$(dirname "$0")"
for f in .env.local .env.worktree; do [ -f "$f" ] && set -a && . "./$f" && set +a; done
exec uv run harvest "$@"
