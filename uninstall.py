# Removes claude-plus-fa from the current Windows user profile. Safe to rerun.
#   settings.json    -> the claude-plus-fa hook entries, and the statusLine if it is ours
#                       (backed up first as settings.json.before-claude-plus-uninstall)
#   ~/.claude        -> statusline.py, the nine hook scripts, the state folders
#   Task Scheduler   -> the Google Drive pause's watcher task (a Drive it started is left running)
#   terminals        -> every session terminal Field Agents took off the taskbar is shown on it again
#   ~/.local/bin     -> glm.cmd, cp-worker.exe, cp-worker.cmd, cp-worker, cp-opus-lead.cmd, cp-opus-lead
#   ~/.claude/skills -> save-context-fa, opus-lead-fa, each file only while it is still the text claude-plus wrote
#                       (a copy you changed stays)
#   Windows Terminal -> copyOnSelect as it was before the install, where the install changed it and it is still
#                       on (copy_on_select.py); where you changed it since, it stays as you set it
#   Windows Terminal -> the warning before a long paste is left as it is now, on or off: that is your choice
#                       (paste_warning.py; its record ~/.claude/state/large-paste.json stays, so a reinstall keeps it)
#   keybindings.json -> the "ctrl+x ctrl+k": null the install added taken out again, only while it is still there as
#                       added (install.py kill_key_restore()); where you changed it since, it stays as you set it
#   Windows Terminal -> the { "id": null, "keys": "ctrl+shift+w" } the install added taken out again, per settings file,
#                       only while it is still there as added (install.py close_key_restore())
# Kept on purpose: your z.ai key file and ~/.claude/claude-plus.local.json (yours,
# not ours), the install backup, and ~/.local/bin on PATH (other tools live there).
import ctypes, hashlib, json, os, shutil, stat, subprocess, sys, time, winreg

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
CLAUDE_DIR = os.path.join(HOME, ".claude")
HOOKS = os.path.join(CLAUDE_DIR, "hooks")
SETTINGS = os.path.join(CLAUDE_DIR, "settings.json")
SCRIPTS = ("glm-fallback.py", "context-guard.py", "prompt-recall.py", "quote-reply.py", "drive-pause.py",
           "memory-budget.py", "md-children.py", "cp-worker.py",
           "hidden-windows.py", "full-path.py", "no-prompt.py")
FILES = [os.path.join(HOOKS, s) for s in SCRIPTS] + [
    os.path.join(CLAUDE_DIR, "statusline.py"),
    os.path.join(CLAUDE_DIR, "agent-panel.pyw"),
    os.path.join(CLAUDE_DIR, "agent-panel.html"),
    os.path.join(CLAUDE_DIR, "agent-alert.html"),
    os.path.join(CLAUDE_DIR, "agent-shots.html"),
    os.path.join(CLAUDE_DIR, "agent-column.html"),
    os.path.join(CLAUDE_DIR, "agent-panel-shots.py"),
    os.path.join(CLAUDE_DIR, "agent-reply.html"),
    os.path.join(CLAUDE_DIR, "agent-reply.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-paste.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-terminals.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-trust.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-autostart.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-limits.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-claude-login.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-servers.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-notes.py"),
    os.path.join(CLAUDE_DIR, "page-notes.js"),
    os.path.join(CLAUDE_DIR, "agent-panel-signup.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-signup-texts.json"),
    os.path.join(CLAUDE_DIR, "agent-signup.html"),
    os.path.join(CLAUDE_DIR, "agent-panel-report.py"),
    os.path.join(CLAUDE_DIR, "agent-report.html"),
    os.path.join(CLAUDE_DIR, "agent-acts.js"),
    os.path.join(CLAUDE_DIR, "agent-panel-bugs.py"),
    os.path.join(CLAUDE_DIR, "agent-voice-host.py"),
    os.path.join(CLAUDE_DIR, "agent-panel-update.py"),
    os.path.join(CLAUDE_DIR, "paste_warning.py"),
    os.path.join(CLAUDE_DIR, "copy_on_select.py"),
    os.path.join(CLAUDE_DIR, "claude-plus-fa.version"),
    os.path.join(CLAUDE_DIR, "session-panel.pyw"),
    os.path.join(CLAUDE_DIR, "state", "hidden-windows.log"),
    os.path.join(CLAUDE_DIR, "state", "no-prompt.log"),
    os.path.join(HOME, ".local", "bin", "glm.cmd"),
    os.path.join(HOME, ".local", "bin", "cp-worker.cmd"),
    os.path.join(HOME, ".local", "bin", "cp-worker"),
    os.path.join(HOME, ".local", "bin", "cp-worker.exe"),  # written by install.py worker_exe()
    os.path.join(HOME, ".local", "bin", "cp-opus-lead.cmd"),
    os.path.join(HOME, ".local", "bin", "cp-opus-lead"),
]
SKILLS = os.path.join(CLAUDE_DIR, "skills")
SKILLS_RECORD = os.path.join(CLAUDE_DIR, "state", "skills.json")  # install.py put_skills(): what claude-plus wrote
STATE = os.path.join(CLAUDE_DIR, "state", "context")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ClaudePlusFA agent panel"
KEPT = [os.path.join(HOME, ".claudex", "profiles", "glm", ".env"),
        os.path.join(CLAUDE_DIR, "claude-plus.local.json")]


