# Unit tests for the tray click: while the panel shows in front (nothing covers it: band_in_front(), covered() on a fake
# z-order), it hides every window of claude-plus (the panel, the strip, the Reply window, the preview; never a
# terminal); hidden or covered, one click brings the same ones to the front with the last session terminal
# (Panel.tray_click(), toggle(), hide_all(), show_all(), kept_view()); the menu's Show or Hide and
# Ctrl+Alt+C do the same; which terminal is remembered (note_terminal(), at once as a window comes forward:
# follow_front()), which one is picked (last_terminal()), that a click the user moved on from (a card clicked before
# the poll loop took it) is dropped (tray_stale()), that bring_front() restores a minimised window, and what the icon
# and its menu put on the queue (tray()).
# Run: python -I tools/test-tray-front.py
# The .pyw is never imported (that would trip its one-instance mutex and raise the running panel): the functions are
# taken from it by ast and run against fake windows and a fake user32, so no window is raised or focused and no key
# is sent.
import ast, contextlib, os, queue, sys, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")

with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())


def take(names, ns, methods=()):
    """The module-level assignments and functions named, and the Panel methods named, run into namespace ns."""
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef)]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    # the loop guard passes everything through here (an error the test raises must reach it): test-loop-guard.py
    ns.setdefault("LoopGuard", lambda *a, **k: contextlib.nullcontext())
    ns.setdefault("guarded", lambda guard, fn: fn)
    ns.setdefault("KEPT_PROCS", [])
    ns.setdefault("class_of", lambda h: "")  # no window here is the desktop or the taskbar (tools/test-show-desktop.py)
    ns.setdefault("DESK_FRONT", ())
    return ns


class User32:
    """A fake user32: windows that exist, which are minimised, the foreground; every call is recorded."""

    def __init__(self, windows=(), iconic=(), fg=None):
        self.windows, self.iconic, self.fg, self.calls = set(windows), set(iconic), fg, []

    def IsWindow(self, h):
        return h in self.windows

    def IsIconic(self, h):
        return h in self.iconic

    def ShowWindow(self, h, cmd):
        self.calls.append(("ShowWindow", h, cmd))
        if cmd == 9:
            self.iconic.discard(h)

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        self.fg = h

    def GetForegroundWindow(self):
        return self.fg

    def IsWindowVisible(self, h):
        return True

    def SetWindowPos(self, h, after, *a):
        self.calls.append(("SetWindowPos", h, after))


ns = take({"RECENT_TERMINALS", "note_terminal", "last_terminal", "bring_front", "tray_stale", "kept_view",
           "CLOSED_BY_PRESS", "DESK_FRONT", "DESKTOP_CLASSES"}, {}, ("tray_click", "toggle", "band_in_front", "back_terminal", "hide_all", "show_all", "show",
                                     "follow_front", "covered", "band"))
note_terminal, last_terminal, RECENT_TERMINALS = ns["note_terminal"], ns["last_terminal"], ns["RECENT_TERMINALS"]
tray_stale, kept_view = ns["tray_stale"], ns["kept_view"]

TERM, TERM2, TERM3, CHROME, TASKBAR, PANEL = 10, 11, 12, 20, 30, 40
OWN = {PANEL}  # the panel's own windows
ns["own"] = OWN.__contains__
ns["wt_window"] = ns["tidy_window"] = lambda h, *w: False  # on_front()'s tidy of other terminals: test-tidy-terminals.py
SESSIONS = {TERM, TERM2, TERM3}


class Remembered(unittest.TestCase):
    def test_terminal_in_front_goes_first(self):
        r = note_terminal([], TERM, SESSIONS)
        r = note_terminal(r, TERM2, SESSIONS)
        self.assertEqual(r, [TERM2, TERM])

    def test_other_windows_leave_the_list(self):
        r = note_terminal([TERM2, TERM], CHROME, SESSIONS)
        r = note_terminal(r, TASKBAR, SESSIONS)
        r = note_terminal(r, None, SESSIONS)
        self.assertEqual(r, [TERM2, TERM])

    def test_back_to_an_earlier_terminal_moves_it_up_once(self):
        self.assertEqual(note_terminal([TERM2, TERM, TERM3], TERM, SESSIONS), [TERM, TERM2, TERM3])

    def test_kept_short(self):
        wins = set(range(100, 120))
        r = []
        for h in range(100, 120):
            r = note_terminal(r, h, wins)
        self.assertEqual(len(r), RECENT_TERMINALS)
        self.assertEqual(r[0], 119)


