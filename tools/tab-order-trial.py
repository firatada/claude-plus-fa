# Trial: the Reply window's tabs dragged into an order that is kept (asked 2026-12-07), in instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile, never the real claude-plus.local.json): six made-up open
# sessions (hidden idle processes give them live pids), the fifth tab dragged to the second place with pointer events
# sent into the page, a session closed and opened again, a new one, then the panel run a second time on that profile.
#   python tools/tab-order-trial.py OUT, then python tools/tab-order-trial.py OUT --again (the restart)
# OUT gets mid.png, drop.png and result.json. Look at them, then delete them.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
NAMES = ["invoice check", "billing export", "dashboard", "photo library", "report layout", "bulk upload", "new one"]
IDS = """JSON.stringify([...document.querySelectorAll("#tabs .tab")].map(t => t.querySelector(".nm").textContent))"""
DRAG = """(() => { const tabs = [...document.querySelectorAll("#tabs .tab")], t = tabs[4], head = document.getElementById("head");
  const mid = el => { const r = el.getBoundingClientRect(); return [(r.left + r.right) / 2, (r.top + r.bottom) / 2]; };
  const ev = (el, type, [x, y], buttons) => el.dispatchEvent(new PointerEvent(type,
    {bubbles: true, cancelable: true, button: 0, buttons, clientX: x, clientY: y, pointerId: 1}));
  const to = mid(tabs[1]);
  if (%s) { ev(t, "pointerdown", mid(t), 1); ev(head, "pointermove", [to[0] + 12, to[1] + 6], 1); window.dropAt = to; }
  else { ev(head, "pointermove", window.dropAt, 1); ev(head, "pointerup", window.dropAt, 0); }
})()"""


def session(home, k, pid):
    claude, sid = os.path.join(home, ".claude"), str(uuid.UUID(int=10 + k))
    at = time.time() - 3000 + k * 60
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at))
    with open(os.path.join(claude, "projects", "C--Windows", sid + ".jsonl"), "w", encoding="utf-8") as f:
        for o in ({"type": "custom-title", "customTitle": NAMES[k], "sessionId": sid},
                  {"type": "user", "uuid": "u1", "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts,
                   "message": {"role": "user", "content": "Check it."}}):
            f.write(json.dumps(o) + "\n")
    status(home, k, pid)


def status(home, k, pid):
    with open(os.path.join(home, ".claude", "sessions", "%d.json" % pid), "w") as f:
        json.dump({"pid": pid, "sessionId": str(uuid.UUID(int=10 + k)), "cwd": "C:\\Windows", "status": "idle",
                   "name": NAMES[k], "startedAt": int(time.time() * 1000)}, f)


def main():
    out, again = os.path.abspath(sys.argv[1]), "--again" in sys.argv
    os.makedirs(out, exist_ok=True)
    result = os.path.join(out, "result.json")
    kept = None
    if again:  # a restart: a fresh instance whose claude-plus.local.json holds the first run's order
        with open(result) as f:
            kept = json.load(f)["savedNew"]
    base = tempfile.mkdtemp(prefix="claude-plus-test-order-")
    home = os.path.join(base, "home")
    idle = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], creationflags=0x08000000)
            for _ in range(7)]
    got = {}

    def setup(ns):
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid()))  # the made-up pair's open one
        if kept:
            path = os.path.join(home, ".claude", "claude-plus.local.json")
            with open(path) as f:
                o = json.load(f)
            o["reply_tab_order"] = kept
            with open(path, "w") as f:
                json.dump(o, f)
        for k in range(6):
            session(home, k, idle[k].pid)
        ns["Panel"].tab_click = lambda self, sid: got.setdefault("clicked", []).append(sid)  # no window is raised

    def act(panel, ns):
        time.sleep(9)
        tabs = lambda: json.loads(panel.reply.evaluate_js(IDS))
        shot = lambda key: ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, key + ".png"))
        local = os.path.join(home, ".claude", "claude-plus.local.json")

        def saved():
            with open(local) as f:
                return json.load(f).get("reply_tab_order")
        got["start"] = tabs()
        if again:
            return
        panel.reply.evaluate_js(DRAG % "true")
        time.sleep(1)
        shot("mid")
        panel.reply.evaluate_js(DRAG % "false")
        time.sleep(2)
        got["dropped"] = tabs()
        shot("drop")
        got["saved"] = saved()
        away = os.path.join(home, ".claude", "sessions", "%d.json" % idle[2].pid)
        k = int(uuid.UUID(got["saved"][2]).int) - 10
        os.remove(os.path.join(home, ".claude", "sessions", "%d.json" % idle[k].pid))
        time.sleep(5)
        got["away"] = tabs()
        status(home, k, idle[k].pid)
        time.sleep(18)
        got["back"] = tabs()
        session(home, 6, idle[6].pid)
        time.sleep(18)
        got["new"] = tabs()
        got["savedNew"] = saved()

    class A:
        dsf, dock, wait = 1.0, "right", 8
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
    try:
        os.makedirs(os.path.join(home, ".claude", "projects", "C--Windows"), exist_ok=True)
        ist.run(A, out, base, act=act, setup=setup)
        if again:
            with open(result) as f:
                got = dict(json.load(f), restarted=got["start"])
        with open(result, "w") as f:
            json.dump(got, f, indent=1)
        print(json.dumps(got), flush=True)
    finally:
        for p in idle:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
