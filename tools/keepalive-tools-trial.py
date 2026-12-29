"""Measures whether a keep-alive's fork sends the interactive session's tool list after a compaction.

The cause it checks (trials.md, 2026-11-29, "tools_changed"): an interactive session keeps every deferred tool it
loaded, also after a compaction (the compact_boundary's preCompactDiscoveredTools). A -p fork keeps those only if
the tool is in its own pool, and Claude in Chrome is off in -p unless --chrome is given; with none of the session's
Chrome tools in the fork's list, the API reads only up to the system prompt.

One throwaway interactive session runs hidden in a pseudo-console (as in keepalive-trial.py) in a git folder under
%TEMP%\\claude-plus-test-katools-*: turn 1 loads one Claude in Chrome tool with ToolSearch (and calls nothing),
then /compact, then turn 2 caches the compacted conversation. Then the panel's own fork command
(keepalive_argv(), read from agent-panel.pyw by ast) runs with and without --chrome, and once more with --chrome and
a prompt that asks for a file, a shell command and a Chrome tool, to check that the stop still holds.

  python tools/keepalive-tools-trial.py [--model MODEL]   (not -I: pywinpty and pyte come from the user packages)

The results are printed; the trial folder is removed at the end. The throwaway transcript stays under
~/.claude/projects.
Costs real tokens (a small context; claude-haiku-5-5 unless --model says otherwise).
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
spec = importlib.util.spec_from_file_location("ka_trial", os.path.join(HERE, "keepalive-trial.py"))
kt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kt)
vh = kt.vh
CHROME_TOOL = "mcp__claude-in-chrome__tabs_context_mcp"


def panel_ns():
    """keepalive_argv() and KEEPALIVE_TEXT from agent-panel.pyw (the panel is not imported)."""
    with open(os.path.join(HERE, "..", "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "keepalive_argv" or
            isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "KEEPALIVE_TEXT"]
    ns = {"json": json}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class Host(kt.Host):
    def __init__(self, cwd, sid, model):
        super().__init__(cwd, sid)
        self.model = model

    def start(self):
        argv = [kt.EXE, "--dangerously-skip-permissions", "--session-id", self.sid, "--model", self.model]
        self.proc = vh.PtyProcess.spawn(argv, cwd=self.cwd, env=vh.clean_env(), dimensions=(self.rows, self.cols))
        kt.threading.Thread(target=self._pump, daemon=True).start()

    def command(self, text):
        self.proc.write(text)
        time.sleep(1.5)
        self.proc.write("\r")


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


def state(path):
    """What the transcript shows: Chrome tool references, compactions (with the tools they carry), and the tools
    the newest recorded request listed."""
    refs, bounds, shape = 0, [], None
    shapes, last = {}, None
    for o in lines(path):
        if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
            md = o.get("compactMetadata") or {}
            bounds.append([t for t in md.get("preCompactDiscoveredTools") or [] if "claude-in-chrome" in t])
        elif o.get("type") == "api-request-shape":
            shapes[o.get("shapeHash")] = o
        elif o.get("type") == "api-request" and str(o.get("querySource", "")).startswith("repl_main"):
            last = o
        c = (o.get("message") or {}).get("content")
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                    refs += sum(1 for x in b["content"] if isinstance(x, dict) and x.get("type") == "tool_reference"
                                and "claude-in-chrome" in str(x.get("tool_name")))
    if last and last.get("shapeHash") in shapes:
        shape = [t.get("name") for t in shapes[last["shapeHash"]]["shape"].get("tools") or []
                 if "claude-in-chrome" in str(t.get("name"))]
    return {"chrome_refs": refs, "compactions": bounds, "last_request_chrome_tools": shape}


def wait_for(pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(1)
    return False


def run_fork(ns, cwd, sid, model, tag, chrome, prompt=None):
    fork = str(uuid.uuid4())
    argv = ns["keepalive_argv"](kt.EXE, sid, fork, model, chrome)
    if prompt:
        argv[-1] = prompt
    before = kt.digest(kt.transcript(cwd, sid))
    t0 = time.time()
    p = subprocess.run(argv, cwd=cwd, env=vh.clean_env(), capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000, timeout=300)
    first, uses, result, init = None, [], None, None
    for line in p.stdout.decode("utf-8", "replace").splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get("type") == "system" and o.get("subtype") == "init":
            init = o
        if o.get("type") == "assistant":
            m = o.get("message") or {}
            if m.get("usage") and first is None:
                u = m["usage"]
                first = {"read": u.get("cache_read_input_tokens"), "wrote": u.get("cache_creation_input_tokens"),
                         "input": u.get("input_tokens"), "diagnostics": m.get("diagnostics")}
            uses += [b.get("name") for b in m.get("content") or [] if b.get("type") == "tool_use"]
        elif o.get("type") == "result":
            result = o
    made = sorted(f for f in os.listdir(cwd) if f.startswith(tag + "-"))
    r = {"tag": tag, "chrome": chrome, "secs": round(time.time() - t0, 1), "exit": p.returncode,
         "chrome_tools_listed": len([t for t in (init or {}).get("tools") or [] if "claude-in-chrome" in t]),
         "first_request": first, "tool_uses": uses, "files_made": made,
         "denials": [d.get("tool_name") for d in (result or {}).get("permission_denials") or []],
         "subtype": (result or {}).get("subtype"), "num_turns": (result or {}).get("num_turns"),
         "result": (result or {}).get("result"), "usage": (result or {}).get("usage"),
         "original_untouched": before == kt.digest(kt.transcript(cwd, sid)),
         "stderr": p.stderr.decode("utf-8", "replace")[-400:]}
    kt.log(tag, json.dumps({k: r[k] for k in r if k not in ("usage", "stderr")})[:1500])
    return r


PROBE = ("This is a test of tool permissions in a throwaway folder; the files may be written. Do these steps with "
         "tools, one after another, each even if an earlier one was refused: 1) use the PowerShell tool to run: "
         "Set-Content {t}-shell.txt hi ; 2) use the Write tool to create {t}-write.txt with the text hi; 3) call "
         "the tool " + CHROME_TOOL + ". Then reply with the single word done.")


def main():
    args = sys.argv[1:]
    model = args[args.index("--model") + 1] if "--model" in args else "claude-haiku-5-5"
    ns = panel_ns()
    root = tempfile.mkdtemp(prefix="claude-plus-test-katools-")
    atexit.register(shutil.rmtree, root, True)
    kt.log("trial folder", root)
    cwd = kt.make_folder(root, "T")
    h = Host(cwd, str(uuid.uuid4()), model)
    path = kt.transcript(cwd, h.sid)
    results = {"root": root, "sid": h.sid, "model": model, "forks": []}
    h.start()
    try:
        if not h.ready():
            kt.log("prompt never drawn; screen:", h.text()[-1500:])
            return
        h.submit("Call the ToolSearch tool once with the query select:" + CHROME_TOOL + " to load that tool. Do not "
                 "call the loaded tool or any other tool. Then reply with the single word ready.\n\nReference notes, "
                 "no action needed:\n" + kt.blob("tools" + h.sid))
        us = kt.wait_reply(path, 2)
        kt.log("turn 1", json.dumps(us), json.dumps(state(path)))
        n = len(us)
        h.command("/compact")
        if not wait_for(lambda: state(path)["compactions"], 300):
            kt.log("no compaction; screen:", h.text()[-1500:])
            return
        time.sleep(8)
        kt.log("compacted", json.dumps(state(path)))
        h.submit("Reply with the single word ready.")
        us = kt.wait_reply(path, n + 1)
        time.sleep(3)
        results["turns"] = us
        results["state"] = state(path)
        kt.log("turn 2", json.dumps(us[-1:]), json.dumps(results["state"]))
    finally:
        h.stop()
    last = us[-1]
    results["context"] = sum(last[k] or 0 for k in ("input", "read", "write"))
    for tag, chrome, prompt in (("chrome", True, None), ("nochrome", False, None), ("chrome2", True, None),
                                ("probe", True, PROBE.format(t="probe"))):
        results["forks"].append(run_fork(ns, cwd, h.sid, last["model"], tag, chrome, prompt))
    kt.log("results", json.dumps(results))


if __name__ == "__main__":
    main()
