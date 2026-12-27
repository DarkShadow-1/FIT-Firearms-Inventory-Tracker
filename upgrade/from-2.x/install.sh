#!/usr/bin/env bash
# FIT – Firearms Inventory Tracker: install or upgrade the Docker version from the command line.
#
#   bash install.sh                 install (asks a few questions), or upgrade an existing install
#   bash install.sh --dir /opt/fit  use another install folder (default: /opt/fit)
#   bash install.sh --version 1.19.1  run a specific FIT version (default: latest)
#   bash install.sh --yes           don't ask: use the defaults / existing settings
#
# Running it again later is safe: it never replaces your passwords or encryption keys (they live in
# <install folder>/.env); it just pulls the newest image and restarts FIT. Upgrading from FIT 2.x
# (PostgreSQL) moves your data into FIT 3's encrypted database first, then removes the fit-db container
# (its data volume is kept until you delete it).
#
# Needs: Linux or macOS with Docker Engine 24+ and Docker Compose v2.23.1+ (docker compose …),
# and – because the repo and its image are private – a GitHub account that's a collaborator on DarkShadow-1/FIT,
# with a personal access token (classic) that has the read:packages scope. See INSTALL-DOCKER.md.
set -euo pipefail

SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"   # this script (copied into the install folder at the end)
FIT_DIR="/opt/fit"
FIT_VERSION_ARG=""
ASSUME_YES=0
IMAGE="ghcr.io/darkshadow-1/fit"

while [ $# -gt 0 ]; do
  case "$1" in
    --dir) FIT_DIR="${2:?--dir needs a folder}"; shift 2 ;;
    --version) FIT_VERSION_ARG="${2:?--version needs a version, e.g. 1.19.1}"; shift 2 ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
done

