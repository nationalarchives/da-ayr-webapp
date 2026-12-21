#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
compose_file="$script_dir/../../../docker-compose.test.yml"
# Each run owns its containers and network, even when tests run concurrently.
project="report-e2e-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
compose=(docker compose --project-name "$project" --profile report -f "$compose_file")

cleanup() {
  local status=$?
  trap - EXIT
  if ! "${compose[@]}" down --remove-orphans --rmi local; then
    echo "Failed to clean up Compose project $project" >&2
    if [[ "$status" -eq 0 ]]; then
      status=1
    fi
  fi
  exit "$status"
}
trap cleanup EXIT

"${compose[@]}" up \
  --build \
  --abort-on-container-exit \
  --exit-code-from report-e2e \
  report-e2e
