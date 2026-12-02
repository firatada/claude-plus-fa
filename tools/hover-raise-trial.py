# Trial: a covered panel, screenshot strip or Reply window coming up under a resting pointer, on real windows. The
# repo's agent-panel.pyw runs as a hidden test instance (instance-shots-trial.py: its own mutex and events, a made-up
# profile in %TEMP%, every window cloaked by DWM, so never seen and never in front), with a throwaway window in a
# process of its own, cloaked too, over part of one of them at a time. The real z-order, SetWindowPos and foreground
# are used; only the pointer is scripted (cursor_at), and the window under it is worked out from the real z-order and
# rectangles of these windows alone (window_at), since cloaked windows are not hit by WindowFromPoint and the real
# mouse is never moved. No key is sent, no window of anyone else's is raised, focused or minimised.
#   python tools/hover-raise-trial.py OUT
# OUT gets result.json (first what Windows does with the panel's owned windows when one of them alone is raised or
# put back; then for each target, each step: the z-order of the band and the cover, the foreground before and after,
# the time it took) and <target>-raised.png / <target>-back.png (the band's windows and the cover drawn in the order
# measured). Run without -I: pywebview is a user-site package. The profile is deleted at the end.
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
FLAGS = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE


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


def between(a, b):
    """How many shown windows stand between a (above) and b (below) in the real z-order; None when a is not above b."""
    n, h = 0, user32.GetWindow(a, 2)
    while h:
        if h == b:
            return n
        n += bool(user32.IsWindowVisible(h))
        h = user32.GetWindow(h, 2)
    return None


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-hover-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.join(HERE, "..", "agent-panel.pyw"), wait=0)
    result = {"owned": {}, "targets": {}}
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: act(panel, ns, out, result))
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


