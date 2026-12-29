"""Show Desktop (Windows 10's button at the taskbar's right end, Win+D, Win+M, the peek click on Windows 11) takes
every Field Agents window away at the first press, and they stay away until the person's own call brings them back
(the tray icon's click, Show or Hide, Ctrl+Alt+C, the desktop icon: show_all()). Windows never minimises them (tool
windows and windows the panel owns): it covers them with the desktop, and before this fix the hold after a minimise
(hold_over(), let_down(), stay_on_screen()'s surface()) put the band over the desktop at the first press, and any
window coming forward later showed them again by themselves (the maintainer, 2026-12-29).

Covered here, on a fake user32 (no window is touched, no key is sent):
  desk_state()     where the desktop stands in the z-order (at rest the bottom window; raised; over the panel);
  desk_keys()      Win+D, Win+M read while a Windows key is down;
  desk_seen()      when it is certain (and when unsure the band stays: a plain click on the desktop, the last window
                   minimised by hand, Explorer in front, a press that brings the other windows back);
  on_min(), hand_on(), let_down(), stay_on_screen(): no hold over a raised desktop, the band taken away instead;
  note_act()       a press noted as it is made (the keys, the Show desktop button under the pointer);
  desk_hide(), show_alert(), show_all(): everything away, the alert kept away, all back with the breath ended;
  tray_tip(), usage_image(glow), breath_image(), TrayBreath: the tray icon's breath and its tooltip.
The shell's own Show Desktop is not pressed here (it needs Explorer on the interactive desktop): the separate-desktop
trial is tools/show-desktop-trial.py, and the maintainer's own press writes "show desktop:" lines to panel.log.

Run: python -I tools/test-show-desktop.py
     SHOW_DESKTOP_ROOT=<folder> python -I tools/test-show-desktop.py   (another copy, e.g. `git archive` of the code
                                                                       before the fix: the guard tests fail there)
The .pyw is never imported (that would trip its one-instance mutex): its functions are taken from it by ast."""
import ast, contextlib, ctypes, os, queue, sys, threading, time, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("SHOW_DESKTOP_ROOT") or os.path.join(HERE, "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())


def take(names, ns, methods=()):
    """The module-level assignments, functions and classes named, and the Panel methods named, run into ns. A name
    the code does not have (the code before the fix) is left out: the test that needs it fails, not the file."""
    def named(t):
        return [e.id for e in t.elts] if isinstance(t, ast.Tuple) else [getattr(t, "id", None)]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(x in names for t in n.targets for x in named(t))]
    keep += [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    ns.setdefault("LoopGuard", lambda *a, **k: contextlib.nullcontext())
    ns.setdefault("guarded", lambda guard, fn: fn)
    return ns


METHODS = ("follow_front", "stay_on_screen", "over", "surface", "beneath", "hold_over", "let_down", "hand_on",
           "covered", "desk_under", "desk_check", "desk_seen", "desk_look", "desk_looks", "arm_desktop", "desk_hide",
           "note_act", "hide_all", "show_all", "show_alert", "tray_update")
NAMES = {"LIFT_AGAIN", "MIN_FRONT_WAIT", "MIN_NOTE_WAIT", "RISE_WAIT", "TERMINAL_CLASSES", "terminal_window",
         "next_active", "class_of", "desk_state", "desk_keys", "DESKTOP_CLASSES", "DESK_FRONT", "DESK_WAIT",
         "DESK_LOOKS", "SHOW_DESKTOP_BUTTON", "kept_view",
         # the tray
         "tray_key", "tray_image", "tray_tip", "breath_image", "usage_image", "resting", "logo_image", "LEVELS", "INK",
         "contrast", "tray_digits", "TRAY_DIGITS", "TASKBAR", "WHITE", "FAINT_BELOW", "five_hour", "five_hour_window",
         "working", "mix", "breath_glow", "BREATH_PERIOD", "BREATH_STEPS", "BREATH_MIX", "BREATH_TINT", "BREATH_VEIL",
         "HIDDEN_TIP", "TrayBreath"}
LOG = []
ns = take(NAMES, {"os": os, "time": time, "json": __import__("json"), "wt": __import__("ctypes.wintypes").wintypes, "KEPT_PROCS": [], "math": __import__("math"), "threading": threading, "ctypes": ctypes,
                  "MASCOT": os.path.join(ROOT, "mascot"), "PANEL_LOG": "panel.log",
                  "append_log": lambda path, *parts: LOG.append(" ".join(parts)),
                  "animations_on": lambda: True}, METHODS)

PROG, WORKER, TERM, TERM2, CHROME, FOLDER, TRAY, BUTTON, PANEL, STAND, ALERT, CLOAKED = (
    1, 2, 10, 11, 20, 21, 30, 31, 40, 41, 42, 50)
CLASSES = {PROG: "Progman", WORKER: "WorkerW", TERM: "CASCADIA_HOSTING_WINDOW_CLASS",
           TERM2: "CASCADIA_HOSTING_WINDOW_CLASS", CHROME: "Chrome_WidgetWin_1", FOLDER: "CabinetWClass",
           TRAY: "Shell_TrayWnd", BUTTON: "TrayShowDesktopButtonWClass", CLOAKED: "ApplicationFrameWindow"}
OWN = {PANEL, STAND, ALERT}


class User32:
    """A fake user32: the z-order (top first), the windows shown, the foreground; the calls that move or activate
    a window recorded. Topmost: in self.topmost, kept above the rest as Windows does."""

    def __init__(self, z, fg=None, hidden=(), topmost=(TRAY,), keys=(), under=None, iconic=()):
        self.z, self.fg, self.hidden, self.topmost = list(z), fg, set(hidden), set(topmost)
        self.keys, self.under, self.iconic, self.calls = set(keys), under, set(iconic), []

    def GetTopWindow(self, h):
        return self.z[0] if self.z else 0

    def GetWindow(self, h, cmd):
        if h not in self.z:
            return 0
        i = self.z.index(h) + (1 if cmd == 2 else -1)  # GW_HWNDNEXT, GW_HWNDPREV
        return self.z[i] if cmd in (2, 3) and 0 <= i < len(self.z) else 0

    def IsWindowVisible(self, h):
        return h in self.z and h not in self.hidden

    def IsWindow(self, h):
        return h in self.z

    def IsIconic(self, h):
        return h in self.iconic

    def IsWindowEnabled(self, h):
        return True

    def GetClassNameW(self, h, buf, n):
        buf.value = CLASSES.get(h, "")
        return len(buf.value)

    def GetWindowLongW(self, h, i):
        return 0x8 if h in self.topmost else 0

    def GetForegroundWindow(self):
        return self.fg

    def SetForegroundWindow(self, h):
        self.calls.append(("SetForegroundWindow", h))
        self.fg = h

    def GetShellWindow(self):
        return PROG

    def GetAsyncKeyState(self, vk):
        return 0x8000 if vk in self.keys else 0

    def GetCursorPos(self, pt):
        pass

    def GetMessageW(self, *a):  # follow_front()'s message loop ends at once
        return 0

    def UnhookWinEvent(self, h):
        pass

    def WindowFromPoint(self, pt):
        return self.under

    def GetAncestor(self, h, how):
        return h

    def ShowWindow(self, h, how):
        self.calls.append(("ShowWindow", h, how))
        if how == 0:
            self.hidden.add(h)
        else:
            self.hidden.discard(h)

    def SetWindowPos(self, h, after, *a):
        self.calls.append(("SetWindowPos", h, after))
        self.z.remove(h)
        if after == -1:  # HWND_TOPMOST
            self.topmost.add(h)
            self.z.insert(0, h)
        elif after == -2:  # HWND_NOTOPMOST: on top of the ordinary windows
            self.topmost.discard(h)
            self.z.insert(len([w for w in self.z if w in self.topmost]), h)
        else:  # right below that window
            self.topmost.discard(h)
            self.z.insert(self.z.index(after) + 1, h)

    def moved(self):
        return [c for c in self.calls if c[0] == "SetWindowPos"]


class Thread:
    """threading.Thread recorded, never started: what a test runs, it runs itself."""
    started = []

    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        Thread.started.append((self.target.__name__, self.args))


def fake(u):
    ns.update(user32=u, own=OWN.__contains__, cloaked=lambda h: h == CLOAKED, top_window=lambda: next(
        (h for h in u.z if h not in OWN and h not in u.topmost and u.IsWindowVisible(h) and h not in u.iconic), None),
        window_rect=lambda h: (0, 0, 100, 100), region_box=lambda h: None, window_box=lambda h: (0, 0, 100, 100),
        threading=types.SimpleNamespace(Thread=Thread, Event=threading.Event, Lock=threading.Lock),
        time=types.SimpleNamespace(time=time.time, sleep=lambda s: None))
    Thread.started = []
    return u


def panel(**kw):
    p = types.SimpleNamespace(hwnd=PANEL, visible=True, dragging=False, wins={1: TERM, 2: TERM2}, stand=STAND,
                              front=TERM, desk_armed=None, desk_queued=False, desk_mins=0, desk_looking=False,
                              desk_again=False, desk_noted=0, desk_rest_said=False, desk_away=None, breath=None,
                              events=queue.Queue(), alert_hwnd=ALERT, alert_ready=True, alert_ids=[], log=[],
                              to_hide={}, view_at=None, view_closed=None, hid_view=None, strip_items=[],
                              icon=None, sessions=[], scanned=True)
    p.__dict__.update(kw)
    for m in METHODS:
        if m in ns:
            setattr(p, m, types.MethodType(ns[m], p))
    p.minimised = lambda h: None
    p.shade = lambda how: p.log.append("shade")
    p.column_off = lambda: p.log.append("column_off")
    p.update_strip = lambda: p.log.append(("strip", p.visible))
    p.push = lambda force=False: p.log.append("push")
    p.place = lambda: p.log.append("place")
    p.raise_panel = lambda: p.log.append("raise")
    p.view_show = lambda at: p.log.append(("view", at))
    p.back_terminal = lambda: None
    p.bubble_wake = threading.Event()
    p.alert = types.SimpleNamespace(hide=lambda: p.log.append("alert hidden"),
                                    evaluate_js=lambda js: p.log.append("alert shown"))
    if "tray_update" not in kw:
        p.tray_update = lambda: p.log.append(("tray", p.visible))
    return p


def events(p):
    out = []
    while not p.events.empty():
        out.append(p.events.get())
    return out


# ---------------------------------------------------------------- where the desktop stands
class DeskState(unittest.TestCase):
    def state(self, z, hidden=(), panel_hwnd=PANEL):
        fake(User32(z, hidden=hidden))
        return ns["desk_state"](panel_hwnd)

    def test_at_rest_the_desktop_is_the_bottom_window(self):
        # measured on this PC, 2026-12-29: Progman the last of 376, a hidden WorkerW right above it
        self.assertEqual(self.state([TRAY, TERM, PANEL, CHROME, WORKER, PROG], hidden={WORKER}), (False, False, PROG))
        self.assertEqual(self.state([TRAY, TERM, PANEL, CHROME, PROG], panel_hwnd=None), (False, False, PROG))

    def test_raised_over_the_windows_and_the_panel(self):
        self.assertEqual(self.state([TRAY, PROG, PANEL, TERM, CHROME]), (True, True, PROG))

    def test_raised_with_the_panel_above_it(self):
        # the band held topmost or let down on top of the ordinary windows: the desktop raised all the same
        self.assertEqual(self.state([TRAY, PANEL, PROG, TERM, CHROME]), (True, False, PROG))

    def test_a_wallpaper_workerw_raised(self):
        self.assertEqual(self.state([TRAY, WORKER, TERM, PANEL, PROG]), (True, True, WORKER))

    def test_cloaked_own_and_hidden_windows_below_it_do_not_raise_it(self):
        self.assertEqual(self.state([TRAY, PANEL, PROG, STAND, CLOAKED, CHROME], hidden={CHROME}), (False, False, PROG))

    def test_a_shown_workerw_right_above_progman_is_still_rest(self):
        self.assertEqual(self.state([TRAY, TERM, PANEL, WORKER, PROG]), (False, False, WORKER))


class Keys(unittest.TestCase):
    def test_win_d_and_win_m(self):
        keys = ns["desk_keys"]
        self.assertEqual(keys(lambda vk: 0x8000 if vk in (0x5B, 0x44) else 0), "win+d")
        self.assertEqual(keys(lambda vk: 0x8000 if vk in (0x5C, 0x4D) else 0), "win+m")

    def test_letters_alone_or_the_windows_key_alone_are_nothing(self):
        keys = ns["desk_keys"]
        self.assertIsNone(keys(lambda vk: 0x8000 if vk == 0x44 else 0))
        self.assertIsNone(keys(lambda vk: 0x8000 if vk == 0x5B else 0))


# ---------------------------------------------------------------- when it is certain, and when unsure
class Seen(unittest.TestCase):
    def test_a_minimise_right_after_a_press_is_show_desktop(self):
        fake(User32([TRAY, PANEL, CHROME, TERM, PROG]))
        p = panel()
        self.assertTrue(p.arm_desktop("button"))
        self.assertEqual(p.desk_seen(minimised=True), "button minimise")

    def test_a_minimise_long_after_a_press_is_not(self):
        fake(User32([TRAY, PANEL, CHROME, TERM, PROG]))
        p = panel()
        p.arm_desktop("win+d", now=time.time() - 5)
        self.assertIsNone(p.desk_seen(minimised=True))

    def test_the_last_window_minimised_by_hand_is_not(self):
        fake(User32([TRAY, PANEL, PROG], iconic={TERM}))
        self.assertIsNone(panel().desk_seen(minimised=True))

    def test_the_desktop_over_the_panel_is_certain_without_a_press(self):
        fake(User32([TRAY, PROG, PANEL, TERM]))
        self.assertEqual(panel().desk_seen(), "desktop over the panel")

    def test_the_desktop_raised_after_a_press_is_certain(self):
        u = fake(User32([TRAY, PANEL, TERM, CHROME, PROG]))
        p = panel()
        p.arm_desktop("button")
        u.z = [TRAY, PANEL, PROG, TERM, CHROME]
        self.assertEqual(p.desk_seen(), "button desktop raised")

    def test_the_press_that_brings_the_windows_back_is_not(self):
        u = fake(User32([TRAY, PANEL, PROG, TERM, CHROME]))  # raised already at the press
        p = panel()
        p.arm_desktop("button")
        self.assertIsNone(p.desk_seen())
        u.z = [TRAY, PANEL, TERM, CHROME, PROG]
        self.assertIsNone(p.desk_seen())

    def test_a_plain_click_on_the_desktop_and_explorer_in_front_are_not(self):
        fake(User32([TRAY, PANEL, FOLDER, TERM, PROG], fg=PROG))
        self.assertIsNone(panel().desk_seen())
        fake(User32([TRAY, FOLDER, PANEL, TERM, PROG], fg=FOLDER))
        self.assertIsNone(panel().desk_seen())

    def test_hidden_or_dragged_panel_is_never_taken(self):
        for kw in ({"visible": False}, {"dragging": True}):
            fake(User32([TRAY, PROG, PANEL, TERM]))
            self.assertIsNone(panel(**kw).desk_seen(), kw)

    def test_a_hidden_panel_is_not_armed(self):
        fake(User32([TRAY, PROG, TERM]))
        p = panel(visible=False)
        self.assertFalse(p.arm_desktop("button"))
        self.assertIsNone(p.desk_armed)

    def test_the_same_press_is_armed_once(self):
        fake(User32([TRAY, PANEL, TERM, PROG]))
        p = panel()
        self.assertTrue(p.arm_desktop("win+d"))
        self.assertFalse(p.arm_desktop("win+d"))
        self.assertEqual([s[0] for s in Thread.started], ["desk_looks"])

    def test_check_queues_one_event(self):
        fake(User32([TRAY, PROG, PANEL, TERM]))
        p = panel()
        self.assertTrue(p.desk_check())
        self.assertTrue(p.desk_check())
        self.assertEqual(events(p), ["desktop:desktop over the panel"])


# ---------------------------------------------------------------- what used to bring the band back over the desktop
class NoHoldOverTheDesktop(unittest.TestCase):
    """The guard tests: each fails on the code before the fix (SHOW_DESKTOP_ROOT=<a copy of it>)."""

    def test_stay_on_screen_never_surfaces_over_the_desktop_in_front(self):
        # the desktop took the foreground: the old loop surfaced the band over it (over(fg) false: it is raised)
        u = fake(User32([TRAY, PROG, PANEL, CHROME], fg=PROG))
        p = panel()
        p.stay_on_screen(TERM)
        self.assertEqual(u.moved(), [])
        self.assertEqual(u.z.index(PROG) < u.z.index(PANEL), True)
        self.assertEqual(events(p), ["desktop:desktop over the panel"])

    def test_let_down_after_the_hold_goes_under_a_raised_desktop(self):
        # hold_over() made the band topmost at the minimise; Show Desktop then raised the desktop over the windows
        u = fake(User32([TRAY, PROG, CHROME, TERM], fg=TRAY))
        u.z.insert(0, PANEL)
        u.topmost.add(PANEL)
        p = panel()
        p.let_down()
        self.assertLess(u.z.index(PROG), u.z.index(PANEL))  # the desktop covers it, as Show Desktop meant
        self.assertEqual(events(p), ["desktop:desktop over the panel"])

    def test_stay_on_screen_with_the_taskbar_in_front_does_not_surface_over_a_raised_desktop(self):
        u = fake(User32([TRAY, PROG, PANEL, CHROME], fg=TRAY))
        u.topmost.discard(TRAY)  # in front as an ordinary window would be: the loop's own case
        p = panel()
        p.stay_on_screen(TERM)
        self.assertLess(u.z.index(PROG), u.z.index(PANEL))

    def test_on_min_after_a_press_holds_nothing_and_takes_the_band_away(self):
        u = fake(User32([TRAY, PANEL, CHROME, PROG], fg=TRAY, iconic={TERM}))
        p = panel()
        hooks = {}
        ns.update(SetWinEventHook=lambda lo, hi, mod, proc, *a: hooks.setdefault(lo, proc) and 1,
                  WINEVENTPROC=lambda f: f)
        p.follow_front()  # its message loop ends at once (GetMessageW 0): the hooks stay for the test to call
        p.arm_desktop("button")
        hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)  # EVENT_SYSTEM_MINIMIZESTART
        self.assertEqual(u.moved(), [])
        self.assertNotIn("stay_on_screen", [s[0] for s in Thread.started])
        self.assertEqual(events(p), ["desktop:button minimise"])

    def test_hand_on_after_a_press_holds_nothing(self):
        u = fake(User32([TERM, STAND, PANEL, CHROME, PROG], fg=STAND, iconic={TERM}))
        p = panel()
        p.arm_desktop("win+d")
        p.hand_on(TERM)
        self.assertEqual(u.moved(), [])
        self.assertEqual(u.calls[-1], ("SetForegroundWindow", PROG))
        self.assertEqual(events(p), ["desktop:win+d minimise"])


