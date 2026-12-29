"""The tray icon tells at a glance whether any session works: which sessions count as working (working(), the
card's own test), the filled tile against the white resting one, the hero's head greyed, the tooltip with the count, and
tray_update() redrawing the picture only when what it shows changes. Run: python -I tools/test-tray-state.py"""
import ast
import os
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.join(os.path.dirname(HERE), "agent-panel.pyw")
TREE = ast.parse(open(PANEL, encoding="utf-8").read())


def take(names, ns, methods=()):
    """The module-level assignments and functions named, and the Panel methods named, run into namespace ns."""
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef)]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


NAMES = {"working", "tray_key", "tray_image", "tray_tip", "usage_image", "resting", "logo_image", "LEVELS", "INK",
         "contrast", "tray_digits", "TRAY_DIGITS", "TASKBAR", "WHITE", "FAINT_BELOW", "five_hour",
         "five_hour_window"}
GREEN, GOLD, RED = (0x16, 0xa3, 0x4a), (0xf5, 0xa6, 0x23), (0xe1, 0x1d, 0x48)
NAVY = (0x0a, 0x1a, 0x40)
WHITE = (0xff, 0xff, 0xff)


def pixels(im):
    return [im.getpixel((x, y)) for y in range(im.height) for x in range(im.width)]


def panel_ns(limits=None, light=False, size=16):
    ns = {"os": os, "time": time, "MASCOT": os.path.join(os.path.dirname(HERE), "mascot"),
          "read_limits": lambda: limits or {}, "tray_size": lambda: size, "light_taskbar": lambda: light}
    return take(NAMES, ns, methods={"tray_update"})


def limits(pct, ahead=3600):
    return {"five_hour": {"used_percentage": pct, "resets_at": time.time() + ahead}}


class Working(unittest.TestCase):
    """working() says what the card's group says (agent-panel.html groupOf() == "busy")."""

    def setUp(self):
        self.w = panel_ns()["working"]

    def test_mid_turn(self):
        self.assertTrue(self.w({"status": "busy", "waiting": None, "bg": []}))

    def test_background_work_on_an_idle_session(self):
        self.assertTrue(self.w({"status": "idle", "waiting": None, "bg": [{"kind": "run"}]}))

    def test_idle_and_shell_do_not_count(self):
        self.assertFalse(self.w({"status": "idle", "waiting": None, "bg": []}))
        self.assertFalse(self.w({"status": "shell", "waiting": None}))

    def test_asking_does_not_count_even_with_background_work(self):
        self.assertFalse(self.w({"status": "busy", "waiting": "permission", "bg": []}))
        self.assertFalse(self.w({"status": "waiting", "waiting": True, "bg": [{"kind": "run"}]}))

    def test_closed_does_not_count(self):
        self.assertFalse(self.w({"status": None, "waiting": None, "bg": [{"kind": "run"}]}))


class Tooltip(unittest.TestCase):
    def test_count_and_figure(self):
        ns = panel_ns(limits(69.4))
        key = ns["tray_key"](True)
        reset = key[-1]
        self.assertEqual(ns["tray_tip"](key, 2), "Field Agents: 2 working · 5h 69 %%, resets %s" % reset)
        self.assertEqual(ns["tray_tip"](key, 1), "Field Agents: 1 working · 5h 69 %%, resets %s" % reset)
        self.assertEqual(ns["tray_tip"](ns["tray_key"](False), 0), "Field Agents: all idle · 5h 69 %%, resets %s" % reset)

    def test_no_figure(self):
        ns = panel_ns(limits(40, ahead=-5))  # past its reset
        self.assertEqual(ns["tray_tip"](ns["tray_key"](False), 0), "Field Agents: all idle · 5h no figure yet")

    def test_before_the_first_scan(self):
        ns = panel_ns(limits(12))
        self.assertTrue(ns["tray_tip"](ns["tray_key"](), None).startswith("Field Agents: 5h 12 %, resets "))


