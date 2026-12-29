# Tests for placing and sizing the panel's windows at any resolution and display scale (agent-panel.pyw, taken out by
# ast: importing it would trip its one-instance mutex). Windows cannot change this PC's own scale for a test, so:
#   - made-up displays at 100, 125, 150 and 175 %, at several resolutions, with the taskbar on each edge or hidden,
#     one display or two with different scales (one at negative coordinates): the dock (Edge), the display it docks
#     on, keep_placed() after a change, put() after a scale change moved a window, the strip, the reply window and
#     the alert each sized for its own display, the tray icon's size from the taskbar's DPI;
#   - this PC's real values: its displays as Windows reports them, the dock on them, the process's DPI awareness
#     (per-monitor v2, kept after pywebview's own call), GetSystemMetricsForDpi() at each scale;
#   - the scale each page is drawn at, measured in the panel's page (devicePixelRatio over the window's DPI:
#     Windows' Text size) from fake page reports at 125, 150 and 175 % display with 125 and 150 % text, and the
#     windows sized from it; the zoom a page is drawn smaller by when its design size does not fit (fit_zoom(),
#     band_fit(), the top strip's TOP_MIN), a page reading taken mid-resize or right after a zoom ignored;
#   - the panel's page in headless Edge at a device scale of 1, 1.25, 1.5, 1.75 and the display scale times the Text
#     size (1.5625, 2.1875, 2.625) (--force-device-scale-factor).
# Run: python -I tools/test-dpi.py
import ast, ctypes, ctypes.wintypes as wt, html, json, math, os, re, shutil, subprocess, sys, tempfile, types, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)
SCALES = (1.0, 1.25, 1.5, 1.75)
PAGE_SCALES = SCALES + (1.5625, 2.1875, 2.625)  # display x Text size: 125 x 125, 175 x 125, 175 x 150 %


