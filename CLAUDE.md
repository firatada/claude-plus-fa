# claude-plus-fa

Add-ons for Claude Code on Windows, so a session and its context are never lost. Public repository; one code base for everyone. The maintainer's own behaviour differs only through `~/.claude/claude-plus.local.json`, which lives outside the repo.

1. Limit fallback: when the usage limit ends a turn, a themed window offers to continue the session on z.ai GLM, on Codex or on the API credit (`claude -p` on an Anthropic key, never the subscription), with set-up steps for whichever is not ready; once the limit resets and GLM or Codex is idle, the same window offers to continue it with Claude again, carrying what Codex did into the same transcript.
2. `glm` command: Claude Code on GLM, sharing `~/.claude`.
3. Status line: model, context, 5-hour and weekly usage bars with reset times.
4. Context guard: past 90 % Claude documents everything and writes `handoff.md`.
5. Compaction: extra summary instructions before, `handoff.md` + `memory.md` read back after.
6. New sessions start from `handoff.md` when the project has one.
7. Prompt recall: the status line's second line shows your last prompt, so you never scroll up to find it.
8. Field Agents (the panel; called Agent Panel before): every session on the PC in a list docked to the right edge; a click resumes it in its own folder; resting the pointer on a card opens it with what runs in its background, grouped under the prompt you typed that started each piece; right-click hides, closes or deletes one.
9. Reply to passages: select part of Claude's answer, type `: your answer`, press Enter; the selection goes with the prompt as the passage being replied to. Several selections are numbered in the screenshot strip, and `:1 yes :3 no` answers each by number in one prompt.
10. In-app updates: Field Agents shows one line when a newer GitHub release is out; Update installs it, rolls back on failure, and reopens the panel as it was. Releases: `tools/release.py`.
11. Report a Bug: the foot's bug button shows everything a report sends (what happened, an optional e-mail, version and PC, masked pictures of the claude-plus windows, the log and the last actions, masked) and sends it only on Send; on the maintainer's PC new reports are pulled and a restricted Claude session proposes a fix on a branch of its own, waiting for his approval.
12. Servers: *Servers n* beside Status lists the servers your own programs run on localhost, marks the ones idle for 15 minutes so you can close them (after a confirm, the same process found again first), and Keep leaves an always-on one alone.
13. Page Notes (trial): press Page Notes beside a server in Servers, or at the top of the Reply window; Field Agents presses your own Page Notes bookmark in Chrome or Edge (drag it to the bookmarks bar once, from Settings). Click an element, write a note; Send to Session puts the notes into that project's prompt (you press Enter), Copy puts them on the clipboard; the same button closes it.
14. Notes on a screenshot: in the strip's preview, Add Note numbers a spot or a box and takes a note beside each; Send to Session pastes the picture with its numbers and the numbered notes into the session you choose, Copy with Notes puts the same on the clipboard; notes stay until you delete them.

Install or reinstall: double-click `install.cmd` (or `python install.py`). Remove: `uninstall.cmd`. Both are safe to rerun.

- [`README.md`](./README.md) — the public description: what it does, install, own steps, uninstall, limits.
- [`memory.md`](./memory.md) — what is true now: what each file does, where it installs, settings and state files, gotchas, known limits; the limit fallback, the screenshot features and the background work with the opened card in [`memory/`](./memory/). Read it before any change AND before answering any question about how this works or should work; the code is only the implementation of those rules.
- [`trials.md`](./trials.md) — how it got there: the dated history and every test run, moved word for word from the old memory.md.
- [`LICENSE`](./LICENSE) — PolyForm Strict.
- Maintainer's knowledge base, outside this repo: `claude-plus-fa.md` (what the package is and the decisions behind it), `claude-code.md` § "Falling back to another provider when the usage limit hits", `desktop-apps.md` (tray techniques).

## Writing for users
- **Running a `.cmd` file means double-clicking it.** Wherever a doc or a reply tells the user to run `install.cmd` or `uninstall.cmd`, say to double-click it in the claude-plus-fa folder. The terminal form (`.\install.cmd`) may follow as the alternative; it never leads.
