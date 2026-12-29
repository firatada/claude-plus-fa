"""Trial: the card of a session waiting on an outside agent, in the hidden test instance (tools/instance-shots-trial.py).

The instance's open session is this process (its made-up session file names our pid). A throwaway child is started
under it: a copy of Windows' PING.EXE named codex.exe in the made-up profile, pinging 127.0.0.1, no window. So the
real outside_agents() finds "Codex" under the session through the real process snapshot. Then:

  1. idle session, Codex running: the violet dashes take the dot's place; captured, and again with the tooltip shown;
  2. the session made busy (its session file says so): the dashes sit beside the green arc; captured;
  3. the child ended: the dashes go; captured.

Prints what each step measured (the card's classes, the dot's and the dashes' hidden state, the tooltip text, the
state the panel pushed) and leaves the pictures in OUT: look at them, then delete them. The made-up profile and the
throwaway child are removed.

  python tools/outside-agent-trial.py OUT   (not -I: pywebview is a user package)
"""
import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

PROBE = """JSON.stringify((() => {
  const c = document.querySelector('.card[data-id="00000000-0000-0000-0000-000000000001"]');
  const ox = c.querySelector('.ox'), d = c.querySelector('.dot'), tip = document.querySelector('.tip');
  return {card: c.className, dotHidden: d.hidden, dot: d.className, oxHidden: ox.hidden, oxTip: ox.dataset.full || null,
          oxAnim: getComputedStyle(ox.querySelector('svg')).animationName, age: c.querySelector('.age').textContent,
          tip: tip ? tip.textContent : null, label: c.getAttribute('aria-label')};
})())"""


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-agent-")
    fake = os.path.join(base, "codex.exe")
    shutil.copy(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "PING.EXE"), fake)
    child = {}

    class Args:
        dsf, dock, pyw, wait = 1.0, "right", os.path.join(HERE, "..", "agent-panel.pyw"), 0

    def act(panel, ns):
        def look(name, tip=False):
            time.sleep(4.5)  # two live passes
            if tip:
                panel.window.evaluate_js("tipShow(document.querySelector('.card .ox:not([hidden])'))")
                time.sleep(0.4)
            got = json.loads(panel.window.evaluate_js(PROBE))
            s = next(x for x in panel.state()["sessions"] if x["id"].endswith("1"))
            got["pushed"] = s.get("agents")
            print(name, json.dumps(got, indent=1), flush=True)
            ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, name + ".png"))
            if tip:
                panel.window.evaluate_js("tipHide()")

        child["p"] = subprocess.Popen([fake, "-n", "600", "127.0.0.1"], stdout=subprocess.DEVNULL,
                                      creationflags=0x08000000)  # CREATE_NO_WINDOW
        print("throwaway codex.exe pid", child["p"].pid, "under", os.getpid(), flush=True)
        look("1-idle-codex")
        look("1-idle-codex-tooltip", tip=True)
        child["q"] = subprocess.Popen([fake, "-n", "600", "127.0.0.1"], stdout=subprocess.DEVNULL,
                                      creationflags=0x08000000)  # a second run: "Waiting on Codex, 2 runs"
        look("1-idle-codex-2-runs-tooltip", tip=True)
        child["q"].kill()
        child["q"].wait()
        sf = os.path.join(os.environ["USERPROFILE"], ".claude", "sessions", "%d.json" % os.getpid())
        with open(sf) as f:
            o = json.load(f)
        o.update(status="busy", statusUpdatedAt=int(time.time() * 1000) - 42000)
        with open(sf, "w") as f:
            json.dump(o, f)
        look("2-busy-codex")
        child["p"].kill()
        child["p"].wait()
        o.update(status="idle")
        with open(sf, "w") as f:
            json.dump(o, f)
        look("3-ended")

    try:
        ist.run(Args, out, base, act=act)
    finally:
        for k in ("p", "q"):
            if child.get(k) and child[k].poll() is None:
                child[k].kill()
                child[k].wait()
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
