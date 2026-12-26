#!/bin/bash
# Runs a command inside a Linux desktop of its own: a screen in memory, a window manager,
# a loudspeaker whose sound the microphone hears, and an open password store. For CI.
#   xvfb-run -a -s "-screen 0 1440x900x24" dbus-run-session -- scripts/linux/test_desktop.sh COMMAND
set -eu
XDG_RUNTIME_DIR=$(mktemp -d)
export XDG_RUNTIME_DIR XDG_SESSION_TYPE=x11
chmod 700 "$XDG_RUNTIME_DIR"

openbox &
pulseaudio --start --exit-idle-time=-1
pactl load-module module-null-sink sink_name=out > /dev/null
pactl set-default-sink out
pactl set-default-source out.monitor
echo -n test | gnome-keyring-daemon --unlock --components=secrets > /dev/null
sleep 2
exec "$@"
