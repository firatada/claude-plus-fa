# Trial: the reply window while a turn runs (asked 2026-12-07), in instance-shots-trial.py's hidden test instance
# (cloaked windows, a made-up profile). The open session's status file is turned busy, a prompt and a message that
# ends in tool_use are written to its transcript as Claude Code writes them (the live state is shot), then the
# turn's last message and the idle status (the finished state is shot). Nothing is clicked.
#   python tools/live-reply-trial.py OUT
# OUT gets live.png, done.png and result.json. Look at them, then delete them.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rewind_trial", os.path.join(HERE, "rewind-trial.py"))
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
ist = rt.ist
STATE = """JSON.stringify({live: document.body.classList.contains("live"),
  meta: document.getElementById("meta").textContent,
  ring: document.querySelectorAll("#working:not([hidden]) .spin").length,
  replies: [...document.querySelectorAll("#replies .reply")].map(r => [r.dataset.id, r.textContent.slice(0, 50)]),
  rows: document.querySelectorAll("#hrows .hx").length,
  pinOff: [...document.querySelectorAll("#replies .rpin")].map(b => b.getAttribute("aria-disabled"))})"""


def act(out, home):
    def run(panel, ns):
        time.sleep(8)
        sid = "00000000-0000-0000-0000-000000000001"
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        status = os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid())
        ts = lambda: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())

        def write(*objs):
            with open(path, "a", encoding="utf-8") as f:
                for o in objs:
                    f.write(json.dumps(o) + "\n")

        def msg(uid, parent, mid, text, stop):
            return {"parentUuid": parent, "type": "assistant", "uuid": uid, "cwd": "C:\\Windows", "sessionId": sid,
                    "timestamp": ts(), "message": {"id": mid, "role": "assistant", "model": "claude-opus-5-5",
                                                   "stop_reason": stop, "content": [{"type": "text", "text": text}]}}

        def set_status(s):
            with open(status, encoding="utf-8") as f:
                o = json.load(f)
            o["status"] = s
            o["updatedAt"] = int(time.time() * 1000)
            with open(status, "w", encoding="utf-8") as f:
                json.dump(o, f)
        got = {}
        set_status("busy")
        write({"parentUuid": "s9", "type": "user", "uuid": "u20", "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(),
               "message": {"role": "user", "content": "Run the full check in the background and tell me what you find."}},
              msg("a20", "u20", "m20", "Started the check. I found three odd invoices so far.\n\nShould I include the April ones?", "tool_use"))
        time.sleep(9)
        got["live"] = json.loads(panel.reply.evaluate_js(STATE))
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "live.png"))
        write(msg("a21", "a20", "m21", "The check is done: 3 odd invoices, all in April.", "end_turn"),
              {"parentUuid": "a21", "type": "system", "uuid": "s21", "subtype": "turn_duration", "timestamp": ts()})
        set_status("idle")
        time.sleep(9)
        got["done"] = json.loads(panel.reply.evaluate_js(STATE))
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps(got, indent=1, ensure_ascii=False), flush=True)
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "done.png"))
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-live-")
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
