"""Measures what Claude Code's /rename writes, and how a session takes a title appended by another process.

One throwaway interactive Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty, as the voice host
does: no window, nothing focused) in a folder under %TEMP% named claude-plus-test-rename-* (the panel never lists
it), on the small model. Steps:

  1  a first prompt, so the transcript exists
  2  /rename typed into the idle prompt: the lines it appends, the session file's name fields, the terminal title
  3  a title line appended from outside while it runs: does the session file, the terminal title or the screen
     follow, and does a next turn or the exit write its own title back
  4  the session ended; a title appended while it is closed; resumed: what it shows and writes

  python tools/rename-trial.py

Not -I: it needs pywinpty and pyte from the user packages. Results are printed; the trial folder is removed.
The throwaway transcript stays under ~/.claude/projects (nothing there is ever deleted).
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("keepalive_trial", os.path.join(HERE, "keepalive-trial.py"))
kt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kt)
vh = kt.vh
LOG = []


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    LOG.append(line)
    print(line, flush=True)


class Host(kt.Host):
    def __init__(self, cwd, sid, resume=False):
        super().__init__(cwd, sid)
        self.resume = resume

    def start(self):
        argv = [kt.EXE, "--dangerously-skip-permissions", "--model", "haiku"]
        argv += ["--resume", self.sid] if self.resume else ["--session-id", self.sid]
        self.proc = vh.PtyProcess.spawn(argv, cwd=self.cwd, env=vh.clean_env(), dimensions=(self.rows, self.cols))
        threading.Thread(target=self._pump, daemon=True).start()

    def title(self):
        return getattr(self.screen, "title_text", None)


def lines_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [l for l in f.read().split("\n") if l.strip()]
    except OSError:
        return []


def titles(path):
    """Every title-like line in the transcript, in order, with its index."""
    out = []
    for i, l in enumerate(lines_of(path)):
        try:
            o = json.loads(l)
        except ValueError:
            continue
        if "title" in str(o.get("type") or "").lower() or o.get("type") in ("summary", "agent-name", "tag"):
            out.append((i, o))
    return out


def session_file(pid):
    try:
        with open(os.path.join(kt.SESSIONS, "%d.json" % pid), encoding="utf-8") as f:
            o = json.load(f)
        return {k: o.get(k) for k in ("name", "nameSource", "nameSince", "status", "sessionId")}
    except (OSError, ValueError):
        return None


def claude_pid(h):
    """The claude.exe's pid: the session file naming this session."""
    for n in os.listdir(kt.SESSIONS):
        if n.endswith(".json"):
            try:
                with open(os.path.join(kt.SESSIONS, n), encoding="utf-8") as f:
                    o = json.load(f)
            except (OSError, ValueError):
                continue
            if o.get("sessionId") == h.sid:
                return o.get("pid")
    return None


def snap(h, path, tag, since):
    pid = claude_pid(h)
    new = lines_of(path)[since:]
    kinds = []
    for l in new:
        try:
            o = json.loads(l)
            kinds.append(o.get("type"))
        except ValueError:
            kinds.append("?")
    shown = [l for l in h.lines() if l.strip()]
    rec = {"tag": tag, "new_lines": len(new), "new_kinds": kinds,
           "new_title_lines": [l for l in new if '"title' in l.lower() or "Title" in l],
           "session_file": session_file(pid) if pid else None, "terminal_title": h.title(),
           "screen_tail": shown[-8:]}
    log(json.dumps(rec, ensure_ascii=False))
    return rec


def type_line(h, s):
    for ch in s:
        h.proc.write(ch)
        time.sleep(0.03)
    time.sleep(0.6)
    h.proc.write("\r")


def append_title(path, sid, name):
    line = json.dumps({"type": "custom-title", "customTitle": name, "sessionId": sid}, ensure_ascii=False,
                      separators=(",", ":"))
    with open(path, "ab") as f:
        f.write((line + "\n").encode("utf-8"))
    return line


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-rename-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = kt.transcript(work, sid)
    res = {"root": root, "sid": sid, "path": path, "version": None, "steps": []}
    h = Host(work, sid)
    h.start()
    try:
        if not h.ready():
            log("prompt never drawn:", h.text()[-1500:])
            return
        log("ready; title", h.title())
        h.submit("Reply with the single word ok. Use no tool.")
        kt.wait_reply(path, 1, timeout=180)
        time.sleep(2)
        n = len(lines_of(path))
        res["steps"].append(snap(h, path, "after first reply", 0))
        res["version"] = (session_file(claude_pid(h)) or {}) and json.load(open(os.path.join(
            kt.SESSIONS, "%d.json" % claude_pid(h)), encoding="utf-8")).get("version")

        # 2: /rename typed
        type_line(h, "/rename Alpha One")
        time.sleep(4)
        res["steps"].append(snap(h, path, "after /rename Alpha One", n))
        res["rename_line"] = [l for l in lines_of(path)[n:] if "Alpha One" in l]
        n = len(lines_of(path))

        # 3: appended from outside while it runs
        res["appended_open"] = append_title(path, sid, "Bravo Two")
        time.sleep(5)
        res["steps"].append(snap(h, path, "5 s after an outside append (Bravo Two), idle", n))
        n2 = len(lines_of(path))
        h.submit("Reply with the single word ok again. Use no tool.")
        kt.wait_reply(path, 2, timeout=180)
        time.sleep(3)
        res["steps"].append(snap(h, path, "after a second turn", n2))
        res["titles_open"] = titles(path)
        n3 = len(lines_of(path))
        h.stop()
        time.sleep(2)
        res["steps"].append({"tag": "after exit", "new_lines": lines_of(path)[n3:]})
        log("after exit, new lines:", lines_of(path)[n3:])
        res["titles_after_exit"] = titles(path)

        # 4: closed, append, resume
        n4 = len(lines_of(path))
        res["appended_closed"] = append_title(path, sid, "Charlie Three")
        h = Host(work, sid, resume=True)
        h.start()
        if not h.ready():
            log("resume prompt never drawn:", h.text()[-1500:])
        time.sleep(4)
        res["steps"].append(snap(h, path, "resumed after a closed append (Charlie Three)", n4))
        n5 = len(lines_of(path))
        h.submit("Reply with the single word ok a third time. Use no tool.")
        kt.wait_reply(path, 3, timeout=180)
        time.sleep(3)
        res["steps"].append(snap(h, path, "resumed, after a turn", n5))
        n6 = len(lines_of(path))
        h.stop()
        time.sleep(2)
        log("after second exit, new lines:", lines_of(path)[n6:])
        res["titles_final"] = titles(path)
    finally:
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        res["log"] = LOG
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)  # the throwaway folder; the transcript stays


if __name__ == "__main__":
    main()
