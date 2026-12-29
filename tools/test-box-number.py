# A pasted picture's number on its strip card before the Enter (asked 2026-12-28: the terminal says [Image #67] in
# the input box while the card shows no number until the prompt is sent, since the transcript has it only then).
# Fails on the code before: the readers, the watcher and the paste key's records did not exist, a claim did not
# exist in the keeper, the card had no provisional number.
#
#   python -I tools/test-box-number.py
#
# The .pyw is never imported (its one-instance mutex would raise the running panel): functions and Panel methods are
# taken out by ast. BOX_NUMBER_SHOTS=<folder> keeps a picture of each card state from the page test.
import ast, base64, ctypes, http.server, importlib.util, io, json, os, shutil, socket, sys, tempfile, threading, time
import runpy, types, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
HTML = os.path.join(ROOT, "agent-shots.html")
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
SHOTS = os.environ.get("BOX_NUMBER_SHOTS")
sys.path.insert(0, os.path.join(sys.prefix, "Lib", "site-packages"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sh = load("sh", "agent-panel-shots.py")
pp = load("pp", "agent-panel-paste.py")
from PIL import Image

READERS = ("prompt_rows", "screen_prompt_text", "box_marks", "new_marks", "box_numbers", "pasted_pictures",
           "shot_pastes")
CONSTS = ("PROMPT_RULE", "PROMPT_ROW", "IMAGE_MARK", "IMAGE_CUT", "PICTURE_EXT", "BOX_LOOKS", "BOX_EVERY", "BOX_GONE",
          "BOX_MAX", "BOX_STALE")
WATCHER = ("watch_boxes", "box_poke", "box_wait", "box_session", "box_read", "box_turn", "box_records", "box_sent",
           "box_add", "box_drop", "box_log", "box_look", "box_set", "box_changed", "box_watch", "boxed_for")


def take(funcs=(), consts=(), methods=(), **extra):
    """The named top-level functions and constants, and Panel's named methods as a class P."""
    names = lambda t: [getattr(t, "id", "")] + [getattr(e, "id", "") for e in getattr(t, "elts", [])]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(x in consts for t in n.targets for x in names(t))]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in funcs]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    import re
    ns.setdefault("re", re)
    ns.setdefault("os", os)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


R = take(READERS, CONSTS)
RULE = "─" * 60
# the prompt box as Claude Code 2.1.358 draws it (tools/box-number-trial.py read these through console_rows())
ONE = ["● ok", "", RULE, "❯ [Image #1] ", RULE, "  ? for shortcuts"]
TWO = [RULE, "❯ [Image #2] [Image #3] Two pictures for you.", RULE, "  ? for shortcuts"]
WRAPPED = [RULE, "❯ a long line of words that runs to the edge of the box and [Image #6",
           "  7] goes on here", RULE]
WRAPPED_WORD = [RULE, "❯ a long line of words that runs to the edge of the box and [Ima", "  ge #67]", RULE]
QUESTION = ["❯ Use the AskUserQuestion tool …", RULE, "  Ask · Color", "  Red or blue?", "  ❯ 1. Red", "    2. Blue"]
EMPTY = [RULE, "❯", RULE]


class Screen(unittest.TestCase):
    def test_the_numbers_in_the_box_in_order(self):
        self.assertEqual(R["box_marks"](ONE), [1])
        self.assertEqual(R["box_marks"](TWO), [2, 3])
        self.assertEqual(R["box_marks"](EMPTY), [])

    def test_no_guess_when_the_box_cannot_be_read_or_wraps_inside_a_mark(self):
        self.assertIsNone(R["box_marks"](None))
        self.assertIsNone(R["box_marks"](QUESTION))
        self.assertIsNone(R["box_marks"](WRAPPED))
        self.assertIsNone(R["box_marks"](WRAPPED_WORD))
        self.assertEqual(R["screen_prompt_text"](ONE), "[Image #1]")  # the Send guard's reader unchanged

    def test_the_new_numbers_and_when_they_are_certain(self):
        f = R["box_numbers"]
        self.assertEqual(f([], [1], 1), ([1], True))
        self.assertEqual(f([1], [1, 2, 3], 2), ([2, 3], True))
        self.assertEqual(f([1, 2], [1, 2], 1), (None, False))  # not there yet: look again
        self.assertEqual(f([], [1, 2], 1), (None, True))       # two candidates: no guess
        self.assertEqual(f(None, [1], 1), (None, True))        # the box before unknown: no guess
        self.assertEqual(f([], None, 1), (None, False))        # unreadable now: look again
        self.assertEqual(f([4, 5], [4, 6], 1), ([6], True))    # one taken out meanwhile does not count

    def test_the_pictures_a_pasted_text_attaches(self):
        here = {r"C:\a\one.png", r"C:\b c\two.jpg"}
        text = "My answer: look [Image 1]\n[Image 1: C:\\a\\one.png]\n\nC:\\a\\one.png\n\"C:\\b c\\two.jpg\"\nC:\\gone.png\n"
        self.assertEqual(R["pasted_pictures"](text, isfile=lambda p: p in here), [r"C:\a\one.png", r"C:\b c\two.jpg"])
        self.assertEqual(R["pasted_pictures"]("no pictures", isfile=lambda p: True), [])


