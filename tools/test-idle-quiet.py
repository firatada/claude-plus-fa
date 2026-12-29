# An idle panel does nothing it does not have to (2026-12-28, the panel's CPU; memory/cpu.md):
#   Python half (functions taken out of agent-panel.pyw by ast, fakes only; the panel is never imported):
#     - push(): the same state twice sends it once; while the panel is hidden nothing is sent (the tray still follows),
#       and once it shows the state that changed meanwhile goes in;
#     - local(): claude-plus.local.json looked at once per LOCAL_CHECK, however often it is asked; save_local() makes
#       the next local() read the new value at once;
#     - folder_exists(): the list's passes (cached) look at a folder once per FOLDER_CHECK, an action always;
#     - find_windows(): a windowless session's console is attached to at every pass only for WINDOW_LATE, then only at
#       the full scans;
#     - json_of() (running(), read_ctx()): a file whose time and size did not change is not opened again;
#     - procs(): NtQuerySystemInformation's table equals the Toolhelp snapshot's.
#   Page half: the real agent-panel.html in headless Edge, 60 made-up sessions in a 280 x 600 list (most cards out of
#     sight): an identical app.update() and a second of ticking() write nothing to the page; a mascot out of sight
#     never moves; every animation that runs forever animates opacity or transform only (the compositor's, no
#     repaint); the frame loop runs at the mascots' steps, not at every frame; under reduced motion nothing runs.
#   Every page's CSS (Field Agents, the Reply window, the strip and the rest): an animation declared to run forever
#     animates only opacity or transform in its keyframes (the Reply window's unsent row pulsed its background-color).
# Run: python -I tools/test-idle-quiet.py   (each throwaway folder carries the claude-plus-test- prefix)
#   IDLE_QUIET_ROOT=<folder> runs it on another copy (the code before: `git archive <rev>` into a scratch folder)
import ast, ctypes, ctypes.wintypes as wt, copy, json, os, runpy, shutil, struct, tempfile, threading, time, types, unittest

ROOT = os.environ.get("IDLE_QUIET_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]  # this copy's
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
PANEL = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")


def pyw(names, methods=(), **ns):
    """The named top-level functions, assignments and classes, and Panel's named methods, run in one namespace."""
    want, body = set(names), []
    for n in TREE.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in want:
            body.append(n)
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in want for t in n.targets):
            body.append(n)
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Assign):
            pass
    got = {n.name for n in body if hasattr(n, "name")} | {t.id for n in body if isinstance(n, ast.Assign)
                                                          for t in n.targets if isinstance(t, ast.Name)}
    missing = want - got
    assert not missing, missing
    g = {"os": os, "json": json, "copy": copy, "time": time, "ctypes": ctypes, "wt": wt, "struct": struct,
         "threading": threading}
    g.update(ns)
    exec(compile(ast.Module(body=body, type_ignores=[]), "agent-panel.pyw", "exec"), g)
    for m in methods:
        fn = next(x for x in PANEL.body if isinstance(x, ast.FunctionDef) and x.name == m)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), g)
    return g


class Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def time(self):
        return self.t


class Push(unittest.TestCase):
    def test_same_state_once_hidden_never(self):
        g = pyw([], ["push"], json=json)
        sent, tray = [], []
        world = {"n": 1}
        lock = threading.Lock()

        class Win:
            def evaluate_js(self, js):
                sent.append(js)

        p = types.SimpleNamespace(page_ready=True, visible=True, pushed=None, lock=lock, window=Win(),
                                  tray_update=lambda: tray.append(1), state=lambda: {"n": world["n"]})
        push = lambda force=False: g["push"](p, force)
        push()
        push()  # nothing changed: nothing sent
        self.assertEqual(len(sent), 1)
        p.visible = False
        world["n"] = 2
        push()
        push()
        self.assertEqual(len(sent), 1, "a hidden panel sent its state")
        self.assertEqual(len(tray), 4, "the tray stopped following while hidden")
        p.visible = True
        push()
        self.assertEqual(len(sent), 2)
        self.assertIn('"n": 2', sent[-1])
        push(True)
        self.assertEqual(len(sent), 3, "force sends again")

    def test_show_all_pushes_before_it_shows(self):
        fn = next(x for x in PANEL.body if isinstance(x, ast.FunctionDef) and x.name == "show_all")
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = ast.get_source_segment(f.read(), fn)
        self.assertLess(src.index("self.push()"), src.index("ShowWindow"), "show_all() shows before it pushes")


