#!/usr/bin/env bash
# Linux build: run a command with a real Secret Service keyring (GNOME Keyring on a private D-Bus),
# as on a desktop.   bash desktop/with_keyring.sh python desktop/fit_desktop.py --selftest
set -euo pipefail
exec dbus-run-session -- bash -c '
  printf "fit-ci" | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  sleep 1
  exec "$@"' bash "$@"
