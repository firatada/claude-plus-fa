# Installs the GLM fallback into the current Windows user profile. Safe to rerun.
#   glm.cmd          -> ~/.local/bin        (launches Claude Code against z.ai)
#   glm-fallback.py  -> ~/.claude/hooks     (StopFailure hook: continue on GLM or Codex; SessionStart resume and
#                                            UserPromptSubmit with --carry: a Codex record carried in by hand)
#   context-guard.py -> ~/.claude/hooks     (Stop at 90 % context, PreCompact, SessionStart compact + startup)
#   prompt-recall.py -> ~/.claude/hooks     (UserPromptSubmit: keeps the last prompt for the status line)
#   quote-reply.py   -> ~/.claude/hooks     (UserPromptSubmit: ": answer" or ":1 answer :3 answer" quotes the selections)
#   drive-pause.py   -> ~/.claude/hooks     (UserPromptSubmit + Stop, and a scheduled task while drive_pause is on:
#                                            Google Drive runs only while Claude Code is idle; off by default)
#   cp-worker.py     -> ~/.claude/hooks     (UserPromptSubmit: work on API credit while a session is on extra usage,
#                                            and Opus lead's reminder; also the worker command cp-worker and the
#                                            command cp-opus-lead, ~/.local/bin/cp-worker(.exe, .cmd), cp-opus-lead(.cmd))
#   skills/          -> ~/.claude/skills    (save-context-fa, opus-lead-fa: /save-context-fa and /opus-lead-fa;
#                                            a copy you changed is kept, ~/.claude/state/skills.json says which is ours)
#   memory-budget.py -> ~/.claude/hooks     (PostToolUse: warns when an .md written passes the budget (memory.md and
#                                            memory/*.md: the clean-up order and the memory.md rules; any other: plan the
#                                            split) or a CLAUDE.md passes 200 lines; never blocks)
#   md-children.py   -> ~/.claude/hooks     (PostToolUse on Read: names a .md file's child files, those whose Parent
#                                            line links to it, once per session; off with "child_files": false)
#   hidden-windows.py -> ~/.claude/hooks    (PreToolUse on Bash and PowerShell: asks Claude to start shells, scripts and
#                                            servers hidden, no window in the taskbar; off with "hidden_windows": false)
#   full-path.py     -> ~/.claude/hooks     (PreToolUse on PowerShell: a command with a .. path Claude Code would stop on
#                                            to ask you goes back to Claude for the full path; off with "full_paths": false)
#   no-prompt.py     -> ~/.claude/hooks     (PreToolUse on Bash and PermissionRequest on Bash and PowerShell: a command
#                                            Claude Code would stop on to ask you, even with permission prompts off,
#                                            goes back to Claude with a safe rewrite; off with "no_prompt": false)
#   statusline.py    -> ~/.claude           (bottom bar: context, 5-hour and weekly usage, last prompt)
#   agent-panel.pyw  -> ~/.claude           (every session in a list on the right edge or a strip on the top edge; starts at sign-in unless turned off in Settings)
#   agent-panel.html -> ~/.claude           (the panel's look, shown by pywebview in a WebView2 window)
#   agent-alert.html -> ~/.claude           (the alert shown when a session waits for an answer)
#   agent-shots.html -> ~/.claude           (the strip of the last three screenshots and their large preview, over every window)
#   agent-column.html -> ~/.claude          (the column of a session's running work, opened from its card's "and n more")
#   agent-panel-shots.py -> ~/.claude       (the panel keeps your screenshots: Desktop\screenshots, then the pasted-into project)
#   agent-reply.html, agent-reply.py -> ~/.claude  (the reply window under the strip: Claude's replies, your answers)
#   agent-panel-paste.py -> ~/.claude       (Ctrl+V / Alt+V paste a picture fast in a session's terminal; started by the panel)
#   agent-panel-terminals.py -> ~/.claude   (the session terminals the panel took off the taskbar, and the watchdog that shows them again)
#   agent-panel-limits.py -> ~/.claude      (Claude Code's own size limits, watched; the memory.md budget follows them)
#   agent-panel-claude-login.py -> ~/.claude  (Claude Code's own sign-in: the line when it ended or ends soon, Sign In)
#   agent-panel-servers.py -> ~/.claude     (the local servers the panel lists, their idle evidence and Close)
#   agent-panel-notes.py -> ~/.claude      (Page Notes' server on 127.0.0.1:47615, trial)
#   page-notes.js -> ~/.claude             (the Page Notes toolbar it serves)
#   agent-panel-signup.py, agent-panel-signup-texts.json, agent-signup.html -> ~/.claude  (the first-run sign-up; on unless "signup_screen" is false in claude-plus.local.json, a key the installer never writes)
#   agent-panel-report.py, agent-report.html, agent-acts.js -> ~/.claude  (Report a Bug: the form, the masked pictures, the last actions)
#   agent-panel-bugs.py -> ~/.claude        (the bug inbox, the maintainer's side; loads only with "bug_inbox" in claude-plus.local.json)
#   agent-panel-trust.py -> ~/.claude       (the trust flag Claude Code keeps per folder, set for the folders the panel opens a session in)
#   agent-panel-autostart.py -> ~/.claude   (the sign-in entry: written here and by the switch in the panel's Settings)
#   agent-voice-host.py -> ~/.claude        (Space held in an answer box: Claude Code's own hold-to-talk in a hidden Claude Code)
#   agent-panel-update.py -> ~/.claude      (the in-app update: the check, the download, the updater; it holds MANIFEST,
#                                            the list of every file above and where it goes, which this installer reads)
#   VERSION          -> ~/.claude/claude-plus-fa.version  (the version this copy is)
#   Field Agents.lnk -> the user's Desktop  (starts the panel, or brings the running one up; replaces Agent Panel.lnk)
#   settings.json    <- the hook entries and statusLine (backed up first)
#   z.ai key file    -> ~/.claudex/profiles/glm/.env (created with a placeholder if missing)
#   Windows Terminal -> "copyOnSelect": true in each settings file, once (copy_on_select.py; the record in
#                       ~/.claude/state/copy-on-select.json keeps a later reinstall from undoing your choice)
#   Windows Terminal -> the warning before a paste over 5 KiB off in each settings file, once (paste_warning.py,
#                       installed with copy_on_select.py beside the panel, which offers the switch in its Settings;
#                       the record in ~/.claude/state/large-paste.json keeps a later reinstall from undoing your choice)
#   keybindings.json -> "ctrl+x ctrl+k": null in the Chat context, once: Claude Code's shortcut that stops every
#                       background agent off, Escape untouched (kill_key(); the record in
#                       ~/.claude/state/stop-agents-key.json keeps a later reinstall or update from undoing your choice)
#   Windows Terminal -> { "id": null, "keys": "ctrl+shift+w" } in each settings file's "keybindings", once: the key
#                       that closes a pane, and with it a session's tab, off (close_key(); the record in
#                       ~/.claude/state/close-tab-key.json keeps a later reinstall or update from undoing your choice)
import ctypes, hashlib, importlib.util, json, os, shutil, stat, subprocess, sys, time, winreg

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
BIN = os.path.join(HOME, ".local", "bin")
CLAUDE_DIR = os.path.join(HOME, ".claude")
HOOKS = os.path.join(CLAUDE_DIR, "hooks")
SETTINGS = os.path.join(CLAUDE_DIR, "settings.json")
KEY_FILE = os.path.join(HOME, ".claudex", "profiles", "glm", ".env")
PLACEHOLDER = "PASTE_YOUR_KEY_HERE"
HOOK_TIMEOUT = 3600  # the Yes/No dialog waits inside the hook
PANEL = os.path.join(CLAUDE_DIR, "agent-panel.pyw")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SHORTCUT = "Field Agents.lnk"  # on the user's Desktop
OLD_SHORTCUTS = ("Agent Panel.lnk",)  # the same icon under the panel's earlier name
SKILLS_RECORD = os.path.join(CLAUDE_DIR, "state", "skills.json")  # every text claude-plus wrote into a shipped skill


