# Tests for a minimised or closed session terminal leaving the Field Agents panel on screen: follow_front() hooks
# EVENT_SYSTEM_MINIMIZESTART and EVENT_OBJECT_DESTROY; on_min() acts only for a session window the panel rides under
# while it shows, on_gone() only for the session window in front; stay_on_screen() waits for the window Windows makes
# the foreground next (none is in front for a moment after a close) and puts the panel over it (surface(), not
# activated), unless the panel itself, another session window or any terminal came forward or the user moved on.
# On a minimise on_min() first holds the band topmost (hold_over()), so that window rises under it, never over it, and
# stay_on_screen() lets it down once that window is on top (let_down()); real windows: tools/minimise-hold-trial.py.
# Windows activates the next window before the minimise event comes, so the hold in on_min() is late: the stand-in
# (StandIn, owned by the panel, the window Windows activates next) holds the band first and only then hands the
# foreground on (hand_on(), next_active()); on_min() then holds nothing more. The stand-in is activated only when the
# window that went was right above the band: hand_on() holds the band whatever that window was (a session's terminal,
# one opened moments ago and not yet known, any other program's), unless another window covered the panel (left
# covered, never brought up). panel.log's minimise line says whether the panel was covered before (on_min(), measured at
# the event: nothing has risen over the band yet) and what held it, read when the line is written (hand_on() may come
# after the event).
# Run: python -I tools/test-minimise.py            (fake user32: no window is touched)
#      python -I tools/test-minimise.py --windows  (also real throwaway windows in processes of their own: a "back"
#                                                   window, a "terminal" over it and a tool-window "panel"; only
#                                                   these are activated, minimised and closed, no key is sent)
# The .pyw is never imported (that would trip its one-instance mutex and raise the running panel): the functions are
# taken from it by ast.
import ast, contextlib, os, subprocess, sys, time, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
WINDOWS = "--windows" in sys.argv
if WINDOWS:
    sys.argv.remove("--windows")

with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())


def take(names, ns, methods=()):
    """The module-level assignments and functions named, and the Panel methods named, run into namespace ns."""
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    # the loop guard passes everything through here (an error the test raises must reach it): test-loop-guard.py
    ns.setdefault("LoopGuard", lambda *a, **k: contextlib.nullcontext())
    ns.setdefault("guarded", lambda guard, fn: fn)
    ns.setdefault("KEPT_PROCS", [])
    return ns


METHODS = ("follow_front", "stay_on_screen", "over", "surface", "beneath", "note_min", "hold_over", "let_down",
           "hand_on", "covered", "desk_under", "desk_check", "desk_seen", "desk_look", "arm_desktop")
ns = take({"LIFT_AGAIN", "MIN_FRONT_WAIT", "MIN_NOTE_WAIT", "RISE_WAIT", "TERMINAL_CLASSES", "terminal_window",
           "next_active", "class_of", "desk_state", "desk_keys", "DESKTOP_CLASSES", "DESK_FRONT", "DESK_WAIT",
           "DESK_LOOKS", "SHOW_DESKTOP_BUTTON"}, {}, METHODS)

TERM, TERM2, BACK, OTHER, PANEL, STAND = 10, 11, 20, 21, 40, 41
APART = set()  # windows whose frame does not reach the band; every other one overlaps it
ns.update(window_rect=lambda h: (0, 0, 100, 100), region_box=lambda h: None, cloaked=lambda h: False,
          window_box=lambda h: (500, 0, 600, 100) if h in APART else (0, 0, 100, 100))
NEW = 12  # a session terminal opened moments ago: Windows Terminal, not yet in wins (the live pass finds it later)
SHELL = 22  # a Windows Terminal window holding no listed session (a plain shell tab)
CLASSES = {TERM: "CASCADIA_HOSTING_WINDOW_CLASS", TERM2: "CASCADIA_HOSTING_WINDOW_CLASS", NEW: "CASCADIA_HOSTING_WINDOW_CLASS",
           SHELL: "CASCADIA_HOSTING_WINDOW_CLASS", BACK: "Chrome_WidgetWin_1", OTHER: "Notepad"}