def cover(x, y, w, h):
    p = subprocess.Popen([sys.executable, "-I", "-c", COVER, str(x), str(y), str(w), str(h)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    return p, int(p.stdout.readline())


def act(panel, ns, out, result):
    for _ in range(200):  # the pages up, the strip and the Reply window shown
        if (panel.hwnd and panel.page_ready and panel.strip_hwnd and panel.reply_hwnd
                and user32.IsWindowVisible(panel.strip_hwnd) and user32.IsWindowVisible(panel.reply_hwnd)):
            break
        time.sleep(0.1)
    time.sleep(1.5)
    P, S, R = panel.hwnd, panel.strip_hwnd, panel.reply_hwnd
    band = (P, S, R)
    names = {P: "panel", S: "strip", R: "reply"}
    result.update(panel=P, strip=S, reply=R, rects={names[h]: rect(h) for h in band},
                  shown={names[h]: bool(user32.IsWindowVisible(h)) for h in band},
                  owner={names[h]: user32.GetWindow(h, 4) for h in (S, R)})  # GW_OWNER
    real_cloaked = ns["cloaked"]
    mine = set()
    ns["cloaked"] = lambda h: real_cloaked(h) and h not in mine
    ptr = [None]
    ns["cursor_at"] = lambda: ptr[0]
    shown = lambda h: user32.IsWindowVisible(h) and not user32.IsIconic(h)

    def window_at(pt):
        for h in order(*[h for h in tuple(mine) + band if h and shown(h)]):
            r = rect(h)
            if r[0] <= pt[0] < r[2] and r[1] <= pt[1] < r[3]:
                return h
        return None
    ns["window_at"] = window_at

    def surface(h):
        user32.SetWindowPos(h, -1, 0, 0, 0, 0, FLAGS)
        user32.SetWindowPos(h, -2, 0, 0, 0, 0, FLAGS)

    def named(hs, C):
        return [names.get(h, "cover") for h in hs]

    # --- what Windows does with the owned windows (measured before deciding what comes along with what) ---
    c_proc, C = cover(0, 0, 100, 100)
    mine.add(C)
    try:
        def under_cover():
            surface(P)
            surface(C)
            return named(order(C, *band), C)
        o = result["owned"]
        o["start: the band, then the cover over it"] = under_cover()
        for h in (R, S):
            n = names[h]
            under_cover()
            surface(h)
            o["%s alone topmost then not topmost" % n] = named(order(C, *band), C)
            o["%s alone: shown windows between it and the panel" % n] = between(h, P)
            user32.SetWindowPos(h, C, 0, 0, 0, 0, FLAGS)
            o["then %s alone put right under the cover" % n] = named(order(C, *band), C)
        under_cover()
        surface(P)
        o["panel topmost then not topmost"] = named(order(C, *band), C)
        user32.SetWindowPos(P, C, 0, 0, 0, 0, FLAGS)
        o["then the panel put right under the cover"] = named(order(C, *band), C)
        o["then shown windows between the reply window and the panel"] = between(R, P)
    finally:
        c_proc.stdin.close()
        c_proc.wait(5)
        mine.discard(C)

    # --- each window covered in turn: rest comes up, leave goes back, a pass, a click keeps it ---
    rects = {h: rect(h) for h in band}

    def off_point():
        for x in range(0, 4000, 40):
            for y in range(0, 2000, 40):
                if not any(r[0] - 20 <= x < r[2] + 20 and r[1] - 20 <= y < r[3] + 20 for r in rects.values()):
                    return (x, y)

    off = off_point()
    for target in (R, S, P):
        tr = rects[target]
        w, h = tr[2] - tr[0], tr[3] - tr[1]
        # the cover over the target's left 60 %, a little taller than it; its right part stays visible
        c_proc, C = cover(tr[0] - 20, tr[1] - 20, int(w * 0.6) + 20, h + 40)
        mine.add(C)
        steps = result["targets"][names[target]] = {"cover": rect(C), "steps": []}
        try:
            on_target = (tr[2] - max(6, int(w * 0.15)), (tr[1] + tr[3]) // 2)
            if window_at(on_target) != target:  # the visible part is under another band window: a free point
                on_target = next(((x, y) for x in range(tr[2] - 3, tr[0], -7) for y in range(tr[1] + 3, tr[3], 7)
                                  if window_at((x, y)) == target), on_target)
            on_cover = (tr[0] + 10, (tr[1] + tr[3]) // 2)
            others = [hh for hh in band if hh != target]
            on_other = next(((rects[o][0] + rects[o][2]) // 2, (rects[o][1] + rects[o][3]) // 2) for o in others)
            panel.hover = panel.hover_from = None
            surface(P)
            surface(C)
            ptr[0] = off
            time.sleep(0.3)
            up = lambda: order(C, target)[0] == target
            state = {"before": up()}

            def step(name, moves, want_up):
                fg0 = user32.GetForegroundWindow()
                t0, flip = time.time(), None
                for pt, secs in moves:
                    end = time.time() + secs
                    while time.time() < end:
                        ptr[0] = pt
                        if flip is None and up() == want_up and want_up != state["before"]:
                            flip = time.time() - t0
                        time.sleep(0.01)
                fg1 = user32.GetForegroundWindow()
                z = named(order(C, *band), C)
                r = {"step": name, "up": up(), "want_up": want_up, "ok": up() == want_up and fg0 == fg1,
                     "foreground_same": fg0 == fg1, "seconds_to_change": None if flip is None else round(flip, 3),
                     "order": z, "cover_right_above": user32.GetWindow(C, 2) in band and up() is False}
                steps["steps"].append(r)
                state["before"] = up()
                return r

            def jiggle(pt, secs):
                return [((pt[0] + i % 2, pt[1]), 0.05) for i in range(int(secs / 0.05))]

            steps["start"] = named(order(C, *band), C)
            step("rest on its visible part 0.8 s: comes up", jiggle(on_target, 0.8), True)
            shot(out, names[target] + "-raised.png", band, C, names)
            step("onto the cover's place (it is up there), then away: back under the cover",
                 [(on_cover, 0.2), (off, 0.6)], False)
            shot(out, names[target] + "-back.png", band, C, names)
            step("a pass across (0.15 s): nothing", [(on_target, 0.05), ((on_target[0] + 1, on_target[1]), 0.1),
                                                     (off, 0.6)], False)
            step("rest again: comes up", jiggle(on_target, 0.8), True)
            step("on to another of the panel's windows and back: stays up", [(on_other, 0.6), (on_target, 0.3)], True)
            step("away: back under the cover", [(off, 0.6)], False)
            step("rest again: comes up", jiggle(on_target, 0.8), True)
            panel.used = time.time()  # a click on it: on_front() marks it used (follow_front is off here)
            step("clicked, then the pointer leaves: stays up", [(off, 1.0)], True)
            steps["all_ok"] = all(s["ok"] for s in steps["steps"])
        finally:
            c_proc.stdin.close()
            c_proc.wait(5)
            mine.discard(C)
            panel.hover = None
    result["all_ok"] = all(t["all_ok"] for t in result["targets"].values())


def shot(out, name, band, C, names):
    """The band's windows' own pictures (PrintWindow) and the cover (a plain dark window) drawn in the measured
    order, over the box that holds them all."""
    from PIL import Image, ImageDraw
    rs = {h: rect(h) for h in band + (C,) if user32.IsWindowVisible(h)}
    pics = {}
    for h in band:
        if h in rs:
            tmp = os.path.join(out, "_w.png")
            inst.capture(h, tmp)
            pics[h] = Image.open(tmp).convert("RGB")
            os.remove(tmp)
    x0, y0 = min(r[0] for r in rs.values()), min(r[1] for r in rs.values())
    x1, y1 = max(r[2] for r in rs.values()), max(r[3] for r in rs.values())
    canvas = Image.new("RGB", (x1 - x0, y1 - y0), (235, 235, 235))
    d = ImageDraw.Draw(canvas)
    for h in reversed(order(*rs)):
        r = rs[h]
        if h in pics:
            canvas.paste(pics[h], (r[0] - x0, r[1] - y0))
        else:
            d.rectangle([r[0] - x0, r[1] - y0, r[2] - x0 - 1, r[3] - y0 - 1], fill=(48, 53, 64))
            d.text((r[0] - x0 + 12, r[1] - y0 + 12), "covering window", fill=(255, 255, 255))
    canvas.save(os.path.join(out, name))


if __name__ == "__main__":
    main()
