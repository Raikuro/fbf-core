#!/usr/bin/env bash
# Quality gate: lint, then types, then tests. Stops at the first failure.
#   tools/check.sh [arguments for tools/run-tests.sh]
# api/tools/check.sh runs it for the service, with FBF_PACKAGE=api.
set -euo pipefail

repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
root="$(cd "$repository/${FBF_PACKAGE:-.}" && pwd)"
cd "$root"

venv="$root/.venv"
if [[ ! -x "$venv/bin/python" ]]; then
    venv="$(git worktree list --porcelain | sed -n '1s/^worktree //p')/${FBF_PACKAGE:-.}/.venv"
fi

"$venv/bin/ruff" check .
if [[ "$root" == "$repository" ]]; then
    "$venv/bin/mypy" --strict .
else
    # Name the Core of this checkout, or mypy reads that of the editable install.
    MYPYPATH="$repository/src" "$venv/bin/mypy" --strict . "$repository/src"
fi
tools/run-tests.sh "$@"