# ---------------------------------------------------------------- helpers
bold() { printf '\033[1m%s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '\n\033[31mStopped:\033[0m %s\n' "$*" >&2; exit 1; }

ask() {   # ask "Question" "default" -> echoes the answer
  local q="$1" def="${2:-}" a
  if [ "$ASSUME_YES" = 1 ] || ! { : </dev/tty; } 2>/dev/null; then echo "$def"; return; fi
  printf '  %s [%s]: ' "$q" "$def" >/dev/tty
  IFS= read -r a </dev/tty || true
  echo "${a:-$def}"
}

yesno() { # yesno "Question" y|n -> 0 for yes
  local a; a=$(ask "$1 (y/n)" "$2")
  case "$a" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

rand_hex() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 32
  else head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; fi
}

env_get() { # env_get KEY -> value from .env (empty if missing)
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n1 | cut -d= -f2- || true
}

env_set() { # env_set KEY VALUE – add or replace one line of .env
  local key="$1" val="$2" tmp
  tmp=$(mktemp)
  if grep -qE "^${key}=" "$ENV_FILE" 2>/dev/null; then
    awk -v k="$key" -v v="$val" 'BEGIN{FS=OFS="="} $1==k {print k "=" v; next} {print}' "$ENV_FILE" >"$tmp"
  else
    cat "$ENV_FILE" >"$tmp" 2>/dev/null || true
    printf '%s=%s\n' "$key" "$val" >>"$tmp"
  fi
  cat "$tmp" >"$ENV_FILE"; rm -f "$tmp"
}

host_ip() {
  local ip=""
  if command -v hostname >/dev/null 2>&1; then ip=$(hostname -I 2>/dev/null | awk '{print $1}') || true; fi
  if [ -z "$ip" ] && command -v ipconfig >/dev/null 2>&1; then
    ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null) || true
  fi
  if [ -z "$ip" ] && command -v ip >/dev/null 2>&1; then
    ip=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}') || true
  fi
  echo "${ip:-192.168.1.50}"
}

host_tz() {
  local tz=""
  if [ -n "${TZ:-}" ]; then tz="$TZ"
  elif command -v timedatectl >/dev/null 2>&1; then tz=$(timedatectl show -p Timezone --value 2>/dev/null) || true
  elif [ -L /etc/localtime ]; then tz=$(readlink /etc/localtime | sed 's#.*/zoneinfo/##')
  fi
  echo "${tz:-America/New_York}"
}

SUDO=""
need_sudo_for() { # use sudo for a folder we can't write to
  local d="$1"
  while [ ! -e "$d" ]; do d=$(dirname "$d"); done
  if [ ! -w "$d" ] && [ "$(id -u)" != 0 ]; then
    command -v sudo >/dev/null 2>&1 || die "No permission to write to $1 and sudo isn't available. Run as root or use --dir."
    SUDO="sudo"
  fi
}

# ---------------------------------------------------------------- 1. checks
bold "FIT – Firearms Inventory Tracker · Docker install"
echo
bold "1. Checking Docker"
command -v docker >/dev/null 2>&1 || die "Docker isn't installed. Install Docker Engine first: https://docs.docker.com/engine/install/"
docker info >/dev/null 2>&1 || die "Docker isn't running, or this user can't use it. Start Docker, or run with sudo, or add yourself to the 'docker' group (then log out and in)."
ok "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?') is running"
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is missing ('docker compose'). Install the Compose plugin: https://docs.docker.com/compose/install/linux/"
CV=$(docker compose version --short 2>/dev/null | sed 's/^v//')
# configs with inline content need Compose 2.23.1 or newer
LOWEST=$(sort -V <<<"$(printf '%s\n%s\n' "2.23.1" "$CV")" | head -n1)
if [ "$LOWEST" = "2.23.1" ]; then ok "Docker Compose $CV"
else die "Docker Compose $CV is too old – FIT needs 2.23.1 or newer. Update Docker / the Compose plugin."; fi

# ---------------------------------------------------------------- 2. folder and settings
echo
bold "2. Install folder"
FIT_DIR=$(ask "Install FIT in" "$FIT_DIR")
need_sudo_for "$FIT_DIR"
$SUDO mkdir -p "$FIT_DIR"
[ -n "$SUDO" ] && $SUDO chown "$(id -u):$(id -g)" "$FIT_DIR"
cd "$FIT_DIR"
ENV_FILE="$FIT_DIR/.env"
UPGRADE=0
if [ -f "$ENV_FILE" ] && [ -n "$(env_get FIT_ENCRYPTION_KEY)" ]; then
  UPGRADE=1
  ok "Existing FIT install found in $FIT_DIR – your passwords and encryption key are kept"
else
  ok "Installing in $FIT_DIR"
fi

echo
bold "3. Settings"
if [ "$UPGRADE" = 0 ]; then
  : >"$ENV_FILE"
  chmod 600 "$ENV_FILE"
  FIT_HOST=$(ask "IP address or name you'll type in the browser" "$(host_ip)")
  BACKUP_PATH=$(ask "Folder on this computer for backups (e.g. your mounted Synology share)" "$FIT_DIR/backups")
  TZ_VAL=$(ask "Time zone (for the backup time and dates)" "$(host_tz)")
  HTTPS_PORT=$(ask "HTTPS port for FIT" "8443")
  CERT_PORT=$(ask "Port for the certificate download page" "8081")

  cat >"$ENV_FILE" <<EOF
# FIT – Firearms Inventory Tracker (Docker). Made by install.sh on $(date '+%Y-%m-%d %H:%M').
# KEEP A COPY OF THIS FILE SOMEWHERE SAFE (e.g. a password manager). Without FIT_DB_KEY the database
# can't be opened; without FIT_BACKUP_PASSWORD the backups can't be opened; FIT_ENCRYPTION_KEY is needed for
# serial numbers and photos. Never change them.

# IP address or hostname you type in the browser
FIT_HOST=${FIT_HOST}

# Secrets (made at random – never change them)
FIT_DB_KEY=$(rand_hex)
FIT_BACKUP_PASSWORD=$(rand_hex)
FIT_SESSION_SECRET=$(rand_hex)
FIT_ENCRYPTION_KEY=$(rand_hex)

# Backups (.fit files encrypted with FIT_BACKUP_PASSWORD): host folder, time and how many to keep
FIT_BACKUP_PATH=${BACKUP_PATH}
FIT_BACKUP_TIME=02:30
FIT_BACKUP_KEEP=30

# Other
FIT_VERSION=${FIT_VERSION_ARG:-latest}
FIT_IDLE_MINUTES=30
FIT_HTTPS_PORT=${HTTPS_PORT}
FIT_CERT_PORT=${CERT_PORT}
TZ=${TZ_VAL}
EOF
  chmod 600 "$ENV_FILE"
  ok "Settings saved in $ENV_FILE (readable only by you)"
else
  [ -n "$FIT_VERSION_ARG" ] && env_set FIT_VERSION "$FIT_VERSION_ARG"
  ok "Using the settings in $ENV_FILE (host $(env_get FIT_HOST), backups in $(env_get FIT_BACKUP_PATH))"
  # FIT 3: the encrypted database's key and the backup password (made once, kept from then on)
  if [ -z "$(env_get FIT_DB_KEY)" ]; then
    cp "$ENV_FILE" "$ENV_FILE.before-3.0"; chmod 600 "$ENV_FILE.before-3.0"
    env_set FIT_DB_KEY "$(rand_hex)"
    ok "Made FIT_DB_KEY (the encrypted database's key) – your old .env is in $ENV_FILE.before-3.0"
  fi
  if [ -z "$(env_get FIT_BACKUP_PASSWORD)" ]; then
    env_set FIT_BACKUP_PASSWORD "$(rand_hex)"
    ok "Made FIT_BACKUP_PASSWORD (backups are .fit files encrypted with it)"
  fi
fi

# Upgrading from FIT 2.x (PostgreSQL): copy the data into the encrypted database first. (If it was
# already copied, FIT skips the copy and the normal docker-compose.yml – without fit-db – is written.)
MIGRATE=0
if [ "$UPGRADE" = 1 ] && [ -n "$(env_get POSTGRES_PASSWORD)" ] && [ -f docker-compose.yml ] \
   && grep -q '^  fit-db:' docker-compose.yml; then
  MIGRATE=1
  ok "FIT 2.x setup (PostgreSQL) found – your data will be moved into the encrypted database"
fi

# FIT's containers must not already belong to another install (e.g. a Dockhand or Portainer stack)
for c in fit-db fit-app fit-caddy; do
  wd=$(docker inspect -f '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' "$c" 2>/dev/null) || continue
  if [ "$wd" != "$FIT_DIR" ]; then
    die "A container named '$c' already exists from another FIT install (${wd:-not made by docker compose}).
  If that's FIT running in Dockhand/Portainer, either keep using it there, or stop and remove that stack first
  (your data is in its volumes – make a Transfer export in FIT first, then import it into this install)."
  fi
done

# ---------------------------------------------------------------- 4. docker-compose.yml
echo
bold "4. Writing docker-compose.yml"
if [ -f docker-compose.yml ]; then cp docker-compose.yml "docker-compose.yml.bak"; fi
write_compose() {
# BEGIN docker-compose.yml (kept identical to the repo's docker-compose.yml – checked by the tests)
cat >docker-compose.yml <<'COMPOSE'
name: fit

services:
  fit-app:
    image: ghcr.io/darkshadow-1/fit:${FIT_VERSION:-latest}
    container_name: fit-app
    restart: unless-stopped
    environment:
      # FIT 3: the whole database is one encrypted file (SQLCipher, AES-256) in the media volume,
      # /data/fit.db. Keep a copy of .env somewhere safe – without FIT_DB_KEY it can't be opened.
      FIT_DB_KEY: ${FIT_DB_KEY:?set FIT_DB_KEY in .env (openssl rand -hex 32)}
      FIT_BACKUP_PASSWORD: ${FIT_BACKUP_PASSWORD:?set FIT_BACKUP_PASSWORD in .env (backups are encrypted with it)}
      FIT_SESSION_SECRET: ${FIT_SESSION_SECRET:?set FIT_SESSION_SECRET in .env}
      FIT_ENCRYPTION_KEY: ${FIT_ENCRYPTION_KEY:?set FIT_ENCRYPTION_KEY in .env}
      FIT_BACKUP_TIME: ${FIT_BACKUP_TIME:-02:30}
      FIT_BACKUP_KEEP: ${FIT_BACKUP_KEEP:-30}
      FIT_IDLE_MINUTES: ${FIT_IDLE_MINUTES:-30}
      TZ: ${TZ:-America/New_York}
      # FIT runs as an ordinary user (not root); change its IDs only if your setup needs it
      PUID: ${PUID:-10001}
      PGID: ${PGID:-10001}
    volumes:
      - media:/data          # the encrypted database (fit.db), photos and documents
      # Point FIT_BACKUP_PATH at an existing folder on the Docker host,
      # e.g. your Synology share mounted there. It must already exist.
      - type: bind
        source: ${FIT_BACKUP_PATH:?set FIT_BACKUP_PATH in .env to an existing folder on the Docker host}
        target: /backups
        bind:
          create_host_path: true

  fit-caddy:
    image: caddy:2.11.9-alpine
    container_name: fit-caddy
    restart: unless-stopped
    depends_on:
      - fit-app
    environment:
      FIT_HOST: ${FIT_HOST:?set FIT_HOST in .env (IP or hostname of the Docker host)}
    ports:
      - "${FIT_HTTPS_PORT:-8443}:8443"   # the app
      - "${FIT_CERT_PORT:-8081}:8081"    # download the local root certificate
    configs:
      - source: caddyfile
        target: /etc/caddy/Caddyfile
    volumes:
      - caddy_data:/data
      - caddy_config:/config

configs:
  caddyfile:
    content: |
      {
        local_certs
        skip_install_trust
        # Browsers send no server name when you browse to an IP address, and
        # inside Docker Caddy sees its container IP. This makes it use FIT_HOST.
        default_sni {$$FIT_HOST}
      }

      https://{$$FIT_HOST}:8443 {
        tls internal
        request_body {
          max_size 4GB
        }
        reverse_proxy fit-app:8000
      }

      # Plain-HTTP page that serves Caddy's local root certificate so each
      # computer can trust FIT's HTTPS certificate (see README).
      http://:8081 {
        root * /data/caddy/pki/authorities/local
        rewrite * /root.crt
        header Content-Disposition "attachment; filename=FIT-root-ca.crt"
        file_server
      }