class Card(unittest.TestCase):
    OPEN = [{"id": "a", "title": "alpha"}, {"id": "b", "title": "beta"}]

    def test_a_number_in_the_box_leads_and_says_it_is_not_sent(self):
        got = R["shot_pastes"]([], self.OPEN, [{"n": 67, "sid": "a", "title": "alpha", "t": 5}])
        self.assertEqual(got["n"], 67)
        self.assertTrue(got["draft"])
        self.assertEqual(got["more"], 0)
        self.assertEqual(got["all"], "In the prompt of alpha as #67, not sent yet.")

    def test_with_sent_ones_and_once_the_transcript_has_it(self):
        sent = [{"n": 12, "sid": "b", "title": "beta", "at": 1}]
        got = R["shot_pastes"](sent, self.OPEN, [{"n": 67, "sid": "a", "title": "alpha", "t": 5}])
        self.assertEqual((got["n"], got["more"], got["draft"], got["to"]), (67, 1, True, "alpha"))
        self.assertEqual(got["all"], "In the prompt of alpha as #67, not sent yet. Pasted as #12 in beta")
        got = R["shot_pastes"](sent, self.OPEN, [])
        self.assertEqual((got["n"], got["draft"], got["all"]), (12, False, "Pasted as #12 in beta"))
        self.assertIsNone(R["shot_pastes"]([], self.OPEN, []))


class Shots:
    """A stand-in keeper: at_of() by path, the claims, the transcript's numbers (has_paste)."""

    def __init__(self, paths):
        self.paths, self.claims, self.sent, self.version, self.logged = paths, {}, set(), 0, []

    def at_of(self, path, when=None):
        return self.paths.get(path)

    def claim(self, sid, n, at):
        self.claims[(sid, n)] = at

    def unclaim(self, sid, n):
        self.claims.pop((sid, n), None)

    def has_paste(self, sid, n):
        return (sid, n) in self.sent

    def log(self, *a):
        self.logged.append(" ".join(str(x) for x in a))


