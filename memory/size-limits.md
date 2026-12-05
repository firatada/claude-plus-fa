Parent: [`memory.md`](../memory.md) — the watch on Claude Code's own size limits (Read, CLAUDE.md, MEMORY.md): what is read, from where, how often, the line in Field Agents, and the memory.md budget that follows them; current behaviour.

# claude-plus-fa: Claude Code's size limits

What is true now; how it got there in [`trials.md`](../trials.md).

## Scope
Owns: `agent-panel-limits.py`, the panel's `watch_limits()`, `sizes_view()`, `sizes_dismiss()`, `sizes_link()`, the line `#sizes` in `agent-panel.html` (`drawSizes()`), the Settings row *Watch Claude Code's Size Limits*, and how `memory-budget.py` and `context-guard.py` derive their budget from the stored values. Not here: the budget warning's own wording and when it fires ([`memory.md`](../memory.md) § Context guard), the state files' list ([`settings.md`](./settings.md)), the tests' list ([`tests.md`](./tests.md)).

## What is watched
- From the documentation (`PAGES`, fetched as `<page>.md`, Mintlify's markdown; the HTML with its tags taken out when that is refused), each number found near its phrase (`SPECS`: within `WINDOW` 120 characters of every place the phrase stands, after links, code ticks and `**` are taken out; one value everywhere or it is not found, never guessed):
  - tools-reference: *Read, one call* (`read_tokens`, "one call returns at most 25,000 tokens") and *Read, largest whole file* (`read_file_kb`, "refuses a whole file over 256 KB");
  - env-vars: *Read, default token limit* (`read_tokens_env`, the `CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` row's "which is 25,000 tokens");
  - memory: *CLAUDE.md, recommended length* (`claude_md_lines`, "under 200 lines per CLAUDE.md file"), *CLAUDE.md, skipped over* (`claude_md_mib`, 4 MiB), *MEMORY.md, lines loaded* and *size loaded* (`memory_lines` 200, `memory_kb` 25).
- From the installed Claude Code, read as bytes and never run (`read_cc()`, `mmap`): the Read tool's defaults object `defaultFileReadingLimits??={maxSizeBytes:A,maxTokens:f()??B}` and its description's `Reads up to ${C} lines`, each minified name then resolved to its one `NAME=<digits>` in the file: *Read in Claude Code, one call* (`cc_read_tokens` 25000), *lines per call* (`cc_read_lines` 2000), *largest whole file* (`cc_read_kb`, 262144 bytes = 256). Two values for one name, or a pattern gone: not found. Measured on 2.1.336 and 2.1.337 (other minified names, same numbers), about 3.5 s on the 381 MB `claude.exe`; a whole check about 5 s.
- Which Claude Code (`cc_file()`): `~/.local/bin/claude.exe`, else `claude` on PATH (an `.exe`, or the npm package's `cli.js` beside its shim). Its version, without running it (`cc_version()`): the `~/.local/share/claude/versions/` file of the same size, or the npm `package.json`.
- `KNOWN`: the values measured on 2026-12-05, the last known ones before any check, so a first check that finds them says nothing.
- No usage is spent: no `claude -p`, no API call; three GETs to code.claude.com with only `User-Agent: claude-plus-fa`.

## When
- `watch_limits()`, a thread of the panel, every `LIMITS_LOOK` 300 s (or at once when the switch is turned on, `limits_wake`) asks `due()`: never checked (`first`), Claude Code's file changed (path, size or time: `cc_sig()`, the version-change trigger), a week since the last check (`WEEK`), or a day after a check where a page or Claude Code could not be read (`RETRY`). Off (`"limits_watch": false`): no checks.
- A page that cannot be fetched, or no Claude Code found or readable, changes nothing (its keys left out, named in `failed`); a number missing from a page that was read is a change.
- Every check and every value that changed: one line in `~/.claude/state/agent-panel/limits.log`.

## Stored values and the notice
- `~/.claude/state/agent-panel/limits.json` (`LIMITS_FILE`): `checked`, `failed`, `cc` (`sig`, `version`), `values` (`{key: {value, at}}`; a number no longer found keeps its last value with `missing` and `why`), and `notice` (`changes` `{key: {old, new, why, at}}`, `budget_was` [characters, lines] when the notice began).
- A change joins the notice: the oldest old value kept, the newest new; a number back at its old value leaves it. A dismiss during a check keeps only what that check found new.
- The line (`sizes_view()` → `notice_view()` → `state()["sizes"]` → `drawSizes()`): above the update line on the right dock, under the strip's right end on top (360 px, in the region, the update line above it). Quiet: the update line's look, no pulse, no popup. *Claude Code's size limits changed:*, then one row per change in `SPECS` order: *<what>: <old> → <new> <unit>* (a missing one *→ not found on its page*, or *two different numbers by its phrase*) · **Source** (opens the page in the browser, `sizes_link()`; none for Claude Code's own rows, whose label names its version), then *The memory.md budget follows: 50,000 → 60,000 characters* when the budget moved · **Dismiss** at the last line's end. Dismiss fades it out while its height closes (opacity only under reduced motion); the values stay. Off: no line.

## The budget that follows
- `memory-budget.py budget()` (and the same arithmetic in `agent-panel-limits.py budget_of()`, `tools/test-limits.py` checks they agree): tokens = Claude Code's own `CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS` when the hook's environment sets it, else stored `cc_read_tokens`, else `read_tokens`; characters = tokens × `CHARS_PER_TOKEN` 2, at most the whole-file size (`cc_read_kb`, else `read_file_kb`) × 1024 / `BYTES_PER_CHAR` 2, rounded down to a thousand; lines = stored `cc_read_lines`. Nothing stored: `BUDGET` 50,000 characters and `LINES` 2,000. A missing number keeps its last value; the watch off keeps the last values found.
- Why 2 characters a token: measured 2.6 to 3.0 in our text (Turkish and English), so 2 leaves about a quarter of the limit as margin, and 25,000 tokens gives the 50,000 used before. 2 bytes a character covers Turkish letters in UTF-8; at today's 256 KB the size never binds first.
- `memory-budget.py` warns past the characters, else past the lines (*has n lines, over the 2,000 lines one Read returns*); its `rules(chars)` say the same characters; `context-guard.py rules_now()` loads `memory-budget.py` beside it for them (`RULES`, the default text, when it cannot).

## Settings
- *Watch Claude Code's Size Limits* (`limits_watch`, on unless `false`), the last row of the settings view. Hint *Once a week, and after Claude Code updates, reads Claude Code's documentation and the installed Claude Code for how much of a file Read returns and how much of CLAUDE.md and MEMORY.md loads. A change shows as a line in Field Agents, and the memory.md budget follows Read's limit.*; tooltip on *Turns it off. No checks and no line; the memory.md budget keeps the last limits found.*, off *Turns it on. Checks now if a week has passed, then once a week.*; after a change *On. Claude Code's size limits are checked once a week and after it updates.* or *Off. No checks and no line; the memory.md budget keeps the last limits found.*

## Limits
- The Claude Code patterns are the minified bundle's shape on 2.1.336 and 2.1.337; a rewrite of that code shows as *not found in Claude Code's code* (never a guessed number) until the patterns are updated.
- A Read made with `allow_large` (Claude Code 2.1.296 and later) can go past the token limit; the budget still keeps files readable by a plain Read.
- The phrases are today's wording; a reworded sentence shows as *not found on its page*, which is the signal to look at the page and update `SPECS`.

## Tests
- `tools/test-limits.py` (`python -I`): the saved excerpts in `tools/limits-pages/` (current numbers, a changed one, a missing one, two different ones), the HTML fallback, a made-up Claude Code file (other minified names, a name set twice, a pattern gone), the version without running it, `due()` (first, weekly, retry, Claude Code changed), the notice (a change, a missing number, a change back, a failed page, Dismiss), the budget in both files, the hook on a temp home reading the stored value (and the environment override, the line limit), the guard's rules, MANIFEST and uninstall.
- `tools/test-settings.py`: the row, its texts, off saved, on waking the watch.
- `tools/sizes-shots-trial.py OUT [--dock top]`: the line in the hidden test instance with a made-up notice (a docs change, a missing number, Claude Code's own row, the budget line), Dismiss, the Settings row on and off; texts and tooltips in `sizes.json` (screenshots, then delete them).
