#!/usr/bin/env bash
# Quality gate: lint, then types, then tests. Stops at the first failure.
#   tools/check.sh [arguments for tools/run-tests.sh]
# api/tools/check.sh runs it for the service, with FBF_PACKAGE=api.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../${FBF_PACKAGE:-.}" && pwd)"
cd "$root"

venv="$root/.venv"
if [[ ! -x "$venv/bin/python" ]]; then
    venv="$(git worktree list --porcelain | sed -n '1s/^worktree //p')/${FBF_PACKAGE:-.}/.venv"
fi

"$venv/bin/ruff" check .
"$venv/bin/mypy" --strict .
tools/run-tests.sh "$@"