class User32:
    """A fake user32: a z-order (top first), the foreground and its changes over time; calls recorded."""

    def __init__(self, z, fg, later=(), rise=False, iconic=()):
        self.z, self.fg, self.later, self.calls = list(z), fg, list(later), []
        self.rise, self.iconic, self.topmost = rise, set(iconic), set()

    def GetForegroundWindow(self):
        if self.later and self.later[0][0] <= len([c for c in self.calls if c[0] == "fg?"]):
            self.fg = self.later.pop(0)[1]
            if self.rise and self.fg:  # Windows raises the new foreground over every ordinary window, not a topmost one
                self.z.remove(self.fg)
                self.z.insert(len([h for h in self.z if h in self.topmost]), self.fg)
                self.calls.append(("raised", self.fg, self.z.index(PANEL) < self.z.index(self.fg)))
        self.calls.append(("fg?",))
        return self.fg

    def IsIconic(self, h):
        return h in self.iconic

    def GetTopWindow(self, h):  # desk_state(): no desktop window in these z-orders, so Show Desktop is never seen
        return self.z[0] if self.z else 0

    def GetAsyncKeyState(self, vk):  # desk_keys(): no key held
        return 0

    def GetWindowLongW(self, h, i):
        return 0x8 if h in self.topmost else 0

    def GetWindow(self, h, cmd):
        i = self.z.index(h) + (1 if cmd == 2 else -1)  # GW_HWNDNEXT, GW_HWNDPREV
        return self.z[i] if cmd in (2, 3) and 0 <= i < len(self.z) else 0

    def IsWindowVisible(self, h):
        return True

    def GetClassNameW(self, h, buf, n):
        buf.value = CLASSES.get(h, "")
        return len(buf.value)

    def SetWindowPos(self, h, after, *a):
        self.calls.append(("SetWindowPos", h, after))
        if after == -1:  # HWND_TOPMOST
            self.z.remove(h)
            self.z.insert(0, h)
            self.topmost.add(h)
        elif after == -2:  # HWND_NOTOPMOST: on top of the ordinary windows
            if h in self.topmost:
                self.topmost.discard(h)
                self.z.remove(h)
                self.z.insert(len([w for w in self.z if w in self.topmost]), h)
        else:  # right below that window, no longer topmost
            self.topmost.discard(h)
            self.z.remove(h)
            self.z.insert(self.z.index(after) + 1, h)

    def top(self):
        """top_window(): the first ordinary window, not this process's, not minimised."""
        return next((h for h in self.z if h != PANEL and h not in self.iconic and h not in self.topmost), None)


def panel(u, **kw):
    p = types.SimpleNamespace(hwnd=PANEL, visible=True, dragging=False, wins={1: TERM, 2: TERM2}, to_hide={},
                              desk_armed=None, desk_queued=False, desk_mins=0, desk_looking=True, desk_again=False,
                              events=__import__("queue").Queue())  # desk_looking: no look thread starts
    p.__dict__.update(kw)
    p.minimised = lambda h: p.to_hide.__setitem__(h, 0)  # Panel.minimised(): hide_off_taskbar() watches it
    for m in METHODS:
        setattr(p, m, types.MethodType(ns[m], p))
    return p


def fake(u):
    import ctypes
    ns.update(user32=u, own=lambda h: h == PANEL, ctypes=ctypes, top_window=u.top,
              time=types.SimpleNamespace(time=time.time, sleep=lambda s: None))


class StayOnScreen(unittest.TestCase):
    def raised(self, u):
        return [c for c in u.calls if c[0] == "SetWindowPos"]

    def test_next_window_raised_over_the_panel_gets_the_panel_over_it(self):
        u = User32([BACK, TERM, PANEL, OTHER], fg=BACK)
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [("SetWindowPos", PANEL, -1), ("SetWindowPos", PANEL, -2)])
        self.assertEqual(u.z[0], PANEL)

    def test_waits_for_the_terminal_to_hand_the_foreground_on(self):
        u = User32([TERM, PANEL, BACK], fg=TERM, later=[(3, BACK)])
        fake(u)
        p = panel(u)

        def gw(_u=u):
            n = len([c for c in _u.calls if c[0] == "fg?"])
            if n == 3:
                _u.z = [BACK, TERM, PANEL]  # Windows raises the next window as it takes the foreground
            return User32.GetForegroundWindow(_u)
        u.GetForegroundWindow = gw
        p.stay_on_screen(TERM)
        self.assertEqual(u.z[0], PANEL)

    def test_panel_already_over_it_is_left_alone(self):
        u = User32([PANEL, BACK, TERM], fg=BACK)
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_another_session_window_in_front_is_left_to_lift(self):
        u = User32([TERM2, TERM, PANEL], fg=TERM2)
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_terminal_holding_no_session_in_front_is_not_covered(self):
        u = User32([SHELL, TERM, PANEL, BACK], fg=SHELL)  # Windows raised the next window, a plain shell's terminal
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_panel_in_front_does_nothing(self):
        u = User32([PANEL, TERM, BACK], fg=PANEL)  # the second card click minimised it from the panel
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_user_moved_on_stops(self):
        u = User32([BACK, TERM, PANEL, OTHER], fg=BACK, later=[(2, OTHER)])
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_hidden_panel_stays_hidden(self):
        u = User32([BACK, TERM, PANEL], fg=BACK)
        fake(u)
        panel(u, visible=False).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [])

    def test_no_window_in_front_for_a_moment_after_a_close(self):
        u = User32([BACK, PANEL, OTHER], fg=None, later=[(3, BACK)])  # the terminal is gone; then back takes over
        fake(u)
        panel(u).stay_on_screen(TERM)
        self.assertEqual(self.raised(u), [("SetWindowPos", PANEL, -1), ("SetWindowPos", PANEL, -2)])
        self.assertEqual(u.z[0], PANEL)


