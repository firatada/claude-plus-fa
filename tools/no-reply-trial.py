# Trial: a prompt with no reply text never blanks the reply window (asked 2026-12-13), in instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile). The open session's transcript is rewind-trial.py's; then,
# as Claude Code writes them: a prompt stopped at once (its interrupt line), a prompt taken back into the input box
# (nothing after it), the same prompt sent again (a sibling) while the session works with no text yet, a word typed in
# an answer box on the reply still shown, then the new reply's first text, then its end.
#   python tools/no-reply-trial.py OUT
# OUT gets stopped.png, working.png, switched.png and result.json (head line, replies, rows, Still working, drafts at
# each step). Look, then delete. Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rewind_trial", os.path.join(HERE, "rewind-trial.py"))
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
ist = rt.ist
SID = "00000000-0000-0000-0000-000000000001"
STATE = """JSON.stringify({
  line: document.getElementById("meta") ? document.getElementById("meta").textContent : "",
  replies: [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id),
  rows: [...document.querySelectorAll("#hrows .hx")].map(b => [b.querySelector(".ht").textContent, b.classList.contains("unsent")]),
  working: !document.getElementById("working").hidden, live: document.body.classList.contains("live"),
  empty: document.getElementById("empty").hidden ? "" : document.getElementById("empty").textContent,
  count: document.getElementById("count").textContent})"""


def act(out, home):
    path = os.path.join(home, ".claude", "projects", "C--Windows", SID + ".jsonl")
    sess = os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid())

    def write(*objs):
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        with open(path, "a", encoding="utf-8") as f:
            for o in objs:
                f.write(json.dumps({"cwd": "C:\\Windows", "sessionId": SID, "timestamp": ts, **o}) + "\n")

    def status(st):
        with open(sess, encoding="utf-8") as f:
            d = json.load(f)
        d["status"] = st
        with open(sess, "w", encoding="utf-8") as f:
            json.dump(d, f)

    def user(uid, parent, words):
        return {"parentUuid": parent, "type": "user", "uuid": uid, "message": {"role": "user", "content": words}}

    def asst(uid, parent, mid, stop, block):
        return {"parentUuid": parent, "type": "assistant", "uuid": uid,
                "message": {"id": mid, "role": "assistant", "model": "claude-opus-5-5", "stop_reason": stop, "content": [block]}}

    def run(panel, ns):
        r, got = panel.reply, {}
        look = lambda k: got.__setitem__(k, json.loads(r.evaluate_js(STATE)))
        shot = lambda name: ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name))
        time.sleep(8)
        look("start")
        write(user("c1", "s9", "Stop this one."),  # stopped at once: Claude Code's interrupt line
              {"parentUuid": "c1", "type": "user", "uuid": "c1i",
               "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}})
        time.sleep(5)
        look("stopped")
        shot("stopped.png")
        write(user("c2", "c1i", "Fix the totals"))  # Esc at once: back in the input box, nothing after it
        time.sleep(5)
        look("taken back")
        status("busy")  # sent again, edited: a sibling; the turn runs, no text yet
        write(user("c3", "c1i", "Fix the totals of invoice 31."),
              asst("c3a", "c3", "t3", "tool_use", {"type": "tool_use", "id": "x", "name": "Read", "input": {}}))
        time.sleep(6)
        look("working")
        r.evaluate_js("openBox(document.querySelector('#replies [data-key]'), '', false)")
        time.sleep(0.5)
        r.evaluate_js("(() => { const t = document.querySelector('#replies .ansrow .ans'); t.focus(); t.value = 'Keep'; "
                      "t.dispatchEvent(new Event('input', {bubbles: true})); })()")
        time.sleep(1)
        shot("working.png")
        write(asst("c3b", "c3a", "m3", "tool_use", {"type": "text", "text": "Looking at invoice 31 now."}))
        time.sleep(6)
        look("switched")
        shot("switched.png")
        write(asst("c3c", "c3b", "m4", "end_turn", {"type": "text", "text": "Invoice 31 is fixed."}),
              {"parentUuid": "c3c", "type": "system", "uuid": "c3s", "subtype": "turn_duration"})
        status("idle")
        time.sleep(5)
        look("done")
        drafts = os.path.join(home, ".claude", "state", "agent-panel", "reply-drafts.json")
        got["drafts"] = json.load(open(drafts, encoding="utf-8")) if os.path.exists(drafts) else None
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps(got, indent=1, ensure_ascii=False), flush=True)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-noreply-")
    home = os.path.join(base, "home")

    class A:
        dsf = 1.0
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, home), setup=rt.setup_for(home))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
