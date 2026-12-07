# Unit tests for the rounded corners and the soft shadow of the panel, the screenshot strip and the Reply window
# (agent-panel.pyw, taken out by ast: importing it would trip its one-instance mutex):
#   - the corner: one coverage table for the region and the halo; the region cuts each named corner by it (the
#     panel's bottom corners square), built with real GDI regions and read back pixel by pixel;
#   - the halo (Pillow): clear inside the region, the shadow soft (never past HALO_PEAK) and lower than the window,
#     the hairline round it, the cut corner pixels in the page's colour, nothing over a hole, sized by halo_margin();
#   - put() hands a rounded window its region before the new size, never for a move alone; shape_window() sets a
#     region only when the size or radius changes, and the panel's only while it is docked on the right;
#   - the windows: the strip and the Reply window are made without DWM's frame (shadow=False), the panel's frame is
#     off on both docks, the radius is the panel cards' (--r-card), and the strip's page draws no edge of its own;
#   - the alert and the screenshot preview: the same radius on all four corners at their scale, their frames drawn
#     at --r-card, no DWM frame.
# Run: python -I tools/test-halo.py
import ast, ctypes, math, os, re, unittest
from ctypes import wintypes as wt

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)
gdi32, user32 = ctypes.windll.gdi32, ctypes.windll.user32
gdi32.CreateRectRgn.restype = ctypes.c_void_p
gdi32.CombineRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.PtInRegion.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]


def take(funcs=(), consts=(), methods=(), **extra):
    """The named top-level functions and constants, and Panel's named methods as a class P, in one namespace."""
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in consts for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in funcs]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    ns.setdefault("BG", page_bg_of("agent-panel.html"))  # HALO_RGB is made from it
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


CONSTS = ("HALO_RADIUS", "HALO_BLUR", "HALO_Y", "HALO_PEAK", "HALO_EDGE", "HALO_CORNERS", "HALO_RGB", "_corners")
FUNCS = ("corner_cover", "corner_radius", "round_insets", "round_region", "halo_margin", "halo_paint")


def page_bg_of(name):
    """The --bg a page defines, as written there."""
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return re.search(r"--bg:\s*(#[0-9a-fA-F]{6})\b", f.read()).group(1).lower()


def halo_ns():
    return take(FUNCS, CONSTS, math=math, gdi32=gdi32)


class Corner(unittest.TestCase):
    ns = halo_ns()

    def test_the_radius_is_the_cards(self):
        page = open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8").read()
        self.assertEqual("%dpx" % self.ns["HALO_RADIUS"], re.search(r"--r-card: (\d+px)", page).group(1))

    def test_coverage_is_symmetric_and_grows_inwards(self):
        cov = self.ns["corner_cover"](14)
        self.assertEqual(len(cov), 14)
        for j in range(14):
            for i in range(14):
                self.assertEqual(cov[j][i], cov[i][j])  # mirrored across the diagonal
                if i:
                    self.assertGreaterEqual(cov[j][i], cov[j][i - 1])
        self.assertEqual(cov[0][0], 0)
        self.assertEqual(cov[13][13], 255)

    def test_insets(self):
        ins = self.ns["round_insets"](14)
        self.assertEqual(len(ins), 14)
        self.assertGreater(ins[0], 0)
        self.assertEqual(ins[-1], 0)
        self.assertEqual(ins, sorted(ins, reverse=True))

    def test_the_radius_follows_the_scale_and_the_size(self):
        r = self.ns["corner_radius"]
        self.assertEqual(r(800, 400, 1.0), 14)
        self.assertEqual(r(800, 400, 1.5), 21)
        self.assertEqual(r(800, 20, 1.0), 10)  # never more than half a side