def remove_tree(path):
    """A folder deleted whole, read-only parts too: copytree gives the copy its source's read-only
    flag, and shutil.rmtree cannot delete a read-only folder, so a reinstall then failed to copy."""
    def again(func, p, _):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, **({"onexc": again} if sys.version_info >= (3, 12) else {"onerror": again}))


def manifest():
    """agent-panel-update.py's MANIFEST: (source in this folder, destination under the home, "early" or "panel")."""
    spec = importlib.util.spec_from_file_location("agent_panel_update", os.path.join(HERE, "agent-panel-update.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.MANIFEST


def put(when):
    """Copies every MANIFEST entry of that kind into place (a folder replaced whole) and says what went where."""
    done = {}
    for src, dest, kind in manifest():
        if kind != when:
            continue
        to = os.path.join(HOME, *dest.split("/"))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        if os.path.isdir(os.path.join(HERE, src)):
            if os.path.exists(to):  # replaced whole, so strips of an earlier mascot do not linger
                remove_tree(to)
            shutil.copytree(os.path.join(HERE, src), to)
        else:
            shutil.copy2(os.path.join(HERE, src), to)
        done.setdefault(os.path.dirname(to), []).append(os.path.basename(to))
    for folder, names in done.items():
        print("copied  %s -> %s" % (", ".join(names), folder))


def digest(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def put_skills():
    """The skills behind the commands that come with claude-plus (MANIFEST "skill"), each file into
    ~/.claude/skills/<name>/. A copy the user changed is kept, as the installer keeps a setting the user chose:

        for each file of each shipped skill:
            installed = the file there now
            if it is missing, already the shipped text, or exactly a text claude-plus wrote there before
               (SKILLS_RECORD keeps every one, so an older release's copy or a rolled-back update still counts as ours):
                write the shipped text and add it to the record
            else: keep it (the user's own) and say so
    """
    record = {}
    try:
        with open(SKILLS_RECORD, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        pass
    record = record if isinstance(record, dict) else {}
    for src, dest, kind in manifest():
        if kind != "skill":
            continue
        name, wrote = os.path.basename(dest), False
        for root, _, files in os.walk(os.path.join(HERE, src)):
            for n in files:
                rel = os.path.relpath(os.path.join(root, n), os.path.join(HERE, src)).replace("\\", "/")
                key, new = name + "/" + rel, digest(os.path.join(root, n))
                to = os.path.join(HOME, *dest.split("/"), *rel.split("/"))
                have, ours = digest(to), record.get(key) if isinstance(record.get(key), list) else []
                if have is not None and have != new and have not in ours:
                    print("kept    your own %s (it differs from the one claude-plus ships)" % to)
                    continue
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.copyfile(os.path.join(root, n), to)
                record[key] = ours + ([new] if new not in ours else [])
                wrote = True
        if wrote:
            print("copied  %s -> %s" % (name, os.path.dirname(os.path.join(HOME, *dest.split("/")))))
    os.makedirs(os.path.dirname(SKILLS_RECORD), exist_ok=True)
    with open(SKILLS_RECORD + ".tmp", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)
    os.replace(SKILLS_RECORD + ".tmp", SKILLS_RECORD)


WORKER_EXE = os.path.join(BIN, "cp-worker.exe")
# what cp-worker.exe runs: the installed cp-worker.py, with the arguments it was given
WORKER_MAIN = ("import os, runpy, sys\n"
               "script = os.path.join(os.path.expanduser('~'), '.claude', 'hooks', 'cp-worker.py')\n"
               "sys.argv = [script] + sys.argv[1:]\n"
               "runpy.run_path(script, run_name='__main__')\n")


def launcher_exe(dest, main_code, python=None):
    """Writes an .exe that runs `main_code` with this Python in the folder it is started from, the way pip makes its
    console scripts: pip's own launcher (distlib's t64.exe, t64-arm.exe or t32.exe), a #! line naming python.exe,
    and a zip holding __main__.py. PowerShell and cmd pick name.exe before name.cmd, and an .exe keeps a UNC folder
    (\\\\wsl.localhost\\...) as its current folder, where cmd.exe falls back to the Windows folder. True when written."""
    import io, platform, zipfile
    try:
        import pip._vendor.distlib as distlib
    except ImportError:
        return False
    arm = platform.machine().upper() in ("ARM64", "AARCH64")
    name = "t64-arm.exe" if arm else "t64.exe" if sys.maxsize > 2 ** 32 else "t32.exe"
    python = python or sys.executable
    if os.path.basename(python).lower() == "pythonw.exe":  # the worker prints its report: the console Python
        python = os.path.join(os.path.dirname(python), "python.exe")
    try:
        with open(os.path.join(os.path.dirname(distlib.__file__), name), "rb") as f:
            launcher = f.read()
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("__main__.py", main_code)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest + ".tmp", "wb") as f:
            f.write(launcher + b'#!"' + python.encode("utf-8") + b'"\r\n' + z.getvalue())
        os.replace(dest + ".tmp", dest)
        return True
    except OSError:
        return False


def worker_exe():
    """~/.local/bin/cp-worker.exe, so cp-worker called from PowerShell keeps the caller's folder, a UNC one too."""
    if launcher_exe(WORKER_EXE, WORKER_MAIN):
        print("wrote   %s" % WORKER_EXE)
    elif os.path.exists(WORKER_EXE):  # a worker running now holds it; the copy there is the same launcher
        print("kept    %s (in use)" % WORKER_EXE)
    else:
        print("WARNING could not write %s (pip's launcher not found); cp-worker still works through cp-worker.cmd, "
              "but not from a \\\\wsl.localhost folder in PowerShell (use Git Bash there)" % WORKER_EXE)


def copy_files():
    put("early")  # glm.cmd, the hooks, the status line
    worker_exe()  # cp-worker.exe beside cp-worker.cmd
    put_skills()  # /save-context-fa, /opus-lead-fa


def ensure_on_path():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_READ | winreg.KEY_WRITE) as k:
        try:
            value, kind = winreg.QueryValueEx(k, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        parts = [p for p in value.split(";") if p]
        if any(os.path.normcase(os.path.expandvars(p).rstrip("\\")) == os.path.normcase(BIN)
               for p in parts):
            print("ok      %s is on the user PATH" % BIN)
            return
        winreg.SetValueEx(k, "Path", 0, kind, ";".join(parts + [BIN]))
    # tell running programs the environment changed (new terminals pick it up)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, None)
    print("added   %s to the user PATH (open a new terminal)" % BIN)


def put_hook(settings, event, matcher, script, args="", timeout=None):
    """Add one hook entry for `script args`, replacing any earlier copy of that same entry."""
    def ours(cmd):
        return script in cmd and cmd.rstrip().endswith(('" ' + args) if args else '"')
    entries = settings.setdefault("hooks", {}).setdefault(event, [])
    entries[:] = [e for e in entries
                  if not any(ours(h.get("command", "")) for h in e.get("hooks", []))]
    hook = {"type": "command", "command": ('python "%s" %s' % (os.path.join(HOOKS, script), args)).strip()}
    if timeout:
        hook["timeout"] = timeout
    entry = {"hooks": [hook]}
    if matcher:
        entry = {"matcher": matcher, **entry}
    entries.append(entry)


def register_hook():
    raw, settings = "", {}
    if os.path.exists(SETTINGS):
        raw = open(SETTINGS, encoding="utf-8", newline="").read()
        settings = json.loads(raw)
        shutil.copy2(SETTINGS, SETTINGS + ".before-claude-plus")
    put_hook(settings, "StopFailure", "rate_limit", "glm-fallback.py", timeout=HOOK_TIMEOUT)
    put_hook(settings, "Stop", None, "context-guard.py", "stop", timeout=10)
    put_hook(settings, "PreCompact", None, "context-guard.py", "precompact", timeout=10)
    put_hook(settings, "SessionStart", "compact", "context-guard.py", "resumed", timeout=10)
    put_hook(settings, "SessionStart", "startup|clear", "context-guard.py", "started", timeout=10)
    put_hook(settings, "UserPromptSubmit", None, "prompt-recall.py", timeout=10)
    put_hook(settings, "UserPromptSubmit", None, "quote-reply.py", timeout=10)
    # a Codex record carried into a session resumed or typed into by hand (glm-fallback.py carry_hook())
    put_hook(settings, "SessionStart", "resume", "glm-fallback.py", "--carry", timeout=30)
    put_hook(settings, "UserPromptSubmit", None, "glm-fallback.py", "--carry", timeout=30)
    # the Google Drive pause (drive-pause.py): does nothing unless drive_pause is on
    put_hook(settings, "UserPromptSubmit", None, "drive-pause.py", "prompt", timeout=10)
    put_hook(settings, "Stop", None, "drive-pause.py", "stop", timeout=10)
    # work on API credit (cp-worker.py): an instruction on each prompt while the session is on extra usage
    put_hook(settings, "UserPromptSubmit", None, "cp-worker.py", "--hook", timeout=10)
    # the memory.md budget; replaces any earlier entry naming memory-budget.py, so a copy registered by hand
    # before this one shipped is not doubled
    put_hook(settings, "PostToolUse", "Edit|Write|MultiEdit|Bash|PowerShell", "memory-budget.py", timeout=10)
    # a doc's child files named when Claude reads it (md-children.py): does nothing when child_files is false
    put_hook(settings, "PostToolUse", "Read", "md-children.py", timeout=10)
    # no stray console windows from Claude's own commands (hidden-windows.py): does nothing when hidden_windows is false
    put_hook(settings, "PreToolUse", "Bash|PowerShell", "hidden-windows.py", timeout=10)
    # no question from Claude Code about a .. path (full-path.py): does nothing when full_paths is false
    put_hook(settings, "PreToolUse", "PowerShell", "full-path.py", timeout=10)
    # no safety-check question from Claude Code (no-prompt.py): the two checks it matches before the question, every
    # other question as it comes in bypass permissions mode; does nothing when no_prompt is false
    put_hook(settings, "PreToolUse", "Bash", "no-prompt.py", timeout=10)
    put_hook(settings, "PermissionRequest", "Bash|PowerShell", "no-prompt.py", timeout=10)

    # The status line is yours to change: set it only when there is none, or it is ours.
    current = (settings.get("statusLine") or {}).get("command", "")
    if not current or "statusline.py" in current:
        settings["statusLine"] = {"type": "command", "padding": 0,
                                  "command": 'python "%s"' % os.path.join(CLAUDE_DIR, "statusline.py")}
        status_note = "ok      statusLine set"
    else:
        status_note = ("SKIPPED statusLine: you already have one (%s); the context warning "
                       "needs ours, so it stays silent" % current)

    nl = "\r\n" if "\r\n" in raw else "\n"
    with open(SETTINGS, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(settings, indent=2, ensure_ascii=False).replace("\n", nl) + nl)
    print("ok      hooks registered in %s: StopFailure, Stop, PreCompact, SessionStart(compact, startup|clear, resume), UserPromptSubmit, PreToolUse, PermissionRequest, PostToolUse"
          % SETTINGS)
    print(status_note)


def terminal_copy():
    """Windows Terminal's copyOnSelect on, so a selection is on the clipboard for a ":" reply (quote-reply.py).
    Once per settings file: a file set up before is left as the user has it (copy_on_select.py)."""
    sys.path.insert(0, HERE)
    import copy_on_select
    found = copy_on_select.files()
    if not found:
        print("note    no Windows Terminal settings file found; in another terminal press Ctrl+C after selecting "
              "a passage to reply to")
    for line in copy_on_select.apply(found):
        print(line)


def terminal_paste():
    """Windows Terminal's warning before a paste over 5 KiB off, so Send to Session's long answers go in at once.
    Once per settings file: a file set up before is left as the user has it (paste_warning.py)."""
    spec = importlib.util.spec_from_file_location("paste_warning", os.path.join(HERE, "paste_warning.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for line in mod.apply_default():
        print(line)


# ----- Claude Code's shortcut that stops every background agent, turned off once per machine -----
# Ctrl+X Ctrl+K (chat:killAgents) stops all of a session's background subagents; pressed by mistake it throws away
# their work, so claude-plus unbinds it ("ctrl+x ctrl+k": null in the Chat context). Escape is left alone. Done once:
# the record says it was done, so a user who binds it again keeps it through every reinstall and update. A binding
# the user already has for that key or that action wins and is only recorded. uninstall.py calls kill_key_restore().
KEYBINDINGS = os.path.join(CLAUDE_DIR, "keybindings.json")
KILL_KEY, KILL_ACTION, KILL_CONTEXT = "ctrl+x ctrl+k", "chat:killAgents", "Chat"
KILL_RECORD = os.path.join(CLAUDE_DIR, "state", "stop-agents-key.json")
KEYBINDINGS_SKELETON = {"$schema": "https://www.schemastore.org/claude-code-keybindings.json",
                        "$docs": "https://code.claude.com/docs/en/keybindings"}


def key_norm(k):
    """A keystroke as one spelling: lower case, one space between chord steps, "control" as "ctrl"."""
    return " ".join("+".join("ctrl" if p == "control" else p for p in step.split("+"))
                    for step in str(k).lower().split())


def keybindings_read(path):
    """The file as a dict with a "bindings" list, or a ValueError saying why it cannot be used."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    if not isinstance(data.get("bindings", []), list):
        raise ValueError('"bindings" is not a list')
    data.setdefault("bindings", [])
    return data


def keybindings_write(path, data):
    with open(path, "w", encoding="utf-8") as f:  # in place, so a linked file stays linked
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def kill_key_users(data):
    """Why the user's file already decides this shortcut, or None: the key bound (to anything, or null) in the Chat
    context, or the action bound to any key in any context."""
    for block in data["bindings"]:
        b = block.get("bindings") if isinstance(block, dict) else None
        if not isinstance(b, dict):
            continue
        for k, v in b.items():
            if block.get("context") == KILL_CONTEXT and key_norm(k) == KILL_KEY:
                return "already set by you (%s: %s)" % (k, json.dumps(v))
            if v == KILL_ACTION:
                return "already set by you (%s on %s)" % (KILL_ACTION, k)
    return None


def kill_key(path=KEYBINDINGS, record=KILL_RECORD):
    """Claude Code's stop-all-agents shortcut unbound, once per machine. Returns the line to print."""
    if os.path.exists(record):
        return "ok      stop-agents shortcut (Ctrl+X Ctrl+K): left as you have it (set up once already)"
    created = not os.path.exists(path)
    try:
        data = dict(KEYBINDINGS_SKELETON, bindings=[]) if created else keybindings_read(path)
    except (OSError, ValueError, UnicodeError) as e:
        return "SKIPPED stop-agents shortcut: %s cannot be read (%s); left as it is" % (path, e)
    mine = kill_key_users(data)
    note = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "path": path}
    if mine:
        note.update(added=False, why=mine)
        line = "ok      stop-agents shortcut (Ctrl+X Ctrl+K): %s in %s" % (mine, path)
    else:
        chat = [b for b in data["bindings"]
                if isinstance(b, dict) and b.get("context") == KILL_CONTEXT and isinstance(b.get("bindings"), dict)]
        if chat:
            chat[0]["bindings"][KILL_KEY] = None
        else:
            data["bindings"].append({"context": KILL_CONTEXT, "bindings": {KILL_KEY: None}})
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if not created and not os.path.exists(path + ".before-claude-plus"):
                shutil.copy2(path, path + ".before-claude-plus")
            keybindings_write(path, data)
        except OSError as e:
            return "SKIPPED stop-agents shortcut: %s could not be written (%s)" % (path, e)
        note.update(added=True, created=created, block="existing" if chat else "new")
        line = ("ok      stop-agents shortcut (Ctrl+X Ctrl+K) turned off in %s (once; Escape still stops; bind it "
                "again there and it stays)" % path)
    os.makedirs(os.path.dirname(record), exist_ok=True)
    with open(record, "w", encoding="utf-8") as f:
        json.dump(note, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return line


def kill_key_restore(path=KEYBINDINGS, record=KILL_RECORD):
    """uninstall.py: the entry kill_key() added taken out again while it is still null in a Chat block (its block too
    when it made it and nothing else is left, the file too when it made it and nothing else is left), and the record
    dropped. Changed by the user since: left, record kept, so a reinstall does not add it again. Returns the lines."""
    try:
        with open(record, encoding="utf-8") as f:
            note = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(note, dict) or not note.get("added"):
        return []
    try:
        data = keybindings_read(path)
    except FileNotFoundError:
        os.remove(record)
        return []
    except (OSError, ValueError, UnicodeError) as e:
        return ["SKIPPED stop-agents shortcut: %s cannot be read (%s); left as it is" % (path, e)]
    for block in data["bindings"]:
        b = block.get("bindings") if isinstance(block, dict) else None
        if not isinstance(b, dict) or block.get("context") != KILL_CONTEXT:
            continue
        hit = [k for k, v in b.items() if key_norm(k) == KILL_KEY and v is None]
        if hit:
            del b[hit[0]]
            if not b and note.get("block") == "new":
                data["bindings"].remove(block)
            break
    else:
        return ["kept    stop-agents shortcut as you set it in %s" % path]
    try:
        if note.get("created") and not data["bindings"] and set(data) <= set(KEYBINDINGS_SKELETON) | {"bindings"}:
            os.remove(path)
            gone = "deleted %s (claude-plus made it; nothing else was in it)" % path
        else:
            keybindings_write(path, data)
            gone = "restored stop-agents shortcut (Ctrl+X Ctrl+K) in %s" % path
    except OSError as e:
        return ["SKIPPED stop-agents shortcut: %s could not be written (%s)" % (path, e)]
    os.remove(record)
    return [gone]


# ----- Windows Terminal's Ctrl+Shift+W, which closes a session's tab, turned off once per settings file -----
# Ctrl+Shift+W is Windows Terminal's closePane: it closes the pane, the last pane its tab, the last tab the window,
# with no question, so one slip ends a Claude session's terminal. claude-plus adds { "id": null, "keys":
# "ctrl+shift+w" } to the root "keybindings" array (Windows Terminal 1.21 on; the key then goes to the program in the
# tab instead), once per settings file: the record says which files were done, so a user who binds it again keeps it.
# A binding the user already has for that key, in "keybindings" or "actions", wins and is only recorded. The file is
# JSON with comments: the entry goes in as text (copy_on_select.py's reader), every other byte stays; a file that
# cannot be read that way is left as it is and said. uninstall.py calls close_key_restore().
CLOSE_KEY = "ctrl+shift+w"
CLOSE_ENTRY = '{ "id": null, "keys": "ctrl+shift+w" }'
CLOSE_RECORD = os.path.join(CLAUDE_DIR, "state", "close-tab-key.json")
CLOSE_BACKUP = ".before-claude-plus-close-tab"  # the settings file as it was before this change, next to it


def _cos():
    sys.path.insert(0, HERE)
    import copy_on_select
    return copy_on_select


def wt_loads(text):
    """Windows Terminal's settings text as Python data: comments and trailing commas dropped (ValueError if bad)."""
    C, parts = _cos(), []
    toks = list(C.tokens(text))
    for i, (kind, s, e) in enumerate(toks):
        if kind == "," and i + 1 < len(toks) and toks[i + 1][0] in "}]":
            continue
        parts.append(text[s:e])
    return json.loads(" ".join(parts))


def wt_key(k):
    """A Windows Terminal keystroke as one spelling: lower case, the modifiers in one order."""
    parts = [p.strip() for p in str(k).lower().replace(" ", "").split("+")]
    mods = sorted(set(parts[:-1]), key=lambda m: ("ctrl", "alt", "shift", "win").index(m)
                  if m in ("ctrl", "alt", "shift", "win") else 9)
    return "+".join(mods + parts[-1:])


def _keys_of(entry):
    k = entry.get("keys") if isinstance(entry, dict) else None
    return [wt_key(x) for x in ([k] if isinstance(k, str) else k if isinstance(k, list) else [])
            if isinstance(x, str)]


def close_key_users(data):
    """Why the settings file already decides Ctrl+Shift+W, or None: an entry with that key in "keybindings" or
    "actions" (the older place), whatever it does."""
    for where in ("keybindings", "actions"):
        arr = data.get(where)
        for entry in arr if isinstance(arr, list) else []:
            if CLOSE_KEY in _keys_of(entry):
                return "already set by you (%s in \"%s\")" % (json.dumps(entry, ensure_ascii=False), where)
    return None


def close_key_is_ours(entry):
    return (isinstance(entry, dict) and set(entry) == {"id", "keys"} and entry["id"] is None
            and _keys_of(entry) == [CLOSE_KEY])


def _array_items(text, vs, ve):
    """The top-level items of the array text[vs:ve] as (start, end, end of the comma after it or None)."""
    out, depth, start, end = [], 0, None, None
    for kind, s, e in _cos().tokens(text[vs:ve]):
        s, e = s + vs, e + vs
        if depth == 0:  # the array's own bracket
            depth = 1
            continue
        if depth == 1:
            if kind == ",":
                if start is not None:
                    out.append((start, end, e))
                start = None
                continue
            if kind == "]":
                break
            if start is None:
                start = s
        depth += 1 if kind in "{[" else -1 if kind in "}]" else 0
        end = e
    if start is not None:
        out.append((start, end, None))
    return out


def close_key_add(text):
    """The text with CLOSE_ENTRY as the first item of the root "keybindings" array (the member added when missing)."""
    C = _cos()
    kb = [m for m in C.members(text)[0] if m["key"] == "keybindings"]
    if not kb:
        return C.set_member(text, "keybindings", "[ %s ]" % CLOSE_ENTRY)
    m = kb[-1]
    if text[m["vs"]] != "[":
        raise ValueError('"keybindings" is not a list')
    nl = "\r\n" if "\r\n" in text else "\n"
    line = text[text.rfind("\n", 0, m["start"]) + 1:m["start"]]
    outer = line if line.strip() == "" else ""
    items = _array_items(text, m["vs"], m["ve"])
    at = m["vs"] + 1
    if not items:  # [] or [ ] : the entry on its own line
        return text[:at] + nl + outer + "    " + CLOSE_ENTRY + nl + outer + text[m["ve"] - 1:]
    first = items[0][0]
    if "\n" not in text[at:first]:  # the items on the bracket's line: the entry goes in on that line too
        return text[:at] + CLOSE_ENTRY + ", " + text[at:]
    iline = text[text.rfind("\n", 0, first) + 1:first]
    indent = iline if iline.strip() == "" else outer + "    "
    return text[:at] + nl + indent + CLOSE_ENTRY + "," + text[at:]


def close_key_remove(text, created):
    """The text with the first entry close_key_is_ours() matches taken out of "keybindings" (the member too when
    claude-plus added it and nothing else is left), or None when there is no such entry."""
    C = _cos()
    kb = [m for m in C.members(text)[0] if m["key"] == "keybindings"]
    if not kb or text[kb[-1]["vs"]] != "[":
        return None
    m = kb[-1]
    items = _array_items(text, m["vs"], m["ve"])
    for i, (s, e, comma) in enumerate(items):
        try:
            hit = close_key_is_ours(wt_loads(text[s:e]))
        except ValueError:
            hit = False
        if not hit:
            continue
        if len(items) == 1:
            new = text[:m["vs"]] + "[]" + text[m["ve"]:]
            return C.put_back(new, None, "keybindings") if created else new
        if comma is not None:
            start, end = s, comma
            line = text.rfind("\n", 0, start)
            rest = text.find("\n", end)
            if text[line + 1:start].strip() == "" and text[end:rest if rest >= 0 else len(text)].strip() == "":
                start = line - (1 if line > 0 and text[line - 1] == "\r" else 0)
            elif text[end:end + 1] == " ":
                end += 1
            return text[:start] + text[end:]
        return text[:items[i - 1][1]] + text[e:]  # the last item: the comma before it goes with it
    return None


def _close_record(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def close_key(paths=None, state=CLOSE_RECORD):
    """Windows Terminal's Ctrl+Shift+W unbound in every settings file not done before. Returns the lines to print."""
    C = _cos()
    record, lines = _close_record(state), []
    for path in C.files() if paths is None else paths:
        key = os.path.normcase(os.path.abspath(path))
        if key in record:
            lines.append("ok      tab-closing key (Ctrl+Shift+W): left as you have it in %s (set up once already)" % path)
            continue
        note = {"path": path, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        try:
            text = C.read(path)
            data = wt_loads(text)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            if not isinstance(data.get("keybindings", []), list):
                raise ValueError('"keybindings" is not a list')
            mine = close_key_users(data)
            if mine:
                note.update(added=False, why=mine)
                line = "ok      tab-closing key (Ctrl+Shift+W): %s in %s" % (mine, path)
            else:
                created = "keybindings" not in data
                new = close_key_add(text)
                after = wt_loads(new)
                kept = close_key_remove(new, created)
                if (not any(close_key_is_ours(e) for e in after.get("keybindings", []))
                        or {k: v for k, v in after.items() if k != "keybindings"}
                        != {k: v for k, v in data.items() if k != "keybindings"}
                        or [e for e in after["keybindings"] if not close_key_is_ours(e)] != data.get("keybindings", [])
                        or kept is None or wt_loads(kept) != data):
                    raise ValueError("the edit did not take cleanly")
                if not os.path.exists(path + CLOSE_BACKUP):
                    shutil.copy2(path, path + CLOSE_BACKUP)
                C.write(path, new)
                note.update(added=True, created=created)
                line = ("ok      tab-closing key (Ctrl+Shift+W) turned off in %s (once; bind it again there and it "
                        "stays)" % path)
        except (OSError, ValueError, UnicodeError) as e:
            lines.append("SKIPPED tab-closing key (Ctrl+Shift+W) in %s: %s; left as it is" % (path, e))
            continue
        record[key] = note
        C.save(record, state)
        lines.append(line)
    return lines


def close_key_restore(state=CLOSE_RECORD):
    """uninstall.py: the entry close_key() added taken out again where it is still there as added (the "keybindings"
    member too when it made it and nothing else is left); that file's record dropped. Changed by the user since: left,
    record kept, so a reinstall does not add it again. Returns the lines to print."""
    C = _cos()
    record, lines = _close_record(state), []
    for key, r in list(record.items()):
        if not isinstance(r, dict) or not r.get("added"):
            continue
        path = r.get("path") or key
        try:
            text = C.read(path)
            new = close_key_remove(text, r.get("created"))
            if new is None:
                lines.append("kept    tab-closing key (Ctrl+Shift+W) as you set it in %s" % path)
                continue
            wt_loads(new)
            C.write(path, new)
        except FileNotFoundError:
            del record[key]
            continue
        except (OSError, ValueError, UnicodeError) as e:
            lines.append("SKIPPED tab-closing key (Ctrl+Shift+W) in %s: %s" % (path, e))
            continue
        del record[key]
        lines.append("restored tab-closing key (Ctrl+Shift+W) in %s" % path)
    if record or os.path.exists(state):
        C.save(record, state)
    return lines


def ensure_key():
    if os.path.exists(KEY_FILE) and PLACEHOLDER not in open(KEY_FILE, encoding="utf-8").read():
        print("ok      z.ai key present in %s" % KEY_FILE)
        return True
    if not os.path.exists(KEY_FILE):
        os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
        with open(KEY_FILE, "w", encoding="utf-8", newline="\n") as f:
            f.write('# z.ai API key for glm.cmd. DO NOT commit.\nCLAUDEX_KEY="%s"\n' % PLACEHOLDER)
    # optional: everything except the GLM switch works without a key, so never push the user into it
    print("note    optional: for the free GLM switch, put a z.ai key (https://z.ai/manage-apikey/apikey-list) in %s"
          % KEY_FILE)
    return False


def install_panel():
    """Field Agents (the panel): its libraries installed, then stopped, copied, started now and (unless turned off in Settings) at every sign-in. The
    libraries come first, while the old panel still runs, so the panel is gone only for the copy and the start (the
    in-app update restarts it this way)."""
    os.makedirs(CLAUDE_DIR, exist_ok=True)
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "pywebview", "pystray", "pillow"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("WARNING could not install pywebview, pystray and pillow (%s); Field Agents needs them"
              % r.stderr.strip()[-200:])
        return
    print("ok      pywebview, pystray and pillow installed")
    # the hidden Claude Code that dictates into the reply window's answer boxes; without these dictation works only
    # through a Voice to Text server named in claude-plus.local.json
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "pywinpty", "pyte"],
                       capture_output=True, text=True)
    print("ok      pywinpty and pyte installed" if r.returncode == 0 else
          "WARNING could not install pywinpty and pyte (%s); dictation in the reply window will not work; double-click install.cmd again to retry"
          % r.stderr.strip()[-200:])
    stop_panel()
    remove_old_name()
    put("panel")  # the panel's files, its update module, VERSION and the mascot folder
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    sign_in_entry()
    # without the markers of a Claude session that may be running this installer: the panel
    # passes its environment to every session it opens, and an inherited
    # CLAUDE_CODE_CHILD_SESSION stops a resumed session from saving its transcript
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    subprocess.Popen([pythonw, PANEL], creationflags=0x00000008, env=env)  # DETACHED_PROCESS
    print("started Field Agents (the Field Agents desktop icon or Ctrl+Alt+C brings it up; drag its header to the top or the right edge)")
    desktop_shortcut(pythonw)


def autostart():
    """agent-panel-autostart.py (the sign-in entry), shared with the panel's Settings switch."""
    spec = importlib.util.spec_from_file_location("agent_panel_autostart", os.path.join(HERE, "agent-panel-autostart.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sign_in_entry(mod=None):
    """Field Agents starts at sign-in unless the user turned that off in Settings ("autostart": false)."""
    print((mod or autostart()).at_install(sys.executable, PANEL, os.path.join(CLAUDE_DIR, "claude-plus.local.json")))


def desktop():
    """The user's real Desktop folder, wherever it is redirected (OneDrive, another drive)."""
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
    return buf.value


def refresh_icon(link, icon):
    """The shell caches an icon it has drawn, keyed by the icon file's path and index, so a new agent-panel.ico at
    the same path would keep showing the old picture. SHUpdateImage tells the shell that cached image changed
    and SHCNE_UPDATEITEM redraws the shortcut, but measured, that renews only the 16 and 32 px lists: the 48 px
    one, the desktop's size at 100 %, kept the old picture until SHCNE_ASSOCCHANGED, which makes the shell drop
    its cached icons (every icon is read again once). Explorer keeps running."""
    shell32 = ctypes.windll.shell32
    shell32.Shell_GetCachedImageIndexW.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint]
    shell32.SHUpdateImageW.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint, ctypes.c_int]
    shell32.SHChangeNotify.argtypes = [ctypes.c_long, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_void_p]
    index = shell32.Shell_GetCachedImageIndexW(icon, 0, 0)
    if index >= 0:
        shell32.SHUpdateImageW(icon, 0, 0, index)
    shell32.SHChangeNotify(0x2000, 0x0005 | 0x1000, link, None)  # SHCNE_UPDATEITEM, SHCNF_PATHW | SHCNF_FLUSH
    shell32.SHChangeNotify(0x08000000, 0x1000, None, None)  # SHCNE_ASSOCCHANGED, SHCNF_IDLIST | SHCNF_FLUSH


def desktop_shortcut(pythonw):
    """A "Field Agents" icon on the Desktop: pythonw (no console) running the panel. A panel already
    running is brought up instead of a second copy (the .pyw's single-instance check). The same
    file is rewritten on every install, so it never doubles."""
    if not desktop():
        print("SKIPPED desktop shortcut: no Desktop folder found")
        return
    link = os.path.join(desktop(), SHORTCUT)
    env = dict(os.environ, CPFA_LINK=link, CPFA_TARGET=pythonw, CPFA_ARGS='"%s"' % PANEL, CPFA_DIR=CLAUDE_DIR,
               CPFA_ICON=os.path.join(CLAUDE_DIR, "agent-panel-mascot", "agent-panel.ico"))
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CPFA_LINK); "
                        "$s.TargetPath = $env:CPFA_TARGET; $s.Arguments = $env:CPFA_ARGS; "
                        "$s.WorkingDirectory = $env:CPFA_DIR; $s.IconLocation = $env:CPFA_ICON + ',0'; "
                        "$s.Description = 'Every Claude Code session on this PC (claude-plus-fa)'; $s.Save()"],
                       env=env, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(link):
        print("WARNING could not put the Field Agents icon on the Desktop (%s)" % r.stderr.strip()[-200:])
        return
    refresh_icon(link, env["CPFA_ICON"])
    print("ok      desktop icon %s" % link)
    for old in OLD_SHORTCUTS:  # the icon an earlier install wrote, only if it starts our panel
        path = os.path.join(desktop(), old)
        try:
            with open(path, "rb") as f:
                ours = "agent-panel.pyw".encode("utf-16-le") in f.read()
        except OSError:
            continue
        if ours:
            os.remove(path)
            print("deleted %s" % path)


def stop_panel():
    """Ask a running panel to quit, so it gives its screen space back; force it after 3 s.
    Also stops the earlier "session panel", the same program under its old name."""
    k = ctypes.windll.kernel32
    asked = False
    for name in ("Local\\claude-plus-fa-agent-panel-quit", "Local\\claude-plus-fa-session-panel-quit"):
        h = k.OpenEventW(0x0002, False, name)  # EVENT_MODIFY_STATE
        if h:
            k.SetEvent(h)
            k.CloseHandle(h)
            asked = True
    if asked:
        time.sleep(3)
    subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
                    "Where-Object { $_.CommandLine -like '*agent-panel.pyw*' -or $_.CommandLine -like '*session-panel.pyw*' -or $_.CommandLine -like '*agent-panel-paste.py*' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                   capture_output=True)
    # the hidden Claude Code that dictates (agent-voice-host.py), when the panel was forced and left it: its command
    # line names its own settings file
    subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='claude.exe'\" | "
                    "Where-Object { $_.CommandLine -like '*voice-host-settings.json*' } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                   capture_output=True)


def remove_old_name():
    """The panel was called "session panel" before 2026-11-07: drop that copy and its sign-in entry."""
    old = os.path.join(CLAUDE_DIR, "session-panel.pyw")
    if os.path.exists(old):
        os.remove(old)
    shutil.rmtree(os.path.join(CLAUDE_DIR, "state", "session-panel"), ignore_errors=True)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, "ClaudePlusFA session panel")
    except FileNotFoundError:
        pass


def drive_pause():
    """The Google Drive pause's watcher task: registered when drive_pause is on, removed when off."""
    r = subprocess.run([sys.executable, os.path.join(HOOKS, "drive-pause.py"), "task"], capture_output=True, text=True)
    print((r.stdout or r.stderr).strip() or "WARNING Google Drive pause: no answer from drive-pause.py")


def main():
    if shutil.which("claude") is None:
        print("WARNING Claude Code (claude) is not on PATH; install it first")
    copy_files()
    ensure_on_path()
    register_hook()
    terminal_copy()
    terminal_paste()
    print(kill_key())
    for line in close_key():
        print(line)
    install_panel()
    drive_pause()
    has_key = ensure_key()
    print()
    print("Done. New Claude Code sessions pick up the hook; already open ones need a restart.")
    if has_key:
        print("Try it: glm -p \"Reply with exactly: GLM OK\"")


if __name__ == "__main__":
    main()
