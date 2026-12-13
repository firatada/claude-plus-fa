# Trial (2026-12-13, the maintainer: "it does not let me select an area" over a code block and its typed answer):
# every way a drag over a code block plus its own answer box can start, in instance-shots-trial.py's hidden test
# instance (cloaked windows, a made-up profile), driven by WebView2's DevTools Input events (no OS input). The
# clipboard is never touched: the one text writer (agent-reply.py set_clipboard_text) and ReplyApi.clip_seq are
# stubbed with a fake clipboard that keeps the same rules (expect, since, last), so "Not copied" can be reproduced.
#   python tools/code-area-trial.py OUT
# Cases since the fix: a drag from the code's text out of its block draws the area; a rectangle over a block's box
# counts as that block; a drag after "Not copied"; a click on the code. OUT gets result.json and a picture per case. Run without -I: pywebview is a user-site package.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ist = load("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))

REPLY = ("The rule reads like this:\n\n"
         "```\nCount CRK credits:\n  • of the customer and guarantors\n  • in class B, C, D or E\n"
         "  • in the last 12 months\n```\n\n"
         "Shall I write the other rules the same way?")
ANSWER = "Put the sum of and count of parts in brackets."

STATE = """JSON.stringify({
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.querySelector(".ans").innerText, r.classList.contains("area")]),
  frames: document.querySelectorAll(".agroup").length,
  notes: [...document.querySelectorAll(".cnote")].map(n => n.textContent),
  say: (document.getElementById("say") || {}).textContent || "",
  areaNote: document.getElementById("areaNote").hidden ? "" : document.getElementById("areaNote").textContent,
  sel: String(getSelection()), active: document.activeElement ? document.activeElement.tagName + "." + document.activeElement.className : ""})"""

MID = """JSON.stringify({drawing: document.body.classList.contains("drawing"), area: !!document.getElementById("area") && !document.getElementById("area").hidden && getComputedStyle(document.getElementById("area")).display !== "none",
  inarea: [...document.querySelectorAll(".inarea")].map(e => e.dataset.n), sel: String(getSelection()),
  boxSel: (s => s.anchorNode && s.anchorNode.parentElement && s.anchorNode.parentElement.closest(".ans") ? String(s) : "")(getSelection())})"""


