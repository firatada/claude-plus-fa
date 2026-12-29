# Trial: the selected, active and focused look (the states block, 2026-12-06) in the real windows, at a page scale of 1
# and 1.5. Runs the repo's panel as instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile
# with two earlier exchanges, so the History list has rows), drives the pages with WebView2's DevTools Input events
# (nothing of the maintainer's is clicked, focused or raised) and captures each window after each step:
#   reply: Latest selected and a pin's chip hovered; History rows (the shown one, one hovered) and the folded strip's
#          numbers; a dragged area's box open (focused, quick answers), typed in, left; table rows framed and answered;
#          a paragraph's empty box with its quick answers; Copy with the keyboard's focus ring
#   panel: the search box being typed in, a card with its menu open (target), a card hovered
#   strip: the picture the preview shows (open), another hovered
#   python tools/state-rings-trial.py OUT [--dsf 1.5]
# OUT gets one picture per step and result.json (the computed outline, box-shadow and background of each). Run without
# -I: pywebview is a user-site package. The profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

LOOK = """(sel => JSON.stringify([...document.querySelectorAll(sel)].map(e => { const c = getComputedStyle(e);
  return [e.className, c.outlineStyle + " " + c.outlineWidth + " " + c.outlineOffset, c.boxShadow, c.backgroundColor,
          e.matches(":focus-visible")]; })))(%s)"""


