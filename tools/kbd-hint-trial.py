# Trial: "Shift+Enter for a new line" under an answer box while it has the keyboard (2026-12-12). Runs the repo's panel
# as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile), with WebView2's DevTools input
# only (no OS input: nothing of the maintainer's is clicked, focused or raised). Opens the first paragraph's box, then
# measures the hint against the box, its quick answers and the next paragraph; types, Esc (the "Press Esc again"
# line takes the slot), Enter (the box left: no hint); then the whole reply's box. Writes result.json and box.png (the
# reply window with the first box open and the hint under it):
#   python tools/kbd-hint-trial.py OUT
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("Here is the welcome mail.\n\nIt goes to every new user, on the day they sign up.\n\n```js\nsend(mail)\n```\n\n"
         "Shall I send it?")

STATE = """(() => { const R = e => { if (!e) return null; const q = e.getBoundingClientRect(); return [Math.round(q.left), Math.round(q.top), Math.round(q.right), Math.round(q.bottom)]; };
  const t = document.activeElement, row = t && t.classList.contains("ans") ? t.parentElement : null;
  const h = row && row.querySelector(".kbdhint"), shown = [...document.querySelectorAll(".kbdhint")].filter(x => x.offsetParent);
  const next = row && row.nextElementSibling, tip = [...document.querySelectorAll(".tip")].filter(x => x.offsetParent && x.textContent);
  return JSON.stringify({focus: !!row, whole: !!row && row.id === "whole", hint: h && h.offsetParent ? h.textContent : null,
    shown: shown.length, box: R(t && row ? t : null), hintR: R(h && h.offsetParent ? h : null), quick: R(row && row.querySelector(".quick")),
    next: R(next), vline: row && row.querySelector(".vline") ? row.querySelector(".vline").textContent : null, vlineR: R(row && row.querySelector(".vline")),
    tips: tip.map(x => x.textContent), foot: R(document.getElementById("foot")), inner: innerHeight,
    color: h ? getComputedStyle(h).color : null, font: h ? getComputedStyle(h).font : null}); })()"""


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

        def click(x, y):
            for kind in ("mousePressed", "mouseReleased"):
                cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                                 "buttons": 1 if kind == "mousePressed" else 0, "clickCount": 1})
            time.sleep(0.4)

        def key(name, code, vk, shift=False):
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code, "windowsVirtualKeyCode": vk,
                                               "modifiers": 8 if shift else 0})
            time.sleep(0.25)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def at(sel):
            return json.loads(win.evaluate_js(
                "(() => { const q = document.querySelector(%s).getBoundingClientRect();"
                " return JSON.stringify([q.left + 30, q.top + q.height / 2]); })()" % json.dumps(sel)))

        r = {"rest": state()}
        cdp("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 5, "y": 5})
        click(*at("#replies .para"))
        time.sleep(1.0)  # past the tooltip's 400 ms: none may show while a box has the keyboard
        r["opened"] = state()
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "box.png"))
        cdp("Input.insertText", {"text": "Yes, send it"})
        time.sleep(0.3)
        r["typed"] = state()
        key("Enter", "Enter", 13, shift=True)
        r["shiftEnter"] = state()
        key("Escape", "Escape", 27)
        r["escOnce"] = state()
        time.sleep(2.3)
        r["escGone"] = state()
        key("Enter", "Enter", 13)
        r["enter"] = state()
        click(*at("#whole .ans"))
        r["whole"] = state()
        key("Enter", "Enter", 13)
        r["wholeLeft"] = state()
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(r, f, indent=1)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-kbdhint-")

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
