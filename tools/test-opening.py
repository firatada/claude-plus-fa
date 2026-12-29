# A closed session's card while it opens (memory/look.md, "Opening a session"): a turning ring alone, in the state sign's
# place at the title row's right end, from the press until its terminal's window is on screen.
#   Python half (agent-panel.pyw, functions taken out by ast; fakes only, no console or window is touched):
#     - on_screen(): only a found window that is shown, not minimised and not cloaked counts;
#     - shown_when(): True once the window is on screen, None when the console ended first, False after OPEN_CEILING;
#     - watch_shown(): app.opened(sid) when the window shows or the console ends, plus NO_WINDOW_YET at the ceiling;
#     - open(): the resume command (which reads the whole transcript) runs outside the lock, so another card's open()
#       never waits for it, and the same card's second call starts nothing;
#     - guard: every way that answers opening() also watches its console's window.
#   Page half (the real agent-panel.html in headless Edge, made-up sessions, a stub pywebview whose open() answers when
#   the test says): shown at the press before the answer, said once in #live, kept through clicks, a double click,
#   Enter, a press elsewhere, Esc and the session showing in ~/.claude/sessions, ended by app.opened(), by an error
#   (the answer's or Python's app.say) and by a null answer; another card opens meanwhile; Enter shows it too; the
#   ring turns, and stands still but shows under reduced motion; on both docks. Where it sits: on the title row's
#   centre line, over the grey dot of a closed card, at the row's right end when there is no dot (an open card
#   coming back from GLM or Codex, a tab), never over the title, no words; the title's cut and the second line
#   (ctx, bar, percent, flags, age) are the same to the tenth of a pixel before, during and after.
# Run: python -I tools/test-opening.py
# One picture per dock of the cards while they open: python -I tools/test-opening.py --shots DIR
import ast, base64, html, json, os, re, shutil, subprocess, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)


def take(names, methods=()):
    keep = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    ns = {"time": time, "json": json, "threading": threading}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


P = take(("OPEN_CEILING", "SHOWN_EVERY", "NO_WINDOW_YET", "LAUNCH_WAIT", "on_screen", "shown_when", "ok", "opening",
          "short"), ("watch_shown", "open"))


class Proc:
    def __init__(self, code=None, pid=4242):
        self.code, self.pid = code, pid

    def poll(self):
        return self.code


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def wait(self, s):
        self.t += s


class Shown(unittest.TestCase):
    def test_on_screen_counts_only_a_shown_window(self):
        win = {"found": 7, "visible": True, "iconic": False, "cloaked": False}
        P["find_window"] = lambda pid: (win["found"], None if win["found"] else ("noconsole", ""))
        P["user32"] = type("U", (), {"IsWindowVisible": lambda s, h: win["visible"], "IsIconic": lambda s, h: win["iconic"]})()
        P["cloaked"] = lambda h: win["cloaked"]
        self.assertTrue(P["on_screen"](1))
        for k, v in (("found", None), ("visible", False), ("iconic", True), ("cloaked", True)):
            old = win[k]
            win[k] = v
            self.assertFalse(P["on_screen"](1), k)
            win[k] = old

    def test_waits_until_the_window_is_on_screen(self):
        c, looks = Clock(), []
        r = P["shown_when"](Proc(), shown=lambda pid: looks.append(pid) or len(looks) >= 4, wait=c.wait, clock=c)
        self.assertIs(r, True)
        self.assertEqual(looks, [4242] * 4)
        self.assertAlmostEqual(c.t - 1000, 3 * P["SHOWN_EVERY"])

    def test_a_console_that_ended_ends_the_wait(self):
        c = Clock()
        self.assertIsNone(P["shown_when"](Proc(1), shown=lambda pid: False, wait=c.wait, clock=c))
        self.assertEqual(c.t, 1000.0)

    def test_never_shown_ends_at_the_ceiling(self):
        c = Clock()
        self.assertIs(P["shown_when"](Proc(), shown=lambda pid: False, wait=c.wait, clock=c), False)
        self.assertGreaterEqual(c.t - 1000, P["OPEN_CEILING"])
        self.assertLess(c.t - 1000, P["OPEN_CEILING"] + 1)
        self.assertEqual(P["OPEN_CEILING"], 30)

    def run_watch(self, got):
        said = []
        me = type("Panel", (), {"window": type("W", (), {"evaluate_js": lambda w, js: said.append(js)})()})()
        P["shown_when"], real = (lambda proc: got), P["shown_when"]
        try:
            P["watch_shown"](me, Proc(), "sid-1")
            for _ in range(100):
                if said:
                    break
                time.sleep(0.01)
            time.sleep(0.05)
        finally:
            P["shown_when"] = real
        return said

    def test_shown_ends_the_cards_opening(self):
        self.assertEqual(self.run_watch(True), ['app.opened("sid-1")'])
        self.assertEqual(self.run_watch(None), ['app.opened("sid-1")'])  # ended: watch_launch() says why

    def test_ceiling_says_where_to_look(self):
        said = self.run_watch(False)
        self.assertEqual(said[0], 'app.opened("sid-1")')
        r = json.loads(re.match(r"app\.say\((.*), \"sid-1\"\)$", said[1]).group(1))
        self.assertEqual(r, {"t": "Its window has not appeared yet. Look for it on the taskbar.", "err": False, "stay": True})