class HeldOver(unittest.TestCase):
    """The band made topmost at the minimise (hold_over()) and let down once the next window has risen (let_down()):
    Windows' raise of the next window never puts it over the band."""

    def run_min(self, z, fg_next, **kw):
        u = User32(z, fg=TERM, later=[(2, fg_next)], rise=True, iconic={TERM})
        fake(u)
        p = panel(u, **kw)
        p.hold_over()
        p.stay_on_screen(TERM, True)
        return u

    def test_next_window_rises_under_the_band_and_the_band_stays_over_it(self):
        u = self.run_min([TERM, PANEL, BACK, OTHER], BACK)
        self.assertIn(("raised", BACK, True), u.calls)  # the band above it at the raise
        self.assertEqual(u.z[:2], [PANEL, BACK])
        self.assertEqual(u.topmost, set())  # let down: no longer topmost
        self.assertEqual([c for c in u.calls if c[0] == "SetWindowPos"],
                         [("SetWindowPos", PANEL, -1), ("SetWindowPos", PANEL, -2), ("SetWindowPos", PANEL, -1),
                          ("SetWindowPos", PANEL, -2)])

    def test_next_window_already_on_top_rises_later_under_the_band(self):
        # right under the band already, it is the top ordinary window before its raise: let down then, the band went
        # behind it at the raise (tools/minimise-band-trial.py, 2026-12-28: 100 to 200 ms)
        u = User32([TERM, PANEL, BACK, OTHER], fg=BACK, iconic={TERM})
        fake(u)
        get, seen = u.GetForegroundWindow, []

        def gw():
            if len([c for c in u.calls if c[0] == "fg?"]) == 5:  # its own thread raises it a moment later
                u.z.remove(BACK)
                u.z.insert(len([h for h in u.z if h in u.topmost]), BACK)
                seen.append(u.z.index(PANEL) < u.z.index(BACK))
            return get()
        u.GetForegroundWindow = gw
        p = panel(u)
        p.hold_over()
        p.stay_on_screen(TERM, True)
        self.assertEqual(seen, [True])  # the band over it at the raise
        self.assertEqual(u.z[:2], [PANEL, BACK])
        self.assertEqual(u.topmost, set())

    def test_next_window_a_session_terminal_gets_the_band_right_under_it(self):
        u = self.run_min([TERM, PANEL, TERM2, BACK], TERM2)
        self.assertEqual(u.z[:2], [TERM2, PANEL])
        self.assertEqual(u.topmost, set())
        # NOTOPMOST first: put under a window while topmost, the windows the panel owns would stay topmost
        self.assertEqual([c for c in u.calls if c[0] == "SetWindowPos"][-2:],
                         [("SetWindowPos", PANEL, -2), ("SetWindowPos", PANEL, TERM2)])

    def test_next_window_a_plain_terminal_is_not_covered(self):
        u = self.run_min([TERM, PANEL, BACK, SHELL], SHELL)
        self.assertEqual(u.z[:2], [SHELL, PANEL])
        self.assertEqual(u.topmost, set())

    def test_panel_in_front_next_lets_it_down_over_the_rest(self):
        u = self.run_min([TERM, PANEL, BACK], PANEL)
        self.assertEqual(u.z[0], PANEL)
        self.assertEqual(u.topmost, set())

    def test_nothing_in_front_lets_it_down_in_time(self):
        u = User32([TERM, PANEL, BACK], fg=None, iconic={TERM})
        fake(u)
        p = panel(u)
        p.hold_over()
        p.stay_on_screen(TERM, True)
        self.assertEqual(u.topmost, set())
        self.assertEqual(u.z[0], PANEL)

    def test_window_that_never_rises_lets_it_down_after_the_wait(self):
        u = User32([TERM, PANEL, OTHER, BACK], fg=TERM, later=[(2, BACK)], iconic={TERM})  # BACK stays under OTHER
        fake(u)
        p = panel(u)
        p.hold_over()
        t = time.time()
        p.stay_on_screen(TERM, True)
        self.assertGreaterEqual(time.time() - t, ns["RISE_WAIT"] - 0.05)
        self.assertEqual(u.topmost, set())

    def test_an_error_still_lets_it_down(self):
        u = User32([TERM, PANEL, BACK], fg=TERM, later=[(2, BACK)], rise=True, iconic={TERM})
        fake(u)
        ns["top_window"] = lambda: 1 / 0
        p = panel(u)
        p.hold_over()
        with self.assertRaises(ZeroDivisionError):
            p.stay_on_screen(TERM, True)
        self.assertEqual(u.topmost, set())


