# Tests for the session terminals the panel takes off the taskbar, and for why a session's window was not found.
#   - off_taskbar(): which minimised session windows go (Windows Terminal's own "minimizeToNotificationArea" decides
#     for its windows; a classic console always);
#   - hide_off_taskbar() and show_terminals() on a fake user32: recorded before hidden, the watchdog started once, the
#     "terminals_off_taskbar" switch, Show All Terminals and the pause after it, the record kept to what is hidden;
#   - agent-panel-terminals.py: its record and restore() on a temp file;
#   - find_window()'s reasons and the card's line (not_found()), on fakes.
# Run: python -I tools/test-terminals-off-taskbar.py [--windows]
#   --windows adds real runs on throwaway classic console windows (conhost.exe, each a sleeping Python), never on
#   anyone else's window: hidden after a minimise, shown again by the watchdog when a stand-in "panel" process is
#   killed (as a crash), brought back by a card, shown by Show All Terminals; find_window() on a console, a process
#   without one, a hidden console and an ended process. The record lives in a temp folder; nothing is left.
# The .pyw is never imported (that would trip its one-instance mutex): the functions are taken from it by ast.
import re
import ast, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
WINDOWS = "--windows" in sys.argv
if WINDOWS:
    sys.argv.remove("--windows")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
spec = importlib.util.spec_from_file_location("agent_panel_terminals", os.path.join(ROOT, "agent-panel-terminals.py"))
TERMS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TERMS)

FUNCS = {"off_taskbar", "not_found", "find_window", "class_of", "window_of", "HIDE_WAIT", "SHOWN_AGAIN", "HIDE_SETTLE",
         "WHY_NOT", "background_job", "attach_pid"}
METHODS = ("minimised", "hide_off_taskbar", "hide_terminal", "set_hidden_terms", "show_terminals")