volumes:
  media:
  caddy_data:
  caddy_config:
COMPOSE
# END docker-compose.yml
}

write_upgrade_compose() {
# BEGIN docker-compose.upgrade.yml (identical to the repo's docker-compose.upgrade.yml – checked by the tests)
cat >docker-compose.yml <<'COMPOSE_UPGRADE'
# FIT 3.0 – ONLY for upgrading from FIT 2.x (PostgreSQL). Same as docker-compose.yml, plus the old
# fit-db service and DATABASE_URL, so FIT can copy your data into the encrypted database once.
# When Admin → About shows "Moved from PostgreSQL", switch to the normal docker-compose.yml.
# See INSTALL-DOCKER.md, "Upgrading to 3.0".
name: fit

services:
  fit-db:
    image: postgres:17.12-alpine   # the old database: only read, never changed
    container_name: fit-db
    restart: unless-stopped
    environment:
      POSTGRES_DB: fit
      POSTGRES_USER: fit
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U fit -d fit"]
      interval: 10s
      timeout: 5s
      retries: 10

  fit-app:
    image: ghcr.io/darkshadow-1/fit:${FIT_VERSION:-latest}
    container_name: fit-app
    restart: unless-stopped
    depends_on:
      fit-db:
        condition: service_healthy
    environment:
      # where to copy your data FROM (the old PostgreSQL database) – remove after the upgrade
      DATABASE_URL: postgresql+psycopg://fit:${POSTGRES_PASSWORD}@fit-db:5432/fit
      # FIT 3: the whole database is one encrypted file (SQLCipher, AES-256) in the media volume,
      # /data/fit.db. Keep a copy of .env somewhere safe – without FIT_DB_KEY it can't be opened.
      FIT_DB_KEY: ${FIT_DB_KEY:?set FIT_DB_KEY in .env (openssl rand -hex 32)}
      FIT_BACKUP_PASSWORD: ${FIT_BACKUP_PASSWORD:?set FIT_BACKUP_PASSWORD in .env (backups are encrypted with it)}
      FIT_SESSION_SECRET: ${FIT_SESSION_SECRET:?set FIT_SESSION_SECRET in .env}
      FIT_ENCRYPTION_KEY: ${FIT_ENCRYPTION_KEY:?set FIT_ENCRYPTION_KEY in .env}
      FIT_BACKUP_TIME: ${FIT_BACKUP_TIME:-02:30}
      FIT_BACKUP_KEEP: ${FIT_BACKUP_KEEP:-30}
      FIT_IDLE_MINUTES: ${FIT_IDLE_MINUTES:-30}
      TZ: ${TZ:-America/New_York}
      # FIT runs as an ordinary user (not root); change its IDs only if your setup needs it
      PUID: ${PUID:-10001}
      PGID: ${PGID:-10001}
    volumes:
      - media:/data          # the encrypted database (fit.db), photos and documents
      # Point FIT_BACKUP_PATH at an existing folder on the Docker host,
      # e.g. your Synology share mounted there. It must already exist.
      - type: bind
        source: ${FIT_BACKUP_PATH:?set FIT_BACKUP_PATH in .env to an existing folder on the Docker host}
        target: /backups
        bind:
          create_host_path: true

  fit-caddy:
    image: caddy:2.11.9-alpine
    container_name: fit-caddy
    restart: unless-stopped
    depends_on:
      - fit-app
    environment:
      FIT_HOST: ${FIT_HOST:?set FIT_HOST in .env (IP or hostname of the Docker host)}
    ports:
      - "${FIT_HTTPS_PORT:-8443}:8443"   # the app
      - "${FIT_CERT_PORT:-8081}:8081"    # download the local root certificate
    configs:
      - source: caddyfile
        target: /etc/caddy/Caddyfile
    volumes:
      - caddy_data:/data
      - caddy_config:/config

configs:
  caddyfile:
    content: |
      {
        local_certs
        skip_install_trust
        # Browsers send no server name when you browse to an IP address, and
        # inside Docker Caddy sees its container IP. This makes it use FIT_HOST.
        default_sni {$$FIT_HOST}
      }

      https://{$$FIT_HOST}:8443 {
        tls internal
        request_body {
          max_size 4GB
        }
        reverse_proxy fit-app:8000
      }

      # Plain-HTTP page that serves Caddy's local root certificate so each
      # computer can trust FIT's HTTPS certificate (see README).
      http://:8081 {
        root * /data/caddy/pki/authorities/local
        rewrite * /root.crt
        header Content-Disposition "attachment; filename=FIT-root-ca.crt"
        file_server
      }

