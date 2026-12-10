"""Trial: what a click on a session's card does to the band (the panel, the screenshot strip, the Reply window), in
the hidden test instance (tools/instance-shots-trial.py). Measures, never guesses, the cause of a flicker on a card
click.

The instance's open session is this process; its "terminal" is a window this trial makes (a STATIC window on a
thread of its own, cloaked by DWM like every window of the instance, so nothing shows on screen), laid over the
whole work area as a maximised terminal is, right under the band. Nothing of the maintainer's is touched: the
foreground is never taken (SetForegroundWindow is recorded, not made) and no key is pressed (press() is recorded).

Every call the panel makes to SetWindowPos, ShowWindow, SetWindowRgn and SetWindowLongPtrW is logged with its time
and the window it names (panel, strip, reply, terminal, other), and a sampler records every change of the band's
place in the z-order against the terminal (above it, or under it) every 2 ms. The pages count reply.show(),
reply.head() and full card-list rebuilds. Then the card is clicked (the page's own click handler) once, and again
after 2 s (the second click of an open session's card puts its terminal away, as before).

  python tools/card-click-trial.py OUT   (not -I: pywebview is a user package)

Prints the log; writes OUT/log.json. Nothing else is left behind.
"""
import ctypes
import ctypes.wintypes as wt
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.GetWindow.restype = wt.HWND
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetTopWindow.restype = wt.HWND
user32.GetTopWindow.argtypes = [wt.HWND]
user32.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
LOGGED = ("SetWindowPos", "ShowWindow", "SetWindowRgn", "SetWindowLongPtrW", "SetForegroundWindow")
T0 = time.perf_counter()
LOG = []


def now():
    return round((time.perf_counter() - T0) * 1000, 1)


FG = {"h": None, "on": []}  # the simulated foreground window, and what runs when it changes (follow_front's hook)


def set_fg(h):
    """As Windows does on activation: the window and its owned windows to the top of the ordinary windows, then the
    foreground hook."""
    # HWND_TOP is refused to a process not in front: topmost for a moment, then back, as surface() does
    user32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    user32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    changed, FG["h"] = FG["h"] != h, h
    LOG.append({"t": now(), "call": "(activated)", "win": NAMES.get(int(h), "other"), "args": []})
    if changed:
        for f in FG["on"]:
            f(h)


NAMES = {}


class Proxy:
    """user32 for the panel: the calls in LOGGED are logged; SetForegroundWindow and GetForegroundWindow work on the
    simulated foreground (FG), never on the real one."""

    def __init__(self, real, names):
        self._real, self._names = real, names

    def __getattr__(self, name):
        if name == "GetForegroundWindow":
            return lambda: FG["h"] or 0
        f = getattr(self._real, name)
        if name not in LOGGED:
            return f

        def call(*a):
            LOG.append({"t": now(), "call": name, "win": self._names(a[0]), "args": [str(x) for x in a[1:]],
                        "thread": threading.current_thread().name})
            if name == "SetForegroundWindow":
                set_fg(a[0])
                return 1
            return f(*a)
        return call


def fake_terminal(ready):
    """A cloaked STATIC window on this thread, with its message loop (SetWindowPos from another thread sends it
    messages)."""
    h = user32.CreateWindowExW(0, "STATIC", "✳ invoice check", 0x10CF0000 & ~0x10000000, 0, 0, 800, 600,
                               None, None, None, None)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
    user32.ShowWindow(h, 4)
    ready.append(h)
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


