# Trial: a terminal in front minimised (its caption button, its taskbar button) or closed while the band (panel,
# screenshot strip, Reply window) shows: does the band stay as the person saw it just before? On a desktop of its own
# (CreateDesktop), never the maintainer's: the repo's agent-panel.pyw as a test instance (its own mutex and events,
# instance-shots-trial.py's throwaway profile), its foreground, minimise and destroy hooks and keep_under() real.
# Windows, measured here on 2026-12-28: a desktop that is not the input desktop has no foreground window for
# GetForegroundWindow() and refuses every SetForegroundWindow(), but activates a window as it is first shown and
# activates the next window itself when the active one is minimised, hidden or destroyed, with the WinEvents a real
# desktop sends. So each case starts its windows afresh, each new one in front as it opens (the last: the terminal),
# and then minimises or closes that terminal on its own thread; Windows' own choice of the next window is real. The
# instance's GetForegroundWindow() answers the last window the foreground hook reported (noted just before the
# panel's callback runs); its SetForegroundWindow(), refused here, is carried out as a real one would end: that window
# reported in front and raised from here RISE ms later (HWND_TOP, else under the top ordinary window and that window
# under it), never over a topmost window, as a real raise; "risen" in the case's calls says it was.
# Terminals: classic consoles (conhost.exe started directly, a sleeping Python each, sessions of the made-up profile)
# and made-up Windows Terminal windows (class CASCADIA_HOSTING_WINDOW_CLASS, hiding themselves once minimised, as
# Windows Terminal's "minimizeToNotificationArea" does, each owning a 0 x 0 tool window as a pseudo console's).
# The z-order is read every ~2 ms from just before the minimise for 1.5 s: "flash" is a moment one of the band's
# windows was covered by another program's ordinary window that did not cover it just before, other than a terminal in
# front (a terminal in front always stands over the band). Then panel.log's minimise line.
#   python tools/minimise-band-trial.py OUT [--pyw PATH] [--only NAME,...] [--rise MS]   (not -I: pywebview is a
#   user-site package)
# Prints one line per case and writes OUT/result.json. Nothing is clicked or typed; no clipboard is used.
import argparse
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
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
u = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u.GetWindow.restype = wt.HWND
u.GetWindow.argtypes = [wt.HWND, wt.UINT]
u.GetAncestor.restype = wt.HWND
u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
u.GetTopWindow.restype = wt.HWND
u.GetTopWindow.argtypes = [wt.HWND]
u.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u.IsWindowVisible.argtypes = [wt.HWND]
u.IsIconic.argtypes = [wt.HWND]
u.IsWindow.argtypes = [wt.HWND]
u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
k32.GetConsoleWindow.restype = wt.HWND
DESKTOP = "claude-plus-test-min-%d" % os.getpid()
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}  # the inner run has none
SWP = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
SERIAL = __import__("itertools").count(1)  # every file a window or console writes has a name of its own


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wait(cond, secs, step=0.02):
    end = time.time() + secs
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


# (name, terminal kind, scene, how it goes, options); each runs on a desktop of its own with a panel of its own,
# since a desktop that is not the input desktop hands the foreground on only once something holds it
CASES = []
for _kind in ("console", "wt"):
    for _how in ("button", "taskbar", "close"):
        CASES += [("one terminal", _kind, "one", _how, {}), ("three terminals", _kind, "three", _how, {}),
                  ("only a small window under", _kind, "small", _how, {}),
                  ("band covered before", _kind, "covered", _how, {})]
    CASES += [("one terminal, strip and Reply hidden", _kind, "one", "button", {"hide_band": True}),
              ("three terminals, tidy", _kind, "three", "button", {"tidy": True}),
              # the band in front (a click on it, a minimise before), then a terminal opened: not yet a session's
              ("just opened (not yet known)", _kind, "fresh", "button", {"known": False}),
              ("just opened, taskbar", _kind, "fresh", "taskbar", {"known": False}),
              ("just opened, closed", _kind, "fresh", "close", {"known": False})]
# any other program's window right above the band in front
CASES += [("an app window right above the band", "app", "fresh", _how, {"known": False}) for _how in ("button", "close")]


