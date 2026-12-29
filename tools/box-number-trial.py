"""A pasted picture's number on its strip card before the Enter, on a real Claude Code (asked 2026-12-28: the card
should show [Image #N] as soon as Claude Code shows it in the input box, not only once the prompt is sent).

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty, as the voice host does: no
window, nothing focused) in a folder under %TEMP% named claude-plus-test-boxnum-* (the panel never lists it), on the
small model. Three throwaway pictures sit in a throwaway screenshot keeper (agent-panel-shots.py's Shots, its own
state). The panel's own code reads the numbers: the watcher methods (box_records(), box_look(), box_watch(),
boxed_for(), box_sent()) cut out of agent-panel.pyw with the screen reader they use (console_rows(), box_marks()),
on a stand-in panel listing that one session; the paste key's records are written by agent-panel-paste.py's own
Keys.tell() into a throwaway file, and the paste itself is the terminal's: the picture's path in one bracketed paste,
as Windows Terminal hands Claude Code a Ctrl+V of the path. Steps, each recorded with the screen's prompt box and
what the card would say (shot_pastes()):

  one     the paste key pastes picture A: its number on A's card, provisional
  delete  Backspace until A's mark is gone from the box: A's number leaves its card BOX_GONE later
  two     a Send pastes pictures B and C in one text (their paths alone on lines at its end): each its own number,
          in order
  send    a question typed and Enter: the transcript confirms B's and C's numbers (the keeper reads it), the
          provisional ones leave, the cards keep the same numbers
  clear   the paste key pastes A again, then Ctrl+C clears the prompt: the number leaves

  python tools/box-number-trial.py

Not -I: it needs pywinpty and pyte from the user packages. Results: <trial folder>/results.json, also printed; the
trial folder is removed at the end. The throwaway transcript stays under ~/.claude/projects (nothing there is ever
deleted).
"""
import ast
import ctypes
import ctypes.wintypes as wt
import importlib.util
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rt = load("rename_trial", os.path.join(HERE, "rename-trial.py"))
kt = rt.kt
sh = load("shots", os.path.join(ROOT, "agent-panel-shots.py"))
pp = load("paste", os.path.join(ROOT, "agent-panel-paste.py"))


def panel(pasted, shots, sessions, wins):
    """The panel's screen reader block (§ Rename, as rename-console-trial.py cuts it) and its box_* methods on a
    stand-in panel."""
    src = open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8").read()
    a, b = src.index("# ---------- Rename:"), src.index("\ndef session_procs(")
    ns = {"ctypes": ctypes, "wt": wt, "json": json, "os": os, "re": re, "time": time, "threading": threading,
          "console_lock": threading.Lock(), "CLAUDE": os.path.expanduser("~/.claude")}
    exec(compile(src[a:b], "agent-panel.pyw", "exec"), ns)
    tree = ast.parse(src)
    keep = [n for n in tree.body if isinstance(n, ast.Assign) and any(
        getattr(t, "id", "").startswith("BOX_") for t in n.targets)]
    keep += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "shot_pastes"]
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in cls.body if isinstance(m, ast.FunctionDef) and (m.name.startswith("box_") or m.name == "boxed_for")]
    keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns["PASTED_IMAGES"] = pasted
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    p = ns["P"].__new__(ns["P"])
    p.boxed, p.box_jobs, p.box_seen, p.box_lock, p.box_event = {}, [], set(), threading.RLock(), None
    p.shots, p.sessions, p.wins = shots, sessions, wins
    return ns, p


