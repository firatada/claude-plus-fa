# Trial: Show Desktop takes every Field Agents window away at the first press, and they stay away until the person's
# own call (toggle(), the tray icon's click) brings them back where they were. On a desktop of its own per case
# (CreateDesktop), never the maintainer's: the repo's agent-panel.pyw as a test instance in a made-up profile
# (tools/minimise-band-trial.py's Scene and start_instance(), its foreground, minimise and destroy hooks real).
# There is no Explorer on such a desktop, so the shell's own Show Desktop cannot be pressed here, and it is never
# pressed on the maintainer's screen. Stood in for: a window of class "Progman" over the whole screen that pins
# itself to the bottom as the real one stays there (WM_WINDOWPOSCHANGING), raised to the top on request as Show
# Desktop is taken to raise it (an assumption: whether Windows 10 raises Progman or a WorkerW, and when against the
# minimise event, is not seen; panel.log's "show desktop:" lines from the maintainer's own press say it); the press
# itself is what note_act() would note (panel.arm_desktop(how), called from here), never a key or a click.
# Cases: the button (an armed press, the terminal in front minimised as panel.log showed on 2026-12-29, the desktop
# raised 30 ms later), a raise alone (a WorkerW shown over everything, no press seen: Windows 11's peek click, a
# button of another class), Win+M (armed, the windows minimised, nothing raised), and three that must leave the band
# where it is: the last window minimised by hand, the desktop clicked at rest (activated, staying at the bottom), a
# folder opened. After a taking, it must stay away through: the desktop sinking with a folder opened, the terminal
# restored, a new terminal opened and minimised, update_strip(), show_alert(), push(), the pointer resting where the
# panel was, the press made again (the desktop raised and sunk); then toggle() brings it back where it was.
#   python tools/show-desktop-trial.py OUT [--pyw PATH] [--only NAME,...]   (not -I: pywebview is a user-site package)
# --pyw a copy of the code before the fix shows its first press: the band on screen over the raised desktop.
# Prints one line per case and writes OUT/result.json. Nothing is clicked or typed; no clipboard is used.
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import importlib.util

_spec = importlib.util.spec_from_file_location("minimise_band", os.path.join(HERE, "minimise-band-trial.py"))
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)
u, k32, wait, class_of, SI, PI = mb.u, mb.k32, mb.wait, mb.class_of, mb.SI, mb.PI
DESKTOP = "claude-plus-test-showdesk-%d" % os.getpid()
SWP = 0x0001 | 0x0002 | 0x0010
WM_APP = 0x8000

CASES = [("button", True), ("raise only", True), ("win+m", True),
         ("minimised by hand", False), ("desktop clicked", False), ("folder opened", False)]

# a window of a given class: "Progman" pins itself to the bottom (WM_APP raises it, WM_APP+1 sinks it again,
# WM_APP+2 shows it afresh so Windows activates it where it stands); any other class an ordinary one
DESK = r'''
import ctypes, sys, os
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
class WP(ctypes.Structure):
    _fields_ = [('hwnd', W.HWND), ('after', W.HWND), ('x', ctypes.c_int), ('y', ctypes.c_int), ('cx', ctypes.c_int),
                ('cy', ctypes.c_int), ('flags', W.UINT)]
cls, x, y, w, h, out = sys.argv[1], *map(int, sys.argv[2:6]), sys.argv[6]
pinned = [cls == 'Progman']
def proc(hw, m, wp, lp):
    if m == 0x0046 and pinned[0]:  # WM_WINDOWPOSCHANGING: the desktop stays the bottom window
        p = ctypes.cast(lp, ctypes.POINTER(WP)).contents
        p.after, p.flags = 1, p.flags & ~0x0004  # HWND_BOTTOM, not SWP_NOZORDER
        return 0
    if m == 0x8000:
        pinned[0] = False; u.SetWindowPos(hw, 0, 0, 0, 0, 0, 0x13); return 0  # raised: HWND_TOP, not activated
    if m == 0x8001:
        pinned[0] = True; u.SetWindowPos(hw, 1, 0, 0, 0, 0, 0x13); return 0  # sunk: HWND_BOTTOM
    if m == 0x8002:
        u.ShowWindow(hw, 0); u.ShowWindow(hw, 5); return 0  # shown afresh: Windows activates it
    if m == 0x0002 and lp != 1:
        u.PostQuitMessage(0)
    return u.DefWindowProcW(hw, m, wp, lp)
pr = P(proc)
wc = WC(proc=pr, inst=k.GetModuleHandleW(None), cls=cls, bg=2); u.RegisterClassW(ctypes.byref(wc))
style = 0x80000000 if cls in ('Progman', 'WorkerW') else 0x00CF0000  # WS_POPUP: the desktop, else an ordinary window
hw = u.CreateWindowExW(0, cls, cls, style, x, y, w, h, None, None, wc.inst, None)
if cls == 'Progman':
    u.CreateWindowExW(0, 'Static', 'SHELLDLL_DefView', 0x50000000, 0, 0, w, h, hw, None, wc.inst, None)
u.ShowWindow(hw, 5)
open(out + '.tmp', 'w').write(str(hw)); os.replace(out + '.tmp', out)
msg = W.MSG()
while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(msg)); u.DispatchMessageW(ctypes.byref(msg))
'''