class Hook(unittest.TestCase):
    def setUp(self):
        self.hooks, self.started = {}, []
        u = User32([BACK, TERM, PANEL, OTHER], fg=BACK)
        u.UnhookWinEvent = lambda h: None
        ns.update(user32=u, own=lambda h: h == PANEL, WINEVENTPROC=lambda f: f, top_window=u.top,
                  threading=types.SimpleNamespace(Thread=lambda target, args, daemon: types.SimpleNamespace(
                      start=lambda: self.started.append((target.__name__, args)))),
                  SetWinEventHook=self.hook,
                  ctypes=types.SimpleNamespace(byref=lambda x: x,
                                               create_unicode_buffer=__import__("ctypes").create_unicode_buffer),
                  wt=types.SimpleNamespace(MSG=lambda: None), time=__import__("time"))
        ns["user32"].GetMessageW = lambda *a: 0
        self.u = u

    def hook(self, lo, hi, mod, proc, *a):
        self.hooks[lo] = proc
        return 1

    def run_hook(self, **kw):
        p = panel(self.u, **kw)
        ns["follow_front"](p)
        return p

    def test_minimise_hook_registered(self):
        self.run_hook()
        self.assertIn(0x16, self.hooks)

    def test_session_window_the_panel_rides_under(self):
        self.run_hook()
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM, True))])
        # the band is made topmost in the hook itself, before Windows raises the next window
        # surface() then TOPMOST: TOPMOST alone leaves a panel under another program's window where it is
        self.assertEqual([c for c in self.u.calls if c[0] == "SetWindowPos"],
                         [("SetWindowPos", PANEL, -1), ("SetWindowPos", PANEL, -2), ("SetWindowPos", PANEL, -1)])

    def test_no_hold_while_dragged(self):
        self.run_hook(dragging=True)
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])
        self.assertEqual([c for c in self.u.calls if c[0] == "SetWindowPos"], [])

    def test_close_holds_nothing(self):
        p = self.run_hook()
        p.front = TERM
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual([c for c in self.u.calls if c[0] == "SetWindowPos"], [])

    def test_window_not_a_session_ignored(self):
        self.u.z = [BACK, OTHER, PANEL]
        p = self.run_hook()
        self.hooks[0x16](None, 0x16, OTHER, 0, 0, 0, 0)
        self.assertEqual(self.started, [])
        self.assertEqual(p.to_hide, {})  # never taken off the taskbar: no card brings it back

    def test_every_session_window_minimised_is_watched(self):
        # however it is minimised, panel under it or not, shown or hidden: hide_off_taskbar() looks at it
        for kw, z in (({}, [BACK, TERM, PANEL, OTHER]), ({"visible": False}, [TERM, BACK, PANEL, OTHER])):
            self.u.z = z
            p = self.run_hook(**kw)
            self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
            self.assertEqual(list(p.to_hide), [TERM])

    def test_session_window_the_panel_was_not_under_ignored(self):
        self.u.z = [TERM, BACK, PANEL]  # the panel was covered already: nothing to keep
        self.run_hook()
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_hidden_panel_ignored(self):
        self.run_hook(visible=False)
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_child_object_ignored(self):
        self.run_hook()
        self.hooks[0x16](None, 0x16, TERM, -4, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_close_hook_registered(self):
        self.run_hook()
        self.assertIn(0x8001, self.hooks)

    def test_session_window_in_front_closed(self):
        p = self.run_hook()
        p.front = TERM
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM,))])

    def test_closed_after_the_next_window_took_the_foreground(self):
        p = self.run_hook()
        p.front, p.before = BACK, (TERM, time.time())  # the foreground event came first, as Windows sends them
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM,))])

    def test_closed_long_after_it_left_the_front_ignored(self):
        p = self.run_hook()
        p.front, p.before = BACK, (TERM, time.time() - 5)  # the user moved on to back, then closed it elsewhere
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_closed_session_window_not_in_front_ignored(self):
        p = self.run_hook()
        p.front = BACK  # closed from its taskbar thumbnail while another window was in front: nothing was under it
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_closed_window_not_a_session_ignored(self):
        p = self.run_hook()
        p.front = OTHER
        self.hooks[0x8001](None, 0x8001, OTHER, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_close_with_the_panel_hidden_ignored(self):
        p = self.run_hook(visible=False)
        p.front = TERM
        self.hooks[0x8001](None, 0x8001, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [])

    def test_child_object_destroyed_ignored(self):
        p = self.run_hook()
        p.front = TERM
        self.hooks[0x8001](None, 0x8001, TERM, -4, 0, 0, 0)  # a menu or a child control, not the window
        self.assertEqual(self.started, [])

    # panel.log's line for a terminal in front minimised while the panel shows (note_min()): it changes nothing else
    def test_terminal_in_front_not_yet_a_session_noted_and_nothing_else(self):
        self.u.z = [NEW, PANEL, BACK]
        p = self.run_hook()
        p.front = NEW
        self.hooks[0x16](None, 0x16, NEW, 0, 0, 0, 0)
        self.assertEqual(self.started, [("note_min", (NEW, False, "in-front", "none"))])
        self.assertEqual(p.to_hide, {})

    def test_session_terminal_in_front_noted_beside_stay_on_screen(self):
        self.u.z = [TERM, PANEL, BACK]
        p = self.run_hook()
        p.front = TERM
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM, True)), ("note_min", (TERM, True, "in-front", "hook"))])

    def test_noted_when_the_foreground_event_came_first(self):
        # the recording of 2026-12-12: Windows activated the next window before it reported the minimise, so
        # self.front was that window already and no line was written
        self.u.z = [TERM, PANEL, BACK]
        p = self.run_hook()
        p.front, p.before = BACK, (TERM, time.time())
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM, True)), ("note_min", (TERM, True, "in-front", "hook"))])

    def test_held_by_the_stand_in_holds_nothing_more(self):
        self.u.z = [PANEL, BACK, TERM]  # the band held over the next window already, the terminal minimised
        self.u.topmost = {PANEL}
        p = self.run_hook()
        p.front, p.before, p.handed = BACK, (TERM, time.time()), (TERM, time.time(), True)
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual(self.started, [("note_min", (TERM, True, "in-front", "standin"))])
        self.assertEqual([c for c in self.u.calls if c[0] == "SetWindowPos"], [])
        self.assertEqual(list(p.to_hide), [TERM])  # still watched to go off the taskbar

    def test_noted_covered_when_another_window_covered_the_panel_before(self):
        # Windows activated the window between the terminal and the band: it covered the panel already
        self.u.z = [TERM, BACK, PANEL]
        p = self.run_hook()
        p.front = TERM
        self.hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertEqual([s for s in self.started if s[0] == "note_min"],
                         [("note_min", (TERM, True, "covered", "none"))])

    def test_terminal_tidy_minimised_not_noted(self):
        # tidy() minimises the terminals behind the one in front (SW_SHOWMINNOACTIVE): not the person's minimise
        self.u.z = [TERM, PANEL, BACK, TERM2]
        p = self.run_hook()
        p.front, p.before, p.tidied = TERM, (TERM2, time.time()), ({TERM2}, time.time())
        self.hooks[0x16](None, 0x16, TERM2, 0, 0, 0, 0)
        self.assertEqual([s for s in self.started if s[0] == "note_min"], [])
        self.assertEqual(list(p.to_hide), [TERM2])  # still watched to go off the taskbar

    def test_not_noted_when_not_in_front_hidden_or_not_a_terminal(self):
        for kw, h in (({}, NEW), ({"visible": False}, NEW), ({}, OTHER)):
            self.started.clear()
            self.u.z = [h, PANEL, BACK]
            p = self.run_hook(**kw)
            p.front = BACK if h == NEW and not kw else h
            self.hooks[0x16](None, 0x16, h, 0, 0, 0, 0)
            self.assertEqual(self.started, [], (kw, h))


