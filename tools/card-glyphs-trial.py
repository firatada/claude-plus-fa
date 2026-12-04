"""Trial: the cards' status signs, their time and the working card's breath in the hidden test instance
(tools/instance-shots-trial.py), one made-up session in each state: working, working with background work, working
with background work and an outside agent, waiting on an outside agent, kept alive, asking, everything at once
(working, 12 background runs, Codex, the cache's last warning, on GLM), open, closed with and without a ctx reading,
headless and away. The panel's own state() is wrapped so its sessions are these (nothing real is read or shown);
the real page draws them. Every card animation is paused at its start (rest) and at half its period (mid-breath, the
red pulse at its peak too), and the panel window captured each time to OUT/panel-<dock>-rest.png and
OUT/panel-<dock>-peak.png; the measured places of the signs, the time and the bar are printed. Look at the pictures,
then delete them; the made-up profile is removed.

  python tools/card-glyphs-trial.py OUT [--dock right|top]   (not -I: pywebview is a user package)
"""
import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

PROBE = """JSON.stringify([...document.querySelectorAll('#list .card[data-id]')].map(c => {
  const R = e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
  const shown = e => getComputedStyle(e).display !== 'none';
  return {id: c.dataset.id, card: R(c), title: R(c.querySelector('.name')), age: R(c.querySelector('.age')),
          signs: [...c.querySelector('.st').children].filter(shown).map(e => [e.classList[0], R(e)]),
          bar: shown(c.querySelector('.meta > .bar')) ? R(c.querySelector('.meta > .bar')) : null};
}))"""


def sessions(now):
    ms, mn = int(now * 1000), 60000

    def S(i, title, **o):
        s = {"id": i, "title": title, "folder": "C:\\work\\" + i, "path": "C:\\work\\" + i, "status": None,
             "waiting": False, "ctx": 79, "hidden": False, "turn": None, "bgSince": None, "here": True, "away": None,
             "keep": None, "distro": None, "age": "2h", "headless": False, "cache": None, "via": None,
             "viaOpen": False, "bg": [], "agents": []}
        s.update(o)
        return s
    bg = lambda n: [{"kind": "agent", "what": "Agent %d" % (k + 1), "for": "1 min"} for k in range(n)]
    codex = {"name": "Codex", "since": ms - 5 * mn}
    kept = {"stage": 0, "ends": ms + 48 * mn, "tokens": 120000,
            "kept": {"n": 1, "of": 3, "last": ms - 2 * mn, "ok": True, "left": 2, "missed": False}}
    return [
        S("ask", "asking you", status="busy", waiting=True, age="1 min"),
        S("work", "invoice_check", status="busy", turn=ms - 26000),
        S("workbg", "working + background", status="busy", turn=ms - 64000, bg=bg(2), bgSince=ms - 3 * mn),
        S("workbgox", "working, background, codex", status="busy", turn=ms - 90000, bg=bg(2), agents=[codex],
          bgSince=ms - 3 * mn),
        S("agent", "waiting on codex", status="idle", agents=[codex], bgSince=codex["since"]),
        S("all", "everything at once", status="busy", turn=ms - 26000, bg=bg(12), agents=[codex], bgSince=ms - mn,
          via="GLM", cache={"stage": 2, "ends": ms + 4 * mn, "tokens": 200000, "kept": None}),
        S("kept", "kept alive", status="idle", cache=kept, age="12 min"),
        S("idle", "open, waiting", status="idle", age="5 min"),
        S("closedctx", "closed with context", age="3h"),
        S("closed", "closed, no ctx", ctx=None, age="1d"),
        S("away", "away folder", ctx=None, here=False, away={"flag": "drive E: not connected"}, age="2d"),
        S("headless", "headless run", ctx=None, headless=True, age="1h"),
    ]


def main():
    out = os.path.abspath(sys.argv[1])
    dock = sys.argv[sys.argv.index("--dock") + 1] if "--dock" in sys.argv else "right"
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-glyphs-")

    class Args:
        dsf, pyw, wait = None, os.path.join(HERE, "..", "agent-panel.pyw"), 0
    Args.dock = dock

    def setup(ns):
        ns["MASCOT"] = os.path.join(HERE, "..", "mascot")  # the heroes, as the installed panel has them
        real = ns["Panel"].state

        def state(self):
            o = real(self)
            o["sessions"] = sessions(time.time())
            o["scanned"] = True
            return o
        ns["Panel"].state = state

    def act(panel, ns):
        time.sleep(6)
        panel.push(force=True)
        time.sleep(1.5)
        print(json.dumps(json.loads(panel.window.evaluate_js(PROBE)), indent=0), flush=True)
        for phase, at in (("rest", 0), ("peak", 0.5)):
            # every card animation held at a known moment: its start, or half its own period
            panel.window.evaluate_js("""document.getAnimations().filter(a => a.effect && a.effect.target &&
              a.effect.target.classList && a.effect.target.classList.contains('card')).forEach(a => {
              a.pause(); a.currentTime = %s * a.effect.getTiming().duration; }); true""" % at)
            time.sleep(0.6)
            ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "panel-%s-%s.png" % (dock, phase)))

    try:
        ist.run(Args, out, base, act=act, setup=setup)
    finally:
        import shutil
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
