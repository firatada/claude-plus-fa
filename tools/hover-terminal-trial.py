# Trial: the band brought up by a resting pointer over a BUSY session terminal, on real windows, its z-order recorded
# while the pointer stays still. The repo's agent-panel.pyw (or --pyw: another copy, e.g. the code before a fix) runs
# as instance-shots-trial.py's hidden test instance (its own mutex and events, a made-up profile in %TEMP%, every window
# cloaked by DWM: never seen, never in front), with keep_under() and the poll loop's scans left real. The session
# terminal is a throwaway window in a process of its own, cloaked too, over most of the Reply window; it sets its
# title and repaints every 100 ms, as Claude Code's spinner does. The made-up open session's window is that window
# (window_of), and the foreground as the panel reads it is that window (GetForegroundWindow, in the instance only):
# the real foreground never moves, no key is sent, no window of anyone else's is raised, focused or minimised.
# Only the pointer is scripted (cursor_at, window_at from these windows' real z-order and rectangles).
#   python tools/hover-terminal-trial.py OUT [--pyw PATH]
# Phases, each with the pointer resting still on the Reply window's visible strip after it came up:
#   churn  10 s: title and paint only, no scan due
#   scan   10 s: the 15 s full scan falls 3 s in
#   turn   10 s: a turn ends 3 s in: the session file goes busy -> idle, the foreground (as the panel reads it) is
#                elsewhere for 0.5 s and comes back to the terminal, and what the foreground hook does then runs
#                (lift() and stay_over() for that window)
#   leave  the pointer leaves: the band must go back under the terminal within about HOVER_WAIT
# OUT gets result.json: per phase, whether the Reply window stayed over the terminal the whole time, when it dropped,
# and every lift()/hover_back() call with its caller. Run without -I: pywebview is a user-site package.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
import time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)
user32 = ctypes.windll.user32
user32.GetWindow.restype = user32.GetTopWindow.restype = wt.HWND
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetTopWindow.argtypes = [wt.HWND]

TERMINAL = r'''
import ctypes, ctypes.wintypes as wt, sys, threading, time
u = ctypes.windll.user32; k = ctypes.windll.kernel32; g = ctypes.windll.gdi32; d = ctypes.windll.dwmapi
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u.DefWindowProcW.restype = ctypes.c_ssize_t
proc = P(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
class C(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("p", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("i", wt.HINSTANCE),
                ("ic", wt.HICON), ("cu", wt.HANDLE), ("br", wt.HBRUSH), ("m", wt.LPCWSTR), ("n", wt.LPCWSTR)]
g.CreateSolidBrush.restype = wt.HBRUSH
c = C(style=3, p=proc, i=k.GetModuleHandleW(None), n="ClaudePlusTestBusyTerminal", br=g.CreateSolidBrush(0x00403530))
u.RegisterClassW(ctypes.byref(c))
u.CreateWindowExW.restype = wt.HWND
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
u.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
u.InvalidateRect.argtypes = [wt.HWND, wt.LPVOID, wt.BOOL]
x, y, w, h = map(int, sys.argv[1:5])
hw = u.CreateWindowExW(0x08000000 | 0x80, "ClaudePlusTestBusyTerminal", "claude-plus-test busy terminal", 0x80000000,
                       x, y, w, h, None, None, None, None)
d.DwmSetWindowAttribute(wt.HWND(hw), 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK before it ever shows
u.ShowWindow(hw, 4)  # SW_SHOWNOACTIVATE
u.SetWindowPos(hw, -1, 0, 0, 0, 0, 0x13); u.SetWindowPos(hw, -2, 0, 0, 0, 0, 0x13)  # top of the ordinary windows
print(hw, flush=True)
def churn():  # Claude Code's spinner: the title and the text change every 100 ms
    spin, i = "✢✳✶✻✽", 0
    while True:
        u.SetWindowTextW(hw, "%s claude-plus-test %d" % (spin[i % 5], i)); u.InvalidateRect(hw, None, True)
        i += 1; time.sleep(0.1)
threading.Thread(target=churn, daemon=True).start()
threading.Thread(target=lambda: (sys.stdin.read(), k.ExitProcess(0)), daemon=True).start()
m = wt.MSG()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
'''
FLAGS = 0x0001 | 0x0002 | 0x0010


def rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def order(*hs):
    out, h = [], user32.GetTopWindow(None)
    while h:
        if h in hs:
            out.append(h)
        h = user32.GetWindow(h, 2)
    return out


class Fg:
    """The instance's user32 with the foreground read as the test terminal: every other call is the real one."""
    def __init__(self, real, fg):
        self._real, self._fg = real, fg

    def GetForegroundWindow(self):
        return self._fg[0] if self._fg[0] else self._real.GetForegroundWindow()

    def __getattr__(self, name):
        return getattr(self._real, name)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-hoverterm-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.abspath(args.pyw), wait=0)
    result = {"pyw": ns_args.pyw, "phases": {}}
    fg = [None]

    def setup(ns):
        ns["user32"] = Fg(ns["user32"], fg)
        ns["window_of"] = lambda pid: fg[0] if pid == os.getpid() else None
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: act(panel, ns, result, fg), keep=("keep_under",),
                 setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


