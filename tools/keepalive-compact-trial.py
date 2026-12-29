"""Measures two things about the keep-alive's fork (trials.md, 2026-12-27):

1. Auto-compaction in the fork. Sessions near Claude Code's auto-compact size (about 367k on the maintainer's
   models) missed with "system_changed" after a run of 40 to 100 s: the fork adds its own turn, goes over the size,
   compacts first and sends the summary. Here the fork is pushed over on purpose with a small auto-compact size
   (CLAUDE_CODE_AUTO_COMPACT_WINDOW at its least, 100000, and CLAUDE_AUTOCOMPACT_PCT_OVERRIDE), once as the panel ran
   it until now and once with DISABLE_AUTO_COMPACT=1 (keepalive_env()), and the first request's cache read is
   compared.
2. A session whose status is "shell" (its turn over, a command it started still running in the background): does
   the fork try to read that command's output, with the old text and with the new KEEPALIVE_TEXT, and how does
   keepalive_outcome() judge it.

One throwaway interactive session (hidden pseudo-console, no window) in %TEMP%\\claude-plus-test-kacompact-*\\T:
turn 1 starts `sleep 900` in the background with Bash (a marker in the command) and answers with enough context to
cache; its session file's status is read; then the panel's own keepalive_argv(), keepalive_env() and
keepalive_outcome() (read from agent-panel.pyw by ast) run the forks. The background sleep is ended by its marker
at the end, and the folder removed; the throwaway transcript stays under ~/.claude/projects (the panel lists no
claude-plus-test- folder).

  python tools/keepalive-compact-trial.py [--model MODEL]   (not -I: pywinpty and pyte come from the user packages)

Costs real tokens on the subscription (a small context; claude-haiku-5-5 unless --model says otherwise).
"""
import ast
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


tt = load("ka_tools_trial", "keepalive-tools-trial.py")
kt = tt.kt
vh = kt.vh
OLD_TEXT = ("Keep-alive from claude-plus. This is not a task: use no tool, do not continue or check any work. "
            "Reply with the single word ok.")
SMALL = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"}


def panel_ns():
    with open(os.path.join(HERE, "..", "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = {"keepalive_argv", "keepalive_outcome", "keepalive_env", "k_tokens", "KEEPALIVE_TEXT"}
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names]
    ns = {"json": json, "clean_env": vh.clean_env}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


def status_of(sid):
    folder = os.path.expanduser(r"~\.claude\sessions")
    for n in os.listdir(folder):
        if n.endswith(".json"):
            try:
                with open(os.path.join(folder, n), encoding="utf-8") as f:
                    o = json.load(f)
            except (OSError, ValueError):
                continue
            if o.get("sessionId") == sid:
                return o.get("status"), o.get("waitingFor")
    return None, None


def chrome_default():
    try:
        with open(os.path.expanduser(r"~\.claude.json"), encoding="utf-8") as f:
            return json.load(f).get("claudeInChromeDefaultEnabled") is True
    except (OSError, ValueError):
        return False


def kill_marker(marker):
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*%s*' -and $_.ProcessId -ne $PID } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }" % marker)
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=0x08000000)
    return r.stdout.decode("utf-8", "replace").split()


def fork(ns, cwd, sid, model, tag, text, env, context):
    argv = ns["keepalive_argv"](kt.EXE, sid, str(uuid.uuid4()), model, chrome_default())
    argv[-1] = text
    before = kt.digest(kt.transcript(cwd, sid))
    t0 = time.time()
    p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000, timeout=400)
    out = p.stdout.decode("utf-8", "replace")
    kinds, usages, uses, result = [], [], [], None
    for line in out.splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        kinds.append(o.get("type") + ("/" + o["subtype"] if o.get("subtype") else ""))
        if o.get("type") == "assistant":
            m = o.get("message") or {}
            u = m.get("usage") or {}
            usages.append({"read": u.get("cache_read_input_tokens"), "wrote": u.get("cache_creation_input_tokens"),
                           "input": u.get("input_tokens"),
                           "miss": ((m.get("diagnostics") or {}).get("cache_miss_reason"))})
            uses += [b.get("name") for b in m.get("content") or [] if b.get("type") == "tool_use"]
        elif o.get("type") == "result":
            result = o
    good, why, nums = ns["keepalive_outcome"](p.returncode, out, p.stderr.decode("utf-8", "replace"), context)
    r = {"tag": tag, "secs": round(time.time() - t0, 1), "exit": p.returncode,
         "kinds": [k for k in kinds if k != "assistant"][:12], "assistant_usages": usages, "tool_uses": uses,
         "denials": [d.get("tool_name") for d in (result or {}).get("permission_denials") or []],
         "subtype": (result or {}).get("subtype"), "num_turns": (result or {}).get("num_turns"),
         "reply": (result or {}).get("result"), "panel": {"refreshed": good, "why": why, "nums": nums},
         "original_untouched": before == kt.digest(kt.transcript(cwd, sid))}
    kt.log(tag, json.dumps(r)[:2500])
    return r


def main():
    args = sys.argv[1:]
    model = args[args.index("--model") + 1] if "--model" in args else "claude-haiku-5-5"
    ns = panel_ns()
    root = tempfile.mkdtemp(prefix="claude-plus-test-kacompact-")
    atexit.register(shutil.rmtree, root, True)
    marker = "kacompact" + uuid.uuid4().hex[:8]
    atexit.register(kill_marker, marker)
    kt.log("trial folder", root, "marker", marker)
    cwd = kt.make_folder(root, "T")
    h = tt.Host(cwd, str(uuid.uuid4()), model)
    path = kt.transcript(cwd, h.sid)
    res = {"root": root, "sid": h.sid, "model": model, "forks": []}
    h.start()
    try:
        if not h.ready(120):
            kt.log("prompt never drawn; screen:", h.text()[-1500:])
            return
        h.submit("Use the Bash tool once, with run_in_background set to true, to run exactly: sleep 900 # %s . Do not "
                 "wait for it, do not read its output and call no other tool. Then reply with the single word ready."
                 "\n\nReference notes, no action needed:\n%s" % (marker, kt.blob("compact" + h.sid)))
        us = kt.wait_reply(path, 2)
        time.sleep(4)
        res["status_after_turn"] = status_of(h.sid)
        kt.log("turn", json.dumps(us[-1:]), "status", res["status_after_turn"])
    finally:
        h.stop()
    if not us:
        kt.log("no reply recorded")
        return
    last = us[-1]
    context = sum(last[k] or 0 for k in ("input", "read", "write"))
    res["context"] = context
    base = vh.clean_env()
    panel_env = ns["keepalive_env"]()
    for tag, text, env in (("old-text", OLD_TEXT, panel_env),
                           ("new-text", ns["KEEPALIVE_TEXT"], panel_env),
                           ("small-window", ns["KEEPALIVE_TEXT"], dict(base, **SMALL)),
                           ("small-window-no-compact", ns["KEEPALIVE_TEXT"], dict(panel_env, **SMALL))):
        res["forks"].append(fork(ns, cwd, h.sid, last["model"], tag, text, env, context))
    res["killed"] = kill_marker(marker)
    print(json.dumps(res, indent=1, default=str)[:12000])


if __name__ == "__main__":
    main()
