# Trial: the way-out and way-back windows (glm-fallback.py's previews) captured hidden. The repo's glm-fallback.py
# runs in this process with its windows cloaked by DWM (DWMWA_CLOAK) before they first show: never seen, never in
# front, still drawn, so PrintWindow captures them. A preview sends, transfers and starts nothing and presses no key.
#   python tools/way-out-shots-trial.py OUT.png [--dsf X] [--wait S] [--src PATH] -- <glm-fallback.py preview arguments>
# e.g.  ... out.png --dsf 2.1875 -- --preview example --codex none --open codex
# Prints the window's rectangle and its page's [devicePixelRatio, innerWidth, innerHeight, scrollWidth,
# scrollHeight] (a page cut off has a scroll size over its inner size). --dsf X starts WebView2 with
# --force-device-scale-factor=X, as on a PC whose display scale times its Text size is X. --src runs another copy of
# glm-fallback.py (e.g. the code before a change).
# Run without -I: pywebview is a user-site package.
import ctypes, ctypes.wintypes as wt, json, os, sys, threading, time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
CLOAK = "ctypes.windll.dwmapi.DwmSetWindowAttribute(int(w.native.Handle.ToInt64()), 13, ctypes.byref(ctypes.c_int(1)), 4)\n"


def main():
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    mine, theirs = argv[:cut], argv[cut + 1:]
    out = os.path.abspath(mine[0])
    dsf = float(mine[mine.index("--dsf") + 1]) if "--dsf" in mine else None
    wait = float(mine[mine.index("--wait") + 1]) if "--wait" in mine else 5
    path = mine[mine.index("--src") + 1] if "--src" in mine else os.path.join(ROOT, "glm-fallback.py")
    if dsf:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--force-device-scale-factor=%s" % dsf
    with open(path, encoding="utf-8") as f:
        src = f.read()
    old = "        if not getattr(w, \"_shown\", False):\n"
    if src.count(old) != 1:
        sys.exit("glm-fallback.py has no single first-show line")
    src = src.replace(old, old + "            " + CLOAK)
    ns = {"__name__": "way_out_trial", "__file__": os.path.abspath(path)}
    exec(compile(src, "glm-fallback.py", "exec"), ns)

    def shoot():
        time.sleep(wait)
        win = next(iter(ns["WIN"].values()), None)
        if not win:
            print("no window")
            os._exit(1)
        hwnd = int(win.native.Handle.ToInt64())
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
        Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out)
        page = win.evaluate_js("JSON.stringify([devicePixelRatio, innerWidth, innerHeight,"
                               " document.documentElement.scrollWidth, document.documentElement.scrollHeight])")
        print(json.dumps({"rect": [r.left, r.top, w, h], "page": json.loads(page)}))
        sys.stdout.flush()
        win.destroy()

    threading.Thread(target=shoot, daemon=True).start()
    sys.argv = ["glm-fallback.py"] + theirs
    ns["main"]()


if __name__ == "__main__":
    main()