def picture(path, colour):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (900, 600), colour)
    d = ImageDraw.Draw(img)
    for y in range(30, 580, 40):
        d.rectangle((30, y, 30 + (y * 37) % 800, y + 12), fill=(250, 250, 250))
    img.save(path)
    return img


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-boxnum-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = kt.transcript(work, sid)
    log = []
    shots = sh.Shots(state=os.path.join(root, "state", "screenshots.json"), desk=root, shot_dirs=[], on=lambda: True,
                     log=lambda *a: log.append(" ".join(str(x) for x in a)), notes=os.path.join(root, "n.json"),
                     marked=os.path.join(root, "marked"))
    pics = {}
    for i, (k, colour) in enumerate((("A", (20, 90, 200)), ("B", (200, 40, 40)), ("C", (30, 150, 60)))):
        f = os.path.join(root, "shots", "%s.png" % k)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        img = picture(f, colour)
        at = 1798450000.0 + i
        shots.remember(f, at, sh.sig(img), img.size)
        pics[k] = {"path": f, "at": at}
    keys = pp.Keys(pasted_file=os.path.join(root, "paste-images.json"), pasted_event=None)
    sessions = [{"id": sid, "status": "idle", "pid": None, "title": "box trial", "name": None}]
    ns, p = panel(keys.pasted_file, shots, sessions, {})
    looks = []
    read = p.box_read

    def traced(sid):  # every look the watcher takes, with what it read
        m = read(sid)
        looks.append((round(time.time() - t0, 2), m))
        return m
    p.box_read = traced
    t0 = time.time()
    res = {"root": root, "sid": sid, "steps": [], "tell_ms": []}
    h = rt.Host(work, sid)
    h.start()

    def box():
        rows = ns["console_rows"](sessions[0]["pid"])
        return {"rows": [r for r in ns["prompt_rows"](rows) or []] if rows else None, "marks": ns["box_marks"](rows)}

    def cards():
        return {k: ns["shot_pastes"](next((e.get("pastes", []) for e in shots.index if e["at"] == v["at"]), []),
                                     [{"id": sid, "title": "box trial"}], p.boxed_for(v["at"])) for k, v in pics.items()}

    def step(tag, **extra):
        rec = dict({"tag": tag, "t": round(time.time() - t0, 2), "box": box(), "cards": cards()}, **extra)
        res["steps"].append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        return rec

    def run(seconds):  # the watcher's turns and the keeper's, as their threads would run them
        end = time.time() + seconds
        while time.time() < end:
            p.box_turn()
            shots.pastes()
            time.sleep(0.05)

    def key_paste(k):  # the paste key: told at the key, the path pasted, told once the terminal read it
        rec = {"id": "trial-%d" % int(time.time() * 1000), "hwnd": 777, "t": time.time(), "sent": None,
               "done": False, "path": None}
        a = time.perf_counter()
        keys.tell(rec)
        res["tell_ms"].append(round((time.perf_counter() - a) * 1000, 2))
        p.box_turn()  # the event wakes the watcher: the box before
        rec["sent"] = time.time()
        h.proc.write("\x1b[200~" + pics[k]["path"] + "\x1b[201~")
        rec.update(done=True, path=pics[k]["path"])
        keys.tell(rec)

    try:
        if not h.ready():
            print("prompt never drawn:", h.text()[-1500:])
            return
        for _ in range(50):
            pid = rt.claude_pid(h)
            if pid:
                break
            time.sleep(0.2)
        sessions[0]["pid"] = pid
        time.sleep(5)  # a path pasted in a session's first seconds once stayed text (memory/gotchas.md)
        p.wins[pid] = 777
        shots.see([{"id": sid, "path": path, "home": work, "title": "box trial"}])
        shots.pastes()
        step("ready", pid=pid, console_read=box()["rows"] is not None)

        key_paste("A")
        run(3.5)
        step("one: picture A by the paste key")

        for i in range(20):
            if 1 not in (box()["marks"] or []):
                break
            h.proc.write("\x7f")
            time.sleep(0.25)
        res["backspaces"] = i
        step("delete: A's mark taken out, right after")
        run(ns["BOX_GONE"] + 1.5)
        step("delete: BOX_GONE later")

        before = ns["console_rows"](pid)
        text = "Two pictures for you.\n\n%s\n%s" % (pics["B"]["path"], pics["C"]["path"])
        t = time.time()
        h.proc.write("\x1b[200~" + text + "\x1b[201~")
        p.box_sent(sid, before, text, None, t)
        run(3.5)
        step("two: B and C in one Send")

        for ch in " Reply with the single word ok. Do not use tools.":
            h.proc.write(ch)
            time.sleep(0.02)
        time.sleep(0.5)
        h.proc.write("\r")
        run(4)
        step("send: 4 s after Enter")
        kt.wait_reply(path, 1, timeout=180)
        run(2)
        step("send: after the reply")

        key_paste("A")
        run(3.5)
        step("clear: picture A pasted again")
        h.proc.write("\x03")
        time.sleep(0.5)
        step("clear: right after Ctrl+C")
        run(ns["BOX_GONE"] + 1.5)
        step("clear: BOX_GONE later")
        with open(path, encoding="utf-8") as f:
            res["version"] = next((json.loads(l).get("version") for l in f if '"version"' in l), None)
            f.seek(0)
            res["stored"] = [json.loads(l).get("imagePasteIds") for l in f if '"imagePasteIds"' in l]
    finally:
        h.stop()
        res["log"] = log
        res["looks"] = looks
        out = json.dumps(res, ensure_ascii=False, indent=1)
        print(out)
        keep = os.path.join(tempfile.gettempdir(), "claude-plus-test-boxnum-results.json")
        with open(keep, "w", encoding="utf-8") as f:
            f.write(out)
        for _ in range(20):  # Claude Code may hold its folder a moment after it ended
            shutil.rmtree(root, ignore_errors=True)
            if not os.path.exists(root):
                break
            time.sleep(0.5)


if __name__ == "__main__":
    main()
