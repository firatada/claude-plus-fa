# Trial: links in a reply that name a path relative to the session's folder, in the real reply window. Runs the repo's
# panel as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with its open session
# moved into a throwaway folder holding plan\note.txt, plan\run.cmd and the folder plan, then clicks each link of the
# reply with WebView2's DevTools Input events (no OS input: nothing of the maintainer's is clicked, focused or raised).
# os.startfile is replaced by a recorder, so the shell is never asked and no window opens; the trial writes what it
# was asked to open and the note each click left:
#   python tools/link-trial.py OUT
# OUT gets result.json and notes.png (the reply window with the "File not found: <path>" note). Run without -I:
# pywebview is a user-site package. The profile and the folder are deleted at the end.
import importlib.util, json, os, re, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("The plan is written:\n\n- [the note](plan/note.txt) and [Step 4](plan/note.txt#step-4)\n"
         "- [the folder](plan)\n- [the script](plan/run.cmd)\n- [one level up](../outside.txt)\n"
         "- [a missing one](plan/gone.md)\n- [mail](mailto:someone@example.com)\n\nShall I go on?")
LINKS = """JSON.stringify([...document.querySelectorAll("#replies a.lnk")].map(a => {
  const r = a.getBoundingClientRect(); return [a.textContent, a.dataset.url, r.left + r.width / 2, r.top + r.height / 2]; }))"""
NOTE = """JSON.stringify([...document.querySelectorAll(".lnote")].map(n => [n.textContent, n.previousElementSibling.textContent]))"""


def act(out, opened):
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
            for kind, held in (("mouseMoved", False), ("mousePressed", True), ("mouseReleased", True)):
                cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                                 "buttons": 1 if kind == "mousePressed" else 0, "clickCount": 1})
            time.sleep(0.6)

        r = {"links": [], "folder": panel.reply_sid and next((ns["where_of"](s) for s in panel.sessions
                                                               if s["id"] == panel.reply_sid), None)}
        for i in range(len(json.loads(win.evaluate_js(LINKS)))):
            text, url, x, y = json.loads(win.evaluate_js(LINKS))[i]  # read again: a long note moves what follows it
            before = len(opened)
            click(x, y)
            r["links"].append({"text": text, "url": url, "opened": opened[before:], "note": json.loads(win.evaluate_js(NOTE))})
            if url == "plan/gone.md":
                ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "notes.png"))
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-link-")
    proj = os.path.join(base, "proj")
    os.makedirs(os.path.join(proj, "plan"))
    for name in ("note.txt", "run.cmd"):
        with open(os.path.join(proj, "plan", name), "w") as f:
            f.write("made up\n")
    with open(os.path.join(base, "outside.txt"), "w") as f:
        f.write("outside the session's folder\n")
    made = ist.made_up_profile

    def profile(b, reply=None):
        # the open session (C:\Windows in the made-up profile) moved into proj, in the folder named by its slug
        home = made(b, reply)
        claude, sid = os.path.join(home, ".claude"), str(uuid.UUID(int=1))
        old = os.path.join(claude, "projects", "C--Windows", sid + ".jsonl")
        with open(old, encoding="utf-8") as f:
            lines = [json.loads(x) for x in f]
        for o in lines:
            if "cwd" in o:
                o["cwd"] = proj
        new = os.path.join(claude, "projects", re.sub(r"[^A-Za-z0-9]", "-", proj))
        os.makedirs(new)
        with open(os.path.join(new, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
        os.remove(old)
        sess = os.path.join(claude, "sessions", "%d.json" % os.getpid())
        with open(sess) as f:
            s = json.load(f)
        s["cwd"] = proj
        with open(sess, "w") as f:
            json.dump(s, f)
        return home
    ist.made_up_profile = profile
    opened = []
    real = os.startfile
    os.startfile = lambda p, *a, **k: opened.append(p)  # what the shell was asked to open; nothing opens

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, opened), reply=REPLY)
    finally:
        os.startfile = real
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
