#!/usr/bin/env bash
# Create an isolated worktree and branch for one task.
#   tools/create-worktree.sh <task> [base-branch] [branch]
# Defaults: base "main", branch "v<major.minor>-<task>" (version from pyproject.toml).
set -euo pipefail

task="${1:-}"
base="${2:-main}"
if [[ ! "$task" =~ ^[a-z0-9][a-z0-9._-]*$ ]]; then
    echo "usage: tools/create-worktree.sh <task> [base-branch] [branch]" >&2
    echo "<task> must be lowercase letters, digits, dots, dashes or underscores" >&2
    exit 2
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The first entry is always the primary checkout, even when run from a worktree.
primary="$(git -C "$here" worktree list --porcelain | sed -n '1s/^worktree //p')"
version="$(sed -n 's/^version = "\([0-9]*\.[0-9]*\).*/\1/p' "$primary/pyproject.toml" | head -n 1)"
branch="${3:-v${version}-${task}}"
target="$(dirname "$primary")/$(basename "$primary")_wt_${task}"

if [[ -e "$target" ]]; then
    echo "already exists: $target" >&2
    exit 1
fi

git -C "$primary" worktree add "$target" -b "$branch" "$base"

if [[ -f "$target/tools/fetch_data.py" ]]; then
    if [[ -x "$primary/.venv/bin/python" ]]; then
        data_python="$primary/.venv/bin/python"
    else
        data_python=python3
    fi
    if ! "$data_python" "$target/tools/fetch_data.py"; then
        echo "Research data could not be fetched; run: cd \"$target\" && python tools/fetch_data.py" >&2
    fi
fi

cat <<EOF

Worktree: $target
Branch:   $branch (from $base)

The quality gate uses the primary checkout's .venv with this worktree's src/.
Do not run pip from here against that .venv; if dependencies change, create a
.venv inside this worktree and the gate will use it instead.

Validate:             cd "$target" && tools/check.sh   # and api/tools/check.sh
Remove once merged:   git worktree remove "$target"
EOF
