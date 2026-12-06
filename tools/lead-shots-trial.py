# Trial: Opus lead and the commands that come with claude-plus, in the hidden test instance (instance-shots-trial.py:
# its own mutex and event names, a throwaway profile in %TEMP%, every window cloaked, nothing of the maintainer's
# touched). The profile's open session and its closed one get a made-up Opus lead mark; the open one's transcript gets
# made-up Opus turns after the mark, a subagent of Sonnet turns, and a claude -p run's transcript named on the mark.
# Captured: the cards with the tag and the section with the model lines alone (lead.png), the tag's tooltip
# (tag-tip.png), the section with the spending lines over the model lines once work on API credit is on too
# (both.png), and the Settings view's first section (settings.png).
#   python tools/lead-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets the pictures and lead.json (what was checked). Run without -I: pywebview is a user-site package. The
# profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)
SID, CLOSED, KID = str(uuid.UUID(int=1)), str(uuid.UUID(int=2)), str(uuid.UUID(int=77))


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


def turns(f, n, model, t0, tokens, prefix):
    for i in range(n):  # two lines per turn, as Claude Code writes a reply with two content blocks
        line = json.dumps({"type": "assistant", "timestamp": iso(t0 + i * 30), "message": {
            "id": "%s%d" % (prefix, i), "model": model, "content": [{"type": "text", "text": "x"}],
            "usage": {"input_tokens": 50, "output_tokens": 400, "cache_read_input_tokens": tokens,
                      "cache_creation_input_tokens": 2000}}})
        f.write(line + "\n" + line + "\n")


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
    base = tempfile.mkdtemp(prefix="claude-plus-test-lead-shots-")
    seen, paths = {}, {}

    def setup(ns):
        home = os.environ["USERPROFILE"]
        assert home.startswith(base), "the throwaway profile"
        now = time.time()
        claude = os.path.join(home, ".claude")
        ctx = os.path.join(claude, "state", "context")
        os.makedirs(ctx, exist_ok=True)
        main_t = next(os.path.join(r, n) for r, _, ns_ in os.walk(os.path.join(claude, "projects"))
                      for n in ns_ if n == SID + ".jsonl")
        size = os.path.getsize(main_t)
        with open(main_t, "a", encoding="utf-8") as f:
            turns(f, 14, "claude-opus-5-5", now - 1500, 90000, "o")
        sub = os.path.join(os.path.dirname(main_t), SID, "subagents")
        os.makedirs(sub, exist_ok=True)
        with open(os.path.join(sub, "agent-a1.jsonl"), "w", encoding="utf-8") as f:
            turns(f, 23, "claude-sonnet-5-5", now - 1400, 60000, "s")
        kid = os.path.join(claude, "projects", "C--Windows-Temp", KID + ".jsonl")
        os.makedirs(os.path.dirname(kid), exist_ok=True)
        with open(kid, "w", encoding="utf-8") as f:
            turns(f, 6, "claude-sonnet-5-5", now - 900, 30000, "k")
        for sid, t in ((SID, main_t), (CLOSED, None)):
            with open(os.path.join(ctx, sid + ".lead.json"), "w") as f:
                json.dump({"at": now - 1800, "transcript": t, "from": size if t else 0,
                           "kids": [KID] if sid == SID else []}, f)
        paths["ctx"] = ctx

    def js(panel, code):
        return json.loads(panel.window.evaluate_js(code))

    def section(panel):
        return js(panel, "(() => { const e = document.getElementById('spend'); return JSON.stringify({hidden: e.hidden,"
                         " text: e.innerText, label: e.getAttribute('aria-label'),"
                         " tips: [...e.querySelectorAll('[data-tip]')].map(x => x.dataset.full)}); })()")

    def cards(panel):
        return js(panel, "JSON.stringify([...document.querySelectorAll('#list .card')].map(c => { const l = c.querySelector('.lead');"
                         " const r = l.getBoundingClientRect(), m = c.querySelector('.meta').getBoundingClientRect();"
                         " return {tag: !l.hidden && l.textContent, tagMid: r.top + r.height / 2, rowMid: m.top + m.height / 2,"
                         " label: c.getAttribute('aria-label')}; }))")

    def act(panel, ns):
        time.sleep(args.wait)
        h = ns["own_window"](ns["TITLE"])
        seen["cards"] = cards(panel)
        seen["lead"] = section(panel)
        shots.capture(h, os.path.join(out, "lead.png"))
        if args.dock == "right":
            panel.window.evaluate_js(
                "(() => { const f = [...document.querySelectorAll('#list .lead')].find(x => !x.hidden), r = f.getBoundingClientRect();"
                " for (const dx of [1, 3]) f.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, pointerType: 'mouse',"
                " clientX: r.left + r.width / 2 + dx, clientY: r.top + r.height / 2})); })()")
            time.sleep(1.0)
            seen["tag_tip"] = panel.window.evaluate_js("(document.querySelector('.tip') || {}).textContent || null")
            shots.capture(h, os.path.join(out, "tag-tip.png"))
        now = time.time()
        with open(os.path.join(paths["ctx"], SID + ".credit.json"), "w") as f:
            json.dump({"limit": "five_hour", "resets_at": now + 3600, "at": now, "since": now - 1200,
                       "cost0": 10.0, "cost": 11.5, "carried": 0}, f)
        with open(os.path.join(os.environ["USERPROFILE"], ".claude", "claude-plus-api.env"), "w") as f:
            f.write("ANTHROPIC_API_KEY=sk-ant-api03-TRIAL-not-a-real-key\n")
        time.sleep(args.wait / 2)
        seen["both"] = section(panel)
        shots.capture(h, os.path.join(out, "both.png"))
        panel.window.evaluate_js("openPrefs()")
        time.sleep(1.5)
        seen["settings"] = js(panel, "(() => { const s = document.getElementById('pcmds'); return JSON.stringify({hidden: s.hidden,"
                                     " text: s.innerText, first: document.querySelector('#prefs h3').textContent,"
                                     " controls: s.querySelectorAll('button, input').length,"
                                     " headLeft: s.querySelector('h3').getBoundingClientRect().left,"
                                     " nameLeft: (() => { const r = document.createRange(); r.selectNodeContents(s.querySelector('.pl'));"
                                     " return r.getBoundingClientRect().left; })()}); })()")
        shots.capture(h, os.path.join(out, "settings.png"))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "lead.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
