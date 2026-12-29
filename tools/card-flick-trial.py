# Trial: does a press on a card ever take the panel off screen, even for a moment? In instance-shots-trial.py's hidden
# test instance: a made-up browser over the whole work area under the band, made-up terminals (all STATIC windows of
# this trial, cloaked like the instance's own), the real follow_front() callbacks fed by hand. The foreground,
# "minimised" and Ctrl+Tab are simulated; no window, key or clipboard of the user's is touched.
# A terminal asked to the front raises itself LATE ms later, on its own thread, as a real one does: its foreground
# event is out before it has moved (agent-panel.pyw stay_over()).
# A terminal minimised hands the foreground to the browser, which Windows raises LATE ms later over everything that
# is not topmost (agent-panel.pyw stay_on_screen()).
# The z-order is read every 1 ms from the press for 600 ms: "hidden" is the browser standing above the panel (or the
# panel not visible, or moved). Every SetWindowPos/ShowWindow/SetForegroundWindow is logged with who made it.
#   python tools/card-flick-trial.py OUT [--pyw PATH]     (not -I: pywebview is a user-site package)
# Prints a line per case and writes OUT/result.json and OUT/panel.png (right after the first press).
import ctypes
import ctypes.wintypes as wt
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


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ist = load("instance_shots", "instance-shots-trial.py")
cpt = load("card_press", "card-press-trial.py")  # sid(), session(), the sessions' names and windows
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
user32.GetWindow.restype = wt.HWND
user32.GetTopWindow.restype = wt.HWND
user32.GetTopWindow.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wt.UINT]
KEYS = ("one", "two", "shared", "browser")
FG = {"h": 0}
MINIMISED = set()
LATE = {"ms": 0}
RAISING = {}  # window -> the event set once it has raised itself
LOG, T0 = [], [0.0]
HOOK = []  # the panel, once it is up
WINS = {}


def ms():
    return round((time.perf_counter() - T0[0]) * 1000, 1)


def windows(ready):
    for key, title in (("one", "✳ alpha"), ("two", "✳ bravo"), ("shared", "✳ charlie"), ("browser", "Browser")):
        h = user32.CreateWindowExW(0, "STATIC", title, 0x00CF0000, 0, 0, 400, 300, None, None, None, None)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
        user32.ShowWindow(h, 4)
        ready[key] = int(h)
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def to_top(h):
    user32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0013)
    user32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0013)


def minimise(h):
    """As Windows does: the window goes, the browser becomes the foreground and is raised."""
    MINIMISED.add(h)
    if HOOK:
        threading.Thread(target=lambda: HOOK[0].min_proc(None, 0x16, h, 0, 0, 0, 0), daemon=True).start()
    browser = WINS["browser"]
    foreground(browser)


def foreground(h):
    """The window becomes the foreground at once; its foreground event goes out; it raises itself LATE ms later."""
    changed, FG["h"] = FG["h"] != h, h
    raised = RAISING[h] = threading.Event()

    def up():
        time.sleep(LATE["ms"] / 1000)
        to_top(h)
        LOG.append({"t": ms(), "call": "(terminal has raised itself)"})
        raised.set()
    if LATE["ms"]:
        threading.Thread(target=up, daemon=True).start()
    else:
        up()
    if changed and HOOK:
        threading.Thread(target=lambda: HOOK[0].front_proc(None, 3, h, 0, 0, 0, 0), daemon=True).start()


