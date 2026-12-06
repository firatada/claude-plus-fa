# Trial: the mascot's "Pasted. Press Enter to send it." bubble in the real panel page, in instance-shots-trial.py's hidden
# test instance (cloaked windows, a made-up profile; nothing of the maintainer's is touched). A paste is marked for the
# open session, the bubble is measured and photographed, then a user line is appended to that made-up transcript (the
# Enter) and the time until the bubble is gone is measured. Writes bubble.png, gone.png and result.json:
#   python tools/paste-bubble-trial.py OUT [--dsf 1] [--dock right|top]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import argparse, glob, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

STATE = """JSON.stringify((() => { const b = document.getElementById("pbub"), r = b.getBoundingClientRect(),
  me = document.getElementById("me").getBoundingClientRect(), h = document.querySelector("header").getBoundingClientRect(),
  btns = [...document.querySelectorAll("header button")].filter(x => !x.hidden && x.offsetWidth).map(x => x.getBoundingClientRect());
  return {hidden: b.hidden, out: b.classList.contains("out"), text: b.textContent, box: [r.left, r.top, r.width, r.height],
    hero: [me.left, me.top, me.width, me.height], header: [h.left, h.top, h.width, h.height],
    overlapsButtons: btns.some(x => !(r.right <= x.left || r.left >= x.right || r.bottom <= x.top || r.top >= x.bottom)),
    inside: r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight, noteText: (document.getElementById("note") || {}).textContent,
    say: document.querySelectorAll(".say").length}; })())"""


def act(out):
    def run(panel, ns):
        time.sleep(8)
        result = {}
        sess = next(s for s in panel.sessions if s["id"].endswith("0001"))
        base = panel.prompt_id(sess)
        panel.paste_mark(sess["id"], sess.get("title") or "invoice check", base)
        time.sleep(1)
        result["shown"] = json.loads(panel.window.evaluate_js(STATE))
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "bubble.png"))
        path = sess["path"]
        t0 = time.time()
        with open(path, "a", encoding="utf-8") as f:  # the Enter: Claude Code writes the prompt into the transcript
            f.write(json.dumps({"type": "user", "uuid": "u9", "cwd": "C:/Windows", "sessionId": sess["id"],
                                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                                "message": {"role": "user", "content": "yes, do it"}}, separators=(",", ":")) + "\n")  # compact, as Claude Code writes
        fading = None
        while time.time() - t0 < 4:
            st = json.loads(panel.window.evaluate_js(STATE))
            if st["out"] and fading is None:
                fading = time.time() - t0
            if st["hidden"]:
                result["hidden_after_s"] = round(time.time() - t0, 2)
                break
            time.sleep(0.05)
        result["fading_after_s"] = fading
        result["gone"] = json.loads(panel.window.evaluate_js(STATE))
        result["pastes_left"] = len(panel.pastes)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "gone.png"))
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(result, f, indent=1)
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--pyw", default=os.path.join(os.path.dirname(HERE), "agent-panel.pyw"))
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    try:
        ist.run(args, out, base, act=act(out))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
