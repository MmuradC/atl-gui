"""Builds the command that starts an APK, optionally inside a bubblewrap sandbox."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import apk

ATL = "android-translation-layer"
# Where the package appears inside the sandbox. ART aborts (std::out_of_range)
# on a very short path such as /tmp/app.apk, so keep this one long.
SANDBOX_APP = "/tmp/atl-launcher-app"
# Where a patched build is seen inside the sandbox.
SANDBOX_BUILD = "/tmp/atl-build"
# Where an app that may install others leaves their files (see inbox.py).
SANDBOX_INBOX = "/tmp/atl-inbox"


# The podman image that holds a 32-bit ATL (see container32/).
IMAGE = "localhost/atl32"
CONTAINER_APP = "/tmp/atl-launcher-app"


def data_root():
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(base) / "atl-launcher"


def patched_build():
    """The folder of the locally built, patched ATL, or None (see build-atl.sh)."""
    build = (data_root() / "atl-run" / "current").resolve()
    return build if (build / ATL).is_file() else None


def from_build_dir(command, folder):
    """Rewrites an ATL [command] to run the binary inside [folder] instead."""
    return ["env", "-C", str(folder), "RUN_FROM_BUILDDIR=1", "LD_LIBRARY_PATH=.",
            "./" + ATL] + command[1:]


def safe_name(name):
    """[name] as a single, harmless file name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name).lstrip(".") or "unknown"


def app_home(package):
    """The private home folder a sandboxed app sees."""
    return data_root() / "homes" / safe_name(package)


def check_owner(package, signer):
    """Refuses a package name that was used before with another signature.

    The private folder belongs to whoever signed the app it was made for.
    Android has the same rule for updates.
    """
    path = data_root() / "signers.json"
    try:
        known = json.loads(path.read_text())
    except (OSError, ValueError):
        known = {}
    if package in known:
        if known[package] != signer:
            raise RuntimeError(f"{package} was used before with a different signature.")
        return
    known[package] = signer
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(known, indent=2))
    temp.replace(path)


def suggested_sdk(log, current):
    """The SDK version to retry with, when the log shows a crash it avoids.

    Only for the unpatched ATL. Below 29, androidx tracks the screen with a
    hidden fragment, which ATL marks as resumed while the activity is still
    being created. From 31 on, apps call Context.getAttributionSource, which
    ATL does not have, so 30 is the version that avoids both.
    """
    if current < 29 and "attempting to register while current state is RESUMED" in log:
        return 30
    if current > 30 and "NoSuchMethodError" in log and "getAttributionSource" in log:
        return 30
    return None


def atl_command(files, width=None, height=None, sdk=None):
    command = [ATL]
    if width:
        command += ["-w", str(int(width))]
    if height:
        command += ["-h", str(int(height))]
    if sdk:
        command += [f"--sdk-int={int(sdk)}"]
    return command + [str(file) for file in files]


def _root_links():
    """Recreates the host's /bin, /lib, /lib64 and /sbin links (they differ between distros)."""
    args = []
    for name in ("bin", "lib", "lib64", "sbin"):
        path = Path("/") / name
        if path.is_symlink():
            args += ["--symlink", os.readlink(path), str(path)]
    return args


def sandbox_command(files, package, command, network=True, env=None,
                    build_dir=None, inbox=None):
    """Wraps [command] so it sees the system, its own home and its package only."""
    env = os.environ if env is None else env
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("bubblewrap (bwrap) is not installed.")
    home = app_home(package)
    # ATL creates only the last folder of its data path, so make all of it here.
    data = ".local/share/android_translation_layer"
    (home / data).mkdir(parents=True, exist_ok=True)
    runtime = env.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")

    args = [bwrap, "--die-with-parent", "--unshare-all", "--new-session", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc",
            *_root_links(),
            "--proc", "/proc", "--dev", "/dev",
            "--dev-bind-try", "/dev/dri", "/dev/dri",
            "--ro-bind-try", "/sys", "/sys",
            "--ro-bind-try", "/opt", "/opt",
            "--tmpfs", "/tmp", "--tmpfs", runtime,
            "--bind", str(home), "/home/app",
            "--setenv", "HOME", "/home/app",
            "--setenv", "ANDROID_APP_DATA_DIR", f"/home/app/{data}",
            "--setenv", "XDG_RUNTIME_DIR", runtime,
            "--setenv", "PATH", "/usr/bin",
            "--chdir", "/home/app"]
    inside = {}
    for index, file in enumerate(files):
        # the first one keeps its name: ATL names the data folder after it
        name = apk.BASE if index == 0 else safe_name(Path(file).name)
        inside[str(file)] = f"{SANDBOX_APP}/{name}"
        args += ["--ro-bind", str(file), inside[str(file)]]
    if network:
        args += ["--share-net", "--ro-bind-try", "/run/systemd/resolve",
                 "/run/systemd/resolve"]
    for socket in (env.get("WAYLAND_DISPLAY", "wayland-0"), "pipewire-0", "pulse"):
        path = socket if socket.startswith("/") else f"{runtime}/{socket}"
        args += ["--ro-bind-try", path, path]
    for key in ("WAYLAND_DISPLAY", "LANG", "XDG_SESSION_TYPE"):
        if env.get(key):
            args += ["--setenv", key, env[key]]
    if inbox:
        args += ["--bind", str(inbox), SANDBOX_INBOX,
                 "--setenv", "ATL_PACKAGE_STAGING_DIR", SANDBOX_INBOX]
    command = [inside.get(part, part) for part in command]
    if build_dir:
        args += ["--ro-bind", str(build_dir), SANDBOX_BUILD]
        command = from_build_dir(command, SANDBOX_BUILD)
    return args + ["--"] + command


