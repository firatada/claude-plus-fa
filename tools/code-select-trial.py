# Trial: a code block's text in the real reply window, through pywebview (text_select=False puts user-select: none on
# body). Runs the repo's panel as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile)
# with a reply holding a PowerShell block, then drives the reply page with WebView2's DevTools Input.dispatchMouseEvent
# (no OS input: nothing of the maintainer's is clicked, focused or raised) and writes what each step left:
#   python tools/code-select-trial.py OUT
# OUT gets result.json and drag.png, double.png, click.png (the reply window after each). Ctrl+C is not tried here:
# it would write the maintainer's clipboard (test-reply.py's PywebviewMousePage checks it in headless Edge).
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("Run this first.\n\n```powershell\nGet-ChildItem -Recurse -Filter *.json\nSort-Object Length -Descending\n"
         "Select-Object -First 20\n```\n\nThen tell me what it lists.")

STATE = """JSON.stringify({sel: getSelection().toString(),
  rows: [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for),
  focus: !!(document.activeElement && document.activeElement.closest("#replies .ansrow")),
  area: document.getElementById("area").hidden, framed: document.querySelectorAll(".agroup").length,
  open: !!document.querySelector("#replies .para.code.open")})"""


def act(out):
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

        def mouse(kind, x, y, count=1, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": count})

        def click(x, y, n=1):
            for k in range(1, n + 1):
                mouse("mousePressed", x, y, k)
                mouse("mouseReleased", x, y, k)
            time.sleep(0.15)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        def clear():
            win.evaluate_js("getSelection().removeAllRanges(); document.activeElement && document.activeElement.blur()")
            time.sleep(0.15)

        r = {}
        r["page"] = json.loads(win.evaluate_js(
            "JSON.stringify([devicePixelRatio, innerWidth, innerHeight, [...document.head.querySelectorAll('style')]"
            ".some(s => s.textContent.includes('user-select: none'))])"))
        def where():
            """The first line of code, the first paragraph's middle and the code block's head, read again before each
            step: a box opened above a block moves it down."""
            q = json.loads(win.evaluate_js(
                "(() => { const r = document.querySelector('#replies .para.code pre').getBoundingClientRect();"
                " const p = document.querySelector('#replies .para[data-key=\"m1#0\"]').getBoundingClientRect();"
                " const h = document.querySelector('#replies .para.code > button:not(.ccopy)').getBoundingClientRect();"
                " return JSON.stringify([r.left, r.top, p.left, p.top, p.height, h.left, h.top, h.height]); })()"))
            return q[0] + 40, q[1] + 9, (q[2] + 30, q[3] + q[4] / 2), (q[5] + 60, q[6] + q[7] / 2)

        r["userSelect"] = json.loads(win.evaluate_js(
            "JSON.stringify(['body', '#replies .para[data-key=\"m1#0\"]', '#replies .para.code', '#replies .para.code pre']"
            ".map(s => getComputedStyle(document.querySelector(s)).userSelect))"))
        # a drag along the first line: part of it selected, no box, no area
        x, y, para, head = where()
        mouse("mouseMoved", x, y, held=False)
        mouse("mousePressed", x, y)
        for k in range(1, 11):
            mouse("mouseMoved", x + 15 * k, y)
        mouse("mouseReleased", x + 150, y)
        time.sleep(0.15)
        r["drag"] = state()
        shot("drag")
        clear()
        # a double click: a word (its first click opens the box, as on any block); a triple click on the second line:
        # that line (its first click closes the empty box again)
        x, y, para, head = where()
        r["double"] = (click(x + 4, y, 2), state())[1]
        shot("double")
        clear()
        x, y, para, head = where()
        r["triple"] = (click(x + 4, y + 18, 3), state())[1]
        clear()
        # a click in place on the second line: the code block's Answer box, caret in it; its head only folds
        r["before"] = state()
        x, y, para, head = where()
        r["click"] = (click(x, y + 18), state())[1]
        shot("click")
        x, y, para, head = where()
        r["head"] = (click(*head), state())[1]
        # measured, not changed: a double click on a paragraph (the rest of the page keeps today's behaviour)
        x, y, para, head = where()
        r["paraDouble"] = (click(*para, 2), state())[1]
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(r, f, indent=1)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-codeselect-")

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out), reply=REPLY)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
