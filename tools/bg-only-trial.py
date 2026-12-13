# Trial: a session whose own turn has ended while a background agent it started still runs (asked 2026-12-13) is at
# rest in the Reply window, in instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile). The
# open session's transcript is rewind-trial.py's; then, as Claude Code 2.1.346 writes them (measured): a prompt whose
# turn starts a background agent (status busy), the turn's end (turn_duration) with the agent still running (status
# still busy), an answer typed, the agent's end notifying the session (a turn by itself), its reply and end (idle).
#   python tools/bg-only-trial.py OUT
# OUT gets turn.png, free.png, notified.png and result.json (head line, Still working, live, the send buttons'
# aria-disabled, at each step). Look, then delete. Run without -I: pywebview is a user-site package. The profile is
# deleted at the end.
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
  working: !document.getElementById("working").hidden, live: document.body.classList.contains("live"),
  locked: [...document.querySelectorAll("#replies .rsend, #send")].map(b => b.getAttribute("aria-disabled") === "true"),
  count: document.getElementById("count").textContent})"""


def act(out, home):
    folder = os.path.join(home, ".claude", "projects", "C--Windows")
    path = os.path.join(folder, SID + ".jsonl")
    agents = os.path.join(folder, SID, "subagents")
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

    def agent(finished):
        os.makedirs(agents, exist_ok=True)
        with open(os.path.join(agents, "agent-a1.jsonl"), "a", encoding="utf-8") as f:
            f.write("{}\n")
        meta = {"agentType": "general-purpose", "toolUseId": "toolu_1", "requestShape": "background"}
        with open(os.path.join(agents, "agent-a1.meta.json"), "w", encoding="utf-8") as f:
            json.dump(dict(meta, finished=True) if finished else meta, f)

    def user(uid, parent, words, **extra):
        return {"parentUuid": parent, "type": "user", "uuid": uid, "message": {"role": "user", "content": words}, **extra}

    def asst(uid, parent, mid, stop, block):
        return {"parentUuid": parent, "type": "assistant", "uuid": uid,
                "message": {"id": mid, "role": "assistant", "model": "claude-opus-5-5", "stop_reason": stop, "content": [block]}}

    def run(panel, ns):
        r, got = panel.reply, {}
        look = lambda k: got.__setitem__(k, json.loads(r.evaluate_js(STATE)))
        shot = lambda name: ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name))
        time.sleep(8)
        look("start")
        status("busy")  # a prompt whose turn starts a background agent
        agent(False)
        write(user("b1", "s9", "Check every invoice in the background."),
              asst("b1a", "b1", "t1", "tool_use", {"type": "tool_use", "id": "toolu_1", "name": "Agent",
                                                    "input": {"run_in_background": True}}),
              user("b1r", "b1a", [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "started"}]),
              asst("b1b", "b1r", "m1", "end_turn", {"type": "text", "text": "Started an agent on the invoices. I will "
                                                    "report when it finishes."}))
        time.sleep(6)
        look("turn")
        shot("turn.png")
        write({"parentUuid": "b1b", "type": "system", "uuid": "b1s", "subtype": "turn_duration"})  # still busy
        time.sleep(6)
        look("free")
        r.evaluate_js("openBox(document.querySelector('#replies [data-key]'), '', false)")
        time.sleep(0.5)
        r.evaluate_js("(() => { const t = document.querySelector('#replies .ansrow .ans'); t.focus(); "
                      "document.execCommand('insertText', false, 'Good'); t.blur(); })()")
        time.sleep(1.5)
        look("answered")
        shot("free.png")
        agent(True)  # the agent ends: Claude Code notifies the session, which starts a turn by itself
        write(user("b2", "b1s", "<task-notification>\n<task-id>a1</task-id> done</task-notification>",
                   origin={"kind": "task-notification"}))
        time.sleep(6)
        look("notified")
        shot("notified.png")
        write(asst("b2a", "b2", "m2", "end_turn", {"type": "text", "text": "The agent checked 31 invoices; all match."}),
              {"parentUuid": "b2a", "type": "system", "uuid": "b2s", "subtype": "turn_duration"})
        status("idle")
        time.sleep(5)
        look("done")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps(got, indent=1, ensure_ascii=False), flush=True)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-bgonly-")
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
