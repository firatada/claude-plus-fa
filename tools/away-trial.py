"""Trial: closed sessions whose folder is away, in the hidden test instance (tools/instance-shots-trial.py).

Made-up sessions are added to the instance's made-up profile, each with a folder that is not there:
  - on a drive letter this PC does not have, under "My Drive" (Google Drive for desktop not running);
  - on the same absent letter without Drive's folders (a drive not connected);
  - under a OneDrive folder named by the OneDrive variable, set in this process only to a made-up missing path;
  - on C:, the folder simply gone (deleted).
Then the panel is read (which cards are in the main list, their flags) and captured; the Google Drive card gets a
click and a double click through the page's own events (never the real pointer or keyboard) and its message is read
and captured again. Pictures go to OUT: look at them, then delete them. The made-up profile is removed.

  python tools/away-trial.py OUT   (not -I: pywebview is a user package)
"""
import importlib.util
import json
import os
import shutil
import string
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

LETTER = next(c for c in reversed(string.ascii_uppercase[3:]) if not os.path.isdir(c + ":\\"))
SESSIONS = [(str(uuid.UUID(int=11)), LETTER + r":\My Drive\Clients\Example", "contract notes"),
            (str(uuid.UUID(int=12)), LETTER + r":\Work\site", "site build"),
            (str(uuid.UUID(int=13)), r"C:\claude-plus-made-up\Cloud Home\deck", "quarter deck"),
            (str(uuid.UUID(int=14)), r"C:\claude-plus-made-up-gone\old", "old draft")]
GDRIVE_ID = SESSIONS[0][0]

PROBE = """JSON.stringify({main: [...document.querySelectorAll('#list > .card[data-id]')].map(c => ({
  title: c.querySelector('.name').textContent, here: c.classList.contains('here'),
  flags: c.querySelector('.flags').textContent})), link: $('footer').textContent})"""
SAY = "JSON.stringify([...document.querySelectorAll('.say')].map(e => e.textContent))"


def setup(ns):
    os.environ["OneDrive"] = r"C:\claude-plus-made-up\Cloud Home"  # this process only; the folder does not exist
    claude = os.path.join(os.environ["USERPROFILE"], ".claude")
    now = time.time()
    for i, (sid, cwd, title) in enumerate(SESSIONS):
        folder = os.path.join(claude, "projects", "".join(c if c.isalnum() else "-" for c in cwd))
        os.makedirs(folder, exist_ok=True)
        at = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 1800 - i * 600))
        lines = [{"type": "custom-title", "customTitle": title, "sessionId": sid},
                 {"type": "user", "uuid": "u1", "cwd": cwd, "sessionId": sid, "timestamp": at,
                  "message": {"role": "user", "content": "Go on."}}]
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-away-")

    class Args:
        dsf, dock, pyw, wait = None, "right", os.path.join(HERE, "..", "agent-panel.pyw"), 0

    def act(panel, ns):
        time.sleep(6)
        pushed = {s["id"]: {"here": s["here"], "away": s["away"]} for s in panel.state()["sessions"]}
        print("pushed", json.dumps({k: v for k, v in pushed.items() if k in dict((s[0], 1) for s in SESSIONS)},
                                   indent=1), flush=True)
        print("cards", json.dumps(json.loads(panel.window.evaluate_js(PROBE)), indent=1), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "1-list.png"))
        # a single click, then a double click, as the page's own handlers get them
        panel.window.evaluate_js("""(() => { const c = document.querySelector('.card[data-id="%s"]');
          c.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 1}));
          c.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 2}));
          c.dispatchEvent(new MouseEvent('dblclick', {bubbles: true, detail: 2})); })()""" % GDRIVE_ID)
        time.sleep(1.5)
        print("messages", panel.window.evaluate_js(SAY), flush=True)
        print("launched", dict(getattr(panel, "launched", {})), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "2-double-click.png"))

    try:
        ist.run(Args, out, base, act=act, setup=setup)
    finally:
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
