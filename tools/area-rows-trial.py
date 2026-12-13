# Trial (2026-12-13, the maintainer: "I selected this area, it even said Copied. But the copy did not bring my answers
# in between. It brought only my last answer."): an area over a table whose rows hold their own answers, in
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile), driven by WebView2's DevTools
# Input events (no OS input). The clipboard is never touched: the one text writer (agent-reply.py
# set_clipboard_text) and ReplyApi.clip_seq are stubbed with a fake clipboard keeping the same rules (expect, since,
# last). Every path that builds text from answers is read: the release's copy, the copy following the area's answer,
# the copy made as the window is left, the foot's Copy, and the list Send to Session and Send All to Session hand the
# panel (ordered(), formatted by Panel.reply_text() as the paste is). Each must hold every answer typed.
#   python tools/area-rows-trial.py OUT
# OUT gets result.json and a picture per step. Run without -I: pywebview is a user-site package.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ist = load("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))

REPLY = ("Three ways to pick the rule:\n\n"
         "| Option | What happens | Risk |\n|---|---|---|\n"
         "| First row wins | The top one wins. | Order decides. |\n"
         "| No overlaps | The system refuses. | Rows get longer. |\n"
         "| All apply | Both approve. | S3 must change. |\n\n"
         "Which one shall I build?")
A1, A2, A3, A4 = "ROW-ONE-ANSWER", "ROW-TWO-ANSWER", "AREA-ANSWER", "ROWS-AREA-ANSWER"

STATE = """JSON.stringify({
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.querySelector(".ans").innerText, r.classList.contains("area")]),
  notes: [...document.querySelectorAll(".cnote")].map(n => n.textContent),
  say: (document.getElementById("say") || {}).textContent || "",
  areaNote: document.getElementById("areaNote").hidden ? "" : document.getElementById("areaNote").textContent})"""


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
            for k in range(1, 11):
                mouse("mouseMoved", p[0] + (q[0] - p[0]) * k / 10, p[1] + (q[1] - p[1]) * k / 10)
            mouse("mouseReleased", q[0], q[1])
            time.sleep(0.8)

        def blur():
            win.evaluate_js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
            time.sleep(0.5)

        def answer_row(j, text):  # a click on row j's cell opens its box; the answer typed in it
            r = rect('#replies tr.row[data-key$=".%d"] td' % j)
            click(r[0] + 10, r[1] + r[3] / 2)
            cdp("Input.insertText", {"text": text})
            time.sleep(0.8)
            blur()

        def has(text):
            return {a: a in text for a in (A1, A2, A3, A4)}

        def step(name, **extra):
            results[name] = dict(extra, after=json.loads(win.evaluate_js(STATE)), writes=list(fake["writes"]),
                                 last=has(fake["writes"][-1]) if fake["writes"] else None)
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))
            fake["writes"].clear()

        answer_row(1, A1)
        answer_row(2, A2)
        fake["writes"].clear()
        # the area over the whole table: from left of its top-left corner to below its bottom-right one
        t = rect("#replies .para.table")
        drag((t[0] - 6, t[1] - 4), (t[0] + t[2] - 20, t[1] + t[3] + 2))
        step("release-over-table")
        cdp("Input.insertText", {"text": A3})
        time.sleep(1.0)
        step("follow-area-answer")
        cdp("Input.insertText", {"text": " more"})
        time.sleep(0.05)
        win.evaluate_js("window.dispatchEvent(new Event('blur'))")
        time.sleep(1.0)
        step("leave-window")
        blur()
        # rows 1-2 framed as a whole (body rows only): the rows' answers and their own
        r1, r2 = rect('#replies tr.row[data-key$=".1"] td:nth-child(2)'), rect('#replies tr.row[data-key$=".2"] td:nth-child(2)')
        win.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'}))")
        drag((r1[0] + 10, r1[1] + 4), (r2[0] + 40, r2[1] + r2[3] - 4))
        step("release-over-rows")
        cdp("Input.insertText", {"text": A4})
        time.sleep(1.0)
        step("follow-rows-answer")
        blur()
        # an area over the paragraph before the table and the table: takes in the table's area and its answer
        p0 = rect('#replies [data-n="0"]')
        t = rect("#replies .para.table")
        drag((p0[0] + 4, p0[1] + 4), (t[0] + t[2] - 20, t[1] + t[3] + 2))
        step("release-over-paragraph-and-table")
        # what Send to Session, Send All to Session and Copy hand the panel, and the text the paste is built from
        lst = json.loads(win.evaluate_js("JSON.stringify(ordered())"))
        sid = json.loads(win.evaluate_js("JSON.stringify(S.sid)"))
        text = panel.reply_text(sid, lst)
        results["send-list"] = {"keys": [a["key"] for a in lst], "paste": text, "has": has(text)}
        click(*(lambda r: (r[0] + r[2] / 2, r[1] + r[3] / 2))(rect("#copy")))
        time.sleep(0.8)
        step("copy-button")
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-arearows-")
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
