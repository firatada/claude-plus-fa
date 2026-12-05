# Trial: a table's rows answered one by one in the real reply window (asked 2026-12-05). Runs the repo's panel as
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with a reply holding a numbered
# table shaped like the maintainer's (made-up content), then drives the reply page with WebView2's DevTools Input
# events (no OS input: nothing of the maintainer's is clicked, focused or raised): the pointer rests on a row (its
# hint), a click on row 2 opens its box and an answer is typed, the same on row 1, a click on the header row opens the
# table's box, a drag over rows 2 and 3 frames them. Writes what each step left:
#   python tools/table-row-trial.py OUT
# OUT gets result.json (each step's page state and the drafts file) and hover.png, row.png, rows-answered.png,
# header.png, drag.png (the reply window after each). Run without -I: pywebview is a user-site package. The profile is
# deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("Three open points, one row each:\n\n"
         "| # | Topic | Decision | Effect |\n|---|---|---|---|\n"
         "| 8 | Today's `invalid` answer | R13 (\"a value is unknown\") and Refer | None |\n"
         "| 9 | Age and income stop at S1.1 | Recorded as a decline with the RC code and the customer letter; "
         "it can be appealed like today's decline | None |\n"
         "| 10 | Change in D5 (`incomeGap`) | One call reads the calculation; a decision table per currency in D6 | "
         "Looks different from the rest of the product |\n\n"
         "Shall I go ahead with these?")

STATE = """JSON.stringify({
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.firstChild.value, !!r.closest(".boxtr")]),
  framed: [...document.querySelectorAll("#replies tr[data-rf]")].map(e => e.dataset.key || "box"),
  tip: (document.querySelector(".tip") || {}).textContent || "",
  count: document.getElementById("count").textContent,
  focus: document.activeElement && document.activeElement.closest(".ansrow") ? document.activeElement.closest(".ansrow").dataset.for : ""})"""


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

        def leave():
            win.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.4)

        row = lambda n: '#replies tr.row:nth-child(%d) td:nth-child(2)' % n
        r = {}
        # rest on row 2: the row tints alone, its hint after the usual delay
        mouse("mouseMoved", *mid('#replies tr.row[data-key$=".2"] td:nth-child(2)'), held=False)
        time.sleep(0.8)
        r["hover"] = state()
        shot("hover")
        click(*mid('#replies tr.row[data-key$=".2"] td:nth-child(2)'))
        cdp("Input.insertText", {"text": "Keep it as it is, the letter is enough."})
        time.sleep(0.6)
        r["row"] = state()
        shot("row")
        leave()
        click(*mid('#replies tr.row[data-key$=".1"] td:nth-child(3)'))
        cdp("Input.insertText", {"text": "Refer only, no R13."})
        time.sleep(0.6)
        leave()
        r["rows"] = state()
        shot("rows-answered")
        click(*mid("#replies .para.table th:nth-child(2)"))
        time.sleep(0.4)
        r["header"] = state()
        shot("header")
        leave()
        # a drag from beside row 2 down into row 3: the rows framed, one box under the last
        a, b = rect('#replies tr.row[data-key$=".2"]'), rect('#replies tr.row[data-key$=".3"]')
        x0, y0 = a[0] + 40, a[1] + 6
        mouse("mouseMoved", x0, y0, held=False)
        mouse("mousePressed", x0, y0)
        for k in range(1, 11):
            mouse("mouseMoved", x0 + 20 * k, y0 + (b[1] + 10 - y0) * k / 10)
        mouse("mouseReleased", x0 + 200, b[1] + 10)
        time.sleep(0.5)
        cdp("Input.insertText", {"text": "Both need a test case."})
        time.sleep(0.6)
        r["drag"] = state()
        shot("drag")
        leave()
        r["drafts"] = read("reply-drafts.json")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-tablerow-")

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
