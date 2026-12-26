#!/bin/bash
# Makes the two setup files for Linux from the folder that PyInstaller built:
#   dist/JARVIS-Linux.deb       Ubuntu, Linux Mint, Debian and what is made from them
#   dist/JARVIS-Linux.AppImage  one file that runs on the others too
#   cd apps/desktop && bash ../../packaging/linux/make.sh
# Needs dpkg-deb, mksquashfs (squashfs-tools) and curl.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
dist=$root/apps/desktop/dist
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/apps/desktop/src/jarvis_desktop/__init__.py")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The part of an AppImage that opens it (MIT licence), always exactly this one.
RUNTIME=https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
RUNTIME_SHA256=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d

tree=$work/tree
install -d "$tree/opt" "$tree/usr/bin" "$tree/usr/share/doc/jarvis-desktop"
cp -a "$dist/jarvis-desktop" "$tree/opt/jarvis"
install -Dm644 "$here/jarvis.desktop" "$tree/usr/share/applications/jarvis.desktop"
install -Dm644 "$here/jarvis.png" \
    "$tree/usr/share/icons/hicolor/256x256/apps/jarvis.png"
cat "$root/LICENSE" "$root/THIRD_PARTY_NOTICES.md" > "$tree/usr/share/doc/jarvis-desktop/copyright"
chmod -R u=rwX,go=rX "$tree"

deb=$work/deb
cp -a "$tree" "$deb"
ln -s /opt/jarvis/JARVIS "$deb/usr/bin/jarvis"
ln -s /opt/jarvis/jarvis-desktop "$deb/usr/bin/jarvis-desktop"
install -Dm755 "$here/prerm" "$deb/DEBIAN/prerm"
cat > "$deb/DEBIAN/control" << END
Package: jarvis-desktop
Version: $version
Architecture: amd64
Maintainer: JARVIS <168060724+ampfibi1@users.noreply.github.com>
Installed-Size: $(du -sk "$tree" | cut -f1)
Depends: libc6 (>= 2.35), libx11-6, libxext6, libxft2, libfontconfig1, procps, xdg-utils
Recommends: at-spi2-core, libpulse0, libegl1, libopengl0, speech-dispatcher, gnome-keyring | kwalletmanager | org.freedesktop.secrets
Section: utils
Priority: optional
Homepage: https://github.com/ampfibi1/Jarvis
Description: Tell your PC what to do, by voice or from your phone
 JARVIS sees the screen, clicks and types for you, and asks before risky steps.
 It needs a desktop with X11 (Xorg); on Wayland it cannot control other programs.
END
dpkg-deb --root-owner-group -Zxz --build "$deb" "$dist/JARVIS-Linux.deb"

app=$tree
install -m755 "$here/AppRun" "$app/AppRun"
sed 's|^Exec=.*|Exec=AppRun|' "$here/jarvis.desktop" > "$app/jarvis.desktop"
cp "$here/jarvis.png" "$app/jarvis.png"
ln -s jarvis.png "$app/.DirIcon"
curl -fsSL --retry 3 -o "$work/runtime" "$RUNTIME"
echo "$RUNTIME_SHA256  $work/runtime" | sha256sum -c -
mksquashfs "$app" "$work/files" -root-owned -noappend -no-progress -comp zstd > /dev/null
cat "$work/runtime" "$work/files" > "$dist/JARVIS-Linux.AppImage"
chmod 755 "$dist/JARVIS-Linux.AppImage"
ls -l "$dist"/JARVIS-Linux.*
