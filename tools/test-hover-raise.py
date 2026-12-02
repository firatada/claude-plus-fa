# Tests for the covered panel coming up while the pointer rests on it (Panel.hover_turn() and its parts): a window
# (a terminal, a browser) over part of the panel; the pointer moving onto the panel's visible part and resting there
# HOVER_WAIT brings the panel up over it without activating it (the foreground never changes), and leaving it for
# HOVER_WAIT puts it back right under that window, unless it was clicked (kept up) or the user went on elsewhere.
# Run: python -I tools/test-hover-raise.py   (fake user32, fake windows and a scripted pointer: no window is touched)
# The .pyw is never imported (that would trip its one-instance mutex and raise the running panel): the functions are
# taken from it by ast.
import ast, ctypes, os, sys, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)


def take(names, ns, methods=()):
    """The module-level assignments and functions named, and the Panel methods named, run into namespace ns."""
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


METHODS = ("hover_turn", "hover_holds", "hover_raise", "hover_back", "above_panel", "covered", "surface",
           "keep_under", "covers", "lift", "beneath", "stay_over")
ns = take({"HOVER_WAIT", "HOVER_EVERY", "LIFT_AGAIN"}, {"ctypes": ctypes}, METHODS)
WAIT = ns["HOVER_WAIT"]

TERM, BROWSER, BACK, TOPAPP, PANEL, STRIP, REPLY, COL = 10, 11, 12, 13, 40, 41, 42, 43
OWN = {PANEL, STRIP, REPLY, COL}
PANEL_RECT = (1640, 0, 1920, 1040)
RECTS = {PANEL: PANEL_RECT, STRIP: (1100, 0, 1640, 120), REPLY: (1100, 120, 1640, 1000), COL: (1360, 300, 1640, 700),
         TERM: (900, 100, 1700, 700),     # over the panel's left 60 px, rows 100 to 700
         BROWSER: (0, 0, 1200, 1040),     # beside it, overlapping nothing of the panel
         BACK: (0, 0, 1920, 1040), TOPAPP: (1600, 900, 1920, 1040)}
ON_PANEL = (1800, 50)     # the panel's own visible part
ON_COVER = (1660, 400)    # inside the panel's rectangle but on the terminal over it
OFF = (500, 500)          # elsewhere


class User32:
    """A fake user32: a z-order (top first), the foreground, which windows are topmost, minimised, hidden or gone;
    SetWindowPos moves the panel and the windows it owns as Windows does (owned ones right above it); topmost (-1)
    then not topmost (-2) puts a window at the top of the ordinary windows."""

    def __init__(self, z, fg=TERM, topmost=(), iconic=(), hidden=(), regions=None):
        self.z, self.fg, self.top = list(z), fg, set(topmost)
        self.iconic, self.hidden, self.gone, self.calls = set(iconic), set(hidden), set(), []

    def GetWindow(self, h, cmd):
        i = self.z.index(h) + (1 if cmd == 2 else -1)  # GW_HWNDNEXT / GW_HWNDPREV
        return self.z[i] if 0 <= i < len(self.z) else 0

    def IsWindow(self, h):
        return h in self.z and h not in self.gone

    def IsWindowVisible(self, h):
        return h not in self.hidden

    def IsIconic(self, h):
        return h in self.iconic

    def GetForegroundWindow(self):
        return self.fg

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))

    def GetWindowLongW(self, h, i):
        return 0x8 if i == -20 and h in self.top else 0

    def SetWindowPos(self, h, after, *a):
        self.calls.append(("SetWindowPos", h, after, a[-1]))
        group = [w for w in (COL, REPLY, STRIP) if w in self.z] + [h] if h == PANEL else [h]
        for w in group:
            self.z.remove(w)
        if after == -1:
            at = 0
            self.top |= set(group)
        elif after == -2:
            self.top -= set(group)
            at = max([i + 1 for i, w in enumerate(self.z) if w in self.top] or [0])
        else:
            at = self.z.index(after) + 1
        self.z[at:at] = group