class Picked(unittest.TestCase):
    def test_last_foreground_terminal(self):
        self.assertEqual(last_terminal([TERM2, TERM], {TERM, TERM2}.__contains__), TERM2)

    def test_closed_window_takes_the_next_that_exists(self):
        self.assertEqual(last_terminal([TERM2, TERM, TERM3], {TERM3, TERM}.__contains__), TERM)

    def test_minimised_window_still_counts(self):
        u = User32(windows={TERM2, TERM}, iconic={TERM2})
        self.assertEqual(last_terminal([TERM2, TERM], u.IsWindow), TERM2)

    def test_none(self):
        self.assertIsNone(last_terminal([], lambda h: True))
        self.assertIsNone(last_terminal([TERM, TERM2], lambda h: False))


class BringFront(unittest.TestCase):
    """bring_front() with a fake user32: restore only when minimised, then the foreground and the top."""

    def run_on(self, u, h):
        ns["user32"], ns["press"] = u, lambda *k: self.fail("no key may be sent when the foreground is granted")
        return ns["bring_front"](h)

    def test_minimised_is_restored(self):
        u = User32(windows={TERM}, iconic={TERM}, fg=TASKBAR)
        self.assertTrue(self.run_on(u, TERM))
        self.assertEqual(u.calls[0], ("ShowWindow", TERM, 9))  # SW_RESTORE, never maximised
        self.assertIn(("SetForegroundWindow", TERM), u.calls)

    def test_shown_window_is_not_resized(self):
        u = User32(windows={TERM}, fg=TASKBAR)
        self.assertTrue(self.run_on(u, TERM))
        self.assertFalse([c for c in u.calls if c[0] == "ShowWindow"])


class Panel:
    """A stand-in for the panel: what tray_click(), toggle(), hide_all(), show_all() and show() read and call, the
    real ones bound to it. update_strip() closes the preview when the panel hides, as the real one does."""

    def __init__(self, terminals, wins, visible=False, used=0.0, view_at=None, view_closed=None, shots=(), over=()):
        self.terminals, self.wins, self.visible, self.used, self.log = terminals, wins, visible, used, []
        self.hwnd, self.view_at, self.view_closed, self.hid_view = PANEL, view_at, view_closed, None
        self.desk_away, self.breath, self.alert_ids = None, None, []  # Show Desktop: tools/test-show-desktop.py
        self.strip_items = [{"at": a} for a in shots]
        self.over = set(over)  # the windows standing over the panel (covered(): the z-order tests below)
        for m in ("tray_click", "toggle", "band_in_front", "back_terminal", "hide_all", "show_all", "show"):
            setattr(self, m, types.MethodType(ns[m], self))

    def band(self):
        return {PANEL}

    def tray_update(self):  # hide_all() redraws the tray's tooltip (tools/test-show-desktop.py)
        pass

    def desk_look(self):  # follow_front(): the desktop or the taskbar in front (tools/test-show-desktop.py)
        pass

    def covered(self, hwnd=None, but=None):
        return bool(self.over - {but})

    def place(self):
        self.log.append("place")

    def push(self, force=False):  # show_all() hands the page its state before it shows (tools/test-idle-quiet.py)
        pass

    def raise_panel(self):
        self.log.append("raise")

    def shade(self, how):
        self.log.append("shade")

    def column_off(self):
        self.log.append("column_off")

    def update_strip(self):
        self.log.append(("strip", self.visible))
        if not self.visible and self.view_at is not None:
            self.view_closed, self.view_at = (self.view_at, 100.0), None

    def view_show(self, at):
        self.log.append(("view", at))
        self.view_at = at

    def lift(self, h):
        self.log.append(("lift", h))