class Watcher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-boxnum-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.screens = {}  # pid -> rows the console shows now
        self.ns = take(READERS, CONSTS, WATCHER, json=json, time=time, threading=threading,
                       console_rows=lambda pid: self.screens.get(pid),
                       PASTED_IMAGES=os.path.join(self.tmp, "paste-images.json"),
                       LoopGuard=None, kernel32=None)
        P = self.ns["P"]
        self.p = p = P.__new__(P)
        p.boxed, p.box_jobs, p.box_seen, p.box_lock, p.box_event = {}, [], set(), threading.RLock(), None
        p.sessions = [{"id": "a", "status": "idle", "pid": 11, "title": "alpha", "name": None},
                      {"id": "b", "status": "busy", "pid": 12, "title": "beta", "name": None}]
        p.wins = {11: 100, 12: 200}
        p.shots = self.shots = Shots({r"C:\s\A.png": 1.0, r"C:\s\B.png": 2.0, r"C:\s\C.png": 3.0})
        self.keys = pp.Keys(pasted_file=self.ns["PASTED_IMAGES"], pasted_event=None)

    def start(self, hwnd=100):
        rec = {"id": "k%d" % len(self.keys.records), "hwnd": hwnd, "t": time.time(), "sent": None, "done": False,
               "path": None}
        self.keys.tell(rec)
        self.p.box_turn()  # the event wakes the watcher: the box before is read
        return rec

    def done(self, rec, path=r"C:\s\A.png"):
        rec.update(sent=time.time(), done=True, path=path)
        self.keys.tell(rec)

    def settle(self, seconds=None):
        end = time.time() + (seconds if seconds is not None else self.ns["BOX_LOOKS"][-1] + 0.3)
        while time.time() < end:
            self.p.box_turn()
            time.sleep(0.02)

    def card(self, at):
        return self.ns["shot_pastes"]([], self.p.sessions, self.p.boxed_for(at))

    def test_the_paste_key_s_picture_gets_its_number_from_the_box(self):
        self.screens[11] = EMPTY
        rec = self.start()
        self.screens[11] = ONE  # Claude Code drew the mark
        self.done(rec)
        self.settle(0.3)
        self.assertEqual(list(self.p.boxed), [("a", 1)])
        self.assertEqual(self.shots.claims, {("a", 1): 1.0})
        self.assertEqual(self.card(1.0)["n"], 1)
        self.assertTrue(self.card(1.0)["draft"])
        self.assertIsNone(self.card(2.0))
        self.assertGreater(self.shots.version, 0)  # the strip redraws

    def test_a_box_read_after_the_paste_went_is_no_box_before(self):
        rec = {"id": "late", "hwnd": 100, "t": time.time(), "sent": time.time(), "done": False, "path": None}
        self.screens[11] = ONE  # the mark is already there when the panel first reads the box
        self.keys.tell(rec)
        self.p.box_turn()
        rec.update(done=True, path=r"C:\s\A.png")
        self.keys.tell(rec)
        self.settle(0.3)
        self.assertEqual((self.p.boxed, self.p.box_jobs), ({}, []))
        self.assertIn("could not be read", " ".join(self.shots.logged))

    def test_two_candidates_or_an_unreadable_box_give_no_number(self):
        self.p.wins = {11: 100, 12: 100}  # two session tabs in one window
        self.screens[11], self.screens[12] = EMPTY, EMPTY
        rec = self.start()
        self.screens[11], self.screens[12] = ONE, ONE
        self.done(rec)
        self.settle(0.3)
        self.assertEqual((self.p.boxed, self.p.box_jobs), ({}, []))
        self.p.wins = {11: 100}
        self.screens[11] = QUESTION  # no box before
        rec = self.start()
        self.screens[11] = ONE
        self.done(rec)
        self.settle(0.3)
        self.assertEqual((self.p.boxed, self.p.box_jobs), ({}, []))

    def test_more_new_numbers_than_pictures_give_none(self):
        self.screens[11] = EMPTY
        rec = self.start()
        self.screens[11] = TWO  # something else was pasted too
        self.done(rec)
        self.settle(0.3)
        self.assertEqual((self.p.boxed, self.p.box_jobs), ({}, []))

    def test_a_mark_that_never_comes_ends_its_looks_in_time(self):
        self.ns["BOX_LOOKS"] = (0.05, 0.1)
        self.screens[11] = EMPTY
        rec = self.start()
        self.done(rec)  # Claude Code kept the path as text (seen once at a session's very start)
        self.settle(0.4)
        self.assertEqual((self.p.boxed, self.p.box_jobs), ({}, []))
        self.assertIn("no new number", " ".join(self.shots.logged))

    def test_a_second_paste_in_the_same_session_ends_the_first(self):
        self.screens[11] = EMPTY
        first = self.start()
        self.done(first)  # its mark not drawn yet
        self.p.box_records()
        second = self.start()  # the box before the second paste: still empty
        self.assertEqual([j["id"] for j in self.p.box_jobs], [second["id"]])
        self.assertIn("another paste came first", " ".join(self.shots.logged))
        self.screens[11] = TWO
        self.done(second, r"C:\s\B.png")
        self.settle(0.3)
        self.assertEqual(self.p.boxed, {})  # two new numbers for one picture: no guess either

    def test_a_send_s_pictures_in_their_order(self):
        self.screens[11] = ONE
        self.p.box_sent("a", ONE, "x", [2.0, 3.0], time.time())
        self.screens[11] = [RULE, "❯ [Image #1] [Image #2] [Image #3] Two pictures for you.", RULE]
        self.settle(0.3)
        self.assertEqual(sorted(self.p.boxed), [("a", 2), ("a", 3)])
        self.assertEqual(self.shots.claims, {("a", 2): 2.0, ("a", 3): 3.0})
        self.assertEqual(self.card(3.0)["n"], 3)

    def test_taken_out_cleared_sent_closed(self):
        self.screens[11] = EMPTY
        self.p.box_sent("a", EMPTY, "x", [1.0, 2.0], time.time())
        self.screens[11] = TWO.copy()
        self.screens[11] = [RULE, "❯ [Image #1] [Image #2] words", RULE]
        self.settle(0.3)
        self.assertEqual(sorted(self.p.boxed), [("a", 1), ("a", 2)])
        self.screens[11] = None  # the screen cannot be read for a while: nothing changes
        self.p.box_watch(time.time() + 10)
        self.assertEqual(len(self.p.boxed), 2)
        self.screens[11] = [RULE, "❯ [Image #2] words", RULE]  # #1 taken out
        t = time.time() + 20
        self.p.box_watch(t)
        self.assertEqual(len(self.p.boxed), 2)  # not at once: the transcript gets BOX_GONE to confirm it
        self.p.box_watch(t + self.ns["BOX_GONE"])
        self.assertEqual(list(self.p.boxed), [("a", 2)])
        self.assertNotIn(("a", 1), self.shots.claims)
        self.shots.sent.add(("a", 2))  # Enter: the keeper read it in the transcript
        self.screens[11] = EMPTY
        self.assertIsNone(self.card(2.0))  # the transcript's number only, never twice
        self.p.box_watch(t + 30)
        self.assertEqual(self.p.boxed, {})
        self.assertIn(("a", 2), self.shots.claims)  # kept for the keeper, which takes it at the transcript
        self.p.box_sent("b", EMPTY, "x", [3.0], time.time())
        self.screens[12] = ONE
        self.settle(0.3)
        self.assertEqual(list(self.p.boxed), [("b", 1)])
        self.p.sessions = self.p.sessions[:1]  # its session closed
        self.p.box_watch(time.time() + 1)
        self.assertEqual(self.p.boxed, {})

    def test_nothing_waits_when_no_paste_waits(self):
        self.assertIsNone(self.p.box_wait())
        self.screens[11] = EMPTY
        rec = self.start()
        self.assertIsNone(self.p.box_wait())  # begun: the next look comes when the terminal has read it
        self.screens[11] = ONE
        self.done(rec)
        self.p.box_records()
        self.assertIsNotNone(self.p.box_wait())
        self.settle(0.3)
        self.assertLessEqual(self.p.box_wait(), self.ns["BOX_EVERY"])  # a number stands: its box is watched
        self.shots.sent.add(("a", 1))
        self.p.box_watch(time.time() + 2)
        self.assertIsNone(self.p.box_wait())
        # the thread itself: waits on the paste key's event with no timeout while nothing waits
        waits = []

        class K:
            def WaitForSingleObject(self, h, ms):
                waits.append(ms)
                if len(waits) > 1:
                    raise SystemExit

        class G:
            def __init__(self, *a):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        self.ns["kernel32"], self.ns["LoopGuard"] = K(), G
        self.p.box_event = 5
        with self.assertRaises(SystemExit):
            self.p.watch_boxes()
        self.assertEqual(waits, [0xFFFFFFFF, 0xFFFFFFFF])

    def test_an_old_record_is_left_alone(self):
        self.screens[11] = EMPTY
        self.keys.tell({"id": "old", "hwnd": 100, "t": time.time() - 120, "sent": time.time() - 119, "done": True,
                        "path": r"C:\s\A.png"})
        self.screens[11] = ONE
        self.settle(0.2)
        self.assertEqual(self.p.boxed, {})
        self.assertEqual(self.p.box_jobs, [])