class Scene(mb.Scene):
    def shell(self, cls, x=0, y=0, w=1920, h=1080):
        """A window of class cls (DESK), a process of its own, shown (and activated) as it opens."""
        src = os.path.join(self.folder, "desk.py")
        if not os.path.exists(src):
            with open(src, "w") as f:
                f.write(DESK)
        out = os.path.join(self.folder, "d%d.txt" % next(mb.SERIAL))
        p = subprocess.Popen([sys.executable, "-I", src, cls, str(x), str(y), str(w), str(h), out],
                             creationflags=0x08000000, **mb.QUIET)
        self.procs.append(p)
        assert wait(lambda: os.path.exists(out), 10), "no window"
        hw = int(open(out).read())
        self.made.append(hw)
        wait(lambda: self.fg["h"] == hw, 2)
        return hw


def outer(args):
    u.CreateDesktopW.restype = wt.HANDLE
    u.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID]
    u.CloseDesktop.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    rows = []
    for i, (name, _) in enumerate(CASES):
        if args.only and name not in args.only.split(","):
            continue
        desktop = "%s-%d" % (DESKTOP, i)
        desk = u.CreateDesktopW(desktop, None, None, 0, 0x10000000, None)  # GENERIC_ALL
        if not desk:
            sys.exit("CreateDesktop failed: %d" % ctypes.get_last_error())
        cmd = [sys.executable, os.path.abspath(__file__), out, "--inner", "--case", str(i), "--pyw", args.pyw]
        si = SI(cb=ctypes.sizeof(SI), desk="WinSta0\\" + desktop)
        pi = PI()
        if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd)), None, None,
                                  False, 0x00000008, None, HERE, ctypes.byref(si), ctypes.byref(pi)):  # DETACHED
            sys.exit("CreateProcess failed: %d" % ctypes.get_last_error())
        if k32.WaitForSingleObject(pi.p, 180000):
            k32.TerminateProcess(wt.HANDLE(pi.p), 1)
            print("case %d did not end in 180 s" % i)
        u.CloseDesktop(desk)
        try:
            with open(os.path.join(out, "case-%d.json" % i)) as f:
                row = json.load(f)
            rows.append(row)
            print("%-18s first=%-9s expected=%-5s ok=%s stays=%s back=%s | %s" % (
                name, row["first"], "away" if row["take"] else "kept", row["ok"], row.get("stays"), row.get("back"),
                " / ".join(row["log"])[-300:]), flush=True)
        except (OSError, ValueError):
            with open(os.path.join(out, "inner-%d.txt" % i), encoding="utf-8", errors="replace") as f:
                print("case %d (%s): no result\n%s" % (i, name, f.read()[-3000:]), flush=True)
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(rows, f, indent=1)
    print("cases: %d, as wanted: %d" % (len(rows), sum(1 for r in rows if r["ok"])))


def inner(args):
    out = os.path.abspath(args.out)
    sys.stdout = sys.stderr = open(os.path.join(out, "inner-%d.txt" % args.case), "w", encoding="utf-8")
    base = tempfile.mkdtemp(prefix="claude-plus-test-showdesk-")
    scenes = []
    args.rise = 15
    try:
        work = os.path.join(base, "work")
        os.makedirs(work)

        def act(panel, ns, home, fg, fakes, calls):
            run_case(args, panel, ns, home, fg, fakes, work, scenes)
        mb.start_instance(args, base, act)
    finally:
        for s in scenes:
            s.close()
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