HIDE = ["shade", "column_off", ("strip", False)]
SHOW = ["place", "raise", ("strip", True)]


class TrayClick(unittest.TestCase):
    def click(self, panel, u, at=100.0, before=TASKBAR):
        ns["user32"] = u
        ns["bring_front"] = lambda h: panel.log.append(("bring_front", h))
        panel.tray_click(at, before)
        return panel.log

    def test_reported_case_showing_panel_hides_although_the_taskbar_is_in_front(self):
        """The click makes the taskbar the window in front, never the panel: the old toggle took that for a covered
        panel and only raised it, so a click on the tray did nothing while the panel showed."""
        p, u = Panel([TERM], {1: TERM}, visible=True), User32(windows={TERM}, fg=TASKBAR)
        self.assertEqual(self.click(p, u), HIDE)
        self.assertFalse(p.visible)
        self.assertEqual(u.calls, [("ShowWindow", PANEL, 0)])  # SW_HIDE on the panel, nothing else: no terminal

    def test_reported_case_covered_panel_comes_to_the_front_in_one_click(self):
        """2026-12-12: after going to the browser, which covers the panel, one click did nothing visible (it hid the
        covered panel) and only the second brought it up. Covered, it comes to the front with the last terminal."""
        p, u = Panel([TERM], {1: TERM}, visible=True, over={CHROME}), User32(windows={TERM}, fg=TASKBAR)
        self.assertEqual(self.click(p, u, before=CHROME), SHOW + [("bring_front", TERM), ("lift", TERM)])
        self.assertTrue(p.visible)
        self.assertNotIn(("ShowWindow", PANEL, 0), u.calls)  # never hidden on the way
        p.over, p.log = set(), []  # now in front: the next click hides
        self.assertEqual(self.click(p, u, at=105.0), HIDE)

    def test_panel_only_under_the_last_terminal_hides(self):
        """The order show_all() makes (the last terminal, then the panel right under it, partly covered by it) is in
        front: the next click hides, it does not bring the same order again."""
        p, u = Panel([TERM], {1: TERM}, visible=True, over={TERM}), User32(windows={TERM}, fg=TASKBAR)
        self.assertEqual(self.click(p, u), HIDE)

    def test_panel_under_an_older_session_terminal_comes_to_the_front(self):
        p, u = Panel([TERM2, TERM], {1: TERM, 2: TERM2}, visible=True, over={TERM}), User32(windows={TERM, TERM2})
        self.assertEqual(self.click(p, u), SHOW + [("bring_front", TERM2), ("lift", TERM2)])

    def test_covered_panel_gets_back_the_preview_the_tray_press_closed(self):
        p = Panel([], {}, visible=True, over={CHROME}, view_closed=(7.0, 99.9), shots=(7.0,))
        self.click(p, User32(fg=TASKBAR))
        self.assertIn(("view", 7.0), p.log)

    def test_hidden_panel_shows_then_the_last_terminal(self):
        p, u = Panel([TERM2, TERM], {1: TERM, 2: TERM2}), User32(windows={TERM, TERM2})
        self.assertEqual(self.click(p, u), SHOW + [("bring_front", TERM2), ("lift", TERM2)])
        self.assertTrue(p.visible)
        self.assertEqual(u.calls, [("ShowWindow", PANEL, 5)])

    def test_hide_then_show_again(self):
        p, u = Panel([TERM], {1: TERM}, visible=True), User32(windows={TERM}, fg=TASKBAR)
        self.click(p, u, at=100.0)
        self.click(p, u, at=105.0)
        self.assertEqual(p.log, HIDE + SHOW + [("bring_front", TERM), ("lift", TERM)])
        self.assertEqual(u.calls, [("ShowWindow", PANEL, 0), ("ShowWindow", PANEL, 5)])

    def test_closed_terminal_skipped(self):
        p = Panel([TERM2, TERM], {1: TERM, 2: TERM2})
        self.assertEqual(self.click(p, User32(windows={TERM})), SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_terminal_whose_session_ended_skipped(self):
        p = Panel([TERM2, TERM], {1: TERM})  # TERM2 still exists, but shows no open session any more
        self.assertEqual(self.click(p, User32(windows={TERM, TERM2})), SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_minimised_terminal_handed_to_bring_front(self):
        p = Panel([TERM], {1: TERM})
        self.assertEqual(self.click(p, User32(windows={TERM}, iconic={TERM})),
                         SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_no_terminal_only_the_windows(self):
        p = Panel([], {})
        self.assertEqual(self.click(p, User32()), SHOW)


class Preview(unittest.TestCase):
    """The preview hidden with the rest and shown again on the same screenshot."""

    def round_trip(self, p, at=100.0):
        ns["user32"], ns["bring_front"] = User32(fg=TASKBAR), lambda h: None
        p.tray_click(at, TASKBAR)
        hidden = p.hid_view
        p.tray_click(at + 5, TASKBAR)
        return hidden, [x for x in p.log if isinstance(x, tuple) and x[0] == "view"]

    def test_open_preview_comes_back(self):
        hidden, shown = self.round_trip(Panel([], {}, visible=True, view_at=7.0, shots=(7.0, 8.0)))
        self.assertEqual((hidden, shown), (7.0, [("view", 7.0)]))

    def test_preview_the_tray_press_closed_comes_back(self):
        p = Panel([], {}, visible=True, view_closed=(7.0, 99.8), shots=(7.0,))  # Outside closed it at the press
        self.assertEqual(self.round_trip(p), (7.0, [("view", 7.0)]))

    def test_preview_closed_long_before_stays_closed(self):
        p = Panel([], {}, visible=True, view_closed=(7.0, 90.0), shots=(7.0,))
        self.assertEqual(self.round_trip(p), (None, []))

    def test_screenshot_gone_meanwhile_is_not_shown(self):
        p = Panel([], {}, visible=True, view_at=7.0, shots=(7.0,))
        ns["user32"], ns["bring_front"] = User32(fg=TASKBAR), lambda h: None
        p.tray_click(100.0, TASKBAR)
        p.strip_items = []  # deleted while hidden
        p.tray_click(105.0, TASKBAR)
        self.assertNotIn(("view", 7.0), p.log)

    def test_kept_view_rule(self):
        self.assertEqual(kept_view(5.0, (7.0, 99.9), 100.0), 5.0)  # the one open now wins
        self.assertEqual(kept_view(None, (7.0, 97.0), 100.0), 7.0)  # CLOSED_BY_PRESS 3 s
        self.assertIsNone(kept_view(None, (7.0, 96.9), 100.0))
        self.assertIsNone(kept_view(None, (7.0, 99.9), None))  # Ctrl+Alt+C closes no preview by a press
        self.assertIsNone(kept_view(None, None, 100.0))


class SameEverywhere(unittest.TestCase):
    """Ctrl+Alt+C (toggle()) and the menu's Show or Hide (toggle(at)) do what the left click does; a second start
    (show()) never hides and brings no terminal."""

    def setUp(self):
        ns["user32"] = self.u = User32(windows={TERM}, fg=CHROME)

    def test_ctrl_alt_c_hides_a_panel_in_front_and_shows_it_with_the_terminal(self):
        p = Panel([TERM], {1: TERM}, visible=True)
        ns["bring_front"] = lambda h: p.log.append(("bring_front", h))
        p.toggle()
        self.assertFalse(p.visible)
        p.toggle()
        self.assertEqual(p.log, HIDE + SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_ctrl_alt_c_and_the_menu_bring_a_covered_panel_to_the_front(self):
        for at in (None, 100.0):
            p = Panel([TERM], {1: TERM}, visible=True, over={CHROME})
            ns["bring_front"] = lambda h: p.log.append(("bring_front", h))
            p.toggle(at)
            self.assertTrue(p.visible)
            self.assertEqual(p.log, SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_hide_button_always_hides(self):
        """The panel's own hide button asks for "hide", not "toggle": a click on a partly covered panel hides it."""
        a = take(set(), {}, ("hide",))
        q = queue.Queue()
        a["hide"](types.SimpleNamespace(_p=types.SimpleNamespace(events=q)))
        self.assertEqual(q.get_nowait(), "hide")

    def test_menu_keeps_the_preview_its_right_press_closed(self):
        p = Panel([], {}, visible=True, view_closed=(7.0, 99.9), shots=(7.0,))
        ns["bring_front"] = lambda h: None
        p.toggle(100.0)  # menu opened at 100.0, picked later: the time of its opening counts
        p.toggle(130.0)
        self.assertIn(("view", 7.0), p.log)

    def test_second_start_shows_without_a_terminal(self):
        p = Panel([TERM], {1: TERM})
        ns["bring_front"] = lambda h: p.log.append(("bring_front", h))
        p.show()
        self.assertEqual(p.log, SHOW)
        p.show()
        self.assertEqual(p.log, SHOW + ["raise"])  # never hides


class ZUser32(User32):
    """A z-order (top first), which windows are topmost, hidden, minimised."""

    def __init__(self, z, topmost=(), hidden=(), **kw):
        super().__init__(windows=set(z), **kw)
        self.z, self.top, self.hidden = list(z), set(topmost), set(hidden)

    def GetWindow(self, h, cmd):
        i = self.z.index(h) + (1 if cmd == 2 else -1)  # GW_HWNDNEXT / GW_HWNDPREV
        return self.z[i] if 0 <= i < len(self.z) else 0

    def IsWindowVisible(self, h):
        return h not in self.hidden

    def GetWindowLongW(self, h, i):
        return 0x8 if i == -20 and h in self.top else 0


STRIP, REPLY, TINY = 41, 42, 50
RECTS = {PANEL: (1640, 0, 1920, 1040), STRIP: (1100, 0, 1640, 120), REPLY: (1100, 120, 1640, 1000),
         TASKBAR: (0, 1040, 1920, 1080), TERM: (900, 100, 1700, 700), TERM2: (0, 0, 1920, 1040),
         CHROME: (0, 0, 1920, 1040), TINY: (1700, 10, 1700, 10)}


class InFront(unittest.TestCase):
    """band_in_front() with the real covered() on a fake z-order: what stands over the panel, the strip and the Reply
    window decides; the window in front does not."""

    def front(self, z, terminals=(TERM,), **kw):
        u = ZUser32(z, **kw)
        ns.update(user32=u, own={PANEL, STRIP, REPLY}.__contains__, cloaked=lambda h: False,
                  window_rect=RECTS.get, window_box=RECTS.get, region_box=lambda h: None)
        p = types.SimpleNamespace(hwnd=PANEL, strip_hwnd=STRIP, reply_hwnd=REPLY, terminals=list(terminals),
                                  wins={1: TERM, 2: TERM2})
        for m in ("band_in_front", "back_terminal", "covered", "band"):
            setattr(p, m, types.MethodType(ns[m], p))
        return p.band_in_front()

    def test_taskbar_in_front_after_the_click_does_not_count(self):
        """The fix of 2a4b4bf stays: the click makes the taskbar (topmost) the window in front."""
        self.assertTrue(self.front([TASKBAR, REPLY, STRIP, PANEL, CHROME], topmost={TASKBAR}, fg=TASKBAR))

    def test_browser_over_the_panel(self):
        self.assertFalse(self.front([TASKBAR, CHROME, REPLY, STRIP, PANEL], topmost={TASKBAR}, fg=TASKBAR))

    def test_browser_over_the_reply_window_only(self):
        r = dict(RECTS)
        RECTS[CHROME] = (0, 0, 1200, 1040)  # over the strip's and the Reply window's left part, not the panel
        try:
            self.assertFalse(self.front([CHROME, REPLY, STRIP, PANEL], fg=CHROME))
            self.assertTrue(self.front([CHROME, REPLY, STRIP, PANEL], hidden={STRIP, REPLY}, fg=CHROME))
        finally:
            RECTS.clear()
            RECTS.update(r)

    def test_last_terminal_over_the_panel_is_the_shown_order(self):
        self.assertTrue(self.front([TASKBAR, TERM, REPLY, STRIP, PANEL, CHROME], topmost={TASKBAR}, fg=TASKBAR))

    def test_another_session_terminal_over_the_panel(self):
        self.assertFalse(self.front([TERM2, REPLY, STRIP, PANEL, TERM], terminals=(TERM,), fg=TERM2))

    def test_minimised_or_hidden_windows_and_windows_of_no_area_do_not_count(self):
        self.assertTrue(self.front([CHROME, TINY, REPLY, STRIP, PANEL], iconic={CHROME}))
        self.assertTrue(self.front([CHROME, REPLY, STRIP, PANEL], hidden={CHROME}))


class Stale(unittest.TestCase):
    """tray_stale(): a tray click the poll loop takes after the user has moved on is dropped."""

    def test_taken_at_once(self):
        self.assertFalse(tray_stale(100.0, 99.0, False, False))

    def test_card_clicked_after_the_tray(self):
        self.assertTrue(tray_stale(100.0, 100.4, False, False))

    def test_panel_in_front_by_the_card_click_before_its_call(self):
        self.assertTrue(tray_stale(100.0, 99.0, True, False))

    def test_panel_in_front_at_the_click_still_toggles(self):
        self.assertFalse(tray_stale(100.0, 99.0, True, True))  # the toggle hides it, as before


class TrayThenCard(unittest.TestCase):
    """The reported sequence: a tray click (panel and terminal TERM come forward), then at once a click on TERM2's
    card. However late the poll loop takes the tray click, TERM2 stays in front."""

    def tray(self, panel, fg, at=100.0, before=CHROME):
        u = User32(windows={TERM, TERM2}, fg=fg)
        ns["user32"] = u
        ns["bring_front"] = lambda h: panel.log.append(("bring_front", h))
        panel.tray_click(at, before)
        return panel.log

    def test_taken_after_the_card_brought_its_terminal(self):
        p = Panel([TERM], {1: TERM, 2: TERM2}, used=100.5)  # the card's click() came after the tray click
        self.assertEqual(self.tray(p, fg=TERM2), [])  # TERM is not raised over TERM2, the panel not toggled

    def test_taken_between_the_card_press_and_its_call(self):
        p = Panel([TERM], {1: TERM, 2: TERM2})  # the press made the panel the foreground, the hook not heard yet
        self.assertEqual(self.tray(p, fg=PANEL), [])  # not hidden under the pointer

    def test_taken_in_time_brings_the_terminal(self):
        p = Panel([TERM], {1: TERM, 2: TERM2}, used=90.0)
        self.assertEqual(self.tray(p, fg=CHROME), SHOW + [("bring_front", TERM), ("lift", TERM)])

    def test_card_click_marks_the_panel_used(self):
        """Panel.click() (and open()) note the time first, so a tray click taken after it is stale."""
        c = take(set(), {"time": types.SimpleNamespace(time=lambda: 100.5)}, ("click", "open"))
        p = types.SimpleNamespace(used=0.0, find=lambda sid: None, unpin=lambda sid: None)
        c["click"](p, "x")
        self.assertEqual(p.used, 100.5)
        p.used = 0.0
        c["open"](p, "x")
        self.assertEqual(p.used, 100.5)
        self.assertTrue(tray_stale(100.0, p.used, False, False))

    def test_card_terminal_is_the_last_at_once(self):
        """follow_front(): a card click brings TERM2 forward; it is first in the list at once, so a tray click
        right after (before the next poll turn) brings TERM2, not TERM."""
        procs = []

        class P:
            visible, dragging, shots, wins, terminals, used = True, False, None, {1: TERM, 2: TERM2}, [TERM], 0.0

            def lift(self, h):
                pass

            def stay_over(self, h):
                pass

        p = P()
        u = User32(windows={TERM, TERM2}, fg=CHROME)
        u.GetWindowThreadProcessId = lambda h, ref: 0
        u.UnhookWinEvent = lambda h: None
        ns.update(user32=u, WINEVENTPROC=lambda f: f, threading=types.SimpleNamespace(
            Thread=lambda target, args, daemon: types.SimpleNamespace(start=lambda: None)),
            SetWinEventHook=lambda *a: procs.append(a[3]) or 0, ctypes=types.SimpleNamespace(byref=lambda x: x),
            wt=types.SimpleNamespace(DWORD=lambda: types.SimpleNamespace(value=0)), time=__import__("time"))
        ns["follow_front"](p)  # the hook is refused (0): it returns without a message loop
        on_front = procs[0]
        on_front(None, 3, PANEL, 0, 0, 0, 0)  # the press on the card: the panel's own window
        self.assertGreater(p.used, 0)
        on_front(None, 3, TERM2, 0, 0, 0, 0)  # the card brought TERM2 forward
        self.assertEqual(p.terminals, [TERM2, TERM])


class CardAfterTray(unittest.TestCase):
    """A tray click brings back the last terminal, then clicks on cards: every click on an open session's card
    brings its window forward or leaves it in front; no click ever minimises it (2026-12-12). Panel.click() and the
    foreground hook (follow_front()) run on a fake user32; focus_session() only records."""

    SID = {TERM: "a", TERM2: "b", TERM3: "c"}

    def setUp(self):
        self.procs, self.raised_by = [], []
        u = User32(windows={TERM, TERM2, TERM3}, fg=CHROME)
        u.GetWindowThreadProcessId = lambda h, ref: 0
        u.UnhookWinEvent = lambda h: None
        self.u, self.top = u, CHROME
        c = take({"note_terminal", "RECENT_TERMINALS"}, {}, ("click", "shared", "follow_front"))
        c.update(user32=u, own=OWN.__contains__, wt_window=lambda h: False, tidy_window=lambda h, w: False, top_window=lambda: self.top, window_title=lambda h: "",
                 folder_exists=lambda s: True, ok=lambda t: t, err=lambda t: ("err", t),
                 focus_session=self.focus, WINEVENTPROC=lambda f: f, SetWinEventHook=lambda *a: self.procs.append(a[3]) or 0,
                 threading=types.SimpleNamespace(Thread=lambda target, args, daemon: types.SimpleNamespace(start=lambda: None)),
                 ctypes=types.SimpleNamespace(byref=lambda x: x),
                 wt=types.SimpleNamespace(DWORD=lambda: types.SimpleNamespace(value=0)), time=__import__("time"))
        sessions = {sid: {"id": sid, "status": "idle", "pid": h, "name": sid} for h, sid in self.SID.items()}
        p = types.SimpleNamespace(visible=True, dragging=False, shots=None, wins={h: h for h in self.SID}, terminals=[],
                                  used=0.0, front=CHROME, returns={})
        p.find = sessions.get
        p.unpin = lambda sid: None  # a new session's pin: tools/test-new-session.py
        p.window_for = lambda s: s["pid"]
        p.other_names = lambda s: set()
        p.lift = p.stay_over = lambda h: None
        for m in ("click", "shared", "follow_front"):
            setattr(p, m, types.MethodType(c[m], p))
        p.follow_front()  # the hook is refused (0): it returns without a message loop
        self.p, self.on_front = p, self.procs[0]

    def focus(self, s, others=()):
        self.raised_by.append(s["pid"])
        self.come_forward(s["pid"])
        return True

    def come_forward(self, h):
        """Window h becomes the foreground and the top window, and the hook hears of it."""
        self.u.fg = h
        if h not in OWN:
            self.top = h
        self.on_front(None, 3, h, 0, 0, 0, 0)

    def card(self, h):
        """A click on the card of the session in window h: the press makes the panel the foreground first."""
        self.come_forward(PANEL)
        return self.p.click(self.SID[h])

    def minimised(self):
        return [c[1] for c in self.u.calls if c[0] == "ShowWindow" and c[2] == 6]

    def test_card_of_the_terminal_the_tray_brought_keeps_it_in_front(self):
        self.come_forward(TERM)    # the tray click's bring_front()
        self.card(TERM)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.raised_by, [TERM])
        self.assertEqual(self.u.fg, TERM)

    def test_second_and_third_click_on_that_card_keep_it_in_front(self):
        self.come_forward(TERM)
        self.card(TERM)
        self.card(TERM)
        self.card(TERM)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.raised_by, [TERM, TERM, TERM])
        self.assertEqual(self.u.fg, TERM)

    def test_click_after_its_own_minimise_brings_it_back(self):
        self.card(TERM)
        self.u.iconic.add(TERM)    # minimised by its caption button
        self.come_forward(CHROME)  # Windows hands the foreground on
        self.top = CHROME
        self.card(TERM)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.raised_by, [TERM, TERM])

    def test_terminal_windows_activated_after_a_minimise_then_the_tray_then_its_card(self):
        self.come_forward(TERM2)   # Windows made TERM2 the foreground when TERM was minimised
        self.come_forward(CHROME)  # the user went to the browser
        self.come_forward(TERM2)   # the tray brought TERM2 back as the last terminal
        self.card(TERM2)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.u.fg, TERM2)

    def test_tray_terminal_then_another_card_brings_that_one(self):
        self.come_forward(TERM)
        self.card(TERM2)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.raised_by, [TERM2])
        self.assertEqual(self.u.fg, TERM2)

    def test_raised_by_its_card_then_another_window_then_back_is_a_first_click(self):
        self.card(TERM)
        self.come_forward(CHROME)
        self.come_forward(TERM)    # back by the taskbar
        self.card(TERM)
        self.assertEqual(self.minimised(), [])

    def test_raised_by_another_card_is_a_first_click(self):
        self.card(TERM2)
        self.card(TERM)
        self.card(TERM2)
        self.assertEqual(self.minimised(), [])
        self.assertEqual(self.raised_by, [TERM2, TERM, TERM2])

    def test_covered_window_is_raised_not_minimised(self):
        self.card(TERM)
        self.top = CHROME          # another window covers it, the foreground unchanged
        self.card(TERM)
        self.assertEqual(self.minimised(), [])


