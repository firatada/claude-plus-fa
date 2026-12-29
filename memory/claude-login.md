Parent: [`memory.md`](../memory.md) — Claude Code's own sign-in in Field Agents: the line when it has ended or ends within 3 days, Sign In (Claude Code's `claude auth login`, no window), the cards' *Sign-in ended*; current behaviour.

# claude-plus-fa: Claude Code's sign-in

What is true now; the measurements behind it in [`trials.md`](../trials.md) § 2026-12-29: easier sign-in.

## Scope
Owns: `agent-panel-claude-login.py`, the panel's `login_mod()`, `signin_stop()`, `last_turn()`, `login_file()`, `login_runner()`, `signin_view()`, `card_signin()`, `signin_start()`, `signin_cancel()` and the `signin` fields of `state()`, the page's `#login` line (`drawLogin()`, `loginParts()`) and a card's *Sign-in ended* flag, and their tests. Not here: the shared look of lines and buttons ([`look.md`](./look.md)), the cache warning's red ! ([`cache-warning.md`](./cache-warning.md)), the keep-alive ([`keepalive.md`](./keepalive.md)), where the file installs ([`files.md`](./files.md)).

## Claude Code alone signs in
- claude-plus never reads, copies, logs, sends or writes a token, a code or a password. From `~/.claude/.credentials.json` it takes the one field `refreshTokenExpiresAt` (matched in the file's bytes by `END_FIELD`; the file is never parsed) and the file's time; no other field is named in the module (a test checks).
- Sign In runs Claude Code's own `claude auth login` (`[CLI]`, else `shutil.which("claude")`) hidden (`CREATE_NO_WINDOW`), standard input `DEVNULL`, standard output `DEVNULL` (it carries the sign-in address, never read), error output piped and read once for the failure's last line, anything token-like masked (`TOKENISH`), the pipe closed after. Its environment is `clean_env()`, its folder the home.
- Claude Code opens the browser itself and waits on a `127.0.0.1` port for the browser's return; on the same PC nothing is typed (its *Paste code here if prompted >* is only for a browser on another machine). It ends by itself: 0 signed in, 1 with *Couldn't log in: <why>*.

## When the sign-in has ended
- Known from the transcript: a session's last real activity (`last_turn()`, the same read that gives its `at`, no extra read) is Claude Code's `<synthetic>` assistant line with `isApiErrorMessage`, `error` `authentication_failed`, `/login` in its words and one of `ENDED_WORDS` (*Login reached its time limit*, *Login expired*, *OAuth token revoked*, *OAuth access token has expired*, *OAuth token has expired*). `apiErrorStatus` 403 (a Cloudflare challenge, same `error`) and an API key's refusal (*Invalid API key*) are not it. The session gets `signin` = that line's time (`signin_stop()`), in `parse()` and in the live pass.
- Or from the file: `refreshTokenExpiresAt` already past.
- `claude auth status` cannot tell: it says `"loggedIn": true` after the end too, and the API refuses only when asked, so the transcript's line is the sign.
- A stop no longer counts (`resolved()`) once the credentials file was written after it and its end is still ahead: Claude Code signed in again (Sign In, /login in any session, or another way).
- Whoever signs in another way (`OTHER_WAY` set in the panel's environment or in `settings.json` `env`, or an `apiKeyHelper`) gets no line and no card reason on this PC's sessions.

## The line (`view()`, `signin_view()`; page `#login`)
- Only sessions of this PC's Claude Code count; one inside a WSL distro (its own sign-in) or held by GLM or Codex (`self.returns`) does not.
- *ended* (red, `.bad`): *Your sign-in to Claude has ended, so your sessions can't answer.* / *Sign in again to go on. Don't worry, your sessions and their work stay as they are.* / **Sign In**.
- *soon*, under `SOON` 3 days left (quiet): *Your sign-in to Claude ends on Thursday at 14:05 (in 2 days).* (today / hours under a day) / *Sign in again now, so your work doesn't stop.* / **Sign In**.
- *waiting*, from the press on (the page holds it until the panel's word for that run, `n`): *Waiting for you to approve the sign-in in your browser…* / *Your browser opened Claude's sign-in page. Approve there, then come back.* / **Signing In…** (busy ring, `aria-disabled`, a second press calls nothing) and **Cancel** (ends the run's process tree; the line goes back to how it was).
- *failed* (red): *The sign-in did not finish: <why>.* / *Your sessions still can't answer until you sign in.* / **Try Again**. Why: *Claude could not be reached. Check the internet connection* (network errors), *the sign-in was cancelled in the browser*, *nobody approved it in the browser within 10 minutes* (`WAIT_MAX` 600 s, then the run is ended), *Claude Code could not be started (…)*, else *Claude Code said: <its line>*.
- *done*: a drawn tick and *Signed in. Your open sessions go on with your next prompt.* for `DONE_FOR` 8 s, then the line folds away. Open sessions need no restart: the turn that failed stays failed, the next prompt works.
- Placed under the update line; on top a card of its own under the strip (`top: --strip + 6px + --updh`, 360 px, right 16 px), the notices under it lowered by `--loginh`. The words keep their node (`role="status"`), so a state is heard once. Contrast: `--red-deep` on `--red-tint` 5.4:1, `--muted` on `--panel` 7.3:1.

## The card
- A session whose turn stopped on it shows *Sign-in ended* first in its flags, in `--red-deep` (`.flags.stop`), with the tooltip *Claude Code's sign-in ended, so this session stopped. Press Sign In at the top of Field Agents, then send your prompt again.*; inside a WSL distro *Claude Code's sign-in in <distro> ended, so this session stopped. Open it, type /login there and approve in the browser, then send your prompt again.* (Sign In reaches only Windows' Claude Code). Its cache mark is left out (its words say why) and no keep-alive is tried for it.
- It goes when the session's last activity moves on (the next prompt) or Claude Code signs in again after it (not for a distro's session: its sign-in is not read).

## Cost and log
- No loop of its own: per push two `os.stat` (the credentials file and `settings.json`, 34 µs measured), the file read only when one changed; detection rides on `last_turn()`.
- `panel.log`: *sign-in started*, *sign-in worked*, *sign-in failed (exit code n[, timed out])*, *sign-in cancelled*, *sign-in could not start: <error type>*, *could not load agent-panel-claude-login.py: <error type>*; no words of Claude Code's.

## Tests
- `tools/test-claude-login.py` (23; all fail on the code before, 8e60d47): the words recognised and not, the one field, `other_way()`, every `view()` state, the runner on a stand-in `claude` (signs in, fails with masked why, one at a time, Cancel kills the tree, too long, its window, input and output), the panel parts by `ast`, the page in headless Edge on both docks and reduced motion, the shipping lists.
- `tools/login-shots-trial.py OUT [--dock right|top]` (not `-I`): each state in the hidden test instance with a stand-in `claude`; Sign In there never reaches the real Claude Code (`login_runner` replaced: in a throwaway profile `CLI` is missing and `shutil.which` would find the real one).

## Limits
- A real sign-in was not run by claude-plus's tests (the person's own to do): the success path is measured only on the stand-in; the failure path and the hidden start were measured on the real Claude Code 2.1.358 in a throwaway `CLAUDE_CONFIG_DIR`.
- A WSL distro's sign-in is not read or started; its card says to /login inside the session. Not seen on a distro with Claude Code installed.
- The quiet line rests on `refreshTokenExpiresAt` alone; a sign-in the server ends earlier (revoked, password changed) is known only from a session's stopped turn.
