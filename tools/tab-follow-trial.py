# Trial: every way a session's terminal comes to the user, and whether the Reply window's tab follows, in
# card-press-trial.py's hidden test instance (cloaked windows, a made-up profile; follow_terminal() and
# watch_clicks() real). The keys, the mouse buttons, what is under the pointer and the foreground are stand-ins, so
# no window or key of the user's is touched.
#   python tools/tab-follow-trial.py OUT [--pyw PATH]     (not -I: pywebview is a user-site package)
# Prints a line per case and writes OUT/result.json and OUT/reply.png (after typing in the terminal already in front).
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("card_press", os.path.join(HERE, "card-press-trial.py"))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
ist, user32, FG, MINIMISED, sid, NAMES = cp.ist, cp.user32, cp.FG, cp.MINIMISED, cp.sid, cp.NAMES
HELD = {}  # virtual key -> held until
UNDER = {"h": 0}  # the window under the pointer (0: the taskbar, the desktop)
CLICK, TAB, SHIFT, CTRL, ALT, WIN, PGDN = 0x01, 0x09, 0x10, 0x11, 0x12, 0x5B, 0x22


class Proxy(cp.Proxy):
    def __getattr__(self, name):
        if name == "GetAsyncKeyState":
            return lambda k: 0x8000 if time.time() < HELD.get(k, 0) else 0
        if name == "WindowFromPoint":
            return lambda pt: UNDER["h"]
        if name == "GetAncestor":
            real = self._real.GetAncestor
            return lambda h, f: h if int(h or 0) in self._wins.values() else real(h, f)
        return super().__getattr__(name)


def hold(*keys, secs=0.12):
    for k in keys:
        HELD[k] = time.time() + secs


