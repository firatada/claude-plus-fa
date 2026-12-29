# The maintainer's release signing keys, and the signature tools/release.py attaches to every release.
#
# Not shipped (the release zip holds no tools/). The verifier every copy runs is agent-panel-update.py
# (check_signature()); this file makes the keys and the signatures it checks.
#   python tools/signing.py new                  makes each missing key (release, spare); prints only public keys
#   python tools/signing.py status               where the keys are, whether they open, whether the code trusts them
#   python tools/signing.py backup release|spare <file>   a copy under a passphrase you type (to keep off this PC)
#   python tools/signing.py restore release|spare <file>  that copy back on this PC, protected for this Windows user
#
# The scheme: ECDSA on the NIST P-256 curve with SHA-256 (FIPS 186-5), made and used by Windows' own CNG (bcrypt.dll)
# through ctypes; nothing home-made, no package to install. A private key is the 96 bytes X||Y||d of CNG's
# BCRYPT_ECCPRIVATE_BLOB, kept on disk only encrypted by DPAPI (CryptProtectData) for this Windows user, in a folder
# outside every repo; it is never printed, logged or committed. The spare is kept in another folder. A backup is the
# key encrypted with AES-256-GCM (CNG) under a key derived from a passphrase by PBKDF2-HMAC-SHA256 (Python's hashlib,
# 600,000 rounds), so it opens on another PC; DPAPI's copy opens only for this Windows user.
import base64, ctypes, getpass, hashlib, importlib.util, json, os, secrets, sys
from ctypes import POINTER, Structure, byref, c_char_p, c_ulong, c_ulonglong, c_void_p, c_wchar_p

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KEYS = {  # role: its file, each in a folder of its own, outside every repo
    "release": os.path.join(os.environ.get("APPDATA", ""), "claude-plus-fa-signing", "claude-plus-fa-release.key"),
    "spare": os.path.join(os.environ.get("LOCALAPPDATA", ""), "claude-plus-fa-signing-spare",
                          "claude-plus-fa-spare.key"),
}
KEY_FORMAT = "claude-plus-fa-signing-key/1"
BACKUP_FORMAT = "claude-plus-fa-key-backup/1"
ENTROPY = b"claude-plus-fa release signing"  # DPAPI's extra secret: the blob opens only with it too
ROUNDS = 600_000