class StillHeld(unittest.TestCase):
    """What 2026-12-28 built stays: a single terminal minimised leaves the band where it is."""

    def test_on_min_without_a_press_still_holds(self):
        u = fake(User32([TERM, PANEL, CHROME, PROG], fg=CHROME))
        p = panel()
        hooks = {}
        ns.update(SetWinEventHook=lambda lo, hi, mod, proc, *a: hooks.setdefault(lo, proc) and 1,
                  WINEVENTPROC=lambda f: f)
        p.follow_front()
        hooks[0x16](None, 0x16, TERM, 0, 0, 0, 0)
        self.assertIn(("SetWindowPos", PANEL, -1), u.moved())
        self.assertIn("stay_on_screen", [s[0] for s in Thread.started])
        self.assertEqual(events(p), [])

    def test_hand_on_without_a_press_still_holds(self):
        u = fake(User32([TERM, STAND, PANEL, CHROME, PROG], fg=STAND, iconic={TERM}))
        p = panel()
        p.hand_on(TERM)
        self.assertIn(("SetWindowPos", PANEL, -1), u.moved())
        self.assertEqual(events(p), [])

    def test_let_down_at_rest_is_as_before(self):
        u = fake(User32([PANEL, CHROME, TERM, PROG], fg=CHROME))
        u.topmost.add(PANEL)
        p = panel()
        p.let_down()
        self.assertEqual(u.moved(), [("SetWindowPos", PANEL, -2)])
        self.assertEqual(u.z[:2], [PANEL, CHROME])


