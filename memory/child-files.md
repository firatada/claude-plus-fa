Parent: [`memory.md`](../memory.md) — the hook that names a .md file's child files when Claude reads it (`md-children.py`): what it lists, when it stays silent, its record per session, its limits; current behaviour.

# claude-plus-fa: a doc's child files named on Read

What is true now; how it got there in [`trials.md`](../trials.md).

## Scope
Owns: `md-children.py`, its registration, its record per session, the reset `context-guard.py` makes for it, and the Settings row *Tell Claude About a Doc's Child Files*. Not here: the memory.md budget hook ([`memory.md`](../memory.md) § Context guard), the context guard's own modes (same place), the list of state files ([`settings.md`](./settings.md)) and of tests ([`tests.md`](./tests.md)).

## What it adds
- `PostToolUse` hook, matcher `Read`, timeout 10. After Claude reads a `.md` file, the hook looks for its children: the `.md` files directly in that file's folder and in each of its subfolders, one level down (`memory/` beside `memory.md`, `plan/` beside `plan.md`), whose first line is a Parent line linking to the file just read. Built from the files on disk at that moment; nothing is stored as the source.
- A Parent line: `Parent: [`<parent>.md`](<relative path>) — <one-line teaser>`. The parent is the last link before ` — ` (a lineage `[a](a.md) › [b](b.md)` names b); the teaser is what follows it. A link is resolved against the child's own folder; `%20` and a `#anchor` are handled; a web link names no file.
- Found children go to Claude as `additionalContext` on that tool result: the line *This file has child files. Open only the ones that bear on your topic, and read each one whole; do not open them all.*, then one line per child, `- <path relative to the read file's folder, forward slashes> — <teaser>`, sorted (the folder's own files, then each subfolder's, by name). A teaser past `TEASER` 120 characters ends in `…`. At most `CAP` 40 children; past that, `- and n more, not listed`.
- A file in the scanned folders whose Parent link names a file that does not exist: one line, *<path> names a parent that does not exist: <link>*, after the list, on a read of any `.md` in that folder (alone when the read file has no children).
- Only the first `FIRST` 4,096 bytes of each `.md` are read, up to the first line break; never a child's body.

## When it stays silent
- Once per file per session: the text added for a file is remembered as a SHA-1 fingerprint in `~/.claude/state/context/<session_id>.children.json` (`{normcase path: fingerprint}`, written via a per-process `.tmp` and swap). A later read of the same file whose text comes out the same adds nothing; a changed text (a child added, removed or renamed, a teaser or a dangling line changed) adds the new one. An empty text is remembered too, so children that appear later are named.
- After a compaction or a `/clear`: `context-guard.py` `resumed` and `started` (`forget_children()`) delete that session's record, so the first read afterwards adds the list again. Another session's record is left alone.
- Not a `Read`, not a `.md`, a file that does not exist, bad input: nothing. A relative `file_path` is taken from the hook's `cwd`.
- Folders never scanned (`out_of_bounds()`): a drive or share root, the home folder itself, `~/.claude/projects`, `~/.claude/state`, `~/AppData`, and `%SystemRoot%`, `%ProgramFiles%`, `%ProgramFiles(x86)%`, `%ProgramData%`. Elsewhere it scans (projects on any drive, a docs tree under the home folder, `~/.claude`'s own docs). Subfolders starting with `.` and `node_modules`, `__pycache__`, `venv`, `dist`, `build`, `target`, `site-packages` are skipped; at most `MAX_DIRS` 100 subfolders, by name.
- Switch off: `"child_files": false` in `claude-plus.local.json` (read at every Read; missing or unreadable file: on).
- Any error: nothing printed, exit 0; it never blocks.

## Settings row
- *Tell Claude About a Doc's Child Files* (`child_files`, `children_on()` in `agent-panel.pyw`, default on), last in the settings view. Hint *When Claude reads a .md file, it is told which .md files beside it, or one folder down, name that file on their first line (Parent:), with each one's summary, so it opens the one its topic needs. Once per file in a session, again when the list changes or after a compaction.*; tooltip on *Turns it off. Claude is not told about child files.*, off *Turns it on. Claude is told a doc's child files the first time it reads it in a session.*; after a change *On. Claude is told a doc's child files the first time it reads it in a session.* or *Off. Claude is not told about child files.* A change acts at the next Read; open sessions need no restart for the switch, only for the hook itself after install.

## Install and uninstall
- `install.py` `put_hook(settings, "PostToolUse", "Read", "md-children.py", timeout=10)`, replacing an earlier entry naming it; `MANIFEST` `("md-children.py", ".claude/hooks/md-children.py", "early")`. `uninstall.py` lists it in `SCRIPTS` (hook entry and file removed); its records go with `~/.claude/state/context`.

## Measured
- The scan of a folder of 50 `.md` files (30 beside the read file, 19 one level down, 5 more subfolders of other files): median 2.7 ms, slowest 5.7 ms; the whole hook process, Python's start included, about 50 ms (2026-12-05, `tools/test-md-children.py`). The real mindmap hub (about 100 `.md` files): 6.7 ms.

## Tests
- `tools/test-md-children.py`: the list (same folder and one down, lineage, relative and `%20` links, teaser cut, bodies never read), once per session (re-read silent, another session, a child added, renamed, removed, the context guard's `resumed` and `started` resetting it), a dangling Parent line, the cap, silent cases and folders out of bounds, the timing, install, rerun and uninstall, `MANIFEST`; hook input shaped like Claude Code's PostToolUse for Read; a temp home only. The switch's Python half: `tools/test-settings.py`.

## Limits
- Only `Read` triggers it: a `.md` shown through `cat` in Bash or PowerShell gets no list.
- Two Reads of the same file at the same moment may both add the list (each reads the record before the other writes it).
- Records under `~/.claude/state/context` are not swept, like that folder's other per-session files.