class Local(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-quiet-")
        self.path = os.path.join(self.d, "claude-plus.local.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"keepalive_max": 3, "list": [1, 2]}, f)
        self.clock = Clock()
        self.stats = 0
        real = os

        class FakeOs:
            path = real.path
            replace = staticmethod(real.replace)

            @staticmethod
            def stat(p):
                self.stats += 1
                return real.stat(p)
        self.g = pyw(["local", "save_local", "_local_read", "LOCAL_CHECK"], LOCAL=self.path,
                     time=types.SimpleNamespace(monotonic=self.clock.monotonic), os=FakeOs)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_looked_at_once_per_check(self):
        local = self.g["local"]
        for _ in range(500):
            self.assertEqual(local("keepalive_max"), 3)
        self.assertEqual(self.stats, 1, "local.json was looked at %d times in one pass" % self.stats)
        got = local("list")
        got.append(9)
        self.assertEqual(local("list"), [1, 2], "a caller changed the kept list")
        # a hand edit counts within LOCAL_CHECK
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"keepalive_max": 5, "list": [1, 2, 3]}, f)
        self.assertEqual(local("keepalive_max"), 3)
        self.clock.t += self.g["LOCAL_CHECK"]
        self.assertEqual(local("keepalive_max"), 5)

    def test_own_write_counts_at_once(self):
        local, save = self.g["local"], self.g["save_local"]
        self.assertEqual(local("keepalive_max"), 3)
        self.assertTrue(save("keepalive_max", 7))
        self.assertEqual(local("keepalive_max"), 7)


class Folders(unittest.TestCase):
    def test_cached_for_the_passes_fresh_for_actions(self):
        clock, looks = Clock(), []
        real = os

        class FakePath:
            @staticmethod
            def isdir(p):
                looks.append(p)
                return real.path.isdir(p)
        g = pyw(["folder_exists", "_folders", "FOLDER_CHECK"], time=types.SimpleNamespace(monotonic=clock.monotonic),
                os=types.SimpleNamespace(path=FakePath))
        s = {"distro": None, "cwd": ROOT}
        for _ in range(300):
            self.assertTrue(g["folder_exists"](s, True))
        self.assertEqual(len(looks), 1)
        self.assertTrue(g["folder_exists"](s))
        self.assertEqual(len(looks), 2, "an action took a kept answer")
        clock.t += g["FOLDER_CHECK"]
        g["folder_exists"](s, True)
        self.assertEqual(len(looks), 3)
        self.assertTrue(g["folder_exists"]({"distro": "Ubuntu", "cwd": "/x"}, True))
        self.assertFalse(g["folder_exists"]({"distro": None, "cwd": ""}, True))


class Windows(unittest.TestCase):
    def test_windowless_session_looked_for_only_while_new(self):
        clock, looks = Clock(), []

        def window_of(pid):
            looks.append(pid)
            return 77 if pid == 1 else None
        u32 = types.SimpleNamespace(IsWindow=lambda h: True, GetForegroundWindow=lambda: 0)
        g = pyw(["WINDOW_LATE"], ["find_windows"], window_of=window_of, user32=u32,
                time=types.SimpleNamespace(monotonic=clock.monotonic), save_paste_windows=lambda w: None)
        p = types.SimpleNamespace(sessions=[{"status": "idle", "pid": 1}, {"status": "idle", "pid": 2}], wins={},
                                  win_misses={}, paste_windows=[], lift=lambda h: None)
        find = lambda afresh=False: g["find_windows"](p, afresh)
        find()
        self.assertEqual(sorted(looks), [1, 2])
        for _ in range(4):  # inside WINDOW_LATE: looked for again at each pass
            clock.t += 2
            find()
        self.assertEqual(looks.count(2), 5)
        self.assertEqual(looks.count(1), 1, "a window found was looked up again")
        clock.t += g["WINDOW_LATE"]
        n = len(looks)
        for _ in range(5):
            clock.t += 2
            find()
        self.assertEqual(len(looks), n, "a windowless session was attached to at every pass")
        find(True)  # a full scan looks at every one again
        self.assertEqual(looks.count(2), 6)
        self.assertEqual(looks.count(1), 2)
        clock.t += 2
        find()
        self.assertEqual(looks.count(2), 6, "a full scan restarted the windowless session's WINDOW_LATE")
        self.assertEqual(p.wins, {1: 77})


