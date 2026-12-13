#!/bin/sh
# Usage: play.sh [space|freetime|space-1.2.2]
# Runs the 32-bit ATL in a podman container (Intel GPU, network off).
game=${1:-space}
data=${ATL32_DATA:-$HOME/.local/share/atl-launcher/game-saves}
mkdir -p "$data"
exec podman run --rm --replace --name atl32-game --platform linux/386 --network none \
    --device /dev/dri/renderD128 \
    -v "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY:/run/host/wayland-0" \
    -v "$XDG_RUNTIME_DIR/pulse/native:/run/host/pulse" \
    -v "$HOME/Games/AngryBirds:/android-games:ro" \
    -v "$data:/root/.local/share/android_translation_layer" \
    -e XDG_RUNTIME_DIR=/run/host -e WAYLAND_DISPLAY=wayland-0 \
    -e ATL_DISABLE_WINDOW_DECORATIONS=1 -e GDK_BACKEND=wayland -e PULSE_SERVER=unix:/run/host/pulse \
    localhost/atl32 android-translation-layer -w 1280 -h 720 -X -Xint "/android-games/$game.apk"
