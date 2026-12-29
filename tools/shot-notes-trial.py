"""Numbered notes on a screenshot, end to end on Claude's side (asked 2026-12-28: "press it for real end to end on
throwaway pictures into a throwaway session, and check that Claude's side received the picture with the marks").

A throwaway picture (a page with a blue button, a green panel and a red badge) gets three notes through the keeper's
own code (Shots.put_notes(), Shots.marked(): the marked copy and the text Send to Session pastes, the very `raw` the
panel's view_send() hands to reply_send()). The marked copy is written into a folder whose name holds a space, so the
path goes quoted, as Windows Terminal quotes one. A throwaway interactive Claude Code session runs hidden in a
pseudo-console (tools/paste-place-trial.py's set-up: a folder under %TEMP% named claude-plus-test-*, never listed by
the panel; no window, nothing focused) and gets that text in ONE bracketed paste, as the paste key types it; then a
question is typed and Enter pressed. Measured: what the prompt box showed, what the transcript stored (text, or an
<image image/png> block), the tools Claude ran (none asked), and its reply naming what is under each number. The
original picture is checked unchanged.

  python tools/shot-notes-trial.py

Not -I: it needs pywinpty and pyte from the user packages. Results: <trial folder>/results.json, also printed.
The throwaway transcript stays under ~/.claude/projects.
"""
import hashlib
import importlib.util
import json
import os
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pt = load("paste_place_trial", os.path.join(HERE, "paste-place-trial.py"))
op = load("one_paste_trial", os.path.join(HERE, "one-paste-trial.py"))
sh = load("shots", os.path.join(os.path.dirname(HERE), "agent-panel-shots.py"))
kt = pt.kt

ASK = (" For each number drawn on the picture, say what is under it or inside its box (shape and colour), then repeat "
       "its note, one line each as '<number>: <what is there> | <note>'. Do not use tools.")


def page(path):
    """A made-up page: a blue button top left, a green panel in the middle, a red badge near the bottom right corner."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1600, 900), (248, 248, 250))
    d = ImageDraw.Draw(img)
    for y in range(40, 880, 30):
        d.rectangle((40, y, 40 + (y * 53) % 1400, y + 10), fill=(205, 208, 215))
    d.rounded_rectangle((120, 140, 420, 220), 16, fill=(27, 77, 245))
    d.rectangle((640, 320, 1060, 620), fill=(22, 163, 74))
    d.ellipse((1440, 760, 1540, 860), fill=(225, 29, 72))
    img.save(path)


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-shotnotes-")
    work = os.path.join(root, "work")
    os.makedirs(os.path.join(work, ".claude"))
    src = os.path.join(root, "Screenshot 2026-12-28 101500.png")
    page(src)
    with open(src, "rb") as f:
        before_hash = hashlib.sha256(f.read()).hexdigest()
    shots = sh.Shots(state=os.path.join(root, "state"), desk=root, shot_dirs=[], on=lambda: True,
                     notes=os.path.join(root, "shot-notes.json"), marked=os.path.join(root, "marked copies"))
    shots.path = lambda at: src
    at = 1798449300.5
    shots.put_notes(at, [{"x": 270, "y": 180, "w": 0, "h": 0, "text": "Make this button bigger", "at": 1},
                         {"x": 620, "y": 300, "w": 460, "h": 340, "text": "Too much space here,\nhalve it", "at": 2},
                         {"x": 1490, "y": 810, "w": 0, "h": 0, "text": "Wrong colour", "at": 3}])
    marked, text = shots.marked(at)
    results = {"root": root, "text": text, "marked": marked, "cases": {}}
    h = kt.Host(work, str(uuid.uuid4()))
    h.start()
    results["sid"] = h.sid
    try:
        if not h.ready():
            print("prompt never drawn:", h.text()[-1500:])
            return
        path = kt.transcript(work, h.sid)
        time.sleep(2)
        after = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 1))
        pt.paste(h, text)  # one paste, as the paste key types Send to Session's text
        pt.typing(h, ASK)
        shown = pt.screen_prompt(h)
        h.proc.write("\r")
        end = time.monotonic() + 300
        while time.monotonic() < end:
            done, tools, reply = op.ended(path, after)
            if done:
                break
            time.sleep(1)
        time.sleep(2)
        done, tools, reply = op.ended(path, after)
        stored = pt.user_lines(path, after)
        results["cases"]["send"] = {"screen": shown, "stored": stored, "tools": tools, "reply": reply, "ended": done}
        with open(path, encoding="utf-8") as f:
            results["version"] = next((json.loads(l).get("version") for l in f if '"version"' in l), None)
    finally:
        h.stop()
        with open(src, "rb") as f:
            results["original unchanged"] = hashlib.sha256(f.read()).hexdigest() == before_hash
        with open(os.path.join(root, "results.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
        print(json.dumps(results, ensure_ascii=True, indent=1))


if __name__ == "__main__":
    main()
