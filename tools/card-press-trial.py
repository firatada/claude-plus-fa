# Trial: which tab the Reply window shows, in instance-shots-trial.py's hidden test instance (cloaked windows, a
# made-up profile; follow_terminal() left real).
# The terminals are STATIC windows this trial makes, cloaked; the foreground, "minimised", Ctrl+Tab and the user's
# click or key are simulated (SetForegroundWindow, IsIconic, GetAsyncKeyState and press() are stand-ins), so no
# window or key of the user's is touched; the clipboard watch (quote_poll) is off.
# 1. Nothing but the user moves the tab: with "bravo" shown (its tab pressed), something happens in "alpha" (a task's
#    notification, another session's message, a scheduled prompt, a queued prompt sent late, a retitled terminal, its
#    terminal raised by a program). Each line says whether the tab moved.
# 2. What does move it: the user bringing a terminal forward, a prompt typed in the terminal in front.
# 3. A card's press, with "alpha" shown (its tab drawn and the Reply window visible), for each kind of terminal: behind, in front, minimised, a tab behind in a
#    terminal holding three sessions, one there with no name of its own, one whose window is not found.
# 4. Enter in the terminal in front, then another card pressed before the panel has read that prompt: the card holds.
#   python tools/card-press-trial.py OUT [--pyw PATH]     (not -I: pywebview is a user-site package)
# Prints a line per case and writes OUT/result.json and OUT/reply.png (right after the "already in front" press).
import ctypes
import ctypes.wintypes as wt
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]

# session name -> its terminal; "echo" has a derived name (Field Agents keeps none for it), "lost" has no window
NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "lost"]
WINDOW = {"alpha": "one", "bravo": "two", "charlie": "shared", "delta": "shared", "echo": "shared", "lost": None}
TABS = ["charlie", "echo", "delta"]  # the shared terminal's tabs, in Ctrl+Tab order
FG = {"h": 0}
ACT = {"until": 0.0}  # the user holds the mouse button until then
MINIMISED = set()
SLOW = {"s": 0.0}  # how long a raised terminal takes to be in front (a real one restored from the tray takes a moment)


def sid(name):
    return str(uuid.UUID(int=20 + NAMES.index(name)))


def terminals(ready):
    """The three cloaked windows on one thread with its message loop (a call from another thread sends it messages)."""
    for key, title in (("one", "✳ alpha"), ("two", "✳ bravo"), ("shared", "✳ charlie")):
        h = user32.CreateWindowExW(0, "STATIC", title, 0x00CF0000, 0, 0, 400, 300, None, None, None, None)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 13, ctypes.byref(ctypes.c_int(1)), 4)  # DWMWA_CLOAK
        user32.ShowWindow(h, 4)
        ready[key] = int(h)
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


class Proxy:
    """user32 for the panel: the foreground and "minimised" are the trial's own."""

    def __init__(self, real, wins):
        self._real, self._wins = real, wins

    def __getattr__(self, name):
        if name == "GetForegroundWindow":
            return lambda: FG["h"]
        if name == "GetAsyncKeyState":
            return lambda k: 0x8000 if k == 1 and time.time() < ACT["until"] else 0
        if name == "IsIconic":
            return lambda h: int(h or 0) in MINIMISED
        f = getattr(self._real, name)
        if name == "SetForegroundWindow":
            def front(h):
                time.sleep(SLOW["s"])
                FG["h"] = int(h)
                return 1
            return front
        if name == "ShowWindow":
            def show(h, cmd):
                if int(h or 0) in self._wins.values():
                    (MINIMISED.add if cmd == 6 else MINIMISED.discard)(int(h))
                    return 1
                return f(h, cmd)
            return show
        return f