class Open(unittest.TestCase):
    """open(): the slow resume command never holds another card's open()."""

    def test_resume_command_outside_the_lock(self):
        gate, started = threading.Event(), []
        sessions = {i: {"id": i, "title": "t " + i, "folder": "f", "distro": None, "status": None} for i in ("a", "b")}
        me = type("Panel", (), {})()
        me.used, me.returns, me.launched, me.opening = 0, {}, {}, threading.Lock()
        me.unpin, me.find = (lambda sid: None), sessions.get
        me.watch_launch = lambda proc, name, sid: started.append(sid)
        P.update(folder_exists=lambda s: True, away_of=lambda s: None, running=lambda: {},
                 open_session=lambda s, cmd: Proc())
        P["resume_cmd"] = lambda s: gate.wait(5) if s["id"] == "a" else None
        out = {}
        slow = threading.Thread(target=lambda: out.setdefault("a", P["open"](me, "a")))
        slow.start()
        time.sleep(0.1)  # "a" is in its resume command now
        t = time.time()
        out["b"] = P["open"](me, "b")
        self.assertLess(time.time() - t, 0.5)  # not held by "a"
        self.assertEqual(out["b"]["opening"], "Opening…")
        self.assertIsNone(P["open"](me, "a"))  # a second call for "a" while it starts: nothing
        gate.set()
        slow.join(5)
        self.assertEqual(out["a"]["opening"], "Opening…")
        self.assertEqual(sorted(started), ["a", "b"])


class Guard(unittest.TestCase):
    def test_every_opening_answer_watches_its_window(self):
        """A function that answers opening() must have its console watched (watch_launch() with the session's id, which
        calls watch_shown(), or watch_shown() itself), or the card's "Opening…" would only end at the page's OPEN_WAIT."""
        found = 0
        for f in ast.walk(TREE):
            if not isinstance(f, ast.FunctionDef) or f.name == "opening":
                continue
            calls = [n for n in ast.walk(f) if isinstance(n, ast.Call)]
            name = lambda n: getattr(n.func, "attr", None) or getattr(n.func, "id", None)
            if any(name(n) == "opening" for n in calls):
                found += 1
                watched = any(name(n) == "watch_shown" or (name(n) == "watch_launch" and len(n.args) == 3) for n in calls)
                self.assertTrue(watched, f.name)
        self.assertGreaterEqual(found, 2)  # open() and back()
        watch = next(f for f in ast.walk(TREE) if isinstance(f, ast.FunctionDef) and f.name == "watch_launch"
                     and "watch_shown" in ast.unparse(f))
        self.assertIn("if sid:", ast.unparse(watch))

    def test_page_waits_longer_than_python(self):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        wait = int(re.search(r"const OPEN_WAIT = (\d+);", page).group(1))
        self.assertGreater(wait, P["OPEN_CEILING"] * 1000)
        self.assertNotIn("think(", page)  # the old bubble, gone with any click, is not back


