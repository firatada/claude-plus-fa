# Trial: a pin's own name in the real reply window. Runs the repo's panel as instance-shots-trial.py's hidden test
# instance (cloaked windows, a made-up profile) with one reply, then drives the reply page with WebView2's DevTools
# Input events (no OS input: nothing of the maintainer's is clicked, focused or raised): Pin pins the reply, a double
# click on its chip opens the name field, a name is typed and kept with Enter, then a long one, and the pointer rests on
# the chip for its tooltip. Writes what each step left:
#   python tools/pin-name-trial.py OUT
# OUT gets result.json (each step's chip row and the pins file) and rest.png, editing.png, named.png, long.png (the
# reply window after each). Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("The release plan is agreed.\n\n- Ship the build on Thursday.\n- Write the notes on Friday.\n\n"
         "Shall I start with the build?")
LONG = "Release plan for the build and the notes"

STATE = """JSON.stringify({
  chips: [...document.querySelectorAll("#chips .chip")].map(c => [c.className, (c.querySelector(".w") || {}).textContent || "",
    Math.round(c.getBoundingClientRect().width)]),
  field: (document.querySelector("#chips .ren input") || {}).value,
  focus: !!(document.activeElement && document.activeElement.matches("#chips .ren input")),
  tip: (document.querySelector(".tip") || {}).textContent || ""})"""


def act(out, home):
    state_dir = os.path.join(home, ".claude", "state", "agent-panel")

    def read(name):
        try:
            with open(os.path.join(state_dir, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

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

        def mouse(kind, x, y, held=True, count=1):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": count})

        def click(x, y, count=1):
            mouse("mouseMoved", x, y, held=False)
            for k in range(1, count + 1):
                mouse("mousePressed", x, y, count=k)
                mouse("mouseReleased", x, y, count=k)
                time.sleep(0.08)
            time.sleep(0.4)

        def key(name, code, vk):
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code, "windowsVirtualKeyCode": vk})
            time.sleep(0.3)

        def mid(sel):
            r = json.loads(win.evaluate_js("(() => { const r = document.querySelector(%s).getBoundingClientRect();"
                                           " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {}
        click(*mid("#replies .rtop .rpin"))  # pin the reply: its chip shows its time
        time.sleep(0.5)
        r["rest"] = state()
        shot("rest")
        click(*mid('#chips .chip:not(:first-child) .go'), count=2)  # a double click: the name field
        r["editing"] = state()
        shot("editing")
        cdp("Input.insertText", {"text": "Release plan"})
        key("Enter", "Enter", 13)
        r["named"] = state()
        r["pinsNamed"] = read("reply-pins.json")
        shot("named")
        click(*mid('#chips .chip:not(:first-child) .go'), count=2)
        win.evaluate_js("document.querySelector('#chips .ren input').select()")
        cdp("Input.insertText", {"text": LONG})
        key("Enter", "Enter", 13)
        x, y = mid('#chips .chip:not(:first-child) .go')
        mouse("mouseMoved", x - 6, y, held=False)
        mouse("mouseMoved", x, y, held=False)
        time.sleep(0.7)  # the tooltip's 400 ms
        r["long"] = state()
        r["pinsLong"] = read("reply-pins.json")
        shot("long")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-pinname-")

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, os.path.join(base, "home")), reply=REPLY)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
