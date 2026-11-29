<p align="center"><img src="mascot/logo.png" alt="The Field Agents hero, a big-headed chibi in a violet FA cap" width="140"></p>

# claude-plus-fa

We add to [Claude Code](https://code.claude.com) on Windows, so you never lose a long session or its context.

- We work through Claude Code's own hooks and status line; we never change Claude Code itself.
- An independent project, not made or endorsed by Anthropic.

## What you get

### Status line in your terminal

<img src="docs/img/status-line.png" alt="The status line under the prompt: model, context, 5-hour and weekly usage with reset times, and the last prompt" width="825">

- We show the model, how full the context is, and your 5-hour and weekly usage with their reset times.
- Bars are green under 50 %, yellow under 80 %, red above.
- On the second line we show your last prompt in full (up to 12 lines), so you never scroll up to find it.

### Auto compact and auto memory

- At 90 % context, well before Claude Code compacts on its own, we have Claude commit your finished work, update the project's `memory.md` and write a `handoff.md` for you, saying where the work stands and what comes next.
- When Claude Code compacts, we give it extra instructions for the summary.
- Right after the compaction we have Claude read `handoff.md` and `memory.md` back and tell you which files it read.
- When you start a new session in a project that has a `handoff.md`, we have Claude read it and `memory.md` first.

### Usage limit: carry on with GLM or Codex

<img src="docs/img/limit-dialog.png" alt="The Usage Limit Reached window with Cancel, Continue With GLM and Continue With Codex" width="540">

- When your Claude limit runs out, we offer in this window to continue the session in a new window, from where it stopped. It comes once per session, named like it; subagents and `claude -p` runs never open one.
- **Continue With GLM**: free models from [z.ai](https://z.ai) (GLM-4.7-Flash, GLM-4.5-Flash). It keeps writing into the same conversation, in a window of its own named like the session. Needs a free z.ai key (see below).
- **Continue With Codex**: OpenAI's coding agent on your ChatGPT plan. We move the conversation to a Codex thread with its full history, in a window of its own named like the session, and tell Codex to read your `CLAUDE.md` files and follow them. It opens in the session's folder without stopping on a question: we mark the folder trusted in Codex, as its own **Trust and continue** would do, unless you already answered that for it. Once GLM or Codex runs, we close the old Claude window (not while it still runs background work).
- For whatever is not ready yet we show **Set Up GLM** or **Set Up Codex**, with a button for each step. The window notices each finished step by itself.

<img src="docs/img/limit-dialog-setup.png" alt="The same window with the Set up Codex steps open: one done, two with buttons" width="540">

- When the limit resets, we wait for GLM or Codex to finish its turn, then offer to bring the session back to Claude. Coming back from Codex, we first give Claude a record of everything Codex did, so the Claude conversation stays one piece.
- Close the GLM or Codex window and we bring the session back to Claude (from Codex with that record). After Codex, before the limit resets, Claude Code waits and goes on when it does.
- To go back any time, right-click the session in Field Agents and pick **Back to Claude**.
- With the `glm` command you run Claude Code on GLM by hand, with your usual sessions and settings: `glm`, or `glm --resume <session>`.

### Field Agents: every session in one list

<img src="docs/img/agent-panel.png" alt="Field Agents: one session asking (its hero waves), one with background work (its hero conducts), one working (its hero runs), one open (its hero stands), closed ones greyed (their heroes asleep), usage bars at the bottom" width="280">

We list every Claude Code session on your PC on the right edge of the screen, the one with the latest prompt or reply first, with a search box. Each session is an agent at work in the field, hence the name (it was called Agent Panel before). It takes no screen space: the window you work in covers it.

- **Red**: the session asks you something. We keep it at the top; a permission prompt makes its card pulse.
- **Green**: the session is working, or work it started still runs in the background. Its dot turns while the session itself works, and the clock shows how long the current turn has run.
- **Turning badge**: work the session started in the background (a subagent or a `claude -p` run), with the number of runs.
- **Purple**: open and waiting for you. **Grey**: closed.
- The hero on each card shows what its session is doing: it waves when the session asks you something, conducts while background work runs, runs while the session works, stands while it is open and sleeps when it is closed. Now and then it glances at you.
- **Rest the pointer on a card** and we open it downward to show what its session is working on: every subagent, Workflow agent, `claude -p` run and background command still running, grouped under the prompt you typed that set it off, newest prompt first, each with how long it has run (*14 min*). Agents are numbered *Agent 1*, *Agent 2*, ...; a Workflow's agents sit together under one *Workflow* line with its name. Your last prompt comes first, alone when it started nothing still running. When they do not all fit, click *and n more* for a column of them all beside the panel.
- Each card shows how full that session's context is. The bottom shows your 5-hour and weekly usage.
- **Red !** on the card's right edge: we warn you that an open session you left idle is about to lose its prompt cache, which Claude keeps for an hour after the last prompt or reply. It blinks with a soft sound 15 minutes before, faster with a sharper sound 5 minutes before; after the hour it turns into a still grey ring. Point at it for the minutes left and how many tokens the next prompt there pays for again. A prompt in that session clears it. Turn it off in **Settings** (**Warn Before a Session's Cache Expires**); the tray's **Alert Sound** silences its sounds too.
- **Green ↻** in the same place: our keep-alive (below) refreshed that session's cache. Point at it for when, how many are left and when the cache now expires.

Using it:
- Click an open session and we bring its window to the front, even from the notification area (Windows Terminal's **Hide Terminal in the notification area when it is minimized**). Click it again and we put it away.
- With that Windows Terminal setting on, we keep a taskbar button only for the terminal in front: whenever a Windows Terminal window comes to the front (a card, the taskbar, Alt+Tab, a click), we send the other Windows Terminal windows to the notification area, still running, and bring them back from their cards.
- When you Ctrl+click a link in a session's terminal, we bring what it opens to the front, even when Windows would leave the browser or editor behind the terminal.
- Double-click a closed session and we open it in its own folder, in a new terminal, as `claude --resume <session> --dangerously-skip-permissions`.
- Click **+** right of the search to start a new session: pick one of the last 10 folders you worked in, or **Choose folder…** for any other. We open it in a new terminal there as `claude --dangerously-skip-permissions`.
- Right-click a session to **Hide** it, **Close** it, or **Delete** it (we move its conversation to the Recycle Bin and never touch your project files).
- We list hidden sessions, sessions whose folder is gone and `claude -p` runs under **Hidden, Deleted and Headless** at the bottom. We take a finished `claude -p` run off the panel 24 hours after its last prompt or reply (`"headless_hours"` in `~/.claude/claude-plus.local.json` changes this); its conversation stays on disk.
- Open or hide the panel with `Ctrl+Alt+C`, its tray icon, or the **Field Agents** icon on your desktop. We start it when you sign in to Windows.
- The tray icon shows your 5-hour usage as a number. Click it and we also bring back the Claude Code terminal you were last in.
- **Status** opens [status.claude.com](https://status.claude.com/); its dot shows whether Claude has an outage.
- The gear right of **Status** opens **Settings** in the panel. We save a change there at once and keep it, also through a reinstall. The back arrow, the gear again or `Esc` closes it.
- If a Claude Code update breaks `claude`, we repair it with `claude update`.
- Drag the header to the top edge to make it a row of tabs (the tray menu does this too):

<img src="docs/img/agent-panel-top.png" alt="Field Agents docked at the top as a row of session tabs, each with its hero" width="880">

When a session starts waiting for your answer, we drop this alert in at the top of the screen with three knocks. Click the session to go to it. It never takes the keyboard from what you are typing.

<img src="docs/img/waiting-alert.png" alt="The Waiting for your answer alert listing one session" width="420">

### Reply window: answer Claude paragraph by paragraph

Answer Claude's reply where you read it.

<img src="docs/img/reply-window.png" alt="The reply window beside the screenshot strip: session tabs on top, a row of pinned replies under them led by Latest, the line naming the session, Claude's reply with one passage marked :1, a table, an answer in blue under the first question, and in the bottom bar the box answering the whole reply beside the Copy and Send to Session buttons" width="880">

1. While a Claude Code session is open, we open the reply window at the top left of the screen, beside the screenshot strip, with a tab for each open session. We show every reply Claude gave since your last prompt in that session, formatted as in the terminal (tables included). We follow the session you last typed in, and the session whose terminal you click or switch to; click a tab to see another.
2. Click a paragraph, a list item or a table. A box opens under it: type your answer. Enter finishes it and leaves the box (the text stays), Shift+Enter starts a new line. Esc works as in Claude Code's prompt: in a box with text the first Esc shows *Press Esc again to clear*, and a second one within 2 seconds empties the box (Ctrl+Z brings the text back); in an empty box Esc leaves it. Tab opens the next block's box (Shift+Tab the previous one) across all replies shown; a box Tab leaves empty closes, one with text stays, and at the last block Tab leaves the box. Click the paragraph again to close an empty box; a box with text stays open. Dragging to select text never opens one. Code blocks show as one line; click one to open it.
3. Click **Send to Session**. We bring the session's terminal to the front and paste each reply you answered in full, with each answer under the passage it answers, led by **My answer to** and that passage's first line, so Claude knows which item it belongs to. Claude Code may show the block as a collapsed paste. Press Enter to send it. Your answers stay in their boxes: press **Send to Session** again to paste the same block once more, for example after deleting it in the terminal by mistake.

- We give Claude each paragraph you answered, with your answer.
- To answer the reply as a whole, type in **Answer the whole reply**, beside **Copy** and **Send to Session**. It works like every other answer box (Enter, Esc, Space to speak, **I approve**, pictures and files), and we keep it the same way. We give it to Claude after the whole quoted reply, as your answer to all of it.
- Hold **Space** in an answer box to speak your answer, as in Claude Code: a space appears, then *Listening…* with a level meter; your words appear at the cursor while you speak (the newest ones dim until they settle), and when you let go we fill in the rest. Esc while you speak, or while it is still transcribing, cancels that answer: we put nothing in and the box keeps what it had. A quick tap still types a space. By default Claude Code's own voice input does the listening, in a hidden Claude Code we keep running for this; when it cannot, we hand that answer to a local speech-to-text server (see [Speak your answers](#speak-your-answers)). We keep nothing. When the microphone or the server is missing, the note under the box says so, with a link that helps.
- An empty answer box shows **I approve** at its right end: click it to put that text in the box, then keep typing or press **Send to Session**. It goes once the box holds text. To use your own words, or more than one, put `"quick_answers": ["I approve", "Not now"]` in `~/.claude/claude-plus.local.json` (one button each, in that order; `[]` for none).
- Paste into an answer box whatever you would paste into the terminal: text as usual; a screenshot or a copied image (Ctrl+V, or **Alt+V** as in Claude Code); files copied in File Explorer. You can also drag pictures and files onto a box, or onto a paragraph to open its box. Each shows in the box as a small chip (a thumbnail for a picture) with an **x** to take it out. We give them to Claude with that answer: the pictures attached as if pasted in the terminal, the other files as their paths. We save a pasted picture under `~/.claude/state/agent-panel/reply-files` and delete it a day after no answer holds it.
- Links work here even when the terminal wraps them: click one to open it. We open web links in your browser; `file:///` links, and Windows paths such as `C:\Users\you\shot.png` that exist on your PC, with the app Windows uses for that file or folder (a program or script we show in File Explorer instead of running it). A missing file says *File not found* next to the link.
- We keep your answers until you type a new prompt in that session, even if you fold the window or restart. To remove one, empty its box.
- With no answer typed, **Copy** and **Send to Session** take the reply as it is.
- Click **Pin** at the top right of a reply to keep it: it becomes a chip under the tabs, still there after newer prompts and restarts. Click the chip to read and answer it again (your answers stay with it as long as it is pinned), **Latest** to go back, its x to unpin it. A session keeps 8 pins.
- **Copy** puts the same line and the paragraphs on the clipboard, to paste anywhere else.
- To copy only part of what is shown, drag anywhere in the replies, on text too, to draw a rectangle. We highlight every block it touches whole while you drag; drag past the top or bottom edge to scroll. When you let go, the rectangle disappears and those blocks are already on the clipboard as Claude wrote them (markdown: links, tables and code blocks intact), with a short *Copied* at the corner; the copied blocks stay highlighted for a moment, then fade, so you see what was copied. To change it, drag again. Esc while dragging cancels it. A click still opens the answer box or the link; a double click selects a word and a triple click a paragraph, which Ctrl+C copies. A drag inside an answer box selects its text, and a code block's own scroll bar still scrolls it.
- The same rectangle answers everything in it at once: when you let go, its blocks get one frame and an answer box opens under the last one. Type there, for example *I approve*, and we give Claude those blocks quoted together with your answer under them, marked as one answer to all of them. A block inside the frame can still have its own answer as well. Drag over a framed area again to extend it; leave its box empty to remove it. A rectangle across two replies is only copied.
- The arrow at the top right folds the window to its tabs; click it or a tab to open it again. Drag the tabs' row to move the window and the strip together.
- **Send to Session** types only into the session's own terminal window, at the cursor; we leave text already in the prompt as it is.
- We do not show Codex sessions.

### Answer passages from the terminal

Answer any part of Claude's answer straight from the terminal, without retyping it.

<img src="docs/img/reply-numbered.png" alt="A Claude answer with three questions and the prompt :1 yes, keep it :2 no, only in the app :3 after the release" width="825">

1. Select a question in Claude's answer with the mouse. Do the same for each question you want to answer.
2. We number each selection, shown as `:1`, `:2` where it stands in the reply window (picture above).
3. Type your answers by number: `:1 yes :3 no`. Press Enter.

- We give Claude each passage you answered, with your answer, and leave out the ones you skip.
- With one selection, a prompt that starts with `:` is enough: `: yes, do it`.
- We empty the list when you send any prompt in that session.
- `:1` inside backticks, a code block or quotation marks is plain text, and so is `:1` inside a passage you pasted from Claude's reply.
- We cut a passage at 4,000 characters and tell Claude so.
- The numbered list needs Field Agents running with its strip on. Without it, `: your answer` quotes whatever is on the clipboard.
- At install we turn on Windows Terminal's **Automatically copy selection to clipboard** once. In another terminal, press `Ctrl+C` after selecting.

### Screenshots in one place

- We save every screenshot you take (`Win+Shift+S`, Snipping Tool, `PrintScreen`) at once in a `screenshots` folder on your desktop, named after the window and the time.
- Paste one into a Claude Code session and we move it into a `screenshots` folder in that project. We add that folder to the project's `.gitignore`, so it never reaches git.
- The strip at the top (pictures above) shows your last three screenshots and the ones you **Pin**. Click a card to see it large. **Copy** on a card, or **Copy as Text** in the large view, puts the file's path and the text read from the picture on the clipboard, which costs Claude far fewer tokens than the picture. **Copy as Image** in the large view puts the picture itself on the clipboard, to paste into Paint, Word, a browser or a chat app.
- While the panel runs, `Ctrl+V` or `Alt+V` in a Claude Code session pastes a copied picture at once, where the cursor is:

<img src="docs/img/paste-image.png" alt="A prompt with [Image #1] and [Image #2] between words" width="825">

We never delete a screenshot on our own and never send one anywhere.

### Google Drive pause: Drive syncs while Claude is idle (off unless you turn it on)

Google Drive for desktop can take a large share of the CPU while it syncs. With this on, we let Drive run only while you are not using Claude Code:

- After 30 minutes with no prompt, no finished reply and no session working, in any Claude Code session on the PC (`claude -p` runs too), we start Drive, without a window, and it syncs.
- At your next prompt in any session we quit it at once. We ask Drive to quit first, and stop it only if it does not within 20 seconds; it resumes any upload left unfinished the next time it starts.
- We only ever quit a Drive we started. A Drive you started yourself we leave alone.
- If you quit the Drive we started, we do not start it again until you have used Claude and left it idle again.
- It works without Field Agents: two hooks and a Windows scheduled task (*claude-plus-fa Google Drive pause*, every 5 minutes) do the work.
- We write every decision to `~/.claude/state/drive-pause/drive-pause.log`.

Turn it on in Field Agents: click the gear right of **Status**, then the switch **Open Google Drive While Claude Is Idle**; **Idle Time Before Drive Opens** sets the minutes. Without Google Drive for desktop installed the switch is greyed out and says why.

Or, without the panel, in `~/.claude/claude-plus.local.json`:

```json
{ "drive_pause": true, "drive_idle_minutes": 30 }
```

| Setting | Default | Does |
|---|---|---|
| `"drive_pause"` | `false` | `true` turns the Google Drive pause on; `false` turns it off and removes its scheduled task |
| `"drive_idle_minutes"` | `30` | How long Claude Code must be idle before Drive starts |

We read both every time, so a change needs no reinstall. The panel writes the same two keys. Without Google Drive for desktop installed we do nothing.

### Cache keep-alive: idle sessions keep their cache (off unless you turn it on)

A prompt after the cache has expired pays again for the whole context (a 1-hour cache write costs twice the input price; reading it costs a tenth). With this on, we keep an idle session's cache alive for you:

- 10 minutes before the cache of an open, idle session expires (50 minutes after your last prompt or reply), we send it a keep-alive: *Keep-alive from claude-plus. This is not a task: use no tool, do not continue or check any work. Reply with the single word ok.*
- Only sessions with more than 100k tokens of context, at most 3 times before your next prompt (about 3 more hours). Not while the session works or waits for an approval or a question, nor on GLM or Codex.
- We send it as a separate `claude -p` run in the background that resumes a copy of the session (`--fork-session`, nothing saved, hooks off), so it reads the same cache and keeps it alive. When your session has Claude in Chrome on, we turn it on for that run too (`--chrome`), so its tool list, and with it the cache, stays the same. It cannot run a tool: we refuse every tool call before it runs, even the ones your settings allow. We do not touch your terminal, its prompt box or the conversation, and nothing it does shows up as your activity.
- Each keep-alive costs about a fifteenth of what the expiry would: on a 119k-token session it reads the 119k from the cache and writes 1k to 3k, about 0.04 USD at list price as Claude Code reported it, where a prompt after the expiry writes all 119k again at twice the input price.
- If one does not refresh the cache (or fails), we send no more until your next prompt, and the **Red !** comes back. We write every keep-alive to `~/.claude/state/agent-panel/keepalive.log`.

Turn it on in Field Agents: click the gear right of **Status**, then the switch **Keep Idle Sessions' Cache Alive**. Or set `"keepalive": true` in `~/.claude/claude-plus.local.json`. It needs Field Agents running.

## Requirements

- Windows 10 or 11
- [Claude Code](https://code.claude.com) and Python 3.8 or newer, both on `PATH`
- For GLM only: a free [z.ai API key](https://z.ai/manage-apikey/apikey-list)
- For Codex only: the [Codex CLI](https://github.com/openai/codex), the [Codex plugin for Claude Code](https://github.com/openai/codex-plugin-cc) and a ChatGPT sign-in (**Set Up Codex** walks you through all three)

## Install

Ask Claude Code:

```
Install claude-plus-fa from github.com/firatada/claude-plus-fa.
```

Or by hand:

1. On this page, click **Code**, then **Download ZIP**, and extract it.
2. In the extracted claude-plus-fa folder, double-click `install.cmd`.
3. Restart any open Claude Code session.

To update, double-click `install.cmd` again. It is safe to run as often as you like.

When you install, we:
- copy the scripts into `~/.claude`, and `glm.cmd` into `~/.local/bin` (added to your `PATH`);
- add our hooks to `~/.claude/settings.json`, after a backup (`settings.json.before-claude-plus`);
- set the status line only if you have none;
- create the z.ai key file `~/.claudex/profiles/glm/.env`;
- turn on Windows Terminal's copy on select once, after a backup;
- install `pywebview`, `pystray` and `pillow`, start Field Agents, add it to Windows sign-in and put its icon on your desktop.

## Get a free z.ai key

1. Sign up at [z.ai/model-api](https://z.ai/model-api).
2. On the [API Keys](https://z.ai/manage-apikey/apikey-list) page, create a key and copy it.
3. Ask Claude Code:

   ```
   Open the claude-plus-fa z.ai key file ~/.claudex/profiles/glm/.env in Notepad.
   ```

4. Replace `PASTE_YOUR_KEY_HERE` with your key and save. Never paste the key into a chat.

Without a key everything else works; the limit window then shows these steps under **Set Up GLM**.

## Turn things off

Put any of these in `~/.claude/claude-plus.local.json` (we never change this file when you install):

```json
{ "screenshots": false, "paste_keys": false, "shot_strip": false }
```

| Setting | Turns off |
|---|---|
| `"screenshots": false` | Keeping screenshots, the strip and the numbered reply list |
| `"paste_keys": false` | Fast picture paste with `Ctrl+V` and `Alt+V` |
| `"shot_strip": false` | The strip and the numbered reply list (also the picture button in the panel's header) |
| `"minimize_other_terminals": false` | Sending the other Windows Terminal windows to the notification area when one comes to the front |
| `"quick_answers": []` | The **I approve** button in an empty answer box |
| `"rule": "<where your steps live>"` | Our built-in 90 % steps: Claude follows yours instead, for example `"the global CLAUDE.md, section \"Saving work\""` |

- The alert and its sound: the panel's tray menu, **Alerts** and **Alert Sound**.
- Field Agents: **Quit** in its tray menu (we start it again at the next sign-in).
- Copy on select: Windows Terminal, **Settings** > **Interaction**. It stays off, even after a reinstall.

## Speak your answers

When you hold **Space** in a reply window answer box, by default we pass it to a hidden Claude Code that Field Agents starts for this (no window, no tools, no MCP servers, the small model, in `%LOCALAPPDATA%\claude-plus\voice-host`): its own hold-to-talk records and transcribes, exactly as in a terminal, so it needs Claude Code's voice mode and your Claude sign-in, and the sound goes to Anthropic as it does from any terminal. We never submit anything in it, so it leaves no session behind; we empty its prompt after every answer. We restart it if it stops and end it when Field Agents quits. Its log, without your words, is `~/.claude/state/agent-panel/voice.log`.

When the hidden Claude Code is not ready, cannot be read, or reports an error, we send that answer to the speech-to-text server below instead (from the window's own recording, so nothing said is lost), and the log says why. `"dictation": "whisper"` in `~/.claude/claude-plus.local.json` uses the server alone.

The speech-to-text server runs on your own PC: `POST <url>/api/dictate` with a stretch of audio (WAV) as the body and `language` and `prompt` as query parameters, answering `{"text": "..."}` (errors as `{"error": "..."}`); `GET <url>/api/health` answers while it runs. While Space is held we send the words since the last pause again about every 1.5 s, one request at a time, so words show while you speak; on a CPU-only PC each request takes about 2 to 4 s, so the words come in steps of that size. Set it up in the same `~/.claude/claude-plus.local.json`:

| Setting | Default | What it does |
|---|---|---|
| `"dictation"` | `"claude"` | `"claude"`: Claude Code's own voice input, the server as the fallback; `"whisper"`: the server alone |
| `"dictation_url"` | `"http://127.0.0.1:8765"` | Where the server listens |
| `"dictation_server"` | none | The server's start script; we start a `.py` or `.pyw` hidden when the server is not running |
| `"dictation_app"` | none | What **Open Voice to Text** in a note opens |
| `"dictation_language"` | `"tr"` | The language you speak |
| `"dictation_terms"` | common English developer words, written the first time | Words the server should spell as written (sent as `prompt`); edit the list freely |

## Uninstall

In the claude-plus-fa folder, double-click `uninstall.cmd`. We then:

- remove our hooks, and the status line if it is ours, after a backup (`settings.json.before-claude-plus-uninstall`);
- close Field Agents, remove it from sign-in and the desktop, and delete the installed scripts;
- remove the Google Drive pause's scheduled task (a Drive we started keeps running);
- turn copy on select back to how it was, unless you changed it since.

Your own hooks and status line stay. So do your z.ai key file, `claude-plus.local.json` and your screenshots. Restart any open Claude Code session.

## What we cannot do

- Windows only.
- Codex keeps its own conversation. We carry what it did to Claude as a record when the session comes back to Claude, never twice.
- After GLM, a session you resume by hand needs `claude --resume <session> --model default`. We add this for you when you open it from Field Agents.
- Going back to Claude needs Field Agents running, except a resume by hand after Codex.

## License

[MIT](./LICENSE)
