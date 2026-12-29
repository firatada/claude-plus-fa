Parent: [`memory.md`](../memory.md) — the alert window: which waiting sessions it shows, when it knocks, its rows, sound and switches; current behaviour.

# claude-plus-fa: the alert

Moved whole from memory.md § Field Agents: alert on 2026-12-24, when memory.md reached its budget. What is true now; how it got there in [`trials.md`](../trials.md).

## Scope
Owns: `agent-alert.html`, the alert window and `check_alerts()` / `alert_up()` in `agent-panel.pyw`, `alerted.json`'s use, the knock sound and the tray's Alerts and Alert Sound switches. Not here: the alert's rounded corners ([`windows.md`](./windows.md) § Rounded corners and the soft shadow), the cache warning's own sounds ([`cache-warning.md`](./cache-warning.md)), the state files' list ([`settings.md`](./settings.md)).

## The alert
- `agent-alert.html` in a second pywebview window, made hidden (`on_top`, `focus=False`, frameless, `WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`), shown top centre of the monitor holding the foreground window with `ShowWindow(SW_SHOWNOACTIVATE)`, its four corners rounded by a region at the panel's radius ([`memory/windows.md`](./memory/windows.md) § Rounded corners and the soft shadow), its 3 px red frame drawn at `--r-card`, sized 93 + 36 a row, 4 rows then "and n more".
- `check_alerts()` after every live pass and scan: a session that waits joins and knocks once per question (known by `waitingFor` and `statusUpdatedAt`, kept in `alerted.json`; forgotten only when the session is read open and not waiting, so a missed read or a panel restart knocks nothing, and the alert comes back silently); while its own window is in front (`in_front()`: a terminal counts only when its title shows the session's name) it is held back and announced once that window leaves; a session no longer waiting leaves; the alert hides when none is left. Nothing is marked announced before the page says `ready()`; the window is looked up in `alert_up()`.
- Each new question plays `mascot/knock.wav` (three deep knocks, 1.3 s, made by `tools/knock-sound.py`) through `winsound` asynchronously.
- A click on a row brings that window forward and drops the row; the cross clears the alert. Tray menu: Alerts and Alert Sound, kept in `options.json`; Alert Sound off also silences the cache warning ([`cache-warning.md`](./cache-warning.md)); the paste bubble has no sound ([`send.md`](./send.md) § Copy and Send to Session).
- Rows: the name keeps up to 60 % of the row, the folder the rest, losing its start (CSS in `agent-alert.html`); the row's tooltip is the full folder, after the full name when cut.
