#!/bin/bash
# Installs JARVIS from its setup file like a person does, opens it and asks it whether all
# works. In CI only: it uses /Applications and the screen of the Mac.
#   try_installed.sh JARVIS-Mac-….dmg
set -euo pipefail
app=/Applications/JARVIS.app
cli=$app/Contents/MacOS/jarvis-desktop
data="$HOME/Library/Application Support/Jarvis"
trap 'hdiutil detach -quiet /Volumes/JARVIS 2> /dev/null || true' EXIT

hdiutil attach -quiet -nobrowse "$1"
ls -l /Volumes/JARVIS
rm -rf "$app"
ditto /Volumes/JARVIS/JARVIS.app "$app"
codesign --verify --deep --strict "$app"
/usr/libexec/PlistBuddy -c "Print CFBundleExecutable" -c "Print CFBundleShortVersionString" \
    "$app/Contents/Info.plist"

"$cli" doctor
open -a "$app"
for i in $(seq 1 60); do
    sleep 1
    if "$cli" status; then break; fi
    if [ "$i" = 60 ]; then
        echo "the window of JARVIS does not answer"
        cat "$data"/logs/*.log
        exit 1
    fi
done
[ -f "$data/link.json" ] || { echo "it has no key for the connection to phones"; exit 1; }
sleep 3
if [ -n "${PICTURE-}" ]; then screencapture -x "$PICTURE"; fi
open -a "$app" # a second time only shows the same window
sleep 2
[ "$(pgrep -f "$app/Contents/MacOS/JARVIS" | wc -l)" -eq 1 ] || { echo "more than one JARVIS"; exit 1; }
osascript -e 'quit app "JARVIS"'
for i in $(seq 1 20); do
    sleep 1
    pgrep -f "$app/Contents/MacOS/JARVIS" > /dev/null || break
    if [ "$i" = 20 ]; then echo "it does not quit"; exit 1; fi
done
cat "$data"/logs/*.log | grep -i "error\|warn" | head -20 || true
echo "It works."
