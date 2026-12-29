# Trial: the Page Notes buttons in the real panel code, run as the hidden test instance (instance-shots-trial.py: its
# own mutex and event names, a throwaway profile, every window cloaked; nothing of the maintainer's touched). The
# servers' sampler is a made-up one (one server in the open session's folder, C:\Windows), Page Notes' server runs on
# a free port with its real Hub, and only press() is a stand-in: it presses no browser, waits, answers as told and,
# for a press that worked, connects a made-up toolbar to the Hub as the real one would. Then the buttons are pressed
# through the pages as the person would and each state captured: the Servers row at rest, opening, open, closed, no
# bookmark; the Reply window's head at rest, open, no server.
#   python tools/page-notes-shots-trial.py OUT
# OUT gets one PNG per state and notes.json (what the pages and the Hub said in each). Run without -I: pywebview is a
# user-site package.
import argparse, importlib.util, json, os, shutil, socket, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)

ROW = {"key": "k5173", "port": 5173, "name": "shop-web", "folder": "C:\\Windows", "program": "node",
       "since": "since 09:10", "state": "use", "said": "In use", "mins": None, "conns": 1, "keep": "5173 node",
       "kept": False, "wsl": False, "pid": 4173, "close": True, "also": []}


class Fake:
    def __init__(self):
        self.rows = [dict(ROW)]

    def sample(self, *a, **k):
        pass

    def view(self, now=None, kept=(), idle_after=900):
        return {"n": len(self.rows), "err": None, "ready": True, "rows": [dict(r) for r in self.rows],
                "idle_min": idle_after // 60}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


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
    base = tempfile.mkdtemp(prefix="claude-plus-test-pnshots-")
    fake, seen, press = Fake(), {}, {"answer": {"ok": True, "how": "shown"}, "hold": 0, "calls": []}

    def setup(ns):
        ns["load_servers"] = lambda: fake
        ns["Panel"].watch_servers = lambda self: None
        ns["Shade"].set = lambda self, *a, **k: None
        ns["Halo"].follow = lambda self, *a, **k: None

        def start_notes(panel=None):
            s = importlib.util.spec_from_file_location("agent_panel_notes", os.path.join(HERE, "..", "agent-panel-notes.py"))
            mod = importlib.util.module_from_spec(s)
            s.loader.exec_module(mod)
            notes = ns["NOTES"]
            hub = mod.Hub(store=os.path.join(base, "page-notes.json"), on_change=panel.notes_changed,
                          on_send=panel.notes_send)

            def fake_press(site, **kw):  # no browser: the answer as told, and the toolbar a press would load
                press["calls"].append({"site": site, "kw": sorted(kw)})
                time.sleep(press["hold"])
                r = dict(press["answer"])
                if r.get("ok"):
                    def toolbar():
                        time.sleep(0.4)
                        box = hub.connect("t%d" % len(press["calls"]), "http://localhost:%d" % site, None)
                        box.get()  # until a Page Notes button closes it
                        hub.disconnect("t%d" % len(press["calls"]), box)
                    threading.Thread(target=toolbar, daemon=True).start()
                return r
            mod.press = fake_press
            notes["mod"], notes["hub"] = mod, hub
            notes["srv"], notes["why"] = mod.start(port=free_port(), hub=hub)
        ns["start_notes"] = start_notes

    def act(panel, ns):
        js = panel.window.evaluate_js
        rjs = lambda code: panel.reply.evaluate_js(code)
        hp = hr = None
        row = "document.querySelector('#srv .svr[data-k=\"k5173\"]')"
        read = ("JSON.stringify({pn: " + row + " && " + row + ".querySelector('.pn') && {pressed: " + row +
                ".querySelector('.pn').getAttribute('aria-pressed'), busy: " + row + ".querySelector('.pn')"
                ".getAttribute('aria-disabled'), hidden: " + row + ".querySelector('.pn').hidden}, line: " + row +
                " && " + row + ".querySelector('.smsg').textContent, notes: (state.servers.rows[0] || {}).notes})")
        rread = ("JSON.stringify({pn: document.getElementById('pn') && {pressed: document.getElementById('pn')"
                 ".getAttribute('aria-pressed'), tip: document.getElementById('pn').dataset.tip}, say: "
                 "document.getElementById('pnsay').textContent, meta: document.getElementById('meta').textContent})")

        def shot(name, pause=0.6):
            nonlocal hp
            time.sleep(pause)
            hp = hp or ns["own_window"](ns["TITLE"])
            seen[name] = json.loads(js(read))
            seen[name]["hub"] = ns["NOTES"]["hub"].open_ports()
            seen[name]["shot"] = shots.capture(hp, os.path.join(out, name + ".png"))

        def rshot(name, pause=0.6):
            nonlocal hr
            time.sleep(pause)
            hr = hr or ns["own_window"](ns["REPLY_TITLE"])
            seen[name] = json.loads(rjs(rread)) if hr else {"reply": "not shown"}
            if hr:
                seen[name]["shot"] = shots.capture(hr, os.path.join(out, name + ".png"))

        time.sleep(args.wait)
        seen["start"] = {"why": ns["NOTES"]["why"], "srv": bool(ns["NOTES"]["srv"])}
        panel.push(force=True)
        js("document.getElementById('srvlink').click()")
        shot("p1-rest", 1.0)
        press["hold"] = 2
        js(row + ".querySelector('.pn').click()")
        shot("p2-opening", 0.8)
        time.sleep(2.5)
        shot("p3-open", 0.4)
        press["hold"] = 0
        js(row + ".querySelector('.pn').click()")
        shot("p4-closed", 1.2)
        press["answer"] = {"ok": False, "why": "no bookmark"}
        js(row + ".querySelector('.pn').click()")
        shot("p5-no-bookmark", 1.0)
        # the Reply window's head, for the session shown (its folder is the server's)
        panel.events.put("reply-head")
        rshot("r1-rest", 1.0)
        press["answer"] = {"ok": True, "how": "tab"}
        rjs("pnPress(document.getElementById('pn'))")
        time.sleep(1.5)
        panel.events.put("reply-head")
        rshot("r2-open", 1.0)
        seen["r2-open"]["hub"] = ns["NOTES"]["hub"].open_ports()
        rjs("pnPress(document.getElementById('pn'))")  # closes it again
        time.sleep(1.2)
        fake.rows = []
        panel.push(force=True)
        panel.events.put("reply-head")
        time.sleep(1.0)
        rjs("pnPress(document.getElementById('pn'))")
        rshot("r3-no-server", 0.5)
        seen["presses"] = press["calls"]

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        with open(os.path.join(out, "notes.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False, default=str)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