class Keeper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-boxnum-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.k = sh.Shots(state=os.path.join(self.tmp, "state.json"), desk=self.tmp, shot_dirs=[], on=lambda: True)
        self.imgs = {}
        for at, colour in ((100.0, (10, 120, 200)), (101.0, (200, 60, 10))):
            p = os.path.join(self.tmp, "%d.png" % at)
            img = Image.new("RGB", (64, 48), colour)
            img.save(p)
            self.k.remember(p, at, sh.sig(img), img.size)
            self.imgs[at] = (p, img)

    def test_at_of_by_path_and_by_pixels(self):
        self.assertEqual(self.k.at_of(self.imgs[100.0][0]), 100.0)
        copy = os.path.join(self.tmp, "elsewhere.png")
        self.imgs[101.0][1].save(copy)
        self.assertEqual(self.k.at_of(copy, 102.0), 101.0)
        other = os.path.join(self.tmp, "other.png")
        Image.new("RGB", (30, 90), (0, 0, 0)).save(other)
        self.assertIsNone(self.k.at_of(other))
        self.assertIsNone(self.k.at_of(None))

    def test_a_claim_names_the_picture_whatever_its_pixels_match(self):
        s = {"id": "a", "path": os.path.join(self.tmp, "a.jsonl"), "home": os.path.join(self.tmp, "home"), "title": "a"}
        self.k.see([s])
        self.k.pastes()
        self.k.claim("a", 7, 101.0)  # the box showed #7 for the marked copy of picture 101
        f = io.BytesIO()
        self.imgs[100.0][1].save(f, "PNG")  # its pixels match picture 100
        block = {"type": "image", "source": {"type": "base64", "data": base64.b64encode(f.getvalue()).decode()}}
        with open(s["path"], "w", encoding="utf-8") as out:
            out.write(json.dumps({"type": "user", "timestamp": "2026-01-01T10:00:01Z", "imagePasteIds": [7],
                                  "message": {"content": [{"type": "text", "text": "x"}, block]}}) + "\n")
        self.k.pastes()
        got = {e["at"]: [(p["n"], p["sid"]) for p in e.get("pastes", [])] for e in self.k.index}
        self.assertEqual(got, {100.0: [], 101.0: [(7, "a")]})
        self.assertTrue(self.k.has_paste("a", 7))
        self.assertEqual(self.k.claims, {})