class Region(unittest.TestCase):
    ns = halo_ns()

    def inside(self, w, h, r, corners):
        rgn = self.ns["round_region"](w, h, r, corners)
        try:
            return [[bool(gdi32.PtInRegion(rgn, x, y)) for x in range(w)] for y in range(h)]
        finally:
            gdi32.DeleteObject(rgn)

    def test_every_corner_cut_by_the_insets(self):
        w, h, r = 60, 40, 14
        got, ins = self.inside(w, h, r, (1, 1, 1, 1)), self.ns["round_insets"](r)
        for j in range(r):
            n = ins[j]
            for y in (j, h - 1 - j):
                self.assertEqual(got[y][:n + 1], [False] * n + [True], (y, n))
                self.assertEqual(got[y][w - n - 1:], [True] + [False] * n, (y, n))
        self.assertTrue(all(all(row) for row in got[r:h - r]))

    def test_under_a_halo_only_whole_pixels_stay(self):
        w, h, r = 60, 40, 14
        rgn = self.ns["round_region"](w, h, r, (1, 1, 1, 1), 255)
        cov = self.ns["corner_cover"](r)
        try:
            for j in range(r):
                for i in range(r):
                    self.assertEqual(bool(gdi32.PtInRegion(rgn, i, j)), cov[j][i] == 255, (i, j))
        finally:
            gdi32.DeleteObject(rgn)
        self.assertIn("round_region(w, h, r, HALO_CORNERS[key], 255)", SRC)

    def test_the_panels_bottom_corners_stay_square(self):
        w, h, r = 60, 40, 14
        got = self.inside(w, h, r, self.ns["HALO_CORNERS"]["panel"])
        self.assertFalse(got[0][0])
        self.assertFalse(got[0][w - 1])
        self.assertTrue(got[h - 1][0])
        self.assertTrue(got[h - 1][w - 1])
        self.assertTrue(all(got[h - 1]))


class Paint(unittest.TestCase):
    ns = halo_ns()

    def paint(self, w=200, h=120, s=1.0, corners=(1, 1, 1, 1), rgb=(255, 255, 255), holes=()):
        from PIL import Image
        m, W, H, bits = self.ns["halo_paint"](w, h, s, corners, rgb, holes)
        self.assertEqual((W, H), (w + 2 * m, h + 2 * m))
        self.assertEqual(m, self.ns["halo_margin"](s))
        return m, Image.frombytes("RGBA", (W, H), bits, "raw", "BGRA")

    def test_clear_inside_the_region(self):
        m, im = self.paint()
        a = im.split()[3]
        ins = self.ns["round_insets"](14, 255)
        self.assertEqual(a.crop((m, m + 14, m + 200, m + 120 - 14)).getextrema(), (0, 0))
        self.assertEqual(a.crop((m + ins[0], m, m + 200 - ins[0], m + 1)).getextrema(), (0, 0))

    def test_soft_low_and_lower_than_the_window(self):
        m, im = self.paint()
        a = im.split()[3]
        peak = max(a.getpixel((m + 100, m + 120 + d)) for d in range(2, m))  # below, past the hairline
        self.assertLessEqual(peak, round(255 * self.ns["HALO_PEAK"]))
        self.assertGreater(peak, 0)
        for d in (3, 8, 16):  # the same distance: darker below than above (the offset)
            self.assertGreater(a.getpixel((m + 100, m + 120 + d)), a.getpixel((m + 100, m - 1 - d)))
        self.assertLess(a.getpixel((m + 100, m + 120 + 30)), a.getpixel((m + 100, m + 120 + 4)))  # fading out
        self.assertEqual(a.getpixel((0, 0)), 0)

    def test_a_hairline_round_the_shape(self):
        m, im = self.paint(rgb=(255, 255, 255))
        a = im.split()[3]
        side = a.getpixel((m - 1, m + 60))  # just left of the window: hairline over shadow
        beyond = a.getpixel((m - 3, m + 60))
        self.assertGreater(side, beyond)
        self.assertGreaterEqual(side, round(255 * self.ns["HALO_EDGE"]))

    def test_the_cut_corner_pixels_in_the_pages_colour(self):
        rgb = (0xF4, 0xF6, 0xFB)
        m, im = self.paint(rgb=rgb)
        cov, ins = self.ns["corner_cover"](14), self.ns["round_insets"](14, 255)
        partly = [(i, j) for j in range(14) for i in range(14) if 0 < cov[j][i] < 255]
        self.assertTrue(any(cov[j][i] >= 128 for i, j in partly))  # more than half inside: the halo's too
        for i, j in partly:  # every partly covered pixel is outside the region and drawn at its share
            self.assertLess(i, ins[j])
            r, g, b, a = im.getpixel((m + i, m + j))
            self.assertGreaterEqual(a, cov[j][i])
            self.assertEqual((r, g, b), tuple(int(round(cov[j][i] * c / 255)) for c in rgb))

    def test_square_corners_have_no_cut_pixels(self):
        m, im = self.paint(corners=(1, 1, 0, 0))
        a = im.split()[3]
        self.assertEqual(a.getpixel((m, m + 119)), 0)  # the bottom-left pixel is the window's
        self.assertGreater(a.getpixel((m, m)), 0)  # the top-left one is cut: drawn by the halo

    def test_nothing_over_a_hole(self):
        m, im = self.paint(holes=[(208, -100, 280, 1000)])  # another window 8 px to the right, taller
        a = im.split()[3]
        self.assertEqual(a.crop((m + 208, 0, im.width, im.height)).getextrema(), (0, 0))
        self.assertGreater(a.getpixel((m + 203, m + 60)), 0)  # the gap keeps its shadow

    def test_the_scale(self):
        m1, _ = self.paint(s=1.0)
        m2, _ = self.paint(s=2.0)
        self.assertGreater(m2, 1.8 * m1)


