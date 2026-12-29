Parent: [`memory.md`](../memory.md) — the hook that keeps Claude's local commands from opening windows (`hidden-windows.py`): what it refuses, what it lets through, the cap, its switch, what it does not see; current behaviour.

# claude-plus-fa: no stray windows from Claude's commands

What is true now; how it got there in [`trials.md`](../trials.md).

## Scope
Owns: `hidden-windows.py`, its registration, its per-session count and log, and the Settings row *Keep Claude's Local Commands From Opening Windows*. Not here: the panel's own launches (they open the session consoles the user asked for, and run helpers with `CREATE_NO_WINDOW`; the hook never sees them), the list of state files ([`settings.md`](./settings.md)) and of tests ([`tests.md`](./tests.md)).

## What it refuses
- `PreToolUse` hook, matcher `Bash|PowerShell`, timeout 10. It reads the call's command text, also inside `powershell -Command "..."` and `cmd /c "..."`; here-documents, here-strings and comments are left out.
- `Start-Process` / `saps` (and `start` in PowerShell) without `-WindowStyle Hidden`, `-NoNewWindow`, or `-Wait` with a redirected stream. cmd's `start` (`cmd /c start`, or `start` in Bash) without `/b`.
- Only when what it starts is a shell, an interpreter or a server (`PROGRAMS`: powershell, pwsh, cmd, node, npm, npx, wsl, uvicorn, flask, vite, java, dotnet; python, pythonw, py with a version). A document, a URL, File Explorer, a browser or an editor opened in view passes, as does every command run and waited for.
- On a hit: the call is refused with how to start it hidden. `CAP` 2 per session, then it passes.
- A `claude -p` or SDK run (`CLAUDE_CODE_ENTRYPOINT` `sdk-cli`) and **any session with `permission_mode` `bypassPermissions`** are never refused: the advice is added as context (counted in the same cap), and that call runs, window included. Sessions Field Agents opens resume with `--dangerously-skip-permissions`, so they are of this kind.
- Count: `~/.claude/state/context/<session_id>.hidden-windows`; a count that cannot be written lets the call pass. Log: `~/.claude/state/hidden-windows.log` (time, session, `denied n` / `reminded` / `cap passed`, tool, program; no command text), cut to 32 KB past 64 KB.
- Off: `"hidden_windows": false` in `claude-plus.local.json`, read at every call (missing or unreadable file: on). Any error: nothing printed, exit 0.

## What it does not see
- A window a script or program opens itself (`subprocess`, `[Process]::Start`, a `.ps1` or `.bat` that calls `start`).
- A program named by a variable or splatted parameters, `-EncodedCommand`, `Invoke-Item`, `wt`, a `.bat`, `.cmd`, `.ps1` or `.py` file started by its own name, and programs outside `PROGRAMS`.
- Claude Code's own background tasks (they open no window).

## Settings row
- *Keep Claude's Local Commands From Opening Windows* (`hidden_windows`, `hidden_windows_on()` in `agent-panel.pyw`), last in the settings view. Hint *Asks Claude to start servers and scripts hidden so no window piles up in the taskbar.*; tooltip on *Turns it off. Claude's commands may open windows again.*, off *Turns it on. Claude is asked to start servers and scripts hidden.*

## Install and uninstall
- `install.py` `put_hook(settings, "PreToolUse", "Bash|PowerShell", "hidden-windows.py", timeout=10)`; `MANIFEST` `("hidden-windows.py", ".claude/hooks/hidden-windows.py", "early")`. `uninstall.py` removes the entry (`SCRIPTS`), the file and the log. Open sessions need a restart to load the hook.

## Tests
- `tools/test-hidden-windows.py`: the table of refused and passed commands, the cap, the switch, the advised runs, the log's cut, install, rerun, uninstall and `MANIFEST`, a copy of the account's `settings.json` keeping every other hook. The switch's Python half: `tools/test-settings.py`.