class PasteKey(unittest.TestCase):
    def test_told_at_the_key_and_once_the_terminal_read_the_path(self):
        tmp = tempfile.mkdtemp(prefix="claude-plus-test-boxnum-")
        self.addCleanup(shutil.rmtree, tmp, True)
        k = pp.Keys(pasted_file=os.path.join(tmp, "p.json"), pasted_event="Local\\claude-plus-test-boxnum-%d" % os.getpid())
        order, told = [], []
        real_tell = k.tell
        k.tell = lambda rec: told.append(dict(rec)) or order.append("tell") or real_tell(rec)
        names = ("grab", "save_clip", "send_keys")
        old = {n: getattr(pp, n) for n in names}
        old_fg = pp.user32.GetForegroundWindow
        try:
            pp.grab = lambda: order.append("grab") or Image.new("RGB", (8, 8))
            pp.save_clip = lambda h: ([], [])
            pp.send_keys = lambda keys: order.append("ctrl+v") or k.rendered.set()
            pp.user32.GetForegroundWindow = lambda: 42
            k.saved_file = lambda img: r"C:\s\A.png"
            k.set_path = lambda path, target: k.rendered.clear() or True
            k.restore = lambda saved: "restored"
            k.hwnd = 0
            k.paste(42, pp.CTRL_V)
        finally:
            for n, v in old.items():
                setattr(pp, n, v)
            pp.user32.GetForegroundWindow = old_fg
        self.assertEqual(order[:3], ["tell", "grab", "ctrl+v"])
        self.assertEqual(order[-1], "tell")
        self.assertEqual((told[0]["done"], told[0]["hwnd"], told[0]["sent"]), (False, 42, None))
        self.assertTrue(told[-1]["done"])
        self.assertEqual(told[-1]["path"], r"C:\s\A.png")
        self.assertLessEqual(told[-1]["t"], told[-1]["sent"])
        with open(k.pasted_file, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["pastes"][-1]["path"], r"C:\s\A.png")
        for i in range(12):  # the file keeps the last PASTED_KEEP
            real_tell({"id": "x%d" % i, "hwnd": 1, "t": 1, "sent": None, "done": False, "path": None})
        with open(k.pasted_file, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["pastes"]), pp.PASTED_KEEP)
        # the record costs the paste almost nothing
        t = time.perf_counter()
        for i in range(20):
            real_tell({"id": "y%d" % i, "hwnd": 1, "t": 1, "sent": None, "done": False, "path": None})
        self.assertLess((time.perf_counter() - t) / 20, 0.02)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


STUB = """<script>
window.pywebview = {api: {ready() {}, press() { return Promise.resolve(1); }, release() { return Promise.resolve(false); },
  seen() {}, enlarge() {}, pin() {}, copy() { return Promise.resolve(true); }, close() {}, resize() {}, unsize() {}}};
</script>"""


