# Trial: a new screenshot arriving in the real strip window, in the hidden test instance (instance-shots-trial.py: its
# own mutex and event names, a throwaway profile with three made-up screenshots, every window cloaked, nothing of the
# maintainer's touched, no clipboard). After the start (nothing marked), a fourth made-up picture is handed to the
# keeper as a capture would be (Shots.remember()); the strip is captured while it arrives, once marked, hidden and
# shown again, and after the card was seen (the event the page sends).
#   python tools/strip-arrival-trial.py OUT [--dsf X]
# OUT gets 0-start.png, 1-arriving.png, 2-marked.png, 3-shown-again.png, 4-seen.png and arrival.json (each card's
# classes at each step). Run without -I: pywebview is a user-site package.
import argparse, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)

CARDS = ("JSON.stringify([...document.querySelectorAll('#shots .shot:not(.ghost)')].map(e => "
         "[e.querySelector('.t').textContent, e.className, !!e.querySelector('.new-tag:not(.bye)')]))")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.pyw = os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-arrival-trial-")
    seen = {}

    def act(panel, ns):
        time.sleep(args.wait)
        h = ns["own_window"](ns["SHOTS_TITLE"])

        def step(name, pause=0.0):
            time.sleep(pause)
            seen[name] = json.loads(panel.strip.evaluate_js(CARDS))
            shots.capture(h, os.path.join(out, name + ".png"))

        step("0-start")
        from PIL import Image
        k = panel.shots
        at = time.time()
        path = os.path.join(k.desk, "chrome_New-picture_%s.png" % time.strftime("%Y-%m-%d_%H%M", time.localtime(at)))
        Image.new("RGB", (320, 200), "white").save(path)
        k.remember(path, at, bytes(64), (320, 200))
        step("1-arriving", 0.6)
        step("2-marked", 2.0)
        panel.events.put("strip")
        time.sleep(0.8)
        panel.events.put("strip")
        step("3-shown-again", 1.0)
        panel.events.put("seen:" + json.dumps(at))
        step("4-seen", 1.0)

    try:
        shots.run(args, out, base, act=act)
    finally:
        with open(os.path.join(out, "arrival.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
