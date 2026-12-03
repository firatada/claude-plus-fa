"""Trial: a new session's card in the hidden test instance (tools/instance-shots-trial.py), and the voice host kept out.

On the instance's made-up profile (the open session made busy, so the new card has a group to beat), with a
2.1.334-style voice host on it: a transcript of the hidden Claude Code from before the record existed (in its own
project folder, a prompt in it, not recorded), and a live one recorded by id whose folder is a junction's target and
whose name is "voice-host-75". Then, through the page as a user does:

  1. "+" -> the first folder (alpha): a real Claude Code started hidden in a pseudo console (pywinpty, no window; the
     instance's launcher is replaced) with the id the panel chose; its session file is copied into the made-up profile
     as it changes, so the instance sees it run. Captured at once (the card starting, marked, on top), once Claude
     Code shows it, with the menu open, the rename field, and renamed.
  2. right-click -> Rename -> a new name -> Enter: the panel types /rename into that Claude Code's prompt.
  3. "+" -> the second folder (beta): a launcher whose console ends at once: the card says it did not start, then
     goes.

Prints what each step measured (state rows, order, classes, the session file's name) and leaves the pictures in OUT:
look at them, then delete them. The made-up profile and the throwaway Claude Code's folder are removed; its
transcript under ~/.claude/projects stays (nothing there is deleted).

  python tools/new-card-trial.py OUT [--pyw PATH]   (not -I: pywebview, pywinpty are user packages)
"""
import argparse
import ctypes
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
import voice_host_load  # noqa: E402

VH = voice_host_load._mod
REAL_ENV = dict(os.environ)  # the real profile, for the throwaway Claude Code (its sign-in); the instance gets the made-up one
REAL_SESSIONS = os.path.join(os.path.expanduser("~"), ".claude", "sessions")
V_OLD, V_LIVE = str(uuid.UUID(int=0xA0)), str(uuid.UUID(int=0xA1))


def log(*a):
    print("%7.2f" % (time.monotonic() - T0), *a, flush=True)


T0 = time.monotonic()


