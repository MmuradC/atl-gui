import datetime
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from atl_launcher import apk, inbox, runner, signature

if signature.x509 is not None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

signed_only = unittest.skipUnless(signature.x509, "needs cryptography")


def manifest(package, permissions=(), split=None, application=None):
    """A minimal binary AndroidManifest.xml with UTF-16 strings."""
    elements = [("manifest", {"package": package, "versionName": "1.2"})]
    if split:
        elements[0][1]["split"] = split
    if application:
        elements.append(("application", {"name": application}))
    elements += [("uses-permission", {"name": name}) for name in permissions]
    strings = list(dict.fromkeys(
        text for tag, attrs in elements for text in (tag, *attrs, *attrs.values())))
    blobs, offsets = b"", []
    for text in strings:
        offsets.append(len(blobs))
        blobs += struct.pack("<H", len(text)) + text.encode("utf-16le") + b"\0\0"
    blobs += b"\0" * (-len(blobs) % 4)
    start = 28 + 4 * len(strings)
    chunks = struct.pack("<HHIIIIII", 1, 28, start + len(blobs), len(strings), 0, 0,
                         start, 0)
    chunks += struct.pack(f"<{len(strings)}I", *offsets) + blobs
    for tag, attrs in elements:
        body = struct.pack("<IIHHHHHH", 0xFFFFFFFF, strings.index(tag), 20, 20,
                           len(attrs), 0, 0, 0)
        for key, value in attrs.items():
            value = strings.index(value)
            body += struct.pack("<IIIHBBI", 0xFFFFFFFF, strings.index(key), value,
                                8, 0, 3, value)
        chunks += struct.pack("<HHIII", 0x102, 16, 16 + len(body), 1, 0xFFFFFFFF) + body
    return struct.pack("<HHI", 3, 8, 8 + len(chunks)) + chunks


def make_apk(path, package="com.example.app", libs=(), permissions=(), split=None,
             application=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml",
                         manifest(package, permissions, split, application))
        for abi in libs:
            archive.writestr(f"lib/{abi}/libx.so", b"")
    return path


def new_key():
    """A private key and a certificate for it."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test")])
    now = datetime.datetime(2026, 1, 1)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                   .public_key(key.public_key()).serial_number(1).not_valid_before(now)
                   .not_valid_after(now + datetime.timedelta(days=1))
                   .sign(key, hashes.SHA256()))
    return key, certificate.public_bytes(Encoding.DER)


def sign(path, identity):
    """Adds an APK Signature Scheme v2 block; returns the certificate's digest."""
    def lp(data):
        return struct.pack("<I", len(data)) + data

    key, certificate = identity
    data = path.read_bytes()
    end = data.rfind(b"PK\x05\x06")
    directory = struct.unpack_from("<I", data, end + 16)[0]
    digests = [hashlib.sha256(b"\xa5" + struct.pack("<I", len(part)) + part).digest()
               for part in (data[:directory], data[directory:end], data[end:])]
    digest = hashlib.sha256(b"\x5a" + struct.pack("<I", 3) + b"".join(digests)).digest()
    signed = lp(lp(struct.pack("<I", 0x0201) + lp(digest))) + lp(lp(certificate)) + lp(b"")
    proof = key.sign(signed, ec.ECDSA(hashes.SHA256()))
    public = key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    signer = lp(signed) + lp(lp(struct.pack("<I", 0x0201) + lp(proof))) + lp(public)
    value = lp(lp(signer))
    pair = struct.pack("<QI", 4 + len(value), signature.V2) + value
    size = len(pair) + 24
    block = (struct.pack("<Q", size) + pair + struct.pack("<Q", size)
             + b"APK Sig Block 42")
    record = bytearray(data[end:])
    struct.pack_into("<I", record, 16, directory + len(block))
    path.write_bytes(data[:directory] + block + data[directory:end] + record)
    return hashlib.sha256(certificate).hexdigest()


