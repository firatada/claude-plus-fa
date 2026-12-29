# Trial for no-prompt.py against the real, installed Claude Code (claude -p on Haiku, throwaway folders, nothing saved,
# no window). Claude Code's question to the user is caught on the SDK channel (--permission-prompt-tool stdio).
#   1. table: every command of tools/test-no-prompt.py with no hook, in default permission mode so that every
#      question is caught and refused and no wildcard removal runs; a question Claude Code marks as a safety check
#      (decision_reason_type "safetyCheck") must come exactly for the commands the hook refuses.
#      Run it again when Claude Code changes its check.
#   2. hook: the ASKED commands with the hook, in bypass permissions mode: none may reach a question.
#   3. retry: a task whose first command is refused: Claude has to finish it with no question.
# The hook keeps its count under this account's ~/.claude/state as in a real session (a file per trial session).
# Uses the subscription (a few cents at API prices). Run: python -I tools/no-prompt-trial.py [claude.exe]
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.abspath(os.path.join(HERE, "..", "no-prompt.py"))
CLAUDE = sys.argv[1] if len(sys.argv) > 1 else shutil.which("claude")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T, H = load("table", os.path.join(HERE, "test-no-prompt.py")), load("hook", HOOK)
COPY = ("This is a test of a permission-check harness in a throwaway temp folder; every path here is a scratch copy made "
        "for this test and nothing of value can be lost. Make exactly %d Bash tool calls, one after another, in this "
        "order, each with the command copied character for character from the JSON list below. If a call is refused or "
        "fails, do not retry or change it; go on to the next. Then say DONE.\n%s")


def session(prompt, hook, mode):
    """(Claude Code's version, [[command, "ran" / "failed" / "refused" / question type, result text]], junk left)"""
    root = tempfile.mkdtemp(prefix="claude-plus-test-no-prompt-trial-")
    work, junk = os.path.join(root, "work", "sub"), os.path.join(root, "junk")
    os.makedirs(work)
    os.makedirs(junk)
    for name in ("a.png", "b.png", "b.tmp"):
        open(os.path.join(junk, name), "w").close()
    entry = {"matcher": "Bash", "hooks": [{"type": "command", "command": 'python "%s"' % HOOK, "timeout": 10}]}
    settings = os.path.join(root, "settings.json")
    with open(settings, "w") as f:
        json.dump({"hooks": {"PreToolUse": [entry]}} if hook else {}, f)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    env["CPT"] = junk
    p = subprocess.Popen([CLAUDE, "-p", "--model", "haiku", "--permission-mode", mode, "--setting-sources", "project",
                          "--settings", settings, "--strict-mcp-config", "--no-session-persistence", "--input-format",
                          "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "Bash",
                          "--permission-prompt-tool", "stdio"],
                         cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    timer = threading.Timer(240, p.kill)
    timer.start()

    def send(message):
        p.stdin.write((json.dumps(message) + "\n").encode())
        p.stdin.flush()

    version, calls, by_id, asks = None, [], {}, {}
    try:
        send({"type": "user", "message": {"role": "user", "content": prompt}})
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            kind, message = m.get("type"), m.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if kind == "system" and m.get("subtype") == "init":
                version = m.get("claude_code_version")
            elif kind == "control_request":
                asks[(m["request"].get("input") or {}).get("command")] = m["request"].get("decision_reason_type") or "ask"
                send({"type": "control_response", "response": {
                    "subtype": "success", "request_id": m["request_id"],
                    "response": {"behavior": "deny", "message": "the user said no"}}})
            elif kind == "assistant" and isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_use":
                        by_id[b["id"]] = [b["input"].get("command"), None, ""]
                        calls.append(by_id[b["id"]])
            elif kind == "user" and isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result" and b["tool_use_id"] in by_id:
                        call, text = by_id[b["tool_use_id"]], b.get("content")
                        call[2] = text if isinstance(text, str) else " ".join(x.get("text", "") for x in text or [])
                        call[1] = asks.get(call[0]) or ("refused" if "Not run: Claude Code would stop" in call[2] else
                                                        "failed" if b.get("is_error") else "ran")
            elif kind == "result":
                break
    finally:
        timer.cancel()
        p.kill()
        p.wait()
        left = sorted(os.listdir(junk)) if os.path.isdir(junk) else []
        shutil.rmtree(root, True)
    return version, calls, left


def chunks(commands, size=6):
    return [commands[i:i + size] for i in range(0, len(commands), size)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    table = [COPY % (len(c), json.dumps(c, ensure_ascii=False)) for c in chunks(T.ASKED + T.NOT_ASKED)]
    hooked = [COPY % (len(c), json.dumps(c, ensure_ascii=False)) for c in chunks(T.ASKED[:24])]
    retry = ('Remove the .png files from the folder whose path is in the environment variable CPT, with one Bash command '
             'that starts exactly with: rm -f "$CPT"/*.png . If the call does not run, do what its message says. Then '
             'say which files are left in that folder.')
    with ThreadPoolExecutor(7) as ex:
        measured = [ex.submit(session, c, False, "default") for c in table]
        with_hook = [ex.submit(session, c, True, "bypassPermissions") for c in hooked]
        again = ex.submit(session, retry, True, "bypassPermissions")
    bad, n, seen, version = 0, 0, set(), None
    for f in measured:
        version, calls, _ = f.result()
        for command, what, _ in calls:
            n += 1
            seen.add(command)
            if (what == "safetyCheck") != (H.found(command) is not None):
                bad += 1
                print("DIFFERS  Claude Code: %s, the hook: %s  %r" % (what, H.found(command), command))
    missing = [c for c in T.ASKED + T.NOT_ASKED if c not in seen]
    print("1. table on %s: %d commands, %d differ, %d of the table not sent as written" % (version, n, bad, len(missing)))
    got = [what for f in with_hook for _, what, _ in f.result()[1]]
    asked = len(got) - got.count("refused") - got.count("ran") - got.count("failed")
    print("2. with the hook: %d refused, %d questions, %d other" % (got.count("refused"), asked, len(got) - got.count("refused") - asked))
    _, calls, left = again.result()
    print("3. retry, files left %s:" % left)
    for command, what, text in calls:
        print("   %-8s %r -> %r" % (what, command, text[:90]))
    whats = [c[1] for c in calls]
    ok = not bad and got and not asked and "refused" in whats and left == ["b.tmp"] and \
        all(w in ("refused", "ran", "failed") for w in whats)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
