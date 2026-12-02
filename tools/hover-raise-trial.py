# Trial: the covered panel coming up under a resting pointer, on real windows. The repo's agent-panel.pyw runs as a
# hidden test instance (instance-shots-trial.py: its own mutex and events, a made-up profile in %TEMP%, every window
# cloaked by DWM, so never seen and never in front), with a throwaway window in a process of its own, cloaked too,
# over the panel's left part. The real z-order, SetWindowPos and foreground are used; only the pointer is scripted
# (cursor_at), and the window under it is worked out from the real z-order and rectangles of these windows alone
# (window_at), since cloaked windows are not hit by WindowFromPoint and the real mouse is never moved. No key is sent,
# no window of anyone else's is raised, focused or minimised.
#   python tools/hover-raise-trial.py OUT
# OUT gets result.json (each step: the z-order of panel and cover, the foreground before and after, the time it took)
# and raised.png / back.png (the panel and the cover drawn in the order measured). Run without -I: pywebview is a
# user-site package. The profile is deleted at the end.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)
user32 = ctypes.windll.user32
user32.GetWindow.restype = user32.GetTopWindow.restype = wt.HWND
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetTopWindow.argtypes = [wt.HWND]

COVER = r'''
import ctypes, ctypes.wintypes as wt, sys, threading
u = ctypes.windll.user32; k = ctypes.windll.kernel32; g = ctypes.windll.gdi32; d = ctypes.windll.dwmapi
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u.DefWindowProcW.restype = ctypes.c_ssize_t
proc = P(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))
class C(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("p", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("i", wt.HINSTANCE),
                ("ic", wt.HICON), ("cu", wt.HANDLE), ("br", wt.HBRUSH), ("m", wt.LPCWSTR), ("n", wt.LPCWSTR)]
g.CreateSolidBrush.restype = wt.HBRUSH
c = C(p=proc, i=k.GetModuleHandleW(None), n="ClaudePlusTestHoverCover", br=g.CreateSolidBrush(0x00403530))
u.RegisterClassW(ctypes.byref(c))
u.CreateWindowExW.restype = wt.HWND
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
x, y, w, h = map(int, sys.argv[1:5])
# a popup that never activates and has no taskbar button (WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
hw = u.CreateWindowExW(0x08000000 | 0x80, "ClaudePlusTestHoverCover", "claude-plus-test hover cover", 0x80000000,
                       x, y, w, h, None, None, None, None)
d.DwmSetWindowAttribute(wt.HWND(hw), 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK before it ever shows
u.ShowWindow(hw, 4)  # SW_SHOWNOACTIVATE
u.SetWindowPos(hw, -1, 0, 0, 0, 0, 0x13); u.SetWindowPos(hw, -2, 0, 0, 0, 0, 0x13)  # top of the ordinary windows
print(hw, flush=True)
threading.Thread(target=lambda: (sys.stdin.read(), k.ExitProcess(0)), daemon=True).start()
m = wt.MSG()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
'''


def rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def order(*hs):
    """The given windows, top first, as they stand in the real z-order."""
    out, h = [], user32.GetTopWindow(None)
    while h:
        if h in hs:
            out.append(h)
        h = user32.GetWindow(h, 2)
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-hover-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.join(HERE, "..", "agent-panel.pyw"), wait=0)
    result = {"steps": []}
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: act(panel, ns, out, result))
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


