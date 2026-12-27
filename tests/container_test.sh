#!/usr/bin/env bash
# The Docker image, run for real (CI), FIT 4:
#  - a new install: the encrypted database (SQLCipher) in /data, FIT as the ordinary user "fit",
#    .fit backups written into a root-owned host folder and restored, security headers, Python 3.13
#  - a FIT 2.x setup (PostgreSQL, no FIT_DB_KEY): FIT 4 doesn't start and says to go through 3.3.0
#  - a backup folder "fit" can't write: FIT still starts, as root, and says why
# Also checks that the pinned Caddy version in docker-compose.yml exists.
#   bash tests/container_test.sh fit:ci
set -euo pipefail
IMG="${1:-fit:ci}"
fail() { echo "  FAIL $*"; docker logs fitci-app 2>&1 | tail -40 || true; exit 1; }
pass() { echo "  PASS $*"; }

CADDY=$(sed -n 's/^ *image: \(caddy:[^ ]*\).*/\1/p' docker-compose.yml)
docker manifest inspect "$CADDY" >/dev/null && pass "$CADDY exists" || fail "$CADDY not found"
! grep -q "fit-db" docker-compose.yml && pass "docker-compose.yml has no PostgreSQL" || fail "docker-compose.yml still has fit-db"

cleanup() { docker rm -f fitci-app fitci-db >/dev/null 2>&1 || true; docker network rm fitci >/dev/null 2>&1 || true
            docker volume rm fitci-media fitci-media2 >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker network create fitci >/dev/null

wait_up() {
  for i in $(seq 120); do
    docker exec fitci-app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" \
      >/dev/null 2>&1 && return 0
    docker inspect -f '{{.State.Running}}' fitci-app 2>/dev/null | grep -q true || return 1
    sleep 1
  done
  return 1
}
SECRET=$(openssl rand -hex 32); ENCKEY=$(openssl rand -hex 32); DBKEY=$(openssl rand -hex 32); BPW="ci-backup-$(openssl rand -hex 8)"
py() { docker exec fitci-app python -c "$1"; }

# ================================================================= a new 3.0 install
# a backup folder on the "host" owned by root (like a NAS share), and a media volume with a
# photo an older FIT version (running as root) left behind
B=$(mktemp -d); sudo chown root:root "$B"; sudo chmod 755 "$B"
docker volume create fitci-media >/dev/null
docker run --rm -v fitci-media:/data --entrypoint sh "$IMG" -c \
  'mkdir -p /data/media/photos/1 && echo old > /data/media/photos/1/old.jpg && chown -R root:root /data'
docker run -d --name fitci-app --network fitci \
  -e FIT_DB_KEY="$DBKEY" -e FIT_BACKUP_PASSWORD="$BPW" \
  -e FIT_SESSION_SECRET="$SECRET" -e FIT_ENCRYPTION_KEY="$ENCKEY" -e FIT_SECURE_COOKIES=false \
  -v fitci-media:/data -v "$B":/backups "$IMG" >/dev/null
wait_up && pass "FIT 3.0 started (new install)" || fail "FIT did not start"

users=$(docker top fitci-app -eo pid,user,args | grep -E "uvicorn" | grep -v grep | awk '{print $2}' | sort -u)
[ -n "$users" ] && ! echo "$users" | grep -qx root && pass "uvicorn runs as '$users' (not root)" \
  || fail "uvicorn runs as: $users"
[ "$(docker exec fitci-app stat -c %U /data/media/photos/1/old.jpg)" = "fit" ] \
  && pass "an old root-owned photo was handed to 'fit'" || fail "old photo still owned by root"
[ "$(docker exec fitci-app id -un)" = "root" ] && pass "(docker exec still starts as root, then switches)"
docker exec fitci-app sh -c 'test -s /data/fit.db && ! head -c 16 /data/fit.db | grep -q "SQLite format"' \
  && pass "/data/fit.db exists and is encrypted (no SQLite header)" || fail "fit.db missing or not encrypted"
[ "$(docker exec fitci-app stat -c '%U %a' /data/fit.db)" = "fit 600" ] || [ "$(docker exec fitci-app stat -c '%U' /data/fit.db)" = "fit" ] \
  && pass "fit.db belongs to 'fit'" || fail "fit.db owned by $(docker exec fitci-app stat -c %U /data/fit.db)"
py "from app.db import database_encryption; r = database_encryption(); print(r); assert r.startswith('on')" \
  && pass "database encryption on (SQLCipher)" || fail "database not encrypted"
docker exec fitci-app sh -c 'head -1 /srv/fit/LICENSE.txt && grep -q "SQLCipher" /srv/fit/THIRD_PARTY_LICENSES.txt' >/dev/null \
  && pass "LICENSE and THIRD_PARTY_LICENSES.txt are in the image" || fail "license files missing from the image"
docker exec fitci-app python -c "import pi_heif, sqlcipher3" && ! docker exec fitci-app python -c "import pillow_heif" 2>/dev/null \
  && pass "pi-heif and sqlcipher3 installed, pillow-heif not" || fail "wrong libraries in the image"

# a login and a firearm, then a .fit backup and its restore
mkuser() { py "
from app.auth import hash_password
from app.db import SessionLocal
from app.models import User
with SessionLocal() as db:
    db.add(User(username='dave', password_hash=hash_password('container-pass-1'))); db.commit()"; }
mkuser && pass "a login" || fail "could not add a login"
py "
from app.db import SessionLocal
from app.models import Firearm
with SessionLocal() as db:
    db.add(Firearm(record_number='CI-1', model='Container test', serial_number='SN-CI-123')); db.commit()"
out=$(docker exec fitci-app ./entrypoint.sh backup)
f=$(basename "$out")
case "$f" in *.fit) pass "backup is a .fit file ($f)";; *) fail "backup is not .fit: $f";; esac
[ -f "$B/$f" ] && pass "backup written to a root-owned host folder" || fail "no backup in the host folder"
[ "$(stat -c %u "$B/$f")" = "10001" ] && pass "the backup file belongs to 'fit' (10001)" || fail "backup owned by $(stat -c %u "$B/$f")"
py "
from app.db import SessionLocal
from app.models import Firearm
with SessionLocal() as db:
    for f in db.query(Firearm).all(): db.delete(f)
    db.commit()"