def ours(command):
    return any(s in command for s in SCRIPTS)


def clean_settings():
    if not os.path.exists(SETTINGS):
        print("ok      no %s" % SETTINGS)
        return
    raw = open(SETTINGS, encoding="utf-8", newline="").read()
    settings = json.loads(raw)
    removed = 0
    hooks = settings.get("hooks") or {}
    for event in list(hooks):
        kept = []
        for entry in hooks[event]:
            inner = [h for h in entry.get("hooks", []) if not ours(h.get("command", ""))]
            removed += len(entry.get("hooks", [])) - len(inner)
            if inner:
                kept.append({**entry, "hooks": inner})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if "hooks" in settings and not hooks:
        del settings["hooks"]
    status = (settings.get("statusLine") or {}).get("command", "")
    status_removed = "statusline.py" in status
    if status_removed:
        del settings["statusLine"]
    if not removed and not status_removed:
        print("ok      nothing of claude-plus-fa in %s" % SETTINGS)
        return
    shutil.copy2(SETTINGS, SETTINGS + ".before-claude-plus-uninstall")
    nl = "\r\n" if "\r\n" in raw else "\n"
    with open(SETTINGS, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(settings, indent=2, ensure_ascii=False).replace("\n", nl) + nl)
    print("removed %d hook entries%s from %s" % (removed, " and the status line" if status_removed else "", SETTINGS))
    if status and not status_removed:
        print("kept    your own status line (%s)" % status)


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


