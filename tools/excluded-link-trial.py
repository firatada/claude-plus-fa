# Trial: the link that shows or hides the excluded sessions, in the hidden test instance (instance-shots-trial.py: its
# own mutex and event names, a throwaway profile, every window cloaked, nothing of the maintainer's touched). The
# made-up profile's closed session is hidden and a third session's folder does not exist, so two are excluded. The
# panel is captured with the section closed and open, and the link's words, tooltip and state read from the page.
#   python tools/excluded-link-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets closed.png, open.png, tip.png (the link's tooltip) and excluded.json. Run without -I: pywebview is a user-site package.
import argparse, importlib.util, json, os, shutil, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=6)
    args = a.parse_args()
    args.pyw = os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-excluded-")
    seen = {}

    def setup(ns):
        claude = os.path.join(os.environ["USERPROFILE"], ".claude")
        with open(ns["HIDDEN_FILE"], "w", encoding="utf-8") as f:
            json.dump([str(uuid.UUID(int=2))], f)
        gone = "C:\\claude-plus-test-gone-folder"
        folder = os.path.join(claude, "projects", gone.replace(":", "-").replace("\\", "-"))
        os.makedirs(folder, exist_ok=True)
        sid = str(uuid.UUID(int=3))
        line = {"type": "user", "uuid": "u1", "cwd": gone, "sessionId": sid, "timestamp": "2026-12-01T09:00:00.000Z",
                "message": {"role": "user", "content": "Old work in a folder since deleted."}}
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    read = ("JSON.stringify((() => { const f = document.getElementById('footer'), fw = f.querySelector('.fw');"
            " return {name: f.innerText.replace(/\\s+/g, ' ').trim(), label: f.dataset.label, tip: f.dataset.full,"
            " expanded: f.getAttribute('aria-expanded'), cut: !!fw && fw.scrollWidth > fw.clientWidth,"
            " width: f.getBoundingClientRect().width,"
            " sect: (document.getElementById('sect') || {}).textContent || null}; })())")

    def act(panel, ns):
        time.sleep(args.wait)
        h = ns["own_window"](ns["TITLE"])
        seen["closed"] = json.loads(panel.window.evaluate_js(read))
        seen["closed_shot"] = shots.capture(h, os.path.join(out, "closed.png"))
        panel.window.evaluate_js("document.getElementById('footer').click()")
        time.sleep(1.5)
        seen["open"] = json.loads(panel.window.evaluate_js(read))
        seen["open_shot"] = shots.capture(h, os.path.join(out, "open.png"))
        panel.window.evaluate_js("tipShow(document.getElementById('footer'))")
        time.sleep(0.5)
        seen["tip"] = panel.window.evaluate_js("(document.querySelector('.tip') || {}).textContent || null")
        seen["tip_shot"] = shots.capture(h, os.path.join(out, "tip.png"))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "excluded.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
