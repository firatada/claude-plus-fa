# Trial: the paste bubble (Bubble, bubble_place(); asked 2026-12-28) with the real panel, strip and Reply window, in
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile; nothing of the maintainer's is
# touched). The bubble's own window is cloaked too, before it first shows. A paste is marked for the open session
# with PASTE_LATE shortened to --late seconds (30 in the panel); the bubble must not show before it, must show once it
# has run out (the made-up session has no console, so by time alone), and once its nudge has run every window is
# composed at its real screen place over a light and a dark ground (shown-light.png, shown-dark.png; the bubble from the
# very bits it pushed). --reply-over then drags the Reply window onto the bubble's place and composes again (moved-*.png).
# Last the Enter (--enter user: a user line appended to the made-up transcript; enqueue: Claude Code's "queue-operation"
# "enqueue" line, as a prompt sent while it works is written first; click: a press and release sent to the bubble's own
# window, its close) and the time until the bubble is gone measured; after a click, that it stays gone past another
# PASTE_LATE. --hover first composes it with the pointer on it (hover-*.png: the × cell's tint).
# result.json: when it showed, where it stood and why, every rectangle, the foreground window before and after and
# every window seen in front meanwhile, the time to gone.
#   python tools/paste-bubble-trial.py OUT [--dsf X] [--dock right|top] [--no-strip] [--reply-over] [--late S]
#                                       [--enter user|enqueue|click] [--hover]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import argparse, ctypes, importlib.util, json, os, shutil, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
user32 = ctypes.windll.user32
GROUNDS = {"light": (243, 243, 243), "dark": (30, 30, 30)}


def setup(args):
    def run(ns):
        ns["PASTE_LATE"] = args.late
        B = ns["Bubble"]
        show = B.show

        def cloaked(self, *a, **k):
            if self.hwnd and not getattr(self, "cloaked", False):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
                self.cloaked = True
            return show(self, *a, **k)
        B.show = cloaked
        if args.no_strip:  # no screenshot: the strip stays hidden
            shots = os.path.join(os.environ["USERPROFILE"], ".claude", "state", "agent-panel", "screenshots.json")
            with open(shots, "w") as f:
                json.dump([], f)
            shutil.rmtree(os.path.join(os.environ["USERPROFILE"], "Desktop", "Claude Screenshots"), ignore_errors=True)
        with open(os.path.join(os.environ["USERPROFILE"], ".claude", "state", "agent-panel", "options.json"), "w") as f:
            json.dump({"dock": args.dock, "sound": True}, f)
    return run


def region_mask(hwnd, size):
    """The window's region as a mask (L, 255 inside), or None when it has none: a window cut to its shape (the panel
    docked on top is a tall window whose region keeps only its strip and what is open) is composed as it is seen."""
    from PIL import Image
    gdi32, u32 = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")  # own prototypes: capture() keeps windll's
    gdi32.CreateRectRgn.restype = ctypes.c_void_p
    gdi32.CreateSolidBrush.restype = ctypes.c_void_p
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.CreateDIBSection.restype = ctypes.c_void_p
    for f in ("DeleteObject", "DeleteDC"):
        getattr(gdi32, f).argtypes = [ctypes.c_void_p]
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_uint32]
    gdi32.FillRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    u32.GetWindowRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    rgn = gdi32.CreateRectRgn(0, 0, 0, 0)
    try:
        if u32.GetWindowRgn(hwnd, rgn) in (0, 1):  # ERROR (no region) or NULLREGION
            return None
        w, h = size
        bi = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        dc = gdi32.CreateCompatibleDC(None)
        bmp = gdi32.CreateDIBSection(dc, bi, 0, ctypes.byref(bits), None, 0)
        gdi32.SelectObject(dc, bmp)
        brush = gdi32.CreateSolidBrush(0xFFFFFF)
        gdi32.FillRgn(dc, rgn, brush)
        gdi32.GdiFlush()
        raw = ctypes.string_at(bits, w * h * 4)
        gdi32.DeleteObject(brush)
        gdi32.DeleteDC(dc)
        gdi32.DeleteObject(bmp)
        return Image.frombuffer("RGBA", (w, h), raw, "raw", "BGRA", 0, 1).convert("L")
    finally:
        gdi32.DeleteObject(rgn)


def compose(panel, ns, path_stem):
    """Every window that shows, at its screen place, over each ground; the bubble from its own pushed picture."""
    from PIL import Image
    parts = []
    tmp = path_stem + "-part.png"
    for key, title in (("panel", ns["TITLE"]), ("strip", ns["SHOTS_TITLE"]), ("reply", ns["REPLY_TITLE"])):
        h = ns["own_window"](title)
        if h and user32.IsWindowVisible(h):
            rect = ist.capture(h, tmp)
            pic = Image.open(tmp).copy()
            parts.append((key, rect, pic, region_mask(h, pic.size)))
    os.remove(tmp)
    b = panel.bubble
    with b.lock:
        pic, box, shown = b.pic, b.box, b.shown
    rects = [r for _, r, _, _ in parts] + ([list(box)] if shown and box else [])
    x0 = min(r[0] for r in rects) - 40
    y0 = min(r[1] for r in rects) - 40
    x1 = max(r[0] + r[2] for r in rects) + 40
    y1 = max(r[1] + r[3] for r in rects) + 40
    for name, ground in GROUNDS.items():
        im = Image.new("RGB", (x1 - x0, y1 - y0), ground)
        for _, (x, y, w, h), p, mask in parts:
            im.paste(p, (x - x0, y - y0), mask)
        if shown and box:
            colour = pic[4]
            if len(pic) > 7 and b.tint:  # the × cell's tint, as bubble_bits() lays it
                colour = Image.composite(Image.new("RGB", colour.size, (0, 0, 0)), colour,
                                         pic[7].point(lambda v: int(round(v * b.tint))))
            im.paste(colour, (box[0] - x0, box[1] - y0), pic[6])
        im.save("%s-%s.png" % (path_stem, name))
    return {k: r for k, r, _, _ in parts}, (list(box) if shown and box else None)


