#!/usr/bin/env bash
set -Eeuo pipefail
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT=/opt/meiasrun
ENV_FILE=/etc/meiasrun.env
ACME_ROOT=/var/www/letsencrypt
SITE=/etc/nginx/sites-available/meiasrun
SITE_LINK=/etc/nginx/sites-enabled/meiasrun
SUDOERS=/etc/sudoers.d/meiasrun-deploy
REDIRECTS_FILE="$ROOT/redirect-hosts"
PORT=8085
HOST_PATTERN='^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$'
PHONE_PATTERN='^55[0-9]{10,11}$'
KEY_PATTERN='^ssh-ed25519 [A-Za-z0-9+/=]+'

DOMAIN="${DOMAIN:-}"
WHATSAPP="${STORE_WHATSAPP_NUMBER:-}"
REPOSITORY="${REPOSITORY:-}"
DEPLOY_KEY_FILE="${DEPLOY_KEY_FILE:-}"
CERTBOT_EMAIL="${CERTBOT_EMAIL:-}"
REDIRECT_FROM=()

log() { printf '[%(%F %T)T] %s\n' -1 "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

usage() {
  cat <<'TEXT'
Usage: setup-vps.sh --domain HOST --whatsapp 55DDNUMBER [options]

  --domain HOST          public host name (required on the first run)
  --whatsapp NUMBER      owner's number, 55 + area code + number (required on the first run)
  --repository URL       public Git URL that release.sh downloads commits from
  --deploy-key FILE      public SSH key allowed to run "deploy <sha>" and nothing else
  --redirect-from HOST   extra host that redirects to --domain, such as www, repeatable
  --email ADDRESS        Let's Encrypt contact, needed only when certbot has no account yet

Safe to run again: secrets and redirects are kept. When --domain changes, the old
host starts to redirect to the new one.
TEXT
}

parse_arguments() {
  while (($# > 0)); do
    [[ "$1" == --help ]] && { usage; exit 0; }
    (($# > 1)) || die "$1 needs a value"

    case "$1" in
      --domain) DOMAIN="$2" ;;
      --whatsapp) WHATSAPP="$2" ;;
      --repository) REPOSITORY="$2" ;;
      --deploy-key) DEPLOY_KEY_FILE="$2" ;;
      --redirect-from) REDIRECT_FROM+=("$2") ;;
      --email) CERTBOT_EMAIL="$2" ;;
      *) die "unknown option $1" ;;
    esac

    shift 2
  done
}

env_value() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1 | tr -d "\"'"; }

load_current_state() {
  local known=("${REDIRECT_FROM[@]}")
  local current_domain host

  if [[ -f "$ENV_FILE" ]]; then
    current_domain="$(env_value DJANGO_ALLOWED_HOSTS | cut -d, -f1)"
    DOMAIN="${DOMAIN:-$current_domain}"
    known+=("$current_domain")
  fi

  [[ ! -f "$REDIRECTS_FILE" ]] || mapfile -t -O "${#known[@]}" known < "$REDIRECTS_FILE"

  REDIRECT_FROM=()
  for host in "${known[@]}"; do
    [[ "$host" == "$DOMAIN" || " ${REDIRECT_FROM[*]} " == *" $host "* ]] || REDIRECT_FROM+=("$host")
  done
}

