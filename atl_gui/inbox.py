"""Takes over packages that a sandboxed app wants to install.

Everything in an inbox was written by that app, so nothing there is trusted:
names, links and contents may be anything. The files are copied out first,
without following links, and only the copies are looked at. Nothing is run.
"""

import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from . import apk, runner

MAX_FILES = 100
MAX_BYTES = 8 << 30
SESSION = re.compile(r"session-[0-9]+\Z")


def folder(package):
    """The inbox of one app, as the sandbox gets to see it."""
    path = runner.data_root() / "inbox" / runner.safe_name(package)
    path.mkdir(parents=True, exist_ok=True)
    return path


def packages():
    """Where accepted packages are kept."""
    return runner.data_root() / "packages"


def clean():
    """Throws away packages that were taken over but never answered."""
    shutil.rmtree(runner.data_root() / "incoming", ignore_errors=True)


def clean_unfinished(package):
    """Removes sessions an earlier run never finished; finished ones stay."""
    with os.scandir(folder(package)) as entries:
        for entry in entries:
            if not SESSION.match(entry.name):
                if entry.is_dir(follow_symlinks=False):
                    shutil.rmtree(entry.path, ignore_errors=True)
                else:
                    os.unlink(entry.path)


def pending(package):
    """Names of the finished sessions waiting in an app's inbox."""
    with os.scandir(folder(package)) as entries:
        return sorted(e.name for e in entries
                      if SESSION.match(e.name) and e.is_dir(follow_symlinks=False))


def _copy(inbox, session, target):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    root = os.open(inbox, flags | os.O_DIRECTORY)
    try:
        source = os.open(session, flags | os.O_DIRECTORY, dir_fd=root)
    finally:
        os.close(root)
    try:
        names = sorted(os.listdir(source))
        if not 0 < len(names) <= MAX_FILES:
            raise apk.ApkError("Unexpected number of files.")
        total = 0
        for index, name in enumerate(names):
            # O_NONBLOCK: opening a pipe must not hang
            with os.fdopen(os.open(name, flags | os.O_NONBLOCK, dir_fd=source), "rb") as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise apk.ApkError("The package contains something that is not a regular file.")
                with open(target / f"{index}.apk", "xb") as out:
                    while block := handle.read(1 << 20):
                        total += len(block)
                        if total > MAX_BYTES:
                            raise apk.ApkError("The package is too large.")
                        out.write(block)
    finally:
        os.close(source)


def _arrange(target):
    """Checks the copied files and gives them the names Android uses."""
    found = {file: apk.inspect_file(file) for file in sorted(target.iterdir())}
    info = apk.combine(list(found.values()))
    if info.problem:
        raise apk.ApkError(info.problem)
    for file, part in found.items():
        name = f"split_{runner.safe_name(part.split)}.apk" if part.split else apk.BASE
        if (target / name).exists():
            raise apk.ApkError("Part names collide.")
        file.rename(target / name)
    return info


def take(package, session):
    """Moves a session out of the inbox; returns (private folder, description)."""
    parent = runner.data_root() / "incoming"
    parent.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(dir=parent))
    try:
        _copy(folder(package), session, target)
        return target, _arrange(target)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(folder(package) / session, ignore_errors=True)


def accept(target, info):
    """Keeps a taken package and returns its final folder."""
    runner.check_owner(info.package, info.signer)
    final = packages() / runner.safe_name(info.package)
    final.parent.mkdir(parents=True, exist_ok=True)
    old = final.with_name(final.name + "~")  # not a possible package name
    shutil.rmtree(old, ignore_errors=True)
    if final.exists():
        final.rename(old)
    Path(target).rename(final)
    shutil.rmtree(old, ignore_errors=True)
    return final


def reject(target):
    shutil.rmtree(target, ignore_errors=True)


def owns(path):
    """Whether [path] is a package folder kept by this module."""
    return Path(path).parent == packages()
