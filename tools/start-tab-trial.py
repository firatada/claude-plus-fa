# Trial: the tab the panel starts on, and what counts as a card press, in instance-shots-trial.py's hidden test
# instance with card-press-trial.py's made-up terminals (cloaked; the foreground is simulated). "bravo" is working,
# "alpha" is the tab kept from the last run (reply-shown.txt).
#   python tools/start-tab-trial.py OUT [--front bravo|none] [--pyw PATH]     (not -I: pywebview is a user-site package)
# Prints the tab log after the start and after each thing done to charlie's card, with the call path of every
# pick_card().
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("card_press", os.path.join(HERE, "card-press-trial.py"))
cpt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpt)
ist = cpt.ist


def main():
    out = os.path.abspath(sys.argv[1])
    front = sys.argv[sys.argv.index("--front") + 1] if "--front" in sys.argv else "bravo"
    pyw = sys.argv[sys.argv.index("--pyw") + 1] if "--pyw" in sys.argv else os.path.join(HERE, "..", "agent-panel.pyw")
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-start-")
    home = os.path.join(base, "home")
    state = os.path.join(home, ".claude", "state", "agent-panel")
    wins = {}
    threading.Thread(target=cpt.terminals, args=(wins,), daemon=True).start()
    while len(wins) < 3:
        time.sleep(0.01)
    idle = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], creationflags=0x08000000)
            for _ in cpt.NAMES]
    window = {p.pid: wins.get(cpt.WINDOW[n]) for p, n in zip(idle, cpt.NAMES)}
    name_of = {cpt.sid(n): n for n in cpt.NAMES}

    def read():
        try:
            with open(os.path.join(state, "reply-tab.log"), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return []
        for s, n in name_of.items():
            text = text.replace(s, n)
        return [l[20:] for l in text.splitlines()]

    def setup(ns):
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid()))
        for p, n in zip(idle, cpt.NAMES):
            cpt.session(home, n, p.pid)
            if n == "bravo":
                path = os.path.join(home, ".claude", "sessions", "%d.json" % p.pid)
                with open(path) as f:
                    o = json.load(f)
                o["status"] = "busy"
                with open(path, "w") as f:
                    json.dump(o, f)
        with open(os.path.join(state, "reply-shown.txt"), "w") as f:
            f.write(cpt.sid("alpha"))
        ns["user32"] = cpt.Proxy(ns["user32"], wins)
        ns["window_of"] = lambda pid: window.get(pid)
        ns["find_window"] = lambda pid: (window.get(pid), None)
        real_own = ns["own"]
        ns["own"] = lambda h: int(h or 0) not in wins.values() and real_own(h)
        ns["press"] = lambda *keys: None
        ns["Panel"].quote_poll = lambda self, *a: False
        cpt.FG["h"] = wins[cpt.WINDOW[front]] if front != "none" else 0
        real_pick = ns["Panel"].pick_card

        def pick_card(self, s):
            print("pick_card(%s) from: %s" % (name_of.get(s), " <- ".join(
                f.name for f in reversed(traceback.extract_stack()[-5:-1]))), flush=True)
            return real_pick(self, s)
        ns["Panel"].pick_card = pick_card

    def act(panel, ns):
        time.sleep(10)
        print("front=%s, after 10 s: %s" % (front, read()), flush=True)
        card = "const c = document.querySelector('.card[data-id=\"%s\"]');" % cpt.sid("charlie")
        ev = "c.dispatchEvent(new %s('%s', {bubbles: true, button: 0, detail: %d%s}));"
        click = ev % ("MouseEvent", "click", 1, "")
        for label, js in (
                ("a click event with no press", click),
                ("a double-click event with no press", ev % ("MouseEvent", "dblclick", 2, "")),
                ("Ctrl+Enter on the card", ev % ("KeyboardEvent", "keydown", 0, ", key: 'Enter', ctrlKey: true")),
                ("a real press (down, up, click)",
                 ev % ("PointerEvent", "pointerdown", 1, "") + ev % ("PointerEvent", "pointerup", 1, "") + click)):
            before = len(read())
            panel.window.evaluate_js("(() => {%s %s})()" % (card, js))
            time.sleep(3)
            print("%s: %s" % (label, read()[before:]), flush=True)

    class A:
        dsf, dock, wait = 1.0, "right", 8
    A.pyw = pyw
    try:
        os.makedirs(os.path.join(home, ".claude", "projects", "C--Windows"), exist_ok=True)
        ist.run(A, out, base, act=act, setup=setup, keep=("follow_terminal", "watch_clicks"))
    finally:
        for p in idle:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
