<p align="center">
  <img src="docs/images/logo.png" alt="ATL GUI logo" width="128">
</p>

<h1 align="center">ATL GUI</h1>

<p align="center">
  <b>A small GTK4 / libadwaita front end for Android Translation Layer</b>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <a href="https://github.com/MmuradC/atl-gui/actions/workflows/ci.yml"><img src="https://github.com/MmuradC/atl-gui/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="#support">Support</a>
</p>

## Description

Runs Android APKs on Linux through
[Android Translation Layer](https://gitlab.com/android_translation_layer/android_translation_layer)
(ATL), which translates Android's API calls instead of emulating a phone, so apps that
ship x86 libraries start fast. ATL GUI adds checks, isolation and fixes around it.

## Features

- Add an APK (drag and drop or file chooser)
- Package name, version, architecture, SHA-256, signature check and warnings
- Split packages: a folder with `base.apk` and `split_*.apk`
- Check a package that a store app wants to install, and ask you first
- Isolated run with `bubblewrap`, internet on/off, window size
- See and stop the app's output; the last run is kept in
  `~/.local/share/atl-gui/last.log`

## Showcase

Add an APK and see what it is before you run it: package, version, signature,
architectures and a warning for every risky permission.

![ATL GUI main window](docs/images/main-window.png)

## Installation

### Requirements

Developed and tested on Arch Linux. The unit tests also run on Ubuntu in CI; other
distributions should work but are not tested by hand.

`android-translation-layer`, `python-gobject`, `gtk4`, `libadwaita`, `bubblewrap`.
Optional for the signature check: `python-cryptography`.

### Usage

```bash
./atl-gui
```

Add it to the application menu (undo with `--remove`):

```bash
bash install.sh
```

Tests:

```bash
python3 -m unittest discover -s tests
```

## Documentation

- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [32-bit container](container32/README.md)
- [Security policy](SECURITY.md)

## Patched ATL

`bash build-atl.sh` builds a separate copy of ATL with the fixes in `patches/`
(no root needed, the installed package is not changed). Turn on **Use patched ATL**
in ATL GUI. The fixes:

- Fragments added while a screen is being created no longer get an early `onStart`/`onResume`.
- Added the missing `Context.bindService(Intent, int, Executor, ServiceConnection)`.
- Network callbacks now report the current connection right away, and the network-changed
  signal passes a real `Network` object instead of `null` (Kotlin null-checks crash on it).
- `PackageManager.getInstalledApplications()` returns the app instead of `null`.
- `PackageInstaller` sessions: the files to install are dropped into a folder.
  Only works when `ATL_PACKAGE_STAGING_DIR` is set.
- The normal `INTERNET` permission is reported as granted.
- `Layout.getText()` keeps the `Spanned` object that React Native needs.
- Added the `CookieManager.setCookie()` overload that takes a callback.
- Text height and descent are rounded up.
- `StaticLayout` applies the last line's bottom padding for `includeFontPadding`.
- `Layout.getLineTop(getLineCount())` and `getLineBottom(-1)` work as on Android (Compose asks for
  them, e.g. for an empty text field); other bad line numbers are logged instead of crashing.
- A rectangle drawn with `Paint.Style.STROKE` is now an outline, not a filled box. Compose's
  `Modifier.border` covered text fields with a solid grey or white block.
- Added stub `NsdManager` (with its listener interfaces) and `NsdServiceInfo`, and
  `getSystemService("servicediscovery")`. Apps that only look these up at start-up no longer
  crash with `NoClassDefFoundError: android.net.nsd.NsdManager$RegistrationListener`.

## Installing from inside an app

With **Let the app install packages** on (off by default, needs isolation and the
patched ATL), a store app can hand over a package. ATL GUI copies the files,
checks that the parts belong together and the signature, then asks you. An accepted
package stays in `~/.local/share/atl-gui/packages/` and does not run by itself.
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
- Apps that ship only ARM libraries (for example the Unity game Shadow Fight 2) cannot run: ATL translates API calls, not CPU instructions.
- Do not expect every APK to work in ATL.

## 32-bit games

Apps that only have 32-bit x86 libraries (such as Angry Birds) cannot run in the
host's ATL. ATL GUI detects them and turns on **Run in the 32-bit container**,
which needs `podman` and the `localhost/atl32` image (see
[container32/README.md](container32/README.md)). Saves are kept per package in
`~/.local/share/atl-gui/container-data/`.

When an app fails, the output ends with a `[hint]` line for common causes (missing
native library, Google Play services, Android APIs ATL does not have yet).

## Support

<p align="center">
  <a href="https://kreosus.com/sn1per10n">
    <img src="https://img.shields.io/badge/Support%20on%20Kreosus-MmuradC-e61a58?logo=kreosus&amp;logoColor=white" alt="Support on Kreosus">
  </a>
</p>

You can support the project on [Kreosus](https://kreosus.com/sn1per10n).

## License

MIT, see [LICENSE](LICENSE). The files in `patches/` are under ATL's license (GPL-3.0-or-later).