volumes:
  pgdata:
  media:
  caddy_data:
  caddy_config:
COMPOSE_UPGRADE
# END docker-compose.upgrade.yml
}

if [ "$MIGRATE" = 1 ]; then write_upgrade_compose; else write_compose; fi
docker compose config --quiet || die "docker-compose.yml or .env has a problem (see the message above)."
ok "docker-compose.yml written and checked"

# ---------------------------------------------------------------- 5. sign in to GitHub's registry
echo
bold "5. Getting the FIT image"
TAG=$(env_get FIT_VERSION); TAG=${TAG:-latest}
if docker pull -q "$IMAGE:$TAG" >/dev/null 2>&1; then
  ok "Downloaded $IMAGE:$TAG"
else
  echo "  FIT's image is private. Sign in to ghcr.io with YOUR GitHub username (you must be a collaborator"
  echo "  on DarkShadow-1/FIT) and a personal access TOKEN – not your GitHub password, which ghcr.io refuses."
  echo "  Use a token (classic) with the 'read:packages' scope; it starts with ghp_ (INSTALL-DOCKER.md step 1)."
  [ "$ASSUME_YES" = 1 ] && die "Not signed in to ghcr.io. Run: docker login ghcr.io -u <your-github-username>  (password = your ghp_ token)"
  GH_USER=$(ask "Your GitHub username" "")
  [ -n "$GH_USER" ] || die "A GitHub username is needed to download FIT's image."
  signed_in=0
  for attempt in 1 2 3; do
    printf '  Paste your token (ghp_…, hidden as you paste): ' >/dev/tty
    IFS= read -rs TOKEN </dev/tty || true
    echo >/dev/tty
    TOKEN=$(printf '%s' "$TOKEN" | tr -d '[:space:]')
    case "$TOKEN" in
      ghp_*) ;;
      github_pat_*) warn "That's a fine-grained token – ghcr.io only accepts classic tokens (ghp_…). Make a classic one with read:packages."; continue ;;
      "") warn "Nothing was pasted."; continue ;;
      *) warn "That doesn't look like a token (they start with ghp_). Your GitHub password won't work here." ;;
    esac
    if printf '%s' "$TOKEN" | docker login ghcr.io -u "$GH_USER" --password-stdin >/dev/null 2>&1; then
      signed_in=1; break
    fi
    warn "ghcr.io refused it (attempt $attempt of 3). Check: classic token, 'read:packages' ticked, not expired, username correct."
  done
  unset TOKEN
  [ "$signed_in" = 1 ] || die "Sign-in to ghcr.io failed. Make a new token (classic) with the read:packages scope and run the installer again."
  ok "Signed in to ghcr.io as $GH_USER"
  docker pull -q "$IMAGE:$TAG" >/dev/null || die "Signed in, but couldn't download $IMAGE:$TAG. Ask the repo owner to give you access to the
  'fit' package (INSTALL-DOCKER.md, 'For the repository owner') – or check that version $TAG exists."
  ok "Signed in and downloaded $IMAGE:$TAG"