# ---------- the outer process: a desktop of its own per case ----------
class SI(ctypes.Structure):
    _fields_ = ([("cb", wt.DWORD), ("r", wt.LPWSTR), ("desk", wt.LPWSTR), ("title", wt.LPWSTR)]
                + [(n, wt.DWORD) for n in "x y xs ys xc yc fill flags".split()]
                + [("show", wt.WORD), ("cb2", wt.WORD), ("r2", wt.LPVOID), ("i", wt.HANDLE), ("o", wt.HANDLE),
                   ("e", wt.HANDLE)])


class PI(ctypes.Structure):
    _fields_ = [("p", wt.HANDLE), ("t", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


def outer(args):
    u.CreateDesktopW.restype = wt.HANDLE
    u.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID]
    u.CloseDesktop.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    rows = []
    for i, (name, kind, scene, how, opts) in enumerate(CASES):
        if args.only and not any(o in "%s %s %s" % (name, kind, how) for o in args.only.split(",")):
            continue
        desktop = "%s-%d" % (DESKTOP, i)
        desk = u.CreateDesktopW(desktop, None, None, 0, 0x10000000, None)  # GENERIC_ALL
        if not desk:
            sys.exit("CreateDesktop failed: %d" % ctypes.get_last_error())
        cmd = [sys.executable, os.path.abspath(__file__), out, "--inner", "--case", str(i), "--pyw", args.pyw,
               "--rise", str(args.rise)]
        # no standard handles: a conhost.exe given redirected ones runs as a pseudo console, with no window
        si = SI(cb=ctypes.sizeof(SI), desk="WinSta0\\" + desktop)
        pi = PI()
        if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd)), None, None,
                                  False, 0x00000008, None, HERE, ctypes.byref(si), ctypes.byref(pi)):  # DETACHED
            sys.exit("CreateProcess failed: %d" % ctypes.get_last_error())
        if k32.WaitForSingleObject(pi.p, 120000):
            k32.TerminateProcess(wt.HANDLE(pi.p), 1)
            print("case %d did not end in 120 s" % i)
        u.CloseDesktop(desk)
        with open(os.path.join(out, "inner-%d.txt" % i), encoding="utf-8", errors="replace") as f:
            text = f.read()
        lines = [l for l in text.splitlines() if l.startswith(name)]
        print(lines[-1] if lines else "case %d (%s %s %s): no result\n%s" % (i, name, kind, how, text[-3000:]),
              flush=True)
        try:
            with open(os.path.join(out, "case-%d.json" % i)) as f:
                rows.append(json.load(f))
        except (OSError, ValueError):
            pass
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(rows, f, indent=1)
    bad = [r for r in rows if r["verdict"] in ("LOST", "FLASH", "brought up")]
    print("cases: %d, as seen before: %d, not: %d" % (len(rows), len(rows) - len(bad), len(bad)))


# ---------- the inner process, on that desktop ----------
CHILD = "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(900)\n"