class Console:
    """A console the panel would have started, as the launcher's answer: poll() and wait() as subprocess.Popen."""

    def __init__(self, pty=None, code=None):
        self.pty, self.code = pty, code

    def poll(self):
        if self.pty is None:
            return self.code
        return None if self.pty.isalive() else 0

    def wait(self, timeout=None):
        end = time.monotonic() + (timeout or 0)
        while self.poll() is None:
            if time.monotonic() > end:
                raise TimeoutError()
            time.sleep(0.05)
        return self.poll()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(ROOT, "agent-panel.pyw"))
    args = a.parse_args()
    args.dsf, args.dock, args.wait = None, "right", 8
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-newcard-")
    work = os.path.join(base, "work")
    for f in ("alpha", "beta"):
        os.makedirs(os.path.join(work, f))
    hosts = []

    def setup(ns):
        home = os.environ["USERPROFILE"]
        claude = os.path.join(home, ".claude")
        state = os.path.join(claude, "state", "agent-panel")
        now = time.time()
        # the "+" menu lists alpha, then beta (made by New Folder…, newest first)
        json.dump([{"path": os.path.join(work, "alpha"), "at": now}, {"path": os.path.join(work, "beta"), "at": now - 1}],
                  open(os.path.join(state, "new-folders.json"), "w"))
        # the open session works (its turn began before the new one starts): the working group is above the open one
        sf = os.path.join(claude, "sessions", "%d.json" % os.getpid())
        o = json.load(open(sf))
        o.update(status="busy", statusUpdatedAt=int((now - 300) * 1000))
        json.dump(o, open(sf, "w"))
        # the voice host, as a colleague's PC had it: its folder is the made-up profile's %LOCALAPPDATA%\claude-plus\voice-host
        host_dir = os.path.join(os.environ["LOCALAPPDATA"], "claude-plus", "voice-host")
        moved = r"D:\Profiles\someone\AppData\Local\claude-plus\voice-host"  # a junction's target, as Claude Code writes it
        for folder, sid in ((VH.slug(host_dir), V_OLD), (VH.slug(moved), V_LIVE)):
            d = os.path.join(claude, "projects", folder)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, sid + ".jsonl"), "w", encoding="utf-8") as f:
                for line in ({"type": "user", "cwd": host_dir, "sessionId": sid, "timestamp": "2026-12-02T10:00:00.000Z",
                              "message": {"role": "user", "content": "merhaba bunu yaz"}},
                             {"type": "assistant", "cwd": host_dir, "sessionId": sid, "timestamp": "2026-12-02T10:00:05.000Z",
                              "message": {"role": "assistant", "content": [{"type": "text", "text": "Tamam."}]}}):
                    f.write(json.dumps(line) + "\n")
        json.dump({"pid": os.getpid(), "sessionId": V_LIVE, "cwd": moved, "name": "voice-host-75", "status": "idle",
                   "startedAt": int(now * 1000)}, open(os.path.join(claude, "sessions", "voice.json"), "w"))
        json.dump({"sessions": [{"id": V_LIVE, "at": now, "pid": os.getpid()}], "cwds": [moved]},
                  open(os.path.join(state, "voice-host.json"), "w"))
        # the real voice host module (its adoption at start), but no hidden Claude Code of its own
        vspec = importlib.util.spec_from_file_location("agent_voice_host", ns["VOICE_PY"])
        ns["load_voice"] = lambda: (lambda m: (vspec.loader.exec_module(m), m)[1])(importlib.util.module_from_spec(vspec))
        ns["Panel"].keep_voice = lambda self: None

        # the launcher: a real Claude Code, hidden, for alpha; a console that ends at once for beta
        def launch(s, cmd):
            sid = cmd.split("--session-id ")[1].split()[0]
            log("launch", os.path.basename(s["cwd"]), sid)
            if os.path.basename(s["cwd"]) == "beta":
                return Console(code=1)
            env = {k: v for k, v in REAL_ENV.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
            env["TERM"] = "xterm-256color"
            exe = shutil.which("claude", path=REAL_ENV.get("PATH")) or os.path.join(REAL_ENV["USERPROFILE"], ".local", "bin", "claude.exe")
            h = VH.VoiceHost()
            h.proc = VH.PtyProcess.spawn([exe, "--dangerously-skip-permissions", "--session-id", sid, "--model", "haiku"],
                                         cwd=s["cwd"], env=env, dimensions=(40, 120))
            threading.Thread(target=h._pump, daemon=True).start()
            hosts.append(h)
            threading.Thread(target=mirror, args=(h.proc.pid, os.path.join(claude, "sessions")), daemon=True).start()
            return Console(pty=h.proc)
        d = list(ns["start_new"].__defaults__)
        d[0] = launch
        ns["start_new"].__defaults__ = tuple(d)

    def mirror(pid, to):
        """Claude Code writes its session file into the real profile: copied into the made-up one as it changes."""
        src, dst, last = os.path.join(REAL_SESSIONS, "%d.json" % pid), os.path.join(to, "%d.json" % pid), None
        while True:
            try:
                b = open(src, "rb").read()
                if b != last:
                    open(dst + ".tmp", "wb").write(b)
                    os.replace(dst + ".tmp", dst)
                    last = b
            except OSError:
                if last is not None and not os.path.exists(src):
                    try:
                        os.remove(dst)
                    except OSError:
                        pass
                    return
            time.sleep(0.1)

    def act(panel, ns):
        res = {}
        js = panel.window.evaluate_js

        def rows():
            return json.loads(js("JSON.stringify([...document.querySelectorAll('#list .card[data-id]')].map(c => "
                                 "[c.dataset.id, c.querySelector('.name').textContent, c.className, "
                                 "c.querySelector('.age').textContent, (c.querySelector('.flags')||{}).textContent || '']))"))

        def shot(name):
            ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, name + ".png"))

        def wait(cond, t=20):
            end = time.monotonic() + t
            while time.monotonic() < end:
                if cond():
                    return True
                time.sleep(0.1)
            return False
        wait(lambda: panel.scanned and js("document.querySelectorAll('#list .card[data-id]').length") >= 2)
        time.sleep(1.5)
        ids = [s["id"] for s in panel.state()["sessions"]]
        res["voice host listed"] = [i for i in (V_OLD, V_LIVE) if i in ids]
        res["voice record after start"] = json.load(open(os.path.join(os.environ["USERPROFILE"], ".claude", "state",
                                                                      "agent-panel", "voice-host.json")))
        res["before"] = rows()
        shot("0-before")
        # 1. "+" -> alpha
        js("document.getElementById('new').click()")
        time.sleep(0.4)
        res["menu"] = json.loads(js("JSON.stringify([...document.querySelectorAll('.pop.newm .item')].map(b => b.textContent))"))
        t = time.monotonic()
        js("document.querySelector('.pop.newm .item').click()")
        wait(lambda: len(rows()) == 3, 5)
        res["card after (s)"] = round(time.monotonic() - t, 2)
        res["at once"] = rows()
        shot("1-starting")
        sid = next(iter(panel.fresh))
        wait(lambda: (panel.find(sid) or {}).get("status") == "idle", 30)
        res["running after (s)"] = round(time.monotonic() - t, 2)
        time.sleep(0.5)
        res["running"] = rows()
        shot("2-running")
        time.sleep(max(0, 7.5 - (time.monotonic() - t)))
        res["after the mark"] = rows()
        shot("3-mark-gone")
        # 2. right-click -> Rename -> a name -> Enter
        js("(() => { const c = document.querySelector('#list .card[data-id=\"%s\"]'), r = c.getBoundingClientRect();"
           " c.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, clientX: r.left + 60, clientY: r.top + 20})); })()" % sid)
        time.sleep(0.4)
        res["card menu"] = json.loads(js("JSON.stringify([...document.querySelectorAll('.pop .item')].map(b => b.textContent))"))
        shot("4-menu")
        js("[...document.querySelectorAll('.pop .item')].find(b => b.textContent === 'Rename').click()")
        time.sleep(0.3)
        js("(() => { const f = document.querySelector('.rn'); f.value = 'Invoice Fixes'; "
           "f.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); })()")
        time.sleep(0.2)
        shot("5-renaming")
        t = time.monotonic()
        wait(lambda: js("document.querySelector('.rn') === null"), 25)
        res["renamed after (s)"] = round(time.monotonic() - t, 2)
        time.sleep(0.4)
        res["said"] = js("(document.querySelector('.say') || {}).textContent || ''")
        res["renamed"] = rows()
        pid = (panel.find(sid) or {}).get("pid")
        try:
            res["session file name"] = json.load(open(os.path.join(REAL_SESSIONS, "%d.json" % pid))).get("name")
        except Exception as e:  # noqa: BLE001
            res["session file name"] = repr(e)
        shot("6-renamed")
        # 3. "+" -> beta: a console that ends at once
        js("document.getElementById('new').click()")
        time.sleep(0.4)
        js("[...document.querySelectorAll('.pop.newm .item')].find(b => b.textContent === 'beta').click()")
        time.sleep(4)
        res["failed"] = rows()
        res["failed said"] = js("(document.querySelector('.say') || {}).textContent || ''")
        shot("7-failed")
        wait(lambda: len(rows()) == 3, 12)
        res["after it went"] = rows()
        shot("8-gone")
        print(json.dumps(res, ensure_ascii=False, indent=1), flush=True)

    try:
        ist.run(args, out, base, act=act, setup=setup)
    finally:
        for h in hosts:
            try:
                h.stop()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(1)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
