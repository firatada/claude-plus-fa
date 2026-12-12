# Trial: Rename's field on a card, and a click that lands outside it before the name is saved. Runs the repo's panel
# (or --pyw another copy, e.g. a release) as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up
# profile with one closed session and one open one made busy, so its Rename is refused and nothing is typed into any
# console), then drives the panel page with WebView2's DevTools Input events (no OS input: nothing of the maintainer's
# is clicked, focused or raised; the page is told it has focus with Emulation.setFocusEmulationEnabled, as a panel the
# user is typing in has). Each scenario opens Rename from the card's menu, types a name, then clicks the hint
# "Enter · Esc", the card, or outside, or the page loses focus and gets it back; then Enter and Esc. Writes each step's
# state (the field, where the focus is, the line under the card, the closed transcript's title lines) to result.json:
#   python tools/rename-click-trial.py OUT [--pyw PATH]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import argparse, ctypes, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

OPEN, CLOSED = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"

STATE = """(() => {
  const a = document.activeElement, f = document.querySelector('.card .rn');
  const say = [...document.querySelectorAll('.say')].map(e => e.textContent.trim()).join(' | ');
  return JSON.stringify({field: f ? f.value : null, card: f ? f.closest('.card').dataset.id.slice(-1) : null,
    bad: !!(f && f.classList.contains('bad')), readonly: !!(f && f.readOnly),
    focus: a === f ? 'field' : a && a.classList && a.classList.contains('card') ? 'card ' + a.dataset.id.slice(-1)
      : a ? a.tagName + '#' + a.id : null,
    editing: typeof editing === 'undefined' ? '?' : !!editing, say,
    title: [...document.querySelectorAll('.card[data-id] .name')].map(e => e.textContent)});
})()"""


def act(out, home, closed_path):
    def run(panel, ns):
        time.sleep(8)
        win = panel.window
        wv = win.native.browser.webview
        from System import Func, Object

        def cdp(method, params):
            task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
            for _ in range(200):
                if task.IsCompleted:
                    return
                time.sleep(0.01)

        def mouse(kind, x, y, held=True, count=1):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": count})

        def click(x, y):
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            time.sleep(1.5)  # past the single click's answer (the double-click time + 50 ms) and a rename's reply

        def key(name, code, vk):
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code, "windowsVirtualKeyCode": vk})
            time.sleep(1.2)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); if (!e) return 'null';"
                                              " const r = e.getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()"
                                              % json.dumps(sel)))

        def mid(sel):
            r = rect(sel)
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def titles():
            try:
                with open(closed_path, encoding="utf-8") as f:
                    return [json.loads(l).get("customTitle") for l in f if '"custom-title"' in l]
            except OSError as e:
                return repr(e)

        def state(label):
            s = json.loads(win.evaluate_js(STATE))
            s["step"] = label
            s["transcript_titles"] = titles()
            h = ctypes.windll.user32.GetForegroundWindow()
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            s["foreground_kept"] = h == fg  # nothing was brought forward
            s["foreground_ours"] = pid.value == os.getpid()  # a window of this test instance in front: never
            log.append(s)
            print(json.dumps(s, ensure_ascii=False), flush=True)

        def rename(sid, name):
            # the card's menu, then its Rename item clicked as the user does
            win.evaluate_js("(() => { const c = document.querySelector('.card[data-id=\"%s\"]'); const r ="
                            " c.getBoundingClientRect(); openMenu(find('%s'), c, r.left + 40, r.top + 20); })()" % (sid, sid))
            time.sleep(0.4)
            x, y = json.loads(win.evaluate_js("(() => { const b = [...document.querySelectorAll('.pop .item')].find(b =>"
                                              " b.textContent === 'Rename'); const r = b.getBoundingClientRect();"
                                              " return JSON.stringify([r.left + r.width / 2, r.top + r.height / 2]); })()"))
            click(x, y)
            cdp("Input.insertText", {"text": name})
            time.sleep(0.3)
            state("typed " + name)

        def esc_out():
            key("Escape", "Escape", 27)
            win.evaluate_js("document.querySelector('.card .rn') && endRename(editing)")
            time.sleep(0.5)

        log = []
        fg = ctypes.windll.user32.GetForegroundWindow()
        cdp("Emulation.setFocusEmulationEnabled", {"enabled": True})
        state("start")

        def card_sel(sid):
            return '.card[data-id="%s"]' % sid

        for sid, tag in ((CLOSED, "closed"), (OPEN, "open busy")):
            # 1 the hint "Enter · Esc"
            rename(sid, "PLUS hint")
            click(*mid(card_sel(sid) + " .rnh"))
            state(tag + ": clicked the hint")
            key("Enter", "Enter", 13)
            state(tag + ": Enter after the hint")
            key("Escape", "Escape", 27)
            state(tag + ": Esc after the hint")
            esc_out()
            # 2 the card itself (its lower line)
            rename(sid, "PLUS card")
            r = rect(card_sel(sid))
            click(r[0] + r[2] - 30, r[1] + r[3] - 10)
            state(tag + ": clicked the card")
            key("Enter", "Enter", 13)
            state(tag + ": Enter after the card")
            key("Escape", "Escape", 27)
            state(tag + ": Esc after the card")
            esc_out()
            # 3 outside: the header
            rename(sid, "PLUS outside")
            click(*mid("#count") if rect("#count") else (10, 10))
            state(tag + ": clicked outside")
            key("Enter", "Enter", 13)
            state(tag + ": Enter after outside")
            key("Escape", "Escape", 27)
            state(tag + ": Esc after outside")
            esc_out()
            # 3b an empty name, then the hint
            rename(sid, "")
            win.evaluate_js("(() => { const f = document.querySelector('.card .rn'); f.value = ''; })()")
            click(*mid(card_sel(sid) + " .rnh"))
            state(tag + ": empty, clicked the hint")
            key("Escape", "Escape", 27)
            state(tag + ": Esc after empty")
            esc_out()
            # 4 Enter in the field first
            rename(sid, "PLUS enter")
            key("Enter", "Enter", 13)
            state(tag + ": Enter in the field")
            key("Escape", "Escape", 27)
            state(tag + ": Esc in the field")
            esc_out()
            # 5 the page loses focus (another window) and gets it back
            rename(sid, "PLUS away")
            cdp("Emulation.setFocusEmulationEnabled", {"enabled": False})
            time.sleep(1.5)
            state(tag + ": page lost focus")
            cdp("Emulation.setFocusEmulationEnabled", {"enabled": True})
            time.sleep(0.5)
            state(tag + ": page back")
            key("Enter", "Enter", 13)
            state(tag + ": Enter after coming back")
            esc_out()
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(log, f, indent=1, ensure_ascii=False)
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-renameclick-")
    home = os.path.join(base, "home")
    closed_path = os.path.join(home, ".claude", "projects", "C--Users", CLOSED + ".jsonl")

    def setup(ns):
        # the open session is made busy: its Rename is refused, so nothing is typed into a console
        p = os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid())
        with open(p) as f:
            d = json.load(f)
        d["status"] = "busy"
        with open(p, "w") as f:
            json.dump(d, f)
        # Enter on a card opens it: never a real console from a trial
        ns["Panel"].open = lambda self, sid, *a, **k: {"t": "(open stubbed)"}

    class A:
        dsf = None
        dock = "right"
        pyw = args.pyw
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, home, closed_path), setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
