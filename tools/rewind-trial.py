# Trial: the reply window after a rewind (asked 2026-12-06), in instance-shots-trial.py's hidden test instance
# (cloaked windows, a made-up profile). The open session's transcript is made as Claude Code writes one: every line
# chained by parentUuid; four exchanges, then a rewind to the end of the second (Esc Esc) and a new prompt with its
# reply, chained to that point, so the third and fourth are the branch left. Nothing is clicked.
#   python tools/rewind-trial.py OUT
# OUT gets reply.png and result.json (the history rows and the replies under Latest). Look at it, then delete it.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

STEPS = [("Check the totals in the March invoices.", "The March totals add up."),
         ("Now the April ones, same checks.", "April adds up too, except invoice 31."),
         ("Delete invoice 31 and redo the totals.", "Deleted. The totals are redone."),
         ("Send the totals to the supplier.", "Sent.")]
AGAIN = ("Do not delete it. Mark invoice 31 for review instead.", "Marked for review. Nothing deleted.")
STATE = """JSON.stringify({
  rows: [...document.querySelectorAll("#hrows .hx")].map(b => [b.querySelector(".ht").textContent, b.querySelector(".hw").textContent]),
  replies: [...document.querySelectorAll("#replies .reply")].map(r => r.textContent.slice(0, 80))})"""


def setup_for(home):
    def setup(ns):
        sid = str(uuid.UUID(int=1))
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        now = time.time() - 3600
        ts = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(x))
        lines, last, ends = [{"type": "custom-title", "customTitle": "invoice check", "sessionId": sid}], None, []

        def add(o):
            nonlocal last
            lines.append({"parentUuid": last, **o})
            last = o["uuid"]

        def exchange(k, words, reply, at):
            add({"type": "user", "uuid": "u%d" % k, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at),
                 "message": {"role": "user", "content": words}})
            add({"type": "assistant", "uuid": "a%d" % k, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at + 60),
                 "message": {"id": "m%d" % k, "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                             "content": [{"type": "text", "text": reply}]}})
            add({"type": "system", "uuid": "s%d" % k, "subtype": "turn_duration", "timestamp": ts(at + 61)})
            ends.append(last)
        for k, (words, reply) in enumerate(STEPS):
            exchange(k, words, reply, now + k * 600)
        last = ends[1]  # the rewind: back to the end of the second exchange
        exchange(9, AGAIN[0], AGAIN[1], now + 3000)
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))
    return setup


def act(out):
    def run(panel, ns):
        time.sleep(8)
        got = json.loads(panel.reply.evaluate_js(STATE))
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps(got, indent=1, ensure_ascii=False), flush=True)
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "reply.png"))
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-rewind-")
    home = os.path.join(base, "home")

    class A:
        dsf = 1.0
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out), setup=setup_for(home))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
