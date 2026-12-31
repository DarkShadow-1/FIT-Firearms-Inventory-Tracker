#!/usr/bin/env bash
# Install the FIT test APK in the running emulator, start it with the self-test, and wait for
# the result. Usage: android/emulator_test.sh path/to/app.apk out_dir
set -uo pipefail
APK="$1"; OUT="$2"; RELEASE_APK="${3:-}"; PKG=com.darkshadow1.fit.test
mkdir -p "$OUT"
adb wait-for-device
adb install -r "$APK" || exit 1
adb logcat -c
adb shell am start -W -n "$PKG/com.darkshadow1.fit.MainActivity" --ez selftest true

ok=1
for i in $(seq 1 120); do          # up to 10 minutes (the first start unpacks and creates the database)
  sleep 5
  if adb shell run-as "$PKG" cat files/FIT/selftest.txt > "$OUT/selftest.txt" 2>/dev/null \
     && grep -q "^RESULT:" "$OUT/selftest.txt"; then
    ok=0; break
  fi
  if ! adb shell pidof "$PKG" >/dev/null; then echo "FIT stopped"; break; fi
done
adb exec-out screencap -p > "$OUT/screen-dashboard.png" || true
adb logcat -d > "$OUT/logcat.txt" || true
grep -E "python\.std|FIT|fit\.|chaquopy|AndroidRuntime" "$OUT/logcat.txt" | tail -150

if [ $ok -ne 0 ]; then echo "No self-test result"; exit 1; fi
cat "$OUT/selftest.txt"
# The database must be encrypted on the device as well (not a plain SQLite file).
adb shell run-as "$PKG" head -c 16 files/FIT/fit.db > "$OUT/fit-db-head.bin"
if grep -q "SQLite format 3" "$OUT/fit-db-head.bin"; then echo "fit.db is NOT encrypted"; exit 1; fi
echo "fit.db header is not plain SQLite: encrypted"
# The pages' bridge to Android (Save, Export, Print, folders) must be working in the app's view.
grep -q "JS bridge ready" "$OUT/logcat.txt" || { echo "The pages' Android bridge did not start"; exit 1; }
echo "Android bridge: ready"
# Keys sealed by the Android Keystore, no plain secrets file
adb shell run-as "$PKG" ls files/FIT/keystore-secrets.json || { echo "no Keystore secrets"; exit 1; }
if adb shell run-as "$PKG" ls files/FIT/secrets.json 2>/dev/null | grep -q secrets.json; then
  echo "secrets.json (plain keys) exists"; exit 1
fi
echo "Keys: sealed by the Android Keystore"
grep -q "^RESULT: PASSED" "$OUT/selftest.txt" || exit 1

# ---- The screen itself, as a person uses it (landscape, like a tablet on a stand) -------------
fitlog() { adb logcat -d -s FIT:I; }
wait_log() {  # pattern seconds
  for _ in $(seq 1 "$2"); do fitlog | grep -qE "$1" && return 0; sleep 1; done
  echo "FAILED: no '$1' within $2 s"; return 1
}
step() { adb logcat -c; adb shell "am start -n $PKG/com.darkshadow1.fit.MainActivity --es uitest '$1'" >/dev/null; }
top() { adb shell dumpsys activity activities | grep -m1 -E "topResumedActivity|mResumedActivity"; }
ui_ok=0
check() { if "$@"; then echo "  PASS"; else echo "  FAIL"; ui_ok=1; fi; }
# A slow emulator can show Android's own "… isn't responding" pop-up, which then takes every tap and
# key press meant for FIT. Close any such pop-up before sending input, and say what has the focus.
clear_dialogs() {
  adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1 || true
  f=$(adb shell dumpsys window 2>/dev/null | grep -m1 -E "mCurrentFocus" | sed 's/^ *//')
  echo "  focus: $f"
}
opens_other_app() {  # what: after a step, another app's screen (picker / save / print) must be on top
  sleep 4; t=$(top); echo "  on top: $t"
  adb exec-out screencap -p > "$OUT/screen-$1.png" || true
  echo "$t" | grep -q "$PKG/" && return 1
  clear_dialogs; adb shell input keyevent KEYCODE_BACK; sleep 2; return 0
}

adb shell settings put global hide_error_dialogs 1      # no crash / not-responding pop-ups over the test
adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 1          # landscape
sleep 3
echo "UI: first-start setup (no sign-in)"
step setup; check wait_log "page: /\$" 20 || check wait_log "page: /" 1
echo "UI: Admin page"
step go:/admin; check wait_log "page: /admin" 20
echo "UI: tap Firearms in the top menu (landscape)"
step 'rect:header nav a[href="/firearms"]'
check wait_log "UITEST tap [0-9]+ [0-9]+" 10
xy=$(fitlog | grep -oE "UITEST tap [0-9]+ [0-9]+" | tail -1 | awk '{print $3, $4}')
echo "  tapping at $xy"
clear_dialogs; adb logcat -c; adb shell input tap $xy
check wait_log "page: /firearms" 15
adb exec-out screencap -p > "$OUT/screen-landscape-firearms.png" || true
echo "UI: Add photos opens the file picker"
step chooser; check opens_other_app chooser
check wait_log "UITEST chooser result 0" 10
echo "UI: Save (Excel) opens Android's save screen"
step save; check opens_other_app save
check wait_log "UITEST save result null" 15
echo "UI: Export to file opens Android's save screen"
step export; check opens_other_app export
check wait_log "UITEST export result null" 15
echo "UI: a document opens in a viewer app (or the Save screen if there is none)"
step opendoc; check opens_other_app opendoc
echo "UI: Print opens Android printing"
step print; check wait_log "print: dialog opened" 30
check opens_other_app print
echo "UI: with sign-in on, a new start of the app asks for the password"
step go:/admin; check wait_log "page: /admin" 20
step signin-on; check wait_log "page: /admin" 20
adb shell am force-stop "$PKG"; sleep 2; adb logcat -c
adb shell am start -n "$PKG/com.darkshadow1.fit.MainActivity" >/dev/null
check wait_log "start: signed out" 60
check wait_log "page: /login" 90
adb exec-out screencap -p > "$OUT/screen-signin.png" || true
[ $ui_ok -eq 0 ] || { echo "UI checks FAILED"; exit 1; }
echo "UI checks passed"

# ---- The release APK (signed with the release key; no test hooks): it installs and starts -----
if [ -n "$RELEASE_APK" ]; then
  echo "Release APK: install and start"
  adb install -r "$RELEASE_APK" || exit 1
  adb logcat -c
  adb shell am start -W -n "com.darkshadow1.fit/com.darkshadow1.fit.MainActivity"
  for _ in $(seq 1 90); do
    adb logcat -d -s FIT:I | grep -q "page: /setup" && { echo "Release APK: FIT started (first-start page)"; break; }
    sleep 2
  done
  adb exec-out screencap -p > "$OUT/screen-release.png" || true
  adb logcat -d -s FIT:I | grep -q "page: /setup" || { echo "Release APK did not start"; adb logcat -d | grep -E "python|FIT" | tail -60; exit 1; }
  adb shell dumpsys package com.darkshadow1.fit | grep -m1 versionName
fi
