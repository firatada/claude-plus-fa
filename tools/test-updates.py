# Unit tests for claude-plus-fa's in-app update (agent-panel-update.py, its part of agent-panel.pyw, the terminals'
# hand-over in agent-panel-terminals.py, the reply page's snapshot and restore):
#   - versions: semantic versioning compared (pre-releases before their release), "v" accepted, junk refused;
#   - the check: GitHub's latest-release answer parsed (drafts, pre-releases and odd tags ignored, 404 = none); the
#     request carries the app's name and nothing else; at start, then once a day, never twice within the hour;
#     Later hides the line for 24 h; "updates": false hides it and stops the check;
#   - the download: only this repo on github.com and its release file hosts over https; the signature first, then the
#     release's own zip, never the tag's source archive (it is not what was signed); too large refused (the signature
#     itself: tools/test-signed-updates.py);
#   - the check on the download: a good tree unpacked; a bad zip, a path outside the folder, two folders, a missing
#     file and a wrong VERSION each refused with what was wrong;
#   - the updater's run with a fake install: success (copies deleted once the new panel said it started), an install
#     failure and a start that never comes (both: every installed file put back, the ones the install added deleted,
#     the old panel started, the user's restore state kept), and the user's own files never touched;
#   - the panel's Update: a bad download says what failed and leaves this version running; a dictation take is waited
#     for; the updater is handed the job;
#   - restore.json written by the old panel and read once by the new one (too old: ignored), the panel's search, the
#     reply window's tab, page and preview in it; the reply page's snapshot restored in headless Edge (the pinned
#     reply shown, each answer box open with its text, pictures and caret, the scroll);
#   - the terminals' watchdog waits for the next panel on a hand-over instead of showing the windows.
# Run: python -I tools/test-updates.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): its parts are taken out by ast.
# Every path is on a claude-plus-test- temp folder, deleted at the end; nothing goes to the network.
import ast, importlib.util, io, json, os, re, shutil, sys, tempfile, threading, time, unittest, urllib.error, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


