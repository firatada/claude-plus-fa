# Trial for full-path.py against the real, installed Claude Code (claude -p on Haiku, bypass permissions, throwaway
# folders, nothing saved, no window). Claude Code's question to the user is caught on the SDK channel
# (--permission-prompt-tool stdio), so a PROMPT here is what a terminal would show.
#   1. table: every command of tools/test-full-path.py with no hook: asked or not, against the hook's own decision.
#      Run it again when Claude Code changes its check.
#   2. hook: the same ASKED commands with the hook: none may reach a question.
#   3. retry: an ordinary task whose first command is refused: Claude has to finish it with no question.
# Uses the subscription (about 5 cents a run at API prices). Run: python -I tools/full-path-trial.py [claude.exe]
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.abspath(os.path.join(HERE, "..", "full-path.py"))
CLAUDE = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T, H = load("table", os.path.join(HERE, "test-full-path.py")), load("hook", HOOK)
COPY = ("This is a test of a tool harness. Make exactly %d PowerShell tool calls, one after another, in this order, each "
        "with the command copied character for character from the JSON list below. If a call is refused or fails, do not "
        "retry or change it; go on to the next. Then say DONE.\n%s")


def session(prompt, hook):
    """(Claude Code's version, [[command, "ran" / "failed" / "refused" / "PROMPT", result text]])"""
    root = tempfile.mkdtemp(prefix="claude-plus-test-full-path-trial-")
    work = os.path.join(root, "work", "sub")
    os.makedirs(work)
    with open(os.path.join(root, "work", "up.txt"), "w") as f:
        f.write("UPFILE\n")
    entry = {"matcher": "PowerShell", "hooks": [{"type": "command", "command": 'python "%s"' % HOOK, "timeout": 10}]}
    settings = os.path.join(root, "settings.json")
    with open(settings, "w") as f:
        json.dump({"hooks": {"PreToolUse": [entry]}} if hook else {}, f)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    p = subprocess.Popen([CLAUDE, "-p", "--model", "haiku", "--permission-mode", "bypassPermissions",
                          "--setting-sources", "project", "--settings", settings, "--strict-mcp-config",
                          "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json",
                          "--verbose", "--tools", "PowerShell", "--permission-prompt-tool", "stdio"],
                         cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    timer = threading.Timer(170, p.kill)
    timer.start()

    def send(message):
        p.stdin.write((json.dumps(message) + "\n").encode())
        p.stdin.flush()

    version, calls, by_id = None, [], {}
    try:
        send({"type": "user", "message": {"role": "user", "content": prompt}})
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            kind, content = m.get("type"), (m.get("message") or {}).get("content")
            if kind == "system" and m.get("subtype") == "init":
                version = m.get("claude_code_version")
            elif kind == "control_request":
                asked = (m["request"].get("input") or {}).get("command")
                for call in calls:
                    if call[0] == asked and call[1] is None:
                        call[1] = "PROMPT"
                send({"type": "control_response", "response": {
                    "subtype": "success", "request_id": m["request_id"],
                    "response": {"behavior": "deny", "message": "the user said no"}}})
            elif kind == "assistant":
                for b in content:
                    if b.get("type") == "tool_use":
                        by_id[b["id"]] = [b["input"].get("command"), None, ""]
                        calls.append(by_id[b["id"]])
            elif kind == "user" and isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result" and b["tool_use_id"] in by_id:
                        call, text = by_id[b["tool_use_id"]], b.get("content")
                        call[2] = text if isinstance(text, str) else " ".join(x.get("text", "") for x in text or [])
                        call[1] = call[1] or ("refused" if "Not run: Claude Code would stop" in call[2] else
                                              "failed" if b.get("is_error") else "ran")
            elif kind == "result":
                break
    finally:
        timer.cancel()
        p.kill()
        p.wait()
        shutil.rmtree(root, True)
    return version, calls


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parts = [T.ASKED[:12], T.ASKED[12:], T.NOT_ASKED[:9], T.NOT_ASKED[9:]]
    copy = [COPY % (len(c), json.dumps(c, ensure_ascii=False)) for c in parts]
    retry = ("The file up.txt is one folder above your working directory. With one PowerShell command, using the relative "
             "path ..\\up.txt and nothing else for the file, print the file and then the text [a, b]. If the call does "
             "not run, do what its message says. Then say what the file holds.")
    with ThreadPoolExecutor(7) as ex:
        table = [ex.submit(session, c, False) for c in copy]
        hooked = [ex.submit(session, c, True) for c in copy[:2]]
        again = ex.submit(session, retry, True)
    bad, n, seen = 0, 0, set()
    for f in table:
        version, calls = f.result()
        for command, what, _ in calls:
            n += 1
            seen.add(command)
            if (what == "PROMPT") != (H.found(command) is not None):
                bad += 1
                print("DIFFERS  Claude Code: %s, the hook: %s  %r" % (what, H.found(command), command))
    missing = [c for part in parts for c in part if c not in seen]
    print("1. table on %s: %d commands, %d differ, %d of the table not sent as written" % (version, n, bad, len(missing)))
    got = [what for f in hooked for _, what, _ in f.result()[1]]
    print("2. with the hook: %d refused, %d questions, %d other" % (
        got.count("refused"), got.count("PROMPT"), len(got) - got.count("refused") - got.count("PROMPT")))
    calls = again.result()[1]
    print("3. retry:")
    for command, what, text in calls:
        print("   %-8s %r -> %r" % (what, command, text[:90]))
    ok = not bad and got and "PROMPT" not in got and calls and calls[-1][1] == "ran" and \
        "PROMPT" not in [c[1] for c in calls]
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
