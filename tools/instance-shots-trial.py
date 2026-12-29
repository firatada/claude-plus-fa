# Trial: the repo's agent-panel.pyw run as a hidden test instance, its panel, screenshot strip and reply window
# captured window by window. Nothing of the maintainer's is touched: its own mutex and event names (the live panel
# keeps running), a throwaway profile in %TEMP% (USERPROFILE, HOME, LOCALAPPDATA, TEMP) with two made-up sessions
# (one open: this process's pid) and three made-up screenshots, and every window it makes cloaked by DWM
# (DWMWA_CLOAK) before it first shows: never seen, never in front, still drawn, so PrintWindow captures it. No tray,
# hotkey, paste key, foreground or link hooks, tidy, status fetch, release check, AppBar, WSL, voice host or keeper
# threads.
#   python tools/instance-shots-trial.py OUT [--dsf X] [--dock right|top] [--pyw PATH]
# OUT gets panel.png, strip.png, reply.png (whichever showed) and rects.json (each window's rectangle, each page's
# devicePixelRatio, inner and scroll size, the measured page scale and the zooms when the code has them).
# --dsf X starts WebView2 with --force-device-scale-factor=X: every page drawn at X whatever the display's DPI, as
# on a PC whose display scale times its Text size is X. --pyw runs another copy (e.g. the code before a change).
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import argparse, base64, ctypes, ctypes.wintypes as wt, json, os, shutil, sys, tempfile, threading, time, uuid

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32


def made_up_profile(base, reply=None):
    """Two sessions in real folders (C:\\Windows open, C:\\Users closed), three screenshots, settings that keep the
    instance away from every real terminal. reply: the open session's last reply in place of the invoice one."""
    home = os.path.join(base, "home")
    claude = os.path.join(home, ".claude")
    t = time.localtime()  # fixed clock times (today 09:30 for the reply), so two runs draw the same pictures
    now = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 9, 32, 0, 0, 0, -1))
    sid_open, sid_closed = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))

    def ts(t):
        return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))

    def transcript(cwd, sid, title, prompt, reply, at):
        folder = os.path.join(claude, "projects", cwd.replace(":", "-").replace("\\", "-"))
        os.makedirs(folder, exist_ok=True)
        lines = [{"type": "custom-title", "customTitle": title, "sessionId": sid},
                 {"type": "user", "uuid": "u1", "cwd": cwd, "sessionId": sid, "timestamp": ts(at - 60),
                  "message": {"role": "user", "content": prompt}},
                 {"type": "assistant", "uuid": "a1", "cwd": cwd, "sessionId": sid, "timestamp": ts(at),
                  "message": {"id": "m1", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                              "content": [{"type": "text", "text": reply}]}}]
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))

    transcript("C:\\Windows", sid_open, "invoice check", "Check the totals in the March invoices.",
               "## Totals\n\nThe March invoices add up, with two notes:\n\n1. Invoice 14 lists the delivery twice.\n"
               "2. Invoice 22 has no tax line.\n\n| Invoice | Total |\n|---|---|\n| 14 | 1,240.00 |\n| 22 | 980.50 |\n\n"
               "Shall I correct invoice 14?" if reply is None else reply, now - 120)
    transcript("C:\\Users", sid_closed, "report layout", "Make the report two columns.", "Done.", now - 7200)
    os.makedirs(os.path.join(claude, "sessions"), exist_ok=True)
    with open(os.path.join(claude, "sessions", "%d.json" % os.getpid()), "w") as f:
        json.dump({"pid": os.getpid(), "sessionId": sid_open, "cwd": "C:\\Windows", "status": "idle",
                   "startedAt": int((now - 600) * 1000)}, f)
    shots = os.path.join(home, "Desktop", "Claude Screenshots")
    os.makedirs(shots, exist_ok=True)
    from PIL import Image
    index = []
    for i, name in enumerate(("Chrome_invoices", "Excel_march-totals", "Code_report-layout")):
        at = now - 3600 + i * 600
        p = os.path.join(shots, "%s_%s.png" % (name, time.strftime("%Y-%m-%d_%H%M", time.localtime(at))))
        Image.new("RGB", (320, 200), (200, 210, 230)).save(p)
        index.append({"file": p, "at": at, "sig": base64.b64encode(bytes(64)).decode(), "size": [320, 200],
                      "places": []})
    state = os.path.join(claude, "state", "agent-panel")
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "screenshots.json"), "w") as f:
        json.dump(index, f)
    with open(os.path.join(claude, "claude-plus.local.json"), "w") as f:
        # "signup_screen": False: no sign-up form and no call to the real server in any test instance (the sign-up's
        # own trial, signup-live-trial.py, turns it back on)
        json.dump({"minimize_other_terminals": False, "terminals_off_taskbar": False, "keepalive": False,
                   "cache_warning": False, "drive_pause": False, "signup_screen": False}, f)
    return home


