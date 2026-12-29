# Trial: the settings view's row for Windows Terminal's warning before a long paste, in the hidden test instance
# (instance-shots-trial.py: its own mutex and event names, a throwaway profile whose LOCALAPPDATA and SCOOP are in
# %TEMP%, every window cloaked, nothing of the maintainer's touched). A made-up Windows Terminal settings file (JSON
# with comments, the key missing) is put in the throwaway profile before the start, so the start's one-time default
# must turn the warning off. Then: the view opened and captured (off); the switch pressed (on, written to the file);
# the start's default run again (stays on); the file removed (a line without a switch).
#   python tools/paste-warning-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets off.png, on.png, none.png and paste.json (what was checked). Run without -I: pywebview is a user-site
# package. The profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)

JSONC = """{
    "$help": "https://aka.ms/terminal-documentation",
    // made up for the trial
    "copyOnSelect": true,
    "profiles": { "list": [] },
}
"""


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
    base = tempfile.mkdtemp(prefix="claude-plus-test-paste-shots-")
    seen = {}
    where = {}

    def setup(ns):
        os.environ["SCOOP"] = os.path.join(os.environ["USERPROFILE"], "scoop")
        d = os.path.join(os.environ["LOCALAPPDATA"], "Packages", "Microsoft.WindowsTerminal_8wekyb3d8bbwe",
                         "LocalState")
        os.makedirs(d)
        where["file"] = os.path.join(d, "settings.json")
        with open(where["file"], "w", encoding="utf-8", newline="") as f:
            f.write(JSONC)
        assert where["file"].startswith(base), "the settings file is the throwaway one"

    def text():
        with open(where["file"], encoding="utf-8", newline="") as f:
            return f.read()

    def row(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const r = document.querySelector('.prow[data-key=\"paste_warning\"]');"
            " if (!r) return 'null'; const b = r.querySelector('.sw');"
            " return JSON.stringify({label: r.querySelector('.pl').textContent, hint: r.querySelector('.ph').textContent,"
            " why: r.querySelector('.pwhy').hidden ? null : r.querySelector('.pwhy').textContent,"
            " checked: b && b.getAttribute('aria-checked'), tip: b && b.dataset.full,"
            " msg: document.getElementById('pmsg').textContent}); })()"))

    def into_view(panel):
        panel.window.evaluate_js("document.querySelector('.prow[data-key=\"paste_warning\"]')"
                                 ".scrollIntoView({block: 'end'})")
        time.sleep(0.4)

    def act(panel, ns):
        time.sleep(args.wait)
        seen["after_start"] = text()
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        h = ns["own_window"](ns["TITLE"])
        seen["off"] = row(panel)
        into_view(panel)
        shots.capture(h, os.path.join(out, "off.png"))
        panel.window.evaluate_js("document.getElementById('p-paste_warning').click()")
        time.sleep(1.5)
        seen["on"] = row(panel)
        seen["after_click"] = text()
        into_view(panel)
        shots.capture(h, os.path.join(out, "on.png"))
        ns["paste_default"]()  # another start's default: the person's choice stays
        seen["after_second_default"] = text()
        os.remove(where["file"])
        panel.window.evaluate_js("closePrefs(); openPrefs()")
        time.sleep(1.5)
        seen["none"] = row(panel)
        into_view(panel)
        shots.capture(h, os.path.join(out, "none.png"))
        log = ns["PANEL_LOG"]
        seen["log"] = open(log, encoding="utf-8").read() if os.path.exists(log) else None
        seen["backup"] = os.path.exists(where["file"] + ".before-claude-plus-paste")

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "paste.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
