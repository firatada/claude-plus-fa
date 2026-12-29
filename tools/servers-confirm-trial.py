# Trial: Close on a Servers row in the real panel page (the hidden test instance of instance-shots-trial.py: its own
# mutex and event names, a throwaway profile, every window cloaked, never in front). The page is driven with real mouse
# events through WebView2's own DevTools call (Input.dispatchMouseEvent: the input goes into the page alone, never to
# the screen or the OS pointer). The panel's sampler is a made-up one whose rows change at every sample, and the real
# watch_servers() loop pushes them (every SERVERS_OPEN while the section is open), as on the maintainer's screen. Many
# made-up sessions fill the list, so the section sits at the bottom of the column. Close is pressed on each row in turn;
# what follows is recorded: whether the confirm shows, where, whether it is wholly inside the window, whether it is
# still there after several refreshes, and every closeMenu() with the code path that called it. Then, with a confirm
# open, each window-level event the card menus close on: the window's blur (the foreground still the panel's own),
# a resize, the column scrolling, the rows' box scrolling; then a press elsewhere in the panel, and Esc.
#   python tools/servers-confirm-trial.py OUT [--dock right|top] [--real] [--pyw PATH]
# --real: the real sampler (agent-panel-servers.py) with two throwaway listeners of this trial's own; Yes, Close on
# the last of them, which really ends it. --pyw: another copy of the panel (the code before a change).
# OUT gets open.png, confirm-<n>.png and confirm.json. Run without -I: pywebview is a user-site package.
import argparse, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def row(port, name, program, state, said):
    return {"key": "k%d" % port, "port": port, "name": name, "folder": "C:\\work\\" + name, "program": program,
            "since": "since 09:05", "state": state, "said": said, "mins": 1, "conns": 0, "keep": "%d %s" % (port, program),
            "kept": False, "wsl": False, "pid": 4000 + port % 1000, "close": True, "also": []}


