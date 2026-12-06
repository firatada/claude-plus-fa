# Trial: one block pinned from its own answer box (a list item, a paragraph, a heading, a code block, a table row), in
# the real reply window, across a restart. Runs the repo's panel as instance-shots-trial.py's hidden test instance
# (cloaked windows, a made-up profile) with a reply holding those blocks, and drives the reply page with WebView2's
# DevTools Input events (no OS input: nothing of the maintainer's is clicked, focused or raised). Two runs, each its
# own process, as a restart is:
#   python tools/block-pin-trial.py OUT            a list item's box opened and typed in, its Pin pressed; typing after
#                                                  pinning; a paragraph pinned with an empty box; a heading, the code
#                                                  block and a table row pinned with answers; the item's chip opened;
#                                                  a drag over the table and the last paragraph (pinned) takes its pin
#                                                  into the grown area; the pins and drafts files kept in OUT/kept
#   python tools/block-pin-trial.py OUT --restart  a new instance on those files: the chips, the boxes and their
#                                                  answers are back; the item's and the row's chips open; the heading
#                                                  unpinned by its box's Pin, the item by its chip's x
# OUT gets result.json / result-restart.json and a picture of the reply window after each step. Run without -I:
# pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

REPLY = ("## Release plan for 1.4\n\n"
         "The dates below are fixed unless you move one. Answer each where it stands.\n\n"
         "1. 2026-09-30, the freeze: no new features after this day.\n"
         "2. 2026-10-11, the release: the build goes to every customer.\n"
         "3. 2026-10-20, the review: what went wrong, and what to keep.\n\n"
         "```bash\npython tools/release.py 1.4.0\n```\n\n"
         "| Step | Owner |\n|---|---|\n| Freeze | Platform team |\n| Release notes | Product |\n\n"
         "Shall I put these dates in the calendar?")

STATE = """JSON.stringify({
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.firstChild.value, !!r.querySelector(".apin"), (r.querySelector(".apin") || {classList: {contains: () => false}}).classList.contains("on")]),
  blocks: [...document.querySelectorAll("#replies [data-n]")].map(e => e.dataset.n),
  frames: document.querySelectorAll("#replies .agroup").length,
  chips: [...document.querySelectorAll("#chips .chip")].map(c => [c.className, (c.querySelector(".w") || {}).textContent || "", (c.querySelector(".go") || {dataset: {}}).dataset.tip || "", (c.querySelector(".x") || {dataset: {}}).dataset.tip || ""]),
  pinTips: [...document.querySelectorAll("#replies .apin")].map(b => b.dataset.tip),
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

        def click(x, y):
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            time.sleep(0.6)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); if (!e) return 'null'; e.scrollIntoView({block: 'nearest'});"
                                              " const r = e.getBoundingClientRect(); return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        def mid(sel):
            r = rect(sel)
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def at(sel):  # a block's text, near its left end (not on a link or a box)
            r = rect(sel)
            return r[0] + 40, r[1] + min(8, r[3] / 2)

        def drag(a, b):  # from inside block a down to inside block b
            ra, rb = rect('#replies [data-n="%d"]' % a), rect('#replies [data-n="%d"]' % b)
            x0, y0, x1, y1 = ra[0] + 20, ra[1] + 6, ra[0] + 300, rb[1] + rb[3] - 4
            mouse("mouseMoved", x0, y0, held=False)
            mouse("mousePressed", x0, y0)
            for k in range(1, 11):
                mouse("mouseMoved", x0 + (x1 - x0) * k / 10, y0 + (y1 - y0) * k / 10)
            mouse("mouseReleased", x1, y1)
            time.sleep(0.8)

        def typed(text):
            cdp("Input.insertText", {"text": text})
            time.sleep(0.8)

        def leave():
            win.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.6)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        pin = lambda key: mid('#replies .ansrow[data-for="%s"] .apin' % key)
        r = {}
        if tag == "first":
            click(*at('#replies .para[data-key="m1#3"]'))  # the list item "2. 2026-10-11, ..."
            r["open"] = state()
            shot("1-item-open")
            typed("sdgdhdfh")
            r["typed"] = state()
            shot("2-item-typed")
            click(*pin("m1#3"))
            r["pinned"] = state()
            r["pinsFile"] = read("reply-pins.json")
            shot("3-item-pinned")
            typed(" ve sonra")  # typing after pinning: the pinned answer is the live draft
            leave()
            r["draftAfterPin"] = read("reply-drafts.json")
            click(*at('#replies .para[data-key="m1#1"]'))  # the paragraph: pinned with an empty box
            click(*pin("m1#1"))
            leave()
            r["emptyPinned"] = state()
            shot("4-paragraph-pinned-empty")
            click(*at('#replies .para[data-key="m1#1"]'))  # a click on it again: its pinned box stays (focused)
            leave()
            r["emptyStays"] = state()
            click(*at('#replies .para[data-key="m1#0"]'))  # the heading
            typed("Başlık doğru")
            click(*pin("m1#0"))
            leave()
            click(*mid('#replies .para.code pre'))  # the code block: a press released in place opens its box
            typed("1.4.1 olsun")
            click(*pin("m1#5"))
            leave()
            click(*at('#replies tr.row[data-key="m1#6.2"]'))  # a table row
            typed("Product değil, Docs")
            click(*pin("m1#6.2"))
            leave()
            r["allPinned"] = state()
            r["pinsAll"] = read("reply-pins.json")
            shot("5-all-pinned")
            click(*mid('#chips .chip:nth-child(2) .go'))  # the item's chip
            time.sleep(0.4)
            r["itemView"] = state()
            shot("6-item-chip")
            click(*mid("#chips .chip:first-child .go"))  # Latest
            click(*at('#replies .para[data-key="m1#7"]'))  # the last paragraph, pinned empty, then a drag takes it in
            click(*pin("m1#7"))
            leave()
            drag(6, 7)
            r["merged"] = state()
            r["pinsMerged"] = read("reply-pins.json")
            shot("7-merged")
            leave()
            r["drafts"] = read("reply-drafts.json")
            os.makedirs(kept, exist_ok=True)
            for name in ("reply-pins.json", "reply-drafts.json"):
                shutil.copy(os.path.join(state_dir, name), os.path.join(kept, name))
        else:
            r["start"] = state()
            shot("8-restart")
            click(*mid('#chips .chip:nth-child(2) .go'))  # the item's chip
            time.sleep(0.4)
            r["itemView"] = state()
            shot("9-restart-item-chip")
            row = json.loads(win.evaluate_js("JSON.stringify([...document.querySelectorAll('#chips .chip')].findIndex(c => (c.querySelector('.go').dataset.view || '') === 'm1#6.2'))"))
            click(*mid('#chips .chip:nth-child(%d) .go' % (row + 1)))
            time.sleep(0.4)
            r["rowView"] = state()
            shot("10-restart-row-chip")
            click(*mid("#chips .chip:first-child .go"))  # Latest
            click(*pin("m1#0"))  # the heading unpinned by its box's Pin
            r["headingUnpinned"] = state()
            click(*mid('#chips .chip:nth-child(2) .x'))  # the item unpinned by its chip's x
            time.sleep(0.6)
            r["itemUnpinned"] = state()
            r["pinsAfter"] = read("reply-pins.json")
            r["draftsAfter"] = read("reply-drafts.json")
            shot("11-unpinned")
        with open(os.path.join(out, "result%s.json" % ("" if tag == "first" else "-restart")), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    tag = "restart" if "--restart" in sys.argv else "first"
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-blockpin-")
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