class DataTest(unittest.TestCase):
    """Gives each test its own empty folder and launcher data."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        old = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "data")
        self.addCleanup(lambda: os.environ.pop("XDG_DATA_HOME") if old is None
                        else os.environ.update(XDG_DATA_HOME=old))


class ApkTest(DataTest):
    def make(self, *args, **kwargs):
        return make_apk(self.tmp / "a.apk", *args, **kwargs)

    def test_reads_identity(self):
        info = apk.inspect(self.make(permissions=["android.permission.INTERNET"]))
        self.assertEqual((info.package, info.version), ("com.example.app", "1.2"))
        self.assertEqual(info.permissions, ["android.permission.INTERNET"])
        self.assertEqual(info.warnings("x86_64"), [])
        self.assertIsNone(info.signer)

    def test_warns_about_stores_arm_only_and_permissions(self):
        info = apk.inspect(self.make(
            "cm.aptoide.pt", ["arm64-v8a"],
            ["android.permission.REQUEST_INSTALL_PACKAGES"]))
        self.assertEqual(len(info.warnings("x86_64")), 3)
        self.assertEqual(len(info.warnings("aarch64")), 2)

    def test_x86_only_apps_use_the_container(self):
        info = apk.inspect(self.make("p.q", ["armeabi-v7a", "x86"]))
        self.assertTrue(info.needs_container("x86_64"))
        self.assertFalse(info.needs_container("aarch64"))
        self.assertIn("32-bit container", "".join(info.warnings("x86_64")))

    def test_warns_about_play_protection(self):
        info = apk.inspect(self.make(application="com.pairip.application.Application"))
        self.assertIn("Google Play", "".join(info.warnings("x86_64")))
        info = apk.inspect(make_apk(self.tmp / "b.apk", application="com.example.App"))
        self.assertEqual(info.warnings("x86_64"), [])

    def test_rejects_other_files(self):
        path = self.tmp / "no.apk"
        path.write_bytes(b"hello")
        with self.assertRaises(apk.ApkError):
            apk.inspect(path)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("base.apk", b"")
        with self.assertRaisesRegex(apk.ApkError, "Split package"):
            apk.inspect(path)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"\0" * 40)
        with self.assertRaises(apk.ApkError):
            apk.inspect(path)
        with self.assertRaises(apk.ApkError):
            apk.inspect(self.tmp / "missing.apk")

    def test_a_single_part_is_not_a_package(self):
        with self.assertRaisesRegex(apk.ApkError, "only a part"):
            apk.inspect(self.make(split="config.en"))

    def test_package_folder(self):
        folder = self.tmp / "pkg"
        folder.mkdir()
        make_apk(folder / "base.apk")
        make_apk(folder / "split_x.apk", libs=["x86_64"], split="config.x86_64")
        info = apk.inspect(folder)
        self.assertEqual((info.parts, info.abis), (2, ["x86_64"]))
        make_apk(folder / "split_y.apk", "com.example.other", split="config.en")
        with self.assertRaisesRegex(apk.ApkError, "same app"):
            apk.inspect(folder)

    @signed_only
    def test_signature(self):
        path, key = self.make(), new_key()
        certificate = sign(path, key)
        info = apk.inspect(path)
        self.assertEqual((info.signer, info.problem), (certificate, ""))
        # a change the checksums inside the ZIP do not cover (a time stamp)
        data = bytearray(path.read_bytes())
        data[10] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(signature.SignatureError, "changed after"):
            signature.signer(path)

    @signed_only
    def test_parts_must_share_a_key(self):
        folder, key = self.tmp / "pkg", new_key()
        folder.mkdir()
        sign(make_apk(folder / "base.apk"), key)
        sign(make_apk(folder / "split_a.apk", split="a"), key)
        self.assertEqual(apk.inspect(folder).parts, 2)
        sign(make_apk(folder / "split_b.apk", split="b"), new_key())
        with self.assertRaisesRegex(apk.ApkError, "same key"):
            apk.inspect(folder)


class InboxTest(DataTest):
    def session(self, name="session-7"):
        folder = inbox.folder("cm.store") / name
        folder.mkdir()
        return folder

    def test_takes_and_keeps_a_package(self):
        folder = self.session()
        make_apk(folder / "0123.apk", split="config.x86_64", libs=["x86_64"])
        make_apk(folder / "4567.apk")
        self.assertEqual(inbox.pending("cm.store"), ["session-7"])
        target, info = inbox.take("cm.store", "session-7")
        self.assertEqual(inbox.pending("cm.store"), [])
        final = inbox.accept(target, info)
        self.assertEqual(sorted(p.name for p in final.iterdir()),
                         ["base.apk", "split_config.x86_64.apk"])
        self.assertTrue(inbox.owns(final))
        self.assertEqual(apk.package_files(final)[0].name, "base.apk")

    def test_only_finished_sessions_count(self):
        self.session("session-1.part")
        self.session("..session-2")
        os.symlink("/etc", inbox.folder("cm.store") / "session-3")
        self.assertEqual(inbox.pending("cm.store"), [])
        inbox.clean_unfinished("cm.store")
        self.assertTrue(Path("/etc/passwd").exists())
        self.assertFalse((inbox.folder("cm.store") / "session-1.part").exists())

    def test_links_pipes_and_extras_are_refused(self):
        secret = make_apk(self.tmp / "secret.apk")

        def link(folder):
            os.symlink(secret, folder / "base.apk")

        def pipe(folder):
            os.mkfifo(folder / "base.apk")

        def directory(folder):
            (folder / "base.apk").mkdir()

        def two_mains(folder):
            make_apk(folder / "a.apk")
            make_apk(folder / "b.apk")

        def mixed(folder):
            make_apk(folder / "a.apk")
            make_apk(folder / "b.apk", "com.example.other", split="x")

        def junk(folder):
            (folder / "a.apk").write_bytes(b"hello")

        for build in (link, pipe, directory, two_mains, mixed, junk, lambda _f: None):
            with self.subTest(build=build.__name__):
                build(self.session())
                with self.assertRaises((apk.ApkError, OSError)):
                    inbox.take("cm.store", "session-7")
                self.assertEqual(inbox.pending("cm.store"), [])
                self.assertEqual(list((runner.data_root() / "incoming").iterdir()), [])
        self.assertTrue(secret.exists())

    def test_session_cannot_be_a_link_to_elsewhere(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        make_apk(outside / "base.apk")
        os.symlink(outside, inbox.folder("cm.store") / "session-9")
        with self.assertRaises(OSError):
            inbox.take("cm.store", "session-9")
        self.assertTrue((outside / "base.apk").exists())

    @signed_only
    def test_rejects_a_tampered_package(self):
        path = make_apk(self.session() / "a.apk")
        sign(path, new_key())
        data = bytearray(path.read_bytes())
        data[10] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(apk.ApkError, "Invalid signature"):
            inbox.take("cm.store", "session-7")

    @signed_only
    def test_an_update_needs_the_same_key(self):
        key = new_key()
        sign(make_apk(self.session() / "a.apk"), key)
        final = inbox.accept(*inbox.take("cm.store", "session-7"))
        sign(make_apk(self.session() / "a.apk"), new_key())
        target, info = inbox.take("cm.store", "session-7")
        with self.assertRaisesRegex(RuntimeError, "different signature"):
            inbox.accept(target, info)
        self.assertTrue((final / "base.apk").exists())
        sign(make_apk(self.session() / "a.apk"), key)
        self.assertEqual(inbox.accept(*inbox.take("cm.store", "session-7")), final)


class RunnerTest(DataTest):
    def setUp(self):
        super().setUp()
        self.apk = self.tmp / "a.apk"
        self.apk.write_bytes(b"x")

    def test_plain_command(self):
        command = runner.build(self.apk, "p", sandbox=False, width=400, height=0)
        self.assertEqual(command, [runner.ATL, "-w", "400", str(self.apk.resolve())])

    def test_package_folder_command(self):
        folder = self.tmp / "pkg"
        folder.mkdir()
        for name in ("split_b.apk", "base.apk", "split_a.apk"):
            (folder / name).write_bytes(b"x")
        command = runner.build(folder, "p", sandbox=False)
        self.assertEqual([Path(c).name for c in command[1:]],
                         ["base.apk", "split_a.apk", "split_b.apk"])
        command = runner.build(folder, "p")
        self.assertEqual(command[-3:], [f"{runner.SANDBOX_APP}/{name}" for name in (
            "base.apk", "split_a.apk", "split_b.apk")])

    def test_suggests_a_newer_sdk_for_the_lifecycle_crash(self):
        log = "x is attempting to register while current state is RESUMED. y"
        self.assertEqual(runner.suggested_sdk(log, 0), 30)
        missing = "java.lang.NoSuchMethodError: No virtual method getAttributionSource()"
        self.assertEqual(runner.suggested_sdk(missing, 33), 30)
        self.assertIsNone(runner.suggested_sdk(missing, 30))
        self.assertIsNone(runner.suggested_sdk(log, 30))
        self.assertIsNone(runner.suggested_sdk("other crash", 0))

    def test_patched_build_runs_from_its_folder(self):
        command = runner.build(self.apk, "p", sandbox=False, build_dir="/b")
        self.assertEqual(command[:3], ["env", "-C", "/b"])
        self.assertIn("RUN_FROM_BUILDDIR=1", command)
        self.assertEqual(command[-1], str(self.apk.resolve()))

    def test_container_command(self):
        command = runner.container_command(self.apk, "com.x.y", width=800,
                                           env={"XDG_RUNTIME_DIR": "/run/u", "WAYLAND_DISPLAY": "w"})
        self.assertEqual(command[:2], ["podman", "run"])
        self.assertIn("none", command)  # no network by default
        self.assertIn("/run/u/w:/run/host/wayland-0", command)
        tail = command[command.index(runner.IMAGE):]
        self.assertEqual(tail, [runner.IMAGE, runner.ATL, "-w", "800", "-X", "-Xint",
                                f"{runner.CONTAINER_APP}/base.apk"])
        self.assertTrue((runner.data_root() / "container-data" / "com.x.y").is_dir())
        self.assertNotIn("none", runner.container_command(
            self.apk, "p", network=True, env={}))

    def test_diagnose(self):
        self.assertIn("Play services", runner.diagnose("x com.google.android.gms y"))
        self.assertIsNone(runner.diagnose("fine"))

    def test_sdk_option(self):
        command = runner.build(self.apk, "p", sandbox=False, sdk=33)
        self.assertEqual(command[1], "--sdk-int=33")

    def test_sandbox_apk_path_is_long_enough_for_art(self):
        self.assertGreaterEqual(len(f"{runner.SANDBOX_APP}/{apk.BASE}"), 24)

    def test_package_name_cannot_escape_its_folder(self):
        for name in ("../../x", "..", "a/b"):
            self.assertEqual(runner.app_home(name).parent, runner.data_root() / "homes")
            self.assertEqual(inbox.folder(name).parent, runner.data_root() / "inbox")

    def test_installing_is_off_unless_asked_for(self):
        self.assertNotIn("ATL_PACKAGE_STAGING_DIR", runner.build(self.apk, "p"))
        command = runner.build(self.apk, "p", inbox="/x")
        self.assertEqual(command[command.index("ATL_PACKAGE_STAGING_DIR") + 1],
                         runner.SANDBOX_INBOX)

    def test_a_package_name_stays_with_its_key(self):
        runner.check_owner("p", "key1")
        runner.check_owner("p", "key1")
        runner.check_owner("q", None)
        for package, key in (("p", "key2"), ("p", None), ("q", "key1")):
            with self.assertRaises(RuntimeError):
                runner.check_owner(package, key)

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap not installed")
    def test_sandbox_hides_the_real_home(self):
        box = inbox.folder("p")
        probe = ["sh", "-c", f'test ! -e "{Path.home()}/Documents" && '
                             f'test -r {runner.SANDBOX_APP}/base.apk && '
                             'test -d "$ANDROID_APP_DATA_DIR" && '
                             'echo "$HOME" && touch "$HOME/ok" && '
                             'touch "$ATL_PACKAGE_STAGING_DIR/here"']
        command = runner.sandbox_command([self.apk], "p", probe, network=False, inbox=box)
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "/home/app")
        self.assertTrue((runner.app_home("p") / "ok").exists())
        self.assertTrue((box / "here").exists())

    @unittest.skipUnless(shutil.which("bwrap") and shutil.which(runner.ATL),
                         "needs bwrap and ATL")
    def test_layer_starts_inside_the_sandbox(self):
        command = runner.sandbox_command([self.apk], "p", [runner.ATL, "--help"])
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertIn("launch-activity", result.stdout, result.stderr)


if __name__ == "__main__":
    unittest.main()