WIN = r'''
import ctypes, sys, time, os
from ctypes import wintypes as W
u = ctypes.WinDLL('user32'); k = ctypes.WinDLL('kernel32')
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]; u.DefWindowProcW.restype = ctypes.c_ssize_t
u.CreateWindowExW.restype = W.HWND
u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
u.SetWindowPos.argtypes = [W.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
class WC(ctypes.Structure):
    _fields_ = [('style', W.UINT), ('proc', P), ('a', ctypes.c_int), ('b', ctypes.c_int), ('inst', W.HINSTANCE),
                ('icon', W.HICON), ('cur', W.HANDLE), ('bg', W.HBRUSH), ('menu', W.LPCWSTR), ('cls', W.LPCWSTR)]
kind, x, y, w, h, out = sys.argv[1], *map(int, sys.argv[2:6]), sys.argv[6]
def proc(hw, m, wp, lp):
    if m == 0x0005 and wp == 1 and kind == 'wt':  # WM_SIZE SIZE_MINIMIZED: to the notification area
        u.ShowWindow(hw, 0); return 0
    if m == 0x0002 and lp != 1:
        u.PostQuitMessage(0)
    return u.DefWindowProcW(hw, m, wp, lp)
pr = P(proc)
cls = {'wt': 'CASCADIA_HOSTING_WINDOW_CLASS', 'taskbar': 'TrialTaskbar'}.get(kind, 'TrialApp')
wc = WC(proc=pr, inst=k.GetModuleHandleW(None), cls=cls, bg=6); u.RegisterClassW(ctypes.byref(wc))
ex = 0x88 if kind == 'taskbar' else 0  # topmost tool window, as the taskbar
style = 0x80000000 if kind == 'taskbar' else 0x00CF0000
hw = u.CreateWindowExW(ex, cls, kind, style, x, y, w, h, None, None, wc.inst, None)
if kind == 'wt':  # a pseudo console's window: owned, 0 x 0, a tool window that never activates, shown
    pc = u.CreateWindowExW(0x08000080, cls, 'pc', 0x80000000, 0, 0, 0, 0, hw, None, wc.inst, ctypes.c_void_p(1))
u.ShowWindow(hw, 5)  # SW_SHOW: a new window is activated as it first shows
if kind == 'wt':
    u.ShowWindow(pc, 4)
open(out + '.tmp', 'w').write(str(hw)); os.replace(out + '.tmp', out)
msg = W.MSG()
while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(msg)); u.DispatchMessageW(ctypes.byref(msg))
'''


class Scene:
    """The windows of one case, each a process of its own, each brought up in front as it opens."""

    def __init__(self, folder, fg):
        self.folder, self.fg, self.procs, self.n = folder, fg, [], 0
        self.consoles = []  # (window, session pid, conhost process)
        self.fakes = {}  # session pid -> made-up Windows Terminal window
        self.made = []  # every window of the scene

    def window(self, kind, x, y, w, h):
        self.n += 1
        src = os.path.join(self.folder, "win.py")
        if not os.path.exists(src):
            with open(src, "w") as f:
                f.write(WIN)
        out = os.path.join(self.folder, "w%d.txt" % next(SERIAL))
        p = subprocess.Popen([sys.executable, "-I", src, kind, str(x), str(y), str(w), str(h), out],
                             creationflags=0x08000000, **QUIET)
        self.procs.append(p)
        assert wait(lambda: os.path.exists(out), 10), "no window"
        hw = int(open(out).read())
        self.made.append(hw)
        wait(lambda: self.fg["h"] == hw, 2)
        if kind == "wt":
            self.fakes[p.pid] = hw
        return hw

    def console(self, x, y, w, h):
        """A classic console window (conhost.exe started directly, never handed to Windows Terminal), a sleeping
        Python, shown in front as it opens."""
        self.n += 1
        child = os.path.join(self.folder, "child.py")
        if not os.path.exists(child):
            with open(child, "w") as f:
                f.write(CHILD)
        pidf = os.path.join(self.folder, "c%d.txt" % next(SERIAL))
        old = set(consoles())
        si = subprocess.STARTUPINFO(dwFlags=1, wShowWindow=1)  # SW_SHOWNORMAL: activated as it opens
        host = subprocess.Popen(["conhost.exe", sys.executable, "-I", child, pidf], startupinfo=si)  # no std handles

        def ready():
            try:
                with open(pidf) as f:
                    return f.read()
            except OSError:
                return ""
        assert wait(ready, 15), "no console"
        pid = int(ready())
        # the new console window on this desktop (no AttachConsole here: the panel's thread attaches to consoles)
        hw = wait(lambda: next(iter(set(consoles()) - old), None), 10)
        assert hw, "no console window"
        u.SetWindowPos(hw, 0, x, y, w, h, 0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE
        self.consoles.append((hw, pid, host))
        self.made.append(hw)
        wait(lambda: self.fg["h"] == hw, 2)
        return hw

    def terminal(self, kind, i):
        x, y = 100 + 40 * i, 80 + 30 * i  # left of the panel, overlapping one another
        return self.console(x, y, 900, 600) if kind == "console" else self.window("wt", x, y, 900, 600)

    def sessions(self):
        """{session pid: window} for every terminal of the scene."""
        d = {pid: hw for hw, pid, _ in self.consoles}
        d.update(self.fakes)
        return d

    def close(self):
        for hw, pid, host in self.consoles:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(host.pid)], capture_output=True,
                           stdin=subprocess.DEVNULL)
        for p in self.procs:
            p.kill()
        for p in self.procs + [host for _, _, host in self.consoles]:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass
        wait(lambda: not any(u.IsWindow(h) for h in self.made), 5)
        self.consoles, self.fakes, self.procs, self.made = [], {}, [], []