fi

# ---------------------------------------------------------------- 6. start
echo
bold "6. Starting FIT"
docker compose pull -q
docker compose up -d --remove-orphans
HOST=$(env_get FIT_HOST); PORT=$(env_get FIT_HTTPS_PORT); PORT=${PORT:-8443}
CPORT=$(env_get FIT_CERT_PORT); CPORT=${CPORT:-8081}
wait_up() {
  printf '  Waiting for FIT to start'
  up=0
  for _ in $(seq 1 100); do
    if docker exec fit-app python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=3).status==200 else 1)" >/dev/null 2>&1; then
      up=1; break
    fi
    printf '.'; sleep 3
  done
  echo
}
wait_up
if [ "$MIGRATE" = 1 ]; then
  if [ "$up" = 1 ] && docker exec fit-app test -f /data/fit-migrated-from-postgresql.json; then
    ok "Your data is now in the encrypted database: $(docker exec fit-app python -c 'import json; d=json.load(open("/data/fit-migrated-from-postgresql.json")); print(d["firearms"], "firearms,", d["photos"], "photos – every row checked")')"
    write_compose
    docker compose config --quiet || die "docker-compose.yml or .env has a problem (see the message above)."
    docker compose up -d --remove-orphans
    ok "Switched to the normal docker-compose.yml – the fit-db container was removed"
    warn "PostgreSQL's data is still in the Docker volume fit_pgdata. When you're happy with FIT 3, delete it:"
    warn "  docker volume rm fit_pgdata"
    wait_up
  else
    warn "The move to the encrypted database didn't finish – PostgreSQL wasn't changed. See why with:"
    warn "  cd $FIT_DIR && docker compose logs fit-app"
    die "Fix the problem and run the installer again, or go back to 2.6 with:  bash install.sh --version 2.6.0"
  fi
