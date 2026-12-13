# Changelog

## 0.1.0 (first public release)

- **Launcher.** GTK4 / libadwaita front end for Android Translation Layer: add an APK, see its package name, version, architecture, SHA-256 and signature check, run it isolated with `bubblewrap`, see and stop its output.
- **English interface.** Every label, message and hint is in English.
- **32-bit games.** Apps that only have 32-bit x86 libraries (such as Angry Birds) are detected and run in a podman container (`konteyner32/`). Saves are kept per package.
- **Failure hints.** A failed run ends with a `[hint]` line for common causes (missing native library, Google Play services, missing Android APIs).
- **Patched ATL.** `build-atl.sh` builds a separate ATL with the fixes in `patches/`, including:
  - `Layout.getLineTop(getLineCount())` and `getLineBottom(-1)` work as on Android, so Compose apps such as Aptoide Games no longer crash.
  - A rectangle drawn with `Paint.Style.STROKE` is an outline, not a filled box. Compose's `Modifier.border` used to cover text fields (the Aptoide Games search box looked empty).
- **Known limit.** Apps with only ARM libraries cannot run: ATL does not translate CPU instructions.
