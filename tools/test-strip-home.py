# Unit tests for the screenshot strip's and the reply window's place, size and switches (agent-panel.pyw, taken out by
# ast: importing it would trip its one-instance mutex):
#   - the magnet, snap(): SNAP logical px (in, out, exactly at the edge, at another scale) from a place (the first
#     place, the other window's side) or a work-area or panel edge;
#   - the drag, strip_follow() with a scripted pointer (no real input): the joined pair moved by the reply window's
#     head, the strip moved alone parting them, dropped beside the reply window joining them, the reply window apart
#     moved alone, first places, edges, Alt, the state kept;
#   - the resize, sized(): every edge and corner of each window, least sizes, the work area, joined the other window
#     following;
#   - each window's x and the panel's button keep one state per window ("shot_strip", "reply_window"), and neither
#     touches the other window's;
#   - the pages: the strip's and the reply window's x call close() on a press released in place, not after a drag;
#     every edge and corner of both is a grip that sends its side (folded, the reply window's sides only);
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

    def test_beside_the_other_windows_side(self):
        side = [{"name": "join", "to": (820, 300), "how": "side", "span": (300, 700)}]
        for y in (276, 300, 500, 724):  # anywhere along its height, t over each end
            self.assertEqual(self.sn((840, y, 498, 97), side, [], [], 24), ("join", 820, 300), y)
        self.assertEqual(self.sn((845, 500, 498, 97), side, [], [], 24)[0], None)  # 25 px off the side: apart
        self.assertEqual(self.sn((820, 725, 498, 97), side, [], [], 24)[0], None)  # below it
        both = side + [{"name": "home", "to": (830, 300), "how": "tl"}]
        self.assertEqual(self.sn((825, 300, 498, 97), both, [], [], 24)[0], "join")  # the first place listed wins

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


def fake_rects(self, strip, reply, **state):
    """A layout as strip_rect() makes it on a 1920 x 1040 work area with the panel docked right at 1640: the strip
    498 x 97 grows left from its corner (home 1632, 0); joined, the reply window (812 x 400) flush left while
    reply_gap is None, else reply_gap left of the strip (or at the corner with no strip); apart, at reply_at or
    (0, 0). Nothing below the work area's bottom."""
    st = dict(strip_at=self.strip_at, joined=self.joined, reply_gap=self.reply_gap, reply_at=self.reply_at)
    st.update(state)
    right, top = st["strip_at"] or (1632, 0)
    top = min(top, 1040 - 97)
    out = {}
    if strip:
        out["strip"] = (right - 498, top, 498, 97)
    if reply:
        if st["joined"]:
            if st["reply_gap"] is None:
                x = 0
            else:
                x = (right - 498 - int(st["reply_gap"]) - 812) if strip else right - 812
            out["reply"] = (max(0, x), top, 812, 400)
        else:
            x, y = st["reply_at"] or (0, 0)
            out["reply"] = (x, min(y, 1040 - 85), 812, 400)
    return out


