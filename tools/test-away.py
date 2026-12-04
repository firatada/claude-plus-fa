# Unit tests for a session folder that is away, not deleted: its drive letter or network share is not there now
# (Google Drive for desktop not running, a network or removable drive unplugged), or the cloud folder holding it
# (Google Drive's My Drive, OneDrive by its own variables or folder name, Dropbox, iCloud Drive) is missing. Such a
# card stays in the main list with the cause as its flag, and opening it starts nothing and says what to start.
# Run: python -I tools/test-away.py   (needs node for the page's half)
# The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are taken out by
# ast. Paths are made up; the real file system is touched only to find a drive letter this PC does not have and to
# check a throwaway claude-plus-test- folder that was removed. No app is started, stopped or asked.
import ast, json, os, re, shutil, string, subprocess, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
NAMES = ("GDRIVE_TOP", "ONEDRIVE_VARS", "CLOUD_KIND", "AWAY_KEEP", "_away", "cloud_app", "away_cause", "away_of",
         "folder_exists", "away_err")


def pyw_functions(*names, cls_methods=()):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    for c in tree.body:
        if isinstance(c, ast.ClassDef):
            keep += [m for m in c.body if isinstance(m, ast.FunctionDef) and m.name in cls_methods]
    ns = {"os": os, "re": re, "time": time, "json": json,
          "drive_mount": lambda: None, "mapped_letters": lambda: set()}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


def absent_letter():
    """A drive letter this PC does not have now (from the end of the alphabet, where nothing usually sits)."""
    for c in reversed(string.ascii_uppercase[3:]):
        if not os.path.isdir(c + ":\\"):
            return c
    raise unittest.SkipTest("every drive letter is in use")


def fake_isdir(*there):
    have = {os.path.normcase(p.rstrip("\\")) for p in there}
    return lambda p: os.path.normcase(str(p).rstrip("\\")) in have


