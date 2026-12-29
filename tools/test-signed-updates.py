# Unit tests for the signed releases (agent-panel-update.py check_signature() / read_package(), the panel's
# update_run(), tools/signing.py, tools/release.py's signing):
#   - a good release (the release key, the spare key); an altered zip; an altered, missing, foreign or unreadable
#     signature; an older signed release offered as a newer version; an older or equal version (no downgrade); an
#     interrupted download (shorter than announced, the connection closed early, cut with no length announced);
#   - the panel: every refusal says one plain sentence in the update line, the detail goes to updates.log, nothing is
#     unpacked and nothing launched, this version stays; the zip swapped on disk after the check is not what is
#     unpacked (the checked bytes are);
#   - the offline check on two files alone (`agent-panel-update.py check`), Node's own crypto agreeing with CNG's
#     signatures (when node is there), the shipped keys real P-256 points and no private key in the repo;
#   - tools/signing.py's DPAPI key file and passphrase backup; tools/release.py refusing without a key that opens and
#     that this tree and the last release trust, before anything is committed, and checking its own signature.
# Run: python -I tools/test-signed-updates.py
# Throwaway keys and claude-plus-test- temp folders only (never the real keys); nothing goes to the network.
import base64, hashlib, http.client, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, threading, \
    time, unittest, urllib.error, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