def act(out, results):
    def run(panel, ns):
        time.sleep(8)
        win = panel.reply
        wv = win.native.browser.webview
        from System import Func, Object
        fake = {"text": "OLDER", "seq": 1, "writes": []}

        def write(text, expect=None, user32=None, kernel32=None, quick=False, since=None, last=None):
            if since is not None and since != fake["seq"]:
                return None
            if expect is not None and fake["text"] != expect:
                return None
            if last is not None and fake["text"] and fake["text"] != last:
                return None
            fake["text"], fake["seq"] = text, fake["seq"] + 1
            fake["writes"].append(text)
            return text
        panel.reply_mod.set_clipboard_text = write
        ns["ReplyApi"].clip_seq = lambda self: fake["seq"]

        def other_copy(text):  # the person's own copy (Ctrl+C, a screenshot), made on the fake clipboard
            fake["text"], fake["seq"] = text, fake["seq"] + 1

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
            time.sleep(0.4)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); if (!e) return 'null';"
                                              " const r = e.getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        def drag(p, q):
            mouse("mouseMoved", p[0], p[1], held=False)
            mouse("mousePressed", p[0], p[1])
            mid = None
            for k in range(1, 11):
                mouse("mouseMoved", p[0] + (q[0] - p[0]) * k / 10, p[1] + (q[1] - p[1]) * k / 10)
                if k == 9:
                    mid = json.loads(win.evaluate_js(MID))
            mouse("mouseReleased", q[0], q[1])
            time.sleep(0.6)
            return mid

        def setup():  # a fresh page: the code block's box opened by a click on its text, the answer typed in it
            win.evaluate_js("document.activeElement && document.activeElement.blur && document.activeElement.blur();"
                            "document.querySelectorAll('#replies .ansrow').forEach(r => { const t = r.querySelector('.ans');"
                            " if (t && t.innerText.trim()) { t.focus(); document.execCommand('selectAll'); document.execCommand('delete'); t.blur(); } })")
            time.sleep(0.6)
            win.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
            pre = rect("#replies .code pre")
            click(pre[0] + 40, pre[1] + 10)
            cdp("Input.insertText", {"text": ANSWER})
            time.sleep(1.0)
            win.evaluate_js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
            time.sleep(0.5)

        def case(name, start, end, before=None):
            setup()
            if before:
                before()
            fake["writes"].clear()
            lay = {k: rect(s) for k, s in (("code", "#replies .code"), ("head", "#replies .code > button"),
                                            ("pre", "#replies .code pre"), ("row", "#replies .ansrow"),
                                            ("box", "#replies .ansrow .ans"), ("reply", "#replies .reply"),
                                            ("body", "#body"), ("next", '#replies [data-n="2"]'))}
            p, q = start(lay), end(lay)
            mid = drag(p, q)
            results[name] = {"from": p, "to": q, "mid": mid, "after": json.loads(win.evaluate_js(STATE)),
                             "writes": list(fake["writes"]), "layout": lay}
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        in_box = lambda l: (l["box"][0] + 30, l["box"][1] + l["box"][3] / 2)
        below_box = lambda l: (l["box"][0] + 200, l["row"][1] + l["row"][3] + 2)
        case("code-text-down-to-box", lambda l: (l["pre"][0] + 20, l["pre"][1] + 8), in_box)
        case("code-text-down-past-box", lambda l: (l["pre"][0] + 20, l["pre"][1] + 8), below_box)
        case("box-text-up-to-code", in_box, lambda l: (l["pre"][0] + 20, l["pre"][1] + 8))
        case("gap-down", lambda l: (l["pre"][0] + 20, (l["code"][1] + l["code"][3] + l["box"][1]) / 2), below_box)
        case("head-down", lambda l: (l["head"][0] + 120, l["head"][1] + l["head"][3] / 2), below_box)
        case("left-margin-down", lambda l: (l["code"][0] - 6, l["code"][1] - 6), below_box)
        case("next-block-up", lambda l: (l["next"][0] + 20, l["next"][1] + 6), lambda l: (l["pre"][0] + 20, l["pre"][1] + 8))
        case("code-text-sideways", lambda l: (l["pre"][0] + 20, l["pre"][1] + 8), lambda l: (l["pre"][0] + 160, l["pre"][1] + 8))
        case("box-text-sideways", in_box, lambda l: (l["box"][0] + 160, l["box"][1] + l["box"][3] / 2))
        # "Not copied": the box typed in is live; another copy after its first key (here a fake Ctrl+C), then the
        # window left: the leave's copy is refused
        setup()
        box = rect("#replies .ansrow .ans")
        click(box[0] + 30, box[1] + box[3] / 2)
        cdp("Input.insertText", {"text": " More."})
        time.sleep(0.6)
        other_copy("Count CRK credits:")
        win.evaluate_js("window.dispatchEvent(new Event('blur'))")
        time.sleep(0.8)
        results["not-copied-after-other-copy"] = {"after": json.loads(win.evaluate_js(STATE)), "fake": fake["text"]}
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "not-copied.png"))
        # then a drag from the code down over the box: the same block again, so it copies over anything ("copy this again")
        fake["writes"].clear()
        pre, box = rect("#replies .code pre"), rect("#replies .ansrow .ans")
        drag((pre[0] + 20, pre[1] + 8), (box[0] + 30, box[1] + box[3] / 2))
        results["drag-after-not-copied"] = {"after": json.loads(win.evaluate_js(STATE)), "writes": list(fake["writes"])}
        # a click on the code's text still opens (here: focuses) its box, and a press released in place selects nothing
        win.evaluate_js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        click(pre[0] + 40, pre[1] + 30)
        results["click-on-code"] = {"after": json.loads(win.evaluate_js(STATE))}
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-codearea-")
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