def act(out, args):
    def run(panel, ns):
        time.sleep(args.wait)
        result = {"dock": args.dock, "strip": not args.no_strip}
        seen, stop = set(), threading.Event()
        before = user32.GetForegroundWindow()

        def watch():
            while not stop.is_set():
                seen.add(user32.GetForegroundWindow())
                time.sleep(0.01)
        threading.Thread(target=watch, daemon=True).start()
        end = time.time() + 40  # the scan may be slow on a busy PC
        while not any(s["id"].endswith("0001") for s in panel.sessions) and time.time() < end:
            time.sleep(0.2)
        time.sleep(1.0)
        sess = next(s for s in panel.sessions if s["id"].endswith("0001"))
        panel.paste_mark(sess["id"], sess.get("title") or "invoice check", panel.prompt_id(sess))
        t0 = time.time()
        early = False
        while time.time() - t0 < args.late - 0.3:  # nothing before PASTE_LATE
            early = early or bool(panel.bubble.shown or panel.paste_view())
            time.sleep(0.05)
        result["shown_before_late"] = early
        while time.time() - t0 < args.late + ns["PASTE_LOOK"] + 2 and not panel.bubble.shown:
            time.sleep(0.02)
        result["shown_after_s"] = round(time.time() - t0, 2) if panel.bubble.shown else None
        time.sleep(1.0)  # its fade and its one nudge
        key, place = panel.bubble_memo
        result["where"], result["body"], result["arrow"] = place[2], place[0], place[1]
        result["hero_css"] = panel.hero_css
        result["windows"], result["bubble_box"] = compose(panel, ns, os.path.join(out, "shown"))
        if args.reply_over and panel.reply_hwnd:
            x, y, w, h = place[0]
            r = ctypes.wintypes.RECT()
            user32.GetWindowRect(panel.reply_hwnd, ctypes.byref(r))
            user32.SetWindowPos(panel.reply_hwnd, 0, int(x - 40), int(y - 60), 0, 0, 0x0001 | 0x0004 | 0x0010)
            time.sleep(1.0)
            key, place = panel.bubble_memo
            result["moved"] = {"where": place[2], "body": place[0], "arrow": place[1]}
            result["moved"]["windows"], result["moved"]["bubble_box"] = compose(panel, ns, os.path.join(out, "moved"))
        if args.hover:  # the pointer on it, as WM_MOUSEMOVE says (no real pointer is moved)
            panel.bubble.pointer = True
            time.sleep(0.3)
            result["hover_tint"] = panel.bubble.tint
            compose(panel, ns, os.path.join(out, "hover"))
            panel.bubble.pointer = False
        time.sleep(1.0)
        t1 = time.time()
        stamp_now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        if args.enter == "click":  # sent to the bubble's own window only: no click anywhere on the screen
            send = ctypes.WinDLL("user32").SendMessageW
            send.argtypes = (ctypes.wintypes.HWND, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
            result["mouseactivate"] = send(panel.bubble.hwnd, 0x0021, 0, 0)  # 3: MA_NOACTIVATE
            send(panel.bubble.hwnd, 0x0201, 1, 0)
            send(panel.bubble.hwnd, 0x0202, 0, 0)
        else:
            line = {"type": "user", "uuid": "u9", "cwd": "C:/Windows", "sessionId": sess["id"], "timestamp": stamp_now,
                    "message": {"role": "user", "content": "yes, do it"}} if args.enter == "user" else \
                {"type": "queue-operation", "operation": "enqueue", "timestamp": stamp_now, "sessionId": sess["id"],
                 "content": "yes, do it"}
            with open(sess["path"], "a", encoding="utf-8") as f:  # the Enter: Claude Code writes the prompt
                f.write(json.dumps(line, separators=(",", ":")) + "\n")
        while time.time() - t1 < 4 and panel.bubble.shown:
            time.sleep(0.02)
        result["enter"] = args.enter
        result["gone_after_s"] = round(time.time() - t1, 2) if not panel.bubble.shown else None
        if args.enter == "click":  # never back for the same paste
            back = False
            while time.time() - t1 < args.late + ns["PASTE_LOOK"] + 2:
                back = back or bool(panel.bubble.shown or panel.paste_view())
                time.sleep(0.05)
            result["back_after_click"] = back
        result["pastes_left"] = len(panel.pastes)
        stop.set()
        result["foreground_same"] = user32.GetForegroundWindow() == before  # the maintainer may switch windows

        def ours(h):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            return pid.value == os.getpid()
        result["ours_ever_in_front"] = sorted(h for h in seen if h and ours(h))  # must be empty
        result["bubble_ever_in_front"] = panel.bubble.hwnd in seen
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1, default=str)
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--no-strip", action="store_true")
    a.add_argument("--reply-over", action="store_true")
    a.add_argument("--pyw", default=os.path.join(os.path.dirname(HERE), "agent-panel.pyw"))
    a.add_argument("--wait", type=float, default=8)
    a.add_argument("--late", type=float, default=4)
    a.add_argument("--enter", choices=("user", "enqueue", "click"), default="user")
    a.add_argument("--hover", action="store_true")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    try:
        ist.run(args, out, base, act=act(out, args), setup=setup(args))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