class Proxy:
    def __init__(self, real, wins):
        self._real, self._wins = real, wins

    def __getattr__(self, name):
        if name == "GetForegroundWindow":
            return lambda: FG["h"]
        if name == "IsIconic":
            return lambda h: int(h or 0) in MINIMISED
        if name == "GetAsyncKeyState":
            return lambda k: 0
        f = getattr(self._real, name)
        if name not in ("SetWindowPos", "ShowWindow", "SetForegroundWindow", "SetWindowRgn"):
            return f

        def call(h, *a):
            who = sys._getframe(1)
            key = next((k for k, v in self._wins.items() if v == int(h or 0)), None)
            win = key or ("panel" if HOOK and int(h or 0) == int(HOOK[0].hwnd) else
                          "reply" if HOOK and int(h or 0) == int(HOOK[0].reply_hwnd or 0) else
                          "strip" if HOOK and int(h or 0) == int(HOOK[0].strip_hwnd or 0) else "other")
            args = [next((k for k, v in self._wins.items() if isinstance(x, int) and v == x), str(x)) for x in a]
            LOG.append({"t": ms(), "call": name, "win": win, "args": args,
                        "by": "%s < %s" % (who.f_code.co_name, who.f_back.f_code.co_name if who.f_back else "-")})
            if key:
                if name == "SetForegroundWindow":
                    foreground(int(h))
                    return 1
                if name == "ShowWindow":
                    if a[0] == 6:
                        minimise(int(h))
                    else:
                        MINIMISED.discard(int(h))
                    return 1
                if name == "SetWindowPos" and int(h) in RAISING:
                    RAISING[int(h)].wait(2)  # the call waits for the terminal's own thread
            return f(h, *a)
        return call


