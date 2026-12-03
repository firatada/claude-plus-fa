Parent: [`memory.md`](../memory.md) — Rename in a card's right-click menu: what /rename writes, how an open and a closed session are renamed, the field on the card; current behaviour.

# claude-plus-fa: Rename

What is true now; the measurements behind it in [`trials.md`](../trials.md) (2026-12-02, Rename from the card).

## Scope
Owns: the § Rename block (`clean_name()`, `title_lines()`, `append_once()`, `console_rows()`, `prompt_text()`, `PLACEHOLDER`, `key_records()`, `console_type()`, `session_name()`, `RENAME_WAIT`, `RENAME_KEYS`) and `Panel.rename()` / `Api.rename()` in `agent-panel.pyw`; `startRename()`, `saveRename()`, `endRename()` and `.rn` / `.rnh` in `agent-panel.html`; `tools/test-rename.py`, `tools/rename-trial.py`, `tools/rename-console-trial.py`. Not the menu's other items (`memory.md` § Field Agents: menu and clicks), nor how a title is read (§ Field Agents: sessions).

## What /rename does (Claude Code 2.1.334)
- Appends two lines: `{"type":"custom-title","customTitle":<name>,"sessionId":<id>}` and `{"type":"agent-name","agentName":<name>,"sessionId":<id>}`, then two `system` lines (`local_command`: the command, `Session renamed to: <name>`) and a meta `user` line (a system reminder telling the model the user named the session).
- `custom-title` gives the terminal title (`✳ <name>`); `agent-name` gives the session file's `name` (`nameSource` `user`) and the name on the prompt's top rule (`──── <name> ─`).
- A running session keeps the name in memory and appends its own `custom-title` and `agent-name` again after a turn: a line appended from outside is read by nothing while it runs and is outdone at its next turn.
- A resume reads the last of each line: after both are appended, the resumed session shows the new name on the rule, in the terminal title and in its session file, and keeps it.

## How the panel renames
- The menu item *Rename* (first after *Back to Claude*), tooltip by state. The card's title turns into a field in the title's own box (same left, top, font; no frame, `--hit` tint and a blue underline), prefilled and selected; *Enter · Esc* stands where the age was (hidden in a top tab). Enter or leaving the field saves, Esc puts the name back, an unchanged name does nothing; empty: *Type a name first.* under the card, the field red and still open. While saving: read-only, *Renaming…*; done: the card shows the name at once, *Renamed to <name>.*; refused: the field stays, red, the reason under the card. One field at a time (opening another saves the first); the order holds and no card opens on rest while it is open.
- `clean_name()`: one line, spaces collapsed, control characters dropped.
- Closed session (no live session file): `append_once()` writes both lines in one `WriteFile` through a handle opened with `FILE_APPEND_DATA` only (Windows puts the write at the end, whole; the file is never truncated or rewritten), a newline first if the file does not end with one. Refused within `LAUNCH_WAIT` of the panel starting it.
- Open session: refused while asking (`waiting`), while not `idle` (working, a shell command), while on Codex. Otherwise `console_rows()` reads the screen of its own console (`AttachConsole(pid)`, `CONOUT$`, the visible rows; a Windows Terminal tab's pseudo console keeps that copy) and `prompt_text()` takes the last `❯` row under a rule up to the next rule: no box (a menu, a question) or text in it refuses. `Try "…"` alone counts as empty only when the transcript has no prompt yet (`first` in the scan cache): the console holds Claude Code's placeholder in the same colours as typed text. Then `console_type()` writes `/rename <name>` as key events into that console's input (`WriteConsoleInputW` on `CONIN$`), Enter `RENAME_KEYS` 0.3 s later: no window raised, focused or sent a key, the clipboard untouched, the right tab whatever window it sits in. Done when its session file shows the name within `RENAME_WAIT` 5 s (0.41 s measured), else said so.
- After either: the session's `title` (and `name` when open) and the scan cache's `title` take the name, and the state is pushed. The live pass also takes a changed session-file `name` (a /rename typed in the terminal shows within 2 s).
- Everything under `self.opening`, so a resume never starts between the check and the write.
- A session the "+" menu just started (no transcript yet): Rename first waits for Claude Code to show it idle with its prompt drawn (`fresh_ready()`), then types `/rename` as above; its `Try "…"` counts as empty, and the rename writes its first transcript: [`new-session.md`](./new-session.md) § The new session's card.

## Limits
- A session stored inside WSL counts as closed to the panel (its session files are not read), so one running there gets the lines appended and outdoes them at its next turn.
- A session whose only prompt-like text is a typed `Try "…"` in a session with no prompt yet would get `/rename` typed after it; nothing else is mistaken for empty.
- The closed write leaves out /rename's `system` and meta `user` lines: the model is not told of a name given while the session was closed.
