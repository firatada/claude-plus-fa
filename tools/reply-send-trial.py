# Trial: each reply's own Send to Session and Send All to Session in the real reply window. Runs the repo's panel as
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with three replies since the last
# prompt, and drives the reply page with WebView2's DevTools Input events (no OS input: nothing of the maintainer's is
# clicked, focused or raised). reply_send() is replaced: nothing is ever pasted anywhere, the text it would paste is
# kept. Writes what each step left:
#   python tools/reply-send-trial.py OUT [--width W]
# OUT gets result.json (each step's page state and the texts) and one picture of the reply window per state: rest.png,
# nothing.png (Send All with no answer), bare.png (an unanswered reply's own button), typed.png, sending.png, one.png
# (one answered reply sent), all.png, failed.png. --one shows the first reply alone (asked 2026-12-06: Send All to
# Session is its own send): rest.png, bare.png (Send All with no answer: the reply as it is), typed.png, sent.png.
# --width sizes the window (logical px). Run without -I: pywebview is a user-site package. The profile is deleted at
# the end.
import argparse, glob, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLIES = ["The plan is agreed. One thing to settle:\n\nShall I write the terms into the glossary?",
           "The glossary file was found in the docs folder.",
           "Two jobs are left:\n\n1. The glossary\n2. The release note\n\nWhich one first?"]

STATE = """JSON.stringify({
  heads: [...document.querySelectorAll("#replies .rtop")].map(h => [...h.children].map(c => c.textContent).filter(t => t)),
  tips: [...document.querySelectorAll("#replies .rsend")].map(b => b.dataset.tip),
  foot: [document.getElementById("send").textContent, document.getElementById("send").dataset.tip],
  count: document.getElementById("count").textContent,
  say: [document.getElementById("say").textContent, document.getElementById("say").classList.contains("err")],
  boxes: [...document.querySelectorAll("#replies .ans")].map(b => b.value),
  whole: document.querySelector("#whole .ans") ? document.querySelector("#whole .ans").value : null,
  wide: [innerWidth, document.documentElement.scrollWidth, document.getElementById("count").scrollWidth]})"""


def act(out, sent, mode):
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

        def click(sel, i=0, wait=0.5):
            x, y = json.loads(win.evaluate_js(
                "(() => { const e = document.querySelectorAll(%s)[%d]; e.scrollIntoView({block: 'nearest'});"
                " const r = e.getBoundingClientRect(); return JSON.stringify([r.left + Math.min(r.width / 2, 60),"
                " r.top + r.height / 2]); })()" % (json.dumps(sel), i)))
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            time.sleep(wait)

        def type_in(sel, i, text):
            click(sel, i)
            cdp("Input.insertText", {"text": text})
            time.sleep(0.6)
            win.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.5)

        r = {}

        def step(name, shot=True):
            r[name] = json.loads(win.evaluate_js(STATE))
            r[name]["texts"] = list(sent)
            if shot:
                ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        step("rest")
        if mode.get("one"):
            click("#send", 0, 0.8)
            step("bare")
            type_in("#replies .para", 1, "Yes, write them.")
            step("typed")
            click("#send", 0, 0.8)
            step("sent")
            with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
                json.dump(r, f, indent=1, ensure_ascii=False)
            return
        click("#send")
        step("nothing")
        click("#replies .rsend", 1, 0.8)
        step("bare")
        # blocks: reply 1 has two paragraphs, reply 2 one, reply 3 a paragraph, two items and a question
        type_in("#replies .para", 1, "Yes, write them.")
        type_in("#replies .reply:nth-child(3) .para", 3, "The glossary.")
        type_in("#whole .ans", 0, "Then stop.")
        step("typed")
        mode["wait"] = 2.5
        click("#replies .rsend", 0, 0.6)
        step("sending")
        time.sleep(2.5)
        mode["wait"] = 0
        step("one")
        click("#send", 0, 0.8)
        step("all")
        mode["fail"] = True
        click("#replies .rsend", 2, 0.8)
        step("failed")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--width", type=int)
    a.add_argument("--one", action="store_true")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--pyw", default=os.path.join(ist.ROOT, "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    sent, mode = [], {"wait": 0, "fail": False, "one": args.one}

    def setup(ns):
        claude = os.path.join(os.environ["USERPROFILE"], ".claude")
        path = next(p for p in glob.glob(os.path.join(claude, "projects", "*", "*.jsonl"))
                    if p.endswith("000000000001.jsonl"))
        with open(path, encoding="utf-8") as f:
            lines = [json.loads(l) for l in f]
        last = lines.pop()
        for k, text in enumerate(REPLIES[:1] if args.one else REPLIES):
            o = json.loads(json.dumps(last))
            o["uuid"], o["message"]["id"] = "a%d" % (k + 1), "m%d" % (k + 1)
            o["timestamp"] = o["timestamp"][:17] + "%02d.000Z" % (10 * k)
            o["message"]["content"][0]["text"] = text
            lines.append(o)
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
        if args.width:
            local = os.path.join(claude, "claude-plus.local.json")
            with open(local) as f:
                d = json.load(f)
            d["reply_width"] = args.width
            with open(local, "w") as f:
                json.dump(d, f)

        def reply_send(self, sid, answers):  # never pastes: keeps the text the real one would
            time.sleep(mode["wait"])
            if mode["fail"]:
                return ns["err"]("Its terminal window was not found. Use Copy.")
            sent.append(self.reply_text(sid, answers))
            return ns["ok"]("Pasted into invoice check. Press Enter there to send it.")

        ns["Panel"].reply_send = reply_send

    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    try:
        ist.run(args, out, base, act=act(out, sent, mode), setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
