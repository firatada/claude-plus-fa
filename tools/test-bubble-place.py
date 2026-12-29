# The paste bubble as a window of its own beside the panel (asked 2026-12-28; agent-panel.pyw Bubble, bubble_place(),
# bubble_image(), watch_bubble(), paste_nudge()). Fails on the code before it, whose bubble was drawn inside the panel's
# page over its search box:
#   - the page draws no bubble of its own (nothing over the search box) and tells Python where its mascot is;
#   - bubble_place() at 1366 to 3840 px wide screens, scales 1 to 2.25, docked right and on top, the strip shown and
#     hidden: in the work area, over neither the panel (its search box and controls) nor the strip, under the strip
#     with its right edge on the strip's, else beside the panel at the mascot's height, the arrow's tip aimed at the
#     mascot and short of the panel; the Reply window's answer boxes and the terminal's prompt line left clear;
#   - bubble_image(): the bubble's corners and everything round it see-through, its body and arrow solid --red, white
#     words in it, its words at 4.5:1 or more;
#   - the window never activates: its styles, and a real one (cloaked and off every screen) shown, nudged and hidden
#     while the window in front stays the same;
#   - its one nudge per paste once it shows (paste_look() marks it, PASTE_LATE after the paste) and has faded in, none
#     while the panel is hidden; no sound (asked 2026-12-28; winsound a stub that must stay silent);
#   - since the maintainer's report of 2026-12-28 ("it stayed open, close it"; fails on 6618b68): not click-through,
#     a press and release on it calls its close (messages sent to the bubble's own window only, never a click on the
#     screen), WM_MOUSEACTIVATE answered "no activate", the hand over it (Windows' own hit test is not run: it finds no
#     window off every screen, and a cloaked one on a screen could take a real click); a × in its round cell at the right, 24 px or more, the whole bubble the target; the cell's tint
#     under the pointer, held under reduced motion, two blinks after it shows and every 20 s, none once the pointer
#     has rested on it.
# Run: python -I tools/test-bubble-place.py   (nothing comes to the front)
import ast, ctypes, math, os, sys, threading, time, types, unittest
from ctypes import wintypes as wt

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
    HTML = f.read()

TOP = ("user32", "gdi32", "kernel32", "HTML", "WNDPROC", "DefWindowProc", "CreateWindowEx", "CreateDIBSection",
       "UpdateLayeredWindow", "SelectObject", "CreateCompatibleDC", "DeleteDC", "GetDC", "ReleaseDC", "DrawTextW",
       "CreateFontW", "SetTextColor", "SetBkMode", "CreateSolidBrush", "FillRect", "GdiFlush", "SNAP", "SHOT_GAP",
       "HALO_RADIUS", "PASTE_BUBBLE_MAX", "PASTE_LATE", "BUBBLE_EVERY", "BUBBLE_TEXT_W", "BUBBLE_PAD",
       "BUBBLE_LINES", "BUBBLE_UNDER", "BUBBLE_ARROW", "BUBBLE_SHADOW", "BUBBLE_FADE", "BUBBLE_NUDGE", "BUBBLE_STEP",
       "BUBBLE_RGB", "BUBBLE_INK", "STRIP", "page_bg", "bubble_text", "bubble_size", "overlaps", "touches",
       "bubble_arrow", "bubble_place", "bubble_image", "bubble_bits", "WNDCLASSW", "BITMAPINFOHEADER",
       "BLENDFUNCTION", "Shade", "Bubble", "BUBBLE_CLOSE", "BUBBLE_CLOSE_TINT", "BUBBLE_BLINK", "bubble_close",
       "close_tint", "LoadCursorW", "SetCursor", "TRACKMOUSEEVENT")
METHODS = ("bubble_turn", "paste_nudge", "paste_view", "paste_check", "paste_mark", "prompt_id", "find")