class Drag(unittest.TestCase):
    """strip_follow() with a scripted pointer (no real input): the strip (hwnd 1, 498 x 97), the reply window (hwnd 2,
    812 x 400) and the panel (hwnd 9, docked right at 1640). The real snap(), band_places() and drop_state(); the
    layout is fake_rects()."""

    def run_drag(self, who, offset, joined=True, strip_at=None, reply_gap=None, reply_at=None, scale=1.0,
                 strip=True, reply=True, alt=False, start=None):
        saved, marks, glides = {}, [], []
        P = take(("snap",), ("SNAP", "SHOT_MOVE", "SHOT_GAP", "VK_ALT"),
                 ("strip_follow", "band_places", "drop_state", "band_save"))["P"]
        p = P.__new__(P)
        p.strip_at, p.joined, p.reply_gap, p.reply_at = strip_at, joined, reply_gap, reply_at
        p.strip_want, p.reply_want = [None, None], [None, None]
        lay = fake_rects(p, strip, reply)
        rects = {9: (1640, 0, 1920, 1040)}
        if strip:
            x, y, w, h = lay["strip"]
            rects[1] = (x, y, x + w, y + h)
        if reply:
            x, y, w, h = lay["reply"]
            rects[2] = (x, y, x + w, y + h)
        grab = rects[1 if who == "strip" else 2]
        p0 = start or (grab[0] + 40, grab[1] + 20)
        path = [(p0[0], p0[1], True), (p0[0] + 300, p0[1] + 200, True),  # far: nothing near
                (p0[0] + offset[0], p0[1] + offset[1], True, alt), (p0[0] + offset[0], p0[1] + offset[1], False, alt)]
        u = FakeUser32(path, rects)
        ns = take(("snap",), ("SNAP", "SHOT_MOVE", "SHOT_GAP", "VK_ALT"),
                  ("strip_follow", "band_places", "drop_state", "band_save"), user32=u, wt=wt, ctypes=ctypes,
                  time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: saved.__setitem__(k, v))
        P = ns["P"]
        P.scale = lambda self, at=None: scale
        P.view_close = lambda self: None
        P.work_area = lambda self, r=None: WA
        P.strip_anchor = lambda self, home=False: (1632, 0, WA)
        P.band_rects = fake_rects
        P.home_mark = lambda self, h, only=None: marks.append(
            sorted(k for k in h if only is None or k in {"strip" if x == 1 else "reply" for x in only}) if h else None)
        P.glide_home = lambda self, moves: glides.append(moves)
        q = P()
        q.strip_at, q.joined, q.reply_gap, q.reply_at = strip_at, joined, reply_gap, reply_at
        q.zooms = {}
        q.strip_want, q.reply_want = [None, None], [None, None]
        q.strip_hwnd, q.reply_hwnd, q.hwnd, q.visible, q.opts = 1, 2, 9, True, {"dock": "right"}
        q.reply_now = (0, 0, 812, 400)
        d = {"n": 1, "moved": False, "who": who}
        q.strip_follow(d)
        self.moves = u.moves
        self.glides = {m[0]: m[3] for g in glides for m in g if m[3]}
        return q, saved, marks, d

    def test_the_joined_pair_moves_together_by_the_reply_windows_head(self):
        q, saved, _, d = self.run_drag("reply", (200, 150))
        self.assertTrue(d["moved"])
        self.assertEqual({h for h, _, _ in self.moves}, {1, 2})  # both move, by the same offset
        last = {h: (x, y) for h, x, y in self.moves}
        self.assertEqual((last[1], last[2]), ((1134 + 200, 150), (0 + 200, 150)))
        self.assertTrue(q.joined)
        self.assertEqual(q.reply_gap, 8.0)  # once dragged the reply window hangs SHOT_GAP left of the strip
        # the reply window lands where it was let go (it was flush, the strip 322 px off); the strip closes up to it
        self.assertEqual(q.strip_at, (200 + 812 + 8 + 498, 150))
        self.assertEqual(saved["shot_strip_at"], [1518, 150])
        self.assertIs(saved["band_joined"], True)
        self.assertEqual(self.glides[2][:2], (200, 150))
        self.assertEqual(self.glides[1][:2], (200 + 812 + 8, 150))  # the strip glides to SHOT_GAP beside it

    def test_the_joined_pair_let_go_near_home_snaps_back_and_forgets_the_place(self):
        for near in ((20, 10), (24, 0), (-12, 16), (0, -23)):  # where the strip's corner is let go, from its first place
            off = (1632 - 1700 + near[0], 0 - 300 + near[1])
            q, saved, marks, _ = self.run_drag("reply", off, strip_at=(1700, 300), reply_gap=8.0)
            self.assertIsNone(q.strip_at, near)
            self.assertIsNone(q.reply_gap)
            self.assertTrue(q.joined)
            self.assertIsNone(saved["shot_strip_at"])
            self.assertEqual(self.glides[1][:2], (1134, 0))  # the strip to its first place
            self.assertEqual(self.glides[2][:2], (0, 0))  # the reply window flush left
            self.assertEqual(marks[-1], None)  # the outline is gone once let go
            self.assertIn(["reply", "strip"], marks)  # it showed while near

    def test_the_strip_dragged_off_the_side_parts_them_and_the_reply_window_stays(self):
        q, saved, _, _ = self.run_drag("strip", (-200, 600))
        self.assertEqual({h for h, _, _ in self.moves}, {1})  # the strip alone
        self.assertFalse(q.joined)
        self.assertEqual(q.strip_at, (1632 - 200, 600))
        self.assertEqual(q.reply_at, (0, 0))  # where it stood
        self.assertEqual(saved["reply_at"], [0, 0])
        self.assertIs(saved["band_joined"], False)
        self.assertNotIn(2, self.glides)

    def test_the_strip_dropped_beside_the_reply_windows_side_joins_them(self):
        # apart: the reply window at 300, 200; the strip dropped 15 px off its side and lower down
        reply_right = 300 + 812
        q, _, marks, _ = self.run_drag("strip", (reply_right + 8 + 15 - 1134, 200 + 150), joined=False,
                                       strip_at=(1632, 0), reply_at=(300, 200))
        self.assertTrue(q.joined)
        self.assertEqual(q.reply_gap, 8.0)
        self.assertEqual(q.strip_at, (reply_right + 8 + 498, 200))  # top aligned, SHOT_GAP from its side
        self.assertEqual(self.glides[1][:2], (reply_right + 8, 200))
        self.assertIsNone(q.reply_at)
        self.assertIn(["strip"], marks)  # the place beside it outlined while near

    def test_off_the_side_by_more_than_the_threshold_stays_apart(self):
        q, *_ = self.run_drag("strip", (300 + 812 + 8 + 25 - 1134, 350), joined=False, strip_at=(1632, 0),
                              reply_at=(300, 200))
        self.assertFalse(q.joined)

    def test_the_reply_window_apart_moves_alone_and_joins_beside_the_strip(self):
        q, *_ = self.run_drag("reply", (400, 300), joined=False, strip_at=(1632, 0), reply_at=(0, 0))
        self.assertEqual({h for h, _, _ in self.moves}, {2})  # the reply window alone
        self.assertFalse(q.joined)
        self.assertEqual(q.reply_at, (400, 300))
        # its right side dropped 10 px off the strip's left side, beside it: joined, its top on the strip's
        q, *_ = self.run_drag("reply", (1134 - 8 - 812 + 10, 50), joined=False, strip_at=(1632, 0), reply_at=(0, 0))
        self.assertTrue(q.joined)
        self.assertEqual(q.reply_gap, 8.0)
        self.assertIsNone(q.reply_at)
        self.assertEqual(self.glides[2][:2], (1134 - 8 - 812, 0))

    def test_the_reply_window_apart_near_its_first_place_settles_there(self):
        q, *_ = self.run_drag("reply", (-290, -310), joined=False, strip_at=(1200, 500), reply_at=(300, 300))
        self.assertIsNone(q.reply_at)  # its first place
        self.assertFalse(q.joined)  # the strip is not at its own
        # both at their first places: the first pair again
        q, *_ = self.run_drag("reply", (-290, -310), joined=False, strip_at=None, reply_at=(300, 300))
        self.assertTrue(q.joined)
        self.assertIsNone(q.reply_gap)

    def test_the_strip_apart_snaps_home_and_with_the_reply_window_at_its_own_they_join(self):
        q, *_ = self.run_drag("strip", (10, -12), joined=False, strip_at=(1632, 0), reply_at=None)
        self.assertIsNone(q.strip_at)
        self.assertTrue(q.joined)  # the reply window apart at its first place: joined again
        q, *_ = self.run_drag("strip", (10, -12), joined=False, strip_at=(1632, 0), reply_at=(200, 300))
        self.assertIsNone(q.strip_at)
        self.assertFalse(q.joined)
        self.assertEqual(q.reply_at, (200, 300))

    def test_alt_held_lets_it_go_where_dropped(self):
        q, *_ = self.run_drag("reply", (1632 - 1700 + 10, -300 + 10), strip_at=(1700, 300), reply_gap=8.0, alt=True)
        self.assertIsNotNone(q.strip_at)  # no snap home
        q, *_ = self.run_drag("strip", (300 + 812 + 8 + 5 - 1134, 300), joined=False, strip_at=(1632, 0),
                              reply_at=(300, 200), alt=True)
        self.assertFalse(q.joined)  # beside the side, but Alt: apart

    def test_work_area_and_panel_edges_pull_a_window_flush(self):
        q, *_ = self.run_drag("strip", (-500, 15), joined=False, strip_at=(1632, 400), reply_at=(0, 0))
        self.assertEqual(q.strip_at[1], 400 + 15)  # the top line is 400 + 15 px away: free
        q, *_ = self.run_drag("strip", (-500, -385), joined=False, strip_at=(1632, 400), reply_at=(0, 0))
        self.assertEqual(q.strip_at, (1132, 0))  # 15 px from the work area's top: on it
        q, *_ = self.run_drag("strip", (-12, 300), joined=False, strip_at=(1632, 400), reply_at=(0, 0))
        self.assertEqual(q.strip_at, (1632, 700))  # 12 px from the panel's edge: SHOT_GAP from it
        q, *_ = self.run_drag("reply", (17, 300), joined=False, strip_at=(1632, 0), reply_at=(30, 300))
        self.assertEqual(q.reply_at, (30 + 17, 600))  # 47 px from the left edge: free
        q, *_ = self.run_drag("reply", (-20, 300), joined=False, strip_at=(1632, 0), reply_at=(30, 300))
        self.assertEqual(q.reply_at, (0, 600))  # 10 px from it: flush

    def test_at_125_percent_the_distance_is_in_logical_px(self):
        q, *_ = self.run_drag("strip", (-500, -370), joined=False, strip_at=(1632, 400), reply_at=(0, 0), scale=1.25)
        self.assertEqual(q.strip_at, (1132, 0))  # 30 px = 24 logical from the work area's top: on it
        q, *_ = self.run_drag("strip", (-500, -369), joined=False, strip_at=(1632, 400), reply_at=(0, 0), scale=1.25)
        self.assertEqual(q.strip_at, (1132, 31))

    def test_a_hidden_reply_window_leaves_the_strip_alone_and_the_pair_as_it_was(self):
        q, *_ = self.run_drag("strip", (-300, 400), reply=False)
        self.assertEqual({h for h, _, _ in self.moves}, {1})
        self.assertTrue(q.joined)  # nothing to part from: it comes back beside the strip
        self.assertEqual(q.strip_at, (1332, 400))

    def test_the_reply_window_with_no_screenshot_moves_by_its_own_corner(self):
        q, *_ = self.run_drag("reply", (300, 200), strip=False)
        self.assertEqual({h for h, _, _ in self.moves}, {2})
        self.assertTrue(q.joined)
        self.assertEqual(q.strip_at, (812 + 300, 200))  # its top-right is the strip's corner
        self.assertEqual(self.glides[2][:2], (300, 200))  # no jump back to the left edge

    def test_a_drop_past_the_bottom_settles_in_the_work_area_and_that_place_is_kept(self):
        q, saved, _, _ = self.run_drag("reply", (0, 1500))
        self.assertEqual(q.strip_at[1], 1040 - 97)  # where the layout keeps it
        self.assertEqual(saved["shot_strip_at"][1], 943)

    def test_a_drag_right_after_a_drag_moves_the_reply_window_too(self):
        # reported 2026-12-04: reply_now cleared by the end of a drag must not leave the reply window behind
        q, *_ = self.run_drag("reply", (200, 150))
        self.assertEqual({h for h, _, _ in self.moves}, {1, 2})

    def test_a_press_released_in_place_is_no_drag(self):
        saved = {}
        u = FakeUser32([(5, 5, True), (6, 6, False)], {1: (1134, 0, 1632, 97)})
        ns = take(("snap",), ("SNAP", "SHOT_MOVE", "VK_ALT"), ("strip_follow",), user32=u, wt=wt,
                  ctypes=ctypes, time=type("T", (), {"sleep": staticmethod(lambda t: None)}),
                  save_local=lambda k, v: saved.clear())
        P = ns["P"]
        P.scale = lambda self, at=None: 1.0
        q = P()
        q.strip_hwnd, q.reply_hwnd, q.strip_at, q.joined = 1, 2, (900, 9), True
        d = {"n": 1, "moved": False, "who": "strip"}
        q.strip_follow(d)
        self.assertFalse(d["moved"])
        self.assertEqual(q.strip_at, (900, 9))  # untouched


