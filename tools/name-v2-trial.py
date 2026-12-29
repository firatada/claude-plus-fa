"""Trial: a picked folder's new session named "<folder> V2" when another card shows the folder's name, in the hidden
test instance (tools/instance-shots-trial.py).

On the instance's made-up profile a closed session titled "alpha" lives in the folder alpha. Then, through the page as
a user does: "+" -> alpha (the card "alpha V2"), "+" -> alpha again (the card "alpha V3"). No Claude Code is started:
the launcher records what open_session() would have been given and answers with a console that stays up. Prints the
cards, the titles each console would have got and new-titles.json, and leaves panel.png in OUT: look at it, then
delete it. The made-up profile and its folders are removed.

  python tools/name-v2-trial.py OUT   (not -I: pywebview is a user package)
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
SID = "0a0b0c0d-2222-4333-8444-555566667777"


class Console:
    """A console that stays up: poll() and wait() as subprocess.Popen."""
    pid = None

    def poll(self):
        return None

    def wait(self, timeout=None):
        time.sleep(timeout or 0)
        raise TimeoutError()


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    args = type("A", (), {"dsf": None, "dock": "right", "wait": 8,
                          "pyw": os.path.join(HERE, "..", "agent-panel.pyw")})()
    base = tempfile.mkdtemp(prefix="claude-plus-test-namev2-")
    alpha = os.path.join(base, "work", "alpha")
    os.makedirs(alpha)
    launched = []

    def setup(ns):
        claude = os.path.join(os.environ["USERPROFILE"], ".claude")
        state = os.path.join(claude, "state", "agent-panel")
        json.dump([{"path": alpha, "at": time.time()}], open(os.path.join(state, "new-folders.json"), "w"))
        d = os.path.join(claude, "projects", ns["slug"](alpha))
        os.makedirs(d)
        with open(os.path.join(d, SID + ".jsonl"), "w", encoding="utf-8") as f:
            for o in ({"type": "custom-title", "customTitle": "alpha", "sessionId": SID},
                      {"type": "user", "cwd": alpha, "sessionId": SID, "timestamp": "2026-12-28T08:00:00.000Z",
                       "message": {"role": "user", "content": "Tidy the alpha notes."}}):
                f.write(json.dumps(o) + "\n")
        ns["is_test_dir"] = lambda cwd: False  # this trial's folders carry the test prefix: listed all the same
        ns["Panel"].watch_shown = lambda self, proc, sid: None  # no window to find: no console was started

        def launch(s, cmd):
            launched.append({"title": s["title"], "new_name": s["new_name"]})
            return Console()
        dflt = list(ns["start_new"].__defaults__)
        dflt[0] = launch
        ns["start_new"].__defaults__ = tuple(dflt)

    def act(panel, ns):
        js = panel.window.evaluate_js
        res = {}

        def rows():
            return json.loads(js("JSON.stringify([...document.querySelectorAll('#list .card[data-id]')].map(c => "
                                 "c.querySelector('.name').textContent))"))

        def wait(cond, t=15):
            end = time.monotonic() + t
            while time.monotonic() < end:
                if cond():
                    return True
                time.sleep(0.1)
            return False
        wait(lambda: panel.scanned and "alpha" in rows())
        time.sleep(1)
        res["before"] = rows()
        for n in (1, 2):
            js("document.getElementById('new').click()")
            time.sleep(0.4)
            if n == 1:
                res["menu"] = json.loads(js("JSON.stringify([...document.querySelectorAll('.pop.newm .item')]"
                                            ".map(b => b.textContent))"))
            js("[...document.querySelectorAll('.pop.newm .item')].find(b => b.textContent === 'alpha').click()")
            wait(lambda: len(rows()) == len(res["before"]) + n, 5)
            time.sleep(1.2)
        res["after"] = rows()
        res["consoles"] = launched
        res["new-titles.json"] = json.load(open(os.path.join(os.environ["USERPROFILE"], ".claude", "state",
                                                             "agent-panel", "new-titles.json"), encoding="utf-8"))
        res["fresh.json titles"] = sorted(f["title"] for f in json.load(open(
            os.path.join(os.environ["USERPROFILE"], ".claude", "state", "agent-panel", "fresh.json"),
            encoding="utf-8")).values())
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "panel.png"))
        print(json.dumps(res, ensure_ascii=False, indent=1), flush=True)

    try:
        ist.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
