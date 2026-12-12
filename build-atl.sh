#!/usr/bin/env bash
# Builds a patched copy of Android Translation Layer for the launcher.
# Needs no root and leaves the installed package alone.
#
#   bash build-atl.sh
#
# Delete ~/.local/share/atl-launcher/atl-run to go back to the system one.
# Needs the build tools of the android_translation_layer-git AUR package.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="${XDG_DATA_HOME:-$HOME/.local/share}/atl-launcher"
# Keep this path short: the Java compile command lines are very long.
src="$root/atl-src"
run="$root/atl-run"
commit=b87f0455 # the upstream commit the patches were written against

if [ ! -d "$src" ]; then
  git clone https://gitlab.com/android_translation_layer/android_translation_layer.git "$src"
  git -C "$src" checkout -q "$commit"
fi
for patch in "$here"/patches/*.patch; do
  git -C "$src" apply --reverse --check "$patch" 2>/dev/null || git -C "$src" apply "$patch"
done
cd "$src"
[ -f out/build.ninja ] || meson setup out -Ddownload_tool_deps=true
meson compile -C out

# Copy what is needed to run, so that building again never changes the files
# of an app that is still open.
mkdir -p "$run"
new="$(mktemp -d "$run/build-XXXXXX")"
chmod 755 "$new"
mkdir -p "$new/res/framework-res"
cp -a out/android-translation-layer out/*.jar out/libandroid.so out/libandroid.so.0 \
  out/libtranslation_layer_main.so "$new"/
cp -a out/res/framework-res/framework-res.apk "$new/res/framework-res/"
ln -sfn "${new##*/}" "$run/current"
# the build before this one may still be in use, older ones are not
ls -dt "$run"/build-* | tail -n +3 | xargs -r rm -rf
echo "ready: $new"
