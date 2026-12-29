# Trial: the line Field Agents shows when Claude Code's size limits changed (agent-panel-limits.py), in a hidden test
# instance (tools/instance-shots-trial.py: its own mutex and event names, a throwaway claude-plus-test- profile, every
# window cloaked) with a made-up notice written into its limits.json; nothing is fetched and Claude Code is not read
# (the watch thread is stubbed). Captures the panel in these states:
#   notice.png     "Claude Code's size limits changed:" with a changed docs number (Source), Claude Code's own (no
#                  link), a number no longer found, the memory.md budget line and the Dismiss button under them
#   dismissed.png  after Dismiss: the line gone, limits.json without its notice and with its values
#   settings.png   the settings view, the "Watch Claude Code's Size Limits" row in view
#   off.png        the switch turned off in the page: the row off, and back on the sessions the line stays away
# and writes the texts, buttons and tooltips into sizes.json.
#   python tools/sizes-shots-trial.py OUT [--dock right|top]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end; delete OUT after looking.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

LOOK = ("JSON.stringify({line: (e => e && !e.hidden ? e.innerText : null)(document.getElementById('sizes')),"
        " buttons: [...document.querySelectorAll('#sizes button')].map(b => [b.textContent, b.dataset.full, b.className]),"
        " row: (r => r && [r.querySelector('.pl').textContent, r.querySelector('.ph').textContent,"
        "  r.querySelector('.sw').getAttribute('aria-checked'), r.querySelector('.sw').dataset.full])"
        "(document.querySelector('.prow[data-key=limits_watch]')), pmsg: document.getElementById('pmsg').textContent})")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.dsf, args.pyw = None, os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-sizes-")
    result = {}

    def setup(ns):
        ns["Panel"].watch_limits = lambda self: None  # nothing fetched, Claude Code not read

    def act(panel, ns):
        time.sleep(args.wait)
        mod = panel.lim_mod
        now = time.time()
        values = {k: {"value": v, "at": now} for k, v in mod.KNOWN.items()}
        values["read_tokens"]["value"] = values["cc_read_tokens"]["value"] = 30000
        values["memory_kb"] = {"value": 25, "at": now - 86400 * 7, "missing": True, "why": "not found on its page"}
        mod.save({"checked": now, "failed": [], "cc": {"sig": None, "version": "2.1.400"}, "values": values,
                  "notice": {"budget_was": [50000, 2000], "changes": {
                      "read_tokens": {"old": 25000, "new": 30000, "why": None, "at": now},
                      "cc_read_tokens": {"old": 25000, "new": 30000, "why": None, "at": now},
                      "memory_kb": {"old": 25, "new": None, "why": "not found on its page", "at": now}}}})

        def shot(name, settle=0.9):
            panel.push(force=True)
            time.sleep(settle)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name] = json.loads(panel.window.evaluate_js(LOOK))
        shot("notice")
        panel.window.evaluate_js("document.querySelector('#sizes [data-a=dismiss]').click()")
        time.sleep(1.0)
        shot("dismissed")
        st = mod.load()
        result["after_dismiss"] = {"notice": st.get("notice"), "read_tokens": st["values"]["read_tokens"]["value"]}
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.2)
        panel.window.evaluate_js("document.querySelector('.prow[data-key=limits_watch]').scrollIntoView({block: 'center'})")
        shot("settings", 0.6)
        panel.window.evaluate_js("document.querySelector('.prow[data-key=limits_watch] .sw').click()")
        time.sleep(1.2)
        shot("off", 0.4)
        with open(ns["LOCAL"], encoding="utf-8") as f:
            result["local"] = json.load(f)
        # the notice again with the watch off: no line
        st["notice"] = {"budget_was": [50000, 2000], "changes": {"read_tokens": {"old": 25000, "new": 30000, "at": now}}}
        mod.save(st)
        panel.window.evaluate_js("document.querySelector('.prow[data-key=limits_watch] .sw').scrollIntoView()")
        result["state_off"] = panel.state()["sizes"]

    try:
        inst.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    with open(os.path.join(out, "sizes.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
