# Unit tests for Field Agents' Rename (a card's right-click menu), its Python half in agent-panel.pyw § Rename and
# Panel.rename():
#   - the lines written are /rename's own two (custom-title, agent-name), measured on Claude Code 2.1.334;
#   - a closed session: the two lines appended to its transcript in one write through an append-only handle; the bytes
#     already there never change, a missing final newline is added first, a missing file is refused;
#   - an open session: /rename typed into its console (fake here: nothing is typed anywhere) only while it is idle and
#     its prompt shows empty (Claude Code's placeholder of a session with no prompt yet counts as empty); asking,
#     working, text typed, no prompt box, an unreadable console and a name not taken in time are refused, said why;
#   - the screen reader: the live prompt box (the last '❯' row under a rule), typed text, the placeholder, a menu;
#   - the card's title and the scan cache take the new name at once.
# Run: python -I tools/test-rename.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): the § Rename block and
# Panel.rename() are taken out by text and ast. Transcripts are made-up files in a temp folder with the
# claude-plus-test- prefix, removed after.
import ast, ctypes, ctypes.wintypes as wt, json, os, re, shutil, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SID = "5482cea2-2dcd-499c-89ff-13c510925cb8"


def panel():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    a, b = src.index("# ---------- Rename:"), src.index("\ndef session_procs(")
    ns = {"ctypes": ctypes, "wt": wt, "json": json, "os": os, "re": re, "time": time, "threading": threading,
          "console_lock": threading.Lock(), "CLAUDE": tempfile.gettempdir()}
    exec(compile(src[a:b], "agent-panel.pyw", "exec"), ns)
    # as the running panel has them: a later def of the same name anywhere in the file replaces the block's own
    last = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    own = [last[n.name] for n in ast.parse(src[a:b]).body if isinstance(n, ast.FunctionDef)]
    exec(compile(ast.Module(body=own, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("ok", "err", "short") or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in ("LAUNCH_WAIT", "FRESH_RENAME_WAIT") for t in n.targets)]
    got = [f for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Panel" for f in c.body
           if isinstance(f, ast.FunctionDef) and f.name in ("rename", "fresh_ready")]
    assert len(got) == 2, "Panel.rename() and fresh_ready() not found once each"
    exec(compile(ast.Module(body=keep + got, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


P = panel()

# the screens as console_rows() read them from a real Claude Code (trials.md 2026-12-02), cut to what matters
RULE = "─" * 60
EMPTY = ["❯ Reply with the single word ok.", "", "● ok", RULE + " Alpha One ─", "❯", RULE,
         "  Haiku 5.5  ·  ctx █░░░░░░░░░ 7%"]
TYPED = [RULE, "❯\xa0half a thought", RULE]
WRAPPED = [RULE, "❯ first line of it", "  and its second line", RULE]
FRESH = [RULE, '❯\xa0Try "fix lint errors"', RULE]
MENU = ["❯ /model", "  Select model", "  ❯ 1. Default", "    2. Opus"]
NO_CLOSE = [RULE, "❯ something", "  and no rule under it"]


class Fake:
    """Panel as rename() uses it: sessions, the cache, the launch record, the lock, push()."""
    def __init__(self, s, first="a first prompt"):
        self.s, self.returns, self.launched, self.opening, self.pushed = s, {}, {}, threading.Lock(), 0
        self.cache = {s["path"]: {"title": s["title"], "first": first}}

    def find(self, sid):
        return self.s if sid == self.s["id"] else None

    def push(self):
        self.pushed += 1

    def held(self, s):  # a closed card kept by its typed name (test-new-session.py): none here, all these run
        return None


class Console:
    """console_rows, console_type and session_name as rename() calls them: a screen, what was typed, the name the
    session file shows once typed (or never)."""
    def __init__(self, rows=EMPTY, takes=True):
        self.rows, self.takes, self.typed, self.name = rows, takes, [], "old"

    def install(self):
        P["console_rows"] = lambda pid: self.rows
        P["console_type"] = self.type
        P["session_name"] = lambda pid: self.name

    def type(self, pid, text):
        self.typed.append((pid, text))
        if self.takes:
            self.name = text[len("/rename "):]
        return True


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="claude-plus-test-rename-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.path = os.path.join(self.root, SID + ".jsonl")
        self.body = (json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}, "sessionId": SID}) +
                     "\n" + json.dumps({"type": "custom-title", "customTitle": "Old", "sessionId": SID}) + "\n")
        with open(self.path, "w", encoding="utf-8", newline="") as f:
            f.write(self.body)
        self.s = {"id": SID, "path": self.path, "title": "Old", "name": None, "status": None, "pid": None}
        self.me = Fake(self.s)
        P["running"] = lambda: {}
        P["RENAME_WAIT"] = 0.3

    def live(self, status="idle", waiting=None):
        P["running"] = lambda: {SID: {"status": status, "pid": 4242, "waiting": waiting}}
        self.s.update(status=status, pid=4242, name="old")

    def tail(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()


class Lines(unittest.TestCase):
    def test_title_lines_are_renames_own(self):
        self.assertEqual(P["title_lines"](SID, "Delta Four Çağrı 🚀"),
                         '{"type":"custom-title","customTitle":"Delta Four Çağrı 🚀","sessionId":"%s"}\n'
                         '{"type":"agent-name","agentName":"Delta Four Çağrı 🚀","sessionId":"%s"}\n' % (SID, SID))

    def test_clean_name(self):
        self.assertEqual(P["clean_name"]("  two\n lines\tand\x07 a bell "), "two lines and a bell")
        self.assertEqual(P["clean_name"](None), "")

    def test_keys(self):
        recs = P["key_records"]("a🚀")
        self.assertEqual(len(recs), 6)  # "a" and the emoji's two UTF-16 units, each pressed and released
        self.assertEqual([r.Event.KeyEvent.bKeyDown for r in recs], [1, 0, 1, 0, 1, 0])
        self.assertEqual("".join(r.Event.KeyEvent.uChar for r in recs[::2]), "a" + chr(0xD83D) + chr(0xDE80))
        enter = P["key_records"]("", enter=True)
        self.assertEqual([(r.Event.KeyEvent.wVirtualKeyCode, r.Event.KeyEvent.uChar) for r in enter],
                         [(0x0D, "\r"), (0x0D, "\r")])


class Screen(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(P["screen_prompt_text"](EMPTY), "")

    def test_typed(self):
        self.assertEqual(P["screen_prompt_text"](TYPED), "half a thought")
        self.assertEqual(P["screen_prompt_text"](WRAPPED), "first line of it and its second line")

    def test_placeholder_reads_as_text(self):
        self.assertEqual(P["screen_prompt_text"](FRESH), 'Try "fix lint errors"')
        self.assertTrue(P["PLACEHOLDER"].match(P["screen_prompt_text"](FRESH)))

    def test_no_prompt_box(self):
        self.assertIsNone(P["screen_prompt_text"](MENU))
        self.assertIsNone(P["screen_prompt_text"](NO_CLOSE))
        self.assertIsNone(P["screen_prompt_text"]([]))


class Append(Base):
    def test_appends_and_keeps_what_was_there(self):
        self.assertTrue(P["append_once"](self.path, P["title_lines"](SID, "New")))
        t = self.tail()
        self.assertTrue(t.startswith(self.body))
        self.assertEqual(t[len(self.body):], P["title_lines"](SID, "New"))

    def test_missing_newline_added_first(self):
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            f.write('{"type":"cut"')
        P["append_once"](self.path, "x\n")
        self.assertTrue(self.tail().endswith('{"type":"cut"\nx\n'))

    def test_missing_file(self):
        self.assertFalse(P["append_once"](os.path.join(self.root, "gone.jsonl"), "x\n"))
        self.assertFalse(os.path.exists(os.path.join(self.root, "gone.jsonl")))


class RenameClosed(Base):
    def test_closed_appends_and_card_follows(self):
        r = P["rename"](self.me, SID, "  New  name ")
        self.assertFalse(r["err"], r)
        self.assertEqual(r["title"], "New name")
        self.assertEqual(self.tail(), self.body + P["title_lines"](SID, "New name"))
        self.assertEqual(self.s["title"], "New name")
        self.assertEqual(self.me.cache[self.path]["title"], "New name")
        self.assertEqual(self.me.pushed, 1)

    def test_empty_refused(self):
        r = P["rename"](self.me, SID, "   ")
        self.assertTrue(r["err"])
        self.assertEqual(self.tail(), self.body)

    def test_gone(self):
        self.assertTrue(P["rename"](self.me, "other", "x")["err"])

    def test_just_launched_waits(self):
        self.me.launched[SID] = time.time()
        r = P["rename"](self.me, SID, "New")
        self.assertTrue(r["err"])
        self.assertEqual(self.tail(), self.body)

    def test_on_codex(self):
        self.me.returns[SID] = {"via": "Codex", "open": True}
        r = P["rename"](self.me, SID, "New")
        self.assertIn("Codex", r["t"])
        self.assertEqual(self.tail(), self.body)

    def test_unwritable(self):
        os.remove(self.path)
        self.assertTrue(P["rename"](self.me, SID, "New")["err"])


class RenameOpen(Base):
    def run_with(self, console, **live):
        console.install()
        self.live(**live)
        return P["rename"](self.me, SID, "Fresh Name")

    def test_idle_empty_types_rename(self):
        c = Console()
        r = self.run_with(c)
        self.assertFalse(r["err"], r)
        self.assertEqual(c.typed, [(4242, "/rename Fresh Name")])
        self.assertEqual(self.tail(), self.body)  # an open session's transcript is never written by the panel
        self.assertEqual((self.s["title"], self.s["name"]), ("Fresh Name", "Fresh Name"))

    def test_busy_refused(self):
        c = Console()
        r = self.run_with(c, status="busy")
        self.assertIn("working", r["t"])
        self.assertEqual(c.typed, [])

    def test_asking_refused(self):
        c = Console()
        r = self.run_with(c, status="waiting", waiting="permission")
        self.assertIn("asking", r["t"])
        self.assertEqual(c.typed, [])

    def test_typed_text_refused(self):
        c = Console(TYPED)
        r = self.run_with(c)
        self.assertIn("typed", r["t"])
        self.assertEqual(c.typed, [])

    def test_menu_refused(self):
        c = Console(MENU)
        self.assertIn("not showing", self.run_with(c)["t"])
        self.assertEqual(c.typed, [])

    def test_unreadable_refused(self):
        c = Console(None)
        self.assertTrue(self.run_with(c)["err"])
        self.assertEqual(c.typed, [])

    def test_placeholder_without_prompt_counts_empty(self):
        self.me.cache[self.path]["first"] = None
        c = Console(FRESH)
        self.assertFalse(self.run_with(c)["err"])
        self.assertEqual(len(c.typed), 1)

    def test_placeholder_words_after_a_prompt_refused(self):
        c = Console(FRESH)
        self.assertTrue(self.run_with(c)["err"])
        self.assertEqual(c.typed, [])

    def test_not_taken(self):
        c = Console(takes=False)
        r = self.run_with(c)
        self.assertIn("did not take", r["t"])
        self.assertEqual(self.s["title"], "Old")


class RenameNewCard(Base):
    def test_named_once_its_prompt_shows(self):
        """A card the "+" menu started (a placeholder, no transcript yet): fresh_ready() reads its screen first."""
        self.me.fresh = {SID: {"failed": None, "proc": None}}
        self.me.fresh_ready = lambda s: P["fresh_ready"](self.me, s, wait=1)
        self.me.cache = {}
        self.s.update(placeholder=True, distro=None, folder="alpha")
        c = Console(FRESH)
        c.install()
        self.live()
        r = P["rename"](self.me, SID, "Fresh Name")
        self.assertFalse(r["err"], r)
        self.assertEqual(c.typed, [(4242, "/rename Fresh Name")])
        self.assertEqual(self.s["title"], "Fresh Name")


class Definitions(unittest.TestCase):
    def test_no_top_level_function_defined_twice(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            names = [n.name for n in ast.parse(f.read()).body
                     if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])


class Names(unittest.TestCase):
    """The name a session goes by is one the user gave: Claude Code 2.1.337 writes a made-up one at every start
    (nameSource "derived", "<folder>-<2 hex>", new at each resume) that no terminal title shows (trials.md
    2026-12-05). running() in the panel and claude_name() in the limit window leave it out."""
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-rename-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude", "sessions"))
        for pid, sid, name, source in ((101, "a", "project-d5", "derived"), (102, "b", "Delta Four", "user"),
                                       (103, "c", "Older", None)):
            o = {"pid": pid, "sessionId": sid, "cwd": "C:\\work", "status": "idle", "name": name}
            if source:
                o["nameSource"] = source
            with open(os.path.join(self.home, ".claude", "sessions", "%d.json" % pid), "w", encoding="utf-8") as f:
                json.dump(o, f)

    def test_panel_running(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("running", "json_of")]
        ns = {"os": os, "json": json, "CLAUDE": os.path.join(self.home, ".claude"), "alive": lambda pid: True,
              "is_voice": lambda o: False, "is_test_dir": lambda c: False, "KEEPING": set(), "_json_read": {}}
        exec(compile(ast.Module(body=fn, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        got = {sid: o["name"] for sid, o in ns["running"]().items()}
        self.assertEqual(got, {"a": None, "b": "Delta Four", "c": "Older"})

    def test_limit_window_claude_name(self):
        with open(os.path.join(ROOT, "glm-fallback.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "claude_name"]
        ns = {"os": os, "json": json, "HOME": self.home}
        exec(compile(ast.Module(body=fn, type_ignores=[]), "glm-fallback.py", "exec"), ns)
        self.assertEqual([ns["claude_name"](p) for p in (101, 102, 103, 999)], ["", "Delta Four", "Older", ""])


if __name__ == "__main__":
    unittest.main(verbosity=1)
