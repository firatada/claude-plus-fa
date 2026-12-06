# Trial: the Reply window and the screenshot strip each sized from every side and corner and moved on its own (the
# other never moving or changing size), no join beside the other, each let go near its first place taking its first
# place and first size (the outline showing it while held), an Alt drop, a work-area edge, and what a restart reads
# back (2026-12-06). The repo's agent-panel.pyw (or --pyw) runs as instance-shots-trial.py's hidden
# (cloaked) test instance with its own profile and mutex; presses are mouse messages posted to that instance's own
# WebView2 windows only (a grip's pointerdown, the head's, a card's), the button, the pointer and Alt the panel polls
# are played by stand-ins; the real pointer, keyboard and the maintainer's windows are never touched.
#   python tools/band-trial.py OUT                    the steps; OUT/result.json, OUT/saved.json, OUT/*.png
#   python tools/band-trial.py OUT --restore          a second instance started from OUT/saved.json: where it shows
# Run without -I: pywebview is a user-site package.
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
KEYS = ("shot_strip_at", "reply_at", "shot_strip_size", "reply_width", "reply_height", "band_joined", "reply_gap")


class Keys(sd.Button):
    """The button and pointer stand-in, plus Alt held while alt is set."""
    alt = False

    def GetAsyncKeyState(self, vk):
        if vk == 0x12:
            return -32768 if self.alt else 0
        return sd.Button.GetAsyncKeyState(self, vk)


def wait_shown(panel):
    for _ in range(300):
        if (panel.strip_hwnd and panel.reply_hwnd and user32.IsWindowVisible(panel.strip_hwnd)
                and user32.IsWindowVisible(panel.reply_hwnd)):
            break
        time.sleep(0.1)
    time.sleep(3)


