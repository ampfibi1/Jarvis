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

# Nothing in it may need a newer macOS than docs/INSTALL.md promises.
oldest=12.0
find "$work/disk/JARVIS.app" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -100 \) -print0 |
    while IFS= read -r -d '' part; do
        needs=$(vtool -show-build "$part" 2>/dev/null | awk '$1 == "cmd" { cmd = $2 }
            $1 == "minos" || ($1 == "version" && cmd == "LC_VERSION_MIN_MACOSX") { print $2 }' |
            sort -V | tail -1) || true # most files are not programs
        echo "${needs:-0} ${part#"$work/disk/"}"
    done | sort -V > "$work/needs"
echo "needs macOS: $(cut -d' ' -f1 "$work/needs" | uniq -c | tr '\n' ' ')"
awk -v oldest="$oldest" '$1 + 0 > oldest + 0 { print "needs macOS " $0; bad = 1 } END { exit bad }' \
    "$work/needs"
grep -q "^1[0-2]" "$work/needs" # else it looked at nothing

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
