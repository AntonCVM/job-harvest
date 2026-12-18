#!/usr/bin/env bash
# Quality gate: lint, types, tests. One command.
set -euo pipefail
cd "$(dirname "$0")"
# RUFF is set by the devShell: nixpkgs' ruff, the same one treefmt formats with. The one in
# uv.lock is a generic Linux binary that does not start on NixOS without nix-ld (or inside a
# sandbox without /lib64). Without Nix, the one from uv.lock.
if [ -n "${RUFF:-}" ]; then
  "$RUFF" check src tests
else
  uv run ruff check src tests
fi
uv run mypy src
uv run pytest -q