class Size(unittest.TestCase):
    """sized(): every edge and corner of each window, the least sizes, the work area, and joined, the other window
    following (one top and height; the inner side carrying it, the outer side not)."""
    sz = staticmethod(take(("sized",))["sized"])
    LOWS = {"reply": (540, 240), "strip": (186, 85), "gap": 8}
    WA = (0, 0, 1920, 1040)
    R, S = (300, 200, 812, 500), (1120, 200, 498, 500)  # joined: 8 apart, one top and height

    def apart(self, who, edge, dx, dy):
        r, s = self.sz(who, edge, False, False, self.R, (1300, 600, 498, 97), dx, dy, self.LOWS, self.WA)
        return r if who == "reply" else s

    def test_every_edge_and_corner_of_the_reply_window_alone(self):
        R = self.R
        cases = {"l": (250, 200, 862, 500), "r": (300, 200, 762, 500), "t": (300, 170, 812, 530),
                 "b": (300, 200, 812, 470), "lt": (250, 170, 862, 530), "rt": (300, 170, 762, 530),
                 "lb": (250, 200, 862, 470), "rb": (300, 200, 762, 470)}
        for edge, want in cases.items():
            self.assertEqual(self.apart("reply", edge, -50 if "l" in edge else -50, -30), want, edge)
        self.assertEqual(self.sz("reply", "rb", False, False, R, None, 0, 0, self.LOWS, self.WA)[1], None)

    def test_every_edge_and_corner_of_the_strip_alone(self):
        S = (1300, 600, 498, 97)
        for edge, want in {"l": (1260, 600, 538, 97), "r": (1300, 600, 538, 97), "t": (1300, 560, 498, 137),
                           "b": (1300, 600, 498, 137), "lt": (1260, 560, 538, 137), "rt": (1300, 560, 538, 137),
                           "lb": (1260, 600, 538, 137), "rb": (1300, 600, 538, 137)}.items():
            dx = -40 if "l" in edge else 40
            dy = -40 if "t" in edge else 40
            got = self.sz("strip", edge, False, False, self.R, S, dx, dy, self.LOWS, self.WA)
            self.assertEqual(got[1], want, edge)
            self.assertEqual(got[0], self.R)  # apart: the reply window stays

    def test_never_under_the_least_size_nor_out_of_the_work_area(self):
        self.assertEqual(self.apart("reply", "rb", -2000, -2000), (300, 200, 540, 240))
        self.assertEqual(self.apart("reply", "lt", 2000, 2000), (300 + 812 - 540, 200 + 500 - 240, 540, 240))
        self.assertEqual(self.apart("reply", "lt", -2000, -2000), (0, 0, 1112, 700))
        self.assertEqual(self.apart("reply", "rb", 5000, 5000), (300, 200, 1620, 840))
        self.assertEqual(self.apart("strip", "lt", 2000, 2000), (1300 + 498 - 186, 600 + 97 - 85, 186, 85))

    def joined(self, who, edge, dx, dy, flush=False, R=None, S=None):
        return self.sz(who, edge, True, flush, R or self.R, S or self.S, dx, dy, self.LOWS, self.WA)

    def test_joined_a_top_or_bottom_edge_moves_both(self):
        for who in ("reply", "strip"):
            r, s = self.joined(who, "b", 0, 100)
            self.assertEqual((r[1], r[3], s[1], s[3]), (200, 600, 200, 600), who)
            r, s = self.joined(who, "t", 0, -150)
            self.assertEqual((r[1], r[3], s[1], s[3]), (50, 650, 50, 650), who)
            self.assertEqual((r[0], r[2], s[0], s[2]), (300, 812, 1120, 498))  # widths and sides untouched
        r, s = self.joined("strip", "b", 0, -400)  # the least height is the larger: the reply window's 240
        self.assertEqual((r[3], s[3]), (240, 240))

    def test_joined_the_inner_side_carries_the_other_window_its_width_kept(self):
        r, s = self.joined("reply", "r", 60, 0)  # the reply window's right edge: the strip moves along
        self.assertEqual((r, s), ((300, 200, 872, 500), (1180, 200, 498, 500)))
        r, s = self.joined("strip", "l", -60, 0)  # the strip's left edge: the reply window moves along
        self.assertEqual((r, s), ((240, 200, 812, 500), (1060, 200, 558, 500)))
        self.assertEqual(s[0] - (r[0] + r[2]), 8)  # the gap kept
        r, s = self.joined("strip", "l", -1000, 0)  # the reply window stops at the work area's left edge
        self.assertEqual((r[0], s[0] - (r[0] + r[2])), (0, 8))
        r, s = self.joined("reply", "r", 1000, 0)  # the strip stops at its right edge
        self.assertEqual((s[0] + s[2], s[0] - (r[0] + r[2])), (1920, 8))

    def test_joined_the_outer_side_sizes_that_window_alone(self):
        r, s = self.joined("reply", "l", -100, 0)
        self.assertEqual((r, s), ((200, 200, 912, 500), self.S))
        r, s = self.joined("strip", "r", 100, 0)
        self.assertEqual((r, s), (self.R, (1120, 200, 598, 500)))

    def test_joined_flush_at_the_first_place_the_inner_side_stops_at_the_gap(self):
        R, S = (0, 0, 812, 400), (1134, 0, 498, 400)
        r, s = self.joined("reply", "r", 500, 0, flush=True, R=R, S=S)
        self.assertEqual((r[2], s), (1134 - 8, S))  # the strip stays; the reply window up to SHOT_GAP from it
        r, s = self.joined("strip", "l", -500, 0, flush=True, R=R, S=S)
        self.assertEqual((r, s[0]), (R, 812 + 8))

    def test_joined_corners_do_both(self):
        r, s = self.joined("reply", "rb", 60, 100)
        self.assertEqual((r, s), ((300, 200, 872, 600), (1180, 200, 498, 600)))
        r, s = self.joined("strip", "lt", -60, -100)
        self.assertEqual((r, s), ((240, 100, 812, 600), (1060, 100, 558, 600)))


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
        ns = take((), (), ("band_rects",))
        P = ns["P"]

        def rect(self, n, head, anchor=None):
            right, top = self.strip_at or (1632, 0)
            self.reply_box = ((0 if self.reply_gap is None else right - 498 - 8 - 812), top, 812) if head else None
            return ((right - 498, top, 498, 85) if n else None), 3, 1.0
        P.strip_rect = rect
        P.reply_place = lambda self, box: box + (300,)
        p = P()
        p.reply_box, p.strip_items, p.strip_at, p.reply_gap, p.joined = (0, 300, 812), [1, 2, 3], (1900, 300), 8.0, True
        home = dict(strip_at=None, reply_gap=None)
        self.assertEqual(p.band_rects(True, True, **home), {"strip": (1134, 0, 498, 85), "reply": (0, 0, 812, 300)})
        self.assertEqual(p.band_rects(False, True, **home), {"reply": (0, 0, 812, 300)})
        self.assertEqual(p.reply_box, (0, 300, 812))  # the box the panel placed the window by is untouched
        self.assertEqual((p.strip_at, p.reply_gap), ((1900, 300), 8.0))  # and the state
        self.assertEqual(p.band_rects(True, True), {"strip": (1402, 300, 498, 85), "reply": (582, 300, 812, 300)})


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

    ALL = ["b", "l", "lb", "lt", "r", "rb", "rt", "t"]

    def test_the_strip_sizes_from_every_edge_and_corner(self):
        o = edge("agent-shots.html", GRIPS.replace("INIT", 'shotStrip.update([{at: 1, name: "a.png", pin: false, num: 1, title: "a", when: "10:00"}], 1, 73);'), "560,140")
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