class NotedAsMade(unittest.TestCase):
    def keys(self, *down):
        return {k: 0x8000 if k in down else 0 for k in (0x01, 0x02, 0x04, 0x09, 0x12, 0x5B, 0x5C)}

    def test_win_d_held(self):
        fake(User32([TRAY, PANEL, TERM, PROG], keys={0x5B, 0x44}))
        p = panel(acted=0)
        p.note_act(self.keys(0x5B))
        self.assertEqual(p.desk_armed[0], "win+d")

    def test_a_press_on_the_show_desktop_button(self):
        fake(User32([TRAY, PANEL, TERM, PROG], under=BUTTON))
        p = panel(acted=0)
        ns["switch_how"] = lambda keys: "mouse"
        p.note_act(self.keys(0x01))
        self.assertEqual(p.desk_armed[0], "button")

    def test_a_press_anywhere_else_arms_nothing(self):
        fake(User32([TRAY, PANEL, TERM, PROG], under=TRAY))
        p = panel(acted=0)
        ns["switch_how"] = lambda keys: "mouse"
        p.note_act(self.keys(0x01))
        self.assertIsNone(p.desk_armed)


# ---------------------------------------------------------------- away until the person's own call
class AwayAndBack(unittest.TestCase):
    def hidden(self, **kw):
        u = fake(User32([TRAY, PROG, PANEL, ALERT, TERM], fg=TRAY))
        breath = types.SimpleNamespace(on=False, cost="breath on, panel 0.010 % explorer 0.020 % of the PC")
        breath.start = lambda: setattr(breath, "on", True)
        breath.stop = lambda: setattr(breath, "on", False)
        p = panel(breath=breath, **kw)
        LOG.clear()
        p.desk_hide("desktop over the panel")
        return u, p, breath

    def test_everything_goes_the_breath_starts_and_a_line_is_written(self):
        u, p, breath = self.hidden()
        self.assertFalse(p.visible)
        self.assertIn(("ShowWindow", PANEL, 0), u.calls)
        self.assertEqual(p.log[:4], ["shade", "column_off", ("strip", False), ("tray", False)])
        self.assertIn("alert hidden", p.log)
        self.assertTrue(p.bubble_wake.is_set())
        self.assertTrue(breath.on and p.desk_away)
        self.assertTrue(LOG[0].startswith("show desktop: hidden (desktop over the panel) front:Shell_TrayWnd"), LOG)

    def test_an_alert_while_away_stays_away(self):
        u, p, _ = self.hidden(alert_ids=["a"], sessions=[{"id": "a", "title": "t"}])
        p.log.clear()
        p.show_alert()
        self.assertNotIn("alert shown", p.log)

    def test_nothing_happening_brings_it_back(self):
        # a window coming forward, a minimise, the desktop sinking: none of them shows the panel
        u, p, _ = self.hidden()
        u.z = [TRAY, CHROME, FOLDER, TERM, PANEL, ALERT, PROG]  # the desktop back at the bottom, the band hidden
        u.fg = FOLDER
        self.assertIsNone(p.desk_seen())
        p.stay_on_screen(TERM)
        p.let_down()
        self.assertNotIn(("ShowWindow", PANEL, 5), u.calls)
        self.assertFalse(p.visible)

    def test_show_all_brings_it_all_back_and_ends_the_breath(self):
        u, p, breath = self.hidden(alert_ids=["a"], sessions=[{"id": "a", "title": "t"}])
        p.show_alert = lambda knock=False: p.log.append("alert shown")  # its own path: test-dpi.py
        p.log.clear()
        p.show_all(terminal=True)
        self.assertTrue(p.visible)
        self.assertFalse(breath.on)
        self.assertIsNone(p.desk_away)
        self.assertIn(("ShowWindow", PANEL, 5), u.calls)
        self.assertIn("alert shown", p.log)
        self.assertTrue(LOG[-1].startswith("show desktop: shown again"), LOG)

    def test_a_hide_by_the_tray_does_not_breathe(self):
        # point 4: the person hid it themselves (tray, Show or Hide, Ctrl+Alt+C): only the tooltip changes
        fake(User32([TRAY, PANEL, TERM, PROG]))
        breath = types.SimpleNamespace(start=lambda: self.fail("breathed"), stop=lambda: None)
        p = panel(breath=breath)
        p.hide_all()
        self.assertEqual(p.log[-1], ("tray", False))
        self.assertIsNone(p.desk_away)