def take(**extra):
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in FUNCS for t in n.targets)]
    keep += [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in FUNCS]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep.append(ast.ClassDef(name="P", bases=[], keywords=[], decorator_list=[], type_params=[],
                             body=[m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in METHODS]))
    ns = {"ctypes": ctypes, "wt": wt, "time": time, "threading": __import__("threading"), "console_lock":
          __import__("threading").Lock()}
    ns.update(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


class OffTaskbar(unittest.TestCase):
    def test_which_go(self):
        f = take()["off_taskbar"]
        self.assertTrue(f(True, True, False, False))  # a classic console, minimised with its button
        self.assertTrue(f(True, True, True, False))  # Windows Terminal with its setting off
        self.assertFalse(f(True, True, True, True))  # Windows Terminal with it on: its own doing
        self.assertFalse(f(True, False, False, False))  # already without a button
        self.assertFalse(f(False, True, False, False))  # not minimised (restored meanwhile)


class FakeU:
    def __init__(self):
        self.iconic, self.visible, self.alive, self.calls = set(), set(), set(), []

    def IsIconic(self, h):
        return h in self.iconic

    def IsWindowVisible(self, h):
        return h in self.visible

    def IsWindow(self, h):
        return h in self.alive

    def ShowWindowAsync(self, h, cmd):
        self.calls.append(("show", h, cmd))
        if cmd == 0:
            self.visible.discard(h)
        elif cmd == 7:
            self.visible.add(h)


class Hide(unittest.TestCase):
    WT, CON = 10, 20  # a Windows Terminal window and a classic console, both sessions' windows

    def make(self, tray=True, switch=None):
        u = FakeU()
        u.alive = {self.WT, self.CON}
        u.visible = {self.WT, self.CON}
        record = []
        terms = types.SimpleNamespace(owner={self.WT: 1, self.CON: 2}.get,
                                      save=lambda e: (record.append(("save", list(e))), u.calls.append(("save",))),
                                      restore=lambda: record.append(("restore",)))
        started = []
        ns = take(user32=u, wt_window=lambda h: h == self.WT, wt_tray_on=lambda: tray,
                  local=lambda k: switch if k == "terminals_off_taskbar" else None,
                  start_watchdog=lambda: started.append(1) or types.SimpleNamespace(poll=lambda: None))
        p = ns["P"]()
        p.to_hide, p.hidden_terms, p.shown_again, p.watchdog, p.terms, p.hid_at = {}, [], 0.0, None, terms, {}
        menu = []
        p.icon = types.SimpleNamespace(update_menu=lambda: menu.append(1))
        return p, u, record, started, menu, ns

    def minimise(self, u, *hs):
        for h in hs:
            u.iconic.add(h)

    def test_a_classic_console_minimised_leaves_the_taskbar_recorded_first(self):
        p, u, record, started, menu, _ = self.make()
        p.minimised(self.CON)
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        self.assertNotIn(self.CON, u.visible)
        self.assertEqual(u.calls, [("save",), ("show", self.CON, 0)])  # written down before it is hidden
        self.assertEqual(record, [("save", [(self.CON, 2)])])
        self.assertEqual(started, [1])
        self.assertEqual(menu, [1])  # Show All Terminals appears

    def test_windows_terminal_hides_its_own_while_its_setting_is_on(self):
        p, u, record, started, menu, _ = self.make(tray=True)
        p.minimised(self.WT)
        self.minimise(u, self.WT)
        p.hide_off_taskbar()
        self.assertIn(self.WT, u.visible)  # left to Windows Terminal
        self.assertEqual(record, [])
        p, u, record, started, menu, _ = self.make(tray=False)
        p.minimised(self.WT)
        self.minimise(u, self.WT)
        p.hide_off_taskbar()
        self.assertNotIn(self.WT, u.visible)  # setting off: the panel takes it off
        self.assertEqual(record, [("save", [(self.WT, 1)])])

    def test_the_switch_off_leaves_every_terminal_on_the_taskbar(self):
        p, u, record, started, menu, _ = self.make(switch=False)
        p.minimised(self.CON)
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        self.assertIn(self.CON, u.visible)
        self.assertEqual((record, started), ([], []))

    def test_watched_until_minimised_then_given_up(self):
        p, u, record, started, menu, ns = self.make()
        p.minimised(self.CON)
        p.hide_off_taskbar()  # still animating: not minimised yet
        self.assertIn(self.CON, p.to_hide)
        p.to_hide[self.CON] -= ns["HIDE_WAIT"] + 1
        p.hide_off_taskbar()
        self.assertEqual(p.to_hide, {})  # never minimised: forgotten
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        self.assertIn(self.CON, u.visible)  # a later minimise is watched afresh, not this stale one

    def test_one_watchdog_for_many(self):
        p, u, record, started, menu, _ = self.make(tray=False)
        for h in (self.WT, self.CON):
            p.minimised(h)
            self.minimise(u, h)
        p.hide_off_taskbar()
        self.assertEqual(started, [1])
        self.assertEqual(sorted(p.hidden_terms), [(self.WT, 1), (self.CON, 2)])

    def test_a_card_brings_one_back_and_the_record_follows(self):
        p, u, record, started, menu, _ = self.make()
        p.minimised(self.CON)
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        u.visible.add(self.CON)  # bring_front(): restored and shown
        u.iconic.discard(self.CON)
        p.hide_off_taskbar()
        self.assertEqual(p.hidden_terms, [(self.CON, 2)])  # just hidden: hiding is asynchronous, so it still counts
        p.hid_at[self.CON] -= 3
        p.hide_off_taskbar()
        self.assertEqual(p.hidden_terms, [])
        self.assertEqual(record[-1], ("save", []))
        self.assertEqual(menu, [1, 1])  # Show All Terminals appears, then goes

    def test_a_closed_one_leaves_the_record(self):
        p, u, record, started, menu, _ = self.make()
        p.minimised(self.CON)
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        u.alive.discard(self.CON)
        p.hide_off_taskbar()
        self.assertEqual(p.hidden_terms, [])

    def test_show_all_then_no_hiding_for_a_moment(self):
        p, u, record, started, menu, ns = self.make()
        p.minimised(self.CON)
        self.minimise(u, self.CON)
        p.hide_off_taskbar()
        p.show_terminals()
        self.assertEqual(record[-1], ("restore",))
        self.assertEqual(p.hidden_terms, [])
        u.visible.add(self.CON)  # what restore() does: back on the taskbar, still minimised
        p.minimised(self.CON)  # if showing it again reports a minimise, it is not taken off again at once
        p.hide_off_taskbar()
        self.assertIn(self.CON, u.visible)
        self.assertGreater(p.shown_again, time.time() + ns["SHOWN_AGAIN"] - 1)


class Record(unittest.TestCase):
    """agent-panel-terminals.py on a temp record and a fake user32."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-terms-")
        self.path = os.path.join(self.dir, "state", "hidden-terminals.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_save_load_and_nothing_left_when_empty(self):
        TERMS.save([(5, 50), (6, 60)], self.path)
        self.assertEqual(TERMS.load(self.path), [(5, 50), (6, 60)])
        TERMS.save([], self.path)
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(TERMS.load(self.path), [])

    def test_unreadable_is_empty(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertEqual(TERMS.load(self.path), [])

    def test_restore_shows_only_its_own_hidden_windows(self):
        u = FakeU()
        u.alive, u.visible = {5, 6, 7}, {7}
        owners = {5: 50, 6: 99, 7: 70}  # 6's number now belongs to another process's window
        u.GetWindowThreadProcessId = lambda h, ref: setattr(ref._obj, "value", owners.get(h, 0))
        TERMS.save([(5, 50), (6, 60), (7, 70), (8, 80)], self.path)  # 7 shown already, 8 gone
        self.assertEqual(TERMS.restore(self.path, u), 1)
        self.assertEqual(u.calls, [("show", 5, 7)])  # SW_SHOWMINNOACTIVE: back on the taskbar, not activated
        self.assertFalse(os.path.exists(self.path))


class Why(unittest.TestCase):
    """find_window(): the window, or why there is none; not_found(): the card's line."""

    def run_find(self, attach=True, err=0, console=1, root_class="ConsoleWindowClass", visible=True, iconic=False,
                 alive=True, owner=None, table=None):
        k = types.SimpleNamespace(FreeConsole=lambda: 1, AttachConsole=lambda pid: attach,
                                  GetLastError=lambda: err, GetConsoleWindow=lambda: console)
        u = types.SimpleNamespace(GetAncestor=lambda h, f: owner or h, IsWindowVisible=lambda h: visible,
                                  IsIconic=lambda h: iconic,
                                  GetWindowThreadProcessId=lambda h, ref: setattr(ref._obj, "value", 300))
        ns = take(kernel32=k, user32=u, alive=lambda pid: alive, procs=lambda: table or {})
        ns["class_of"] = lambda h: root_class  # after take(): the source's own class_of would replace it
        return ns["find_window"](42), ns["not_found"]

    def test_found(self):
        (h, why), _ = self.run_find()
        self.assertEqual((h, why), (1, None))

    def test_found_minimised_and_hidden_in_the_notification_area(self):
        (h, why), _ = self.run_find(visible=False, iconic=True)
        self.assertEqual((h, why), (1, None))

    def test_reasons(self):
        cases = {"gone": dict(attach=False, alive=False), "admin": dict(attach=False, err=5),
                 "noconsole": dict(attach=False, err=6), "hidden": dict(visible=False)}
        for key, kw in cases.items():
            (h, why), _ = self.run_find(**kw)
            self.assertEqual((h, why[0]), (None, key), key)
        (h, why), _ = self.run_find(console=0)
        self.assertEqual(why[0], "noconsole")

    def test_a_terminal_that_does_not_name_its_window(self):
        (h, why), nf = self.run_find(root_class="PseudoConsoleWindow", table={300: (200, "OpenConsole.exe"),
                                                                                  200: (1, "Code.exe")})
        self.assertEqual((h, why), (None, ("host", "Code.exe")))
        self.assertEqual(nf(why), "Its window was not found: its terminal (Code.exe) does not say which window it is in.")

    def test_a_background_session_is_told_by_its_session_file(self):
        with tempfile.TemporaryDirectory(prefix="claude-plus-test-") as d:
            os.mkdir(os.path.join(d, "sessions"))
            for pid, kind in ((1, "bg"), (2, "interactive")):
                with open(os.path.join(d, "sessions", "%d.json" % pid), "w", encoding="utf-8") as f:
                    json.dump({"pid": pid, "kind": kind, "jobId": "1a2b"}, f)
            job = take(CLAUDE=d, json=json, os=os, re=re)["background_job"]
            self.assertEqual([job(1), job(2), job(3)], ["1a2b", None, None])

    def test_a_background_sessions_window_is_the_attached_terminals(self):
        lines = {7: "claude.exe --session-id 1a2b-0", 8: "claude.exe attach 1a2bf", 9: 'claude.EXE  attach 1a2b'}
        ns = take(re=re, procs=lambda: {p: (1, "claude.exe") for p in lines}, command_line=lines.get)
        self.assertEqual([ns["attach_pid"]("1a2b"), ns["attach_pid"]("ffff")], [9, None])
        ns["window_of"].__globals__.update(find_window=lambda pid: ({9: 77}.get(pid), None),
                                           background_job=lambda pid: "1a2b")
        self.assertEqual(ns["window_of"](7), 77)

    def test_the_lines(self):
        nf = take()["not_found"]
        self.assertEqual(nf(("admin", "")),
                         "Its window was not found: its terminal runs as administrator and Field Agents does not.")
        self.assertEqual(nf(("host", "")), "Its window was not found: its terminal does not say which window it is in.")
        self.assertEqual(nf(None), "Already open, but its window was not found. Look for it on the taskbar.")
        for key in ("gone", "noconsole", "hidden"):
            line = nf((key, ""))
            self.assertTrue(line.startswith("Its window was not found: ") and line.endswith("."), line)
            self.assertLess(len(line), 100)  # one short line under the card


# ---------- real windows ----------
CHILD = "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(600)\n"
u32 = ctypes.WinDLL("user32")
u32.GetForegroundWindow.restype = wt.HWND
k32 = ctypes.WinDLL("kernel32")
k32.GetConsoleWindow.restype = wt.HWND


def wait(test, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return test()


def console(folder, name, show=4):
    """A throwaway classic console window (conhost.exe started directly), a sleeping Python: (window, pid, host)."""
    child = os.path.join(folder, "child.py")
    if not os.path.exists(child):
        with open(child, "w") as f:
            f.write(CHILD)
    pidf = os.path.join(folder, name + ".txt")
    si = subprocess.STARTUPINFO(dwFlags=1, wShowWindow=show)
    host = subprocess.Popen(["conhost.exe", sys.executable, "-I", child, pidf], startupinfo=si)
    def ready():
        try:
            with open(pidf) as f:
                return f.read()
        except OSError:
            return ""
    assert wait(ready, 15), "no console"
    pid = int(ready())
    k32.FreeConsole()
    assert k32.AttachConsole(pid)
    h = k32.GetConsoleWindow()
    k32.FreeConsole()
    return h, pid, host


@unittest.skipUnless(WINDOWS, "throwaway console windows only with --windows")
class RealConsoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="claude-plus-test-terms-")
        cls.record = os.path.join(cls.dir, "hidden-terminals.json")
        cls.made = [console(cls.dir, "a")]
        cls.h, cls.pid, _ = cls.made[0]

    @classmethod
    def tearDownClass(cls):
        for h, pid, host in cls.made:
            u32.ShowWindowAsync(h, 7)
            u32.PostMessageW(h, 0x0010, 0, 0)
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
            host.wait(5)
        time.sleep(0.3)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def panel(self):
        """The panel's methods over the real user32 and the real agent-panel-terminals.py, its record in the temp
        folder; the watchdog watches a stand-in "panel" process the test can kill as a crash."""
        terms = types.SimpleNamespace(owner=TERMS.owner, save=lambda e: TERMS.save(e, self.record),
                                      restore=lambda: TERMS.restore(self.record))
        self.standin = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(600)"],
                                        creationflags=0x08000000)
        self.watchers = []

        def watchdog():
            w = subprocess.Popen([sys.executable, "-I", os.path.join(ROOT, "agent-panel-terminals.py"),
                                  str(self.standin.pid), self.record], creationflags=0x08000000)
            self.watchers.append(w)
            return w
        ns = take(user32=ctypes.windll.user32, wt_window=lambda h: False, wt_tray_on=lambda: True,
                  local=lambda k: None, start_watchdog=watchdog)
        p = ns["P"]()
        p.to_hide, p.hidden_terms, p.shown_again, p.watchdog, p.terms, p.icon = {}, [], 0.0, None, terms, None
        p.hid_at = {}
        return p

    def tearDown(self):
        for w in getattr(self, "watchers", []):
            if w.poll() is None:
                w.kill()
            w.wait(5)
        if getattr(self, "standin", None) and self.standin.poll() is None:
            self.standin.kill()
            self.standin.wait(5)
        TERMS.restore(self.record)  # whatever a failed test left hidden comes back

    def hidden(self):
        return not u32.IsWindowVisible(self.h) and bool(u32.IsIconic(self.h))

    def on_taskbar(self):
        return bool(u32.IsWindowVisible(self.h)) and bool(u32.IsIconic(self.h))

    def hide(self, p):
        u32.ShowWindow(self.h, 7)  # SW_SHOWMINNOACTIVE: minimised, its button kept
        self.assertTrue(wait(self.on_taskbar))
        p.minimised(self.h)
        p.hide_off_taskbar()
        self.assertTrue(wait(self.hidden), "not taken off the taskbar")
        self.assertEqual(TERMS.load(self.record), [(self.h, TERMS.owner(self.h))])

    def test_1_a_crash_brings_it_back_through_the_watchdog(self):
        p = self.panel()
        self.hide(p)
        self.assertEqual(len(self.watchers), 1)
        time.sleep(0.5)
        self.assertTrue(self.hidden())  # stays hidden while the "panel" runs
        self.standin.kill()  # the panel crashes or is killed
        self.assertTrue(wait(self.on_taskbar, 5), "the watchdog did not show it again")
        self.assertTrue(wait(lambda: not os.path.exists(self.record)))
        self.assertTrue(wait(lambda: self.watchers[0].poll() is not None))  # and it ended

    def test_2_its_card_brings_it_back_and_the_record_forgets_it(self):
        p = self.panel()
        self.hide(p)
        u32.ShowWindow(self.h, 9)  # bring_front()'s SW_RESTORE, on a hidden minimised window
        self.assertTrue(wait(lambda: u32.IsWindowVisible(self.h) and not u32.IsIconic(self.h)), "not shown")
        p.hid_at[self.h] -= 3  # past HIDE_SETTLE
        p.hide_off_taskbar()
        self.assertEqual(p.hidden_terms, [])
        self.assertFalse(os.path.exists(self.record))

    def test_3_show_all_terminals(self):
        p = self.panel()
        self.hide(p)
        p.show_terminals()
        self.assertTrue(wait(self.on_taskbar), "not back on the taskbar")
        p.minimised(self.h)
        p.hide_off_taskbar()
        time.sleep(0.3)
        self.assertTrue(self.on_taskbar())  # not taken off again right after
        self.assertFalse(os.path.exists(self.record))

    def test_4_find_window_and_its_reasons(self):
        ns = take(kernel32=ctypes.windll.kernel32, user32=ctypes.windll.user32,
                  alive=lambda pid: subprocess.run(["tasklist", "/FI", "PID eq %d" % pid], capture_output=True,
                                                   text=True).stdout.count(str(pid)) > 0,
                  procs=lambda: {})
        ctypes.windll.kernel32.GetConsoleWindow.restype = wt.HWND
        ctypes.windll.user32.GetAncestor.restype = wt.HWND
        ctypes.windll.user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        fw = ns["find_window"]
        self.assertEqual(fw(self.pid), (self.h, None))
        quiet = subprocess.Popen([sys.executable.replace("python.exe", "pythonw.exe"), "-I", "-c",
                                  "import time; time.sleep(30)"])  # no console at all
        try:
            time.sleep(0.5)
            self.assertEqual(fw(quiet.pid)[1][0], "noconsole")
        finally:
            quiet.kill()
            quiet.wait(5)
        self.assertEqual(fw(quiet.pid)[1][0], "gone")
        h2, pid2, host2 = console(self.dir, "b", show=0)  # SW_HIDE: a console started hidden
        self.made.append((h2, pid2, host2))
        self.assertTrue(wait(lambda: not u32.IsWindowVisible(h2)))
        self.assertEqual(fw(pid2), (None, ("hidden", "")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