def consoles():
    """Every classic console window on this desktop."""
    got = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(h, l):
        if class_of(h) == "ConsoleWindowClass":
            got.append(h)
        return True
    u.EnumWindows(each, 0)
    return got


def write_sessions(home, pids):
    """Each pid an open session of the made-up profile: a transcript and a session file."""
    claude = os.path.join(home, ".claude")
    folder = os.path.join(claude, "projects", "C--Windows")
    os.makedirs(folder, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 60))
    for pid in pids:
        sid = str(uuid.UUID(int=pid))
        p = os.path.join(claude, "sessions", "%d.json" % pid)
        if os.path.exists(p):
            continue
        lines = [{"type": "custom-title", "customTitle": "terminal %d" % pid, "sessionId": sid},
                 {"type": "user", "uuid": "u1", "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts,
                  "message": {"role": "user", "content": "hello"}}]
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
        with open(p, "w") as f:
            json.dump({"pid": pid, "sessionId": sid, "cwd": "C:\\Windows", "status": "idle",
                       "startedAt": int((time.time() - 120) * 1000)}, f)


def start_instance(args, base, act):
    """instance-shots-trial.py's run(), the foreground hooks and keep_under() kept real, no window cloaked (nobody
    sees this desktop), the pointer's watch off (the real pointer is on the maintainer's desktop)."""
    ist = load("instance_shots", "instance-shots-trial.py")
    home = ist.made_up_profile(base)
    tmp = os.path.join(base, "tmp")
    os.makedirs(tmp, exist_ok=True)
    for key in ("USERPROFILE", "HOME"):
        os.environ[key] = home
    os.environ["LOCALAPPDATA"] = os.path.join(home, "AppData", "Local")
    os.environ["TEMP"] = os.environ["TMP"] = tmp
    tempfile.tempdir = None
    with open(os.path.join(home, ".claude", "state", "agent-panel", "options.json"), "w") as f:
        json.dump({"dock": "right"}, f)
    with open(args.pyw, encoding="utf-8") as f:
        src = f.read()
    for old, new in (("claude-plus-fa-agent-panel", "claude-plus-test-minband-panel"),
                     ("return shots.start()", "return shots")):
        if old not in src:
            sys.exit("the panel's source has no %r" % old)
        src = src.replace(old, new)
    ns = {"__name__": "test_instance", "__file__": os.path.join(os.path.dirname(args.pyw), "agent-panel.pyw")}
    sys.path.insert(0, os.path.dirname(args.pyw))
    exec(compile(src, args.pyw, "exec"), ns)
    P = ns["Panel"]
    for name in ("follow_links", "watch_clicks", "watch_status", "watch_paste", "show_terminals", "watch_hover",
                 "hide_off_taskbar", "check_keepalive", "watch_update", "check_alerts", "watch_releases"):
        if hasattr(P, name):
            setattr(P, name, lambda self, *a, **k: None)
    P.follow_terminal = lambda self, *a, **k: False
    ns["tray"] = lambda *a, **k: None
    ns["hotkey_loop"] = lambda events: None
    ns["load_voice"] = lambda: None
    ns["wsl_roots"] = lambda: []
    ns["Edge"].__init__ = lambda self, hwnd, screen=None: setattr(self, "screen", screen)
    fg = {"h": 0}
    calls = []  # (ms, what, window)
    real_proc = ns["WINEVENTPROC"]

    def proc_of(f):  # every WinEvent callback the panel makes: a foreground event noted first, on the same thread
        def seen(hk, ev, h, obj, child, thread, ms):
            if ev == 3 and h and obj == 0:
                fg["h"] = h
            return f(hk, ev, h, obj, child, thread, ms)
        return real_proc(seen)
    ns["WINEVENTPROC"] = proc_of
    user32 = ns["user32"]
    real_fg, real_set = user32.GetForegroundWindow, user32.SetForegroundWindow

    def get_fg():
        h = real_fg()
        if h:
            return h
        h = fg["h"]
        return h if h and u.IsWindow(h) and u.IsWindowVisible(h) and not u.IsIconic(h) else 0

    def set_fg(h):
        """Refused on this desktop: carried out as a real one ends, the window in front and raised RISE ms later."""
        h = int(h or 0)
        calls.append((stamp(), "SetForegroundWindow", h))
        if real_set(h):
            return True
        if not h or not u.IsWindow(h):
            return False
        fg["h"] = h

        def rise():  # on top of the ordinary windows, never over a topmost one (the band held), as a real raise
            time.sleep(args.rise / 1000)
            u.SetWindowPos(h, 0, 0, 0, 0, 0, SWP)  # HWND_TOP
            top = top_ordinary()
            if top and top != h:  # refused: under the top ordinary window, then that window under it
                u.SetWindowPos(h, top, 0, 0, 0, 0, SWP)
                u.SetWindowPos(top, h, 0, 0, 0, 0, SWP)
            calls.append((stamp(), "risen" if top_ordinary() == h else "not risen", h))
        threading.Thread(target=rise, daemon=True).start()
        return True
    user32.GetForegroundWindow, user32.SetForegroundWindow = get_fg, set_fg
    fakes = {}
    real_of = ns["window_of"]
    ns["window_of"] = lambda pid: fakes.get(pid) or real_of(pid)
    real_hand = P.hand_on

    def hand_on(self, lost):
        calls.append((stamp(), "hand_on", int(lost or 0)))
        return real_hand(self, lost)
    P.hand_on = hand_on
    panel = P()

    def then():
        try:
            act(panel, ns, home, fg, fakes, calls)
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            k32.SetEvent(wt.HANDLE(ns["QUIT_EVENT"]))
    threading.Thread(target=then, daemon=True).start()
    panel.run()