U = load("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
S = load("signing_under_test", os.path.join(HERE, "signing.py"))
TU = load("test_updates_parts", os.path.join(HERE, "test-updates.py"))  # panel_parts(), Win, release_files()

MAIN, SPARE, FOREIGN = S.new_pair(), S.new_pair(), S.new_pair()  # (private, public), made for this run only
KEYS = (("test release key", base64.b64encode(MAIN[1]).decode()),
        ("test spare key", base64.b64encode(SPARE[1]).decode()))


def tmpdir():
    return tempfile.mkdtemp(prefix="claude-plus-test-signed-")


def release_zip(version="1.2.0", **extra):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in TU.release_files(version, **extra).items():
            z.writestr("claude-plus-fa-%s/%s" % (version, n), b)
    return buf.getvalue()


class Signature(unittest.TestCase):
    def setUp(self):
        self.data = release_zip("1.2.0")
        self.sig = S.sign(MAIN[0], "1.2.0", self.data, U)

    def refused(self, why, data=None, sig=None, version="1.2.0", installed="1.1.0", line=None):
        with self.assertRaises(U.Failed) as c:
            U.check_signature(self.data if data is None else data, self.sig if sig is None else sig, version,
                              installed, KEYS)
        self.assertRegex("%s | %s" % (c.exception, c.exception.detail), why)
        if line:
            self.assertEqual(str(c.exception), line)
        return c.exception

    def edit(self, **change):
        s = json.loads(self.sig)
        s.update(change)
        return json.dumps(s).encode()

    def test_good(self):
        self.assertEqual(U.check_signature(self.data, self.sig, "1.2.0", "1.1.0", KEYS),
                         {"version": "1.2.0", "key": "test release key"})
        s = json.loads(self.sig)
        self.assertEqual((s["format"], s["version"], s["file"], s["sha256"], s["key"]),
                         (U.SIG_FORMAT, "1.2.0", "claude-plus-fa-v1.2.0.zip", hashlib.sha256(self.data).hexdigest(),
                          U.key_id(MAIN[1])))
        self.assertEqual(len(base64.b64decode(s["signature"])), 64)

    def test_spare_key(self):
        sig = S.sign(SPARE[0], "1.2.0", self.data, U)
        self.assertEqual(U.check_signature(self.data, sig, "1.2.0", "1.1.0", KEYS)["key"], "test spare key")

    def test_altered_zip(self):
        self.refused("SHA-256", data=self.data[:-1] + bytes([self.data[-1] ^ 1]), line=U.NOT_MATCHING)
        self.refused("SHA-256", data=release_zip("1.2.0", extra="planted"), line=U.NOT_MATCHING)

    def test_altered_signature(self):
        raw = bytearray(base64.b64decode(json.loads(self.sig)["signature"]))
        raw[10] ^= 1
        self.refused("does not verify", sig=self.edit(signature=base64.b64encode(raw).decode()), line=U.BAD_SIGNATURE)
        other = hashlib.sha256(b"another zip").hexdigest()  # the hash swapped for another zip's: not what was signed
        self.refused("does not verify", sig=self.edit(sha256=other), line=U.BAD_SIGNATURE)
        self.refused("does not verify", sig=self.edit(version="1.3.0", file="claude-plus-fa-v1.3.0.zip"),
                     version="1.3.0", line=U.BAD_SIGNATURE)
        self.refused("not a claude-plus-fa-signature", sig=b"<html>rate limited</html>", line=U.BAD_SIGNATURE)
        self.refused("not a claude-plus-fa-signature", sig=self.edit(format="other/1"), line=U.BAD_SIGNATURE)
        self.refused("not a claude-plus-fa-signature", sig=self.sig + b" " * U.SIG_MAX, line=U.BAD_SIGNATURE)
        self.refused("does not verify", sig=self.edit(signature="!!!"), line=U.BAD_SIGNATURE)

    def test_missing_signature(self):
        self.refused("no signature file", sig=b"", line=U.NOT_SIGNED)
        with self.assertRaises(U.Failed) as c:
            U.check_signature(self.data, None, "1.2.0", "1.1.0", KEYS)
        self.assertEqual(str(c.exception), U.NOT_SIGNED)

    def test_foreign_key(self):
        sig = S.sign(FOREIGN[0], "1.2.0", self.data, U)
        self.refused("does not trust", sig=sig, line=U.BAD_SIGNATURE)
        # a foreign signature claiming the release key's id: CNG says no
        forged = json.loads(sig)
        forged["key"] = U.key_id(MAIN[1])
        self.refused("does not verify with the test release key", sig=json.dumps(forged).encode(), line=U.BAD_SIGNATURE)
        # the real shipped keys do not trust a throwaway key either
        with self.assertRaisesRegex(U.Failed, "wrong"):
            U.check_signature(self.data, self.sig, "1.2.0", "1.1.0")

    def test_version_mismatch(self):
        """An old signed release (its zip and its own signature) offered as a newer version."""
        e = self.refused("older signed release", version="1.3.0")
        self.assertEqual(str(e), "the signature is for v1.2.0, not v1.3.0")

    def test_older_or_equal_version(self):
        self.assertEqual(str(self.refused("downgrade", installed="1.3.0")), "v1.2.0 is not newer than this copy")
        self.refused("downgrade", installed="1.2.0")
        self.assertTrue(U.check_signature(self.data, self.sig, None, None, KEYS))  # the offline check: no versions given

    def test_garbage_public_key_never_verifies(self):
        digest = hashlib.sha256(b"x").digest()
        sig = S.ecdsa_sign(MAIN[0], digest)
        self.assertTrue(U.ecdsa_verify(MAIN[1], digest, sig))
        self.assertFalse(U.ecdsa_verify(b"\x01" * 64, digest, sig))
        self.assertFalse(U.ecdsa_verify(MAIN[1], digest, sig[:63]))
        self.assertFalse(U.ecdsa_verify(MAIN[1], digest, b"\0" * 64))


class Resp(io.BytesIO):
    def __init__(self, body, url, length=None, cut=False):
        super().__init__(body)
        self.url, self.cut = url, cut
        self.headers = {"Content-Length": str(length)} if length is not None else {}

    def geturl(self):
        return self.url

    def read(self, n=-1):
        b = super().read(n)
        if not b and self.cut:
            raise http.client.IncompleteRead(b"", 10)
        return b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/1/2"


class Interrupted(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.dest = os.path.join(self.d, "v1.2.0.zip")
        self.data = release_zip("1.2.0")
        self.sig = S.sign(MAIN[0], "1.2.0", self.data, U)

    def tearDown(self):
        shutil.rmtree(self.d)

    def opener(self, body, **k):
        return lambda req, timeout: Resp(self.sig, CDN) if req.full_url.endswith(".sig") else Resp(body, CDN, **k)

    def test_shorter_than_announced(self):
        with self.assertRaises(U.Failed) as c:
            U.download("1.2.0", self.dest, None, self.opener(self.data[:500], length=len(self.data)))
        self.assertEqual(str(c.exception), "the download was cut off")
        self.assertIn("500 of", c.exception.detail)
        self.assertFalse(os.path.exists(self.dest) or os.path.exists(self.dest + ".part"))

    def test_connection_closed_early(self):
        with self.assertRaisesRegex(U.Failed, "cut off"):
            U.download("1.2.0", self.dest, None, self.opener(self.data[:500], cut=True))
        self.assertFalse(os.path.exists(self.dest) or os.path.exists(self.dest + ".part"))

    def test_cut_with_no_length_is_caught_by_the_signature(self):
        U.download("1.2.0", self.dest, None, self.opener(self.data[:500]))
        with self.assertRaises(U.Failed) as c:
            U.read_package(self.dest, self.dest + ".sig", "1.2.0", "1.1.0", KEYS)
        self.assertEqual(str(c.exception), U.NOT_MATCHING)

    def test_whole_download_passes(self):
        U.download("1.2.0", self.dest, None, self.opener(self.data, length=len(self.data)))
        data, info = U.read_package(self.dest, self.dest + ".sig", "1.2.0", "1.1.0", KEYS)
        self.assertEqual(data, self.data)

    def test_no_signature_on_github(self):
        def opener(req, timeout):
            if req.full_url.endswith(".sig"):
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
            raise AssertionError("the zip is not fetched when the release has no signature")
        with self.assertRaises(U.Failed) as c:
            U.download("1.2.0", self.dest, None, opener)
        self.assertEqual(str(c.exception), U.NOT_SIGNED)


class Package(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.zip = os.path.join(self.d, "v1.2.0.zip")
        self.data = release_zip("1.2.0")
        with open(self.zip, "wb") as f:
            f.write(self.data)
        with open(self.zip + ".sig", "wb") as f:
            f.write(S.sign(MAIN[0], "1.2.0", self.data, U))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_what_was_checked_is_what_is_unpacked(self):
        data, _ = U.read_package(self.zip, self.zip + ".sig", "1.2.0", "1.1.0", KEYS)
        with open(self.zip, "wb") as f:  # swapped on disk between the check and the unpacking
            f.write(release_zip("1.2.0", **{"install.py": "planted"}))
        tree = U.verify(data, "1.2.0", os.path.join(self.d, "v1.2.0"))
        with open(os.path.join(tree, "install.py")) as f:
            self.assertEqual(f.read(), "# install.py\n")

    def test_missing_signature_file(self):
        os.remove(self.zip + ".sig")
        with self.assertRaisesRegex(U.Failed, U.NOT_SIGNED):
            U.read_package(self.zip, self.zip + ".sig", "1.2.0", "1.1.0", KEYS)

    def check_cli(self, update_py):
        return subprocess.run([sys.executable, "-I", update_py, "check", self.zip, self.zip + ".sig"],
                              capture_output=True, text=True, timeout=60)

    def test_offline_check_on_the_files_alone(self):
        r = self.check_cli(os.path.join(ROOT, "agent-panel-update.py"))  # the real keys: a throwaway key is refused
        self.assertEqual(r.returncode, 1)
        self.assertIn("Refused: the release's signature is wrong (signed with key %s" % U.key_id(MAIN[1]), r.stderr)
        copy = os.path.join(self.d, "agent-panel-update.py")  # a copy trusting the throwaway keys
        with open(os.path.join(ROOT, "agent-panel-update.py"), encoding="utf-8") as f:
            text = f.read()
        a, b = text.index("PUBLIC_KEYS = ("), text.index("\n)\n", text.index("PUBLIC_KEYS = ("))
        with open(copy, "w", encoding="utf-8") as f:
            f.write(text[:a] + "PUBLIC_KEYS = %r" % (KEYS,) + text[b + 2:])
        r = self.check_cli(copy)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Signed release v1.2.0, signed with the test release key."))
        with open(self.zip, "ab") as f:
            f.write(b"x")
        r = self.check_cli(copy)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Refused: the download does not match its signature", r.stderr)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class NodeAgrees(unittest.TestCase):
    """An implementation other than CNG (Node's OpenSSL) accepts the signatures as standard ECDSA P-256 / SHA-256."""

    def test_node_verifies_and_refuses(self):
        data = release_zip("1.2.0")
        s = json.loads(S.sign(MAIN[0], "1.2.0", data, U))
        text = U.signed_text(s["version"], s["file"], s["sha256"])
        b64u = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
        js = ("const c=require('crypto');const a=JSON.parse(process.argv[1]);"
              "const k=c.createPublicKey({key:{kty:'EC',crv:'P-256',x:a.x,y:a.y},format:'jwk'});"
              "const ok=t=>c.verify('sha256',Buffer.from(t,'base64'),{key:k,dsaEncoding:'ieee-p1363'},"
              "Buffer.from(a.sig,'base64'));console.log(JSON.stringify([ok(a.text),ok(a.other)]));")
        arg = json.dumps({"x": b64u(MAIN[1][:32]), "y": b64u(MAIN[1][32:]), "sig": s["signature"],
                          "text": base64.b64encode(text).decode(),
                          "other": base64.b64encode(text.replace(b"1.2.0", b"1.3.0")).decode()})
        r = subprocess.run(["node", "-e", js, arg], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(r.stdout), [True, False], r.stderr)


class ShippedKeys(unittest.TestCase):
    def test_two_distinct_points_on_the_curve(self):
        self.assertEqual(len(U.PUBLIC_KEYS), 2)
        pubs = [base64.b64decode(p, validate=True) for _, p in U.PUBLIC_KEYS]
        self.assertNotEqual(pubs[0], pubs[1])
        digest = hashlib.sha256(b"x").digest()
        for p in pubs:  # a point CNG imports (a junk key would be refused at import, as in the garbage test)
            self.assertEqual(len(p), 64)
            self.assertFalse(U.ecdsa_verify(p, digest, S.ecdsa_sign(MAIN[0], digest)))
        self.assertIn("release", U.PUBLIC_KEYS[0][0])
        self.assertIn("spare", U.PUBLIC_KEYS[1][0])

    def test_no_private_key_in_the_repo(self):
        self.assertEqual(key_files_tracked(ROOT), [])
        with open(os.path.join(ROOT, ".gitignore")) as g:
            ignored = g.read().split()
        self.assertIn("claude-plus-fa-release.key", ignored)
        self.assertIn("claude-plus-fa-spare.key", ignored)

    def test_the_scan_finds_a_planted_key_file(self):
        # A copy of every tracked file (this one included) in a new repo: clean, then a key file with an innocent
        # name is planted and tracked, and the scan names exactly that file. The key is this run's, never a real one.
        d = tmpdir()
        try:
            files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True).stdout.decode()
            for f in filter(None, files.split("\0")):
                if os.path.isfile(os.path.join(ROOT, f)):
                    os.makedirs(os.path.dirname(os.path.join(d, f)), exist_ok=True)
                    shutil.copyfile(os.path.join(ROOT, f), os.path.join(d, f))
            git = lambda *a: subprocess.run(["git", "-c", "core.autocrlf=false", *a], cwd=d, capture_output=True,
                                            check=True)
            git("init", "-q")
            git("add", "-A")
            self.assertEqual(key_files_tracked(d), [])
            S.save_key(os.path.join(d, "docs", "settings-notes.json"), MAIN[0])
            git("add", "docs/settings-notes.json")
            self.assertEqual(key_files_tracked(d), ["docs/settings-notes.json"])
        finally:
            # git marks its object files read-only, which Windows will not delete as they are
            again = lambda fn, path, _: (os.chmod(path, 0o666), fn(path))
            shutil.rmtree(d, **{"onexc" if sys.version_info >= (3, 12) else "onerror": again})


# A DPAPI key file as save_key() writes it: the field followed by its base64 blob. The pattern needs the value's
# quote right after the field, so neither this source nor signing.py's code (`"protected": base64...`) matches.
KEY_FIELD = re.compile(rb'"protected":\s*"[A-Za-z0-9+/=]{40,}"')


def key_files_tracked(root):
    """Every file git tracks under `root` that is a private key file, by its name or by a DPAPI key field inside."""
    files = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True).stdout.decode().split("\0")
    found = []
    for f in filter(None, files):
        p = os.path.join(root, f)
        if f.endswith((".key", ".key.backup")):
            found.append(f)
        elif os.path.isfile(p) and os.path.getsize(p) < 5_000_000:
            with open(p, "rb") as h:
                if KEY_FIELD.search(h.read()):
                    found.append(f)
    return found


class KeyFiles(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_dpapi_file_and_passphrase_backup(self):
        path = os.path.join(self.d, "k", "release.key")
        S.save_key(path, MAIN[0])
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(base64.b64encode(MAIN[0]).decode(), text)  # the private part only encrypted
        self.assertEqual(S.load_key(path), MAIN[0])
        self.assertEqual(S.public_of(path), MAIN[1])
        with self.assertRaises(FileExistsError):
            S.save_key(path, SPARE[0])  # never overwritten
        S.backup(path, os.path.join(self.d, "b"), "a long test passphrase")
        with self.assertRaises(OSError):
            S.restore(os.path.join(self.d, "b"), os.path.join(self.d, "x.key"), "the wrong passphrase")
        self.assertFalse(os.path.exists(os.path.join(self.d, "x.key")))
        self.assertEqual(S.restore(os.path.join(self.d, "b"), os.path.join(self.d, "y.key"), "a long test passphrase"),
                         MAIN[1])
        self.assertEqual(S.load_key(os.path.join(self.d, "y.key")), MAIN[0])


class ReleaseTool(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.R = load("release_under_test", os.path.join(HERE, "release.py"))
        self.sg = load("signing_temp_keys", os.path.join(HERE, "signing.py"))
        self.sg.KEYS = {"release": os.path.join(self.d, "r", "claude-plus-fa-release.key"),
                        "spare": os.path.join(self.d, "s", "claude-plus-fa-spare.key")}
        self.mod = load("update_test_keys", os.path.join(ROOT, "agent-panel-update.py"))
        self.mod.PUBLIC_KEYS = KEYS

    def tearDown(self):
        shutil.rmtree(self.d)

    def exits(self, why, fn):
        with self.assertRaises(SystemExit) as c:
            fn()
        self.assertRegex(str(c.exception.code), why)

    def test_no_key_no_release(self):
        self.exits("No release key", lambda: self.R.signer("release", self.sg, self.mod))
        self.sg.save_key(self.sg.KEYS["release"], FOREIGN[0])
        self.exits("not in agent-panel-update.py's PUBLIC_KEYS", lambda: self.R.signer("release", self.sg, self.mod))
        self.sg.save_key(self.sg.KEYS["spare"], SPARE[0])
        self.assertEqual(self.R.signer("spare", self.sg, self.mod), SPARE[0])
        self.exits("not trusted by the last release", lambda: self.R.signer("spare", self.sg, self.mod, KEYS[:1]))

    def test_main_stops_before_any_commit(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout
        with open(os.path.join(ROOT, "VERSION")) as f:
            version = f.read()
        real_load = self.R.load
        self.R.load = lambda name, path: self.sg if name == "signing" else real_load(name, path)
        self.exits("No release key", lambda: self.R.main(["release.py", "patch"]))
        self.exits("No spare key", lambda: self.R.main(["release.py", "zip", "v1.5.0", "--spare"]))
        self.assertEqual(subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout,
                         head)
        with open(os.path.join(ROOT, "VERSION")) as f:
            self.assertEqual(f.read(), version)

    def test_signs_and_checks_its_own_result(self):
        z = os.path.join(self.d, "claude-plus-fa-v1.5.0.zip")
        out = self.R.build_zip("v1.5.0", z)  # the real tag, cut from its committed files
        sig = self.R.sign_zip(out, "1.5.0", MAIN[0], self.sg, self.mod, previous=KEYS)
        self.assertEqual(sig, z + ".sig")
        data, info = U.read_package(z, sig, "1.5.0", "1.4.0", KEYS)
        self.assertTrue(os.path.isfile(os.path.join(U.verify(data, "1.5.0", os.path.join(self.d, "x")), "install.py")))
        os.remove(sig)
        self.exits("does not pass the shipped check", lambda: self.R.sign_zip(out, "1.5.0", SPARE[0], self.sg,
                                                                               self.mod, previous=KEYS[:1]))
        self.assertFalse(os.path.exists(sig))  # a signature that fails is not left to be uploaded


class PanelRefuses(unittest.TestCase):
    """The panel's real update_run() with the real check (throwaway keys): one plain sentence in the line, the
    detail in updates.log, nothing unpacked or launched, this version kept."""

    def setUp(self):
        self.d = tmpdir()
        self.logs = []
        self.ns, cls, _ = TU.panel_parts(self.d, self.logs)
        p = self.p = cls()
        p.version = "1.1.0"
        p.upd_job = p.upd_failed = p.upd_done = p.upd_current = p.view_closed = p.restoring = p.upd_check = None
        p.ask_lock = threading.Lock()
        p.updating, p.visible, p.page_ready, p.reply_ready, p.view_ready = False, True, True, True, True
        p.view_at, p.reply_pick, p.strip_now, p.strip_items = None, None, None, []
        p.window, p.reply = TU.Win({"app.snapshot()": "{}"}), TU.Win()
        p.push = lambda: None
        p.dictating = lambda: False
        self.launched = []
        p.no_takes = lambda on: None
        p.save_restore = lambda: self.launched.append("save")
        p.launch_updater = lambda tree, version, into, zipped: self.launched.append(("launch", tree)) or "proc"
        p.follow_updater = lambda proc, version: self.launched.append("follow")
        self.ns["threading"] = type("T", (), {"Thread": lambda target, args, daemon: type(
            "t", (), {"start": lambda s: target(*args)})()})

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_with(self, zip_body, sig_body, offered="1.2.0"):
        mod = load("update_panel_keys", os.path.join(ROOT, "agent-panel-update.py"))
        mod.PUBLIC_KEYS = KEYS

        def download(version, dest, progress=None, opener=None):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(zip_body)
            if sig_body is not None:
                with open(dest + ".sig", "wb") as f:
                    f.write(sig_body)
            return "asset"
        mod.download = download
        self.p.upd_mod = mod
        U.save_json(self.ns["UPD_STATE"], {"checked": time.time(), "latest": {"version": offered, "notes": "", "url": ""}})
        self.p.update_now()
        return os.path.join(self.ns["UPD_DIR"], "v%s" % offered)

    def refused(self, line, detail, zip_body, sig_body, offered="1.2.0"):
        into = self.run_with(zip_body, sig_body, offered)
        self.assertEqual(self.p.upd_failed, {"version": offered, "error": line, "from": "1.1.0"})
        self.assertEqual(self.p.update_view()["phase"], "failed")
        self.assertEqual(self.launched, [])
        self.assertFalse(os.path.exists(into))  # nothing unpacked
        self.assertEqual(self.p.version, "1.1.0")
        self.assertFalse(self.p.updating)
        self.assertRegex(self.logs[-1], r"update to v%s failed at verify: %s \(.*%s" % (offered.replace(".", r"\."),
                                                                                         line.replace(".", r"\."), detail))

    def test_good_goes_on(self):
        data = release_zip("1.2.0")
        self.run_with(data, S.sign(SPARE[0], "1.2.0", data, U))
        self.assertIsNone(self.p.upd_failed)
        self.assertEqual(self.launched[0], "save")
        self.assertTrue(self.launched[1][1].endswith("claude-plus-fa-1.2.0"))
        self.assertIn("v1.2.0: signature good, signed with the test spare key", self.logs)

    def test_missing(self):
        self.refused(U.NOT_SIGNED, "no signature file", release_zip("1.2.0"), None)

    def test_altered_zip(self):
        data = release_zip("1.2.0")
        self.refused(U.NOT_MATCHING, "SHA-256", data + b"x", S.sign(MAIN[0], "1.2.0", data, U))

    def test_altered_signature(self):
        data = release_zip("1.2.0")
        s = json.loads(S.sign(MAIN[0], "1.2.0", data, U))
        s["signature"] = base64.b64encode(b"\1" * 64).decode()
        self.refused(U.BAD_SIGNATURE, "does not verify", data, json.dumps(s).encode())

    def test_foreign(self):
        data = release_zip("1.2.0")
        self.refused(U.BAD_SIGNATURE, "does not trust", data, S.sign(FOREIGN[0], "1.2.0", data, U))

    def test_old_release_offered_as_newer(self):
        data = release_zip("1.2.0")
        self.refused("the signature is for v1.2.0, not v1.3.0", "older signed release", data,
                     S.sign(MAIN[0], "1.2.0", data, U), offered="1.3.0")

    def test_the_line_reads_as_one_sentence(self):
        self.refused(U.NOT_SIGNED, "no signature", release_zip("1.2.0"), None)
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("failed: ", page)  # the page's own frame: Update to v<x> failed: <what>. You still have v<y>.
        for words in (U.NOT_SIGNED, U.BAD_SIGNATURE, U.NOT_MATCHING):
            self.assertFalse(words.endswith(".") or words[0].isupper(), words)


if __name__ == "__main__":
    unittest.main(verbosity=1)
