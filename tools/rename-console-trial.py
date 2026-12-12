"""Measures the panel's Rename on a real Claude Code, both ways it is done (agent-panel.pyw § Rename):

  open    /rename typed into the session's own console input (console_type(), WriteConsoleInputW), only after its
          screen (console_rows(), screen_prompt_text()) shows an empty prompt: what the screen reader sees at a fresh start,
          after a reply and with text typed; whether the name takes (session file, terminal title, prompt rule,
          transcript lines)
  closed  the two lines appended (append_once(title_lines())) while it is closed, then resumed: what it shows, and
          whether a turn and the exit keep the name

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty, as the voice host does: no window,
nothing focused) in a folder under %TEMP% named claude-plus-test-rename-* (the panel never lists it), on the small
model. The functions are the panel's own, cut out of agent-panel.pyw (importing it would trip its mutex).

  placeholder  (with --placeholder, alone) the colours the console holds for a fresh session's placeholder
          ('Try "..."', drawn dim) against typed text, cell by cell (ReadConsoleOutputAttribute)

  python tools/rename-console-trial.py [--placeholder]

Not -I: it needs pywinpty and pyte from the user packages. Results are printed; the trial folder is removed. The
throwaway transcript stays under ~/.claude/projects (nothing there is ever deleted).
"""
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
spec = importlib.util.spec_from_file_location("rename_trial", os.path.join(HERE, "rename-trial.py"))
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
kt = rt.kt


def panel_rename():
    src = open(os.path.join(HERE, "..", "agent-panel.pyw"), encoding="utf-8").read()
    a = src.index("# ---------- Rename:")
    b = src.index("\ndef session_procs(")
    ns = {"ctypes": ctypes, "wt": wt, "json": json, "os": os, "re": re, "time": time, "threading": threading,
          "console_lock": threading.Lock(), "CLAUDE": os.path.expanduser("~/.claude")}
    exec(compile(src[a:b], "agent-panel.pyw", "exec"), ns)
    return ns


P = panel_rename()


class Host(rt.Host):
    def ready(self, timeout=90):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            t = self.text()
            if "Yes, I trust this folder" in t and "No, exit" in t:
                time.sleep(1)
                if not re.search(r"❯ Yes, I trust this folder", self.text()):
                    self.proc.write("\x1b[B")
                    time.sleep(1)
                if re.search(r"❯ Yes, I trust this folder", self.text()):
                    self.proc.write("\r")
                    time.sleep(3)
                continue
            if P["screen_prompt_text"](self.lines()) is not None and "trust the files" not in t.lower():
                return True
            time.sleep(0.2)
        return False


def seen(h, tag, path, since):
    pid = rt.claude_pid(h)
    rows = P["console_rows"](pid) if pid else None
    rec = {"tag": tag, "pid": pid, "console_read": rows is not None,
           "prompt_text": P["screen_prompt_text"](rows) if rows else None,
           "prompt_rows": [r for r in (rows or []) if r.strip()][-6:],
           "session_file": rt.session_file(pid) if pid else None, "terminal_title": h.title(),
           "new_title_lines": [l for l in rt.lines_of(path)[since:] if '"custom-title"' in l or '"agent-name"' in l]}
    rt.log(json.dumps(rec, ensure_ascii=False))
    return rec


def prompt_attrs(pid):
    """(text, [attribute of each cell]) of the console's last '❯' row under a rule, or None."""
    k32 = P["k32"]
    k32.ReadConsoleOutputAttribute.argtypes = [wt.HANDLE, ctypes.POINTER(wt.WORD), wt.DWORD, P["COORD"],
                                               ctypes.POINTER(wt.DWORD)]
    rows = P["console_rows"](pid)
    idx = [i for i in range(1, len(rows or [])) if P["PROMPT_ROW"].match(rows[i]) and P["PROMPT_RULE"].match(rows[i - 1])]
    if not idx:
        return None
    k32.FreeConsole()
    k32.AttachConsole(pid)
    try:
        h = k32.CreateFileW("CONOUT$", 0xC0000000, 0x0003, None, 3, 0, None)
        info = P["SCREEN_INFO"]()
        k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info))
        w = info.srWindow
        y = w.Top + idx[-1]
        n, got = 40, wt.DWORD()
        attrs = (wt.WORD * n)()
        k32.ReadConsoleOutputAttribute(h, attrs, n, P["COORD"](w.Left, y), ctypes.byref(got))
        k32.CloseHandle(h)
    finally:
        k32.FreeConsole()
    return rows[idx[-1]][:n], ["%04x" % a for a in attrs[:got.value]]