def act(panel, ns, result, out):
    wait_shown(panel)
    S, R = panel.strip_hwnd, panel.reply_hwnd
    mon, work = sd_monitor(R)
    s = user32.GetDpiForWindow(R) / 96.0
    result.update(monitor=mon, work=work, scale=s, snap=ns["SNAP"] * s, gap=round(ns["SHOT_GAP"] * s))
    btn = Keys(ns["user32"])
    ns["user32"] = btn
    widget = {h: [k for k in kids(h) if k[1] == "Chrome_RenderWidgetHostHWND"][0][0] for h in (S, R)}
    page = {S: panel.strip, R: panel.reply}
    mark = getattr(panel, "homemark", None)

    def box():
        out_ = {"reply": rect(R), "strip": rect(S) if user32.IsWindowVisible(S) else None,
                "strip_at": panel.strip_at and list(panel.strip_at),
                "reply_at": panel.reply_at and list(panel.reply_at),
                "strip_want": list(panel.strip_want), "reply_want": list(panel.reply_want),
                "mark": rect(mark.hwnd) if mark and mark.hwnd and user32.IsWindowVisible(mark.hwnd) else None}
        out_["in_work"] = all(b[0] >= work[0] and b[1] >= work[1] and b[2] <= work[2] and b[3] <= work[3]
                              for b in (out_["reply"], out_["strip"]) if b)
        return out_

    def point(h, js):
        """A spot in h's page (a CSS selector's centre, or [x, y] from js) in its render widget's client pixels."""
        w = page[h]
        got = json.loads(w.evaluate_js(js))
        g = rect(widget[h])
        k = (g[2] - g[0]) / float(w.evaluate_js("innerWidth"))
        return int(got[0] * k), int(got[1] * k)

    def centre(sel):
        return ("(() => { const r = document.querySelector('%s').getBoundingClientRect();"
                " return JSON.stringify([r.left + r.width / 2, r.top + r.height / 2]); })()" % sel)

    def press_move(h, at, dx, dy, steps=10, alt=False):
        """A press at `at` (the widget's client pixels), the pointer moved (dx, dy) in steps, let go."""
        hw = widget[h]
        g = rect(hw)
        sx, sy = g[0] + at[0], g[1] + at[1]

        def post(px, py, msg, held):
            btn.pt = (px, py)
            q = rect(hw)
            user32.PostMessageW(hw, msg, 0x0001 if held else 0, ((py - q[1]) << 16) | ((px - q[0]) & 0xFFFF))
        post(sx, sy, 0x0200, False)
        time.sleep(0.05)
        btn.down, btn.alt = True, alt
        post(sx, sy, 0x0201, True)
        time.sleep(0.15)
        for i in range(1, steps + 1):
            btn.pt = (sx + dx * i // steps, sy + dy * i // steps)
            time.sleep(0.03)
        time.sleep(0.25)
        held = box()
        btn.down = False
        post(sx + dx, sy + dy, 0x0202, False)
        time.sleep(0.3)
        btn.alt = False
        time.sleep(1.2)  # the glide, then the poll loop lays the window out again
        return held

    steps = result["steps"] = []

    def step(name, **kw):
        before = box()
        held = press_move(**kw) if kw else None
        after = box()
        other = "strip" if kw.get("h") == R else "reply"
        steps.append({"step": name, "before": before, "held": held, "after": after,
                      "other_still": before[other] == after[other] and (not held or held[other] == before[other])})
        return before, after

    def grip(h, edge, dx, dy):
        return step("%s %s by (%d, %d)" % ("reply" if h == R else "strip", edge, dx, dy), h=h,
                    at=point(h, centre('.grip[data-edge="%s"]' % edge)), dx=dx, dy=dy)

    def head():  # the head's grab point: the line under the tabs
        return point(R, "(() => { const r = document.getElementById('meta').getBoundingClientRect();"
                        " return JSON.stringify([r.left + 30, r.top + r.height / 2]); })()")

    def card():  # a card's title, away from Pin and Copy
        return point(S, "(() => { const r = document.querySelector('#shots .shot').getBoundingClientRect();"
                        " return JSON.stringify([r.left + 40, r.bottom - 12]); })()")

    def shoot(name):
        for key, h in (("reply", R), ("strip", S)):
            if user32.IsWindowVisible(h):
                inst.capture(h, os.path.join(out, "%s-%s.png" % (name, key)))

    first = box()
    result["first"] = {"reply": first["reply"], "strip": first["strip"],
                       "strip_rows": json.loads(panel.strip.evaluate_js(
                           "JSON.stringify([document.querySelectorAll('#shots .shot').length, "
                           "getComputedStyle(document.getElementById('shots')).gridTemplateColumns.split(' ').length])"))}
    steps.append({"step": "start", "after": first})
    shoot("1-start")
    # 1. every side and corner of the Reply window, out by 60: the strip never moves or changes size
    for e in ("t", "b", "l", "r", "lt", "rt", "lb", "rb"):
        dx = (-60 if "l" in e else 60 if "r" in e else 0)
        dy = (-60 if "t" in e else 60 if "b" in e else 0)
        grip(R, e, dx, dy)
    shoot("2-reply-sized")
    grip(R, "r", -2000, 0)  # its least size
    grip(R, "b", 0, -2000)
    grip(R, "r", 300, 0)
    grip(R, "b", 0, 250)
    # 2. every side and corner of the strip: the Reply window never moves or changes size
    for e in ("t", "b", "l", "r", "lt", "rt", "lb", "rb"):
        dx = (-60 if "l" in e else 60 if "r" in e else 0)
        dy = (-60 if "t" in e else 60 if "b" in e else 0)
        grip(S, e, dx, dy)
    grip(S, "l", 2000, 0)  # one column
    grip(S, "b", 0, 200)
    shoot("3-strip-sized")
    # 3. each dragged alone: the other stays
    step("reply dragged by its head (300, 200)", h=R, at=head(), dx=300, dy=200)
    step("strip dragged (-400, 450)", h=S, at=card(), dx=-400, dy=450)
    shoot("4-moved")
    # 4. the strip let go 10 px off the Reply window's side: no join, it stays where let go, its own height
    b = box()
    r_, st = b["reply"], b["strip"]
    step("strip dropped 10 px off the Reply window's right side", h=S, at=card(),
         dx=r_[2] + result["gap"] + int(10 * s) - st[0], dy=r_[1] + int(15 * s) - st[1])
    # 5. Alt held near the Reply window's first place: stays where let go, its size kept
    b = box()
    step("reply dropped 12 px off its first place with Alt held", h=R, at=head(),
         dx=first["reply"][0] + int(12 * s) - b["reply"][0], dy=first["reply"][1] + int(12 * s) - b["reply"][1],
         alt=True)
    # 6. the Reply window (sized and moved) let go 12 px off its first place: its first place AND first size
    step("reply dragged by its head (350, 250)", h=R, at=head(), dx=350, dy=250)
    b = box()
    step("reply dropped 12 px off its first place", h=R, at=head(),
         dx=first["reply"][0] + int(12 * s) - b["reply"][0], dy=first["reply"][1] + int(14 * s) - b["reply"][1])
    shoot("5-reply-home")
    # 7. the strip near the work area's bottom edge: flush with it
    b = box()
    step("strip dropped 15 px above the work area's bottom", h=S, at=card(), dx=0,
         dy=work[3] - int(15 * s) - b["strip"][3])
    # 8. the strip (sized and moved) let go 10 px off its first place (by its top-right corner): first place and size
    b = box()
    fs = first["strip"]
    step("strip dropped 10 px off its first place", h=S, at=card(), dx=fs[2] - int(10 * s) - b["strip"][2],
         dy=fs[1] + int(10 * s) - b["strip"][1])
    shoot("6-strip-home")
    # 9. a last state to restore: each moved and sized on its own
    step("reply dragged by the head (400, 150)", h=R, at=head(), dx=400, dy=150)
    grip(R, "rb", 120, 90)
    step("strip dragged (-150, 300)", h=S, at=card(), dx=-150, dy=300)
    grip(S, "lb", -160, 60)
    result["final"] = box()
    shoot("7-final")
    with open(os.path.join(claude_dir(), "claude-plus.local.json")) as f:
        local = json.load(f)
    result["saved"] = {k: local.get(k) for k in KEYS if k in local}


def restore_act(panel, ns, result, out):
    wait_shown(panel)
    S, R = panel.strip_hwnd, panel.reply_hwnd
    result["shown"] = {"reply": rect(R), "strip": rect(S),
                       "strip_at": panel.strip_at and list(panel.strip_at), "reply_at": panel.reply_at and
                       list(panel.reply_at), "strip_want": list(panel.strip_want), "reply_want": list(panel.reply_want)}
    for key, h in (("reply", R), ("strip", S)):
        inst.capture(h, os.path.join(out, "8-restored-%s.png" % key))


def claude_dir():
    return os.path.join(os.environ["USERPROFILE"], ".claude")


class MI(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def sd_monitor(h):
    mi = MI(cbSize=ctypes.sizeof(MI))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(h, 2), ctypes.byref(mi))
    m, w = mi.rcMonitor, mi.rcWork
    return [m.left, m.top, m.right, m.bottom], [w.left, w.top, w.right, w.bottom]


def setup(ns, saved):
    if saved:
        path = os.path.join(claude_dir(), "claude-plus.local.json")
        with open(path) as f:
            d = json.load(f)
        d.update(saved)
        with open(path, "w") as f:
            json.dump(d, f)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    a.add_argument("--restore", action="store_true")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    saved = None
    if args.restore:
        with open(os.path.join(out, "result.json")) as f:
            saved = json.load(f)["saved"]
    base = tempfile.mkdtemp(prefix="claude-plus-test-band-")
    ns_args = argparse.Namespace(dsf=None, dock="right", pyw=os.path.abspath(args.pyw), wait=0)
    result = {}
    name = "restored.json" if args.restore else "result.json"
    try:
        inst.run(ns_args, out, base, act=lambda panel, ns: (restore_act if args.restore else act)(
            panel, ns, result, out), setup=lambda ns: setup(ns, saved))
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, name), "w") as f:
            json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
