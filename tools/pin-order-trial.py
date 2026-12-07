# Trial: the Reply window's pin chips dragged into an order that is kept (asked 2026-12-07), in instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile, never the real reply-pins.json): one made-up session with
# five named pins, so the chips take two rows, driven with WebView2's DevTools Input events (no OS input): the fourth
# pin dragged to the first's place, a drag cancelled with Esc, a drag past Latest, a drag tried on Latest, a click, a
# double click, an x; then the panel run a second time on the pins file the first run left.
#   python tools/pin-order-trial.py OUT, then python tools/pin-order-trial.py OUT --again (the restart)
# OUT gets mid.png, latest.png and result.json. Look at them, then delete them.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
SID = str(uuid.UUID(int=1))
NAMES = ["Release plan and dates", "Invoice fourteen notes", "Tax line question", "Delivery listed twice",
         "Totals for March"]
STATE = """JSON.stringify({
  chips: [...document.querySelectorAll("#chips .chip .w")].map(w => w.textContent),
  rows: new Set([...document.querySelectorAll("#chips .chip")].map(c => Math.round(c.getBoundingClientRect().top))).size,
  on: (document.querySelector("#chips .chip.on .w") || {}).textContent || "",
  field: !!document.querySelector("#chips .ren input"),
  notes: [...document.querySelectorAll("#stays")].map(n => n.textContent),
  lifted: (document.querySelector("#chips .chip.drag .w") || {}).textContent || "",
  moved: [...document.querySelectorAll("#chips .chip")].filter(c => c.style.transform).length})"""


def act(out, home, got, again):
    pins = os.path.join(home, ".claude", "state", "agent-panel", "reply-pins.json")

    def run(panel, ns):
        time.sleep(8)
        win = panel.reply
        wv = win.native.browser.webview
        from System import Func, Object

        def cdp(method, params):
            task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
            for _ in range(200):
                if task.IsCompleted:
                    return
                time.sleep(0.01)

        def mouse(kind, at, held=True, count=1):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": at[0], "y": at[1], "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": count})

        def mid(n, part=".go"):  # the middle of chip n (0: Latest)
            r = json.loads(win.evaluate_js("(() => { const r = document.querySelectorAll('#chips .chip')[%d]"
                                           ".querySelector('%s').getBoundingClientRect(); return JSON.stringify("
                                           "[r.left + r.width / 2, r.top + r.height / 2]); })()" % (n, part)))
            return r

        def state():
            return json.loads(win.evaluate_js(STATE))

        def saved():
            with open(pins, encoding="utf-8") as f:
                return [p["name"] for p in json.load(f).get(SID, [])]

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        def drag(a, b, drop=True):
            mouse("mouseMoved", a, held=False)
            mouse("mousePressed", a)
            for k in (1, 2, 3):
                mouse("mouseMoved", [a[0] + (b[0] - a[0]) * k / 3, a[1] + (b[1] - a[1]) * k / 3])
                time.sleep(0.1)
            time.sleep(0.3)
            if drop:
                mouse("mouseReleased", b)
                time.sleep(1.5)

        def click(at, count=1):
            mouse("mouseMoved", at, held=False)
            for k in range(1, count + 1):
                mouse("mousePressed", at, count=k)
                mouse("mouseReleased", at, count=k)
                time.sleep(0.08)
            time.sleep(0.8)

        got["start"] = state()
        if again:
            return
        to = mid(1)
        drag(mid(4), to, drop=False)
        got["mid"] = state()
        shot("mid")
        mouse("mouseReleased", to)
        time.sleep(1.5)
        got["dropped"], got["saved"] = state(), saved()
        drag(mid(3), mid(1), drop=False)
        for kind in ("rawKeyDown", "keyUp"):
            cdp("Input.dispatchKeyEvent", {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
        time.sleep(0.5)
        mouse("mouseReleased", mid(1))
        time.sleep(1)
        got["escape"], got["savedEscape"] = state(), saved()
        drag(mid(2), [2, mid(0)[1]])  # past Latest, to the window's left edge
        got["past"], got["savedPast"] = state(), saved()
        at = mid(0)
        drag(at, [at[0] + 150, at[1]], drop=False)
        got["latest"] = state()
        shot("latest")
        mouse("mouseReleased", [at[0] + 150, at[1]])
        time.sleep(2.2)
        got["latestAfter"], got["savedLatest"] = state(), saved()
        click(mid(2))
        got["click"] = state()
        time.sleep(0.6)
        click(mid(2), count=2)
        got["double"] = state()
        win.evaluate_js("renameEnd(false)")
        click(mid(5, ".x"))
        got["x"], got["savedX"] = state(), saved()
        with open(pins, encoding="utf-8") as f:
            got["file"] = json.load(f)
    return run


def main():
    out, again = os.path.abspath(sys.argv[1]), "--again" in sys.argv
    os.makedirs(out, exist_ok=True)
    result = os.path.join(out, "result.json")
    base = tempfile.mkdtemp(prefix="claude-plus-test-pinorder-")
    home = os.path.join(base, "home")
    got, kept = {}, None
    if again:  # a restart: a fresh instance on the pins file the first run left
        with open(result, encoding="utf-8") as f:
            first = json.load(f)
        kept = first["file"]

    def setup(ns):
        data = kept or {SID: [{"id": "p%d" % k, "at": None, "text": "Reply %d." % k, "pinned": 100 + k, "name": n}
                              for k, n in enumerate(NAMES)]}
        with open(os.path.join(home, ".claude", "state", "agent-panel", "reply-pins.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    class A:
        dsf, dock, wait = 1.0, "right", 8
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
    try:
        ist.run(A, out, base, act=act(out, home, got, again), setup=setup)
        if again:
            got = dict(first, restarted=got["start"])
        with open(result, "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1)
        print(json.dumps({k: v for k, v in got.items() if k != "file"}, indent=1), flush=True)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