fi
if [ "$up" = 1 ]; then
  ok "FIT is running ($(docker exec fit-app python -c 'import app; print(app.__version__)' 2>/dev/null || echo "$TAG"))"
else
  warn "FIT hasn't answered yet. See what's happening with:  cd $FIT_DIR && docker compose logs -f fit-app"
fi

# keep a copy of this script with the install, for upgrades
if [ -f "$SELF" ] && [ "$SELF" != "$FIT_DIR/install.sh" ]; then cp "$SELF" "$FIT_DIR/install.sh"; chmod +x "$FIT_DIR/install.sh"; fi

# ---------------------------------------------------------------- done
echo
bold "Done"
echo "  Open FIT:              https://$HOST:$PORT"
echo "  Trust its certificate: http://$HOST:$CPORT  (once per computer – see INSTALL-DOCKER.md)"
if [ "$UPGRADE" = 0 ]; then
  echo "  First visit: create your login (or turn sign-in off) on the setup page."
  echo
  warn "Save a copy of $ENV_FILE somewhere safe (password manager). Without FIT_DB_KEY the database can't"
  warn "be opened, and without FIT_BACKUP_PASSWORD the backups can't."
elif [ "$MIGRATE" = 1 ]; then
  warn "Save a copy of the new $ENV_FILE somewhere safe (password manager): it now holds FIT_DB_KEY and"
  warn "FIT_BACKUP_PASSWORD. Older backups (.tar.gz.age) still need your age key – see INSTALL-DOCKER.md, 'Old backups'."
fi
echo "  Upgrade later:         cd $FIT_DIR && bash install.sh"