COUNT_JS = """(() => {
  if (window.__n) return;
  window.__n = {show: 0, head: 0, rebuild: 0};
  if (window.reply && reply.show) {
    const s = reply.show, h = reply.head;
    reply.show = st => (window.__n.show++, s(st));
    reply.head = x => (window.__n.head++, h(x));
  }
  const list = document.getElementById('list');
  if (list) new MutationObserver(ms => { for (const m of ms) if (m.removedNodes.length > 1) window.__n.rebuild++; })
    .observe(list, {childList: true});
})()"""


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-click-")
    term = []
    threading.Thread(target=fake_terminal, args=(term,), daemon=True, name="terminal").start()
    while not term:
        time.sleep(0.01)
    fake = term[0]
    names = NAMES
    cursor = {"pt": None}

    def name_of(h):
        try:
            return names.get(int(h or 0), "other")
        except (TypeError, ValueError):
            return "other"

    def setup(ns):
        ns["user32"] = Proxy(ns["user32"], name_of)
        ns["window_of"] = lambda pid: fake
        ns["press"] = lambda *k: LOG.append({"t": now(), "call": "press", "win": "-", "args": [str(x) for x in k]})
        real_own, real_cloaked = ns["own"], ns["cloaked"]
        ns["own"] = lambda h: int(h or 0) != int(fake) and real_own(h)  # the "terminal" is another program's
        ns["cloaked"] = lambda h: int(h or 0) != int(fake) and real_cloaked(h)
        ns["cursor_at"] = lambda: cursor["pt"]

        def window_at(pt):
            """The top one of the trial's windows under the point, by the real z-order (cloaked windows are never
            found by WindowFromPoint)."""
            r, h = wt.RECT(), user32.GetTopWindow(None)
            for _ in range(20000):
                if not h:
                    return None
                if int(h) in names and user32.IsWindowVisible(h) and user32.GetWindowRect(h, ctypes.byref(r))                         and r.left <= pt[0] < r.right and r.top <= pt[1] < r.bottom:
                    return h
                h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
            return None
        ns["window_at"] = window_at

    class Args:
        dsf, dock, pyw, wait = 1.0, "right", os.path.join(HERE, "..", "agent-panel.pyw"), 0

    def act(panel, ns):
        time.sleep(5)  # the first passes: the band shows
        names.update({int(panel.hwnd): "panel", int(panel.strip_hwnd or 0): "strip",
                      int(panel.reply_hwnd or 0): "reply", int(fake): "terminal"})
        panel.wins = {**panel.wins, os.getpid(): fake}

        def on_front(h):  # follow_front()'s hook, as it reacts to a session window coming forward
            if h == fake:
                panel.lift(h)
                threading.Thread(target=panel.stay_over, args=(h,), daemon=True).start()
        FG["on"].append(on_front)
        # a terminal in front over the work area left of the panel (the Reply window and the strip under it), the
        # band right under it
        wa, pr = panel.work_area(), wt.RECT()
        user32.GetWindowRect(panel.hwnd, ctypes.byref(pr))
        user32.SetWindowPos(fake, 0, wa.left, wa.top, pr.left - wa.left, wa.bottom - wa.top, 0x0010 | 0x0040)
        set_fg(fake)
        time.sleep(0.5)
        for w in (panel.window, panel.reply):
            w.evaluate_js(COUNT_JS)
        band = [int(panel.hwnd), int(panel.strip_hwnd or 0), int(panel.reply_hwnd or 0)]
        z, stop = [], []

        def over():
            """The band windows above the terminal now."""
            above, h = set(), user32.GetWindow(fake, 3)  # GW_HWNDPREV
            for _ in range(5000):
                if not h:
                    break
                if int(h) in band:
                    above.add(names[int(h)])
                h = user32.GetWindow(h, 3)
            return sorted(above)

        def sample():
            last = None
            while not stop:
                o = over()
                if o != last:
                    z.append({"t": now(), "over_terminal": o})
                    last = o
                time.sleep(0.002)
        threading.Thread(target=sample, daemon=True).start()
        sid = "00000000-0000-0000-0000-000000000001"
        r = wt.RECT()
        user32.GetWindowRect(panel.hwnd, ctypes.byref(r))
        box = json.loads(panel.window.evaluate_js(
            "JSON.stringify(document.querySelector('.card[data-id=\"%s\"]').getBoundingClientRect())" % sid))
        s = panel.scale()
        card = (r.left + int((box["left"] + 20) * s), r.top + int((box["top"] + 20) * s))
        for k in ("first", "second"):
            del LOG[:]
            z.clear()
            t = now()
            # the pointer comes onto the card and rests there: the hover raises the band over the terminal
            cursor["pt"] = (card[0] - 400, card[1])
            time.sleep(0.2)
            print(k, "before", over(), flush=True)
            cursor["pt"] = card
            panel.window.evaluate_js("document.querySelector(%s).dispatchEvent(new PointerEvent('pointerover', "
                                     "{bubbles: true}))" % json.dumps('.card[data-id="%s"] .name' % sid))
            time.sleep(0.6)
            print(k, "rested", over(), "covered", panel.covered(), panel.hover, flush=True)
            # the press: Windows activates the panel; then the page's click
            noact = bool(user32.GetWindowLongW(panel.hwnd, -20) & 0x08000000)  # WS_EX_NOACTIVATE
            if not noact:
                set_fg(panel.hwnd)  # Windows activates a window pressed on, unless it takes no activation
            print(k, "pressed", over(), "no activation" if noact else "activated", flush=True)
            panel.window.evaluate_js("(c => ['pointerdown', 'pointerup', 'click'].forEach(t => c.dispatchEvent(new PointerEvent(t, {bubbles: true, button: 0, detail: 1}))))(document.querySelector('.card[data-id=\"%s\"]'))" % sid)
            time.sleep(2.5)
            counts = {"panel": json.loads(panel.window.evaluate_js("JSON.stringify(window.__n)")),
                      "reply": json.loads(panel.reply.evaluate_js("JSON.stringify(window.__n)"))}
            got = {"click": k, "at": t, "calls": list(LOG), "z": list(z), "pages": counts}
            with open(os.path.join(out, "log-%s.json" % k), "w") as f:
                json.dump(got, f, indent=1)
            cursor["pt"] = (card[0] - 400, card[1])  # away, and the terminal in front again
            time.sleep(1.0)
            set_fg(fake)
            time.sleep(0.5)
        stop.append(1)
        user32.PostMessageW(fake, 0x0010, 0, 0)  # WM_CLOSE

    try:
        ist.run(Args, out, base, act=act, setup=setup, keep=("keep_under",))
    finally:
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