# ---------------------------------------------------------------- the tray icon
LEVEL_PCTS = (10, 55, 75, 95, 100)


def lum(c):
    v = [x / 255.0 for x in c[:3]]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Tooltip(unittest.TestCase):
    def test_hidden_says_a_click_shows_it_and_keeps_the_figure(self):
        key = (16, True, False, "5h", 42, "18:00")
        tip = ns["tray_tip"](key, 2, hidden=True)
        self.assertEqual(tip, "Field Agents is hidden. Click to show it.\n2 working · 5h 42 %, resets 18:00")
        self.assertEqual(ns["tray_tip"](key, 2), "Field Agents: 2 working · 5h 42 %, resets 18:00")
        self.assertLessEqual(len(tip), 127)  # NOTIFYICONDATA's szTip

    def test_tray_update_follows_visible(self):
        ns.update(read_limits=lambda: {}, tray_size=lambda: 16, light_taskbar=lambda: False)
        icon = types.SimpleNamespace(key=None, icon=None, title=None)
        p = panel(icon=icon, visible=False, tray_update=None)
        p.tray_update = types.MethodType(ns["tray_update"], p)
        p.tray_update()
        self.assertTrue(icon.title.startswith("Field Agents is hidden."))
        p.visible = True
        p.tray_update()
        self.assertTrue(icon.title.startswith("Field Agents"))
        self.assertNotIn("hidden", icon.title)