def act(panel, ns, result, fg):
    for _ in range(200):
        if (panel.hwnd and panel.page_ready and panel.strip_hwnd and panel.reply_hwnd
                and user32.IsWindowVisible(panel.reply_hwnd)):
            break
        time.sleep(0.1)
    time.sleep(1.5)
    P, S, R = panel.hwnd, panel.strip_hwnd, panel.reply_hwnd
    band = (P, S, R)
    rr = rect(R)
    w, h = rr[2] - rr[0], rr[3] - rr[1]
    # the terminal over the Reply window's left 80 %, a little taller: its right strip stays visible
    t = subprocess.Popen([sys.executable, "-I", "-c", TERMINAL, str(rr[0] - 20), str(rr[1] - 20), str(int(w * 0.8) + 20),
                          str(h + 40)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    T = int(t.stdout.readline())
    fg[0] = T
    mine = {T}
    real_cloaked = ns["cloaked"]
    ns["cloaked"] = lambda hh: real_cloaked(hh) and hh not in mine
    ptr = [None]
    ns["cursor_at"] = lambda: ptr[0]
    shown = lambda hh: user32.IsWindowVisible(hh) and not user32.IsIconic(hh)

    def window_at(pt):
        for hh in order(*[x for x in (T,) + band if x and shown(x)]):
            r = rect(hh)
            if r[0] <= pt[0] < r[2] and r[1] <= pt[1] < r[3]:
                return hh
        return None
    ns["window_at"] = window_at
    calls = []

    def logged(name, fn):
        def wrap(*a, **k):
            stack = [f.name for f in traceback.extract_stack()[:-1]][-4:]
            calls.append({"at": time.time(), "call": name, "from": stack})
            return fn(*a, **k)
        return wrap
    panel.lift = logged("lift", panel.lift)
    panel.hover_back = logged("hover_back", panel.hover_back)
    rects = [rect(x) for x in band] + [rect(T)]
    off = next((x, y) for x in range(0, 4000, 40) for y in range(0, 2000, 40)
               if not any(r[0] - 20 <= x < r[2] + 20 and r[1] - 20 <= y < r[3] + 20 for r in rects))
    on = next((x, y) for x in range(rr[2] - 4, rr[0], -5) for y in range((rr[1] + rr[3]) // 2, rr[3], 7)
              if window_at((x, y)) == R)
    home = os.environ["USERPROFILE"]
    sess = os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid())
    with open(sess, encoding="utf-8") as f:
        session = json.load(f)

    def write_session(status):
        session.update(status=status, statusUpdatedAt=int(time.time() * 1000))
        with open(sess, "w", encoding="utf-8") as f:
            json.dump(session, f)
    write_session("busy")
    up = lambda: order(T, R)[0] == R
    try:
        for phase in ("churn", "scan", "turn"):
            ptr[0] = off
            panel.hover = panel.hover_from = None
            panel.lift(T)  # the terminal in front with the band right under it, as keep_under() leaves it
            time.sleep(0.6)
            start_up = up()
            panel.last_scan = time.time() - (12 if phase == "scan" else 0)  # the full scan: 3 s in, or not before 15 s
            n0 = len(calls)
            for i in range(6):  # moved onto the Reply window's visible strip, then still
                ptr[0] = (on[0] - i % 2, on[1])
                time.sleep(0.05)
            t0 = time.time()
            raised_at, drops, was, did_turn = None, [], None, False
            while time.time() - t0 < 10.3:
                now = time.time() - t0
                if phase == "turn" and not did_turn and now >= 3:
                    did_turn = True
                    write_session("idle")
                    fg[0] = P  # elsewhere a moment (any other window; the panel's handle stands in for it)

                    def back():
                        fg[0] = T
                        panel.lift(T)  # on_front() for the terminal coming to the front again
                        panel.stay_over(T)
                    threading.Timer(0.5, back).start()
                u = up()
                if u and raised_at is None:
                    raised_at = round(now, 3)
                if was is not None and u != was:
                    drops.append({"t": round(now, 3), "up": u})
                was = u
                time.sleep(0.02)
            result["phases"][phase] = {
                "start_reply_over_terminal": start_up, "raised_after_s": raised_at,
                "changes": drops, "reply_over_terminal_at_end": up(),
                "stayed_up": raised_at is not None and not any(not d["up"] for d in drops if d["t"] > raised_at),
                "calls": [{"t": round(c["at"] - t0, 3), "call": c["call"], "from": c["from"]} for c in calls[n0:]
                          if c["at"] >= t0]}
        # leave: off all three, nothing clicked: back under the terminal
        n0, t0 = len(calls), time.time()
        was_up = up()
        ptr[0] = off
        back = None
        while time.time() - t0 < 1.5:
            if back is None and not up():
                back = round(time.time() - t0, 3)
            time.sleep(0.01)
        result["phases"]["leave"] = {"band_up_when_left": was_up, "back_under_terminal_after_s": back,
                                     "band_right_under_terminal": bool(panel.beneath(T)),
                                     "calls": [{"t": round(c["at"] - t0, 3), "call": c["call"], "from": c["from"]}
                                               for c in calls[n0:]]}
    finally:
        fg[0] = None
        t.stdin.close()
        t.wait(5)
        panel.hover = None


if __name__ == "__main__":
    main()
