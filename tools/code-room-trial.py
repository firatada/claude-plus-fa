# Trial (2026-12-13, the maintainer, after fbab922: "it does not let me grab from the line the code is on and pull"):
# a press in a code block that is NOT on the code's characters (room right of a short line, the indent, the gap
# between lines, the head row) must draw the area at once, in any direction, also inside the block; a press on the
# characters still selects them. Same hidden test instance and stubbed clipboard as code-area-trial.py.
#   python tools/code-room-trial.py OUT
# OUT gets result.json and a picture per case. Run without -I: pywebview is a user-site package.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ist = load("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))

WIDE = "x = 1\n    y = " + "+".join("v%d" % i for i in range(60)) + "\nz = 3"
REPLY = ("Two lines:\n\n```\nPolitically exposed person\nfrom the AML check, at S1.2\n```\n\n"
         "A wide one:\n\n```\n" + WIDE + "\n```\n\nThe end.")

MID = """JSON.stringify({drawing: document.body.classList.contains("drawing"),
  inarea: [...document.querySelectorAll(".inarea")].map(e => e.dataset.n), sel: String(getSelection())})"""
AFTER = """JSON.stringify({boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for),
  frames: document.querySelectorAll(".agroup").length, sel: String(getSelection()),
  open: [...document.querySelectorAll("#replies .code")].map(c => c.classList.contains("open")),
  active: document.activeElement ? document.activeElement.tagName + "." + document.activeElement.className : ""})"""


def act(out, results):
    def run(panel, ns):
        time.sleep(8)
        win = panel.reply
        wv = win.native.browser.webview
        from System import Func, Object
        fake = {"text": "OLDER", "seq": 1, "writes": []}

        def write(text, expect=None, user32=None, kernel32=None, quick=False, since=None, last=None):
            fake["text"], fake["seq"] = text, fake["seq"] + 1
            fake["writes"].append(text)
            return text
        panel.reply_mod.set_clipboard_text = write
        ns["ReplyApi"].clip_seq = lambda self: fake["seq"]

        def cdp(method, params):
            task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
            for _ in range(200):
                if task.IsCompleted:
                    return
                time.sleep(0.01)

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def js(s):
            return json.loads(win.evaluate_js(s))

        def rect(sel, i=0):
            return js("(() => { const e = document.querySelectorAll(%s)[%d]; if (!e) return 'null';"
                      " const r = e.getBoundingClientRect(); return JSON.stringify([r.left, r.top, r.width, r.height]); })()"
                      % (json.dumps(sel), i))

        def reset():
            win.evaluate_js("getSelection().removeAllRanges(); document.activeElement && document.activeElement.blur"
                            " && document.activeElement.blur(); document.querySelectorAll('#replies .code').forEach(c => c.classList.add('open'))")
            win.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            mouse("mouseMoved", 5, 5, held=False)
            time.sleep(0.6)

        def cursor_at(x, y):
            mouse("mouseMoved", x, y, held=False)
            time.sleep(0.15)
            return win.evaluate_js("(() => { const e = document.elementFromPoint(%s, %s); return e ? getComputedStyle(e).cursor : ''; })()" % (x, y))

        def drag(name, p, q):
            reset()
            fake["writes"].clear()
            cur = cursor_at(p[0], p[1])
            mouse("mousePressed", p[0], p[1])
            mid = None
            for k in range(1, 11):
                mouse("mouseMoved", p[0] + (q[0] - p[0]) * k / 10, p[1] + (q[1] - p[1]) * k / 10)
                if k == 9:
                    mid = js(MID)
            mouse("mouseReleased", q[0], q[1])
            time.sleep(0.6)
            results[name] = {"from": p, "to": q, "cursor": cur, "mid": mid, "after": js(AFTER), "writes": list(fake["writes"])}
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        def click(name, p):
            reset()
            mouse("mouseMoved", p[0], p[1], held=False)
            mouse("mousePressed", p[0], p[1])
            mouse("mouseReleased", p[0], p[1])
            time.sleep(0.5)
            results[name] = {"at": p, "after": js(AFTER)}

        pre = rect("#replies .code pre")
        head = rect("#replies .code > button")
        code = rect("#replies .code")
        nxt = rect('#replies [data-n="2"]')
        line1 = pre[1] + 9  # line box 18 px, no top padding
        right = (pre[0] + pre[2] - 40, line1)
        results["layout"] = {"pre": pre, "head": head, "code": code, "next": nxt}
        drag("room-right-down", right, (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        drag("room-right-up-inside", (pre[0] + pre[2] - 40, pre[1] + 27), (pre[0] + pre[2] - 140, pre[1] + 6))
        drag("room-right-sideways-inside", right, (pre[0] + pre[2] - 140, line1))
        drag("indent-down", (pre[0] + 12, line1), (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        drag("line-gap-down", (pre[0] + 60, pre[1] + 18), (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        drag("bottom-pad-down", (pre[0] + 60, pre[1] + pre[3] - 3), (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        drag("head-down", (head[0] + 220, head[1] + head[3] / 2), (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        drag("text-sideways", (pre[0] + 40, line1), (pre[0] + 160, line1))
        drag("text-down-out", (pre[0] + 40, line1), (nxt[0] + 40, nxt[1] + nxt[3] / 2))
        reset()
        results["cursor-text"] = cursor_at(pre[0] + 40, line1)
        results["cursor-room"] = cursor_at(right[0], right[1])
        results["cursor-gap"] = cursor_at(pre[0] + 60, pre[1] + 18)
        results["cursor-head"] = cursor_at(head[0] + 220, head[1] + head[3] / 2)
        click("click-room", right)
        click("click-head", (head[0] + 220, head[1] + head[3] / 2))
        # the wide block: room right of its short first line, with the block scrolled sideways and not
        reset()
        wpre = rect("#replies .code pre", 1)
        end = rect('#replies [data-n="4"]')
        results["layout"]["wide"] = wpre
        drag("wide-room-down", (wpre[0] + 200, wpre[1] + 9), (end[0] + 40, end[1] + end[3] / 2))
        win.evaluate_js("document.querySelectorAll('#replies .code pre')[1].scrollLeft = 300")
        time.sleep(0.3)
        drag("wide-scrolled-room-down", (wpre[0] + 200, wpre[1] + 9), (end[0] + 40, end[1] + end[3] / 2))
        win.evaluate_js("document.querySelectorAll('#replies .code pre')[1].scrollLeft = 300")
        time.sleep(0.3)
        drag("wide-scrolled-text-sideways", (wpre[0] + 200, wpre[1] + 27), (wpre[0] + 340, wpre[1] + 27))
        results["wide-scrollLeft-after"] = js("String(document.querySelectorAll('#replies .code pre')[1].scrollLeft)")
        # its own sideways bar (or the sticky one standing in for it): a drag there scrolls, never draws
        hb = rect("#hbar")
        bar = hb if hb and hb[2] and hb[3] and js("!document.getElementById('hbar').hidden && getComputedStyle(document.getElementById('hbar')).display !== 'none'") else [wpre[0], wpre[1] + wpre[3] - 5, wpre[2], 5]
        results["bar"] = bar
        win.evaluate_js("document.querySelectorAll('#replies .code pre')[1].scrollLeft = 0")
        drag("bar-sideways", (bar[0] + 30, bar[1] + bar[3] / 2), (bar[0] + 200, bar[1] + bar[3] / 2))
        results["bar-scrollLeft-after"] = js("String(document.querySelectorAll('#replies .code pre')[1].scrollLeft)")
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-coderoom-")
    results = {}

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(ROOT, "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, results), reply=REPLY)
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
