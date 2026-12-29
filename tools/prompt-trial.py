# Trial: an older exchange's own prompt over its replies in the real reply window (asked 2026-12-06). Runs the repo's
# panel as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with the open session's
# transcript replaced by 4 made-up exchanges (a long prompt of several lines, a short one, one with a picture, the
# latest), then drives the reply page with WebView2's DevTools Input events (no OS input: nothing of the maintainer's
# is clicked, focused or raised): Latest, the long prompt shut and opened by a click, the short one, the picture's.
#   python tools/prompt-trial.py OUT
# OUT gets result.json (each step's page state) and latest.png, long.png, long-open.png, short.png, image.png. Run
# without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

LONG = ("Check the totals in the March invoices against the order list.\n"
        "Use the corrected order list from the shared folder, not the old one.\n"
        "Where a total differs, note the invoice number and both figures.\n"
        "Leave the April invoices for later.\n\nThen tell me which supplier has the most differences.")
IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}
PROMPTS = [LONG, "Make the note shorter.", [{"type": "text", "text": "[Image #1] Is this the right button for the export?"}, IMAGE],
           "Run the totals again."]
STATE = """JSON.stringify((() => { const P = document.getElementById("prompt"), t = P.querySelector(".pt");
  return {hidden: P.hidden, label: (P.querySelector(".pl span") || {}).textContent || null, text: t ? t.textContent : null,
    h: t ? Math.round(t.getBoundingClientRect().height) : 0, cut: P.classList.contains("cut"), open: P.classList.contains("open"),
    tip: P.dataset.tip || null, replies: [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id),
    boxes: document.querySelectorAll("#replies .ansrow").length, count: document.getElementById("count").textContent,
    win: [innerWidth, innerHeight]}; })())"""


def setup_for(home):
    def setup(ns):
        sid = str(uuid.UUID(int=1))
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        now = time.time() - 120
        ts = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(x))
        lines = [{"type": "custom-title", "customTitle": "invoice check", "sessionId": sid}]
        for k, content in enumerate(PROMPTS):
            at = now - (len(PROMPTS) - k) * 1500
            lines.append({"type": "user", "uuid": "u%d" % k, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at),
                          "message": {"role": "user", "content": content}})
            lines.append({"type": "assistant", "uuid": "a%d" % k, "cwd": "C:\\Windows", "sessionId": sid,
                          "timestamp": ts(at + 90),
                          "message": {"id": "m%d" % k, "role": "assistant", "model": "claude-opus-5-5",
                                      "stop_reason": "end_turn",
                                      "content": [{"type": "text", "text": "Done with step %d.\n\nShall I go on?" % (k + 1)}]}})
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
    return setup


def act(out, home):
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

        def click(sel):
            r = json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); e.scrollIntoView({block: 'nearest'});"
                                           " const r = e.getBoundingClientRect();"
                                           " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))
            x, y = r[0] + r[2] / 2, r[1] + r[3] / 2
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            mouse("mouseMoved", 2, 2, held=False)  # off the control, so no tooltip stands in the picture
            time.sleep(0.8)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            time.sleep(0.5)
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {"latest": state()}
        shot("latest")
        click('#hrows .hx[data-x="u0"]')
        r["long"] = state()
        shot("long")
        click("#prompt")
        r["long_open"] = state()
        shot("long-open")
        click("#prompt")
        r["long_shut"] = state()
        click('#hrows .hx[data-x="u1"]')
        r["short"] = state()
        shot("short")
        click('#hrows .hx[data-x="u2"]')
        r["image"] = state()
        shot("image")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-prompt-")
    home = os.path.join(base, "home")

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, home), setup=setup_for(home))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
