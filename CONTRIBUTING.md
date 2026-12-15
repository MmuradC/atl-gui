# Contributing

Bug reports, app compatibility notes, new ATL patches and UI improvements are welcome.
This project is small, so keep changes focused and easy to review.

## Issues

- Search existing issues before opening a new one.
- For an app that does not start, attach the end of `~/.local/share/atl-gui/last.log`
  (about the last 50 lines), the app name and where the APK came from.
- State your distribution and whether the patched ATL was on.
- Not every app can work: apps that ship only ARM libraries cannot run (ATL does not
  translate CPU instructions), and some features need Google Play services.

## Pull requests

### Before you start

- Open an issue first for a larger change or a new feature, so the approach can be
  agreed on before you write it.
- Prefer small pull requests, one fix or feature each. Do not mix unrelated changes.
- Avoid adding third-party dependencies. Python standard library and PyGObject only.

### Preparing your PR

- Run the tests and make sure they pass:

  ```bash
  python3 -m unittest discover -s tests
  ```

- If you changed `patches/`, rebuild and try an app that failed before:

  ```bash
  bash build-atl.sh
  ```

  CI also checks that every patch applies to the ATL commit named in `build-atl.sh`,
  in file name order.
- Keep the interface and the documentation in English. The code is English too
  (`snake_case` functions, `CapWords` classes, 4 spaces in Python, tabs in the Java
  patches).
- Follow the existing pattern in the file you are changing. Add a short comment only
  where the reason for a workaround is not obvious.
- Write commit messages in the imperative mood, e.g. `Add ...`, `Fix ...`.

### After submitting your PR

- Expect review comments; please keep the branch up to date or allow edits from the
  maintainer.
- Pull requests are squash-merged.
- If you use an AI tool for a change, you are responsible for the result: read it,
  test it, and be ready to explain it in review.

## Adding a patch for ATL

`patches/` holds small fixes for bugs in ATL itself. Each file is one fix and applies
to the upstream commit pinned in `build-atl.sh`.

1. Build once (`bash build-atl.sh`) and edit the sources in
   `~/.local/share/atl-gui/atl-src`.
2. Compile and try your app.
3. Save the change as `patches/atl-<short-name>.patch`:

   ```bash
   git -C ~/.local/share/atl-gui/atl-src diff HEAD -- <files> > patches/atl-<short-name>.patch
   ```

4. Add one bullet to the list in README.md and, if it is not obvious, a short comment
   at the top of the patch.
5. Check that the patch applies to a clean checkout (CI does this on every push).

## Releases

Maintainer only: bump `VERSION`, add the matching `## X.Y.Z` section at the top of
`CHANGELOG.md`, commit, then tag and push:

```bash
git tag vX.Y.Z && git push origin vX.Y.Z
```

The release workflow checks the tag against `VERSION` and publishes the changelog
section as the release notes.