U = load("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
T = load("agent_panel_terminals", os.path.join(ROOT, "agent-panel-terminals.py"))
S = load("release_signing", os.path.join(HERE, "signing.py"))  # throwaway keys only, never the real ones
TEST_PRIVATE, TEST_PUBLIC = S.new_pair()
TEST_KEYS = (("throwaway test key", __import__("base64").b64encode(TEST_PUBLIC).decode()),)


def tmpdir():
    return tempfile.mkdtemp(prefix="claude-plus-test-updates-")


class Versions(unittest.TestCase):
    def test_compare(self):
        for a, b in (("1.0.1", "1.0.0"), ("1.1.0", "1.0.9"), ("2.0.0", "1.99.99"), ("v1.2.0", "1.1.0"),
                     ("1.0.0", "1.0.0-rc.1"), ("1.0.0-rc.2", "1.0.0-rc.1"), ("1.0.0-rc.10", "1.0.0-rc.9"),
                     ("1.0.0-beta", "1.0.0-alpha"), ("1.0.0-alpha", "1.0.0-1"), ("1.10.0", "1.9.0")):
            self.assertTrue(U.newer(a, b), (a, b))
            self.assertFalse(U.newer(b, a), (b, a))
        self.assertFalse(U.newer("1.0.0", "v1.0.0"))

    def test_junk_is_never_newer(self):
        for junk in (None, "", "latest", "1.0", "1.0.0.0", "01x.2.3", "v", "1.2.3 ; rm"):
            self.assertIsNone(U.parse_version(junk), junk)
            self.assertFalse(U.newer(junk, "0.0.1"))
            self.assertFalse(U.newer("9.9.9", junk))

    def test_plain_and_installed_version(self):
        self.assertEqual(U.plain("v1.2.3"), "1.2.3")
        self.assertIsNone(U.plain("next"))
        d = tmpdir()
        try:
            self.assertIsNone(U.installed_version(d))
            with open(os.path.join(d, U.VERSION_FILE), "w") as f:
                f.write("1.4.2\n")
            self.assertEqual(U.installed_version(d), "1.4.2")
            with open(os.path.join(d, "VERSION"), "w") as f:  # a repo's own VERSION comes first
                f.write("1.5.0\n")
            self.assertEqual(U.installed_version(d), "1.5.0")
        finally:
            shutil.rmtree(d)

    def test_the_repo_has_a_version(self):
        self.assertIsNotNone(U.installed_version(ROOT))


class Resp(io.BytesIO):
    def __init__(self, body, url=""):
        super().__init__(body)
        self.url = url

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Check(unittest.TestCase):
    REL = {"tag_name": "v1.2.0", "body": "- Faster\n- Fixed a thing", "draft": False, "prerelease": False,
           "html_url": "https://github.com/firatada/claude-plus-fa/releases/tag/v1.2.0"}

    def test_release_parsed(self):
        self.assertEqual(U.release_of(self.REL), {"version": "1.2.0", "notes": "- Faster\n- Fixed a thing",
                                                  "url": self.REL["html_url"]})

    def test_drafts_prereleases_and_odd_answers_ignored(self):
        for bad in (dict(self.REL, draft=True), dict(self.REL, prerelease=True), dict(self.REL, tag_name="nightly"),
                    dict(self.REL, tag_name="v1.3.0-rc.1"), dict(self.REL, tag_name=5), [], "x", None):
            self.assertIsNone(U.release_of(bad), bad)

    def test_a_link_elsewhere_is_replaced(self):
        r = U.release_of(dict(self.REL, html_url="https://evil.example/x", body=None))
        self.assertEqual(r["url"], "https://github.com/firatada/claude-plus-fa/releases/tag/v1.2.0")
        self.assertEqual(r["notes"], "")

    def test_the_request_names_the_app_only(self):
        seen = []

        def opener(req, timeout):
            seen.append((req, timeout))
            return Resp(json.dumps(self.REL).encode())
        self.assertEqual(U.fetch_latest(opener)["version"], "1.2.0")
        req, timeout = seen[0]
        self.assertEqual(req.full_url, "https://api.github.com/repos/firatada/claude-plus-fa/releases/latest")
        self.assertEqual(req.get_method(), "GET")
        self.assertIsNone(req.data)
        self.assertEqual({k.lower() for k in req.headers}, {"user-agent", "accept"})
        self.assertEqual(req.get_header("User-agent"), "claude-plus-fa")
        self.assertEqual(timeout, U.NET_WAIT)

    def test_no_release_yet_is_none_other_failures_raise(self):
        def answer(code):
            def opener(req, timeout):
                raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
            return opener
        self.assertIsNone(U.fetch_latest(answer(404)))
        with self.assertRaises(urllib.error.HTTPError):
            U.fetch_latest(answer(403))

    def test_at_start_then_hourly_never_twice_an_hour(self):
        now = 1_000_000
        self.assertEqual(U.CHECK_EVERY, 3600)
        self.assertTrue(U.check_due(now, None, False))          # first start ever
        self.assertTrue(U.check_due(now, now - 3601, False))     # a start an hour after the last check
        self.assertFalse(U.check_due(now, now - 600, False))     # restarted ten minutes after a check
        self.assertFalse(U.check_due(now, now - 3599, True))     # running: not before an hour
        self.assertTrue(U.check_due(now, now - 3600, True))
        self.assertFalse(U.check_due(now, now - 59, True))
        # at most 24 asks a day from one panel, besides Check for Updates: far under GitHub's 60 an hour
        self.assertLessEqual(24 * 3600 / min(U.CHECK_EVERY, U.CHECK_MIN), 24)

    def test_a_failed_check_in_words(self):
        say = U.check_failure
        self.assertIn("too many checks", say(urllib.error.HTTPError(U.LATEST_URL, 403, "rate limit", {}, None)))
        self.assertIn("too many checks", say(urllib.error.HTTPError(U.LATEST_URL, 429, "slow down", {}, None)))
        self.assertEqual(say(urllib.error.HTTPError(U.LATEST_URL, 502, "bad gateway", {}, None)), "GitHub answered with error 502")
        self.assertIn("within 20 seconds", say(urllib.error.URLError(TimeoutError("timed out"))))
        self.assertIn("within 20 seconds", say(TimeoutError("timed out")))
        self.assertIn("could not be reached", say(urllib.error.URLError(OSError("getaddrinfo failed"))))
        self.assertEqual(say(ValueError("Expecting value")), "GitHub's answer could not be read")

    def test_offered(self):
        self.assertTrue(U.offered("1.1.0", "1.0.0", {}))
        self.assertFalse(U.offered("1.0.0", "1.0.0", {}))
        self.assertFalse(U.offered("1.0.0", "1.0.0", {"seen": None}, False))
        self.assertTrue(U.offered("1.0.0", "1.0.0", {}, True))
        self.assertTrue(U.offered("1.0.0", "1.1.0", {}, True))
        self.assertFalse(U.offered("1.0.1", "1.0.1", {"seen": "1.0.1"}, True))
        self.assertTrue(U.offered("1.0.2", "1.0.2", {"seen": "1.0.1"}, True))
        self.assertFalse(U.offered(None, "1.0.0", {}, True))

    def test_later_lasts_24_hours_for_its_release_only(self):
        now = 1_000_000
        st = {"later": now + U.LATER, "later_version": "1.1.0"}
        self.assertEqual(U.LATER, 24 * 3600)
        self.assertTrue(U.later_on(st, now + 23.9 * 3600, "1.1.0"))
        self.assertTrue(U.later_on(st, now, "v1.1.0"))
        self.assertFalse(U.later_on(st, now + 24 * 3600, "1.1.0"))
        self.assertFalse(U.later_on(st, now, "1.2.0"))  # a newer release shows at once
        self.assertFalse(U.later_on(st, now, None))
        self.assertFalse(U.later_on({}, now, "1.1.0"))
        self.assertFalse(U.later_on({"later": "x", "later_version": "1.1.0"}, now, "1.1.0"))
        # an older copy's Later, written without its version, hides nothing
        self.assertFalse(U.later_on({"later": now + U.LATER}, now, "1.1.0"))


def make_zip(path, files, top="claude-plus-fa-1.2.0"):
    with zipfile.ZipFile(path, "w") as z:
        for name, body in files.items():
            z.writestr(name if name.startswith("/") or ".." in name or top is None else "%s/%s" % (top, name), body)


def release_files(version="1.2.0", **extra):
    files = {n: "# %s\n" % n for n in U.EXPECTED}
    files["VERSION"] = version + "\n"
    files.update(extra)
    return files


class Download(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_only_this_repo_on_github(self):
        ok = ("https://github.com/firatada/claude-plus-fa/releases/download/v1.2.0/claude-plus-fa-v1.2.0.zip",)
        bad = ("https://codeload.github.com/firatada/claude-plus-fa/zip/refs/tags/v1.2.0",  # the unsigned archive's host
               "http://github.com/firatada/claude-plus-fa/archive/x.zip", "https://evil.com/firatada/claude-plus-fa/",
               "https://github.com/someone/claude-plus-fa/archive/x.zip", "https://github.com.evil.com/firatada/claude-plus-fa/",
               "https://codeload.github.com:8443/firatada/claude-plus-fa/zip", "https://objects.githubusercontent.com/x")
        for u in ok:
            self.assertTrue(U.allowed(u), u)
        for u in bad:
            self.assertFalse(U.allowed(u), u)
        with self.assertRaises(U.Failed):
            U.asset_url("../../x")
        self.assertFalse(hasattr(U, "archive_url") or hasattr(U, "ARCHIVE_URL"))  # no unsigned way in

    def test_a_redirect_elsewhere_is_refused(self):
        h = U.OnlyGitHub()
        with self.assertRaises(U.Failed):
            h.redirect_request(None, None, 302, "Found", {}, "https://evil.com/x.zip")

    ASSET = "https://github.com/firatada/claude-plus-fa/releases/download/v1.2.0/claude-plus-fa-v1.2.0.zip"
    CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/1/2?x=1"

    def test_downloaded_with_progress(self):
        body = b"x" * 200_000
        seen, got = [], []

        def opener(req, timeout):
            seen.append(req.full_url)
            self.assertEqual(req.get_header("User-agent"), "claude-plus-fa")
            return Resp(b"sig" if req.full_url.endswith(".sig") else body, self.CDN)
        dest = os.path.join(self.d, "v1.2.0.zip")
        self.assertEqual(U.download("1.2.0", dest, got.append, opener), "asset")
        self.assertEqual(seen, [self.ASSET + ".sig", self.ASSET])  # the signature, then the counted zip
        with open(dest, "rb") as f:
            self.assertEqual(f.read(), body)
        with open(dest + ".sig", "rb") as f:
            self.assertEqual(f.read(), b"sig")
        self.assertEqual(got[-1], len(body))
        self.assertFalse(os.path.exists(dest + ".part"))
        self.assertEqual(U.asset_url("v1.2.0"), self.ASSET)
        self.assertTrue(U.allowed(self.ASSET) and U.allowed(self.CDN))
        self.assertFalse(U.allowed("https://release-assets.githubusercontent.com/other/x"))

    def test_no_release_zip_no_fallback_to_the_source_archive(self):
        """Until v1.14.0 a missing or wrong release zip fell back to the tag's source archive; GitHub makes that one
        itself, so it carries no signature of ours: a release is its signed zip or nothing."""
        seen = []

        def opener(req, timeout):
            seen.append(req.full_url)
            if req.full_url == self.ASSET:
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
            return Resp(b"sig", self.CDN)
        dest = os.path.join(self.d, "v.zip")
        with self.assertRaisesRegex(U.Failed, "GitHub answered 404"):
            U.download("1.2.0", dest, None, opener)
        self.assertEqual(seen, [self.ASSET + ".sig", self.ASSET])
        for bad in (lambda: Resp(b"x", "https://evil.com/x"), lambda: (_ for _ in ()).throw(urllib.error.URLError("no"))):
            seen.clear()
            with self.assertRaises(U.Failed):
                U.download("1.2.0", dest, None, lambda req, timeout: (
                    bad() if req.full_url == self.ASSET else Resp(b"sig", self.CDN)))
        self.assertFalse(os.path.exists(dest))

    def test_ended_up_elsewhere_too_large_or_offline(self):
        dest = os.path.join(self.d, "v.zip")
        with self.assertRaisesRegex(U.Failed, "somewhere else"):
            U.download("1.2.0", dest, None, lambda req, timeout: Resp(b"x", "https://evil.com/x"))
        old = U.ZIP_MAX
        U.ZIP_MAX = 10
        try:
            with self.assertRaisesRegex(U.Failed, "larger"):
                U.download("1.2.0", dest, None, lambda req, timeout: Resp(b"x" if req.full_url.endswith(".sig") else b"x" * 100_000, self.CDN))
        finally:
            U.ZIP_MAX = old

        def offline(req, timeout):
            raise urllib.error.URLError("no route")
        with self.assertRaisesRegex(U.Failed, "no connection"):
            U.download("1.2.0", dest, None, offline)
        for n in os.listdir(self.d):  # nothing half-written is left (a whole signature may stay for the sweep)
            self.assertTrue(n.endswith(".sig"), n)


class Verify(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.zip = os.path.join(self.d, "v.zip")
        self.into = os.path.join(self.d, "v1.2.0")

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_a_good_release(self):
        make_zip(self.zip, release_files())
        tree = U.verify(self.zip, "1.2.0", self.into)
        self.assertEqual(tree, os.path.join(self.into, "claude-plus-fa-1.2.0"))
        self.assertTrue(os.path.isfile(os.path.join(tree, "install.py")))

    def refused(self, why):
        with self.assertRaisesRegex(U.Failed, why):
            U.verify(self.zip, "1.2.0", self.into)
        self.assertFalse(os.path.exists(os.path.join(self.d, "evil.txt")))

    def test_not_a_zip(self):
        with open(self.zip, "wb") as f:
            f.write(b"<html>rate limited</html>")
        self.refused("not a zip")

    def test_a_path_outside_its_folder(self):
        make_zip(self.zip, release_files(**{"../evil.txt": "x"}))
        self.refused("outside")

    def test_two_folders(self):
        make_zip(self.zip, release_files())
        with zipfile.ZipFile(self.zip, "a") as z:
            z.writestr("other/x.txt", "x")
        self.refused("one release folder")

    def test_a_missing_file(self):
        files = release_files()
        del files["agent-panel.pyw"]
        make_zip(self.zip, files)
        self.refused("lacks agent-panel.pyw")

    def test_a_wrong_version(self):
        make_zip(self.zip, release_files("1.1.0"))
        self.refused("v1.1.0, not v1.2.0")


class Manifest(unittest.TestCase):
    def test_read_as_data_from_a_tree(self):
        self.assertEqual(U.manifest_of(ROOT), list(U.MANIFEST))

    def test_every_source_exists_and_the_installer_uses_it(self):
        for src, dest, kind in U.MANIFEST:
            self.assertTrue(os.path.exists(os.path.join(ROOT, src)), src)
            self.assertIn(kind, ("early", "panel", "skill"))
        with open(os.path.join(ROOT, "install.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('put("early")', src)
        self.assertIn('put("panel")', src)
        self.assertIn('put_skills()', src)

    def test_the_uninstaller_removes_what_is_new(self):
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            src = f.read()
        for name in ("agent-panel-update.py", "claude-plus-fa.version"):
            self.assertIn('"%s"' % name, src)

    def test_odd_destinations_dropped(self):
        self.assertEqual(U.destinations([("a", ".claude/a.py"), ("b", "../x"), ("c", "C:/x")], [("a", ".claude/a.py")]),
                         [".claude/a.py"])


class Runner(unittest.TestCase):
    """The updater's run() on a fake home with a fake install and fake panel stop and start."""

    def setUp(self):
        self.d = tmpdir()
        self.home = os.path.join(self.d, "home")
        self.work = os.path.join(self.home, ".claude", "state", "agent-panel", "updates")
        os.makedirs(self.work)
        self.files = {".claude/agent-panel.pyw": "old panel", ".claude/claude-plus-fa.version": "1.0.0\n",
                      ".claude/settings.json": '{"old": true}', ".claude/agent-panel-mascot/a.png": "old",
                      ".claude/claude-plus.local.json": '{"mine": 1}', ".claude/state/agent-panel/reply-drafts.json": "drafts",
                      ".claude/screenshots/s.png": "shot"}
        for rel, body in self.files.items():
            self.put(rel, body)
        self.put(".claude/state/agent-panel/restore.json", '{"for": "update"}')
        self.tree = os.path.join(self.d, "unpacked", "claude-plus-fa-1.1.0")
        os.makedirs(self.tree)
        shutil.copy2(os.path.join(ROOT, "agent-panel-update.py"), self.tree)
        self.job = {"home": self.home, "tree": self.tree, "version": "1.1.0", "from": "1.0.0", "python": sys.executable,
                    "work": self.work, "unpacked": os.path.dirname(self.tree), "zip": os.path.join(self.work, "v.zip")}
        with open(self.job["zip"], "w") as f:
            f.write("zip")
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.d)

    def put(self, rel, body):
        p = os.path.join(self.home, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(body)

    def read(self, rel):
        try:
            with open(os.path.join(self.home, *rel.split("/"))) as f:
                return f.read()
        except OSError:
            return None

    def install(self, ok=True, start=True, half=False):
        def run_install(tree, python, log):
            self.calls.append("install")
            os.remove(os.path.join(self.home, ".claude/state/agent-panel/restore.json".replace("/", os.sep)))  # quit, read
            self.put(".claude/state/agent-panel/restore.json", '{"for": "update", "again": true}')  # written at quit
            self.put(".claude/agent-panel.pyw", "new panel")
            self.put(".claude/claude-plus-fa.version", "1.1.0\n")
            self.put(".claude/agent-panel-update.py", "new module")  # a file the old version did not have
            self.put(".claude/settings.json", '{"new": true}')
            shutil.rmtree(os.path.join(self.home, ".claude", "agent-panel-mascot"))
            self.put(".claude/agent-panel-mascot/b.png", "new")
            if half:
                return False, "its installer stopped with an error (pip failed)"
            if start:
                os.remove(os.path.join(self.home, ".claude", "state", "agent-panel", "restore.json"))  # read by the new panel
                self.assertTrue(U.say_started(self.work, "1.1.0"))
            return ok, ""
        return run_install

    def run_it(self, **kw):
        clock = [0.0]

        def sleep(s):
            clock[0] += s
        return U.run(self.job, stop=lambda job: self.calls.append("stop"), start=lambda job: self.calls.append("start"),
                     wait=5, sleep=sleep, clock=lambda: clock[0], **kw)

    def assert_users_files_untouched(self):
        for rel in (".claude/claude-plus.local.json", ".claude/state/agent-panel/reply-drafts.json", ".claude/screenshots/s.png"):
            self.assertEqual(self.read(rel), self.files[rel], rel)

    def assert_old_version_back(self):
        self.assertEqual(self.read(".claude/agent-panel.pyw"), "old panel")
        self.assertEqual(self.read(".claude/claude-plus-fa.version"), "1.0.0\n")
        self.assertEqual(self.read(".claude/settings.json"), '{"old": true}')
        self.assertIsNone(self.read(".claude/agent-panel-update.py"))  # added by the install: gone
        self.assertEqual(os.listdir(os.path.join(self.home, ".claude", "agent-panel-mascot")), ["a.png"])

    def test_success(self):
        self.assertTrue(self.run_it(install=self.install()))
        self.assertEqual(self.calls, ["install"])
        self.assertEqual(self.read(".claude/agent-panel.pyw"), "new panel")
        p = U.load_json(os.path.join(self.work, "progress.json"))
        self.assertEqual((p["phase"], p["version"], p["from"]), ("done", "1.1.0", "1.0.0"))
        left = set(os.listdir(self.work))  # the copies, the download and the kept restore state are gone
        self.assertFalse(left & {"previous-v1.0.0", "v.zip", "restore.json"}, left)
        self.assertFalse(os.path.exists(self.job["unpacked"]))
        self.assert_users_files_untouched()

    def test_install_failure_rolls_back(self):
        self.assertFalse(self.run_it(install=self.install(half=True)))
        self.assertEqual(self.calls, ["install", "stop", "start"])
        self.assert_old_version_back()
        p = U.load_json(os.path.join(self.work, "progress.json"))
        self.assertEqual((p["phase"], p["step"]), ("failed", "install"))
        self.assertIn("pip failed", p["error"])
        self.assertEqual(json.loads(self.read(".claude/state/agent-panel/restore.json")), {"for": "update", "again": True})
        self.assertTrue(os.path.isdir(os.path.join(self.work, "previous-v1.0.0")))  # kept: the old version runs again
        self.assert_users_files_untouched()

    def test_new_panel_never_starts_rolls_back(self):
        self.assertFalse(self.run_it(install=self.install(start=False)))
        self.assertEqual(self.calls, ["install", "stop", "start"])
        self.assert_old_version_back()
        p = U.load_json(os.path.join(self.work, "progress.json"))
        self.assertEqual(p["step"], "start")
        self.assertIn("did not start", p["error"])
        self.assert_users_files_untouched()

    def test_a_restore_the_new_panel_used_comes_back_from_the_copy(self):
        def started_then_crashed(tree, python, log):
            os.remove(os.path.join(self.home, ".claude", "state", "agent-panel", "restore.json"))
            return True, ""  # never says it started
        self.assertFalse(self.run_it(install=started_then_crashed))
        self.assertEqual(json.loads(self.read(".claude/state/agent-panel/restore.json")), {"for": "update"})

    def test_a_late_panel_of_another_version_does_not_count(self):
        def other(tree, python, log):
            U.save_json(os.path.join(self.work, "started.json"), {"version": "1.0.0"})
            return True, ""
        self.assertFalse(self.run_it(install=other))

    def test_say_started_only_during_an_install_of_that_version(self):
        U.save_json(os.path.join(self.work, "progress.json"), {"phase": "done", "version": "1.1.0"})
        self.assertFalse(U.say_started(self.work, "1.1.0"))
        U.save_json(os.path.join(self.work, "progress.json"), {"phase": "install", "version": "1.2.0"})
        self.assertFalse(U.say_started(self.work, "1.1.0"))

    def test_sweep_leaves_the_record_and_new_things(self):
        old = time.time() - 2 * U.KEEP_OLD
        os.makedirs(os.path.join(self.work, "previous-v0.9.0"))
        for p in (os.path.join(self.work, "previous-v0.9.0"), self.job["zip"]):
            os.utime(p, (old, old))
        U.save_json(os.path.join(self.work, "progress.json"), {"phase": "failed"})
        os.utime(os.path.join(self.work, "progress.json"), (old, old))
        U.sweep(self.work)
        self.assertEqual(sorted(os.listdir(self.work)), ["progress.json"])

    def test_real_install_runner_reports_the_last_line(self):
        os.makedirs(os.path.join(self.d, "t"))
        with open(os.path.join(self.d, "t", "install.py"), "w") as f:
            f.write("import sys\nprint('copied x')\nprint('error: no pip here')\nsys.exit(1)\n")
        ok, what = U.run_install(os.path.join(self.d, "t"), sys.executable, os.path.join(self.d, "log.txt"))
        self.assertFalse(ok)
        self.assertIn("no pip here", what)
        with open(os.path.join(self.d, "t", "install.py"), "w") as f:
            f.write("print('ok')\n")
        self.assertEqual(U.run_install(os.path.join(self.d, "t"), sys.executable, os.path.join(self.d, "log.txt")), (True, ""))


# ----- the panel's side, taken out of agent-panel.pyw -----
NAMES = ("load_restore", "RESTORE_MAX", "CLOSED_BY_PRESS")
METHODS = ("failed_before", "update_view", "about_view", "ask_github", "check_now", "update_later", "dismiss_failure", "update_now", "upd_step", "update_run",
           "follow_updater", "save_restore", "after_update", "restore_parts")


def panel_parts(state_dir, logs):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]
    panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep += [n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name in METHODS]
    local = {}
    ns = {"os": os, "json": json, "time": time, "threading": threading, "UPD_DIR": os.path.join(state_dir, "updates"),
          "UPD_STATE": os.path.join(state_dir, "updates.json"), "RESTORE_FILE": os.path.join(state_dir, "restore.json"),
          "RESTORE_WAIT": 60, "upd_log": lambda *a: logs.append(" ".join(map(str, a))),
          "updates_on": lambda: local.get("updates") is not False,
          "own_releases": lambda: local.get("show_own_releases") is True}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    cls = type("P", (), {n: ns[n] for n in METHODS})
    return ns, cls, local


class Win:
    """A pywebview window: evaluate_js answered from a table, every call recorded."""

    def __init__(self, answers=None):
        self.answers, self.calls = answers or {}, []

    def evaluate_js(self, js):
        self.calls.append(js)
        for k, v in self.answers.items():
            if js.startswith(k):
                return v(js) if callable(v) else v
        return None


class PanelSide(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.logs = []
        self.ns, cls, self.local = panel_parts(self.d, self.logs)
        p = self.p = cls()
        p.upd_mod, p.version = U, "1.0.0"
        p.upd_job = p.upd_failed = p.upd_done = p.upd_current = p.view_closed = p.restoring = p.upd_check = None
        p.ask_lock = threading.Lock()
        p.updating, p.visible, p.page_ready, p.reply_ready, p.view_ready = False, True, True, True, True
        p.view_at, p.reply_pick, p.strip_now, p.strip_items = None, None, None, []
        p.window, p.reply = Win({"app.snapshot()": '{"q": "loan"}'}), Win()
        p.pushes, p.shown = [], []
        p.push = lambda: p.pushes.append(1)
        p.view_show = p.shown.append

    def tearDown(self):
        shutil.rmtree(self.d)

    def latest(self, version="1.1.0", **more):
        U.save_json(self.ns["UPD_STATE"], dict({"checked": time.time(), "latest": {"version": version, "notes": "- New", "url": ""}}, **more))

    def test_the_line_ready_hidden_by_later_and_by_the_setting(self):
        self.assertIsNone(self.p.update_view())
        self.latest()
        self.assertEqual(self.p.update_view(), {"phase": "ready", "version": "1.1.0", "notes": "- New"})
        self.latest("1.0.0")
        self.assertIsNone(self.p.update_view())  # not newer
        self.latest()
        self.p.update_later()
        self.assertIsNone(self.p.update_view())
        self.assertIsNone(self.p.update_view(time.time() + 23 * 3600))
        self.assertEqual(self.p.update_view(time.time() + 24 * 3600 + 5)["phase"], "ready")
        self.local["updates"] = False
        self.assertIsNone(self.p.update_view(time.time() + 24 * 3600 + 5))

    def newer_out(self, version):
        """A later ask found `version`: updates.json keeps later, later_version and seen (ask_github())."""
        st = U.load_json(self.ns["UPD_STATE"])
        st["latest"] = {"version": version, "notes": "- Newer", "url": ""}
        U.save_json(self.ns["UPD_STATE"], st)

    def test_later_hides_its_release_only_a_newer_one_shows_at_once(self):
        self.latest()
        self.p.update_later()
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["later_version"], "1.1.0")
        self.assertIsNone(self.p.update_view())
        self.newer_out("1.2.0")  # out an hour later, inside the 24 h
        self.assertEqual(self.p.update_view(time.time() + 3600),
                         {"phase": "ready", "version": "1.2.0", "notes": "- Newer"})
        self.p.update_later()  # Later on that one hides it in turn
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["later_version"], "1.2.0")
        self.assertIsNone(self.p.update_view())
        self.assertTrue(any("later on v1.2.0" in l for l in self.logs))

    def test_an_older_copys_later_without_a_version_hides_nothing(self):
        # updates.json as v1.11.0 and earlier left it: Later pressed on another release, no later_version
        self.latest("1.12.0", later=time.time() + 20 * 3600, seen="1.8.0")
        self.assertEqual(self.p.update_view()["version"], "1.12.0")
        self.local["show_own_releases"] = True
        self.p.version = "1.12.0"  # the maintainer's copy, reinstalled from the repo
        self.assertEqual(self.p.update_view(), {"phase": "ready", "version": "1.12.0", "notes": "- New", "current": True})

    def test_about_line_whether_or_not_later(self):
        self.assertEqual(self.p.about_view(), {"phase": "unknown"})  # GitHub never answered: Check for Updates alone
        self.latest()
        ready = {"phase": "ready", "version": "1.1.0", "notes": "- New"}
        self.assertEqual(self.p.about_view(), ready)
        self.p.update_later()
        self.assertIsNone(self.p.update_view())
        self.assertEqual(self.p.about_view(), ready)  # Later hides the update line, never the About line
        self.latest("1.0.0")
        self.assertEqual(self.p.about_view(), {"phase": "uptodate"})
        U.save_json(self.ns["UPD_STATE"], {"checked": time.time(), "latest": None})  # no release yet
        self.assertEqual(self.p.about_view(), {"phase": "uptodate"})
        self.local["updates"] = False
        self.assertIsNone(self.p.about_view())

    def test_about_line_own_release_already_installed_is_up_to_date(self):
        self.local["show_own_releases"] = True
        self.latest("1.0.0")
        self.assertTrue(self.p.update_view()["current"])
        self.assertEqual(self.p.about_view(), {"phase": "uptodate"})

    def test_about_line_follows_the_update_and_its_failure(self):
        self.latest()
        self.p.update_later()
        self.p.upd_job = {"phase": "download", "version": "1.1.0", "notes": "- New", "got": 4096}
        self.assertEqual(self.p.about_view(), dict(self.p.upd_job, **{"from": "1.0.0"}))
        self.assertEqual(self.p.about_view(), self.p.update_view())  # the same progress as the line
        self.local["updates"] = False
        self.assertEqual(self.p.about_view()["phase"], "download")  # an update under way still shows
        self.local["updates"] = True
        self.p.upd_job, self.p.upd_failed = None, {"version": "1.1.0", "error": "the download is not a zip file", "from": "1.0.0"}
        self.assertEqual(self.p.about_view(), {"phase": "failed", "version": "1.1.0", "from": "1.0.0",
                                               "error": "the download is not a zip file"})

    def check(self, answer):
        """Check for Updates with GitHub's answer faked (a release, None, or an exception), its thread run at once."""
        p, mod = self.p, type("M", (), {})()
        for k in ("load_json", "save_json", "newer", "plain", "check_failure", "later_on", "offered", "LATER"):
            setattr(mod, k, getattr(U, k))
        mod.CHECKING_SHOWN, seen = 0, []

        def fetch():
            seen.append(p.about_view())  # what the About line says while GitHub is asked
            if isinstance(answer, Exception):
                raise answer
            return answer
        mod.fetch_latest, p.upd_mod = fetch, mod
        self.ns["threading"] = type("T", (), {"Thread": lambda target, daemon: type("t", (), {"start": lambda s: target()})()})
        p.check_now()
        return seen

    def test_check_for_updates_asks_now_past_the_hourly_limit(self):
        self.latest("1.0.0")  # asked a moment ago: the daily check would not ask again within the hour
        before = U.load_json(self.ns["UPD_STATE"])["checked"]
        seen = self.check({"version": "1.2.0", "notes": "- Newer", "url": ""})
        self.assertEqual(seen, [{"phase": "checking"}])
        self.assertEqual(self.p.about_view(), {"phase": "ready", "version": "1.2.0", "notes": "- Newer"})
        self.assertEqual(self.p.update_view()["version"], "1.2.0")  # the update line offers it too
        self.assertGreaterEqual(U.load_json(self.ns["UPD_STATE"])["checked"], before)
        self.assertTrue(any("checked GitHub: latest release v1.2.0" in l for l in self.logs))

    def test_check_for_updates_up_to_date_and_later_kept(self):
        self.latest("1.0.0")
        self.p.update_later()
        self.check({"version": "1.0.0", "notes": "", "url": ""})
        self.assertEqual(self.p.about_view(), {"phase": "uptodate"})
        st = U.load_json(self.ns["UPD_STATE"])
        self.assertTrue(U.later_on(st, time.time(), "1.0.0"))  # the ask did not undo Later

    def test_check_for_updates_failure_said_in_place_then_cleared(self):
        self.latest("1.0.0")
        self.check(urllib.error.HTTPError(U.LATEST_URL, 403, "rate limit", {}, None))
        view = self.p.about_view()
        self.assertEqual(view["phase"], "checkfail")
        self.assertIn("too many checks", view["error"])
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["latest"]["version"], "1.0.0")  # the last answer kept
        self.check({"version": "1.0.0", "notes": "", "url": ""})  # Try Again
        self.assertEqual(self.p.about_view(), {"phase": "uptodate"})

    def test_check_for_updates_not_while_updating_checking_or_off(self):
        for setup in (lambda: setattr(self.p, "upd_job", {"phase": "download", "version": "1.1.0"}),
                      lambda: setattr(self.p, "upd_check", {"phase": "checking"}),
                      lambda: self.local.__setitem__("updates", False)):
            self.p.upd_job = self.p.upd_check = None
            self.local.clear()
            setup()
            self.assertEqual(self.check({"version": "1.2.0", "notes": "", "url": ""}), [])  # GitHub not asked

    def test_failure_line_and_failed_before(self):
        U.save_json(os.path.join(self.ns["UPD_DIR"], "progress.json"),
                    {"phase": "failed", "version": "1.1.0", "from": "1.0.0", "error": "its installer stopped with an error"})
        self.p.upd_failed = self.p.failed_before()
        self.latest()
        self.assertEqual(self.p.update_view(), {"phase": "failed", "version": "1.1.0", "from": "1.0.0",
                                                "error": "its installer stopped with an error"})
        self.p.update_later()  # dismissed for good, the release itself hidden for the day
        self.assertIsNone(self.p.failed_before())
        self.assertIsNone(self.p.update_view())
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["later_version"], "1.1.0")
        self.newer_out("1.1.1")  # a newer release shows at once
        self.assertEqual(self.p.update_view()["version"], "1.1.1")

    def test_done_line_for_a_while(self):
        self.latest()
        self.p.version = "1.1.0"
        self.p.upd_done = ("1.1.0", time.time())
        self.assertEqual(self.p.update_view(), {"phase": "done", "version": "1.1.0", "notes": "- New"})
        self.assertIsNone(self.p.update_view(time.time() + U.DONE_SHOWN + 1))

    def fake_mod(self, zip_body=None, dictating=None):
        mod = type("M", (), {})()
        for k in ("Failed", "load_json", "save_json", "newer", "plain", "verify", "LATER", "DONE_SHOWN", "later_on",
                  "offered", "CURRENT_SHOWN"):
            setattr(mod, k, getattr(U, k))
        # the real check of the signature, with a throwaway key as the one trusted
        mod.read_package = lambda z, s, v, i: U.read_package(z, s, v, i, TEST_KEYS)

        def download(version, dest, progress, opener=None):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(zip_body)
            with open(dest + ".sig", "wb") as f:
                f.write(S.sign(TEST_PRIVATE, version, zip_body, U))
            progress(len(zip_body))
        mod.download = download
        return mod

    def run_update(self, mod, dictating=lambda: False):
        p = self.p
        p.upd_mod, p.dictating, launched = mod, dictating, []
        p.no_takes = lambda on: launched.append(("no_takes", on))
        p.launch_updater = lambda tree, version, into, zipped: launched.append(("launch", tree, version)) or "proc"
        p.follow_updater = lambda proc, version: launched.append(("follow", proc))
        self.latest()
        self.ns["threading"] = type("T", (), {"Thread": lambda target, args, daemon: type("t", (), {"start": lambda s: target(*args)})()})
        p.update_now()
        return launched

    def test_own_releases_off_installed_equal_shows_nothing(self):
        self.latest("1.0.0")
        self.assertIsNone(self.p.update_view())
        self.p.update_now()
        self.assertIsNone(self.p.upd_job)
        self.assertIsNone(self.p.upd_current)
        self.assertNotIn("seen", U.load_json(self.ns["UPD_STATE"]))

    def test_own_releases_installed_equal_offered_then_already_on_and_seen(self):
        self.local["show_own_releases"] = True
        self.latest("1.0.0")
        self.assertEqual(self.p.update_view(), {"phase": "ready", "version": "1.0.0", "notes": "- New", "current": True})
        started = []
        self.ns["threading"] = type("T", (), {"Thread": lambda **k: started.append(k)})
        self.p.update_now()
        self.assertEqual(started, [])  # nothing downloaded, nothing installed
        self.assertIsNone(self.p.upd_job)
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["seen"], "1.0.0")
        self.assertEqual(self.p.update_view(), {"phase": "current", "version": "1.0.0"})
        self.assertIsNone(self.p.update_view(time.time() + U.CURRENT_SHOWN + 1))  # closed, and stays closed
        self.p.upd_current = None
        self.assertIsNone(self.p.update_view())
        self.latest("1.1.0", seen="1.0.0")  # the next release shows again, even once this copy is it
        self.p.version = "1.1.0"
        self.assertEqual(self.p.update_view()["phase"], "ready")
        self.p.version = "1.2.0"  # installed already past it
        self.assertTrue(self.p.update_view()["current"])

    def test_own_releases_later_works_as_before(self):
        self.local["show_own_releases"] = True
        self.latest("1.0.0")
        self.p.update_later()
        self.assertIsNone(self.p.update_view())
        self.assertEqual(self.p.update_view(time.time() + U.LATER + 5)["phase"], "ready")
        self.assertNotIn("seen", U.load_json(self.ns["UPD_STATE"]))
        self.newer_out("1.0.1")  # the next own release shows at once, Later or not
        self.assertEqual(self.p.update_view(), {"phase": "ready", "version": "1.0.1", "notes": "- Newer"})

    def test_own_releases_installed_older_updates_as_usual(self):
        self.local["show_own_releases"] = True
        self.latest()
        self.assertNotIn("current", self.p.update_view())
        self.run_update(self.fake_mod(b"<html>not a zip</html>"))
        self.assertEqual(self.p.upd_failed["error"], "the download is not a zip file")  # the download was tried
        self.assertIsNone(self.p.upd_current)
        self.assertNotIn("seen", U.load_json(self.ns["UPD_STATE"]))

    def test_own_releases_a_release_installed_by_update_is_marked_seen(self):
        """2026-12-12: Update installed v1.12.1, the panel restarted on it, and the line offered v1.12.1 again (seen
        stayed 1.12.0). The new panel marks its own version seen once it has said it runs; a failed or rolled-back
        update never reaches that, and without show_own_releases seen changes nothing."""
        self.local["show_own_releases"] = True
        self.latest("1.0.0", seen="0.9.0")  # the release just installed; seen still the version updated from
        self.assertEqual(self.p.update_view()["phase"], "ready")  # the bug: offered again after the restart
        U.save_json(os.path.join(self.ns["UPD_DIR"], "progress.json"), {"phase": "starting", "version": "1.0.0"})
        self.p.after_update()
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["seen"], "1.0.0")
        self.assertEqual(self.p.update_view()["phase"], "done")
        self.p.upd_done = None
        self.assertIsNone(self.p.update_view())  # the line is gone, and stays gone
        self.newer_out("1.0.1")  # the next own release shows at once
        self.assertEqual(self.p.update_view()["version"], "1.0.1")
        # failed or rolled back: no start is said, so seen stays
        self.latest("1.0.0", seen="0.9.0")
        U.save_json(os.path.join(self.ns["UPD_DIR"], "progress.json"), {"phase": "failed", "version": "1.0.0"})
        self.p.after_update()
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["seen"], "0.9.0")
        # a seen already past this version is never lowered
        self.latest("1.0.0", seen="1.1.0")
        U.save_json(os.path.join(self.ns["UPD_DIR"], "progress.json"), {"phase": "starting", "version": "1.0.0"})
        self.p.after_update()
        self.assertEqual(U.load_json(self.ns["UPD_STATE"])["seen"], "1.1.0")
        # without show_own_releases the line is as before: only a release newer than this copy
        self.p.upd_done = None
        self.local["show_own_releases"] = False
        self.latest("1.0.0", seen="1.0.0")
        self.assertIsNone(self.p.update_view())
        self.latest("1.1.0", seen="1.0.0")
        self.assertEqual(self.p.update_view()["phase"], "ready")

    def test_update_with_a_bad_download_keeps_this_version(self):
        launched = self.run_update(self.fake_mod(b"<html>not a zip</html>"))
        self.assertEqual([l for l in launched if l[0] != "no_takes"], [])
        self.assertIsNone(self.p.upd_job)
        self.assertEqual(self.p.update_view()["phase"], "failed")
        self.assertEqual(self.p.upd_failed["error"], "the download is not a zip file")
        self.assertFalse(self.p.updating)

    def test_a_wrong_release_zip_is_not_retried_as_the_source_archive(self):
        mod, asked = self.fake_mod(b"<html>not a zip</html>"), []
        first = mod.download
        mod.download = lambda version, dest, progress, *a, **k: asked.append(k) or first(version, dest, progress)
        launched = self.run_update(mod)
        self.assertEqual(asked, [{}])  # one download, no second source
        self.assertEqual([l for l in launched if l[0] != "no_takes"], [])
        self.assertEqual(self.p.upd_failed["error"], "the download is not a zip file")

    def test_update_waits_for_a_take_then_saves_and_hands_over(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, b in release_files("1.1.0").items():
                z.writestr("claude-plus-fa-1.1.0/" + n, b)
        takes = iter([True, True, False])
        phases = []
        self.p.push = lambda: phases.append((self.p.upd_job or {}).get("phase"))
        self.p.reply = Win({"reply.snapshot()": '{"sid": "s1", "boxes": []}'})
        launched = self.run_update(self.fake_mod(buf.getvalue()), dictating=lambda: next(takes))
        self.assertEqual([l[0] for l in launched], ["no_takes", "launch", "follow"])
        self.assertTrue(launched[1][1].endswith("claude-plus-fa-1.1.0"))
        self.assertIn("wait", phases)
        self.assertLess(phases.index("wait"), phases.index("save"))
        self.assertLess(phases.index("save"), phases.index("install"))
        self.assertTrue(self.p.updating)
        r = json.load(open(self.ns["RESTORE_FILE"]))
        self.assertEqual((r["for"], r["from"], r["to"], r["panel"], r["reply"]["sid"]), ("update", "1.0.0", "1.1.0", {"q": "loan"}, "s1"))

    def test_restore_round_trip(self):
        p = self.p
        p.view_at, p.reply_pick, p.visible = None, ("s2", 1234.5), False
        p.upd_started = time.time()
        p.view_closed = (777.0, time.time() - 1)  # the press on Update closed the preview: it counts as open
        snap = {"sid": "s2", "view": "p1", "scroll": 340, "boxes": [{"key": "m1:0", "value": "yes [Image 1]", "sel": [3, 3], "focus": True}]}
        p.reply = Win({"reply.snapshot()": json.dumps(snap)})
        p.save_restore()
        back = self.ns["load_restore"]()
        self.assertFalse(os.path.exists(self.ns["RESTORE_FILE"]))  # read once
        self.assertEqual((back["visible"], back["pick"], back["view"], back["panel"], back["reply"]),
                         (False, ["s2", 1234.5], 777.0, {"q": "loan"}, snap))
        self.assertIsNone(self.ns["load_restore"]())
        p.save_restore()
        self.assertIsNone(self.ns["load_restore"](time.time() + 901))  # too old: a restart long after

    def test_restored_into_each_window_once_it_is_up(self):
        p = self.p
        p.restoring = {"panel": {"q": "loan"}, "reply": {"sid": "s1"}, "view": 55.0}
        p.reply_ready, p.view_ready = False, True
        U.save_json(os.path.join(self.ns["UPD_DIR"], "progress.json"), {"phase": "install", "version": "1.0.0"})
        p.after_update()
        self.assertEqual(p.window.calls, ['app.restore({"q": "loan"})'])
        self.assertEqual(p.upd_done[0], "1.0.0")
        self.assertTrue(U.started(self.ns["UPD_DIR"], "1.0.0"))
        p.restore_parts()
        self.assertEqual(p.reply.calls, [])  # its page is not up yet
        p.reply_ready = True
        p.strip_now, p.strip_items = (0, 0, 10, 10), [{"at": 55.0}]
        p.restore_parts()
        self.assertEqual(p.reply.calls, ['reply.restore({"sid": "s1"})'])
        self.assertEqual(p.shown, [55.0])
        self.assertIsNone(p.restoring)


class Handover(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.path = os.path.join(self.d, "hidden-terminals.json")

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_the_next_panel_takes_them_on(self):
        T.save([(1, 2)], self.path, handover=True)
        self.assertEqual(T.handed_over(self.path), [(1, 2)])
        self.assertEqual(T.watch(0, self.path, "x", 5, up=lambda m: True, sleep=lambda s: None), 0)
        self.assertEqual(T.load(self.path), [(1, 2)])  # kept for the next panel

    def test_no_next_panel_shows_them(self):
        T.save([(1, 2)], self.path, handover=True)
        self.assertEqual(T.watch(0, self.path, "x", 0, up=lambda m: False, sleep=lambda s: None), 0)
        self.assertEqual(T.load(self.path), [])  # restore() ran: the record is gone

    def test_an_ordinary_quit_shows_them_at_once(self):
        T.save([(1, 2)], self.path)
        self.assertIsNone(T.handed_over(self.path))
        T.watch(0, self.path, "x", 5, up=lambda m: True, sleep=lambda s: None)
        self.assertEqual(T.load(self.path), [])

    def test_the_updater_marks_the_record(self):
        home = self.d
        path = os.path.join(home, ".claude", "state", "agent-panel", "hidden-terminals.json")
        T.save([(3, 4)], path)
        U.mark_handover(home)
        self.assertEqual(T.handed_over(path), [(3, 4)])


class Release(unittest.TestCase):
    """tools/release.py's own logic (its git steps are the maintainer's to run)."""

    def test_bump_and_notes(self):
        R = load("release_tool", os.path.join(HERE, "release.py"))
        self.assertEqual([R.bump("1.2.3", p) for p in ("patch", "minor", "major")], ["1.2.4", "1.3.0", "2.0.0"])
        with self.assertRaises(ValueError):
            R.bump("1.2", "patch")
        self.assertEqual(R.notes(["Fix the strip", "Release v1.0.1", ""], "1.0.2", False),
                         "Changes since the last release:\n\n- Fix the strip\n")
        self.assertEqual(R.notes([], "1.0.1", True), "First release with in-app updates.\n")

    def test_the_release_zip_holds_the_install_and_nothing_else(self):
        R = load("release_tool", os.path.join(HERE, "release.py"))
        self.assertEqual(R.manifest_sources('X = 1\nMANIFEST = (("a.py", ".claude/a.py", "early"), ("d", ".claude/d", "panel"))'),
                         ["a.py", "d"])
        d = tmpdir()
        try:
            out = R.build_zip("v1.5.0", os.path.join(d, "r.zip"))  # the real tag, cut from its committed files
            with zipfile.ZipFile(out) as z:
                names = z.namelist()
            top = "claude-plus-fa-v1.5.0/"
            self.assertTrue(all(n.startswith(top) for n in names))
            for want in U.EXPECTED + ("uninstall.cmd", "README.md", "LICENSE"):
                self.assertIn(top + want, names)
            for n in names:
                self.assertFalse(re.search(r"(^|/)(\.git|\.env|log\.txt|handoff\.md|trials\.md|memory\.md|tests?|tools|archive|docs)(/|$)", n), n)
            tree = U.verify(out, "1.5.0", os.path.join(d, "x"))  # and the updater accepts it as a release
            self.assertTrue(os.path.isfile(os.path.join(tree, "install.py")))
            # the tag's own MANIFEST (a file added since is in the zip of the next release, not of this old tag)
            for src in R.manifest_sources(R.git("show", "v1.5.0:agent-panel-update.py")):
                self.assertTrue(os.path.exists(os.path.join(tree, src)), src)
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ----- the reply page in headless Edge -----
def reply_harness():
    return load("test_reply_harness", os.path.join(HERE, "test-reply.py"))


SNAP_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const r1 = n => !!(n.nodeType === 1 ? n : n.parentNode).closest("#replies .ansrow");
(async () => {
  const many = Array.from({length: 40}, (_, i) => "Paragraph " + i + " of the reply.").join("\n\n");
  const state = {sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: many}], answers: {}, selections: [], note: "",
    pins: [{id: "p1", label: "pinned", when: "09:00", text: "First pinned paragraph.\n\nSecond pinned paragraph."}]};
  reply.show(state);
  await later(50);
  const o = {};
  const SNAP = %s;
  if (!SNAP) {
    showView("p1");
    await later(30);
    document.querySelectorAll("#replies .para")[1].click();
    await later(30);
    const t = document.activeElement;
    t.value = "keep this [Image 1] here";
    t.dispatchEvent(new Event("input", {bubbles: true}));
    t.setSelectionRange(5, 9);
    document.body.scrollTop = 0;
    o.snap = JSON.parse(reply.snapshot());
  } else {
    reply.restore(SNAP);
    await later(80);
    const rows = [...document.querySelectorAll("#replies .ansrow")];
    o.view = typeof view === "string" ? view : null;
    o.boxes = rows.map(r => [r.dataset.for, r.firstChild.value, ...selOf(r.firstChild), r.firstChild === document.activeElement]);
    const sel = getSelection();  // the caret drawn where it was, not only remembered
    o.drawn = sel.rangeCount ? [sel.anchorNode && r1(sel.anchorNode), sel.toString()] : null;
    o.whole = !!document.querySelector("#whole.made:not([hidden])");
    o.dictating = reply.dictating();
  }
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


class ReplyPage(unittest.TestCase):
    """The reply window's page: what is open saved by snapshot(), and put back by restore() in a fresh page."""

    @classmethod
    def setUpClass(cls):
        cls.h = reply_harness()
        if not cls.h.EDGE:
            raise unittest.SkipTest("Microsoft Edge is not installed")
        cls.first = cls.h.page_run(SNAP_TEST.replace("%s", "null"))
        cls.second = cls.h.page_run(SNAP_TEST.replace("%s", json.dumps(cls.first.get("snap"))))

    def test_no_error(self):
        self.assertNotIn("error", self.first)
        self.assertNotIn("error", self.second)

    def test_saved(self):
        s = self.first["snap"]
        self.assertEqual((s["sid"], s["view"]), ("s1", "p1"))
        self.assertEqual([b["whole"] for b in s["boxes"]], [False, True])  # the paragraph's box, the whole reply's
        b = s["boxes"][0]
        self.assertEqual((b["value"], b["sel"], b["focus"]), ("keep this [Image 1] here", [5, 9], True))

    def test_restored_in_a_fresh_page(self):
        o = self.second
        self.assertEqual(o["view"], "p1")
        key = self.first["snap"]["boxes"][0]["key"]
        self.assertEqual(o["boxes"], [[key, "keep this [Image 1] here", 5, 9, True]])
        self.assertEqual(o["drawn"], [True, "this"])
        self.assertTrue(o["whole"])
        self.assertFalse(o["dictating"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
