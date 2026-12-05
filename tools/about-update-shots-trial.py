# Trial: the About section's update state in the hidden test instance (instance-shots-trial.py: its own mutex and
# event names, a throwaway claude-plus-test- profile, every window cloaked, its release check never started). The
# release is made up in the profile's updates.json and Check for Updates' ask is a stand-in (fetch_latest() replaced),
# so nothing goes to GitHub. The settings view is opened and the panel captured in each state:
#   available.png  a newer release: "v<x> available · What's New · Update"
#   notes.png      What's New pressed in About, the notes under the version line
#   later.png      Later pressed on the line above Status: that line gone, the About line unchanged
#   uptodate.png   the latest release is this copy: "Up to date · Check for Updates"
#   checking.png   Check for Updates pressed, GitHub's stand-in still answering: "Checking for updates…"
#   checked.png    its answer, a newer release: "v<y> available · What's New · Update"
#   checkfail.png  Check for Updates with the stand-in refusing (403): "Could not check: … · Try Again"
#   updating.png   an update under way: the line's own progress words
#   failed.png     the update failed: "Update to v<x> failed: … · Try Again"
# OUT/about-update.json: the About line's text and buttons in each state, and whether the line above Status shows.
#   python tools/about-update-shots-trial.py OUT [--dock right|top]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end; delete OUT after looking.
import argparse, importlib.util, json, os, shutil, tempfile, time, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

NOTES = "## What's new\n\n- The strip keeps its place after a restart.\n- Fixed: the Reply window lost its scroll on a new reply."
LOOK = ("JSON.stringify({about: document.getElementById('aupd').innerText,"
        " buttons: [...document.querySelectorAll('#aupd .ub')].map(b => b.textContent),"
        " tips: [...document.querySelectorAll('#aupd .ub')].map(b => b.dataset.full),"
        " cls: document.getElementById('aupd').className,"
        " notes: document.getElementById('anotes').getBoundingClientRect().height,"
        " line: document.getElementById('upd').hidden ? null : document.getElementById('upd').innerText})")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.dsf, args.pyw = None, os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-about-update-")
    result = {}

    def act(panel, ns):
        time.sleep(args.wait)
        mod, this = panel.upd_mod, panel.version
        result["version"] = this
        answers = []

        def fetch_latest(opener=None):  # GitHub's stand-in for Check for Updates: slow, then the next answer
            time.sleep(3)
            got = answers.pop(0)
            if isinstance(got, Exception):
                raise got
            return got
        mod.fetch_latest = fetch_latest

        def latest(version):
            mod.save_json(ns["UPD_STATE"], {"checked": time.time(), "latest": {"version": version, "notes": NOTES, "url": ""}})

        def shot(name, settle=0.8):
            panel.push(force=True)
            time.sleep(settle)
            panel.window.evaluate_js("document.getElementById('prefs').scrollTop = 1e6")  # About is at its foot
            time.sleep(0.3)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name] = json.loads(panel.window.evaluate_js(LOOK))

        def press(what):
            panel.window.evaluate_js("document.querySelector('#aupd .ub[data-a=%s]').click()" % what)

        newer = "9.1.0"
        latest(newer)
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        shot("available")
        press("notes")
        shot("notes", 1.0)
        press("notes")
        panel.update_later()
        shot("later")
        latest(this)
        shot("uptodate")
        answers.append({"version": "9.2.0", "notes": NOTES, "url": ""})
        press("check")
        shot("checking", 1.0)
        time.sleep(3)
        shot("checked")
        answers.append(urllib.error.HTTPError(mod.LATEST_URL, 403, "rate limit exceeded", {}, None))
        latest(this)
        panel.push(force=True)
        time.sleep(0.8)
        press("check")
        time.sleep(4)
        shot("checkfail")
        panel.upd_check = None
        panel.upd_job = {"phase": "download", "version": newer, "notes": NOTES, "got": 512 * 1024}
        shot("updating")
        panel.upd_job = None
        panel.upd_failed = {"version": newer, "from": this, "error": "the download is not a zip file"}
        shot("failed")

    try:
        inst.run(args, out, base, act=act)
    finally:
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "about-update.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, ensure_ascii=False)
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