def updater():
    """agent-panel-update.py (the verifier, signed_text(), PUBLIC_KEYS) as a module."""
    spec = importlib.util.spec_from_file_location("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ----- Windows CNG -----
_b = ctypes.WinDLL("bcrypt.dll")
_b.BCryptOpenAlgorithmProvider.argtypes = [POINTER(c_void_p), c_wchar_p, c_wchar_p, c_ulong]
_b.BCryptCloseAlgorithmProvider.argtypes = [c_void_p, c_ulong]
_b.BCryptGenerateKeyPair.argtypes = [c_void_p, POINTER(c_void_p), c_ulong, c_ulong]
_b.BCryptFinalizeKeyPair.argtypes = [c_void_p, c_ulong]
_b.BCryptExportKey.argtypes = [c_void_p, c_void_p, c_wchar_p, c_char_p, c_ulong, POINTER(c_ulong), c_ulong]
_b.BCryptImportKeyPair.argtypes = [c_void_p, c_void_p, c_wchar_p, POINTER(c_void_p), c_char_p, c_ulong, c_ulong]
_b.BCryptSignHash.argtypes = [c_void_p, c_void_p, c_char_p, c_ulong, c_char_p, c_ulong, POINTER(c_ulong), c_ulong]
_b.BCryptDestroyKey.argtypes = [c_void_p]
_b.BCryptSetProperty.argtypes = [c_void_p, c_wchar_p, c_char_p, c_ulong, c_ulong]
_b.BCryptGenerateSymmetricKey.argtypes = [c_void_p, POINTER(c_void_p), c_void_p, c_ulong, c_char_p, c_ulong, c_ulong]
_b.BCryptEncrypt.argtypes = [c_void_p, c_char_p, c_ulong, c_void_p, c_void_p, c_ulong, c_char_p, c_ulong,
                             POINTER(c_ulong), c_ulong]
_b.BCryptDecrypt.argtypes = _b.BCryptEncrypt.argtypes
for _f in ("BCryptOpenAlgorithmProvider", "BCryptGenerateKeyPair", "BCryptFinalizeKeyPair", "BCryptExportKey",
           "BCryptImportKeyPair", "BCryptSignHash", "BCryptSetProperty", "BCryptGenerateSymmetricKey",
           "BCryptEncrypt", "BCryptDecrypt"):
    getattr(_b, _f).restype = c_ulong
ECS1, ECS2 = 0x31534345, 0x32534345  # BCRYPT_ECDSA_PUBLIC_P256_MAGIC, BCRYPT_ECDSA_PRIVATE_P256_MAGIC


def _ok(st, what):
    if st:
        raise OSError("%s failed (NTSTATUS 0x%08X)" % (what, st))


class _Alg:
    def __init__(self, name):
        self.h = c_void_p()
        _ok(_b.BCryptOpenAlgorithmProvider(byref(self.h), name, None, 0), "BCryptOpenAlgorithmProvider " + name)

    def __enter__(self):
        return self.h

    def __exit__(self, *a):
        _b.BCryptCloseAlgorithmProvider(self.h, 0)


def new_pair():
    """A new ECDSA P-256 key pair from CNG: (private X||Y||d, public X||Y)."""
    with _Alg("ECDSA_P256") as alg:
        key = c_void_p()
        _ok(_b.BCryptGenerateKeyPair(alg, byref(key), 256, 0), "BCryptGenerateKeyPair")
        try:
            _ok(_b.BCryptFinalizeKeyPair(key, 0), "BCryptFinalizeKeyPair")
            buf, n = ctypes.create_string_buffer(8 + 96), c_ulong()
            _ok(_b.BCryptExportKey(key, None, "ECCPRIVATEBLOB", buf, len(buf), byref(n), 0), "BCryptExportKey")
        finally:
            _b.BCryptDestroyKey(key)
    raw = buf.raw[:n.value]
    assert int.from_bytes(raw[:4], "little") == ECS2 and int.from_bytes(raw[4:8], "little") == 32
    private = raw[8:104]
    ctypes.memset(buf, 0, len(buf))
    return private, private[:64]


def ecdsa_sign(private, digest):
    """The ECDSA P-256 signature (r||s, 64 bytes) of the 32-byte digest with the private key X||Y||d, by CNG."""
    blob = ECS2.to_bytes(4, "little") + (32).to_bytes(4, "little") + private
    with _Alg("ECDSA_P256") as alg:
        key = c_void_p()
        _ok(_b.BCryptImportKeyPair(alg, None, "ECCPRIVATEBLOB", byref(key), blob, len(blob), 0), "BCryptImportKeyPair")
        try:
            out, n = ctypes.create_string_buffer(64), c_ulong()
            _ok(_b.BCryptSignHash(key, None, digest, 32, out, 64, byref(n), 0), "BCryptSignHash")
        finally:
            _b.BCryptDestroyKey(key)
    return out.raw[:n.value]


class _Info(Structure):  # BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO
    _fields_ = [("cbSize", c_ulong), ("dwInfoVersion", c_ulong), ("pbNonce", c_char_p), ("cbNonce", c_ulong),
                ("pbAuthData", c_char_p), ("cbAuthData", c_ulong), ("pbTag", c_void_p), ("cbTag", c_ulong),
                ("pbMacContext", c_void_p), ("cbMacContext", c_ulong), ("cbAAD", c_ulong), ("cbData", c_ulonglong),
                ("dwFlags", c_ulong)]


def _gcm(encrypt, key, nonce, data, aad, tag=None):
    """AES-256-GCM by CNG: (ciphertext, tag) when encrypting; the plaintext when decrypting (OSError on a wrong tag)."""
    with _Alg("AES") as alg:
        mode = "ChainingModeGCM\0".encode("utf-16-le")
        _ok(_b.BCryptSetProperty(alg, "ChainingMode", mode, len(mode), 0), "BCryptSetProperty")
        h = c_void_p()
        _ok(_b.BCryptGenerateSymmetricKey(alg, byref(h), None, 0, key, len(key), 0), "BCryptGenerateSymmetricKey")
        try:
            tagbuf = ctypes.create_string_buffer(tag, 16) if tag else ctypes.create_string_buffer(16)
            info = _Info(ctypes.sizeof(_Info), 1, nonce, len(nonce), aad, len(aad),
                         ctypes.cast(tagbuf, c_void_p), 16, None, 0, 0, 0, 0)
            out, n = ctypes.create_string_buffer(max(len(data), 1)), c_ulong()
            fn = _b.BCryptEncrypt if encrypt else _b.BCryptDecrypt
            _ok(fn(h, data, len(data), byref(info), None, 0, out, len(data), byref(n), 0),
                "AES-GCM " + ("encrypt" if encrypt else "decrypt (wrong passphrase or altered file)"))
        finally:
            _b.BCryptDestroyKey(h)
    return (out.raw[:n.value], tagbuf.raw) if encrypt else out.raw[:n.value]


# ----- DPAPI: the key on disk opens only for this Windows user -----
class _Blob(Structure):
    _fields_ = [("cbData", c_ulong), ("pbData", POINTER(ctypes.c_char))]


_c = ctypes.WinDLL("crypt32.dll")
_c.CryptProtectData.argtypes = [POINTER(_Blob), c_wchar_p, POINTER(_Blob), c_void_p, c_void_p, c_ulong, POINTER(_Blob)]
_c.CryptUnprotectData.argtypes = [POINTER(_Blob), c_void_p, POINTER(_Blob), c_void_p, c_void_p, c_ulong,
                                  POINTER(_Blob)]
_k = ctypes.WinDLL("kernel32.dll")
_k.LocalFree.argtypes = [c_void_p]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, POINTER(ctypes.c_char))), buf


