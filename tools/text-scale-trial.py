# Trial: what WebView2 does with Windows' Text size (TextScaleFactor), measured in a hidden pywebview window of the
# panel's kind (per-monitor DPI aware v2, edgechromium), in a fresh WebView2 browser (its own user data folder, so
# the running panel's browser is never shared). Prints, per run: the window's DPI, its client width in physical
# pixels, and the page's devicePixelRatio, innerWidth and a 100-px box's and a 13-px text's measured sizes.
#   python tools/text-scale-trial.py probe [extra browser arguments]   one hidden window, its numbers as JSON
#   python tools/text-scale-trial.py text 125                          the probe at 100 % and at 125 % text
# The "text" run sets HKCU\Software\Microsoft\Accessibility TextScaleFactor for the seconds the second probe takes
# to start its browser, then puts back exactly what was there (absent at 100 %); no setting change is broadcast.
import ctypes, json, os, shutil, subprocess, sys, tempfile, time

user32 = ctypes.windll.user32
PAGE = """<!doctype html><html><head><style>html,body{margin:0}#b{width:100px;height:100px}
#t{font:13px 'Segoe UI';white-space:nowrap;position:absolute}</style></head>
<body><div id=b></div><span id=t>Field Agents Copy as Text</span></body></html>"""
JS = """JSON.stringify({dpr: devicePixelRatio, iw: innerWidth, ih: innerHeight,
 box: document.getElementById('b').getBoundingClientRect().width,
 text: document.getElementById('t').getBoundingClientRect().width,
 vv: window.visualViewport ? visualViewport.scale : null})"""


def probe(args):
    user32.SetProcessDpiAwarenessContext(ctypes.c_ssize_t(-4))
    tmp = tempfile.mkdtemp(prefix="claude-plus-test-textscale-")
    if args:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(args)
    import webview
    out = {}
    w = webview.create_window("claude-plus-test text scale", html=PAGE, width=400, height=300, hidden=True,
                              focus=False, frameless=True, min_size=(0, 0))

    def run():
        for _ in range(100):
            try:
                r = w.evaluate_js(JS)
                if r:
                    out.update(json.loads(r))
                    break
            except Exception:
                pass
            time.sleep(0.1)
        h = user32.FindWindowW(None, "claude-plus-test text scale")
        rc = (ctypes.c_long * 4)()
        user32.GetClientRect(h, rc)
        out["dpi"] = user32.GetDpiForWindow(h)
        out["client_w"] = rc[2]
        out["client_h"] = rc[3]
        w.destroy()

    try:
        webview.start(run, gui="edgechromium", private_mode=True, storage_path=tmp)
    finally:
        for _ in range(20):  # WebView2's processes let go of the folder a moment after the window
            shutil.rmtree(tmp, ignore_errors=True)
            if not os.path.exists(tmp):
                break
            time.sleep(0.25)
    print(json.dumps(out))


def text(pct):
    import winreg
    key = r"Software\Microsoft\Accessibility"
    me = [sys.executable, os.path.abspath(__file__), "probe"]
    base = json.loads(subprocess.run(me, capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[-1])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        try:
            old = winreg.QueryValueEx(k, "TextScaleFactor")
        except OSError:
            old = None
        winreg.SetValueEx(k, "TextScaleFactor", 0, winreg.REG_DWORD, int(pct))
        try:
            p = subprocess.Popen(me, stdout=subprocess.PIPE, text=True)
            time.sleep(6)  # the browser has started and read its settings by then
        finally:
            if old is None:
                winreg.DeleteValue(k, "TextScaleFactor")
            else:
                winreg.SetValueEx(k, "TextScaleFactor", 0, old[1], old[0])
    scaled = json.loads(p.communicate(timeout=60)[0].strip().splitlines()[-1])
    print("text 100 %:", json.dumps(base))
    print("text %s %%:" % pct, json.dumps(scaled))


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        probe(sys.argv[2:])
    else:
        text(sys.argv[2])
