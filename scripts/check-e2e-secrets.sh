#!/usr/bin/env bash
# Fail early, before the slow build and Splunk start, when the secrets the e2e tests need are
# missing or empty. The values are read from the environment (the workflow maps them from
# `secrets.*`); only their names are ever printed.
set -euo pipefail

required="SPLUNK_USER SPLUNK_PASSWORD DATASET_URL DATASET_LOG_ACCESS_READ DATASET_LOG_ACCESS_WRITE"

missing=""
for name in $required; do
  if [ -z "${!name:-}" ]; then
    missing="${missing} ${name}"
  fi
done

if [ -n "${missing}" ]; then
  echo "::error title=E2E secrets are not available::Missing or empty:${missing}"
  echo "Pull requests from forks never receive secrets. Dependabot PRs read the *Dependabot* secrets" \
    "(Settings > Secrets and variables > Dependabot), not the Actions ones."
  exit 1
fi

echo "All required e2e secrets are available."
