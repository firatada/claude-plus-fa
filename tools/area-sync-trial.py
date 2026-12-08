# Trial: the area's copy when the Reply window is left (asked 2026-12-08). The repo's panel as area-copy-trial.py's
# hidden test instance (cloaked windows, a made-up profile), driven by DevTools Input events: no OS input, nothing of
# the maintainer's is clicked or focused. The window's deactivation is the page's own "blur" event, dispatched.
# Cases: drag, type, leave at once; drag, type, wait, leave; a foreign picture, then a foreign text, put there after
# the drag; a label's place after a press elsewhere and after a redraw. OUT gets result.json and copied.png,
# not-copied.png. The clipboard is saved first and put back at the end ("restored" in result.json).
#   python tools/area-sync-trial.py OUT
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("area_copy_trial", os.path.join(HERE, "area-copy-trial.py"))
act_ = importlib.util.module_from_spec(spec)
spec.loader.exec_module(act_)
ist, paste, shots = act_.ist, act_.paste, act_.shots

LABELS = """JSON.stringify([...document.querySelectorAll("#areaNote:not([hidden]), .cnote")].map(e => {
  const r = e.getBoundingClientRect(), b = e.closest(".ansrow"), x = r.left + r.width / 2, y = r.top + r.height / 2;
  return {text: e.textContent, id: e.id || e.className, inBox: !!b, at: [Math.round(r.left), Math.round(r.top)],
          onScreen: r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth}; }))"""


def act(out, results):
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

        js = win.evaluate_js

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def drag(a, b):
            r = [json.loads(js("JSON.stringify(document.querySelector('#replies [data-n=\"%d\"]').getBoundingClientRect())" % n))
                 for n in (a, b)]
            x0, y0, x1, y1 = r[0]["left"] + 12, r[0]["top"] + 8, r[0]["left"] + 200, r[1]["top"] + 10
            mouse("mouseMoved", x0, y0, held=False)
            mouse("mousePressed", x0, y0)
            for k in range(1, 9):
                mouse("mouseMoved", x0 + (x1 - x0) * k / 8, y0 + (y1 - y0) * k / 8)
            mouse("mouseReleased", x1, y1)
            time.sleep(1.8)

        def leave():
            js("dispatchEvent(new Event('blur'))")

        def labels():
            return json.loads(js(LABELS))

        def clear():
            js("document.querySelectorAll('#replies .ansrow').forEach(r => { r.firstChild.focus();"
               " document.execCommand('selectAll'); document.execCommand('delete'); r.firstChild.blur(); })")
            time.sleep(0.8)

        def case(name, foreign=None, wait=0.0, shot=None):
            clear()
            drag(0, 1)
            if foreign == "picture":
                shots.set_clipboard(shots.image_formats(png))
            elif foreign:
                act_.put_text(foreign)
            cdp("Input.insertText", {"text": "Uygundur, devam et"})
            time.sleep(wait)
            before = act_.read_clipboard()[1]
            leave()
            time.sleep(0.25)
            r = {"before_leaving": before, "after_leaving": act_.read_clipboard()[1], "labels": labels(),
                 "picture_kept": bool(paste.user32.IsClipboardFormatAvailable(8)), "say": js("document.getElementById('say').textContent")}
            if shot:
                ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, shot))
            time.sleep(1.2)
            r["labels_later"] = labels()
            js("document.getElementById('head').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
            r["labels_after_a_press"] = labels()
            js("draw()")
            r["labels_after_a_redraw"] = labels()
            results[name] = r

        png = os.path.join(out, "foreign.png")
        shots.Image.new("RGB", (60, 40), (200, 30, 30)).save(png)
        results["hasFocus"] = js("document.hasFocus()")
        case("type-leave-at-once", shot="copied.png")
        case("type-wait-leave", wait=1.0)
        case("foreign-picture", foreign="picture", wait=1.0, shot="not-copied.png")
        case("foreign-text", foreign="FOREIGN TEXT")
        os.remove(png)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-areasync-")
    saved, lost = paste.save_clip(None)
    if saved is None:
        sys.exit("the clipboard is busy: nothing done")
    results = {"kept_formats": [n or f for f, n, _ in saved], "not_kept": lost}

    class A:
        dsf = 1
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, results), reply=act_.REPLY)
    finally:
        results["restored"] = act_.restore(saved)
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