def panel(u, regions=None, **kw):
    p = types.SimpleNamespace(hwnd=PANEL, visible=True, dragging=False, wins={1: TERM}, used=0.0, hover=None,
                              hover_from=None, hover_pt=None)
    p.__dict__.update(kw)
    for m in METHODS:
        setattr(p, m, types.MethodType(ns[m], p))

    def window_at(pt):
        for h in u.z:  # the first shown window holding the point, top first
            r = RECTS.get(h)
            if r and h not in u.hidden and h not in u.iconic and r[0] <= pt[0] < r[2] and r[1] <= pt[1] < r[3]:
                return h
        return None
    ns.update(user32=u, own=lambda h: h in OWN, cloaked=lambda h: False, window_at=window_at,
              window_rect=lambda h: RECTS.get(h), window_box=lambda h: RECTS.get(h),
              region_box=lambda h: (regions or {}).get(h), time=types.SimpleNamespace(sleep=lambda s: None))
    return p


def walk(p, steps, t=0.0, every=None):
    """The pointer at each point for the given seconds, looked at every HOVER_EVERY as watch_hover() does."""
    every = every or ns["HOVER_EVERY"]
    for pt, secs in steps:
        end = t + secs
        while t < end - 1e-9:
            t = round(t + every, 4)
            p.hover_turn(t, pt)
    return t


def jiggle(pt):
    """A pointer moving a little in place, as a hand resting on a mouse does."""
    return [((pt[0] + i % 2, pt[1]), 0.05) for i in range(12)]