STUB = r"""<script>
window.calls = []; window.pend = {};
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  calls.push([k].concat(a));
  if (k === "open") return new Promise(r => { pend[a[0]] = r; });
  if (k === "click") return Promise.resolve({t: "Double-click to open it.", err: false});
  return Promise.resolve(null);
}})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const S = o => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, where: "C:\\work\\" + o.id,
                                age: "2h", status: null}, o);
  const base = {scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true};
  // long names, so the row cuts them and a ring taking their room would show; f is open on GLM (the way back)
  const set = ["a", "b", "c", "d", "e"].map(i => S({id: i, title: "session " + i + " with a name too long for its row"}))
    .concat([S({id: "f", title: "session f on GLM with a name too long for its row", status: "idle", via: "GLM"})]);
  app.update(Object.assign({}, base, {sessions: set}));
  await wait(50);
  const card = id => [...document.querySelectorAll(".card[data-id]")].find(c => c.dataset.id === id);
  const at = (el, type, o) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    Object.assign({bubbles: true, cancelable: true, button: 0, pointerType: "mouse"}, o || {})));
  const click = (el, n) => { at(el, "pointerdown"); at(el, "mousedown", {detail: n}); at(el, "pointerup"); at(el, "click", {detail: n}); };
  const dbl = el => { click(el, 1); click(el, 2); at(el, "dblclick", {detail: 2}); };
  const key = (el, k, rep) => el.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true, repeat: !!rep}));
  const box = el => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(v => Math.round(v * 10) / 10); };
  // what must not move: the title (where it starts and where it is cut) and the second line
  const rest = id => { const c = card(id), n = c.querySelector(".name");
                       return {name: box(n), cut: n.clientWidth, cut2: n.scrollWidth > n.clientWidth,
                               meta: [".meta", ".cx", ".bar", ".pc", ".flags", ".age"].map(k => box(c.querySelector(k)))}; };
  const dotAt = id => { const d = card(id).querySelector(".dot"), r = d.getBoundingClientRect();
                        return d.offsetWidth && getComputedStyle(d).display !== "none" ? [(r.left + r.right) / 2, (r.top + r.bottom) / 2] : null; };
  const look = id => {
    const c = card(id), op = c.querySelector(".op"), i = op.querySelector("i"), r = i.getBoundingClientRect(),
          cr = c.getBoundingClientRect(), t = c.querySelector(".t").getBoundingClientRect(),
          n = c.querySelector(".name").getBoundingClientRect(), cs = getComputedStyle(i);
    return Object.assign({shown: !op.hidden && r.width > 0 && r.height > 0, text: op.textContent,
            opening: c.classList.contains("opening"), label: c.getAttribute("aria-label"), anim: cs.animationName,
            ring: [i.offsetWidth, i.offsetHeight], inMeta: !!c.querySelector(".meta .op"),
            inCard: r.left >= cr.left && r.right <= cr.right && r.top >= cr.top && r.bottom <= cr.bottom,
            row: Math.abs((r.top + r.bottom - t.top - t.bottom) / 2), end: Math.round(t.right - r.right),
            clear: Math.round(r.left - n.right), mid: [(r.left + r.right) / 2, (r.top + r.bottom) / 2],
            dotSeen: getComputedStyle(c.querySelector(".dot")).visibility === "visible" && c.querySelector(".dot").offsetWidth > 0},
            rest(id));
  };
  const n = (k, id) => calls.filter(c => c[0] === k && c[1] === id).length;
  // what is said in #live (role=status): announce() is counted, as its text lands there a frame later, and headless
  // Edge's virtual time does not always run that frame
  const lives = [], real = announce;
  window.announce = t => { lives.push(t); real(t); };
  const out = {};
  out.before = rest("a");
  out.dotA = dotAt("a");
  // a double click shows it at once, before Python answers
  dbl(card("a"));
  out.press = look("a");
  out.openCalls = n("open", "a");
  pend.a({t: "Opening session a…", err: false, opening: "Opening…"});
  await wait(30);
  out.answered = look("a");
  // the same card: a click, a double click, Enter and Space start nothing and leave it on
  const before = calls.length;
  click(card("a"), 1);
  await wait(650);
  dbl(card("a"));
  key(card("a"), "Enter");
  key(card("a"), " ");
  at(document.body, "mousedown");
  document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await wait(30);
  out.againCalls = calls.slice(before).filter(c => c[1] === "a").map(c => c[0]);
  out.again = look("a");
  out.says = [...document.querySelectorAll(".say")].map(e => e.textContent);
  // another card opens meanwhile
  dbl(card("b"));
  await wait(10);
  out.other = look("b");
  out.otherCalls = n("open", "b");
  pend.b({t: "Opening session b…", err: false, opening: "Opening…"});
  // the session shows in ~/.claude/sessions: still on, until its window is on screen
  set[0].status = "idle";
  app.update(Object.assign({}, base, {sessions: set.map(s => Object.assign({}, s))}));
  await wait(50);
  out.listed = look("a");
  app.opened("a");
  await wait(30);
  out.ended = look("a");
  // the way back from GLM (its menu's answer): an open card, no dot, the ring at the row's end all the same
  out.beforeF = rest("f");
  reply(card("f"))({t: "Opening session f with Claude.", err: false, opening: "Opening with Claude…"});
  await wait(30);
  out.back = look("f");
  // an error answer, Python's error line, a null answer: each ends it
  dbl(card("c"));
  pend.c({t: "Its folder was deleted. Hide or delete it from its menu.", err: true});
  await wait(30);
  out.err = look("c");
  out.errSay = [...document.querySelectorAll(".say.err")].map(e => e.textContent);
  app.say({t: "Claude Code closed right after starting in b (exit code 1).", err: true}, "b");
  await wait(30);
  out.late = look("b");
  dbl(card("d"));
  pend.d(null);
  await wait(650);
  out.none = look("d");
  // Enter on a closed card shows it at once too; a held key's repeats start nothing
  key(card("e"), "Enter");
  out.enter = look("e");
  key(card("e"), "Enter", true);
  out.enterCalls = n("open", "e");
  out.lives = lives;
  // in ASCII: the dump's text is read back as UTF-8, and a "…" did not survive the way out
  parent.document.getElementById("tout").textContent = JSON.stringify(out).replace(/[\u0080-\uffff]/g,
    c => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""

# the picture: two closed cards (one opening), one open on GLM coming back, one closed at rest beside them
SHOT = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const S = o => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, where: "C:\\work\\" + o.id,
                                age: "14h", status: null, ctx: 84}, o);
  app.update({scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true, sessions: [
    S({id: "a", title: "tutorialize-fa"}), S({id: "b", title: "a session whose name is too long for its row"}),
    S({id: "f", title: "back from GLM", status: "idle", via: "GLM", ctx: 31}), S({id: "g", title: "at rest", ctx: 12})]});
  await wait(50);
  const card = id => [...document.querySelectorAll(".card[data-id]")].find(c => c.dataset.id === id);
  ["a", "b"].forEach(id => { openStart(id, "Opening…"); });
  reply(card("f"))({t: "Opening back from GLM with Claude.", err: false, opening: "Opening with Claude…"});
})();
</script>"""


