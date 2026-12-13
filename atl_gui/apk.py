"""Reads what can be known about an APK without running it.

A package is either one APK file or a folder with base.apk and split_*.apk, the
way Android keeps an installed app that came in parts.
"""

import functools
import hashlib
import os
import platform
import struct
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import signature

BASE = "base.apk"

# Android ABI names each CPU can execute without instruction translation.
HOST_ABIS = {
    "x86_64": {"x86_64"},
    "aarch64": {"arm64-v8a"},
}

SENSITIVE = {
    "REQUEST_INSTALL_PACKAGES": "wants to install other apps",
    "REQUEST_DELETE_PACKAGES": "wants to delete apps",
    "QUERY_ALL_PACKAGES": "wants to see all installed apps",
    "SYSTEM_ALERT_WINDOW": "wants to draw over other apps",
    "PACKAGE_USAGE_STATS": "wants usage statistics",
    "READ_SMS": "wants to read SMS",
    "READ_CONTACTS": "wants to read contacts",
    "RECORD_AUDIO": "wants to record audio",
    "CAMERA": "wants to use the camera",
    "ACCESS_FINE_LOCATION": "wants the precise location",
}

# Package names of app stores that download sites often hand out in place of
# the app that was asked for.
STORES = {"cm.aptoide.pt": "Aptoide", "com.apkpure.aegon": "APKPure",
          "com.uptodown": "Uptodown"}

# Application classes that Google Play's copy protection puts in front of an app.
PLAY_PROTECTION = "com.pairip."


class ApkError(Exception):
    pass


@dataclass
class ApkInfo:
    package: str
    version: str
    sha256: str
    size: int
    abis: list = field(default_factory=list)
    permissions: list = field(default_factory=list)
    version_code: int = 0
    split: str = ""  # name of the part, empty for a main package
    signer: str | None = None  # certificate SHA-256, None if it was not checked
    problem: str = ""  # why the signature was rejected
    parts: int = 1
    application: str = ""  # class that starts first

    def needs_container(self, machine=None):
        """True when only the 32-bit x86 libraries can run here (x86_64 host)."""
        machine = machine or platform.machine()
        return (machine == "x86_64" and "x86" in self.abis
                and "x86_64" not in self.abis)

    def warnings(self, machine=None):
        out = []
        if self.problem:
            out.append(self.problem)
        if self.package in STORES:
            out.append(f"This file is an app store ({STORES[self.package]}), "
                       "not necessarily the app you were looking for.")
        if self.application.startswith(PLAY_PROTECTION):
            out.append("It has Google Play copy protection: it does not run without Google Play.")
        machine = machine or platform.machine()
        usable = HOST_ABIS.get(machine, set())
        if self.abis and not usable.intersection(self.abis):
            if self.needs_container(machine):
                out.append("It only has 32-bit x86 libraries: run it in the "
                           "32-bit container.")
            else:
                out.append(f"Does not run on this computer ({machine}): it only has "
                           f"{', '.join(self.abis)} libraries.")
        for name in self.permissions:
            short = name.rsplit(".", 1)[-1]
            if short in SENSITIVE:
                out.append(f"Permission: {SENSITIVE[short]}.")
        return out


def _strings(chunk, header_size):
    count, _, flags, start, _ = struct.unpack_from("<IIIII", chunk, 8)
    out = []
    for offset in struct.unpack_from(f"<{count}I", chunk, header_size):
        pos = start + offset
        if flags & 0x100:  # UTF-8: character length, then byte length
            pos += 2 if chunk[pos] & 0x80 else 1
            length = chunk[pos]
            pos += 1
            if length & 0x80:
                length = ((length & 0x7F) << 8) | chunk[pos]
                pos += 1
            out.append(chunk[pos:pos + length].decode("utf-8", "replace"))
        else:
            length = struct.unpack_from("<H", chunk, pos)[0]
            pos += 2
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) | struct.unpack_from("<H", chunk, pos)[0]
                pos += 2
            out.append(chunk[pos:pos + length * 2].decode("utf-16le", "replace"))
    return out


