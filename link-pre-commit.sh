# devShell shellHook: links .githooks/pre-commit into git's hooks dir —
# wherever core.hooksPath points. Worktrees share that dir, so the link goes
# to the MAIN checkout's copy, which outlives any worktree. A pre-commit hook
# that is a regular file is someone else's and is left alone.
# Use: shellHook = builtins.readFile ./link-pre-commit.sh;
if hooks=$(git rev-parse --path-format=absolute --git-path hooks 2>/dev/null); then
  main=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
  link="$hooks/pre-commit"
  if [ ! -e "$link" ] && [ ! -L "$link" ]; then
    mkdir -p "$hooks" && ln -s "$main/.githooks/pre-commit" "$link"
  elif [ ! -L "$link" ]; then
    echo "devShell: $link already exists and is not the link to .githooks/pre-commit; leaving it alone" >&2
  fi
fi
