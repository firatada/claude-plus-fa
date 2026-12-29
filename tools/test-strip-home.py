# Unit tests for the screenshot strip's and the reply window's place, size and switches (agent-panel.pyw, taken out by
# ast: importing it would trip its one-instance mutex). The two windows stand, move and size each on its own; the only
# link is that either let go near its first place takes its first place and first size (2026-12-06):
#   - the magnet, snap(): SNAP logical px (in, out, exactly at the edge, at another scale) from a first place, or a
#     work-area or panel edge;
#   - the drag, strip_follow() with a scripted pointer (no real input): each window moved alone, the other never
#     moved; let go near its first place, a window sized and moved elsewhere takes its first place AND first size
#     (outlined while near); edges, Alt, the state kept;
#   - the resize, sized() and band_sizing_follow(): every edge and corner of one window, least sizes, the work area;
#     the other window's state never touched; what is kept read back as after a restart;
#   - each window's x and the panel's button keep one state per window ("shot_strip", "reply_window"), and neither
#     touches the other window's;
#   - the pages: the strip's and the reply window's x call close() on a press released in place, not after a drag;
#     every edge and corner of both is a grip that sends its side (folded, the reply window's sides only);
#     the panel's two buttons are pressed while their window is open and say Show / Hide (headless Edge).
# Run: python -I tools/test-strip-home.py
import ast, ctypes, html, json, os, re, shutil, subprocess, tempfile, threading, unittest
from ctypes import wintypes as wt

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())


def take(funcs=(), consts=(), methods=(), **extra):
    """The named top-level functions and constants, and Panel's named methods as a class P, in one namespace."""
    keep = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in funcs]
    names = lambda t: [getattr(t, "id", "")] + [getattr(e, "id", "") for e in getattr(t, "elts", [])]  # a, b = ...
    keep = [n for n in TREE.body if isinstance(n, ast.Assign)
            and any(x in consts for t in n.targets for x in names(t))] + keep
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