def older(home):
    """Two earlier exchanges ahead of the open session's last one, so History lists three rows."""
    folder = os.path.join(home, ".claude", "projects", "C--Windows")
    path = os.path.join(folder, os.listdir(folder)[0])
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(x) for x in f if x.strip()]
    sid = lines[1]["sessionId"]
    first = time.mktime(time.strptime(lines[1]["timestamp"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    extra = []
    for i, (p, r) in enumerate((("List the open invoices.", "Three are open: 14, 22 and 31."),
                                ("Which one is the oldest?", "Invoice 14, from 3 March."))):
        at = first - 3000 + i * 1200
        ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
        extra += [{"type": "user", "uuid": "ou%d" % i, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at),
                   "message": {"role": "user", "content": p}},
                  {"type": "assistant", "uuid": "oa%d" % i, "cwd": "C:\\Windows", "sessionId": sid, "timestamp": ts(at + 30),
                   "message": {"id": "om%d" % i, "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                               "content": [{"type": "text", "text": r}]}}]
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(o) + "\n" for o in lines[:1] + extra + lines[1:]))
    local = os.path.join(home, ".claude", "claude-plus.local.json")
    with open(local, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["reply_history"] = True
    with open(local, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def act(out, result):
    def go(panel, ns):
        time.sleep(9)
        from System import Func, Object

        def driver(win):
            wv = win.native.browser.webview

            def cdp(method, params):
                task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
                for _ in range(200):
                    if task.IsCompleted:
                        return
                    time.sleep(0.01)

            def mouse(kind, x, y, held=True, button="left"):
                cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": button if held else "none",
                                                 "buttons": (1 if button == "left" else 2) if held and kind != "mouseReleased" else 0,
                                                 "clickCount": 1})
            return cdp, mouse

        def rect(win, sel):
            return json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); if (!e) return 'null';"
                                              " e.scrollIntoView({block: 'nearest'}); const r = e.getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        rw, pw, sw = panel.reply, panel.window, panel.strip
        rcdp, rmouse = driver(rw)

        def mid(sel, win=rw):
            r = rect(win, sel)
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def click(x, y, m=rmouse):
            m("mouseMoved", x, y, held=False)
            m("mousePressed", x, y)
            m("mouseReleased", x, y)
            time.sleep(0.7)

        def hover(x, y, m=rmouse):
            m("mouseMoved", x, y, held=False)
            time.sleep(0.15)  # the tint at once; shot before the 400 ms tooltip covers it

        def drag(a, b):
            x0, y0, x1, y1 = a[0], a[1], b[0], b[1]
            rmouse("mouseMoved", x0, y0, held=False)
            rmouse("mousePressed", x0, y0)
            for k in range(1, 11):
                rmouse("mouseMoved", x0 + (x1 - x0) * k / 10, y0 + (y1 - y0) * k / 10)
            rmouse("mouseReleased", x1, y1)
            time.sleep(0.9)

        def typed(text):
            rcdp("Input.insertText", {"text": text})
            time.sleep(0.8)

        def leave():
            rw.evaluate_js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.6)

        def look(name, win, sel):
            result[name] = json.loads(win.evaluate_js(LOOK % json.dumps(sel)))

        def shot(name, title="REPLY_TITLE"):
            time.sleep(0.1)
            ist.capture(ns["own_window"](ns[title]), os.path.join(out, name + ".png"))

        # the reply pinned: Latest selected, the pin's chip hovered; History's shown row and a hovered one
        click(*mid("#replies .reply .rtop .rpin"))
        hover(*mid("#chips .chip:not(.on) .go"))
        look("chips", rw, "#chips .chip")
        look("rows", rw, "#hist .hx")
        shot("1-chips-latest-pin-hovered")
        hover(*mid("#hist .hx:not(.on)"))
        shot("2-history-row-hovered")
        click(*mid("#histw"))
        hover(*mid("#hist .hx:not(.on)"))
        look("numbers", rw, "#hist .hx")
        shot("3-history-strip-numbers")
        click(*mid("#histw"))
        hover(5, 5)
        # a dragged area over the paragraph and the first item: its box open (focused, quick answers), typed, left
        a = rect(rw, '#replies [data-n="1"]')
        b = rect(rw, '#replies [data-n="2"]')
        drag((a[0] + 20, a[1] + 6), (a[0] + 300, b[1] + b[3] - 4))
        look("areaOpen", rw, "#replies .ans")
        shot("4-area-box-open")
        typed("Yes, fix both.")
        look("areaTyped", rw, "#replies .ans")
        shot("5-area-box-typed")
        leave()
        shot("6-area-box-left")
        # two table rows framed and answered
        r1 = rect(rw, '#replies tr.row[data-key$=".1"]')
        r2 = rect(rw, '#replies tr.row[data-key$=".2"]')
        drag((r1[0] + 10, r1[1] + 6), (r1[0] + 120, r2[1] + r2[3] - 4))
        typed("Check these two.")
        look("rows", rw, "#replies tr[data-rf] > td")
        shot("7-rows-framed-typed")
        leave()
        # a paragraph's empty box with its quick answers (focused)
        last = rect(rw, '#replies [data-n]:last-of-type')
        click(last[0] + 40, last[1] + 8)
        look("quick", rw, "#replies .ans:focus")
        shot("8-paragraph-box-quick")
        leave()
        # Copy with the keyboard's focus ring
        rcdp("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Shift", "code": "ShiftLeft", "windowsVirtualKeyCode": 16})
        rcdp("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Shift", "code": "ShiftLeft", "windowsVirtualKeyCode": 16})
        rw.evaluate_js("document.getElementById('copy').focus()")
        look("copy", rw, "#copy")
        shot("9-copy-focused")
        # the panel: search being typed in, a card with its menu open, a card hovered
        pcdp, pmouse = driver(pw)
        click(*mid("#q", pw), m=pmouse)
        pcdp("Input.insertText", {"text": "inv"})
        time.sleep(0.6)
        look("search", pw, ".search")
        shot("10-panel-search", "TITLE")
        pw.evaluate_js("document.getElementById('q').blur(); document.getElementById('q').value = '';"
                       " document.getElementById('q').dispatchEvent(new Event('input'))")
        time.sleep(0.6)
        pw.evaluate_js("document.querySelector('#list .card').classList.add('target')")
        hover(*mid("#list .card:nth-of-type(2)", pw), m=pmouse)
        look("cards", pw, "#list .card")
        shot("11-panel-card-target-and-hover", "TITLE")
        # the strip: the shown picture, another hovered
        if sw:
            scdp, smouse = driver(sw)
            sw.evaluate_js("document.querySelector('.pic').classList.add('open')")
            hover(*mid(".shot:nth-of-type(2) .pic", sw), m=smouse)
            look("pics", sw, ".pic")
            shot("12-strip-open-and-hover", "SHOTS_TITLE")
    return go


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    args = a.parse_args()
    args.dock, args.pyw, args.wait = "right", os.path.join(HERE, "..", "agent-panel.pyw"), 8
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-rings-")
    result = {}
    try:
        ist.run(args, out, base, act=act(out, result), setup=lambda ns: older(os.environ["USERPROFILE"]))
    finally:
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, ensure_ascii=False)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
