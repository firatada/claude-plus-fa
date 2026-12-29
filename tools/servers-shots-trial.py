# Trial: the Servers link and its section in the hidden test instance (instance-shots-trial.py: its own mutex and
# event names, a throwaway profile, every window cloaked, nothing of the maintainer's touched). The panel's sampler is
# replaced by a made-up one (no real port is read or closed): six servers (two idle, one in use, one seen, one kept,
# one inside WSL that cannot be closed), then the states of the section captured one by one: at rest (closed), open,
# the confirm, closing, failed, closed, empty, refused. Then Settings -> Mark a Server Idle After: a value under the
# range refused in its field, one in range saved (the list told at once), the box cleared back to the default. On top
# the Shade's call is recorded instead of drawn (nothing shows on the real screen) and open-over-bg.png puts the page's
# region and lift_paint()'s shadow over a made-up light window, as the screen would.
#   python tools/servers-shots-trial.py OUT [--dock right|top] [--dsf X]
# OUT gets one PNG per state and servers.json (what the page said in each). Run without -I: pywebview is a user-site
# package.
import argparse, importlib.util, json, os, shutil, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def row(port, name, program, state, said, mins=None, conns=0, kept=False, wsl=False, close=True, folder=None):
    return {"key": "k%d" % port, "port": port, "name": name, "folder": folder or "C:\\work\\" + name, "program": program,
            "since": "since 09:%02d" % (port % 60), "state": state, "said": said, "mins": mins, "conns": conns,
            "keep": "%d %s" % (port, program), "kept": kept, "wsl": wsl, "pid": 4000 + port % 1000, "close": close,
            "also": [24678] if port == 5173 else []}


ROWS = [row(5173, "shop-web", "node", "idle", "Idle 42 min", 42),
        row(8000, "api", "python", "idle", "Idle 18 min", 18),
        row(3000, "dashboard", "node", "use", "In use", conns=2),
        row(4321, "docs-site", "node", "seen", "Seen 6 min", 6),
        row(5184, "WSL", "WSL", "seen", "Seen 2 min", 2, wsl=True, close=False, folder="WSL"),
        row(8765, "dictation", "pythonw", "kept", "Kept", kept=True)]


