# Trial: a long, many-line answer in a reply window answer box, written further down (2026-12-12: "I press Enter to go
# down but it does not go"). Runs the repo's panel as instance-shots-trial.py's hidden test instance (cloaked windows, a
# made-up profile) with a reply of a few paragraphs, opens the last paragraph's box with WebView2's DevTools input (no
# OS input: nothing of the maintainer's is clicked, focused or raised), puts a many-line answer taller than the screen
# in it the way a paste does (TIMES copies of ANSWER, 3 by default), scrolls the replies to their end, presses
# Shift+Enter six times (from the fourth on the new line must still be in sight: box bottom at the replies' visible
# bottom, scrollTop growing), types, then Enter (the box left). Writes what each step left:
#   python tools/enter-down-trial.py OUT
# OUT gets result.json and box.png (the reply window after the last step). Run without -I: pywebview is a user-site
# package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = "Here is the welcome mail.\n\nIt goes to every new user.\n\nShall I send it?"
ANSWER = ("Hi Firat,\n\nYou're in! Everything you save can now live in one place.\n\nHow Do I Bring My Saves In?\n"
          "Some are auto, some are semi-auto.\nAll the steps are here.\n\nHow Do I Find Something Again?\n"
          "- Type what you remember.\n- Open it in another language.\n- New saves go into collections.\n\n"
          "Can My AI Use My Saves?\nYes.\n\n[Open MindCopy]\n\nQuestions or ideas? Just reply to this email.")

STATE = """(() => { const t = document.activeElement, b = document.getElementById("body");
  const s = getSelection(), r = s.rangeCount ? s.getRangeAt(0).getBoundingClientRect() : null;
  const box = t && t.classList.contains("ans") ? t.getBoundingClientRect() : null, br = b.getBoundingClientRect();
  return JSON.stringify({focus: !!(t && t.classList.contains("ans")), value: t && t.value, tail: t && t.innerHTML.slice(-80),
    caret: r && [Math.round(r.top), Math.round(r.bottom)], box: box && [Math.round(box.top), Math.round(box.bottom)],
    body: [Math.round(br.top), Math.round(br.bottom), b.scrollTop, b.scrollHeight, b.clientHeight], inner: innerHeight}); })()"""


# where the caret is drawn: the collapsed range's own rects, and the next and previous character's
PROBE = """(() => { const s = getSelection(), r = s.getRangeAt(0), q = rr => [...rr.getClientRects()].map(x => [Math.round(x.top), Math.round(x.bottom), Math.round(x.left)]);
  const n = r.startContainer, o = r.startOffset, out = {node: n.nodeType, off: o, len: n.nodeType === 3 ? n.nodeValue.length : n.childNodes.length, own: q(r)};
  if (n.nodeType === 3 && o < n.nodeValue.length) { const x = document.createRange(); x.setStart(n, o); x.setEnd(n, o + 1); out.next = q(x); }
  if (n.nodeType === 3 && o > 0) { const x = document.createRange(); x.setStart(n, o - 1); x.setEnd(n, o); out.prev = q(x); }
  return JSON.stringify(out); })()"""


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

        def mouse(kind, x, y, count=1):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": 1 if kind == "mousePressed" else 0,
                                             "clickCount": count})

        def key(name, code, vk, shift=False):
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code, "windowsVirtualKeyCode": vk,
                                               "modifiers": 8 if shift else 0})
            time.sleep(0.15)

        def state():
            return json.loads(win.evaluate_js(STATE))

        r = {}
        p = json.loads(win.evaluate_js(
            "(() => { const q = [...document.querySelectorAll('#replies .para')].pop().getBoundingClientRect();"
            " return JSON.stringify([q.left + 30, q.top + q.height / 2]); })()"))
        mouse("mousePressed", *p)
        mouse("mouseReleased", *p)
        time.sleep(0.3)
        r["opened"] = state()
        # the long answer, as a paste puts it in (the page's own paste path)
        win.evaluate_js("boxInsert(document.activeElement, %s)" % json.dumps("\n\n".join([ANSWER] * int(os.environ.get("TIMES", "3")))))
        time.sleep(0.6)
        r["pasted"] = state()
        # as the user sees it: the box's end in sight (the replies scrolled to their end), the caret at the end
        win.evaluate_js("document.getElementById('body').scrollTop = 1e6")
        time.sleep(0.3)
        r["atEnd"] = state()
        # Shift+Enter six times at its end: each a new line under the last one, which must stay in sight
        for i in range(6):
            key("Enter", "Enter", 13, shift=True)
            r["shiftEnter%d" % (i + 1)] = state()
            r["probe%d" % (i + 1)] = json.loads(win.evaluate_js(PROBE))
        cdp("Input.insertText", {"text": "More"})
        time.sleep(0.3)
        r["typed"] = state()
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "box.png"))
        # Enter alone: the answer kept, the box left
        key("Enter", "Enter", 13)
        r["enter"] = state()
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(r, f, indent=1)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-enterdown-")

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
