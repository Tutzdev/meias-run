#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

DATABASE=meiasrun
MEDIA_PARENT=/opt/meiasrun/shared
BACKUP_DIR=/opt/meiasrun/backups

die() { echo "backup: $*" >&2; exit 1; }

as_postgres() {
  env HOME=/var/lib/postgresql setpriv --reuid=postgres --regid=postgres --init-groups "$@"
}

dump_database() {
  local file="$1"
  as_postgres pg_dump --format=custom --dbname="$DATABASE" > "$file.partial"
  pg_restore --list "$file.partial" > /dev/null
  mv "$file.partial" "$file"
}

# O tar sai com 1 quando uma foto muda durante a cópia; só a partir de 2 é erro.
archive_media() {
  local file="$1"
  tar --create --file="$file.partial" --directory="$MEDIA_PARENT" media || [[ $? -eq 1 ]]
  mv "$file.partial" "$file"
}

prune() {
  local suffix="$1"
  find "$BACKUP_DIR" -maxdepth 1 -type f -name "$KIND-*.$suffix" -printf '%f\n' \
    | sort --reverse \
    | tail --lines="+$((KEEP + 1))" \
    | while read -r name; do rm -f -- "$BACKUP_DIR/$name"; done
}

KIND="${1:-daily}"
case "$KIND" in
  daily) KEEP=7 ;;
  release) KEEP=3 ;;
  *) die "usage: backup.sh [daily|release]" ;;
esac

[[ $EUID -eq 0 ]] || die "run as root"
cd /

rm -f -- "$BACKUP_DIR/$KIND"-*.partial
BASE="$BACKUP_DIR/$KIND-$(date -u +%Y%m%dT%H%M%SZ)"

dump_database "$BASE.dump"
prune dump

if [[ "$KIND" == daily ]]; then
  archive_media "$BASE.media.tar"
  prune media.tar
fi

echo "backup: $BASE ($(du -h "$BASE.dump" | cut -f1))"
