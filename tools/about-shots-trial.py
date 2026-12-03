# Trial: the settings view's About section in the hidden test instance (instance-shots-trial.py: its own mutex and
# event names, a throwaway profile, every window cloaked, nothing of the maintainer's touched), started on a COPY of
# agent-panel.html with the About section cut out, so the start must write it back. The settings view is opened and
# the panel captured; the copy, the panel's log and the page's About are checked.
#   python tools/about-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets about.png and about.json (what was checked). Run without -I: pywebview is a user-site package.
import argparse, ctypes, importlib.util, json, os, shutil, sys, tempfile, time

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
    base = tempfile.mkdtemp(prefix="claude-plus-test-about-")
    page = os.path.join(base, "agent-panel.html")
    with open(os.path.join(HERE, "..", "agent-panel.html"), encoding="utf-8", newline="") as f:
        text = f.read()
    s, e = text.find("<!--about-->"), text.find("<!--/about-->") + len("<!--/about-->")
    with open(page, "w", encoding="utf-8", newline="") as f:
        f.write(text[:s].rstrip(" ").rstrip("\r\n") + text[e:])
    seen = {"cut": "<!--about-->" not in open(page, encoding="utf-8").read()}

    def setup(ns):
        ns["HTML"] = page

    def act(panel, ns):
        time.sleep(args.wait)
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        seen["about"] = json.loads(panel.window.evaluate_js(
            "JSON.stringify({text: document.getElementById('about').innerText,"
            " bottom: document.getElementById('prefs').getBoundingClientRect().bottom -"
            " document.getElementById('about').getBoundingClientRect().bottom,"
            " cursor: [...document.querySelectorAll('.alink')].map(b => getComputedStyle(b).cursor),"
            " rowText: document.querySelector('.prow .pl') && document.querySelector('.prow .pl').getBoundingClientRect().left,"
            " aboutText: document.querySelector('#about h3').getBoundingClientRect().left})"))
        h = ns["own_window"](ns["TITLE"])
        seen["shot"] = shots.capture(h, os.path.join(out, "about.png")) if h else None
        with open(page, encoding="utf-8") as f:
            seen["restored"] = f.read().count("<!--about-->") == 1
        log = os.path.join(ns["PANEL_LOG"])
        seen["log"] = open(log, encoding="utf-8").read() if os.path.exists(log) else None

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "about.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
