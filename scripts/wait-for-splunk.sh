#!/usr/bin/env bash
# Wait until the Splunk container is healthy. Fail early, with the container logs, when it has
# exited (e.g. a Splunk version that needs extra start arguments) or does not become healthy within
# the timeout, instead of waiting until the CI job times out.
#   usage: wait-for-splunk.sh [container-name]   (TIMEOUT_SECONDS, default 600)
set -uo pipefail

container="${1:-splunk}"
timeout="${TIMEOUT_SECONDS:-600}"
interval="${INTERVAL_SECONDS:-5}"
waited=0

fail() {
  echo "::error title=Splunk did not become healthy::$1"
  docker logs --tail 100 "${container}" 2>&1 || true
  exit 1
}

while true; do
  running=$(docker inspect -f '{{.State.Running}}' "${container}" 2>/dev/null || echo "missing")
  if [ "${running}" != "true" ]; then
    fail "container '${container}' is not running (state: ${running})"
  fi

  health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${container}" 2>/dev/null || echo "unknown")
  if [ "${health}" = "healthy" ]; then
    echo "Container '${container}' is healthy after ${waited}s."
    exit 0
  fi

  if [ "${waited}" -ge "${timeout}" ]; then
    fail "still '${health}' after ${timeout}s"
  fi

  echo "waiting until ${container} is healthy (${health}, ${waited}s)"
  sleep "${interval}"
  waited=$((waited + interval))
done