class TrayIcon(unittest.TestCase):
    """tray() with a fake pystray: a left click (pystray calls the icon) asks for "tray" with its time and the window
    in front; the menu's Show or Hide for "toggle" with the time the menu opened (its right click)."""

    def test_left_click_and_menu(self):
        class Icon:
            def __init__(self, name, icon, title, menu=None):
                self.menu, self.notified = menu, []

            def _on_notify(self, wparam, lparam):
                self.notified.append(lparam)

            def run_detached(self):
                pass

        class MenuItem:
            def __init__(self, text, action, **kw):
                self.text, self.action = text, action

        fake = types.ModuleType("pystray")
        fake.Icon, fake.MenuItem, fake.Menu = Icon, MenuItem, lambda *items: list(items)
        util = types.ModuleType("pystray._util")
        util.win32 = None
        saved = {k: sys.modules.get(k) for k in ("pystray", "pystray._util")}
        sys.modules["pystray"], sys.modules["pystray._util"] = fake, util
        try:
            t = take({"tray"}, {"tray_key": lambda: 1, "tray_image": lambda k: None, "tray_tip": lambda k: "tip",
                                "user32": User32(fg=CHROME), "time": types.SimpleNamespace(time=lambda: 123.25)})
            events = queue.Queue()
            icon = t["tray"](events, {"dock": "right", "alerts": True, "sound": True})
            icon()
            self.assertEqual(events.get_nowait(), "tray:123.250:%d" % CHROME)  # when, and the window in front then
            icon._on_notify(0, 0x0205)  # WM_RBUTTONUP: the menu opens
            self.assertEqual(icon.notified, [0x0205])  # pystray's own handler still runs
            [show] = [m for m in icon.menu if m.text.startswith("Show or Hide")]
            show.action(icon)
            self.assertEqual(events.get_nowait(), "toggle:123.250")
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v


if __name__ == "__main__":
    unittest.main()