class Raise(unittest.TestCase):
    def setUp(self):
        self.u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=TERM)
        self.p = panel(self.u)

    def above(self, a, b):
        return self.u.z.index(a) < self.u.z.index(b)

    def test_resting_on_a_covered_panel_brings_it_up(self):
        walk(self.p, [(OFF, 0.1)] + [(ON_PANEL, 0.05), ((1801, 50), WAIT + 0.1)])
        self.assertTrue(self.above(PANEL, TERM))
        self.assertTrue(self.above(STRIP, TERM) and self.above(REPLY, TERM))  # the band it owns comes with it
        self.assertEqual(self.p.hover["above"], TERM)

    def test_never_takes_the_foreground(self):
        walk(self.p, [(OFF, 0.1), (ON_PANEL, 0.05), ((1801, 50), WAIT + 0.1), (OFF, WAIT + 0.1)])
        self.assertFalse([c for c in self.u.calls if c[0] == "SetForegroundWindow"])
        flags = [c[3] for c in self.u.calls if c[0] == "SetWindowPos"]
        self.assertTrue(flags and all(f & 0x0010 for f in flags))  # SWP_NOACTIVATE every time
        self.assertEqual(self.u.fg, TERM)

    def test_a_pass_across_does_nothing(self):
        walk(self.p, [(OFF, 0.1), (ON_PANEL, 0.05), ((1801, 50), WAIT - 0.15), (OFF, 0.5)])
        self.assertTrue(self.above(TERM, PANEL))
        self.assertEqual([c for c in self.u.calls if c[0] == "SetWindowPos"], [])

    def test_still_pointer_with_a_window_sliding_off_does_not_count(self):
        # the pointer stands still on the terminal's top edge over the panel; the terminal shrinks from the top, so the
        # panel slides under the pointer, still covered lower down: no raise until the pointer moves
        still = (1660, 50)
        old = RECTS[TERM]
        try:
            RECTS[TERM] = (900, 0, 1700, 700)
            t = walk(self.p, [(still, 0.5)])
            self.assertIsNone(self.p.hover)
            RECTS[TERM] = old
            t = walk(self.p, [(still, 1.0)], t)
            self.assertIsNone(self.p.hover)
            self.assertTrue(self.p.covered())
            walk(self.p, jiggle(still), t)
            self.assertIsNotNone(self.p.hover)
        finally:
            RECTS[TERM] = old

    def test_moving_within_the_panel_counts_as_resting(self):
        walk(self.p, [(OFF, 0.1)] + jiggle(ON_PANEL))
        self.assertIsNotNone(self.p.hover)

    def test_not_covered_does_nothing(self):
        u = User32([BROWSER, REPLY, STRIP, PANEL, TERM, BACK], fg=BROWSER)  # the browser beside it, not over it
        p = panel(u)
        walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
        self.assertIsNone(p.hover)
        self.assertEqual([c for c in u.calls if c[0] == "SetWindowPos"], [])

    def test_a_topmost_window_over_it_does_not_count(self):
        u = User32([TOPAPP, REPLY, STRIP, PANEL, TERM, BACK], topmost={TOPAPP}, fg=TERM)
        p = panel(u)
        walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
        self.assertIsNone(p.hover)

    def test_minimised_or_hidden_windows_above_do_not_count(self):
        for kw in ({"iconic": {TERM}}, {"hidden": {TERM}}):
            u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=BROWSER, **kw)
            p = panel(u)
            walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
            self.assertIsNone(p.hover, kw)

    def test_hidden_or_dragged_panel_does_nothing(self):
        for kw in ({"visible": False}, {"dragging": True}):
            u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=TERM)
            p = panel(u, **kw)
            walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
            self.assertIsNone(p.hover, kw)
            self.assertEqual(u.calls, [])

    def test_top_dock_counts_only_its_region(self):
        # a strip across the top: the window is tall, only its region (the strip) shows; the terminal over the window's
        # lower part covers nothing the user sees
        top = (0, 0, 1920, 486)
        old = RECTS[PANEL]
        try:
            RECTS[PANEL] = top
            u = User32([TERM, REPLY, STRIP, PANEL, BACK], fg=TERM)
            p = panel(u, regions={PANEL: (0, 0, 1920, 46)})
            walk(p, [((50, 10), 0.05)] + jiggle((60, 20)))
            self.assertIsNone(p.hover)
            p = panel(u, regions={PANEL: (0, 0, 1920, 200)})  # a dropdown open under the strip, under the terminal
            walk(p, [((50, 10), 0.05)] + jiggle((60, 20)))
            self.assertIsNotNone(p.hover)
        finally:
            RECTS[PANEL] = old

    def test_decided_once_per_stay(self):
        u = User32([BROWSER, REPLY, STRIP, PANEL, TERM, BACK], fg=BROWSER)
        p = panel(u)
        t = walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
        u.z = [TERM, REPLY, STRIP, PANEL, BROWSER, BACK]  # a terminal comes over it while the pointer stays
        t = walk(p, jiggle(ON_PANEL), t)
        self.assertIsNone(p.hover)
        walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL), t)  # left and came back: decided again
        self.assertIsNotNone(p.hover)