T0 = [time.perf_counter()]


def stamp():
    return round((time.perf_counter() - T0[0]) * 1000, 1)


def top_ordinary():
    """The top shown window that is not topmost, its root owner when it is an owned one."""
    h = u.GetTopWindow(None)
    while h:
        if u.IsWindowVisible(h) and not u.GetWindowLongW(h, -20) & 0x8:
            return u.GetAncestor(h, 3) or h  # GA_ROOTOWNER
        h = u.GetWindow(h, 2)
    return None


def class_of(h):
    buf = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(h, buf, 64)
    return buf.value


def inner(args):
    out = os.path.abspath(args.out)
    sys.stdout = sys.stderr = open(os.path.join(out, "inner-%d.txt" % args.case), "w", encoding="utf-8")
    base = tempfile.mkdtemp(prefix="claude-plus-test-minband-")
    scenes = []
    try:
        work = os.path.join(base, "work")
        os.makedirs(work)

        def act(panel, ns, home, fg, fakes, calls):
            run_cases(args, panel, ns, home, fg, fakes, calls, work, scenes)
        start_instance(args, base, act)
    finally:
        for s in scenes:
            s.close()
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


def run_cases(args, panel, ns, home, fg, fakes, calls, work, scenes):
    log = os.path.join(home, ".claude", "state", "agent-panel", "panel.log")
    ok = wait(lambda: panel.hwnd and getattr(panel, "stand", None), 30, 0.2)
    print("panel up:", bool(ok), "rise:", args.rise, "ms", flush=True)
    time.sleep(2)
    strip, reply = getattr(panel, "strip_hwnd", None), getattr(panel, "reply_hwnd", None)
    cases = []

    def band_shown():
        return [w for w in (panel.hwnd, strip, reply) if w and u.IsWindowVisible(w)]

    def covers(names):
        """For each band window shown, the other programs' ordinary windows over its visible part."""
        res = {}
        for w in band_shown():
            above, h = [], u.GetWindow(w, 3)  # GW_HWNDPREV
            r, g = ns["window_rect"](w), ns["region_box"](w)
            if g and r:
                r = (r[0] + g[0], r[1] + g[1], r[0] + g[2], r[1] + g[3])
            while h:
                if (not ns["own"](h) and u.IsWindowVisible(h) and not u.IsIconic(h)
                        and not u.GetWindowLongW(h, -20) & 0x8 and not ns["cloaked"](h)):
                    b = ns["window_box"](h)
                    if b and r and b[0] < r[2] and r[0] < b[2] and b[1] < r[3] and r[1] < b[3]:
                        above.append(names.get(h, class_of(h)))
                h = u.GetWindow(h, 3)
            if above:
                res[{panel.hwnd: "panel", strip: "strip", reply: "reply"}[w]] = above
        return res

    def lines():
        try:
            with open(log, encoding="utf-8") as f:
                return [l.rstrip() for l in f if " minimise " in l or "stand-in" in l]
        except OSError:
            return []

    def record(secs, samples, names):
        end, last = time.perf_counter() + secs, None
        while time.perf_counter() < end:
            c = covers(names)
            key = (json.dumps(c, sort_keys=True), fg["h"])
            if key != last:
                samples.append((stamp(), c, names.get(fg["h"], class_of(fg["h"]) if fg["h"] else None)))
                last = key
            time.sleep(0.002)

    def case(name, kind, build, how, known=True, tidy=False, hide_band=False):
        with open(os.path.join(home, ".claude", "claude-plus.local.json"), "w") as f:
            json.dump({"minimize_other_terminals": tidy, "terminals_off_taskbar": False, "keepalive": False,
                       "cache_warning": False, "drive_pause": False, "signup_screen": False}, f)
        hidden = []
        if hide_band:
            for w in (strip, reply):
                if w and u.IsWindowVisible(w):
                    u.ShowWindow(w, 0)
                    hidden.append(w)
        for attempt in range(4):  # Windows does not always activate a new window as it opens: built again
            s = Scene(work, fg)
            scenes.append(s)
            names = {panel.hwnd: "panel", strip: "strip", reply: "reply", panel.stand: "stand-in"}
            t = build(s, names)
            names[t] = "T"
            if wait(lambda: fg["h"] == t, 1):
                break
            print("   (scene again: the terminal did not come in front, %s was)" % names.get(fg["h"], class_of(fg["h"])
                                                                                          if fg["h"] else None), flush=True)
            s.close()
            scenes.remove(s)
        fakes.clear()
        fakes.update(s.fakes)
        if known:
            write_sessions(home, s.sessions())
            wait(lambda: t in set(panel.wins.values()), 15, 0.05)
            time.sleep(0.8)  # find_windows() lifts the band under it; stay_over() settles
            fix = getattr(build, "after", None)
            if fix:
                fix(s, t, names)
                time.sleep(0.3)
        else:
            time.sleep(0.3)  # minimised before the panel's live pass knows it as a session's window
        before = covers(names)
        z_before = zorder(names)
        fg_before = names.get(fg["h"], fg["h"])
        samples = []
        n_lines, n_calls = len(lines()), len(calls)
        T0[0] = time.perf_counter()
        rec = threading.Thread(target=record, args=(1.5, samples, names))
        rec.start()
        time.sleep(0.05)
        if how == "button":
            u.PostMessageW(t, 0x0112, 0xF020, 0)  # WM_SYSCOMMAND SC_MINIMIZE: the caption button, on its own thread
        elif how == "taskbar":
            bar = s.window("taskbar", 0, 1040, 1920, 40)  # a press on the taskbar: it is the window in front first
            names[bar] = "taskbar"
            time.sleep(0.03)
            u.ShowWindow(t, 6)  # then the terminal goes (SW_MINIMIZE)
        elif how == "close":
            u.PostMessageW(t, 0x0010, 0, 0)  # WM_CLOSE: the console and its Python end
        rec.join()
        time.sleep(max(0.0, ns["MIN_NOTE_WAIT"] + 0.4 - 1.45))
        new = lines()[n_lines:]
        after = covers(names)
        # the terminal that went is left out: its going shows what it covered, as it should
        was = {(k, x) for k, v in before.items() for x in v if x != "T"}

        def bad(c, front):  # covered by what did not cover it before, other than a terminal in front
            return {(k, y) for k, v in c.items() for y in v
                    if y != "T" and (k, y) not in was and not (y == front and y.startswith("T"))}
        flashes = [x for x in samples if bad(x[1], x[2])]
        now = {(k, x) for k, v in after.items() for x in v if x != "T"}
        spans = []  # how long each moment of a covered band lasted, in ms
        for a_, b_ in zip(samples, samples[1:] + [(stamp(), {}, None)]):
            if bad(a_[1], a_[2]):
                spans.append(round(b_[0] - a_[0], 1))
        if bad(after, names.get(fg["h"], fg["h"])):
            verdict = "LOST"
        elif flashes:
            verdict = "FLASH"
        elif was - now:
            verdict = "brought up"
        else:
            verdict = "kept" if not was else "left covered"
        row = {"case": name, "terminal": kind, "how": how, "known": known, "tidy": tidy, "band": len(band_shown()),
               "before": before, "after": after, "verdict": verdict,
               "flash_ms": [flashes[0][0], sum(spans)] if flashes else None, "z_before": z_before,
               "front_before": fg_before, "gone": bool(not u.IsWindow(t) or u.IsIconic(t) or not u.IsWindowVisible(t)),
               "samples": samples[:40], "calls": [(c[0], c[1], names.get(c[2], c[2])) for c in calls[n_calls:]],
               "log": new}
        cases.append(row)
        print("%-34s %-7s %-7s %-12s front=%s gone=%s before=%s after=%s flash=%s calls=%s | %s" % (
            name, kind, how, verdict, fg_before, row["gone"], before or "-", after or "-", row["flash_ms"],
            [c[1][:4] + ":" + str(c[2]) for c in row["calls"]], new[-1][20:] if new else "-"), flush=True)
        s.close()
        scenes.remove(s)
        for w in hidden:
            u.ShowWindow(w, 4)
        time.sleep(0.3)

    def zorder(names):
        h, res = u.GetTopWindow(None), []
        while h:
            if h in names and u.IsWindowVisible(h) and not u.IsIconic(h):
                res.append(names[h])
            h = u.GetWindow(h, 2)
        return res

    def big(s, names):
        h = s.window("app", 0, 0, 1920, 1040)  # a browser over the whole work area
        names[h] = "big"
        return h

    def one(kind):
        def build(s, names):
            big(s, names)
            return s.terminal(kind, 0)
        return build

    def several(kind, n):
        def build(s, names):
            big(s, names)
            for i in range(n - 1, 0, -1):
                names[s.terminal(kind, i)] = "T%d" % (i + 1)
            return s.terminal(kind, 0)
        return build

    def small_only(kind):
        def build(s, names):
            h = s.window("app", 200, 700, 500, 250)  # an ordinary window that does not reach the band
            names[h] = "small"
            return s.terminal(kind, 0)
        return build

    def fresh(kind):  # the band in front of the browser, then a new window (a terminal not yet known) over it
        def build(s, names):
            big(s, names)
            panel.surface()
            time.sleep(0.2)
            return s.window("app", 100, 80, 900, 600) if kind == "app" else s.terminal(kind, 0)
        return build

    def covered(kind):  # the browser right under the terminal, over the band, before the minimise
        held = {}

        def build(s, names):
            held["big"] = big(s, names)
            return s.terminal(kind, 0)

        def after(s, t, names):
            u.SetWindowPos(held["big"], t, 0, 0, 0, 0, SWP)
        build.after = after
        return build

    name, kind, scene, how, opts = CASES[args.case]
    build = {"one": one, "three": lambda k: several(k, 3), "small": small_only, "covered": covered,
             "fresh": fresh}[scene](kind)
    try:
        case(name, kind, build, how, **opts)
    finally:
        if cases:
            with open(os.path.join(os.path.abspath(args.out), "case-%d.json" % args.case), "w") as f:
                json.dump(cases[0], f, indent=1)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--inner", action="store_true")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    a.add_argument("--only")
    a.add_argument("--case", type=int)
    a.add_argument("--rise", type=int, default=15)
    args = a.parse_args()
    args.pyw = os.path.abspath(args.pyw)
    (inner if args.inner else outer)(args)


if __name__ == "__main__":
    main()