def build(path, package, sandbox=True, network=True, width=None, height=None,
          sdk=None, build_dir=None, inbox=None):
    files = [file.resolve() for file in apk.package_files(path)]
    command = atl_command(files, width, height, sdk)
    if not sandbox:
        return from_build_dir(command, build_dir) if build_dir else command
    return sandbox_command(files, package, command, network, build_dir=build_dir,
                           inbox=inbox)


def container_problem():
    """Why the 32-bit container cannot be used, or None when it can."""
    podman = shutil.which("podman")
    if not podman:
        return "podman is not installed."
    try:
        result = subprocess.run([podman, "image", "exists", IMAGE], timeout=10,
                                capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError) as error:
        return f"podman did not start: {error}"
    if result.returncode == 0:
        return None
    error = result.stderr.strip()
    if "overlay" in error:
        return ("podman cannot use overlayfs. After a kernel update, restart the "
                "computer.")
    if error:
        return error.splitlines()[0]
    return f"The {IMAGE} image is missing (see container32/)."


def container_ready():
    """Whether podman and the 32-bit image are there."""
    return container_problem() is None


def container_name(package):
    return "atl-launcher-" + safe_name(package)


def container_command(path, package, network=False, width=None, height=None,
                      env=None):
    """Runs the package in the 32-bit podman container (own save folder per package)."""
    env = os.environ if env is None else env
    files = [file.resolve() for file in apk.package_files(path)]
    runtime = env.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    display = env.get("WAYLAND_DISPLAY", "wayland-0")
    saves = data_root() / "container-data" / safe_name(package)
    saves.mkdir(parents=True, exist_ok=True)
    args = ["podman", "run", "--rm", "--replace", "--name", container_name(package),
            "--platform", "linux/386"]
    args += [] if network else ["--network", "none"]
    args += ["--device", "/dev/dri/renderD128",
             "-v", f"{runtime}/{display}:/run/host/wayland-0",
             "-v", f"{runtime}/pulse/native:/run/host/pulse",
             "-v", f"{saves}:/root/.local/share/android_translation_layer",
             "-e", "XDG_RUNTIME_DIR=/run/host", "-e", "WAYLAND_DISPLAY=wayland-0",
             "-e", "GDK_BACKEND=wayland", "-e", "PULSE_SERVER=unix:/run/host/pulse",
             "-e", "ATL_DISABLE_WINDOW_DECORATIONS=1"]
    inside = []
    for index, file in enumerate(files):
        # the first one keeps one fixed name: ATL names the data folder after it
        name = apk.BASE if index == 0 else safe_name(file.name)
        target = f"{CONTAINER_APP}/{name}"
        args += ["-v", f"{file}:{target}:ro"]
        inside.append(target)
    command = [ATL]
    if width:
        command += ["-w", str(int(width))]
    if height:
        command += ["-h", str(int(height))]
    # ART needs -Xint on 32-bit
    return args + [IMAGE] + command + ["-X", "-Xint"] + inside


def stop_container(package):
    subprocess.run(["podman", "kill", container_name(package)],
                   capture_output=True, timeout=20, check=False)


def diagnose(log):
    """A short hint for a common failure in the app's output, or None."""
    checks = (
        ("UnsatisfiedLinkError", "A native library is missing or built for another "
         "CPU. Try the 32-bit container if the app has x86 libraries."),
        ("com.google.android.gms", "The app needs Google Play services, which ATL "
         "does not have."),
        ("NoSuchMethodError", "The app uses an Android API that ATL does not have yet."),
        ("ClassNotFoundException", "The app uses an Android class that ATL does not "
         "have yet."),
    )
    for needle, hint in checks:
        if needle in log:
            return hint
    return None