def take(funcs=(), consts=(), methods=(), classes=(), **extra):
    """The named top-level functions, classes and constants, and Panel's named methods as a class P, in one namespace."""
    def names(t):
        return [e.id for e in t.elts] if isinstance(t, ast.Tuple) else [getattr(t, "id", "")]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(x in consts for t in n.targets for x in names(t))]
    keep += [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name in classes]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in funcs]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = {"ctypes": ctypes, "wt": wt, "math": math}
    ns.update(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


def display(h, x, y, w, hh, scale, bar="bottom", primary=False):
    """A made-up display as monitor_info() gives it: its taskbar 40 logical px thick (62 on the left or right, as
    Windows 10 draws a vertical one), on the edge named, or "hidden" (auto-hide: it reserves nothing)."""
    mon = wt.RECT(x, y, x + w, y + hh)
    work = wt.RECT(x, y, x + w, y + hh)
    if bar == "bottom":
        work.bottom -= round(40 * scale)
    elif bar == "top":
        work.top += round(40 * scale)
    elif bar == "left":
        work.left += round(62 * scale)
    elif bar == "right":
        work.right -= round(62 * scale)
    return h, mon, work, "\\\\.\\DISPLAY%d" % h, primary


class Shell:
    def SHAppBarMessage(self, msg, ref):
        return 1


def edge(mons, screen=None):
    """Edge (the dock) over the made-up displays, each scale from SCALE_OF."""
    scales = {m[0]: m[5] if len(m) > 5 else 1.0 for m in mons}
    ns = take(("pick_monitor", "fit_zoom"), ("WIDTH", "STRIP", "DROP_ROOM", "TOP_MIN"), classes=("APPBARDATA", "Edge"),
              shell32=Shell(), monitors=lambda: [m[:5] for m in mons], monitor_scale=lambda h: scales[h])
    return ns["Edge"](1, screen)


def at(m, scale):
    return m + (scale,)


class Dock(unittest.TestCase):
    def test_the_column_is_280_logical_px_at_every_scale(self):
        for s in SCALES:
            e = edge([at(display(1, 0, 0, 1920, 1080, s, primary=True), s)])
            x, y, w, h = e.place("right")
            self.assertEqual(w, round(280 * s), s)
            self.assertAlmostEqual(w / s, 280, delta=0.5)  # the page's width in css px
            self.assertEqual((x + w, y, h), (1920, 0, 1080 - round(40 * s)))  # flush right, the taskbar left out

    def test_the_top_strip_spans_the_work_area_at_every_scale(self):
        for s in SCALES:
            e = edge([at(display(1, 0, 0, 2560, 1440, s, primary=True), s)])
            x, y, w, h = e.place("top")
            self.assertEqual((x, y, w), (0, 0, 2560))
            self.assertEqual(h, round(486 * s))  # STRIP 46 + DROP_ROOM 440, logical

    def test_the_taskbar_on_any_edge_or_hidden_is_never_covered(self):
        for bar in ("bottom", "top", "left", "right", "hidden"):
            for s in SCALES:
                m = display(1, 0, 0, 1920, 1080, s, bar=bar, primary=True)
                e = edge([at(m, s)])
                work = m[2]
                for dock in ("right", "top"):
                    x, y, w, h = e.place(dock)
                    self.assertGreaterEqual(x, work.left, (bar, s, dock))
                    self.assertGreaterEqual(y, work.top, (bar, s, dock))
                    self.assertLessEqual(x + w, work.right, (bar, s, dock))
                    if dock == "right":
                        self.assertEqual((x + w, y + h), (work.right, work.bottom), (bar, s))

    def test_resolutions(self):
        for w0, h0, s in ((1366, 768, 1.0), (1920, 1080, 1.25), (2560, 1440, 1.5), (3840, 2160, 1.5),
                          (3840, 2160, 1.75), (1280, 800, 1.5)):
            e = edge([at(display(1, 0, 0, w0, h0, s, primary=True), s)])
            x, y, w, h = e.place("right")
            self.assertEqual((x, w), (w0 - round(280 * s), round(280 * s)), (w0, s))
            self.assertEqual(h, h0 - round(40 * s))

    def test_two_displays_each_with_its_own_scale(self):
        one = at(display(1, 0, 0, 1920, 1080, 1.0, primary=True), 1.0)
        two = at(display(2, 1920, -360, 2560, 1440, 1.5), 1.5)
        left = at(display(3, -2560, 0, 2560, 1440, 1.75, bar="hidden"), 1.75)
        for order in ([one, two, left], [left, two, one]):  # Windows' order never decides
            e = edge(order)
            self.assertEqual(e.place("right"), (1920 - 280, 0, 280, 1040))  # never dropped elsewhere: the primary
            e.screen = two[3]
            self.assertEqual(e.place("right"), (1920 + 2560 - 420, -360, 420, 1440 - 60))  # 150 %: 420 px wide
            self.assertEqual(e.scale(), 1.5)
            e.screen = left[3]
            self.assertEqual(e.place("right"), (-490, 0, 490, 1440))  # 175 %, auto-hidden taskbar: the whole height
            self.assertEqual(e.place("top"), (-2560, 0, 2560, round(486 * 1.75)))

    def test_a_display_unplugged_falls_back_to_the_primary(self):
        one = at(display(1, 0, 0, 1920, 1080, 1.25, primary=True), 1.25)
        e = edge([one], screen="\\\\.\\DISPLAY7")
        self.assertEqual(e.place("right"), (1920 - 350, 0, 350, 1080 - 50))
        e = edge([])  # no display read at all: the primary work area from SystemParametersInfo, at 100 %
        e2 = take(("pick_monitor", "fit_zoom"), ("WIDTH", "STRIP", "DROP_ROOM", "TOP_MIN"), classes=("APPBARDATA", "Edge"), shell32=Shell(),
                  monitors=lambda: [], monitor_scale=lambda h: 1.0,
                  user32=types.SimpleNamespace(SystemParametersInfoW=lambda a, b, ref, c: setattr(ref._obj, "right", 800)
                                               or setattr(ref._obj, "bottom", 600) or 1))["Edge"](1)
        self.assertEqual(e2.place("right"), (520, 0, 280, 600))


class Scale(unittest.TestCase):
    """Panel.scale(at): the scale of the display a rectangle is on, else of the panel's window."""

    def test_each_rectangle_takes_its_displays_scale(self):
        fake = types.SimpleNamespace(GetDpiForWindow=lambda h: 120)
        ns = take((), ("PAGE_EXTRA",), ("scale",), user32=fake,
                  MonitorFromRect=lambda ref, flag: 2 if ref._obj.left >= 1920 else 1,
                  monitor_scale=lambda m: {1: 1.0, 2: 1.5}[m])
        p = ns["P"]()
        p.hwnd = 9
        self.assertEqual(p.scale((10, 10, 1, 1)), 1.0)
        self.assertEqual(p.scale((2000, 10, 300, 80)), 1.5)
        self.assertEqual(p.scale(), 1.25)  # the panel's own window, at 120 DPI


class KeepPlaced(unittest.TestCase):
    """keep_placed(): placed again after the scale, the resolution, a display or the taskbar changed; never a loop."""

    def make(self, obeys=True):
        calls = []
        state = {"want": (1640, 0, 280, 1040), "rect": (1640, 0, 280, 1040)}

        def rect(h, ref):
            x, y, w, hh = state["rect"]
            ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = x, y, x + w, y + hh
            return True
        ns = take((), (), ("keep_placed", "replaced"), user32=types.SimpleNamespace(GetWindowRect=rect))
        p = ns["P"]()
        p.visible, p.dragging, p.hwnd, p.opts, p.place_miss, p.alert_ids = True, False, 9, {"dock": "right"}, None, ["s"]
        p.dock = types.SimpleNamespace(place=lambda dock: state["want"])

        def place():
            calls.append("place")
            if obeys:
                state["rect"] = state["want"]
        p.place = place
        for m in ("column_off", "view_close", "update_strip", "show_alert"):
            setattr(p, m, lambda m=m: calls.append(m))
        return p, state, calls

    def test_nothing_changed_nothing_done(self):
        p, state, calls = self.make()
        self.assertFalse(p.keep_placed())
        self.assertEqual(calls, [])

    def test_a_scale_changed_to_150_places_it_once_and_the_others_follow(self):
        p, state, calls = self.make()
        state["want"] = (1500, 0, 420, 1020)  # 150 %: 420 px wide, the taskbar 60 px
        self.assertTrue(p.keep_placed())
        self.assertEqual(calls, ["place", "column_off", "view_close", "update_strip", "show_alert"])
        self.assertIsNone(p.strip_key)  # the strip is laid out again, not only moved
        calls.clear()
        self.assertFalse(p.keep_placed())  # in place now: nothing more
        self.assertEqual(calls, [])

    def test_a_rectangle_windows_refuses_is_not_asked_for_again(self):
        p, state, calls = self.make(obeys=False)
        state["want"] = (1500, 0, 420, 1020)
        self.assertTrue(p.keep_placed())
        self.assertEqual(p.place_miss, (1500, 0, 420, 1020))
        self.assertFalse(p.keep_placed())
        self.assertEqual(calls.count("place"), 1)
        state["want"] = (1600, 0, 320, 1040)  # the next change is tried again
        self.assertTrue(p.keep_placed())

    def test_hidden_or_dragged_is_left_alone(self):
        for attr in ("visible", "dragging"):
            p, state, calls = self.make()
            setattr(p, attr, attr == "dragging")
            state["want"] = (1500, 0, 420, 1020)
            self.assertFalse(p.keep_placed())
            self.assertEqual(calls, [])


class Put(unittest.TestCase):
    """put(): moved onto a display of another scale, a handler of WM_DPICHANGED may apply Windows' own rectangle on
    top of ours; put() sets ours once more."""

    def fake(self, scaled_first):
        moves, state = [], {"rect": (0, 0, 0, 0)}

        def swp(h, after, x, y, w, hh, flags):
            moves.append((x, y, w, hh, flags))
            if scaled_first and len(moves) == 1:
                state["rect"] = (x, y, int(w * 1.5), int(hh * 1.5))  # Windows' suggested rectangle, applied
            else:
                state["rect"] = (x, y, w, hh)

        def rect(h, ref):
            x, y, w, hh = state["rect"]
            ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = x, y, x + w, y + hh
            return True
        return take(("put",), ("SHAPERS",), user32=types.SimpleNamespace(SetWindowPos=swp, GetWindowRect=rect))["put"], moves, state

    def test_set_again_when_the_scale_change_moved_it(self):
        put, moves, state = self.fake(True)
        put(5, 0, 2000, 10, 420, 300, 0x0004 | 0x0010 | 0x0040)
        self.assertEqual(len(moves), 2)
        self.assertEqual(moves[1][4], 0x0004 | 0x0010)  # shown already: no second SWP_SHOWWINDOW
        self.assertEqual(state["rect"], (2000, 10, 420, 300))

    def test_once_when_it_landed(self):
        put, moves, state = self.fake(False)
        put(5, 0, 10, 10, 280, 300, 0x0004)
        self.assertEqual(len(moves), 1)

    def test_no_compare_without_a_move_and_a_size(self):
        put, moves, state = self.fake(True)
        put(5, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        self.assertEqual(len(moves), 1)


class Windows(unittest.TestCase):
    """The strip, the reply window and the alert, each sized for the display it is on (here a second display at 150 %
    beside a primary at 100 %), never for the panel's."""

    def ns(self, extra=()):
        return take(("band_layout", "band_fit", "reply_height", "put", "reply_min_w", "reply_low"),
                    ("SHOT_W", "SHOT_H", "SHOT_PAD", "SHOT_VPAD", "SHOT_N", "SHOT_GAP", "SHOT_X", "REPLY_W", "REPLY_MIN",
                     "REPLY_MIN_W", "REPLY_MIN_H", "REPLY_MIN_MAIN", "HIST_LIST_W", "HIST_STRIP_W", "HIST_NARROW", "REPLY_MIN_BODY", "REPLY_BELOW", "ALERT_W", "ALERT_ROWS", "STRIP", "BAND_MAX", "PAGE_EXTRA", "SHAPERS"),
                    ("strip_rect", "band_home", "reply_box_at", "scale", "reply_place") + tuple(extra),
                    MonitorFromRect=lambda ref, flag: 2 if ref._obj.left >= 1920 else 1,
                    monitor_scale=lambda m: {1: 1.0, 2: 1.5}.get(m, 1.0),
                    user32=types.SimpleNamespace(GetDpiForWindow=lambda h: 96))

    def panel(self, ns):
        p = ns["P"]()
        p.hwnd, p.head_h, p.reply_want, p.reply_h, p.reply_open = 9, 85, [None, None], 400, True
        p.strip_want, p.strip_at, p.reply_at, p.hist_open = [None, None], None, None, None
        works = {1: wt.RECT(0, 0, 1920, 1040), 2: wt.RECT(1920, 0, 4480, 1380)}
        p.work_area = lambda rect=None: works[2 if rect and rect[0] >= 1920 else 1]
        p.strip_anchor = lambda home=False: (1632, 0, works[1])  # the first place: left of the panel on the primary
        return p, works

    def test_the_strip_on_the_second_display_is_sized_for_its_scale(self):
        ns = self.ns()
        p, works = self.panel(ns)
        one, _, z1 = p.strip_rect(3, False, (1632, 0, works[1]))
        two, _, z2 = p.strip_rect(3, False, (4472, 0, works[2]))
        self.assertEqual((z1, z2), (1.0, 1.0))  # room enough on both: drawn at their display's scale
        self.assertEqual(two[2], math.ceil(one[2] * 1.5))
        self.assertEqual(two[3], math.ceil(one[3] * 1.5))
        self.assertGreaterEqual(two[0], 1920)  # never pushed back onto the primary

    def test_the_reply_window_on_the_second_display_is_sized_for_its_scale(self):
        ns = self.ns()
        p, works = self.panel(ns)
        self.assertEqual(p.reply_place((0, 0, 820))[3], 400)
        self.assertEqual(p.reply_place((1920, 0, 1230))[3], 600)

    def test_the_history_list_shown_widens_a_narrower_reply_window(self):
        # its least width (reply_min_w(): 622 with the list shown, 480 folded) at the scale of its display
        ns = self.ns()
        for at, s in (((0, 0), 1.0), ((2000, 0), 1.5)):
            for hist, want, w in ((True, 540, 622), (False, 540, 540), (None, 540, 540), (True, 700, 700)):
                p, works = self.panel(ns)
                p.reply_at, p.reply_want, p.hist_open = at, [want, None], hist
                p.strip_rect(3, True)
                self.assertEqual(p.reply_box[2], math.ceil(w * s), (at, hist, want))
        p.reply_want, p.head_h = [None, 330], 149  # sized 330 tall: a head grown to 149 needs 149 + 271
        self.assertEqual(p.reply_place((0, 0, 820))[3], 420)

    def test_the_alert_is_sized_for_the_display_in_front(self):
        for mon, s, work in ((1, 1.0, wt.RECT(0, 0, 1920, 1040)), (2, 1.75, wt.RECT(1920, 0, 5760, 2090))):
            moves = []

            def rect(h, ref):
                x, y, w, hh = moves[-1][2:6]
                ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = x, y, x + w, y + hh
                return True

            def info(m, ref):
                ref._obj.rcWork = work
                return True
            mi = take(classes=("MONITORINFO",))["MONITORINFO"]
            u = types.SimpleNamespace(GetForegroundWindow=lambda: 7, SetWindowRgn=lambda *a: 1,
                                      SetWindowPos=lambda *a: moves.append(a), GetWindowRect=rect,
                                      IsWindowVisible=lambda h: True)
            ns = take(("put", "fit_zoom"), ("ALERT_W", "ALERT_ROWS", "STRIP", "SHAPERS"), ("show_alert",), user32=u,
                      round_region=lambda *a: 1, corner_radius=lambda w, h, s: 0,
                      MonitorFromWindow=lambda h, f: mon, GetMonitorInfo=info, MONITORINFO=mi,
                      monitor_scale=lambda m: s, where_of=lambda x: "C:\\x", json=json, os=os, KNOCK="")
            p = ns["P"]()
            p.alert_hwnd, p.alert_ready, p.alert_ids, p.opts, p.visible = 5, True, ["a"], {"dock": "right", "sound": False}, True
            p.desk_away = None  # Show Desktop took nothing away (tools/test-show-desktop.py)
            p.sessions = [{"id": "a", "title": "t"}]
            p.alert = types.SimpleNamespace(evaluate_js=lambda js: None, hide=lambda: None)
            p.zoom = lambda key, win, f: self.assertEqual((key, f), ("alert", 1.0))  # fits: never drawn smaller
            p.show_alert()
            x, y, w, h = moves[0][2:6]
            self.assertEqual(w, round(420 * s), s)
            self.assertEqual(x, work.left + (work.right - work.left - w) // 2)  # top centre of that display
            self.assertEqual(y, work.top + int(24 * s))


class Measured(unittest.TestCase):
    """The scale every window is sized by comes from the panel's page: devicePixelRatio over its window's DPI (and the
    zoom set on it) is what WebView2 adds, Windows' Text size (measured 2026-12-02: Text size 125 %, devicePixelRatio
    1.25 at 96 DPI). Here from fake page reports."""

    def panel(self, dpi, dpr, inner_w, client_w, zoom=1.0, zoomed_at=0.0):
        def client(h, ref):
            ref._obj.left, ref._obj.right = 0, client_w
            return True
        u = types.SimpleNamespace(GetClientRect=client, GetDpiForWindow=lambda h: dpi)
        ns = take(("page_extra", "monitor_scale", "fit_zoom"),
                  ("PAGE_EXTRA", "ZOOM_SETTLE", "WIDTH", "STRIP", "DROP_ROOM", "TOP_MIN"), ("rescale",),
                  classes=("APPBARDATA", "Edge"), user32=u, json=json, shell32=Shell(),
                  time=types.SimpleNamespace(time=lambda: 100.0))
        p = ns["P"]()
        p.hwnd, p.page_ready, p.zooms, p.panel_zoomed = 9, True, {"panel": zoom}, zoomed_at
        p.window = types.SimpleNamespace(evaluate_js=lambda js: json.dumps([dpr, inner_w]))
        return p, ns

    def test_page_extra(self):
        pe = take(("page_extra",))["page_extra"]
        self.assertEqual(pe(1, 384, 384, 96), 1.0)  # this PC: nothing added
        self.assertEqual(pe(1.25, 308, 384, 96), 1.25)  # the measurement: Text size 125 %
        self.assertEqual(pe(2.1875, 280, 612, 168), 1.25)  # 175 % display, 125 % text
        self.assertEqual(pe(2.625, 280, 735, 168), 1.5)  # 175 % display, 150 % text
        self.assertEqual(pe(1.875, 280, 525, 144), 1.25)  # 150 % display, 125 % text
        self.assertEqual(pe(2.4615, 780, 1920, 96, 0.9377), 2.625)  # a zoomed page: its zoom taken out
        self.assertIsNone(pe(1.25, 384, 384, 96))  # mid-resize: the page has not followed its window yet
        self.assertIsNone(pe(None, 384, 384, 96))
        self.assertIsNone(pe(1, 0, 0, 96))

    def test_windows_sized_from_fake_page_scales(self):
        """125, 150 and 175 % display with 100, 125 and 150 % text: the column is 280 css px of the page as drawn,
        whatever mix makes up the scale; the top strip 486."""
        for display_pct in (100, 125, 150, 175):
            for text_pct in (100, 125, 150):
                dpi, total = display_pct * 96 // 100, display_pct * text_pct / 10000
                p, ns = self.panel(dpi, total, 280, round(280 * total))
                self.assertEqual(p.rescale(), text_pct != 100, (display_pct, text_pct))
                self.assertEqual(ns["PAGE_EXTRA"], text_pct / 100)

                def dpi_of(mon, kind, x, y, d=dpi):
                    x._obj.value = y._obj.value = d
                    return 0
                ns["ctypes"] = types.SimpleNamespace(
                    c_uint=ctypes.c_uint, byref=ctypes.byref, sizeof=ctypes.sizeof, c_void_p=lambda v: v,
                    windll=types.SimpleNamespace(shcore=types.SimpleNamespace(GetDpiForMonitor=dpi_of)))
                self.assertAlmostEqual(ns["monitor_scale"](1), total, places=6)
                m = display(1, 0, 0, 3840, 2160, display_pct / 100, primary=True)
                ns.update(pick_monitor=lambda mons, screen: mons[0], monitors=lambda: [m])
                e = ns["Edge"](1)
                self.assertEqual(e.place("right")[2], round(280 * total), (display_pct, text_pct))
                self.assertEqual(e.place("top")[3], round(486 * total), (display_pct, text_pct))

    def test_a_reading_mid_resize_or_right_after_a_zoom_changes_nothing(self):
        p, ns = self.panel(96, 1.25, 384, 384)  # client / dpr is 307, not 384: still being resized
        self.assertIsNone(p.rescale())
        self.assertEqual(ns["PAGE_EXTRA"], 1.0)
        p, ns = self.panel(96, 1.25, 308, 384, zoomed_at=99.8)  # its own zoom set 0.2 s ago: dpr may be stale
        self.assertIsNone(p.rescale())
        p, ns = self.panel(96, 1.25, 308, 384, zoomed_at=99.0)
        self.assertTrue(p.rescale())
        self.assertFalse(p.rescale())  # the same again: nothing to do

    def test_the_page_not_up_yet(self):
        p, ns = self.panel(96, 1.25, 308, 384)
        p.page_ready = False
        self.assertIsNone(p.rescale())


class Fit(unittest.TestCase):
    """A page whose design size times its scale does not fit is drawn smaller as a whole (a zoom), never laid out
    again or cut off; with room, nothing changes."""

    def test_fit_zoom(self):
        fz = take(("fit_zoom",))["fit_zoom"]
        self.assertEqual(fz(1.0, (420, 265), (1920, 1016)), 1.0)
        self.assertEqual(fz(2.1875, (420, 265), (1920, 1016)), 1.0)
        self.assertAlmostEqual(fz(2.5, (420, 265), (800, 1000)), 800 / 1050)
        self.assertAlmostEqual(fz(2.0, (300, 600), (1000, 900)), 0.75)  # the height is the short side here
        self.assertEqual(fz(3.0, (300, None), (1000, 10)), 1.0)  # a side that follows its room is never measured

    def band(self):
        return take(("band_layout", "band_fit", "reply_min_w"), ("SHOT_W", "SHOT_PAD", "SHOT_VPAD", "SHOT_GAP", "SHOT_X", "REPLY_W", "REPLY_MIN",
                                                  "REPLY_MIN_W", "BAND_MAX", "REPLY_MIN_MAIN", "HIST_LIST_W", "HIST_STRIP_W", "HIST_NARROW", "REPLY_MIN_BODY"))

    def test_the_maintainers_band_is_untouched(self):
        ns = self.band()
        for n in (0, 1, 3, 6):
            for head in (True, False):
                self.assertEqual(ns["band_fit"](1632, n, head, None), (1.0, 1632), (n, head))  # 1920 - 280 - 8

    def test_too_little_room_draws_the_band_smaller_in_its_design_arrangement(self):
        ns = self.band()
        zoom, laid = ns["band_fit"](590, 3, True, None)
        self.assertEqual(laid, 674)  # the least room where the reply window keeps REPLY_MIN_W (480, the list folded)
        self.assertAlmostEqual(zoom, 590 / 674)
        self.assertEqual(ns["band_layout"](laid, 3, True, None), (1, 3, 186, 480))  # a one-column strip, the bars whole
        self.assertLess(ns["band_layout"](590, 3, True, None)[3], 480)  # laid out in 590: the reply window cut off
        # the History list shown (reply_min_w(True), 622): more room, so drawn smaller, one row of the strip
        zoom, laid = ns["band_fit"](590, 3, True, None, low=ns["reply_min_w"](True))
        self.assertEqual((laid, ns["band_layout"](laid, 3, True, None)), (1252, (3, 1, 622, 622)))
        self.assertAlmostEqual(zoom, 590 / 1252)

    def test_the_reply_window_alone_and_the_strip_alone(self):
        ns = self.band()
        self.assertEqual(ns["band_fit"](300, 0, True, None), (300 / 480, 480))
        self.assertEqual(ns["band_fit"](300, 0, True, None, low=622), (300 / 622, 622))
        self.assertEqual(ns["band_fit"](100, 2, False, None), (100 / 186, 186))  # one column: 6 + 24 + 156
        self.assertEqual(ns["band_fit"](0, 2, True, None), (1.0, 0))

    def test_the_strip_and_reply_window_from_a_fake_page_scale(self):
        """strip_rect() at 175 % display x 125 % text on 1920 x 1080, left of the 612 px column: both pages zoomed,
        laid out as at 100 %, side by side within the room."""
        ns = Windows().ns()
        ns["monitor_scale"] = lambda m: 2.1875
        p = ns["P"]()
        p.hwnd, p.head_h, p.reply_want, p.reply_h, p.reply_open = 9, 85, [None, None], 400, True
        p.strip_want, p.strip_at, p.reply_at, p.hist_open = [None, None], None, None, True
        p.work_area = lambda rect=None: wt.RECT(0, 0, 1920, 1040)
        p.strip_anchor = lambda home=False: (1290, 0, wt.RECT(0, 0, 1920, 1040))
        rect, cols, zoom = p.strip_rect(3, True, (1290, 0, wt.RECT(0, 0, 1920, 1040)))
        self.assertLess(zoom, 1.0)
        s = 2.1875 * zoom
        x, y, w = p.reply_box[:3]
        self.assertEqual((cols, x, p.reply_box[3]), (3, 0, zoom))
        self.assertGreaterEqual(w / s, 622 - 0.01)  # the reply window's page keeps its least with the History list shown
        self.assertEqual(rect[2], w)  # a full row of the strip as wide as the reply window, as at 100 %
        self.assertLessEqual(w + 8 * s + rect[2], 1290 + 1)  # both within the room
        self.assertEqual(rect[0] + rect[2], 1290)
        self.assertEqual(p.reply_place(p.reply_box)[3], math.ceil(400 * s))  # its page's 400 px at the zoomed scale

    def test_the_top_strip_narrower_than_its_controls_is_drawn_smaller(self):
        for s, zoom in ((1.0, 1.0), (2.1875, 1.0), (2.625, 1920 / (780 * 2.625)), (3.0, 1920 / (780 * 3.0))):
            e = edge([at(display(1, 0, 0, 1920, 1080, s, primary=True), s)])
            self.assertAlmostEqual(e.zoom("top"), zoom, msg=s)
            self.assertEqual(e.zoom("right"), 1.0)
            x, y, w, h = e.place("top")
            self.assertEqual(w, 1920)
            self.assertEqual(h, min(round(486 * s * zoom), 1080 - round(40 * s)), s)  # never taller than the work area
            self.assertAlmostEqual(e.page_scale("top"), s * zoom)


class TraySize(unittest.TestCase):
    """The tray icon's size from the DPI the taskbar has now; SM_CXSMICON is Windows' own GetSystemMetricsForDpi()."""

    def test_follows_the_taskbars_dpi(self):
        real = ctypes.windll.user32
        for dpi, px in ((96, 16), (120, 20), (144, 24), (168, 28)):
            u = types.SimpleNamespace(FindWindowW=lambda c, t: 77, GetDpiForWindow=lambda h, d=dpi: d,
                                      GetDpiForSystem=lambda: 96, GetSystemMetricsForDpi=real.GetSystemMetricsForDpi,
                                      GetSystemMetrics=real.GetSystemMetrics)
            ns = take(("taskbar_dpi", "tray_size"), user32=u)
            self.assertEqual(ns["tray_size"](), px, dpi)

    def test_without_a_taskbar_the_system_dpi(self):
        real = ctypes.windll.user32
        u = types.SimpleNamespace(FindWindowW=lambda c, t: 0, GetDpiForWindow=lambda h: 0, GetDpiForSystem=lambda: 144,
                                  GetSystemMetricsForDpi=real.GetSystemMetricsForDpi)
        self.assertEqual(take(("taskbar_dpi", "tray_size"), user32=u)["tray_size"](), 24)


class RealPC(unittest.TestCase):
    """This PC as Windows reports it (nothing is changed or moved)."""

    REAL = ("MONITORINFO", "MONITORINFOEX")

    def real_ns(self):
        protos = [n for n in TREE.body if isinstance(n, ast.Assign) and any(
            getattr(t, "id", "") in ("MonitorFromRect", "MonitorFromWindow", "GetMonitorInfo", "MONITORENUMPROC",
                                     "EnumDisplayMonitors", "GetMonitorInfoEx", "MonitorFromPoint") for t in n.targets)]
        ns = take(("monitor_info", "monitors", "pick_monitor", "monitor_scale", "fit_zoom"),
                  ("WIDTH", "STRIP", "DROP_ROOM", "TOP_MIN", "PAGE_EXTRA"),
                  classes=("MONITORINFO", "MONITORINFOEX", "APPBARDATA", "Edge"), user32=ctypes.windll.user32,
                  shell32=Shell())
        exec(compile(ast.fix_missing_locations(ast.Module(body=protos, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
        return ns

    def test_this_pcs_displays_and_the_dock_on_them(self):
        ns = self.real_ns()
        mons = ns["monitors"]()
        self.assertTrue(mons)
        self.assertEqual(sum(1 for m in mons if m[4]), 1)  # one primary
        for h, mon, work, name, primary in mons:
            s = ns["monitor_scale"](h)
            print("\n  %s %s %dx%d at %d,%d, work %d,%d-%d,%d, scale %.2f" % (
                name, "primary" if primary else "", mon.right - mon.left, mon.bottom - mon.top, mon.left, mon.top,
                work.left, work.top, work.right, work.bottom, s), end="")
            self.assertTrue(mon.left <= work.left < work.right <= mon.right and mon.top <= work.top < work.bottom <= mon.bottom)
            self.assertIn(round(s / ns["PAGE_EXTRA"], 4), (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0))  # Text size apart
            e = ns["Edge"](0, name)
            x, y, w, hh = e.place("right")
            self.assertEqual((x + w, y, hh, w), (work.right, work.top, work.bottom - work.top, round(280 * s)))
            print("; the column there: %s" % ((x, y, w, hh),), end="")

    def test_the_process_is_per_monitor_v2_and_stays_so_after_pywebview(self):
        code = ("import ctypes\nuser32 = ctypes.windll.user32\n" + ast.get_source_segment(
            SRC, next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "dpi_aware")) +
            "\nmode = dpi_aware()\nuser32.SetProcessDPIAware()  # what pywebview's winforms calls later\n"
            "user32.GetThreadDpiAwarenessContext.restype = ctypes.c_ssize_t\n"
            "ctx = user32.GetThreadDpiAwarenessContext()\n"
            "user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_ssize_t, ctypes.c_ssize_t]\n"
            "print(mode, user32.GetAwarenessFromDpiAwarenessContext(ctypes.c_ssize_t(ctx)), "
            "user32.AreDpiAwarenessContextsEqual(ctx, -4))\n")
        out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=30).stdout.split()
        self.assertEqual(out, ["2", "2", "1"])  # v2 set; per-monitor; the very v2 context


import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => Promise.resolve(null)})};
</script>"""
MEASURE = r"""<script>
(async () => {
  await new Promise(r => setTimeout(r, 50));
  const S = (o) => Object.assign({here: true, bg: [], path: "C:\\work\\" + o.title, where: "C:\\work\\" + o.title,
                                  age: "2h", ctx: 42}, o);
  app.update({sessions: [S({id: "a", title: "first session", status: "idle"}),
                         S({id: "b", title: "a much longer session name that does not fit", status: "busy", turn: Date.now()}),
                         S({id: "c", title: "closed one", status: null})],
              limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500, claude: null,
              strip: true, reply: true});
  await new Promise(r => setTimeout(r, 50));
  const h = sel => { const e = document.querySelector(sel); return e ? Math.round(e.getBoundingClientRect().height * 100) / 100 : null; };
  const cards = [...document.querySelectorAll("#list .card")].map(c => Math.round(c.getBoundingClientRect().height));
  parent.document.getElementById("tout").textContent = JSON.stringify({
    dpr: devicePixelRatio, width: innerWidth, overflow: document.documentElement.scrollWidth - innerWidth,
    title: h("h1"), hide: h("#hide"), cards});
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(scale):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + STUB + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    # headless Edge will not make a window narrower than about 500 px: the page runs in a 280 css px frame of its own
    # (srcdoc, so it may write its measurements into this page)
    page = ('<pre id="tout"></pre><iframe id="f" width="280" height="700" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % json.dumps(page).replace("</", r"<\/"))
    d = tempfile.mkdtemp(prefix="claude-plus-test-dpi-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=3000", "--dump-dom",
                            "--window-size=600,800", "--force-device-scale-factor=%s" % scale,
                            "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    """The panel's page, 280 css px wide, laid out alike at every device scale: nothing wraps or runs over."""

    def test_the_same_layout_at_every_scale(self):
        seen = {}
        for s in PAGE_SCALES:
            o = edge_page(s)
            self.assertNotIn("error", o)
            self.assertEqual(o["dpr"], s)
            self.assertEqual(o["width"], 280, s)
            self.assertLessEqual(o["overflow"], 0, s)  # no sideways scroll
            self.assertEqual(round(o["title"]), 20, s)  # "Field Agents" on one line
            self.assertEqual(o["cards"], [74, 74, 74], s)
            seen[s] = (round(o["title"]), o["hide"], o["cards"])
        print("\n  page at", {k: v for k, v in seen.items()}, end="")


if __name__ == "__main__":
    unittest.main(verbosity=1)