def placeholder():
    root = tempfile.mkdtemp(prefix="claude-plus-test-rename-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    h = Host(work, str(uuid.uuid4()))
    h.start()
    out = {}
    try:
        h.ready()
        time.sleep(2)
        out["fresh"] = prompt_attrs(rt.claude_pid(h))
        for ch in 'Try "fix lint errors"':
            h.proc.write(ch)
            time.sleep(0.03)
        time.sleep(0.8)
        out["typed the same words"] = prompt_attrs(rt.claude_pid(h))
        h.clear_line()
        time.sleep(0.8)
        out["cleared"] = prompt_attrs(rt.claude_pid(h))
    finally:
        h.stop()
        print(json.dumps(out, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-rename-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = kt.transcript(work, sid)
    res = {"sid": sid, "steps": []}
    h = Host(work, sid)
    h.start()
    try:
        if not h.ready():
            rt.log("prompt never drawn:", h.text()[-1500:])
            return
        time.sleep(2)
        res["steps"].append(seen(h, "fresh start, nothing typed", path, 0))
        h.submit("Reply with the single word ok. Use no tool.")
        kt.wait_reply(path, 1, timeout=180)
        time.sleep(2)
        res["steps"].append(seen(h, "after a reply, nothing typed", path, 0))
        for ch in "half a thought":
            h.proc.write(ch)
            time.sleep(0.03)
        time.sleep(0.8)
        res["steps"].append(seen(h, "text typed, not sent", path, 0))
        h.clear_line()
        time.sleep(0.8)
        res["steps"].append(seen(h, "typed text cleared", path, 0))

        n = len(rt.lines_of(path))
        name = "Delta Four Çağrı 🚀"
        t0 = time.time()
        res["typed"] = P["console_type"](rt.claude_pid(h), "/rename " + name)
        took = None
        while time.time() - t0 < 10:
            if P["session_name"](rt.claude_pid(h)) == name:
                took = round(time.time() - t0, 2)
                break
            time.sleep(0.1)
        res["took_seconds"] = took
        time.sleep(1)
        res["steps"].append(seen(h, "after console_type /rename", path, n))

        # busy: what the session file says mid-turn (the panel refuses then; nothing is typed here)
        h.submit("Count from 1 to 60, one number per line. Use no tool.")
        time.sleep(1.5)
        res["steps"].append(seen(h, "mid-turn", path, n))
        kt.wait_reply(path, 3, timeout=180)
        time.sleep(2)
        h.stop()
        time.sleep(2)

        # closed: append, resume
        n = len(rt.lines_of(path))
        size = os.path.getsize(path)
        closed = "Echo Five"
        res["appended"] = P["append_once"](path, P["title_lines"](sid, closed))
        res["append_bytes"] = os.path.getsize(path) - size
        res["appended_lines"] = rt.lines_of(path)[n:]
        h = Host(work, sid, resume=True)
        h.start()
        res["resume_ready"] = h.ready()
        time.sleep(3)
        res["steps"].append(seen(h, "resumed after the closed append", path, n))
        h.submit("Reply with the single word ok once more. Use no tool.")
        kt.wait_reply(path, 4, timeout=180)
        time.sleep(2)
        res["steps"].append(seen(h, "resumed, after a turn", path, n))
        h.stop()
        time.sleep(2)
        res["final_titles"] = [(i, o.get("type"), o.get("customTitle") or o.get("agentName"))
                               for i, o in rt.titles(path) if o.get("type") in ("custom-title", "agent-name")]
    finally:
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    import sys
    placeholder() if "--placeholder" in sys.argv else main()
