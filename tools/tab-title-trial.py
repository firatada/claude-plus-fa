"""The terminal title of a session "+" starts from a picked folder (no --name), on a real Claude Code, with the panel's
own name_tab() watching its console (agent-panel.pyw; memory/new-session.md § The tab's title): the titles its tab
would show from the start, while idle, and through the first prompt, where Claude Code's own summary must stay.

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty: no window, nothing focused) in a
folder under %TEMP% named claude-plus-test-tabtitle-*, on the small model. The title read is the one its terminal
would get (the OSC sequences ConPTY sends).

  python tools/tab-title-trial.py

Not -I: it needs pywinpty and pyte from the user packages. The trial folder is removed; the transcript stays.
"""
import ast
import ctypes
import importlib.util
import json
import os
import shutil
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("name_flag_trial", os.path.join(HERE, "name-flag-trial.py"))
nf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nf)
rt, kt, Host = nf.rt, nf.kt, nf.Host


def panel():
    """name_tab() and what it uses, cut out of agent-panel.pyw (importing it would trip its mutex)."""
    with open(os.path.join(HERE, "..", "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = ("console_title", "name_tab", "NEW_TAB_TITLE", "TAB_FAST", "console_lock")
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    ns = {"ctypes": ctypes, "threading": threading, "time": time, "kernel32": ctypes.WinDLL("kernel32")}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


P = panel()


def watch(h, seconds, out, t0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = h.title()
        if not out or out[-1][1] != now:
            out.append((round(time.time() - t0, 2), now))
        time.sleep(0.05)


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-tabtitle-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = kt.transcript(work, sid)
    h = Host(work, sid)
    res = {"sid": sid}
    t0 = time.time()
    h.start()
    going = [True]
    threading.Thread(target=P["name_tab"], args=(h.proc.pid, "work", lambda: going[0] and not os.path.exists(path)),
                     daemon=True).start()
    try:
        start, turn = [], []
        watch(h, 30, start, t0)
        res["from the start, 30 s (s, tab title)"] = start
        if not h.ready():
            rt.log("prompt never drawn:", h.text()[-1500:])
            return
        h.submit("Write a two line haiku about gardens. Use no tool.")
        watch(h, 30, turn, t0)
        res["first prompt and 30 s after"] = turn
        res["ai-title"] = [l[:200] for l in rt.lines_of(path) if '"ai-title"' in l][:1]
    finally:
        going[0] = False
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(res, ensure_ascii=True, indent=1))
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
