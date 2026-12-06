"""Measures Claude Code's own --name flag (2.1.337) for a session the "+" menu starts (agent-panel.pyw start_new(),
memory/new-session.md § The name typed in New Folder…): whether `claude --session-id <id> --name <name>` gives the
brand-new session the name everywhere /rename would (session file name and nameSource, terminal title, the prompt's
top rule, the transcript's lines), whether a first reply's ai-title outdoes it, and whether a resume without --name
keeps it.

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty: no window, nothing focused) in a
folder under %TEMP% named claude-plus-test-nameflag-* (the panel never lists it), on the small model. Steps:

  1  fresh start with --name: session file, terminal title, rule, transcript (is there one yet, which lines)
  2  after a first reply: the same
  3  closed, resumed without --name: the same

  python tools/name-flag-trial.py

Not -I: it needs pywinpty and pyte from the user packages. Results are printed; the trial folder is removed.
The throwaway transcript stays under ~/.claude/projects (nothing there is ever deleted).
"""
import importlib.util
import json
import os
import shutil
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rename_console_trial", os.path.join(HERE, "rename-console-trial.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
rt, kt = rc.rt, rc.kt
vh = kt.vh
NAME = "Quiet Garden & Notes"  # a space and a character cmd treats specially, as a typed folder name may hold


class Host(rc.Host):
    name = None

    def start(self):
        argv = [kt.EXE, "--dangerously-skip-permissions", "--model", "haiku"]
        argv += ["--resume", self.sid] if self.resume else ["--session-id", self.sid]
        if self.name:
            argv += ["--name", self.name]
        self.proc = vh.PtyProcess.spawn(argv, cwd=self.cwd, env=vh.clean_env(), dimensions=(self.rows, self.cols))
        threading.Thread(target=self._pump, daemon=True).start()


def state(h, path, tag):
    pid = rt.claude_pid(h)
    rec = {"tag": tag, "terminal_title": h.title(), "session_file": rt.session_file(pid) if pid else None,
           "transcript": os.path.exists(path),
           "types": [json.loads(l).get("type") for l in rt.lines_of(path)],
           "title_lines": [l[:200] for l in rt.lines_of(path)
                           if any(k in l for k in ('"custom-title"', '"agent-name"', '"ai-title"'))],
           "rule": [r for r in h.lines() if r.strip().startswith("─")][-2:]}
    rt.log(json.dumps(rec, ensure_ascii=False))
    return rec


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-nameflag-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = kt.transcript(work, sid)
    res = {"sid": sid, "name": NAME, "steps": []}
    h = Host(work, sid)
    h.name = NAME
    t0 = time.time()
    h.start()
    try:
        if not h.ready():
            rt.log("prompt never drawn:", h.text()[-1500:])
            return
        res["ready_s"] = round(time.time() - t0, 2)
        time.sleep(3)
        res["steps"].append(state(h, path, "1 fresh start with --name"))
        h.submit("Write a two line haiku about gardens. Use no tool.")
        kt.wait_reply(path, 1, timeout=180)
        time.sleep(8)
        res["steps"].append(state(h, path, "2 after a first reply"))
        h.stop()
        time.sleep(2)
        h = Host(work, sid)
        h.resume = True
        h.start()
        h.ready()
        time.sleep(4)
        res["steps"].append(state(h, path, "3 closed, resumed without --name"))
        h.stop()
        time.sleep(2)
    finally:
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
