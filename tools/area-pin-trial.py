# Trial: a framed part pinned in the real reply window. Runs the repo's panel as instance-shots-trial.py's hidden test
# instance (cloaked windows, a made-up profile) with a reply holding a numbered question and three bullets, then drives
# the reply page with WebView2's DevTools Input events (no OS input: nothing of the maintainer's is clicked, focused or
# raised): a drag frames the question and its bullets, Pin in the frame's box pins it, an answer is typed, the chip is
# pressed (the part alone), then its x. Writes what each step left:
#   python tools/area-pin-trial.py OUT
# OUT gets result.json (each step's page state, the pins and drafts files) and area.png, pinned.png, view.png,
# unpinned.png (the reply window after each). Run without -I: pywebview is a user-site package. The profile is deleted
# at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("The plan is agreed. Two things to settle:\n\n"
         "2. **What did we call these?** The plan decides it this way:\n\n"
         "- **Object:** the common name of all five. Rule, Decision table, Decision tree, Calculation, Decision flow.\n"
         "- **Block:** every piece inside a flow. A flow and a single rule are objects, not blocks.\n"
         "- **Split:** the branching point in a flow. Not picked in New Rule, added from a block's + button.\n\n"
         "Shall I write these into the glossary?")

STATE = """JSON.stringify({
  drawn: [...document.querySelectorAll("#replies [data-n]")].map(e => +e.dataset.n),
  frame: [...document.querySelectorAll(".agroup")].map(g => [...g.querySelectorAll("[data-n]")].map(e => +e.dataset.n)),
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.firstChild.value]),
  pin: [...document.querySelectorAll("#replies .apin")].map(b => b.classList.contains("on")),
  chips: [...document.querySelectorAll("#chips .chip")].map(c => [c.className, c.querySelector(".w").textContent, (c.querySelector(".at") || {}).textContent || ""]),
  whole: document.getElementById("whole").hidden, count: document.getElementById("count").textContent,
  focus: !!(document.activeElement && document.activeElement.closest("#replies .ansrow"))})"""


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

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def click(x, y):
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            time.sleep(0.3)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const r = document.querySelector(%s).getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        def mid(sel):
            r = rect(sel)
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {}
        # a drag from beside the question down into the last bullet: one frame, its box, Pin beside the quick answer
        a, b = rect('#replies [data-n="1"]'), rect('#replies [data-n="4"]')
        x0, y0 = a[0] + a[2] - 30, a[1] + 4
        mouse("mouseMoved", x0, y0, held=False)
        mouse("mousePressed", x0, y0)
        for k in range(1, 11):
            mouse("mouseMoved", x0 - 20 * k, y0 + (b[1] + 6 - y0) * k / 10)
        mouse("mouseReleased", x0 - 200, b[1] + 6)
        time.sleep(0.5)
        r["area"] = state()
        shot("area")
        click(*mid("#replies .ansrow.area .apin"))
        time.sleep(0.5)
        r["pinned"] = state()
        r["pinsFile"] = read("reply-pins.json")
        shot("pinned")
        cdp("Input.insertText", {"text": "Konuşalım, Split adı kalsın."})
        time.sleep(0.8)
        win.evaluate_js("document.activeElement && document.activeElement.blur()")
        time.sleep(0.5)
        click(*mid("#chips .chip.area .go"))
        time.sleep(0.5)
        r["view"] = state()
        r["drafts"] = read("reply-drafts.json")
        shot("view")
        click(*mid("#chips .chip.area .x"))
        time.sleep(0.8)
        r["unpinned"] = state()
        r["pinsAfter"] = read("reply-pins.json")
        r["draftsAfter"] = read("reply-drafts.json")
        shot("unpinned")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-areapin-")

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