def parse_manifest(data):
    """The <manifest> attributes, application class and permissions."""
    strings, root, application, permissions = [], {}, "", []
    pos = 8
    while pos + 8 <= len(data):
        kind, header, size = struct.unpack_from("<HHI", data, pos)
        if size < 8:
            raise ApkError("The manifest is damaged.")
        if kind == 0x0001:
            strings = _strings(data[pos:pos + size], header)
        elif kind == 0x0102:
            base = pos + header
            _, name, start, each, count = struct.unpack_from("<IIHHH", data, base)
            attrs = {}
            for i in range(count):
                _, key, _, _, _, value_type, value = struct.unpack_from(
                    "<IIIHBBI", data, base + start + i * each)
                attrs[strings[key]] = strings[value] if value_type == 3 else value
            tag = strings[name]
            if tag == "manifest":
                root = attrs
            elif tag == "application":
                application = str(attrs.get("name", ""))
            elif tag == "uses-permission" and "name" in attrs:
                permissions.append(str(attrs["name"]))
        pos += size
    if not root.get("package"):
        raise ApkError("The package name could not be read.")
    return root, application, sorted(set(permissions))


def inspect_file(path):
    """One APK file; a part of a package is accepted, too."""
    try:
        status = os.stat(path)
        # Hashing a large package takes a moment, so remember the result.
        return _inspect_file(os.fspath(path), status.st_mtime_ns, status.st_size)
    except OSError as error:
        raise ApkError(f"Could not open the file: {error}") from error


@functools.lru_cache(maxsize=64)
def _inspect_file(path, _changed, _size):
    digest, size = hashlib.sha256(), 0
    try:
        with open(path, "rb") as handle:
            while block := handle.read(1 << 20):
                digest.update(block)
                size += len(block)
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if "AndroidManifest.xml" not in names:
                if any(n.endswith(".apk") for n in names):
                    raise ApkError("Split package (XAPK/APKS). Not supported.")
                raise ApkError("This is not an APK.")
            if archive.getinfo("AndroidManifest.xml").file_size > 8 << 20:
                raise ApkError("The manifest is unexpectedly large.")
            root, application, permissions = parse_manifest(
                archive.read("AndroidManifest.xml"))
    except (OSError, zipfile.BadZipFile) as error:
        raise ApkError(f"Could not open the file: {error}") from error
    except (struct.error, IndexError, KeyError) as error:
        raise ApkError("The manifest is damaged.") from error
    abis = sorted({n.split("/")[1] for n in names
                   if n.startswith("lib/") and n.endswith(".so") and n.count("/") >= 2})
    code = root.get("versionCode", 0)
    info = ApkInfo(str(root["package"]), str(root.get("versionName", "")),
                   digest.hexdigest(), size, abis, permissions,
                   code if isinstance(code, int) else 0, str(root.get("split", "")),
                   application=application)
    try:
        info.signer = signature.signer(path)
    except signature.SignatureError as error:
        info.problem = f"Invalid signature, the file may have been changed: {error}"
    return info


def combine(infos):
    """One description for the parts of a package; refuses parts that do not match."""
    main = [info for info in infos if not info.split]
    if len(main) != 1:
        raise ApkError("Exactly one main package was expected.")
    main = main[0]
    names = [info.split for info in infos]
    if len(set(names)) != len(names):
        raise ApkError("The same part appears more than once.")
    for info in infos:
        if (info.package, info.version_code) != (main.package, main.version_code):
            raise ApkError("The parts do not belong to the same version of the same app.")
        if info.signer != main.signer:
            raise ApkError("The parts were not signed with the same key.")
    return replace(
        main, size=sum(info.size for info in infos), parts=len(infos),
        abis=sorted({abi for info in infos for abi in info.abis}),
        permissions=sorted({name for info in infos for name in info.permissions}),
        problem=next((info.problem for info in infos if info.problem), ""))


def package_files(path):
    """The APK files [path] stands for, main one first."""
    path = Path(path)
    if not path.is_dir():
        return [path]
    return [path / BASE, *sorted(path.glob("split_*.apk"))]


def inspect(path):
    """A whole package: one APK file or a package folder."""
    if Path(path).is_dir():
        return combine([inspect_file(file) for file in package_files(path)])
    info = inspect_file(path)
    if info.split:
        raise ApkError("This is only a part, not the main package.")
    return info