def main():
    out = os.path.abspath(sys.argv[1])
    pyw = sys.argv[sys.argv.index("--pyw") + 1] if "--pyw" in sys.argv else os.path.join(HERE, "..", "agent-panel.pyw")
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-follow-")
    home = os.path.join(base, "home")
    wins = {}
    threading.Thread(target=cp.terminals, args=(wins,), daemon=True).start()
    while len(wins) < 3:
        time.sleep(0.01)
    idle = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(400)"], creationflags=0x08000000)
            for _ in NAMES]
    window = {p.pid: wins.get(cp.WINDOW[n]) for p, n in zip(idle, NAMES)}
    results, log = [], []

    def setup(ns):
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid()))
        for p, n in zip(idle, NAMES):
            cp.session(home, n, p.pid)
        ns["user32"] = Proxy(ns["user32"], wins)
        ns["window_of"] = lambda pid: window.get(pid)
        ns["find_window"] = lambda pid: (window.get(pid), None)
        real_own = ns["own"]
        ns["own"] = lambda h: int(h or 0) not in wins.values() and real_own(h)
        ns["press"] = lambda *keys: None
        ns["Panel"].quote_poll = lambda self, *a: False

    def title(key, name):
        user32.SetWindowTextW(wins[key], "✳ " + name)

    def act(panel, ns):
        time.sleep(7)
        name_of = {sid(n): n for n in NAMES}
        drawn = lambda: name_of.get(panel.reply.evaluate_js("shownSid"))

        def wait(name, most):
            end = time.time() + most
            while time.time() < end:
                if drawn() == name:
                    return True
                time.sleep(0.02)
            return False

        def case(label, front, does, to="alpha", shot=False):
            """"bravo" shown with the window `front` in front, then does(); to: the tab expected ("bravo": none)."""
            HELD.clear()
            MINIMISED.clear()
            UNDER["h"] = 0
            title("one", "alpha")
            title("shared", "charlie")
            FG["h"] = wins[front]
            time.sleep(2.5)
            panel.events.put("tab:" + sid("bravo"))
            ready = wait("bravo", 6)
            time.sleep(0.3)
            t = time.perf_counter()
            does()
            end, ms = time.time() + 4.5, None
            while time.time() < end:
                if drawn() != "bravo":
                    ms = round((time.perf_counter() - t) * 1000)
                    break
                time.sleep(0.02)
            time.sleep(0.8)
            r = {"case": label, "expected": to, "shown": drawn(), "after_ms": ms, "ok": ready and drawn() == to}
            results.append(r)
            print(json.dumps(r), flush=True)
            if shot:
                ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "reply.png"))

        def forward(key, *keys, under=None, secs=0.12):
            """Keys or the button go down, the window comes to the front while they are held."""
            def does():
                UNDER["h"] = wins[under] if under else 0
                hold(*keys, secs=secs)
                time.sleep(0.07)
                FG["h"] = wins[key]
            return does

        def switch(*keys, under=None):
            """Another tab of the shared terminal in front, by those keys or a click on its tab."""
            def does():
                UNDER["h"] = wins[under] if under else 0
                hold(*keys)
                time.sleep(0.07)
                title("shared", "delta")
            return does

        def touch(*keys, under=None):
            def does():
                UNDER["h"] = wins[under] if under else 0
                hold(*keys)
            return does

        def minimised():
            MINIMISED.add(wins["one"])
            MINIMISED.discard(wins["one"])
            forward("one", CLICK)()

        case("click on its window", "two", forward("one", CLICK, under="one"))
        case("click on its taskbar button", "two", forward("one", CLICK))
        case("back from minimised (taskbar)", "two", minimised)
        case("Alt+Tab", "two", forward("one", ALT, TAB))
        case("Alt held 3 s over the switcher", "two", forward("one", ALT, secs=3))
        case("Win+number", "two", forward("one", WIN, 0x31))
        case("a click on its WT tab", "shared", switch(CLICK, under="shared"), to="delta")
        case("Ctrl+Tab", "shared", switch(CTRL, TAB), to="delta")
        case("Ctrl+Alt+number", "shared", switch(CTRL, ALT, 0x32), to="delta")
        case("Ctrl+PageDown", "shared", switch(CTRL, PGDN), to="delta")
        case("a click in the terminal already in front", "one", touch(CLICK, under="one"))
        case("typing in the terminal already in front", "one", touch(0x41), shot=True)
        case("Enter in the terminal already in front", "one", touch(0x0D))

        def raised_then_typed():
            FG["h"] = wins["one"]
            time.sleep(2.5)
            hold(0x41)
        case("raised by a program, then typed in", "two", raised_then_typed)

        case("NOT: raised by a program", "two", lambda: FG.update(h=wins["one"]), to="bravo")

        def raised_while_typing():
            hold(0x41)
            time.sleep(0.5)
            FG["h"] = wins["one"]
        case("NOT: raised while typing in another", "two", raised_while_typing, to="bravo")

        def raised_key_held():
            hold(0x41, secs=1.0)
            time.sleep(0.2)
            FG["h"] = wins["one"]
        case("NOT: raised while a key is held in another", "two", raised_key_held, to="bravo")
        case("NOT: retitled while in front", "one", lambda: title("one", "alpha fixing it"), to="bravo")
        case("NOT: another tab shown by a program", "shared", lambda: title("shared", "delta"), to="bravo")
        case("NOT: a click elsewhere, terminal in front", "one", touch(CLICK), to="bravo")
        case("NOT: Shift alone", "one", touch(SHIFT), to="bravo")
        case("NOT: Win+Shift+S", "one", touch(WIN, SHIFT, 0x53), to="bravo")
        path = os.path.join(home, ".claude", "state", "agent-panel", "reply-tab.log")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                log.extend(f.read().splitlines())

    class A:
        dsf, dock, wait = 1.0, "right", 8
    A.pyw = pyw
    try:
        os.makedirs(os.path.join(home, ".claude", "projects", "C--Windows"), exist_ok=True)
        ist.run(A, out, base, act=act, setup=setup, keep=("follow_terminal", "watch_clicks"))
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump({"cases": results, "log": log}, f, indent=1)
        print("\n".join(log), flush=True)
    finally:
        for p in idle:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
