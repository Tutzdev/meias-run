#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="$(readlink -f "${APP_DIR:-/opt/meiasrun/current}")"

[[ $EUID -eq 0 ]] || { echo "Run as root." >&2; exit 1; }
[[ -x "$APP_DIR/.venv/bin/python" ]] || { echo "No release at $APP_DIR." >&2; exit 1; }

exec systemd-run --quiet --wait --collect --pipe --pty \
  --uid=meiasrun \
  --gid=meiasrun \
  --working-directory="$APP_DIR" \
  --setenv=PYTHONDONTWRITEBYTECODE=1 \
  --property=EnvironmentFile=/etc/meiasrun.env \
  --property=UMask=0027 \
  --property=NoNewPrivileges=yes \
  --property=CapabilityBoundingSet= \
  --property=PrivateTmp=yes \
  --property=ProtectHome=yes \
  --property=ProtectSystem=strict \
  --property=ReadWritePaths=/opt/meiasrun/shared/media \
  --property=MemoryMax=400M \
  -- "$APP_DIR/.venv/bin/python" manage.py "$@"
