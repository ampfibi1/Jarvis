#!/bin/bash
# Opens an installed JARVIS on a Linux desktop of its own and asks it whether all works.
#   xvfb-run -a dbus-run-session -- try_installed.sh WINDOW COMMAND
# WINDOW starts the window ("jarvis"), COMMAND the command line ("jarvis-desktop").
set -eu
trap 'kill $(jobs -p) 2> /dev/null || true' EXIT
window=$1 command=$2
export XDG_SESSION_TYPE=x11
XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-$(mktemp -d)}
JARVIS_DATA_DIR=$(mktemp -d)
export XDG_RUNTIME_DIR JARVIS_DATA_DIR
openbox &
sleep 1

# Nobody is here to answer a question, for example for a password of the key store.
timeout 90 "$command" doctor
"$window" &
for i in $(seq 1 40); do
    sleep 1
    if "$command" status; then break; fi
    if [ "$i" = 40 ]; then
        echo "the window of JARVIS does not answer"
        cat "$JARVIS_DATA_DIR"/logs/*.log
        exit 1
    fi
done
[ -f "$JARVIS_DATA_DIR/link.json" ] || { echo "it has no key for the connection to phones"; exit 1; }
timeout 60 "$window" # a second start only shows the window of the first one
if [ -n "${PICTURE-}" ]; then
    sleep 2
    looks=$(xprop -name JARVIS WM_CLASS _NET_WM_ICON | tr -d '\0' | cut -c1-80 | head -2)
    echo "$looks"
    [[ $looks == *'"Jarvis"'*'64 x 64'* ]] || { echo "not our icon or name in the taskbar"; exit 1; }
    python3 -c 'import mss, sys; mss.MSS().shot(output=sys.argv[1])' "$PICTURE"
fi
echo "It works."