def main():
    out = os.path.abspath(sys.argv[1])
    pyw = sys.argv[sys.argv.index("--pyw") + 1] if "--pyw" in sys.argv else os.path.join(HERE, "..", "agent-panel.pyw")
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-flick-")
    home = os.path.join(base, "home")
    wins = WINS
    threading.Thread(target=windows, args=(wins,), daemon=True).start()
    while len(wins) < len(KEYS):
        time.sleep(0.01)
    idle = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], creationflags=0x08000000)
            for _ in cpt.NAMES]
    window = {p.pid: wins.get(cpt.WINDOW[n]) for p, n in zip(idle, cpt.NAMES)}
    results, cursor, tab = [], {"pt": None}, {"shared": "charlie"}

    def title(name):
        tab["shared"] = name
        user32.SetWindowTextW(wins["shared"], "✳ " + name)

    def setup(ns):
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid()))
        for p, n in zip(idle, cpt.NAMES):
            cpt.session(home, n, p.pid)
        ns["user32"] = Proxy(ns["user32"], wins)
        ns["window_of"] = lambda pid: window.get(pid)
        ns["find_window"] = lambda pid: (window.get(pid), None)
        real_own, real_cloaked = ns["own"], ns["cloaked"]
        ns["own"] = lambda h: int(h or 0) not in wins.values() and real_own(h)
        ns["cloaked"] = lambda h: int(h or 0) not in wins.values() and real_cloaked(h)
        ns["cursor_at"] = lambda: cursor["pt"]

        def top_window():
            """The top one of the trial's windows (top_window() leaves cloaked ones out)."""
            h = user32.GetTopWindow(None)
            while h:
                if int(h) in wins.values() and int(h) not in MINIMISED:
                    return int(h)
                h = user32.GetWindow(h, 2)
        ns["top_window"] = top_window
        ns["SetWinEventHook"] = lambda *a: 1  # the user's own windows never reach the test instance
        ns["press"] = lambda *k: k == (0x11, 0x09) and title(cpt.TABS[(cpt.TABS.index(tab["shared"]) + 1) % 3])
        ns["Panel"].quote_poll = lambda self, *a: False

    def act(panel, ns):
        time.sleep(7)
        HOOK.append(panel)
        wa, pr = panel.work_area(), wt.RECT()
        user32.GetWindowRect(panel.hwnd, ctypes.byref(pr))
        wide = wa.right - wa.left
        user32.SetWindowPos(wins["browser"], 0, wa.left, wa.top, wide, wa.bottom - wa.top, 0x0014)
        for i, key in enumerate(("one", "two", "shared")):  # terminals in the middle, clear of the panel
            user32.SetWindowPos(wins[key], 0, wa.left + 200 + 40 * i, wa.top + 200, pr.left - wa.left - 400, 500, 0x0014)

        def above_panel():
            seen, h = set(), user32.GetWindow(panel.hwnd, 3)
            while h:
                seen.add(int(h))
                h = user32.GetWindow(h, 3)
            return seen

        def state():
            r = wt.RECT()
            user32.GetWindowRect(panel.hwnd, ctypes.byref(r))
            return (wins["browser"] in above_panel(), bool(user32.IsWindowVisible(panel.hwnd)),
                    (r.left, r.top, r.right, r.bottom))

        def case(label, target, minimised=False, shared_tab="charlie", late=0, shot=False, second=False):
            LATE["ms"] = 0
            title(shared_tab)
            MINIMISED.clear()
            front = "one" if cpt.WINDOW[target] != "one" else "two"
            if label.startswith("in front") or second:
                front = cpt.WINDOW[target]
            foreground(wins[front])
            time.sleep(1.8)
            # the order a user at work has: the terminal in front, the band right under it, the browser, the others
            to_top(wins[front])
            user32.SetWindowPos(panel.hwnd, wins[front], 0, 0, 0, 0, 0x0013)
            user32.SetWindowPos(wins["browser"], panel.hwnd, 0, 0, 0, 0, 0x0013)
            low = wins["browser"]
            for key in ("one", "two", "shared"):
                if key != front:
                    user32.SetWindowPos(wins[key], low, 0, 0, 0, 0, 0x0013)
                    low = wins[key]
            if minimised:
                MINIMISED.add(wins[cpt.WINDOW[target]])
            panel.raised = (cpt.sid(target), wins[front]) if second else None
            panel.hover = None
            time.sleep(0.5)
            LATE["ms"] = late
            before = state()
            del LOG[:]
            changes, stop = [], threading.Event()
            T0[0] = time.perf_counter()

            def sample():
                last = before
                while not stop.is_set():
                    s = state()
                    if s != last:
                        changes.append({"t": ms(), "under_browser": s[0], "visible": s[1], "rect": s[2]})
                        last = s
                    time.sleep(0.001)
            t = threading.Thread(target=sample, daemon=True)
            t.start()
            panel.window.evaluate_js("(c => ['pointerdown', 'pointerup', 'click'].forEach(t => c.dispatchEvent(new PointerEvent(t, {bubbles: true, button: 0, detail: 1}))))(document.querySelector('.card[data-id=\"%s\"]'))" % cpt.sid(target))
            if shot:
                ist.capture(panel.hwnd, os.path.join(out, "panel.png"))
            time.sleep(max(0, 0.6 - ms() / 1000))
            stop.set()
            t.join()
            calls = list(LOG)
            time.sleep(1.5)
            hidden, since, culprit = 0.0, None, None
            for c in changes + [{"t": 600, "under_browser": False, "visible": True, "rect": before[2]}]:
                off = c["under_browser"] or not c["visible"] or c["rect"] != before[2]
                if off and since is None:
                    since = c["t"]
                    made = [x for x in calls if x.get("win") == "panel" and x["call"] == "SetWindowPos"
                            and x["t"] <= c["t"] + 0.5]
                    culprit = culprit or (made[-1] if made else None)
                elif not off and since is not None:
                    hidden, since = hidden + c["t"] - since, None
            end = state()
            r = {"case": label, "late_ms": late, "panel_hidden_ms": round(hidden, 1),
                 "hidden_at_end": end[0] or not end[1],
                 "by": culprit and "%s(%s) from %s at %s ms" % (culprit["call"], ", ".join(culprit["args"][:1]),
                                                                culprit["by"], culprit["t"]),
                 "terminal_in_front": FG["h"] == wins[cpt.WINDOW[target]],
                 "minimised": wins[cpt.WINDOW[target]] in MINIMISED,
                 "panel_topmost": bool(ns["user32"].GetWindowLongW(panel.hwnd, -20) & 0x8),
                 "tab": panel.reply_sid == cpt.sid(target)}
            print(json.dumps(r), flush=True)
            results.append(dict(r, changes=changes, calls=calls))

        shot = True
        for late in (0, 30, 120):
            case("behind", "bravo", late=late, shot=shot)
            shot = False
            case("in front", "bravo", late=late)
            case("minimised", "bravo", minimised=True, late=late)
            case("shared terminal, another tab", "delta", late=late)
            case("second press: puts it away", "bravo", late=late, second=True)

    class A:
        dsf, dock, wait = 1.0, "right", 8
    A.pyw = pyw
    try:
        os.makedirs(os.path.join(home, ".claude", "projects", "C--Windows"), exist_ok=True)
        ist.run(A, out, base, act=act, setup=setup,
                keep=("follow_terminal", "follow_front", "keep_under", "watch_clicks"))
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(results, f, indent=1, default=str)
    finally:
        for p in idle:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