class Breath(unittest.TestCase):
    def test_glow_eases_in_and_out_with_few_strengths(self):
        g = [ns["breath_glow"](i) for i in range(ns["BREATH_STEPS"])]
        self.assertEqual(g[0], 0)
        self.assertEqual(max(g), 1)
        self.assertEqual(g[1:], g[1:][::-1])
        self.assertLessEqual(len(set(g)), ns["BREATH_STEPS"] // 2 + 1)
        self.assertTrue(2 <= ns["BREATH_PERIOD"] <= 3)  # calm: one breath in 2 to 3 s

    def frames(self, pct, n, rest, light):
        return [ns["usage_image"](pct, n, rest=rest, light=light, glow=g)
                for g in sorted({ns["breath_glow"](i) for i in range(ns["BREATH_STEPS"])})]

    def test_every_frame_the_same_size_shape_and_digits_and_readable(self):
        for n in (16, 20, 24, 32):
            for pct in LEVEL_PCTS:
                for rest in (False, True):
                    for light in (False, True):
                        fr = self.frames(pct, n, rest, light)
                        alpha = fr[0].getchannel("A").tobytes()
                        tiles, inks = [], []
                        for im in fr:
                            self.assertEqual(im.size, (n, n))
                            self.assertEqual(im.getchannel("A").tobytes(), alpha)  # nothing jumps in size
                            tile = im.getpixel((n // 2, 1))  # the tile's top edge, above the digits
                            ink = [im.getpixel((x, y)) for y in range(2, n - 2) for x in range(2, n - 2)
                                   if im.getpixel((x, y))[:3] != tile[:3]]  # inside the border: the digits
                            tiles.append(tile)
                            inks.append(ink)
                        mask = [len(i) for i in inks]
                        self.assertEqual(len(set(mask)), 1, (n, pct, rest, light))  # the digits never move
                        for tile, ink in zip(tiles, inks):
                            self.assertGreaterEqual(ratio(tile, ink[0]), 3.0, (n, pct, rest, light, tile, ink[0]))
                        self.assertNotEqual(tiles[0], tiles[-1], (n, pct, rest, light))  # it does breathe

    def test_the_head_breathes_too(self):
        for busy in (True, False):
            key = (24, busy, False, "5h", None, None)
            a, b = ns["breath_image"](key, 0.0), ns["breath_image"](key, 1.0)
            self.assertEqual(a.size, b.size)
            self.assertEqual(a.getchannel("A").getbbox(), b.getchannel("A").getbbox())  # the same shape and place
            self.assertNotEqual(a.tobytes(), b.tobytes())


class FakeIcon:
    def __init__(self):
        self.key, self.shown, self.made, self.freed = ("k", 1), [], [], []

    def handle_of(self, im):
        self.made.append(im)
        return 1000 + len(self.made)

    def show_handle(self, h):
        self.shown.append(h)

    def free_handle(self, h):
        self.freed.append(h)


class TrayBreathSwaps(unittest.TestCase):
    def breath(self, animate=True):
        ns["threading"] = threading
        icon = FakeIcon()
        b = ns["TrayBreath"](icon, image_of=lambda key, glow: (key, glow), animate=lambda: animate)
        cpu = iter([(1.0, 5.0), (1.012, 5.024)])
        b.cpu = lambda: next(cpu, (1.012, 5.024))  # the processes' CPU time at start() and stop()
        return icon, b

    def test_pictures_are_made_once_per_strength(self):
        icon, b = self.breath()
        b.on = True
        for i in range(3 * ns["BREATH_STEPS"]):
            b.show(ns["breath_glow"](i))
        self.assertEqual(len(icon.made), ns["BREATH_STEPS"] // 2 + 1)
        self.assertEqual(len(icon.shown), 3 * ns["BREATH_STEPS"])

    def test_stop_puts_the_own_picture_back_at_once(self):
        icon, b = self.breath()
        ns["BREATH_PERIOD"], period = 0.2, ns["BREATH_PERIOD"]
        try:
            b.start()
            time.sleep(0.15)
            b.stop()
            shown = len(icon.shown)
            time.sleep(0.1)
        finally:
            ns["BREATH_PERIOD"] = period
        self.assertGreater(shown, 1)
        self.assertIsNone(icon.shown[-1])
        self.assertEqual(len(icon.shown), shown)  # nothing swapped after stop()

    def test_animations_off_one_still_picture(self):
        icon, b = self.breath(animate=False)
        b.start()
        time.sleep(0.05)
        self.assertEqual(icon.made, [(("k", 1), 1.0)])
        icon.key = ("k", 2)
        b.refresh()
        self.assertEqual(icon.made[-1], (("k", 2), 1.0))
        self.assertEqual(icon.freed, [1001])  # the old key's picture freed
        b.stop()
        self.assertEqual(icon.shown[-1], None)

    def test_stop_says_what_it_cost_in_both_processes(self):
        icon, b = self.breath(animate=False)
        b.start()
        b.stop()
        self.assertRegex(b.cost, r"^breath still, panel [\d.]+ % explorer [\d.]+ % of the PC \(whole processes\)$")

    def test_stopped_breath_shows_nothing(self):
        icon, b = self.breath()
        b.show(1.0)
        b.stop()
        self.assertEqual(icon.shown, [])


if __name__ == "__main__":
    unittest.main()
