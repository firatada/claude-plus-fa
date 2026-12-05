"""Measures where an interactive Claude Code (2.1.337 and later) takes its session name and its terminal title from,
and which outside writes a running or a resumed session picks up (agent-panel.pyw § Rename, memory/rename.md).

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty: no window, nothing focused) in a
folder under %TEMP% named claude-plus-test-name-* (the panel never lists it), on the small model. Steps:

  1  fresh start: the session file's name fields and the terminal title (the OSC title the session sets)
  2  after a first reply: the ai-title line, the title, the name
  3  the session file's name rewritten from outside: does the title follow, does the session keep or undo it
  4  custom-title and agent-name appended to the transcript from outside while it runs: does anything follow
  5  /rename typed into its console input (the panel's console_type()): title, name, lines
  6  closed, both lines appended (the panel's append_once(title_lines())), resumed: title and name
  7  a session that never had a name, closed and resumed: the title it shows (ai-title or derived name)

  python tools/name-title-trial.py

Not -I: it needs pywinpty and pyte from the user packages. Results are printed; the trial folder is removed.
The throwaway transcripts stay under ~/.claude/projects (nothing there is ever deleted).
"""
import importlib.util
import json
import os
import shutil
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rename_console_trial", os.path.join(HERE, "rename-console-trial.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
rt, kt, P = rc.rt, rc.kt, rc.P
SESSIONS = kt.SESSIONS


def state(h, path, tag, since=0):
    pid = rt.claude_pid(h)
    sf = None
    if pid:
        try:
            with open(os.path.join(SESSIONS, "%d.json" % pid), encoding="utf-8") as f:
                o = json.load(f)
            sf = {k: o.get(k) for k in ("name", "nameSource", "status", "version")}
        except (OSError, ValueError):
            pass
    new = rt.lines_of(path)[since:]
    rec = {"tag": tag, "terminal_title": h.title(), "session_file": sf,
           "title_lines": [l[:160] for l in new if any(k in l for k in ('"custom-title"', '"agent-name"', '"ai-title"'))],
           "rule": [r for r in h.lines() if r.strip().startswith("─")][-2:]}
    rt.log(json.dumps(rec, ensure_ascii=False))
    return rec


def rewrite_name(pid, name):
    p = os.path.join(SESSIONS, "%d.json" % pid)
    with open(p, encoding="utf-8") as f:
        o = json.load(f)
    o["name"], o["nameSource"], o["nameSince"] = name, "user", int(time.time() * 1000)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(o, f)


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-name-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid, sid2 = str(uuid.uuid4()), str(uuid.uuid4())
    path, path2 = kt.transcript(work, sid), kt.transcript(work, sid2)
    res = {"sid": sid, "steps": []}
    h = rc.Host(work, sid)
    h.start()
    try:
        if not h.ready():
            rt.log("prompt never drawn:", h.text()[-1500:])
            return
        time.sleep(3)
        res["steps"].append(state(h, path, "1 fresh start"))
        h.submit("Write a two line haiku about renaming files. Use no tool.")
        kt.wait_reply(path, 1, timeout=180)
        time.sleep(6)
        res["steps"].append(state(h, path, "2 after a first reply"))

        n = len(rt.lines_of(path))
        rewrite_name(rt.claude_pid(h), "Golf Seven")
        time.sleep(5)
        res["steps"].append(state(h, path, "3 session file name rewritten to Golf Seven, 5 s", n))

        n = len(rt.lines_of(path))
        with open(path, "ab") as f:
            f.write(P["title_lines"](sid, "Hotel Eight").encode("utf-8"))
        time.sleep(5)
        res["steps"].append(state(h, path, "4 Hotel Eight lines appended while open, 5 s", n))

        n = len(rt.lines_of(path))
        t0 = time.time()
        res["typed"] = P["console_type"](rt.claude_pid(h), "/rename India Nine")
        while time.time() - t0 < 10 and P["session_name"](rt.claude_pid(h)) != "India Nine":
            time.sleep(0.1)
        res["took"] = round(time.time() - t0, 2)
        time.sleep(1.5)
        res["steps"].append(state(h, path, "5 after /rename India Nine typed", n))
        h.stop()
        time.sleep(2)

        n = len(rt.lines_of(path))
        res["appended"] = P["append_once"](path, P["title_lines"](sid, "Juliet Ten"))
        h = rc.Host(work, sid)
        h.resume = True
        h.start()
        h.ready()
        time.sleep(4)
        res["steps"].append(state(h, path, "6 closed, Juliet Ten appended, resumed", n))
        h.stop()
        time.sleep(2)

        # 7: a session that was never named
        h = rc.Host(work, sid2)
        h.start()
        h.ready()
        h.submit("Name three colours of autumn leaves in one line. Use no tool.")
        kt.wait_reply(path2, 1, timeout=180)
        time.sleep(6)
        res["steps"].append(state(h, path2, "7a unnamed, after a reply"))
        h.stop()
        time.sleep(2)
        h = rc.Host(work, sid2)
        h.resume = True
        h.start()
        h.ready()
        time.sleep(4)
        res["steps"].append(state(h, path2, "7b unnamed, resumed"))
        h.stop()
        time.sleep(2)
        res["final_titles_1"] = [(i, o.get("type"), o.get("customTitle") or o.get("agentName") or o.get("aiTitle"))
                                 for i, o in rt.titles(path)]
    finally:
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
