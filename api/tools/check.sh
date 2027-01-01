#!/usr/bin/env bash
# Quality gate of the service: lint, then types, then tests. Stops at the first failure.
#   api/tools/check.sh [arguments for api/tools/run-tests.sh]
set -euo pipefail

FBF_PACKAGE=api exec "$(dirname "${BASH_SOURCE[0]}")/../../tools/check.sh" "$@"
