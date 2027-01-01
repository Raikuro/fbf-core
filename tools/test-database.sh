#!/usr/bin/env bash
# Run a command with a new, empty PostgreSQL server that is removed when it ends.
#   tools/test-database.sh <command> [arguments]
# The command finds the server in FBF_API_TEST_DATABASE_URL. If that is already set, no server is
# started. The data is in memory and the port is a free one, so several checkouts can test at once.
set -euo pipefail

if [[ -n "${FBF_API_TEST_DATABASE_URL:-}" ]]; then
    exec "$@"
fi

image="$(sed -n 's/^ *image: *//p' "$(dirname "${BASH_SOURCE[0]}")/../compose.yaml")"
port="$(python3 -c 'import socket
with socket.socket() as s: s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
# The network of the computer, because a VPN can take the route to the ports that Docker publishes.
container="$(docker run --rm -d --network host --tmpfs /var/lib/postgresql \
    -e POSTGRES_HOST_AUTH_METHOD=trust "$image" \
    -c listen_addresses=127.0.0.1 -c port="$port" -c fsync=off -c max_connections=200)"
trap 'docker rm -f "$container" >/dev/null' EXIT

for _ in {1..100}; do
    # The image starts a temporary server first, which does not listen on TCP.
    if docker exec "$container" pg_isready -q -h 127.0.0.1 -p "$port" -U postgres; then
        export FBF_API_TEST_DATABASE_URL="postgresql://postgres@127.0.0.1:$port/postgres"
        "$@"
        exit
    fi
    sleep 0.2
done
echo "PostgreSQL did not start" >&2
exit 1
