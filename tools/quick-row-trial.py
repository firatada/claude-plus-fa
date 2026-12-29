# Trial: the reply window's quick answers, each reply's own Send to Session at its foot, and the folded history
# strip's numbered buttons, in the real window (asked 2026-12-06). Runs the repo's panel as instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile, history-trial.py's 14 made-up exchanges) with the Reply
# window sized to --width, then drives the page with WebView2's DevTools Input events only (no OS input: nothing of
# the maintainer's is clicked, focused or raised): an answer box opened under the latest reply, the list folded to its
# strip, a number's tooltip, a number pressed.
#   python tools/quick-row-trial.py OUT --width W [--tr]
# --tr: the maintainer's Turkish quick answers in the made-up claude-plus.local.json, else the shipped defaults.
# OUT gets result.json and box.png, strip.png, strip-tip.png, strip-exchange.png. Run without -I: pywebview is a
# user-site package. The profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ist = load("instance_shots", "instance-shots-trial.py")
ht = load("history_trial", "history-trial.py")

TR = [{"label": "Uygundur", "text": "Uygundur", "tip": "Approves what the reply proposed."},
      {"label": "Hayır", "text": "Hayır", "tip": "Turns down what the reply proposed."},
      {"label": "Anlamadım, detaylandır", "text": "Anlamadım, daha ayrıntılı ve örnekle anlat.",
       "tip": "Asks Claude to explain again in more detail, with an example."},
      {"label": "Anlamadım, kısa anlat", "text": "Anlamadım, en az ve en sade kelimelerle yeniden anlat.",
       "tip": "Asks Claude to explain again in the fewest, plainest words."}]
STATE = """JSON.stringify((() => {
  const row = document.querySelector("#replies .ansrow"), t = row && row.firstChild, q = row && row.querySelector(".quick");
  const bs = q ? [...q.children].map(b => b.getBoundingClientRect()) : [], tr = t ? t.getBoundingClientRect() : null;
  const rs = [...document.querySelectorAll("#replies .reply")].map(r => {
    const b = r.querySelector(".rfoot .rsend");
    if (!b) return null;  // one reply shown: Send All to Session is its send
    const br = b.getBoundingClientRect(), cs = getComputedStyle(b);
    return {last: r.lastElementChild.classList.contains("rfoot"), height: br.height, bg: cs.backgroundColor};
  });
  return {win: [innerWidth, innerHeight], shut: document.body.classList.contains("histshut"),
    quick: q ? {below: row.classList.contains("qbelow"), labels: [...q.children].map(b => b.textContent),
      rows: new Set(bs.map(b => Math.round(b.top))).size, heights: [...new Set(bs.map(b => Math.round(b.height)))],
      inside: bs.every(b => b.left >= tr.left && b.right <= tr.right + .5 && b.top >= tr.top && b.bottom <= tr.bottom + .5)} : null,
    sends: rs, strip: [...document.querySelectorAll("#hrows .hx")].map(b => [b.querySelector(".hn").textContent,
      Math.round(b.getBoundingClientRect().width), b.classList.contains("on")]),
    replies: [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id),
    tip: (document.querySelector(".tip") || {}).textContent || null};
})())"""


def act(out, home):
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

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def centre(sel):
            r = json.loads(win.evaluate_js("(() => { const e = document.querySelector(%s); e.scrollIntoView({block: 'nearest'});"
                                           " const r = e.getBoundingClientRect();"
                                           " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))
            return r[0] + r[2] / 2, r[1] + r[3] / 2

        def click(sel, away=True):
            x, y = centre(sel)
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            if away:
                mouse("mouseMoved", 2, 2, held=False)  # off the control, so no tooltip stands in the picture
            time.sleep(0.6)

        def state():
            return json.loads(win.evaluate_js(STATE))

        def shot(name):
            time.sleep(0.4)
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        r = {}
        if win.evaluate_js("document.body.classList.contains('histshut')"):
            click("#histw")  # the list open, as the maintainer keeps it
        click("#replies .reply .para:nth-of-type(2)")
        r["box"] = state()
        shot("box")
        win.evaluate_js("document.activeElement && document.activeElement.blur()")
        click("#histw")
        r["strip"] = state()
        shot("strip")
        x, y = centre("#hrows .hx:nth-child(3)")
        mouse("mouseMoved", x - 3, y, held=False)
        mouse("mouseMoved", x, y, held=False)
        time.sleep(0.8)
        r["strip_tip"] = state()
        shot("strip-tip")
        click("#hrows .hx:nth-child(3)")
        r["strip_exchange"] = state()
        shot("strip-exchange")
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--width", type=int, default=820)
    a.add_argument("--tr", action="store_true")
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-quick-")
    home = os.path.join(base, "home")
    made = ht.setup_for(home)

    def setup(ns):
        made(ns)
        path = os.path.join(home, ".claude", "claude-plus.local.json")
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        v["reply_width"] = args.width
        if args.tr:
            v["quick_answers"] = TR
        with open(path, "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False)

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, home), setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
