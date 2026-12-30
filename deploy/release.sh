#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

ROOT=/opt/meiasrun
RELEASES="$ROOT/releases"
CURRENT="$ROOT/current"
REPOSITORY="$ROOT/repo.git"
ENV_FILE=/etc/meiasrun.env
SERVICE=meiasrun.service
HEALTH_URL=http://127.0.0.1:8085/saude/
KEEP_RELEASES=3
MIN_FREE_KB=1500000

log() { printf '[%(%F %T)T] %s\n' -1 "$*" || true; }
die() { log "ERROR: $*" >&2; exit 1; }

env_value() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1 | tr -d "\"'"; }

fetch_commit() {
  local sha="$1"
  [[ -d "$REPOSITORY" ]] || die "$REPOSITORY is missing: run setup-vps.sh with --repository"

  git -C "$REPOSITORY" fetch --quiet origin +refs/heads/main:refs/heads/main
  git -C "$REPOSITORY" merge-base --is-ancestor "$sha" main || die "$sha is not on main"
}

resolve_source() {
  local source="$1"

  if [[ "$source" =~ ^[0-9a-f]{40}$ ]]; then
    fetch_commit "$source"
    RELEASE="$RELEASES/$source"
    return
  fi

  [[ -f "$source" ]] || die "usage: release.sh <40 character commit sha | archive.tar.gz>"
  RELEASE="$RELEASES/archive-$(sha256sum "$source" | cut -c1-12)"
}

unpack() {
  local source="$1"
  rm -rf -- "$RELEASE"
  install -d -m 755 "$RELEASE"

  if [[ -f "$source" ]]; then
    tar -xf "$source" -C "$RELEASE" --no-same-owner --no-same-permissions
  else
    git -C "$REPOSITORY" archive "$source" | tar -x -C "$RELEASE"
  fi

  [[ -f "$RELEASE/manage.py" && -f "$RELEASE/deploy/build.sh" ]] || die "the source is not a Meias Run tree"
}

# Memória e CPU limitadas: a VPS tem outros sistemas em produção.
run_build() {
  systemd-run --quiet --wait --pipe --collect \
    --uid=meiasrun-build \
    --gid=meiasrun-build \
    --working-directory="$RELEASE" \
    --setenv=HOME=/var/cache/meiasrun-build \
    --setenv=PATH=/usr/local/bin:/usr/bin:/bin \
    --property=CacheDirectory=meiasrun-build \
    --property=ReadWritePaths="$RELEASE" \
    --property=ProtectSystem=strict \
    --property=ProtectHome=yes \
    --property=PrivateTmp=yes \
    --property=PrivateDevices=yes \
    --property=InaccessiblePaths="-/var/www -$ROOT/backups -$ROOT/shared" \
    --property=NoNewPrivileges=yes \
    --property=CapabilityBoundingSet= \
    --property=Nice=19 \
    --property=CPUWeight=10 \
    --property=IOSchedulingClass=idle \
    --property=MemoryHigh=500M \
    --property=MemoryMax=700M \
    --property=TasksMax=200 \
    --property=RuntimeMaxSec=900 \
    -- /bin/bash deploy/build.sh
}

build() {
  local source="$1" free_kb
  free_kb="$(df --output=avail "$ROOT" | tail -1)"
  ((free_kb > MIN_FREE_KB)) || die "less than 1.5 GB free on disk"

  unpack "$source"
  chown -R meiasrun-build:meiasrun-build "$RELEASE"

  run_build || {
    rm -rf -- "$RELEASE"
    die "build failed, the site was not touched"
  }

  chown -R root:root "$RELEASE"
  chmod -R go-w "$RELEASE"

  # O build pode ter deixado um link com estes nomes, e o touch do root escreveria no destino dele.
  rm -rf -- "$RELEASE/.built" "$RELEASE/.live"
  touch "$RELEASE/.built"
}

point_current_to() {
  ln -sfn "$1" "$CURRENT.next" && mv -Tf "$CURRENT.next" "$CURRENT"
}

healthy() {
  local host
  host="$(env_value DJANGO_ALLOWED_HOSTS | cut -d, -f1)"

  curl --silent --show-error --fail --output /dev/null \
    --max-time 5 \
    --retry 12 \
    --retry-delay 2 \
    --retry-all-errors \
    --header "Host: $host" \
    --header "X-Forwarded-Proto: https" \
    "$HEALTH_URL"
}

activate() {
  point_current_to "$1" && systemctl restart "$SERVICE" && healthy
}

restore_previous() {
  journalctl --unit="$SERVICE" --lines=40 --no-pager >&2 || true

  if [[ -z "$PREVIOUS" ]]; then
    systemctl stop "$SERVICE" || true
    rm -f "$CURRENT"
    die "the first release did not become healthy, service stopped"
  fi

  log "not healthy, going back to $(basename "$PREVIOUS")"
  activate "$PREVIOUS" || die "THE PREVIOUS RELEASE IS NOT HEALTHY EITHER: check journalctl -u $SERVICE"
  die "release rejected, the previous one is back (migrations are not undone)"
}

prune_releases() {
  local kept release
  kept="$(find "$RELEASES" -mindepth 2 -maxdepth 2 -name .live -printf '%T@ %h\n' \
    | sort --reverse --numeric-sort \
    | head --lines="$KEEP_RELEASES" \
    | cut -d' ' -f2-)"

  for release in "$RELEASES"/*/; do
    grep -Fxq -- "${release%/}" <<< "$kept" || rm -rf -- "${release%/}"
  done
}

main() {
  [[ $EUID -eq 0 ]] || die "run as root"
  [[ -f "$ENV_FILE" ]] || die "$ENV_FILE is missing: run setup-vps.sh first"

  # Se o SSH cair no meio, a troca de versão ainda termina ou volta.
  trap '' HUP PIPE

  exec 9> "$ROOT/release.lock"
  flock --nonblock 9 || die "another release is running"

  local source="${1:-}"
  PREVIOUS="$(readlink -f "$CURRENT" || true)"
  [[ -d "$PREVIOUS" ]] || PREVIOUS=""

  resolve_source "$source"

  if [[ -f "$RELEASE/.built" ]]; then
    log "$(basename "$RELEASE") is already built"
  else
    log "building $(basename "$RELEASE")"
    build "$source"
  fi

  log "backing up the database"
  "$ROOT/bin/backup.sh" release || die "backup failed, the site was not touched"

  log "migrating"
  APP_DIR="$RELEASE" "$ROOT/bin/manage.sh" migrate --noinput < /dev/null \
    || die "migration failed, the running release was not changed"

  log "switching"
  activate "$RELEASE" || restore_previous

  touch "$RELEASE/.live"
  prune_releases
  log "live: $(basename "$RELEASE")"
}

main "$@"
