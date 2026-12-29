# A long-lived loop of the panel never dies of one bad turn, and a thread that dies anyway is seen (memory/gotchas.md,
# memory/tests.md). On 2026-12-22 one exception in the poll loop ('tuple' object is not callable) ended it under
# pythonw without a word: no placement, no tab switch, no scan, nothing in any log, for hours.
#   LoopGuard (taken out of agent-panel.pyw by ast, panel.log in a throwaway folder):
#     - a failed turn is written to panel.log with the loop's name and its whole traceback, the loop goes on;
#     - the same site at most once a minute, with the count of those not written; another site at once;
#     - 20 failures in a row: a slower interval, said once; a turn that goes through: said, back to the usual;
#     - SystemExit and KeyboardInterrupt are never kept; a hook's callback (every 0) never waits.
#   Panel.poll(), the real poll loop, on a stand-in panel: one turn raising the 2026-12-22 TypeError, the next turns
#   still run, the traceback in panel.log, the quit still taken. Fails on the old loop (no guard: the error ends it).
#   Watchdog: a thread that dies is said once with its traceback and started again; dying again within a minute it
#   stays down; dying later it is started once more; one that returns is said, never started again.
#   main() starts every long-lived loop through the watchdog, and each of those loops guards its turn.
#   Page Notes' server and the screenshot keeper's worker hand a failure to the guard.
# Run: python -I tools/test-loop-guard.py   (the throwaway folder carries the claude-plus-test- prefix)
import ast, importlib.util, os, queue, shutil, sys, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYW = os.path.join(ROOT, "agent-panel.pyw")
with open(PYW, encoding="utf-8") as f:
    TREE = ast.parse(f.read())
PANEL = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
NAMES = ("LOOP_LOG_EVERY", "LOOP_SLOW_AFTER", "WATCH_EVERY", "RESTART_QUIET", "KEPT_PROCS", "append_log", "LoopGuard",
         "guarded", "Watchdog")


def guard_ns(log_path):
    """The guard's code from agent-panel.pyw, with panel.log at log_path."""
    body = [n for n in TREE.body if (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in NAMES)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets))]
    ns = {"os": os, "sys": sys, "time": time, "threading": threading, "PANEL_LOG": log_path}
    exec(compile(ast.Module(body=body, type_ignores=[]), PYW, "exec"), ns)
    return ns


def method(name):
    return next(m for m in PANEL.body if isinstance(m, ast.FunctionDef) and m.name == name)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-loop-guard-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.log = os.path.join(self.dir, "panel.log")
        self.ns = guard_ns(self.log)

    def text(self):
        if not os.path.exists(self.log):
            return ""
        with open(self.log, encoding="utf-8") as f:
            return f.read()


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def boom():
    raise TypeError("'tuple' object is not callable")


class Guard(Base):
    def run_turns(self, g, outcomes):
        """One `with g:` per outcome: True goes through, False raises at the same line."""
        done = []
        for ok in outcomes:
            with g:
                if not ok:
                    boom()
                done.append(1)
        return len(done)

    def test_a_failed_turn_is_written_whole_and_the_loop_goes_on(self):
        c = Clock()
        g = self.ns["LoopGuard"]("main", 0.2, clock=c, sleep=c.sleep)
        self.assertEqual(self.run_turns(g, [True, False, True, True]), 3)
        t = self.text()
        self.assertIn("loop main failed: TypeError: 'tuple' object is not callable at test-loop-guard.py:", t)
        self.assertIn("in boom; it goes on", t)
        self.assertIn("Traceback (most recent call last):", t)
        self.assertEqual(c.slept, [0.2])  # the usual interval after the failure

    def test_the_same_site_at_most_once_a_minute_with_a_count(self):
        c = Clock()
        g = self.ns["LoopGuard"]("servers", 1, clock=c, sleep=c.sleep)
        self.run_turns(g, [False] * 10)  # 10 s
        self.assertEqual(self.text().count("loop servers failed"), 1)
        c.t += 55
        self.run_turns(g, [False])
        t = self.text()
        self.assertEqual(t.count("loop servers failed"), 2)
        self.assertIn("loop servers failed again: TypeError: 'tuple' object is not callable at test-loop-guard.py:", t)
        self.assertIn("; 9 more since the last line", t)  # the nine after the first, none written
        self.assertEqual(t.count("Traceback"), 1)  # the whole traceback once; the repeats one line each

    def test_another_site_is_written_at_once(self):
        g = self.ns["LoopGuard"]("main", 0, clock=Clock())
        for e in (TypeError("a"), KeyError("b")):
            with g:
                raise e
        t = self.text()
        self.assertIn("TypeError: a", t)
        self.assertIn("KeyError: 'b'", t)

    def test_twenty_in_a_row_slow_down_said_once_and_back(self):
        c = Clock()
        g = self.ns["LoopGuard"]("clicks", 0.02, clock=c, sleep=c.sleep)
        self.run_turns(g, [False] * 25)
        self.assertEqual(c.slept[:19], [0.02] * 19)
        self.assertEqual(c.slept[19:], [2.0] * 6)
        self.assertEqual(self.text().count("failed 20 times in a row; it now waits 2 s between turns"), 1)
        self.run_turns(g, [True, True])
        self.assertEqual(self.text().count("loop clicks works again after 25 failures in a row; back to every 0.02 s"), 1)
        self.run_turns(g, [False])
        self.assertEqual(c.slept[-1], 0.02)

    def test_slow_interval_bounds(self):
        G = self.ns["LoopGuard"]
        self.assertEqual([G("x", e).slow() for e in (0.015, 0.2, 1, 15, 60, 3600)], [2.0, 2.0, 10, 60.0, 60, 3600])

    def test_system_exit_and_keyboard_interrupt_pass(self):
        g = self.ns["LoopGuard"]("main", 0, clock=Clock())
        for e in (SystemExit, KeyboardInterrupt):
            with self.assertRaises(e):
                with g:
                    raise e()
        self.assertEqual(self.text(), "")

    def test_a_callback_never_waits_and_returns_none_on_failure(self):
        c = Clock()
        call = self.ns["guarded"](self.ns["LoopGuard"]("front hooks", 0, clock=c, sleep=c.sleep), lambda x: boom())
        self.assertIsNone(call(1))
        self.assertEqual(c.slept, [])
        self.assertIn("loop front hooks failed", self.text())

    def test_failed_without_arguments_reads_the_exception_being_handled(self):
        g = self.ns["LoopGuard"]("page notes", 0, clock=Clock())
        try:
            boom()
        except TypeError:
            g.failed()
        self.assertIn("loop page notes failed: TypeError", self.text())


