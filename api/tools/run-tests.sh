#!/usr/bin/env bash
# Run test files in parallel with a limit, one log per file, retrying failures once.
#   tools/run-tests.sh [-j N] [test-file-or-directory ...]
# Defaults: -j 2, the whole tests/ tree. Logs: build/test-logs/.
# FBF_CORE_SRC=<fbf-core worktree>/src tests against another Core checkout.
# The tests use a PostgreSQL server that exists only during the run (tools/test-database.sh).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

if [[ -z "${FBF_API_TEST_DATABASE_URL:-}" ]]; then
    exec tools/test-database.sh tools/run-tests.sh "$@"
fi

jobs=2
if [[ "${1:-}" == "-j" ]]; then
    jobs="${2:-}"
    shift 2 || true
fi
if [[ ! "$jobs" =~ ^[1-9][0-9]*$ ]]; then
    echo "-j needs a positive number" >&2
    exit 2
fi

venv="$root/.venv"
if [[ ! -x "$venv/bin/python" ]]; then
    venv="$(git worktree list --porcelain | sed -n '1s/^worktree //p')/.venv"
fi
if [[ ! -x "$venv/bin/python" ]]; then
    echo "no .venv here or in the primary checkout; see AGENTS.md" >&2
    exit 2
fi

# This checkout's src/ must win over the editable install in the shared .venv.
export PYTHONPATH="$root/src${FBF_CORE_SRC:+:$FBF_CORE_SRC}"
export PATH="$venv/bin:$PATH"
export LOGS="$root/build/test-logs"

[[ $# -gt 0 ]] || set -- tests
for path in "$@"; do
    [[ -e "$path" ]] || { echo "no such test path: $path" >&2; exit 2; }
done
mapfile -t files < <(find "$@" -type f -name 'test_*.py' | sort -u)
if [[ ${#files[@]} -eq 0 ]]; then
    echo "no test files found" >&2
    exit 2
fi

# A second run here would delete the logs that the first one relies on.
mkdir -p "$root/build"
exec 9>"$root/build/test-logs.lock"
if ! flock -n 9; then
    echo "another test run is active in this checkout" >&2
    exit 2
fi

rm -rf "$LOGS"
mkdir -p "$LOGS"

run_one() {
    local log="$LOGS/${1//\//__}.$2.log" status=0
    python -m pytest -p no:cacheprovider "$1" >"$log" 2>&1 || status=$?
    # 5: nothing collected in this file, which is not a failure.
    [[ $status -eq 0 || $status -eq 5 ]] || echo "$1" >>"$LOGS/failed.$2"
}
export -f run_one

printf '%s\0' "${files[@]}" | xargs -0 -P "$jobs" -I{} bash -c 'run_one "$1" first' _ {}

failed=0
flaky=0
if [[ -s "$LOGS/failed.first" ]]; then
    while IFS= read -r file; do
        run_one "$file" retry
        if [[ -s "$LOGS/failed.retry" ]] && grep -qxF "$file" "$LOGS/failed.retry"; then
            failed=$((failed + 1))
            echo "FAILED $file"
            grep -E '^(FAILED|ERROR) ' "$LOGS/${file//\//__}.retry.log" | sed 's/^/    /' || true
        else
            flaky=$((flaky + 1))
            echo "FLAKY  $file (failed once, passed on retry)"
        fi
    done < <(sort "$LOGS/failed.first")
fi

echo "files: ${#files[@]}, failed: $failed, flaky: $flaky, logs: build/test-logs/"
[[ $failed -eq 0 ]]