def capture(hwnd, path):
    """The window's own picture (PrintWindow, PW_RENDERFULLCONTENT), saved as PNG; its rectangle."""
    from PIL import Image
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    dc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(dc)
    bmp = gdi32.CreateCompatibleBitmap(dc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)
    bi = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, bi, 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(0, dc)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    return [r.left, r.top, w, h]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--pyw", default=os.path.join(ROOT, "agent-panel.pyw"))
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    try:
        run(args, out, base)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def run(args, out, base, act=None, reply=None, keep=(), setup=None):
    """act(panel, ns), if given, runs in place of the captures; the instance quits once it returns. keep: names of
    the stubbed methods left real (a trial of keep_under()); setup(ns), if given, runs before the panel is made."""
    home = made_up_profile(base, reply)
    tmp = os.path.join(base, "tmp")
    os.makedirs(tmp)
    for k in ("USERPROFILE", "HOME"):
        os.environ[k] = home
    os.environ["LOCALAPPDATA"] = os.path.join(home, "AppData", "Local")
    os.environ["TEMP"] = os.environ["TMP"] = tmp
    tempfile.tempdir = None
    if args.dsf:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--force-device-scale-factor=%s" % args.dsf
    with open(os.path.join(home, ".claude", "state", "agent-panel", "options.json"), "w") as f:
        json.dump({"dock": args.dock}, f)
    with open(args.pyw, encoding="utf-8") as f:
        src = f.read()
    edits = [("claude-plus-fa-agent-panel", "claude-plus-test-instance-panel", None),
             ("            user32.ShowWindow(self.Handle.ToInt64(), 4)  # SW_SHOWNOACTIVATE\n",
              "            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.Handle.ToInt64(), 13, ctypes.byref(ctypes.c_int(1)), 4)\n"
              "            user32.ShowWindow(self.Handle.ToInt64(), 4)  # SW_SHOWNOACTIVATE\n", 1),
             ("return shots.start()", "return shots", 1)]
    for old, new, n in edits:
        if old not in src:
            sys.exit("the panel's source has no %r" % old)
        src = src.replace(old, new) if n is None else src.replace(old, new, n)
    pyw_dir = os.path.dirname(os.path.abspath(args.pyw))
    ns = {"__name__": "test_instance", "__file__": os.path.join(pyw_dir, "agent-panel.pyw")}
    sys.path.insert(0, pyw_dir)
    exec(compile(src, args.pyw, "exec"), ns)
    P = ns["Panel"]
    for name in ("follow_front", "follow_links", "watch_clicks", "watch_status", "watch_paste", "show_terminals",
                 "keep_under", "hide_off_taskbar", "check_keepalive", "watch_update", "check_alerts",
                 "watch_releases"):  # never asks GitHub; a trial writes updates.json itself
        if hasattr(P, name) and name not in keep:
            setattr(P, name, lambda self, *a, **k: None)
    if hasattr(P, "follow_terminal") and "follow_terminal" not in keep:
        P.follow_terminal = lambda self, *a, **k: False
    ns["tray"] = lambda *a, **k: None
    ns["hotkey_loop"] = lambda events: None
    ns["load_voice"] = lambda: None
    ns["wsl_roots"] = lambda: []
    ns["Edge"].__init__ = lambda self, hwnd, screen=None: setattr(self, "screen", screen)
    if setup:
        setup(ns)
    panel = P()

    def shoot():
        time.sleep(args.wait)
        got = {}
        for key, title in (("panel", ns["TITLE"]), ("strip", ns["SHOTS_TITLE"]), ("reply", ns["REPLY_TITLE"])):
            h = ns["own_window"](title)
            if h:
                got[key] = capture(h, os.path.join(out, key + ".png"))
        # each page's scale and whether anything runs past its window: [devicePixelRatio, innerWidth, innerHeight,
        # scrollWidth, scrollHeight] of the document (a page cut off has a scroll size over its inner size)
        js = ("JSON.stringify([devicePixelRatio, innerWidth, innerHeight, document.documentElement.scrollWidth,"
              " document.documentElement.scrollHeight])")
        for key, win in (("page", panel.window), ("strip_page", panel.strip), ("reply_page", panel.reply)):
            try:
                got[key] = json.loads(win.evaluate_js(js))
            except Exception as e:
                got[key] = repr(e)
        got["extra"] = ns.get("PAGE_EXTRA")
        got["zooms"] = {k: v for k, v in (getattr(panel, "zooms", None) or {}).items()} if hasattr(panel, "zooms") else None
        with open(os.path.join(out, "rects.json"), "w") as f:
            json.dump(got, f, indent=1, default=str)
        ctypes.windll.kernel32.SetEvent(ns["QUIT_EVENT"])

    def then():
        try:
            act(panel, ns)
        finally:
            ctypes.windll.kernel32.SetEvent(ns["QUIT_EVENT"])

    threading.Thread(target=shoot if act is None else then, daemon=True).start()
    panel.run()


if __name__ == "__main__":
    main()
