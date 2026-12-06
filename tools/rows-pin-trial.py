# Trial: rows of a table framed as a whole and pinned, in the real reply window, across a restart. Runs the repo's
# panel as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with a reply holding a
# five-row table, and drives the reply page with WebView2's DevTools Input events (no OS input: nothing of the
# maintainer's is clicked, focused or raised). Two runs, each its own process, as a restart is:
#   python tools/rows-pin-trial.py OUT            a drag frames rows 2 to 4, Pin in their box pins them, an answer is
#                                                 typed, the chip is renamed by a double click and opened (the table's
#                                                 header and those rows alone), Latest again, a drag over rows 4 and 5
#                                                 grows the pinned rows; the pins and drafts files are kept in OUT/kept
#   python tools/rows-pin-trial.py OUT --restart  a new instance started on those files: the chip, its name, the rows
#                                                 and the answer are back; the chip's x unpins it
# OUT gets result.json / result-restart.json (each step's page state, the pins and drafts files) and a picture of the
# reply window after each step. Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("The rule review is done. Five rules are still open:\n\n"
         "| # | Rule | Today | Proposed |\n|---|---|---|---|\n"
         "| R7 | Age at maturity over 70 | Decline | Refer to a credit officer |\n"
         "| R9 | Income below the minimum | Decline | Decline, with the RC reason code |\n"
         "| R13 | A value is unknown | Error | Refer, and ask the branch for it |\n"
         "| R18 | Collateral value missing | Approve | Hold until the valuation is in |\n"
         "| R21 | Debt to income over 55 % | Refer | Decline above 60 %, refer between |\n\n"
         "Shall I write the proposed column into the rule sheet?")

STATE = """JSON.stringify({
  rows: [...document.querySelectorAll("#replies tr.row")].map(e => e.dataset.key),
  framed: [...document.querySelectorAll("#replies tr[data-rf]")].map(e => e.dataset.key || (e.querySelector(".area") ? "box" : "own")),
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.firstChild.value]),
  pin: [...document.querySelectorAll("#replies .apin")].map(b => b.classList.contains("on")),
  chips: [...document.querySelectorAll("#chips .chip")].map(c => [c.className, (c.querySelector(".w") || {}).textContent || "", (c.querySelector(".go") || {dataset: {}}).dataset.tip || ""]),
  whole: document.getElementById("whole").hidden, count: document.getElementById("count").textContent})"""


def act(out, home, tag):
    state_dir = os.path.join(home, ".claude", "state", "agent-panel")
    kept = os.path.join(out, "kept")

    def read(name):
        try:
            with open(os.path.join(state_dir, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def run(panel, ns):
        time.sleep(8)
        win = panel.reply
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

        def click(x, y, count=1):
            mouse("mouseMoved", x, y, held=False)
            for k in range(1, count + 1):
                mouse("mousePressed", x, y, count=k)
                mouse("mouseReleased", x, y, count=k)
                time.sleep(0.08)
            time.sleep(0.4)

        def key(name, code, vk):
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code, "windowsVirtualKeyCode": vk})
            time.sleep(0.3)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const r = document.querySelector(%s).getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        def mid(sel):
            r = rect(sel)
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def drag(a, b):  # from inside row a's first cell down to inside row b
            ra, rb = rect('#replies tr.row[data-key="m1#1.%d"]' % a), rect('#replies tr.row[data-key="m1#1.%d"]' % b)
            x0, y0, x1, y1 = ra[0] + 20, ra[1] + 6, ra[0] + 300, rb[1] + rb[3] - 6
            mouse("mouseMoved", x0, y0, held=False)
            mouse("mousePressed", x0, y0)
            for k in range(1, 11):
                mouse("mouseMoved", x0 + (x1 - x0) * k / 10, y0 + (y1 - y0) * k / 10)
            mouse("mouseReleased", x1, y1)
            time.sleep(0.6)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {}
        if tag == "first":
            drag(2, 4)
            r["rows"] = state()
            shot("1-rows")
            click(*mid("#replies .ansrow.area .apin"))
            time.sleep(0.5)
            r["pinned"] = state()
            r["pinsFile"] = read("reply-pins.json")
            shot("2-pinned")
            cdp("Input.insertText", {"text": "R13 yerine R18 önce gelsin; R9 tamam."})
            time.sleep(0.8)
            win.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.5)
            click(*mid("#chips .chip.area .go"), count=2)  # a double click: the name field
            cdp("Input.insertText", {"text": "Open rules"})
            key("Enter", "Enter", 13)
            r["named"] = state()
            shot("3-named")
            click(*mid("#chips .chip.area .go"))
            time.sleep(0.5)
            r["view"] = state()
            shot("4-view")
            click(*mid("#chips .chip:first-child .go"))  # Latest
            time.sleep(0.5)
            drag(4, 5)  # touches the pinned rows: they grow, the pin follows
            r["merged"] = state()
            r["pinsMerged"] = read("reply-pins.json")
            shot("5-merged")
            win.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.8)
            r["drafts"] = read("reply-drafts.json")
            os.makedirs(kept, exist_ok=True)
            for name in ("reply-pins.json", "reply-drafts.json"):
                shutil.copy(os.path.join(state_dir, name), os.path.join(kept, name))
        else:
            r["start"] = state()
            shot("6-restart")
            click(*mid("#chips .chip.area .go"))
            time.sleep(0.5)
            r["view"] = state()
            shot("7-restart-view")
            click(*mid("#chips .chip.area .x"))
            time.sleep(0.8)
            r["unpinned"] = state()
            r["pinsAfter"] = read("reply-pins.json")
            r["draftsAfter"] = read("reply-drafts.json")
            shot("8-unpinned")
        with open(os.path.join(out, "result%s.json" % ("" if tag == "first" else "-restart")), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    tag = "restart" if "--restart" in sys.argv else "first"
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-rowspin-")
    home = os.path.join(base, "home")

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8

    def setup(ns):  # the restart: the files the first run left, in the new profile before the panel is made
        if tag == "restart":
            state_dir = os.path.join(home, ".claude", "state", "agent-panel")
            for name in ("reply-pins.json", "reply-drafts.json"):
                shutil.copy(os.path.join(out, "kept", name), os.path.join(state_dir, name))
    try:
        ist.run(A, out, base, act=act(out, home, tag), reply=REPLY, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