def act(panel, ns, out, result):
    for _ in range(150):  # the page up and placed
        if panel.hwnd and panel.page_ready:
            break
        time.sleep(0.1)
    time.sleep(1.5)
    P = panel.hwnd
    pr = rect(P)
    cov = subprocess.Popen([sys.executable, "-I", "-c", COVER, str(pr[0] - 300), str(pr[1] + 150), "440", "400"],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        C = int(cov.stdout.readline())
        mine = {C}
        real_cloaked = ns["cloaked"]
        ns["cloaked"] = lambda h: real_cloaked(h) and h not in mine
        ptr = [None]
        ns["cursor_at"] = lambda: ptr[0]
        shown = lambda h: user32.IsWindowVisible(h) and not user32.IsIconic(h)

        def window_at(pt):
            cand = [h for h in (C, P, panel.strip_hwnd, panel.reply_hwnd) if h and shown(h)]
            for h in order(*cand):
                r = rect(h)
                if r[0] <= pt[0] < r[2] and r[1] <= pt[1] < r[3]:
                    return h
            return None
        ns["window_at"] = window_at
        panel.surface()  # the test panel over everything ordinary, then the cover over it: the cover is right above
        user32.SetWindowPos(C, -1, 0, 0, 0, 0, 0x13)
        user32.SetWindowPos(C, -2, 0, 0, 0, 0, 0x13)
        on_panel, on_cover, off = (pr[2] - 40, pr[1] + 60), (pr[0] + 40, pr[1] + 300), (pr[0] - 600, pr[1] + 300)
        up = lambda: order(C, P)[0] == P

        def step(name, moves, want_up, wait):
            fg0 = user32.GetForegroundWindow()
            t0, flip = time.time(), None
            for pt, secs in moves:
                end = time.time() + secs
                while time.time() < end:
                    ptr[0] = pt
                    if flip is None and up() == want_up and want_up != before:
                        flip = time.time() - t0
                    time.sleep(0.01)
            end = time.time() + wait
            while time.time() < end:
                if flip is None and up() == want_up and want_up != before:
                    flip = time.time() - t0
                time.sleep(0.01)
            fg1 = user32.GetForegroundWindow()
            r = {"step": name, "panel_up": up(), "want_up": want_up, "ok": up() == want_up and fg0 == fg1,
                 "foreground_same": fg0 == fg1, "fg_before": fg0, "fg_after": fg1,
                 "seconds_to_change": None if flip is None else round(flip, 3),
                 "cover_right_above_panel": panel.above_panel() == C, "hover_state": bool(panel.hover)}
            result["steps"].append(r)
            return r

        def jiggle(pt, secs):
            return [((pt[0] + i % 2, pt[1]), 0.05) for i in range(int(secs / 0.05))]

        result.update(panel=P, cover=C, panel_rect=pr, cover_rect=rect(C), order_at_start=order(C, P))
        ptr[0] = off
        time.sleep(0.3)
        before = up()
        step("rest on the panel's visible part 0.8 s: comes up", jiggle(on_panel, 0.8), True, 0)
        shot(out, "raised.png", P, C, panel)
        before = up()
        step("pointer onto the panel's covered part (the panel is up there), then away: back under the cover", [(on_cover, 0.2), (off, 0.6)], False, 0)
        shot(out, "back.png", P, C, panel)
        before = up()
        step("a pass across (0.15 s): nothing", [(on_panel, 0.05), ((on_panel[0] + 1, on_panel[1]), 0.1), (off, 0.6)],
             False, 0)
        step("rest again: comes up", jiggle(on_panel, 0.8), True, 0)
        panel.used = time.time()  # a click on the panel: on_front() marks it used (follow_front is off here)
        before = up()
        step("clicked, then the pointer leaves: stays up", [(off, 1.0)], True, 0)
        result["all_ok"] = all(s["ok"] for s in result["steps"])
    finally:
        cov.stdin.close()
        cov.wait(5)


def shot(out, name, P, C, panel):
    """The panel's own picture (PrintWindow) and the cover (a plain dark window) drawn in the measured order."""
    from PIL import Image, ImageDraw
    pr, cr = rect(P), rect(C)
    tmp = os.path.join(out, "_panel.png")
    inst.capture(P, tmp)
    pim = Image.open(tmp).convert("RGB")
    os.remove(tmp)
    x0, y0 = min(pr[0], cr[0]), min(pr[1], cr[1])
    x1, y1 = max(pr[2], cr[2]), max(pr[3], cr[3])
    canvas = Image.new("RGB", (x1 - x0, y1 - y0), (235, 235, 235))
    d = ImageDraw.Draw(canvas)

    def draw(h):
        if h == P:
            canvas.paste(pim, (pr[0] - x0, pr[1] - y0))
        else:
            d.rectangle([cr[0] - x0, cr[1] - y0, cr[2] - x0 - 1, cr[3] - y0 - 1], fill=(48, 53, 64))
            d.text((cr[0] - x0 + 12, cr[1] - y0 + 12), "covering window", fill=(255, 255, 255))
    for h in reversed(order(C, P)):
        draw(h)
    canvas.save(os.path.join(out, name))


if __name__ == "__main__":
    main()
