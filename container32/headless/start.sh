#!/bin/sh
# Runs a headless sway inside the container and starts the game in it.
export XDG_RUNTIME_DIR=/tmp/xdg
mkdir -p $XDG_RUNTIME_DIR && chmod 700 $XDG_RUNTIME_DIR
[ -n "$PULSE_SERVER" ] || printf 'pcm.!default { type null }\n' > /etc/asound.conf
cat > /tmp/sway.conf <<EOF
output HEADLESS-1 resolution 1280x720
default_border none
EOF
WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 sway2 -c /tmp/sway.conf > /screen/sway.log 2>&1 &
sleep 3
export WAYLAND_DISPLAY=$(cd $XDG_RUNTIME_DIR && ls | grep -E '^wayland-[0-9]+$' | head -1)
/headless/pointer &
sleep 1
GDK_BACKEND=wayland android-translation-layer -w 1280 -h 720 -X -Xint /android-games/${GAME:-space}.apk > /screen/game.log 2>&1
