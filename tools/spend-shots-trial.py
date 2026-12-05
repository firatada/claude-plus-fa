# Trial: the spending section in the hidden test instance (instance-shots-trial.py: its own mutex and event names, a
# throwaway profile in %TEMP%, every window cloaked, nothing of the maintainer's touched). The profile's open session
# gets a made-up <session>.credit.json (its 5-hour limit used up for another hour, $2.75 spent since the mode began
# 40 minutes ago), a made-up key file and three made-up cp-worker runs, so the section shows above Status. Captured:
# the panel with the section (spend.png), the extra usage row's tooltip (tip.png), the Settings row (row.png), the
# section once the switch is off (off.png), and after the switch is on again and the mode ends (gone.png).
#   python tools/spend-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets the pictures and spend.json (what was checked). Run without -I: pywebview is a user-site package. The
# profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)
SID = str(uuid.UUID(int=1))  # the made-up profile's open session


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
    base = tempfile.mkdtemp(prefix="claude-plus-test-spend-shots-")
    seen = {}
    paths = {}

    def setup(ns):
        home = os.environ["USERPROFILE"]
        assert home.startswith(base), "the throwaway profile"
        now = time.time()
        ctx = os.path.join(home, ".claude", "state", "context")
        os.makedirs(ctx, exist_ok=True)
        paths["credit"] = os.path.join(ctx, SID + ".credit.json")
        with open(paths["credit"], "w") as f:
            json.dump({"limit": "five_hour", "resets_at": now + 3600, "at": now, "since": now - 2400,
                       "cost0": 18.40, "cost": 21.15, "carried": 0}, f)
        with open(os.path.join(home, ".claude", "claude-plus-api.env"), "w") as f:
            f.write("ANTHROPIC_API_KEY=sk-ant-api03-TRIAL-not-a-real-key\n")
        work = os.path.join(home, ".claude", "state", "cp-worker")
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "runs.jsonl"), "w", encoding="utf-8") as f:
            for ago, usd, tok in ((2000, 0.42, 180000), (1200, 0.61, 240000), (300, 0.22, 90000)):
                f.write(json.dumps({"at": now - ago, "session": "w", "folder": "alpha", "cost_usd": usd,
                                    "tokens": {"input": tok // 10, "output": tok // 20, "cache_read": tok - tok // 10 - tok // 20,
                                               "cache_write": 0}, "ok": True}) + "\n")

    def section(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const e = document.getElementById('spend'); return JSON.stringify({hidden: e.hidden,"
            " text: e.innerText, box: [e.offsetLeft, e.offsetTop, e.offsetWidth, e.offsetHeight],"
            " tips: [...e.querySelectorAll('[data-tip]')].map(x => x.dataset.full)}); })()"))

    def row(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const r = document.querySelector('.prow[data-key=\"spend_section\"]');"
            " if (!r) return 'null'; const b = r.querySelector('.sw');"
            " return JSON.stringify({label: r.querySelector('.pl').textContent, hint: r.querySelector('.ph').textContent,"
            " checked: b && b.getAttribute('aria-checked'), tip: b && b.dataset.full,"
            " msg: document.getElementById('pmsg').textContent}); })()"))

    def act(panel, ns):
        time.sleep(args.wait)
        h = ns["own_window"](ns["TITLE"])
        seen["shown"] = section(panel)
        shots.capture(h, os.path.join(out, "spend.png"))
        panel.window.evaluate_js(
            "(() => { const f = document.querySelector('#spend .sx[data-k=\"extra\"]'), r = f.getBoundingClientRect();"
            " for (const dx of [2, 6]) f.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, pointerType: 'mouse',"
            " clientX: r.left + r.width / 2 + dx, clientY: r.top + r.height / 2})); })()")
        time.sleep(1.0)
        seen["tip_shown"] = panel.window.evaluate_js("(document.querySelector('.tip') || {}).textContent || null")
        shots.capture(h, os.path.join(out, "tip.png"))
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        seen["row_on"] = row(panel)
        panel.window.evaluate_js("document.querySelector('.prow[data-key=\"spend_section\"]').scrollIntoView({block: 'end'})")
        time.sleep(0.4)
        shots.capture(h, os.path.join(out, "row.png"))
        panel.window.evaluate_js("document.getElementById('p-spend_section').click()")
        time.sleep(1.5)
        seen["row_off"] = row(panel)
        seen["local_after"] = open(ns["LOCAL"], encoding="utf-8").read() if os.path.exists(ns["LOCAL"]) else None
        panel.window.evaluate_js("openPrefs()")  # the gear again: back to the list
        time.sleep(args.wait / 2)
        seen["off"] = section(panel)
        shots.capture(h, os.path.join(out, "off.png"))
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        panel.window.evaluate_js("document.getElementById('p-spend_section').click()")
        time.sleep(1.5)
        panel.window.evaluate_js("openPrefs()")
        time.sleep(args.wait / 2)
        seen["on_again"] = section(panel)
        os.remove(paths["credit"])  # the mode ends: the status line removed the record below 100 %
        time.sleep(args.wait / 2)
        seen["gone"] = section(panel)
        shots.capture(h, os.path.join(out, "gone.png"))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "spend.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
