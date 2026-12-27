#!/bin/sh
set -e
cd /srv/fit

# ---- run as the ordinary user "fit", not root (FIT 2.4) ------------------------------------
# Started as root (the container's start, or `docker exec ... ./entrypoint.sh <command>`):
# make sure "fit" owns its files, then run everything as "fit".
if [ "$(id -u)" = "0" ]; then
  PUID="${PUID:-10001}"; PGID="${PGID:-10001}"
  if [ "$(id -g fit)" != "$PGID" ]; then groupmod -o -g "$PGID" fit; fi
  if [ "$(id -u fit)" != "$PUID" ]; then usermod -o -u "$PUID" fit; fi
  # photos, documents and anything an older (root) FIT version left behind
  find /data \( ! -user fit -o ! -group fit \) -exec chown fit:fit {} + 2>/dev/null || true
  # the backup folder (a folder on the host, e.g. a Synology share): fit must be able to write
  can_write() { gosu fit sh -c 'touch /backups/.fit-write-test && rm -f /backups/.fit-write-test' 2>/dev/null; }
  if ! can_write; then chown fit:fit /backups 2>/dev/null || true; fi
  if ! can_write; then chmod u+rwx /backups 2>/dev/null || true; fi
  if ! can_write; then
    # e.g. a NAS folder whose permissions (ACLs) don't let user "fit" write. Keep backups working:
    # run as root, as before 2.4, and say so on the Admin page.
    echo "WARNING: user 'fit' (uid $PUID) can't write to the backup folder; running as root." >&2
    echo "         Set PUID and PGID in .env to a user that can write there (Admin explains how)." >&2
    export FIT_ROOT_FALLBACK="the backup folder can't be written by user fit (uid $PUID)"
    ROOT_FALLBACK=1
  fi
  find /backups -maxdepth 1 \( -name 'fit-backup-*' -o -name '.fit-backup-*' -o -name 'FIT-transfer-*' \) \
       ! -user fit -exec chown fit:fit {} + 2>/dev/null || true
  if [ -z "${ROOT_FALLBACK:-}" ]; then
    exec gosu fit "$0" "$@"
  fi
fi

case "$1" in
  serve)
    # opens the encrypted database (FIT_DB_KEY) and brings it up to date
    python -m app.cli prepare-db
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
         --proxy-headers --forwarded-allow-ips='*'
    ;;
  *)
    # Anything else is passed to the FIT command-line tool, e.g.:
    #   docker exec -it fit-app ./entrypoint.sh backup
    #   docker exec -it fit-app ./entrypoint.sh restore /backups/<file>.fit
    exec python -m app.cli "$@"
    ;;
esac