class Cause(unittest.TestCase):
    """away_cause(): which cause, the flag, the short line and the refusal, word for word."""

    def setUp(self):
        self.cause = pyw_functions(*NAMES)["away_cause"]

    def test_google_drive_letter_absent(self):
        got = self.cause(r"G:\My Drive\Clients\Example", isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount=None)
        self.assertEqual(got["flag"], "Google Drive not running")
        self.assertEqual(got["why"], "Google Drive is not running")
        self.assertEqual(got["say"], "Google Drive is not running, so G:\\My Drive is not there. "
                                     "Start Google Drive, then open this again.")
        got = self.cause("G:/Shared drives/Team", isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount=None)
        self.assertIn("G:\\Shared drives is not there", got["say"])

    def test_google_drive_by_its_set_letter(self):
        # an administrator's DefaultMountPoint: a localised top folder name still reads as Google Drive's
        got = self.cause(r"H:\Meine Ablage\x", isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount="H")
        self.assertEqual(got["flag"], "Google Drive not running")

    def test_drive_letter_absent(self):
        got = self.cause(r"E:\Work\site", isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount=None)
        self.assertEqual(got["flag"], "drive E: not connected")
        self.assertEqual(got["say"], "Drive E: is not connected. Connect it, then open this again.")

    def test_mapped_network_drive_absent(self):
        got = self.cause(r"z:\projects\a", isdir=fake_isdir("C:\\"), env={}, mapped={"Z"}, mount=None)
        self.assertEqual(got["flag"], "network drive Z: not connected")
        self.assertEqual(got["why"], "Network drive Z: is not connected")

    def test_network_share_absent(self):
        got = self.cause(r"\\server\share\proj", isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount=None)
        self.assertEqual(got["flag"], "network folder not reachable")
        self.assertEqual(got["say"], "\\\\server\\share is not reachable. Connect to its network, then open this again.")

    def test_present_letter_folder_gone_is_deleted(self):
        self.assertIsNone(self.cause(r"D:\Work\gone", isdir=fake_isdir("C:\\", "D:\\", r"D:\Work"), env={},
                                     mapped=set(), mount=None))
        self.assertIsNone(self.cause(r"\\server\share\gone", isdir=fake_isdir(r"\\server\share"), env={},
                                     mapped=set(), mount=None))

    def test_mirrored_my_drive_missing(self):
        got = self.cause(r"C:\Users\me\My Drive\notes", isdir=fake_isdir("C:\\", r"C:\Users", r"C:\Users\me"),
                         env={}, mapped=set(), mount=None)
        self.assertEqual(got["flag"], "Google Drive folder missing")
        self.assertEqual(got["say"], "Google Drive's folder, C:\\Users\\me\\My Drive, is not there. "
                                     "Start Google Drive and sign in, then open this again.")

    def test_onedrive_variable_root_missing(self):
        env = {"OneDriveCommercial": r"C:\Users\me\Work Cloud"}  # a root not named OneDrive: only the variable knows it
        got = self.cause(r"C:\Users\me\Work Cloud\deck", isdir=fake_isdir("C:\\", r"C:\Users\me"), env=env,
                         mapped=set(), mount=None)
        self.assertEqual(got["flag"], "OneDrive folder missing")
        self.assertIn("C:\\Users\\me\\Work Cloud, is not there", got["say"])
        self.assertIsNone(self.cause(r"C:\Users\me\Work Cloud\deck", isdir=fake_isdir("C:\\", r"C:\Users\me\Work Cloud"),
                                     env=env, mapped=set(), mount=None))  # the root there, the folder not: deleted

    def test_cloud_folders_by_name(self):
        cases = {r"C:\Users\me\OneDrive - Example Co\a": "OneDrive", r"C:\Users\me\Dropbox\a": "Dropbox",
                 r"C:\Users\me\Dropbox (Team)\a": "Dropbox", r"C:\Users\me\iCloudDrive\a": "iCloud Drive"}
        for path, app in cases.items():
            got = self.cause(path, isdir=fake_isdir("C:\\", r"C:\Users\me"), env={}, mapped=set(), mount=None)
            self.assertEqual(got["flag"], app + " folder missing", path)

    def test_outermost_cloud_folder_decides(self):
        # OneDrive is there and holds a folder named Dropbox that was deleted: deleted, not Dropbox missing
        self.assertIsNone(self.cause(r"C:\Users\me\OneDrive\Dropbox\x", isdir=fake_isdir("C:\\", r"C:\Users\me\OneDrive"),
                                     env={}, mapped=set(), mount=None))

    def test_kind_picks_the_guide_block(self):
        # the kind names the block of the page's "How to avoid this" guide shown first
        def kind(p, mapped=()):
            return self.cause(p, isdir=fake_isdir("C:\\"), env={}, mapped=set(mapped), mount=None)["kind"]
        self.assertEqual(kind(r"G:\My Drive\x"), "gdrive")
        self.assertEqual(kind(r"C:\Users\u\My Drive\x"), "gdrive")
        self.assertEqual(kind(r"C:\Users\u\OneDrive - Example\x"), "onedrive")
        self.assertEqual(kind(r"C:\Users\u\Dropbox\x"), "dropbox")
        self.assertEqual(kind(r"C:\Users\u\iCloudDrive\x"), "icloud")
        self.assertEqual(kind(r"Z:\x", mapped=("Z",)), "network")
        self.assertEqual(kind(r"\\host\share\x"), "network")
        self.assertEqual(kind(r"E:\x"), "drive")

    def test_nothing_to_go_on(self):
        for p in ("", None, "relative\\path", "C:"):
            self.assertIsNone(self.cause(p, isdir=fake_isdir("C:\\"), env={}, mapped=set(), mount=None))

    def test_real_absent_letter_and_real_deleted_folder(self):
        letter = absent_letter()
        got = self.cause(letter + r":\My Drive\x", env={}, mapped=set(), mount=None)
        self.assertEqual(got["flag"], "Google Drive not running")
        gone = tempfile.mkdtemp(prefix="claude-plus-test-away-")
        shutil.rmtree(gone)
        self.assertIsNone(self.cause(gone, env={}, mapped=set(), mount=None))


class Panel(unittest.TestCase):
    """The card's state, a click, a double click and Back to Claude on a closed session whose folder is away."""

    def setUp(self):
        self.ns = pyw_functions(*NAMES, cls_methods=("click", "open"))
        self.ns.update(err=lambda t: {"t": t, "err": True}, ok=lambda t: {"t": t, "err": False})
        self.letter = absent_letter()
        self.started = []
        ns = self.ns

        class P:
            returns = {}
            used = 0

            def unpin(self, sid):
                pass

            def find(self, sid):
                return self.s

        self.p = P()
        self.p.click = ns["click"].__get__(self.p)
        self.p.open = ns["open"].__get__(self.p)

    def session(self, cwd, status=""):
        self.p.s = {"id": "a", "cwd": cwd, "distro": "", "status": status, "title": "t"}
        self.ns["_away"].clear()
        return self.p.s

    def test_double_click_and_click_refuse_with_the_cause(self):
        self.session(self.letter + r":\My Drive\Clients\Example")
        say = ("Google Drive is not running, so %s:\\My Drive is not there. Start Google Drive, then open this again."
               % self.letter)
        # before any lock or launch: nothing is started; the refusal names the guide block to show first
        self.assertEqual(self.p.open("a"), {"t": say, "err": True, "avoid": "gdrive"})
        self.assertEqual(self.p.click("a"), {"t": say, "err": True, "avoid": "gdrive"})

    def test_deleted_folder_keeps_its_words(self):
        gone = tempfile.mkdtemp(prefix="claude-plus-test-away-")
        shutil.rmtree(gone)
        self.session(gone)
        self.assertEqual(self.p.click("a"), {"t": "Its folder was deleted. Hide or delete it from its menu.",
                                             "err": True})
        self.assertIsNone(self.p.open("a"))

    def test_away_of_reuses_its_answer_for_a_while(self):
        s = self.session(self.letter + r":\Work")
        calls = []
        real = self.ns["away_cause"]
        self.ns["away_cause"] = lambda p: calls.append(p) or real(p, env={}, mapped=set(), mount=None)
        a = self.ns["away_of"](s, now=100)
        self.assertEqual(a["flag"], "drive %s: not connected" % self.letter)
        self.ns["away_of"](s, now=100 + self.ns["AWAY_KEEP"] - 1)
        self.assertEqual(len(calls), 1)
        self.ns["away_of"](s, now=100 + self.ns["AWAY_KEEP"])  # the drive may be back by the next scan
        self.assertEqual(len(calls), 2)
        self.assertIsNone(self.ns["away_of"](dict(s, distro="Ubuntu")))


