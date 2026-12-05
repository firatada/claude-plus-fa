# Unit tests for the screenshot strip's and the reply window's place and switches (agent-panel.pyw, taken out by
# ast: importing it would trip its one-instance mutex):
#   - snap back home: let go within SNAP_HOME logical px of their first place (in, out, exactly at the edge, at
#     another scale), the two windows glide back and the saved place is cleared; farther away it is kept; the
#     outline of the first place shows only while the drag is that near (a scripted pointer, no real input);
#   - each window's x and the panel's button keep one state per window ("shot_strip", "reply_window"), and neither
#     touches the other window's;
#   - the pages: the strip's and the reply window's x call close() on a press released in place, not after a drag;
#     the panel's two buttons are pressed while their window is open and say Show / Hide (headless Edge).
# Run: python -I tools/test-strip-home.py
import ast, ctypes, html, json, os, re, shutil, subprocess, tempfile, unittest
from ctypes import wintypes as wt

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())


def take(funcs=(), consts=(), methods=(), **extra):
    """The named top-level functions and constants, and Panel's named methods as a class P, in one namespace."""
    keep = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in funcs]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in consts for t in n.targets)] + keep
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


class Near(unittest.TestCase):
    ns = take(("near_home",), ("SNAP_HOME",))

    def test_the_snap_distance_is_40_logical_px(self):
        self.assertEqual(self.ns["SNAP_HOME"], 40)

    def test_in_out_and_exactly_at_the_edge(self):
        near, home = self.ns["near_home"], (1632, 0)
        for d in ((0, 0), (39, 0), (0, -39), (-20, 30)):
            self.assertTrue(near((1632 + d[0], d[1]), home), d)
        self.assertTrue(near((1672, 0), home))  # exactly 40: the edge counts
        self.assertTrue(near((1632 - 24, 32), home))  # 24, 32: exactly 40 on the diagonal
        for d in ((41, 0), (0, 41), (29, 29), (-300, 200)):
            self.assertFalse(near((1632 + d[0], d[1]), home), d)

    def test_screen_pixels_follow_the_scale(self):
        near, home = self.ns["near_home"], (2040, 0)
        self.assertTrue(near((2090, 0), home, 1.25))  # 50 px at 125 %: 40 logical
        self.assertFalse(near((2091, 0), home, 1.25))
        self.assertTrue(near((2100, 0), home, 1.5))
        self.assertFalse(near((2101, 0), home, 1.5))


class FakeUser32:
    """The pointer and the button as a script (x, y, held), read in strip_follow()'s order: the button, then the
    pointer; windows as rects. Nothing reaches Windows."""

    def __init__(self, path, rects):
        self.path, self.at, self.rects, self.moves = path, -1, rects, []

    def GetSystemMetrics(self, i):
        return 0

    def GetAsyncKeyState(self, b):
        self.at = min(self.at + 1, len(self.path) - 1)
        return 0x8000 if self.path[self.at][2] else 0

    def GetCursorPos(self, ref):
        x, y = self.path[max(self.at, 0)][:2]
        ref._obj.x, ref._obj.y = x, y

    def IsWindowVisible(self, h):
        return h in self.rects

    def GetWindowRect(self, h, ref):
        ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = self.rects[h]

    def SetWindowPos(self, h, after, x, y, w, hh, flags):
        self.moves.append((h, x, y))


