# Trial: the sideways bar kept in sight (2026-12-13). Runs the repo's panel as instance-shots-trial.py's hidden test
# instance (cloaked windows, a made-up profile), with WebView2's DevTools input only (no OS input: nothing of the
# maintainer's is clicked, focused or raised). A reply with a long code block of wide lines and a wide table: the code
# wraps its lines (2026-12-18), so no #hbar and no bar of its own there; at the table it measures #hbar against the
# visible area and the block (the real window's own scroll bars, which headless Edge hides), drags its thumb, swipes
# sideways on the table, wheels up and down on the bar, scrolls to the table's end (the block's own bar takes over).
# Writes result.json and code.png, table.png, end.png (the Reply window):
#   python tools/sticky-bar-trial.py OUT
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

CODE = "\n".join("line %02d " % i + "x" * 260 + " end" for i in range(60))
TABLE = ("| " + " | ".join("column %d" % c for c in range(40)) + " |\n|" + "---|" * 40 + "\n" +
         "\n".join("| " + " | ".join("r%02d c%d" % (i, c) for c in range(40)) + " |" for i in range(30)))
REPLY = "Run this.\n\n```text\n" + CODE + "\n```\n\nThen this table.\n\n" + TABLE + "\n\nDone."

STATE = """(sel => { const h = document.getElementById("hbar"), b = document.getElementById("body"), t = document.querySelector(sel);
  const r = b.getBoundingClientRect(), q = h.getBoundingClientRect(), e = t.getBoundingClientRect();
  return JSON.stringify({shown: !h.hidden, bar: [Math.round(q.left), Math.round(q.top), Math.round(q.width), Math.round(q.height)],
    view: Math.round(r.top + b.clientTop + b.clientHeight), block: [Math.round(e.left + t.clientLeft), t.clientWidth],
    own: t.offsetHeight - t.clientHeight, hx: h.scrollLeft, tx: t.scrollLeft, top: b.scrollTop, ground: h.style.background,
    boxes: document.querySelectorAll("#replies .ansrow").length, area: document.getElementById("area").hidden,
    sel: getSelection().toString(), active: document.activeElement && document.activeElement.id}); })(%s)"""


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

        def mouse(kind, x, y, **kw):
            cdp("Input.dispatchMouseEvent", dict({"type": kind, "x": x, "y": y}, **kw))

        def state(sel):
            return json.loads(win.evaluate_js(STATE % json.dumps(sel)))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name))

        def thumb():
            return json.loads(win.evaluate_js("(() => { const q = document.getElementById('hbar').getBoundingClientRect();"
                                              " return JSON.stringify([q.left + 20, q.top + q.height / 2]); })()"))

        def drag(dx):
            x, y = thumb()
            mouse("mouseMoved", x, y)
            mouse("mousePressed", x, y, button="left", buttons=1, clickCount=1)
            for i in range(1, 9):
                mouse("mouseMoved", x + dx * i / 8, y, button="left", buttons=1)
                time.sleep(0.03)
            mouse("mouseReleased", x + dx, y, button="left", buttons=0, clickCount=1)
            time.sleep(0.4)

        def scroll_to(js):
            win.evaluate_js("(() => { const b = document.getElementById('body'); %s })()" % js)
            time.sleep(0.4)

        code, table = "#replies .code pre", "#replies div.table"
        r = {"code": state(code)}  # wrapped: shown false, own 0
        shot("code.png")
        scroll_to("const t = document.querySelector('#replies div.table');"
                  " b.scrollTop += t.getBoundingClientRect().top - b.getBoundingClientRect().top - 40;")
        r["table"] = state(table)
        shot("table.png")
        drag(120)
        r["tdragged"] = state(table)
        q = json.loads(win.evaluate_js("(() => { const q = document.querySelector('#replies div.table').getBoundingClientRect();"
                                       " return JSON.stringify([q.left + 200, q.top + 100]); })()"))
        mouse("mouseWheel", q[0], q[1], deltaX=120, deltaY=0)
        time.sleep(0.4)
        r["swiped"] = state(table)
        x, y = thumb()
        mouse("mouseWheel", x, y, deltaX=0, deltaY=100)
        time.sleep(0.4)
        r["wheeled"] = state(table)
        scroll_to("const t = document.querySelector('#replies div.table');"
                  " b.scrollTop += t.getBoundingClientRect().bottom - (b.getBoundingClientRect().top + b.clientHeight) + 30;")
        r["end"] = state(table)
        shot("end.png")
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(r, f, indent=1)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-stickybar-")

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
