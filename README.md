# ATL Launcher

A small GTK4 / libadwaita front end for
[Android Translation Layer](https://gitlab.com/android_translation_layer/android_translation_layer).

- Add an APK (drag and drop or file chooser)
- Package name, version, architecture, SHA-256, signature check and warnings
- Split packages: a folder with `base.apk` and `split_*.apk`
- Check a package that a store app wants to install, and ask you first
- Isolated run with `bubblewrap`, internet on/off, window size
- See and stop the app's output; the last run is kept in
  `~/.local/share/atl-launcher/last.log`

## Requirements

`android-translation-layer`, `python-gobject`, `gtk4`, `libadwaita`, `bubblewrap`.
Optional for the signature check: `python-cryptography`.

## Usage

```bash
./atl-launcher
```

Add it to the application menu (undo with `--remove`):

```bash
bash install.sh
```

Tests:

```bash
python3 -m unittest discover -s tests
```

## Patched ATL

`bash build-atl.sh` builds a separate copy of ATL with the fixes in `patches/`
(no root needed, the installed package is not changed). Turn on **Use patched ATL**
in the launcher. The fixes:

- Fragments added while a screen is being created no longer get an early `onStart`/`onResume`.
- Added the missing `Context.bindService(Intent, int, Executor, ServiceConnection)`.
- Network callbacks now report the current connection right away.
- `PackageInstaller` sessions: the files to install are dropped into a folder.
  Only works when `ATL_PACKAGE_STAGING_DIR` is set.
- The normal `INTERNET` permission is reported as granted.
- `Layout.getText()` keeps the `Spanned` object that React Native needs.
- Added the `CookieManager.setCookie()` overload that takes a callback.
- Text height and descent are rounded up.
- `StaticLayout` applies the last line's bottom padding for `includeFontPadding`.

The patches are under ATL's license (GPL-3.0-or-later).

## Installing from inside an app

With **Let the app install packages** on (off by default, needs isolation and the
patched ATL), a store app can hand over a package. The launcher copies the files,
checks that the parts belong together and the signature, then asks you. An accepted
package stays in `~/.local/share/atl-launcher/packages/` and does not run by itself.
The same package name can never be used later with a different signature.

## Limits

- Isolation is not a security guarantee. The app can reach the Wayland and audio
  sockets (microphone included); it uses the GPU and, if allowed, the network.
- The signature check shows the file was not changed and the parts came from the same
  signer. It does not tell you who that signer is. Only files with an old (v1)
  signature alone are not checked.
- XAPK and APKS archives cannot be opened directly.
- Apps with Google Play copy protection do not run without Play; this cannot be bypassed.
- D-Bus and X11 are not passed into the isolation, so some apps may fail to start.
- Do not expect every APK to work in ATL.

## 32-bit games

Apps that only have 32-bit x86 libraries (such as Angry Birds) cannot run in the
host's ATL. The launcher detects them and turns on **Run in the 32-bit container**,
which needs `podman` and the `localhost/atl32` image (see
[konteyner32/README.md](konteyner32/README.md)). Saves are kept per package in
`~/.local/share/atl-launcher/container-data/`.

When an app fails, the output ends with a `[hint]` line for common causes (missing
native library, Google Play services, Android APIs ATL does not have yet).
