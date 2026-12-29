# Trial: the update line in Field Agents, in a hidden test instance (tools/instance-shots-trial.py: its own mutex and
# event names, a throwaway claude-plus-test- profile, every window cloaked) with a made-up newer release written into
# its updates.json; nothing asks GitHub. Captures the panel in these states:
#   rest.png      "Update available: v<x>" with What's New at the right, the buttons Update and Later under it
#   pulse-low.png, pulse-peak.png  the Ready line's pulse held at its start (0 s) and its peak (0.9 s of 1.8 s)
#   hover.png     the pointer on the line (a pointerenter): the pulse stopped
#   notes.png     What's New open, the release's notes under the line
#   updating.png  the install under way (the progress line)
#   failed.png    the update failed, the version still running named
# and checks, in the real page, that the panel's search survives app.snapshot() / app.restore() and that save_restore()
# writes restore.json which load_restore() reads back once.
# --own instead: "show_own_releases": true in the profile's claude-plus.local.json and the latest release the version
# this copy already is:
#   own-rest.png     the same for v<this>
#   own-current.png  Update pressed: "Already on v<this>.", nothing downloaded
#   (and the line gone after CURRENT_SHOWN, the release marked seen in updates.json)
#   python tools/update-shots-trial.py OUT [--dock right|top] [--own]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end; delete OUT after looking.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

NOTES = "## What's new\n\n- The strip keeps its place after a restart.\n- Fixed: the Reply window lost its scroll on a new reply.\n- Faster session list on large folders."


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    a.add_argument("--own", action="store_true")
    args = a.parse_args()
    args.dsf, args.pyw = None, os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-update-")
    result = {}

    def act(panel, ns):
        time.sleep(args.wait)
        result["version"] = panel.version
        if args.own:
            return own(panel, ns)
        newer = "%d.0.0" % (int(panel.version.split(".")[0]) + 1)  # always newer than this copy
        ns["upd_mod"] = panel.upd_mod
        panel.upd_mod.save_json(ns["UPD_STATE"], {"checked": time.time(), "latest": {"version": newer, "notes": NOTES, "url": ""}})

        def shot(name, settle=0.8):
            panel.push(force=True)
            time.sleep(settle)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name] = panel.window.evaluate_js(
                "JSON.stringify({line: document.querySelector('#upd') && !document.querySelector('#upd').hidden ? "
                "document.querySelector('#upd').innerText : null})")
        shot("rest")

        def pulse(name, at):  # the line's pulse held at one moment, then captured
            result[name] = panel.window.evaluate_js(
                "(() => { const a = document.getAnimations().filter(a => a.animationName === 'beckon');"
                " a.forEach(x => { x.pause(); x.currentTime = %d; });"
                " return JSON.stringify({held: a.length, opacity: getComputedStyle(document.querySelector('#upd'), '::before').opacity}); })()" % at)
            time.sleep(0.4)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
        pulse("pulse-low", 0)
        pulse("pulse-peak", 900)
        panel.window.evaluate_js("document.getAnimations().filter(a => a.animationName === 'beckon').forEach(a => a.play());"
                                 "document.querySelector('#upd').dispatchEvent(new PointerEvent('pointerenter'))")
        time.sleep(0.6)
        inst.capture(panel.hwnd, os.path.join(out, "hover.png"))
        result["hover"] = panel.window.evaluate_js(
            "JSON.stringify({cls: document.querySelector('#upd').className,"
            " anim: getComputedStyle(document.querySelector('#upd'), '::before').animationName})")
        panel.window.evaluate_js("document.querySelector('#upd').dispatchEvent(new PointerEvent('pointerleave'))")
        panel.window.evaluate_js("document.querySelector('#upd .ub[data-a=notes]').click()")
        shot("notes", 1.0)
        panel.window.evaluate_js("document.querySelector('#upd .ub[data-a=notes]').click()")
        panel.upd_job = {"phase": "install", "version": newer, "notes": NOTES, "got": 0}
        shot("updating")
        panel.upd_job = None
        panel.upd_failed = {"version": newer, "from": panel.version,
                            "error": os.environ.get("SHOT_ERROR") or "its installer stopped with an error (pip could not reach PyPI)"}
        shot("failed")
        # the panel's search, saved and put back in the real page
        panel.window.evaluate_js("(() => { const q = document.getElementById('q'); q.value = 'invoice'; q.dispatchEvent(new Event('input')); })()")
        snap = panel.window.evaluate_js("app.snapshot()")  # a JSON string already
        panel.window.evaluate_js("(() => { const q = document.getElementById('q'); q.value = ''; q.dispatchEvent(new Event('input')); })()")
        panel.window.evaluate_js("app.restore(%s)" % snap)
        result["search"] = [json.loads(snap), panel.window.evaluate_js("document.getElementById('q').value")]
        panel.upd_started = time.time()
        panel.upd_job = {"phase": "save", "version": newer}
        panel.save_restore()
        back = ns["load_restore"]()
        result["restore"] = {k: back.get(k) for k in ("for", "from", "to", "visible", "panel")} if back else None
        result["restore_read_once"] = ns["load_restore"]() is None

    def own(panel, ns):
        with open(ns["LOCAL"], "w", encoding="utf-8") as f:
            json.dump({"show_own_releases": True, "signup_screen": False}, f)
        mod = panel.upd_mod
        mod.save_json(ns["UPD_STATE"], {"checked": time.time(), "latest": {"version": panel.version, "notes": NOTES, "url": ""}})
        line = "document.querySelector('#upd') && !document.querySelector('#upd').hidden ? document.querySelector('#upd').innerText : null"

        def shot(name, settle=0.8):
            panel.push(force=True)
            time.sleep(settle)
            if name:
                inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name or "after"] = panel.window.evaluate_js(line)
        shot("own-rest")
        panel.window.evaluate_js("document.querySelector('#upd .ub[data-a=update]').click()")
        shot("own-current", 1.0)
        result["job_after_click"] = panel.upd_job
        time.sleep(mod.CURRENT_SHOWN + 2)
        shot(None)
        result["seen"] = mod.load_json(ns["UPD_STATE"]).get("seen")
        result["downloads"] = os.listdir(ns["UPD_DIR"]) if os.path.isdir(ns["UPD_DIR"]) else []

    try:
        inst.run(args, out, base, act=act)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
