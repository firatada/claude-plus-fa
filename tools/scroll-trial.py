# Trial: each view of the reply window keeps its own scroll (asked 2026-12-07), in instance-shots-trial.py's hidden
# test instance (cloaked windows, a made-up profile): the real window, which changes height with what it shows. Three
# exchanges with long replies and a short one between; History rows are opened and scrolled, then Latest at its end
# gets one more reply, then a reply arrives while a History row is shown.
#   python tools/scroll-trial.py OUT
# OUT gets result.json (the scroll and the page's height at each step). Look, then delete.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

SID = str(uuid.UUID(int=1))
long = lambda w: "\n\n".join("%s paragraph %d." % (w, i) for i in range(90))
ts = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(x))
AT = """JSON.stringify({top: Math.round(document.getElementById("body").scrollTop),
  end: Math.round((b => b.scrollHeight - b.clientHeight - b.scrollTop)(document.getElementById("body"))),
  height: document.getElementById("body").clientHeight,
  first: (document.querySelector("#replies .para") || {}).textContent})"""


def line(path, mode, objs):
    with open(path, mode, encoding="utf-8") as f:
        f.write("".join(json.dumps(o) + "\n" for o in objs))


def reply(k, parent, text, at):
    return {"parentUuid": parent, "type": "assistant", "uuid": "a%s" % k, "cwd": "C:\\Windows", "sessionId": SID,
            "timestamp": ts(at), "message": {"id": "m%s" % k, "role": "assistant", "model": "claude-opus-5-5",
                                             "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def run(out, home, base):
    path = os.path.join(home, ".claude", "projects", "C--Windows", SID + ".jsonl")

    def setup(ns):
        now, lines, last = time.time() - 3600, [{"type": "custom-title", "customTitle": "scroll", "sessionId": SID}], None
        for k, text in enumerate((long("First"), "A short one.", long("Third"), long("Latest"))):
            lines.append({"parentUuid": last, "type": "user", "uuid": "u%d" % k, "cwd": "C:\\Windows", "sessionId": SID,
                          "timestamp": ts(now + k * 600), "message": {"role": "user", "content": "Prompt %d" % k}})
            lines.append(reply(k, "u%d" % k, text, now + k * 600 + 60))
            last = "a%d" % k
        line(path, "w", lines)

    def act(panel, ns):
        time.sleep(8)
        r, got = panel.reply, {}

        def row(i):  # 0: Latest, 1: Third, 2: the short one, 3: First
            r.evaluate_js("document.querySelectorAll('#hrows .hx')[%d].click()" % i)
            time.sleep(2.5)

        def scroll(y):
            r.evaluate_js("dispatchEvent(new WheelEvent('wheel')); document.getElementById('body').scrollTop = %d" % y)
            time.sleep(0.5)

        def note(name):
            got[name] = json.loads(r.evaluate_js(AT))

        row(3); scroll(600); row(1); scroll(120); row(3); note("A_600"); row(1); note("B_120")
        row(2); note("short"); row(3); note("A_after_short_600")
        row(0); scroll(999999); line(path, "a", [reply("4", "a3", "One more, at the end.", time.time())])
        time.sleep(8); note("latest_follows_end_0")
        row(3); line(path, "a", [reply("5", "a4", "A newer one.", time.time())])
        time.sleep(8); note("new_reply_latest_top_0")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1)
        print(json.dumps(got), flush=True)

    class A:
        dsf = 1.0
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    ist.run(A, out, base, act=act, setup=setup)


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-scroll-")
    try:
        run(out, os.path.join(base, "home"), base)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