def load():
    """The bubble's code taken out of agent-panel.pyw by ast (importing it would trip its one-instance mutex)."""
    def names(n):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            return {n.name}
        if isinstance(n, ast.Assign):
            return {e.id for t in n.targets for e in (t.elts if isinstance(t, ast.Tuple) else [t])
                    if isinstance(e, ast.Name)}
        return set()
    def setup(n):  # user32.X.argtypes = ..., the prototypes the code relies on
        if not isinstance(n, ast.Assign):
            return False
        for tg in n.targets:
            while isinstance(tg, ast.Attribute):
                tg = tg.value
            if not (isinstance(tg, ast.Name) and tg.id in ("user32", "gdi32", "kernel32")):
                return False
        return all(isinstance(tg, ast.Attribute) for tg in n.targets)
    keep = [n for n in TREE.body if names(n) & set(TOP) or setup(n)]
    got = set().union(*map(names, keep))
    missing = set(TOP) - got
    if missing:
        raise AssertionError("agent-panel.pyw has no %s" % ", ".join(sorted(missing)))
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in METHODS]
    if len(meths) != len(METHODS):
        raise AssertionError("Panel has no %s" % ", ".join(set(METHODS) - {m.name for m in meths}))
    keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = {"ctypes": ctypes, "wt": wt, "math": math, "os": os, "re": __import__("re"), "threading": threading,
          "time": time, "__file__": os.path.join(ROOT, "agent-panel.pyw"), "append_log": lambda *a: None, "PANEL_LOG": None, "animations_on": lambda: True}
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


NS = load()
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.25)
SCREENS = ((1366, 728), (1920, 1040), (2560, 1400), (3840, 2100))


def layout(sw, sh, s, dock, strip_rows=1):
    """A screen sw x sh logical px less a 40 px taskbar, at scale s, in physical pixels: the panel (its column docked
    right, its strip on top), the header's mascot where the page puts it, the strip at its first place (or None)."""
    W, H = int(sw * s), int((sh - 0) * s)
    work = (0, 0, W, H)
    if dock == "top":
        panel = (0, 0, W, int(round(NS["STRIP"] * s)))
        hero = (int(30 * s), int(9 * s), int(28 * s), int(28 * s))
        strip = (W - int(500 * s) - int(8 * s), panel[3], int(500 * s), int((4 + 68 * strip_rows) * s)) if strip_rows else None
    else:
        pw = int(round(280 * s))
        panel = (W - pw, 0, pw, H)
        hero = (panel[0] + int(14 * s), int(8 * s), int(36 * s), int(36 * s))
        sw_ = int(500 * s)
        strip = (panel[0] - int(round(8 * s)) - sw_, 0, sw_, int((4 + 68 * strip_rows) * s)) if strip_rows else None
    return work, panel, hero, strip


def shape(place):
    (x, y, w, h), tri, _ = place
    return (x, y, w, h), tri


class Page(unittest.TestCase):
    def test_the_page_draws_no_bubble_over_its_search_box(self):
        self.assertNotIn("pbub", HTML)
        self.assertNotIn("drawPaste", HTML)
        self.assertIn("api().hero(", HTML)  # where its mascot stands, for the bubble's arrow

    def test_a_screen_reader_still_hears_it(self):
        self.assertIn("announce(p.name + \": \" + p.t)", HTML)