class Near(unittest.TestCase):
    """One magnet distance for every place: SNAP logical px in a straight line, the edge itself counting."""
    ns = take(("snap",), ("SNAP",))

    def near(self, at, home, scale=1.0):
        """at, home: a top-right corner (right, top); a window 100 px wide let go there, home a "tr" place."""
        place = [{"name": "home", "to": (home[0] - 100, home[1]), "how": "tr", "w": 100}]
        box = (at[0] - 100, at[1], 100, 50)
        return self.ns["snap"](box, place, [], [], self.ns["SNAP"] * scale)[0] == "home"

    def test_one_snap_distance_of_24_logical_px(self):
        self.assertEqual(self.ns["SNAP"], 24)

    def test_in_out_and_exactly_at_the_edge(self):
        near, home = self.near, (1632, 0)
        for d in ((0, 0), (23, 0), (0, -23), (-12, 16)):
            self.assertTrue(near((1632 + d[0], d[1]), home), d)
        self.assertTrue(near((1656, 0), home))  # exactly 24: the edge counts
        self.assertTrue(near((1632 - 24 * 3 // 5, 24 * 4 // 5), home))  # 14.4, 19.2 -> 14, 19: inside on the diagonal
        for d in ((25, 0), (0, 25), (18, 18), (-300, 200)):
            self.assertFalse(near((1632 + d[0], d[1]), home), d)

    def test_screen_pixels_follow_the_scale(self):
        near, home = self.near, (2040, 0)
        self.assertTrue(near((2070, 0), home, 1.25))  # 30 px at 125 %: 24 logical
        self.assertFalse(near((2071, 0), home, 1.25))
        self.assertTrue(near((2076, 0), home, 1.5))
        self.assertFalse(near((2077, 0), home, 1.5))


class Snap(unittest.TestCase):
    """snap(): the first place it is near wins, else each axis on its nearest line within t."""
    sn = staticmethod(take(("snap",))["snap"])

    def test_a_place_by_its_corner(self):
        home = [{"name": "home", "to": (1134, 0), "how": "tr", "w": 498}]
        self.assertEqual(self.sn((1150, 10, 498, 97), home, [], [], 24), ("home", 1134, 0))
        self.assertEqual(self.sn((1158, 0, 498, 97), home, [], [], 24), ("home", 1134, 0))  # 24: counts
        self.assertEqual(self.sn((1159, 0, 498, 97), home, [], [], 24)[0], None)
        # "tr" compares the right ends: a narrower window whose right end is home's
        self.assertEqual(self.sn((1300, 0, 332, 97), home, [], [], 24)[0], "home")
        tl = [{"name": "home", "to": (0, 0), "how": "tl"}]
        self.assertEqual(self.sn((10, 10, 812, 400), tl, [], [], 24), ("home", 0, 0))
        # "tl" compares the left ends: a wider or narrower window whose top-left is home's
        self.assertEqual(self.sn((15, -5, 1300, 900), tl, [], [], 24), ("home", 0, 0))

    def test_each_axis_on_its_nearest_line(self):
        xs, ys = [(0, "l"), (1920, "r"), (1632, "r")], [(0, "t"), (1040, "b")]
        self.assertEqual(self.sn((10, 500, 498, 97), [], xs, ys, 24), (None, 0, 500))  # the left edge
        self.assertEqual(self.sn((1120, 15, 498, 97), [], xs, ys, 24), (None, 1134, 0))  # the panel's edge, the top
        self.assertEqual(self.sn((1415, 930, 498, 97), [], xs, ys, 24), (None, 1422, 943))  # the right, the bottom
        self.assertEqual(self.sn((1395, 930, 498, 97), [], xs, ys, 24), (None, 1395, 943))  # 27 from 1422: free
        self.assertEqual(self.sn((600, 500, 498, 97), [], xs, ys, 24), (None, 600, 500))  # nothing near: as dropped
        self.assertEqual(self.sn((1125, 0, 498, 97), [], [(1640, "r"), (1632, "r")], [], 24)[1], 1134)  # the nearer


class FakeUser32:
    """The pointer and the button as a script (x, y, held[, alt]), read in strip_follow()'s order: the button, then
    the pointer; windows as rects. Alt is read without moving the script on. Nothing reaches Windows."""

    def __init__(self, path, rects):
        self.path, self.at, self.rects, self.moves = path, -1, rects, []

    def GetSystemMetrics(self, i):
        return 0

    def GetAsyncKeyState(self, b):
        if b == 0x12:  # VK_MENU: Alt
            step = self.path[max(self.at, 0)]
            return 0x8000 if len(step) > 3 and step[3] else 0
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


WA = type("R", (), {"left": 0, "top": 0, "right": 1920, "bottom": 1040})()


def fake_rects(self, who, **state):
    """A layout as strip_rect() and reply_box_at() make it on a 1920 x 1040 work area with the panel docked right at
    1640, each window from its own state alone: the strip grows left from its corner (first place 1632, 0) at its
    size (first size 498 x 97), the reply window from its top-left (first place 0, 0) at its size (first size
    812 x 400), each held in the work area (the reply window's 85 px head above REPLY_BELOW 8)."""
    st = dict(strip_at=self.strip_at, strip_want=self.strip_want, reply_at=self.reply_at, reply_want=self.reply_want)
    st.update(state)
    if who == "strip":
        right, top = st["strip_at"] or (1632, 0)
        w, h = (st["strip_want"][0] or 498), (st["strip_want"][1] or 97)
        return {"strip": (right - w, min(top, 1040 - h), w, h)}
    x, y = st["reply_at"] or (0, 0)
    w, h = (st["reply_want"][0] or 812), (st["reply_want"][1] or 400)
    return {"reply": (x, min(y, 1040 - 8 - 85), w, h)}


class Drag(unittest.TestCase):
    """strip_follow() with a scripted pointer (no real input): the strip (hwnd 1), the reply window (hwnd 2) and the
    panel (hwnd 9, docked right at 1640). The real snap(), band_places(), drop_state() and band_first(); the layout
    is fake_rects()."""

    def run_drag(self, who, offset, strip_at=None, reply_at=None, strip_want=None, reply_want=None, scale=1.0,
                 strip=True, reply=True, alt=False, start=None):
        saved, marks, glides = {}, [], []
        rects = {9: (1640, 0, 1920, 1040)}
        u = FakeUser32([], rects)
        ns = take(("snap", "band_first"), ("SNAP", "SHOT_MOVE", "SHOT_GAP", "VK_ALT"),
                  ("strip_follow", "band_places", "drop_state", "band_save"), user32=u, wt=wt, ctypes=ctypes,
                  time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: saved.__setitem__(k, v))
        P = ns["P"]
        P.scale = lambda self, at=None: scale
        P.view_close = lambda self: None
        P.work_area = lambda self, r=None: WA
        P.strip_anchor = lambda self, home=False: (1632, 0, WA)
        P.band_rects = fake_rects
        P.home_mark = lambda self, h, who=None: marks.append(sorted(k for k in h if who is None or k == who) if h else None)
        P.glide_home = lambda self, moves: glides.append(moves)
        q = P()
        q.strip_at, q.reply_at = strip_at, reply_at
        q.strip_want, q.reply_want = list(strip_want or [None, None]), list(reply_want or [None, None])
        for k, h, on in (("strip", 1, strip), ("reply", 2, reply)):
            if on:
                x, y, w, hh = q.band_rects(k)[k]
                rects[h] = (x, y, x + w, y + hh)
        grab = rects[1 if who == "strip" else 2]
        p0 = start or (grab[0] + 40, grab[1] + 20)
        u.path = [(p0[0], p0[1], True), (p0[0] + 300, p0[1] + 200, True),  # far: nothing near
                  (p0[0] + offset[0], p0[1] + offset[1], True, alt), (p0[0] + offset[0], p0[1] + offset[1], False, alt)]
        q.zooms = {}
        q.strip_hwnd, q.reply_hwnd, q.hwnd, q.visible, q.opts = 1, 2, 9, True, {"dock": "right"}
        q.reply_now = (0, 0, 812, 400)
        d = {"n": 1, "moved": False, "who": who}
        q.strip_follow(d)
        self.moves = u.moves
        self.glides = {m[0]: m[2] for g in glides for m in g if m[2]}
        return q, saved, marks, d

    def test_the_reply_window_moves_alone_by_its_head(self):
        q, saved, _, d = self.run_drag("reply", (200, 150))
        self.assertTrue(d["moved"])
        self.assertEqual({h for h, _, _ in self.moves}, {2})  # the reply window alone, the strip never moved
        self.assertEqual(q.reply_at, (200, 150))
        self.assertIsNone(q.strip_at)  # the strip's place untouched
        self.assertEqual(saved["reply_at"], [200, 150])
        self.assertIsNone(saved["shot_strip_at"])
        self.assertNotIn(1, self.glides)
        self.assertNotIn("band_joined", saved)

    def test_the_strip_moves_alone(self):
        q, saved, _, _ = self.run_drag("strip", (-200, 600), reply_at=(300, 200))
        self.assertEqual({h for h, _, _ in self.moves}, {1})
        self.assertEqual(q.strip_at, (1632 - 200, 600))
        self.assertEqual(q.reply_at, (300, 200))  # where it stood, never moved
        self.assertNotIn(2, self.glides)

    def test_neither_drop_beside_the_other_joins_or_moves_it(self):
        # the strip let go 10 px off the reply window's side: it stays where it was let go, the reply window as it is
        q, _, marks, _ = self.run_drag("strip", (100 + 812 + 8 + 10 - 1134, 350), strip_at=(1632, 0),
                                       reply_at=(100, 200))
        self.assertEqual(q.strip_at, (100 + 812 + 18 + 498, 350))
        self.assertEqual(q.reply_at, (100, 200))
        self.assertEqual([m for m in marks if m], [])  # no outline: only a first place is a place
        q, *_ = self.run_drag("reply", (1134 - 8 - 812 + 10, 50), strip_at=(1632, 0), reply_at=(0, 0))
        self.assertEqual(q.reply_at, (1134 - 8 - 812 + 10, 50))
        self.assertEqual(q.strip_at, (1632, 0))

    def test_the_reply_window_sized_and_moved_let_go_near_its_first_place_takes_its_first_place_and_size(self):
        for near in ((10, 10), (24, 0), (-12, 16), (0, -23)):
            off = (0 - 300 + near[0], 0 - 400 + near[1])  # from (300, 400) to near (0, 0)
            q, saved, marks, _ = self.run_drag("reply", off, reply_at=(300, 400), reply_want=[1000, 600],
                                               strip_at=(1500, 500), strip_want=[400, 200])
            self.assertIsNone(q.reply_at, near)
            self.assertEqual(q.reply_want, [None, None])  # the first size
            self.assertEqual((saved["reply_at"], saved["reply_width"], saved["reply_height"]), (None, None, None))
            self.assertEqual(self.glides[2], (0, 0, 812, 400))  # glides to the first place at the first size
            self.assertEqual((q.strip_at, q.strip_want), ((1500, 500), [400, 200]))  # the strip untouched
            self.assertNotIn(1, self.glides)
            self.assertIn(["reply"], marks)  # the first place and size outlined while near
            self.assertEqual(marks[-1], None)  # gone once let go

    def test_the_strip_sized_and_moved_let_go_near_its_first_place_takes_its_first_place_and_size(self):
        for near in ((10, 10), (24, 0), (-12, 16)):
            # its corner from (1300, 600) to near (1632, 0): a 400 px wide strip compared by its right end
            off = (1632 - 1300 + near[0], 0 - 600 + near[1])
            q, saved, marks, _ = self.run_drag("strip", off, strip_at=(1300, 600), strip_want=[400, 300],
                                               reply_at=(200, 100), reply_want=[900, 700])
            self.assertIsNone(q.strip_at, near)
            self.assertEqual(q.strip_want, [None, None])
            self.assertEqual((saved["shot_strip_at"], saved["shot_strip_size"]), (None, None))
            self.assertEqual(self.glides[1], (1134, 0, 498, 97))
            self.assertEqual((q.reply_at, q.reply_want), ((200, 100), [900, 700]))  # the reply window untouched
            self.assertIn(["strip"], marks)

    def test_let_go_farther_than_the_magnet_keeps_its_size(self):
        q, saved, marks, _ = self.run_drag("reply", (-300 + 30, -400 + 2), reply_at=(300, 400), reply_want=[1000, 600])
        self.assertEqual(q.reply_at, (30, 0))  # 30 px off home: not home; the top edge 2 px off pulls it up, x free
        self.assertEqual(q.reply_want, [1000, 600])  # its size kept
        self.assertEqual(saved["reply_width"], 1000)

    def test_never_moved_a_window_dropped_home_again_settles_there(self):
        q, *_ = self.run_drag("strip", (10, -12))
        self.assertIsNone(q.strip_at)
        q, *_ = self.run_drag("reply", (-10, 12))
        self.assertIsNone(q.reply_at)

    def test_alt_held_lets_it_go_where_dropped(self):
        q, *_ = self.run_drag("reply", (-300 + 10, -400 + 10), reply_at=(300, 400), reply_want=[1000, 600], alt=True)
        self.assertEqual((q.reply_at, q.reply_want), ((10, 10), [1000, 600]))  # no snap home, nor to an edge
        q, *_ = self.run_drag("strip", (1632 - 1300 + 5, -600 + 5), strip_at=(1300, 600), alt=True)
        self.assertEqual(q.strip_at, (1637, 5))

    def test_work_area_and_panel_edges_pull_a_window_flush(self):
        q, *_ = self.run_drag("strip", (-500, 15), strip_at=(1632, 400))
        self.assertEqual(q.strip_at[1], 400 + 15)  # the top line is 400 + 15 px away: free
        q, *_ = self.run_drag("strip", (-500, -385), strip_at=(1632, 400))
        self.assertEqual(q.strip_at, (1132, 0))  # 15 px from the work area's top: on it
        q, *_ = self.run_drag("strip", (-12, 300), strip_at=(1632, 400))
        self.assertEqual(q.strip_at, (1632, 700))  # 12 px from the panel's edge: SHOT_GAP from it
        q, *_ = self.run_drag("reply", (17, 300), reply_at=(30, 300))
        self.assertEqual(q.reply_at, (30 + 17, 600))  # 47 px from the left edge: free
        q, *_ = self.run_drag("reply", (-20, 300), reply_at=(30, 300))
        self.assertEqual(q.reply_at, (0, 600))  # 10 px from it: flush

    def test_at_125_percent_the_distance_is_in_logical_px(self):
        q, *_ = self.run_drag("strip", (-500, -370), strip_at=(1632, 400), scale=1.25)
        self.assertEqual(q.strip_at, (1132, 0))  # 30 px = 24 logical from the work area's top: on it
        q, *_ = self.run_drag("strip", (-500, -369), strip_at=(1632, 400), scale=1.25)
        self.assertEqual(q.strip_at, (1132, 31))

    def test_each_moves_while_the_other_is_hidden(self):
        q, *_ = self.run_drag("strip", (-300, 400), reply=False)
        self.assertEqual({h for h, _, _ in self.moves}, {1})
        self.assertEqual(q.strip_at, (1332, 400))
        q, *_ = self.run_drag("reply", (300, 200), strip=False)
        self.assertEqual({h for h, _, _ in self.moves}, {2})
        self.assertEqual((q.reply_at, q.strip_at), ((300, 200), None))

    def test_a_drop_past_the_bottom_settles_in_the_work_area_and_that_place_is_kept(self):
        q, saved, _, _ = self.run_drag("reply", (0, 1500), reply_at=(100, 100))
        self.assertEqual(q.reply_at[1], 1040 - 8 - 85)  # where the layout keeps it: its head above the taskbar
        self.assertEqual(saved["reply_at"][1], 947)
        q, saved, _, _ = self.run_drag("strip", (-300, 1500))
        self.assertEqual(q.strip_at[1], 1040 - 97)

    def test_a_press_released_in_place_is_no_drag(self):
        saved = {}
        u = FakeUser32([(5, 5, True), (6, 6, False)], {1: (1134, 0, 1632, 97)})
        ns = take(("snap",), ("SNAP", "SHOT_MOVE", "VK_ALT"), ("strip_follow",), user32=u, wt=wt,
                  ctypes=ctypes, time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: saved.clear())
        P = ns["P"]
        P.scale = lambda self, at=None: 1.0
        q = P()
        q.strip_hwnd, q.reply_hwnd, q.strip_at = 1, 2, (900, 9)
        d = {"n": 1, "moved": False, "who": "strip"}
        q.strip_follow(d)
        self.assertFalse(d["moved"])
        self.assertEqual(q.strip_at, (900, 9))  # untouched


class Size(unittest.TestCase):
    """sized(): every edge and corner of one window, its least size and the work area; it knows no other window."""
    sz = staticmethod(take(("sized",))["sized"])
    WA = (0, 0, 1920, 1040)
    R, S = (300, 200, 812, 500), (1300, 600, 498, 97)

    def test_every_edge_and_corner_of_the_reply_window(self):
        cases = {"l": (250, 200, 862, 500), "r": (300, 200, 762, 500), "t": (300, 170, 812, 530),
                 "b": (300, 200, 812, 470), "lt": (250, 170, 862, 530), "rt": (300, 170, 762, 530),
                 "lb": (250, 200, 862, 470), "rb": (300, 200, 762, 470)}
        for edge, want in cases.items():
            self.assertEqual(self.sz(edge, self.R, -50, -30, (540, 240), self.WA), want, edge)

    def test_every_edge_and_corner_of_the_strip(self):
        for edge, want in {"l": (1260, 600, 538, 97), "r": (1300, 600, 538, 97), "t": (1300, 560, 498, 137),
                           "b": (1300, 600, 498, 137), "lt": (1260, 560, 538, 137), "rt": (1300, 560, 538, 137),
                           "lb": (1260, 600, 538, 137), "rb": (1300, 600, 538, 137)}.items():
            dx = -40 if "l" in edge else 40
            dy = -40 if "t" in edge else 40
            self.assertEqual(self.sz(edge, self.S, dx, dy, (186, 85), self.WA), want, edge)

    def test_never_under_the_least_size_nor_out_of_the_work_area(self):
        low = (540, 240)
        self.assertEqual(self.sz("rb", self.R, -2000, -2000, low, self.WA), (300, 200, 540, 240))
        self.assertEqual(self.sz("lt", self.R, 2000, 2000, low, self.WA), (300 + 812 - 540, 200 + 500 - 240, 540, 240))
        self.assertEqual(self.sz("lt", self.R, -2000, -2000, low, self.WA), (0, 0, 1112, 700))
        self.assertEqual(self.sz("rb", self.R, 5000, 5000, low, self.WA), (300, 200, 1620, 840))
        self.assertEqual(self.sz("lt", self.S, 2000, 2000, (186, 85), self.WA), (1300 + 498 - 186, 600 + 97 - 85, 186, 85))
        got = self.sz("rb", (0, 0, 812, 500), 10, 10, (540 * 1.25, 240 * 1.25), self.WA)  # a fractional least size
        self.assertTrue(all(isinstance(v, int) for v in got))


class Independent(unittest.TestCase):
    """band_resize() and band_sizing_follow() with a scripted pointer (no real input), the real band_sized_state(),
    band_low(), band_size_save(), band_save() and band_unsize(): one window sized, the other's state never touched;
    what is kept is read back by the readers a restart uses (strip_at(), reply_at(), strip_sized(), reply_wanted())."""

    def run_size(self, who, edge, path, scale=1.0, strip_at=None, reply_at=None, folded=False, store=None,
                 reply_now=None, strip_now=None, reply_want=None, hist_open=None, head_h=0, step=None, seen=None):
        """step(n, p): called as the button is read for the n-th time (the page measuring a new head, say); seen: a
        list that gets every box the drag sets, in order."""
        import queue
        at, store, held = [0], ({} if store is None else store), []

        class U:  # the button is read first each turn, then the pointer: each read of the button is the next step
            def GetSystemMetrics(self, i): return 0
            def GetAsyncKeyState(self, b):
                at[0] += 1
                if step and held:
                    step(at[0], held[0])
                return 0x8000 if path[min(at[0], len(path) - 1)][2] else 0
            def GetCursorPos(self, ref):
                ref._obj.x, ref._obj.y = path[min(at[0], len(path) - 1)][:2]
            def IsWindowVisible(self, h): return True
        ns = take(("sized", "strip_at", "reply_at", "strip_sized", "reply_wanted", "reply_min_w", "reply_low"),
                  ("SHOT_W", "SHOT_H", "SHOT_PAD", "SHOT_VPAD", "SHOT_X", "REPLY_MIN_W", "REPLY_MIN_H", "EDGES",
                   "REPLY_MIN_MAIN", "HIST_LIST_W", "HIST_STRIP_W", "HIST_NARROW", "REPLY_MIN_BODY"),
                  ("band_resize", "band_sizing_follow", "band_sized_state", "band_low", "band_size_save",
                   "band_save", "band_unsize", "band_shown"),
                  user32=U(), wt=wt, ctypes=ctypes, threading=threading,
                  time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: store.__setitem__(k, v), local=lambda k, d=None: store.get(k, d))
        p = ns["P"]()
        p.scale, p.zooms, p.events, p.size_queued = (lambda at=None: scale), {}, queue.Queue(), False
        p.update_strip, p.reply_open, p.reply_sizing = (lambda: None), not folded, None
        p.hist_open, p.head_h = hist_open, head_h
        p.work_area = lambda r=None: WA
        p.strip_at, p.reply_at = strip_at, reply_at
        p.strip_want, p.reply_want = [None, None], list(reply_want or [None, None])
        p.reply_hwnd, p.strip_hwnd = 2, 1
        p.reply_now = reply_now or (100, 100, int(812 * scale), int(400 * scale))
        p.strip_now = strip_now or (1134, 0, int(498 * scale), int(85 * scale))
        held.append(p)
        if seen is not None:
            real = p.band_sized_state
            p.band_sized_state = lambda w, e, b0, b: (seen.append(b), real(w, e, b0, b))
        p.band_resize(who, edge)
        if p.reply_sizing:
            p.reply_sizing.join(5)
        self.ns, self.store = ns, store
        return p

    def test_the_reply_window_sized_leaves_the_strip_as_it_is(self):
        for edge, path in (("rb", [(0, 0, True), (100, 60, False)]), ("lt", [(0, 0, True), (-50, -40, False)]),
                           ("t", [(0, 0, True), (0, -50, False)]), ("r", [(0, 0, True), (500, 0, False)])):
            p = self.run_size("reply", edge, path, strip_at=(1632, 0))
            self.assertEqual((p.strip_at, p.strip_want), ((1632, 0), [None, None]), edge)
        p = self.run_size("reply", "rb", [(0, 0, True), (100, 60, False)])
        self.assertEqual(p.reply_want, [912, 460])
        self.assertIsNone(p.reply_at)  # its top-left did not move: still its first place
        self.assertEqual(p.events.queue[0], "band-size")
        self.assertEqual(p.events.queue[-1], "band-sized")
        p = self.run_size("reply", "lt", [(0, 0, True), (-50, -40, False)])
        self.assertEqual((p.reply_at, p.reply_want), ((50, 60), [862, 440]))

    def test_the_strip_sized_leaves_the_reply_window_as_it_is(self):
        for edge, path in (("b", [(0, 0, True), (0, 300, False)]), ("l", [(0, 0, True), (-300, 0, False)]),
                           ("lt", [(0, 0, True), (-60, 40, False)])):
            p = self.run_size("strip", edge, path, reply_at=(100, 100))
            self.assertEqual((p.reply_at, p.reply_want), ((100, 100), [None, None]), edge)
        p = self.run_size("strip", "b", [(0, 0, True), (0, 300, False)])
        self.assertEqual(p.strip_want, [None, 385])
        self.assertIsNone(p.strip_at)  # its corner did not move
        p = self.run_size("strip", "l", [(0, 0, True), (-300, 0, False)])
        self.assertEqual(p.strip_want, [798, None])
        self.assertIsNone(p.strip_at)  # the left edge: the top-right corner stays
        p = self.run_size("strip", "rb", [(0, 0, True), (-100, 40, False)])
        self.assertEqual((p.strip_at, p.strip_want), ((1532, 0), [398, 125]))

    def test_folded_the_reply_window_sizes_only_from_its_sides(self):
        p = self.run_size("reply", "rb", [(0, 0, True), (100, 60, False)], folded=True)
        self.assertEqual(p.reply_want, [912, None])
        p = self.run_size("reply", "b", [(0, 0, True), (0, 60, False)], folded=True)
        self.assertIsNone(p.reply_sizing)  # no thread: nothing to size

    def test_at_125_percent_sizes_are_kept_in_logical_px(self):
        p = self.run_size("reply", "rb", [(0, 0, True), (125, 75, False)], scale=1.25)
        self.assertEqual(p.reply_want, [912, 460])

    def test_what_is_kept_comes_back_after_a_restart(self):
        store = {}
        p = self.run_size("reply", "lt", [(0, 0, True), (-50, -40, False)], strip_at=(1500, 300), store=store)
        p.reply_now = (50, 60, 862, 440)
        p.band_size_save()
        self.assertEqual(store["reply_at"], [50, 60])
        self.assertEqual((store["reply_width"], store["reply_height"]), (862, 440))
        self.assertEqual(store["shot_strip_at"], [1500, 300])
        self.assertNotIn("band_joined", store)
        self.assertNotIn("reply_gap", store)
        # a new panel reads the same places and sizes back
        ns = self.ns
        self.assertEqual((ns["reply_at"](), ns["strip_at"](), ns["reply_wanted"](), ns["strip_sized"]()),
                         ((50, 60), (1500, 300), [862, 440], [None, None]))
        # the new panel, as it read them: the strip sized from its left and bottom
        p = self.run_size("strip", "lb", [(0, 0, True), (-200, 100, False)], strip_at=(1500, 300), store=store,
                          reply_at=(50, 60), reply_want=[862, 440], reply_now=(50, 60, 862, 440),
                          strip_now=(1002, 300, 498, 85))
        self.assertEqual(p.strip_at, (1500, 300))
        p.strip_now = (802, 300, 698, 185)
        p.band_size_save()
        ns = self.ns
        self.assertEqual((ns["strip_sized"](), ns["strip_at"](), ns["reply_at"](), ns["reply_wanted"]()),
                         ([698, 185], (1500, 300), (50, 60), [862, 440]))  # the left and bottom: the corner stays

    def test_a_double_click_forgets_that_windows_sides_alone(self):
        p = self.run_size("reply", "rb", [(0, 0, True), (100, 60, False)])
        p.strip_want = [400, 200]
        p.band_unsize("reply", "b")
        self.assertEqual((p.reply_want, p.strip_want), ([912, None], [400, 200]))
        p.band_unsize("strip", "r")
        self.assertEqual((p.reply_want, p.strip_want), ([912, None], [None, 200]))

    # The reply window's least size (2026-12-27; memory/reply.md, Resize): measured from its page, held at every step
    # of the drag itself (the window is never drawn smaller and set back), in logical px at every scale.
    FAR = [(0, 0, True), (-300, -150, True), (-2000, -2000, True), (-2000, -2000, False)]

    def test_the_least_size_holds_at_every_step_of_the_drag(self):
        for scale in (1.0, 1.25, 1.5):
            for hist, head, least in ((None, 0, (480, 352)), (False, 81, (480, 352)), (True, 81, (622, 352)),
                                      (None, 149, (480, 420)), (True, 183, (622, 454))):
                seen = []
                p = self.run_size("reply", "rb", self.FAR, scale=scale, hist_open=hist, head_h=head, seen=seen)
                self.assertEqual(p.reply_want, list(least), (scale, hist, head))
                for b in seen:  # never under it, not even for one step
                    self.assertGreaterEqual(b[2], round(least[0] * scale) - 1, (scale, hist, b))
                    self.assertGreaterEqual(b[3], round(least[1] * scale) - 1, (scale, hist, b))
        p = self.run_size("reply", "lt", self.FAR[:1] + [(2000, 2000, True), (2000, 2000, False)], head_h=81)
        self.assertEqual(p.reply_want, [480, 352])  # from the top-left too: its right and bottom stay
        self.assertEqual(p.reply_at, (100 + 812 - 480, 100 + 400 - 352))

    def test_a_head_grown_during_the_drag_raises_the_least_height(self):
        # narrowed, the pins' chips wrap and the page reports a taller head: the next step holds the new least
        def grow(n, p):
            if n == 3:
                p.head_h = 183
        p = self.run_size("reply", "b", self.FAR, head_h=81, step=grow)
        self.assertEqual(p.reply_want, [None, 454])

    def test_what_is_kept_is_never_under_the_least(self):
        store = {}
        p = self.run_size("reply", "rb", self.FAR, store=store, hist_open=True, head_h=81)
        p.reply_now = (100, 100, 500, 250)  # smaller than the least (a screen too small): kept at the least
        p.band_size_save()
        self.assertEqual((store["reply_width"], store["reply_height"]), (622, 352))

    def test_a_size_saved_before_comes_back_raised_to_the_least(self):
        ns = take(("reply_wanted", "reply_min_w"), ("REPLY_MIN_W", "REPLY_MIN_H", "REPLY_MIN_MAIN", "HIST_LIST_W",
                                                    "HIST_STRIP_W"), local=lambda k, d=None: saved.get(k, d))
        for saved, want in (({"reply_width": 300, "reply_height": 240}, [480, 352]),  # under the least: raised
                            ({"reply_width": 540, "reply_height": 240, "reply_history": True}, [622, 352]),
                            ({"reply_width": 540, "reply_height": 500, "reply_history": False}, [540, 500]),
                            ({"reply_width": 900, "reply_height": 700, "reply_history": True}, [900, 700]),
                            ({}, [None, None])):
            self.assertEqual(ns["reply_wanted"](), want, saved)

    def test_the_least_height_follows_the_head_after_the_drag_too(self):
        ns = take(("reply_height", "reply_low"), ("REPLY_MIN_H", "REPLY_MIN_BODY"))
        rh, low = ns["reply_height"], ns["reply_low"]
        self.assertEqual((low(0), low(81), low(149), low(300)), (352, 352, 420, 571))
        self.assertEqual(rh(500, 310, 1000, False, low(149)), 420)  # a pin added since: the window grows to hold it
        self.assertEqual(rh(500, 400, 1000, False), 400)
        self.assertEqual(rh(500, 310, 330, False, low(149)), 330)  # the screen's bottom still wins
        self.assertEqual(rh(80, 310, 1000, True, low(149)), 80)  # folded: the head alone


class Place(unittest.TestCase):
    """place_reply() puts the reply window where reply_place() says, and band_rects() measures a layout without
    moving the reply window's box the panel holds or the state."""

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

    def test_band_rects_leave_the_current_box_and_state_alone(self):
        ns = take(("band_first",), (), ("band_rects",))
        P = ns["P"]

        def rect(self, n, head=False, anchor=None):
            right, top = self.strip_at or (1632, 0)
            w = self.strip_want[0] or 498
            self.reply_box = None
            return ((right - w, top, w, 85) if n else None), 3, 1.0
        P.strip_rect = rect
        P.reply_box_at = lambda self: (self.reply_at or (0, 0)) + ((self.reply_want[0] or 812),)
        P.reply_place = lambda self, box: box + (300,)
        p = P()
        p.reply_box, p.strip_items, p.strip_at, p.reply_at = (5, 300, 812), [1, 2, 3], (1900, 300), (400, 500)
        p.strip_want, p.reply_want = [600, None], [1000, 700]
        first = ns["band_first"]
        self.assertEqual(p.band_rects("strip", **first("strip")), {"strip": (1134, 0, 498, 85)})
        self.assertEqual(p.band_rects("reply", **first("reply")), {"reply": (0, 0, 812, 300)})
        self.assertEqual(p.reply_box, (5, 300, 812))  # the box the panel placed the window by is untouched
        self.assertEqual((p.strip_at, p.reply_at, p.strip_want, p.reply_want),
                         ((1900, 300), (400, 500), [600, None], [1000, 700]))  # and the state
        self.assertEqual(p.band_rects("strip"), {"strip": (1300, 300, 600, 85)})
        self.assertEqual(p.band_rects("reply"), {"reply": (400, 500, 1000, 300)})
        self.assertEqual(first("strip"), {"strip_at": None, "strip_want": [None, None]})
        self.assertIsNot(first("reply")["reply_want"], first("reply")["reply_want"])  # a fresh list each time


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


import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
STUB = r"""<script>
window.T = {calls: []};
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { T.calls.push(k); (T.full = T.full || []).push([k].concat(a).join(":")); return Promise.resolve(k === "press" ? 1 : k === "release" ? !!T.moved : null); }})};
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
GRIPS = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await later(50);
  const o = {};
  INIT
  const grips = [...document.querySelectorAll(".grip")];
  const shown = () => grips.filter(g => getComputedStyle(g).display !== "none").map(g => g.dataset.edge).sort();
  o.edges = shown();
  o.cursors = Object.fromEntries(grips.map(g => [g.dataset.edge, getComputedStyle(g).cursor]));
  for (const g of grips) {
    const r = g.getBoundingClientRect(), opt = {bubbles: true, button: 0, pointerId: 1, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2};
    g.dispatchEvent(new PointerEvent("pointerdown", opt));
    o.sizing = o.sizing || (document.body.classList.contains("sizing") && getComputedStyle(document.body).cursor);
    g.dispatchEvent(new PointerEvent("pointerup", opt));
    await later(10);
  }
  o.calls = T.full.filter(c => /^(resize|press|unsize)/.test(c));
  grips[0].dispatchEvent(new MouseEvent("dblclick", {bubbles: true}));
  o.dbl = T.full[T.full.length - 1];
  o.after = document.body.classList.contains("sizing");
  const x = document.getElementById("close"), xr = x.getBoundingClientRect();
  o.closeFree = [[xr.x + 2, xr.y + 2], [xr.right - 2, xr.y + 2], [xr.x + xr.width / 2, xr.y + xr.height / 2]]
    .every(([cx, cy]) => !document.elementFromPoint(cx, cy).closest(".grip"));  // no grip over its corners
  document.body.classList.add("folded");
  o.folded = shown();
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
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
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
        o = edge("agent-shots.html", PRESS.replace("INIT", 'shotStrip.update([{at: 1, name: "a.png", pin: false, num: 1, title: "a", when: "10:00"}], 1, 64);'), "560,140")
        self.assertNotIn("error", o)
        self.assertEqual(o["tip"], "Close the screenshot strip")
        self.assertEqual(o["label"], "Close the screenshot strip")
        self.assertEqual(o["box"], [6, 4, 20, 20])  # in the corner, level with the cards' top edge, Pin's size
        self.assertEqual((o["afterDrag"], o["afterClick"]), (0, 1))

    def test_the_reply_windows_x_closes_it_on_a_click_not_after_a_drag(self):
        init = ('reply.head({tabs: [{sid: "s1", name: "one", dot: "open", when: "", on: true, full: "one"}], '
                'meta: {name: "one", where: "C:\\\\x", line: ""}, open: true});')
        o = edge("agent-reply.html", PRESS.replace("INIT", init), "860,400")
        self.assertNotIn("error", o)
        self.assertEqual(o["tip"], "Close the Reply window")
        self.assertEqual(o["label"], "Close the Reply window")
        with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
            tabh = int(re.search(r"--tabh:\s*(\d+)px", f.read()).group(1))
        self.assertEqual(o["box"][2:], [34, tabh])  # the fold button's twin, as tall as a tab
        self.assertEqual((o["afterDrag"], o["afterClick"]), (0, 1))

    ALL = ["b", "l", "lb", "lt", "r", "rb", "rt", "t"]

    def test_the_strip_sizes_from_every_edge_and_corner(self):
        o = edge("agent-shots.html", GRIPS.replace("INIT", 'shotStrip.update([{at: 1, name: "a.png", pin: false, num: 1, title: "a", when: "10:00"}], 1, 64);'), "560,140")
        self.assertNotIn("error", o)
        self.assertEqual(o["edges"], self.ALL)
        self.assertEqual(o["calls"], ["resize:" + e for e in ("l", "r", "t", "b", "lt", "rt", "lb", "rb")])  # no drag
        self.assertEqual(o["dbl"], "unsize:l")
        self.assertEqual((o["cursors"]["l"], o["cursors"]["t"], o["cursors"]["lt"], o["cursors"]["rt"]),
                         ("ew-resize", "ns-resize", "nwse-resize", "nesw-resize"))
        self.assertEqual(o["sizing"], "ew-resize")  # the resize cursor holds over the whole page while sizing
        self.assertFalse(o["after"])
        self.assertTrue(o["closeFree"])  # the corner grip leaves the close button whole

    def test_the_reply_window_sizes_from_every_edge_and_corner_and_folded_from_its_sides(self):
        init = ('reply.head({tabs: [{sid: "s1", name: "one", dot: "open", when: "", on: true, full: "one"}], '
                'meta: {name: "one", where: "C:\\\\x", line: ""}, open: true});')
        o = edge("agent-reply.html", GRIPS.replace("INIT", init), "860,400")
        self.assertNotIn("error", o)
        self.assertEqual(o["edges"], self.ALL)
        self.assertEqual(o["calls"], ["resize:" + e for e in ("l", "r", "t", "b", "lt", "rt", "lb", "rb")])
        self.assertEqual(o["dbl"], "unsize:l")
        self.assertTrue(o["closeFree"])
        self.assertEqual(o["folded"], ["l", "r"])  # folded to its head: its height is the head's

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