class Put(unittest.TestCase):
    def test_the_region_comes_before_the_size(self):
        calls = []

        class U:
            def SetWindowPos(self, *a):
                calls.append(("pos",) + a[2:6])

            def GetWindowRect(self, hwnd, r):
                return 0
        ns = take(("put",), ("SHAPERS",), user32=U(), wt=wt, ctypes=ctypes)
        ns["SHAPERS"][7] = lambda x, y, w, h: calls.append(("shape", x, y, w, h))
        ns["put"](7, 0, 1, 2, 300, 200, 0x0004 | 0x0010)
        self.assertEqual(calls, [("shape", 1, 2, 300, 200), ("pos", 1, 2, 300, 200)])
        calls.clear()
        ns["put"](7, 0, 5, 6, 0, 0, 0x0001 | 0x0004)  # a move alone: no region
        self.assertEqual(calls, [("pos", 5, 6, 0, 0)])
        calls.clear()
        ns["put"](8, 0, 1, 2, 300, 200, 0x0004)  # a window without a shaper
        self.assertEqual(calls, [("pos", 1, 2, 300, 200)])


class ShapeWindow(unittest.TestCase):
    def setUp(self):
        import threading
        self.set = []
        test = self

        class U:
            def SetWindowRgn(self, hwnd, rgn, redraw):
                test.set.append(hwnd)
                gdi32.DeleteObject(rgn)
        self.ns = take(FUNCS, CONSTS, methods=("shape_window",), math=math, gdi32=gdi32, user32=U())
        p = self.ns["P"]()
        p.shaped, p.shape_lock, p.shape, p.zooms = {}, threading.Lock(), "right", {}
        p.scale = lambda at=None: 1.0
        self.p = p

    def test_only_when_the_size_changes(self):
        self.p.shape_window("strip", 5, 0, 0, 300, 90)
        self.p.shape_window("strip", 5, 40, 40, 300, 90)  # moved: the same region
        self.assertEqual(self.set, [5])
        self.p.shape_window("strip", 5, 0, 0, 300, 120)
        self.assertEqual(self.set, [5, 5])
        self.p.zooms["strip"] = 0.5  # another radius
        self.p.shape_window("strip", 5, 0, 0, 300, 120)
        self.assertEqual(self.set, [5, 5, 5])

    def test_the_panel_only_on_the_right(self):
        self.p.shape = "top"
        self.p.shape_window("panel", 9, 0, 0, 1920, 486)
        self.assertEqual(self.set, [])
        self.p.shape = "right"
        self.p.shape_window("panel", 9, 1640, 0, 280, 1040)
        self.assertEqual(self.set, [9])