def edge_page(dock, still=False, script=MEASURE, shot=None):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
        page = page.replace("<!--report-->", f.read(), 1)
    strips = {}  # the heroes, as the panel puts them in (mascot_js()): "beside its hero" needs one
    for name in ("hero-sleep", "hero-idle", "hero-sleep@2x", "hero-idle@2x"):
        with open(os.path.join(ROOT, "mascot", name + ".webp"), "rb") as f:
            strips[name] = "data:image/webp;base64," + base64.b64encode(f.read()).decode("ascii")
    page = page.replace("/*MASCOT*/", "window.MASCOT = %s;" % json.dumps(strips), 1)
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + script + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 486)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-opening-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=10000"] +
                           (["--screenshot=" + shot, "--window-size=%d,%d" % ((300, 330) if dock == "right" else (1100, 70))]
                            if shot else ["--dump-dom", "--window-size=1700,1000"]) + ["--force-device-scale-factor=1"] +
                           (["--force-prefers-reduced-motion"] if still else []) + ["file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        if shot:
            return os.path.exists(shot)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    def placed(self, p, before, top):
        """The ring alone at the title row's right end, on its centre line, clear of the title; nothing moved."""
        self.assertTrue(p["shown"] and p["opening"] and p["inCard"], p)
        self.assertEqual(p["text"], "")  # no words: the label, the tooltip and #live say it
        self.assertFalse(p["inMeta"])
        self.assertEqual(p["ring"], [10, 10])
        self.assertLessEqual(p["row"], 1, p)
        self.assertLessEqual(p["end"], 0 if top else 14, p)  # over the dot's column, or the hover arrow's room
        self.assertGreaterEqual(p["clear"], 2, p)  # never over the title
        self.assertFalse(p["dotSeen"])  # the ring stands in for the dot
        for k in ("name", "cut", "meta"):
            self.assertEqual(p[k], before[k], k)
        self.assertTrue(before["cut2"])  # the names are long enough that taking their room would show

    def check(self, o, still=False, top=False):
        p = o["press"]
        self.placed(p, o["before"], top)
        if not top:
            self.assertEqual(p["mid"], o["dotA"])  # a closed card: exactly in its grey dot's place
            self.assertEqual(p["end"], 0)
        self.assertIn("opening", p["label"])
        self.assertEqual(o["openCalls"], 1)
        self.assertEqual(p["anim"], "none" if still else "fade, spin")
        self.assertTrue(o["answered"]["shown"])
        self.assertEqual([t for t in o["lives"] if t.startswith("Opening")],
                         ["Opening session a…", "Opening session b…", "Opening session f with Claude."])  # once each
        self.assertEqual(o["againCalls"], [])  # no click(), no second open()
        self.assertTrue(o["again"]["shown"])
        self.assertEqual(o["says"], [])  # no "Double-click to open it."
        self.assertTrue(o["other"]["shown"])
        self.assertEqual(o["otherCalls"], 1)
        self.assertTrue(o["listed"]["shown"])  # listed in ~/.claude/sessions is not on screen
        self.assertFalse(o["ended"]["shown"] or o["ended"]["opening"])
        for k in ("name", "cut", "meta"):
            self.assertEqual(o["ended"][k], o["listed"][k], k)  # its going moves nothing either
        self.placed(o["back"], o["beforeF"], top)  # the way back from GLM: no dot on the card
        self.assertNotIn("opening", o["ended"]["label"])
        self.assertFalse(o["err"]["shown"])
        self.assertEqual(o["errSay"], ["Its folder was deleted. Hide or delete it from its menu."])
        self.assertFalse(o["late"]["shown"])
        self.assertFalse(o["none"]["shown"])
        self.assertTrue(o["enter"]["shown"])
        self.assertEqual(o["enterCalls"], 1)

    def test_right_dock(self):
        self.check(edge_page("right"))

    def test_top_dock(self):
        self.check(edge_page("top"), top=True)

    def test_reduced_motion(self):
        self.check(edge_page("right", still=True), still=True)


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--shots"]:
        for dock in ("right", "top"):
            path = os.path.abspath(os.path.join(sys.argv[2], "opening-%s.png" % dock))
            print(path, edge_page(dock, script=SHOT, shot=path))
    else:
        unittest.main()
