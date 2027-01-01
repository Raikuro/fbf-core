#!/usr/bin/env bash
# Run the tests of the service with the runner of the repository. Paths are relative to api/.
#   api/tools/run-tests.sh [-j N] [test-file-or-directory ...]
# The tests use a PostgreSQL server that exists only during the run (api/tools/test-database.sh).
set -euo pipefail

tools="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FBF_PACKAGE=api exec "$tools/test-database.sh" "$tools/../../tools/run-tests.sh" "$@"
