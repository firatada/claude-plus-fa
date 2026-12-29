# One real check of a session started from New Folder… with its typed name (memory/new-session.md § The name typed in
# New Folder…): agent-panel.pyw's own make_folder() -> start_new() -> open_session() (taken out by ast) make a folder
# under a throwaway claude-plus-test- folder in %TEMP% and start the real cmd.exe and the real Claude Code in it, with
# the name given as --name through cmd. The only changes: the console has no window (CREATE_NO_WINDOW in place of
# CREATE_NEW_CONSOLE, so nothing appears or takes focus) and the trust flag is not written (folders under the profile
# are trusted on this PC already). Read: the session file Claude Code writes for the id the panel chose (name,
# nameSource), the console's title (AttachConsole + GetConsoleTitleW) and the prompt's top rule (the panel's
# console_rows()). Then the console is ended (taskkill /T) and the folder removed; the session never had a prompt, so
# it leaves no transcript. The panel lists nothing under a claude-plus-test- folder.
# Run: python -I tools/name-launch-trial.py
import ast, ctypes, ctypes.wintypes as wt, json, sys, os, re, shlex, shutil, subprocess, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SESSIONS = os.path.join(os.path.expanduser("~"), ".claude", "sessions")
NAME = "Quiet Garden & Notes (100%)"
NAMES = {"clean", "open_session", "folder_name", "wsl_folder", "new_way", "start_new", "make_folder", "name_problem",
         "BAD_CHARS", "RESERVED", "NEW", "RESUME", "KEEP_OPEN", "NAME_VAR", "WSL_UNC", "CREATE_NEW_CONSOLE",
         "CREATE_NO_WINDOW"}


def panel_functions(names):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    found = {n.name for n in body if isinstance(n, ast.FunctionDef)} | \
            {t.id for n in body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    assert found >= set(names), set(names) - found
    return body


def panel_rename():
    """The panel's § Rename block (console_rows(), screen_prompt_text()), as rename-console-trial.py cuts it out."""
    src = open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8").read()
    a, b = src.index("# ---------- Rename:"), src.index("\ndef session_procs(")
    ns = {"ctypes": ctypes, "wt": wt, "json": json, "os": os, "re": re, "time": time, "threading": threading,
          "console_lock": threading.Lock(), "CLAUDE": os.path.expanduser("~/.claude")}
    exec(compile(src[a:b], "agent-panel.pyw", "exec"), ns)
    return ns


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True).stdout
    return str(pid) in out


def console_title(pid):
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FreeConsole()
    if not k32.AttachConsole(pid):
        return None
    try:
        buf = ctypes.create_unicode_buffer(512)
        k32.GetConsoleTitleW(buf, 512)
        return buf.value
    finally:
        k32.FreeConsole()


def session_of(sid):
    for n in os.listdir(SESSIONS):
        if n.endswith(".json"):
            try:
                with open(os.path.join(SESSIONS, n), encoding="utf-8") as f:
                    o = json.load(f)
            except (OSError, ValueError):
                continue
            if o.get("sessionId") == sid:
                return o
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # the title starts with Claude Code's ✳
    P = panel_rename()
    ns = {"os": os, "re": re, "shlex": shlex, "subprocess": subprocess, "uuid": __import__("uuid"),
          "trust_folder": lambda folder: None, "claude_in": lambda d: False,
          "clean_env": lambda: {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))},
          "ok": lambda t: {"t": t, "err": False}, "err": lambda t: {"t": t, "err": True}}
    exec(compile(ast.Module(body=panel_functions(NAMES), type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    ns["CREATE_NEW_CONSOLE"] = ns["CREATE_NO_WINDOW"]  # no window on the desktop, nothing focused
    tmp = tempfile.mkdtemp(prefix="claude-plus-test-namelaunch-")
    got, proc, pid = {}, None, None
    try:
        t0 = time.time()
        r = ns["make_folder"](tmp, NAME, fresh=lambda sid, name, cwd, distro, p: got.update(sid=sid, card=name, p=p))
        proc = got.get("p")
        print("answer:", r, "| card title:", got.get("card"))
        o = None
        while time.time() - t0 < 40 and not (o and o.get("status") == "idle"):
            o = session_of(got["sid"])
            time.sleep(0.3)
        print("session file after %.1f s:" % (time.time() - t0),
              {k: (o or {}).get(k) for k in ("name", "nameSource", "status", "cwd", "version")})
        time.sleep(2)
        pid = (o or {}).get("pid")
        print("console title:", console_title(pid) if pid else None)
        rows = P["console_rows"](pid) if pid else None
        print("prompt rule:", [x.strip() for x in rows or [] if x.strip().startswith("─") and NAME in x][-1:])
        print("prompt empty:", (P["screen_prompt_text"](rows) if rows else None))
        print("transcript written:", any(f.startswith(got["sid"]) for _, _, fs in os.walk(
            os.path.join(os.path.expanduser("~"), ".claude", "projects")) for f in fs))
    finally:
        if proc:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        time.sleep(1)
        if pid:
            print("Claude Code still running after taskkill:", alive(pid))
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