class Back(unittest.TestCase):
    def setUp(self):
        self.u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=TERM)
        self.p = panel(self.u)
        self.before = list(self.u.z)
        self.t = walk(self.p, [(OFF, 0.1)] + jiggle(ON_PANEL))
        self.assertIsNotNone(self.p.hover)

    def test_leaving_puts_it_back_exactly_where_it_was(self):
        walk(self.p, [(ON_COVER, 0.05), (OFF, WAIT + 0.05)], self.t)
        self.assertEqual(self.u.z, self.before)
        self.assertIsNone(self.p.hover)

    def test_not_before_the_wait(self):
        walk(self.p, [(OFF, WAIT - 0.1)], self.t)
        self.assertEqual(self.u.z[0], REPLY)  # still up

    def test_coming_back_in_time_keeps_it_up(self):
        t = walk(self.p, [(OFF, WAIT - 0.1)], self.t)
        t = walk(self.p, [(ON_PANEL, 0.1)], t)
        walk(self.p, [((1802, 60), 1.0)], t)
        self.assertEqual(self.u.z[0], REPLY)

    def test_its_own_windows_count_as_the_panel(self):
        walk(self.p, [((1200, 50), 0.5), ((1200, 500), 0.5)], self.t)  # the strip, then the reply window
        self.assertEqual(self.u.z[0], REPLY)

    def test_a_click_keeps_it_up(self):
        self.p.used = self.t + 0.01  # a click on a card or on the panel (on_front() marks it used)
        walk(self.p, [(OFF, 1.0)], self.t)
        self.assertEqual(self.u.z[0], REPLY)
        self.assertIsNone(self.p.hover)

    def test_another_window_in_front_meanwhile_is_left_alone(self):
        self.u.fg = BROWSER  # the user clicked the browser: Windows put it over everything
        self.u.z.remove(BROWSER)
        self.u.z.insert(0, BROWSER)
        z = list(self.u.z)
        walk(self.p, [(OFF, 1.0)], self.t)
        self.assertEqual(self.u.z, z)

    def test_covering_window_gone_is_left_alone(self):
        for gone in ({"gone": {TERM}}, {"iconic": {TERM}}, {"top": {TERM}}):
            u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=BROWSER)
            p = panel(u)
            t = walk(p, [(OFF, 0.1)] + jiggle(ON_PANEL))
            self.assertIsNotNone(p.hover)
            getattr(u, list(gone)[0]).update(gone[list(gone)[0]])
            n = len(u.calls)
            walk(p, [(OFF, 1.0)], t)
            self.assertEqual(u.calls[n:], [], gone)
            self.assertIsNone(p.hover)

    def test_hidden_while_up_is_dropped(self):
        self.p.visible = False
        walk(self.p, [(OFF, 1.0)], self.t)
        self.assertIsNone(self.p.hover)

    def test_hover_again_after_going_back(self):
        t = walk(self.p, [(OFF, WAIT + 0.1)], self.t)
        self.assertEqual(self.u.z, self.before)
        walk(self.p, jiggle(ON_PANEL), t)
        self.assertEqual(self.u.z[0], REPLY)


class OtherRulesWait(unittest.TestCase):
    """keep_under(), stay_over() and a session window's move would put the panel back under the terminal in front at
    once; they leave it up while the pointer holds it there, and act again once that ends."""

    def setUp(self):
        self.u = User32([TERM, REPLY, STRIP, PANEL, BROWSER, BACK], fg=TERM)
        self.p = panel(self.u)
        self.t = walk(self.p, [(OFF, 0.1)] + jiggle(ON_PANEL))

    def test_keep_under_waits(self):
        self.assertFalse(self.p.keep_under(TERM))
        self.assertEqual(self.u.z[0], REPLY)

    def test_stay_over_waits(self):
        self.p.stay_over(TERM)
        self.assertEqual(self.u.z[0], REPLY)

    def test_keep_under_acts_again_once_used(self):
        self.p.used = self.t + 1  # a click on the reply window, then the terminal comes back in front
        self.assertTrue(self.p.keep_under(TERM))
        self.assertEqual(self.u.z[0], TERM)

    def test_keep_under_acts_again_after_going_back(self):
        walk(self.p, [(OFF, 1.0)], self.t)
        self.assertFalse(self.p.keep_under(TERM))  # already right under it
        self.assertEqual(self.u.z[0], TERM)


class Wiring(unittest.TestCase):
    def test_main_starts_the_watch(self):
        self.assertIn("threading.Thread(target=self.watch_hover, daemon=True).start()", SRC)

    def test_move_hook_waits_too(self):
        on_move = SRC[SRC.index("def on_move("):SRC.index("def on_min(")]
        self.assertIn("self.hover_holds()", on_move)

    def test_delays(self):
        self.assertAlmostEqual(ns["HOVER_WAIT"], 0.3)
        self.assertLessEqual(ns["HOVER_EVERY"], 0.1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