class FakePanel:
    """Just enough of Panel for poll(): every other method does nothing and answers False."""

    def __init__(self):
        self.events, self.signup_form, self.shots, self.upd_done, self.upd_current = queue.Queue(), None, None, None, None
        self.last_scan, self.last_live, self.lives, self.quits = time.time(), 0, 0, 0

    def update_live(self):
        self.lives += 1
        if self.lives == 2:
            boom()  # as on 2026-12-22, a method replaced by a tuple

    def quit(self):
        self.quits += 1

    def __getattr__(self, name):
        return lambda *a, **k: False


class MainLoop(Base):
    def test_one_bad_turn_does_not_end_the_poll_loop(self):
        ns = dict(self.ns)
        p = FakePanel()
        waits = []

        class K:
            def WaitForSingleObject(self, ev, ms):
                waits.append(ev)
                return 0 if ev == "quit" and p.lives >= 5 else 258  # WAIT_TIMEOUT until five live passes ran

        ns.update(queue=queue, kernel32=K(), QUIT_EVENT="quit", SHOW_EVENT="show", SCAN_EVERY=10 ** 9, LIVE_EVERY=-1,
                  GATE_EVERY=2, POLL_EVERY=0.001, user32=type("U", (), {"GetForegroundWindow": lambda s: 0})(),
                  window_title=lambda h: "", shown_name=lambda t: t)
        exec(compile(ast.Module(body=[method("poll")], type_ignores=[]), PYW, "exec"), ns)
        done = []
        t = threading.Thread(target=lambda: done.append(ns["poll"](p)), daemon=True)
        t.start()
        t.join(10)
        self.assertFalse(t.is_alive(), "the poll loop did not end at the quit")
        self.assertEqual(p.lives, 5)  # turns 3 to 5 ran after the failure at the second
        self.assertEqual(p.quits, 1)
        log = self.text()
        self.assertIn("loop main failed: TypeError: 'tuple' object is not callable", log)
        self.assertIn("in boom; it goes on", log)
        self.assertIn(", in poll\n    self.update_live()", log)  # the traceback runs through the loop's own turn
        self.assertIn("Traceback (most recent call last):", log)

    def test_main_runs_the_poll_loop_under_the_watchdog(self):
        src = ast.unparse(method("main"))
        self.assertIn("self.dog.adopt('main', self.poll)", src)