class NoteMin(unittest.TestCase):
    def line(self, fg, shown=True, covered=False, wins=None, known=False, before="in-front", held="none", **kw):
        lines = []
        u = User32([BACK, PANEL], fg=fg)
        u.IsWindowVisible = lambda h: shown
        fake(u)
        ns.update(append_log=lambda path, *a: lines.append(" ".join(a)), PANEL_LOG="panel.log",
                  class_of=lambda h: CLASSES.get(h, ""))
        p = panel(u, wins=wins if wins is not None else {1: TERM}, **kw)
        p.covered = lambda: covered
        p.note_min(NEW, known, before, held)
        return lines

    def test_covered_by_the_next_window(self):
        self.assertEqual(self.line(BACK, covered=True),
                         ["minimise unknown before:in-front no-session-now front:Chrome_WidgetWin_1 panel:covered "
                          "held:none"])

    def test_found_since_and_kept_in_front(self):
        self.assertEqual(self.line(BACK, wins={1: NEW}, known=True),
                         ["minimise known before:in-front session-now front:Chrome_WidgetWin_1 panel:in-front "
                          "held:none"])

    def test_hidden_panel_and_own_window_in_front(self):
        self.assertEqual(self.line(PANEL, shown=False, before="covered"),
                         ["minimise unknown before:covered no-session-now front:own panel:hidden held:none"])

    def test_held_by_the_stand_in_after_the_minimise_event(self):
        # hand_on() can run after on_min(): what held the band is read when the line is written, not at the event
        self.assertEqual(self.line(BACK, handed=(NEW, time.time(), True)),
                         ["minimise unknown before:in-front no-session-now front:Chrome_WidgetWin_1 panel:in-front "
                          "held:standin"])

    def test_stand_in_that_held_nothing_says_none(self):
        self.assertEqual(self.line(BACK, covered=True, before="covered", handed=(NEW, time.time(), False))[0][-9:],
                         "held:none")


