"""Measures what a paste does to a throwaway interactive Claude Code session while its turn runs, and while it asks:
the proof behind Send to Session staying open while Claude works (memory/send.md § Send while the turn runs).

One session runs hidden in a pseudo-console (ConPTY through pywinpty, as the voice host does: no window, nothing
focused, no key in any other window), on the subscription (no ANTHROPIC_* variable is passed on), with a small model,
in a folder under %TEMP% named claude-plus-test-sendwork-* (the panel never lists it), WITHOUT
--dangerously-skip-permissions, so a tool call asks. A paste is what Windows Terminal sends on Ctrl+V: the text
between the bracketed-paste marks, never Enter.

  working     a turn that writes for a while; mid-turn a paste of a Send to Session text: is it in the prompt box,
              is nothing sent, does the turn run on to its end, is it still in the box after, sent whole on Enter?
  permission  a Bash call that asks; how soon the screen, the session file and the transcript show it (the race a
              check before the paste has); then a paste of the Send text, of "1", of "y": does the question change,
              is anything answered?
  question    an AskUserQuestion with choices; a paste of the Send text, then of "1".

  python tools/send-working-trial.py [case ...]

Not -I: it needs pywinpty and pyte from the user packages. Results: <trial folder>/results.json, also printed. The
folder is removed at the end; the throwaway transcript stays under ~/.claude/projects (never listed: a test folder).
"""
import importlib.util
import json
import os
import re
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

MODEL = os.environ.get("TRIAL_MODEL") or "claude-haiku-5-5"
SESSIONS = os.path.join(os.path.expanduser("~"), ".claude", "sessions")
SEND = ("I read your reply of 10:00 and wrote my answers inside it, each under the part it is about (your reply is "
        "quoted with \"> \", my answers start with \"My answer\"). Act on my answers; do not repeat your reply.\n\n"
        "> 1. Shall I go on?\n\nMy answer to \"1. Shall I go on?\": ZULU yes, go on\n\n> 2. Anything else?")
RULE = re.compile(r"^\s*[─━]{3,}")
ROW = re.compile(r"^\s*[❯>]")


def box(rows):
    """agent-panel.pyw screen_prompt_text(): the prompt box's text, None when no prompt box shows."""
    for i in range(len(rows) - 1, 0, -1):
        if ROW.match(rows[i]) and RULE.match(rows[i - 1]):
            out = [ROW.sub("", rows[i], count=1)]
            for r in rows[i + 1:]:
                if RULE.match(r):
                    return " ".join(x.strip() for x in out).replace("\xa0", " ").strip()
                out.append(r)
            return None
    return None


class Host(kt.Host):
    def start(self):
        # default mode: a tool call asks (this PC's own settings may say auto); the echo asks whatever the settings
        argv = [kt.EXE, "--session-id", self.sid, "--model", MODEL, "--permission-mode", "default",
                "--settings", json.dumps({"permissions": {"ask": ["Bash"]}})]
        env = {k: v for k, v in vh.clean_env().items() if not k.upper().startswith("ANTHROPIC")}
        self.proc = vh.PtyProcess.spawn(argv, cwd=self.cwd, env=env, dimensions=(self.rows, self.cols))
        threading.Thread(target=self._pump, daemon=True).start()

    def shown(self):
        return [l.rstrip() for l in self.text().split("\n")]

    def paste(self, s):
        self.proc.write("\x1b[200~" + s + "\x1b[201~")

    def tail(self, n=16):
        return [l for l in self.shown() if l.strip()][-n:]


def session_file(sid):
    for n in os.listdir(SESSIONS):
        if n.endswith(".json"):
            try:
                o = json.load(open(os.path.join(SESSIONS, n), encoding="utf-8"))
            except Exception:
                continue
            if o.get("sessionId") == sid:
                return o
    return None


def state(sid):
    o = session_file(sid) or {}
    return {"status": o.get("status"), "waiting": o.get("waitingFor") or (o.get("status") == "waiting" or None)}