class PageColour(unittest.TestCase):
    """The page background has one definition, --bg in agent-panel.html: the window's colour before the page draws
    (BG) and the panel Halo's corner pixels (HALO_RGB) are read from it, never a copy of the value."""

    def test_page_bg_reads_the_pages_token(self):
        ns = take(("page_bg",), (), re=re, HTML=os.path.join(ROOT, "agent-panel.html"))
        self.assertEqual(ns["page_bg"](), page_bg_of("agent-panel.html"))
        self.assertEqual(ns["page_bg"](os.path.join(ROOT, "no-such-page.html")), "#ffffff")

    def test_bg_and_the_panels_halo_follow_it(self):
        self.assertIn("BG = page_bg()", SRC)
        bg = page_bg_of("agent-panel.html")
        self.assertEqual(halo_ns()["HALO_RGB"]["panel"], tuple(bytes.fromhex(bg[1:])))
        self.assertNotIn(bg[1:].lower(), SRC.lower())  # no copy of the value in the .pyw

    def test_the_reply_window_uses_the_same_page_colour(self):
        self.assertEqual(page_bg_of("agent-reply.html"), page_bg_of("agent-panel.html"))


class Windows(unittest.TestCase):
    def window(self, title):
        for n in ast.walk(TREE):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "create_window" and n.args \
                    and getattr(n.args[0], "id", "") == title:
                return {k.arg: k.value for k in n.keywords}
        self.fail("no create_window for " + title)

    def test_no_dwm_frame_on_the_strip_and_the_reply_window(self):
        for title in ("SHOTS_TITLE", "REPLY_TITLE"):
            kw = self.window(title)
            self.assertIs(kw["shadow"].value, False, title)
            self.assertIs(kw["frameless"].value, True, title)

    def test_the_panels_frame_is_off_on_both_docks(self):
        frame = next(m for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"
                     for m in n.body if isinstance(m, ast.FunctionDef) and m.name == "frame")
        body = ast.get_source_segment(SRC, frame)
        self.assertIn("policy = 1", body)
        self.assertNotIn("2  # DWMNCRP_ENABLED", body)

    def test_each_window_is_shaped_and_followed(self):
        for key in ("panel", "strip", "reply"):
            self.assertIn('self.shape_window("%s"' % key, SRC)
        self.assertIn("threading.Thread(target=self.watch_halos", SRC)

    def test_the_strip_page_draws_no_outer_edge(self):
        page = open(os.path.join(ROOT, "agent-shots.html"), encoding="utf-8").read()
        rule = re.search(r"\n#strip \{([^}]*)\}", page).group(1)
        self.assertNotIn("border", rule)
        self.assertIn("padding: 4px 30px 4px 6px", rule)  # SHOT_VPAD, SHOT_X, SHOT_PAD: the cards keep their place
        close = re.search(r"\n#close \{([^}]*)\}", page).group(1)
        self.assertIn("top: 4px", close)  # SHOT_VPAD: level with the first row of cards' top edge


class AlertAndPreview(unittest.TestCase):
    """The alert and the screenshot preview take the panel's corner radius (asked 2026-12-06)."""

    def test_regions_use_the_shared_radius(self):
        for name, scale in (("show_alert", "scale"), ("view_show", "s")):
            meth = next(m for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"
                        for m in n.body if isinstance(m, ast.FunctionDef) and m.name == name)
            body = ast.get_source_segment(SRC, meth)
            self.assertIn("round_region(w, h, corner_radius(w, h, %s), (1, 1, 1, 1))" % scale, body, name)
            self.assertNotIn("CreateRoundRectRgn", body, name)

    def test_their_frames_are_drawn_at_the_cards_radius(self):
        ns = halo_ns()
        for page, rule in (("agent-alert.html", r"\n\.card \{([^}]*)\}"), ("agent-shots.html", r"\n#view \{([^}]*)\}")):
            text = open(os.path.join(ROOT, page), encoding="utf-8").read()
            self.assertEqual("%dpx" % ns["HALO_RADIUS"], re.search(r"--r-card: (\d+px)", text).group(1), page)
            self.assertIn("border-radius: var(--r-card)", re.search(rule, text).group(1), page)

    def test_no_dwm_frame(self):
        for title in ("ALERT_TITLE", "VIEW_TITLE"):
            kw = Windows.window(self, title)
            self.assertIs(kw["shadow"].value, False, title)


if __name__ == "__main__":
    unittest.main()