class Drag(unittest.TestCase):
    """strip_follow() with a scripted pointer: the strip (hwnd 1, 498 x 97 at its first place, its top-right corner
    at 1632, 0) and the reply window (hwnd 2) dragged together."""

    HOME = (1632, 0)

    def run_drag(self, offset, start=None, scale=1.0, reply=True, placed=True, strip=True, settle=None):
        saved, marks, glides = {}, [], []
        right, top = start or self.HOME
        rects = {1: (right - 498, top, right, top + 97)} if strip else {}
        if reply:
            rects[2] = (0, top, 812, top + 400)
        p0 = (1500, top + 40)
        path = [(p0[0], p0[1], True), (p0[0] + 200, p0[1] + 150, True),  # far: no outline
                (p0[0] + offset[0], p0[1] + offset[1], True), (p0[0] + offset[0], p0[1] + offset[1], False)]
        u = FakeUser32(path, rects)
        first = self.HOME
        homes = {"strip": (first[0] - 498, first[1], 498, 97), "reply": (0, first[1], 812, 400)}

        def anchor(self, home=False):
            return (first if home else (self.strip_at or (right, top))) + (None,)
        ns = take(("near_home",), ("SNAP_HOME", "SHOT_MOVE"), ("strip_follow",), user32=u, wt=wt, ctypes=ctypes,
                  time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: saved.__setitem__(k, v))
        P = ns["P"]
        P.scale = lambda self, at=None: scale
        P.strip_anchor = anchor
        P.view_close = lambda self: None
        def rects_at(self, s, r, at=None, paired=False):
            """The first places; at a dropped place (at), where strip_rect() would settle them: settle(at) or there."""
            if at is None:
                got = homes
            else:
                got = settle(at) if settle else {"strip": (at[0] - 498, at[1], 498, 97), "reply": (0, at[1], 812, 400)}
            return {k: v for k, v in got.items() if (s if k == "strip" else r)}
        P.home_rects = rects_at
        P.home_mark = lambda self, h: marks.append(sorted(h) if h else None)
        P.glide_home = lambda self, moves: glides.append(moves)
        p = P()
        p.strip_at = None
        p.strip_hwnd, p.reply_hwnd, p.reply_now = 1, 2, (0, top, 812, 400) if placed else None
        d = {"n": 1, "moved": False}
        p.strip_follow(d)
        self.moves = u.moves
        return p, saved, marks, glides, d

    def test_let_go_near_home_snaps_back_and_forgets_the_place(self):
        for off in ((20, 10), (40, 0), (-24, 32), (0, -39)):
            p, saved, marks, glides, d = self.run_drag(off)
            self.assertTrue(d["moved"])
            self.assertIsNone(p.strip_at, off)
            self.assertIn("shot_strip_at", saved)
            self.assertIsNone(saved["shot_strip_at"])  # null: the first place, as if never dragged
            self.assertEqual(len(glides), 1)
            to = {m[0]: m[3] for m in glides[0] if m[0]}
            self.assertEqual(to[1][:2], (1632 - 498, 0))  # the strip glides to its first place
            self.assertEqual(to[2][:2], (0, 0))  # and the reply window to its own
            self.assertEqual(marks[-1], None)  # the outline is gone once let go
            self.assertIn(["reply", "strip"], marks)  # it showed while the drag was near

    def test_let_go_farther_keeps_where_it_was_dropped(self):
        for off in ((41, 0), (0, 41), (29, 29), (200, 150)):
            p, saved, marks, glides, d = self.run_drag(off)
            self.assertEqual(p.strip_at, (1632 + off[0], off[1]), off)
            self.assertEqual(saved["shot_strip_at"], [1632 + off[0], off[1]])
            self.assertEqual(len(glides), 1)  # asked to settle: the strip already stands where it settles
            to = {m[0]: m[3] for m in glides[0] if m[0]}
            self.assertEqual(to[1][:2], (1632 + off[0] - 498, off[1]))
            self.assertNotIn(["reply", "strip"], marks)  # never near: no outline
            self.assertTrue(all(m is None for m in marks))

    def test_a_place_dragged_before_snaps_home_when_dropped_near_it(self):
        p, saved, _, glides, _ = self.run_drag((620, -290), start=(1000, 300))  # ends at 1620, 10: 15.6 px off
        self.assertIsNone(p.strip_at)
        self.assertIsNone(saved["shot_strip_at"])
        self.assertEqual(len(glides), 1)

    def test_the_reply_window_alone_snaps_too(self):
        p, saved, marks, glides, _ = self.run_drag((10, 10), reply=True)
        self.assertIsNone(p.strip_at)
        p, saved, marks, glides, _ = self.run_drag((10, 10), reply=False, placed=False)  # the strip alone
        self.assertIsNone(p.strip_at)
        self.assertIn(["strip"], marks)

    def test_a_drag_right_after_a_drag_moves_the_reply_window_too(self):
        # reported 2026-12-04: a drag ends with reply_now cleared until the poll loop places the reply window again;
        # a press on its head in that gap moved the strip alone while the pointer stood on the reply window
        p, *_ = self.run_drag((200, 150), placed=False)
        moved = {h for h, _, _ in self.moves}
        self.assertEqual(moved, {1, 2})
        last = {h: (x, y) for h, x, y in self.moves}
        self.assertEqual(last[2], (0 + 200, 0 + 150))  # the same offset as the strip's
        self.assertEqual(last[1], (1632 - 498 + 200, 150))

    def test_a_hidden_reply_window_stays_put_whatever_reply_now_says(self):
        p, *_ = self.run_drag((200, 150), reply=False, placed=True)
        self.assertEqual({h for h, _, _ in self.moves}, {1})

    def test_a_drop_past_the_bottom_settles_in_the_work_area_and_that_place_is_kept(self):
        # reported 2026-12-06: dragged down past the screen's bottom edge, the place kept was the drop's (top 1011 on
        # a 1040 px work area); the pair glides to where strip_rect() keeps it and that place is the one saved
        def settle(at):
            y = min(at[1], 1040 - 164)
            return {"strip": (at[0] - 812, y, 812, 164), "reply": (0, y, 812, 1032 - y)}
        p, saved, _, glides, _ = self.run_drag((0, 1011), settle=settle)
        self.assertEqual(p.strip_at, (1632, 876))
        self.assertEqual(saved["shot_strip_at"], [1632, 876])
        to = {m[0]: (m[1:3], m[3][:2]) for m in glides[0] if m[0]}
        self.assertEqual(to[1], ((1134, 1011), (820, 876)))  # from the drop to its settled place
        self.assertEqual(to[2], ((0, 1011), (0, 876)))

    def test_the_reply_window_alone_starts_from_where_it_shows(self):
        # no strip shown: the drag starts from the reply window's top, not from a place saved lower; its drop
        # settles with the head above the taskbar (strip_rect()) and that top is kept
        def settle(at):
            return {"reply": (0, min(at[1], 1040 - 93), 812, 93)}
        p, saved, _, glides, _ = self.run_drag((0, 1000), start=(1632, 300), strip=False, settle=settle)
        self.assertEqual(p.strip_at, (1632, 947))
        self.assertEqual([m[0] for m in glides[0] if m[0] and m[3]], [2])
        p, saved, _, glides, _ = self.run_drag((0, -200), start=(1632, 947), strip=False, settle=settle)
        self.assertEqual(p.strip_at, (1632, 747))  # back up by what the pointer moved

    def test_at_125_percent_the_distance_is_in_logical_px(self):
        p, *_ = self.run_drag((50, 0), scale=1.25)
        self.assertIsNone(p.strip_at)
        p, *_ = self.run_drag((51, 0), scale=1.25)
        self.assertEqual(p.strip_at, (1683, 0))

    def test_a_press_released_in_place_is_no_drag(self):
        p, saved, marks, glides, d = self.run_drag((0, 0))
        # the path still swings far and back, so it moved; a press that never moves is a click:
        u = FakeUser32([(5, 5, True), (6, 6, False)], {1: (1134, 0, 1632, 97)})
        ns = take(("near_home",), ("SNAP_HOME", "SHOT_MOVE"), ("strip_follow",), user32=u, wt=wt, ctypes=ctypes,
                  time=type("T", (), {"sleep": staticmethod(lambda t: None)}), save_local=lambda k, v: saved.clear())
        P = ns["P"]
        P.scale, P.strip_anchor = (lambda self, at=None: 1.0), (lambda self, home=False: (1632, 0, None))
        q = P()
        q.strip_hwnd, q.reply_hwnd, q.reply_now, q.strip_at = 1, 2, None, (900, 9)
        d = {"n": 1, "moved": False}
        q.strip_follow(d)
        self.assertFalse(d["moved"])
        self.assertEqual(q.strip_at, (900, 9))  # untouched