def lines(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def prompts(path):
    """The user's prompts (not tool results, not meta) in the transcript, as stored."""
    out = []
    for o in lines(path):
        if o.get("type") == "user" and not o.get("isMeta") and o.get("toolUseResult") is None:
            c = (o.get("message") or {}).get("content")
            if isinstance(c, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    continue
                c = " ".join(b.get("text") or "" for b in c if isinstance(b, dict))
            out.append(c)
    return out


def tool_results(path):
    out = []
    for o in lines(path):
        c = (o.get("message") or {}).get("content")
        if o.get("type") == "user" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    t = b.get("content")
                    out.append(t if isinstance(t, str) else json.dumps(t)[:300])
    return out


def wait(cond, timeout, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return None


def idle(h):
    return wait(lambda: state(h.sid)["status"] == "idle" and box(h.shown()) is not None, 240, 0.3)


def clear_box(h):
    """Empties the prompt box (Esc twice clears a prompt in Claude Code; a third leaves any menu)."""
    for _ in range(2):
        h.proc.write("\x1b")
        time.sleep(0.6)


def working(h, path, out):
    n0 = len(prompts(path))
    h.submit("Without using any tools, write the numbers from 1 to 600 in words, each on its own line, then the word "
             "DONE.")
    t0 = time.monotonic()
    wait(lambda: state(h.sid)["status"] == "busy", 30)
    time.sleep(1.5)  # the turn under way
    busy = state(h.sid)
    h.paste(SEND)
    time.sleep(1.5)
    mid = {"state": busy, "after": state(h.sid), "box": box(h.shown()), "prompts_new": prompts(path)[n0 + 1:],
           "secs_into_turn": round(time.monotonic() - t0, 1)}
    idle(h)
    end = {"box": box(h.shown()), "prompts_new": prompts(path)[n0 + 1:], "state": state(h.sid)}
    # the turn ran to its end: the last assistant text holds DONE
    texts = [b.get("text") or "" for o in lines(path) if o.get("type") == "assistant"
             for b in ((o.get("message") or {}).get("content") or []) if isinstance(b, dict) and b.get("type") == "text"]
    end["reply_has_done"] = any("DONE" in t for t in texts[-3:])
    end["tail"] = h.tail()
    h.proc.write("\r")  # sent now, on Enter only
    wait(lambda: len(prompts(path)) > n0 + 1, 30, 0.2)
    sent = prompts(path)[n0 + 1:]
    idle(h)
    out["working"] = {"mid": mid, "end": end, "sent": [s[:400] for s in sent],
                      "sent_whole": any("ZULU yes, go on" in s and "Anything else?" in s for s in sent)}


def tool_uses(path):
    return [b.get("id") for o in lines(path) if o.get("type") == "assistant" and not o.get("isSidechain")
            for b in ((o.get("message") or {}).get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]


def dialog_case(h, path, out, name, prompt, pastes):
    """A prompt that opens a question; when the transcript, the session file and the screen each first show it (the
    race a check before a paste has); then each paste and what it did; Esc at the end if nothing was answered."""
    tr0, tu0 = len(tool_results(path)), len(tool_uses(path))
    h.submit(prompt)
    t0, seen = time.monotonic(), {}
    while time.monotonic() - t0 < 120 and len(seen) < 3:
        now = round(time.monotonic() - t0, 3)
        if "screen" not in seen and box(h.shown()) is None and state(h.sid)["status"] != "idle":
            seen["screen"] = now
        if "file" not in seen and state(h.sid)["waiting"]:
            seen["file"] = now
        if "transcript" not in seen and len(tool_uses(path)) > tu0:
            seen["transcript"] = now
        if tool_results(path)[tr0:]:
            break
        time.sleep(0.01)
    time.sleep(1)
    r = {"first_seen_secs": seen, "dialog": h.tail(14), "state": state(h.sid)}
    steps = []
    for label, text in pastes:
        before = h.tail(14)
        h.paste(text)
        time.sleep(2)
        steps.append({"pasted": label, "box": box(h.shown()), "screen_changed": h.tail(14) != before,
                      "screen": h.tail(14), "tool_results_new": tool_results(path)[tr0:], "state": state(h.sid)})
        if tool_results(path)[tr0:]:
            break
    r["steps"] = steps
    if not tool_results(path)[tr0:]:
        h.proc.write("\x1b")  # no answer: Esc
        time.sleep(2)
    r["after_esc_tool_results"] = [t[:120] for t in tool_results(path)[tr0:]]
    idle(h)
    clear_box(h)
    out[name] = r


def permission(h, path, out):
    dialog_case(h, path, out, "permission", "Use the Bash tool to run exactly this command and nothing else: echo "
                "perm-check-123", (("send text", SEND), ("1", "1"), ("y", "y")))


def question(h, path, out):
    dialog_case(h, path, out, "question", "Use the AskUserQuestion tool to ask me exactly one question, 'Red or blue?', "
                "with the two choices Red and Blue. Do nothing else.", (("send text", SEND),))


def main():
    cases = sys.argv[1:] or ["working", "permission", "question", "permission", "question"]
    root = tempfile.mkdtemp(prefix="claude-plus-test-sendwork-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    h = Host(work, str(uuid.uuid4()))
    h.start()
    out = {"model": MODEL, "sid": h.sid, "cases": cases}
    try:
        if not h.ready():
            print("prompt never drawn:", h.text()[-1500:])
            return
        path = kt.transcript(work, h.sid)
        for c in cases:
            try:
                globals()[c](h, path, out)
                if c in out and c + "_1" not in out and cases.count(c) > 1:
                    out[c + "_1"] = out.pop(c)
            except Exception as e:
                out[c] = {"error": repr(e), "tail": h.tail()}
            print(json.dumps({c: out.get(c)}, ensure_ascii=False, indent=1), flush=True)
        out["usage"] = kt.usages(path)
    finally:
        h.stop()
        try:
            with open(os.path.join(tempfile.gettempdir(), "claude-plus-test-sendwork-results.json"), "w",
                      encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        finally:
            time.sleep(1)
            shutil.rmtree(root, ignore_errors=True)
        print("results", os.path.join(tempfile.gettempdir(), "claude-plus-test-sendwork-results.json"))


if __name__ == "__main__":
    main()