def run_case(args, panel, ns, home, fg, fakes, work, scenes):
    name, take = CASES[args.case]
    log = os.path.join(home, ".claude", "state", "agent-panel", "panel.log")
    ok = wait(lambda: panel.hwnd and getattr(panel, "stand", None), 30, 0.2)
    print("panel up:", bool(ok), flush=True)
    time.sleep(2)
    strip, reply = getattr(panel, "strip_hwnd", None), getattr(panel, "reply_hwnd", None)
    band = [w for w in (panel.hwnd, strip, reply) if w and u.IsWindowVisible(w)]
    s = Scene(work, fg)
    scenes.append(s)
    prog = s.shell("Progman")  # the desktop first, at the bottom; shown, it is activated: the desktop in front at rest
    time.sleep(0.6)

    def lines():
        try:
            with open(log, encoding="utf-8") as f:
                return [l.rstrip()[20:] for l in f if "show desktop:" in l]
        except OSError:
            return []

    def above(w, other):  # w stands above other in the z-order
        h = u.GetWindow(other, 3)  # GW_HWNDPREV
        while h:
            if h == w:
                return True
            h = u.GetWindow(h, 3)
        return False

    def on_screen():
        """The band windows shown and not under a raised desktop (what the person sees)."""
        desks = [d for d in (prog, getattr(s, "worker", None)) if d and u.IsWindowVisible(d)]
        return [w for w in band if u.IsWindowVisible(w) and all(above(w, d) for d in desks)]

    def shown_ever(secs, step=0.01):
        """Any band window on screen at a look over secs: what came back by itself, even for a moment."""
        end = time.time() + secs
        while time.time() < end:
            if on_screen():
                return True
            time.sleep(step)
        return bool(on_screen())

    arm = getattr(panel, "arm_desktop", None)  # the code before the fix has none
    row = {"case": name, "take": take, "pyw": args.pyw}
    if name in ("button", "raise only", "win+m"):
        big = s.window("app", 0, 0, 1920, 1040)
        t = s.terminal("wt", 0)
        fakes.update(s.fakes)
        mb.write_sessions(home, s.sessions())
        wait(lambda: t in set(panel.wins.values()), 15, 0.05)
        time.sleep(0.8)
    elif name == "minimised by hand":
        t = s.terminal("wt", 0)
        fakes.update(s.fakes)
        mb.write_sessions(home, s.sessions())
        wait(lambda: t in set(panel.wins.values()), 15, 0.05)
        time.sleep(0.8)
    rect = ns["window_rect"](panel.hwnd)
    row["before"] = len(on_screen())
    n0 = len(lines())
    if name == "button":
        if arm:
            arm("button")  # the press, as note_act() notes it
        u.PostMessageW(t, 0x0112, 0xF020, 0)  # the terminal in front minimised (WM_SYSCOMMAND SC_MINIMIZE)
        time.sleep(0.03)
        u.PostMessageW(prog, WM_APP, 0, 0)  # the desktop raised
    elif name == "raise only":
        s.worker = s.shell("WorkerW")  # shown over everything and activated, no press seen
    elif name == "win+m":
        if arm:
            arm("win+m")
        for w in (t, big):
            u.PostMessageW(w, 0x0112, 0xF020, 0)
            time.sleep(0.02)
    elif name == "minimised by hand":
        u.PostMessageW(t, 0x0112, 0xF020, 0)
    elif name == "desktop clicked":
        u.PostMessageW(prog, WM_APP + 2, 0, 0)  # activated where it stands, at the bottom
    elif name == "folder opened":
        s.shell("CabinetWClass", 300, 100, 1400, 800)
    time.sleep(1.5)
    away = not on_screen()
    row["first"] = "away" if away else "on screen"
    row["hidden"] = not panel.visible
    row["ok"] = away == take
    if take:
        steps = {}

        def step(label, do, secs=0.8):
            try:
                do()
            except Exception as e:  # what a step could not do is said, never taken for a pass
                steps[label] = "error: %r" % e
                return
            steps[label] = "SHOWN" if shown_ever(secs) else "away"
        step("desktop sunk, folder opened", lambda: (u.PostMessageW(prog, WM_APP + 1, 0, 0),
                                                     getattr(s, "worker", None) and u.ShowWindow(s.worker, 0),
                                                     s.shell("CabinetWClass", 300, 100, 1400, 800)))
        step("terminal restored", lambda: u.ShowWindow(t, 9))
        step("new terminal opened and minimised",
             lambda: (time.sleep(0.2), u.PostMessageW(s.terminal("wt", 1), 0x0112, 0xF020, 0)))
        step("update_strip", panel.update_strip)
        step("show_alert", lambda: (setattr(panel, "alert_ids", [next(iter(panel.wins), None)] if panel.wins else []),
                                    panel.show_alert()))
        step("push", lambda: panel.push(force=True))
        mid = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2) if rect else (1800, 500)
        step("pointer resting where the panel was",
             lambda: [panel.hover_turn(time.time(), mid) or time.sleep(0.2) for _ in range(8)])
        step("pressed again", lambda: (arm and arm("button"), u.PostMessageW(prog, WM_APP, 0, 0), time.sleep(0.1),
                                       u.PostMessageW(prog, WM_APP + 1, 0, 0)))
        row["steps"] = steps
        row["stays"] = all(v == "away" for v in steps.values())
        panel.events.put("toggle:%.3f" % time.time())  # the person's own call: the tray menu's Show or Hide
        back = wait(lambda: panel.visible and u.IsWindowVisible(panel.hwnd), 5)
        time.sleep(0.8)
        row["back"] = bool(back) and ns["window_rect"](panel.hwnd) == rect and len(
            [w for w in band if u.IsWindowVisible(w)]) == len(band)
        row["breath_on"] = bool(getattr(getattr(panel, "breath", None), "on", False))
    row["log"] = lines()[n0:]
    print(json.dumps(row), flush=True)
    with open(os.path.join(os.path.abspath(args.out), "case-%d.json" % args.case), "w") as f:
        json.dump(row, f, indent=1)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--inner", action="store_true")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    a.add_argument("--only")
    a.add_argument("--case", type=int)
    args = a.parse_args()
    args.pyw = os.path.abspath(args.pyw)
    (inner if args.inner else outer)(args)


if __name__ == "__main__":
    main()