docker exec fitci-app ./entrypoint.sh restore "/backups/$f" --yes >/dev/null && pass "restore of the .fit backup" || fail "restore failed"
py "
from app.db import SessionLocal
from app.models import Firearm
with SessionLocal() as db:
    f = db.query(Firearm).one(); assert f.serial_number == 'SN-CI-123', f.serial_number" \
  && pass "… the firearm and its serial number are back" || fail "restored data wrong"

hdr=$(docker exec fitci-app python -c "
import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/login')
print(r.headers.get('Content-Security-Policy', '')); print(r.headers.get('X-Frame-Options', ''))")
echo "$hdr" | grep -q "frame-ancestors" && echo "$hdr" | grep -q SAMEORIGIN && pass "security headers sent" \
  || fail "security headers missing"
docker exec fitci-app python -c "import sys; assert sys.version_info[:2] == (3, 13), sys.version" \
  && pass "Python $(docker exec fitci-app python -c 'import platform; print(platform.python_version())')"

# a wrong FIT_DB_KEY: FIT must stop with a clear message and leave fit.db alone
docker rm -f fitci-app >/dev/null
docker run --name fitci-app --network fitci \
  -e FIT_DB_KEY="$(openssl rand -hex 32)" -e FIT_BACKUP_PASSWORD="$BPW" \
  -e FIT_SESSION_SECRET="$SECRET" -e FIT_ENCRYPTION_KEY="$ENCKEY" \
  -v fitci-media:/data -v "$B":/backups "$IMG" >/tmp/fitci-wrongkey.log 2>&1 || true
grep -q "not the key this database was made with" /tmp/fitci-wrongkey.log && pass "wrong FIT_DB_KEY: stops with a clear message" \
  || { cat /tmp/fitci-wrongkey.log | tail -20; fail "no clear message for a wrong key"; }
docker run --rm -v fitci-media:/data --entrypoint test "$IMG" -s /data/fit.db && pass "… fit.db is untouched" || fail "fit.db gone"
docker rm -f fitci-app >/dev/null

# ================================================================= a FIT 2.x setup (PostgreSQL)
docker volume create fitci-media2 >/dev/null
docker run --name fitci-app --network fitci -e DATABASE_URL=postgresql+psycopg://fit:pw@fit-db:5432/fit \
  -e FIT_SESSION_SECRET="$SECRET" -e FIT_ENCRYPTION_KEY="$ENCKEY" \
  -v fitci-media2:/data -v "$B":/backups "$IMG" >/tmp/fitci-pg.log 2>&1 || true
grep -q "Upgrade to FIT 3.3.0 first" /tmp/fitci-pg.log && pass "FIT 2.x setup: stops and says to upgrade through 3.3.0" \
  || { tail -20 /tmp/fitci-pg.log; fail "no clear message for a FIT 2.x setup"; }
docker run --rm -v fitci-media2:/data --entrypoint sh "$IMG" -c '! test -e /data/fit.db' \
  && pass "… and creates no empty database" || fail "an empty fit.db was created"
docker rm -f fitci-app >/dev/null

# ================================================================= unwritable backup folder
# (stands in for NAS permissions that don't let "fit" write): FIT must still start, as root, and say why
docker rm -f fitci-app >/dev/null
B2=$(mktemp -d)
docker run -d --name fitci-app --network fitci -e FIT_DB_KEY="$DBKEY" -e FIT_BACKUP_PASSWORD="$BPW" \
  -e FIT_SESSION_SECRET="$SECRET" -e FIT_ENCRYPTION_KEY="$ENCKEY" \
  -v fitci-media2:/data -v "$B2":/backups:ro "$IMG" >/dev/null
wait_up && pass "unwritable backup folder: FIT still starts" || fail "FIT did not start with an unwritable backup folder"
logs=$(docker logs fitci-app 2>&1); grep -q "running as root" <<<"$logs" && pass "… running as root, with a warning" || fail "no warning"
users=$(docker top fitci-app -eo pid,user,args | grep uvicorn | grep -v grep | awk '{print $2}' | sort -u)
[ "$users" = "root" ] && pass "(uvicorn as root in that case)" || fail "expected root, got $users"
echo "CONTAINER TEST PASSED"
