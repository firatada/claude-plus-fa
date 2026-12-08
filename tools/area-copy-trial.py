# Trial: what the clipboard really holds after the Reply window says "Copied". Runs the repo's panel as
# instance-shots-trial.py's hidden test instance (cloaked windows, a made-up profile) with a reply of several
# paragraphs, and drives the reply page with WebView2's DevTools Input events (no OS input: nothing of the
# maintainer's is clicked, focused or raised). Before each case a sentinel text goes on the clipboard; after the drag
# the clipboard is read by a separate process (never by the page) and compared with the blocks dragged over.
# Cases: a drag over one sentence with no box open; the same after a click opened that paragraph's box; a drag in
# another paragraph while one box is open; a drag starting in a paragraph whose box holds text; and (2026-12-08) a
# screenshot taken after the drag, then an answer typed ("Not copied" must show, the picture stays), then the foot's
# Copy (text alone). The foreign picture carries the paste mark, so the running keeper skips it.
#   python tools/area-copy-trial.py OUT [--real]
# The real clipboard is the maintainer's: every format it holds is saved first and put back at the end (the paste
# key's save_clip()/put()). OUT gets result.json and a picture per case. Run without -I: pywebview is a user-site
# package. The profile is deleted at the end.
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ist = load("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
paste = load("paste_keys", os.path.join(ROOT, "agent-panel-paste.py"))
shots = load("shots", os.path.join(ROOT, "agent-panel-shots.py"))

REPLY = ("The import ran once. It read 412 rows from the March sheet. Two of them had no date, so they were skipped.\n\n"
         "The totals now match the bank statement. The difference of 12.40 came from a rounding rule. I changed it "
         "to round each line before the sum.\n\n"
         "Next I can write the April sheet the same way. Shall I go on?")

READER = ("import ctypes,sys\n"
          "u=ctypes.windll.user32;k=ctypes.windll.kernel32\n"
          "k.GlobalLock.restype=ctypes.c_void_p;k.GlobalLock.argtypes=[ctypes.c_void_p];u.GetClipboardData.restype=ctypes.c_void_p\n"
          "u.OpenClipboard(None)\n"
          "h=u.GetClipboardData(13);t=ctypes.wstring_at(k.GlobalLock(h)) if h else None\n"
          "u.CloseClipboard()\n"
          "sys.stdout.buffer.write(repr((u.GetClipboardSequenceNumber(),t)).encode('utf-8'))\n")


def read_clipboard():
    """The clipboard's text and sequence number, read by another process."""
    r = subprocess.run([sys.executable, "-I", "-c", READER], capture_output=True, timeout=20)
    return eval(r.stdout.decode("utf-8"))


def put_text(text):
    if not paste.open_clip(None):
        raise RuntimeError("clipboard busy")
    try:
        paste.user32.EmptyClipboard()
        paste.put(13, (text + "\0").encode("utf-16-le"))
    finally:
        paste.user32.CloseClipboard()


def ours():
    """Whether the clipboard holds what a trial put there: anything else is the user's own copy, made meanwhile."""
    if paste.user32.IsClipboardFormatAvailable(paste.user32.RegisterClipboardFormatW("claude-plus-fa paste")):
        return True
    t = read_clipboard()[1] or ""
    return any(w in t for w in ("SENTINEL-OLDER-COPY", "FOREIGN TEXT", "412 rows", "The totals now match", "Shall I go on"))


def restore(saved):
    if not ours():
        return "kept the user's newer copy"
    if not paste.open_clip(None, wait=2):
        return False
    try:
        paste.user32.EmptyClipboard()
        for f, name, data in saved:
            if f == paste.CF_ENHMETAFILE:
                paste.user32.SetClipboardData(f, data)
            else:
                paste.put(paste.user32.RegisterClipboardFormatW(name) if name else f, data)
    finally:
        paste.user32.CloseClipboard()
    return True


STATE = """JSON.stringify({
  boxes: [...document.querySelectorAll("#replies .ansrow")].map(r => [r.dataset.for, r.firstChild.value]),
  frame: [...document.querySelectorAll(".agroup")].length,
  note: !document.getElementById("areaNote").hidden, say: (document.getElementById("say") || {}).textContent || "",
  hasFocus: document.hasFocus(), active: document.activeElement ? document.activeElement.className : ""})"""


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

        def mouse(kind, x, y, held=True):
            cdp("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if held else "none",
                                             "buttons": 1 if held and kind != "mouseReleased" else 0, "clickCount": 1})

        def click(x, y):
            mouse("mouseMoved", x, y, held=False)
            mouse("mousePressed", x, y)
            mouse("mouseReleased", x, y)
            time.sleep(0.4)

        def rect(sel):
            return json.loads(win.evaluate_js("(() => { const r = document.querySelector(%s).getBoundingClientRect();"
                                              " return JSON.stringify([r.left, r.top, r.width, r.height]); })()" % json.dumps(sel)))

        def drag(sel, dx=160, count=1):  # along the first line of the block: one sentence
            a = rect(sel)
            x0, y0 = a[0] + 12, a[1] + 8
            mouse("mouseMoved", x0, y0, held=False)
            cdp("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x0, "y": y0, "button": "left", "buttons": 1,
                                             "clickCount": count})
            for k in range(1, 9):
                mouse("mouseMoved", x0 + dx * k / 8, y0)
            mouse("mouseReleased", x0 + dx, y0)
            time.sleep(0.15)
            seen = json.loads(win.evaluate_js(STATE))  # right after the release: is "Copied" up?
            time.sleep(1.5)
            return seen

        def text_of(sel):
            return win.evaluate_js("document.querySelector(%s).textContent" % json.dumps(sel))

        def reset():
            win.evaluate_js("document.activeElement && document.activeElement.blur && document.activeElement.blur();"
                            "document.querySelectorAll('#replies .ansrow').forEach(r => { const t = r.firstChild;"
                            " if (t && t.value) { t.focus(); document.execCommand('selectAll'); document.execCommand('delete'); t.blur(); } })")
            time.sleep(0.4)
            for _ in range(4):  # close every box still open by clicking its paragraph (an empty box closes)
                open_ = json.loads(win.evaluate_js("JSON.stringify([...document.querySelectorAll('#replies .ansrow')].map(r => r.dataset.for))"))
                if not open_:
                    break
                n = open_[0].rsplit("#", 1)[1]
                click(rect('#replies [data-n="%s"]' % n)[0] + 30, rect('#replies [data-n="%s"]' % n)[1] + 8)
            time.sleep(0.3)

        def ctrl_c():  # the user's own Ctrl+C after the drag, as Windows delivers it to WebView2
            for kind in ("rawKeyDown", "keyUp"):
                cdp("Input.dispatchKeyEvent", dict({"type": kind, "modifiers": 2, "key": "c", "code": "KeyC",
                                                    "windowsVirtualKeyCode": 67}, **({"commands": ["copy"]} if kind == "rawKeyDown" else {})))
            time.sleep(1.0)

        def case(name, before, after=None, count=1):
            reset()
            before()
            sentinel = "SENTINEL-OLDER-COPY " + name
            put_text(sentinel)
            s0 = read_clipboard()
            seen = drag('#replies [data-n="1"]' if name != "other-paragraph" else '#replies [data-n="2"]', count=count)
            mid = read_clipboard()
            if after:
                after()
            s1 = read_clipboard()
            block = text_of('#replies [data-n="%s"]' % ("2" if name == "other-paragraph" else "1"))
            results[name] = {"sentinel_seq": s0[0], "after_drag": mid, "after": s1, "copied_note": seen["note"], "state_at_release": seen,
                             "state_after": json.loads(win.evaluate_js(STATE)), "block": block,
                             "holds_block": bool(s1[1]) and s1[1].strip() == block.strip(),
                             "holds_sentinel": s1[1] == sentinel}
            ist.capture(ns["own_window"](ns["REPLY_TITLE"]), os.path.join(out, name + ".png"))

        def open_box():
            a = rect('#replies [data-n="1"]')
            click(a[0] + 30, a[1] + 8)

        def open_box_typed():
            open_box()
            cdp("Input.insertText", {"text": "Agreed"})
            time.sleep(0.8)

        case("no-box", lambda: None)
        case("box-open", open_box)
        case("other-paragraph", open_box)
        case("box-with-text", open_box_typed)
        case("no-box-ctrl-c", lambda: None, ctrl_c)
        case("box-open-ctrl-c", open_box, ctrl_c)
        case("box-open-second-press", lambda: (open_box(), None), None, 2)
        def formats():
            return [n for n in (paste.fmt_name(f) or f for f in range(1, 18) if paste.user32.IsClipboardFormatAvailable(f))] +                 (["PNG"] if paste.user32.IsClipboardFormatAvailable(paste.user32.RegisterClipboardFormatW("PNG")) else [])

        reset()
        png = os.path.join(out, "foreign.png")
        shots.Image.new("RGB", (60, 40), (200, 30, 30)).save(png)
        drag('#replies [data-n="1"]')
        released = formats()
        shots.set_clipboard(shots.image_formats(png))  # the screenshot taken after the drag
        cdp("Input.insertText", {"text": "Uygundur"})
        time.sleep(1.2)
        seen = json.loads(win.evaluate_js("JSON.stringify([document.getElementById('areaNote').hidden,"
                                          " document.getElementById('areaNote').textContent, document.getElementById('say').textContent])"))
        results["screenshot-then-answer"] = {"after_release": released, "after_typing": formats(), "note": seen}
        a = rect("#copy")
        click(a[0] + a[2] / 2, a[1] + a[3] / 2)
        time.sleep(0.8)
        results["foot-copy"] = {"formats": formats(), "clipboard": read_clipboard()[1],
                                "say": win.evaluate_js("document.getElementById('say').textContent")}
        os.remove(png)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-areacopy-")
    saved, lost = paste.save_clip(None)
    if saved is None:
        sys.exit("the clipboard is busy: nothing done")
    results = {"kept_formats": [n or f for f, n, _ in saved], "not_kept": lost}

    class A:
        dsf = None
        dock = "right"
        pyw = os.path.join(ROOT, "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, results), reply=REPLY)
    finally:
        results["restored"] = restore(saved)
        shutil.rmtree(base, ignore_errors=True)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
