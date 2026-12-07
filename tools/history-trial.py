# Trial: the reply window's history list in the real window (asked 2026-12-06). Runs the repo's panel as
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with the open session's transcript
# replaced by 14 made-up exchanges, then drives the reply page with WebView2's DevTools Input events (no OS input:
# nothing of the maintainer's is clicked, focused or raised): the list as it starts, folded and open again, Show
# Older, a row's exchange with an answer typed in it, and Latest again with that row breathing. Writes what each step left:
#   python tools/history-trial.py OUT
# OUT gets result.json (each step's page state and the drafts file) and start.png, folded.png, open.png, older.png,
# exchange.png, latest.png. Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

TOPICS = ["Check the totals in the March invoices.", "Now the April ones, same checks.",
          "Why does invoice 14 list the delivery twice? Look at the order it came from.",
          "Draft the note to the supplier about it.", "Make the note shorter.", "Add the order number to it.",
          "Which invoices have no tax line?", "Fix invoice 22's tax line.", "Run the totals again.",
          "Export the corrected ones to the shared folder.", "Rename the files by date.",
          "Write a summary for the month.", "Add a chart of the totals by week.",
          "Shall we keep the chart in the summary or as its own page?"]
STATE = """JSON.stringify({
  shut: document.body.classList.contains("histshut"),
  width: Math.round(document.getElementById("hist").getBoundingClientRect().width),
  rows: [...document.querySelectorAll("#hrows .hx")].map(b => [b.querySelector(".ht").textContent, b.querySelector(".hw").textContent,
         b.classList.contains("on"), b.classList.contains("unsent")]),
  older: (document.getElementById("older") || {}).textContent || null,
  replies: [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id),
  sends: [...document.querySelectorAll("#replies .reply")].map(r => !!r.querySelector(".rsend")),
  count: document.getElementById("count").textContent,
  win: [innerWidth, innerHeight, document.documentElement.scrollWidth, document.documentElement.scrollHeight]})"""


def setup_for(home):
    def setup(ns):
        sid = str(uuid.UUID(int=1))
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        now = time.time() - 120  # before the answers the trial types, as a real session's prompts are
        ts = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(x))
        lines = [{"type": "custom-title", "customTitle": "invoice check", "sessionId": sid}]
        n = len(TOPICS)
        for k, words in enumerate(TOPICS):
            at = now - (n - k) * 1500
            lines.append({"type": "user", "uuid": "u%d" % k, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at),
                          "message": {"role": "user", "content": words}})
            reply = ("Done with step %d.\n\nThe point that matters: %s\n\n1. The first thing checked.\n"
                     "2. The second thing checked.\n\nShall I go on?" % (k + 1, words.rstrip("?.")))
            lines.append({"type": "assistant", "uuid": "a%d" % k, "cwd": "C:\\Windows", "sessionId": sid,
                          "timestamp": ts(at + 90),
                          "message": {"id": "m%d" % k, "role": "assistant", "model": "claude-opus-5-5",
                                      "stop_reason": "end_turn", "content": [{"type": "text", "text": reply}]}})
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
    return setup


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

        def click(sel):
            r = json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); e.scrollIntoView({block: 'nearest'});"
                                           " const r = e.getBoundingClientRect();"
                                           " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))
            x, y = r[0] + r[2] / 2, r[1] + r[3] / 2
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            mouse("mouseMoved", 2, 2, held=False)  # off the control, so no tooltip stands in the picture
            time.sleep(0.6)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            time.sleep(0.4)
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {"start": state()}
        shot("start")
        if not r["start"]["shut"]:
            click("#histw")
            r["folded"] = state()
            shot("folded")
        click("#histw")
        r["open"] = state()
        shot("open")
        if "folded" not in r:  # it started folded (a narrow window): the start is the folded picture
            r["folded"] = r["start"]
            os.replace(os.path.join(out, "start.png"), os.path.join(out, "folded.png"))
        click("#older")
        time.sleep(2)
        win.evaluate_js("document.getElementById('hrows').scrollTop = 1e6")
        r["older"] = state()
        shot("older")
        win.evaluate_js("document.getElementById('hrows').scrollTop = 0")
        click('#hrows .hx:nth-child(4)')
        r["exchange_shown"] = state()
        click("#replies .reply .para:nth-of-type(2)")
        cdp("Input.insertText", {"text": "Yes, keep the order number in the note."})
        time.sleep(0.6)
        win.evaluate_js("document.activeElement && document.activeElement.blur()")
        time.sleep(0.6)
        r["exchange"] = state()
        shot("exchange")
        click('#hrows .hx:nth-child(1)')
        r["latest"] = state()
        shot("latest")
        r["drafts"] = read("reply-drafts.json")
        r["local"] = json.load(open(os.path.join(home, ".claude", "claude-plus.local.json"), encoding="utf-8"))
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-history-")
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
