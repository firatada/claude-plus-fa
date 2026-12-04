# Trial: which window gets a press and a drag made in the Reply window (its text, its head), with the screenshot strip
# beside it; a second head drag 50 ms after the first is the case reported 2026-12-04 (the strip moved alone). The
# repo's agent-panel.pyw runs as instance-shots-trial.py's hidden test instance (its own mutex and events, a made-up
# profile in %TEMP%, every window cloaked by DWM). Mouse messages are posted to that instance's own WebView2 windows
# only (never SendInput: the real pointer never moves, nothing of the maintainer's is clicked, focused or raised); the
# physical button the panel polls (GetAsyncKeyState) is played by a stand-in held while the scripted button is down.
#   python tools/strip-drag-trial.py OUT
# OUT gets result.json: the windows' rectangles, regions and z-order; per scenario what each page heard (pointer
# events), whether strip_press() ran and from which page, whether the strip or the reply window moved, and the mouse
# capture of the WebView2 thread at each step. Run without -I: pywebview is a user-site package.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)
user32 = ctypes.windll.user32
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]


class GTI(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND),
                ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


def rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return [r.left, r.top, r.right, r.bottom]


def kids(top):
    out = []

    def cb(h, _):
        b = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(h, b, 256)
        out.append((h, b.value, user32.GetWindowThreadProcessId(h, None), rect(h)))
        return True
    user32.EnumChildWindows(top, ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
    return out


def capture_of(tid):
    g = GTI()
    g.cbSize = ctypes.sizeof(GTI)
    user32.GetGUIThreadInfo(tid, ctypes.byref(g))
    return g.hwndCapture or 0


LOG_JS = """(() => { if (window.__ev) return; window.__ev = [];
  for (const t of ["pointerdown", "pointermove", "pointerup", "lostpointercapture"])
    addEventListener(t, e => { if (t !== "pointermove" || e.buttons) window.__ev.push([t, Math.round(e.clientX), Math.round(e.clientY), e.buttons]); }, true);
})()"""


class Button:
    """GetAsyncKeyState's and GetCursorPos's stand-ins: the primary button held while the scripted press lasts, the
    pointer where the script put it (the real pointer never moves)."""
    def __init__(self, real):
        self.real, self.down, self.pt = real, False, (0, 0)

    def GetCursorPos(self, ref):
        ref._obj.x, ref._obj.y = self.pt
        return 1

    def __getattr__(self, name):
        return getattr(self.real, name)

    def GetAsyncKeyState(self, vk):
        if vk in (0x01, 0x02):
            return -32768 if self.down else 0
        return self.real.GetAsyncKeyState(vk)


def act(panel, ns, result):
    for _ in range(300):
        if (panel.strip_hwnd and panel.reply_hwnd and user32.IsWindowVisible(panel.strip_hwnd)
                and user32.IsWindowVisible(panel.reply_hwnd)):
            break
        time.sleep(0.1)
    time.sleep(3)
    S, R = panel.strip_hwnd, panel.reply_hwnd
    btn = Button(ns["user32"])
    ns["user32"] = btn
    presses = []
    real_press = panel.strip_press

    def press_logged():
        presses.append(round(time.time(), 3))
        return real_press()
    panel.strip_press = press_logged

    def widget(top):
        """The window real input over the page lands in (the topmost child at its middle, WebView2's own)."""
        ks = [k for k in kids(top) if k[1] == "Chrome_RenderWidgetHostHWND"]
        return ks[0] if ks else None
    sw, rw = widget(S), widget(R)
    result["windows"] = {"strip": rect(S), "reply": rect(R),
                         "strip_children": [(k[1], k[3]) for k in kids(S)],
                         "reply_children": [(k[1], k[3]) for k in kids(R)],
                         "same_input_thread": bool(sw and rw and sw[2] == rw[2])}
    tid = sw[2]
    for w in (panel.strip, panel.reply):
        w.evaluate_js(LOG_JS)

    def logs():
        out = {}
        for k, w in (("strip", panel.strip), ("reply", panel.reply)):
            out[k] = json.loads(w.evaluate_js("JSON.stringify(window.__ev.splice(0))"))
        return out

    def post(h, msg, x, y, held):
        user32.PostMessageW(h, msg, 0x0001 if held else 0, (y << 16) | (x & 0xFFFF))

    def drag(target, x, y, dy, steps=12, hold=0.02, dx=0, settle=0.4):
        """A press at client (x, y) of target's widget, the pointer moved (dx, dy) on the screen in steps, released.
        Each message is posted at the pointer's place in the widget as it stands then (a window moving under a still
        pointer gets it at another place, as with a real mouse)."""
        h = target[0]
        r = rect(h)
        sx, sy = r[0] + x, r[1] + y
        caps, mid = [], None

        def at(px, py, msg, held):
            btn.pt = (px, py)
            q = rect(h)
            post(h, msg, px - q[0], py - q[1], held)
        at(sx, sy, 0x0200, False)
        time.sleep(0.05)
        btn.down = True
        at(sx, sy, 0x0201, True)
        time.sleep(0.1)
        caps.append(capture_of(tid))
        for i in range(1, steps + 1):
            at(sx + dx * i // steps, sy + dy * i // steps, 0x0200, True)
            time.sleep(hold)
        time.sleep(0.15)
        caps.append(capture_of(tid))
        mid = {"strip": rect(S), "reply": rect(R)}
        btn.down = False
        at(sx + dx, sy + dy, 0x0202, False)
        time.sleep(settle)
        caps.append(capture_of(tid))
        result.setdefault("mids", []).append(mid)
        return caps

    def scenario(name, steps):
        s0, r0 = rect(S), rect(R)
        del presses[:]
        caps = steps()
        time.sleep(0.5)
        names = {S: "strip", R: "reply", sw[0]: "strip widget", rw[0]: "reply widget", 0: None}
        result["scenarios"][name] = {"heard": logs(), "strip_press_calls": len(presses),
                                     "strip_moved": rect(S) != s0, "reply_moved": rect(R) != r0,
                                     "strip_rect": rect(S), "reply_rect": rect(R),
                                     "capture": [names.get(c, hex(c)) for c in caps]}
        # back where they were, for the next scenario
        panel.strip_at = None
        panel.strip_seen = -1
        time.sleep(1.5)

    result["scenarios"] = {}
    rx, ry = (rw[3][2] - rw[3][0]) // 2, (rw[3][3] - rw[3][1]) * 2 // 3  # the replies, below the head
    hx, hy = json.loads(panel.reply.evaluate_js(
        "(() => { const r = document.getElementById('meta').getBoundingClientRect();"
        " return JSON.stringify([Math.round(r.right - 20), Math.round(r.top + r.height / 2)]); })()"))
    scale = (rw[3][2] - rw[3][0]) / float(panel.reply.evaluate_js("innerWidth"))
    hx, hy = int(hx * scale), int(hy * scale)
    result["head_point"] = [hx, hy]
    scenario("drag on the reply's head", lambda: drag(rw, hx, hy, 122, dx=12))
    scenario("a second drag on the reply's head right after", lambda: (drag(rw, hx, hy, 60), drag(rw, hx, hy, 60))[1])
    scenario("a second drag on the reply's head 50 ms after the first", lambda: (
        drag(rw, hx, hy, 60, settle=0.05), drag(rw, hx, hy, 122, dx=12))[1])
    scenario("drag in the reply's text", lambda: drag(rw, rx, ry, 120))
    sx, sy = 40, 40  # a card's body on the strip
    scenario("a click on the strip, then a drag in the reply's text",
             lambda: (drag(sw, sx, sy, 0, steps=1), time.sleep(0.3), drag(rw, rx, ry, 120))[2])
    scenario("a drag on the strip, then a drag in the reply's text",
             lambda: (drag(sw, sx, sy, 60), time.sleep(0.3), drag(rw, rx, ry, 120))[2])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-stripdrag-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.join(HERE, "..", "agent-panel.pyw"), wait=0)
    result = {}
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: act(panel, ns, result))
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
