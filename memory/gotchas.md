Parent: [`memory.md`](../memory.md) — the traps of Windows, pywebview, WebView2 and Claude Code that this code works around; current knowledge, one line each.

# claude-plus-fa: gotchas

Moved whole from memory.md § Gotchas on 2026-11-26, when memory.md reached its budget.

## Scope
Owns: the platform and tool traps met while building claude-plus-fa, each with what to do about it. Not what a feature does (its own memory file) nor what cannot be done at all ([`limits.md`](./limits.md)).

## Gotchas
- Claude Code (2.1.334 and 2.1.335, measured) writes a session's `cwd` in its session file as it was started: an 8.3 short form stays short, and a folder reached through a junction is written as the junction's target. A session is never recognised by comparing its folder; give it an id (`--session-id`, honoured, the session file's `pid` the spawned process's) and record that.
- Claude Code 2.1.3xx (2.1.334 on this PC) asks the folder-trust question with 'No, exit' first, unnumbered, the cursor (`❯`) on it, and sets it up again within 0.3 s of drawing it, the cursor back on No: a key sent in that time is lost or undone, and an Enter after it answers No, so the hidden Claude Code ends. The old answer '1' left it on No (here; it answered No on a Windows 11 PC), so no prompt came and every take went to Voice to Text. `answer_trust()` presses the Yes option's number when there is one; else it waits until the question has been on screen `TRUST_SETTLE_S` 1 s, sends the arrow key (again every `TRUST_RETRY_S` 0.5 s while the cursor has not moved), and presses Enter only once the screen shows the cursor on the Yes line.
- Claude Code 2.1.334 on a Windows 11 PC showed no 'listening…' while a Space hold recorded: 'keep holding…', then only its level meter on the prompt line, 1.6 s after the first Space. On this Windows 10 PC 2.1.334 shows 'listening…' and the meter together, 0.3 s after it. The voice host counts the meter as listening (`VoiceHost.metering()`, [`dictation.md`](./dictation.md) § Voice host).
- A panel started from Git Bash passes on `MSYSTEM` (`MINGW64`, `UCRT64`): on a Windows 11 PC the hidden Claude Code then took its console for mintty and a Space hold never recorded (on this PC it records with `MSYSTEM=MINGW64` too). The voice host's `clean_env()` drops `MSYSTEM`, `MSYSTEM_*` and `MINGW_*` unless set in Windows itself.
- Claude Code (seen from 2.1.278 to 2.1.332) stores a pasted text it folds (`[Pasted text #N +M lines]`; a 3-line paste goes in as typed and is not wrapped) inside the prompt as `<pasted_content id="ab12">` + newline + the text + newline + `</pasted_content id="ab12">`, in the transcript and in the `UserPromptSubmit` hook's `prompt` alike; a prompt that starts with a paste then starts with two newlines and `<`, like the lines Claude Code writes itself (`<command-name>`, `<local-command-stdout>`, `<bash-input>`, `<system-reminder>`, `<task-notification>`). Every reader takes such a prompt as the user's and its words as what the wrappers hold (`prompt_words()` in `agent-panel.pyw` and `glm-fallback.py`, `PASTED` in `prompt-recall.py`); any other leading `<` stays a system line.
- In a contenteditable box Chromium leaves the caret before a `contenteditable="false"` chip that ends the line after `insertHTML`; set it after the chip explicitly (an explicit range after it types fine). Playwright MCP refuses `file:` pages: serve a harness from 127.0.0.1 (a free port; 8765 is taken on this PC).
- In headless Edge with `--virtual-time-budget`, timers run on virtual time but a `FileReader` finishes in real time: a test waiting for one must spin a little between short waits.
- Claude Code appends lines with no turn to an open session's transcript (`last-prompt` to `atis-latch`, `bridge-session`, `data-flow-records`, `away_summary`, `cost-state`), even a day after its last prompt: a transcript's file time is not its last activity.
- A pywebview window shown only by `SetWindowPos(SWP_SHOWWINDOW)` stays blank white (no `WM_SHOWWINDOW` reaches WinForms); show it once with `ShowWindow`.
- pywebview 6.2 activates every window it makes (WinForms applies `MinimumSize` and `TopMost` with `SetWindowPos` without `SWP_NOACTIVATE`, `Show()` is `SW_SHOW`, Shown calls `webview.Focus()`, `show()` calls `Activate()`); `focus=False` only adds `WS_EX_NOACTIVATE`. Hence `quiet_forms()`.
- pywebview sets an empty `window.pywebview.api` before adding the methods; a call in that gap throws. Wait for `pywebviewready`.
- pywebview's `create_window` default `text_select=False` appends `body { user-select: none; cursor: default }` (its `customize.js`) once the page has loaded, so nothing is selectable that does not set `user-select` itself; headless Edge never adds it. Page tests that check selection load the page with that style (`test-reply.py` `page_html(pywebview=True)`).
- DWM draws the frame's shadow and border round the whole window rectangle and ignores the window region.
- WebView2 draws no see-through pixels and does not take a layered parent; translucent effects need a separate layered window.
- An owned window stays above its owner but does not hide with it.
- `SetForegroundWindow` can succeed while another window stays over the target; follow it with HWND_TOPMOST then HWND_NOTOPMOST. From ctypes pass them as `c_void_p(-1)` / `c_void_p(-2)` (a bare `-1` fails with error 1400).
- The foreground event can arrive before Windows Terminal raises its window; maximise, restore or drag of the front window gives only `EVENT_OBJECT_LOCATIONCHANGE`.
- `WM_CLOSE` to a console window under Windows Terminal (the default terminal here, `HKCU\Console\%%Startup` DelegationTerminal) closes every tab; a process ending with exit code 0 makes it close only its tab.
- `UnregisterHotKey` from another thread fails (error 1419); a dead process's hotkeys are freed.
- WSLg's `msrdc.exe` reads every text clipboard at once, quiet formats or not.
- `wsl.exe ... -- <cmd>` runs `<cmd>` through a shell of its own first, so `$?` and `$var` in it are expanded before the inner `bash -c` sees them (measured: `ec=` empty); `--exec` passes the arguments as they are.
- A `WS_EX_NOACTIVATE` window with no taskbar button gets no `HSHELL_FLASH` (a test window needs `WS_EX_APPWINDOW`); a message-only window gets no shell hook.
- pythonw started detached has an invalid stdin (OSError 9 from `subprocess`): pass `stdin=DEVNULL`.
- pystray loads its ICO with `LR_DEFAULTSIZE` (32 px at 100 %) and the tray shrinks it.
- Chromium sends a wheel to the window under the pointer; an inactive strip gets none with Windows' "Scroll inactive windows" off.
- The panel is not topmost, so a drag on a covered panel lands on the window above it; raise it first (Ctrl+Alt+C).
- A hook's detached child was killed when the hook ended; that is why the dialog waits inside the hook.
- Testing `/compact` from Git Bash needs `MSYS_NO_PATHCONV=1`.
- A pywebview window the user types into must not get `focus=False` or `WS_EX_NOACTIVATE`: a click then never gives it the keyboard.
- A pywebview page given as `html=` runs at `about:blank`, not a secure context (no `navigator.mediaDevices`); load it from `file:///` and answer WebView2's `PermissionRequested` yourself, or it asks with its own dialog.
- The strip and the preview are one page (`agent-shots.html`): a new element id there must not repeat one of the other mode's (`#head` did).
- `SendMessageTimeoutW` declared with `LPARAM` takes `ctypes.addressof(struct)`, not `byref`.
- In tests, find a stand-in window by the handle of the window the test created, never by title. Check `WindowFromPoint`'s root before a real click by position. Bringing a test window forward while the user types sends their keys into it: keep such tests to one short batch.
- The Recycle Bin retries a file held open for about 1 s before refusing (0x20).
- `cmd.exe` started in a `//host/share` folder runs in `C:\Windows` ("UNC paths are not supported"); `CreateProcess` accepts the folder, so nothing fails.
- The first open of a newly written large file waits on the virus scanner (1.4 s for a 1.2 GB one); time reads only after one open.
- Top-dock heights follow a measurement against a maximised Chrome at 100 % (`trials.md`); another Chrome or scale: measure again.
- `ShowWindowAsync(SW_HIDE)` returns before the window is hidden: read in the same moment it is still visible. Anything that checks right after (the panel's record of terminals off the taskbar) must allow a moment (`HIDE_SETTLE`).
- A console started with `cmd /k` opens in Windows Terminal only when the default terminal is set to it (`HKCU\Console\%%Startup` `DelegationConsole`/`DelegationTerminal`); on a default Windows 10 it is a classic console (`ConsoleWindowClass`), which code looking only for Windows Terminal windows misses. `conhost.exe <cmd>` started directly is always a classic console (tests use it).
- Per-monitor v2 must be set before any window exists: pywebview calls `SetProcessDPIAware()` when it loads winforms, which is then refused, so `dpi_aware()` runs at import. Under v2 every Win32 coordinate is physical; a size in logical px must be multiplied by the scale of the display the window stands on, not the primary's.
- `GetDpiForSystem()` and `GetSystemMetrics()` keep the scale the user signed in with; after a change in Settings only per-monitor calls (`GetDpiForMonitor`, `GetDpiForWindow`, `GetSystemMetricsForDpi`) give the new one.
- WebView2 zooms every page by Windows' Text size (Settings > Accessibility > Text size, `TextScaleFactor` in `HKCU\Software\Microsoft\Accessibility`, 100 to 225 %, absent at 100 %) on top of the display scale: a window sized in CSS px times the display scale alone cuts its page off at the right and bottom (seen at 175 % with 125 % text: the strip card's Copy, the panel header wrapped, the reply window clipped). It shows in the page's `devicePixelRatio` (measured 2026-12-02: 125 % text at 96 DPI gives 1.25), and so does WebView2's own zoom (`ZoomFactor`); the panel measures it there rather than reading the registry (`PAGE_EXTRA`, [`windows.md`](./windows.md) § Displays and scale).
- Git Bash's `sed -i`, and Python's `open().read()` written back with `newline=""`, turn a CRLF file's line ends to LF; `agent-panel.html` must keep CRLF, since `test-credit.py` reads it raw and cuts the About block by its `
`. Edit it with the Edit tool or Python, never `sed -i`.
