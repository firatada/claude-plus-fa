Parent: [`memory.md`](../memory.md) — the hook that hands a PowerShell command with a `..` path back to Claude before Claude Code stops and asks the user about it (`full-path.py`): Claude Code's check as measured, what is refused, when it passes, its switch, its limits; current behaviour.

# claude-plus-fa: no question about a `..` path

What is true now; how it got there in [`trials.md`](../trials.md).

## Scope
Owns: `full-path.py`, its registration, its per-session record, what is known of Claude Code's check on `..` paths, and the Settings row *Avoid Claude Code's Question about “..” Paths*. Not here: Claude Code's safety-check questions on Bash, and any other in bypass mode ([`no-prompt.md`](./no-prompt.md)), the other `PreToolUse` hook ([`hidden-windows.md`](./hidden-windows.md)), the list of state files ([`settings.md`](./settings.md)) and of tests ([`tests.md`](./tests.md)).

## Claude Code's check
- From 2.1.348 on (absent in 2.1.347; looked up in the published binaries), Claude Code asks the user about such a PowerShell command in bypass-permissions mode too: *This command has a path with ..\ or ../, or an escape that can spell one, and text that PowerShell may read as a type …*. In `claude -p` with nobody to ask, the command fails with that text.
- A `PreToolUse` hook's `deny` comes first: with it the question never appears, with or without somebody to answer (2.1.353).
- Only the PowerShell tool on Windows PowerShell 5.1. With `pwsh` on PATH the tool runs PowerShell 7 and nothing is asked. The Bash tool is never asked about, `powershell -Command "..."` in it included.
- The whole text counts, quoted text, here-strings and comments too. Both parts are needed, anywhere in the command:
  - a `..` path: `..` followed by `/` or `\` (spaces between allowed; quotes and backticks are taken out first), `%2e`, or `\u...;`. A bare `..`, `x\..`, `a..b` and `1..3` do not count.
  - text like a type: `[` + a name + `,` (`[a, b]`, `[a,]`, `Dictionary[string,int]`, `[a[b], c]`; not `[string]`, `[1, 2]`, `["a", "b"]`, `[a-b, c]`, `[$a, $b]`); `configuration` followed by `(`, `<`, `#`, or by a `{` anywhere later (not `configuration = {`, `configuration.x`, `configurations`); `using module`, `using assembly`, `#requires`, `dscresource`, `dscproperty`.

## What the hook does
- Matcher `PowerShell`, timeout 10. `DOTS` and `TYPES` are the patterns above (`DOTS`, the `[` and the `configuration` ones as they stand in the binary; the rest from what was measured). A command holding both is refused in every permission mode, naming both parts: write the full path in place of the `..`, or, where the `..` is only text, reword it or put it in a file.
- Passes, so Claude Code asks as before: a command already refused `TWICE` 2 times in that session; more than `BURST` 12 refusals within `BURST_S` 120 s (Claude changing the command each time); a record that cannot be written.
- Stays out: PowerShell 7 found (`has_pwsh()`: PATH, or `Program Files\PowerShell\7` and `7-preview`); a Claude Code older than `FIRST` 2.1.348, read from the last `version` in the session's transcript (not known: refused); `"full_paths": false` in `claude-plus.local.json`, read at every call. Any error: nothing printed, exit 0.
- Record: `~/.claude/state/context/<session_id>.full-path`, one line a refusal (time, the command's hash; no command text).

## Limits
- No refusal without a question: on 2.1.353 the hook and Claude Code agreed on every command tried (over 200). Refused needlessly only where Claude Code would not ask after all: a later Claude Code that drops or narrows the check (the switch turns the hook off), or a version that is not known.
- A later Claude Code that asks about more is not caught: run `tools/full-path-trial.py`, which lists every difference.
- Claude Code's other question, *couldn't fully check this command … such as [#12], [name, path], or the word class, enum, or configuration*, needs no `..` and is not handled.

## Settings row
- *Avoid Claude Code's Question about “..” Paths* (`full_paths`, `full_paths_on()` in `agent-panel.pyw`, default on), after *Keep Claude's Local Commands From Opening Windows*. Tooltip on *Turns it off. Claude Code may stop and ask you about these commands.*, off *Turns it on. Claude is asked to write the full path before Claude Code asks you.*

## Install and uninstall
- `install.py` `put_hook(settings, "PreToolUse", "PowerShell", "full-path.py", timeout=10)`; `MANIFEST` `("full-path.py", ".claude/hooks/full-path.py", "early")`. `uninstall.py` removes the entry (`SCRIPTS`) and the file; its records go with `~/.claude/state/context`. Open sessions need a restart to load the hook.

## Tests
- `tools/test-full-path.py`: 24 commands Claude Code asked about and 17 it did not, the two caps, the switch, PowerShell 7, older versions, the Bash tool, install, rerun, uninstall, `MANIFEST`, a copy of the account's `settings.json`; skipped where PowerShell 7 is installed. The switch's Python half: `tools/test-settings.py`.
- `tools/full-path-trial.py [claude.exe]`: the same commands against the real Claude Code (`claude -p` on Haiku, no window, about 40 s), without the hook, with it, and an ordinary task Claude has to finish after a refusal.
