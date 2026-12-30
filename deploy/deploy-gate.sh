#!/usr/bin/env bash
set -Eeuo pipefail

read -r ACTION SHA EXTRA <<<"${SSH_ORIGINAL_COMMAND:-}" || true

if [[ "${ACTION:-}" != deploy || ! "${SHA:-}" =~ ^[0-9a-f]{40}$ || -n "${EXTRA:-}" ]]; then
  echo "Only \"deploy <commit sha>\" is accepted." >&2
  exit 1
fi

exec sudo -n /opt/meiasrun/bin/release.sh "$SHA"