class Dog(Base):
    def wait_dead(self, d, name):
        d.named[name]["thread"].join(5)

    def test_a_dead_thread_is_said_with_its_traceback_and_started_again_once(self):
        c = Clock()
        d = self.ns["Watchdog"](clock=c)
        runs = []

        def target():
            runs.append(1)
            boom()
        d.start("servers", target)
        self.wait_dead(d, "servers")
        d.check()
        self.wait_dead(d, "servers")  # the restart dies at once too
        log = self.text()
        self.assertIn("thread servers died; started again", log)
        self.assertIn("TypeError: 'tuple' object is not callable", log)
        c.t += 10
        d.check()  # within a minute of the restart: stays down
        d.check()
        d.check()
        log = self.text()
        self.assertEqual(log.count("thread servers died again within 60 s of its restart; it stays down"), 1)
        self.assertEqual(len(runs), 2)
        self.assertEqual(log.count("Traceback"), 2)

    def test_dying_long_after_its_restart_starts_it_once_more(self):
        c = Clock()
        d = self.ns["Watchdog"](clock=c)
        runs = []
        d.start("status", lambda: (runs.append(1), boom()))
        self.wait_dead(d, "status")
        d.check()
        self.wait_dead(d, "status")
        c.t += 61
        d.check()
        self.wait_dead(d, "status")
        self.assertEqual(len(runs), 3)
        self.assertEqual(self.text().count("thread status died; started again"), 2)

    def test_a_thread_that_returns_is_said_never_restarted(self):
        d = self.ns["Watchdog"](clock=Clock())
        runs = []
        d.start("halos", lambda: runs.append(1))
        self.wait_dead(d, "halos")
        d.check()
        d.check()
        self.assertEqual(len(runs), 1)
        self.assertEqual(self.text().count("thread halos ended"), 1)

    def test_a_living_thread_and_a_stopped_dog_say_nothing(self):
        d = self.ns["Watchdog"](clock=Clock())
        stop = threading.Event()
        d.start("hover", stop.wait)
        d.check()
        self.assertEqual(self.text(), "")
        stop.set()
        self.wait_dead(d, "hover")
        d.stopped = True
        d.check()
        self.assertEqual(self.text(), "")

    def test_adopt_runs_on_the_calling_thread(self):
        d = self.ns["Watchdog"](clock=Clock())
        self.assertEqual(d.adopt("main", lambda: threading.current_thread()), threading.current_thread())


class Wiring(unittest.TestCase):
    LOOPS = {"front": "follow_front", "releases": "watch_releases", "bugs": "watch_bugs", "limits": "watch_limits",
             "links": "follow_links", "clicks": "watch_clicks", "hover": "watch_hover", "halos": "watch_halos",
             "hotkey": "hotkey_loop", "status": "watch_status", "servers": "watch_servers", "paste": "watch_paste",
             "pastes": "watch_pastes", "bubble": "watch_bubble", "boxes": "watch_boxes"}
    GUARDED = ("watch_releases", "watch_bugs", "watch_limits", "watch_clicks", "watch_hover", "watch_halos",
               "watch_status", "watch_servers", "watch_paste", "watch_pastes", "watch_bubble", "watch_boxes",
               "follow_front", "poll")

    def test_every_long_lived_thread_is_started_by_the_watchdog(self):
        main = method("main")
        started = {}
        for n in ast.walk(main):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "start" \
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "dog":
                target = n.args[1]
                started[n.args[0].value] = target.attr if isinstance(target, ast.Attribute) else target.id
            if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "Thread":
                for kw in n.keywords:  # only the watchdog's own thread is started plainly
                    if kw.arg == "target":
                        self.assertEqual(ast.unparse(kw.value), "dog.loop")
        self.assertEqual(started, self.LOOPS)

    def test_each_loop_guards_its_turn(self):
        for name in self.GUARDED:
            self.assertIn("LoopGuard(", ast.unparse(method(name)), name)

    def test_page_notes_and_the_keeper_hand_failures_to_a_guard(self):
        src = ast.unparse(TREE)
        self.assertIn("mod.start(on_error=LoopGuard('page notes', 0).failed, hub=NOTES['hub'])", src)
        self.assertIn("shots.on_error = LoopGuard('screenshots', 0).failed", src)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Helpers(unittest.TestCase):
    def test_page_notes_server_hands_a_failed_request_on_and_ignores_a_hang_up(self):
        mod = load("agent_panel_notes", "agent-panel-notes.py")
        srv = mod.Server.__new__(mod.Server)
        got = []
        srv.on_error = lambda: got.append(sys.exc_info()[0])
        for e in (KeyError("x"), ConnectionResetError()):
            try:
                raise e
            except Exception:
                srv.handle_error(None, None)
        self.assertEqual(got, [KeyError])

    def test_the_keeper_worker_hands_a_failed_step_on(self):
        try:
            mod = load("agent_panel_shots", "agent-panel-shots.py")
        except ImportError as e:  # Pillow missing: the keeper does not run at all
            self.skipTest(str(e))
        s = mod.Shots.__new__(mod.Shots)
        got, gets = [], []

        class Q:
            def get(self, timeout):
                gets.append(1)
                if len(gets) > 3:
                    raise SystemExit  # ends work(): not an Exception, so its except lets it through
                return {"n": len(gets)}
        s.events, s.log = Q(), lambda *a: None
        s.step = lambda ev: boom()
        s.on_error = lambda: got.append(sys.exc_info()[0])
        with self.assertRaises(SystemExit):
            s.work()
        self.assertEqual(got, [TypeError] * 3)


if __name__ == "__main__":
    unittest.main(verbosity=1)