def _dpapi(protect, data):
    src, keep = _blob(data)
    ent, keep2 = _blob(ENTROPY)
    out = _Blob()
    fn = _c.CryptProtectData if protect else _c.CryptUnprotectData
    args = (byref(src), "claude-plus-fa signing key" if protect else None, byref(ent), None, None, 0x1, byref(out))
    if not fn(*args):  # CRYPTPROTECT_UI_FORBIDDEN
        raise OSError("DPAPI %s failed (%d)" % ("protect" if protect else "unprotect", ctypes.GetLastError()))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        _k.LocalFree(ctypes.cast(out.pbData, c_void_p))


# ----- key files -----
def save_key(path, private):
    """The private key written to `path`, DPAPI-protected for this Windows user; never over an existing file."""
    if os.path.exists(path):
        raise FileExistsError("%s exists already; a key is never overwritten" % path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rec = {"format": KEY_FORMAT, "public": base64.b64encode(private[:64]).decode(),
           "protected": base64.b64encode(_dpapi(True, private)).decode()}
    with open(path, "x", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)


def public_of(path):
    """The public key (X||Y) a key file names, read without opening the private part."""
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("format") != KEY_FORMAT:
        raise ValueError("%s is not a %s" % (path, KEY_FORMAT))
    return base64.b64decode(rec["public"])


def load_key(path):
    """The private key X||Y||d from its DPAPI file (OSError when it does not open for this Windows user)."""
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("format") != KEY_FORMAT:
        raise ValueError("%s is not a %s" % (path, KEY_FORMAT))
    private = _dpapi(False, base64.b64decode(rec["protected"]))
    if len(private) != 96 or private[:64] != base64.b64decode(rec["public"]):
        raise ValueError("%s does not hold the key it names" % path)
    return private


def backup(path, out, passphrase):
    """The key at `path` written to `out` under `passphrase` (PBKDF2-HMAC-SHA256, AES-256-GCM): opens on any PC."""
    private = load_key(path)
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, ROUNDS)
    public = private[:64]
    data, tag = _gcm(True, key, nonce, private, BACKUP_FORMAT.encode() + public)
    rec = {"format": BACKUP_FORMAT, "public": base64.b64encode(public).decode(), "kdf": "pbkdf2-hmac-sha256",
           "rounds": ROUNDS, "salt": base64.b64encode(salt).decode(), "nonce": base64.b64encode(nonce).decode(),
           "tag": base64.b64encode(tag).decode(), "data": base64.b64encode(data).decode()}
    with open(out, "x", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)