class Place(unittest.TestCase):
    def check(self, sw, sh, s, dock, rows, reply=None, avoid=()):
        work, panel, hero, strip = layout(sw, sh, s, dock, rows)
        size = (int(round(190 * s)), int(round(44 * s)))
        place = NS["bubble_place"](size, s, hero, [panel], dock, work, strip, reply, avoid)
        body, tri = shape(place)
        name = "%dx%d at %s, %s, strip %s" % (sw, sh, s, dock, rows)
        x, y, w, h = body
        self.assertTrue(work[0] <= x and work[1] <= y and x + w <= work[2] and y + h <= work[3], name)
        for px, py in tri:
            self.assertTrue(work[0] <= px <= work[2] and work[1] <= py <= work[3], name)
        self.assertFalse(NS["overlaps"](body, panel), name + ": over the panel")
        self.assertFalse(NS["touches"](panel, tri), name + ": the arrow over the panel")
        if strip:
            self.assertFalse(NS["overlaps"](body, strip), name + ": over the strip")
            self.assertFalse(NS["touches"](strip, tri), name + ": the arrow over the strip")
        # the arrow aims at the mascot: its tip lies on the line to the mascot's middle from where it leaves the body
        # (its base's middle out of a side, the body's corner out of a corner)
        aim = (hero[0] + hero[2] / 2.0, hero[1] + hero[3] / 2.0)
        base = ((tri[0][0] + tri[1][0]) / 2.0, (tri[0][1] + tri[1][1]) / 2.0)
        corner = min(((x, y), (x + w, y), (x + w, y + h), (x, y + h)), key=lambda c: math.hypot(c[0] - base[0], c[1] - base[1]))

        def off(m):
            a1 = math.atan2(aim[1] - m[1], aim[0] - m[0])
            a2 = math.atan2(tri[2][1] - m[1], tri[2][0] - m[0])
            return abs(math.remainder(a1 - a2, 2 * math.pi))
        self.assertLess(min(off(base), off(corner)), 0.02, name + ": the arrow does not aim at the mascot")
        return place, work, panel, hero, strip

    def test_under_the_strip_or_beside_the_panel_at_every_size_and_scale(self):
        for sw, sh in SCREENS:
            for s in SCALES:
                for rows in (0, 1, 2):
                    place, work, panel, hero, strip = self.check(sw, sh, s, "right", rows)
                    (x, y, w, h), tri, where = place
                    g = int(round(8 * s))
                    if strip:
                        self.assertEqual(where, "under the strip")
                        self.assertEqual(x + w, strip[0] + strip[2])  # right edges aligned
                        self.assertEqual(y, strip[1] + strip[3] + int(round(10 * s)))  # just under it
                    else:
                        self.assertEqual(where, "beside the panel")
                        self.assertEqual(x + w, panel[0] - g)
                        self.assertLessEqual(abs(y + h / 2.0 - (hero[1] + hero[3] / 2.0)), max(1, s) + max(0, -(hero[1] + hero[3] / 2.0 - h / 2.0)))
                    self.assertLessEqual(max(p[0] for p in tri), panel[0], "the tip stays short of the panel")
                    self.assertGreaterEqual(math.hypot(tri[2][0] - (tri[0][0] + tri[1][0]) / 2, tri[2][1] - (tri[0][1] + tri[1][1]) / 2), 3 * s)

    def test_docked_on_top_under_the_mascot(self):
        for sw, sh in SCREENS:
            for s in SCALES:
                for rows in (0, 1):
                    place, work, panel, hero, strip = self.check(sw, sh, s, "top", rows)
                    (x, y, w, h), tri, where = place
                    self.assertEqual(where, "under the mascot")
                    self.assertGreater(y, panel[1] + panel[3])
                    self.assertLess(tri[2][1], y)  # the arrow points up at it
                    self.assertGreaterEqual(tri[2][1], panel[1] + panel[3])

    def test_the_reply_windows_answer_boxes_and_the_prompt_line_stay_clear(self):
        for s in SCALES:
            work, panel, hero, strip = layout(1920, 1040, s, "right", 1)
            size = (int(round(190 * s)), int(round(44 * s)))
            first = NS["bubble_place"](size, s, hero, [panel], "right", work, strip)[0]
            # the Reply window dragged to stand where the bubble would go, its head above it
            reply = (first[0] - int(300 * s), first[1] - int(60 * s), int(700 * s), int(500 * s), int(81 * s))
            place, *_ = self.check(1920, 1040, s, "right", 1, reply=reply)
            body = place[0]
            self.assertFalse(NS["overlaps"](body, (reply[0], reply[1] + reply[4], reply[2], reply[3] - reply[4])))
            self.assertEqual(place[2], "moved")
            # a terminal's prompt line just there
            band = (0, first[1] + int(10 * s), int(1920 * s), int(40 * s))
            place, *_ = self.check(1920, 1040, s, "right", 1, avoid=(band,))
            self.assertFalse(NS["overlaps"](place[0], band))
            self.assertFalse(NS["touches"](band, place[1]))

    def test_top_dock_with_the_reply_window_at_its_first_place_covers_only_its_head(self):
        s = 1.0
        work, panel, hero, strip = layout(1920, 1040, s, "top", 1)
        reply = (0, panel[3], 812, 600, 81)
        place, *_ = self.check(1920, 1040, s, "top", 1, reply=reply)
        self.assertFalse(NS["overlaps"](place[0], (0, panel[3] + 81, 812, 600 - 81)))

    def test_no_room_left_of_the_panel(self):
        # the panel at the screen's left edge: nothing fits left of it, so the bubble is never put over the panel
        s = 1.0
        work = (0, 0, 1920, 1040)
        panel = (0, 0, 280, 1040)
        hero = (14, 8, 36, 36)
        place = NS["bubble_place"]((190, 44), s, hero, [panel], "right", work, None)
        self.assertEqual(place[2], "moved")
        self.assertGreaterEqual(place[0][0], 280 + 8)  # right of the panel, on the screen
        self.assertFalse(NS["touches"](panel, place[1]))
        # and a screen too small for it anywhere: kept on the screen, said to be crowded
        place = NS["bubble_place"]((190, 44), s, hero, [panel], "right", (0, 0, 300, 1040), None)
        self.assertEqual(place[2], "crowded")
        self.assertTrue(0 <= place[0][0] and place[0][0] + 190 <= 300)


