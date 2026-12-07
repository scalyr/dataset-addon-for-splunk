#!/usr/bin/env bash
# Install Chromium's runtime libraries on Ubuntu 24.04+.
#
# `playwright install --with-deps` has no package map for newer Ubuntu releases and fails on
# the t64-renamed packages (e.g. "libasound2 has no installation candidate" on 26.04), so we
# resolve the t64 variants ourselves and install the browser without --with-deps.
set -euo pipefail

sudo_cmd=""
[ "$(id -u)" -ne 0 ] && sudo_cmd="sudo"

$sudo_cmd apt-get update -q
pkgs="libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 fonts-liberation xvfb"
out=""
for p in $pkgs; do
  cand=$(apt-cache policy "${p}t64" 2>/dev/null | sed -n 's/^  Candidate: //p')
  if [ -n "$cand" ] && [ "$cand" != "(none)" ]; then out="$out ${p}t64"; else out="$out $p"; fi
done
echo "Installing:${out}"
# shellcheck disable=SC2086
DEBIAN_FRONTEND=noninteractive $sudo_cmd apt-get install -y -q --no-install-recommends $out
