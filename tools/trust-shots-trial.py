# Trial: the settings view's row for the trust prompt (Open Sessions without the Trust Prompt), in the hidden test
# instance (instance-shots-trial.py: its own mutex and event names, a throwaway profile in %TEMP%, every window
# cloaked, nothing of the maintainer's touched). The profile has no "trust_folders" key, so the row must show on. The
# view is opened and captured (on), the switch pressed (off, written to the throwaway claude-plus.local.json) and
# captured again.
#   python tools/trust-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets on.png, off.png and trust.json (what was checked). Run without -I: pywebview is a user-site package. The
# profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, tempfile, time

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
    base = tempfile.mkdtemp(prefix="claude-plus-test-trust-shots-")
    seen = {}

    def row(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const r = document.querySelector('.prow[data-key=\"trust_folders\"]');"
            " if (!r) return 'null'; const b = r.querySelector('.sw');"
            " return JSON.stringify({label: r.querySelector('.pl').textContent, hint: r.querySelector('.ph').textContent,"
            " checked: b && b.getAttribute('aria-checked'), tip: b && b.dataset.full,"
            " msg: document.getElementById('pmsg').textContent}); })()"))

    def into_view(panel):
        panel.window.evaluate_js("document.querySelector('.prow[data-key=\"trust_folders\"]')"
                                 ".scrollIntoView({block: 'end'})")
        time.sleep(0.4)

    def act(panel, ns):
        time.sleep(args.wait)
        assert ns["LOCAL"].startswith(base), "claude-plus.local.json is the throwaway one"
        seen["local_before"] = open(ns["LOCAL"], encoding="utf-8").read() if os.path.exists(ns["LOCAL"]) else None
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        h = ns["own_window"](ns["TITLE"])
        seen["on"] = row(panel)
        into_view(panel)
        shots.capture(h, os.path.join(out, "on.png"))
        panel.window.evaluate_js("document.getElementById('p-trust_folders').click()")
        time.sleep(1.5)
        seen["off"] = row(panel)
        seen["local_after"] = open(ns["LOCAL"], encoding="utf-8").read() if os.path.exists(ns["LOCAL"]) else None
        into_view(panel)
        shots.capture(h, os.path.join(out, "off.png"))

    try:
        shots.run(args, out, base, act=act)
    finally:
        with open(os.path.join(out, "trust.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
