# Trial: numbered notes in the real preview window, in the hidden test instance (instance-shots-trial.py: its own
# mutex and event names, a throwaway profile, every window cloaked, nothing of the maintainer's touched, no
# clipboard). A made-up picture is handed to the keeper as a capture would be (Shots.remember()) and opened in the
# preview (view_show()); then Add Note is pressed in its page (the real annotate -> view_keys(), the foot and the
# window laid out again), notes are kept through the real view_notes(), the preview closed and opened again (they are
# read back), a number pressed and its field typed in, and the notes file read. The keyboard is never taken:
# view_take_keys() is stood in, so no window of the instance ever comes to the front.
#   python tools/shot-notes-shots-trial.py OUT [--dsf X]
# OUT gets 0-preview.png, 1-add-note.png, 2-notes.png, 3-field.png and notes.json (the window's rectangle and the
# page's state at each step, the notes file). Run without -I: pywebview is a user-site package.
import argparse, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)

PAGE = ("JSON.stringify({foot: document.body.classList.contains('foot'), adding: document.getElementById('addnote')"
        ".getAttribute('aria-pressed'), marks: [...document.querySelectorAll('.mk')].map(e => e.textContent), "
        "say: document.getElementById('fsay').textContent, to: document.querySelector('#to .nm').textContent, "
        "field: !!document.querySelector('.nf'), w: innerWidth, h: innerHeight})")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.pyw = os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-shotnotes-trial-")
    seen = {}

    def act(panel, ns):
        time.sleep(args.wait)
        panel.view_take_keys = lambda: False  # never the foreground, not even of a cloaked window
        from PIL import Image, ImageDraw
        k = panel.shots
        at = time.time()
        path = os.path.join(k.desk, "chrome_Checkout-page_%s.png" % time.strftime("%Y-%m-%d_%H%M", time.localtime(at)))
        img = Image.new("RGB", (1400, 800), (248, 248, 250))
        d = ImageDraw.Draw(img)
        for y in range(40, 780, 28):
            d.rectangle((40, y, 40 + (y * 53) % 1200, y + 9), fill=(205, 208, 215))
        d.rounded_rectangle((100, 120, 380, 190), 14, fill=(27, 77, 245))
        d.rectangle((560, 280, 940, 560), fill=(22, 163, 74))
        img.save(path)
        k.remember(path, at, bytes(64), (1400, 800))
        time.sleep(1.5)

        def step(name, pause=0.6):
            time.sleep(pause)
            r = ns["wt"].RECT()
            ns["user32"].GetWindowRect(panel.view_hwnd, ns["ctypes"].byref(r))
            seen[name] = {"rect": [r.left, r.top, r.right - r.left, r.bottom - r.top],
                          "page": json.loads(panel.view.evaluate_js(PAGE)),
                          "typing": panel.view_typing, "foot": panel.view_foot}
            shots.capture(panel.view_hwnd, os.path.join(out, name + ".png"))

        panel.view_show(at)
        step("0-preview")
        panel.view.evaluate_js("document.getElementById('addnote').click()")
        step("1-add-note", 1.0)
        panel.view_notes(at, [{"x": 240, "y": 155, "w": 0, "h": 0, "text": "Make this button bigger", "at": 1},
                              {"x": 540, "y": 260, "w": 420, "h": 320, "text": "Too much space here", "at": 2},
                              {"x": 1399, "y": 0, "w": 0, "h": 0, "text": "Corner", "at": 3}])
        panel.view_close()
        time.sleep(0.4)
        panel.view_show(at)  # opened again: the notes are read back
        step("2-notes", 1.0)
        panel.view.evaluate_js("document.querySelector('.mk').dispatchEvent(new PointerEvent('pointerdown', "
                               "{button: 0, bubbles: true}))")
        time.sleep(0.4)
        panel.view.evaluate_js("(() => { const t = document.querySelector('.nf textarea'); t.value += ', and darker';"
                               " t.dispatchEvent(new Event('input')); })()")
        step("3-field", 0.8)
        panel.view_close()
        time.sleep(0.5)
        with open(k.notes.path, encoding="utf-8") as f:
            seen["file"] = json.load(f)
        seen["typing after close"] = panel.view_typing

    try:
        shots.run(args, out, base, act=act)
    finally:
        with open(os.path.join(out, "notes.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, indent=1, ensure_ascii=False)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
