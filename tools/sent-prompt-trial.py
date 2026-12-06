# Trial: an older exchange whose prompt was a Send to Session, opened as the reply it answered with every answer in
# its box in place (asked 2026-12-06), in the real reply window. Runs the repo's panel as instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile) with the open session's transcript replaced by 3 made-up
# exchanges: a reply about invoices, the answer sent to it (built with the real send code: the page's keys and lines
# in node, the panel's reply_text() and send_pieces(), stored as Claude Code stores a paste, with words typed after
# it; two framed areas each with a block's own answer inside, a row's answer, a paragraph's, the whole reply's), and
# the latest. Drives the reply page with WebView2's DevTools Input events only (no OS input: nothing of the
# maintainer's is clicked, focused or raised).
#   python tools/sent-prompt-trial.py OUT
# OUT gets result.json (each step's page state) and shut.png, open.png, open-end.png. Run without -I: pywebview is a
# user-site package (node builds the answer's lines, as tools/test-reply.py does). The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("## Where the March totals stand\n\nI checked the 31 March invoices against the corrected order list. Three "
         "things need your call before I correct anything.\n\n### Differences found\n\n"
         "- Invoice 14 lists the delivery twice (40.00 too much).\n- Invoice 22 has no tax line, so its total is 18 % short.\n"
         "- Invoice 27 uses last year's price for the paper rolls.\n\n### What I would do\n\n"
         "1. Credit 40.00 on invoice 14 and send the customer a note.\n2. Reissue invoice 22 with the tax line.\n"
         "3. Leave invoice 27 as it is: the old price was agreed in writing.\n\n"
         "| Supplier | Invoices | Differences |\n|---|---|---|\n| Northwind | 12 | 2 |\n| Contoso | 9 | 1 |\n"
         "| Fabrikam | 10 | 0 |\n\n```text\ncredit 14 -40.00\nreissue 22\n```\n\nShall I go ahead with steps 1 and 2?")
ANSWERS = [("2-5", "All three match what I found. Check 22 with the tax office first."),
           ("4", "Is the 18 % for the whole invoice?"), ("6-9", "Agreed for 1 and 2."),
           ("9", "No, ask Contoso for the written agreement first."),
           ("10.1", "Is Northwind's second difference the one on invoice 27?"), ("12", "Yes, go ahead."),
           ("whole", "Thanks. After this, check the April invoices the same way.")]
TYPED = "Also keep a list of what you changed."
STATE = """JSON.stringify((() => { const P = document.getElementById("prompt");
  return {hidden: P.hidden, rich: P.classList.contains("rich"), cut: P.classList.contains("cut"), open: P.classList.contains("open"),
    tip: P.dataset.tip || null, boxes: P.querySelectorAll(".pv .ansrow").length, frames: P.querySelectorAll(".pv .agroup").length,
    rowFrame: P.querySelectorAll(".pv tr[data-rf]").length, typed: [...P.querySelectorAll(".pv > .ptx")].map(e => e.textContent),
    edit: P.querySelectorAll("[contenteditable]").length, replyBoxes: document.querySelectorAll("#replies .ansrow").length,
    h: Math.round(P.getBoundingClientRect().height), win: [innerWidth, innerHeight]}; })())"""


def sent_text():
    """The answer as Send to Session pastes it and Claude Code keeps it (tools/test-reply.py's own round trip)."""
    spec = importlib.util.spec_from_file_location("test_reply", os.path.join(HERE, "test-reply.py"))
    tr = importlib.util.module_from_spec(spec)
    sys_argv, sys.argv = sys.argv, ["test-reply.py"]
    try:
        spec.loader.exec_module(tr)
    finally:
        sys.argv = sys_argv
    keys = tr.node_page(tr.SENT_KEYS_JS % json.dumps([["m0", REPLY, [[k, [t, []]] for k, t in ANSWERS]]]))
    P = tr.panel_methods("seen", "reply_text")
    p = P()
    p.reply_mod, p.reply_seen = tr.ar, {}
    p.seen("s1", "m0", REPLY, time.time() - 3000)
    text = p.reply_text("s1", keys, split=True)
    return '<pasted_content id="t1">\n%s\n</pasted_content id="t1">\n\n%s' % (text, TYPED)


def setup_for(home, prompt):
    def setup(ns):
        sid = str(uuid.UUID(int=1))
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        now = time.time() - 120
        ts = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(x))
        lines = [{"type": "custom-title", "customTitle": "invoice check", "sessionId": sid}]
        for k, (content, reply) in enumerate([("Check the March invoices against the corrected order list.", REPLY),
                                             (prompt, "Done: invoice 14 credited and invoice 22 reissued. I asked "
                                                      "Contoso for the agreement on invoice 27."),
                                             ("Run the totals again.", "The totals match now.")]):
            at = now - (3 - k) * 1500
            lines.append({"type": "user", "uuid": "u%d" % k, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at),
                          "message": {"role": "user", "content": content}})
            lines.append({"type": "assistant", "uuid": "a%d" % k, "cwd": "C:\\Windows", "sessionId": sid,
                          "timestamp": ts(at + 90),
                          "message": {"id": "m%d" % k, "role": "assistant", "model": "claude-opus-5-5",
                                      "stop_reason": "end_turn", "content": [{"type": "text", "text": reply}]}})
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
    return setup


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

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def click(sel, top=False):
            r = json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); e.scrollIntoView({block: 'nearest'});"
                                           " const r = e.getBoundingClientRect();"
                                           " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))
            x, y = r[0] + r[2] / 2, (r[1] + 10) if top else r[1] + r[3] / 2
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

        r = {}
        click('#hrows .hx[data-x="u1"]')
        r["shut"] = state()
        shot("shut")
        click("#prompt", top=True)
        r["open"] = state()
        shot("open")
        win.evaluate_js('document.getElementById("body").scrollTop = document.querySelector("#prompt .wl").offsetTop - 260')
        r["end"] = state()
        shot("open-end")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    prompt = sent_text()
    base = tempfile.mkdtemp(prefix="claude-plus-test-sent-")
    home = os.path.join(base, "home")

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out), setup=setup_for(home, prompt))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