def session(home, name, pid):
    claude, s = os.path.join(home, ".claude"), sid(name)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 3000))
    lines = [{"type": "user", "uuid": "u1", "cwd": "C:\\Windows", "sessionId": s, "timestamp": ts,
              "message": {"role": "user", "content": "Check it."}},
             {"type": "assistant", "uuid": "a1", "cwd": "C:\\Windows", "sessionId": s, "timestamp": ts,
              "message": {"id": "m-" + name, "role": "assistant", "model": "claude-opus-5-5",
                          "stop_reason": "end_turn",
                          "content": [{"type": "text", "text": "This is the reply of **%s**." % name}]}},
             {"type": "custom-title", "customTitle": name, "sessionId": s}]
    with open(os.path.join(claude, "projects", "C--Windows", s + ".jsonl"), "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(o) + "\n" for o in lines))
    o = {"pid": pid, "sessionId": s, "cwd": "C:\\Windows", "status": "idle", "name": name,
         "startedAt": int(time.time() * 1000)}
    if name == "echo":
        o["nameSource"] = "derived"
    with open(os.path.join(claude, "sessions", "%d.json" % pid), "w") as f:
        json.dump(o, f)


def main():
    out = os.path.abspath(sys.argv[1])
    pyw = sys.argv[sys.argv.index("--pyw") + 1] if "--pyw" in sys.argv else os.path.join(HERE, "..", "agent-panel.pyw")
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-press-")
    home = os.path.join(base, "home")
    wins = {}
    threading.Thread(target=terminals, args=(wins,), daemon=True).start()
    while len(wins) < 3:
        time.sleep(0.01)
    idle = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], creationflags=0x08000000)
            for _ in NAMES]
    window = {p.pid: wins.get(WINDOW[n]) for p, n in zip(idle, NAMES)}
    results, log = [], []

    def setup(ns):
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid()))
        for p, n in zip(idle, NAMES):
            session(home, n, p.pid)
        ns["user32"] = Proxy(ns["user32"], wins)
        ns["window_of"] = lambda pid: window.get(pid)
        ns["find_window"] = lambda pid: (window.get(pid), None)
        real_own = ns["own"]
        ns["own"] = lambda h: int(h or 0) not in wins.values() and real_own(h)

        def press(*keys):
            if keys == (0x11, 0x09):  # Ctrl+Tab in the shared terminal: its next tab's title
                at = TABS.index(titles["shared"])
                title("shared", TABS[(at + 1) % len(TABS)])
        ns["press"] = press
        ns["Panel"].quote_poll = lambda self, *a: False

    titles = {"shared": "charlie"}

    def title(key, name):
        titles[key] = name
        user32.SetWindowTextW(wins[key], "✳ " + name)

    def act(panel, ns):
        time.sleep(7)
        name_of = {sid(n): n for n in NAMES}
        drawn = lambda: name_of.get(panel.reply.evaluate_js("shownSid"))

        def wait(name, most):
            end = time.time() + most
            while time.time() < end:
                if drawn() == name:
                    return True
                time.sleep(0.02)
            return False

        def user(key):
            """The user clicks that terminal."""
            ACT["until"] = time.time() + 0.15
            time.sleep(0.06)
            FG["h"] = wins[key]

        def show(name, front):
            """That terminal in front, then that session's tab pressed."""
            FG["h"] = wins[front]
            time.sleep(2.5)  # the poll loop has seen it, and an earlier click is long past
            panel.events.put("tab:" + sid(name))
            return wait(name, 6)

        def line(name, o, hook=None):
            """A line appended to that session's transcript, and what the UserPromptSubmit hook would be given."""
            o.update(uuid=str(uuid.uuid4()), sessionId=sid(name), cwd="C:\\Windows",
                     timestamp=datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))
            with open(os.path.join(home, ".claude", "projects", "C--Windows", sid(name) + ".jsonl"), "a",
                      encoding="utf-8") as f:
                f.write(json.dumps(o) + "\n")
            if hook:
                subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(pyw)),
                                "prompt-recall.py")], creationflags=0x08000000,
                               input=json.dumps({"session_id": sid(name), "prompt": hook}).encode())

        def message(text, kind="human", source="typed", meta=False):
            o = {"type": "user", "origin": {"kind": kind}, "promptSource": source,
                 "message": {"role": "user", "content": text}}
            if meta:
                o["isMeta"] = True
            return o

        def happens(label, front, does, moves=False):
            title("one", "alpha")
            ready = show("bravo", front)
            t = time.perf_counter()
            does()
            end, ms = time.time() + 7, None
            while time.time() < end:
                if drawn() != "bravo":
                    ms = round((time.perf_counter() - t) * 1000)
                    break
                time.sleep(0.02)
            r = {"case": label, "ready": ready, "tab_moved_after_ms": ms, "shown": drawn(),
                 "ok": ready and (ms is not None) == moves}
            results.append(r)
            print(json.dumps(r), flush=True)

        note = "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>"
        peer = '<cross-session-message from="x">The job is done.</cross-session-message>'
        happens("a background task's notice", "two",
                lambda: line("alpha", message(note, "task-notification", "system"), note))
        happens("another session's message", "two",
                lambda: line("alpha", message(peer, "peer", "system", True), peer))
        happens("a scheduled prompt", "two",
                lambda: line("alpha", {"type": "user", "isMeta": True, "promptSource": "system", "message":
                                       {"role": "user", "content": "Check the job."}}, "Check the job."))
        happens("a queued prompt sent when its turn ends", "two",
                lambda: line("alpha", message("and then this", source="queued"), "and then this"))
        happens("the terminal in front retitled while it works", "one", lambda: title("one", "alpha fixing it"))
        happens("a terminal raised by a program", "two", lambda: FG.update(h=wins["one"]))
        happens("the user clicks another terminal", "two", lambda: user("one"), moves=True)
        happens("a prompt typed in the terminal in front", "one",
                lambda: line("alpha", message("do it"), "do it"), moves=True)

        def press_card(name):
            panel.window.evaluate_js("(c => ['pointerdown', 'pointerup', 'click'].forEach(t => c.dispatchEvent(new PointerEvent(t, {bubbles: true, button: 0, detail: 1}))))(document.querySelector('.card[data-id=\"%s\"]'))" % sid(name))

        def case(label, target, front, minimised=False, tab="charlie"):
            title("shared", tab)
            title("one", "alpha")
            MINIMISED.clear()
            ready = show("alpha", front)
            if minimised:
                MINIMISED.add(wins[WINDOW[target]])
            panel.raised = None
            before = drawn()
            t = time.perf_counter()
            press_card(target)
            ok = wait(target, 6)
            ms = round((time.perf_counter() - t) * 1000)
            if label == "already in front":
                ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, "reply.png"))
            time.sleep(2.6)  # one more live pass: it holds
            # the Reply window itself on screen (cloaked here, still visible to Windows): the poll loop places it
            seen = bool(user32.IsWindowVisible(ns["own_window"](ns["REPLY_TITLE"], visible=False)))
            r = {"case": label, "pressed": target, "ready": ready, "before": before,
                 "shown_after_ms": ms if ok else None, "shown_3s_later": drawn(), "reply_window_visible": seen,
                 "terminal_in_front": FG["h"] == wins.get(WINDOW[target]),
                 "ok": ready and ok and drawn() == target and seen}
            results.append(r)
            print(json.dumps(r), flush=True)

        case("terminal behind", "bravo", "one")
        case("already in front", "bravo", "two")
        case("minimised", "bravo", "one", minimised=True)
        case("shared terminal, another tab showing", "delta", "one")
        case("shared terminal, already in front", "delta", "shared", tab="delta")
        case("shared terminal, a session with no name", "echo", "one")
        case("window not found", "lost", "one")

        def enter_then_card():
            title("one", "alpha")
            MINIMISED.clear()
            ready = show("alpha", "one")
            panel.raised, SLOW["s"] = None, 0.5
            line("alpha", message("do it"))  # Enter in alpha's terminal
            press_card("bravo")  # at once: no live pass has read the prompt yet
            time.sleep(4)
            SLOW["s"] = 0.0
            r = {"case": "Enter, then another card at once", "ready": ready, "shown_4s_later": drawn(),
                 "terminal_in_front": FG["h"] == wins["two"], "ok": ready and drawn() == "bravo"}
            results.append(r)
            print(json.dumps(r), flush=True)

        enter_then_card()
        path = os.path.join(home, ".claude", "state", "agent-panel", "reply-tab.log")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                log.extend(f.read().splitlines())

    class A:
        dsf, dock, wait = 1.0, "right", 8
    A.pyw = pyw
    try:
        os.makedirs(os.path.join(home, ".claude", "projects", "C--Windows"), exist_ok=True)
        ist.run(A, out, base, act=act, setup=setup, keep=("follow_terminal", "watch_clicks"))
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump({"cases": results, "log": log}, f, indent=1)
        print("\n".join(log), flush=True)
    finally:
        for p in idle:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
