# ATL for 32-bit games (podman)

The host's ATL cannot load 32-bit game libraries (Angry Birds and similar).
Here they run in an Alpine i386 container with a patched ATL.

- `play.sh [space|freetime]`: opens the game in the container. Saves go to `ATL32_DATA`
  (default `~/.local/share/atl-launcher/game-saves`).
- `patches/atl-32bit.patch`: AudioTrack (sound) and touch (jlong, pointer id) fixes.
- `patches/bionic_translation-32bit.patch`: REL relocation and fflush/fsync fixes.
- `Containerfile`: puts the built files (`api-impl.jar`, `libtranslation_layer_main.so`,
  `libc_bio.so.0`) into the `localhost/atl32` image. The build context must be `~/atl32`:
  `podman build -f container32/Containerfile ~/atl32`
- `headless/`: headless testing (sway + virtual pointer + screenshots).

Sources, built files and saves stay outside git.
Notes: ART needs `-X -Xint`, and the APK path must be longer than 17 characters.