validate() {
  [[ -f "$ENV_FILE" || -n "$WHATSAPP" ]] || die "--whatsapp is required on the first run"
  [[ -z "$WHATSAPP" || "$WHATSAPP" =~ $PHONE_PATTERN ]] || die "--whatsapp must be 55 + area code + number, digits only"
  [[ -z "$REPOSITORY" || "$REPOSITORY" == https://* ]] || die "--repository must be an https URL"
  [[ -z "$DEPLOY_KEY_FILE" ]] || grep -Eq "$KEY_PATTERN" "$DEPLOY_KEY_FILE" || die "$DEPLOY_KEY_FILE is not an ed25519 public key"

  local host
  for host in "$DOMAIN" "${REDIRECT_FROM[@]}"; do
    [[ "$host" =~ $HOST_PATTERN ]] || die "invalid host: '$host'"
  done

  local command
  for command in certbot curl flock git nginx node npm openssl pg_dump psql python3 setpriv systemd-run visudo; do
    command -v "$command" > /dev/null || die "$command is not installed"
  done

  nginx -t 2> /dev/null || die "the current Nginx configuration is already broken, fix it first"

  if [[ -n "$(ss -Hltn "sport = :$PORT")" ]] && ! systemctl is-active --quiet meiasrun.service; then
    die "port $PORT is used by another program"
  fi
}

ensure_user() {
  local user="$1" shell="$2" home="$3"
  id "$user" > /dev/null 2>&1 && return
  useradd --system --user-group --no-create-home --home-dir "$home" --shell "$shell" "$user"
}

create_users_and_directories() {
  log "users and directories"
  ensure_user meiasrun /usr/sbin/nologin /nonexistent
  ensure_user meiasrun-build /usr/sbin/nologin /nonexistent

  install -d -m 755 "$ROOT" "$ROOT/bin" "$ROOT/releases" "$ROOT/shared" "$ROOT/shared/pages"
  install -d -m 700 "$ROOT/backups"
  install -d -m 2750 -o meiasrun -g www-data "$ROOT/shared/media"

  install -m 755 "$SOURCE_DIR/release.sh" "$SOURCE_DIR/backup.sh" "$SOURCE_DIR/manage.sh" "$SOURCE_DIR/deploy-gate.sh" "$ROOT/bin/"
  install -m 644 "$SOURCE_DIR/nginx/indisponivel.html" "$ROOT/shared/pages/"
}

write_env_file() {
  local database_password secret_key temporary
  database_password="$(openssl rand -hex 32)"
  secret_key="$(openssl rand -hex 50)"
  temporary="$(mktemp /etc/.meiasrun.env.XXXXXX)"

  cat > "$temporary" <<ENV
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=$secret_key
DJANGO_ALLOWED_HOSTS=$DOMAIN
DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN
DJANGO_SECURE_SSL_REDIRECT=true
DJANGO_HSTS_SECONDS=31536000
SITE_URL=https://$DOMAIN
DATABASE_URL=postgres://meiasrun:$database_password@127.0.0.1:5432/meiasrun
MEDIA_ROOT=$ROOT/shared/media
LOG_LEVEL=INFO

STORE_WHATSAPP_NUMBER=$WHATSAPP
STORE_CITY="Volta Redonda"

MERCADOPAGO_ENABLED=false
MERCADOPAGO_LIVE_MODE=false
MERCADOPAGO_ACCESS_TOKEN=
MERCADOPAGO_WEBHOOK_SECRET=

ORDER_NOTIFICATION_EMAIL=
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_HOST=
EMAIL_PORT=587
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL="Meias Run <nao-responda@$DOMAIN>"
ENV

  secure_env_file "$temporary"
  mv "$temporary" "$ENV_FILE"
}

secure_env_file() {
  chown root:meiasrun "$1"
  chmod 640 "$1"
}

set_env_value() {
  sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE"
}

configure_environment() {
  if [[ ! -f "$ENV_FILE" ]]; then
    log "creating $ENV_FILE"
    write_env_file
    return
  fi

  log "keeping the secrets in $ENV_FILE"
  set_env_value DJANGO_ALLOWED_HOSTS "$DOMAIN"
  set_env_value DJANGO_CSRF_TRUSTED_ORIGINS "https://$DOMAIN"
  set_env_value SITE_URL "https://$DOMAIN"
  [[ -z "$WHATSAPP" ]] || set_env_value STORE_WHATSAPP_NUMBER "$WHATSAPP"
  secure_env_file "$ENV_FILE"
}

# A senha entra por stdin para não aparecer na lista de processos nem no log do banco.
create_database() {
  log "database"
  local password
  password="$(env_value DATABASE_URL | sed -E 's|^[a-z]+://meiasrun:([0-9a-f]+)@.*$|\1|')"
  [[ "$password" =~ ^[0-9a-f]{64}$ ]] || die "DATABASE_URL in $ENV_FILE is not the one this script creates"

  runuser -u postgres -- psql --quiet --no-psqlrc --set=ON_ERROR_STOP=1 <<SQL
SET log_statement TO 'none';
SET log_min_error_statement TO 'panic';
SET log_min_duration_statement TO -1;
SELECT 'CREATE ROLE meiasrun' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'meiasrun') \gexec
ALTER ROLE meiasrun WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 15 PASSWORD '$password';
SELECT 'CREATE DATABASE meiasrun OWNER meiasrun' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'meiasrun') \gexec
REVOKE ALL ON DATABASE meiasrun FROM PUBLIC;
SQL
}

configure_repository() {
  [[ -n "$REPOSITORY" ]] || return 0

  log "repository"
  [[ -d "$ROOT/repo.git" ]] || git init --quiet --bare --initial-branch=main "$ROOT/repo.git"
  git -C "$ROOT/repo.git" config remote.origin.url "$REPOSITORY"
}