class Picture(unittest.TestCase):
    def px(self, im, x, y):
        return im.getpixel((x, y))

    def test_working_is_the_filled_tile(self):
        ns = panel_ns(limits(30))
        for busy in (True, None):  # before the first scan it is drawn as today
            im = ns["tray_image"](ns["tray_key"](busy))
            self.assertEqual(self.px(im, 8, 1)[:3], GREEN)
            self.assertEqual(self.px(im, 1, 8)[3], 255)

    def test_none_working_is_a_white_tile_with_digits_in_the_level_colour(self):
        for size in (16, 20, 24):
            ns = panel_ns(limits(93), size=size)
            im = ns["tray_image"](ns["tray_key"](False))
            self.assertEqual(im.size, (size, size))
            self.assertEqual(self.px(im, size // 2, 0)[:3], WHITE)  # the tile fills the slot: no border on dark
            self.assertEqual(self.px(im, 0, size // 2), WHITE + (255,))  # filled to the slot's edge
            self.assertEqual(self.px(im, 0, 0)[3], 0)  # the same rounded corners as the working tile
            opaque = {p[:3] for p in pixels(im) if p[3] == 255}
            self.assertIn(RED, opaque)  # the digits in the level colour
            self.assertNotIn(NAVY, opaque)  # no navy ink and no halo

    def test_digits_reach_3_to_1_on_white(self):
        con = panel_ns()["contrast"]
        for pct, colour in ((30, GREEN), (69, GOLD), (93, RED)):
            ns = panel_ns(limits(pct))
            im = ns["tray_image"](ns["tray_key"](False))
            inks = {p[:3] for p in pixels(im) if p[3] == 255} - {WHITE}
            darkest = min(inks, key=sum)
            self.assertGreaterEqual(con(darkest, WHITE), 3.0, colour)
            if colour == GOLD:
                self.assertNotIn(GOLD, inks)  # gold is 2:1 on white: a darker gold instead
                self.assertGreater(darkest[0], darkest[1])  # still gold: red over green over blue
                self.assertGreater(darkest[1], darkest[2])
            else:
                self.assertIn(colour, inks)  # green and red read as they are

    def test_border_only_on_a_light_taskbar(self):
        for pct, colour in ((30, GREEN), (69, GOLD), (93, RED)):
            light = panel_ns(limits(pct), light=True)
            dark = panel_ns(limits(pct), light=False)
            on_light = light["tray_image"](light["tray_key"](False))
            on_dark = dark["tray_image"](dark["tray_key"](False))
            self.assertEqual(on_light.getpixel((8, 0))[:3], colour)  # 1 px border in the level colour
            self.assertEqual(on_light.getpixel((8, 1))[:3], WHITE)  # 1 px thick
            self.assertEqual(on_dark.getpixel((8, 0))[:3], WHITE)

    def ink_box(self, im, ink):
        xs, ys = zip(*[(x, y) for y in range(im.height) for x in range(im.width) if im.getpixel((x, y))[:3] == ink])
        return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

    def test_pixel_digits_fill_the_tile_crisply(self):
        # (slot, light taskbar resting) -> the two digits' width and height: 1 px of tile round them (2 from 24 px,
        # where the corners are rounder), 2 px between them
        for (size, light), box in {(16, False): (14, 12), (16, True): (12, 10), (20, False): (18, 16),
                                   (20, True): (14, 12), (24, False): (20, 18), (24, True): (18, 16),
                                   (28, False): (24, 22), (32, False): (28, 26), (32, True): (24, 22)}.items():
            ns = panel_ns(limits(88), light=light, size=size)
            im = ns["tray_image"](ns["tray_key"](not light))
            colours = {p[:3] for p in pixels(im) if p[3] == 255}
            ink = WHITE if not light else RED
            inside = im.crop((2, 2, size - 2, size - 2)) if light else im  # the border is in the level colour too
            self.assertEqual(self.ink_box(inside, ink), box, (size, light))
            self.assertEqual(colours, {RED, WHITE}, (size, light))  # no blur: tile and ink only

    def test_nothing_touches_the_edge_or_the_border(self):
        # every figure at every slot, dark and light, working and resting: each ink pixel has only plain tile round it
        for size in (16, 20, 24, 28, 32):
            for light, rest in ((False, False), (False, True), (True, False), (True, True)):
                ns = panel_ns(light=light, size=size)
                draw = ns["usage_image"]
                digits = ns["tray_digits"]
                for pct in range(101):
                    ns["tray_digits"] = lambda room: ({c: ["." * 6] * 12 for c in "0123456789!"}, 1, 2)
                    blank = draw(pct, size, rest, light).load()
                    ns["tray_digits"] = digits
                    im = draw(pct, size, rest, light).load()
                    tile = blank[size // 2, size // 2]
                    for y in range(size):
                        for x in range(size):
                            if im[x, y] != blank[x, y]:
                                for yy in (y - 1, y, y + 1):
                                    for xx in (x - 1, x, x + 1):
                                        inside = 0 <= xx < size and 0 <= yy < size
                                        self.assertTrue(inside and blank[xx, yy] == tile, (size, light, rest, pct, x, y))

    def test_the_16_px_set_is_the_chosen_one(self):
        # the maintainer's pick (2026-12-03): 6 x 12, 2 px strokes, outer corners cut, 2 px gap; 7 and 1, 3 and 8, 5 and
        # 6, 0 and 8 apart by a whole stroke
        g, k, gap = panel_ns()["tray_digits"](14)
        self.assertEqual((k, gap, len(g["0"][0]), len(g["0"])), (1, 2, 6, 12))
        self.assertEqual(g["8"], [".####.", "######", "##..##", "##..##", "##..##", ".####.", ".####.", "##..##",
                                  "##..##", "##..##", "######", ".####."])
        self.assertEqual(g["7"], ["######", "######", "....##", "....##", "...##.", "...##.", "..##..", "..##..",
                                  "..##..", "..##..", "..##..", "..##.."])
        for room in (12, 14, 18, 20, 24, 28):
            g = panel_ns()["tray_digits"](room)[0]
            for a, b in ("17", "38", "56", "08"):
                differ = sum(p != q for ra, rb in zip(g[a], g[b]) for p, q in zip(ra, rb))
                self.assertGreaterEqual(differ, 6, (room, a, b))

    def test_one_digit_and_the_bang_keep_the_height(self):
        for pct, text in ((7, "7"), (100, "!")):
            ns = panel_ns(limits(pct))
            im = ns["tray_image"](ns["tray_key"](True))
            ink = WHITE if pct == 100 else NAVY
            self.assertEqual(self.ink_box(im, ink)[1], 12, text)

    def test_every_set_is_whole_and_distinct(self):
        ns = panel_ns()
        for gap, block in ns["TRAY_DIGITS"]:
            rows = block.strip().splitlines()
            glyphs = list(zip(*[r.split(" ") for r in rows]))
            self.assertEqual(len(glyphs), 11)
            self.assertEqual(len({len(r) for g in glyphs for r in g}), 1)  # one width for every glyph
            self.assertEqual(len(set(glyphs)), 11)  # no two glyphs alike

    def test_weekly_figure_without_a_5h_window(self):
        """Only seven_day: the weekly figure drawn as the 5h one would be (same tile, same colour steps); with
        neither figure current, the head."""
        week = lambda pct, ahead=86400: {"seven_day": {"used_percentage": pct, "resets_at": time.time() + ahead}}
        for pct, colour in ((8, GREEN), (65, GOLD), (90, RED)):
            ns = panel_ns(week(pct))
            im = ns["tray_image"](ns["tray_key"](True))
            self.assertEqual(self.px(im, 8, 1)[:3], colour, pct)
            alone = panel_ns(limits(pct))
            self.assertEqual(list(im.getdata()), list(alone["tray_image"](alone["tray_key"](True)).getdata()))
        ns = panel_ns(week(30, ahead=-5))  # past its reset: no figure, the head
        head = panel_ns({})
        self.assertEqual(list(ns["tray_image"](ns["tray_key"](True)).getdata()),
                         list(head["tray_image"](head["tray_key"](True)).getdata()))

    def test_head_fills_the_icon_at_every_tray_size(self):
        """The head with its cap fills the square, no margin (asked 2026-12-06): each tray size (16, 20, 24, 28,
        32 for 100 to 200 %) is the .ico's own, cut from the source, mostly opaque, touching all four edges."""
        from PIL import Image
        ico = Image.open(os.path.join(os.path.dirname(HERE), "mascot", "agent-panel.ico"))
        for n in (16, 20, 24, 28, 32):
            self.assertIn((n, n), ico.ico.sizes())
            im = panel_ns({}, size=n)["logo_image"](n)
            self.assertEqual(im.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox(), (0, 0, n, n), n)
            opaque = sum(1 for p in pixels(im) if p[3] > 200) / float(n * n)
            self.assertGreater(opaque, 0.85, n)

    def test_head_greyed_and_faded_without_a_figure(self):
        ns = panel_ns({})
        awake = ns["tray_image"](ns["tray_key"](True))
        rest = ns["tray_image"](ns["tray_key"](False))
        self.assertTrue(any(p[3] and len(set(p[:3])) > 1 for p in pixels(awake)))  # in colour
        self.assertTrue(all(len(set(p[:3])) == 1 for p in pixels(rest) if p[3]))  # grey
        self.assertLess(max(p[3] for p in pixels(rest)), max(p[3] for p in pixels(awake)))  # faded


class Update(unittest.TestCase):
    """tray_update(): the picture is redrawn only when (size, working or not, theme, percent, reset) changes."""

    def setUp(self):
        self.ns = panel_ns(limits(50))
        self.drawn = []
        image = self.ns["tray_image"]
        self.ns["tray_image"] = lambda k: self.drawn.append(k) or image(k)
        self.icon = types.SimpleNamespace(key=None, icon=None, title=None)
        self.panel = types.SimpleNamespace(icon=self.icon, scanned=True, sessions=[], breath=None, visible=True)

    def update(self, *sessions, scanned=True):
        self.panel.sessions, self.panel.scanned = list(sessions), scanned
        self.ns["tray_update"](self.panel)

    def test_follows_working_and_redraws_only_on_change(self):
        busy = {"status": "busy", "waiting": None, "bg": []}
        bg = {"status": "idle", "waiting": None, "bg": [{"kind": "agent"}]}
        idle = {"status": "idle", "waiting": None, "bg": []}
        self.update(busy, idle)
        self.assertEqual(len(self.drawn), 1)
        self.assertTrue(self.icon.key[1])
        self.assertIn("1 working", self.icon.title)
        self.update(busy, bg)  # two working now: the tooltip alone changes
        self.assertEqual(len(self.drawn), 1)
        self.assertIn("2 working", self.icon.title)
        self.update(busy, bg)  # nothing changed
        self.assertEqual(len(self.drawn), 1)
        self.update(idle, {"status": None, "waiting": None, "bg": []})
        self.assertEqual(len(self.drawn), 2)  # every session stopped: the white tile
        self.assertIs(self.icon.key[1], False)
        self.assertIn("all idle", self.icon.title)
        self.update(busy)
        self.assertEqual(len(self.drawn), 3)
        self.assertTrue(self.icon.key[1])

    def test_unknown_before_the_first_scan(self):
        self.update(scanned=False)
        self.assertIsNone(self.icon.key[1])
        self.assertNotIn("idle", self.icon.title)

    def test_no_icon(self):
        self.panel.icon = None
        self.update()  # no tray (pystray missing): nothing to do, no error


if __name__ == "__main__":
    unittest.main()