class HandOn(unittest.TestCase):
    """The stand-in activated: the band held before the next window gets the foreground, never after."""

    def setUp(self):
        self.started = []
        u = User32([TERM, STAND, PANEL, OTHER, BACK], fg=STAND, iconic={TERM})
        u.IsWindow = lambda h: h in u.z
        u.IsWindowEnabled = lambda h: True
        u.GetShellWindow = lambda: 99
        u.SetForegroundWindow = lambda h: u.calls.append(("SetForegroundWindow", h, set(u.topmost)))
        self.tool, self.u = set(), u
        get = u.GetWindowLongW
        u.GetWindowLongW = lambda h, i: (0x80 if h in self.tool else 0) | get(h, i)
        ns.update(user32=u, own=lambda h: h in (PANEL, STAND), cloaked=lambda h: False, ctypes=__import__("ctypes"),
                  threading=types.SimpleNamespace(Thread=lambda target, args, daemon: types.SimpleNamespace(
                      start=lambda: self.started.append((target.__name__, args)))),
                  time=__import__("time"))

    def p(self, **kw):
        return panel(self.u, **{"stand": STAND, "front": TERM, **kw})

    def test_session_window_gone_holds_then_hands_on(self):
        p = self.p()
        p.hand_on(TERM)
        calls = [c for c in self.u.calls if c[0] in ("SetWindowPos", "SetForegroundWindow")]
        self.assertEqual(calls, [("SetWindowPos", PANEL, -1), ("SetWindowPos", PANEL, -2), ("SetWindowPos", PANEL, -1),
                                 ("SetForegroundWindow", OTHER, {PANEL})])  # topmost before the foreground moves
        self.assertEqual(self.started, [("stay_on_screen", (TERM, True))])
        self.assertEqual(p.handed[0], TERM)

    def test_skips_what_windows_would_not_activate(self):
        self.tool.add(OTHER)  # a tool window: Windows passes it over, as it does the panel
        self.p().hand_on(TERM)
        self.assertIn(("SetForegroundWindow", BACK, {PANEL}), self.u.calls)

    def test_empty_lparam_takes_the_window_last_in_front(self):
        self.p().hand_on(0)
        self.assertEqual(self.started, [("stay_on_screen", (TERM, True))])

    def test_terminal_not_yet_a_session_gone_holds_too(self):
        # opened moments ago, not in wins until the live pass finds it: the band went with it the first time
        self.u.z = [NEW, STAND, PANEL, OTHER, BACK]
        self.u.iconic = {NEW}
        p = self.p(front=NEW)
        p.hand_on(NEW)
        self.assertEqual([c for c in self.u.calls if c[0] in ("SetWindowPos", "SetForegroundWindow")][-1],
                         ("SetForegroundWindow", OTHER, {PANEL}))
        self.assertEqual(self.started, [("stay_on_screen", (NEW, True))])
        self.assertEqual(p.handed[::2], (NEW, True))

    def test_any_window_right_above_the_band_gone_holds(self):
        self.u.z = [BACK, STAND, PANEL, OTHER]
        self.u.iconic = {BACK}
        self.p(front=BACK).hand_on(BACK)
        self.assertIn(("SetForegroundWindow", OTHER, {PANEL}), self.u.calls)

    def test_panel_covered_before_only_hands_on(self):
        # another window over the panel (above the terminal): the band stays covered, never brought up
        self.u.z = [BACK, TERM, STAND, PANEL, OTHER]
        p = self.p()
        p.hand_on(TERM)
        self.assertEqual([c for c in self.u.calls if c[0] in ("SetWindowPos", "SetForegroundWindow")],
                         [("SetForegroundWindow", OTHER, set())])
        self.assertEqual(self.started, [])
        self.assertEqual(p.handed[::2], (TERM, False))  # on_min() holds nothing either

    def test_window_above_that_does_not_reach_the_band_holds(self):
        APART.add(BACK)
        try:
            self.u.z = [BACK, TERM, STAND, PANEL, OTHER]
            self.p().hand_on(TERM)
            self.assertEqual(self.started, [("stay_on_screen", (TERM, True))])
        finally:
            APART.discard(BACK)

    def test_hidden_or_dragged_panel_only_hands_on(self):
        for kw in ({"visible": False}, {"dragging": True}):
            self.u.calls.clear()
            self.started.clear()
            self.p(**kw).hand_on(TERM)
            self.assertEqual([c[0] for c in self.u.calls if c[0] in ("SetWindowPos", "SetForegroundWindow")],
                             ["SetForegroundWindow"], kw)
            self.assertEqual(self.started, [], kw)

    def test_nothing_below_goes_to_the_desktop(self):
        self.u.z = [TERM, STAND, PANEL]
        self.p().hand_on(TERM)
        self.assertIn(("SetForegroundWindow", 99, {PANEL}), self.u.calls)

    def test_stay_on_screen_waits_past_the_stand_in(self):
        # the stand-in is in front until the next window takes the foreground: let down only once that one has risen
        u = User32([STAND, PANEL, TERM, BACK], fg=STAND, later=[(2, BACK)], rise=True, iconic={TERM})
        fake(u)
        ns["own"] = lambda h: h in (PANEL, STAND)
        p = panel(u, stand=STAND)
        p.hold_over()
        p.stay_on_screen(TERM, True)
        self.assertEqual([c for c in u.calls if c[0] == "raised"], [("raised", BACK, True)])  # rose under the band
        self.assertEqual(u.topmost, set())
        self.assertLess(u.z.index(PANEL), u.z.index(BACK))