# Este usuário só entra por SSH com a chave do GitHub Actions e só publica commits da main.
configure_deploy_user() {
  [[ -n "$DEPLOY_KEY_FILE" ]] || return 0

  log "deploy user"
  local home=/var/lib/meiasrun-deploy temporary
  ensure_user meiasrun-deploy /bin/bash "$home"
  install -d -m 755 "$home" "$home/.ssh"
  printf 'restrict,command="%s/bin/deploy-gate.sh" %s\n' "$ROOT" "$(head -1 "$DEPLOY_KEY_FILE")" > "$home/.ssh/authorized_keys"
  chmod 644 "$home/.ssh/authorized_keys"

  temporary="$(mktemp)"
  printf 'meiasrun-deploy ALL=(root) NOPASSWD: %s/bin/release.sh ^[0-9a-f]{40}$\n' "$ROOT" > "$temporary"
  visudo --check --quiet --file="$temporary" || die "invalid sudoers rule"
  install -m 440 "$temporary" "$SUDOERS"
  rm -f "$temporary"
}

install_units() {
  log "systemd"
  local unit
  install -m 644 "$SOURCE_DIR"/systemd/*.service "$SOURCE_DIR"/systemd/*.timer /etc/systemd/system/

  for unit in meiasrun meiasrun-orders meiasrun-clearsessions; do
    install -D -m 644 "$SOURCE_DIR/systemd/hardening.conf" "/etc/systemd/system/$unit.service.d/hardening.conf"
  done

  systemctl daemon-reload
  systemctl enable --quiet meiasrun.service
  systemctl enable --quiet --now meiasrun-{orders,clearsessions,backup}.timer
}

# Se o teste falhar, o arquivo anterior volta e os outros sites seguem como estavam.
publish_site() {
  local candidate="$1" previous="" report
  report="$(mktemp)"

  if [[ -f "$SITE" ]]; then
    previous="$(mktemp)"
    cp "$SITE" "$previous"
  fi

  install -m 644 "$candidate" "$SITE"
  ln -sfn "$SITE" "$SITE_LINK"

  if nginx -t 2> "$report"; then
    systemctl reload nginx
    rm -f "$previous" "$report"
    return
  fi

  if [[ -n "$previous" ]]; then
    install -m 644 "$previous" "$SITE"
    rm -f "$previous"
  else
    rm -f "$SITE_LINK" "$SITE"
  fi

  cat "$report" >&2
  rm -f "$report"
  die "Nginx refused the site file, it was undone"
}

certificate_exists() { [[ -f "/etc/letsencrypt/live/$1/fullchain.pem" ]]; }

obtain_certificate() {
  local host="$1"
  local account=()
  [[ -z "$CERTBOT_EMAIL" ]] || account=(--email "$CERTBOT_EMAIL" --no-eff-email)

  certbot certonly \
    --webroot \
    --webroot-path "$ACME_ROOT" \
    --cert-name "$host" \
    --domain "$host" \
    --non-interactive \
    --agree-tos \
    --keep-until-expiring \
    --deploy-hook "systemctl reload nginx" \
    "${account[@]}"
}

configure_nginx() {
  local rendered host
  local missing=()
  rendered="$(mktemp)"
  install -d -m 755 "$ACME_ROOT"

  for host in "$DOMAIN" "${REDIRECT_FROM[@]}"; do
    certificate_exists "$host" || missing+=("$host")
  done

  if ((${#missing[@]} > 0)); then
    log "certificate for ${missing[*]}"
    [[ ! -f "$SITE" ]] || cat "$SITE" > "$rendered"
    sed "s/{{HOSTS}}/${missing[*]}/" "$SOURCE_DIR/nginx/bootstrap.conf" >> "$rendered"
    publish_site "$rendered"

    for host in "${missing[@]}"; do
      obtain_certificate "$host"
    done
  fi

  log "nginx"
  sed "s/{{DOMAIN}}/$DOMAIN/g" "$SOURCE_DIR/nginx/meiasrun.conf" > "$rendered"
  for host in "${REDIRECT_FROM[@]}"; do
    sed -e "s/{{SOURCE}}/$host/g" -e "s/{{DOMAIN}}/$DOMAIN/g" "$SOURCE_DIR/nginx/redirect.conf" >> "$rendered"
  done

  publish_site "$rendered"
  printf '%s\n' "${REDIRECT_FROM[@]}" | sed '/^$/d' > "$REDIRECTS_FILE"
  rm -f "$rendered"
}

main() {
  parse_arguments "$@"
  [[ $EUID -eq 0 ]] || die "run as root"
  [[ -z "$DEPLOY_KEY_FILE" ]] || DEPLOY_KEY_FILE="$(realpath "$DEPLOY_KEY_FILE")"
  cd /

  load_current_state
  validate
  create_users_and_directories
  configure_environment
  create_database
  configure_repository
  configure_deploy_user
  configure_nginx
  install_units
  systemctl try-restart meiasrun.service

  log "ready: publish with $ROOT/bin/release.sh"
}

main "$@"
