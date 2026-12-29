"""Measures whether the panel's keep-alive reads the cache of a session whose folder is inside WSL.

Such a card's folder reads \\\\wsl.localhost\\<distro>\\...; on the maintainer's PC every one of them is Windows' own
Claude Code run in that folder through its UNC path (its transcript is under ~/.claude/projects/--wsl-localhost-*,
and the distro has no claude of its own), so the cache was written by Windows' Claude Code and the panel's fork
runs from Windows too, in the UNC folder (Panel.keep_alive()).

One throwaway interactive session (hidden pseudo-console, no window) runs Windows' Claude Code in
\\\\wsl.localhost\\<distro>\\tmp\\claude-plus-test-kawsl-*\\T and answers one turn with enough context to cache;
then the panel's own fork command (keepalive_argv(), read from agent-panel.pyw by ast, with --chrome as
chrome_default() gives it) runs in that UNC folder twice, and keepalive_outcome() judges each. It also says whether
the distro has a claude of its own (the only way a fork could run inside WSL).

  python tools/keepalive-wsl-trial.py [--distro NAME] [--model MODEL]   (not -I: pywinpty and pyte)

Needs the distro already running (it is never started here). The folder is removed at the end; the throwaway
transcript stays under ~/.claude/projects (the panel lists no claude-plus-test- folder). Answering Claude Code's
trust question for the throwaway folder adds that folder to ~/.claude.json, as any first start in a folder does.
Costs real tokens (a small context; claude-haiku-5-5 unless --model says otherwise).
"""
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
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


def panel_ns():
    """keepalive_argv(), keepalive_outcome() and what they need, from agent-panel.pyw (the panel is not imported)."""
    import ast
    with open(os.path.join(HERE, "..", "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = {"keepalive_argv", "keepalive_outcome", "k_tokens", "KEEPALIVE_TEXT"}
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names]
    ns = {"json": json}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


def running(distro):
    out = subprocess.run(["wsl.exe", "-l", "--running", "-q"], capture_output=True, creationflags=0x08000000).stdout
    return distro.lower() in out.decode("utf-16-le", "ignore").replace("\0", "").lower().split()


def claude_inside(distro):
    r = subprocess.run(["wsl.exe", "-d", distro, "--exec", "bash", "-lic", "command -v claude"], capture_output=True,
                       stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=30)
    return r.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] if r.returncode == 0 else []


def chrome_default():
    try:
        with open(os.path.expanduser(r"~\.claude.json"), encoding="utf-8") as f:
            return json.load(f).get("claudeInChromeDefaultEnabled") is True
    except (OSError, ValueError):
        return False


def main():
    args = sys.argv[1:]
    distro = args[args.index("--distro") + 1] if "--distro" in args else "Ubuntu"
    model = args[args.index("--model") + 1] if "--model" in args else "claude-haiku-5-5"
    if not running(distro):
        kt.log("the distro", distro, "is not running; start it yourself first (this trial never starts one)")
        return
    inside = claude_inside(distro)
    kt.log("claude inside", distro, ":", inside or "none")
    ns = panel_ns()
    root = "\\\\wsl.localhost\\%s\\tmp\\claude-plus-test-kawsl-%s" % (distro, uuid.uuid4().hex[:8])
    os.makedirs(root)
    atexit.register(shutil.rmtree, root, True)
    cwd = os.path.join(root, "T")
    os.makedirs(cwd)
    with open(os.path.join(cwd, "notes.txt"), "w") as f:
        f.write("throwaway folder for the claude-plus keep-alive WSL trial\n")
    kt.log("trial folder", cwd)
    h = tt.Host(cwd, str(uuid.uuid4()), model)
    path = kt.transcript(cwd, h.sid)
    results = {"folder": cwd, "sid": h.sid, "model": model, "claude_inside": inside, "forks": []}
    h.start()
    try:
        if not h.ready(120):
            kt.log("prompt never drawn; screen:", h.text()[-1500:])
            return
        h.submit("Reply with the single word ready.\n\nReference notes, no action needed:\n" + kt.blob("wsl" + h.sid))
        us = kt.wait_reply(path, 1)
        time.sleep(3)
    finally:
        h.stop()
    if not us:
        kt.log("no reply recorded in", path)
        return
    last = us[-1]
    results["turn"] = last
    context = sum(last[k] or 0 for k in ("input", "read", "write"))
    results["context"] = context
    kt.log("turn", json.dumps(last), "context", context)
    chrome = chrome_default()
    for tag in ("fork1", "fork2"):
        r = tt.run_fork(ns, cwd, h.sid, last["model"], tag, chrome)
        u = r.get("usage") or {}
        good, why, nums = ns["keepalive_outcome"](r["exit"], json.dumps(dict(
            type="result", usage=u, result=r.get("result"), num_turns=r.get("num_turns"))), r.get("stderr"), context)
        r["panel_verdict"] = {"refreshed": good, "why": why}
        results["forks"].append(r)
        kt.log(tag, "panel verdict:", good, why, "first request:", json.dumps(r.get("first_request")))
    print(json.dumps(results, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
