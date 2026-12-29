<p align="center"><img src="mascot/logo.png" alt="The Field Agents hero, a big-headed chibi in a violet FA cap" width="140"></p>

# claude-plus-fa

We add to [Claude Code](https://code.claude.com) on Windows, so you never lose a long session or its context. We work through Claude Code's own hooks and status line and never change Claude Code itself.

An independent project, not made or endorsed by Anthropic.

## How to install

You need Windows 10 or 11, [Claude Code](https://code.claude.com) and Python 3.8 or newer on `PATH`. It installs for your user only, with no administrator rights.

Paste this into Claude Code:

```
Install claude-plus-fa on this PC. Go to the latest release at
github.com/firatada/claude-plus-fa/releases/latest, download the attached zip
whose name starts with claude-plus-fa-v (not the source code), unzip it and
run python install.py in the unzipped folder. If that download does not work,
clone github.com/firatada/claude-plus-fa and run python install.py there instead.
```

That is all. Restart any open Claude Code session afterwards. The first time it opens, Field Agents asks once for your e-mail address, so we can tell you about updates and stay in touch; your sessions, prompts and files are never sent.

The same prompt works wherever Claude Code runs on your PC: the terminal, the **Code** tab of the Claude Desktop app, and the VS Code or JetBrains extensions. A chat on claude.ai in the browser cannot do it, because it cannot run commands on your PC.

Or download the `claude-plus-fa-v...zip` file from the [latest release](https://github.com/firatada/claude-plus-fa/releases/latest)'s Assets, extract it, and double-click `install.cmd` in the claude-plus-fa folder.

## What you get

### Status line in your terminal

<img src="docs/img/status-line.png" alt="The status line under the prompt: model, context, 5-hour and weekly usage with reset times, and the last prompt" width="825">

We show the model, how full the context is, and your 5-hour and weekly usage with their reset times. On the second line we show your last prompt, so you never scroll up to find it.

### Auto compact and auto memory

At 90 % context we have Claude commit your finished work, bring `memory.md` and its `memory/` topic files up to date, log what was tried in `trials.md` and write `handoff.md`. After Claude Code compacts, and when you start a session in a project with a `handoff.md`, we have Claude read both first, plus the `memory/` file of the topic at hand.

### Usage limit: carry on with GLM, Codex or the API credit

<img src="docs/img/limit-dialog.png" alt="The Usage Limit Reached window with Cancel, Continue With GLM, Continue With Codex and Continue With API Credit" width="540">

When your Claude limit runs out, we offer to continue the session on z.ai's free GLM models, on Codex or on the API credit that comes with Max, from where it stopped. When the limit resets, we offer to bring it back to Claude, with a record of what Codex did. **Set Up GLM**, **Set Up Codex** and **Set Up API Credit** walk you through what is not ready yet.

### Field Agents: every session in one list

<img src="docs/img/agent-panel.png" alt="Field Agents: one session asking (its hero waves), one with background work (its hero conducts), one working (its hero runs), one open (its hero stands), closed ones greyed (their heroes asleep), usage bars at the bottom" width="280">

We list every Claude Code session on your PC at the right edge of the screen: red asks you something, green works, grey is closed, and an open one waiting for you shows no dot. Click an open session to bring its window to the front, double-click a closed one to resume it. Rest the pointer on a card to see what runs in its background.

### Reply window: answer Claude paragraph by paragraph

<img src="docs/img/reply-window.png" alt="The reply window: session tabs on top, the history list of earlier prompts at the left, Claude's reply with a table and three questions, answers in blue under the first and the third, and at the bottom the Answer the whole reply box beside Copy and Send All to Session" width="820">

Click a paragraph in Claude's reply and type your answer under it, or use **Answer the whole reply**. **Send All to Session** pastes every reply you answered into its terminal, each answer under the passage it answers (a reply shown alone goes even with no answer); when several replies show, each has its own **Send to Session** at its end, which pastes that one alone. Press Enter there to send it; if it still waits 30 seconds later, a red bubble beside Field Agents reminds you; click it to close it. An empty answer box offers **Agreed**, **No**, **Explain in More Detail** and **Explain More Simply**; set your own with `"quick_answers"` in `~/.claude/claude-plus.local.json`.

You can answer and send while Claude is still working. An answer you have not sent is never thrown away, not on a restart or an update: when its reply is no longer in the window, it waits under **Saved Answers** at the foot of the history list, to copy or delete.

### Answer passages from the terminal

<img src="docs/img/reply-numbered.png" alt="A Claude answer with three questions and the prompt :1 yes, keep it :2 no, only in the app :3 after the release" width="825">

Select questions in Claude's answer with the mouse, then type `:1 yes :3 no` and press Enter. We give Claude each passage with your answer.

### Screenshot strip

<img src="docs/img/screenshot-strip.png" alt="The screenshot strip with four cards, the fix login page card selected, and under it that screenshot shown large with Delete, Copy as Text, Copy as Image and Open" width="660">

The strip shows your last three screenshots and the ones you **Pin**. Click a card to see the picture large. **Copy** puts the file's path and the text read from the picture on the clipboard, which costs Claude far fewer tokens than the picture. Once you paste a screenshot into a session, its card shows the picture's `[Image #N]`: grey while it waits in the prompt, dark once the prompt is sent.

### Notes on a screenshot

Mark what to change on any screenshot, from any program. Open the picture from the strip and press **Add Note**. Click a spot or drag a box: a number appears with a box for your note. Enter keeps it. **Send to Session** puts the picture with its numbers and your numbered notes into the Claude prompt you choose; you press Enter. **Copy with Notes** puts the same on the clipboard. Notes stay until you delete them.

### Screenshots saved per project

<img src="docs/img/screenshot-folders.png" alt="A file tree: Desktop\screenshots holds the screenshots no session used; the project landing-page holds a screenshots folder whose files start with the session's name, and a .gitignore with screenshots/ added" width="680">

We save every screenshot you take at once in `screenshots` on your desktop. Paste one into a session and we move it into that project's `screenshots` folder, named after the session, and keep the folder out of git.

### Paste a picture at the cursor

<img src="docs/img/paste-image.png" alt="A prompt with [Image #1] and [Image #2] between words" width="825">

While Field Agents runs, `Ctrl+V` or `Alt+V` pastes a copied picture into the prompt at once, where the cursor is.

### Report a Bug

Something went wrong? Press the bug button at the bottom of Field Agents, say what happened and, if you like, leave an e-mail for questions. The form shows everything that will be sent before you press **Send**: the version, your Windows, the add-on's own log and your last clicks, and a picture of each claude-plus window, with your session names, replies and screenshots covered by grey boxes. Nothing leaves your PC until you press **Send**. No account is needed.

### Servers left running

**Servers** at the bottom of Field Agents lists the servers your own programs run on this PC (dev servers on localhost, inside WSL too): the port, the project, since when. One with no connection and no work for 15 minutes is marked **Idle** and listed first, so you can close it (Settings → **Mark a Server Idle After** changes the 15, from 5 to 240). **Close** asks first and ends only that server; nothing is ever closed by itself. **Keep** leaves an always-on one alone.

### Page Notes (trial)

On a page you are building, point at what to change and say it in a note. Once, drag **Page Notes** from Field Agents' **Settings** → **Page Notes** to the bookmarks bar of Chrome or Edge. Then press **Page Notes** beside your server in **Servers**, or at the top of the Reply window: Field Agents brings up your page in your browser and opens the notes there. Press **Add Note**, click an element and write. **Send to Session** puts every note, with the page and the element each one is about, into that project's Claude prompt; you press Enter. **Copy** puts the same on the clipboard. The same **Page Notes** button closes it; your notes stay. It works only on pages served from this PC (localhost). If a page blocks it, press **Copy for the Console** in Settings and paste that into the page's DevTools console (F12).

### Google Drive pause (off unless you turn it on)

We start Google Drive for desktop after 30 minutes with Claude Code idle and quit it at your next prompt, so its syncing never slows your work. Turn it on in Field Agents' **Settings** (the gear right of **Status**).

### Cache keep-alive (off unless you turn it on)

Before the prompt cache of a large idle session expires, we refresh it in the background, so your next prompt does not pay for the whole context again. Turn it on in Field Agents' **Settings**; **Most Keep-Alives per Idle Session** there sets how many it sends until your next prompt (3 by default, 1 to 10, a few cents each). When a card shows the red **!**, its tooltip says why no keep-alive will come.

## Updates and removal

To remove it, double-click `uninstall.cmd` in the claude-plus-fa folder. Your own hooks, a shipped skill you changed, `claude-plus.local.json` and your screenshots stay.

### Updates

When a new version is out, we say so in a blue line at the top of Field Agents. Click **Update** and we download it from this page, install it and reopen Field Agents as you left it; your sessions keep running. If the install fails, we put your version back. Every update is signed by us; one whose signature is missing or wrong is not installed. **Later** hides the line for a day, unless an even newer version comes out; Settings → About always shows whether a newer version is out, with **Update** there too, or **Check for Updates** to ask now. We check GitHub once an hour and send nothing about you; `"updates": false` in `claude-plus.local.json` turns the check off.

## More

- `glm` runs Claude Code on GLM by hand, with your usual sessions: `glm`, or `glm --resume <session>`.
- The API credit needs an Anthropic API key in `~/.claude/claude-plus-api.env` (a line `ANTHROPIC_API_KEY=...`), or in the `ANTHROPIC_API_KEY` environment variable; **Set Up API Credit** shows the file. Its runs are billed to the API credit, never to your subscription or extra usage.
- Limit used up and the session carries on with extra usage? We ask Claude there to keep its own turns short and hand the work to `cp-worker`, a worker on the API credit (same key), and flag the card *on extra usage · work on API credit* until the limit resets. Turn it off in Field Agents' Settings: **Work on API Credit When the Limit Is Used Up**.
- While a session works on API credit, Field Agents shows above Status until when your limit is used up and what your usage credits and the API credit have spent since (an estimate), each with a link to its page. Click an amount and type the balance that page shows: from then on the line says about what is left, and for usage credits what is left of the monthly spend limit. Turn it off in Settings: **Show What Is Left of Usage Credits and API Credit**.
- Type `/opus-lead-fa` in a session to run it as Opus lead: Opus talks with you and decides, and heavy jobs go to Sonnet 5.5 workers. We remind Claude of this on every prompt, tag its card *Opus lead*, and show above Status which model did the work since (turns and tokens). `/opus-lead-fa off` ends it.
- Before a manual `/compact`, type `/save-context-fa`: Claude writes what the session knows to your project's docs and commits it, so nothing is lost. Field Agents' Settings lists both commands. Changed either skill in `~/.claude/skills`? Installs and updates keep your copy.
- Hold **Space** in an answer box to speak your answer, as in Claude Code.
- Drag a session tab to put the tabs in your own order; it is kept, and a new session's tab enters at the left.
- Drag over part of a reply to frame it, then press **Pin** in its answer box: that part stays as a chip under the session tabs, to come back to just it.
- Double-click or right-click a pinned chip to give it a name; Enter keeps it, Esc cancels, and an empty name shows its time again.
- Drag a pinned chip to change the order; **Latest** always stays first.
- The reply window lists your earlier prompts in that session at its left, newest first: click one to see Claude's replies to it and answer them as you would the latest ones; **Show Older** loads more. A dot marks a prompt whose answers you have not sent yet. Its arrow folds the list to a thin strip of numbered buttons, 1 the latest.
- Turn a feature off in `~/.claude/claude-plus.local.json`, which we never change when you install: `"screenshots": false`, `"paste_keys": false`, `"shot_strip": false`, `"reply_window": false`, `"minimize_other_terminals": false`, `"terminals_off_taskbar": false`, `"quick_answers": []`, `"updates": false`.
- Click the tray icon (or press `Ctrl+Alt+C`) to hide Field Agents and every window it shows (the screenshot strip, the reply window, the preview); click it again to bring them back where they were. When another window covers Field Agents, one click brings it to the front instead. Your session terminals stay. The desktop icon opens Field Agents. Show Desktop (the button at the right end of the taskbar, `Win+D` or `Win+M`) hides them too, and they stay hidden until you click the tray icon; meanwhile the icon slowly breathes, and its tooltip says Field Agents is hidden.
- A session Field Agents opens does not ask Claude Code whether to trust its folder: we record that folder's trust flag in `~/.claude.json`, for those folders only, never removing it (see [`memory/settings.md`](./memory/settings.md)). Turn it off in Field Agents' Settings: **Open Sessions without the Trust Prompt**; folders already marked stay trusted.
- A window covering part of Field Agents, the screenshot strip or the Reply window? Rest the pointer on the part you can see and we bring all three to the front, while your typing stays in the window you were in; move away without clicking and we put them back under that window.
- Starting something new? Click **+** beside the search, then **New Folder…**, and type a name: we make the folder and start a session in it. A session started from **+** shows at once at the top of the list, so you can rename it right away.
- Rename a session from its card's right-click menu: we type `/rename` for you, or write the name into a closed session.
- Size the screenshot strip or the Reply window from any edge or corner, and drag each on its own: one never moves or resizes the other. Drop one near its first place and it goes back to its first place and size; near a screen edge it snaps flush (hold Alt to drop it freely). Where you leave them is kept after a restart. Close either with its ×, and bring it back with its button at the top of Field Agents.
- A session terminal you minimise leaves the taskbar and comes back from its card. **Show All Terminals** in the tray menu brings every one back.
- A session that handed work to another model (Codex, Gemini) gets turning violet dashes on its card while that agent works; rest the pointer on them to see which agent and how many runs. A `claude -p` run shows in the background-work count instead.
- A session kept on Google Drive, OneDrive, Dropbox, iCloud Drive or a drive that is not plugged in stays in the list while that drive is away: we flag the cause on its card ("Google Drive not running") and, if you open it, tell you what to start, with **How to avoid this** under it showing how to keep that project's folder on the disk (that folder only, never a whole drive); it works again by itself once the drive is back. For a project in OneDrive, Dropbox or iCloud Drive, right-click its card and choose **Keep on This Device**: its files then open even while that app is closed.
- The tray icon shows your 5-hour usage (your weekly usage when your account has no 5-hour limit): a filled tile while a session works, a white one once every session has stopped.
- Your project's `memory.md` stays short enough for Claude to read whole: when it, or a file under `memory/`, passes the budget (50,000 characters today), we tell Claude to clear out the history and split the rest by topic. Any other `.md` Claude writes past the same budget, and a `CLAUDE.md` past the 200 lines Claude Code recommends, get a reminder too (once a session): Claude plans the split, shows it to you and waits for your yes. The budget follows Claude Code's own Read limit: once a week and after Claude Code updates we check its documentation and the installed Claude Code, and a changed limit shows as a line in Field Agents with its source. Turn it off in Settings: **Watch Claude Code's Size Limits**.
- A doc split into child files (each opening with a line `Parent: [`plan.md`](../plan.md) — what it covers`)? When Claude reads the parent, we tell it which child files name it, beside it or one folder down, with what each covers, once per session, so it opens the one it needs. Turn it off in Settings: **Tell Claude About a Doc's Child Files**.
- Keep those limits in a doc of your own? Put its path in `~/.claude/claude-plus.local.json` as `"limits_doc"` (a table under `## Current limits` with the columns `Limit | Value | Unit | Source`, then a `Last checked:` line): a changed limit is then compared with your table, and **Update** shows the rows that would change before **Write** rewrites just those numbers (and commits that file if it is in a git repo).
- Claude started a server or a script and a console window landed in your taskbar? We ask Claude to start those hidden: a command that would open one is stopped with how to redo it, twice a session at most. In a session that skips permission prompts (those Field Agents opens too) and in `claude -p` runs we only remind Claude, and that command still runs. Documents, links and browsers open as before, and a window a script opens by itself is not caught. Turn it off in Settings: **Keep Claude's Local Commands From Opening Windows**.
- Claude Code stops to ask you about some PowerShell commands with `..` in a path, even when you skip permission prompts? We hand such a command back to Claude first, asking for the full path, so it goes on without you. If Claude sends the same command a third time, it goes through and Claude Code asks you. Only on Windows PowerShell 5.1: with PowerShell 7 installed Claude Code does not ask. Turn it off in Settings: **Avoid Claude Code's Question about “..” Paths**.
- Claude Code still stops to ask you about some commands even when you skip permission prompts, such as `rm -f "$DIR"/*.png`, where an empty `DIR` would point at the top of the drive. We hand such a command back to Claude before the question, with Claude Code's own safe rewrite (`"${DIR:?}"/*.png`, which stops instead of removing anything when `DIR` is empty), so it goes on without you. A rarer question, such as one about a long script Claude Code cannot read for sure, may show for a second and close by itself, and Claude is told how to do it another way. If Claude sends the same command a third time, it goes through and Claude Code asks you. Turn it off in Settings: **Avoid Claude Code's Safety Check Questions**.
- Windows Terminal stops every paste over 5 KiB to ask first, which would hold up **Send to Session**'s long answers, so we turn that warning off once when you install. Want it back? Turn on **Warn before a Long Paste in Windows Terminal** in Field Agents' Settings, or in Windows Terminal itself: we never turn it off again.
- Claude Code's **Ctrl+X Ctrl+K**, which stops all background agents, is turned off once when you install or update; **Escape** still stops Claude. To get it back, remove its line from `~/.claude/keybindings.json`.
- Windows Terminal's **Ctrl+Shift+W**, which closes a session's tab without asking, is turned off once when you install or update; the tab's × still closes it. To get it back, remove the `"ctrl+shift+w"` line from Windows Terminal's `settings.json` (**Ctrl+Shift+,** opens it).
- Your Claude Code sign-in has ended, or ends within 3 days? Field Agents says so at the top, and **Sign In** runs Claude Code's own sign-in in your browser. Your open sessions go on with your next prompt, with no restart. We never read or keep your token.
- Windows only. We do not show Codex sessions in the reply window.

## License

© 2026 Fırat Ada. Anyone, companies included, may install and use claude-plus-fa free of charge for any work, commercial work included, but may not change it, build another product from it, share or sell it, or take out its name and copyright notice: see the [license](./LICENSE) (the PolyForm Strict License 1.0.0 with one added permission).
