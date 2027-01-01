#!/usr/bin/env bash
# Quality gate: lint, then types, then tests. Stops at the first failure.
#   tools/check.sh [arguments for tools/run-tests.sh]
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

venv="$root/.venv"
if [[ ! -x "$venv/bin/python" ]]; then
    venv="$(git worktree list --porcelain | sed -n '1s/^worktree //p')/.venv"
fi

"$venv/bin/ruff" check .
"$venv/bin/mypy" --strict .
tools/run-tests.sh "$@"
