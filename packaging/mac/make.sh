#!/bin/bash
# Makes the setup file for Macs from dist/JARVIS.app, which PyInstaller built:
#   dist/JARVIS-Mac-AppleSilicon.dmg  or  dist/JARVIS-Mac-Intel.dmg
#   cd apps/desktop && bash ../../packaging/mac/make.sh
# There is no paid Apple certificate: the app is signed without a name, so macOS asks the
# person once whether to open it (docs/INSTALL.md).
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
dist=$root/apps/desktop/dist
case $(uname -m) in
    arm64) file=JARVIS-Mac-AppleSilicon.dmg ;;
    *) file=JARVIS-Mac-Intel.dmg ;;
esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

ditto "$dist/JARVIS.app" "$work/disk/JARVIS.app"
codesign --force --deep --sign - --identifier com.jarvis.desktop "$work/disk/JARVIS.app"
codesign --verify --deep --strict "$work/disk/JARVIS.app"
ln -s /Applications "$work/disk/Applications"
rm -f "$dist/$file"
for try in 1 2 3 4 5; do # "Resource busy" happens while macOS looks at the new files
    if hdiutil create -quiet -volname JARVIS -srcfolder "$work/disk" -fs HFS+ -format UDZO \
        "$dist/$file"; then break; fi
    if [ "$try" = 5 ]; then exit 1; fi
    sleep 5
done
hdiutil verify -quiet "$dist/$file"
ls -l "$dist/$file"