def card(paste):
    return {"at": 5, "name": "app_t_2026-12-28_1432.png", "pin": False, "num": 1, "title": "Window title",
            "when": "14:32", "paste": paste, "new": None}


DRAFT = {"n": 67, "more": 0, "to": "", "draft": True, "all": "In the prompt of alpha as #67, not sent yet."}
SENT = {"n": 67, "more": 0, "to": "", "draft": False, "all": "Pasted as #67 in alpha"}
READ = """() => { const w = document.querySelector('.shot .w'), b = w.querySelector('b');
  return {text: w.textContent, cls: b ? b.className : null, colour: b ? getComputedStyle(b).color : null,
    weight: b ? getComputedStyle(b).fontWeight : null, bye: w.querySelectorAll('.bye').length,
    anims: [...w.querySelectorAll('*')].flatMap(e => e.getAnimations().map(a => a.animationName)),
    full: document.querySelector('.shot').dataset.full, label: document.querySelector('.pic').getAttribute('aria-label'),
    muted: getComputedStyle(w).color, width: b ? b.getBoundingClientRect().width : 0}; }"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.tmp = tempfile.mkdtemp(prefix="claude-plus-test-boxnum-")
        with open(HTML, encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(cls.tmp, "strip.html"), "w", encoding="utf-8") as f:
            f.write(page.replace("<head>", "<head>" + STUB, 1))
        tmp, cls.port = cls.tmp, free_port()

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", cls.port), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.b = cls.pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.pw.stop()
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, True)

    def open(self, dpr=1, reduced=False):
        ctx = self.b.new_context(viewport={"width": 186, "height": 72}, device_scale_factor=dpr,
                                 reduced_motion="reduce" if reduced else "no-preference")
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        p.goto("http://127.0.0.1:%d/strip.html" % self.port)
        p.mouse.move(400, 400)
        return p

    def up(self, p, paste):
        p.evaluate("(i) => shotStrip.update(i, 1, 64, true)", [card(paste)])
        return p.evaluate(READ)

    def shot(self, p, name):
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            p.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def test_the_states_of_a_card_s_number(self):
        for dpr in (1, 1.5, 2.25):
            p = self.open(dpr)
            r = self.up(p, None)
            self.assertEqual(r["text"], "14:32")
            self.shot(p, "1-not-pasted-%s" % dpr)
            r = self.up(p, DRAFT)
            self.assertIn("draft", r["cls"])
            self.assertIn("new", r["cls"])  # it arrives: fades in
            self.assertEqual(r["colour"], r["muted"])  # the time's grey: not sent yet
            self.assertEqual(r["weight"], "700")
            self.assertTrue(r["full"].endswith("In the prompt of alpha as #67, not sent yet."))
            self.assertIn("not sent yet", r["label"])
            draft_w = r["width"]
            p.wait_for_timeout(300)
            self.shot(p, "2-in-the-box-%s" % dpr)
            r = self.up(p, SENT)
            self.assertIn("sent", r["cls"].split())
            self.assertNotIn("draft", r["cls"])
            self.assertIn("sent", r["anims"])
            self.assertAlmostEqual(r["width"], draft_w, delta=0.01)  # no shift between the two
            p.wait_for_function("() => getComputedStyle(document.querySelector('.shot .w b')).color === 'rgb(17, 24, 39)'"
                                " || document.querySelector('.shot .w b').getAnimations().length === 0", timeout=3000)
            r = p.evaluate(READ)
            self.assertNotEqual(r["colour"], r["muted"])
            self.shot(p, "3-sent-%s" % dpr)
            self.up(p, DRAFT)  # pasted again, provisional
            r = self.up(p, None)  # taken out of the box: it fades where it stood, then goes
            self.assertEqual(r["bye"], 2)
            self.assertIn("bye", r["anims"])
            p.wait_for_function("() => !document.querySelector('.shot .w .bye')", timeout=3000)
            self.assertEqual(p.evaluate(READ)["text"], "14:32")
            self.shot(p, "4-taken-out-%s" % dpr)

    def test_reduced_motion(self):
        p = self.open(reduced=True)
        self.up(p, DRAFT)
        r = self.up(p, SENT)
        self.assertEqual(r["anims"], [])
        self.up(p, DRAFT)
        r = self.up(p, None)
        self.assertEqual((r["bye"], r["text"]), (0, "14:32"))


if __name__ == "__main__":
    unittest.main()
