# Trial: the Reply window dragged down by its head, with the screenshot strip beside it and without it: down a
# little, down to the screen's bottom edge (the pointer stops there, as a real mouse does), then back up by the
# head where it now stands. The case reported 2026-12-06: dragged down, the Reply window could not be brought back up
# and the strip no longer sat beside it. The repo's agent-panel.pyw (or --pyw) runs as instance-shots-trial.py's
# hidden test instance; mouse messages go to that instance's own WebView2 windows only, the button and pointer the
# panel polls are played by stand-ins (strip-drag-trial.py's Button; the pointer kept inside the monitor).
#   python tools/strip-drag-down-trial.py OUT [--pyw PATH] [--shots N] [--size W H]
# --shots N: N made-up screenshots in the strip (3 by default; 7 wrap into two rows on a 1920 px screen); --size W H:
# the Reply window sized by hand to W x H logical px (reply_width, reply_height).
# OUT gets result.json: the monitor and its work area; for each step the strip's and the Reply window's rectangles
# while the button is held and once settled, the saved place, the gap between the two windows, their tops, and
# whether the head's grab point lies inside the work area (outside it, under the taskbar or off the screen, a real
# pointer cannot press it). Run without -I: pywebview is a user-site package.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


inst = load("instance_shots", "instance-shots-trial.py")
sd = load("strip_drag", "strip-drag-trial.py")
user32 = ctypes.windll.user32
rect, kids = sd.rect, sd.kids


class MI(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def monitor(h):
    mi = MI(cbSize=ctypes.sizeof(MI))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(h, 2), ctypes.byref(mi))
    m, w = mi.rcMonitor, mi.rcWork
    return [m.left, m.top, m.right, m.bottom], [w.left, w.top, w.right, w.bottom]