class Picture(unittest.TestCase):
    def test_corners_see_through_body_red_words_white_at_every_scale(self):
        Image = __import__("PIL.Image").Image
        for s in SCALES:
            tw, th = NS["bubble_text"]("invoice check", "Still not sent. Press Enter to send it.", s)
            bw, bh = NS["bubble_size"]((tw, th), s)
            tri = ((bw - 14 * s, 0), (bw, 14 * s), (bw + 6 * s, -9 * s))
            ox, oy, colour, shp, alpha, cell = NS["bubble_image"]("invoice check", "Still not sent. Press Enter to send it.", s, bw, bh, tri)
            W, H = colour.size
            self.assertEqual(alpha.getpixel((0, 0)), 0)
            self.assertEqual(alpha.getpixel((W - 1, H - 1)) < 8, True)
            self.assertEqual(shp.getpixel((ox, oy)), 0, "the body's own corner is rounded, see-through")
            self.assertEqual(shp.getpixel((ox + bw // 2, oy + bh - 2)), 255)
            self.assertEqual(colour.getpixel((ox + 3, oy + bh // 2)), NS["BUBBLE_RGB"])
            tip = (int(ox + bw + 3 * s), int(oy - 4 * s))
            self.assertGreater(shp.getpixel(tip), 200, "the arrow is drawn")
            inside = colour.crop((ox, oy, ox + bw, oy + bh))
            whites = inside.convert("L").point(lambda v: 255 if v > 235 else 0).histogram()[255]
            self.assertGreater(whites, 20 * s * s, "white words inside")
            # the ×: white strokes in its round cell at the right, clear of the words, the cell 24 px or more
            cx, cy, d = NS["bubble_close"](bw, bh, s)
            self.assertGreaterEqual(d, round(24 * s))
            self.assertGreaterEqual(min(bw, bh), 24 * s, "the whole bubble is the target, at least 24 px each way")
            self.assertLessEqual(cx + d, bw)
            self.assertGreaterEqual(cy, 0)
            box = colour.crop((ox + cx, oy + cy, ox + cx + d, oy + cy + d)).convert("L")
            white = box.point(lambda v: 255 if v > 200 else 0)
            self.assertGreater(white.histogram()[255], 6 * s * s, "the × is drawn")
            self.assertEqual(white.getpixel((d // 2, d // 2)), 255, "its strokes cross at the cell's middle")
            self.assertEqual(white.getpixel((1, d // 2)), 0, "the cell's edge is red")
            self.assertLess(tw + int(round(NS["BUBBLE_PAD"][0] * s)), cx + 1, "the words stop before the ×")
            # the tint darkens the cell round the ×, nothing else
            plain = NS["bubble_bits"](colour, shp, alpha)
            lit = NS["bubble_bits"](colour, shp, alpha, cell=cell, tint=NS["BUBBLE_CLOSE_TINT"])
            W4 = W * 4
            diff = [i for i in range(0, len(plain), 4) if plain[i:i + 4] != lit[i:i + 4]]
            self.assertTrue(diff)
            for i in diff[::7]:
                x_, y_ = (i % W4) // 4, i // W4
                self.assertTrue(ox + cx - 1 <= x_ <= ox + cx + d and oy + cy - 1 <= y_ <= oy + cy + d, (x_, y_))
            mid = ((oy + cy + 2) * W + ox + cx + d // 2) * 4  # near the cell's top, between the strokes
            self.assertLess(lit[mid + 2], plain[mid + 2], "darker red under the tint")

    def test_contrast_of_both_lines(self):
        def lum(c):
            c = [v / 255 for v in c]
            c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        a, b = sorted((lum(NS["BUBBLE_RGB"]), lum(NS["BUBBLE_INK"])), reverse=True)
        self.assertGreaterEqual((a + 0.05) / (b + 0.05), 4.5)
        self.assertEqual(NS["BUBBLE_RGB"], (0xe1, 0x1d, 0x48))  # --red, the product's own red token


class NeverActivates(unittest.TestCase):
    def test_styles(self):
        ex = NS["Bubble"].EX
        for bit, what in ((0x80000, "layered"), (0x80, "tool window"), (0x8000000, "never activated"),
                          (0x8, "topmost")):
            self.assertTrue(ex & bit, what)
        self.assertFalse(ex & 0x20, "click-through: a click on it must close it, not press what is under it")

    def test_a_real_one_takes_a_click_without_activating(self):  # 6618b68: clicks went through it, no close
        u = ctypes.windll.user32
        u.SendMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        u.SendMessageW.restype = ctypes.c_ssize_t
        before = u.GetForegroundWindow()
        closed = []
        b = NS["Bubble"](lambda: closed.append(time.time()))
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(b.hwnd, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
            far = u.GetSystemMetrics(76) - 4000
            size = b.measure("invoice check", "Still not sent. Press Enter to send it.", 1.0)
            body = (far, 100, size[0], size[1])
            b.show("invoice check", "Still not sent. Press Enter to send it.", 1.0,
                   (body, ((far + size[0] - 14, 100), (far + size[0], 114), (far + size[0] + 6, 91)), "x"))
            time.sleep(0.3)
            self.assertEqual(u.GetWindowLongW(b.hwnd, -20) & 0x20, 0)
            self.assertEqual(u.SendMessageW(b.hwnd, 0x0021, 0, 0), 3, "WM_MOUSEACTIVATE: MA_NOACTIVATE")
            self.assertEqual(u.SendMessageW(b.hwnd, 0x0020, b.hwnd, 1), 1, "WM_SETCURSOR handled: the hand")
            u.SendMessageW(b.hwnd, 0x0202, 0, 0)  # a release with no press on it (a drag that ended here)
            self.assertEqual(closed, [])
            u.SendMessageW(b.hwnd, 0x0201, 1, 0)  # press
            u.SendMessageW(b.hwnd, 0x0202, 0, 0)  # release
            self.assertEqual(len(closed), 1)
            u.SendMessageW(b.hwnd, 0x0201, 1, 0)  # press, then the pointer leaves before the release
            u.SendMessageW(b.hwnd, 0x02A3, 0, 0)  # WM_MOUSELEAVE
            u.SendMessageW(b.hwnd, 0x0202, 0, 0)
            self.assertEqual(len(closed), 1, "a press dragged off it closes nothing")
            # the pointer on it: WM_MOUSEMOVE says so and asks for WM_MOUSELEAVE, which (the real pointer being
            # elsewhere) Windows posts at once
            u.SendMessageW(b.hwnd, 0x0200, 0, 0)
            for _ in range(50):
                if not b.pointer:
                    break
                time.sleep(0.01)
            self.assertFalse(b.pointer, "WM_MOUSELEAVE asked for and taken")
            self.assertEqual(u.GetForegroundWindow(), before)
        finally:
            b.close()


    def test_a_real_one_shown_nudged_and_hidden_leaves_the_window_in_front(self):
        u = ctypes.windll.user32
        before = u.GetForegroundWindow()
        b = NS["Bubble"]()
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(b.hwnd, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
            far = u.GetSystemMetrics(76) - 4000  # left of every screen
            s = 1.0
            size = b.measure("invoice check", "Still not sent. Press Enter to send it.", s)
            body = (far, 100, size[0], size[1])
            place = (body, ((far + size[0] - 14, 100), (far + size[0], 114), (far + size[0] + 6, 91)), "under the strip")
            seen, stop = set(), threading.Event()

            def watch():
                while not stop.is_set():
                    seen.add(u.GetForegroundWindow())
                    time.sleep(0.005)
            t = threading.Thread(target=watch)
            t.start()
            b.show("invoice check", "Still not sent. Press Enter to send it.", s, place)
            time.sleep(0.3)
            self.assertTrue(u.IsWindowVisible(b.hwnd))
            b.alert((0.6, -0.8), s)
            time.sleep(0.45)
            b.alert((0.6, -0.8), s, still=True)
            time.sleep(0.6)
            b.hide()
            time.sleep(0.3)
            stop.set()
            t.join()
            self.assertFalse(u.IsWindowVisible(b.hwnd))
            self.assertNotIn(b.hwnd, seen)
            self.assertEqual(u.GetForegroundWindow(), before)
            self.assertTrue(u.GetWindowLongW(b.hwnd, -20) & 0x8000008 == 0x8000008)  # NOACTIVATE, TOPMOST
            self.assertFalse(u.GetWindow(b.hwnd, 4))  # GW_OWNER: none
        finally:
            b.close()


class CloseTint(unittest.TestCase):
    def test_two_blinks_then_every_20_s(self):
        f, peak = NS["close_tint"], NS["BUBBLE_CLOSE_TINT"]
        one, pause, every = NS["BUBBLE_BLINK"]
        self.assertEqual((one, pause, every), (0.35, 0.7, 20.0))
        self.assertEqual(f(-0.1, False, False, False), 0.0)  # not before it has faded in and nudged
        self.assertAlmostEqual(f(one / 2, False, False, False), peak, places=3)
        self.assertEqual(f(one + pause / 2, False, False, False), 0.0)  # the pause between the two
        self.assertAlmostEqual(f(one + pause + one / 2, False, False, False), peak, places=3)
        self.assertEqual(f(2 * one + pause + 0.05, False, False, False), 0.0)
        self.assertEqual(f(10.0, False, False, False), 0.0)
        self.assertAlmostEqual(f(every + one / 2, False, False, False), peak, places=3)

    def test_the_pointer_lights_it_and_once_rested_it_blinks_no_more(self):
        f, peak = NS["close_tint"], NS["BUBBLE_CLOSE_TINT"]
        self.assertEqual(f(10.0, True, False, True), peak)
        self.assertEqual(f(20.0 + 0.175, False, False, True), 0.0)

    def test_reduced_motion_holds_it(self):
        f, peak = NS["close_tint"], NS["BUBBLE_CLOSE_TINT"]
        for t in (-1, 0.175, 10.0):
            self.assertEqual(f(t, False, True, False), peak)

class FakeBubble:
    def __init__(self):
        self.shown, self.alerts, self.pointer, self.tints = 0, [], False, []

    def measure(self, *a):
        return (190, 44)

    def show(self, *a, **k):
        self.shown += 1
        self.tints.append(k.get("tint", 0.0))

    def hide(self):
        pass

    def alert(self, toward, s, still=False):
        self.alerts.append(toward)


class Nudge(unittest.TestCase):
    def panel(self):
        NS["os"] = os
        last = {}
        NS["last_prompt"] = lambda path, cache, queued=False: last.get(path)
        NS["user32"] = types.SimpleNamespace(IsWindowVisible=lambda h: True, IsIconic=lambda h: False)
        P = NS["P"]
        p = P()
        p.sessions = [{"id": "a", "path": "pa", "status": "idle"}]
        p.pastes, p.paste_last, p.visible, p.dragging, p.hwnd = {}, {}, True, False, 1
        p.paste_wake = threading.Event()
        p.opts = {"sound": True}
        p.bubble, p.bubble_memo = FakeBubble(), (None, None)
        p.scale = lambda at=None: 1.0
        work, panel, hero, strip = layout(1920, 1040, 1.0, "right", 1)
        p.bubble_inputs = lambda sid, s: {"hero": hero, "panel": [panel], "dock": "right", "work": work,
                                          "strip": strip, "reply": None, "avoid": ()}
        p.push = lambda: None
        last["pa"] = {"id": "u1"}
        return p, last

    def show(self, p, ago):
        p.pastes["a"]["shown"] = time.time() - ago  # as paste_look() marks it once PASTE_LATE has run out

    def test_nothing_until_it_shows(self):
        p, last = self.panel()
        p.paste_mark("a", "alpha", "u1")
        for _ in range(3):
            p.bubble_turn()
        self.assertEqual((p.bubble.shown, p.bubble.alerts), (0, []))

    def test_one_nudge_once_it_has_faded_in(self):
        p, last = self.panel()
        p.paste_mark("a", "alpha", "u1")
        self.show(p, 0)
        p.bubble_turn()
        self.assertEqual(p.bubble.alerts, [])  # not over its own fade-in
        self.show(p, NS["BUBBLE_FADE"][0] + 0.01)
        for _ in range(5):
            p.bubble_turn()
        self.assertEqual(len(p.bubble.alerts), 1)  # toward the mascot (up and right)
        dx, dy = p.bubble.alerts[0]
        self.assertGreater(dx, 0)
        self.assertLess(dy, 0)
        self.show(p, 1.0)  # shown again after a change in its box: no second nudge
        p.bubble_turn()
        self.assertEqual(len(p.bubble.alerts), 1)
        p.paste_mark("a", "alpha", "u1")  # a new paste: its own nudge, once
        self.show(p, 1.0)
        p.bubble_turn()
        p.bubble_turn()
        self.assertEqual(len(p.bubble.alerts), 2)

    def test_no_sound(self):
        played = []
        sys.modules["winsound"] = types.SimpleNamespace(PlaySound=lambda *a: played.append(a), SND_FILENAME=1,
                                                         SND_ASYNC=2, SND_NODEFAULT=4)
        try:
            p, last = self.panel()
            p.paste_mark("a", "alpha", "u1")
            self.show(p, 1.0)
            p.bubble_turn()
            p.bubble_turn()
            self.assertEqual((played, len(p.bubble.alerts)), ([], 1))
        finally:
            sys.modules.pop("winsound", None)

    def test_the_close_cell_blinks_after_the_nudge_until_the_pointer_rests(self):
        p, last = self.panel()
        p.paste_mark("a", "alpha", "u1")
        lead = NS["BUBBLE_FADE"][0] + NS["BUBBLE_NUDGE"][1]
        self.show(p, lead + NS["BUBBLE_BLINK"][0] / 2)
        p.bubble_turn()
        self.assertAlmostEqual(p.bubble.tints[-1], NS["BUBBLE_CLOSE_TINT"], places=2)
        self.assertEqual(p.bubble_on, ("a", p.pastes["a"]["at"]))  # what a click would close
        p.bubble.pointer = True
        p.bubble_turn()
        self.assertEqual(p.bubble.tints[-1], NS["BUBBLE_CLOSE_TINT"])  # lit under the pointer
        p.bubble.pointer = False
        self.show(p, lead + NS["BUBBLE_BLINK"][2] + NS["BUBBLE_BLINK"][0] / 2)
        p.bubble_turn()
        self.assertEqual(p.bubble.tints[-1], 0.0)  # rested once: no more blinks for this paste

    def test_hidden_panel_hides_it_and_nudges_nothing(self):
        p, last = self.panel()
        p.visible = False
        p.paste_mark("a", "alpha", "u1")
        self.show(p, 1.0)
        p.bubble_turn()
        self.assertEqual((p.bubble.alerts, p.bubble.shown), ([], 0))


if __name__ == "__main__":
    unittest.main()
