"""Checks who signed an APK (Signature Scheme v2 and v3) without running it."""

import hashlib
import mmap
import struct

try:
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    from cryptography.hazmat.primitives.serialization import (
        Encoding, PublicFormat, load_der_public_key)
except ImportError:  # optional; signatures are then reported as unchecked
    x509 = None

V2, V3 = 0x7109871A, 0xF05368C0
CHUNK = 1 << 20
# signature algorithm -> (key kind, hash, PSS salt length)
ALGORITHMS = {
    0x0101: ("pss", "sha256", 32), 0x0102: ("pss", "sha512", 64),
    0x0103: ("rsa", "sha256", 0), 0x0104: ("rsa", "sha512", 0),
    0x0201: ("ec", "sha256", 0), 0x0202: ("ec", "sha512", 0),
}


class SignatureError(Exception):
    pass


def _part(data, pos=0):
    """One length-prefixed part and the position after it."""
    size = struct.unpack_from("<I", data, pos)[0]
    part = data[pos + 4:pos + 4 + size]
    if len(part) != size:
        raise SignatureError("The signature block is damaged.")
    return part, pos + 4 + size


def _parts(data):
    out, pos = [], 0
    while pos < len(data):
        part, pos = _part(data, pos)
        out.append(part)
    return out


def _layout(data):
    """(signing block start, its entries, central directory, end record)."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if end < 0:
        raise SignatureError("ZIP end not found.")
    directory = struct.unpack_from("<I", data, end + 16)[0]
    if directory < 32 or data[directory - 16:directory] != b"APK Sig Block 42":
        return None
    size = struct.unpack_from("<Q", data, directory - 24)[0]
    start = directory - size - 8
    if start < 0 or struct.unpack_from("<Q", data, start)[0] != size:
        raise SignatureError("The signature block is damaged.")
    entries, pos = {}, start + 8
    while pos < directory - 24:
        length, ident = struct.unpack_from("<QI", data, pos)
        if length < 4:
            raise SignatureError("The signature block is damaged.")
        entries[ident] = data[pos + 12:pos + 8 + length]
        pos += 8 + length
    return start, entries, directory, end


def _content_digest(data, name, start, directory, end):
    """The digest over everything except the signing block itself."""
    record = bytearray(data[end:])
    struct.pack_into("<I", record, 16, start)
    digests = []
    for low, high in ((0, start), (directory, end)):
        for pos in range(low, high, CHUNK):
            part = data[pos:min(pos + CHUNK, high)]
            digests.append(hashlib.new(
                name, b"\xa5" + struct.pack("<I", len(part)) + part).digest())
    digests.append(hashlib.new(
        name, b"\xa5" + struct.pack("<I", len(record)) + bytes(record)).digest())
    return hashlib.new(
        name, b"\x5a" + struct.pack("<I", len(digests)) + b"".join(digests)).digest()


def _check(key_bytes, algorithm, signature, message):
    kind, name, salt = ALGORITHMS[algorithm]
    digest = hashes.SHA256() if name == "sha256" else hashes.SHA512()
    key = load_der_public_key(key_bytes)
    if kind == "rsa":
        key.verify(signature, message, padding.PKCS1v15(), digest)
    elif kind == "pss":
        key.verify(signature, message, padding.PSS(padding.MGF1(digest), salt), digest)
    else:
        key.verify(signature, message, ec.ECDSA(digest))


def _signer(data, scheme, block, layout):
    """Verifies one signer and returns its certificate."""
    signed, pos = _part(block)
    if scheme == V3:
        pos += 8  # the SDK versions this signer is for
    signatures, pos = _part(block, pos)
    key, pos = _part(block, pos)
    known = [s for s in _parts(signatures)
             if struct.unpack_from("<I", s)[0] in ALGORITHMS]
    if not known:
        raise SignatureError("Unknown signature type.")
    for signature in known:
        _check(key, struct.unpack_from("<I", signature)[0],
               _part(signature, 4)[0], signed)
    digests, pos = _part(signed)
    certificate = _parts(_part(signed, pos)[0])[0]
    if x509.load_der_x509_certificate(certificate).public_key().public_bytes(
            Encoding.DER, PublicFormat.SubjectPublicKeyInfo) != key:
        raise SignatureError("The certificate does not match the signature.")
    start, _, directory, end = layout
    checked = False
    for digest in _parts(digests):
        algorithm = struct.unpack_from("<I", digest)[0]
        if algorithm in ALGORITHMS:
            if _part(digest, 4)[0] != _content_digest(
                    data, ALGORITHMS[algorithm][1], start, directory, end):
                raise SignatureError("The file was changed after it was signed.")
            checked = True
    if not checked:
        raise SignatureError("Unknown content digest.")
    return certificate


def signer(path):
    """SHA-256 of the signing certificate, after checking signature and content.

    None means "could not be checked": no v2/v3 signature, or the optional
    `cryptography` package is missing. Raises SignatureError if it is wrong.
    """
    if x509 is None:
        return None
    try:
        with open(path, "rb") as handle, mmap.mmap(
                handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            layout = _layout(data)
            if layout is None:
                return None
            scheme = V3 if V3 in layout[1] else V2
            if scheme not in layout[1]:
                return None
            certificates = [_signer(data, scheme, block, layout)
                            for block in _parts(_part(layout[1][scheme])[0])]
    except InvalidSignature as error:
        raise SignatureError("Invalid signature.") from error
    except (ValueError, struct.error, IndexError) as error:
        raise SignatureError("The signature block is damaged.") from error
    if not certificates:
        raise SignatureError("The signature block is empty.")
    return hashlib.sha256(certificates[0]).hexdigest()