def act(panel, ns, result):
    for _ in range(300):
        if (panel.strip_hwnd and panel.reply_hwnd and user32.IsWindowVisible(panel.strip_hwnd)
                and user32.IsWindowVisible(panel.reply_hwnd)):
            break
        time.sleep(0.1)
    time.sleep(3)
    S, R = panel.strip_hwnd, panel.reply_hwnd
    mon, work = monitor(R)
    result["monitor"], result["work"] = mon, work
    btn = sd.Button(ns["user32"])
    ns["user32"] = btn
    rw = [k for k in kids(R) if k[1] == "Chrome_RenderWidgetHostHWND"][0]
    hx, hy = json.loads(panel.reply.evaluate_js(
        "(() => { const r = document.getElementById('meta').getBoundingClientRect();"
        " return JSON.stringify([Math.round(r.left + 30), Math.round(r.top + r.height / 2)]); })()"))
    scale = (rw[3][2] - rw[3][0]) / float(panel.reply.evaluate_js("innerWidth"))
    hx, hy = int(hx * scale), int(hy * scale)  # the head's grab point, in the widget's client pixels

    def clamp(x, y):  # a real pointer never leaves the monitor
        return min(max(x, mon[0]), mon[2] - 1), min(max(y, mon[1]), mon[3] - 1)

    def snap():
        s, r = rect(S), rect(R)
        shown = bool(user32.IsWindowVisible(S))
        g = rect(rw[0])
        gx, gy = g[0] + hx, g[1] + hy
        return {"strip": s if shown else None, "reply": r,
                "gap": (s[0] - r[2]) if shown else None, "tops": [s[1], r[1]] if shown else [None, r[1]],
                "grab": [gx, gy],
                "grab_in_work": work[0] <= gx < work[2] and work[1] <= gy < work[3],
                "reply_in_work": r[0] >= work[0] and r[1] >= work[1] and r[2] <= work[2] and r[3] <= work[3],
                "strip_in_work": (s[0] >= work[0] and s[1] >= work[1] and s[2] <= work[2] and s[3] <= work[3])
                if shown else None,
                "saved": list(panel.strip_at) if panel.strip_at else None}

    def drag(dy, dx=0, steps=12):
        """A press on the head's grab point where the Reply window stands now, the pointer moved (dx, dy), let go."""
        h = rw[0]
        g = rect(h)
        sx, sy = g[0] + hx, g[1] + hy

        def at(px, py, msg, held):
            px, py = clamp(px, py)
            btn.pt = (px, py)
            q = rect(h)
            user32.PostMessageW(h, msg, 0x0001 if held else 0, ((py - q[1]) << 16) | ((px - q[0]) & 0xFFFF))
        at(sx, sy, 0x0200, False)
        time.sleep(0.05)
        btn.down = True
        at(sx, sy, 0x0201, True)
        time.sleep(0.1)
        for i in range(1, steps + 1):
            at(sx + dx * i // steps, sy + dy * i // steps, 0x0200, True)
            time.sleep(0.02)
        time.sleep(0.2)
        held = snap()
        btn.down = False
        at(sx + dx, sy + dy, 0x0202, False)
        time.sleep(1.5)  # the poll loop places both again
        return {"pointer_from": [sx, sy], "pointer_to": list(clamp(sx + dx, sy + dy)), "held": held,
                "settled": snap()}

    def size(dx):
        """The right edge sized as its grip's press does (band_resize()), the pointer moved dx, let go."""
        r = rect(R)
        btn.pt, btn.down = (r[2] - 3, r[1] + 200), True
        panel.band_resize("reply", "r")
        for i in range(1, 7):
            btn.pt = (r[2] - 3 + dx * i // 6, r[1] + 200)
            time.sleep(0.05)
        time.sleep(0.3)
        held = snap()
        btn.down = False
        time.sleep(1.5)
        return {"held": held, "settled": snap()}

    for case, strip_on in (("with screenshots", True), ("without the strip", False)):
        panel.strip_on = strip_on
        panel.strip_at = None
        panel.strip_seen = -1
        time.sleep(1.5)
        steps = result.setdefault("cases", {})[case] = [{"step": "start", "settled": snap()}]
        steps.append(dict(step="down 200", **drag(200)))
        steps.append(dict(step="down to the screen's bottom", **drag(mon[3])))
        steps.append(dict(step="up 400 from where the head stands", **drag(-400)))
        steps.append(dict(step="down to the bottom again, 300 left", **drag(mon[3], dx=-300)))
        steps.append(dict(step="up 600", **drag(-600)))
        steps.append(dict(step="down 150, 80 right", **drag(150, dx=80)))
        steps.append(dict(step="right edge sized 60 wider", **size(60)))
    panel.strip_on = True


def setup(ns, shots, size):
    """More made-up screenshots (all shown: SHOT_N raised) and the Reply window's size by hand, in the profile
    instance-shots-trial.py made."""
    claude = os.path.join(os.environ["USERPROFILE"], ".claude")
    idx = os.path.join(claude, "state", "agent-panel", "screenshots.json")
    with open(idx) as f:
        index = json.load(f)
    from PIL import Image
    for i in range(len(index), shots):
        e = dict(index[-1])
        e["at"] = index[-1]["at"] + 60
        e["file"] = os.path.join(os.path.dirname(e["file"]), "Notes_page-%d_%s.png" % (
            i, time.strftime("%Y-%m-%d_%H%M", time.localtime(e["at"]))))
        Image.new("RGB", (320, 200), (200, 210, 230)).save(e["file"])
        index.append(e)
    with open(idx, "w") as f:
        json.dump(index, f)
    ns["SHOT_N"] = max(ns["SHOT_N"], shots)
    if size:
        local = os.path.join(claude, "claude-plus.local.json")
        with open(local) as f:
            d = json.load(f)
        d["reply_width"], d["reply_height"] = size
        with open(local, "w") as f:
            json.dump(d, f)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    a.add_argument("--shots", type=int, default=3)
    a.add_argument("--size", type=int, nargs=2)
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-dragdown-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.abspath(args.pyw), wait=0)
    result = {}
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: act(panel, ns, result),
                 setup=lambda ns: setup(ns, args.shots, args.size))
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