class Place(unittest.TestCase):
    """place_reply() puts the reply window where reply_place() says, and home_rects() measures both first places
    without moving the reply window's box the panel holds."""

    def test_the_reply_window_goes_where_reply_place_says(self):
        moves = []
        u = type("U", (), {"IsWindowVisible": lambda self, h: False,
                           "SetWindowPos": lambda self, *a: moves.append(a), "ShowWindow": lambda self, *a: None})()
        ns = take(("put",), ("SHAPERS",), ("place_reply",), user32=u, wt=wt, ctypes=ctypes)
        def rect(h, ref):  # put() reads it back: where the last SetWindowPos put it (no monitor of another scale)
            x, y, w, hh = moves[-1][2:6]
            ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = x, y, x + w, y + hh
            return True
        u.GetWindowRect = rect
        p = ns["P"]()
        p.reply_ready, p.hwnd, p.reply_hwnd, p.reply_shown, p.reply_now, p.reply = True, 1, 2, True, None, None
        p.strip_drag = None
        p.reply_box, p.head_key, p.reply_sid = (0, 0, 812), {"tabs": []}, "s"
        p.reply_place = lambda box: (0, 0, 812, 300)
        p.zoom = lambda key, win, f: self.assertEqual((key, f), ("reply", 1.0))
        p.place_reply()
        self.assertEqual(moves, [(2, 0, 0, 0, 812, 300, 0x0004 | 0x0010 | 0x0040)])
        self.assertEqual(p.reply_now, (0, 0, 812, 300))

    def test_the_reply_window_is_left_alone_while_dragged(self):
        # strip_follow() moves it; placing it at the box from before the drag would pull it back under the pointer
        moves = []
        u = type("U", (), {"IsWindowVisible": lambda self, h: True,
                           "SetWindowPos": lambda self, *a: moves.append(a), "ShowWindow": lambda self, *a: moves.append(a)})()
        ns = take(("put",), ("SHAPERS",), ("place_reply",), user32=u, wt=wt, ctypes=ctypes)
        p = ns["P"]()
        p.reply_ready, p.hwnd, p.reply_hwnd, p.reply_shown, p.reply_now, p.reply = True, 1, 2, True, None, None
        p.reply_box, p.head_key, p.reply_sid = (0, 0, 812), {"tabs": []}, "s"
        p.reply_place = lambda box: (0, 0, 812, 300)
        p.zoom = lambda key, win, f: None
        p.strip_drag = {"n": 1, "thread": type("T", (), {"is_alive": lambda self: True})()}
        p.place_reply()
        self.assertEqual(moves, [])
        self.assertIsNone(p.reply_now)  # still to be placed once the drag ends
        p.strip_drag["thread"] = type("T", (), {"is_alive": lambda self: False})()
        u.GetWindowRect = lambda h, ref: True
        p.place_reply()
        self.assertTrue(moves)

    def test_home_rects_leave_the_current_box_alone(self):
        ns = take((), (), ("home_rects",))
        P = ns["P"]

        def rect(self, n, head, anchor, paired=None):
            self.reply_box = ((anchor[0] - 498 - 8 - 812 if paired else 0), anchor[1], 812) if head else None
            return ((anchor[0] - 498, anchor[1], 498, 85) if n else None), 3, 1.0
        P.strip_rect = rect
        P.strip_anchor = lambda self, home=False: (1632, 0, None) if home else (1900, 300, None)
        P.reply_place = lambda self, box: box + (300,)
        p = P()
        p.reply_box, p.strip_items = (0, 300, 812), [1, 2, 3]
        self.assertEqual(p.home_rects(True, True), {"strip": (1134, 0, 498, 85), "reply": (0, 0, 812, 300)})
        self.assertEqual(p.home_rects(False, True), {"reply": (0, 0, 812, 300)})
        self.assertEqual(p.reply_box, (0, 300, 812))  # the box the panel placed the window by is untouched
        # at a dragged place (strip_follow()'s settle): that anchor, laid out as a pair
        self.assertEqual(p.home_rects(True, True, (1900, 300, None), True),
                         {"strip": (1402, 300, 498, 85), "reply": (582, 300, 812, 300)})
        self.assertEqual(p.reply_box, (0, 300, 812))


