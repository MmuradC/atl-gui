#!/usr/bin/env bash
# Adds "ATL Launcher" to the application menu for the current user.
# `bash install.sh --remove` takes it out again.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
entry="$apps/io.github.mmuradc.AtlLauncher.desktop"

if [ "${1:-}" = "--remove" ]; then
  rm -f "$entry"
  echo "removed $entry"
  exit 0
fi

mkdir -p "$apps"
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=ATL Launcher
Comment=Run APKs with Android Translation Layer
Exec="$here/atl-launcher" %F
Icon=application-x-executable
Terminal=false
Categories=Utility;
MimeType=application/vnd.android.package-archive;
EOF
update-desktop-database "$apps" >/dev/null 2>&1 || true
echo "installed $entry"
