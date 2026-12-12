# Trial for hold_over() / let_down() (agent-panel.pyw) on real windows, none of them ever activated: a stand-in
# panel (a tool window, with or without a stand-in strip it owns) and a stand-in browser, each in a process of its
# own, on screen but cloaked by their own process (DWMWA_CLOAK: in the z-order, never seen), shown with
# SW_SHOWNOACTIVATE. As in the panel, the stand-in panel's process moves its own window from a thread that is not the
# window's. The panel starts right under another program's window (as under a terminal), is held, the browser is
# raised to the top of the ordinary windows (as Windows raises the next foreground), and the panel is let down both
# ways. A minimise of a real terminal in front is not reproduced (that needs a window in the foreground).
# Measured 2026-12-12 with it (Windows 10 19045): HWND_TOPMOST on the panel while another program's window is above it
# makes only its owned windows topmost, the panel keeps its place; HWND_NOTOPMOST on a window not topmost does
# nothing; so hold_over() is surface() (TOPMOST, NOTOPMOST: the band on top of the ordinary windows) then TOPMOST.
# Run: python -I tools/minimise-hold-trial.py   (prints each check; exit code 1 on a failure)
import ctypes, ctypes.wintypes as wt, subprocess, sys, time

WIN = r'''
import ctypes, ctypes.wintypes as wt, sys, threading
u = ctypes.windll.user32; k = ctypes.windll.kernel32; dwm = ctypes.windll.dwmapi
u.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t] + [ctypes.c_int] * 4 + [wt.UINT]
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u.DefWindowProcW.restype = ctypes.c_ssize_t
proc = P(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
class C(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("p", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("i", wt.HINSTANCE),
                ("ic", wt.HICON), ("cu", wt.HANDLE), ("br", wt.HBRUSH), ("m", wt.LPCWSTR), ("n", wt.LPCWSTR)]
c = C(p=proc, i=k.GetModuleHandleW(None), n="ClaudePlusFAHoldTrial", br=6)
u.RegisterClassW(ctypes.byref(c))
u.CreateWindowExW.restype = wt.HWND
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
NOACT, TOOL = 0x08000000, 0x80
def make(ex, x, w, owner):
    h = u.CreateWindowExW(ex, "ClaudePlusFAHoldTrial", "claude-plus-fa hold trial", 0x80000000, x, 100, w, 500, owner, None, None, None)
    dwm.DwmSetWindowAttribute(h, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK: never seen
    u.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE
    return h
if sys.argv[1] == "panel":
    h = make(TOOL | NOACT, 900, 300, None)
    s = make(TOOL | NOACT, 600, 300, h) if sys.argv[2] == "strip" else 0
else:
    h, s = make(NOACT, 200, 900, None), 0
print(h, s, flush=True)
F = 0x13  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
def cmds():  # a thread that is not the window's, as the panel's hook thread
    for line in sys.stdin:
        for c in line.split(","):
            c = c.strip()
            after = {"T": -1, "N": -2}.get(c)
            u.SetWindowPos(h, after if after is not None else int(c), 0, 0, 0, 0, F)
        print("done", flush=True)
    k.ExitProcess(0)
threading.Thread(target=cmds, daemon=True).start()
m = wt.MSG()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
'''

u = ctypes.windll.user32
u.GetWindow.restype = u.GetForegroundWindow.restype = u.GetTopWindow.restype = wt.HWND
u.GetWindow.argtypes = [wt.HWND, wt.UINT]
u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]

HOLD = "T,N,T"  # hold_over(): surface() (TOPMOST, NOTOPMOST), then TOPMOST
DOWN = "N"      # let_down(), any window but a terminal in front: NOTOPMOST


class Win:
    def __init__(self, *a):
        self.p = subprocess.Popen([sys.executable, "-I", "-c", WIN, *a], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True)
        self.h, self.s = [int(x) for x in self.p.stdout.readline().split()]

    def do(self, cmds):
        self.p.stdin.write(cmds + "\n")
        self.p.stdin.flush()
        self.p.stdout.readline()
        time.sleep(0.05)

    def close(self):
        self.p.stdin.close()
        self.p.stdout.close()
        self.p.wait(5)


def topmost(h):
    return bool(u.GetWindowLongW(h, -20) & 0x8)


def above(a, b):
    h = u.GetWindow(a, 2)  # GW_HWNDNEXT
    while h:
        if h == b:
            return True
        h = u.GetWindow(h, 2)
    return False


def first_ordinary():
    """The first visible window that is not topmost: the one Windows' raise of a new foreground puts there."""
    h = u.GetTopWindow(None)
    while h and (not u.IsWindowVisible(h) or topmost(h)):
        h = u.GetWindow(h, 2)
    return h


def next_visible(h):
    """The first visible window below h (hidden ones, an IME window, do not count, as in beneath())."""
    h = u.GetWindow(h, 2)
    while h and not u.IsWindowVisible(h):
        h = u.GetWindow(h, 2)
    return h


fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


fg0 = u.GetForegroundWindow()
for kind in ("strip", "alone"):
    for way in ("over", "under"):
        panel, browser = Win("panel", kind), Win("browser")
        time.sleep(0.2)
        band = [panel.h] + ([panel.s] if panel.s else [])
        try:
            name = "%s, let down %s: " % (kind, way)
            panel.do(str(browser.h))  # the panel right under another program's window, as under the terminal
            check(name + "start under the other window", all(above(browser.h, w) and not topmost(w) for w in band))
            panel.do(HOLD)
            check(name + "held: the panel and what it owns topmost", all(topmost(w) for w in band))
            browser.do("T,N,T,N")  # to the top of the ordinary windows, as Windows raises a new foreground
            check(name + "the other window raised to the top of the ordinary windows", first_ordinary() == browser.h)
            check(name + "the raised window under the held band", all(above(w, browser.h) for w in band))
            if way == "over":
                panel.do(DOWN)
                check(name + "the band over the raised window, nothing topmost",
                      all(above(w, browser.h) and not topmost(w) for w in band))
            else:  # a terminal in front: right under it (the stand-in browser plays it)
                panel.do(DOWN + "," + str(browser.h))
                check(name + "the band right under it, nothing topmost",
                      all(above(browser.h, w) and not topmost(w) for w in band)
                      and next_visible(browser.h) in band)
        finally:
            panel.close()
            browser.close()
check("the foreground never moved", u.GetForegroundWindow() == fg0)
print("%d failed" % len(fails) if fails else "all passed")
sys.exit(1 if fails else 0)
