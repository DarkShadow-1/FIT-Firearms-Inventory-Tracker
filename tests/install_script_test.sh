#!/usr/bin/env bash
# install.sh: valid shell, and its built-in compose file is identical to the repo's docker-compose.yml.
set -euo pipefail
cd "$(dirname "$0")/.."
bash -n install.sh
if command -v shellcheck >/dev/null 2>&1; then shellcheck -S warning install.sh; fi
awk '/^cat >docker-compose.yml <<.COMPOSE.$/{f=1; next} /^COMPOSE$/{f=0} f' install.sh > /tmp/install-compose.yml
diff -u docker-compose.yml /tmp/install-compose.yml || { echo "install.sh's docker-compose.yml differs from docker-compose.yml – update install.sh"; exit 1; }
echo "install.sh OK"
