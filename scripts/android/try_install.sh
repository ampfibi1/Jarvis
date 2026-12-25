#!/usr/bin/env bash
# Install the version that people have, update it, and install the new one afresh; then open it.
#
#   scripts/android/try_install.sh <the version of now>.apk <the new one>.apk
#
# On the Android 7 emulator "adb install" sometimes never returns, with any apk: the file is
# therefore copied first instead of streamed. Only a command that hangs is tried again; when
# Android refuses the app, that is an error at once.
set -euo pipefail

APP=com.jarvis.mobile

put() {
  local again="" code
  for _ in 1 2 3; do
    code=0
    timeout 150 adb install --no-streaming $again "$@" || code=$?
    [ "$code" = 124 ] || return "$code"
    echo "HUNG: adb install $*"
    timeout 20 adb shell 'ps | grep -E "system_server|installd|pm$|package"' || true
    timeout 20 adb logcat -d -t 80 || true
    timeout 20 adb kill-server || true
    timeout 60 adb wait-for-device || true
    again="-r"
  done
  return 1
}

# The emulator says "booted" before Android can install anything.
timeout 180 adb shell 'until pm path android; do sleep 1; done; sleep 20'
put "$1"
put -r "$2"
timeout 60 adb uninstall "$APP"
put "$2"
timeout 60 adb shell am start -W -n "$APP/.MainActivity"
sleep 15
timeout 30 adb shell pidof "$APP"