class Switches(unittest.TestCase):
    """The x of each window and the panel's button for it share one state, kept under that window's own key."""

    def make(self, strip=True, reply=True):
        saved, calls = {}, []
        ns = take((), (), ("toggle_strip", "toggle_reply"), save_local=lambda k, v: saved.__setitem__(k, v))
        P = ns["P"]
        P.update_strip = lambda self: calls.append("strip")
        P.push = lambda self: calls.append("push")
        p = P()
        p.strip_on, p.reply_on = strip, reply
        return p, saved, calls

    def test_the_x_closes_and_the_button_opens_again(self):
        p, saved, calls = self.make()
        p.toggle_strip(False)  # the strip's x
        self.assertEqual((p.strip_on, saved), (False, {"shot_strip": False}))
        p.toggle_strip()  # the panel's button
        self.assertEqual((p.strip_on, saved), (True, {"shot_strip": True}))
        p.toggle_reply(False)  # the reply window's x
        self.assertEqual((p.reply_on, saved["reply_window"]), (False, False))
        p.toggle_reply()
        self.assertEqual((p.reply_on, saved["reply_window"]), (True, True))
        self.assertIn("push", calls)  # the panel's button shows the new state

    def test_the_button_twice_is_where_it_started_and_the_x_of_a_closed_window_keeps_it_closed(self):
        p, saved, _ = self.make()
        p.toggle_reply(); p.toggle_reply()
        self.assertTrue(p.reply_on)
        p.toggle_strip(False); p.toggle_strip(False)
        self.assertFalse(p.strip_on)

    def test_neither_touches_the_other_window(self):
        p, saved, _ = self.make()
        p.toggle_strip(False)
        self.assertTrue(p.reply_on)
        self.assertNotIn("reply_window", saved)
        p.toggle_reply(False)
        self.assertFalse(p.strip_on)
        self.assertEqual(set(saved), {"shot_strip", "reply_window"})

    def test_kept_across_restarts(self):
        store = {}
        ns = take(("strip_wanted", "reply_window_wanted"), (), local=lambda k: store.get(k))
        self.assertTrue(ns["strip_wanted"]() and ns["reply_window_wanted"]())  # nothing saved: both open
        store.update(shot_strip=False, reply_window=False)
        self.assertFalse(ns["strip_wanted"]() or ns["reply_window_wanted"]())
        store.update(shot_strip=True, reply_window=True, reply_open=False)  # folded is not closed
        self.assertTrue(ns["strip_wanted"]() and ns["reply_window_wanted"]())


EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
STUB = r"""<script>
window.T = {calls: []};
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { T.calls.push(k); return Promise.resolve(k === "press" ? 1 : k === "release" ? !!T.moved : null); }})};
</script>"""
PRESS = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const press = async (el, moved) => {
  T.moved = moved;
  const r = el.getBoundingClientRect(), o = {bubbles: true, button: 0, pointerId: 1, clientX: r.x + 5, clientY: r.y + 5};
  el.dispatchEvent(new PointerEvent("pointerdown", o));
  el.dispatchEvent(new PointerEvent("pointerup", o));
  await later(30);
};
(async () => {
  await later(50);
  const o = {};
  INIT
  const x = document.getElementById("close"), r = x.getBoundingClientRect();
  o.box = [Math.round(innerWidth - r.right), Math.round(r.top), Math.round(r.width), Math.round(r.height)];
  o.tip = x.dataset.tip || x.dataset.full;
  o.label = x.getAttribute("aria-label");
  await press(x, true);
  o.afterDrag = T.calls.filter(c => c === "close").length;
  await press(x, false);
  o.afterClick = T.calls.filter(c => c === "close").length;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""
PANEL = r"""<pre id="tout"></pre><script>
(async () => {
  const base = {sessions: [], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500, claude: null};
  const look = () => ["replyw", "shots"].map(id => { const b = document.getElementById(id), r = b.getBoundingClientRect();
    return [b.hidden, b.getAttribute("aria-pressed"), b.dataset.full, b.getAttribute("aria-label"), Math.round(r.height)]; });
  const o = {};
  for (const [k, strip, reply] of [["both", true, true], ["strip", true, false], ["reply", false, true], ["none", false, false], ["off", null, null]]) {
    app.update(Object.assign({}, base, {strip, reply}));
    o[k] = look();
  }
  o.hide = Math.round(document.getElementById("hide").getBoundingClientRect().height);
  o.title = Math.round(document.querySelector("h1").getBoundingClientRect().height);
  app.update(Object.assign({}, base, {strip: true, reply: true}));
  document.getElementById("replyw").click();
  document.getElementById("shots").click();
  o.calls = T.calls.slice();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge(name, test, size):
    """The repo's page with STUB in front of its first script and test before </body>, in headless Edge; what the
    test wrote into #tout."""
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + STUB + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + test + page[at:]
    d = tempfile.mkdtemp(prefix="claude-plus-test-striphome-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=3000", "--dump-dom",
                            "--window-size=" + size, "--force-device-scale-factor=1", "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Pages(unittest.TestCase):
    def test_the_strips_x_closes_it_on_a_click_not_after_a_drag(self):
        o = edge("agent-shots.html", PRESS.replace("INIT", 'shotStrip.update([{at: 1, name: "a.png", pin: false, num: 1, title: "a", when: "10:00"}], 1, 73);'), "560,140")
        self.assertNotIn("error", o)
        self.assertEqual(o["tip"], "Close the screenshot strip")
        self.assertEqual(o["label"], "Close the screenshot strip")
        self.assertEqual(o["box"], [6, 12, 20, 20])  # in the corner, on the cards' top row, Pin's size
        self.assertEqual((o["afterDrag"], o["afterClick"]), (0, 1))

    def test_the_reply_windows_x_closes_it_on_a_click_not_after_a_drag(self):
        init = ('reply.head({tabs: [{sid: "s1", name: "one", dot: "open", when: "", on: true, full: "one"}], '
                'meta: {name: "one", where: "C:\\\\x", line: ""}, open: true});')
        o = edge("agent-reply.html", PRESS.replace("INIT", init), "860,400")
        self.assertNotIn("error", o)
        self.assertEqual(o["tip"], "Close the Reply window")
        self.assertEqual(o["label"], "Close the Reply window")
        self.assertEqual(o["box"][2:], [34, 46])  # the fold button's twin
        self.assertEqual((o["afterDrag"], o["afterClick"]), (0, 1))

    def test_the_panels_buttons_show_each_windows_state(self):
        o = edge("agent-panel.html", PANEL, "304,500")
        self.assertNotIn("error", o)
        R, S = "the Reply window", "the screenshot strip"
        self.assertEqual(o["both"], [[False, "true", "Hide " + R, "Hide " + R, 26], [False, "true", "Hide " + S, "Hide " + S, 26]])
        self.assertEqual(o["strip"][0][:3], [False, "false", "Show " + R])
        self.assertEqual(o["strip"][1][:3], [False, "true", "Hide " + S])
        self.assertEqual(o["reply"][0][:3], [False, "true", "Hide " + R])
        self.assertEqual(o["reply"][1][:3], [False, "false", "Show " + S])
        self.assertEqual([b[1] for b in o["none"]], ["false", "false"])
        self.assertEqual([b[0] for b in o["off"]], [True, True])  # keeper off: neither button
        self.assertEqual(o["hide"], 26)  # the same height as the hide button beside them
        self.assertEqual(o["title"], 20)  # "Field Agents" stays on one line
        self.assertEqual(o["calls"][-2:], ["reply_window", "strip"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