WIN = r'''
import ctypes, ctypes.wintypes as wt, sys, threading
u = ctypes.windll.user32; k = ctypes.windll.kernel32
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u.DefWindowProcW.restype = ctypes.c_ssize_t
proc = P(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
class C(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("p", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("i", wt.HINSTANCE),
                ("ic", wt.HICON), ("cu", wt.HANDLE), ("br", wt.HBRUSH), ("m", wt.LPCWSTR), ("n", wt.LPCWSTR)]
c = C(p=proc, i=k.GetModuleHandleW(None), n="ClaudePlusFAMinTest", br=6)
u.RegisterClassW(ctypes.byref(c))
u.CreateWindowExW.restype = wt.HWND
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
u.AllowSetForegroundWindow(0xFFFFFFFF)
ex, style = (0x80 | 0x8000000, 0x80000000) if sys.argv[1] == "panel" else (0, 0x00CF0000)
h = u.CreateWindowExW(ex, "ClaudePlusFAMinTest", "claude-plus-fa minimise test " + sys.argv[1], style | 0x10000000,
                      *map(int, sys.argv[2:6]), None, None, None, None)
if sys.argv[1] != "panel":
    u.SetForegroundWindow(h)
print(h, flush=True)
threading.Thread(target=lambda: (sys.stdin.read(), k.ExitProcess(0)), daemon=True).start()
m = wt.MSG()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
'''


