Parent: [`memory.md`](../memory.md) — Rename in a card's right-click menu: where Claude Code takes a session's name and terminal title from, what /rename writes, how an open and a closed session are renamed, the field on the card; current behaviour.

# claude-plus-fa: Rename

What is true now; the measurements behind it in [`trials.md`](../trials.md) (2026-12-02, Rename from the card; 2026-12-05, names and titles on 2.1.337).

## Scope
Owns: the § Rename block (`clean_name()`, `title_lines()`, `append_once()`, `console_rows()`, `prompt_text()`, `PLACEHOLDER`, `key_records()`, `console_type()`, `session_name()`, `RENAME_WAIT`, `RENAME_KEYS`) and `Panel.rename()` / `Api.rename()` in `agent-panel.pyw`; `startRename()`, `saveRename()`, `endRename()` and `.rn` / `.rnh` in `agent-panel.html`; `tools/test-rename.py`, `tools/rename-trial.py`, `tools/rename-console-trial.py`, `tools/name-title-trial.py`; which session-file `name` counts (`running()`, and `claude_name()` in `glm-fallback.py`). Not the menu's other items (`memory.md` § Field Agents: menu and clicks), nor how a title is read (§ Field Agents: sessions).

## Names and titles (Claude Code 2.1.337, measured)
- The terminal title is `✳ ` + the last `custom-title`, else the last `ai-title`, else `Claude Code` (a fresh session). The prompt's top rule shows a name only after a /rename.
- The session file's `name` is not that title unless the user gave it: at every start (a resume too) Claude Code writes a made-up one, `<folder>-<2 hex>` with `nameSource` `derived` (`work-02`, resumed `work-75`), which no title or rule shows. /rename sets `nameSource` `user`.
- So the panel takes `name` only when `nameSource` is not `derived` (`running()`; `claude_name()` in the limit window the same): an unnamed open session's card, its Reply window tab and the tab-matching (`tab_session()`, `in_front()`, Send to Session) go by the transcript's title, which is what the tab shows.
- `claude --name <name>` at the start gives a session the same name, title and rule as /rename, from its first frame (measured on 2.1.337; New Folder… uses it: [`new-session.md`](./new-session.md) § The name typed in New Folder…).
- Outside writes a running session ignores: the session file's `name` rewritten (title unchanged, the file keeps the new value until the session writes it again), `custom-title` and `agent-name` appended (nothing follows). Typing `/rename <name>` into its prompt is the only way a live session changes its name and title.

## What /rename does (measured on 2.1.334, the same on 2.1.337)
- Appends two lines: `{"type":"custom-title","customTitle":<name>,"sessionId":<id>}` and `{"type":"agent-name","agentName":<name>,"sessionId":<id>}`, then two `system` lines (`local_command`: the command, `Session renamed to: <name>`) and a meta `user` line (a system reminder telling the model the user named the session).
- `custom-title` gives the terminal title (`✳ <name>`); `agent-name` gives the session file's `name` (`nameSource` `user`) and the name on the prompt's top rule (`──── <name> ─`).
- A running session keeps the name in memory and appends its own `custom-title` and `agent-name` again after a turn: a line appended from outside is read by nothing while it runs and is outdone at its next turn.
- A resume reads the last of each line (2.1.337 too): after both are appended, the resumed session shows the new name on the rule, in the terminal title and in its session file, and keeps it.

## How the panel renames
- The menu item *Rename* (first after *Back to Claude*), tooltip by state. The card's title turns into a field in the title's own box (same left, top, font; no frame, `--hit` tint and a blue underline), prefilled and selected; *Enter · Esc* stands where the age was (hidden in a top tab). Enter or leaving the field saves, Esc puts the name back, an unchanged name does nothing; empty: *Type a name first.* under the card, the field red and still open. While saving: read-only, *Renaming…*; done: the card shows the name at once, *Renamed to <name>.*; refused: the field stays, red, the reason under the card. One field at a time (opening another saves the first); the order holds and no card opens on rest while it is open.
- `clean_name()`: one line, spaces collapsed, control characters dropped.
- Closed session (no live session file): `append_once()` writes both lines in one `WriteFile` through a handle opened with `FILE_APPEND_DATA` only (Windows puts the write at the end, whole; the file is never truncated or rewritten), a newline first if the file does not end with one. Refused within `LAUNCH_WAIT` of the panel starting it.
- Open session: refused while asking (`waiting`), while not `idle` (working, a shell command), while on Codex. Otherwise `console_rows()` reads the screen of its own console (`AttachConsole(pid)`, `CONOUT$`, the visible rows; a Windows Terminal tab's pseudo console keeps that copy) and `screen_prompt_text()` takes the last `❯` row under a rule up to the next rule: no box (a menu, a question) or text in it refuses. `Try "…"` alone counts as empty only when the transcript has no prompt yet (`first` in the scan cache): the console holds Claude Code's placeholder in the same colours as typed text. Then `console_type()` writes `/rename <name>` as key events into that console's input (`WriteConsoleInputW` on `CONIN$`), Enter `RENAME_KEYS` 0.3 s later: no window raised, focused or sent a key, the clipboard untouched, the right tab whatever window it sits in. Done when its session file shows the name within `RENAME_WAIT` 5 s (0.41 s measured), else said so.
- After either: the session's `title` (and `name` when open) and the scan cache's `title` take the name, and the state is pushed. The live pass also takes a changed session-file `name` (a /rename typed in the terminal shows within 2 s).
- Everything under `self.opening`, so a resume never starts between the check and the write.
- Each Rename from a card writes one line to `panel.log` (`Api.rename()`): `rename <first 8 of the id> done`, or `refused:` and what the card said, the name replaced by `<name>`.
- A session the "+" menu just started (no transcript yet; its card survives a restart of the panel through `fresh.json`): Rename first waits for Claude Code to show it idle with its prompt drawn (`fresh_ready()`), then types `/rename` as above; its `Try "…"` counts as empty, and the rename writes its first transcript: [`new-session.md`](./new-session.md) § The new session's card.

## Limits
- A session stored inside WSL counts as closed to the panel (its session files are not read), so one running there gets the lines appended and outdoes them at its next turn.
- A session whose only prompt-like text is a typed `Try "…"` in a session with no prompt yet would get `/rename` typed after it; nothing else is mistaken for empty.
- The closed write leaves out /rename's `system` and meta `user` lines: the model is not told of a name given while the session was closed.