class ReplyLink(unittest.TestCase):
    """A link in the Reply window (its head's folder too) to a folder on a drive that is not there says why."""

    def test_link_note_names_the_cause(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_reply", os.path.join(ROOT, "agent-reply.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ns = pyw_functions(*NAMES, cls_methods=("link",))
        letter = absent_letter()

        class Api:
            _p = type("P", (), {"reply_mod": mod})()
        link = ns["link"].__get__(Api())
        self.assertEqual(link("file:///%s:/My%%20Drive/x" % letter), {"note": "Google Drive is not running"})
        gone = tempfile.mkdtemp(prefix="claude-plus-test-away-")
        shutil.rmtree(gone)
        self.assertEqual(link(gone), {"note": mod.LINK_MISSING})


class Page(unittest.TestCase):
    """The page keeps an away card in the main list, as a usable card, with the cause as its flag."""

    def test_main_list_and_flag(self):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            html = f.read()
        code = "\n".join(re.search(p, html).group(0) for p in (r"const aside = [^\n]*", r"const usable = [^\n]*"))
        code += "\n" + html[html.index("const flagsOf = "):html.index("// how long a new session's card stays marked")]
        sessions = [{"id": "away", "here": False, "away": {"flag": "Google Drive not running"}},
                    {"id": "gone", "here": False, "away": None}, {"id": "ok", "here": True, "away": None},
                    {"id": "hid", "here": False, "away": {"flag": "drive E: not connected"}, "hidden": True}]
        js = code + "\nconst all = %s;\nconsole.log(JSON.stringify(all.map(s => [s.id, !!aside(s), usable(s), " \
                    "flagsOf(s)])));" % json.dumps(sessions)
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out, [["away", False, True, "Google Drive not running"],
                               ["gone", True, False, "folder deleted"],
                               ["ok", False, True, ""],
                               ["hid", True, True, "hidden · drive E: not connected"]])

    def test_guide_puts_the_case_at_hand_first(self):
        # "How to avoid this": one block per place, the one for the refusal's kind first, the rest in their order;
        # a drive letter of any other kind starts with the network block. A stub document stands in for the DOM.
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            html = f.read()
        code = html[html.index("const AVOID = {"):html.index("// the refusal for a folder that is away gets")]
        stub = """const document = {createElement: tag => ({tag, kids: [], className: "", textContent: "",
          append(...k) { this.kids.push(...k); }})};"""
        js = stub + code + """
const order = k => avoidGuide(k).kids.map(sec => sec.kids[0].textContent);
const fixes = avoidGuide("gdrive").kids.map(sec => sec.kids.filter(p => p.className === "fix").length);
console.log(JSON.stringify({gdrive: order("gdrive"), dropbox: order("dropbox"), drive: order("drive"), fixes,
                           all: Object.values(AVOID).flatMap(([h, ls]) => ls).join(" | ")}));"""
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, encoding="utf-8", check=True).stdout)
        names = ["Google Drive", "OneDrive", "Dropbox", "iCloud for Windows", "Box Drive", "A network or other drive"]
        self.assertEqual(out["gdrive"], names)
        self.assertEqual(out["dropbox"], ["Dropbox"] + [n for n in names if n != "Dropbox"])
        self.assertEqual(out["drive"][0], "A network or other drive")
        self.assertEqual(out["fixes"], [1] * len(names))  # every block has its one step to take
        for label in ("“Mirror files”", "“Always keep on this device”", "“Make available offline”",
                      "“Reconnect at sign-in”", r"C:\Users\<you>\My Drive"):
            self.assertIn(label, out["all"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