class Fake:
    def __init__(self):
        self.rows, self.err, self.ready = list(ROWS), None, True
        self.answer, self.hold = {"t": "Closed: port 5173 is free.", "err": False, "gone": True}, 0

    def sample(self, *a, **k):
        pass

    def view(self, now=None, kept=(), idle_after=900):
        self.idle_after = idle_after
        return {"n": len(self.rows), "err": self.err, "ready": self.ready, "rows": list(self.rows),
                "idle_min": idle_after // 60}

    def close(self, key, exclude=()):
        time.sleep(self.hold)
        if not self.answer["err"]:
            self.rows = [r for r in self.rows if r["key"] != key]
        return dict(self.answer)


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
    base = tempfile.mkdtemp(prefix="claude-plus-test-servers-")
    fake, seen = Fake(), {}

    shade = []

    def setup(ns):
        ns["load_servers"] = lambda: fake
        ns["Panel"].watch_servers = lambda self: None
        ns["Shade"].set = lambda self, *a, **k: shade.append(a) if self.CLASS == ns["Shade"].CLASS else None
        ns["Halo"].follow = lambda self, *a, **k: None  # no halo on the real screen either

    read = ("JSON.stringify({link: document.getElementById('srvlink').textContent,"
            " expanded: document.getElementById('srvlink').getAttribute('aria-expanded'),"
            " open: document.getElementById('srv').classList.contains('open'),"
            " rows: [...document.querySelectorAll('#srv .svr')].map(r => r.innerText.replace(/\\s+/g, ' ').trim()),"
            " empty: (document.querySelector('#srv .empty') || {}).textContent || null,"
            " pop: (document.querySelector('.pop') || {}).innerText || null,"
            " live: document.getElementById('live').textContent,"
            " cut: [...document.querySelectorAll('#srv .svr .sn, #srv .svr .sm')].filter(e => e.scrollWidth > e.clientWidth).length})")

    def act(panel, ns):
        js = panel.window.evaluate_js
        h = None

        def shot(name, pause=0.6):
            nonlocal h
            time.sleep(pause)
            h = h or ns["own_window"](ns["TITLE"])
            seen[name] = json.loads(js(read))
            seen[name]["shot"] = shots.capture(h, os.path.join(out, name + ".png"))

        time.sleep(args.wait)
        panel.push(force=True)
        shot("rest")
        js("document.getElementById('srvlink').click()")
        shot("open", 1.0)
        if args.dock == "top":
            over_bg(panel, ns, seen["open"]["shot"])
        js("document.querySelector('#srv .svr[data-k=\"k5173\"] .close').click()")
        shot("confirm")
        fake.hold, fake.answer = 3, {"t": "Windows refused to end it: access is denied (it may run as administrator).", "err": True}
        js("document.querySelector('.pop [data-a=\"yes\"]').click()")
        shot("closing", 1.0)
        time.sleep(2.5)
        panel.push(force=True)
        shot("failed")
        fake.hold, fake.answer = 0, {"t": "Closed: port 5173 is free.", "err": False, "gone": True}
        js("document.querySelector('#srv .svr[data-k=\"k5173\"] .close').click()")
        time.sleep(0.4)
        js("document.querySelector('.pop [data-a=\"yes\"]').click()")
        time.sleep(0.5)
        panel.push(force=True)
        shot("closed")
        fake.rows = []
        panel.push(force=True)
        time.sleep(5.5)
        panel.push(force=True)
        shot("empty")
        fake.err = "Windows refused the list of listening ports (error 5)."
        panel.push(force=True)
        shot("refused")
        js("document.getElementById('srvlink').focus(); document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        shot("escaped")
        settings(js, shot, ns, panel)

    row = "document.querySelector('#prows .prow[data-key=\"servers_idle_minutes\"]')"
    read_row = ("JSON.stringify({box: " + row + ".querySelector('.pbox').className, value: " + row +
                ".querySelector('input').value, invalid: " + row + ".querySelector('input').getAttribute('aria-invalid'),"
                " line: " + row + ".querySelector('.pbad').hidden ? null : " + row + ".querySelector('.pbad').textContent,"
                " pmsg: document.getElementById('pmsg').textContent, label: " + row + ".querySelector('.pl').textContent,"
                " hint: " + row + ".querySelector('.ph').textContent})")

    def settings(js, shot, ns, panel):
        def local():
            try:
                with open(ns["LOCAL"], encoding="utf-8") as f:
                    return json.load(f).get("servers_idle_minutes")
            except (OSError, ValueError):
                return None

        def typed(v):
            js(row + ".querySelector('input').focus();" + row + ".querySelector('input').value = '" + v + "';" + row +
               ".querySelector('input').dispatchEvent(new Event('input', {bubbles: true}))")

        js("document.getElementById('gear').click()")
        time.sleep(1.2)
        js(row + ".scrollIntoView({block: 'center'})")
        shot("set-rest")
        seen["set-rest"]["row"] = json.loads(js(read_row))
        typed("3")
        shot("set-refused", 1.4)
        seen["set-refused"]["row"], seen["set-refused"]["local"] = json.loads(js(read_row)), local()
        typed("300")
        shot("set-refused-high", 1.4)
        seen["set-refused-high"]["row"], seen["set-refused-high"]["local"] = json.loads(js(read_row)), local()
        typed("30")
        time.sleep(1.4)
        shot("set-saved", 0.4)
        seen["set-saved"]["row"], seen["set-saved"]["local"] = json.loads(js(read_row)), local()
        seen["set-saved"]["told"] = json.loads(js("JSON.stringify(state.servers.idle_min)"))
        # the × then Enter: an unfocused (cloaked) window gets no blur, and Enter commits as it does for the user
        js(row + ".querySelector('.pclr').click();" + row + ".querySelector('input').dispatchEvent(new KeyboardEvent("
           "'keydown', {key: 'Enter', bubbles: true}))")
        shot("set-reset", 0.8)
        seen["set-reset"]["row"], seen["set-reset"]["local"] = json.loads(js(read_row)), local()
        seen["set-reset"]["told"] = json.loads(js("JSON.stringify(state.servers.idle_min)"))

    def over_bg(panel, ns, rect):
        """The top dock as the screen composes it: a made-up light window under the panel, the Shade's picture as
        recorded (lift_paint() for the call with lifts), then the panel's own pixels inside its region."""
        from PIL import Image, ImageDraw
        page = Image.open(os.path.join(out, "open.png")).convert("RGB")
        w, h = page.size
        bg = Image.new("RGB", (w, h), (255, 255, 255))
        d = ImageDraw.Draw(bg)
        for y in range(80, h, 22):  # lines of a document in a window behind
            d.rectangle((40, y, w - 300, y + 8), fill=(228, 230, 236))
        call = next((c for c in reversed(shade) if c and c[0] and len(c) > 3 and c[3]), None)
        seen["shade_call"] = call
        if call:
            place, holes, s, lifts = call
            sh, bits = ns["lift_paint"](place[2], s, holes, lifts)
            a = Image.frombuffer("RGBA", (place[2], sh), bits, "raw", "RGBA", 0, 1).getchannel("A")
            top = int(round(ns["STRIP"] * s))
            bg.paste(Image.new("RGB", a.size, (0, 0, 0)), (0, top), a)
            mask = Image.new("L", (w, h), 0)
            md = ImageDraw.Draw(mask)
            md.rectangle((0, 0, w, top - 1), fill=255)
            for x, y, rw, rh, r in holes:
                md.rounded_rectangle((x * s, y * s, (x + rw) * s - 1, (y + rh) * s - 1), radius=r * s, fill=255)
            bg.paste(page, (0, 0), mask)
        bg.save(os.path.join(out, "open-over-bg.png"))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "servers.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