class Json(unittest.TestCase):
    def test_unchanged_file_not_opened_again(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-quiet-")
        try:
            opened = []
            real_open = open

            def counting_open(p, *a, **k):
                opened.append(p)
                return real_open(p, *a, **k)
            g = pyw(["json_of", "_json_read", "read_ctx"], open=counting_open, CTX_DIR=d)
            path = os.path.join(d, "s1.json")
            with real_open(path, "w") as f:
                json.dump({"used_percentage": 41.5}, f)
            for _ in range(50):
                self.assertEqual(g["read_ctx"]("s1"), 41.5)
            self.assertEqual(len(opened), 1)
            time.sleep(0.02)
            with real_open(path, "w") as f:
                json.dump({"used_percentage": 52}, f)
            self.assertEqual(g["read_ctx"]("s1"), 52.0)
            self.assertIsNone(g["read_ctx"]("none"))
            with real_open(path, "w") as f:
                f.write("{not json")
            self.assertIsNone(g["read_ctx"]("s1"))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Procs(unittest.TestCase):
    def test_nt_table_equals_toolhelp(self):
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        g = pyw(["procs_nt", "procs", "PROCESSENTRY32W", "ntdll", "_proc_buf"], kernel32=k32)
        nt = g["procs_nt"]()
        self.assertIsNotNone(nt)
        g["procs_nt"] = lambda: None  # the Toolhelp snapshot
        th = g["procs"]()
        common = set(nt) & set(th)
        self.assertGreater(len(common), 0.9 * len(th))
        self.assertEqual({p: nt[p] for p in common}, {p: th[p] for p in common})
        self.assertEqual(nt[os.getpid()][1].lower(), os.path.basename(os.sys.executable).lower())


STUB = r"""<script>window.DOCK = "right"; window.calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { calls.push(k); return Promise.resolve(null); }})};
window.rafs = 0;
const raf0 = window.requestAnimationFrame.bind(window);
window.requestAnimationFrame = f => raf0(t => { rafs++; f(t); });
</script>"""

SETUP = r"""() => {
  const S = (id, o) => Object.assign({id, title: "session " + id, here: true, bg: [], agents: [], path: "C:\\work\\" + id,
                                      folder: "w" + id, age: "2h", hidden: false, headless: false}, o || {});
  const ss = [];
  for (let i = 0; i < 60; i++) ss.push(S("s" + i, i < 20 ? {status: "idle"} : {status: null}));
  window.base = {scanned: true, ready: true, error: null, dbl: 500, claude: null, limits: {}, sessions: ss};
  window.sameState = () => JSON.parse(JSON.stringify(base));
  dispatchEvent(new Event("pywebviewready"));
  app.update(sameState());
}"""

WATCH = r"""() => {
  window.muts = [];
  new MutationObserver(l => { for (const r of l) muts.push(r); })
    .observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
  window.rafs = 0;
}"""

# every mutation since WATCH, except a mascot's own frame on a card in sight
REPORT = r"""() => {
  const list = document.getElementById("list").getBoundingClientRect();
  const inSight = el => { const r = el.getBoundingClientRect(); return r.bottom > list.top && r.top < list.bottom; };
  const out = [];
  for (const r of muts) {
    const el = r.target.nodeType === 1 ? r.target : r.target.parentElement;
    const mascot = el && el.classList.contains("av") && r.type === "attributes" && r.attributeName === "style";
    if (mascot && inSight(el)) continue;
    out.push([r.type, r.attributeName || "", el ? (el.id || el.className || el.tagName) : "?",
              mascot ? "mascot out of sight" : ""].join(" "));
  }
  return out;
}"""

ANIMS = r"""() => document.getAnimations().filter(a => a.playState === "running" && a.effect &&
  a.effect.getTiming().iterations === Infinity).map(a => {
    const props = new Set();
    (a.effect.getKeyframes() || []).forEach(f => Object.keys(f).forEach(p => {
      if (!["offset", "easing", "composite", "computedOffset"].includes(p)) props.add(p); }));
    const t = a.effect.target;
    return [a.animationName, t ? t.className : "", [...props].sort().join(",")];
  })"""


class Css(unittest.TestCase):
    PAGES = ("agent-panel.html", "agent-reply.html", "agent-shots.html", "agent-column.html", "agent-alert.html",
             "agent-signup.html", "agent-report.html")

    def test_forever_animations_in_every_page_are_compositor_only(self):
        import re
        bad, seen = [], 0
        for name in self.PAGES:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", f.read(), re.S))
            frames = {}
            for m in re.finditer(r"@keyframes\s+([\w-]+)\s*\{", css):
                i, depth = m.end(), 1
                while depth:
                    depth += {"{": 1, "}": -1}.get(css[i], 0)
                    i += 1
                frames[m.group(1)] = set(re.findall(r"([\w-]+)\s*:", css[m.end():i]))
            for m in re.finditer(r"animation\s*:\s*([^;}]*)", css):
                for part in m.group(1).split(","):
                    if "infinite" not in part:
                        continue
                    for word in re.findall(r"[\w-]+", part):
                        if word in frames:
                            seen += 1
                            if not frames[word] <= {"opacity", "transform"}:
                                bad.append((name, word, sorted(frames[word])))
        self.assertGreater(seen, 10)
        self.assertEqual(bad, [], "an animation that never ends repaints: %s" % bad)


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class Page(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
            page = page.replace("<!--report-->", f.read(), 1)
        at = page.index("<script>")
        page = page[:at] + STUB + page[at:]
        d = tempfile.mkdtemp(prefix="claude-plus-test-quiet-")
        try:
            path = os.path.join(d, "page.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(page)
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
                try:
                    cls.o = cls.drive(b.new_page(viewport={"width": 280, "height": 600}), "no-preference", path)
                    cls.o["still"] = cls.drive(b.new_page(viewport={"width": 280, "height": 600},
                                                          reduced_motion="reduce"), "reduce", path)
                finally:
                    b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @staticmethod
    def drive(pg, motion, path):
        o = {}
        pg.emulate_media(reduced_motion=motion)
        pg.goto("file:///" + path.replace("\\", "/"))
        pg.evaluate(SETUP)
        pg.wait_for_timeout(1500)
        o["cards"] = pg.evaluate("() => document.querySelectorAll('#list .card[data-id]').length")
        o["sprites"] = pg.evaluate("() => document.querySelectorAll('#list .av:not([hidden])').length")
        # 1. at rest: three identical updates and the seconds' ticking, 3 s
        pg.evaluate(WATCH)
        for _ in range(3):
            pg.evaluate("() => app.update(sameState())")
            pg.wait_for_timeout(1000)
        o["rest"] = pg.evaluate(REPORT)
        o["rafs"] = pg.evaluate("() => rafs") / 3.0
        # 2. working and asking: what runs forever
        pg.evaluate("""() => { const s = sameState(); s.sessions[0].status = "busy"; s.sessions[0].turn = Date.now();
                               s.sessions[1].status = "busy"; s.sessions[1].waiting = true; app.update(s); }""")
        pg.wait_for_timeout(500)
        o["anims"] = pg.evaluate(ANIMS)
        return o

    def test_identical_update_and_ticking_write_nothing(self):
        self.assertEqual(self.o["cards"], 60)
        self.assertEqual(self.o["rest"], [], "an idle page wrote: %s" % self.o["rest"][:10])

    def test_frame_loop_runs_at_the_steps(self):
        # 20 open figures and 40 asleep, about 9 in sight: their steps, never every frame (60 a second)
        self.assertLess(self.o["rafs"], 25, "%.0f frames a second at rest" % self.o["rafs"])

    def test_forever_animations_are_compositor_only(self):
        anims = self.o["anims"]
        self.assertTrue(any(a[0] == "breathe" for a in anims), anims)
        bad = [a for a in anims if not set(a[2].split(",")) <= {"opacity", "transform"}]
        self.assertEqual(bad, [], "an animation that never ends repaints: %s" % bad)

    def test_reduced_motion_runs_nothing(self):
        st = self.o["still"]
        self.assertEqual(st["anims"], [])
        self.assertEqual(st["rest"], [], "an idle page wrote under reduced motion: %s" % st["rest"][:10])
        self.assertLess(st["rafs"], 6)


if __name__ == "__main__":
    unittest.main(verbosity=1)
