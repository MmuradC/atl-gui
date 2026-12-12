#!/bin/sh
# Usage: oyna.sh [space|freetime|space-1.2.2]
# Runs the 32-bit ATL in a podman container (Intel GPU, network off).
oyun=${1:-space}
veri=${ATL32_VERI:-$HOME/.local/share/atl-launcher/oyun-kayitlari}
mkdir -p "$veri"
exec podman run --rm --replace --name atl32-oyun --platform linux/386 --network none \
    --device /dev/dri/renderD128 \
    -v "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY:/run/host/wayland-0" \
    -v "$XDG_RUNTIME_DIR/pulse/native:/run/host/pulse" \
    -v "$HOME/Games/AngryBirds:/android-oyunlari:ro" \
    -v "$veri:/root/.local/share/android_translation_layer" \
    -e XDG_RUNTIME_DIR=/run/host -e WAYLAND_DISPLAY=wayland-0 \
    -e ATL_DISABLE_WINDOW_DECORATIONS=1 -e GDK_BACKEND=wayland -e PULSE_SERVER=unix:/run/host/pulse \
    localhost/atl32 android-translation-layer -w 1280 -h 720 -X -Xint "/android-oyunlari/$oyun.apk"
