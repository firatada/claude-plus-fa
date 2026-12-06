# Trial: a new reply of the session shown sends the reply window from a History row back to Latest (asked
# 2026-12-06), in instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile). The session's
# transcript is rewind-trial.py's; the second History row is opened and a word typed in its answer box, then a new
# prompt and its reply are written to the transcript as Claude Code writes them.
#   python tools/back-to-latest-trial.py OUT
# OUT gets before.png, after.png and result.json (the row shown, the replies, the draft kept). Look, then delete.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rewind_trial", os.path.join(HERE, "rewind-trial.py"))
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
ist = rt.ist
STATE = """JSON.stringify({
  shown: [...document.querySelectorAll("#hrows .hx.on .ht")].map(b => b.textContent),
  replies: [...document.querySelectorAll("#replies .reply")].map(r => r.textContent.slice(0, 60)),
  focused: document.activeElement && document.activeElement.tagName})"""


def act(out, home):
    def run(panel, ns):
        time.sleep(8)
        r = panel.reply
        r.evaluate_js("document.querySelectorAll('#hrows .hx')[1].click()")
        time.sleep(2)
        r.evaluate_js("openBox(document.querySelector('#replies [data-key]'), '', false)")
        time.sleep(0.5)
        r.evaluate_js("(() => { const t = document.querySelector('#replies .ansrow .ans'); t.focus(); t.value = 'Keep'; "
                      "t.dispatchEvent(new Event('input', {bubbles: true})); })()")
        time.sleep(0.2)
        got = {"before": json.loads(r.evaluate_js(STATE))}
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "before.png"))
        sid = "00000000-0000-0000-0000-000000000001"
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        with open(path, "a", encoding="utf-8") as f:
            for o in ({"parentUuid": "s9", "type": "user", "uuid": "u10", "cwd": "C:\\Windows", "sessionId": sid,
                       "timestamp": ts, "message": {"role": "user", "content": "And the May ones?"}},
                      {"parentUuid": "u10", "type": "assistant", "uuid": "a10", "cwd": "C:\\Windows", "sessionId": sid,
                       "timestamp": ts, "message": {"id": "m10", "role": "assistant", "model": "claude-opus-5-5",
                                                    "stop_reason": "end_turn",
                                                    "content": [{"type": "text", "text": "May adds up."}]}},
                      {"parentUuid": "a10", "type": "system", "uuid": "s10", "subtype": "turn_duration",
                       "timestamp": ts}):
                f.write(json.dumps(o) + "\n")
        time.sleep(8)
        got["after"] = json.loads(r.evaluate_js(STATE))
        drafts = os.path.join(home, ".claude", "state", "agent-panel", "reply-drafts.json")
        got["drafts"] = json.load(open(drafts, encoding="utf-8")) if os.path.exists(drafts) else None
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps(got, indent=1, ensure_ascii=False), flush=True)
        ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "after.png"))
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-back-")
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
