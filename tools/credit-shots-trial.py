# Trial: work on API credit in the hidden test instance (instance-shots-trial.py: its own mutex and event names, a
# throwaway profile in %TEMP%, every window cloaked, nothing of the maintainer's touched). The profile's open session
# gets a made-up <session>.credit.json (its 5-hour limit used up for another hour) and a made-up key file, so its card
# shows "on extra usage · work on API credit". Captured: the card (card.png), its flags' tooltip (tip.png), the
# settings view with the row on (on.png), the row switched off (off.png, written to the throwaway
# claude-plus.local.json), and the card once off (card-off.png: no flag).
#   python tools/credit-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets the pictures and credit.json (what was checked). Run without -I: pywebview is a user-site package. The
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
    base = tempfile.mkdtemp(prefix="claude-plus-test-credit-shots-")
    seen = {}

    def setup(ns):
        home = os.environ["USERPROFILE"]
        assert home.startswith(base), "the throwaway profile"
        ctx = os.path.join(home, ".claude", "state", "context")
        os.makedirs(ctx, exist_ok=True)
        with open(os.path.join(ctx, SID + ".credit.json"), "w") as f:
            json.dump({"limit": "five_hour", "resets_at": time.time() + 3600, "at": time.time()}, f)
        with open(os.path.join(home, ".claude", "claude-plus-api.env"), "w") as f:
            f.write("ANTHROPIC_API_KEY=sk-ant-api03-TRIAL-not-a-real-key\n")

    def card(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const c = document.querySelector('#list .card[data-id=\"%s\"]'); if (!c) return 'null';"
            " const f = c.querySelector('.flags'); return JSON.stringify({flags: f.textContent,"
            " tip: 'tip' in f.dataset ? f.dataset.full : null, label: c.getAttribute('aria-label')}); })()" % SID))

    def row(panel):
        return json.loads(panel.window.evaluate_js(
            "(() => { const r = document.querySelector('.prow[data-key=\"work_on_api_credit\"]');"
            " if (!r) return 'null'; const b = r.querySelector('.sw');"
            " return JSON.stringify({label: r.querySelector('.pl').textContent, hint: r.querySelector('.ph').textContent,"
            " checked: b && b.getAttribute('aria-checked'), tip: b && b.dataset.full,"
            " msg: document.getElementById('pmsg').textContent}); })()"))

    def into_view(panel):
        panel.window.evaluate_js("document.querySelector('.prow[data-key=\"work_on_api_credit\"]')"
                                 ".scrollIntoView({block: 'end'})")
        time.sleep(0.4)

    def act(panel, ns):
        time.sleep(args.wait)
        h = ns["own_window"](ns["TITLE"])
        seen["card"] = card(panel)
        shots.capture(h, os.path.join(out, "card.png"))
        # a real-looking pointer movement over the flags: the page's own tooltip after its 400 ms
        panel.window.evaluate_js(
            "(() => { const f = document.querySelector('#list .card[data-id=\"%s\"] .flags'), r = f.getBoundingClientRect();"
            " for (const dx of [2, 6]) f.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, pointerType: 'mouse',"
            " clientX: r.left + r.width / 2 + dx, clientY: r.top + r.height / 2})); })()" % SID)
        time.sleep(1.0)
        seen["tip_shown"] = panel.window.evaluate_js("(document.querySelector('.tip') || {}).textContent || null")
        shots.capture(h, os.path.join(out, "tip.png"))
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        seen["on"] = row(panel)
        into_view(panel)
        shots.capture(h, os.path.join(out, "on.png"))
        panel.window.evaluate_js("document.getElementById('p-work_on_api_credit').click()")
        time.sleep(1.5)
        seen["off"] = row(panel)
        seen["local_after"] = open(ns["LOCAL"], encoding="utf-8").read() if os.path.exists(ns["LOCAL"]) else None
        into_view(panel)
        shots.capture(h, os.path.join(out, "off.png"))
        panel.window.evaluate_js("openPrefs()")  # the gear again: back to the list
        time.sleep(args.wait / 2)
        seen["card_off"] = card(panel)
        shots.capture(h, os.path.join(out, "card-off.png"))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "credit.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