def remove_skills():
    """The shipped skills' files claude-plus wrote and the user has not changed since (SKILLS_RECORD), then their
    folders when left empty, then the record. A file the user changed stays."""
    try:
        with open(SKILLS_RECORD, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return
    for key, ours in (record.items() if isinstance(record, dict) else ()):
        path = os.path.join(SKILLS, *key.split("/"))
        try:
            with open(path, "rb") as f:
                have = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            continue
        if isinstance(ours, list) and have in ours:
            os.remove(path)
            print("deleted %s" % path)
        else:
            print("kept    %s (you changed it)" % path)
        folder = os.path.dirname(path)
        while folder != SKILLS and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
            folder = os.path.dirname(folder)
    os.remove(SKILLS_RECORD)


def remove_files():
    remove_skills()
    for path in FILES:
        if os.path.exists(path):
            os.remove(path)
            print("deleted %s" % path)
    if os.path.isdir(STATE):
        shutil.rmtree(STATE, ignore_errors=True)
        print("deleted %s" % STATE)
    mascot = os.path.join(CLAUDE_DIR, "agent-panel-mascot")
    if os.path.isdir(mascot):
        remove_tree(mascot)
        print("deleted %s" % mascot)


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


def remove_shortcut():
    """The installer's "Field Agents" icon (or "Agent Panel", its earlier name) on the user's real Desktop,
    only if it starts our panel."""
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
    for name in ("Field Agents.lnk", "Agent Panel.lnk"):
        link = os.path.join(buf.value, name)
        try:
            with open(link, "rb") as f:
                if "agent-panel.pyw".encode("utf-16-le") not in f.read():
                    continue
        except OSError:
            continue
        os.remove(link)
        print("deleted %s" % link)


def show_terminals():
    """Every session terminal Field Agents took off the taskbar comes back to it (its quit and its watchdog do this
    already; this covers a record either left behind), before its state folder is deleted."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_terminals", os.path.join(HERE, "agent-panel-terminals.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        n = mod.restore()
    except Exception as e:
        print("could not show the terminals Field Agents took off the taskbar: %s" % e)
        return
    if n:
        print("showed %d terminal%s Field Agents had taken off the taskbar" % (n, "" if n == 1 else "s"))


def remove_panel():
    """Stop Field Agents, remove its sign-in entry and desktop icon; remove_files() deletes the script."""
    stop_panel()
    show_terminals()
    remove_old_name()
    remove_shortcut()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, RUN_NAME)
        print("removed Field Agents from sign-in")
    except FileNotFoundError:
        pass
    for name in ("agent-panel", "session-panel", "glm-return", "cp-worker"):
        panel_state = os.path.join(CLAUDE_DIR, "state", name)
        if os.path.isdir(panel_state):
            shutil.rmtree(panel_state, ignore_errors=True)
            print("deleted %s" % panel_state)
    voice = os.path.join(os.environ.get("LOCALAPPDATA", HOME), "claude-plus", "voice-host")  # the hidden Claude Code's folder
    if os.path.isdir(voice):
        shutil.rmtree(voice, ignore_errors=True)
        print("deleted %s" % voice)


def terminal_copy():
    """copyOnSelect given back where the installer turned it on and it is still on (copy_on_select.py). The record
    of every other file stays, so a reinstall never turns on what the user turned off."""
    sys.path.insert(0, HERE)
    try:
        import copy_on_select
    except ImportError:
        return
    for line in copy_on_select.restore():
        print(line)


def stop_agents_key():
    """Claude Code's stop-all-agents shortcut, and Windows Terminal's Ctrl+Shift+W, given back where the installer
    unbound them (install.py)."""
    sys.path.insert(0, HERE)
    try:
        import install
    except ImportError:
        return
    for line in install.kill_key_restore():
        print(line)
    for line in install.close_key_restore():
        print(line)


def remove_drive_pause():
    """The Google Drive pause's watcher task and state folder; Drive itself is left as it is."""
    script = os.path.join(HOOKS, "drive-pause.py")
    if os.path.exists(script):
        subprocess.run([sys.executable, script, "untask"], capture_output=True)
    else:
        subprocess.run(["schtasks", "/Delete", "/TN", "claude-plus-fa Google Drive pause", "/F"], capture_output=True)
    state = os.path.join(CLAUDE_DIR, "state", "drive-pause")
    if os.path.isdir(state):
        shutil.rmtree(state, ignore_errors=True)
        print("deleted %s" % state)


def main():
    clean_settings()
    terminal_copy()
    stop_agents_key()
    remove_panel()
    remove_drive_pause()
    remove_files()
    for path in KEPT:
        if os.path.exists(path):
            print("kept    %s (delete it yourself if you no longer need it)" % path)
    print()
    print("Done. Restart open Claude Code sessions: hooks stay loaded until a session restarts.")


if __name__ == "__main__":
    main()