@unittest.skipUnless(WINDOWS, "real windows only with --windows")
class RealWindows(unittest.TestCase):
    """Three processes as on the desktop: a back window (Chrome), a terminal over it, the panel right under the
    terminal. The terminal is minimised as by its caption button; the panel's methods run in this fourth process,
    as the panel is never the process in front."""

    def spawn(self, *a):
        p = subprocess.Popen([sys.executable, "-I", "-c", WIN, *map(str, a)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        self.procs.append(p)
        return int(p.stdout.readline())

    def setUp(self):
        import ctypes, ctypes.wintypes as wt
        self.procs = []
        u = ctypes.windll.user32
        u.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t] + [ctypes.c_int] * 4 + [wt.UINT]
        u.GetWindow.restype = u.GetForegroundWindow.restype = wt.HWND
        self.u = u
        self.back = self.spawn("back", 100, 100, 1200, 700)
        time.sleep(0.4)
        self.panel = self.spawn("panel", 1100, 50, 250, 700)
        self.term = self.spawn("term", 200, 200, 600, 400)
        time.sleep(0.4)
        u.ShowWindow(self.panel, 4)  # SW_SHOWNOACTIVATE
        u.SetWindowPos(self.panel, self.term, 0, 0, 0, 0, 0x13)  # lift(): right under the terminal
        time.sleep(0.2)
        ns.update(user32=u, own=lambda h: h == self.panel, time=time, ctypes=ctypes)

    def tearDown(self):
        for p in self.procs:
            p.stdin.close()
            p.stdout.close()
            p.wait(5)

    def above(self, a, b):
        h = self.u.GetWindow(a, 2)
        while h:
            if h == b:
                return True
            h = self.u.GetWindow(h, 2)
        return False

    def in_front(self):
        if self.u.GetForegroundWindow() != self.term:  # the foreground lock: someone is working in another window
            self.skipTest("Windows did not give the test terminal the foreground")

    def minimise(self):
        self.in_front()
        self.assertTrue(self.above(self.term, self.panel) and self.above(self.panel, self.back))
        self.u.PostMessageW(self.term, 0x0112, 0xF020, 0)  # WM_SYSCOMMAND SC_MINIMIZE, as the caption button

    def test_without_the_fix_the_back_window_covers_the_panel(self):
        self.minimise()
        time.sleep(0.6)
        self.assertEqual(self.u.GetForegroundWindow(), self.back)
        self.assertTrue(self.above(self.back, self.panel))

    def stand_in(self):
        p = types.SimpleNamespace(hwnd=self.panel, visible=True, dragging=False, wins={1: self.term})
        for m in METHODS:
            setattr(p, m, types.MethodType(ns[m], p))
        return p

    def test_panel_stays_over_the_window_that_comes_forward(self):
        p = self.stand_in()
        self.minimise()
        p.stay_on_screen(self.term)
        self.assertTrue(self.u.IsIconic(self.term))
        self.assertEqual(self.u.GetForegroundWindow(), self.back)  # the keyboard went where Windows put it
        self.assertTrue(self.above(self.panel, self.back))

    def close(self):
        """The terminal closed as by its X (WM_CLOSE: DefWindowProc destroys it); its process lives on."""
        self.in_front()
        self.assertTrue(self.above(self.term, self.panel) and self.above(self.panel, self.back))
        self.u.PostMessageW(self.term, 0x0010, 0, 0)

    def test_close_without_the_fix_the_back_window_covers_the_panel(self):
        self.close()
        time.sleep(0.6)
        self.assertFalse(self.u.IsWindow(self.term))
        self.assertEqual(self.u.GetForegroundWindow(), self.back)
        self.assertTrue(self.above(self.back, self.panel))

    def test_close_event_names_the_window(self):
        """Needs no foreground: the destroy event on_gone() hooks arrives, out of context, for the closed window."""
        got = self.watch_close(lambda: self.u.PostMessageW(self.term, 0x0010, 0, 0))
        self.assertEqual(got[:1], [(self.term, 0)])  # OBJID_WINDOW

    def test_close_panel_stays_over_the_window_that_comes_forward(self):
        p = self.stand_in()
        got = self.watch_close(self.close)
        self.assertEqual(got[:1], [(self.term, 0)])
        p.stay_on_screen(self.term)
        self.assertEqual(self.u.GetForegroundWindow(), self.back)  # the keyboard went where Windows put it
        self.assertTrue(self.above(self.panel, self.back))

    def watch_close(self, do):
        """EVENT_OBJECT_DESTROY for the test terminal, hooked as follow_front() hooks it, while do() runs."""
        import ctypes, ctypes.wintypes as wt, threading
        got, ready, tid = [], threading.Event(), []
        proc = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)(
            lambda hook, ev, h, obj, child, th, ms: got.append((h, obj)) if h == self.term else None)

        def watch():  # out of context, on a thread with a message loop, as follow_front() hooks it
            self.u.SetWinEventHook.restype = wt.HANDLE
            self.u.SetWinEventHook(0x8001, 0x8001, None, proc, 0, 0, 0)  # EVENT_OBJECT_DESTROY
            tid.append(ctypes.windll.kernel32.GetCurrentThreadId())
            ready.set()
            m = wt.MSG()
            while self.u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
                self.u.DispatchMessageW(ctypes.byref(m))
        threading.Thread(target=watch, daemon=True).start()
        ready.wait(5)
        try:
            do()
            end = time.time() + 3
            while not got and time.time() < end:
                time.sleep(0.01)
        finally:
            self.u.PostThreadMessageW(tid[0], 0x0012, 0, 0)  # WM_QUIT
        return got


if __name__ == "__main__":
    unittest.main()