class Fake:
    """Four rows as in the maintainer's picture; the minutes move at every sample, so every sample pushes."""
    def __init__(self):
        self.k = 1
        self.closes = []

    def sample(self, *a, **k):
        self.k += 1

    def view(self, now=None, kept=(), idle_after=900):
        k = self.k
        rows = [row(3000, "shop", "ssh", "seen", "Seen %d min" % k), row(5173, "web/app", "node", "seen", "Seen %d min" % k),
                row(5184, "api/web", "node", "use", "In use"), row(8765, "voice", "pythonw", "used", "Used just now")]
        return {"n": 4, "err": None, "ready": True, "rows": rows, "idle_min": idle_after // 60}

    def close(self, key, exclude=()):
        self.closes.append(key)  # never reached unless Yes, Close is pressed
        return {"t": "Closed.", "err": False, "gone": True}


def listener(folder):
    """A throwaway server of this trial's own: a socket listening on a free port, in a claude-plus-test- folder. It
    is started by a short-lived go-between, so it is no child of the panel (whose own processes are never listed)."""
    code = ("import socket,time; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(8); "
            "open('port.txt','w').write(str(s.getsockname()[1])); time.sleep(600)")
    start = "import subprocess,sys; subprocess.Popen([sys.executable,'-I','-c',%r], creationflags=0x08000208)" % code
    subprocess.run([sys.executable, "-I", "-c", start], cwd=folder, creationflags=0x08000000)
    for _ in range(100):
        try:
            return int(open(os.path.join(folder, "port.txt")).read())
        except (OSError, ValueError):
            time.sleep(0.05)
    raise RuntimeError("the throwaway listener did not start")


def pid_on(port):
    """The pid listening on this port (netstat), to end the throwaway at the end."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        f = line.split()
        if len(f) == 5 and f[1].endswith(":%d" % port) and f[3] == "LISTENING":
            return int(f[4])
    return None


def more_sessions(n=14):
    home = os.environ["USERPROFILE"]
    claude = os.path.join(home, ".claude")
    for i in range(n):
        cwd = "C:\\Windows\\System32" if i % 2 else "C:\\Users"
        folder = os.path.join(claude, "projects", cwd.replace(":", "-").replace("\\", "-"))
        os.makedirs(folder, exist_ok=True)
        sid = str(uuid.UUID(int=100 + i))
        at = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 600 - i * 60))
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "custom-title", "customTitle": "made-up session %d" % i, "sessionId": sid}) + "\n")
            f.write(json.dumps({"type": "user", "uuid": "u", "cwd": cwd, "sessionId": sid, "timestamp": at,
                                "message": {"role": "user", "content": "hello"}}) + "\n")


WATCH = r"""() => { window.__log = []; const cm = window.closeMenu;
  window.closeMenu = function() { if (menu) __log.push([Math.round(performance.now()), new Error().stack.split("\n").slice(2, 7).map(s => s.trim()).join(" < ")]); return cm.apply(this, arguments); };
  addEventListener("blur", e => { if (e.target === window) __log.push([Math.round(performance.now()), "window blur"]); });
  addEventListener("resize", () => __log.push([Math.round(performance.now()), "resize " + innerWidth + "x" + innerHeight]), true);
  document.getElementById("list").addEventListener("scroll", () => __log.push([Math.round(performance.now()), "list scroll"]));
}"""
POP = r"""() => { const m = document.querySelector(".pop"); if (!m) return null; const r = m.getBoundingClientRect();
  return {text: m.innerText.split("\n")[0], l: Math.round(r.left), t: Math.round(r.top), r: Math.round(r.right), b: Math.round(r.bottom),
          inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight,
          onTop: document.elementFromPoint((r.left + r.right) / 2, r.top + 12) && m.contains(document.elementFromPoint((r.left + r.right) / 2, r.top + 12))}; }"""


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--dsf", type=float)
    a.add_argument("--wait", type=float, default=8)
    a.add_argument("--real", action="store_true")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-srvconfirm-")
    fake, seen = Fake(), {}

    mine = []
    if args.real:
        for name in ("claude-plus-test-shop", "claude-plus-test-docs"):
            folder = os.path.join(base, name)
            os.makedirs(folder)
            mine.append(listener(folder))  # its port

    def setup(ns):
        more_sessions()
        if not args.real:
            ns["load_servers"] = lambda: fake
        ns["MASCOT"] = os.path.join(HERE, "..", "mascot")  # the heroes on the cards, as on the maintainer's screen
        ns["load_limits"] = lambda: None  # no size-limits line between the cards and the section
        ns["Halo"].follow = lambda self, *a, **k: None
        ns["Shade"].set = lambda self, *a, **k: None

    def act(panel, ns):
        time.sleep(args.wait)
        win = panel.window
        wv = win.native.browser.webview
        from System import Func, Object

        def cdp(method, params):
            task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
            for _ in range(200):
                if task.IsCompleted:
                    return
                time.sleep(0.01)

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind == "mousePressed" else 0, "clickCount": 1})

        def move(x, y):
            mouse("mouseMoved", x, y, held=False)

        def click(x, y):
            move(x, y)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)

        js = lambda c: json.loads(win.evaluate_js("JSON.stringify((%s)() ?? null)" % c) or "null")
        box = lambda sel: js("() => { const r = document.querySelector(%s).getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; }" % json.dumps(sel))
        h = ns["own_window"](ns["TITLE"])
        js(WATCH)
        seen["focus_before"] = js("() => document.hasFocus()")
        b = box("#srvlink")
        click(b["x"], b["y"])
        time.sleep(1.5)
        seen["open"] = js("() => document.getElementById('srv').classList.contains('open')")
        move(140, 300)
        time.sleep(0.6)
        shots.capture(h, os.path.join(out, "open.png"))
        keys = ("k8765", "k3000")
        if args.real:  # only the rows of this trial's own listeners are ever pressed
            ports = list(mine)
            keys = js("() => [...document.querySelectorAll('#srv .svr')].filter(r => %s.includes(r._r.port)).map(r => r.dataset.k)" % json.dumps(ports))
            seen["rows"] = js("() => [...document.querySelectorAll('#srv .svr')].length")
        for key in keys:
            one = seen[key] = {"pops": []}
            cb = box('#srv .svr[data-k="%s"] .close' % key)
            one["close_at"] = cb
            sx, sy = (140, 200) if args.dock == "right" else (cb["x"] - 300, 22)  # over a card (a tab) first
            for k in range(6):
                move(sx, sy + k * 4)
            for k in range(13):  # then to Close, as a hand moves
                move(sx + (cb["x"] - sx) * k / 12, sy + 20 + (cb["y"] - sy - 20) * k / 12)
            time.sleep(0.6)
            js("() => { __log.length = 0; }")
            t0 = time.time()
            click(cb["x"], cb["y"])
            for t in (0.2, 1, 2, 3.5, 5, 7, 9):
                while time.time() < t0 + t:
                    time.sleep(0.05)
                one["pops"].append([t, js(POP)])
                if t == 1:
                    shots.capture(h, os.path.join(out, "confirm-%d.png" % keys.index(key)))
            one["log"] = js("() => __log.slice()")
            one["samples"] = fake.k
            if args.real and key == keys[-1]:  # Yes, Close on the last throwaway: it really ends
                y = box('.pop [data-a="yes"]')
                click(y["x"], y["y"])
                time.sleep(4)
                one["after_yes"] = js("() => { const r = document.querySelector('#srv .svr[data-k=\"%s\"]'); return r ? r.querySelector('.smsg').textContent : 'row gone'; }" % key)
                one["ended"] = [pid_on(port) is None for port in mine]
            else:
                win.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
                time.sleep(0.5)
        # the events a card menu closes on, each with a confirm open: it must stay (and stay by its row)
        key = keys[0]
        cb = box('#srv .svr[data-k="%s"] .close' % key)
        # the window's blur as Windows gives it (document.hasFocus() false from then on): once with the foreground on
        # one of the panel's own windows (front_own() answering true: kept), once on another program's (the real
        # answer here, as the hidden instance is never in front: closed, as a click elsewhere)
        lose = "() => { document.hasFocus = () => false; dispatchEvent(new Event('blur')); }"
        events = {"blur to an own window": "() => { const f = pywebview.api.front_own; pywebview.api.front_own = () => Promise.resolve(true);"
                                           " document.hasFocus = () => false; dispatchEvent(new Event('blur')); setTimeout(() => { pywebview.api.front_own = f; }, 300); }",
                  "resize": "() => dispatchEvent(new Event('resize'))",
                  "list scroll": "() => document.getElementById('list').dispatchEvent(new Event('scroll'))",
                  "rows scroll": "() => document.querySelector('#srv .sl').dispatchEvent(new Event('scroll'))",
                  "blur to another program": lose}
        click(cb["x"], cb["y"])
        time.sleep(0.4)
        h1 = js(POP)
        click(140, 40)  # a press elsewhere in the panel (the header)
        time.sleep(0.4)
        pressed = {"press elsewhere": [h1 is not None, js(POP)]}
        click(cb["x"], cb["y"])
        time.sleep(0.4)
        h2 = js(POP)
        win.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        time.sleep(0.4)
        pressed["Esc"] = [h2 is not None, js(POP)]
        seen["events"] = pressed
        for name, fire in events.items():
            click(cb["x"], cb["y"])
            time.sleep(0.4)
            js(fire)
            time.sleep(0.8)
            seen["events"][name] = js(POP)
            js("() => { delete document.hasFocus; }")
            if seen["events"][name]:  # Cancel it with Esc for the next case
                win.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
                time.sleep(0.4)

        seen["closes"] = fake.closes

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        for port in mine:  # whatever of this trial's own listeners is still there
            pid = pid_on(port)
            if pid:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        with open(os.path.join(out, "confirm.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
