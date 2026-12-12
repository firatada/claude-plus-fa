"""Measures Rename on a brand-new session, as the "+" menu starts one (agent-panel.pyw start_new(): its id given with
--session-id, no prompt sent) and Field Agents renames it from its card before its first prompt:

  - when Claude Code writes its session file, and whether it writes a transcript before any prompt;
  - what the panel's screen reader sees in its empty prompt (console_rows(), screen_prompt_text()): Claude Code's 'Try "…"'
    hint, which the panel counts as empty only while the session has no prompt yet (PLACEHOLDER);
  - /rename typed into its console input (console_type()): whether the name takes (session_name()), how long it
    takes, whether a transcript is written then and what it holds.

One throwaway Claude Code runs hidden in a pseudo-console (ConPTY through pywinpty: no window, nothing focused) in a
folder under %TEMP% named claude-plus-test-newrename-* (the panel never lists it), on the small model; no prompt is
ever sent, so nothing is asked of the model. The panel's own functions come from tools/rename-console-trial.py.

  python tools/new-session-rename-trial.py   (not -I: pywinpty and pyte are user packages)

Results are printed; the trial folder is removed. A transcript it leaves under ~/.claude/projects stays (nothing there
is ever deleted).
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
rt, P = rc.rt, rc.P


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-newrename-")
    work = os.path.join(root, "work")
    os.makedirs(work)
    sid = str(uuid.uuid4())
    path = rt.kt.transcript(work, sid)
    res = {"sid": sid}
    h = rc.Host(work, sid)
    t0 = time.time()
    h.start()
    try:
        res["ready"] = h.ready()
        res["ready_seconds"] = round(time.time() - t0, 2)
        if not res["ready"]:
            rt.log("prompt never drawn:", h.text()[-1500:])
            return
        time.sleep(2)
        res["transcript_before_rename"] = os.path.exists(path)
        step = rc.seen(h, "brand-new, nothing typed", path, 0)
        typed = step["prompt_text"]
        res["prompt_text"] = typed
        res["counts_as_empty"] = typed == "" or bool(typed and P["PLACEHOLDER"].match(typed))
        name = "Fresh Card Çağrı"
        pid = rt.claude_pid(h)
        t1 = time.time()
        res["typed"] = P["console_type"](pid, "/rename " + name)
        took = None
        while time.time() - t1 < 10:
            if P["session_name"](pid) == name:
                took = round(time.time() - t1, 2)
                break
            time.sleep(0.1)
        res["took_seconds"] = took
        time.sleep(1.5)
        res["after"] = rc.seen(h, "after console_type /rename", path, 0)
        res["transcript_after_rename"] = os.path.exists(path)
        res["transcript_types"] = [json.loads(l).get("type") for l in rt.lines_of(path)]
        res["transcript_titles"] = [(o.get("type"), o.get("customTitle") or o.get("agentName"))
                                    for _, o in rt.titles(path) if o.get("type") in ("custom-title", "agent-name")]
        res["has_user_prompt"] = any(json.loads(l).get("type") == "user" and not json.loads(l).get("isMeta")
                                     for l in rt.lines_of(path))
    finally:
        try:
            h.stop()
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