def restore(src, path, passphrase):
    """A backup made by backup() opened with `passphrase` and saved at `path` for this Windows user (save_key())."""
    with open(src, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("format") != BACKUP_FORMAT:
        raise ValueError("%s is not a %s" % (src, BACKUP_FORMAT))
    d = {k: base64.b64decode(rec[k]) for k in ("public", "salt", "nonce", "tag", "data")}
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), d["salt"], int(rec["rounds"]))
    private = _gcm(False, key, d["nonce"], d["data"], BACKUP_FORMAT.encode() + d["public"], d["tag"])
    if private[:64] != d["public"]:
        raise ValueError("the backup does not hold the key it names")
    save_key(path, private)
    return private[:64]


# ----- signatures -----
def sign(private, version, data, mod=None):
    """The signature file's bytes for release `version` whose zip is `data`."""
    mod = mod or updater()
    v = mod.plain(version)
    sha = hashlib.sha256(data).hexdigest()
    file = mod.zip_name(v)
    sig = ecdsa_sign(private, hashlib.sha256(mod.signed_text(v, file, sha)).digest())
    rec = {"format": mod.SIG_FORMAT, "version": v, "file": file, "sha256": sha,
           "key": mod.key_id(private[:64]), "signature": base64.b64encode(sig).decode()}
    return (json.dumps(rec, indent=1) + "\n").encode("utf-8")


def trusted(public, mod=None):
    """The name PUBLIC_KEYS gives this public key, or None when the code does not trust it."""
    mod = mod or updater()
    b64 = base64.b64encode(public).decode()
    return next((name for name, pub in mod.PUBLIC_KEYS if pub == b64), None)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "new" and len(argv) == 2:
        for role, path in KEYS.items():
            if os.path.exists(path):
                print("%s key: kept, %s" % (role, path))
                continue
            private, public = new_pair()
            save_key(path, private)
            del private
            print("%s key: made, %s" % (role, path))
        main([argv[0], "status"])
    elif cmd == "status" and len(argv) == 2:
        mod = updater()
        for role, path in KEYS.items():
            if not os.path.exists(path):
                print("%s key: none at %s" % (role, path))
                continue
            public = public_of(path)
            try:
                load_key(path)
                opens = "opens for this Windows user"
            except (OSError, ValueError) as e:
                opens = "does NOT open: %s" % e
            print("%s key: %s, id %s, %s, %s" % (role, path, mod.key_id(public), opens,
                                                 "trusted as the %s" % trusted(public, mod) if trusted(public, mod)
                                                 else "NOT in PUBLIC_KEYS"))
            print('    ("%s key, made <date>", "%s"),' % (role, base64.b64encode(public).decode()))
    elif cmd in ("backup", "restore") and len(argv) == 4 and argv[2] in KEYS:
        role, other = argv[2], argv[3]
        first = getpass.getpass("Passphrase for the %s key's backup: " % role)
        if cmd == "backup":
            if len(first) < 12:
                sys.exit("Use a passphrase of 12 characters or more.")
            if getpass.getpass("The same passphrase again: ") != first:
                sys.exit("The two passphrases differ; nothing written.")
            backup(KEYS[role], other, first)
            print("Backup of the %s key written to %s. Keep it off this PC, and the passphrase apart from it." % (
                role, other))
        else:
            public = restore(other, KEYS[role], first)
            print("The %s key (id %s) restored to %s." % (role, updater().key_id(public), KEYS[role]))
    else:
        sys.exit("usage: python tools/signing.py new | status | backup release|spare <file> | restore release|spare <file>")


if __name__ == "__main__":
    main(sys.argv)
