# Agent Panel: every Claude Code session on this PC, in a narrow list over the right
# edge of the screen, or in a strip of tabs over the top edge (drag its header there; tray: Dock). Double-click a closed session to resume it in its own folder, in a new
# terminal; click an open one to bring its window forward, click it again to minimise it. While a session's own
# window is in front the panel stays over it, as if that window were part of the panel. Tray icon: the 5-hour usage
# figure in its level colour (the hero's head until there is one); click it to show or hide; Ctrl+Alt+C does the same. The look is agent-panel.html, shown in a WebView2 window by pywebview.
# When a session starts waiting for an answer, agent-alert.html shows over every window and a knock
# sounds (tray menu: Alerts, Alert Sound). An open session left idle gets a red ! on its card 15 and 5 minutes
# before its prompt cache expires, with one sound (check_cache()). A card counts what its session runs in the background (child
# `claude` runs and subagents) while any run. The Status button under the list opens status.claude.com; its dot
# follows that page's public API. Screenshots the user takes are kept in Desktop\screenshots and move into a
# session's folder when pasted there (agent-panel-shots.py); the last three, and any the user pinned, stay on
# screen in a strip over every window (agent-shots.html), switched by a header button, dragged anywhere; a click
# shows one large at once, with Open and Delete (to the Recycle Bin). While a session's terminal is in front,
# Ctrl+V and Alt+V paste a copied picture as its file path, which Claude Code attaches at the cursor without its
# PowerShell clipboard read (agent-panel-paste.py, a process of its own, started and watched by watch_paste()).
# A link Ctrl+clicked in a session's terminal whose program Windows keeps behind it (the foreground lock) is brought
# to the front (follow_links()).
import base64, contextlib, copy, ctypes, ctypes.wintypes as wt, datetime, glob, importlib.util, io, json, math, os, queue, re, shlex, shutil, struct, subprocess, sys, tempfile, threading, time, uuid
import urllib.request
import webview

HOME = os.path.expanduser("~")
CLAUDE = os.path.join(HOME, ".claude")
STATE_DIR = os.path.join(CLAUDE, "state", "agent-panel")
CACHE_FILE = os.path.join(STATE_DIR, "cache.json")
HIDDEN_FILE = os.path.join(STATE_DIR, "hidden.json")
CTX_DIR = os.path.join(CLAUDE, "state", "context")      # written by claude-plus statusline.py
LIMITS_FILE = os.path.join(CTX_DIR, "rate_limits.json")
HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel.html")
MASCOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-mascot")
ALERT_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-alert.html")
KNOCK = os.path.join(MASCOT, "knock.wav")
ALERTED_FILE = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "alerted.json")
ALERTED_MAX = 200      # questions remembered as announced, the newest kept
CACHE_SOUNDS = {1: os.path.join(MASCOT, "cache-soon.wav"), 2: os.path.join(MASCOT, "cache-last.wav")}
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-shots.py")
SHOTS_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-shots.html")
COL_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-column.html")
PASTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-paste.py")
PASTE_WINDOWS = os.path.join(STATE_DIR, "paste-windows.json")  # the session windows, for agent-panel-paste.py
# each picture the paste key pastes, written by agent-panel-paste.py (its PASTED), with the event it then sets
PASTED_IMAGES = os.path.join(STATE_DIR, "paste-images.json")
PASTED_EVENT = "Local\\claude-plus-fa-agent-panel-pasted"
PASTE_CLASS = "claude-plus-fa paste"  # its message-only window
CLAUDE_TITLE = re.compile(r"^[^\w\s]{1,2}\s+\S")  # a terminal showing a Claude Code tab: "<status glyph> <name>"
TYPE_TEXT = 0x54595045  # WM_COPYDATA's dwData of a typing request to the paste key's process (agent-panel-paste.py)
PASTE_ANSWER = 700     # ms the paste key's process gets to answer; two misses in a row end it (freeing its keys)
PASTE_RESTART = 10     # seconds between starts of the paste key's process
OPTS_FILE = os.path.join(STATE_DIR, "options.json")
LOCAL = os.path.join(CLAUDE, "claude-plus.local.json")  # the user's own settings, outside the repo


_local_read = [None, None, 0.0]  # claude-plus.local.json as last read: [(its time, its size), what it held, when checked]
LOCAL_CHECK = 1.0  # seconds a read of claude-plus.local.json is trusted before its time and size are looked at again


def local(key, missing=None):
    """A key of claude-plus.local.json, or None (missing when the file holds no such key). Read again only when the
    file's time or size changed, so a hand edit still counts at the next call: a live pass asks it hundreds of times
    (keepalive_max() for every open session in three places), and reading the file each time was most of the panel's
    own CPU (2026-12-28: 60 % of its busiest thread, 3.5 MB/s read). The time and size are looked at once in
    LOCAL_CHECK, as a stat each call was still the pass's largest cost; save_local() clears the check, so the panel's
    own writes count at once. A list or dict is a copy, never the kept one."""
    try:
        now = time.monotonic()
        if _local_read[0] is None or now - _local_read[2] >= LOCAL_CHECK:
            st = os.stat(LOCAL)
            stamp = (st.st_mtime_ns, st.st_size)
            if _local_read[0] != stamp:
                with open(LOCAL, encoding="utf-8") as f:
                    _local_read[:2] = [stamp, json.load(f)]
            _local_read[2] = now
        v = _local_read[1]
    except (OSError, ValueError):
        _local_read[:] = [None, None, 0.0]
        return missing
    if not isinstance(v, dict):
        return missing
    got = v.get(key, missing)
    return copy.deepcopy(got) if isinstance(got, (dict, list)) else got


HEADLESS_HOURS = 24    # hours a finished headless run (`claude -p`) stays in the panel after its transcript last changed;
                       # "headless_hours" in claude-plus.local.json overrides it


def headless_hours():
    """HEADLESS_HOURS, or the user's "headless_hours" (a number of hours, 0 or more) from claude-plus.local.json."""
    v = local("headless_hours")
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else HEADLESS_HOURS


def shown(s, now, hours):
    """Whether the panel lists a session at all. A headless run that is not running and whose transcript last
    last moved more than `hours` ago (its `at`, see last_at()) is left out everywhere (list, set-aside section,
    dropdown, counts); a running one always shows. A display rule only: the transcript stays on disk and every other
    feature still sees it."""
    return not s.get("headless") or bool(s.get("status")) or now - s["at"] <= hours * 3600


def continued(sessions):
    """The ids of the closed sessions another listed one carries on (their "next": moved to the background, or forked
    there), running or not, so only that one has a card. One that runs itself again shows again; a loop hides none."""
    by = {s["id"]: s for s in sessions}
    out = set()
    for s in sessions:
        sid, seen = s.get("next"), set()
        while not s.get("status") and sid in by and sid not in seen:
            seen.add(sid)
            nxt = by[sid].get("next")
            if by[sid].get("status") or nxt not in by:
                out.add(s["id"])
                break
            sid = nxt
    return out


# the buttons in an empty answer box of the reply window, in order: the label on the button, the text it puts in
# the box (said so that any Claude takes it without a rule of its own), the tooltip. "quick_answers" in
# claude-plus.local.json replaces them (asked 2026-12-06)
QUICK_ANSWERS = [
    {"label": "Agreed", "text": "Agreed.", "tip": "Approves what the reply proposed."},
    {"label": "No", "text": "No.", "tip": "Turns down what the reply proposed."},
    {"label": "Explain in More Detail", "text": "I did not follow. Explain it again in more detail, with an example.",
     "tip": "Asks Claude to explain again in more detail, with an example."},
    {"label": "Explain More Simply", "text": "I did not follow. Explain it again in the fewest, plainest words.",
     "tip": "Asks Claude to explain again in the fewest, plainest words."},
]


def quick_answers():
    """The reply window's quick answers, each a button in an empty answer box that puts its text in the box, as
    [{label, text[, tip]}]: the user's "quick_answers" from claude-plus.local.json, in order ([] for none), each entry
    {"label", "text", "tip"} (only "text" needed: the label is then the text, the page words a tooltip) or a bare
    text (label and text at once); without a list, QUICK_ANSWERS. An entry with no text is left out."""
    v = local("quick_answers")
    if not isinstance(v, list):
        return [dict(q) for q in QUICK_ANSWERS]
    out = []
    for e in v:
        if isinstance(e, str):
            e = {"text": e}
        if not isinstance(e, dict):
            continue
        text, label, tip = (e.get(k).strip() if isinstance(e.get(k), str) else "" for k in ("text", "label", "tip"))
        if not text:
            continue
        q = {"label": label or text, "text": text}
        if tip:
            q["tip"] = tip
        out.append(q)
    return out


def strip_wanted():
    """The strip of the last three screenshots: shown unless claude-plus.local.json says "shot_strip": false."""
    return local("shot_strip") is not False


def strip_at():
    """Where the user dropped the strip: its top-right corner in screen pixels ("shot_strip_at": [right, top]), or
    None while it has never been dragged."""
    v = local("shot_strip_at")
    try:
        return int(v[0]), int(v[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def reply_window_wanted():
    """The reply window: shown unless claude-plus.local.json says "reply_window": false (its x, or the panel's
    Reply window button). Apart from "reply_open", which folds it to its head."""
    return local("reply_window") is not False


def reply_at():
    """Where the user dropped the Reply window: its top-left corner in screen pixels ("reply_at": [left, top]), or
    None (its first place: flush with the work area's left edge, level with the strip's first place)."""
    v = local("reply_at")
    try:
        return int(v[0]), int(v[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None


def strip_sized():
    """The strip's size the user dragged it to, [width, height] in logical pixels ("shot_strip_size"); None for a
    side never sized (the width then holds its screenshots, the height their rows)."""
    v = local("shot_strip_size")
    out = []
    for i, low in ((0, SHOT_PAD + SHOT_X + SHOT_W + SHOT_PAD), (1, SHOT_VPAD + SHOT_H + SHOT_VPAD)):
        try:
            x = v[i]
        except (TypeError, IndexError, KeyError):
            x = None
        out.append(max(low, int(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else None)
    return out


def reply_wanted():
    """The reply window's size the user dragged it to, [width, height] in logical pixels ("reply_width",
    "reply_height" in claude-plus.local.json); None for a side never sized (the width is then REPLY_W, the height
    its content's). A size saved before a larger least size comes back raised to it (reply_min_w(), REPLY_MIN_H)."""
    out = []
    hist = local("reply_history")
    for key in ("reply_width", "reply_height"):
        v = local(key)
        low = reply_min_w(hist) if key == "reply_width" else REPLY_MIN_H
        out.append(max(low, int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None)
    return out


def strip_pins():
    """The screenshots pinned in the strip, by the keeper's key, the capture time ("shot_pins": [at, ...]), in the
    order they were pinned (the strip numbers them so); a pinned one stays however many newer ones come, and keeps
    its pin when the keeper moves it into a project. A value written before the numbers came is the same list,
    already in pin order (every version appended a new pin): it is read as it is, a repeat or a non-number dropped."""
    v, pins = local("shot_pins"), []
    for a in v if isinstance(v, list) else []:
        try:
            a = float(a)
        except (TypeError, ValueError):
            continue
        if a not in pins:
            pins.append(a)
    return pins


def save_local(key, value):
    """The user's choice, kept in claude-plus.local.json beside the user's other keys; True once written. A file
    that cannot be read as JSON is left alone (the choice then lasts until the panel restarts)."""
    try:
        with open(LOCAL, encoding="utf-8") as f:
            v = json.load(f)
    except OSError:
        v = {}
    except ValueError:
        return False
    if not isinstance(v, dict):
        return False
    v[key] = value
    tmp = LOCAL + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(v, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, LOCAL)
    _local_read[:] = [None, None, 0.0]  # read again at the next local()
    return True


TAB_ORDER_MAX = 200  # session ids kept in "reply_tab_order": a session away comes back to its place
DRAG_ESC = 0x7A9     # the hot key's id while a tab or a pin's chip of the Reply window is dragged


def tab_order(saved, ids):
    """The Reply window's tab order, left to right: the saved one ("reply_tab_order"), with the open sessions it does
    not hold (ids: the open ones, newest first) entering at the far left. Past TAB_ORDER_MAX the rightmost go."""
    saved = [i for i in saved if isinstance(i, str)] if isinstance(saved, list) else []
    return ([i for i in ids if i not in saved] + saved)[:TAB_ORDER_MAX]


def tab_dropped(order, shown):
    """order after a drag left the open tabs as shown: they take, in that order, the places they held between them; a
    session not open keeps its own place."""
    shown = [i for i in dict.fromkeys(shown) if i in order]
    mine, it = set(shown), iter(shown)
    return [next(it) if i in mine else i for i in order]


# ----- the settings view (the gear right of Status): one row per setting, kept in claude-plus.local.json -----
# Each row is {key, kind, label, hint, value, blocked}; the page draws it by its kind ("switch", "minutes"). A later
# setting is one more row in settings_rows() and one more branch in set_setting(); a new kind also needs its drawing
# in agent-panel.html (rowEl, patchRow). "blocked" is the reason the control cannot be used now (the row dims, its
# tooltip says why); "why" is a standing fact shown in amber under the row, said once for rows that share it.
DRIVE_PY = (os.path.join(CLAUDE, "hooks", "drive-pause.py"),                             # installed
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "drive-pause.py"))  # run from the repo
DRIVE_MINUTES = 30     # drive-pause.py IDLE_MINUTES, when that file cannot be loaded
MINUTES_MAX = 999      # the idle delay's field takes three digits
NO_DRIVE = "Google Drive for desktop is not installed on this PC."
task_lock = threading.Lock()
limits_wake = threading.Event()  # set by the settings view's switch turned on: the size limits watch looks at once


SRV_IDLE = (15, 5, 240)  # Mark a Server Idle After: default, least, most minutes (agent-panel-servers.py IDLE_*)
SRV_IDLE_LOW = "Servers are checked once a minute, so a shorter time is not reliable."


def srv_idle_minutes():
    """The minutes after which the Servers section marks a server idle ("servers_idle_minutes"): a whole number in
    range, else the default. Read at every push, so a change shows at once."""
    v, (default, least, most) = local("servers_idle_minutes"), SRV_IDLE
    return v if isinstance(v, int) and not isinstance(v, bool) and least <= v <= most else default


def drive_pause_py():
    """drive-pause.py loaded as a module (find_exe(), IDLE_MINUTES) and its path; (None, None) when it is missing or
    does not load. The installed copy first: the watcher task it registers names the file that registered it."""
    script = next((f for f in DRIVE_PY if os.path.exists(f)), None)
    if not script:
        return None, None
    try:
        spec = importlib.util.spec_from_file_location("drive_pause", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, script
    except Exception:
        return None, None


def drive_found(mod):
    """Google Drive for desktop is installed, as drive-pause.py finds it (registry, then Program Files)."""
    try:
        return bool(mod and mod.find_exe())
    except Exception:
        return False


def idle_minutes(default):
    """The idle delay in whole minutes, as drive-pause.py reads it: a positive number, else the default."""
    v = local("drive_idle_minutes")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return default
    return min(MINUTES_MAX, max(1, int(round(v))))


PASTE_PY = (os.path.join(CLAUDE, "paste_warning.py"),                                    # installed
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "paste_warning.py"))  # run from the repo
NO_WT = "Windows Terminal is not installed on this PC."


def paste_warning_py():
    """paste_warning.py loaded as a module (Windows Terminal's warning before a long paste); None when it is missing
    or does not load."""
    script = next((f for f in PASTE_PY if os.path.exists(f)), None)
    if not script:
        return None
    try:
        spec = importlib.util.spec_from_file_location("paste_warning", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def paste_default(log=None):
    """At every start: the warning off once in each Windows Terminal settings file not set up before (an install that
    came without the installer, or a Windows Terminal installed since). One line in the panel's log per file."""
    log = log or (lambda *a: append_log(PANEL_LOG, *a))
    mod = paste_warning_py()
    try:
        for line in mod.apply_default() if mod else ():
            log(line.split(None, 1)[1] if line.startswith("ok") else line)
    except Exception as x:
        log("long-paste warning: %s" % x)


def paste_row():
    """The row for Windows Terminal's warning before a long paste: a switch showing the value its settings file
    holds now, or a line without a switch when Windows Terminal is not installed or its file cannot be read."""
    row = {"key": "paste_warning", "kind": "switch", "label": "Warn before a Long Paste in Windows Terminal",
           "hint": "Windows Terminal asks before pasting more than 5 KiB, so a long answer from Send to Session waits "
                   "for your click. It is Windows Terminal's own setting: a change here or there shows in both.",
           "blocked": None, "why": None}
    mod = paste_warning_py()
    st = mod.status() if mod else {"files": 0, "on": None, "bad": []}
    if not st["files"]:
        return dict(row, kind="note", value=None, why=NO_WT)
    if st["on"] is None:
        return dict(row, kind="note", value=None, why="Windows Terminal's settings file cannot be read: %s. Fix it "
                    "in Windows Terminal's Settings, then open this view again." % st["bad"][0][1])
    on = st["on"]
    return dict(row, value=on, tip="Turns it off. A long paste goes in without asking." if on else
                "Turns it on. Windows Terminal asks before pasting more than 5 KiB.")


AUTOSTART_PY = (os.path.join(CLAUDE, "agent-panel-autostart.py"),                                    # installed
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-autostart.py"))  # from the repo
INSTALLED_PANEL = os.path.join(CLAUDE, "agent-panel.pyw")  # what the sign-in entry starts


def autostart_py():
    """agent-panel-autostart.py loaded as a module (the sign-in entry, shared with install.py); None when it is
    missing or does not load."""
    script = next((f for f in AUTOSTART_PY if os.path.exists(f)), None)
    if not script:
        return None
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_autostart", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def autostart_row():
    """The sign-in switch: on or off as the registry holds it now, not as claude-plus.local.json last said."""
    row = {"key": "autostart", "kind": "switch", "label": "Start Field Agents When Windows Starts",
           "hint": "Adds or removes the sign-in entry for the current user.", "blocked": None, "why": None}
    mod = autostart_py()
    if not mod:
        return dict(row, kind="note", value=None, why="A file of claude-plus is missing. Run install.cmd again.")
    on = mod.is_on(INSTALLED_PANEL)
    return dict(row, value=on, tip="Turns it off. Field Agents no longer starts when you sign in." if on else
                "Turns it on. Field Agents starts the next time you sign in.")


# The commands that come with claude-plus (its skills, MANIFEST "skill"): the settings view's first section lists each
# as typed, with one line on what it does; plain text, no control
COMMANDS = (
    ("/save-context-fa", "Saves what this session knows to the project's docs (memory.md, trials.md, handoff.md) and "
                         "commits it, so a /compact loses nothing."),
    ("/opus-lead-fa", "Opus leads this session and hands heavy jobs to Sonnet 5.5 workers; /opus-lead-fa off ends it."),
)


# The first-run sign-up (agent-panel-signup.py), on for everyone since v1.15.0: only "signup_screen": false in
# claude-plus.local.json turns it off (the tests' and trials' setting, and the way back). With it false none of this
# runs: no row, no form, no call to the server.
SIGNUP_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-signup.py")
GATE_EVERY = 2          # seconds between two looks at the sign-up gate (check_gate())
RENEW_EVERY = 3600      # seconds before a sign-up renewal that did not work is tried again


def signup_on():
    """The safety switch: on unless claude-plus.local.json holds "signup_screen" as the value false (absent, an
    unreadable file or any other value: on)."""
    return local("signup_screen") is not False


def signup_py():
    """agent-panel-signup.py as a module; None when the switch is off (nothing is loaded), or it is missing."""
    if not signup_on() or not os.path.exists(SIGNUP_PY):
        return None
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_signup", SIGNUP_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def signup_page(html):
    """(the panel's page, whether the sign-up form is due): with the switch on the form is put into the page,
    shown in the cards' place when no valid attestation is kept; with it false the page is returned as it was."""
    mod = signup_py()
    if not mod:
        return html, False
    try:
        return mod.page(html), mod.screen_due()
    except Exception as e:
        append_log(PANEL_LOG, "sign-up form could not be drawn: %s" % e)
        return html, False


def signup_press(act):
    """A press on the sign-up screens: act(the module)'s answer, with what the screen then shows: "wait" after one
    that worked, the whole "view" when the server no longer has the sign-up."""
    mod = signup_py()
    try:
        if not mod:
            return {"err": "disabled"}
        r = act(mod)
        if r.get("ok"):
            w = mod.wait_state()
            if w:
                r["wait"] = w
        elif r.get("err") == "gone":
            r["view"] = mod.view()
        return r
    except Exception as e:
        append_log(PANEL_LOG, "sign-up failed: %s" % type(e).__name__)
        return {"err": "server"}


# Report a Bug (agent-panel-report.py, every install, no sign-up): the bug button in the foot, its form
# (agent-report.html, put into the panel's page at its "report" mark) and the page script every claude-plus window
# carries (agent-acts.js: the last actions, and where a page draws what may be the user's data, for the masked pictures)
REPORT_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-report.py")
REPORT_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-report.html")
ACTS_JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-acts.js")


def load_report():
    """agent-panel-report.py as a module; None when it is missing or does not load (the bug button then says so)."""
    if not os.path.exists(REPORT_PY):
        return None
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_report", REPORT_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        append_log(PANEL_LOG, "report could not load: %s" % type(e).__name__)
        return None


BUGS_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-bugs.py")
# the local servers (agent-panel-servers.py): the TCP ports listening on localhost that the user's own processes serve,
# sampled every SERVERS_EVERY in the background and every SERVERS_OPEN while their section is open (memory/servers.md)
SERVERS_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-servers.py")
SERVERS_EVERY = 60
SERVERS_OPEN = 3


def load_servers():
    """agent-panel-servers.py's sampler; None when the file is missing or does not load (no Servers link then)."""
    if not os.path.exists(SERVERS_PY):
        return None
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_servers", SERVERS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.Servers(os.getpid())
    except Exception as e:
        append_log(PANEL_LOG, "servers could not load: %s" % type(e).__name__)
        return None


# Page Notes (trial, memory/page-notes.md): agent-panel-notes.py serves page-notes.js on 127.0.0.1 to pages on this
# computer only; the Settings row gives the bookmark that loads it. NOTES: the module, the server, why it is not serving
NOTES_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-notes.py")
NOTES = {"mod": None, "srv": None, "why": None, "hub": None}
NOTES_STORE = os.path.join(STATE_DIR, "page-notes.json")  # the toolbars' tokens (agent-panel-notes.py Hub)
NOTES_OPEN_WAIT = 8.0   # seconds a pressed bookmark's toolbar has to connect before the button says it does not know
NOTES_CLOSE_WAIT = 3.0  # seconds the toolbars have to go after a Page Notes button closed them
NOTES_HINT = ("Notes on a page you are building on this computer (localhost): click an element, write a note, send "
              "them all to Claude. Drag Page Notes to your bookmarks bar once. Then press Page Notes beside a server "
              "in Servers, or at the top of the Reply window.")


def start_notes(panel=None):
    """Page Notes' server on its own thread, once, at the panel's start; a failure (the file missing, the port taken)
    is kept in NOTES["why"] for the Settings row and written to panel.log. panel: the Panel whose Page Notes buttons
    open, close and send (the toolbars' Hub calls it back)."""
    if NOTES["mod"] or NOTES["why"]:
        return
    if not os.path.exists(NOTES_PY):
        NOTES["why"] = "A file of claude-plus is missing (agent-panel-notes.py). Run install.cmd again."
    else:
        try:
            spec = importlib.util.spec_from_file_location("agent_panel_notes", NOTES_PY)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            NOTES["mod"] = mod
            if panel is not None:
                NOTES["hub"] = mod.Hub(store=NOTES_STORE, on_change=panel.notes_changed, on_send=panel.notes_send)
            NOTES["srv"], NOTES["why"] = mod.start(on_error=LoopGuard("page notes", 0).failed, hub=NOTES["hub"])
        except Exception as e:
            NOTES["why"] = "Page Notes could not start (%s)." % type(e).__name__
    if NOTES["why"]:
        append_log(PANEL_LOG, "page notes: %s" % NOTES["why"])


def notes_row():
    """The Settings row of Page Notes: kind "bookmark" (the link to drag, Copy, Copy for the Console) while its module
    loaded, with the reason it is not serving under it; a line only when the module is missing."""
    mod = NOTES["mod"]
    if not mod:
        return {"key": "page_notes", "kind": "note", "label": "Page Notes", "hint": NOTES_HINT, "value": None,
                "blocked": None, "why": NOTES["why"] or "Page Notes is not running. Restart Field Agents."}
    return {"key": "page_notes", "kind": "bookmark", "label": "Page Notes", "hint": NOTES_HINT, "line": mod.bookmark(),
            "blocked": None, "why": NOTES["why"],
            "tip": "Copies the bookmark's line. In your browser, add a bookmark and paste it as the URL.",
            "ctip": "For a page that blocks outside scripts: copies Page Notes itself, to paste into that page's "
                    "DevTools console."}


def notes_copy(which, put):
    """Copy and Copy for the Console in the Page Notes row: the bookmark's line or the whole script, through put (the
    one clipboard writer); the line for #pmsg."""
    mod = NOTES["mod"]
    if not mod:
        return err(NOTES["why"] or "Page Notes is not running. Restart Field Agents.")
    text = mod.bookmark() if which == "bookmark" else mod.console_text() if which == "console" else None
    if not text:
        return err("Not copied: page-notes.js is missing. Run install.cmd again.")
    if not put(text):
        return err("Not copied: another program is using the clipboard. Try again.")
    if which == "bookmark":
        return ok("Copied. In your browser, add a bookmark and paste this as its URL.")
    return ok("Copied. On your page, open the DevTools console (F12), paste and press Enter. If the browser asks, "
              "type “allow pasting” first.")


def in_folder(inner, outer):
    """True when the folder `inner` is the folder `outer` or inside it (Windows paths, any case)."""
    if not inner or not outer:
        return False
    a, b = os.path.normcase(os.path.normpath(inner)), os.path.normcase(os.path.normpath(outer))
    return a == b or a.startswith(b.rstrip("\\") + "\\")


def wait_for(test, seconds, step=0.1):
    """test() until it is true or `seconds` pass; its last answer."""
    end = time.monotonic() + seconds
    while True:
        r = test()
        if r or time.monotonic() >= end:
            return r
        time.sleep(step)


def notes_refusal(why, how, port):
    """The line under a Page Notes button when its bookmark was not pressed (agent-panel-notes.py press()'s why)."""
    if why == "no bookmark":
        return dict(err("No Page Notes bookmark in Chrome or Edge yet. Copy the Bookmark, add a bookmark on your "
                        "bookmarks bar and paste it as its URL."), copy=True)
    if why == "not on the bar":
        return err("Your Page Notes bookmark is not on the bookmarks bar. Move it onto the bar, then press again.")
    if why == "hidden":
        return err("Page Notes is behind » on your bookmarks bar. Drag it further left on the bar, then press again.")
    if why == "bar hidden":
        return err("The bookmarks bar is not showing in that browser window. Show it with Ctrl+Shift+B, then press "
                   "again.")
    if why == "menu item not found":
        return err("Page Notes was not found in its bookmarks folder. Move it onto the bookmarks bar, then press again.")
    if why == "not the server":
        return err("The tab changed just before the press, so nothing was pressed. Press again.")
    if why == "no tab":
        return err("localhost:%d did not open in Chrome or Edge. Page Notes works there only: open the page in one of "
                   "them, then press again." % port)
    return err("Page Notes could not be pressed in the browser. Press the bookmark on the page itself.")


def load_bugs():
    """agent-panel-bugs.py (the bug inbox), only where claude-plus.local.json holds "bug_inbox" (the maintainer's PC);
    None everywhere else, and then nothing of it runs."""
    if not local("bug_inbox") or not os.path.exists(BUGS_PY):
        return None
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_bugs", BUGS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        append_log(PANEL_LOG, "bug inbox could not load: %s" % type(e).__name__)
        return None


def with_acts(html):
    """A page with agent-acts.js put in before its last </body> (the panel and the strip; the Reply window, a file
    page, loads it itself)."""
    try:
        with open(ACTS_JS, encoding="utf-8") as f:
            js = f.read()
    except OSError:
        return html
    i = html.rfind("</body>")
    return html if i < 0 else html[:i] + "<script>\n" + js.replace("</", "<\\/") + "\n</script>\n" + html[i:]


def report_page(html):
    """The panel's page with the report form at its <!--report--> mark (the page as it was when the file is missing)."""
    try:
        with open(REPORT_HTML, encoding="utf-8") as f:
            return html.replace("<!--report-->", f.read(), 1)
    except OSError:
        return html


def account_rows():
    """Settings > Account: [] with the switch off or no account kept, so the view is then what it always was."""
    mod = signup_py()
    try:
        return mod.account_rows() if mod else []
    except Exception:
        return []


def settings_rows():
    """The settings view's rows, in order, with the values in force now: the commands first (kind "command", drawn
    in their own section), then the settings."""
    cmds = [{"key": "cmd:" + name, "kind": "command", "label": name, "hint": what} for name, what in COMMANDS]
    return cmds + setting_rows()


def setting_rows():
    """The settings, in order, with the values in force now."""
    mod, _ = drive_pause_py()
    found, on = drive_found(mod), local("drive_pause") is True
    default = getattr(mod, "IDLE_MINUTES", DRIVE_MINUTES)
    minutes = idle_minutes(default)
    warn, keep, trust, credit, sizes = cache_warning_on(), keepalive_on(), trust_on(), credit_on(), limits_on()
    most = keepalive_max()
    kids, hidden, paths, asks = children_on(), hidden_windows_on(), full_paths_on(), no_prompt_on()
    rows = [
        autostart_row(),
        {"key": "cache_warning", "kind": "switch", "label": "Warn Before a Session's Cache Expires",
         "hint": "A red ! on an open session's card 15 and 5 minutes before its prompt cache expires, each with a "
                 "sound. After that, its next prompt pays again for its whole context.",
         "value": warn, "blocked": None, "why": None,
         "tip": "Turns it off. No mark and no sound." if warn else
                "Turns it on. A card warns 15 and 5 minutes before its cache expires."},
        {"key": "keepalive", "kind": "switch", "label": "Keep Idle Sessions' Cache Alive",
         "hint": "Sends a short keep-alive to an open, idle session with over 100k tokens of context 10 minutes "
                 "before its cache expires, %s until your next prompt. It runs in the background: the "
                 "session's window and transcript are not touched." % times_most(most),
         "value": keep, "blocked": None, "why": None,
         "tip": "Turns it off. No keep-alives are sent." if keep else
                "Turns it on. Idle sessions over 100k tokens keep their cache up to %s longer." % keep_hours(most)},
        {"key": "keepalive_max", "kind": "minutes", "unit": "", "label": "Most Keep-Alives per Idle Session",
         "hint": "How many keep-alives a session gets at most until your next prompt. Each costs a few cents and keeps "
                 "its cache about 50 minutes longer. From %d to %d." % KEEPALIVE_MOST,
         "value": most, "default": KEEPALIVE_MAX, "min": KEEPALIVE_MOST[0], "max": KEEPALIVE_MOST[1],
         "high": KEEPALIVE_MOST_HIGH, "blocked": None},
        # turned on by hand while Drive is missing: it can still be turned off
        {"key": "drive_pause", "kind": "switch", "label": "Open Google Drive While Claude Is Idle",
         "hint": "Starts Google Drive for desktop after Claude Code has been idle for the time below, and quits it "
                 "at your next prompt. A Drive you opened yourself is left alone.",
         "value": on, "blocked": None if found or on else NO_DRIVE, "why": None if found else NO_DRIVE,
         "tip": "Turns it off. A Drive it opened stays open until you quit it." if on else
                "Turns it on. Drive opens after %d min with Claude idle." % minutes},
        {"key": "drive_idle_minutes", "kind": "minutes", "label": "Idle Time Before Drive Opens",
         "hint": "Counted from your last prompt or Claude's last reply, in any session.",
         "value": minutes, "default": default, "max": MINUTES_MAX, "blocked": None if found else NO_DRIVE},
        paste_row(),
        {"key": "trust_folders", "kind": "switch", "label": "Open Sessions without the Trust Prompt",
         "hint": "Marks each folder Field Agents opens a session in as trusted in Claude Code, so Claude Code does not "
                 "ask “Do you trust the files in this folder?”.",
         "value": trust, "blocked": None, "why": None,
         "tip": "Turns it off. No folder is marked any more; folders already marked stay trusted." if trust else
                "Turns it on. The next session Field Agents opens marks its folder as trusted."},
        {"key": "work_on_api_credit", "kind": "switch", "label": "Work on API Credit When the Limit Is Used Up",
         "hint": "When a session's 5-hour or weekly limit is used up and the session runs on extra usage, Claude there "
                 "keeps its own turns short and has a worker on the API credit do the work (cp-worker). It ends by itself "
                 "when the limit resets.",
         "value": credit, "blocked": None, "why": None,
         "tip": "Turns it off. Sessions on extra usage do all the work there; no card flag." if credit else
                "Turns it on. A session on extra usage sends its work to the API credit."},
        {"key": "spend_section", "kind": "switch", "label": "Show What Is Left of Usage Credits and API Credit",
         "hint": "While a session works on API credit, a section above Status shows until when the plan limit is used "
                 "up and about what is left of usage credits and the API credit.",
         "value": spend_on(), "blocked": None, "why": None,
         "tip": "Turns it off. No section; the worker's runs are still recorded." if spend_on() else
                "Turns it on. The section shows while a session works on API credit."},
        {"key": "limits_watch", "kind": "switch", "label": "Watch Claude Code's Size Limits",
         "hint": "Once a week, and after Claude Code updates, reads Claude Code's documentation and the installed Claude "
                 "Code for how much of a file Read returns and how much of CLAUDE.md and MEMORY.md loads. A change shows "
                 "as a line in Field Agents, and the memory.md budget follows Read's limit.",
         "value": sizes, "blocked": None, "why": None,
         "tip": "Turns it off. No checks and no line; the memory.md budget keeps the last limits found." if sizes else
                "Turns it on. Checks now if a week has passed, then once a week."},
        {"key": "child_files", "kind": "switch", "label": "Tell Claude About a Doc's Child Files",
         "hint": "When Claude reads a .md file, it is told which .md files beside it, or one folder down, name that file "
                 "on their first line (Parent:), with each one's summary, so it opens the one its topic needs. Once per "
                 "file in a session, again when the list changes or after a compaction.",
         "value": kids, "blocked": None, "why": None,
         "tip": "Turns it off. Claude is not told about child files." if kids else
                "Turns it on. Claude is told a doc's child files the first time it reads it in a session."},
        {"key": "hidden_windows", "kind": "switch", "label": "Keep Claude's Local Commands From Opening Windows",
         "hint": "Asks Claude to start servers and scripts hidden so no window piles up in the taskbar.",
         "value": hidden, "blocked": None, "why": None,
         "tip": "Turns it off. Claude's commands may open windows again." if hidden else
                "Turns it on. Claude is asked to start servers and scripts hidden."},
        {"key": "full_paths", "kind": "switch", "label": "Avoid Claude Code's Question about “..” Paths",
         "hint": "Claude Code can stop and ask you about a PowerShell command with “..” in a path, even with "
                 "permission prompts off. Claude is asked to write the full path instead.",
         "value": paths, "blocked": None, "why": None,
         "tip": "Turns it off. Claude Code may stop and ask you about these commands." if paths else
                "Turns it on. Claude is asked to write the full path before Claude Code asks you."},
        {"key": "no_prompt", "kind": "switch", "label": "Avoid Claude Code's Safety Check Questions",
         "hint": "Even with permission prompts off, Claude Code stops and asks you about some commands, such as an rm "
                 "on a folder held in a variable. Claude is asked to rewrite the command safely instead. A rarer "
                 "question may show for a second and close by itself.",
         "value": asks, "blocked": None, "why": None,
         "tip": "Turns it off. Claude Code may stop and ask you about these commands." if asks else
                "Turns it on. Claude is asked to rewrite such a command before Claude Code asks you."},
        {"key": "servers_idle_minutes", "kind": "minutes", "label": "Mark a Server Idle After",
         "hint": "In Servers, a server with no connection and no work for this long is marked Idle, so you can close "
                 "it. From %d to %d min." % SRV_IDLE[1:],
         "value": srv_idle_minutes(), "default": SRV_IDLE[0], "min": SRV_IDLE[1], "max": SRV_IDLE[2],
         "low": SRV_IDLE_LOW, "blocked": None},
        notes_row(),
    ]
    return rows + account_rows()


def drive_task(script):
    """drive-pause.py task: registers the watcher task when the Google Drive pause is on, removes it when off, so a
    switch in the settings view acts at once rather than at the next prompt. One at a time, each reading the setting
    as it then stands, so the last one run matches the last choice."""
    with task_lock:
        try:
            subprocess.run([sys.executable, script, "task"], creationflags=CREATE_NO_WINDOW, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=120)
        except (OSError, subprocess.SubprocessError):
            pass


def set_setting(key, value):
    """The user's choice from the settings view, checked, kept and put into force. Returns ok()/err() with the rows
    as they now stand ("rows"), which the page draws again."""
    unsaved = ("Not saved: claude-plus.local.json in your .claude folder is not valid JSON. Fix it or delete it, "
               "then try again.")
    if key == "autostart":
        mod, before = autostart_py(), local(key) is not False
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not mod:
            out = err("Not saved: a file of claude-plus is missing. Run install.cmd again.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            try:
                if value:
                    mod.write(sys.executable, INSTALLED_PANEL)
                else:
                    mod.remove()
            except OSError as x:
                save_local(key, before)  # nothing changed, so neither does the choice
                out = err("Not changed: Windows refused the change to the sign-in entry (%s). Allow it in your "
                          "security software, then try again." % (x.strerror or x))
            else:
                out = ok("On. Field Agents starts the next time you sign in." if value else
                         "Off. Field Agents no longer starts when you sign in.")
    elif key == "cache_warning":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. A card warns 15 and 5 minutes before its cache expires." if value else
                     "Off. No cache mark and no sound.")
    elif key == "keepalive":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Idle sessions over 100k tokens get a keep-alive 10 minutes before their cache expires."
                     if value else "Off. No keep-alives are sent.")
    elif key == "keepalive_max":
        least, most = KEEPALIVE_MOST
        if isinstance(value, bool) or not isinstance(value, int):
            out = err("Not saved: type a whole number from %d to %d." % (least, most))
        elif value < least:  # refused, never clamped: the field keeps what was typed and says why
            out = err("Not saved: %d at least. To send none, turn off Keep Idle Sessions' Cache Alive." % least)
        elif value > most:
            out = err("Not saved: %d at most. %s" % (most, KEEPALIVE_MOST_HIGH))
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("Saved. An idle session gets %d keep-alive%s at most until your next prompt."
                     % (value, "" if value == 1 else "s"))
    elif key == "drive_pause":
        mod, script = drive_pause_py()
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif value and not drive_found(mod):
            out = err(NO_DRIVE)
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            if script:
                threading.Thread(target=drive_task, args=(script,), daemon=True).start()
            out = ok("On. Google Drive opens after %d min with Claude idle." % idle_minutes(
                getattr(mod, "IDLE_MINUTES", DRIVE_MINUTES)) if value else
                "Off. A Drive it opened stays open until you quit it.")
    elif key == "drive_idle_minutes":
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MINUTES_MAX:
            out = err("Not saved: type a whole number of minutes from 1 to %d." % MINUTES_MAX)
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("Saved. Drive opens after %d min with Claude idle." % value)
    elif key == "servers_idle_minutes":
        _, least, most = SRV_IDLE
        if isinstance(value, bool) or not isinstance(value, int):
            out = err("Not saved: type a whole number of minutes from %d to %d." % (least, most))
        elif value < least:  # refused, never clamped: the field keeps what was typed and says why
            out = err("Not saved: %d min at least. %s" % (least, SRV_IDLE_LOW))
        elif value > most:
            out = err("Not saved: %d min at most." % most)
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("Saved. A server is marked Idle after %d min with no connection and no work." % value)
    elif key == "paste_warning":
        mod = paste_warning_py()
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not mod or not mod.files():
            out = err(NO_WT)
        else:
            failed = mod.choose(value)
            if failed:
                out = err("Not saved in %s: %s." % failed[0])
            else:
                out = ok("On. Windows Terminal asks before pasting more than 5 KiB." if value else
                         "Off. A long paste goes in without asking.")
    elif key == "trust_folders":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Each folder Field Agents opens a session in is marked as trusted." if value else
                     "Off. No folder is marked any more; folders already marked stay trusted.")
    elif key == "work_on_api_credit":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. A session on extra usage sends its work to the API credit." if value else
                     "Off. Sessions on extra usage do all the work there.")
    elif key == "spend_section":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. The section shows while a session works on API credit." if value else
                     "Off. No section; the worker's runs are still recorded.")
    elif key == "limits_watch":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            if value:
                limits_wake.set()  # a check now when one is due
            out = ok("On. Claude Code's size limits are checked once a week and after it updates." if value else
                     "Off. No checks and no line; the memory.md budget keeps the last limits found.")
    elif key == "child_files":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Claude is told a doc's child files the first time it reads it in a session." if value else
                     "Off. Claude is not told about child files.")
    elif key == "hidden_windows":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Claude is asked to start servers and scripts hidden." if value else
                     "Off. Claude's commands may open windows again.")
    elif key == "full_paths":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Claude is asked to write the full path before Claude Code asks you." if value else
                     "Off. Claude Code may stop and ask you about these commands.")
    elif key == "no_prompt":
        if not isinstance(value, bool):
            out = err("Not saved: that is not on or off.")
        elif not save_local(key, value):
            out = err(unsaved)
        else:
            out = ok("On. Claude is asked to rewrite such a command before Claude Code asks you." if value else
                     "Off. Claude Code may stop and ask you about these commands.")
    elif key in ("account_marketing", "account_delete"):
        mod = signup_py()
        if not mod:
            out = err("Not saved: there is no such setting.")
        else:
            text, failed = mod.account_change(key, value)
            out = err(text) if failed else ok(text)
            if key == "account_delete" and not failed:
                out["signup"] = mod.view()  # the form takes the cards' place at once
    else:
        out = err("Not saved: there is no such setting.")
    out["rows"] = settings_rows()
    return out


# ----- the credit: the About section at the bottom of the settings view. Its words live here and nowhere else in the
# code; agent-panel.html carries a copy between ABOUT_START and ABOUT_END, which keep_credit() checks at every start
# and writes back from CREDIT when it was removed or altered. A guard against accidental loss, not against anyone
# who means to take it out (the license allows no changes to the software, so taking it out is not allowed). -----
CREDIT = {"name": "claude-plus-fa", "author": "Fırat Ada", "email": "firatada@gmail.com", "year": 2026,
          "linkedin": "https://www.linkedin.com/in/firatada/",
          "license": "PolyForm Strict License", "license_url": "https://github.com/firatada/claude-plus-fa/blob/main/LICENSE"}
ABOUT_START, ABOUT_END = "<!--about-->", "<!--/about-->"
ABOUT_AFTER = re.compile(r'<div id="pmsg"[^>]*></div>')  # where a removed copy goes back: under the settings' line
PANEL_LOG = os.path.join(STATE_DIR, "panel.log")  # the panel's own events (the credit written back, trust, each Rename's outcome); no names


def about_block():
    """The About section exactly as agent-panel.html must carry it. The version is not in it: the page fills
    #aver from window.VERSION, this copy's installed VERSION, and #aupd and #anotes from the state's "about"
    (about_view())."""
    c = {k: str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") for k, v in CREDIT.items()}
    c["linkedin_text"] = c["linkedin"].split("://www.", 1)[-1].rstrip("/")  # shown short
    return (ABOUT_START + '\n'
            '  <section id="about" aria-labelledby="about-h">\n'
            '    <h3 id="about-h">About</h3>\n'
            '    <p>%(name)s<span id="aver"></span><span id="aupd"></span></p>\n'
            '    <div id="anotes" class="notes"><div><div class="nb"></div></div></div>\n'
            '    <p>Made by %(author)s · <button type="button" class="alink" data-a="mail" data-tip\n'
            '      data-full="Opens your mail app">%(email)s</button></p>\n'
            '    <p><button type="button" class="alink" data-a="linkedin" data-tip\n'
            '      data-full="Opens LinkedIn in your browser">%(linkedin_text)s</button></p>\n'
            '    <p>© %(year)s %(author)s. <button type="button" class="alink" data-a="license" data-tip\n'
            '      data-full="Opens the license on GitHub">%(license)s</button></p>\n'
            '    <div id="amsg" role="alert"></div>\n'
            '  </section>\n'
            '  ' % c + ABOUT_END)


def keep_credit(path, log=None):
    """The page at `path` with the About section as about_block() has it: a copy removed or altered is written back
    into the file (one line in the panel's log), no prompt. Returns the page's text (restored even when the file
    cannot be written, so the window shows it), or None when the file cannot be read."""
    log = log or (lambda *a: append_log(PANEL_LOG, *a))
    try:
        with open(path, encoding="utf-8", newline="") as f:  # read and written as it is, line ends included
            text = f.read()
    except OSError:
        return None
    nl = "\r\n" if "\r\n" in text else "\n"
    want, name = about_block().replace("\n", nl), os.path.basename(path)
    s = text.find(ABOUT_START)
    e = text.find(ABOUT_END, s + 1) if s >= 0 else -1
    if s >= 0 and e > s:
        if text[s:e + len(ABOUT_END)] == want:
            return text
        new, how = text[:s] + want + text[e + len(ABOUT_END):], "altered"
    else:
        m = ABOUT_AFTER.search(text)
        if not m:
            log("the About credit is missing from %s and has no place to go back to" % name)
            return text
        new, how = text[:m.end()] + nl + "  " + want + text[m.end():], "missing"
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(new)
        os.replace(tmp, path)
        log("the About credit in %s was %s; written back from CREDIT" % (name, how))
    except OSError as x:
        log("the About credit in %s was %s; could not write it back (%s)" % (name, how, x))
    return new


def open_credit(which, startfile=None):
    """A link in the About section: "mail" opens the user's mail app on a new message to the author, "linkedin" the
    author's LinkedIn page and "license" the repository's LICENSE on GitHub in the default browser. None when handed
    on, else err() for the line under it."""
    startfile = startfile or os.startfile
    url = {"mail": "mailto:" + CREDIT["email"], "linkedin": CREDIT["linkedin"],
           "license": CREDIT["license_url"]}.get(which)
    if not url:
        return err("Only the About section's links open here.")
    try:
        ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # ASFW_ANY: the page was clicked, what opens comes up
        startfile(url)
    except OSError:
        if which == "mail":
            return err("No mail app is set up on this PC. The address is " + CREDIT["email"] + ".")
        return err("Could not open the browser. %s is at %s" % ("LinkedIn" if which == "linkedin" else "The license", url))
    return None


def full_src(path, cache={}):
    """A strip picture at full size, as a data URL of the file itself, and its size in pixels; cached by path, size
    and time (the strip's three, and a few that just left it)."""
    from PIL import Image
    try:
        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime)
        if key not in cache:
            with open(path, "rb") as f:
                raw = f.read()
            with Image.open(io.BytesIO(raw)) as im:
                size, mime = im.size, Image.MIME.get(im.format, "image/png")
            if len(cache) > 6:
                cache.clear()
            cache[key] = ("data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii")), size)
        return cache[key]
    except Exception:
        return "", (0, 0)


def pic_size(path, cache={}):
    """A picture's size in pixels, from its header alone (where the preview goes), cached by path, size and time."""
    from PIL import Image
    try:
        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime)
        if key not in cache:
            with Image.open(path) as im:
                if len(cache) > 200:
                    cache.clear()
                cache[key] = im.size
        return cache[key]
    except Exception:
        return 0, 0


def load_shots():
    """The screenshot keeper (agent-panel-shots.py beside this file), started on threads of this process;
    None when the file is missing or fails to load, and the panel runs without it."""
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_shots", SHOTS)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        shots = mod.Shots()
        shots.on_error = LoopGuard("screenshots", 0).failed  # a failed step of its worker, in panel.log
        return shots.start()
    except Exception:
        return None


def load_quote():
    """quote-reply.py (the ":" reply hook) as a module, for its clip(): the strip shows what a ":" reply would
    quote, read the same way the hook reads it. None when it is missing, and the strip shows no passage."""
    script = next((f for f in QUOTE if os.path.exists(f)), None)
    try:
        spec = importlib.util.spec_from_file_location("quote_reply", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def load_voice():
    """agent-voice-host.py (the hidden Claude Code that dictates into the answer boxes) as a module; None when it is
    missing or fails to load, and every hold goes to Voice to Text when one is set, else ends with a note."""
    try:
        spec = importlib.util.spec_from_file_location("agent_voice_host", VOICE_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        voice_log("could not load agent-voice-host.py:", repr(e))
        return None


def load_reply():
    """agent-reply.py (the reply window's rules: replies from a transcript, drafts, the line sent) as a module;
    None when it is missing or fails to load, and the strip has no reply window."""
    try:
        spec = importlib.util.spec_from_file_location("agent_reply", REPLY_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


# ---------- claude-plus-fa's own update (agent-panel-update.py) ----------
# GitHub is asked for the latest release at start and once an hour, never more often, nothing about the user
# sent; a newer one shows one quiet line in the panel (update_view()). Update downloads it, checks it, saves what the
# user has open (save_restore()) and hands over to the updater, which runs the release's install.py; the new panel
# restores what was saved. "updates": false in claude-plus.local.json turns the check off.
UPDATE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-update.py")
UPD_DIR = os.path.join(STATE_DIR, "updates")             # the download, the unpacked release, the copies, progress.json
UPD_STATE = os.path.join(STATE_DIR, "updates.json")      # {checked, latest: {version, notes, url} or null, later, seen}
UPD_LOG = os.path.join(STATE_DIR, "updates.log")         # each check, step and failure; never anything of the user's
RESTORE_FILE = os.path.join(STATE_DIR, "restore.json")   # what the user had open, saved before the restart
RESTORE_MAX = 900      # seconds: a restore.json older than this is not applied (a restart long after a failed update)
RESTORE_WAIT = 60      # seconds after start a part of it (the reply window's, the preview's) may wait for its window
UPD_LOOK = 60          # seconds between looks whether a check is due (agent-panel-update.py check_due())
CLOSED_BY_PRESS = 3    # seconds: the preview a press closed this shortly before Update, a tray click or the tray menu counts as open (the press was it)


def load_updates():
    """agent-panel-update.py as a module; None when it is missing or fails to load (then no check, no line)."""
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_update", UPDATE_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        upd_log("could not load agent-panel-update.py:", repr(e))
        return None


def updates_on():
    """The check for a newer release: on unless claude-plus.local.json says "updates": false (read at every look)."""
    return local("updates") is not False


def own_releases():
    """"show_own_releases": true in claude-plus.local.json (the maintainer's, off unless set): the line offers every
    published release newer than the last one dismissed, even when this copy already is that version (read at every
    look)."""
    return local("show_own_releases") is True


def upd_log(*a):
    append_log(UPD_LOG, *a)


# ---------- Claude Code's own size limits (agent-panel-limits.py) ----------
# The Read tool's limits and the CLAUDE.md and MEMORY.md ones, from Claude Code's documentation and the installed
# Claude Code (read as bytes, never run), checked at most once a week and when Claude Code changes; a change is one
# quiet line in the panel until dismissed, and the memory.md budget the hooks use follows the stored values.
# "limits_watch": false in claude-plus.local.json turns it off (the settings view's switch).
LIMITS_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-limits.py")
LIMITS_LOG = os.path.join(STATE_DIR, "limits.log")      # each check and each value that changed
LIMITS_LOOK = 300      # seconds between looks whether a check is due (agent-panel-limits.py due())


def load_limits():
    """agent-panel-limits.py as a module; None when it is missing or fails to load (then no check, no line)."""
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_limits", LIMITS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        limits_log("could not load agent-panel-limits.py:", repr(e))
        return None


# Claude Code's own sign-in (agent-panel-claude-login.py): the line when it has ended or ends within 3 days, Sign In
# running `claude auth login` with no window, and the card of a session whose turn stopped on an ended sign-in
LOGIN_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-claude-login.py")
_LOGIN = []


def login_mod():
    """agent-panel-claude-login.py as a module, loaded once; None when it is missing or fails (no line, no card reason)."""
    if not _LOGIN:
        try:
            spec = importlib.util.spec_from_file_location("agent_panel_claude_login", LOGIN_PY)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _LOGIN.append(mod)
        except Exception as e:
            append_log(PANEL_LOG, "could not load agent-panel-claude-login.py: %s" % type(e).__name__)
            _LOGIN.append(None)
    return _LOGIN[0]


def signin_stop(o, at):
    """`at` when the transcript line o (its last real activity) is Claude Code saying its sign-in ended, else None."""
    mod = login_mod()
    return at if o is not None and mod and mod.ended_line(o) else None


def limits_on():
    """The size limits watch: on unless claude-plus.local.json says "limits_watch": false (read at every look)."""
    return local("limits_watch") is not False


def limits_doc():
    """The person's own limits doc ("limits_doc" in claude-plus.local.json: a path, ~ allowed), or None: then the notice
    makes no comparison and offers no Update (agent-panel-limits.py doc_view())."""
    v = local("limits_doc")
    return os.path.expanduser(v.strip()) if isinstance(v, str) and v.strip() else None


def limits_log(*a):
    append_log(LIMITS_LOG, *a)


def load_restore(now=None):
    """restore.json, written by the panel an update replaced (save_restore()), when it is recent; deleted as it is
    read, so it is applied once. None otherwise."""
    try:
        with open(RESTORE_FILE, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        os.remove(RESTORE_FILE)
    except OSError:
        pass
    now = time.time() if now is None else now
    if not isinstance(v, dict) or v.get("for") != "update" or not isinstance(v.get("at"), (int, float)) \
            or now - v["at"] > RESTORE_MAX:
        return None
    return v


TERMS_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-terminals.py")
CP_WORKER = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "cp-worker.py"),  # run from the repo
             os.path.join(CLAUDE, "hooks", "cp-worker.py"))                             # installed
_credit = []  # cp-worker.py loaded once: [module or None]


def credit_py():
    """cp-worker.py as a module (work on API credit: its mode() and setting), loaded once; None if it is missing."""
    if not _credit:
        script, mod = next((f for f in CP_WORKER if os.path.exists(f)), None), None
        if script:
            try:
                spec = importlib.util.spec_from_file_location("cp_worker", script)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception:
                mod = None
        _credit.append(mod)
    return _credit[0]


def credit_on():
    """Work on API credit: "work_on_api_credit" in claude-plus.local.json, on unless set to false (the settings
    view's switch)."""
    return local("work_on_api_credit") is not False


def credit_view(sessions, now):
    """{session id: what its card says} for every open session in the work on API credit mode (cp-worker.py
    mode(): its limit used up, the session still working on extra usage): the limit's name, when it resets, whether
    the worker's API key is there and the key file's path (never the key). The key is looked for only when a session
    is in the mode."""
    mod = credit_py()
    if not mod or not credit_on():
        return {}
    found = {}
    for s in sessions:
        # only a session with a record: mode() reads claude-plus.local.json and the record each time (2026-12-28)
        if s["status"] and not s.get("headless") and os.path.exists(mod.mode_path(s["id"])):
            m = mod.mode(s["id"], now)
            if m:
                found[s["id"]] = m
    if not found:
        return {}
    ready, path = mod.key_found()
    return {sid: {"limit": mod.LIMIT_NAMES.get(m["limit"], m["limit"]), "until": mod.until_text(m), "ready": ready,
                  "keyFile": path} for sid, m in found.items()}


# ----- the spending section: while a session works on API credit, what extra usage and the API credit spent -----
# cp-worker.py spend_view() does the sums (the status line's records, the worker's runs.jsonl); the page draws it
# above Status (agent-panel.html drawSpend()). Neither balance can be read without a sign-in, so each row links the
# page that shows it, and its amount takes the figure read there (set_balance()), from which the line counts down.
SPEND_PAGES = {"extra": "https://claude.ai/settings/usage",            # usage credits, the monthly spend limit
               "credit": "https://platform.claude.com/settings/billing"}  # the API credit's balance


def children_on():
    """md-children.py (the hook naming a doc's child files when Claude reads it): "child_files" in
    claude-plus.local.json, on unless set to false (the settings view's switch); the hook reads it at every Read."""
    return local("child_files") is not False


def hidden_windows_on():
    """hidden-windows.py (Claude asked to start servers and scripts hidden): "hidden_windows" in
    claude-plus.local.json, on unless set to false (the settings view's switch); the hook reads it at every call."""
    return local("hidden_windows") is not False


def full_paths_on():
    """full-path.py (Claude asked for the full path before Claude Code asks the user about a .. path): "full_paths" in
    claude-plus.local.json, on unless set to false (the settings view's switch); the hook reads it at every call."""
    return local("full_paths") is not False


def no_prompt_on():
    """no-prompt.py (a command Claude Code would stop on to ask, even with permission prompts off, sent back to Claude
    with a safe rewrite): "no_prompt" in claude-plus.local.json, on unless set to false (the settings view's switch);
    the hook reads it at every call."""
    return local("no_prompt") is not False


def spend_on():
    """The spending section: "spend_section" in claude-plus.local.json, on unless set to false (the settings view's
    switch); read at every push."""
    return local("spend_section") is not False


def lead_of(sessions, now):
    """Opus lead (cp-worker.py leads(), model_view()): (the set of sessions marked, for their cards' tag; which model
    did the work in the open ones since each was marked, for the spending section, or None). Each open marked
    session's claude -p runs seen now (child_runs(), kind "run") are added to its mark, so their turns still count
    after they end. Empty and None when cp-worker.py cannot be read."""
    mod = credit_py()
    if not mod or not hasattr(mod, "leads"):
        return set(), None
    try:
        marks = mod.leads()
        open_marks = {}
        for s in sessions:
            m = marks.get(s["id"])
            if m and s["status"] and not s.get("headless"):
                kids = [w.get("sid") for w in s.get("bg") or () if w.get("kind") == "run" and w.get("sid")]
                if any(k not in (m.get("kids") or []) for k in kids) and mod.lead_kids(s["id"], kids):
                    m = mod.lead(s["id"]) or m
                open_marks[s["id"]] = m
        return set(marks), mod.model_view(open_marks, now)
    except Exception:
        return set(), None


def spend_of(credit, now):
    """The section's figures (cp-worker.py spend_view()) while an open session shown with the work on API credit flag
    (`credit`, credit_view()) is in the mode and the switch is on; None otherwise, and when they cannot be read."""
    mod = credit_py()
    if not credit or not mod or not spend_on() or not hasattr(mod, "spend_view"):
        return None
    try:
        return mod.spend_view(list(credit), now)
    except Exception:
        return None


BALANCE_KINDS = {"extra": "usage_credits", "credit": "api_credit"}  # the row -> its key under "balances"
BALANCE_NAMES = {"extra": "Usage credits", "credit": "API credit"}


def set_balance(which, part, text, now=None):
    """A balance typed into the spending section (clicking an amount edits it in place): what the kind's own page
    shows, kept in claude-plus.local.json "balances" with the time it was saved, so the line counts down from it.
    `part` "amount" is what is left of the balance (the API credit's grants, read with an older figure, are dropped);
    "month" is what is left of usage credits' monthly spend limit, kept as that month's spend (limit - left). None
    when saved, else err().

        refuse an empty figure, or one that is not digits with at most 2 decimals
        b = balances[kind], at = now in local ISO time
        amount: b.amount = figure, b.at = at, no grants
        month: needs the limit kept with it; a figure over it is refused; b.month = {limit - figure, limit, at}
        save the whole "balances" key; a file that is not JSON is refused
    """
    kind = BALANCE_KINDS.get(which)
    if not kind or part not in ("amount", "month") or part == "month" and which != "extra":
        return err("Only the two balances are kept here.")
    t = str(text or "").strip().replace("$", "").replace(",", "")
    if not t:
        return err("Type the amount the page shows.")
    if not re.fullmatch(r"\d{1,6}(\.\d{1,2})?|\.\d{1,2}", t):
        return err("Type the amount as digits, such as 67.47.")
    v = round(float(t), 2)
    at = datetime.datetime.fromtimestamp(time.time() if now is None else now).astimezone().isoformat(timespec="seconds")
    all_ = local("balances")
    all_ = dict(all_) if isinstance(all_, dict) else {}
    b = dict(all_.get(kind)) if isinstance(all_.get(kind), dict) else {}
    if part == "amount":
        b.update(amount=v, at=at)
        b.pop("grants", None)
    else:
        m = b.get("month") if isinstance(b.get("month"), dict) else {}
        try:
            limit = float(m["limit"])
        except (KeyError, TypeError, ValueError):
            return err("No monthly spend limit is kept to count from.")
        if v > limit:
            return err("That is more than this month's $%.2f limit." % limit)
        b["month"] = {"spent": round(limit - v, 2), "limit": limit, "at": at}
    all_[kind] = b
    if not save_local("balances", all_):
        return err("Could not save it: claude-plus.local.json is not valid JSON. Fix the file, then type it again.")
    return None


def open_spend(which, startfile=None):
    """A balance page from the spending section's link icon, in the default browser; None when handed on, else err()."""
    url = SPEND_PAGES.get(which)
    if not url:
        return err("Only the balance pages open here.")
    try:
        ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # ASFW_ANY: the page was clicked, what opens comes up
        (startfile or os.startfile)(url)
    except OSError:
        return err("Could not open the browser. The page is " + url)
    return None
TRUST_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-panel-trust.py")


def trust_on():
    """The trust flag recorded for the folders the panel opens: "trust_folders" in claude-plus.local.json, on unless
    set to false (the settings view's switch); read at every open."""
    return local("trust_folders") is not False


def trust_folder(folder):
    """A session is started in `folder`: Claude Code's trust screen for it is skipped by recording its flag in
    ~/.claude.json first (agent-panel-trust.py record(); a line in the panel's log when recorded or refused). Called
    before the console starts, since Claude Code reads the file when it starts. Nothing while the setting is off; flags
    written before stay. Never raises: a failure only means Claude Code asks."""
    if not trust_on():
        return
    if not os.path.isdir(folder):  # a folder that is gone is not started in: nothing to trust
        return
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_trust", TRUST_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        status = mod.record(folder)
    except Exception as e:
        status = "failed: %s" % e
    if status == "recorded" or status.startswith("failed"):
        append_log(PANEL_LOG, "trust", folder, status)


def load_terms():
    """agent-panel-terminals.py (the record of the session terminals taken off the taskbar, its restore() and the
    watchdog) as a module; None when it is missing or fails to load, and then no terminal is ever hidden."""
    try:
        spec = importlib.util.spec_from_file_location("agent_panel_terminals", TERMS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def start_watchdog():
    """The watchdog (agent-panel-terminals.py run with this process's id): once this process ends, however it ends, it
    shows every terminal the panel took off the taskbar again. Hidden, under pythonw; a process of its own, so a
    crash of the panel does not take it along. None when it could not start."""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    try:
        return subprocess.Popen([exe if os.path.exists(exe) else sys.executable, TERMS_PY, str(os.getpid()),
                                 os.path.join(STATE_DIR, "hidden-terminals.json"), MUTEX],
                                creationflags=CREATE_NO_WINDOW, env=clean_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    except OSError:
        return None


HEROES = ("hero-run", "hero-conduct", "hero-ask", "hero-idle", "hero-sleep")  # the panel's strips, one per state


def mascot_js(only=None):
    """The mascot strips named in `only` (all without it) as data URLs: the page is handed over as a
    string, so it cannot load files."""
    strips = {}
    try:
        for name in sorted(os.listdir(MASCOT)):
            if name.endswith(".webp") and (only is None or name[:-5] in only):
                with open(os.path.join(MASCOT, name), "rb") as f:
                    strips[name[:-5]] = "data:image/webp;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        pass  # no strips: the page keeps its plain logo
    return "window.MASCOT = %s;" % json.dumps(strips)
TITLE = "Field Agents"
SHOT_NAME = re.compile(r"^(?:(?P<pre>.*)_)?(?P<d>\d{4}-\d{2}-\d{2})_(?P<t>\d{4})(?:_\d+)?$")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def shot_label(path, now=None):
    """(title, when) for a strip card's text, read from the file name alone, never the picture. The keeper
    names files <app>_<title>_YYYY-MM-DD_HHMM, <app>_YYYY-..., or YYYY-... alone; moved into a project,
    <session-title>_YYYY-...; a clash adds _<n>. The title is the last part before the date (a slug never holds
    an underscore), its hyphens shown as spaces, so <app> alone stands in when there is no title. A name outside
    that pattern (a file renamed by hand) shows its plain stem and the file's modified time. when: HH:MM today,
    "yesterday HH:MM", "16 Nov HH:MM" this year, "16 Nov 2025 HH:MM" before (the panel is English only)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    m = SHOT_NAME.match(stem)
    try:
        if not m:
            raise ValueError
        at = datetime.datetime.strptime(m["d"] + m["t"], "%Y-%m-%d%H%M")
        title = (m["pre"] or "").rsplit("_", 1)[-1].replace("-", " ").strip()
    except ValueError:
        title = stem
        try:
            at = datetime.datetime.fromtimestamp(os.path.getmtime(path))
        except OSError:
            return title, ""
    today = (now or datetime.datetime.now()).date()
    when = at.strftime("%H:%M")
    if at.date() == today - datetime.timedelta(days=1):
        when = "yesterday " + when
    elif at.date() != today:
        when = "%d %s%s %s" % (at.day, MONTHS[at.month - 1], "" if at.year == today.year else " %d" % at.year, when)
    return title, when


def shot_pastes(pastes, opened, boxed=()):
    """What a strip card says of the prompts its screenshot went into, None before the first: n, the latest
    [Image #n]; more, how many other pastes there are; to, that session's name, empty when it is the only one open
    (nothing to tell apart); all, every paste in words, latest first, each session named once. A session's name is
    its present one while open, else the one it had at the paste. boxed: the numbers read in a prompt box and not
    yet sent ({n, sid, title, t}, watch_boxes()); the latest of them leads, draft says so (the card shows it quieter),
    and all names them first: "In the prompt of a as #68, not sent yet." """
    sent = [p for p in pastes or () if not any(b["n"] == p["n"] and b["sid"] == p["sid"] for b in boxed)]
    if not sent and not boxed:
        return None
    names = {s["id"]: s.get("title") for s in opened}
    name = lambda p: names.get(p["sid"]) or p.get("title") or "untitled session"
    latest = sorted(sent, key=lambda p: p["at"], reverse=True)
    waiting = sorted(boxed, key=lambda b: b["t"], reverse=True)
    first = (waiting or latest)[0]

    def grouped(items):
        by = {}
        for p in items:
            by.setdefault(p["sid"], (name(p), []))[1].append("#%d" % p["n"])
        return by.values()
    words = []
    if waiting:
        words.append("In the prompt of " + "; ".join("%s as %s" % (who, ", ".join(ns)) for who, ns in grouped(waiting))
                     + ", not sent yet.")
    if latest:
        words.append("Pasted as " + "; ".join("%s in %s" % (", ".join(ns), who) for who, ns in grouped(latest)))
    return {"n": first["n"], "more": len(latest) + len(waiting) - 1, "draft": bool(waiting),
            "to": "" if list(names) == [first["sid"]] else name(first), "all": " ".join(words)}


SHOT_NEW_FOR = 600     # seconds a new screenshot keeps its mark at most when nobody points at it or clicks it
SHOT_BURST = 20        # seconds: a newer arrival takes the mark of every one that came more than this before it


def shot_arrivals(fresh, ats, now):
    """The screenshots that really arrived and are still new (asked 2026-12-28: the user could not tell which card a
    new picture went into). fresh: {"known": set or None, "new": {at: arrived}, "last": the newest arrival}, kept by
    the panel; ats: every capture time in the keeper's index now. The first call (the panel's start) only learns
    them, so nothing there at start is ever new; a capture time the keeper adds later is, from now. A new one stops
    being new when the page says it was pointed at or clicked (the panel drops it), SHOT_NEW_FOR after it came, or
    when a newer one came more than SHOT_BURST after it; one shown, hidden, redrawn or renumbered stays as it is.
    Returns {at: rank}, 0 the newest, the strongest mark."""
    if fresh["known"] is None:
        fresh["known"] = set(ats)
    for at in ats:
        if at not in fresh["known"]:
            fresh["known"].add(at)
            fresh["new"][at] = now
            fresh["last"] = max(fresh.get("last") or 0, now)
    new = fresh["new"]
    for at in list(new):
        if now - new[at] > SHOT_NEW_FOR or (fresh.get("last") or 0) - new[at] > SHOT_BURST:
            del new[at]
    order = sorted(new, key=lambda at: (new[at], at), reverse=True)
    return {at: r for r, at in enumerate(order)}


ALERT_TITLE = "Field Agents Alert"
ALERT_W = 420          # logical pixels; the height follows the rows, as agent-alert.html lays them out
ALERT_ROWS = 4         # sessions listed in the alert; the rest are counted
SHOTS_TITLE = "Field Agents Screenshots"
SHOT_W, SHOT_H, SHOT_PAD = 150, 64, 6  # logical pixels: a strip card (text only, no picture) and the space left and
SHOT_VPAD = 4          # right of the cards and between columns; above, below and between rows (agent-shots.html)
SHOT_N = 3             # unpinned screenshots in the strip (the pinned ones come on top of these)
SHOT_GAP = 8           # logical pixels between the strip and the screen's edge or the panel
SHOT_MOVE = 4          # logical pixels a press must travel before it drags the strip instead of clicking
SHOT_X = 24            # logical pixels right of the cards for the strip's close button (20) and its gap to them (4)
SNAP = 24              # logical pixels, the one magnet: a window let go this near its first place takes its first place and
                       # size; near a work-area or panel edge it settles flush with it; Alt held while letting go: none
VK_ALT = 0x12          # VK_MENU
HOME_RGB = (0x1B, 0x4D, 0xF5)  # --blue: the outline of the place a drag would settle on while it is that near
EDGES = ("l", "r", "t", "b", "lt", "rt", "lb", "rb")  # the sides a resize grip may drag: left, right, top, bottom
REPLY_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-reply.py")
REPLY_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-reply.html")
# dictation in an answer box through Claude Code's own hold-to-talk: a hidden Claude Code of the panel's own
# (agent-voice-host.py); "dictation": "whisper" in claude-plus.local.json keeps Voice to Text instead
# (the server that file names; agent-reply.py server_set())
VOICE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-voice-host.py")
# the sessions of every hidden Claude Code that dictates, recorded by agent-voice-host.py (its RECORD) as it starts
# them: never listed, never a tab (voice_record())
VOICE_RECORD = os.path.join(STATE_DIR, "voice-host.json")
REPLY_TITLE = "Field Agents Reply"
REPLY_W = 820          # logical pixels: the reply window's width, flush with the screen's left edge, until the user sizes it
REPLY_MIN = REPLY_W    # logical pixels the reply window keeps beside a one-column strip on a narrow screen
REPLY_BELOW = 8        # logical pixels the reply window keeps from the work area's bottom; taller, it scrolls inside
# The smallest the user can size the reply window, in logical px, measured in its page in headless Edge (2026-12-27;
# memory/reply.md, Resize). Width: the bottom bar's row whole, --edge 20, the whole reply's box with its placeholder
# uncut 168, Copy 77, Send All to Session 152, two 8 px gaps and the 16 px right padding (449, one more for a
# fractional scale: REPLY_MIN_MAIN), beside the History list as it stands (reply_min_w()): open 172 (621 measured),
# folded to its strip 30. Under the head (whose height the page reports, chips wrapped and rows of tabs included) at
# least REPLY_MIN_BODY, with everything the bottom of the page can hold at once: the bottom bar at the least width
# (186: its count on two lines, the outcome line under it, the whole reply's box with the four quick answers on three
# rows), the "Not in these replies" line (31) and one answer box with its Shift+Enter hint (54); the History list then
# shows three rows whole (its head 30, 3 x 59 and two 4 px gaps: 215). The same at 100, 125 and 150 %.
REPLY_MIN_MAIN = 450
HIST_LIST_W, HIST_STRIP_W, HIST_NARROW = 172, 30, 680  # agent-reply.html: the list open, folded; with no choice kept
                       # it is folded in a window narrower than HIST_NARROW
REPLY_MIN_W = 480      # REPLY_MIN_MAIN + HIST_STRIP_W: the least of all, the list folded
REPLY_MIN_BODY = 271
REPLY_MIN_H = 352      # the least head (81: one row of tabs, no pins, the session's line) + REPLY_MIN_BODY
SEND_WAIT = 4          # seconds Send to Session waits for the terminal to read the text it pastes (one paste)
DROP_WAIT = 1.0        # seconds a drop on an answer box waits for WebView2 to hand pywebview the dropped files' paths
SWEEP_EVERY = 600      # seconds between two sweeps of the pictures pasted into answer boxes (agent-reply.py sweep_files())
SEND_FRONT = 1.5       # seconds it gives the terminal to be in front, on top and showing the session's tab
SEEN_MAX = 400         # replies kept by message id for Send to Session and Copy (Panel.reply_seen)
SEND_SETTLE = 0.25     # seconds between the terminal coming in front and the paste: the terminal reports the focus to
                       # Claude Code (a focus-in sequence) on its own, not in the same read as the pasted line
SEND_LOOK = 0.3        # seconds after the terminal read a paste before its screen is read for where it went
VOICE_LOG = os.path.join(STATE_DIR, "voice.log")  # the hidden Claude Code and each take, why one went to Voice to Text (no text)
SEND_LOG = os.path.join(STATE_DIR, "reply-send.log")  # one line per step of every Send to Session (no text sent)
TAB_LOG = os.path.join(STATE_DIR, "reply-tab.log")  # why the Reply window's shown tab changed, session ids only
# every copy the Reply window asks for and every paste into an answer box: how (the page's path), the outcome, the
# clipboard's sequence number before and after, the lengths; never any text. append_log() keeps it under 64 KB.
CLIP_LOG = os.path.join(STATE_DIR, "reply-clip.log")
TAB_LOG_LINES = 300
SHOWN_FILE = os.path.join(STATE_DIR, "reply-shown.txt")  # the session id the Reply window shows, for the next start
PRESS_SETTLE = 0.5  # seconds after a card's or tab's press while the terminal it raised is not followed
ACT_WAIT = 2.0      # seconds a click or a switching key counts as what brought a terminal to the front
SWITCH_KEYS = (0x01, 0x02, 0x04, 0x09, 0x12, 0x5B, 0x5C)  # mouse buttons, Tab, Alt, the Windows keys
# keys that count as typing in the terminal in front: all but Shift, Ctrl, Alt, Caps Lock, Print Screen, the Windows
# keys, Num and Scroll Lock, the left and right modifiers and the browser, volume and media keys
TYPING_KEYS = tuple(k for k in range(0x08, 0xFF) if k not in (0x10, 0x11, 0x12, 0x14, 0x2C, 0x5B, 0x5C, 0x90, 0x91)
                    and not 0xA0 <= k <= 0xB7)
TOUCH_SETTLE = 0.3  # seconds after a click or key in the front terminal before its tab in view is read
QUOTE = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "quote-reply.py"),  # run from the repo
         os.path.join(os.path.expanduser("~"), ".claude", "hooks", "quote-reply.py"))  # installed
VIEW_TITLE = "Field Agents Screenshot"
COL_TITLE = "Field Agents Column"
COL_W = 300            # logical pixels: the column an opened card's "and n more" opens left of the panel
COL_MIN = 120          # logical pixels: the least height it has room for; a card lower down moves it up so far
COL_BELOW = 8          # logical pixels it keeps from the work area's bottom; taller than that, it scrolls inside
VIEW_HEAD, VIEW_PAD = 36, 8  # logical pixels: the preview's head row and the space round its picture
VIEW_MIN_W = 560       # logical pixels: the preview is never narrower (its head: five buttons and room for the name)
VIEW_FOOT = 36         # logical pixels: the preview's foot (Send to Session, Copy with Notes), while it has notes
VIEW_MIN_H = 240       # logical pixels: the least height with the foot, so a short picture leaves room for a note's field
VIEW_MARGIN = 24       # logical pixels the preview keeps from the screen's edges and from the strip
SESSION_FILE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jsonl$")
RESUME = "claude --resume %s --dangerously-skip-permissions"
NEW = "claude --dangerously-skip-permissions --session-id %s"  # a new session from the header's "+" (start_new())
NAME_VAR = "CLAUDE_PLUS_NAME"  # carries the name New Folder… typed to cmd's --name, so cmd never reads its & or %
NEW_MAX = 10           # recent folders the "+" menu lists
NEW_FILE = os.path.join(STATE_DIR, "new-folders.json")  # [{path, at}] made by New Folder…, newest first (made_folders())
FRESH_FILE = os.path.join(STATE_DIR, "fresh.json")  # the "+" menu's sessions with no transcript yet (save_fresh())
GIVEN_FILE = os.path.join(STATE_DIR, "new-titles.json")  # {session id: "<folder> V2"} the "+" menu gave (save_given())
GIVEN_MAX = 300        # numbered titles new-titles.json keeps, the newest
V_SUFFIX = re.compile(r"^(.*\S)\s+v(\d+)$", re.I)  # "app V2": the stem and the number numbered_title() counts from
BAD_CHARS = '\\/:*?"<>|'  # what Windows does not allow in a folder's name (name_problem()), control characters too
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)  # names Windows keeps for devices
# run after claude inside a distro: a claude that fails (not installed there: 127) leaves its console open on the error
# instead of closing it at once; a clean exit closes it as before
KEEP_OPEN = 'ec=$?; [ $ec -ne 0 ] && { echo; echo "Claude Code exited ($ec). Press Enter to close."; read; }'
PROBE_WAIT = 6         # seconds the hidden look for claude inside a distro may take (claude_in(); 0.3 s measured)
NEW_TAB_TITLE = "Claude Code"  # the terminal title of a session with no title of its own (name_tab())
TAB_FAST = 30          # seconds after the start name_tab() looks every 0.2 s, then every 2 s
QUICK_EXIT = 3         # seconds: a console started from the panel that ends this soon is said so (ended_quickly())
OPEN_CEILING = 30      # seconds a card's "Opening…" waits for its terminal's window to be on screen (shown_when());
                       # measured 2026-12-16 on this PC: in front within 1 s of the console's start
SHOWN_EVERY = 0.15     # seconds between looks for that window
NO_WINDOW_YET = "Its window has not appeared yet. Look for it on the taskbar."  # said under the card at OPEN_CEILING
WSL_UNC = re.compile(r"^\\\\wsl(?:\.localhost|\$)\\([^\\]+)(\\.*)?$", re.I)  # a folder inside a WSL distro
WIDTH = 280            # logical pixels
STRIP = 46             # logical pixels: the top dock's strip, a 34 px tab centred in it (6 px above and below);
                       # its bottom edge meets a maximised Chrome's address box (toolbar top y = 40, box top y = 46
                       # at 100 %), so none of Chrome's tab strip shows under it
SHADE = 8              # logical pixels: the drop shadow under the strip (see Shade)
HALO_RADIUS = 14       # logical pixels: the corner radius of the panel (its top corners), the strip and the Reply
                       # window, the panel's cards' own (--r-card); drawn by a window region (round_region())
HALO_BLUR = 24         # logical pixels: the soft shadow round them (Halo), blurred as CSS box-shadow's blur radius
HALO_Y = 4             # logical pixels: the shadow sits this much lower than its window
HALO_PEAK = 0.16       # the shadow's opacity before the blur, so 0.08 right at the window's edge
HALO_EDGE = 0.10       # the 1 px hairline round each window (black at this opacity), where DWM's border was
HALO_EVERY = 0.015     # seconds between looks at the three windows' places (watch_halos())
HALO_CORNERS = {"panel": (1, 1, 0, 0), "strip": (1, 1, 1, 1), "reply": (1, 1, 1, 1)}  # top-left, -right,
                       # bottom-right, bottom-left: the panel's bottom corners stay square


def page_bg(path=HTML, token="bg", default="ffffff"):
    """The panel page's background, --bg in agent-panel.html, read from its one definition there: the window's colour
    before the page has drawn (BG) and the panel Halo's corner pixels (HALO_RGB). White (--panel) only when the page
    cannot be read, and then there is no page to match. token: another of the page's colours (--red for the paste
    bubble), read the same way."""
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r"--%s:\s*#([0-9a-fA-F]{6})\b" % token, f.read())
    except OSError:
        m = None
    return "#" + (m.group(1).lower() if m else default)


BG = page_bg()
BUBBLE_RGB = tuple(bytes.fromhex(page_bg(token="red", default="e11d48")[1:]))  # the paste bubble: --red, white words
BUBBLE_INK = tuple(bytes.fromhex(page_bg(token="on-accent", default="ffffff")[1:]))  # 4.7:1 on --red
HALO_RGB = {"panel": tuple(bytes.fromhex(BG[1:])), "strip": (0xFF, 0xFF, 0xFF), "reply": (0xFF, 0xFF, 0xFF)}  # each
                       # page's colour at its corners (--bg, --panel): the half-covered corner pixels outside the region
DROP_ROOM = 440        # logical pixels under the strip where its menus, tooltips and the set-aside list may open;
                       # the window region shows only the strip and whatever is open there
TOP_ZONE = 120         # logical pixels: a drag released this close to the top edge docks the panel there
SCALE_WAIT = 5         # seconds the panel waits at start for its page to report the scale it is drawn at (rescale())
ZOOM_SETTLE = 0.6      # seconds after the panel's own page is zoomed before its scale is read again (rescale())
TOP_MIN = 780          # logical pixels: the narrowest the top strip holds its controls whole, every tab dropped and the
                       # search at its 120 (762 measured with a one-digit count, room for three); narrower, it is zoomed
SCAN_EVERY = 15        # seconds
POLL_EVERY = 0.2       # seconds between two turns of the poll loop (Panel.poll()), unless an event comes first
PASTE_LATE = 30         # seconds a paste waits with no Enter and no change in its prompt box before the bubble shows
PASTE_BUBBLE_MAX = 300  # seconds after the last change seen when a paste stops being watched, its Enter never seen
PASTE_LOOK = 2.0        # seconds between two looks at a waiting paste's prompt box on its console's screen
PASTE_WATCH = 0.5       # seconds between two looks at the transcript of the session a shown bubble waits on
BUBBLE_EVERY = 0.05     # seconds between two looks at where the bubble goes while it shows (it follows the panel)
# a pasted picture's number read in the prompt box before the Enter (watch_boxes()): the looks at the box after a
# paste, in seconds from the paste (Claude Code 2.1.358 drew a lone picture's [Image #N] 1.5 to 3.2 s after its path
# was pasted, tools/box-number-trial.py; two in one Send within 1.1 s); then, while a number stands, a look every
# BOX_EVERY; a number whose mark is missing from a readable box for BOX_GONE leaves the card (the transcript has that
# long to confirm it first, after an Enter); one still unconfirmed after BOX_MAX goes too
BOX_LOOKS = (0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5, 8.0)
BOX_EVERY = 1.0
BOX_GONE = 2.5
BOX_MAX = 3600.0
BOX_STALE = 30.0        # seconds: a paste key record older than this when first read (a panel restart) is left alone
BUBBLE_TEXT_W = 216     # logical pixels: the widest the bubble's words run (the session's name cut with "…" past it)
BUBBLE_PAD = (12, 6, 7)  # logical pixels round its words: each side, above, below
BUBBLE_LINES = ((11, 15), (12, 16))  # (font size, line height) of the name and of the words, logical pixels
BUBBLE_UNDER = 10       # logical pixels between the screenshot strip's bottom and the bubble standing under it
BUBBLE_ARROW = (10, 4, 7)  # logical pixels: the arrow's longest and shortest reach, half its base
BUBBLE_SHADOW = (3, 4, 0.28)  # logical pixels lower, blur sigma, opacity under the bubble: a shadow may only darken
BUBBLE_FADE = (0.16, 0.12)  # seconds: the bubble fading in (from 4 px above) and fading out
BUBBLE_NUDGE = (4, 0.32)  # logical pixels and seconds: two short pushes toward the mascot, once per paste
BUBBLE_STEP = 16        # logical pixels between two places tried when the first is taken (bubble_place())
BUBBLE_CLOSE = (24, 8, 4, 4)  # logical pixels: the × button's round cell, the ×'s span, its gap to the body's right
                              # edge and to the words; a click anywhere on the bubble closes it (asked 2026-12-28)
BUBBLE_CLOSE_TINT = 0.22  # black laid over the × cell's red: under the pointer, a blink's peak, held under reduced motion
BUBBLE_BLINK = (0.35, 0.7, 20.0)  # seconds: one blink of the × cell, the pause between the two, from pair to pair
LIVE_EVERY = 2         # seconds; only ~/.claude/sessions is read, so a closed session loses its dot quickly
AT_LOOK = 8388608      # bytes from a transcript's end searched for its last prompt or reply (last_at()); past it, the
                       # file's time stands in
CACHE_LEAD = (15 * 60, 5 * 60)  # seconds before an open session's prompt cache expires that its card warns, then
                       # warns harder (45 and 55 min on the 1 h cache); a cache no longer than the first is never warned
CACHE_LOOK = 2097152   # bytes from a transcript's end searched for its last reply's usage (cache_of())
KEEPALIVE_LEAD = 10 * 60  # seconds before an idle session's cache expires that a keep-alive is sent (50 min on 1 h)
KEEPALIVE_MAX = 3      # keep-alives per idle stretch by default (a real prompt starts a new one): about 3 h of 1 h cache
KEEPALIVE_MOST = (1, 10)  # Most Keep-Alives per Idle Session ("keepalive_max"): least, most. 1 h of cache each, about
                       # 0.04 USD each at 120k; 10 keep the cache about 9 h (a working day) for about 0.40 USD, still
                       # under the one full re-read they save (about 0.60 USD); 0 is the switch's job
KEEPALIVE_MOST_HIGH = "More would cost close to the one full re-read of the context they save."
KEEPALIVE_MIN_TOKENS = 100000  # a session's context must be over this for a keep-alive to be worth sending
KEEPALIVE_COMPACT_AT = 200000  # from this context on Claude Code compacts an idle session itself, 55 min after its
                       # last request ("idleCompaction", on by default; the smallest seen: 200,694), so no keep-alive
KEEPALIVE_WAIT = 180   # seconds a keep-alive may run before it is stopped and counted as failed
KEEPALIVE_TEXT = ("Keep-alive from claude-plus. This is not a task: use no tool, do not continue or check any work, "
                  "and do not read the output of a command still running. Reply with the single word ok.")
                       # hooks know it by its first words, "Keep-alive from claude-plus"
KEEPALIVE_FORK = 3     # the fork's command, numbered: a miss recorded under an older one (missed_by) stops no newer one
                       # (2: Claude in Chrome as the session has it, keepalive_argv(); 3: no auto-compaction in the
                       # fork, keepalive_env())
KEEPALIVE_MISSES = 2   # misses in a row in one Claude Code process after which it gets no keep-alive until restarted;
                       # one miss ends only its idle stretch (trials.md, 2026-12-27: after a miss the next try hit in
                       # 10 of 12 sessions)
CLAUDE_JSON = os.path.join(os.path.expanduser("~"), ".claude.json")  # Claude Code's own settings and state
KEEPALIVE_FILE = os.path.join(STATE_DIR, "keepalive.json")  # {"sessions": {id: record}, "forks": {id: {...}}}
KEEPALIVE_LOG = os.path.join(STATE_DIR, "keepalive.log")
KEEPING = set()        # the forks running now (their session ids): running() leaves them out
HOME_LOOK = 67108864   # bytes from a transcript's end searched, once per file, for the folder it is filed under when
                       # neither its first 256 KB nor its last MB names it (find_home())
STATUS_PAGE = "https://status.claude.com/"
STATUS_API = "https://status.claude.com/api/v2/summary.json"  # Statuspage's public API: status and unresolved incidents
STATUS_EVERY = 180     # seconds between reads of STATUS_API
LAUNCH_WAIT = 8        # seconds a session opened from the panel is not opened again while Claude Code starts
FRESH_RENAME_WAIT = 20  # seconds Rename on a session the "+" menu just started waits for Claude Code to show it idle
FRESH_FAILED_KEEP = 30  # seconds a failed new session's card stays at most (the page takes it out after reading time)
LIFT_AGAIN = (0.1, 0.2, 0.4, 0.8)  # seconds between looks after a session's window comes to the front (stay_over)
MIN_FRONT_WAIT = 0.5  # seconds a minimised session window is given to hand the foreground on (stay_on_screen)
MIN_NOTE_WAIT = 2.5   # seconds after a terminal's minimise before panel.log notes what became of the band (note_min)
RISE_WAIT = 0.6       # seconds a terminal asked to the front has to rise before the panel goes under it (rising())
TIDY_WAIT = 0.3       # seconds a terminal stays in front before the other terminals are minimised (tidy)
HOVER_WAIT = 0.3      # seconds the pointer rests on a covered panel before it comes up, and is away from it before
                      # the panel goes back under the window that covered it (hover_turn)
WINDOW_LATE = 10.0    # seconds a session's window is looked for at every live pass before only the full scans do
HOVER_EVERY = 0.05    # seconds between looks at the pointer while the panel shows (watch_hover)
HIDE_WAIT = 3          # seconds a session window being minimised is watched for, to take it off the taskbar once it
                       # is minimised (hide_off_taskbar)
SHOWN_AGAIN = 2        # seconds after "Show All Terminals" in which no terminal is taken off the taskbar again
HIDE_SETTLE = 2        # seconds a terminal just hidden (asynchronously) stays in the record even while still visible
LINK_WAIT = 3          # seconds from a Ctrl+click in a session's terminal to the flash of the window Windows refused
                       # the foreground to; a later flash is left alone (link_raise)
CLICK_EVERY = 0.02     # seconds between looks at Ctrl and the primary mouse button while a session window is in front
LINKS_LOG = os.path.join(STATE_DIR, "links.log")  # every flash judged while a session window was in front
CREATE_NEW_CONSOLE = 0x10
CREATE_NO_WINDOW = 0x08000000

user32, kernel32, shell32 = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.shell32
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowPos.argtypes = [wt.HWND, ctypes.c_ssize_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetWindowRgn.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
gdi32 = ctypes.windll.gdi32
gdi32.CreateRectRgn.restype = gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
gdi32.CombineRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
dwmapi = ctypes.windll.dwmapi
dwmapi.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]


# ---------- one instance only ----------
MUTEX = "Local\\claude-plus-fa-agent-panel"  # also named in the ":" reply's list, so the hook knows this panel runs
kernel32.CreateMutexW(None, False, MUTEX)
if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
    # started again (the desktop shortcut, the Run key): ask the running panel to come up, then leave.
    # This process was started by the user, so it may hand its right to take the foreground on.
    h = kernel32.OpenEventW(0x0002, False, "Local\\claude-plus-fa-agent-panel-show")  # EVENT_MODIFY_STATE
    if h:
        user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
        kernel32.SetEvent(h)
        kernel32.CloseHandle(h)
    sys.exit(0)
# a second start sets this event (auto-reset) to bring the running panel up
SHOW_EVENT = kernel32.CreateEventW(None, False, False, "Local\\claude-plus-fa-agent-panel-show")
# the installer sets this event to ask a running panel to quit and give its screen space back
QUIT_NAME = "Local\\claude-plus-fa-agent-panel-quit"  # also handed to the updater (agent-panel-update.py)
QUIT_EVENT = kernel32.CreateEventW(None, True, False, QUIT_NAME)
kernel32.ResetEvent(QUIT_EVENT)


def dpi_aware():
    """Every window of the panel is sized and placed in physical pixels, for the scale of the monitor it is on: the
    process is per-monitor DPI aware, v2 where Windows has it (10, 1703 on), so Windows scales none of its windows
    and tells each one when its monitor or that monitor's scale changes; v1 before that. Set before any window is
    made (pywebview's own SetProcessDPIAware() later is then refused, as awareness is set once a process). Returns
    2, 1, or 0 when neither could be set."""
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_ssize_t(-4)):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return 2
    except AttributeError:
        pass
    try:
        return 1 if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0 else 0  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:
        return 0


DPI_MODE = dpi_aware()


# ---------- reading sessions ----------
def wsl_roots():
    """projects folders of the WSL distributions that are already running (never starts one)."""
    try:
        out = subprocess.run(["wsl.exe", "-l", "--running", "-q"], stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=5, creationflags=CREATE_NO_WINDOW).stdout
    except Exception:
        return []
    roots = []
    for distro in out.decode("utf-16-le", "ignore").replace("\0", "").split():
        base = "\\\\wsl.localhost\\%s" % distro
        homes = [os.path.join(base, "root")]
        try:
            homes += [os.path.join(base, "home", h) for h in os.listdir(os.path.join(base, "home"))]
        except OSError:
            pass
        for h in homes:
            p = os.path.join(h, ".claude", "projects")
            if os.path.isdir(p):
                roots.append((p, distro))
    return roots


def text_of(message):
    c = (message or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


TURN_LINE = re.compile(rb'"type":"(?:user|assistant)"')  # a line that may be a prompt, a reply or a tool's result


def last_at(path, size, tail=None):
    """last_turn()'s time alone."""
    return last_turn(path, size, tail)[0]


def last_turn(path, size, tail=None):
    """(epoch seconds, the line) of the transcript's last real activity: the newest top-level `user` or `assistant` line with a
    `timestamp` (a prompt, a reply, a tool's result), or (None, None) when there is none in the last AT_LOOK bytes.
    Never the file's time: Claude Code appends lines to an open session's transcript with no turn at all (the
    metadata block `last-prompt` .. `atis-latch`, `bridge-session`, `data-flow-records`, `away_summary`), which
    moved idle sessions to the top of the list with a fresh age. `tail`: the file's last bytes already read."""
    end, carry = size, b""
    with open(path, "rb") as f:
        while end > 0 and size - end < AT_LOOK:
            start = max(0, end - 262144)
            if tail is not None and end == size and len(tail) >= size - start:
                buf = tail[len(tail) - (end - start):]
            else:
                f.seek(start)
                buf = f.read(end - start)
            lines = (buf + carry).split(b"\n")
            carry = lines.pop(0) if start else b""  # a line cut at the block's start is finished by the next block
            for line in reversed(lines):
                if not TURN_LINE.search(line):
                    continue
                try:
                    o = json.loads(line)
                    if o.get("type") in ("user", "assistant") and o.get("timestamp"):
                        return datetime.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).timestamp(), o
                except (ValueError, TypeError, AttributeError):
                    continue
            end = start
    return None, None


USAGE_LINE = re.compile(rb'"type":"assistant"')
COMPACT_LINE = re.compile(rb'"type":"system"[^\n]*"subtype":"compact_boundary"|"subtype":"compact_boundary"[^\n]*"type":"system"')


def cache_of(path, size, tail=None):
    """The session's prompt cache as its last replies left it: {"ttl": seconds or None, "tokens": int or None}.
    "tokens" is the newest Claude reply's whole context (input + cache read + cache written), what a prompt after
    the cache expired pays to write again; "ttl" is the cache's lifetime, read from the newest Claude reply that
    wrote any (usage.cache_creation: ephemeral_1h_input_tokens 3600, ephemeral_5m_input_tokens 300); "model" is the
    newest Claude reply's model (a keep-alive must ask the same one, or it reads another cache); "used" is that
    reply's time (epoch s), when the cache was last read or written: a local command (/model, a "!" shell line)
    writes user lines that move the session's `at` but send nothing, so the cache's age counts from here (trials.md,
    2026-12-27, keep-alives that missed). None when the
    last CACHE_LOOK bytes hold no Claude reply (a GLM session, a new one), so its card never warns. None too, with
    "compacted" True, when a compaction came after the newest Claude reply (Claude Code's own idle compaction 55 min
    into an idle stretch, or /compact): the conversation is now its summary, which no request has cached yet, so
    there is no cache to warn about or keep alive, and the last reply's figures are the old conversation's."""
    out = {"ttl": None, "tokens": None, "model": None, "used": None}
    end, carry = size, b""
    with open(path, "rb") as f:
        while end > 0 and size - end < CACHE_LOOK:
            start = max(0, end - 262144)
            if tail is not None and end == size and len(tail) >= size - start:
                buf = tail[len(tail) - (end - start):]
            else:
                f.seek(start)
                buf = f.read(end - start)
            lines = (buf + carry).split(b"\n")
            carry = lines.pop(0) if start else b""
            for line in reversed(lines):
                if out["tokens"] is None and b'"compact_boundary"' in line and COMPACT_LINE.search(line):
                    try:
                        o = json.loads(line)
                        if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
                            return dict(out, compacted=True)
                    except ValueError:
                        pass
                if not USAGE_LINE.search(line) or b'"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                    m = o.get("message") or {}
                    if o.get("type") != "assistant" or o.get("isSidechain") or not str(m.get("model", "")).startswith("claude"):
                        continue
                    u = m.get("usage") or {}
                    if out["tokens"] is None:
                        out["model"] = m.get("model")
                        try:
                            out["used"] = datetime.datetime.fromisoformat(
                                o["timestamp"].replace("Z", "+00:00")).timestamp()
                        except (KeyError, ValueError, AttributeError):
                            pass
                        out["tokens"] = sum(int(u.get(k) or 0) for k in (
                            "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                    c = u.get("cache_creation") or {}
                    if c.get("ephemeral_1h_input_tokens"):
                        out["ttl"] = 3600
                    elif c.get("ephemeral_5m_input_tokens"):
                        out["ttl"] = 300
                    if out["ttl"]:
                        return out
                except (ValueError, TypeError, AttributeError):
                    continue
            end = start
    return out


def stretch_rec(s, rec):
    """The keep-alive record of the session's current idle stretch, or None: a record kept for an older `at` (a prompt
    or a reply came since) no longer counts."""
    return rec if rec and s.get("at") and rec.get("stretch") == s["at"] else None


def cache_base(s, rec=None):
    """When the session's prompt cache was last used: its newest Claude reply (cache_of()'s "used"; the session's
    `at` when that is unknown), or the last keep-alive that read the whole cache in the same idle stretch, whichever
    is later. Not `at` itself: a local command such as /model moves `at` without a request, and a keep-alive
    counted from it reached a cache that had expired hours before (trials.md, 2026-12-27)."""
    r = stretch_rec(s, rec)
    used = (s.get("cache") or {}).get("used") or s.get("at")
    if used and s.get("at"):
        used = min(used, s["at"])
    return max(used, r["refreshed"]) if r and r.get("refreshed") else used


def idle_compaction_on(cwd=None, _memo={}):
    """Whether Claude Code compacts this folder's idle sessions itself: "idleCompaction" from the folder's
    .claude/settings.local.json, then its .claude/settings.json, then ~/.claude/settings.json, the first that sets
    it; on unless set to false (Claude Code's default). Each file is read again only when it changes."""
    files = ([os.path.join(cwd, ".claude", n) for n in ("settings.local.json", "settings.json")] if cwd else []) + [
        os.path.join(CLAUDE, "settings.json")]
    for path in files:
        try:
            key = (path, os.path.getmtime(path))
        except OSError:
            continue
        if key not in _memo:
            try:
                with open(path, encoding="utf-8") as f:
                    v = json.load(f)
                _memo[key] = v.get("idleCompaction") if isinstance(v, dict) else None
            except (OSError, ValueError):
                _memo[key] = None
        if _memo[key] is not None:
            return _memo[key] is not False
    return True


def keepalive_fits(s, rec=None, away=False):
    """Whether the session may still get a keep-alive in this idle stretch, the clock aside: its terminal open and
    its turn over (`idle`, or `shell`: a command it started still runs in the background; not working, not waiting
    for an approval or a question), not on GLM or Codex (`away`), not inside WSL, not a headless run, a known cache
    longer than CACHE_LEAD[0] (a 5-minute cache never; none after a compaction, see cache_of()), a context over
    KEEPALIVE_MIN_TOKENS and, while Claude Code's idle compaction is on, under KEEPALIVE_COMPACT_AT (it compacts a
    larger one itself before the cache expires, so the keep-alive would be wasted), fewer than keepalive_max() sent
    and none failed, and not KEEPALIVE_MISSES misses in a row in this same Claude Code process (missed_for_good())."""
    return keepalive_why(s, rec, away, True, True) is None


def missed_for_good(s, rec):
    """Whether keep-alives stopped for this session until its Claude Code process changes: KEEPALIVE_MISSES misses
    in a row in the process it runs in now (`missed_pid`, `misses`; a refresh clears them, a restart leaves them
    behind). One miss ends only its idle stretch: the next prompt may bring another try."""
    r = rec or {}
    return bool(r.get("missed_pid") and r["missed_pid"] == s.get("pid") and
                (r.get("misses") or 1) >= KEEPALIVE_MISSES)


def keepalive_max():
    """The most keep-alives per idle stretch ("keepalive_max", Settings: Most Keep-Alives per Idle Session): a whole
    number in KEEPALIVE_MOST, else KEEPALIVE_MAX. Read at every pass and push, so a change counts at once."""
    v, (least, most) = local("keepalive_max"), KEEPALIVE_MOST
    return v if isinstance(v, int) and not isinstance(v, bool) and least <= v <= most else KEEPALIVE_MAX


def times_most(n):
    """"3 times at most", "once at most": the most keep-alives in words."""
    return ("once" if n == 1 else "%d times" % n) + " at most"


def keep_hours(n):
    """About how much longer n keep-alives keep a 1 h cache: each comes 10 min before it expires, so 50 min each."""
    m = n * 50
    return "%d min" % m if m < 60 else ("%d h" % (m // 60)) + (" %d min" % (m % 60) if m % 60 else "")


def keepalive_why(s, rec=None, away=False, on=True, code=False):
    """Why the session gets no keep-alive in this idle stretch, the clock aside, as the one sentence the cache mark's
    tooltip adds (what happened, and what the user can change when there is something); None when it may still get
    one (keepalive_fits() is this being None). `code`: a short key instead of the sentence (the tests and
    keepalive_fits()). Checked in the order a user can act on least to most."""
    c, raw = s.get("cache") or {}, rec or {}
    r = stretch_rec(s, rec) or {}
    tokens, most = c.get("tokens") or 0, keepalive_max()
    why = None
    if s.get("distro"):
        why = ("wsl", "Field Agents cannot keep its cache alive: it runs in Claude Code inside WSL, which Field Agents "
                      "does not reach.")
    elif s.get("headless"):
        why = ("headless", "Field Agents does not keep its cache alive: it is a run with no window (headless).")
    elif away:
        why = ("away", "Field Agents does not keep its cache alive while it works on GLM or Codex.")
    elif (c.get("ttl") or 0) <= CACHE_LEAD[0]:
        why = ("short", "Field Agents does not keep its cache alive: it lasts only 5 minutes, too short to keep.")
    elif tokens <= KEEPALIVE_MIN_TOKENS:
        why = ("small", "Field Agents does not keep its cache alive: under 100k tokens, letting it expire costs "
                        "little.")
    elif not on:
        why = ("off", "Field Agents does not keep its cache alive: Keep Idle Sessions' Cache Alive is off. You can "
                      "turn it on in Settings.")
    elif s.get("waiting") or s.get("status") == "waiting":
        why = ("waiting", "Field Agents does not keep its cache alive while it waits for your answer.")
    elif s.get("status") == "busy":
        why = ("busy", "Field Agents does not keep its cache alive while it is working.")
    elif not s.get("status"):
        why = ("closed", "Field Agents keeps the cache alive only while the session's terminal is open.")
    elif s.get("status") not in ("idle", "shell"):  # "shell": the turn is over, a command it started still runs
        # in the background; kept alive like an idle one (approved 2026-12-27)
        why = ("other", "Field Agents does not keep its cache alive: Claude Code does not report this session as "
                        "idle.")
    elif missed_for_good(s, raw):
        why = ("missed", "Keep-alives did not reach this session's cache %d times in a row, so Field Agents sends no "
                         "more until you close this session and open it again." % KEEPALIVE_MISSES)
    elif r.get("failed"):
        why = ("failed", "The last keep-alive did not refresh its cache, so Field Agents sends no more until your "
                         "next prompt.")
    elif r.get("sent", 0) >= most:
        why = ("most", "Field Agents already sent the most keep-alives since your last prompt (%d). Your next prompt "
                       "starts the count again. You can change the most in Settings." % most)
    elif tokens >= KEEPALIVE_COMPACT_AT and idle_compaction_on(s.get("cwd")):
        why = ("compact", "Field Agents does not keep its cache alive: over 200k tokens, Claude Code “compacts” an "
                          "idle session itself about 55 minutes after its last reply. To keep the cache instead, turn "
                          "off “idleCompaction” in Claude Code's settings.")
    return None if not why else why[0] if code else why[1]


def keepalive_due(s, rec, now, on, away=False):
    """A keep-alive goes now: on, the session fits, and its cache has KEEPALIVE_LEAD or less left (not yet expired:
    after that a keep-alive would write the whole context, as the next prompt would)."""
    if not on or not keepalive_fits(s, rec, away):
        return False
    ttl, idle = s["cache"]["ttl"], now - cache_base(s, rec)
    return ttl - KEEPALIVE_LEAD <= idle < ttl


def cache_stage(s, now, rec=None, pending=False):
    """Where an open session stands against its prompt cache: 0 nothing to say, 1 the cache expires within
    CACHE_LEAD[0], 2 within CACHE_LEAD[1], 3 it has expired (the next prompt writes the whole context again).
    Counted from when the cache was last used (cache_base(): the session's last real activity, or a keep-alive
    since), only while its terminal is open and it is not working (a session waiting for an answer counts: its
    cache expires too). `pending`: a keep-alive is still to come in this stretch (keepalive_fits()); it is due
    before stage 2, so stage 1 is neither shown nor sounded."""
    if not s.get("status") or (s["status"] == "busy" and not s.get("waiting")):
        return 0
    ttl = (s.get("cache") or {}).get("ttl")
    if not ttl or ttl <= CACHE_LEAD[0] or not s.get("at"):
        return 0
    idle = now - cache_base(s, rec)
    stage = 3 if idle >= ttl else 2 if idle >= ttl - CACHE_LEAD[1] else 1 if idle >= ttl - CACHE_LEAD[0] else 0
    return 0 if pending and stage == 1 else stage


def cache_view(s, now, rec=None, keep=False, warn=True, away=False):
    """What the card's cache mark shows: None, or {"stage" (cache_stage()), "ends" (epoch ms the cache expires),
    "tokens", "kept", "why"}. "kept" is this idle stretch's keep-alives ({"n" sent, "of" keepalive_max(), "last"
    epoch ms of the last one, "ok" whether it refreshed the cache, "left"}); a card whose cache a keep-alive refreshed
    shows a still mark of its own at stage 0. "why": keepalive_why()'s sentence, None when one may still come. `keep`: the keep-alive setting; `warn`: the cache warning's (off: no stage is
    shown, only what keep-alives did). The page counts the minutes left itself, so the state pushed changes only
    when the stage or the keep-alives do."""
    r = stretch_rec(s, rec)
    why = keepalive_why(s, rec, away, keep)
    stage = cache_stage(s, now, rec, keep and why is None) if warn else 0
    kept, most = None, keepalive_max()
    if r and r.get("sent") and s.get("status"):
        kept = {"n": r["sent"], "of": most, "last": int(r["last"] * 1000), "ok": not r.get("failed"),
                "left": 0 if r.get("failed") else max(0, most - r["sent"]), "missed": missed_for_good(s, r)}
    c = s.get("cache") or {}
    if (not stage and not (kept and kept["ok"])) or not c.get("ttl"):
        return None
    # a failed keep-alive of this stretch is said by the kept words already (the page's keptSaid())
    return {"stage": stage, "ends": int((cache_base(s, rec) + c["ttl"]) * 1000), "tokens": c.get("tokens"),
            "kept": kept, "why": None if kept and not kept["ok"] else why}


def cache_rings(rung, sessions, now, on, recs=None, keep=False, away=(), again=False):
    """check_cache()'s rule, kept apart for the tests: (the stage to sound now, 0 for none; the new record).
    `rung` maps a session id to (when its cache was last used, cache_base(); the highest stage already sounded or
    seen since); a keep-alive moves that time as a prompt does, so a later warning sounds again. The record is kept
    while the mark is away, so one that goes and comes back for the same idle stretch is silent. One sound per
    stretch; `again`: a second one at stage 2. `recs`: the keep-alive records by session id, `keep` the keep-alive
    setting, `away` the ids on GLM or Codex."""
    out, loud, recs = dict(rung), 0, recs or {}
    for s in sessions if on else ():
        rec = recs.get(s["id"])
        stage = cache_stage(s, now, rec, keep and keepalive_fits(s, rec, s["id"] in away))
        if not stage:
            continue
        base = cache_base(s, rec)
        at, before = rung.get(s["id"], (None, 0))
        before = before if at == base else 0  # a newer base: a prompt, a reply or a keep-alive started a new stretch
        if stage < 3 and stage > before and (again or not before):
            loud = max(loud, stage)
        out[s["id"]] = (base, max(stage, before))
    return loud, out


def turn_over(pid):
    """Whether the Claude Code process `pid` has its turn over right now, read from its session file again just
    before a keep-alive starts: True for `idle` or `shell` with no question waiting, else the status it has (None
    when the file is gone or unreadable)."""
    try:
        with open(os.path.join(CLAUDE, "sessions", "%s.json" % pid), encoding="utf-8") as f:
            o = json.load(f)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(o, dict):
        return None
    st = o.get("status") or "idle"  # as running() reads it
    return True if st in ("idle", "shell") and not o.get("waitingFor") else (
        "waiting for an answer" if o.get("waitingFor") else st)


def keepalive_on():
    """The keep-alive: "keepalive" in claude-plus.local.json, off unless set to true."""
    return local("keepalive") is True


def chrome_default(_memo={}):
    """Claude in Chrome's default for an interactive session: "claudeInChromeDefaultEnabled" in ~/.claude.json, off
    unless true; read again only when the file changes."""
    try:
        key = (CLAUDE_JSON, os.path.getmtime(CLAUDE_JSON))
    except OSError:
        return False
    if key not in _memo:
        try:
            with open(CLAUDE_JSON, encoding="utf-8") as f:
                v = json.load(f)
            _memo.clear()
            _memo[key] = isinstance(v, dict) and v.get("claudeInChromeDefaultEnabled") is True
        except (OSError, ValueError):
            return False
    return _memo[key]


def chrome_on(cmd):
    """Whether a Claude Code process started with this command line has Claude in Chrome on: --chrome or --no-chrome
    on it, otherwise chrome_default()."""
    words = cmd.split()
    if "--no-chrome" in words:
        return False
    return "--chrome" in words or chrome_default()


def keepalive_argv(exe, sid, fork, model=None, chrome=False):
    """The keep-alive's command: a headless resume of the session, forked under a new id chosen here (so the other
    features can leave it out before it starts), nothing saved to disk (no transcript; the original is untouched),
    every hook off (prompt hooks, Stop hooks and the context guard never see it), on the session's own model.
    Claude Code sends the session's recorded system prompt and its messages as they are, so the request reads the
    interactive session's cache and so refreshes it (measured: trials.md, 2026-11-26).
    No tool can run, whatever the model replies: an ask rule on every tool ("*", which wins over the user's allow
    rules) in dontAsk mode refuses each call before it runs, and --max-turns 1 ends the run after one refused round.
    The tool list stays as it is, so the prefix and the cache do too (measured: trials.md, 2026-11-27).
    stream-json (with --verbose, which it needs) carries each reply whole, with the API's own reason for a cache
    miss (message.diagnostics.cache_miss_reason) that the plain json result leaves out (trials.md, 2026-11-29).
    `chrome`: the session has Claude in Chrome on (chrome_on()), so the fork gets --chrome. A -p run has it off by
    default, and then drops the Chrome tools the session had loaded before a compaction from the tool list; with
    none of them left the request reads only up to the system prompt ("tools_changed", trials.md, 2026-11-29)."""
    return ([exe, "-p", "--resume", sid, "--fork-session", "--session-id", fork, "--no-session-persistence",
             "--output-format", "stream-json", "--verbose", "--permission-mode", "dontAsk", "--max-turns", "1",
             "--settings", json.dumps({"disableAllHooks": True, "permissions": {"ask": ["*"]}})]
            + (["--model", model] if model else []) + (["--chrome"] if chrome else []) + [KEEPALIVE_TEXT])


def keepalive_env():
    """The fork's environment: clean_env() with Claude Code's auto-compaction off (DISABLE_AUTO_COMPACT). A session
    near its auto-compact size (about 367k on the maintainer's models) stays under it, but the fork adds its own
    turn (the keep-alive and whatever Claude Code attaches to a new turn, up to 15k seen), went over, compacted
    first (40 to 100 s) and sent the summary, which reads only the system prompt ("system_changed"): 6 of the 17
    misses from 2026-12-16 to 2026-12-27 (trials.md, 2026-12-27). A keep-alive only has to read the cache."""
    return dict(clean_env(), DISABLE_AUTO_COMPACT="1")


def k_tokens(n):
    return "%.1fM" % (n / 1e6) if n >= 1e6 else "%dk" % max(1, round(n / 1000)) if n else "0"


def keepalive_outcome(code, out, err, tokens):
    """What a keep-alive's run did: (refreshed, why it failed or None, its figures). The cache read is what counts:
    refreshed when its first request read at least half the context from the cache (otherwise it wrote a new cache,
    at the price of a miss), however the run ended after it. A tool the model asked for is refused before it runs
    (keepalive_argv()), and --max-turns 1 then ends the run as error_max_turns: still refreshed, the refusal noted
    (`refused`), since the read is what keeps the cache. Without a first request's figures (a json result alone) the
    result's usage stands in. A run that ended badly with no request answered (an API error's stand-in reply has no
    tokens at all) failed, which is not a miss. `out` is stream-json (one object a line: the replies, then the
    "result" object) or a single json result; a miss names the API's own reason when a reply carries one
    (diagnostics.cache_miss_reason: its type, e.g. tools_changed or system_changed, and the tokens it could not
    read), and says when the fork compacted the conversation before it asked (a compact_boundary line)."""
    res, why_api, first, compacted = None, None, None, False
    for line in (out or "").splitlines() or [""]:
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        if o.get("type") == "assistant":
            m = o.get("message") or {}
            u = m.get("usage")
            if first is None and isinstance(u, dict) and any(u.get(k) for k in (
                    "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")):
                first = u  # a request the API answered (an error's stand-in reply carries no tokens)
            d = (m.get("diagnostics") or {}).get("cache_miss_reason") or {}
            if d.get("type") and why_api is None:
                why_api = d["type"] + (", %s not read" % k_tokens(d["cache_missed_input_tokens"])
                                       if d.get("cache_missed_input_tokens") else "")
        elif o.get("type") == "system" and o.get("subtype") == "compact_boundary":
            compacted = True
        elif "usage" in o and o.get("type") in ("result", None):
            res = o
    if res is None:
        try:
            res = json.loads(out or "")
            if not isinstance(res, dict):
                raise ValueError
        except ValueError:
            tail = " ".join((err or out or "").split())[-160:]
            return False, "no answer (exit %s)%s" % (code, ": " + tail if tail else ""), {}
    u = first or res.get("usage") or {}
    refused = [d.get("tool_name") for d in res.get("permission_denials") or [] if isinstance(d, dict)]
    nums = {"read": int(u.get("cache_read_input_tokens") or 0), "wrote": int(u.get("cache_creation_input_tokens") or 0),
            "input": int(u.get("input_tokens") or 0), "reply": " ".join(str(res.get("result") or "").split())[:40],
            "turns": res.get("num_turns"), "api": why_api, "refused": [t for t in refused if t],
            "compacted": compacted}
    bad = code != 0 or res.get("is_error")
    if tokens and nums["read"] >= tokens / 2:
        return True, None, nums  # the cache was read: whatever came after it (a refused tool, the cap) is no matter
    if bad and (first is None or not tokens):
        return False, "failed (exit %s): %s" % (code, nums["reply"] or " ".join((err or "").split())[-160:]), nums
    if tokens:
        api = ", ".join(x for x in ("API: %s" % why_api if why_api else "", "compacted first" if compacted else "") if x)
        return False, "missed the cache: read %s of %s%s" % (k_tokens(nums["read"]), k_tokens(tokens),
                                                             " (%s)" % api if api else ""), nums
    if (res.get("num_turns") or 1) > 1:
        return False, "did more than reply (%s turns)" % res.get("num_turns"), nums
    return True, None, nums


def keepalive_forks():
    """The keep-alive forks running now, by session id, from KEEPALIVE_FILE (drive-pause.py reads the same list)."""
    try:
        with open(KEEPALIVE_FILE, encoding="utf-8") as f:
            v = json.load(f).get("forks") or {}
        return set(v) if isinstance(v, dict) else set()
    except (OSError, ValueError, AttributeError):
        return set()


def keepalive_load():
    """The keep-alive records by session id from KEEPALIVE_FILE ({} when missing or unreadable), so a restart of the
    panel neither forgets how many were sent nor sends them again. A miss recorded under an older fork command
    (`missed_by` not KEEPALIVE_FORK) no longer stops keep-alives for its session."""
    try:
        with open(KEEPALIVE_FILE, encoding="utf-8") as f:
            v = json.load(f).get("sessions")
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(v, dict):
        return {}
    for r in v.values():
        if isinstance(r, dict) and r.get("missed_pid") and r.get("missed_by") != KEEPALIVE_FORK:
            r.pop("missed_pid")
    return v


def keepalive_save(recs, forks):
    """Writes the records (those of the last two days) and the forks running now; returns the records kept."""
    now = time.time()
    recs = {k: r for k, r in recs.items() if isinstance(r, dict) and now - (r.get("last") or 0) < 2 * 86400}
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = KEEPALIVE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"sessions": recs, "forks": forks}, f)
        for _ in range(5):  # a reader (drive-pause.py) holding the file makes the swap fail for a moment
            try:
                os.replace(tmp, KEEPALIVE_FILE)
                break
            except PermissionError:
                time.sleep(0.05)
    except OSError:
        pass
    return recs


def keepalive_log(*a):
    append_log(KEEPALIVE_LOG, *a)


def cache_warning_on():
    """The card's cache warning and its sounds: "cache_warning" in claude-plus.local.json, on unless set to false."""
    return local("cache_warning") is not False


def parse(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(262144)
        f.seek(max(0, size - 1048576))
        tail = f.read()
    info = {"cwds": [], "title": None, "first": None, "entry": None}
    for line in head.split(b"\n"):
        if b'"cwd"' not in line and b'"type":"user"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        info["entry"] = info["entry"] or o.get("entrypoint")  # "sdk-cli" for a headless `claude -p` run
        if o.get("cwd") and o["cwd"] not in info["cwds"]:
            info["cwds"].append(o["cwd"])
        if not info["first"] and o.get("type") == "user" and not o.get("isMeta") and not o.get("isSidechain"):
            t = " ".join((prompt_words(text_of(o.get("message"))) or "").split())
            if t and not t.startswith("This session is being continued"):
                info["first"] = t[:160]
    for m in re.finditer(rb'"cwd":"((?:[^"\\]|\\.)*)"', tail):
        try:
            c = json.loads(b'"' + m.group(1) + b'"')
        except ValueError:
            continue
        if c not in info["cwds"]:
            info["cwds"].append(c)
    custom = ai = None
    for line in reversed(tail.split(b"\n")):
        if custom is None and b'"custom-title"' in line:
            try:
                custom = json.loads(line).get("customTitle")
            except ValueError:
                pass
        elif ai is None and b'"ai-title"' in line:
            try:
                ai = json.loads(line).get("aiTitle")
            except ValueError:
                pass
        if custom:
            break
    info["title"] = custom or ai
    at, last = last_turn(path, size, tail)
    info["at"], info["signin"] = at, signin_stop(last, at)  # signin: the turn stopped on an ended sign-in, at then
    info["cache"] = cache_of(path, size, tail)
    info["next"] = continued_in(tail)
    return info


def continued_in(tail):
    """The session that carries this transcript on, from Claude Code's own "continued-in" line (written when a session
    goes on in a background one); None without it, or once a prompt or a reply follows it (resumed here again)."""
    at = tail.rfind(b'{"type":"continued-in"')
    if at < 0:
        return None
    rest = tail[at:]
    if b'"type":"user"' in rest or b'"type":"assistant"' in rest:
        return None
    try:
        return json.loads(rest.split(b"\n", 1)[0]).get("continuedInSessionId")
    except (ValueError, AttributeError):
        return None


def slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


CWD = re.compile(rb'"cwd":"((?:[^"\\]|\\.)*)"')


def find_home(path, folder, size):
    """The newest `cwd` whose slug is `folder`, searched back from the transcript's end up to HOME_LOOK bytes in
    4 MB blocks (overlapping by 4 KB, so a value cut at a block's edge is whole in the next), or None.
    parse() reads only the first 256 KB and the last MB: a long session that moved, or one resumed from another
    folder, can name its own folder only in between, and then lost its card to the "folder deleted" section."""
    end = size
    with open(path, "rb") as f:
        while end > 0 and size - end < HOME_LOOK:
            start = max(0, end - 4194304)
            f.seek(start)
            found = None
            for m in CWD.finditer(f.read(end - start)):
                try:
                    c = json.loads(b'"' + m.group(1) + b'"')
                except ValueError:
                    continue
                if slug(c) == folder:
                    found = c
            if found:
                return found
            end = start + 4096 if start else 0
    return None


def home_of(folder, cwds, home=None):
    """The folder a session must be resumed from: the one its transcript is filed under.
    A session that moved lists several folders; Claude Code files it under where it started. `home`: the one
    find_home() found further in, when none of `cwds` is it."""
    for c in cwds:
        if slug(c) == folder:
            return c
    return home or (cwds[0] if cwds else None)


def load_cache():
    try:
        return json.load(open(CACHE_FILE, encoding="utf-8"))
    except Exception:
        return {}


def save_cache(cache):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        json.dump(cache, open(tmp, "w", encoding="utf-8"))
        os.replace(tmp, CACHE_FILE)
    except Exception:
        pass


def alive(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wt.DWORD()
    ok = kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    kernel32.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


_voice_seen = {"key": None, "ids": frozenset(), "pids": {}}


def voice_record(path=None):
    """(ids, {pid: when started}) of the hidden Claude Codes that dictate, as agent-voice-host.py recorded them when
    it started them (VOICE_RECORD); read again only when the file changed. No folder, name or version is looked at."""
    path = path or VOICE_RECORD
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        return frozenset(), {}
    if key != _voice_seen["key"]:
        try:
            got = json.load(open(path, encoding="utf-8"))
            ses = [x for x in (got.get("sessions") or []) if isinstance(x, dict) and isinstance(x.get("id"), str)]
        except Exception:
            ses = []
        _voice_seen.update(key=key, ids=frozenset(x["id"] for x in ses),
                           pids={int(x["pid"]): float(x.get("at") or 0) for x in ses if isinstance(x.get("pid"), int)})
    return _voice_seen["ids"], _voice_seen["pids"]


def is_voice(o, record=None):
    """A session file (~/.claude/sessions/<pid>.json) of a hidden Claude Code that dictates: its session id is one
    agent-voice-host.py recorded, or its process is one it started (started within VOICE_PID_S of that record, so a
    later process given the same number is not taken for it)."""
    ids, pids = record or voice_record()
    if o.get("sessionId") in ids:
        return True
    at, started = pids.get(o.get("pid")), o.get("startedAt")
    return at is not None and isinstance(started, (int, float)) and abs(started / 1000.0 - at) < VOICE_PID_S


VOICE_PID_S = 120      # seconds: a recorded voice host process and the session file it wrote start this close


# Throwaway folders claude-plus's own tests and trials make under %TEMP% start with TEST_PREFIX (tempfile.mkdtemp's
# prefix); OLD_TEST_PREFIXES are the names older tools and trials used. Their sessions are no user's.
TEST_PREFIX = "claude-plus-test-"
OLD_TEST_PREFIXES = ("claude-plus-keepalive-trial-", "cpfa-", "cpf-")


def temp_roots():
    """The temp folder as Windows names it and in its long form (Claude Code writes a session's cwd long)."""
    t = tempfile.gettempdir()
    out = {os.path.normcase(os.path.normpath(t))}
    try:
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetLongPathNameW(t, buf, 1024):
            out.add(os.path.normcase(os.path.normpath(buf.value)))
    except (AttributeError, OSError):
        pass
    return out


TEMP_ROOTS = temp_roots()


def is_test_dir(cwd):
    """A folder in %TEMP%, or in a WSL distro's /tmp (\\\\wsl.localhost\\<distro>\\tmp\\..., or /tmp/... inside one),
    whose first part starts with TEST_PREFIX (or an older test name): a session there was started by claude-plus's
    own tests, so it is never listed, never a tab, never alerted, never kept alive."""
    try:
        p = os.path.normcase(os.path.normpath(cwd)) if cwd else ""
    except (TypeError, ValueError):
        return False
    for root in TEMP_ROOTS:
        if p.startswith(root + os.sep):
            return p[len(root) + 1:].split(os.sep)[0].startswith((TEST_PREFIX,) + OLD_TEST_PREFIXES)
    linux = wsl_folder(cwd)[1] if isinstance(cwd, str) else ""
    parts = linux.split("/") if isinstance(linux, str) and linux.startswith("/tmp/") else []
    return len(parts) > 2 and parts[2].startswith(TEST_PREFIX)


_json_read = {}  # path -> ((its time, its size), what it held): json_of()


def json_of(path, stamp=None):
    """A small JSON file's content, parsed again only when its time or size changed (stamp: the two from a scandir
    entry, else one stat): the live pass read every open session's files at each pass (2026-12-28, the panel's CPU).
    None when it cannot be read. A list or dict is the kept one: read it, never change it."""
    try:
        if stamp is None:
            st = os.stat(path)
            stamp = (st.st_mtime_ns, st.st_size)
        got = _json_read.get(path)
        if got and got[0] == stamp:
            return got[1]
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
    except (OSError, ValueError):
        _json_read.pop(path, None)
        return None
    _json_read[path] = (stamp, v)
    return v


def running():
    out = {}
    folder = os.path.join(CLAUDE, "sessions")
    try:
        with os.scandir(folder) as it:
            entries = [(e.path, e.stat()) for e in it if e.name.endswith(".json")]
    except OSError:
        return out
    for path, st in entries:
        o = json_of(path, (st.st_mtime_ns, st.st_size))
        if not isinstance(o, dict):
            continue
        if o.get("sessionId") and o.get("pid") and alive(o["pid"]) and not is_voice(o) and not is_test_dir(o.get("cwd"))                 and o["sessionId"] not in KEEPING:  # a keep-alive's fork is no session of the user's
            # waitingFor is set while a prompt in the session (a permission question, a dialog) waits
            # for an answer; the status then says "busy" (older versions) or "waiting" (2.1.319)
            # "name" only when the user gave it (/rename, the card): Claude Code 2.1.337 also gives every session a
            # name of its own at each start ("<folder>-<2 hex>", nameSource "derived", new at every resume) that no
            # terminal title or prompt shows, so it would put a name on the card the tab never has (trials.md
            # 2026-12-05); without one the card keeps the transcript's title, which is what the tab shows
            name = o.get("name") if o.get("nameSource") != "derived" else None
            out[o["sessionId"]] = {"status": o.get("status") or "idle", "name": name, "pid": o["pid"],
                                   "waiting": o.get("waitingFor") or (o.get("status") == "waiting" or None),
                                   "cwd": o.get("cwd"), "started": o.get("startedAt"),
                                   # stamped at each status change, so while busy it is when the turn began
                                   "since": o.get("statusUpdatedAt")}
    return out


def read_ctx(sid):
    """Context used by a session, in percent, as its status line last recorded it; None if unknown."""
    try:
        v = json_of(os.path.join(CTX_DIR, sid + ".json")).get("used_percentage")
        return None if v is None else float(v)
    except (ValueError, AttributeError, TypeError):
        return None


def read_limits():
    try:
        with open(LIMITS_FILE) as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def five_hour_window(lim):
    """Whether the limit data Claude Code last sent (read_limits()) carries a five-hour window; the panel's 5h row
    and the tray tooltip's 5h figure follow it, the one rule for both. No only when the data holds another window
    (seven_day) and no five_hour key: the API reports no 5-hour window for the account (a verified Ultra account has
    none; an unverified one has a temporary one). Yes when five_hour is there, even past its reset, and when the data
    cannot tell (rate_limits.json missing, unreadable or holding no window), so the row is kept. The plan's name is
    not read: it does not say whether the window applies."""
    return "five_hour" in lim or "seven_day" not in lim


def claude_status():
    """Anthropic's status from status.claude.com, or None when it could not be read (shown as unknown, never as fine).
    A plain GET with a generic user agent: nothing about this PC or its user goes with it."""
    try:
        req = urllib.request.Request(STATUS_API, headers={"User-Agent": "claude-plus-fa", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.load(r)
        st = d["status"]
        names = [i["name"] for i in d.get("incidents") or [] if i.get("name")]
        return {"level": str(st["indicator"]), "text": str(st["description"]), "incidents": names}
    except Exception:
        return None


def where_of(s):
    """The session's folder as a full path, written the Windows way, without a trailing separator
    (a drive root keeps its own). The cards' tooltips, the alert and the strip all show this form."""
    cwd = s["cwd"] or ""
    if s["distro"] and cwd.startswith("/"):
        cwd = "\\\\wsl.localhost\\%s%s" % (s["distro"], cwd.replace("/", "\\"))
    elif cwd.startswith("//"):
        cwd = cwd.replace("/", "\\")
    bare = cwd.rstrip("\\/")
    return (bare if bare and not bare.endswith(":") else cwd) or s["folder"]


def scan(cache, given=None):
    """Every session's transcript, as cards. given: {session id: the numbered title "+" gave it} (save_given()), its
    title while the transcript holds no name, title or prompt, where the folder's plain name would otherwise show."""
    roots = [(os.path.join(CLAUDE, "projects"), None)] + wsl_roots()
    live = running()
    voice = voice_record()[0]  # the hidden Claude Code that dictates: a transcript of it is no card either
    sessions, seen = [], set()
    for root, distro in roots:
        try:
            folders = os.listdir(root)
        except OSError:
            continue
        for folder in folders:
            fdir = os.path.join(root, folder)
            try:
                files = [f for f in os.listdir(fdir) if SESSION_FILE.match(f)]
            except OSError:
                continue
            for f in files:
                path = os.path.join(fdir, f)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                key = "%s|%s" % (st.st_mtime, st.st_size)
                hit = cache.get(path)
                if not hit or hit.get("key") != key or "at" not in hit or "used" not in (hit.get("cache") or {}) \
                        or "next" not in hit:  # "used": cache_of() before 2026-12-27 had no such figure
                    old = hit or {}
                    try:
                        hit = dict(parse(path), key=key)
                    except Exception:
                        continue
                    for k in ("home", "looked"):  # a transcript only grows: the folder found in it stays its folder
                        if k in old:
                            hit[k] = old[k]
                    if not hit.get("at"):  # no prompt or reply in it: the file's time when first seen stays its
                        # time, since closing the session (Claude Code's metadata block) is no activity
                        hit["at"] = old.get("at") or st.st_mtime
                    cache[path] = hit
                if not hit.get("looked") and not any(slug(c) == folder for c in hit.get("cwds") or []):
                    try:  # once per file, so a huge transcript is never read deeper again
                        hit["home"] = find_home(path, folder, st.st_size)
                    except OSError:
                        hit["home"] = None
                    hit["looked"] = True
                seen.add(path)
                sid = f[:-6]
                if sid in voice:
                    continue
                run = live.get(sid)
                cwd = home_of(folder, hit.get("cwds") or [], hit.get("home"))
                if is_test_dir(cwd):
                    continue  # a session claude-plus's own tests started: no card anywhere
                title = (run or {}).get("name") or hit.get("title") or hit.get("first") or (given or {}).get(sid) \
                    or os.path.basename(cwd or folder)
                sessions.append({"id": sid, "cwd": cwd, "distro": distro, "title": title, "path": path,
                                 "folder": os.path.basename((cwd or "").rstrip("\\/")) or folder,
                                 "at": hit.get("at") or st.st_mtime, "key": key, "status": (run or {}).get("status"),
                                 "waiting": (run or {}).get("waiting"), "since": (run or {}).get("since"),
                                 "pid": (run or {}).get("pid"), "name": (run or {}).get("name"),
                                 "ctx": read_ctx(sid), "headless": hit.get("entry") == "sdk-cli",
                                 "cache": hit.get("cache"), "next": hit.get("next"), "signin": hit.get("signin")})
    for gone in [p for p in cache if p not in seen]:
        del cache[gone]
    sessions.sort(key=lambda s: s["at"], reverse=True)  # last real activity, newest first (last_at())
    return sessions


# ---------- opening a session ----------
def registry_env_names():
    import winreg
    names = set()
    for hive, path in ((winreg.HKEY_CURRENT_USER, "Environment"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(hive, path) as k:
                i = 0
                while True:
                    try:
                        names.add(winreg.EnumValue(k, i)[0].upper())
                    except OSError:
                        break
                    i += 1
        except OSError:
            pass
    return names


def clean_env():
    """The environment without the markers of the Claude session that may have started us.
    A resumed session that inherits CLAUDE_CODE_CHILD_SESSION stops saving its transcript;
    variables the user set in Windows itself are kept."""
    keep = registry_env_names()
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("CLAUDE", "ANTHROPIC")) or k.upper() in keep}


def clean(s):
    return re.sub(r'[&|<>^"%]', "", s)[:60]


FOLDER_CHECK = 2.0  # seconds a folder found there (or not) is trusted by the list's passes; LIVE_EVERY's pace
_folders = {}       # cwd -> (when looked at, whether it was there)


def folder_exists(s, cached=False):
    """Whether the session's folder is there (a WSL one always counts). cached: the list's own passes (state(),
    check_keepalive()), which asked it three times per session at each refresh, some 1,000 directory checks a second
    with 300 sessions (2026-12-28, the panel's CPU); they take an answer up to FOLDER_CHECK old. An action the user
    takes always looks again."""
    if s["distro"]:
        return True
    cwd = s["cwd"]
    if not cwd:
        return False
    now = time.monotonic()
    got = _folders.get(cwd)
    if cached and got and now - got[0] < FOLDER_CHECK:
        return got[1]
    there = os.path.isdir(cwd)
    _folders[cwd] = (now, there)
    return there


# ---------- a folder that is away, not deleted ----------
# A session's folder can be missing only because what holds it is not there now: Google Drive for desktop mounts
# its drive (G: by default) only while it runs; a network or removable drive is unplugged; a cloud app's own folder
# (OneDrive, Dropbox, iCloud Drive, Google Drive's mirrored My Drive) is gone with the app. Such a card stays in the
# main list, flagged with the cause, and opening it says what to start (memory.md § Field Agents: sessions). Only a
# folder whose drive and cloud folder are both there while it is not counts as deleted. Measured 2026-12-04: Drive
# for desktop's G: holds only its own top folders below; OneDrive's folder stays on C: while OneDrive is closed.
GDRIVE_TOP = {"my drive", "shared drives", "other computers", ".shortcut-targets-by-id"}
ONEDRIVE_VARS = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
# the page's "How to avoid this" guide opens on the block for this kind first (agent-panel.html AVOID)
CLOUD_KIND = {"Google Drive": "gdrive", "OneDrive": "onedrive", "Dropbox": "dropbox", "iCloud Drive": "icloud"}
AWAY_KEEP = 15  # s a folder's cause is reused (the full scan's period): the card follows the drive by the next scan
_away = {}


def cloud_app(name):
    """The cloud app whose own folder is called this (Windows' default names), else None."""
    n = name.lower()
    if n in ("my drive", "shared drives"):
        return "Google Drive"
    if n == "onedrive" or n.startswith("onedrive - "):
        return "OneDrive"
    if n == "dropbox" or n.startswith("dropbox ("):
        return "Dropbox"
    if n in ("iclouddrive", "icloud drive"):
        return "iCloud Drive"
    return None


def reg_value(path, name):
    """A string value under HKCU, else HKLM; None when neither has it."""
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, path) as k:
                return str(winreg.QueryValueEx(k, name)[0])
        except OSError:
            pass
    return None


def mapped_letters():
    """The letters Windows keeps as mapped network drives (HKCU\\Network\\<letter>), upper case."""
    import winreg
    out = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Network") as k:
            i = 0
            while True:
                try:
                    out.add(winreg.EnumKey(k, i).upper())
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return out


def drive_mount():
    """The letter an administrator set for Google Drive for desktop (DefaultMountPoint), else None."""
    v = reg_value(r"Software\Google\DriveFS", "DefaultMountPoint") or ""
    return v[:1].upper() if v[:1].isalpha() else None


def away_cause(path, isdir=os.path.isdir, env=None, mapped=None, mount=None):
    """Why a missing folder is away rather than deleted: {"flag": the card's flag, "why": one short sentence (a link
    that could not open), "say": the refusal when it is opened, "kind": which block of the page's guide on keeping
    such a folder on the disk comes first (gdrive, onedrive, dropbox, icloud, network, drive)}; None when its drive
    and any cloud folder holding it are there, so the folder itself is gone. Tried in order: the drive letter or network share itself is absent
    (Google Drive's drive, a mapped network drive, any other drive), then the outermost cloud folder on the path,
    by OneDrive's own variables or a cloud app's folder name: missing means away, present means deleted."""
    p = str(path or "").replace("/", "\\").rstrip("\\")
    if not p:
        return None
    env = os.environ if env is None else env
    parts = p.split("\\")
    if re.match(r"[A-Za-z]:$", parts[0]):
        letter, rest = parts[0][0].upper(), [x for x in parts[1:] if x]
        if not isdir(letter + ":\\"):
            top = rest[0] if rest else ""
            if top.lower() in GDRIVE_TOP or letter == (drive_mount() if mount is None else mount):
                there = letter + ":\\" + top if top else letter + ":"
                return {"flag": "Google Drive not running", "why": "Google Drive is not running", "kind": "gdrive",
                        "say": "Google Drive is not running, so %s is not there. Start Google Drive, then open this "
                               "again." % there}
            if letter in (mapped_letters() if mapped is None else mapped):
                d = "network drive %s:" % letter
            else:
                d = "drive %s:" % letter
            first = d[0].upper() + d[1:]  # "Drive E:", "Network drive Z:"
            return {"flag": d + " not connected", "why": first + " is not connected",
                    "kind": "network" if d.startswith("network") else "drive",
                    "say": "%s is not connected. Connect it, then open this again." % first}
        base = letter + ":"
    elif p.startswith("\\\\") and len(parts) >= 4 and parts[2] and parts[3]:
        share = "\\\\" + parts[2] + "\\" + parts[3]
        if not isdir(share):
            return {"flag": "network folder not reachable", "why": share + " is not reachable", "kind": "network",
                    "say": "%s is not reachable. Connect to its network, then open this again." % share}
        base, rest = share, parts[4:]
    else:
        return None
    roots = {os.path.normcase(str(env.get(v)).rstrip("\\/")): "OneDrive" for v in ONEDRIVE_VARS if env.get(v)}
    at = base
    for name in rest:
        at += "\\" + name
        app = roots.get(os.path.normcase(at)) or cloud_app(name)
        if app:
            if isdir(at):
                return None
            return {"flag": app + " folder missing", "why": "%s's folder is not there" % app, "kind": CLOUD_KIND[app],
                    "say": "%s's folder, %s, is not there. Start %s and sign in, then open this again."
                           % (app, at, app)}
    return None


def away_of(s, now=None):
    """away_cause() of a session whose folder is missing, kept AWAY_KEEP seconds per folder: the panel asks every
    LIVE_EVERY, and a network share can take seconds to answer."""
    if s["distro"] or not s["cwd"]:
        return None
    now = time.time() if now is None else now
    hit = _away.get(s["cwd"])
    if hit and now - hit[0] < AWAY_KEEP:
        return hit[1]
    got = away_cause(s["cwd"])
    _away[s["cwd"]] = (now, got)
    return got


# ---------- keeping a project folder on this device ----------
# In OneDrive, Dropbox and iCloud Drive a folder and its file names are always on the disk, but by default many
# files' contents are only in the cloud until opened, and cannot be opened while the app is closed. "Always keep on
# this device" is the folder's pinned attribute (FILE_ATTRIBUTE_PINNED), which new files and folders in it inherit
# (measured 2026-12-04). keep_folder() sets it on the session's own folder and everything in it, with the same
# call attrib +P -U makes (attrib.exe -> ulib.dll SetFileAttributesW), but also on the hidden and system items attrib
# skips ("Not resetting hidden file", .git among them); never past a link or junction, never on the app's own top
# folder (that would be all of it). Google Drive is not offered: streamed, its whole drive is there only while it runs.
PINNED = 0x80000  # FILE_ATTRIBUTE_PINNED: "Always keep on this device"
UNPINNED = 0x100000  # FILE_ATTRIBUTE_UNPINNED: online-only
SETTABLE = 0x1 | 0x2 | 0x4 | 0x20 | 0x100 | 0x1000 | 0x2000 | PINNED | UNPINNED  # what SetFileAttributesW takes
LINK_TAGS = (0xA0000003, 0xA000000C)  # IO_REPARSE_TAG_MOUNT_POINT (a junction), IO_REPARSE_TAG_SYMLINK
KEEP_LABEL = {"OneDrive": "Always keep on this device", "Dropbox": "Make available offline",
              "iCloud Drive": "Always keep on this device"}  # each app's own label for it, as its help names it
KEEP_APPS = tuple(KEEP_LABEL)
_keep = {}
kernel32.GetFileAttributesW.restype = wt.DWORD
kernel32.GetFileAttributesW.argtypes = [wt.LPCWSTR]
kernel32.SetFileAttributesW.argtypes = [wt.LPCWSTR, wt.DWORD]
kernel32.SetFileAttributesW.restype = wt.BOOL


def keep_app(path, env=None):
    """The cloud app (OneDrive, Dropbox, iCloud Drive) whose folder holds this one, below its own top folder; None
    for any other folder, Google Drive's, or the app's top folder itself."""
    p = str(path or "").replace("/", "\\").rstrip("\\")
    parts = p.split("\\")
    if not re.match(r"[A-Za-z]:$", parts[0]):
        return None
    env = os.environ if env is None else env
    roots = {os.path.normcase(str(env.get(v)).rstrip("\\/")): "OneDrive" for v in ONEDRIVE_VARS if env.get(v)}
    at = parts[0]
    for i, name in enumerate(parts[1:], 2):
        at += "\\" + name
        app = roots.get(os.path.normcase(at)) or cloud_app(name)
        if app:
            return app if app in KEEP_APPS and i < len(parts) else None
    return None


def file_attrs(p):
    a = kernel32.GetFileAttributesW(str(p))
    return None if a == 0xFFFFFFFF else a


def set_attrs(p, a):
    return bool(kernel32.SetFileAttributesW(str(p), a))


def keep_offer(s, now=None, attrs=file_attrs):
    """The app whose folder holds this session's folder when that folder is there and not yet kept on this device
    (no pinned attribute), else None; kept AWAY_KEEP seconds per folder, one attribute read each."""
    if s["distro"] or not s["cwd"]:
        return None
    now = time.time() if now is None else now
    hit = _keep.get(s["cwd"])
    if hit and now - hit[0] < AWAY_KEEP:
        return hit[1]
    app = keep_app(s["cwd"])
    a = attrs(s["cwd"]) if app else None
    got = app if a is not None and a & 0x10 and not a & PINNED else None
    _keep[s["cwd"]] = (now, got)
    return got


def keep_folder(root, attrs=file_attrs, put=set_attrs, scan=os.scandir):
    """Pins the folder and everything in it (pinned on, unpinned off), not following links; returns the items it could
    not change (a failure on the folder itself first)."""
    failed = []

    def pin(p):
        a = attrs(p)
        if a is None or not put(p, (a & SETTABLE | PINNED) & ~UNPINNED):
            failed.append(p)
    pin(root)
    todo = [root]
    while todo:
        try:
            with scan(todo.pop()) as it:
                items = list(it)
        except OSError as e:
            failed.append(getattr(e, "filename", None) or root)
            continue
        for e in items:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                failed.append(e.path)
                continue
            if getattr(st, "st_reparse_tag", 0) in LINK_TAGS:
                continue  # it points elsewhere: only the session's own folder is kept
            pin(e.path)
            if st.st_mode & 0o170000 == 0o040000:
                todo.append(e.path)
    return failed


def explorer_target(path):
    """What Show in Explorer opens: ("select", the folder) when it is there, ("open", its parent) when only that is,
    else None."""
    p = str(path or "").rstrip("\\/")
    if p and os.path.isdir(p):
        return ("select", p)
    up = os.path.dirname(p)
    return ("open", up) if up and up != p and os.path.isdir(up) else None


def show_in_explorer(path, run=None):
    """File Explorer on the folder, selected in its parent, or on the parent when only that is there; an answer for
    the page's bubble only when it cannot."""
    got = explorer_target(path)
    if not got:
        return err("Neither the folder nor the one holding it is there.")
    how, p = got
    try:
        (run or subprocess.Popen)('explorer /select,"%s"' % p if how == "select" else 'explorer "%s"' % p)
    except OSError:
        return err("File Explorer could not open.")
    return None


def open_session(s, cmd=None):
    """Resume a session in a new console in its folder; returns the console's process. s["new_name"], when set (a
    new session from New Folder…), goes to Claude Code as --name: its session name, prompt rule and terminal title from
    the first frame, as /rename would give them (memory/new-session.md § The name typed in New Folder…)."""
    cmd = cmd or RESUME % s["id"]
    title = "claude: " + clean(s["title"])
    name = s.get("new_name")  # never "name": a listed session carries its session file's name there
    env = clean_env()
    if s["distro"]:  # a session started inside WSL: resume it there. --exec, not --: wsl.exe hands what follows --
        # to a shell of its own first, which expands KEEP_OPEN's $? and $ec before bash sees them
        if name:
            cmd += " --name " + shlex.quote(name)
        return subprocess.Popen(["wsl.exe", "-d", s["distro"], "--cd", s["cwd"], "--exec", "bash", "-lic",
                                 "%s; %s" % (cmd, KEEP_OPEN)], creationflags=CREATE_NEW_CONSOLE, env=env)
    # "//host/share/..." is a UNC folder too (a transcript may write it so); cmd started there stands in C:\Windows
    cwd = s["cwd"].replace("/", "\\") if s["cwd"].startswith("//") else s["cwd"]
    trust_folder(cwd)  # before the console: Claude Code reads its trust flag when it starts
    if name:
        env[NAME_VAR] = name
    if cwd.startswith("\\\\"):  # cmd cannot stand in a UNC folder; PowerShell can
        if name:  # a variable is one argument however many spaces it holds
            cmd += " --name $env:" + NAME_VAR
        return subprocess.Popen(["powershell.exe", "-NoLogo", "-NoExit", "-Command",
                                 "$Host.UI.RawUI.WindowTitle = '%s'; %s" % (title.replace("'", ""), cmd)],
                                cwd=cwd, creationflags=CREATE_NEW_CONSOLE, env=env)
    if name:  # written out whole: Popen's list form would send the inner quotes as \", which cmd does not undo.
        # cmd /k drops the first and the last quote; the name is a variable inside quotes, so its & ^ ( ) and % stay
        # text (Windows allows no " in a folder name)
        return subprocess.Popen('cmd.exe /k "title %s& %s --name "%%%s%%""' % (title, cmd, NAME_VAR),
                                cwd=cwd, creationflags=CREATE_NEW_CONSOLE, env=env)
    return subprocess.Popen(["cmd.exe", "/k", "title %s& %s" % (title, cmd)],
                            cwd=cwd, creationflags=CREATE_NEW_CONSOLE, env=env)


# ---------- a new session from the header's "+" ----------
def folder_name(path):
    """The last part of a folder's path; a drive root or a bare share keeps its whole path."""
    return os.path.basename(path.rstrip("\\/")) or path


def wsl_folder(path):
    """(distro, Linux path) for a folder inside a WSL distro written the Windows way (\\\\wsl.localhost\\<distro>\\...
    or \\\\wsl$\\<distro>\\...), else (None, path)."""
    m = WSL_UNC.match(path.replace("/", "\\"))
    return (m.group(1), (m.group(2) or "").replace("\\", "/") or "/") if m else (None, path)


def claude_in(distro):
    """Whether a login shell inside the distro finds claude: hidden, at most PROBE_WAIT s; anything else is no."""
    try:
        r = subprocess.run(["wsl.exe", "-d", distro, "--exec", "bash", "-lic", "command -v claude"],
                           capture_output=True, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW,
                           timeout=PROBE_WAIT, env=clean_env())
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and bool(r.stdout.strip())


def new_way(path, sessions, probe=claude_in):
    """(distro, cwd) a new session in `path` starts with; a folder outside WSL as it is. A folder inside a distro
    starts the way that folder's latest session ran: inside the distro when it was started there (its "distro"),
    else by Windows' Claude Code in the \\\\wsl.localhost folder (PowerShell, as open_session() resumes it). A distro
    folder with no session yet starts inside the distro only when claude is found there (probe), else the Windows way."""
    distro, linux = wsl_folder(path)
    if not distro:
        return None, path
    unc = path.replace("/", "\\")
    want = (distro.lower(), linux.rstrip("/") or "/")
    for s in sorted(sessions, key=lambda s: s.get("at") or 0, reverse=True):
        if not s.get("cwd"):
            continue
        d, l = wsl_folder(where_of(s))
        if d and (d.lower(), l.rstrip("/") or "/") == want:
            return (s["distro"], s["cwd"]) if s.get("distro") else (None, unc)
    return (distro, linux) if probe(distro) else (None, unc)


def ended_quickly(proc, wait=QUICK_EXIT):
    """The exit code when a console just started ends within `wait` s (Claude Code did not get going), else None."""
    try:
        return proc.wait(timeout=wait)
    except Exception:  # subprocess.TimeoutExpired: still running, as it should
        return None


def on_screen(pid):
    """Whether the window showing console process pid is on screen: found (find_window(): the classic console, or the
    Windows Terminal window its pseudo console belongs to once the terminal took it), shown, not minimised, not
    cloaked. A console Windows Terminal has not taken yet has no such window."""
    h = find_window(pid)[0]
    return bool(h and user32.IsWindowVisible(h) and not user32.IsIconic(h) and not cloaked(h))


def shown_when(proc, shown=on_screen, wait=time.sleep, clock=time.time, ceiling=OPEN_CEILING):
    """Waits until the window of a console the panel started is on screen: True once it is, None when the console
    ended first (watch_launch() says why when that was within QUICK_EXIT), False after `ceiling` s without it."""
    end = clock() + ceiling
    while clock() < end:
        if proc.poll() is not None:
            return None
        if shown(proc.pid):
            return True
        wait(SHOWN_EVERY)
    return False


def quick_exit_note(name, code):
    if isinstance(code, int) and code > 0x7FFFFFFF:
        code -= 1 << 32  # Windows' exit codes are signed: wsl.exe's 4294967295 is -1
    return err("Claude Code closed right after starting in %s (exit code %s)." % (name, code))


def recent_folders(sessions, exists=folder_exists, n=NEW_MAX, made=()):
    """The folders the "+" menu offers: those of the sessions with the latest activity first, each once (Windows
    ignores case), only folders still there, at most n; headless runs are left out. Each {"path": where_of(), "name"}.
    made: the folders New Folder… made ({path, at}), in by the time they were made, since a session started there
    has no transcript, and so no place in the list, until its first prompt."""
    out, seen = [], set()
    made = [{"cwd": m["path"], "at": m.get("at") or 0, "distro": None, "folder": folder_name(m["path"])}
            for m in made if isinstance(m, dict) and m.get("path")]
    for s in sorted(list(sessions) + made, key=lambda s: s.get("at") or 0, reverse=True):
        if s.get("headless") or not s.get("cwd"):
            continue
        path = where_of(s)
        if path.lower() in seen:
            continue
        seen.add(path.lower())
        if exists(s):
            out.append({"path": path, "name": folder_name(path)})
            if len(out) >= n:
                break
    return out


new_lock = threading.Lock()  # a picked folder's numbered title is chosen and its card added under it (start_new())


def name_key(text):
    """A title as numbered_title() compares it: spaces trimmed and collapsed, case ignored, the Turkish dotted and
    dotless i (İ ı) the same letter as i, so "App", "app " and "APP" clash, and "İzmir" with "izmir"."""
    t = " ".join(str(text or "").split())
    return t.replace("\u0130", "i").replace("\u0131", "i").casefold()


def numbered_title(name, taken):
    """The title a picked folder's new session gets: the folder's own name while no title in `taken` (every session
    the panel knows, and the "+" cards not listed yet) shows it; else "<folder> V<n>", n one above the highest
    "<folder> V<k>" in use, so a name is never given twice while an older card still shows it. A folder whose own
    name ends in V<k> counts from k: "app V2" taken gives "app V3"."""
    keys = {name_key(t) for t in taken if isinstance(t, str) and t.strip()}
    if name_key(name) not in keys:
        return name
    m = V_SUFFIX.match(name.strip())
    stem, n = (m.group(1), int(m.group(2))) if m else (name.strip(), 1)
    sk = name_key(stem)
    for k in keys:
        km = V_SUFFIX.match(k)
        if km and km.group(1) == sk:
            n = max(n, int(km.group(2)))
    return "%s V%d" % (stem, n + 1)


def titles_in_use(sessions, fresh):
    """Every title the panel shows or holds: listed sessions (open, closed, hidden, excluded) and "+" cards."""
    return [v for s in list(sessions or ()) + list((fresh or {}).values()) for v in (s.get("title"), s.get("name"))]


def load_given():
    """new-titles.json: {session id: the numbered title "+" gave it}, oldest first."""
    try:
        with open(GIVEN_FILE, encoding="utf-8") as f:
            got = json.load(f)
    except Exception:
        return {}
    return {k: v for k, v in got.items() if isinstance(v, str)} if isinstance(got, dict) else {}


def save_given(sid, title):
    """Keeps the numbered title "+" gave a session (numbered_title()), so its card keeps it while Claude Code has none
    of its own: after a panel restart, and once its transcript is listed with no prompt or title in it (scan())."""
    given = load_given()
    given.pop(sid, None)
    given[sid] = title
    keep = dict(list(given.items())[-GIVEN_MAX:])
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(GIVEN_FILE, "w", encoding="utf-8") as f:
            json.dump(keep, f)
    except Exception:
        pass
    return keep


def start_new(path, launch=open_session, sessions=(), probe=claude_in, watch=None, fresh=None, title=None, taken=None):
    """A new Claude Code session (NEW) in a new console in `path`, started as a closed session is resumed
    (open_session(): cmd, PowerShell for a UNC folder, wsl.exe --cd inside a distro); a folder inside a WSL distro
    the way its own sessions run (new_way()). Its session id is chosen here (--session-id), so the card that shows at
    once (fresh(sid, name, cwd, distro, process)) is that session's from the start: never a second card. A folder gone
    since the menu listed it, or the picker showed it, is said so and nothing starts. watch(process, name, sid): told of
    every console started, to say so when it ends at once. title: the name New Folder… typed, given to Claude Code as
    --name (open_session()) and to the card; a picked folder has none, so its session starts unnamed. taken(): the
    titles in use (titles_in_use()); a picked folder's card, tab and console title are then the folder's name, or
    "<folder> V2" and on when another session shows it (numbered_title()). The caller holds new_lock from here until
    fresh() has added the card, so two quick starts never get one name."""
    path = (path or "").strip()
    if not path:
        return None
    name = folder_name(path)
    if not os.path.isdir(path):
        return err("%s is not there any more. Pick another folder." % path)
    distro, cwd = new_way(path, sessions, probe)
    shown = title or (numbered_title(name, taken()) if taken else name)
    sid = str(uuid.uuid4())
    try:
        proc = launch({"id": None, "cwd": cwd, "distro": distro, "title": shown, "new_name": title},
                      NEW % sid)
    except OSError as e:
        return err("Claude Code could not start in %s: %s" % (name, e.strerror or e))
    if fresh:
        fresh(sid, shown, cwd, distro, proc, title)
    if watch and proc is not None:
        watch(proc, name, sid if fresh else None)
    return dict(ok("Starting a new session in %s…" % name), fresh=sid)


# ---------- New Folder…: a new folder, and a new session in it ----------
def name_problem(parent, name, lexists=os.path.lexists):
    """What stops `name` becoming a folder in `parent`, as the line under the field says it; None when it can be made.
    The page asks as the name is typed, and marks an empty name only on Enter."""
    if not name:
        return "Type a name first."
    bad = "".join(dict.fromkeys(c for c in name if c in BAD_CHARS))
    if bad:
        return "Windows does not allow %s in a folder name." % " ".join(bad)
    if any(ord(c) < 32 for c in name):
        return "Windows does not allow control characters in a folder name."
    if RESERVED.match(name):
        return "Windows keeps %s for itself. Choose another name." % name.split(".")[0].upper()
    if name.endswith("."):
        return "A folder name cannot end with a dot."
    if name.endswith(" "):
        return "A folder name cannot end with a space."
    path = os.path.join(parent, name)
    if lexists(path):
        return "%s already has a %s called %s." % (folder_name(parent), "folder" if os.path.isdir(path) else "file", name)
    return None


def default_parent(folders, home=None, isdir=os.path.isdir):
    """Where New Folder… puts the folder unless the user changes it: the folder holding most of the "+" menu's recent
    folders (recent_folders(), newest first, so a tie goes to the one holding the newest), else the home folder."""
    count, order = {}, []
    for f in folders:
        path = f["path"].rstrip("\\/")
        up = os.path.dirname(path)
        if not up or up.rstrip("\\/").lower() == path.lower():  # a drive root has no folder above it
            continue
        if up.lower() not in count:
            order.append(up)
            count[up.lower()] = 0
        count[up.lower()] += 1
    best = max(order, key=lambda p: count[p.lower()], default=None)
    return best if best and isdir(best) else (home or os.path.expanduser("~"))


def made_folders():
    try:
        got = json.load(open(NEW_FILE, encoding="utf-8"))
        return [m for m in got if isinstance(m, dict) and isinstance(m.get("path"), str)] if isinstance(got, list) else []
    except Exception:
        return []


def remember_made(path, now=None):
    """A folder New Folder… made, kept so the "+" menu lists it first next time (recent_folders()); NEW_MAX at most."""
    keep = [m for m in made_folders() if m["path"].lower() != path.lower()]
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        json.dump([{"path": path, "at": now or time.time()}] + keep[:NEW_MAX - 1], open(NEW_FILE, "w", encoding="utf-8"))
    except Exception:
        pass


def save_fresh(fresh):
    """The sessions the "+" menu started that still have a card of their own (Panel.fresh), kept on disk: a panel
    started again (an install, an update, a crash) gives them their card back (load_fresh()), since an open session
    with no transcript yet is in no other list and so could no longer be renamed from Field Agents. "name" is the one
    New Folder… typed: Claude Code writes it nowhere before a first prompt, so it is this file alone that keeps it."""
    keep = {sid: {k: f.get(k) for k in ("title", "name", "cwd", "distro", "born")}
            for sid, f in fresh.items() if not f["failed"]}
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(FRESH_FILE, "w", encoding="utf-8") as f:
            json.dump(keep, f)
    except Exception:
        pass


def load_fresh(live):
    """save_fresh()'s sessions that are still running (live: running()) or carry a typed name, as Panel.fresh holds
    them: no console of this panel's to watch, already seen, no longer pinned on top. A closed one with no name is
    dropped."""
    try:
        with open(FRESH_FILE, encoding="utf-8") as f:
            got = json.load(f)
    except Exception:
        return {}
    out = {}
    for sid, f in (got.items() if isinstance(got, dict) else ()):
        if not (isinstance(f, dict) and isinstance(f.get("cwd"), str) and isinstance(f.get("born"), (int, float))):
            continue
        name = f.get("name") if isinstance(f.get("name"), str) else None
        if sid in live or name:
            out[sid] = {"id": sid, "title": str(f.get("title") or folder_name(f["cwd"])), "name": name, "cwd": f["cwd"],
                        "distro": f.get("distro"), "proc": None, "born": f["born"], "pin": False, "seen": True,
                        "failed": None}
    return out


def make_folder(parent, name, launch=open_session, sessions=(), probe=claude_in, watch=None, remember=None, fresh=None):
    """New Folder…: makes `name` inside `parent` (one level, never the folders above it) and starts a new session in
    it as a picked folder does (start_new()), named as typed (Claude Code's --name). What stops the folder being
    made answers with "field": the page keeps the form open and says it under the name. Nothing is ever deleted: a
    folder whose session then fails to start stays, empty, and the failure is said above the bottom link."""
    parent = (parent or "").strip()
    if not parent or not os.path.isdir(parent):
        return dict(err("%s is not there any more. Change… picks another folder." % (parent or "The folder")), field=True)
    why = name_problem(parent, name or "")
    if why:
        return dict(err(why), field=True)
    path = os.path.join(parent, name)
    try:
        os.mkdir(path)
    except OSError as e:
        return dict(err("Windows could not make the folder: %s" % (e.strerror or e)), field=True)
    if remember:
        remember(path)
    return start_new(path, launch=launch, sessions=sessions, probe=probe, watch=watch, fresh=fresh, title=name)


# ---------- bringing an open session's window forward ----------
kernel32.GetConsoleWindow.restype = wt.HWND
user32.GetAncestor.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.WindowFromPoint.restype = wt.HWND
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.GetForegroundWindow.restype = wt.HWND


def window_title(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


console_lock = threading.Lock()  # a process has one console: attaching to two at once from two threads mixes them
STD_HANDLES = (-10, -11, -12)  # STD_INPUT_HANDLE, STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
std32 = ctypes.WinDLL("kernel32")  # its own handle: these signatures stay out of the shared one
std32.GetStdHandle.restype = wt.HANDLE
std32.GetStdHandle.argtypes = [wt.DWORD]
std32.SetStdHandle.argtypes = [wt.DWORD, wt.HANDLE]


@contextlib.contextmanager
def attached(pid):
    """This process attached to the console of process pid for the block, under console_lock: yields (True, 0), or
    (False, the error) when it cannot be. The only place that attaches. AttachConsole points this process's standard
    handles at that console, and FreeConsole leaves them pointing at handles closed with it: every later subprocess
    given one or two of stdin, stdout and stderr then failed with "[WinError 6] The handle is invalid" (the bug inbox's
    first fix session, 2026-12-28; `wsl -l --running` as well). So the handles this process had are put back."""
    with console_lock:
        saved = [std32.GetStdHandle(n) for n in STD_HANDLES]
        kernel32.FreeConsole()
        try:
            if kernel32.AttachConsole(int(pid)):
                yield True, 0
            else:
                yield False, kernel32.GetLastError()
        finally:
            kernel32.FreeConsole()
            for n, h in zip(STD_HANDLES, saved):
                std32.SetStdHandle(n, h)


def console_title(pid, title=None):
    """The title of the console pid is in, what its terminal's tab shows; with `title`, sets it. None (False) when
    that console cannot be reached."""
    with attached(pid) as (ok, _):
        if not ok:
            return None if title is None else False
        if title is not None:
            return bool(kernel32.SetConsoleTitleW(title))
        buf = ctypes.create_unicode_buffer(1024)
        kernel32.GetConsoleTitleW(buf, 1024)
        return buf.value


def name_tab(pid, name, going, console=console_title, wait=time.sleep, clock=time.time):
    """A session "+" started unnamed: its tab shows its card's name, not "Claude Code", while Claude Code has no title
    for it (memory/new-session.md § The tab's title). Only "Claude Code", alone or after its glyph, is replaced, so a
    name or a summary Claude Code sets itself always stays; never --name, which would keep the summary out for good.
    going(): whether the session is still without a transcript and its console runs."""
    fast = clock() + TAB_FAST
    while going():
        now = console(pid) or ""
        glyph = now[:-len(NEW_TAB_TITLE)]  # "" or the glyph and a space
        if now.endswith(NEW_TAB_TITLE) and len(glyph) in (0, 2):
            console(pid, glyph + name)
        wait(0.2 if clock() < fast else 2)


def class_of(hwnd):
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value


def find_window(pid):
    """(window, why): the top window showing a console process, the console itself (the classic console, conhost) or
    the terminal (Windows Terminal) that owns its pseudo console; else (None, why), why a key of WHY_NOT (or None when
    the cause is unknown), with the terminal's program name for "host"."""
    with attached(pid) as (ok, e):
        if not ok:
            if not alive(pid):
                return None, ("gone", "")
            return None, ("admin", "") if e == 5 else ("noconsole", "")  # ERROR_ACCESS_DENIED: a higher integrity
        hwnd = kernel32.GetConsoleWindow()
    if not hwnd:
        return None, ("noconsole", "")
    root = user32.GetAncestor(hwnd, 3) or hwnd  # GA_ROOTOWNER
    if class_of(root) == "PseudoConsoleWindow":
        # a pseudo console no window owns: its terminal (VS Code's, an old Windows Terminal) never said which window
        # it shows it in. Its host process (conhost or OpenConsole) was started by that terminal: named after it
        host = wt.DWORD()
        user32.GetWindowThreadProcessId(root, ctypes.byref(host))
        table = procs()
        parent = table.get(host.value, (0, ""))[0]
        return None, ("host", table.get(parent, (0, ""))[1])
    if not user32.IsWindowVisible(root) and not user32.IsIconic(root):  # minimised and hidden (the tray) still counts
        return None, ("hidden", "")
    return root, None


# why a session's window was not found, in the line under its card ("Its window was not found: ...")
WHY_NOT = {"gone": "Claude Code there has ended",
           "admin": "its terminal runs as administrator and Field Agents does not",
           "noconsole": "it runs without a console window (an editor or a background run)",
           "host": "its terminal%s does not say which window it is in",
           "hidden": "its console window is hidden"}


def not_found(why):
    """The line a card shows when its open session's window cannot be found, with the reason when one is known."""
    if not why:
        return "Already open, but its window was not found. Look for it on the taskbar."
    key, name = why
    text = WHY_NOT.get(key, "")
    if "%s" in text:
        text %= " (%s)" % name if name else ""
    return "Its window was not found: %s." % text if text else \
        "Already open, but its window was not found. Look for it on the taskbar."


# the line for a background session's card, shown only when the Reply window cannot show it instead (show_in_reply())
BACKGROUND = "It is a Claude Code background session, which has no window."


def background_session(pid):
    """Whether this process is a Claude Code background session (its session file says "kind": "bg"): it runs under
    Claude Code's daemon on a pseudo console of its own, so there is no window to find, by design."""
    try:
        with open(os.path.join(CLAUDE, "sessions", "%d.json" % int(pid)), encoding="utf-8") as f:
            return json.load(f).get("kind") == "bg"
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def window_of(pid):
    """The top window showing a console process (find_window()), else None."""
    return find_window(pid)[0]


def press(*keys):
    for k in keys:
        user32.keybd_event(k, 0, 0, 0)
    for k in reversed(keys):
        user32.keybd_event(k, 0, 2, 0)


def shown_name(title):
    """The name a terminal title shows: Claude Code titles its tab "<status glyph> <name>"."""
    return re.sub(r"^\W+", "", title or "").strip()


user32.GetClipboardOwner.restype = wt.HWND


def tab_session(hwnd, title, sessions, window):
    """The one open session whose terminal tab shows in window hwnd, else None. A session counts when its terminal
    is that window (window(s): the window its process's console belongs to) and the window's title, which Claude
    Code sets to "<status glyph> <session name>" for the tab in view, shows its name. None when no listed session's
    tab shows there (another program, a shell tab, a title the user set), when the session has no name, and when
    two sessions in that window go by the shown name: never a guess."""
    shown = shown_name(title)
    if not hwnd or not shown:
        return None
    hits = [o for o in sessions if o.get("status") and o.get("pid") and not o.get("headless") and o.get("name")
            and shown_name(o["name"]) == shown]
    hits = [o for o in hits if window(o) == hwnd]
    return hits[0] if len(hits) == 1 else None


def copied_in(owner, title, before, sessions, window):
    """The session a new text clipboard was selected in, else None. owner: the window that put it on the clipboard
    (Windows Terminal names the very window the selection was made in); title: that window's title now (its tab in
    view); before: (window, shown name) in front at the previous poll turn. A tab switch in that window since then
    (its shown name changed) leaves the tab of the copy unknown: None."""
    if not owner or (before and before[0] == owner and before[1] != shown_name(title)):
        return None
    return tab_session(owner, title, sessions, window)


def front_session(front, before, sessions, window, mine):
    """The open session whose terminal has just come to the front, for the reply window to follow, else None.
    front: (window, title) in front at this poll turn; before: (window, shown name) at the previous turn, so only a
    change counts (another window, or another tab of the same terminal); mine(hwnd): a window of this process (the
    panel, the strip, the reply window), which never switches the tab. A terminal holding one session counts while
    its title is a Claude Code title; one holding several, through tab_session() (the tab in view shows the name).
    Not a session's terminal, a shell tab, a headless run: None."""
    if not front or not front[0] or (front[0], shown_name(front[1])) == before or mine(front[0]):
        return None
    hwnd, title = front
    here = [o for o in sessions if o.get("status") and o.get("pid") and not o.get("headless") and window(o) == hwnd]
    if len(here) == 1:
        return here[0] if CLAUDE_TITLE.match(title or "") else None
    return tab_session(hwnd, title, here, window)


RECENT_TERMINALS = 8  # session terminals remembered in the order they were last in front (tray_click())


def note_terminal(recent, hwnd, wins):
    """The session terminals in the order they were last in front, newest first, after the window hwnd came to the
    front: hwnd goes first when it is a session's window (one of wins), anything else (the browser, the taskbar, the
    panel) leaves the list as it is. At most RECENT_TERMINALS, each once."""
    if not hwnd or hwnd not in wins:
        return recent
    return [hwnd] + [h for h in recent if h != hwnd][:RECENT_TERMINALS - 1]


def tray_stale(at, used, front_own, before_own):
    """A tray click (made at `at`) waits in the queue until the poll loop takes it. True when it is to be dropped
    because the user has used the panel since: a card clicked or opened, or one of the panel's windows brought to the
    front after the click (used: when that last happened), or one of them in front now (front_own) when none was at
    the click (before_own), as a click on a card makes the panel the foreground window before the card's own call
    comes in. Acted on then, the click would hide the panel under the pointer (the panel in front: the toggle hides
    it) or raise the last terminal over the window the card just brought forward."""
    return used > at or (front_own and not before_own)


def kept_view(view_at, closed, at):
    """The screenshot the preview shows, to be shown again when the panel shows again (hide_all()): the one open now,
    else the one a press closed (closed: (screenshot, when)) at most CLOSED_BY_PRESS before the tray click or the tray
    menu opening at `at`, since Outside closes the preview on any press outside it, the tray icon's too. None when
    no preview was open."""
    if view_at is not None:
        return view_at
    if at and closed and closed[1] >= at - CLOSED_BY_PRESS:
        return closed[0]
    return None


def last_terminal(recent, alive):
    """The terminal a tray click brings back: the newest in recent that alive(window) still holds (the window exists
    and still shows an open session), else None. A minimised one counts; bring_front() restores it."""
    return next((h for h in recent if alive(h)), None)


def bring_front(hwnd):
    """Put a window in front where it was: restored only if minimised (never maximised), the foreground (a lone
    Alt lets this process take it when Windows refuses), and the top of the ordinary windows. True when it is the
    foreground window afterwards."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE: back to the size and place it had before
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        press(0x12)  # a lone Alt lets this process take the foreground
        user32.SetForegroundWindow(hwnd)
    # the foreground window is not always on top: another Windows Terminal window was seen staying over it, so
    # the user saw nothing come up. Put it at the top of the ordinary windows too (topmost, then not topmost).
    flags = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)  # HWND_TOPMOST
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
    return user32.GetForegroundWindow() == hwnd


def take_keys(hwnd):
    """The keyboard for one of this process's windows, where it stands: SetForegroundWindow, a lone Alt only when
    Windows refuses. Not bring_front(): its topmost-then-not-topmost would drop a topmost window (the preview) under
    the others. True when it is the foreground window afterwards."""
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        press(0x12)  # a lone Alt lets this process take the foreground
        user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


def give_back(hwnd):
    """The keyboard back to the window that had it before the preview took it, only when that window still exists,
    shows and is not minimised; it is not raised over anything (SetForegroundWindow alone). True when it has it."""
    if not hwnd or not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


def link_raise(flash, shown, fg, wins, pid_of, click, now, used, wait=LINK_WAIT):
    """A window Windows kept behind a session's terminal right after a Ctrl+click in it (the link it opened): True
    when it is to be brought forward. flash: a window Windows flashed (HSHELL_FLASH: refused the foreground, or
    asking for attention); shown: it is a visible top-level window; fg: the foreground window now; wins: the
    session windows; click: (window, time) of the last Ctrl+click of the primary button on a session window, or
    None; used: clicks already answered. All of these must hold: the user is still in that session's terminal
    (fg is the clicked session window), the flash is another program's visible window (not the terminal, not
    another window of the terminal's process), at most wait seconds after the click, the click not answered
    before. So an app flashing for attention while the user is elsewhere or without a Ctrl+click, a late flash,
    and WSLg's hidden window that flashes every second keep flashing."""
    if not flash or not shown or not click or flash == fg or flash in wins or fg not in wins:
        return False
    win, at = click
    if win != fg or click in used or not -0.5 <= now - at <= wait:
        return False
    term = pid_of(fg)
    return bool(term) and pid_of(flash) != term


def links_log(*a):
    append_log(LINKS_LOG, *a)


def send_log(*a):
    append_log(SEND_LOG, *a)


def voice_log(*a):
    append_log(VOICE_LOG, *a)


def adopt_voice(mod):
    """At start: transcripts in the hidden Claude Code's own project folders are recorded as its sessions
    (agent-voice-host.py adopt()), so one a panel before the record listed leaves the list from this start on."""
    try:
        got = mod.adopt()
        if got:
            voice_log("recorded %d earlier session(s) of the hidden Claude Code, now kept out of the list" % len(got))
    except Exception as e:
        voice_log("could not look for earlier sessions of the hidden Claude Code:", repr(e))


def dictation_mode():
    """"claude" (the hidden Claude Code's hold-to-talk, the default) or "whisper" (Voice to Text alone), from
    "dictation" in claude-plus.local.json, read at every hold and every live pass."""
    return "whisper" if str(local("dictation") or "").strip().lower() == "whisper" else "claude"


# the line an answer box shows when "dictation" is "whisper" but no Voice to Text server is set
WHISPER_UNSET = ("Dictation is set to \"whisper\", but no \"dictation_url\" is set in claude-plus.local.json. "
                 "Set it, or remove \"dictation\" to dictate through Claude Code.")


def tab_log(path, old, new, why):
    """A line saying the Reply window's shown tab went from session old to new, and why (tab press, card,
    terminal-click, terminal-key, alt-tab, windows-key, tab-key, user-prompt, new session, session closed, start),
    or "ignored: ..." when a terminal in front did not take it; the last TAB_LOG_LINES lines are kept. No text, no
    names."""
    try:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except FileNotFoundError:
            lines = []
        line = "%s %s -> %s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), old or "-", new or "-", why)
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(lines[-(TAB_LOG_LINES - 1):] + [line])
    except OSError:
        pass


def load_shown(path):
    """The session the Reply window showed last, None when none was kept."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip() or None
    except (OSError, UnicodeError):
        return None


def save_shown(path, sid):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(sid)
    except OSError:
        pass


def start_tab(ids, front, restored, saved):
    """The tab the panel starts on: the session of the terminal in front (front), else the one shown before (restored:
    handed over by the panel an update replaced; saved: SHOWN_FILE), else none, so shown_tab() takes the newest."""
    return next((s for s in (front, restored, saved) if s in ids), None)


def shown_tab(ids, shown, pick):
    """The session the Reply window shows. ids: the sessions with a tab, newest prompt first; shown: the one shown
    until now; pick: the one the user chose last. It stays until the user chooses another: only when neither has a
    tab (the first look, the one shown has closed) is it the newest."""
    if pick in ids:
        return pick
    if shown in ids:
        return shown
    return ids[0] if ids else None


def append_log(path, *a):
    """A line in a log, cut back to its last 32 KB past 64 KB."""
    try:
        if os.path.exists(path) and os.path.getsize(path) > 65536:
            with open(path, encoding="utf-8", errors="replace") as f:
                tail = f.read()[-32768:]
            with open(path, "w", encoding="utf-8") as f:
                f.write(tail)
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(str(x) for x in a)))
    except OSError:
        pass


# ----- a long-lived loop never dies of one bad turn, and a thread that dies is seen (memory/gotchas.md): on
# 2026-12-22 one exception in the poll loop ended it under pythonw without a word, and nothing moved for hours -----
LOOP_LOG_EVERY = 60     # seconds: the same failure (loop, file, line, kind) is written to panel.log at most this often
LOOP_SLOW_AFTER = 20    # failures in a row before a loop waits longer between its turns (LoopGuard.slow())
WATCH_EVERY = 5         # seconds between the watchdog's looks at the named threads (Watchdog)
RESTART_QUIET = 60      # seconds a restarted thread must run before dying again lets it start once more
KEPT_PROCS = []         # callbacks of a thread the watchdog started again, never freed (follow_front())


class LoopGuard:
    """One turn of a long-lived loop, or one call of a hook's callback: `with guard:` around it. An Exception (never
    SystemExit, KeyboardInterrupt or another BaseException) is kept from ending the loop: its traceback goes to
    panel.log with the loop's name, the same failure site at most once per LOOP_LOG_EVERY with a count of those not
    written, and the loop waits its usual interval (`every`; 0 for a callback: no wait) before its next turn. After
    LOOP_SLOW_AFTER failures in a row it keeps going at a slower interval (slow()), said once, and says when a turn
    goes through again."""

    def __init__(self, name, every, log=None, clock=time.time, sleep=time.sleep):
        self.name, self.every, self.clock, self.sleep = name, every, clock, sleep
        self.log = log or (lambda text: append_log(PANEL_LOG, text))
        self.row, self.sites, self.lock = 0, {}, threading.Lock()  # sites: key -> [last written, not written since]

    def slow(self):
        """The interval while failing LOOP_SLOW_AFTER times in a row: ten times the usual, at least 2 s, at most a
        minute (or the usual interval when that is longer)."""
        return min(max(self.every * 10, 2.0), max(self.every, 60.0))

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        if kind is None:
            self.ok()
            return False
        if not issubclass(kind, Exception):
            return False
        self.failed(kind, exc, tb)
        if self.every:
            self.sleep(self.slow() if self.row >= LOOP_SLOW_AFTER else self.every)
        return True

    def ok(self):
        with self.lock:
            if self.row >= LOOP_SLOW_AFTER:
                self.log("loop %s works again after %d failures in a row; back to every %g s"
                         % (self.name, self.row, self.every))
            self.row = 0

    def failed(self, kind=None, exc=None, tb=None):
        """Notes one failure (the one being handled when called without arguments, as from a handle_error())."""
        if kind is None:
            kind, exc, tb = sys.exc_info()
        import traceback
        where = traceback.extract_tb(tb)[-1] if tb else None
        at = "%s:%s in %s" % (os.path.basename(where.filename), where.lineno, where.name) if where else "?"
        what = "%s: %s" % (kind.__name__, str(exc)[:300])
        with self.lock:
            self.row += 1
            now, key = self.clock(), (at, kind.__name__)
            site = self.sites.get(key)
            if site is None:  # first time here: the whole traceback
                self.sites[key] = [now, 0]
                self.log("loop %s failed: %s at %s; it goes on\n%s" % (
                    self.name, what, at, "".join(traceback.format_exception(kind, exc, tb)).rstrip()))
            elif now - site[0] >= LOOP_LOG_EVERY:
                self.log("loop %s failed again: %s at %s; %d more since the last line" % (self.name, what, at, site[1]))
                site[0], site[1] = now, 0
            else:
                site[1] += 1
            if self.row == LOOP_SLOW_AFTER:
                self.log("loop %s failed %d times in a row; it now waits %g s between turns until one goes through"
                         % (self.name, self.row, self.slow()))


def guarded(guard, fn):
    """fn called under the guard (a hook's callback: no wait after a failure, nothing returned from one)."""
    def call(*a):
        with guard:
            return fn(*a)
    return call


class Watchdog:
    """The panel's named long-lived threads, looked at every WATCH_EVERY (loop()). One that died of an exception
    outside its guarded turn is said once in panel.log with its traceback and started once more; dying again within
    RESTART_QUIET of that restart, it stays down and the log says so. One that returned is said once, never restarted
    (it ended on purpose: no Pillow for the halos, no shell hook). stopped (set at quit) ends all of it."""

    def __init__(self, log=None, clock=time.time):
        self.log = log or (lambda text: append_log(PANEL_LOG, text))
        self.clock, self.named, self.stopped = clock, {}, False

    def start(self, name, target, *args):
        """target(*args) on a thread of its own, watched under name."""
        e = self.named[name] = {"target": target, "args": args, "tb": None, "restarted": 0.0, "done": False}
        e["thread"] = threading.Thread(target=self.run, args=(name, e), name=name, daemon=True)
        e["thread"].start()

    def adopt(self, name, target, *args):
        """target(*args) on the calling thread (the poll loop, on pywebview's thread), watched under name; a restart
        runs it on a thread of its own."""
        e = self.named[name] = {"target": target, "args": args, "tb": None, "restarted": 0.0, "done": False,
                                "thread": threading.current_thread()}
        return self.run(name, e)

    @staticmethod
    def run(name, e):
        import traceback
        try:
            return e["target"](*e["args"])
        except Exception:
            e["tb"] = traceback.format_exc().rstrip()  # the thread ends here; check() says so

    def check(self):
        for name, e in list(self.named.items()):
            if self.stopped:
                return
            if e["done"] or e["thread"].is_alive():
                continue
            if not e["tb"]:
                e["done"] = True
                self.log("thread %s ended" % name)
            elif e["restarted"] and self.clock() - e["restarted"] < RESTART_QUIET:
                e["done"] = True
                self.log("thread %s died again within %d s of its restart; it stays down\n%s"
                         % (name, RESTART_QUIET, e["tb"]))
            else:
                self.log("thread %s died; started again\n%s" % (name, e["tb"]))
                e["tb"], e["restarted"] = None, self.clock()
                e["thread"] = threading.Thread(target=self.run, args=(name, e), name=name, daemon=True)
                e["thread"].start()

    def loop(self):
        guard = LoopGuard("watchdog", WATCH_EVERY, log=self.log)
        while not self.stopped:
            with guard:
                self.check()
                time.sleep(WATCH_EVERY)


def focus_session(s, others=()):
    """Raise the window of an open session where it was (restored if minimised). When its title shows another
    listed session's name (others: those names, through shown_name), the window is a terminal holding several
    session tabs: step through them until the one titled with this session's name is showing. Any other title
    (a new session's "✳ Claude Code", or anything else) sends no key: the window is only raised."""
    hwnd = s.get("pid") and window_of(s["pid"])
    if not hwnd:
        return False
    bring_front(hwnd)
    name = s.get("name")
    title = window_title(hwnd)
    if name and name not in title and shown_name(title) in others:
        for _ in range(20):
            if user32.GetForegroundWindow() != hwnd:
                break
            press(0x11, 0x09)  # Ctrl+Tab: next tab
            time.sleep(0.15)
            if name in window_title(hwnd):
                break
    return True


def front_state(hwnd, fg, top, title, name, shared):
    """Where a session's terminal (hwnd) stands for Send to Session to type into it, given the foreground window
    (fg), the top ordinary window (top, top_window()), its title and whether the window holds other sessions' tabs
    (shared): "" when the line can go in and the user sees it, else what is missing. The foreground alone is not
    enough: another window can cover the foreground one, and then the user sees nothing come up."""
    if fg != hwnd:
        return "it is not the window in front"
    if top != hwnd:
        return "another window covers it"
    if not CLAUDE_TITLE.match(title or ""):
        return "it shows no Claude Code tab"
    if shared and name and name not in title:
        return "another tab is showing"
    return ""


def switch_how(keys):
    """What brought a window forward, for reply-tab.log: keys is watch_clicks()'s look at SWITCH_KEYS."""
    down = lambda *ks: any(keys[k] & 0x8001 for k in ks)
    if down(0x12):
        return "alt-tab"
    if down(0x5B, 0x5C):
        return "windows-key"
    return "tab-key" if down(0x09) else "terminal-click"


def own(hwnd):
    """A window of this process: the panel, its shadow, the alert."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


TERMINAL_CLASSES = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")  # Windows Terminal, the classic console


def terminal_window(hwnd):
    """A terminal's window (Windows Terminal or a classic console), a session's or not: the band never surfaces
    over one (stay_on_screen())."""
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value in TERMINAL_CLASSES


WT_CLASS = TERMINAL_CLASSES[0]  # Windows Terminal's top-level window


def wt_window(hwnd):
    """A Windows Terminal window (a session's or not): coming to the front, it sends the others away (tidy())."""
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value == WT_CLASS


def tidy_window(hwnd, wins):
    """A terminal tidy() takes part in: every Windows Terminal window (a session's or not), and a classic console
    window (conhost) only when it shows a session (wins: the session windows), so a console the user keeps for
    anything else (a server, a build) is never minimised by the panel."""
    return wt_window(hwnd) or (hwnd in wins and class_of(hwnd) == TERMINAL_CLASSES[1])


def wt_tray_on():
    """Windows Terminal hides a minimised window in the notification area: "minimizeToNotificationArea": true, not
    commented out, in one of its settings files (the Store builds, the unpackaged one, Scoop's). Read each time it is
    asked, never cached and never a setting of ours: on, Windows Terminal takes its own minimised windows off the
    taskbar; off, they keep a taskbar button and the panel may take a session's off itself (hide_off_taskbar())."""
    la = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
    scoop = os.environ.get("SCOOP") or os.path.join(HOME, "scoop")
    files = glob.glob(os.path.join(la, "Packages", "Microsoft.WindowsTerminal*_8wekyb3d8bbwe", "LocalState",
                                   "settings.json"))
    files.append(os.path.join(la, "Microsoft", "Windows Terminal", "settings.json"))
    files += glob.glob(os.path.join(scoop, "apps", "windows-terminal*", "current", "settings", "settings.json"))
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                if re.search(r'(^|[{,])\s*"minimizeToNotificationArea"\s*:\s*true', fh.read(), re.M):
                    return True
        except OSError:
            pass
    return False


def terminal_states(wins=()):
    """Every top-level terminal window tidy() takes part in (tidy_window()): [(window, visible, minimised, cloaked)]."""
    out = []
    wins = set(wins)

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(h, _):
        if tidy_window(h, wins):
            cloaked = ctypes.c_int(0)
            dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED: another virtual desktop
            out.append((h, bool(user32.IsWindowVisible(h)), bool(user32.IsIconic(h)), bool(cloaked.value)))
        return True
    user32.EnumWindows(each, 0)
    return out


def to_tidy(front, states):
    """The terminal windows to minimise now that front is in front: every other one showing on this desktop
    (visible, not minimised, not cloaked). front itself never; one already minimised never (SW_MINIMIZE to a window
    hidden in the notification area puts it on the taskbar)."""
    return [h for h, shown, iconic, cloaked in states if h != front and shown and not iconic and not cloaked]


def off_taskbar(iconic, visible, is_wt, tray_on):
    """A session window being minimised is taken off the taskbar once it is minimised and still has its button
    (visible), unless it is a Windows Terminal window while Windows Terminal takes its own minimised windows off
    (tray_on: "minimizeToNotificationArea"), which is then its own doing."""
    return bool(iconic and visible and not (is_wt and tray_on))


def top_window():
    """The window on top of the ordinary (not topmost) windows, leaving out this process's own: the one the user
    sees in front. Hidden, cloaked (a background UWP frame), minimised and empty windows do not count."""
    h = user32.GetTopWindow(None)
    while h:
        r = wt.RECT()
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
        if (user32.IsWindowVisible(h) and not cloaked.value and not user32.IsIconic(h) and not own(h)
                and not user32.GetWindowLongW(h, -20) & 0x8  # WS_EX_TOPMOST: the taskbar, the alert
                and user32.GetWindowRect(h, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top):
            return h
        h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
    return None


def cloaked(hwnd):
    """DWM keeps the window out of sight (another virtual desktop, a background UWP frame)."""
    c = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(c), 4)  # DWMWA_CLOAKED
    return bool(c.value)


def window_rect(hwnd):
    """The window's rectangle (left, top, right, bottom), physical pixels; None when it cannot be read."""
    r = wt.RECT()
    return (r.left, r.top, r.right, r.bottom) if user32.GetWindowRect(hwnd, ctypes.byref(r)) else None


def window_box(hwnd):
    """What of the window the user sees: DWM's frame bounds, without the invisible resize borders that reach a few
    pixels past a window's edges (a window beside the panel must not count as covering it); else its rectangle."""
    r = wt.RECT()
    if not dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):  # DWMWA_EXTENDED_FRAME_BOUNDS
        return (r.left, r.top, r.right, r.bottom)
    return window_rect(hwnd)


def region_box(hwnd):
    """The bounding box of the window's region (SetWindowRgn: the top dock's strip and what is open under it), in
    window coordinates; None when it has none."""
    r = wt.RECT()
    return (r.left, r.top, r.right, r.bottom) if user32.GetWindowRgnBox(hwnd, ctypes.byref(r)) in (2, 3) else None


def cursor_at():
    """The pointer's position, physical pixels; None when it cannot be read (a secure desktop: the lock screen)."""
    pt = wt.POINT()
    return (pt.x, pt.y) if user32.GetCursorPos(ctypes.byref(pt)) else None


def window_at(pt):
    """The top-level window the user sees at a point: the root of WindowFromPoint (a page's WebView2 child windows
    give their top-level window); None when there is none."""
    h = user32.WindowFromPoint(wt.POINT(*pt))
    return user32.GetAncestor(h, 2) if h else None  # GA_ROOT


# Following the foreground window: a WinEvent hook (no polling) tells the panel each time another window comes to
# the front, so it knows which window was in front before a click on the panel took the foreground, and can stay
# over a session's own window.
WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)
SetWinEventHook = ctypes.WINFUNCTYPE(wt.HANDLE, wt.DWORD, wt.DWORD, wt.HMODULE, WINEVENTPROC, wt.DWORD, wt.DWORD,
                                     wt.DWORD)(("SetWinEventHook", user32))
user32.UnhookWinEvent.argtypes = [wt.HANDLE]
user32.GetTopWindow.restype = user32.GetWindow.restype = wt.HWND
user32.GetTopWindow.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]


# ---------- hide, delete, close ----------
def load_hidden():
    try:
        return set(json.load(open(HIDDEN_FILE, encoding="utf-8")))
    except Exception:
        return set()


def save_hidden(hidden):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        json.dump(sorted(hidden), open(HIDDEN_FILE, "w", encoding="utf-8"))
    except Exception:
        pass


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wt.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_void_p)]


def recycle(paths):
    """Move files and folders to the Recycle Bin, so a deletion can be undone."""
    buf = ctypes.create_unicode_buffer("\0".join(paths) + "\0\0")
    op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(buf, ctypes.c_void_p), None,
                         0x40 | 0x10 | 0x04 | 0x400, False, None, None)  # FO_DELETE; ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI
    return shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def session_files(s):
    """What makes up the session in ~/.claude: the transcript, its folder (subagents, large tool
    results) and its file-history snapshots. Nothing in the project folder."""
    out = [s["path"]]
    side = s["path"][:-len(".jsonl")]
    if os.path.isdir(side):
        out.append(side)
    history = os.path.join(CLAUDE, "file-history", s["id"])
    if os.path.isdir(history):
        out.append(history)
    return out


def close_session(s):
    """Close an open session: its window when it shows nothing else, otherwise end the process."""
    pid = s.get("pid")
    if not pid:
        return False
    hwnd = window_of(pid)
    others = [o for o in running().values() if o.get("pid") != pid]
    shared = hwnd and any(window_of(o["pid"]) == hwnd for o in others)
    if hwnd and not shared:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True
    h = kernel32.OpenProcess(0x0001, False, int(pid))  # PROCESS_TERMINATE
    if not h:
        return False
    ok = kernel32.TerminateProcess(h, 1)
    kernel32.CloseHandle(h)
    return bool(ok)


# ---------- back to Claude after a GLM or Codex fallback ----------
# glm-fallback.py records every session it moves to GLM or Codex in RETURN_DIR/<session>.json ("via"). Once
# Claude's limit has reset and GLM or Codex sits idle, the panel asks, in the fallback's own themed window
# (glm-fallback.py --ask-return), whether to continue it with Claude. On Continue it resumes the session with
# Claude in a new window (from Codex with the record of what happened there as its first prompt) and closes
# the GLM or Codex window only once Claude holds the session. The record is a file, so a restart of the panel
# loses nothing; the answer comes back as a file beside it for the same reason. Since 2026-11-18 the record lives
# until a Claude process holds the session again (or the transcript is gone): Not Now and a closed GLM or Codex
# window keep it, the card says "on GLM" / "on Codex" and offers Back to Claude, and every way back resumes with
# --model and, from Codex, carries the record in exactly once (here, or glm-fallback.py's --carry hook).
RETURN_DIR = os.path.join(CLAUDE, "state", "glm-return")
FALLBACK = (os.path.join(os.path.dirname(os.path.abspath(__file__)), "glm-fallback.py"),  # run from the repo
            os.path.join(CLAUDE, "hooks", "glm-fallback.py"))                             # installed
ASK_AGAIN = 30 * 60    # seconds after Not Now before the one further question
IDLE_FOR = 4           # seconds GLM or Codex must stay idle, so a pause between two steps of a turn is no end
START_WAIT = 90        # seconds for the new Claude window to hold the session; after that GLM/Codex is left as it is
CODEX_EXES = ("codex.exe", "node.exe")  # codex.cmd -> node codex.js -> codex.exe under the Codex console
VIA = {"glm": "GLM", "codex": "Codex", "api": "API credit"}
CLAIM_KEEP = 7 * 24 * 3600  # seconds a claim on a carried Codex record is kept (glm-fallback.py claim())


def fallback():
    """glm-fallback.py loaded as a module (its helpers for the Codex way back); None if it is missing."""
    script = next((f for f in FALLBACK if os.path.exists(f)), None)
    if not script:
        return None
    spec = importlib.util.spec_from_file_location("glm_fallback", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def resume_claude(rec, title, model, prompt=None):
    """claude --resume on the session in a new console in its folder, on `model` (Claude Code would resume on
    the model the last turn used: GLM's, which Anthropic refuses). A first prompt (the Codex record, many lines)
    cannot pass through cmd, so claude.exe is started straight with it as one argument; a claude that is a
    .cmd gets a one-line prompt pointing at the record written to a file instead."""
    skip = " --dangerously-skip-permissions" if rec.get("skip") else ""
    cmd = "claude --resume %s --model %s%s" % (rec["session"], model, skip)
    s = {"id": rec["session"], "cwd": rec["cwd"], "distro": None, "title": title}
    if prompt is None:
        return open_session(s, cmd)
    exe = shutil.which("claude")
    if exe and exe.lower().endswith(".exe"):
        argv = [exe, "--resume", rec["session"], "--model", model] + (["--dangerously-skip-permissions"] if skip else [])
        trust_folder(rec["cwd"])
        return subprocess.Popen(argv + [prompt], cwd=rec["cwd"], creationflags=CREATE_NEW_CONSOLE, env=clean_env())
    path = os.path.join(rec["cwd"], "codex-record_%s.md" % time.strftime("%Y-%m-%d_%H%M"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(prompt)
    return open_session(s, cmd + ' "While Claude\'s limit was out, this session continued in Codex. '
                                 'What happened there is in %s. Read it, then continue from where Codex stopped."' % path)


def read_record(path):
    """A way-back record, or None when it is gone, half written or foreign."""
    try:
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
        rec.setdefault("console", rec.get("glm_cmd"))  # a record written before Codex joined (2026-11-17)
        rec["session"], rec["console"], rec["resets_at"]
        return rec
    except Exception:
        return None


def console_alive(rec):
    """The GLM or Codex console the record names still runs (not a later process that got its number)."""
    return bool(rec.get("console")) and alive(rec["console"]) and (
        rec.get("console_born") is None or born(rec["console"]) == rec["console_born"])


def resume_cmd(s):
    """The resume a card starts: plain, or with --model when the transcript's last assistant turn was not a Claude
    model (left on GLM by any route), since Claude Code resumes on that model and Anthropic answers 404."""
    fb = fallback()
    model = fb.resume_model(s.get("path")) if fb else None
    return RESUME % s["id"] + (" --model %s" % model if model else "")


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE


ntdll = ctypes.WinDLL("ntdll")
ntdll.NtQuerySystemInformation.restype = ctypes.c_long
_proc_buf = [None, threading.Lock()]  # the buffer the process list is read into, kept (some 1 MB), and its lock


def procs_nt():
    """procs() from one NtQuerySystemInformation(SystemProcessInformation) call, None when it cannot be read (then the
    Toolhelp snapshot). Measured 2026-12-28 with 600 processes: 16 ms of CPU against the snapshot's 36, which it
    builds from the same call and then hands over one entry per call. 64-bit layout of SYSTEM_PROCESS_INFORMATION:
    ImageName (UNICODE_STRING) at 0x38, UniqueProcessId at 0x50, InheritedFromUniqueProcessId at 0x58."""
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return None
    with _proc_buf[1]:
        buf, got = _proc_buf[0], wt.ULONG()
        for _ in range(4):
            if buf is None or len(buf) < got.value + 65536:
                buf = _proc_buf[0] = ctypes.create_string_buffer(max(got.value * 2, 1 << 20))
            r = ntdll.NtQuerySystemInformation(5, buf, len(buf), ctypes.byref(got)) & 0xFFFFFFFF
            if r == 0:
                break
            if r != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH: a larger buffer, else give up
                return None
        else:
            return None
        data, base = buf.raw[:got.value], ctypes.addressof(buf)
    out, at = {}, 0
    try:
        while True:
            nxt = struct.unpack_from("<I", data, at)[0]
            ln, ptr = struct.unpack_from("<H6xQ", data, at + 0x38)
            pid, parent = struct.unpack_from("<QQ", data, at + 0x50)
            out[pid] = (parent, data[ptr - base:ptr - base + ln].decode("utf-16-le") if ptr and ln else
                        "[System Process]" if not pid else "")
            if not nxt:
                return out
            at += nxt
    except (struct.error, UnicodeDecodeError):
        return None


def procs():
    """{pid: (parent pid, exe name)} for every running process: procs_nt(), else one Toolhelp snapshot."""
    got = procs_nt()
    if got is not None:
        return got
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    out = {}
    if not snap or snap == wt.HANDLE(-1).value:
        return out
    e = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    more = kernel32.Process32FirstW(snap, ctypes.byref(e))
    while more:
        out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
        more = kernel32.Process32NextW(snap, ctypes.byref(e))
    kernel32.CloseHandle(snap)
    return out


def born(pid):
    """A process's creation time (FILETIME as an int), None if it cannot be read; with alive() it tells a
    process from a later one that got the same number."""
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    t = [wt.FILETIME() for _ in range(4)]
    got = kernel32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    kernel32.CloseHandle(h)
    return (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if got else None


def cpu_seconds(pid):
    """A process's CPU time so far (kernel and user, in s), None if it cannot be read."""
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    t = [wt.FILETIME() for _ in range(4)]
    got = kernel32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    kernel32.CloseHandle(h)
    return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) / 1e7 for x in t[2:]) if got else None


def runs_under(pid, root, par):
    """pid is root or started under it (cmd -> glm.cmd -> claude.cmd -> node is a few levels down)."""
    for _ in range(12):
        if not pid:
            return False
        if pid == root:
            return True
        pid = par.get(pid)
    return False


def end_tree(root, par):
    """End a console's process and everything started under it, the deepest first, the console's own process
    last with exit code 0: Windows Terminal then closes its tab (it keeps a tab whose process failed open) and
    a plain console window closes once nothing is attached to it. Never WM_CLOSE: under Windows Terminal the
    console's window is the terminal's own, and closing it would close every tab in it."""
    kids = {}
    for p, pp in par.items():
        kids.setdefault(pp, []).append(p)
    order, todo = [], [root]
    while todo:
        p = todo.pop(0)
        start = born(p)
        for k in kids.get(p, []):
            # a child is never older than its parent; an older one only inherited a reused number
            if k != root and k not in order and start and (born(k) or 0) >= start:
                order.append(k)
                todo.append(k)
    for p, code in [(p, 1) for p in reversed(order)] + [(root, 0)]:
        h = kernel32.OpenProcess(0x0001, False, int(p))  # PROCESS_TERMINATE
        if h:
            kernel32.TerminateProcess(h, code)
            kernel32.CloseHandle(h)


def console_root(pid, par):
    """The first process of the console pid is attached to (the shell of its terminal tab or window, or pid itself
    when it was started straight in it): the processes attached to that console (GetConsoleProcessList), walked up
    from pid. pid itself when the console cannot be read."""
    with attached(pid) as (ok, _):
        if not ok:
            return pid
        ids = (wt.DWORD * 256)()
        n = kernel32.GetConsoleProcessList(ids, 256)
    members = {ids[i] for i in range(min(n, 256))} - {os.getpid()}
    root = pid
    for _ in range(16):
        up = par.get(root)
        if not up or up not in members or (born(up) or 0) > (born(root) or 0):
            break
        root = up
    return root


# ---------- Rename: what /rename does, done from the card (measured on 2.1.334, trials.md 2026-12-02) ----------
# /rename appends a custom-title line (the terminal's title, the card's title for a closed session) and an
# agent-name line (the session file's "name", the name on the prompt's top rule), then records the command. A running
# session keeps its name in memory and appends its own custom-title again after a turn, so a line appended from
# outside lasts only until then: an open session is renamed by typing /rename into its own prompt, a closed one by
# appending the two lines, which a resume reads.
RENAME_WAIT = 5        # seconds an open session gets to show the new name in its session file after /rename is typed
RENAME_KEYS = 0.3      # seconds between typing "/rename <name>" and its Enter (one read each, never a paste)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # its own handle: these signatures stay out of the shared one
k32.CreateFileW.restype = wt.HANDLE
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.WriteFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.CloseHandle.argtypes = [wt.HANDLE]
INVALID_HANDLE = wt.HANDLE(-1).value


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [("Left", wt.SHORT), ("Top", wt.SHORT), ("Right", wt.SHORT), ("Bottom", wt.SHORT)]


class SCREEN_INFO(ctypes.Structure):  # CONSOLE_SCREEN_BUFFER_INFO
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD), ("wAttributes", wt.WORD), ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


class KEY_EVENT(ctypes.Structure):  # KEY_EVENT_RECORD
    _fields_ = [("bKeyDown", wt.BOOL), ("wRepeatCount", wt.WORD), ("wVirtualKeyCode", wt.WORD),
                ("wVirtualScanCode", wt.WORD), ("uChar", wt.WCHAR), ("dwControlKeyState", wt.DWORD)]


class INPUT_RECORD(ctypes.Structure):
    class _Event(ctypes.Union):
        _fields_ = [("KeyEvent", KEY_EVENT), ("pad", ctypes.c_byte * 16)]
    _fields_ = [("EventType", wt.WORD), ("Event", _Event)]


k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(SCREEN_INFO)]
k32.ReadConsoleOutputCharacterW.argtypes = [wt.HANDLE, wt.LPWSTR, wt.DWORD, COORD, ctypes.POINTER(wt.DWORD)]
k32.WriteConsoleInputW.argtypes = [wt.HANDLE, ctypes.POINTER(INPUT_RECORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]


def clean_name(name):
    """A session name as /rename takes it: one line, spaces collapsed, no control characters."""
    return " ".join("".join(c for c in str(name or "") if c.isprintable() or c.isspace()).split())


def title_lines(sid, name):
    """The two lines /rename appends to the transcript, as it writes them."""
    return "".join(json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n" for o in (
        {"type": "custom-title", "customTitle": name, "sessionId": sid},
        {"type": "agent-name", "agentName": name, "sessionId": sid}))


def append_once(path, text):
    """text added at the end of path in one write, through a handle that may only append (FILE_APPEND_DATA without
    FILE_WRITE_DATA): Windows puts each write at the end of the file whole, never over what is there, and the file is
    never truncated or rewritten. A newline goes first when the file does not end with one, so the text starts a line
    of its own. True when all of it was written."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            if f.tell():
                f.seek(-1, 2)
                if f.read(1) != b"\n":
                    text = "\n" + text
    except OSError:
        return False
    data = text.encode("utf-8")
    h = k32.CreateFileW(path, 0x0004, 0x0007, None, 3, 0x80, None)  # FILE_APPEND_DATA, share all, OPEN_EXISTING
    if not h or h == INVALID_HANDLE:
        return False
    try:
        n = wt.DWORD()
        return bool(k32.WriteFile(h, data, len(data), ctypes.byref(n), None)) and n.value == len(data)
    finally:
        k32.CloseHandle(h)


def console_rows(pid):
    """The rows the console of process pid shows (a console window, or the pseudo console of a Windows Terminal tab,
    which keeps its own copy of the screen), read through that console's own screen buffer; None when it cannot be
    read. The window is not touched."""
    with attached(pid) as (ok, _):
        if not ok:
            return None
        h = k32.CreateFileW("CONOUT$", 0xC0000000, 0x0003, None, 3, 0, None)  # read/write, share, OPEN_EXISTING
        if not h or h == INVALID_HANDLE:
            return None
        try:
            info = SCREEN_INFO()
            if not k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info)):
                return None
            w = info.srWindow
            width, rows = w.Right - w.Left + 1, []
            for y in range(w.Top, w.Bottom + 1):
                buf, n = ctypes.create_unicode_buffer(width + 1), wt.DWORD()
                k32.ReadConsoleOutputCharacterW(h, buf, width, COORD(w.Left, y), ctypes.byref(n))
                rows.append(buf.value[:n.value].rstrip())
            return rows
        finally:
            k32.CloseHandle(h)


PROMPT_RULE = re.compile(r"^\s*[─━]{3,}")
PROMPT_ROW = re.compile(r"^\s*[❯>]")
# what Claude Code shows in the empty prompt of a session that has had no prompt yet; the console holds it in the
# same colours as typed text, so it is told apart by its words and by the transcript having no prompt
PLACEHOLDER = re.compile(r'^Try "[^"]*"$')


def prompt_rows(rows):
    """The rows of Claude Code's prompt box as the screen shows them, the '❯' taken off the first: the input sits
    between two rules (the top one may carry the session's name), its first row led by '❯'; the last such box on
    screen is the live one. None when no prompt box shows (a menu, a question or a dialog has its place)."""
    rows = rows or []
    for i in range(len(rows) - 1, 0, -1):
        if PROMPT_ROW.match(rows[i]) and PROMPT_RULE.match(rows[i - 1]):
            out = [PROMPT_ROW.sub("", rows[i], count=1)]
            for r in rows[i + 1:]:
                if PROMPT_RULE.match(r):
                    return out
                out.append(r)
            return None
    return None


def screen_prompt_text(rows):
    """What is typed in Claude Code's prompt as the screen shows it (prompt_rows() joined). '' for an empty prompt;
    None when no prompt box shows."""
    out = prompt_rows(rows)
    return None if out is None else " ".join(x.strip() for x in out).replace("\xa0", " ").strip()


IMAGE_MARK = re.compile(r"\[Image #(\d+)\]")
# a row that ends inside a mark ("[Image #6" with "7]" on the next row): the box wraps in the middle of it
IMAGE_CUT = re.compile(r"\[(?:I(?:m(?:a(?:g(?:e(?: (?:#\d*)?)?)?)?)?)?)?$")
PICTURE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def box_marks(rows):
    """The N of each [Image #N] in Claude Code's prompt box on this screen, in order; None when they cannot be read
    for certain: no screen, no prompt box, or a row of the box ending inside a mark (wrapped in the middle of it)."""
    box = prompt_rows(rows) if rows is not None else None
    if box is None:
        return None
    if any(IMAGE_CUT.search(r.rstrip()) for r in box[:-1]):
        return None
    return [int(n) for n in IMAGE_MARK.findall("\n".join(box))]


def new_marks(before, after):
    """The numbers in the box now that were not in it before the paste, ascending (Claude Code counts each pasted
    picture and text up within a session, so the pictures of one paste are numbered in their order). None when
    either box is unknown."""
    if before is None or after is None:
        return None
    return sorted(set(after) - set(before))


def box_numbers(before, after, count):
    """(numbers, final) for a paste of `count` pictures read in one session's box: (the count new numbers, True)
    when exactly that many are new; (None, False) while fewer are (the paste may not show yet); (None, True) when
    it cannot be certain (more new numbers than pictures: something else was pasted too; or a box unread)."""
    new = new_marks(before, after)
    if new is None:
        return None, before is None
    if len(new) == count and count:
        return new, True
    return None, len(new) > count


def pasted_pictures(text, isfile=os.path.isfile):
    """The pictures a pasted text attaches, in order: each line that is only the full path of an existing .png,
    .jpg, .gif or .webp file (quoted or not), which Claude Code takes out and shows as [Image #N]."""
    out = []
    for line in str(text or "").splitlines():
        p = line.strip()
        if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'":
            p = p[1:-1]
        if p.lower().endswith(PICTURE_EXT) and (len(p) > 2 and (p[1:3] == ":\\" or p.startswith("\\\\"))) \
                and isfile(p):
            out.append(p)
    return out


PASTED_TOKEN = re.compile(r"\[Pasted text #\d+[^\]]*\]")  # how Claude Code shows a pasted text it folds


def squeeze(text):
    """text without any whitespace: the prompt box as the screen shows it, read the same at any width (a row wrapped
    in another place by a resize is no change)."""
    return re.sub(r"\s+", "", text or "")


def paste_sign(before, after, text):
    """What shows the paste in the prompt box, squeezed: the "[Pasted text #N +M lines]" that came with it (not in
    the box before), else the pasted text's own start when the box shows it; None when the screen right after the
    paste was not read (after None) or shows neither. Pure."""
    if after is None:
        return None
    old = set(PASTED_TOKEN.findall(before or ""))
    new = [t for t in PASTED_TOKEN.findall(after) if t not in old]
    if new:
        return squeeze(new[-1])
    head = squeeze(text)[:40]
    return head if head and head in squeeze(after) else None


def paste_stands(sign, box):
    """Whether a paste still stands in the prompt box as the screen shows it (box: screen_prompt_text(), None when it
    could not be read or no prompt box shows): True, False, or None when the screen says nothing. Without a sign, any
    text in the box counts as the paste. Pure."""
    if box is None:
        return None
    return sign in squeeze(box) if sign else bool(squeeze(box))


def session_waiting(pid):
    """Whether Claude Code says, in its session file now (not as the last scan read it), that a question waits for the
    user in session pid (waitingFor, or status "waiting"). False when the file cannot be read."""
    try:
        with open(os.path.join(CLAUDE, "sessions", "%d.json" % int(pid)), encoding="utf-8") as f:
            o = json.load(f)
    except (OSError, ValueError, TypeError):
        return False
    return bool(isinstance(o, dict) and (o.get("waitingFor") or o.get("status") == "waiting"))


def paste_block(name, waiting, rows, busy):
    """Why Send to Session must not paste into a session now, or None (asked 2026-12-27: it pastes while Claude works,
    and must never type into a permission question, a question with choices or any dialog). Pure. waiting: its
    session file says a question waits; rows: its console's screen (console_rows(), None: unreadable); busy: its turn
    runs. A question with choices takes a paste as its typed answer (measured 2026-12-27, Claude Code 2.1.358,
    tools/send-working-trial.py), one Enter from being sent as the answer, so a screen with no prompt box refuses; an
    unreadable screen refuses only while the turn runs (at rest nothing opens a question by itself, as before)."""
    if waiting:
        return "%s is asking you something. Answer it there first; nothing was pasted." % name
    if rows is None:
        return ("Still working, and the screen of %s could not be checked for a question, so nothing was pasted. Send "
                "it once Claude finishes." % name) if busy else None
    if screen_prompt_text(rows) is None:
        return ("%s shows a question or a menu where its prompt goes. Answer or close it there, then press again; "
                "nothing was pasted." % name)
    return None


def key_records(text, enter=False):
    """KEY_EVENT records typing text (each UTF-16 unit pressed and released, as a keyboard's character would come),
    or one Enter."""
    recs = []
    units = [("\r", 0x0D)] if enter else [
        (chr(int.from_bytes(text.encode("utf-16-le")[i:i + 2], "little")), 0)
        for i in range(0, len(text.encode("utf-16-le")), 2)]
    for ch, vk in units:
        for down in (True, False):
            r = INPUT_RECORD()
            r.EventType = 0x0001  # KEY_EVENT
            k = r.Event.KeyEvent
            k.bKeyDown, k.wRepeatCount, k.wVirtualKeyCode, k.uChar = down, 1, vk, ch
            recs.append(r)
    return recs


def console_type(pid, text):
    """text typed into the console of process pid, then Enter after RENAME_KEYS, written into that console's own
    input (WriteConsoleInputW): it reaches that session's tab wherever its window is, with no window raised, focused
    or sent a key, and the clipboard untouched. True when every record was written."""
    for i, part in enumerate((key_records(text), key_records("", enter=True))):
        if i:
            time.sleep(RENAME_KEYS)
        with attached(pid) as (ok, _):
            if not ok:
                return False
            h = k32.CreateFileW("CONIN$", 0xC0000000, 0x0003, None, 3, 0, None)
            if not h or h == INVALID_HANDLE:
                return False
            try:
                arr, n = (INPUT_RECORD * len(part))(*part), wt.DWORD()
                if not k32.WriteConsoleInputW(h, arr, len(part), ctypes.byref(n)) or n.value != len(part):
                    return False
            finally:
                k32.CloseHandle(h)
    return True


def session_name(pid):
    """The "name" in an open session's file, ~/.claude/sessions/<pid>.json, or None."""
    try:
        with open(os.path.join(CLAUDE, "sessions", "%d.json" % int(pid)), encoding="utf-8") as f:
            return json.load(f).get("name")
    except (OSError, ValueError, TypeError):
        return None


def session_procs(sid):
    """The live processes holding a session, from ~/.claude/sessions/<pid>.json: [{"pid", "status"}]."""
    folder, out = os.path.join(CLAUDE, "sessions"), []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for n in names:
        if n.endswith(".json"):
            try:
                o = json.load(open(os.path.join(folder, n), encoding="utf-8"))
            except Exception:
                continue
            if o.get("sessionId") == sid and o.get("pid") and alive(o["pid"]):
                out.append({"pid": int(o["pid"]), "status": o.get("status") or "idle"})
    return out


# ---------- background work of an open session: child runs and subagents ----------
CLI_EXE = os.path.normcase(os.path.join(HOME, ".local", "bin", "claude.exe"))
CLI_VERSIONS = os.path.normcase(os.path.join(HOME, ".local", "share", "claude", "versions")) + os.sep
VERSION_NAME = re.compile(r"^\d+\.\d+\.\d+$")  # the files in versions/ are named by version and have no .exe
FT_EPOCH = 116444736000000000                   # 1970-01-01 as a FILETIME
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]


def image_path(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
    got = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
    kernel32.CloseHandle(h)
    return buf.value if got else None


def claude_code(pid, name):
    """The process is Claude Code's CLI, told by its full path: the desktop app's claude.exe (under WindowsApps)
    and anything else of that name are not. The name only skips the other processes cheaply."""
    if name.lower() != "claude.exe" and not VERSION_NAME.match(name):
        return False
    p = os.path.normcase(image_path(pid) or "")
    # claude.exe.old.<ms>.<pid>: a running copy that `claude update` renamed aside
    return p == CLI_EXE or p.startswith(CLI_EXE + ".old.") or p.startswith(CLI_VERSIONS)


def child_runs(live, table):
    """{session id: [run]}: every Claude Code process whose chain of parents reaches an open session's own
    process (the nearest one counts), e.g. a `claude -p` that session started through a shell. A process
    started straight under a Claude Code process without a session of its own is the CLI's helper
    (`claude mcp serve`), not a run. Each parent must be older than its child: a number Windows gave
    again to a later process breaks the chain rather than linking a stranger."""
    by_pid = {int(r["pid"]): sid for sid, r in live.items()}
    cli = {p for p, (_, name) in table.items() if claude_code(p, name)}
    out = {}
    for pid in cli:
        mine = by_pid.get(pid)
        if not mine and table[pid][0] in cli:
            continue
        cur, t = pid, born(pid)
        t0 = t  # the run's own start: the shells between it and the session may be older
        for _ in range(16):
            up = table.get(cur, (0, ""))[0]
            bu = born(up) if up else None
            if not t or not bu or bu > t:
                break
            sid = by_pid.get(up)
            if sid and sid != mine:  # the same session (GLM taking it over) is no child run
                r = live.get(mine) or {}
                out.setdefault(sid, []).append({"kind": "run", "what": os.path.basename((r.get("cwd") or "").rstrip("\\/")),
                                                "since": (t0 - FT_EPOCH) / 1e7, "pid": pid, "sid": mine,
                                                "cwd": r.get("cwd")})
                break
            cur, t = up, bu
    return out


# ---------- outside agents: another agent's CLI an open session started and is waiting on ----------
# Told by the program alone, never by a command's text: an image name, or the script a node.exe runs. A session
# hands work to Codex through the codex plugin's companion (`node codex-companion.mjs task ...`, measured
# 2026-12-03): it starts a shared app-server broker (node) that starts `codex app-server` (bash, sh, node codex.js,
# codex.exe) and that stays up idle after the task, its parent gone, so only a companion doing work counts, and
# codex.exe only while its chain still reaches the session. `task --background` runs the work in a detached
# `task-worker` whose parent has ended: the plugin's job record for it (`--job-id`) names the session it ran for.
AGENT_IMAGES = {"codex.exe": "Codex", "opencode.exe": "OpenCode", "aider.exe": "Aider"}
AGENT_SCRIPTS = ((re.compile(r"/codex-companion\.mjs$"), "Codex"), (re.compile(r"/@openai/codex/"), "Codex"),
                 (re.compile(r"/@google/gemini-cli"), "Gemini"), (re.compile(r"/@qwen-code/"), "Qwen Code"))
COMPANION_WORK = {"task", "task-worker", "review", "adversarial-review"}  # not status, result, cancel, transfer
SCRIPT_HOSTS = {"node.exe"}
CODEX_JOBS = (os.path.join(CLAUDE, "plugins", "data", "*", "state", "*", "jobs"),
              os.path.join(tempfile.gettempdir(), "codex-companion", "*", "jobs"))
ntdll = ctypes.windll.ntdll


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_void_p)]


def command_line(pid):
    """A process's command line (NtQueryInformationProcess, ProcessCommandLineInformation 60, Windows 8.1 and later),
    "" when it cannot be read."""
    if not pid:
        return ""
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        n = wt.ULONG(0)
        ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, None, 0, ctypes.byref(n))
        if not n.value or n.value > 1 << 20:
            return ""
        buf = ctypes.create_string_buffer(n.value)
        if ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, buf, n, ctypes.byref(n)) != 0:
            return ""
        us = _UNICODE_STRING.from_buffer(buf)
        return ctypes.wstring_at(us.Buffer, us.Length // 2) if us.Buffer else ""
    finally:
        kernel32.CloseHandle(h)


def agent_of(name, cmd):
    """(agent, Codex job id or None) for a process, by its image name or the script node.exe runs; None otherwise."""
    n = name.lower()
    if n in AGENT_IMAGES:
        return AGENT_IMAGES[n], None
    if n not in SCRIPT_HOSTS or not cmd:
        return None
    args = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd)][1:]
    i = next((k for k, a in enumerate(args) if not a.startswith("-")), None)
    if i is None:
        return None
    script = args[i].replace("\\", "/").lower()
    for pat, who in AGENT_SCRIPTS:
        if pat.search(script):
            if script.endswith("/codex-companion.mjs"):
                sub = args[i + 1] if len(args) > i + 1 else ""
                if sub not in COMPANION_WORK:
                    return None
                job = args[args.index("--job-id", i) + 1] if sub == "task-worker" and "--job-id" in args[i:-1] else None
                return who, job if job and re.fullmatch(r"[\w.-]+", job) else None
            return who, None
    return None


def job_session(job):
    """The Claude Code session a detached Codex task-worker runs for, from the codex plugin's job record
    (<plugin data>/state/<workspace>/jobs/<job id>.json, "sessionId"); None when there is none."""
    for d in CODEX_JOBS:
        for f in glob.glob(os.path.join(d, job + ".json")):
            try:
                with open(f, encoding="utf-8") as fh:
                    sid = json.load(fh).get("sessionId")
            except Exception:
                continue
            if sid:
                return sid
    return None


def outside_agents(live, table, cache):
    """{session id: [{"name", "since", "pid", "runs"}]}: the outside agents each open session waits on, agents that
    are not Claude (Codex, Gemini, ...), one entry per kind, the oldest start kept and its runs counted. A process
    counts while it lives and either its chain of parents reaches the session's own process (each parent older than
    its child, the nearest session winning, as child_runs()) or it is a detached Codex task-worker whose job record
    names the session; one whose parent chain passes another agent process first is part of that run, not a run of
    its own. A Claude Code run the session started (`claude -p`, child_runs()) is never one: it is the badge's.
    cache: (pid, parent, name) -> (agent, job, session of the job) or None, so a command line is read once per
    process."""
    by_pid = {int(r["pid"]): sid for sid, r in live.items()}
    out, kind = {}, {}

    def add(sid, who, since, pid):
        have = out.setdefault(sid, {})
        if who not in have:
            have[who] = {"name": who, "since": since, "pid": pid, "runs": 0}
        elif since < have[who]["since"]:
            have[who].update(since=since, pid=pid)
        have[who]["runs"] += 1
    for pid, (ppid, name) in table.items():
        n = name.lower()
        if n not in AGENT_IMAGES and n not in SCRIPT_HOSTS:
            continue
        key = (pid, ppid, n)
        if key not in cache:
            got = agent_of(name, command_line(pid) if n in SCRIPT_HOSTS else None)
            cache[key] = got and (got[0], got[1], job_session(got[1]) if got[1] else None)
        if cache[key]:
            kind[pid] = cache[key]
    for pid, got in kind.items():
        t = t0 = born(pid)
        if not t:
            continue
        cur, sid, inner = pid, None, False
        for _ in range(24):
            up = table.get(cur, (0, ""))[0]
            bu = born(up) if up else None
            if not bu or bu > t:
                break
            sid = by_pid.get(up)
            if sid:
                break
            if up in kind:
                inner = True
                break
            cur, t = up, bu
        if inner:
            continue
        sid = sid or (got[2] if got[2] in live else None)
        if sid and int(live[sid]["pid"]) != pid:
            add(sid, got[0], (t0 - FT_EPOCH) / 1e7, pid)
    for key in [k for k in cache if k[0] not in table]:
        del cache[key]
    return {sid: sorted(v.values(), key=lambda a: a["since"]) for sid, v in out.items()}


QUIET = 30 * 60  # seconds: an agent without "finished" whose transcript, and every agent's under it, has not grown
                 # this long has ended (killed, or its turn interrupted); a tool call of its own lasts at most 10 min


def subagents(s, started, cache, now=None):
    """The in-process agents (Agent/Task tool, workflow agents) of an open session that are running now.
    Claude Code writes subagents[/<subfolder>]/agent-<id>.meta.json beside the session's transcript when an
    agent starts and rewrites it with "finished": true when it ends ("stoppedByUser": true when stopped).
    Only files written since the session's process started count, so an agent cut off by a closed or
    crashed session, which never got its "finished", is not shown as running. A Workflow's agents never get
    "finished" (Claude Code 2.1.330): their run has ended once Claude Code wrote the run's record
    <session>/workflows/wf_<run>.json, which it writes once, when the run completes, fails or is killed.
    Any agent still unfinished whose transcript and those of the agents under it (parentAgentId) have not
    grown for QUIET has ended too. Each meta is read again only when its time changes; transcripts are only
    stat'ed."""
    base = os.path.join(os.path.dirname(s["path"]), s["id"])
    out, todo, now = [], [os.path.join(base, "subagents")], now or time.time()
    while todo:
        try:
            entries = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir():
                    todo.append(e.path)
                    continue
                if not e.name.endswith(".meta.json"):
                    continue
                st = e.stat()
                if st.st_mtime < started:
                    continue
                hit = cache.get(e.path)
                if not hit or hit[0] != st.st_mtime:
                    with open(e.path, encoding="utf-8") as f:
                        m = json.load(f)
                    run = not m.get("finished") and not m.get("stoppedByUser")
                    try:  # its transcript is created when it starts; the meta is rewritten at the end
                        since = os.stat(e.path[:-10] + ".jsonl").st_birthtime
                    except (OSError, AttributeError):
                        since = getattr(st, "st_birthtime", st.st_ctime)
                    hit = cache[e.path] = (st.st_mtime, run and {
                        "kind": "subagent", "what": m.get("description") or m.get("agentType") or "", "since": since,
                        "file": e.path[:-10] + ".jsonl", "use": m.get("toolUseId"), "parent": m.get("parentAgentId"),
                        "wf": wf_run(e.path), "aid": e.name[6:-10]})
                if hit[1]:
                    out.append(hit[1])
            except (OSError, ValueError, AttributeError):
                continue
    ended = {}
    for w in out:  # one stat per run
        if w["wf"] and w["wf"] not in ended:
            ended[w["wf"]] = os.path.isfile(os.path.join(base, "workflows", w["wf"] + ".json"))
    out = [w for w in out if not ended.get(w["wf"])]
    by, live = {w["aid"]: w for w in out}, set()
    for w in out:
        try:
            grown = now - os.stat(w["file"]).st_mtime < QUIET
        except OSError:
            grown = now - w["since"] < QUIET
        while grown and w and w["aid"] not in live:  # a growing agent keeps the agents above it running
            live.add(w["aid"])
            w = by.get(w["parent"])
    return [w for w in out if w["aid"] in live]


# ---------- the opened card: what a session is working on, and which prompt set each piece off ----------
# Read only for the card under the pointer (Api.peek), never on the live pass. Each reader reads one transcript
# from its end back, and keeps its answer by the file's size and time, or for good once a piece of work's prompt is
# found, so a pointer resting on a card costs one stat per file every refresh. Nothing read here is written or
# logged anywhere.
PEEK_TAIL = 262144       # bytes read from a transcript's end for its last prompt; PEEK_MORE when none is in it
PEEK_MORE = 4 * 1048576
PEEK_CHARS = 1200        # a prompt is cut here (the popover shows its first lines)
BG_TAIL = 4 * 1048576    # bytes read from a transcript's end for its background commands, as glm-fallback.py's
LATE = 20                # seconds after a session's process started: a child born later is a tool's
BG_START = re.compile(rb"running in background with ID: (\w+)")
BG_END = re.compile(rb"<task-id>(\w+)</task-id>")
KIND = {"subagent": "Agent", "run": "claude -p", "command": "Command"}  # an agent's row also gets its number


def flow_name(path, sid, run, labels, cache):
    """The name a Workflow run shows under ("Workflow audit2") and how its agents' labels read under it: when every
    label is "<name>:<rest>" with one name, that name, and each row keeps its rest; else the name of the run's
    script file (<session>/workflows/scripts/<name>-<run>.js, kept in cache once found), and rows keep their whole
    label; "" when neither is there. Returns (name, cut: whether the "<name>:" prefix is cut from each label)."""
    pre = {l.split(":", 1)[0] for l in labels}
    if len(pre) == 1 and all(":" in l for l in labels) and next(iter(pre)):
        return next(iter(pre)), True
    if run not in cache:
        tail = "-%s.js" % run
        try:
            got = [n[:-len(tail)] for n in os.listdir(os.path.join(os.path.dirname(path), sid, "workflows", "scripts"))
                   if n.endswith(tail)]
        except OSError:
            got = []
        if not got:
            return "", False
        cache[run] = got[0]
    return cache[run], False


def arrange(rows, path, sid, cache):
    """One prompt's rows as the opened card shows them, from its pieces oldest first ({kind, what, since, wf}): the
    agents of one Workflow run kept together where its first one started, under the run's name ("flow", the same on
    each; "wf": the run), numbered Agent 1, 2, ... in start order within the run; the other agents numbered so
    among themselves; claude -p runs and commands keep their kind and name."""
    blocks, runs = [], {}
    for w in rows:
        if w.get("wf"):
            if w["wf"] not in runs:
                runs[w["wf"]] = []
                blocks.append(runs[w["wf"]])
            runs[w["wf"]].append(w)
        else:
            blocks.append([w])
    out, n = [], 0
    for b in blocks:
        run = b[0].get("wf")
        if run:
            name, cut = flow_name(path, sid, run, [w["what"] for w in b], cache)
            for i, w in enumerate(b, 1):
                out.append({"kind": "%s %d" % (KIND["subagent"], i), "since": w["since"], "wf": run, "flow": name,
                            "what": w["what"].split(":", 1)[1].strip() if cut else w["what"]})
            continue
        w = b[0]
        if w["kind"] == "subagent":
            n += 1
            out.append({"kind": "%s %d" % (KIND["subagent"], n), "what": w["what"], "since": w["since"]})
        else:
            out.append({"kind": KIND[w["kind"]], "what": w["what"], "since": w["since"]})
    return out


# Claude Code (seen from 2.1.278 on) stores a pasted text inside the prompt wrapped as
# <pasted_content id="ab12">\n...\n</pasted_content id="ab12">; a prompt that starts with a paste then starts with "<"
# like its own system lines. The wrapper is the user's prompt; its words are what it holds.
PASTED = re.compile(r'<pasted_content(?: id="([^"]*)")?>\n?(.*?)\n?</pasted_content(?: id="\1")?>', re.S)


def prompt_words(t):
    """The words of a user line's text when they are a prompt: pasted blocks unwrapped, typed text around them
    kept; None for a line Claude Code writes itself in a tag (command output, a system reminder, a task's
    notification) or an empty one."""
    t = (t or "").replace("\ufeff", "").strip()
    if not t or t.startswith("<") and not t.startswith("<pasted_content"):
        return None
    return PASTED.sub(lambda m: m.group(2), t).strip() or None


def flat(t):
    """A prompt as one line of words (whitespace collapsed) cut at PEEK_CHARS; None when empty."""
    t = " ".join((t or "").replace("\ufeff", "").split())  # a prompt pasted from a file can start with a BOM
    return (t[:PEEK_CHARS - 1] + "…" if len(t) > PEEK_CHARS else t) or None


def typed_prompt(o):
    """The text of a transcript line when it is a prompt the user typed, else None: not a tool result, a meta
    line, a subagent's line, a slash command, a task notification or another tag Claude Code wraps its own
    messages in, a message from another session or an automatic continuation (their origin), nor the summary a
    compaction starts with. A prompt typed while Claude works is an attachment, queued_command from a human. What
    a hook adds to a prompt (a ":N" reply's passages) is in attachment lines of its own, never in the prompt."""
    if o.get("isMeta") or o.get("isSidechain"):
        return None
    if o.get("type") == "attachment":
        a = o.get("attachment") if isinstance(o.get("attachment"), dict) else {}
        if a.get("type") != "queued_command" or a.get("isMeta") or a.get("commandMode") not in (None, "prompt") or \
                (a.get("origin") or {}).get("kind", "human") != "human":
            return None
        o = {"type": "user", "message": {"content": a.get("prompt")}}
    if o.get("type") != "user" or o.get("toolUseResult") is not None or \
            (o.get("origin") or {}).get("kind", "human") != "human":
        return None
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
        return None
    t = text_of(o.get("message")).strip()
    if t.startswith("This session is being continued") or t.startswith("[Request interrupted"):
        return None
    return flat(prompt_words(t))


# 60,000 since 2026-12-06 (20,000 before): a sent answer quotes Claude's whole reply, and 2 of 300 measured were longer
PROMPT_FULL = 60000  # characters of a prompt the reply window can open whole (its box shows the first lines)
PASTE_OPEN = "\ue004"  # before a pasted block in prompt_text(o, marks=True)
PASTE_SHUT = "\ue005"  # after it


def prompt_text(o, marks=False):
    """The whole text of a line typed_prompt() takes, for the reply window's prompt box over an older exchange
    (asked 2026-12-06): its lines kept (runs of blank lines as one), pasted blocks unwrapped; a picture is the
    "[Image #N]" Claude Code writes in the text, or "[image]" when the text names none; a document block its title or
    "[file]" (a file named with @ is already in the text). Cut at PROMPT_FULL with "…". marks: each pasted block kept
    between PASTE_OPEN and PASTE_SHUT, so the page tells what was pasted (a Send to Session) from what was typed
    round it (agent-reply.html sentView())."""
    c = (o.get("attachment") or {}).get("prompt") if o.get("type") == "attachment" else (o.get("message") or {}).get("content")
    parts, pics = [], 0
    for b in [{"type": "text", "text": c}] if isinstance(c, str) else c if isinstance(c, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            parts.append(b.get("text") or "")
        elif b.get("type") == "image":
            pics += 1
        elif b.get("type") == "document":
            parts.append("[%s]" % (b.get("title") or "file"))
    raw = "\n".join(parts)
    t = prompt_words(raw) or ""
    if t and marks:
        t = PASTED.sub(lambda m: PASTE_OPEN + m.group(2) + PASTE_SHUT, raw.replace("\ufeff", "").strip()).strip()
    t = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", t.replace("\r\n", "\n"))
    extra = pics - len(re.findall(r"\[Image #\d+\]", t))
    if extra > 0:
        t = (t + "\n" if t else "") + " ".join(["[image]"] * extra)
    return t[:PROMPT_FULL - 1] + "…" if len(t) > PROMPT_FULL else t


def last_prompt(path, cache, queued=False):
    """The latest prompt typed in a session, {"id": its line's uuid, "text", "at"}, from the end of its transcript
    (PEEK_TAIL, then PEEK_MORE when that holds none). Kept in cache by the file's size and time. queued (the paste
    bubble's Enter, asked 2026-12-28): a prompt sent while Claude works counts from its "queue-operation" "enqueue"
    line, written at the Enter; the queued_command attachment that carries it comes only when the turn takes it in
    (measured: 0.04 s to 337 s later, median 6.5 s, after a "remove" "absorbed_mid_turn"). Both then have the id
    "queued:" + its text, so the attachment of a prompt queued before a paste is not a new prompt after it. A cache
    holds one kind only."""
    st = os.stat(path)
    key = (st.st_size, st.st_mtime)
    hit = cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    found = None
    for n in (PEEK_TAIL, PEEK_MORE):
        with open(path, "rb") as f:
            f.seek(max(0, st.st_size - n))
            tail = f.read(n)
        for line in reversed(tail.split(b"\n")):
            if b'"type":"user"' not in line and b'"queued_command"' not in line and \
                    not (queued and b'"enqueue"' in line):
                continue
            try:
                o = json.loads(line)
                if o.get("type") == "queue-operation":  # only when queued
                    c = o.get("content") if o.get("operation") == "enqueue" else None
                    t = flat(prompt_words(c)) if isinstance(c, str) else None  # a task's notification is a tag
                else:
                    t = typed_prompt(o)
            except (ValueError, AttributeError):
                continue
            if t:
                q = queued and (o.get("type") == "queue-operation" or o.get("type") == "attachment")
                found = {"id": "queued:" + t if q else o.get("uuid"), "text": t, "at": stamp(o.get("timestamp"))}
                break
        if found or n >= st.st_size:
            break
    cache[path] = (key, found)
    return found


CHAIN_STEP = 4 * 1048576   # bytes read at a time when a transcript's chain is followed from its end back
CHAIN_MAX = 256 * 1048576  # how far back from the end it is followed (transcripts reach 1 GB); older is not found
RUN_WAIT = 60              # seconds from a Bash call to the `claude -p` process it started, at the most
UUID_OF = b'"uuid":"'      # a line's own id as the file holds it ("parentUuid", "source_uuid" never match it)
STAMP = re.compile(rb'"timestamp":"([^"]+)"')


def stamp(s):
    """An ISO time of a transcript as unix seconds; 0 when there is none."""
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0


def back(f, end, stop):
    """The whole lines of an open transcript between byte offsets stop and end, newest first, as (offset, line). A
    line still being written at the end is left out, and so is one cut at stop unless stop is where it starts."""
    pos, step = end, CHAIN_STEP
    while pos > stop:
        lo = max(stop, pos - step)
        base = lo - 1 if lo else 0  # one byte before: a line starting at lo is then seen to start there
        f.seek(base)
        buf = f.read(pos - base)
        cut = buf.find(b"\n", 0, len(buf) - 1) + 1 if lo else 0  # not the newline ending the chunk: no progress
        if lo and not cut:  # one line longer than the step
            if lo == stop:
                return
            step *= 2
            continue
        parts, offs, o = buf[cut:].split(b"\n")[:-1], [], base + cut
        for line in parts:
            offs.append(o)
            o += len(line) + 1
        for o, line in zip(reversed(offs), reversed(parts)):
            yield o, line
        pos, step = base + cut, CHAIN_STEP


def chain_prompt(path, start, after=0):
    """The prompt the user typed before a piece of work began. From the transcript's end back: the first line at or
    after byte `after` that start(line) returns parsed (the tool call or result that began the work; False: give
    up), then each line's parent (parentUuid; across a compaction logicalParentUuid), as far as CHAIN_MAX from the
    end, up to the nearest line typed_prompt() takes. Only lines holding the id sought are parsed.
    (True, {"id", "text", "at"} or None) once settled; (False, end of the lines searched) while the start line is
    not written yet, so the next call searches only what came since."""
    size = os.path.getsize(path)
    want, pat, top = None, None, None
    with open(path, "rb") as f:
        for off, line in back(f, size, max(0, size - CHAIN_MAX)):
            if top is None:
                top = off + len(line) + 1
            if want is None:
                if off < after:
                    break
                o = start(line)
                if o is False:
                    return True, None
                if o is None:
                    continue
            else:
                if pat not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("uuid") != want:
                    continue
                t = typed_prompt(o)
                if t:
                    return True, {"id": want, "text": t, "at": stamp(o.get("timestamp"))}
            want = o.get("parentUuid") or o.get("logicalParentUuid")
            if not want:
                return True, None
            pat = UUID_OF + want.encode() + b'"'
    if want is not None:
        return True, None
    return False, top if top is not None else after


def blocks(line, key):
    """The parsed line and its content blocks when the line holds the bytes key and is an entry of the chain (has a
    uuid: an api-request-blob line repeats a request's tool calls without one), else (None, [])."""
    if key not in line:
        return None, []
    try:
        o = json.loads(line)
    except ValueError:
        return None, []
    if not isinstance(o, dict) or not o.get("uuid"):
        return None, []
    c = (o.get("message") or {}).get("content")
    return o, [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


def call_of(tid):
    """start() for chain_prompt(): the line holding tool call tid (an Agent/Task call, a background command)."""
    key = b'"id":"' + tid.encode() + b'"'

    def start(line):
        o, bs = blocks(line, key)
        return o if any(b.get("type") == "tool_use" and b.get("id") == tid for b in bs) else None
    return start


def workflow_of(run):
    """start() for chain_prompt(): the result line of the Workflow call that launched run (toolUseResult.runId)."""
    key = b'"runId":"' + run.encode() + b'"'

    def start(line):
        o, _ = blocks(line, key)
        r = (o or {}).get("toolUseResult")
        return o if isinstance(r, dict) and r.get("runId") == run else None
    return start


def shell_of(since):
    """start() for chain_prompt(): the Bash or PowerShell call naming claude that started a `claude -p` process
    created at since: written before it, by RUN_WAIT at the most (an older line ends the search)."""
    def start(line):
        m = STAMP.search(line)
        t = stamp(m.group(1).decode()) if m else 0
        if t and t < since - RUN_WAIT:
            return False
        if t > since + 2 or (b'"name":"Bash"' not in line and b'"name":"PowerShell"' not in line):
            return None
        o, bs = blocks(line, b'"tool_use"')
        return o if any(b.get("type") == "tool_use" and b.get("name") in ("Bash", "PowerShell") and
                        "claude" in str((b.get("input") or {}).get("command") or "").lower() for b in bs) else None
    return start


def settled(key, path, start, cache):
    """chain_prompt() with its answer kept in cache[key]: for good once settled, else searched on from where it
    stopped next time. The prompt, or None."""
    hit = cache.get(key)
    if hit and hit[0]:
        return hit[1]
    try:
        hit = cache[key] = chain_prompt(path, start, hit[1] if hit else 0)
    except OSError:
        return None
    return hit[1] if hit[0] else None


def wf_run(meta):
    """The Workflow run an agent's meta file belongs to (subagents/workflows/wf_<run>/), else None."""
    d = os.path.dirname(meta)
    run = os.path.basename(d)
    return run if run.startswith("wf_") and os.path.basename(os.path.dirname(d)) == "workflows" else None


def agent_meta(root, aid, cache):
    """(toolUseId, parentAgentId, Workflow run) of agent aid, from its meta file anywhere under the session's
    subagents folder root; kept in cache by aid (these fields never change). None when there is none."""
    if aid in cache:
        return cache[aid]
    name, todo = "agent-%s.meta.json" % aid, [root]
    while todo:
        d = todo.pop()
        p = os.path.join(d, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                m = json.load(f)
            cache[aid] = (m.get("toolUseId"), m.get("parentAgentId"), wf_run(p))
            return cache[aid]
        try:
            todo += [e.path for e in os.scandir(d) if e.is_dir()]
        except OSError:
            pass
    cache[aid] = None
    return None


def agent_trigger(path, w, cache):
    """The prompt that started a subagent: up its parentAgentId chain to the agent the session itself started (an
    agent's own transcript holds no typed prompt), then that agent's tool call, or its Workflow's launch, in the
    session's transcript, and up from there."""
    root = os.path.join(os.path.splitext(path)[0], "subagents")
    use, parent, run = w.get("use"), w.get("parent"), w.get("wf")
    for _ in range(16):
        if not parent:
            break
        m = agent_meta(root, parent, cache.setdefault("metas", {}))
        if not m:
            return None
        use, parent, run = m
    if run:
        return settled(("wf", path, run), path, workflow_of(run), cache)
    return settled(("use", path, use), path, call_of(use), cache) if use else None


def run_trigger(path, w, agents, cache):
    """The prompt that started a `claude -p` run: before the Bash call that launched it, in the session's transcript,
    or else that of the running subagent whose transcript holds the call."""
    key = ("run", path, w.get("pid"), w.get("since"))
    got = settled(key, path, shell_of(w["since"]), cache)
    if got or cache.get(("in", key)):
        return got or cache[("in", key)][0]
    for a in agents:
        try:
            with open(a["file"], "rb") as f:
                size = os.fstat(f.fileno()).st_size
                hold = any(shell_of(w["since"])(line) for _, line in back(f, size, max(0, size - PEEK_MORE)))
        except (OSError, KeyError):
            continue
        if hold:
            cache[("in", key)] = (agent_trigger(path, a, cache),)
            return cache[("in", key)][0]
    cache[("in", key)] = (None,)  # the call was written before the run started: none found now, none later
    return None


def bg_commands(path, started, cache):
    """The background commands a session started since its process did (started, unix seconds) and has not seen
    end: a tool call with run_in_background whose result says "running in background with ID: X", without a later
    <task-id>X</task-id> notification or a TaskStop of X. Subagents started in the background are left out (their
    meta files count them). [{"kind": "command", "what": description, "use": tool call id, "since": unix}], read
    from the transcript's last BG_TAIL bytes and kept in cache by the file's size and time."""
    st = os.stat(path)
    key = (st.st_size, st.st_mtime, started)
    hit = cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    with open(path, "rb") as f:
        f.seek(max(0, st.st_size - BG_TAIL))
        tail = f.read()
    calls, runs = {}, {}
    for line in tail.split(b"\n"):
        ends = BG_END.findall(line)
        if b"run_in_background" in line or b'"TaskStop"' in line or b'"KillShell"' in line or BG_START.search(line):
            try:
                o = json.loads(line)
            except ValueError:
                o = {}
            c = (o.get("message") or {}).get("content")
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict):
                    continue
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                if b.get("type") == "tool_use" and b.get("name") in ("TaskStop", "KillShell"):
                    ends += [str(inp.get(k)).encode() for k in ("task_id", "shell_id") if inp.get(k)]
                elif b.get("type") == "tool_use" and inp.get("run_in_background") and b.get("name") not in ("Agent", "Task"):
                    calls[b.get("id")] = {"what": inp.get("description") or "", "use": b.get("id")}
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                    m = BG_START.search(line)
                    try:
                        t = datetime.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).timestamp()
                    except (KeyError, ValueError, AttributeError):
                        t = 0
                    if m and t >= started:
                        runs[m.group(1)] = dict(calls[b["tool_use_id"]], kind="command", since=t)
        for x in ends:  # ids as bytes, as the patterns find them
            runs.pop(x, None)
    out = sorted(runs.values(), key=lambda w: w["since"])
    cache[path] = (key, out)
    return out


def late_child(pid, started, table):
    """The session's process has a child born more than LATE seconds after it started (a tool's, not an MCP
    server's): without one, no background command can still be running, whatever the transcript says."""
    return any(pp == pid and (born(p) or 0) > (started + LATE) * 1e7 + FT_EPOCH for p, (pp, _) in table.items())


def lasted(ts):
    d = max(0, time.time() - ts)
    if d < 60:
        return "under 1 min"
    if d < 3600:
        return "%d min" % (d // 60)
    return "%d h %d min" % (d // 3600, d % 3600 // 60)


def save_record(path, rec):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(path + ".tmp", path)


# ---------- repairing a failed Claude Code update ----------
# On Windows ~/.local/bin/claude.exe is a copy of the newest file in ~/.local/share/claude/versions, not a link.
# `claude update` replaces it while sessions run (it renames the running copy aside first; measured 2026-11-13),
# yet a background auto-update once failed with update_apply_exe_locked and left a claude.exe that would not
# start. When ~/.claude/.last-update-result.json records a failure the panel has not handled, it runs `update`
# from an intact versions file, moves claude.exe aside and reinstalls if it still does not start, and records the
# outcome. No session is closed: none has to be. A failure it cannot repair stays in the panel's bottom line.
UPDATE_RESULT = os.path.join(CLAUDE, ".last-update-result.json")   # Claude Code's own record; doctor reads it
UPDATE_SEEN = os.path.join(STATE_DIR, "update.json")               # the failure last handled, and how it went
CLI = os.path.join(HOME, ".local", "bin", "claude.exe")
VERSIONS = os.path.join(HOME, ".local", "share", "claude", "versions")
UPDATE_WAIT = 600      # seconds for one `update` or `install`; both download about 350 MB
REINSTALL = "irm https://claude.ai/install.ps1 | iex"
# the bottom note's Try Again comes first; the downloaded script only if that fails too (asked 2026-12-26)
LAST_RESORT = "If Try Again fails too, reinstall it in PowerShell: " + REINSTALL
LOCKED = (5, 32)       # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION: another program has the file open
LOCK_TRIES = 3         # a locked record is tried three times in all,
LOCK_WAIT = 2          # 2 s apart


def save_unlocked(path, rec, tries=None, wait=None):
    """save_record(), tried again while another program holds the file (a scan, an antivirus, Claude Code itself
    reading it: 2026-12-26 the success record hit WinError 5 and the warning stayed). The .tmp this call wrote is
    removed when the replace fails; the record itself is never deleted. Raises the last error after the tries."""
    tries, wait = tries or LOCK_TRIES, LOCK_WAIT if wait is None else wait
    for n in range(tries):
        made = False
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                made = True
                json.dump(rec, f)
            os.replace(path + ".tmp", path)
            return
        except OSError as e:
            if made:
                try:
                    os.remove(path + ".tmp")
                except OSError:
                    pass
            if not (isinstance(e, PermissionError) or getattr(e, "winerror", None) in LOCKED) or n == tries - 1:
                raise
            time.sleep(wait)


def plain_error(e):
    """An error for the bottom note in plain words: a file another program holds by its name, else as it is."""
    if isinstance(e, PermissionError) or getattr(e, "winerror", None) in LOCKED:
        name = os.path.basename(getattr(e, "filename2", None) or getattr(e, "filename", None) or "")
        return "another program had %s open" % name if name else "another program had a file open"
    return str(e) or type(e).__name__


def vkey(v):
    return tuple(int(x) for x in v.split("."))


def run_cli(exe, *args, wait=60):
    """Run a Claude Code executable without a window. The files in versions/ have no .exe, so the path goes in
    as the application name, which Windows takes as it is (on the command line alone it would append .exe)."""
    try:
        # stdin from NUL: the panel's own standard input is an invalid handle, which fails the start (OSError 9)
        return subprocess.run([exe] + list(args), executable=exe, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=wait, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
                              env=clean_env())
    except (OSError, subprocess.SubprocessError):
        return None


def version_of(exe):
    """The version an executable reports, or None when it does not start or prints anything else (a claude.exe
    without its payload prints the Bun runtime's own help)."""
    r = run_cli(exe, "--version")
    m = r and r.returncode == 0 and re.match(r"\s*(\d+\.\d+\.\d+) \(Claude Code\)", r.stdout or "")
    return m.group(1) if m else None


def newest_intact():
    """(path, version) of the newest file in versions/ that starts and reports its own version."""
    try:
        names = [n for n in os.listdir(VERSIONS) if re.fullmatch(r"\d+\.\d+\.\d+", n)]
    except OSError:
        return None, None
    for n in sorted(names, key=vkey, reverse=True):
        p = os.path.join(VERSIONS, n)
        if version_of(p) == n:
            return p, n
    return None, None


def repair_update(failed):
    """After the failed attempt `failed` (the record, as read): (ok, message for the panel's bottom line)."""
    exe, _ = newest_intact()
    if not exe:
        return False, "Claude Code's update failed and no installed version starts. " + LAST_RESORT
    run_cli(exe, "update", wait=UPDATE_WAIT)
    if not version_of(CLI):
        exe, v = newest_intact()  # the update may have added a newer one
        if exe:
            # `install` rewrites claude.exe only when it is missing; aside under Claude Code's own backup name
            # (claude.exe.old.<ms>), which its updater clears later. A rename works even on a file still open.
            try:
                os.replace(CLI, "%s.old.%d" % (CLI, time.time() * 1000))
            except OSError:
                pass
            run_cli(exe, "install", v, wait=UPDATE_WAIT)
    now, want = version_of(CLI), failed.get("version_to")
    if not now:
        return False, "Claude Code's update failed and claude.exe does not start. " + LAST_RESORT
    if want and re.fullmatch(r"\d+\.\d+\.\d+", want) and vkey(now) < vkey(want):
        return False, "Claude Code could not update to %s; %s still works and tries again by itself." % (want, now)
    # the update is in: a success record in Claude Code's own format, so `claude doctor` stops reporting the failure
    save_unlocked(UPDATE_RESULT, {"timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z"), "path": "native", "outcome": "success", "status": "success",
        "version_from": failed.get("version_from"), "version_to": now, "error_code": None})
    return True, "Repaired Claude Code's failed update: %s runs." % now


# ---------- placement: over the right or the top edge, without taking any screen space ----------
class COPYDATASTRUCT(ctypes.Structure):
    _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wt.DWORD), ("lpData", ctypes.c_void_p)]


class APPBARDATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uCallbackMessage", wt.UINT),
                ("uEdge", wt.UINT), ("rc", wt.RECT), ("lParam", wt.LPARAM)]


class Edge:
    """The panel sits over the right edge of the work area like any other window: desktop
    icons and maximised windows keep their place, and an active window simply covers it.
    It used to reserve the edge as an AppBar; registering and removing one once at start
    makes Windows drop any edge an older, killed copy of the panel left reserved."""

    def __init__(self, hwnd, screen=None):
        abd = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA), hWnd=hwnd, uEdge=2)
        shell32.SHAppBarMessage(0, ctypes.byref(abd))  # ABM_NEW
        shell32.SHAppBarMessage(1, ctypes.byref(abd))  # ABM_REMOVE
        self.screen = screen  # the device name of the display it was last dropped on ("screen" in options.json)

    def monitor(self):
        """The display it docks on (pick_monitor(): the one it was dropped on while attached, else the primary), as
        monitor_info() gives it; read afresh each time, so a display unplugged, a resolution, a scale or a taskbar
        changed is followed. Without any display read: the primary work area at 100 %."""
        m = pick_monitor(monitors(), self.screen)
        if m:
            return m
        work = wt.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
        return None, work, work, "", True

    def work(self):
        return self.monitor()[2]

    def scale(self):
        return monitor_scale(self.monitor()[0])

    def zoom(self, dock):
        """The zoom of the panel's page: 1, except on top when the work area is narrower than TOP_MIN at its display's
        scale (fit_zoom()): the strip is then drawn smaller, never cut off."""
        if dock != "top":
            return 1.0
        mon, _, work, _, _ = self.monitor()
        return fit_zoom(monitor_scale(mon), (TOP_MIN, None), (work.right - work.left, 0))

    def page_scale(self, dock):
        """CSS px of the panel's page to physical px on its display: the display's scale times the page's zoom."""
        return self.scale() * self.zoom(dock)

    def place(self, dock):
        """The window's rectangle for a dock, in physical pixels on its display: a column down the right edge of the
        work area (the taskbar on any edge left out), or the work area's full width at its top edge, as tall as the
        strip plus the room its menus open in (the window region hides that room), that room no taller than the work
        area leaves; sized for that display's scale."""
        mon, _, work, _, _ = self.monitor()
        scale = monitor_scale(mon)
        if dock == "top":
            scale *= self.zoom(dock)
            return (work.left, work.top, work.right - work.left,
                    min(int(round((STRIP + DROP_ROOM) * scale)), work.bottom - work.top))
        width = int(round(WIDTH * scale))
        return work.right - width, work.top, width, work.bottom - work.top

    def release(self):
        pass


# ---------- the top strip's drop shadow ----------
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
# bound as prototypes of their own, so the argtypes pystray sets on the shared user32 functions never clash
DefWindowProc = WNDPROC(("DefWindowProcW", user32))
CreateWindowEx = ctypes.WINFUNCTYPE(wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)(
    ("CreateWindowExW", user32))
CreateDIBSection = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.HDC, ctypes.c_void_p, wt.UINT,
                                      ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD)(("CreateDIBSection", gdi32))
UpdateLayeredWindow = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.HDC, ctypes.c_void_p, ctypes.c_void_p, wt.HDC,
                                         ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD)(
    ("UpdateLayeredWindow", user32))
SelectObject = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.HDC, ctypes.c_void_p)(("SelectObject", gdi32))
CreateCompatibleDC = ctypes.WINFUNCTYPE(wt.HDC, wt.HDC)(("CreateCompatibleDC", gdi32))
DeleteDC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HDC)(("DeleteDC", gdi32))
GetDC = ctypes.WINFUNCTYPE(wt.HDC, wt.HWND)(("GetDC", user32))
ReleaseDC = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HWND, wt.HDC)(("ReleaseDC", user32))
SHADE_RGB = (0, 0, 0)     # black, not Spark's navy: over a dark window the navy turned the shadow bluish, lighter
                          # than what lay under it; a shadow may only darken
SHADE_PEAK = 0.30         # its opacity right at the strip's edge; it fades to nothing SHADE px below
# the page's elevation shadow, --shadow-pop in agent-panel.html (0 10px 30px at 16 %; tools/test-servers.py keeps them
# equal), drawn by the Shade round what the page lifts under the strip (the open Servers section), since the window
# region cuts off a CSS shadow there; black like the strip's, as a shadow may only darken
LIFT_Y, LIFT_BLUR, LIFT_PEAK = 10, 30, 0.16


def lift_paint(w, s, holes, lifts):
    """The Shade's picture when the page lifts something under the strip: (height, premultiplied BGRA bytes,
    top-down) for a w px wide window whose top is the strip's bottom edge. The strip's band as draw() makes it, and
    round each lifted rect ([x, y, w, h, radius], css px, window-relative) --shadow-pop: LIFT_PEAK strong, LIFT_Y
    lower, blurred LIFT_BLUR (Gaussian, sigma half of it); clear over every open rect (holes). Pillow does the blur."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    top, band = STRIP * s, max(1, int(round(SHADE * s)))
    reach = int(math.ceil(3 * LIFT_BLUR / 2 * s)) + int(round(LIFT_Y * s))
    h = max(band, int(math.ceil(max((ly + lh) * s for _, ly, _, lh, _ in lifts) + reach - top)))
    alpha = Image.new("L", (w, h), 0)
    for j in range(band):
        alpha.paste(int(round(255 * SHADE_PEAK * (1 - (j + 0.5) / band) ** 2)), (0, j, w, j + 1))
    for lx, ly, lw, lh, rad in lifts:
        x0, y0 = int(lx * s) - reach, int(ly * s - top) - reach  # its patch on the canvas, reach past every side
        pw, ph = int(math.ceil(lw * s)) + 2 * reach, int(math.ceil(lh * s)) + 2 * reach
        patch = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(patch).rounded_rectangle(
            (reach, reach + int(round(LIFT_Y * s)), pw - reach - 1, ph - reach - 1 + int(round(LIFT_Y * s))),
            radius=int(round(rad * s)), fill=int(round(255 * LIFT_PEAK)))
        patch = patch.filter(ImageFilter.GaussianBlur(LIFT_BLUR / 2 * s))
        under = Image.new("L", (w, h), 0)
        under.paste(patch, (x0, y0))
        alpha = ImageChops.screen(alpha, under)
    clear = Image.new("L", (w, h), 0)
    for hx, hy, hw, hh, rad in holes:
        ImageDraw.Draw(clear).rounded_rectangle(
            (int(hx * s), int(hy * s - top), int(round((hx + hw) * s)) - 1, int(round((hy + hh) * s - top)) - 1),
            radius=int(round(rad * s)), fill=255)
    alpha.paste(0, mask=clear)
    zero = Image.new("L", (w, h), 0)
    return h, Image.merge("RGBA", (zero, zero, zero, alpha)).tobytes()  # black: premultiplied, B G R are 0


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class Shade:
    """The drop shadow under the top strip. WebView2 draws no see-through pixels, so the shadow is a window of
    its own: layered with per-pixel alpha (UpdateLayeredWindow), so whatever is below shows through it;
    click-through (WS_EX_TRANSPARENT), never activated (WS_EX_NOACTIVATE), out of the taskbar and Alt+Tab
    (WS_EX_TOOLWINDOW). It is owned by the panel, so it rises and sinks with it; an owned window sits above its
    owner, so where the panel has something open under the strip (a menu, the hidden list) the shadow leaves
    those pixels clear, and it looks as if it lay under the panel. Its own thread creates it and pumps its
    messages."""

    CLASS, TITLE = "ClaudePlusFAAgentPanelShadow", "Field Agents Shadow"
    EX = 0x80000 | 0x20 | 0x80 | 0x8000000  # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE

    def __init__(self, owner):
        self.owner, self.hwnd, self.lock = owner, None, threading.Lock()
        self.shown, self.drawn = False, None
        up = threading.Event()
        threading.Thread(target=self.loop, args=(up,), daemon=True).start()
        up.wait(5)

    def loop(self, up):
        try:
            self.proc = WNDPROC(self.wndproc)  # kept alive with the window
            inst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW(lpfnWndProc=self.proc, hInstance=inst, lpszClassName=self.CLASS)
            user32.RegisterClassW(ctypes.byref(wc))
            # EX (layered, click-through, a tool window, never activated); WS_POPUP
            self.hwnd = CreateWindowEx(self.EX, self.CLASS, self.TITLE, 0x80000000, 0, 0, 1, 1, self.owner, None,
                                       inst, None)
        finally:
            up.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def wndproc(self, h, m, w, l):
        return DefWindowProc(h, m, w, l)

    def set(self, place, holes=(), scale=1.0, lifts=()):
        """place: (x, y, width) on screen of the strip's bottom edge, or None to hide the shadow. holes: what the
        panel has open under the strip, as the page reports it ([x, y, w, h, radius], css px, window-relative);
        lifts: those of them that also cast the page's elevation shadow (lift_paint())."""
        with self.lock:
            if not self.hwnd:
                return
            if place is None:
                if self.shown:
                    user32.ShowWindow(self.hwnd, 0)  # SW_HIDE
                    self.shown = False
                return
            key = (tuple(place), tuple(tuple(h) for h in holes), scale, tuple(tuple(h) for h in lifts))
            if key != self.drawn:
                if not (lifts and self.lifted(place, holes, scale, lifts)):
                    self.draw(place, holes, scale)
                self.drawn = key
            if not self.shown:
                user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
                self.shown = True

    def lifted(self, place, holes, s, lifts):
        """The strip's band and the lifted rects' shadow in one picture (lift_paint()); False when Pillow is missing
        or the drawing fails, so the band alone is drawn."""
        try:
            h, bits = lift_paint(place[2], s, holes, lifts)
        except Exception as e:
            append_log(PANEL_LOG, "lift shadow: %s" % type(e).__name__)
            return False
        self.push(place[0], place[1], place[2], h, bits)
        return True

    def draw(self, place, holes, s):
        x, y, w = place
        h = max(1, int(round(SHADE * s)))
        r, g, b = SHADE_RGB
        rows = []
        for j in range(h):
            # darkest at the strip's edge, easing out to nothing; premultiplied by alpha, as ULW_ALPHA needs
            a = SHADE_PEAK * (1 - (j + 0.5) / h) ** 2
            row = bytearray(bytes((round(b * a), round(g * a), round(r * a), round(255 * a))) * w)
            mid = STRIP * s + j + 0.5  # this row's centre, in the panel window's pixels
            for hx, hy, hw, hh, rad in holes:
                x0, y0, x1, y1, rr = hx * s, hy * s, (hx + hw) * s, (hy + hh) * s, rad * s
                if not y0 <= mid < y1:
                    continue
                dy = max(y0 + rr - mid, mid - (y1 - rr), 0)  # how far into a rounded corner this row is
                inset = rr - max(rr * rr - dy * dy, 0) ** 0.5 if dy else 0
                c0, c1 = max(int(x0 + inset), 0), min(int(round(x1 - inset)), w)
                if c1 > c0:
                    row[c0 * 4:c1 * 4] = bytes((c1 - c0) * 4)
            rows.append(bytes(row))
        self.push(x, y, w, h, b"".join(rows))

    def push(self, x, y, w, h, bits, alpha=255):
        """Puts w x h premultiplied BGRA pixels (top-down) on screen at x, y as the window's picture, the whole of it
        at alpha (0 to 255) over its own."""
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=w, biHeight=-h, biPlanes=1,
                               biBitCount=32)  # top-down, BI_RGB
        screen = GetDC(None)
        mem = CreateCompatibleDC(screen)
        ptr = ctypes.c_void_p()
        bmp = CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(ptr), None, 0)
        ctypes.memmove(ptr, bits, len(bits))
        old = SelectObject(mem, bmp)
        blend = BLENDFUNCTION(0, 0, alpha, 1)  # AC_SRC_OVER, the whole faded by alpha, AC_SRC_ALPHA
        UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(w, h)), mem,
                            ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2)  # ULW_ALPHA
        SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        DeleteDC(mem)
        ReleaseDC(None, screen)

    def close(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE: destroyed on its own thread


def next_active(start, skip=None):
    """The window Windows would have activated below start: the first under it in the z-order that can take the
    foreground (shown, enabled, not minimised, cloaked, a tool window or WS_EX_NOACTIVATE, not this process's, not
    skip); None when there is none."""
    h = user32.GetWindow(start, 2)  # GW_HWNDNEXT
    while h:
        ex = user32.GetWindowLongW(h, -20)
        if (h != skip and not own(h) and user32.IsWindowVisible(h) and user32.IsWindowEnabled(h)
                and not user32.IsIconic(h) and not cloaked(h) and not ex & (0x80 | 0x08000000)):
            return h
        h = user32.GetWindow(h, 2)
    return None


# ---------- Show Desktop: its button, Win+D, Win+M, the peek click on Windows 11 ----------
DESKTOP_CLASSES = ("Progman", "WorkerW")  # the shell's desktop: Progman holds the icons, a WorkerW the wallpaper
SHOW_DESKTOP_BUTTON = "TrayShowDesktopButtonWClass"  # Windows 10's Show desktop button at the taskbar's right end
DESK_FRONT = DESKTOP_CLASSES + ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")  # in front after it: the z-order is read
DESK_WAIT = 1.5  # s after a press of Show Desktop in which a minimise, or the desktop raised, is taken as its doing
DESK_LOOKS = (0.03, 0.05, 0.1, 0.15, 0.25, 0.4, 0.5)  # s between the looks at the z-order after a press or the desktop


def desk_keys(state=None):
    """"win+d" or "win+m" while a Windows key and that letter are both held (GetAsyncKeyState), else None. The two
    letters are read only while a Windows key is down, and nothing of them is kept."""
    state = state or user32.GetAsyncKeyState
    if not (state(0x5B) & 0x8000 or state(0x5C) & 0x8000):  # VK_LWIN, VK_RWIN
        return None
    for vk, how in ((0x44, "win+d"), (0x4D, "win+m")):
        if state(vk) & 0x8000:
            return how
    return None


def desk_state(panel=None):
    """(raised, over, desktop): where the shell's desktop stands in the z-order, desktop being the first shown desktop
    window (Progman, WorkerW) from the top. raised: a shown window of another kind (not the desktop's own, not this
    process's, not cloaked) lies below it. At rest the desktop is the bottom window of all (measured on Windows 10
    19045, 2026-12-29: Progman the last of 376, nothing shown below it); that a plain click on it leaves it there is
    not yet seen (panel.log's first "show desktop: desktop in front" line of a run says it), nor that Show Desktop
    brings it over the ordinary windows (the line written after a press says it). over: the panel lies below it, so
    the desktop covers the band. One walk of the z-order (about 400 windows, 0.9 ms), made only after a press of Show
    Desktop, a minimise, or the desktop or taskbar coming in front, never on a timer."""
    desk, raised, passed = None, False, not panel  # passed: the panel lies above the desktop
    h = user32.GetTopWindow(None)
    while h:
        if h == panel:
            if desk:
                return True, True, desk
            passed = True
        elif user32.IsWindowVisible(h):
            if not desk:
                desk = h if class_of(h) in DESKTOP_CLASSES else None
            elif not raised and class_of(h) not in DESKTOP_CLASSES and not own(h) and not cloaked(h):
                raised = True
        if raised and passed:
            break
        h = user32.GetWindow(h, 2)
    return raised, False, desk


class StandIn:
    """The window Windows activates when the session terminal in front is minimised or closed. Windows hands the
    foreground to the next window below that can take it and that window raises itself, over the band (the panel is
    a tool window, which Windows skips); the minimise event comes only after that, so holding the band then was
    always late (the maintainer's recording, 2026-12-12: Chrome over the band for 29 ms). This 1 x 1 popup, off every
    display, owned by the panel (so it sits right above it in the z-order, with no taskbar button and not in
    Alt+Tab), not a tool window, is that next window: activated, it calls on_active(the window that lost the
    foreground), which holds the band and only then hands the foreground on to the window Windows would have chosen
    (Panel.hand_on()). Its own thread creates it and pumps its messages."""

    CLASS, TITLE = "ClaudePlusFAAgentPanelStandIn", "Field Agents Stand-in"

    def __init__(self, owner, on_active):
        self.owner, self.on_active, self.hwnd = owner, on_active, None
        up = threading.Event()
        threading.Thread(target=self.loop, args=(up,), daemon=True).start()
        up.wait(5)

    def place(self):
        """Off every display: left of and above the virtual screen, read again when the displays change."""
        x, y = user32.GetSystemMetrics(76) - 100, user32.GetSystemMetrics(77) - 100  # SM_X/YVIRTUALSCREEN
        user32.SetWindowPos(self.hwnd, 0, x, y, 1, 1, 0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE

    def proc(self, h, m, w, l):
        if m == 0x0006 and w & 0xFFFF:  # WM_ACTIVATE, WA_ACTIVE or WA_CLICKACTIVE
            user32.PostMessageW(h, 0x8000, 0, l)  # WM_APP: acted on once the activation is done
        elif m == 0x8000:
            try:
                self.on_active(l)
            except Exception as e:
                append_log(PANEL_LOG, "stand-in", type(e).__name__)
            return 0
        elif m == 0x007E:  # WM_DISPLAYCHANGE
            self.place()
        return DefWindowProc(h, m, w, l)

    def loop(self, up):
        try:
            self.wproc = WNDPROC(self.proc)  # kept alive with the window
            inst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW(lpfnWndProc=self.wproc, hInstance=inst, lpszClassName=self.CLASS)
            user32.RegisterClassW(ctypes.byref(wc))
            self.hwnd = CreateWindowEx(0, self.CLASS, self.TITLE, 0x80000000, 0, 0, 1, 1, self.owner, None, inst,
                                       None)  # WS_POPUP, owned by the panel
            if self.hwnd:
                self.place()
                user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        finally:
            up.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


class HomeMark(Shade):
    """The quiet hint while the strip or the reply window is dragged near enough to its first place to snap back:
    that place outlined in --blue over a faint tint, one outline per window. A window of the Shade's kind (layered,
    click-through, never activated, owned by the panel), so it shows over whatever is there without taking a
    click."""

    CLASS, TITLE = "ClaudePlusFAAgentPanelHome", "Field Agents Home"

    def mark(self, rects, scale=1.0):
        """rects: [(x, y, w, h)] in screen pixels, the windows' first places; empty or None hides the outline."""
        with self.lock:
            if not self.hwnd:
                return
            if not rects:
                if self.shown:
                    user32.ShowWindow(self.hwnd, 0)  # SW_HIDE
                    self.shown = False
                return
            key = (tuple(tuple(r) for r in rects), scale)
            if key != self.drawn:
                x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
                w = max(r[0] + r[2] for r in rects) - x0
                h = max(r[1] + r[3] for r in rects) - y0
                bits = bytearray(w * h * 4)
                line = max(1, int(round(2 * scale)))
                r_, g_, b_ = HOME_RGB

                def px(a):  # one premultiplied BGRA pixel of --blue at alpha a
                    return bytes((round(b_ * a), round(g_ * a), round(r_ * a), round(255 * a)))
                tint, edge = px(0.06), px(0.7)
                for rx, ry, rw, rh in rects:
                    rx, ry = rx - x0, ry - y0
                    for j in range(rh):
                        at = ((ry + j) * w + rx) * 4
                        if j < line or j >= rh - line:
                            bits[at:at + rw * 4] = edge * rw
                        else:
                            bits[at:at + rw * 4] = edge * line + tint * (rw - 2 * line) + edge * line
                self.push(x0, y0, w, h, bytes(bits))
                self.drawn = key
            if not self.shown:
                user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
                self.shown = True


# ---------- the paste bubble: "Still not sent. Press Enter to send it." beside the panel (asked 2026-12-28) ----------
# A page cannot draw outside its window, so the bubble is a window of its own, of the Shade's kind: layered with
# per-pixel alpha (smooth corners and arrow, nothing opaque round them, nothing drawn before its picture, so no
# flash), never activated (the person is about to press Enter in the terminal), out of the taskbar and Alt+Tab;
# topmost and not owned, as the screenshot preview, since the terminal it is about stands over the panel. Since
# 2026-12-28 not click-through: a click on it closes it for that paste (nothing under it is pressed), without
# activating it; Windows passes clicks through its see-through pixels only.
# WebView2 draws no see-through pixels and does not take a layered parent, so a pywebview window could show neither
# the arrow's slanted sides nor a fade. Windows' own text renderer (GDI) draws its words, so a name in a script or an
# emoji Segoe UI lacks still shows through its font linking.
DrawTextW = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.RECT),
                               wt.UINT)(("DrawTextW", user32))
CreateFontW = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD,
                                 wt.DWORD, wt.LPCWSTR)(("CreateFontW", gdi32))
SetTextColor = ctypes.WINFUNCTYPE(wt.DWORD, wt.HDC, wt.DWORD)(("SetTextColor", gdi32))
SetBkMode = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HDC, ctypes.c_int)(("SetBkMode", gdi32))
CreateSolidBrush = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.DWORD)(("CreateSolidBrush", gdi32))
FillRect = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HDC, ctypes.POINTER(wt.RECT), ctypes.c_void_p)(("FillRect", user32))
GdiFlush = ctypes.WINFUNCTYPE(wt.BOOL)(("GdiFlush", gdi32))
LoadCursorW = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("LoadCursorW", user32))
SetCursor = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(("SetCursor", user32))


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("dwFlags", wt.DWORD), ("hwndTrack", wt.HWND), ("dwHoverTime", wt.DWORD)]


def bubble_text(name, words, s, w=None):
    """The bubble's two lines (the session's name over the words) at scale s, in Segoe UI Semibold (the page's 600
    weight) at BUBBLE_LINES. Without w: (w, h) they need, the name no wider than BUBBLE_TEXT_W. With w: (w, h, bytes):
    a w x h BGRX picture of them in BUBBLE_INK on BUBBLE_RGB, the name cut with "…" when longer."""
    screen = GetDC(None)
    dc = CreateCompatibleDC(screen)
    fonts = [CreateFontW(-max(1, int(round(px * s))), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI Semibold")
             for px, _ in BUBBLE_LINES]  # DEFAULT_CHARSET, DEFAULT_QUALITY: the PC's own font smoothing
    try:
        heights = [int(round(lh * s)) for _, lh in BUBBLE_LINES]
        if w is None:
            most, widths = int(round(BUBBLE_TEXT_W * s)), []
            for font, text in zip(fonts, (name, words)):
                old, r = SelectObject(dc, font), wt.RECT(0, 0, most, 1000)
                DrawTextW(dc, text, -1, ctypes.byref(r), 0x400 | 0x20 | 0x800)  # DT_CALCRECT, SINGLELINE, NOPREFIX
                SelectObject(dc, old)
                widths.append(min(r.right - r.left, most))
            return max(widths), sum(heights)
        h = sum(heights)
        bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=w, biHeight=-h, biPlanes=1,
                               biBitCount=32)
        ptr = ctypes.c_void_p()
        bmp = CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(ptr), None, 0)
        before = SelectObject(dc, bmp)
        brush = CreateSolidBrush(BUBBLE_RGB[0] | BUBBLE_RGB[1] << 8 | BUBBLE_RGB[2] << 16)
        FillRect(dc, ctypes.byref(wt.RECT(0, 0, w, h)), brush)
        gdi32.DeleteObject(brush)
        SetBkMode(dc, 1)  # TRANSPARENT
        SetTextColor(dc, BUBBLE_INK[0] | BUBBLE_INK[1] << 8 | BUBBLE_INK[2] << 16)
        top = 0
        for font, text, lh in zip(fonts, (name, words), heights):
            old = SelectObject(dc, font)
            # DT_SINGLELINE | DT_NOPREFIX | DT_VCENTER | DT_END_ELLIPSIS
            DrawTextW(dc, text, -1, ctypes.byref(wt.RECT(0, top, w, top + lh)), 0x20 | 0x800 | 0x4 | 0x8000)
            SelectObject(dc, old)
            top += lh
        GdiFlush()
        bits = ctypes.string_at(ptr, w * h * 4)
        SelectObject(dc, before)
        gdi32.DeleteObject(bmp)
        return w, h, bits
    finally:
        for f in fonts:
            gdi32.DeleteObject(f)
        DeleteDC(dc)
        ReleaseDC(None, screen)


def bubble_size(text, s):
    """The bubble's body (w, h) in pixels round words that need text (w, h) at scale s (BUBBLE_PAD on the left,
    above and below; the × cell on the right, BUBBLE_CLOSE)."""
    side, top, bottom = (int(round(v * s)) for v in BUBBLE_PAD)
    cell, _, edge, gap = (int(round(v * s)) for v in BUBBLE_CLOSE)
    return text[0] + side + gap + cell + edge, max(text[1] + top + bottom, cell)


def bubble_close(bw, bh, s):
    """The × cell in a body bw x bh at scale s: (x, y, d), its d x d square relative to the body's top left, at the
    right edge (a narrow notice keeps its close button at its edge, design-layout.md), centred in height."""
    cell, _, edge, _ = (int(round(v * s)) for v in BUBBLE_CLOSE)
    return bw - edge - cell, (bh - cell) // 2, cell


def close_tint(t, pointer, still, rested):
    """How much black lies over the × cell's red at t seconds after the bubble has faded in and nudged
    (design-layout.md, a notice's close button reminds the reader): BUBBLE_CLOSE_TINT under the pointer and,
    with no motion (still), held; else two blinks of BUBBLE_BLINK at 0 and every BUBBLE_BLINK[2] s, none once the
    pointer has rested on the bubble. Pure."""
    if pointer or still:
        return BUBBLE_CLOSE_TINT
    one, pause, every = BUBBLE_BLINK
    if rested or t < 0:
        return 0.0
    t %= every
    for start in (0.0, one + pause):
        if start <= t < start + one:
            return round(BUBBLE_CLOSE_TINT * math.sin(math.pi * (t - start) / one), 3)
    return 0.0


def overlaps(a, b):
    """Two rectangles (x, y, w, h) share more than an edge."""
    return a[2] > 0 and a[3] > 0 and b[2] > 0 and b[3] > 0 and \
        a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def touches(rect, poly):
    """A convex polygon (its points) and a rectangle (x, y, w, h) share more than an edge (separating axes)."""
    x, y, w, h = rect
    if w <= 0 or h <= 0:
        return False
    box = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    for shape in (box, poly):
        for i in range(len(shape)):
            (ax, ay), (bx, by) = shape[i], shape[(i + 1) % len(shape)]
            nx, ny = by - ay, ax - bx
            p, q = [nx * px + ny * py for px, py in box], [nx * px + ny * py for px, py in poly]
            if max(p) <= min(q) or max(q) <= min(p):
                return False
    return True


def bubble_arrow(body, aim, s, blocked):
    """The arrow from the bubble's body (x, y, w, h) toward aim (x, y): its three points (two on the body's outline,
    the tip), or None. Out of a corner when aim lies past a corner (the base on the corner's two sides where its
    rounding ends), else out of the side facing aim (BUBBLE_ARROW's half base each side of the point nearest aim, kept
    off the rounding). The tip BUBBLE_ARROW's reach toward aim, shortened pixel by pixel to its shortest while
    blocked(points) says it is in the way; None when even that is, or when aim lies inside the body."""
    x, y, w, h = body
    ax, ay = aim
    qx, qy = min(max(ax, x), x + w), min(max(ay, y), y + h)
    if (qx, qy) == (ax, ay):
        return None
    longest, shortest, half = (v * s for v in BUBBLE_ARROW)
    r = min(HALO_RADIUS * s, w / 2.0, h / 2.0)
    side_x, side_y = qx in (x, x + w), qy in (y, y + h)
    if side_x and side_y:  # past a corner
        sx, sy = (1 if qx == x + w else -1), (1 if qy == y + h else -1)
        a, b, mid = (qx - sx * r, qy), (qx, qy - sy * r), (qx, qy)
    elif side_x:
        cy = min(max(qy, y + r + half), y + h - r - half) if h > 2 * (r + half) else y + h / 2.0
        a, b, mid = (qx, cy - half), (qx, cy + half), (qx, cy)
    else:
        cx = min(max(qx, x + r + half), x + w - r - half) if w > 2 * (r + half) else x + w / 2.0
        a, b, mid = (cx - half, qy), (cx + half, qy), (cx, qy)
    d = math.hypot(ax - mid[0], ay - mid[1]) or 1.0
    ux, uy = (ax - mid[0]) / d, (ay - mid[1]) / d
    reach = longest
    while reach >= shortest:
        tri = (a, b, (mid[0] + ux * reach, mid[1] + uy * reach))
        if not blocked(tri):
            return tri
        reach -= max(1.0, s)
    return None


def bubble_place(size, s, hero, panel, dock, work, strip=None, reply=None, avoid=()):
    """Where the paste bubble stands (asked 2026-12-28): (body (x, y, w, h), arrow (three points), where) in screen
    pixels. Pure. size: the body's (w, h); hero: the panel's header mascot (x, y, w, h), at whose middle the arrow
    aims; panel: the rects the panel shows, the first its own box (the column docked right, the strip docked on top),
    then what it has open beside or under it (an opened card's column, a menu under the top strip); work: the work area
    (left, top, right, bottom); strip: the screenshot strip while it shows; reply: the Reply window (x, y, w, h, its
    head's height) while it shows; avoid: more rects to leave clear (the session terminal's prompt line).
    First choice ("where"), docked right: "under the strip", its top BUBBLE_UNDER under the strip's bottom and its
    right edge on the strip's, while the strip stands beside the panel (its right edge within SNAP of SHOT_GAP left of
    the column); else "beside the panel", right edge SHOT_GAP left of the column, level with the mascot. Docked on
    top: "under the mascot", its left edge 4 px left of the mascot's, under the strip with room for the arrow. Taken
    (anything in panel, the strip, the Reply window below its head where its answer boxes are, avoid, or out of the
    work area, the arrow included): the nearest free place on a grid BUBBLE_STEP apart, the way away from the panel
    first among places as near (left and down docked right, right and down on top), "moved"; none free: the nearest
    place free of the panel and the strip alone ("over the Reply window", or "crowded" with no Reply window), else
    the first choice kept inside the work area ("crowded")."""
    bw, bh = size
    g, step = int(round(SHOT_GAP * s)), max(1, int(round(BUBBLE_STEP * s)))
    hx, hy, hw, hh = hero
    aim = (hx + hw / 2.0, hy + hh / 2.0)
    px, py, pw, ph = panel[0]
    wl, wtop, wr, wb = work
    if dock == "top":
        first = (max(wl, int(round(hx - 4 * s))), py + ph + int(round((2 + BUBBLE_ARROW[0]) * s)))
        where, dirs = "under the mascot", (1, 1)
    elif strip and abs(strip[0] + strip[2] - (px - g)) <= SNAP * s and strip[1] < py + ph:
        first = (strip[0] + strip[2] - bw, strip[1] + strip[3] + int(round(BUBBLE_UNDER * s)))
        where, dirs = "under the strip", (-1, 1)
    else:
        first = (px - g - bw, max(wtop, int(round(aim[1] - bh / 2.0))))
        where, dirs = "beside the panel", (-1, 1)
    hard = [tuple(r) for r in panel] + ([tuple(strip)] if strip else [])
    soft = list(avoid)
    if reply:
        rx, ry, rw, rh, head = reply
        soft.append((rx, ry + head, rw, rh - head))

    def fits(x, y, blocked):
        if x < wl or y < wtop or x + bw > wr or y + bh > wb or any(overlaps((x, y, bw, bh), b) for b in blocked):
            return None

        def stops(tri):
            return any(not wl <= px_ <= wr or not wtop <= py_ <= wb for px_, py_ in tri) or \
                any(touches(b, tri) for b in blocked)
        tri = bubble_arrow((x, y, bw, bh), aim, s, stops)
        return ((x, y, bw, bh), tri) if tri else None

    def span(at, low, high):  # steps each way from at that keep [at, at + size] inside [low, high], at most 80
        return range(-min(80, max(0, at - low) // step), min(80, max(0, high - at) // step) + 1)
    # the preferred way first among places as near; the other way only when nothing nearer is free (a panel at the
    # screen's left edge has no room left of it)
    near = sorted(((i, j) for i in span(first[0], wl, wr - bw) for j in span(first[1], wtop, wb - bh)),
                  key=lambda v: (v[0] ** 2 + v[1] ** 2 + (0 if v[0] * dirs[0] >= 0 else 2) + (0 if v[1] * dirs[1] >= 0 else 1)))
    for i, j in near:
        got = fits(first[0] + i * step, first[1] + j * step, hard + soft)
        if got:
            return got + (where if (i, j) == (0, 0) else "moved",)
    for i, j in near:
        got = fits(first[0] + i * step, first[1] + j * step, hard)
        if got:
            return got + ("over the Reply window" if reply else "crowded",)
    body = (min(max(first[0], wl), wr - bw), min(max(first[1], wtop), wb - bh), bw, bh)
    return body, bubble_arrow(body, aim, s, lambda tri: False), "crowded"


def bubble_image(name, words, s, bw, bh, tri):
    """The paste bubble's picture at scale s: (ox, oy, colour RGB, shape L, alpha L, cell L), its body bw x bh
    standing at ox, oy in it. --red rounded at HALO_RADIUS (the windows' one radius), the arrow tri (three points
    relative to the body's top left) in the same red, a soft black shadow under both (BUBBLE_SHADOW), the words
    (bubble_text()) inside BUBBLE_PAD, and the × in the words' white in its round cell at the right (bubble_close());
    cell: that circle less the ×, where bubble_bits() lays its tint. Pillow draws the shapes four times larger and
    shrinks them, so the corners, the arrow's sides and the × come out smooth."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    lower, sigma, peak = BUBBLE_SHADOW
    m = int(math.ceil(3 * sigma * s)) + int(round(lower * s)) + 1
    xs, ys = [0, bw] + [p[0] for p in tri], [0, bh] + [p[1] for p in tri]
    left, top = int(math.floor(min(xs))) - m, int(math.floor(min(ys))) - m
    W, H = int(math.ceil(max(xs))) + m - left, int(math.ceil(max(ys))) + m - top
    k, r = 4, min(int(round(HALO_RADIUS * s)), bh // 2)
    big = Image.new("L", (W * k, H * k), 0)
    draw = ImageDraw.Draw(big)
    draw.rounded_rectangle((-left * k, -top * k, (bw - left) * k - 1, (bh - top) * k - 1), radius=r * k, fill=255)
    draw.polygon([((x - left) * k, (y - top) * k) for x, y in tri], fill=255)
    shape = big.reduce(k)
    shadow = Image.new("L", (W, H), 0)
    shadow.paste(shape.point(lambda v: int(round(v * peak))), (0, int(round(lower * s))))
    alpha = ImageChops.screen(shape, shadow.filter(ImageFilter.GaussianBlur(sigma * s)))
    colour = Image.new("RGB", (W, H), BUBBLE_RGB)
    side, pad_top, _ = (int(round(v * s)) for v in BUBBLE_PAD)
    cx, cy, d = bubble_close(bw, bh, s)
    tw, th, bits = bubble_text(name, words, s, max(1, cx - int(round(BUBBLE_CLOSE[3] * s)) - side))
    colour.paste(Image.frombuffer("RGB", (tw, th), bits, "raw", "BGRX", 0, 1), (side - left, pad_top - top))
    mx, my, half = (cx + d / 2.0 - left) * k, (cy + d / 2.0 - top) * k, BUBBLE_CLOSE[1] * s * k / 2.0
    glyph = Image.new("L", (W * k, H * k), 0)
    pen = ImageDraw.Draw(glyph)
    for sign in (1, -1):
        pen.line(((mx - half, my - sign * half), (mx + half, my + sign * half)), fill=255,
                 width=max(1, int(round(1.5 * s * k))))
    glyph = glyph.reduce(k)
    colour.paste(BUBBLE_INK, mask=glyph)
    cell = Image.new("L", (W * k, H * k), 0)
    ImageDraw.Draw(cell).ellipse(((cx - left) * k, (cy - top) * k, (cx + d - left) * k - 1, (cy + d - top) * k - 1),
                                 fill=255)
    return -left, -top, colour, shape, alpha, ImageChops.subtract(cell.reduce(k), glyph)


def bubble_bits(colour, shape, alpha, light=0.0, cell=None, tint=0.0):
    """Premultiplied BGRA bytes of a bubble_image() picture; tint (0 to 1) lays that much black over the × cell
    (cell, bubble_image()'s mask); light (0 to 1) that much white over its colour (the flash that stands in for the
    nudge under reduced motion). The shadow is black, so only the shape carries colour."""
    from PIL import Image, ImageChops
    if tint and cell is not None:
        colour = Image.composite(Image.new("RGB", colour.size, (0, 0, 0)), colour,
                                 cell.point(lambda v: int(round(v * tint))))
    if light:
        colour = Image.blend(colour, Image.new("RGB", colour.size, (255, 255, 255)), light)
    r, g, b = colour.split()
    return Image.merge("RGBA", [ImageChops.multiply(c, shape) for c in (b, g, r)] + [alpha]).tobytes()


class Bubble(Shade):
    """The paste bubble's window (see the section's head): topmost, not owned, layered, never activated, taking
    clicks. show() puts bubble_place()'s answer on screen (drawn again only when the words, the scale, the size or
    the arrow changed; a move alone moves it; the × cell's tint repainted when it changed), fading in from 4 px above
    the first time; hide() fades it out; alert() gives it its one attention motion. Each motion runs on a short
    thread of its own and gives way to the next. A press and release on it calls on_close() on its window's thread
    (which must not wait: Panel.bubble_closed()); the pointer over it is the hand, and pointer says it is there."""

    CLASS, TITLE = "ClaudePlusFAAgentPanelPasteBubble", "Field Agents Paste Bubble"
    EX = (Shade.EX & ~0x20) | 0x8  # not WS_EX_TRANSPARENT (it takes its click); WS_EX_TOPMOST
    made = 0

    def __init__(self, on_close=None):
        Bubble.made += 1
        if Bubble.made > 1:  # a window class keeps the window procedure it was first registered with: a second
            self.CLASS = "%s%d" % (Bubble.CLASS, Bubble.made)  # bubble (the tests) needs its own for its clicks
        self.at, self.off, self.alpha, self.gen, self.pic, self.sizes = None, (0, 0), 0, 0, None, {}
        self.box = None  # (x, y, w, h) of its picture on screen at rest, as last pushed
        self.on_close, self.pointer, self.pressed, self.tint = on_close, False, False, 0.0
        super().__init__(None)

    def wndproc(self, h, m, w, l):
        """Never takes the lock: show() and hide() hold it while Windows sends this thread their messages."""
        if m == 0x0021:  # WM_MOUSEACTIVATE
            return 3  # MA_NOACTIVATE: the click is taken, the window in front stays in front
        if m == 0x0020:  # WM_SETCURSOR
            SetCursor(LoadCursorW(None, ctypes.c_void_p(32649)))  # IDC_HAND
            return 1
        if m == 0x0200:  # WM_MOUSEMOVE
            if not self.pointer:
                self.pointer = True
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), 0x2, h, 0)  # TME_LEAVE
                user32.TrackMouseEvent(ctypes.byref(tme))
            return 0
        if m == 0x02A3:  # WM_MOUSELEAVE
            self.pointer = self.pressed = False
            return 0
        if m == 0x0201:  # WM_LBUTTONDOWN
            self.pressed = True
            return 0
        if m == 0x0202:  # WM_LBUTTONUP: pressed and released on it
            if self.pressed and self.on_close:
                try:
                    self.on_close()
                except Exception as e:
                    append_log(PANEL_LOG, "bubble close: %s" % type(e).__name__)
            self.pressed = False
            return 0
        return DefWindowProc(h, m, w, l)

    def paint(self, light=0.0):
        """The picture's bits with the × cell at self.tint and light (bubble_bits())."""
        return bubble_bits(*self.pic[4:7], light=light, cell=self.pic[7], tint=self.tint)

    def measure(self, name, words, s):
        """The body's (w, h) for these words at scale s (bubble_text(), bubble_size()), kept for the last words."""
        k = (name, words, round(s, 4))
        if k not in self.sizes:
            self.sizes = {k: bubble_size(bubble_text(name, words, s), s)}
        return self.sizes[k]

    def apply(self, bits=None):
        """Puts the picture at its place plus the motion's offset, at the motion's alpha (under self.lock)."""
        x, y = self.at[0] + int(round(self.off[0])), self.at[1] + int(round(self.off[1]))
        if bits is not None:
            self.push(x, y, self.pic[0], self.pic[1], bits, int(self.alpha))
        else:
            blend = BLENDFUNCTION(0, 0, int(self.alpha), 1)
            UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wt.POINT(x, y)), None, None, None, 0,
                                ctypes.byref(blend), 2)  # ULW_ALPHA: the same picture, moved and faded
        self.box = (x, y, self.pic[0], self.pic[1])

    def show(self, name, words, s, place, still=False, tint=0.0):
        """place: bubble_place()'s answer. still: Windows' animations are off (reduced motion): no slide. tint: the ×
        cell's (close_tint())."""
        body, tri, _ = place
        rel = tuple((round(px - body[0], 1), round(py - body[1], 1)) for px, py in tri)
        key = (name, words, round(s, 4), body[2], body[3], rel)
        with self.lock:
            if not self.hwnd:
                return
            bits = None
            if key != self.drawn:
                ox, oy, colour, shape, alpha, cell = bubble_image(name, words, s, body[2], body[3], rel)
                self.pic = (colour.size[0], colour.size[1], ox, oy, colour, shape, alpha, cell)
                self.drawn, self.tint = key, tint
                bits = self.paint()
            at = (body[0] - self.pic[2], body[1] - self.pic[3])
            fresh = not self.shown or self.hiding()
            if bits is None and tint != self.tint:
                self.tint = tint
                bits = self.paint()
            if bits is None and not fresh and at == self.at:
                return
            self.at = at
            if fresh:
                self.gen += 1
                self.alpha, self.off = 0, (0, 0 if still else -4 * s)
                if bits is None:
                    bits = self.paint()
            self.apply(bits)
            if fresh:
                if not self.shown:
                    user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
                    self.shown = True
                self.motion(BUBBLE_FADE[0], lambda t: (255 * t, (0, 0 if still else -4 * s * (1 - t))), ease=True)

    def hiding(self):
        return getattr(self, "leaving", False)

    def hide(self):
        """Fades out (BUBBLE_FADE[1]) and hides; nothing when it is not shown."""
        with self.lock:
            if not self.hwnd or not self.shown or self.hiding():
                return
            self.leaving, start = True, self.alpha

            def gone():
                user32.ShowWindow(self.hwnd, 0)  # SW_HIDE
                self.shown = self.leaving = False
            self.motion(BUBBLE_FADE[1], lambda t: (start * (1 - t), self.off), done=gone)

    def alert(self, toward, s, still=False):
        """The one attention motion of a paste: two short pushes of BUBBLE_NUDGE toward the mascot (toward: a unit
        vector) and back; under reduced motion a light flash that fades instead, nothing moving."""
        with self.lock:
            if not self.hwnd or not self.shown or self.hiding():
                return
        if still:
            self.motion(0.5, lambda t: (255, (0, 0)), light=lambda t: 0.35 * (1 - t))
            return
        reach, length = BUBBLE_NUDGE[0] * s, BUBBLE_NUDGE[1]

        def at(t):
            bump = math.sin(math.pi * ((2 * t) % 1.0)) if t < 1 else 0.0
            return 255, (toward[0] * reach * bump, toward[1] * reach * bump)
        self.motion(length, at)

    def motion(self, length, frame, ease=False, done=None, light=None):
        """Runs frame(t) (t from 0 to 1, eased out when ease) -> (alpha, offset) every 15 ms for length seconds on a
        thread of its own, then done(); a newer motion stops it (self.gen). light(t): the flash's strength, which
        redraws the picture each frame."""
        self.gen += 1
        gen = self.gen

        def run():
            t0 = time.time()
            while True:
                t = min(1.0, (time.time() - t0) / length)
                with self.lock:
                    if gen != self.gen or not self.hwnd or self.at is None:
                        return
                    v = 1 - (1 - t) ** 3 if ease else t
                    self.alpha, self.off = frame(v)
                    self.apply(self.paint(light(t)) if light else None)
                    if t >= 1:
                        self.off = (0, 0) if done is None else self.off
                        if done:
                            done()
                        return
                time.sleep(0.015)
        threading.Thread(target=run, daemon=True, name="bubble motion").start()


# ---------- rounded corners and the soft shadow of the panel, the strip and the Reply window ----------
# Windows 10 has no rounded-corner preference for a window (DWMWA_WINDOW_CORNER_PREFERENCE is Windows 11's), DWM
# draws its frame's shadow and border round the whole rectangle whatever the region, and WebView2 draws no
# see-through pixels. So each window is cut to its shape by a region, its DWM frame is off, and a Halo window of its
# own draws the rest outside that shape: the shadow, a 1 px hairline, and the anti-aliased edge. A region has whole
# pixels only (hard, jagged edges), so under a halo it keeps just the pixels wholly inside the rounded shape and the
# halo draws every partly covered one at its share. The alert and the preview have no halo: their region keeps a
# pixel at least half inside.

_corners = {}


def corner_cover(r):
    """How much of each pixel of a rounded rectangle's top-left r x r corner lies inside it, 0 to 255 (4 x 4
    samples a pixel), as rows from the top. The one source of both the region and the halo's edge pixels."""
    if r not in _corners:
        rows = []
        for j in range(r):
            row = []
            for i in range(r):
                n = 0
                for b in range(4):
                    y = j + (b + 0.5) / 4 - r
                    for a in range(4):
                        x = i + (a + 0.5) / 4 - r
                        n += x * x + y * y <= r * r
                row.append(int(round(n * 255 / 16)))
            rows.append(row)
        _corners[r] = rows
    return _corners[r]


def corner_radius(w, h, s):
    """HALO_RADIUS at scale s, in pixels, never more than half the window's side."""
    return max(0, min(int(round(HALO_RADIUS * s)), w // 2, h // 2))


def round_insets(r, keep=128):
    """For each of a corner's r rows from the window's edge: how many pixels at its side the region leaves out (the
    pixels covered less than keep of 255: 128 half inside, 255 not wholly inside)."""
    return [sum(1 for v in row if v < keep) for row in corner_cover(r)]


def round_region(w, h, r, corners, keep=128):
    """A w x h window's region with the given corners (top-left, top-right, bottom-right, bottom-left) rounded to
    radius r, built row by row from round_insets() so it matches the halo pixel for pixel (keep=255 under a halo).
    The caller hands it to SetWindowRgn, which owns it from then on."""
    ins = round_insets(r, keep) if r else []
    top = r if corners[0] or corners[1] else 0
    bottom = r if corners[2] or corners[3] else 0
    rgn = gdi32.CreateRectRgn(0, top, w, h - bottom)
    rows = [(j, corners[0], corners[1], ins[j]) for j in range(top)]
    rows += [(h - 1 - j, corners[3], corners[2], ins[j]) for j in range(bottom)]
    for y, left, right, n in rows:
        part = gdi32.CreateRectRgn(n if left else 0, y, w - n if right else w, y + 1)
        gdi32.CombineRgn(rgn, rgn, part, 2)  # RGN_OR
        gdi32.DeleteObject(part)
    return rgn


def halo_margin(s):
    """How far past its window a halo reaches, in pixels at scale s: the blur's reach (3 sigma) and the offset."""
    return int(math.ceil(3 * HALO_BLUR / 2 * s)) + int(round(HALO_Y * s)) + max(1, int(round(s))) + 1


def halo_paint(w, h, s, corners, rgb, holes=()):
    """The halo of a w x h window at scale s: (m, width, height, premultiplied BGRA bytes, top-down), the window
    standing m pixels in from its top left. Black shadow HALO_BLUR wide, HALO_Y lower, HALO_PEAK strong; a hairline
    HALO_EDGE strong round the shape; the corner pixels the region leaves out (the partly covered ones included) in the page's colour rgb at the share
    the shape covers them; clear inside the region and over holes ((x, y, w, h) relative to the window: the other
    two windows, which a shadow must never darken). Pillow does the pixel work."""
    from PIL import Image, ImageChops, ImageFilter
    r, t = corner_radius(w, h, s), max(1, int(round(s)))
    m, dy = halo_margin(s), int(round(HALO_Y * s))
    W, H = w + 2 * m, h + 2 * m

    def shape(x, y, sw, sh, sr):
        """The rounded shape's coverage on a W x H canvas, its top left at x, y."""
        mask = Image.new("L", (W, H), 0)
        mask.paste(255, (x, y, x + sw, y + sh))
        if sr:
            tile = Image.new("L", (sr, sr))
            tile.putdata([v for row in corner_cover(sr) for v in row])
            for on, turn, at in zip(corners, (None, Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.ROTATE_180,
                                              Image.Transpose.FLIP_TOP_BOTTOM),
                                    ((x, y), (x + sw - sr, y), (x + sw - sr, y + sh - sr), (x, y + sh - sr))):
                if on:
                    mask.paste(tile if turn is None else tile.transpose(turn), at)
        return mask

    cover = shape(m, m, w, h, r)
    shadow = shape(m, m + dy, w, h, r).point(lambda v: int(round(v * HALO_PEAK)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(HALO_BLUR / 2 * s))
    ring = ImageChops.subtract(shape(m - t, m - t, w + 2 * t, h + 2 * t, r + t if r else 0), cover)
    ring = ring.point(lambda v: int(round(v * HALO_EDGE)))
    edge = cover.point(lambda v: v if v < 255 else 0)  # the corner pixels outside the region: its anti-aliased edge
    # in one pixel the window's share and the hairline's lie side by side (they add up), both over the shadow
    alpha = ImageChops.screen(ImageChops.add(edge, ring), shadow)
    alpha.paste(0, mask=cover.point(lambda v: 255 if v == 255 else 0))  # the window itself shows there
    bands = [edge.point(lambda v, c=c: int(round(v * c / 255))) for c in (rgb[2], rgb[1], rgb[0])]
    for hx, hy, hw, hh in holes:
        box = (max(hx + m, 0), max(hy + m, 0), min(hx + m + hw, W), min(hy + m + hh, H))
        if box[0] < box[2] and box[1] < box[3]:
            for band in bands + [alpha]:
                band.paste(0, box)
    return m, W, H, Image.merge("RGBA", bands + [alpha]).tobytes()


class Halo(Shade):
    """The soft shadow, hairline and smoothed corners of one of the three windows (the panel on the right, the
    strip, the Reply window), drawn outside its shape: a window of the Shade's kind (layered with per-pixel alpha,
    click-through, never activated, owned by the panel, so it rises and sinks with the band), as large as its window
    plus halo_margin() on every side. Drawn again only when the window's size, scale or the holes change; a move
    alone moves it."""

    CLASS, TITLE = "ClaudePlusFAAgentPanelHalo", "Field Agents Halo"

    def follow(self, rect, s=1.0, corners=(1, 1, 1, 1), rgb=(255, 255, 255), others=()):
        """rect: (x, y, w, h) of its window on screen, or None to hide; others: the other two windows' rectangles
        (only those within reach are kept, so a far one changes nothing)."""
        with self.lock:
            if not self.hwnd:
                return
            if rect is None:
                if self.shown:
                    user32.ShowWindow(self.hwnd, 0)  # SW_HIDE
                    self.shown = False
                return
            x, y, w, h = rect
            reach = halo_margin(s)
            holes = tuple((ox - x, oy - y, ow, oh) for ox, oy, ow, oh in others
                          if ox < x + w + reach and ox + ow > x - reach and oy < y + h + reach and oy + oh > y - reach)
            key = (w, h, round(s, 4), tuple(corners), tuple(rgb), holes)
            if key != self.drawn:
                m, W, H, bits = halo_paint(w, h, s, corners, rgb, holes)
                self.push(x - m, y - m, W, H, bits)
                self.drawn, self.at = key, (x, y, m)
            elif self.at[:2] != (x, y):
                m = self.at[2]
                # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE: the picture stays, only its place changes
                user32.SetWindowPos(self.hwnd, 0, x - m, y - m, 0, 0, 0x0001 | 0x0004 | 0x0010)
                self.at = (x, y, m)
            if not self.shown:
                user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
                self.shown = True


# ---------- the paste key: agent-panel-paste.py, a process of its own ----------
user32.FindWindowExW.restype = wt.HWND
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
                                       ctypes.POINTER(ctypes.c_size_t)]
PASTE_MARK = user32.RegisterClipboardFormatW("claude-plus-fa paste")  # on every clipboard the paste key sets


def paste_wanted():
    """Ctrl+V and Alt+V paste a picture as its path in a session's terminal; off with "paste_keys": false."""
    return local("paste_keys") is not False


def start_paste():
    try:
        return subprocess.Popen([sys.executable, PASTE, str(os.getpid())], creationflags=CREATE_NO_WINDOW,
                                env=clean_env())
    except OSError:
        return None


def paste_window():
    return user32.FindWindowExW(wt.HWND(-3), None, PASTE_CLASS, None)  # HWND_MESSAGE: message-only windows


def answers(hwnd, ms=PASTE_ANSWER):
    """The window's thread handles a message within ms (a stuck one holds Ctrl+V and Alt+V)."""
    res = ctypes.c_size_t()
    return bool(user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x0002, ms, ctypes.byref(res)))  # WM_NULL, ABORTIFHUNG


def save_paste_windows(windows):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = PASTE_WINDOWS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"windows": windows}, f)
    os.replace(tmp, PASTE_WINDOWS)


# ---------- hotkey and tray, each on its own thread ----------
def hotkey_loop(events):
    if not user32.RegisterHotKey(None, 1, 0x0002 | 0x0001 | 0x4000, ord("C")):  # Ctrl+Alt, no repeat
        return
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:  # WM_HOTKEY
            events.put("toggle")


def logo_image(size):
    """The hero's head and cap: the desktop icon's own bust at this size (agent-panel.ico holds it at 16 to 48 px,
    each cut straight from the source; the whole figure is a speck at tray size), else the nearest larger bust
    shrunk; without the icon the Spark logo tile: a blue to cyan gradient at 135 degrees, white list mark."""
    from PIL import Image, ImageDraw
    try:
        ico = Image.open(os.path.join(MASCOT, "agent-panel.ico"))
        busts = sorted(w for w, h in ico.ico.sizes() if w <= 48) or [48]
        pick = next((n for n in busts if n >= size), busts[-1])
        return ico.ico.getimage((pick, pick)).convert("RGBA").resize((size, size), Image.LANCZOS)
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    big = 256
    a, b = (0x1b, 0x4d, 0xf5), (0x33, 0xc6, 0xf4)
    grad = Image.new("RGB", (big, big))
    px = grad.load()
    for y in range(big):
        for x in range(big):
            t = (x + y) / (2.0 * (big - 1))
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.28), fill=255)
    tile = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    tile.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(tile)
    for i, y in enumerate((78, 128, 178)):
        d.ellipse((62, y - 13, 88, y + 13), fill="white")
        d.rounded_rectangle((104, y - 11, 196 - i * 18, y + 11), radius=11, fill="white")
    return tile.resize((size, size), Image.LANCZOS)


# The 5h figure in the tray: the thresholds and colours of the 5h bar (agent-panel.html bar(): --green under
# 50, --gold under 80, --red from 80; statusline.py bar() uses the same steps)
LEVELS = ((50, (0x16, 0xa3, 0x4a)), (80, (0xf5, 0xa6, 0x23)), (101, (0xe1, 0x1d, 0x48)))
INK = ((0x0a, 0x1a, 0x40), (0xff, 0xff, 0xff))  # Spark --text and white: each tile takes the one of higher contrast


def taskbar_dpi():
    """The DPI of the display the taskbar's notification area is on (the primary's taskbar, "Shell_TrayWnd"), read
    afresh: the scale changed in Settings applies to the taskbar at once, while the system DPI (GetDpiForSystem())
    keeps the one the user signed in with until they sign out. The system DPI when the taskbar is not found."""
    try:
        bar = user32.FindWindowW("Shell_TrayWnd", None)
        return (bar and user32.GetDpiForWindow(bar)) or user32.GetDpiForSystem() or 96
    except AttributeError:
        return 96


def tray_size():
    """The small icon size Windows draws tray icons at (16 px at 100 %, 20 at 125 %, 24 at 150 %, 28 at 175 %), at the
    DPI the taskbar uses now (taskbar_dpi()); tray_key() holds it, so a changed scale redraws the icon at the next
    push."""
    try:
        return user32.GetSystemMetricsForDpi(49, taskbar_dpi()) or 16  # SM_CXSMICON
    except AttributeError:
        return user32.GetSystemMetrics(49) or 16


def contrast(a, b):
    def lum(c):
        r, g, b = ((v / 255.0) / 12.92 if v <= 10 else ((v / 255.0 + 0.055) / 1.055) ** 2.4 for v in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# The tray's digits, drawn pixel by pixel ('#' ink, '.' tile) so they stay crisp at the tray's few pixels, where a
# TrueType font squeezed to fit blurred: each set holds 0 to 9 and '!' side by side, one space apart, after the gap in
# px between two digits. One style at every size (the maintainer's pick, 2026-12-03): twice as tall as wide, one even
# stroke about a third of the width, outer corners cut off, 2 px between digits. One set per room the tile leaves
# (usage_image(): 1 px of tile round the digits, 2 from 24 px): 6 x 12 for the 16 px slot, 8 x 16 for 20, 9 x 18 for
# 24, 11 x 22 for 28, 13 x 26 for 32; inside the light taskbar's bordered tile 5 x 10 at 16, then one set down.
TRAY_DIGITS = (
    (2, """
.###. ..##. .###. .###. ##.## ##### .###. ##### .###. .###. ..##.
##### .###. ##### ##### ##.## ##### ##### ##### ##### ##### ..##.
##.## ####. ##.## ##.## ##.## ##... ##... ...## ##.## ##.## ..##.
##.## ..##. ...## ...## ##.## ####. ##... ...## ##.## ##.## ..##.
##.## ..##. ..### ..##. ##### ##### ####. ..##. .###. ##### ..##.
##.## ..##. .###. ..##. ##### ...## ##### ..##. .###. .#### ..##.
##.## ..##. ###.. ...## ...## ...## ##.## ..##. ##.## ...## .....
##.## ..##. ##... ##.## ...## ##.## ##.## ..##. ##.## ...## .....
##### ##### ##### ##### ...## ##### ##### ..##. ##### ##### ..##.
.###. ##### ##### .###. ...## .###. .###. ..##. .###. .###. ..##.
"""),
    (2, """
.####. ..##.. .####. .####. ##..## ###### .####. ###### .####. .####. ..##..
###### .###.. ###### ###### ##..## ###### ###### ###### ###### ###### ..##..
##..## ####.. ##..## ##..## ##..## ##.... ##.... ....## ##..## ##..## ..##..
##..## ..##.. ....## ....## ##..## ##.... ##.... ....## ##..## ##..## ..##..
##..## ..##.. ....## ....## ##..## #####. ##.... ...##. ##..## ##..## ..##..
##..## ..##.. ...### ..###. ###### ###### #####. ...##. .####. ###### ..##..
##..## ..##.. ..###. ..###. ###### ....## ###### ..##.. .####. .##### ..##..
##..## ..##.. .###.. ....## ....## ....## ##..## ..##.. ##..## ....## ..##..
##..## ..##.. ###... ....## ....## ....## ##..## ..##.. ##..## ....## ......
##..## ..##.. ##.... ##..## ....## ##..## ##..## ..##.. ##..## ....## ......
###### ###### ###### ###### ....## ###### ###### ..##.. ###### ###### ..##..
.####. ###### ###### .####. ....## .####. .####. ..##.. .####. .####. ..##..
"""),
    (2, """
.######. ...###.. .######. .######. ###..### ######## .######. ######## .######. .######. ...###..
######## ..####.. ######## ######## ###..### ######## ######## ######## ######## ######## ...###..
######## .#####.. ######## ######## ###..### ######## ######## ######## ######## ######## ...###..
###..### ######.. ###..### ###..### ###..### ###..... ###..... .....### ###..### ###..### ...###..
###..### ...###.. .....### .....### ###..### ###..... ###..... .....### ###..### ###..### ...###..
###..### ...###.. .....### .....### ###..### #######. ###..... .....### ###..### ###..### ...###..
###..### ...###.. ....#### ...####. ######## ######## #######. ....###. .######. ######## ...###..
###..### ...###.. ...####. ...####. ######## ######## ######## ....###. .######. ######## ...###..
###..### ...###.. ..####.. ...####. ######## .....### ######## ...###.. .######. .####### ...###..
###..### ...###.. ..####.. .....### .....### .....### ###..### ...###.. ###..### .....### ...###..
###..### ...###.. .####... .....### .....### .....### ###..### ...###.. ###..### .....### ........
###..### ...###.. ####.... .....### .....### .....### ###..### ...###.. ###..### .....### ........
###..### ...###.. ###..... ###..### .....### ###..### ###..### ...###.. ###..### .....### ........
######## ######## ######## ######## .....### ######## ######## ...###.. ######## ######## ...###..
######## ######## ######## ######## .....### ######## ######## ...###.. ######## ######## ...###..
.######. ######## ######## .######. .....### .######. .######. ...###.. .######. .######. ...###..
"""),
    (2, """
.#######. ...###... .#######. .#######. ###...### ######### .#######. ######### .#######. .#######. ...###...
######### ..####... ######### ######### ###...### ######### ######### ######### ######### ######### ...###...
######### .#####... ######### ######### ###...### ######### ######### ######### ######### ######### ...###...
###...### ######... ###...### ###...### ###...### ###...... ###...... ......### ###...### ###...### ...###...
###...### ...###... ......### ......### ###...### ###...... ###...... ......### ###...### ###...### ...###...
###...### ...###... ......### ......### ###...### ###...... ###...... ......### ###...### ###...### ...###...
###...### ...###... ......### ......### ###...### ########. ###...... .....###. ###...### ###...### ...###...
###...### ...###... .....#### ...#####. ######### ######### ########. .....###. .#######. ######### ...###...
###...### ...###... ....####. ...#####. ######### ######### ######### ....###.. .#######. ######### ...###...
###...### ...###... ...####.. ...#####. ######### ......### ######### ....###.. .#######. .######## ...###...
###...### ...###... ..####... ......### ......### ......### ###...### ...###... ###...### ......### ...###...
###...### ...###... ..####... ......### ......### ......### ###...### ...###... ###...### ......### ...###...
###...### ...###... .####.... ......### ......### ......### ###...### ...###... ###...### ......### .........
###...### ...###... ####..... ......### ......### ......### ###...### ...###... ###...### ......### .........
###...### ...###... ###...... ###...### ......### ###...### ###...### ...###... ###...### ......### .........
######### ######### ######### ######### ......### ######### ######### ...###... ######### ######### ...###...
######### ######### ######### ######### ......### ######### ######### ...###... ######### ######### ...###...
.#######. ######### ######### .#######. ......### .#######. .#######. ...###... .#######. .#######. ...###...
"""),
    (2, """
..#######.. ....####... ..#######.. ..#######.. ####...#### ########### ..#######.. ########### ..#######.. ..#######.. ....####...
.#########. ...#####... .#########. .#########. ####...#### ########### .#########. ########### .#########. .#########. ....####...
########### ..######... ########### ########### ####...#### ########### ########### ########### ########### ########### ....####...
########### .#######... ########### ########### ####...#### ########### ########### ########### ########### ########### ....####...
####...#### ########... ####...#### ####...#### ####...#### ####....... ####....... .......#### ####...#### ####...#### ....####...
####...#### ....####... ####...#### ####...#### ####...#### ####....... ####....... .......#### ####...#### ####...#### ....####...
####...#### ....####... .......#### .......#### ####...#### ####....... ####....... .......#### ####...#### ####...#### ....####...
####...#### ....####... .......#### .......#### ####...#### #########.. ####....... .......#### ####...#### ####...#### ....####...
####...#### ....####... .......#### .......#### ####...#### ##########. ####....... ......####. ####...#### ####...#### ....####...
####...#### ....####... .....###### ....#####.. ########### ########### #########.. ......####. ..#######.. ########### ....####...
####...#### ....####... ....######. ....######. ########### ########### ##########. .....####.. .#########. ########### ....####...
####...#### ....####... ...######.. ....######. ########### .......#### ########### .....####.. .#########. .########## ....####...
####...#### ....####... ...######.. ....#####.. ########### .......#### ########### ....####... ..#######.. ..######### ....####...
####...#### ....####... ..######... .......#### .......#### .......#### ####...#### ....####... ####...#### .......#### ....####...
####...#### ....####... .######.... .......#### .......#### .......#### ####...#### ....####... ####...#### .......#### ...........
####...#### ....####... .######.... .......#### .......#### .......#### ####...#### ....####... ####...#### .......#### ...........
####...#### ....####... ######..... ####...#### .......#### ####...#### ####...#### ....####... ####...#### .......#### ...........
####...#### ....####... #####...... ####...#### .......#### ####...#### ####...#### ....####... ####...#### .......#### ...........
########### ########### ########### ########### .......#### ########### ########### ....####... ########### ########### ....####...
########### ########### ########### ########### .......#### ########### ########### ....####... ########### ########### ....####...
.#########. ########### ########### .#########. .......#### .#########. .#########. ....####... .#########. .#########. ....####...
..#######.. ########### ########### ..#######.. .......#### ..#######.. ..#######.. ....####... ..#######.. ..#######.. ....####...
"""),
    (2, """
..#########.. .....####.... ..#########.. ..#########.. ####.....#### ############# ..#########.. ############# ..#########.. ..#########.. .....####....
.###########. ....#####.... .###########. .###########. ####.....#### ############# .###########. ############# .###########. .###########. .....####....
############# ...######.... ############# ############# ####.....#### ############# ############# ############# ############# ############# .....####....
############# ..#######.... ############# ############# ####.....#### ############# ############# ############# ############# ############# .....####....
####.....#### .########.... ####.....#### ####.....#### ####.....#### ####......... ####......... .........#### ####.....#### ####.....#### .....####....
####.....#### #########.... ####.....#### ####.....#### ####.....#### ####......... ####......... .........#### ####.....#### ####.....#### .....####....
####.....#### .....####.... .........#### .........#### ####.....#### ####......... ####......... .........#### ####.....#### ####.....#### .....####....
####.....#### .....####.... .........#### .........#### ####.....#### ####......... ####......... .........#### ####.....#### ####.....#### .....####....
####.....#### .....####.... .........#### .........#### ####.....#### ####......... ####......... ........####. ####.....#### ####.....#### .....####....
####.....#### .....####.... .........#### .........#### ####.....#### ###########.. ####......... ........####. ####.....#### ####.....#### .....####....
####.....#### .....####.... .........#### .........#### ####.....#### ############. ####......... .......####.. ####.....#### ####.....#### .....####....
####.....#### .....####.... .......###### ....#######.. ############# ############# ###########.. .......####.. ..#########.. ############# .....####....
####.....#### .....####.... ......######. ....########. ############# ############# ############. ......####... .###########. ############# .....####....
####.....#### .....####.... .....######.. ....########. ############# .........#### ############# ......####... .###########. .############ .....####....
####.....#### .....####.... .....######.. ....#######.. ############# .........#### ############# .....####.... ..#########.. ..########### .....####....
####.....#### .....####.... ....######... .........#### .........#### .........#### ####.....#### .....####.... ####.....#### .........#### .....####....
####.....#### .....####.... ...######.... .........#### .........#### .........#### ####.....#### .....####.... ####.....#### .........#### .....####....
####.....#### .....####.... ..######..... .........#### .........#### .........#### ####.....#### .....####.... ####.....#### .........#### .....####....
####.....#### .....####.... .######...... .........#### .........#### .........#### ####.....#### .....####.... ####.....#### .........#### .............
####.....#### .....####.... .######...... .........#### .........#### .........#### ####.....#### .....####.... ####.....#### .........#### .............
####.....#### .....####.... ######....... ####.....#### .........#### ####.....#### ####.....#### .....####.... ####.....#### .........#### .............
####.....#### .....####.... #####........ ####.....#### .........#### ####.....#### ####.....#### .....####.... ####.....#### .........#### .............
############# ############# ############# ############# .........#### ############# ############# .....####.... ############# ############# .....####....
############# ############# ############# ############# .........#### ############# ############# .....####.... ############# ############# .....####....
.###########. ############# ############# .###########. .........#### .###########. .###########. .....####.... .###########. .###########. .....####....
..#########.. ############# ############# ..#########.. .........#### ..#########.. ..#########.. .....####.... ..#########.. ..#########.. .....####....
"""),
)


def tray_digits(room):
    """(glyphs, scale, gap) for a square room of room px: the set, at a whole multiple (still crisp), whose two digits
    and the gap between them fit the room and stand tallest, a set drawn at that size before a smaller one enlarged;
    glyphs maps each character to its rows."""
    best = None
    for gap, block in TRAY_DIGITS:
        rows = [r.split(" ") for r in block.strip().splitlines()]
        w, h = len(rows[0][0]), len(rows)
        for k in range(1, room // h + 1):
            if (2 * w + gap) * k <= room and (best is None or (h * k, w * k, -k) > best[0]):
                best = ((h * k, w * k, -k), ({c: [r[i] for r in rows] for i, c in enumerate("0123456789!")}, k, gap))
    return best[1]


TASKBAR = {False: (0x20, 0x20, 0x20), True: (0xee, 0xee, 0xee)}  # dark and light taskbar, for the resting tile
WHITE = (0xff, 0xff, 0xff)
FAINT_BELOW = 3.0  # on the resting tile: digits darkened, and the tile given a border, where contrast is under this
# The tray icon's breath while Show Desktop has taken Field Agents away (TrayBreath): one breath every BREATH_PERIOD s
# in BREATH_STEPS swaps of ready-made pictures, the tile at the top of the breath moved BREATH_MIX away from its
# digits' colour (lighter under dark digits, darker under white ones, so they only gain contrast), the white resting
# tile tinted BREATH_TINT toward the level colour (its digits darkened to FAINT_BELOW on the most tinted one), the
# hero's head brightened. Same size and place in every picture; nothing but the colour moves.
BREATH_PERIOD, BREATH_STEPS = 2.4, 10
BREATH_MIX, BREATH_TINT, BREATH_VEIL = 0.4, 0.22, 0.35
HIDDEN_TIP = "Field Agents is hidden. Click to show it."  # the tray's tooltip while the panel is hidden, any way


def mix(a, b, t):
    """Colour a moved the share t toward colour b."""
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def breath_glow(i):
    """The breath's strength (0 to 1) at swap i of BREATH_STEPS: a raised cosine, so it eases in and out; the same
    BREATH_STEPS // 2 + 1 strengths every breath, so its pictures are made once."""
    i %= BREATH_STEPS
    return round((1 - math.cos(2 * math.pi * min(i, BREATH_STEPS - i) / BREATH_STEPS)) / 2, 4)


def light_taskbar():
    """Whether the taskbar is light: Windows' own mode (Settings, Colours, 'Choose your default Windows mode')."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "SystemUsesLightTheme")[0])
    except (OSError, ImportError):
        return False


def usage_image(pct, n, rest=False, light=False, glow=None):
    """The 5h figure drawn at n px: a rounded tile in the level's colour (so it shows on light and dark taskbars),
    the number on it, '!' once the limit is reached (three digits do not fit). Resting (no session working): a
    white tile of the same size and rounding, the digits in the level colour; a colour under 3:1 on white (gold)
    is darkened in its own hue until it reaches it, since a halo muddied the thin 16 px digits (rendered
    2026-12-03); where white is faint on the taskbar (a light one) the tile gets a 1 px border in the level
    colour. glow (0 to 1, None outside it): one picture of the breath (TrayBreath), the digits the same in every
    picture of it and readable on each (BREATH_MIX, BREATH_TINT)."""
    import colorsys
    from PIL import Image, ImageDraw
    pct = int(round(max(0, min(100, pct))))
    bg = next(c for top, c in LEVELS if pct < top)
    ink = max(INK, key=lambda t: contrast(bg, t))
    text = "!" if pct >= 100 else str(pct)
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box, radius = (0, 0, n - 1, n - 1), max(2, n // 7)  # the whole slot, corners barely round
    pad = 1 if radius < 3 else 2  # tile round the digits: from 24 px the rounder corners would touch a digit's corner
    if rest:
        border = 1 if contrast(WHITE, TASKBAR[light]) < FAINT_BELOW else 0
        tile = WHITE if glow is None else mix(WHITE, bg, BREATH_TINT * glow)
        far = WHITE if glow is None else mix(WHITE, bg, BREATH_TINT)  # the breath's most tinted tile
        d.rounded_rectangle(box, radius=radius, fill=tile, outline=bg if border else None, width=border)
        h, l, s = colorsys.rgb_to_hls(*(v / 255.0 for v in bg))
        ink, k = bg, 0
        while contrast(ink, far) < FAINT_BELOW:
            k += 1
            ink = tuple(int(round(v * 255)) for v in colorsys.hls_to_rgb(h, l * (1 - k / 100.0), s))
        room = n - 2 * pad - 2 * border  # white round the digits, inside the border
    else:
        # the breath moves the tile away from its digits' colour, so they only gain contrast
        away = WHITE if contrast(ink, WHITE) > contrast(ink, (0, 0, 0)) else (0, 0, 0)
        d.rounded_rectangle(box, radius=radius, fill=bg if glow is None else mix(bg, away, BREATH_MIX * glow))
        room = n - 2 * pad
    shape = im.getchannel("A")  # the digits never run past the tile's rounded corners
    glyphs, k, gap = tray_digits(room)
    w, h = len(glyphs["0"][0]) * k, len(glyphs["0"]) * k
    x0, y0 = (n - len(text) * (w + gap * k) + gap * k) // 2, (n - h) // 2
    for i, c in enumerate(text):
        for y, row in enumerate(glyphs[c]):
            for x, v in enumerate(row):
                if v == "#":
                    left, top = x0 + i * (w + gap * k) + x * k, y0 + y * k
                    d.rectangle((left, top, left + k - 1, top + k - 1), fill=ink)
    im.putalpha(shape)
    return im


def resting(im):
    """The hero's head while no session works: the same picture grey and faded."""
    grey = im.convert("LA").convert("RGBA")
    grey.putalpha(im.getchannel("A").point(lambda a: a * 55 // 100))
    return grey


def five_hour(lim, now, window="five_hour", shown="%H:%M"):
    """(percent, reset time) of the 5h window (or another window, its reset shown as shown), or None when there is
    no figure or it is past its reset."""
    v = lim.get(window)
    try:
        if v and v.get("used_percentage") is not None and float(v.get("resets_at")) > now:
            return float(v["used_percentage"]), time.strftime(shown, time.localtime(float(v["resets_at"])))
    except (TypeError, ValueError):
        pass
    return None


def bg_only(s, t):
    """Whether a session Claude Code reports busy is free for a prompt (asked 2026-12-13): its own turn has ended in
    its transcript (t: agent-reply.py's Transcript, t.ended) while background work it started still runs (child runs,
    subagents, an outside agent). Claude Code 2.1.346 keeps "busy" in the session file for as long as a background
    agent runs, across the turns that end meanwhile (measured), while its input box takes prompts. Anything less sure
    (the transcript not read, no turn end after the last line of a turn, no background work seen) stays busy."""
    return bool(s.get("status") == "busy" and not s.get("waiting") and t is not None and t.ended
                and (s.get("bg") or s.get("agents")))


def working(s):
    """Whether a session counts as working, the card's own test (agent-panel.html groupOf() == "busy"): open, not
    asking, and either Claude is mid-turn or background work (child runs, subagents, an outside agent) runs.
    Waiting for the user, idle and closed do not count."""
    return bool(s.get("status")) and not s.get("waiting") and (
        s["status"] == "busy" or bool(s.get("bg")) or bool(s.get("agents")))


def tray_key(busy=None):
    """What the tray's picture shows: (icon size, any session working: True, False, or None before the first
    scan, drawn as working, light taskbar, the figure's window: "5h" while the limit data carries a 5h window
    (five_hour_window()), else "Week" (the weekly figure in its place, the same tile and colour steps as the Week
    row; asked 2026-12-06), percent or None while there is no current figure, reset time)."""
    lim = read_limits()
    if five_hour_window(lim):
        label, u = "5h", five_hour(lim, time.time())
    else:
        label, u = "Week", five_hour(lim, time.time(), "seven_day", "%a %H:%M")
    return (tray_size(), busy, light_taskbar(), label) + (
        (None, None) if u is None else (int(round(max(0, min(100, u[0])))), u[1]))


def tray_image(key):
    """The picture for a tray_key(): the 5h figure (the weekly one while there is no 5h window), or the hero's head
    while there is none; on a white tile, or the head greyed, while no session works."""
    n, busy, light, _, pct, _ = key
    if pct is None:
        return resting(logo_image(n)) if busy is False else logo_image(n)
    return usage_image(pct, n, rest=busy is False, light=light)


def breath_image(key, glow):
    """One picture of the tray's breath (TrayBreath) for a tray_key(): tray_image()'s picture at that strength. The
    figure's tile moved away from its digits' colour (usage_image()); the hero's head brightened, a resting (grey,
    faded) one toward its colours."""
    from PIL import Image
    n, busy, light, _, pct, _ = key
    if pct is not None:
        return usage_image(pct, n, rest=busy is False, light=light, glow=glow)
    im = logo_image(n)
    if busy is False:
        return Image.blend(resting(im), im, glow)
    veil = Image.new("RGBA", im.size, WHITE + (255,))
    veil.putalpha(im.getchannel("A"))
    return Image.blend(im, veil, BREATH_VEIL * glow)


def tray_tip(key, count=None, hidden=False):
    """The tooltip: how many sessions work (count; None before the first scan says nothing), then the figure the
    icon shows: the 5h one (or that it has none yet), else the weekly one, said only while it is current. hidden:
    the panel is hidden (the tray, Ctrl+Alt+C, its hide button, Show Desktop): first that a click shows it, the rest
    on the next line."""
    label, pct, reset = key[-3:]
    parts = [] if count is None else ["%d working" % count if count else "all idle"]
    if pct is not None:
        parts.append("%s %d %%, resets %s" % (label, pct, reset))
    elif label == "5h":
        parts.append("5h no figure yet")
    if hidden:
        return HIDDEN_TIP + ("\n" + " · ".join(parts) if parts else "")
    return "Field Agents" + (": " + " · ".join(parts) if parts else "")


def load_opts():
    opts = {"alerts": True, "sound": True, "dock": "right"}
    try:
        opts.update(json.load(open(OPTS_FILE, encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return opts


def load_alerted():
    """The questions already announced, {session id: [what it waits for, since when]}; kept so a restart of the
    panel does not knock again for one still on screen."""
    try:
        with open(ALERTED_FILE, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def save_alerted(alerted):
    try:
        os.makedirs(os.path.dirname(ALERTED_FILE), exist_ok=True)
        with open(ALERTED_FILE, "w", encoding="utf-8") as f:
            json.dump(dict(list(alerted.items())[-ALERTED_MAX:]), f)
    except OSError:
        pass  # only a restart would knock once more


def save_opts(opts):
    os.makedirs(STATE_DIR, exist_ok=True)
    json.dump(opts, open(OPTS_FILE, "w", encoding="utf-8"))


def tray(events, opts, hidden=lambda: False):
    try:
        import pystray
        from pystray._util import win32
    except ImportError:
        return None

    class Icon(pystray.Icon):
        def _assert_icon_handle(self):
            """pystray asks LoadImage for the default size (SM_CXICON, 32 px at 100 %) and the tray shrinks that to
            16; the figure is drawn at the tray's own size, so it is loaded at exactly that size."""
            if self._icon_handle:
                return
            self._icon_handle = self.handle_of(self.icon)

        @staticmethod
        def handle_of(im):
            """An icon handle for a picture, at exactly its size (a one-size ICO loaded at that size)."""
            n = im.width
            fd, path = tempfile.mkstemp(".ico")
            try:
                with os.fdopen(fd, "wb") as f:
                    im.save(f, format="ICO", sizes=[(n, n)])
                return win32.LoadImage(None, path, win32.IMAGE_ICON, n, n, win32.LR_LOADFROMFILE)
            finally:
                os.remove(path)

        def show_handle(self, h):
            """The tray shows this icon handle (one of TrayBreath's ready-made pictures) in place of the icon's own,
            which stays as it was; None puts the icon's own picture back. One Shell_NotifyIcon call, nothing drawn or
            loaded."""
            if h is None:
                self._assert_icon_handle()
                h = self._icon_handle
            self._message(win32.NIM_MODIFY, win32.NIF_ICON, hIcon=h)

        @staticmethod
        def free_handle(h):
            win32.DestroyIcon(h)

        def __call__(self):
            """A left click on the icon (pystray calls this on WM_LBUTTONUP): every window of claude-plus hidden or
            shown again (tray_click(), Panel.toggle()), with when it was made and the window in front then (see
            tray_stale())."""
            events.put("tray:%.3f:%d" % (time.time(), user32.GetForegroundWindow() or 0))

        def _on_notify(self, wparam, lparam):
            """pystray's handler of the icon's mouse messages: a right click (WM_RBUTTONUP) opens the menu, noted first,
            so the menu's Show or Hide knows when its press was (kept_view())."""
            if lparam == 0x0205:
                self.menu_at = time.time()
            return super()._on_notify(wparam, lparam)
    menu = pystray.Menu(
        # the same as the left click, without tray_stale(): the menu made pystray's own window the foreground
        pystray.MenuItem("Show or Hide  (Ctrl+Alt+C)",
                         lambda icon: events.put("toggle:%.3f" % (getattr(icon, "menu_at", 0) or time.time())),
                         default=True),
        pystray.MenuItem("Refresh", lambda: events.put("refresh")),
        # only while the panel has taken any session terminal off the taskbar (hide_off_taskbar())
        pystray.MenuItem("Show All Terminals", lambda: events.put("show-terminals"), visible=lambda _: hidden()),
        pystray.MenuItem("Dock on the Right", lambda: events.put("dock:right"),
                         checked=lambda _: opts["dock"] != "top", radio=True),
        pystray.MenuItem("Dock at the Top", lambda: events.put("dock:top"),
                         checked=lambda _: opts["dock"] == "top", radio=True),
        pystray.MenuItem("Alerts", lambda: events.put("opt:alerts"), checked=lambda _: opts["alerts"]),
        pystray.MenuItem("Alert Sound", lambda: events.put("opt:sound"), checked=lambda _: opts["sound"]),
        pystray.MenuItem("Quit", lambda: events.put("quit")))
    key = tray_key()
    icon = Icon("agent-panel", tray_image(key), tray_tip(key), menu=menu)
    icon.key = key
    icon.run_detached()
    return icon


class TrayBreath:
    """While Show Desktop has taken Field Agents away (Panel.desk_hide()), the tray icon says "I am here": it
    breathes, one breath every BREATH_PERIOD s, so a person who did not take it away sees where a click brings it
    back. Its pictures (breath_image(), BREATH_STEPS // 2 + 1 strengths) are made once for the icon's tray_key() and
    swapped by handle (the icon's show_handle(): one Shell_NotifyIcon call, which Explorer redraws), made again only
    when the key changes (the figure, its colour, the size). With Windows' animations off (animations_on(), the
    setting a browser reads as reduced motion) one still picture, the breath's top, instead. stop() ends it at once
    and puts the icon's own picture back. Its own thread only while it breathes; nothing runs otherwise."""

    def __init__(self, icon, image_of=breath_image, animate=None):
        self.icon, self.image_of, self.animate = icon, image_of, animate or animations_on  # defined further down
        self.on, self.wake, self.lock, self.gen = False, threading.Event(), threading.Lock(), 0
        self.made, self.handles = None, {}  # the key the handles were made for, {strength: icon handle}
        self.began, self.cost = None, ""  # what stop() writes to panel.log: the two processes' share meanwhile

    def handle(self, glow):
        key = self.icon.key
        if key != self.made:
            for h in self.handles.values():
                self.icon.free_handle(h)
            self.made, self.handles = key, {}
        if glow not in self.handles:
            self.handles[glow] = self.icon.handle_of(self.image_of(key, glow))
        return self.handles[glow]

    def show(self, glow):
        with self.lock:
            if self.on:
                self.icon.show_handle(self.handle(glow))

    def start(self):
        with self.lock:
            if self.on:
                return
            self.on, self.gen = True, self.gen + 1
            self.wake.clear()
        self.began = (time.time(), self.cpu())
        if self.animate():
            threading.Thread(target=self.run, args=(self.gen,), daemon=True).start()
        else:
            self.show(1.0)  # still: the breath's top, one picture

    def refresh(self):
        """The icon's own picture changed (Panel.tray_update()): the still picture follows at once; a breath takes
        the new pictures at its next swap."""
        if self.on and not self.animate():
            self.show(1.0)

    @staticmethod
    def cpu():
        """(this process's, Explorer's) CPU time so far: each swap is one Shell_NotifyIcon call, which Explorer
        redraws, so what the breath costs is read in both (whole processes: upper bounds, everything else they did
        meanwhile counted too)."""
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(user32.GetShellWindow(), ctypes.byref(pid))
        return cpu_seconds(os.getpid()), cpu_seconds(pid.value) if pid.value else None

    def run(self, gen):
        i = 0
        while not self.wake.wait(BREATH_PERIOD / BREATH_STEPS) and gen == self.gen:
            i += 1
            self.show(breath_glow(i))

    def stop(self):
        with self.lock:
            if not self.on:
                return
            self.on = False
            self.wake.set()
            self.icon.show_handle(None)
        self.cost = ""
        if self.began:
            (t0, (a0, b0)), (a1, b1) = self.began, self.cpu()
            secs = max(time.time() - t0, 0.001) * (os.cpu_count() or 1)
            self.cost = "breath %s, panel %s explorer %s of the PC (whole processes)" % ("on" if self.animate() else "still", *(
                "%.3f %%" % (100 * (y - x) / secs) if x is not None and y is not None else "?" for x, y in
                ((a0, a1), (b0, b1))))


# ---------- the window: agent-panel.html in a WebView2 window (mindmap desktop-apps.md) ----------
def ago(ts):
    d = time.time() - ts
    if d < 60:
        return "now"
    if d < 3600:
        return "%dm" % (d // 60)
    if d < 86400:
        return "%dh" % (d // 3600)
    if d < 172800:
        return "yesterday"
    if d < 7 * 86400:
        return "%dd" % (d // 86400)
    d = datetime.datetime.fromtimestamp(ts)
    return d.strftime("%d %b" if d.year == datetime.datetime.now().year else "%d %b %Y").lstrip("0")



WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def own_window(title, visible=True):
    """The top window of this process with this title (a visible one, unless visible=False)."""
    found = []

    def each(h, _):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == os.getpid() and (user32.IsWindowVisible(h) or not visible) and window_title(h) == title:
            found.append(h)
            return False
        return True
    user32.EnumWindows(WNDENUMPROC(each), 0)
    return found[0] if found else None


def quiet_forms():
    """pywebview (6.2) activates every window it makes, and a panel that may take the foreground (started at
    sign-in, or from the window in front) handed it to each in turn, the last (the hidden preview) keeping it:
    the form's constructor sets MinimumSize and TopMost, which WinForms applies with SetWindowPos without
    SWP_NOACTIVATE (TopMost always; MinimumSize unless it is the 0 x 0 it already has, hence min_size=(0, 0) at
    create_window); Form.Show() is SW_SHOW, a hidden window too (made with Show() then Hide()); on a TopMost form
    Show() also moves the keyboard into WebView2, which takes it into its own window about 0.4 s later; and the
    Shown handler moves it there on every window. pywebview's focus=False only adds WS_EX_NOACTIVATE, which stops
    a click, not a call. pywebview's form is replaced, before webview.start(), by a subclass that sets TopMost
    itself, with SWP_NOACTIVATE (WinForms then counts the form not TopMost, so Show() moves no focus), shows the
    form first with SW_SHOWNOACTIVATE (WinForms reads that WM_SHOWWINDOW and counts it visible, so pywebview's
    Show() has nothing left to do), and whose Shown handler keeps only its signal. The keyboard WinForms then hands
    the page comes in as it left, never as a Tab (no_tab_in()). It also turns off Ctrl+wheel
    zoom (pywebview turns it on): the panel decides the zoom of every page (Panel.zoom()), and a page zoomed by hand
    in a window sized for it would be cut off. A pywebview without these parts is left as it is."""
    try:
        from webview.platforms import winforms
        view = winforms.BrowserView
        base = view.BrowserForm
        base.on_shown
    except Exception:
        return

    def no_hand_zoom(sender, args):
        try:
            sender.CoreWebView2.Settings.IsZoomControlEnabled = False
        except Exception:
            pass

    def no_tab_in(sender, args):
        """The keyboard given to the page by the window alone comes in as it left, never as a Tab (asked 2026-12-29:
        the head's first button wore the focus ring when the panel opened). WinForms activating a form with no
        active control calls the WebView2's Select(directed, forward), which keeps Next in _lastMoveFocusReason;
        the next WM_SETFOCUS (the panel taking the foreground at start, shown again from the tray or Ctrl+Alt+C)
        then runs OnGotFocus, which raises GotFocus first and then calls MoveFocus(that reason): Next focuses the
        page's first control as a Tab would, so :focus-visible rings it. Set to Programmatic here, between the two:
        the page keeps what the person had focused, or nothing; their first Tab rings the first control."""
        try:
            from Microsoft.Web.WebView2.Core import CoreWebView2MoveFocusReason
            from System.Reflection import BindingFlags
            t = sender.GetType()
            while t is not None:
                f = t.GetField("_lastMoveFocusReason", BindingFlags.Instance | BindingFlags.NonPublic)
                if f is not None:
                    f.SetValue(sender, CoreWebView2MoveFocusReason.Programmatic)
                    return
                t = t.BaseType
        except Exception:
            pass

    class Form(base):
        def __init__(self, window, cache_dir):
            super().__init__(window, cache_dir)
            try:  # after pywebview's own handler, which turns it on
                self.browser.webview.CoreWebView2InitializationCompleted += no_hand_zoom
            except Exception:
                pass
            try:
                self.browser.webview.GotFocus += no_tab_in
            except Exception:
                pass
            if window.hidden:
                self.Opacity = 0  # never seen in its moment on screen; pywebview hides it and sets it back to 1
            user32.ShowWindow(self.Handle.ToInt64(), 4)  # SW_SHOWNOACTIVATE

        @property
        def TopMost(self):
            return getattr(self, "quiet_top", False)

        @TopMost.setter
        def TopMost(self, on):
            self.quiet_top = on
            if self.IsHandleCreated:  # HWND_TOPMOST or HWND_NOTOPMOST; SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
                user32.SetWindowPos(self.Handle.ToInt64(), -1 if on else -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

        def on_shown(self, *_):  # bound by the constructor in place of pywebview's
            self.shown.set()
    view.BrowserForm = Form


def allow_microphone(title):
    """The reply window records the microphone while Space is held in an answer box (dictation). WebView2 asks the
    user with a dialog of its own before a page may use it, every time in private mode; the window titled `title`
    answers Allow itself, for the microphone alone (every other permission keeps WebView2's own answer). The page is
    loaded from its file for this: a page given as a string is about:blank, not a secure context, and has no
    navigator.mediaDevices. Called after quiet_forms(), on the form class it left; a pywebview without these parts is
    left as it is."""
    try:
        from webview.platforms import winforms
        base = winforms.BrowserView.BrowserForm
    except Exception:
        return

    class Form(base):
        def __init__(self, window, cache_dir):
            super().__init__(window, cache_dir)
            if window.title != title or not getattr(self, "browser", None):
                return

            def ready(sender, args):
                try:
                    from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState

                    def asked(_, a):
                        if a.PermissionKind == CoreWebView2PermissionKind.Microphone:
                            a.State = CoreWebView2PermissionState.Allow
                    sender.CoreWebView2.PermissionRequested += asked
                except Exception:
                    pass  # WebView2's own question then shows
            try:
                self.browser.webview.CoreWebView2InitializationCompleted += ready
            except Exception:
                pass
    winforms.BrowserView.BrowserForm = Form


def ok(t):
    return {"t": t, "err": False}


def opening(t, head):
    """A session starting: the page shows head over the card's name in a bubble from the card's hero, which stays
    until the card shows the session open; t is what a screen reader hears."""
    return {"t": t, "err": False, "opening": head}


def err(t):
    """A failure: it stays on screen until the next click or Esc, and says what to do about it."""
    return {"t": t, "err": True}


def away_err(away, path=None):
    """The refusal for a folder that is away (away_cause()), with the kind whose block of the page's guide, "How to
    avoid this" under it, comes first, and Show in Explorer beside it when the folder or the one holding it is there
    (`show`: explorer_target()'s "select" or "open", else False); None for no cause."""
    if not away:
        return None
    return dict(err(away["say"]), avoid=away["kind"], show=(explorer_target(path) or (False,))[0])


def band_layout(room, n, head, want=None, swant=None):
    """Logical pixels. room: from the strip's right end to the screen's left edge, where the reply window stands flush.
    want, swant: the widths the user sized the reply window and the strip to (None: their own). Returns (cols, rows,
    strip_w, reply_w): the columns and rows of a strip of n screenshots and its width (0 with none), and the width of
    the reply window left of it (0 without a head). Each window keeps its own width (2026-12-06): the strip the user's
    (as many columns as it holds, one at least), else as many columns as it has screenshots up to the reply window's
    default width (REPLY_W, or half the room less SHOT_GAP when narrower), a full row then spreading its cards over
    that width; the reply window the user's, else REPLY_W, never past the room the strip and SHOT_GAP leave. When
    that default holds fewer than two columns, the strip takes one and the reply window the rest. A strip the user
    sized wider than the room leaves the reply window REPLY_MIN_W (or want when smaller). The strip keeps SHOT_X at
    its right for its close button."""
    step = SHOT_W + SHOT_PAD
    base = SHOT_PAD + SHOT_X
    pref = want or REPLY_W
    if not n:
        return 0, 0, 0, (max(0, min(pref, int(room))) if head else 0)
    if swant:
        sw = max(base + step, int(swant))
        if head:
            sw = max(base + step, min(sw, int(room - SHOT_GAP - min(pref, REPLY_MIN_W))))
        cols = max(1, int((sw - base) // step))
    else:
        cap = int(min(REPLY_W, (room - SHOT_GAP) // 2)) if head else int(room)
        fit = int((cap - base) // step)
        if head and fit >= 2:
            cols = min(n, fit)
            sw = cap if n >= fit else base + cols * step
        else:
            fit = int((room - base - (min(pref, REPLY_MIN) + SHOT_GAP if head else 0)) // step)
            cols = max(1, min(n, fit))
            sw = base + cols * step
    rows = -(-n // cols)
    reply_w = max(0, min(pref, int(room - sw - SHOT_GAP))) if head else 0
    half = int(min(REPLY_W, (room - SHOT_GAP) // 2))
    if head and not want and half >= base + 2 * step:  # never sized: half the room at most, a full row as wide
        reply_w = min(reply_w, half)
    return cols, rows, sw, reply_w


BAND_MAX = 8000           # logical pixels: the most room band_fit() lays the band out in


def band_fit(room, n, head, want=None, swant=None, low=REPLY_MIN_W):
    """The zoom (1 or less) of the strip's and the reply window's pages, and the room in logical px they are laid out
    in (room / zoom). band_layout() shares out the room it is given, but under low (REPLY_MIN_W, or reply_min_w() with
    the History list open) the reply window's bars no
    longer fit whole and its page would be cut off, and a one-column strip wider than the room would be cut off
    too. When the room is that short (a high display scale, a large Text size, a small screen), the band is laid
    out in the least room where neither happens and both pages are drawn that much smaller (fit_zoom()'s rule for
    the band); with room enough, 1 and the room as given."""
    def fits(r):
        _, _, strip_w, reply_w = band_layout(r, n, head, want, swant)
        return strip_w <= r and (not head or reply_w >= low)
    if room <= 0:
        return 1.0, room
    r = room
    while not fits(r) and r < BAND_MAX:
        r += 1
    return (room / r, r) if r > room else (1.0, room)


def reply_min_w(hist):
    """Logical pixels: the least width of the reply window. The History list shown by the user (hist True) needs its
    width beside the bottom bar's row; folded by the user (False), or with no choice kept (None: the page folds it
    in a window narrower than HIST_NARROW, which is wider than this), its strip's."""
    return REPLY_MIN_MAIN + (HIST_LIST_W if hist is True else HIST_STRIP_W)


def reply_low(head):
    """Logical pixels: the least height of the reply window sized by the user, for a head head tall as its page
    measured it (0: not yet, the least head): the head and REPLY_MIN_BODY under it."""
    return max(REPLY_MIN_H, int(head or 0) + REPLY_MIN_BODY)


def reply_height(natural, want, room, folded, low=REPLY_MIN_H):
    """Logical pixels: the reply window's height. Folded, its head (natural). Sized by the user (want), that height,
    at least low (reply_low(): a saved height from before, or a head grown since, raises it): the replies scroll
    inside when they are longer and leave room below when shorter. Otherwise as tall as its content (natural; 120
    before the page has measured it). Never past room (down to REPLY_BELOW above the work area's bottom), never
    under 40."""
    if want and not folded:
        h = max(min(low, room), min(want, room))
    else:
        h = min(natural or 120, room)
    return max(40, h)


def sized(edge, box, dx, dy, low, wa):
    """Screen pixels. A resize grip dragged dx, dy from the press: edge holds the sides it moves (l, r, t, b); box:
    (x, y, w, h) of its window at the press; low: that window's least (w, h); wa: the work area (left, top, right,
    bottom). Returns the window's (x, y, w, h) now: the dragged sides follow the pointer, the others stay; never under
    its least size, never out of the work area. One window only: the strip and the reply window are sized each on
    its own, the other never moved or sized by it (2026-12-06)."""
    x, y, w, h = box
    r, b = x + w, y + h
    if "l" in edge:
        x = min(max(wa[0], x + dx), r - low[0])
    if "r" in edge:
        r = max(min(wa[2], r + dx), x + low[0])
    if "t" in edge:
        y = min(max(wa[1], y + dy), b - low[1])
    if "b" in edge:
        b = max(min(wa[3], b + dy), y + low[1])
    x, y, r, b = (int(round(v)) for v in (x, y, r, b))  # whole pixels: a least size at a scale is fractional
    return x, y, r - x, b - y


def band_first(who):
    """The state of a window's first place and first size, the only link between the strip ("strip") and the reply
    window ("reply"): one let go near its first place takes both (2026-12-06). A fresh dict each time."""
    if who == "strip":
        return {"strip_at": None, "strip_want": [None, None]}
    return {"reply_at": None, "reply_want": [None, None]}


def snap(box, places, xs, ys, t):
    """Where a window let go at box (x, y, w, h) in screen pixels settles: the magnet. places, in order of
    preference: {"name", "to": (x, y) its top-left there, "how"}; "how" is "tl" (its top-left within t of "to",
    straight line, t itself counting) or "tr" (its top-right within t of the place's, whose width is "w"). The first
    place it is near wins: (name, x, y). Else each axis on its own: the nearest line within t of xs (or ys), each
    (line, side), side "l" or "t" putting the window's left or top on the line, "r" or "b" its right or bottom;
    (None, x, y), a side with no line near staying where it was let go."""
    x, y, w, h = box
    for p in places:
        px, py = p["to"]
        cx, qx = (x + w, px + p["w"]) if p["how"] == "tr" else (x, px)
        if (cx - qx) ** 2 + (y - py) ** 2 <= t * t:
            return p["name"], px, py

    def axis(v, size, lines):
        best = None
        for line, side in lines:
            to = line if side in ("l", "t") else line - size
            if abs(to - v) <= t and (best is None or abs(to - v) < abs(best - v)):
                best = to
        return v if best is None else best
    return None, axis(x, w, xs), axis(y, h, ys)


def short(title, n=40, end=""):
    """A title cut to n characters; a cut one ends in "…" and takes no further ending."""
    return title + end if len(title) <= n else title[:n].rstrip() + "…"


class Api:
    """What the page may call, as window.pywebview.api.<name>; each returns {"t": message, "err": bool}
    or None, shown under the card it was about."""

    def __init__(self, panel):
        self._p = panel

    def ready(self):
        self._p.page_ready = True
        self._p.after_update()
        self._p.push(force=True)
        self._p.events.put("scale")  # a page up later than SCALE_WAIT sizes the windows by its scale now

    def signup_submit(self, email, terms, marketing):
        """The sign-up form's Continue: {"ok": True} or {"err": key} (agent-panel-signup.py signup()); with "wait",
        the "Check your e-mail" screen's state, when the account waits for its e-mail."""
        return signup_press(lambda mod: mod.signup(email, terms, marketing))

    def act(self, kind, what):
        """agent-acts.js: one action in the panel (a press, a key, an error shown) for Report a Bug's ring."""
        self._p.report_act("panel", kind, what)

    def report_open(self):
        """The bug button: the report prepared (pictures taken now, masked), what the form shows; or {err, t}."""
        self._p.used = time.time()
        return self._p.report_open()

    def report_image(self, key, show):
        """Show Text / Cover Text on one picture: {"src"} of the picture as it will now be sent."""
        return self._p.report_image(key, bool(show))

    def report_keep(self, key, on):
        """Remove / Add Back on one picture."""
        return self._p.report_keep(key, bool(on))

    def report_send(self, text, email):
        """Send: {"ok", "id"} or {"err", "t"} (with "fields" for a field the server or the check refused)."""
        return self._p.report_send(text, email)

    def report_close(self):
        self._p.report = None

    def bugs_open(self, rid):
        """Open on a bug inbox line: its summary.md."""
        return self._p.bugs_open(int(rid))

    def bugs_dismiss(self, rid):
        self._p.bugs_dismiss(int(rid))

    def signup_resend(self):
        """Resend E-mail on that screen (resend())."""
        return signup_press(lambda mod: mod.resend())

    def signup_change(self, email):
        """Change E-mail's Send Link (change_email())."""
        return signup_press(lambda mod: mod.change_email(email))

    def update_now(self):
        self._p.used = time.time()
        self._p.update_now()

    def update_later(self):
        self._p.update_later()

    def check_updates(self):
        self._p.used = time.time()
        self._p.check_now()

    def repair_again(self):
        """Try Again in the bottom note under a failed Claude Code update repair (Panel.retry_repair())."""
        self._p.used = time.time()
        return self._p.retry_repair()

    def signin(self):
        """Sign In in the sign-in line (Panel.signin_start())."""
        self._p.used = time.time()
        return self._p.signin_start()

    def signin_cancel(self):
        """Cancel while the sign-in waits for the browser (Panel.signin_cancel())."""
        self._p.used = time.time()
        return self._p.signin_cancel()

    def sizes_dismiss(self):
        self._p.sizes_dismiss()

    def sizes_doc_plan(self):
        try:
            return self._p.sizes_doc_plan()
        except Exception:
            return err("Could not read the limits doc.")

    def sizes_doc_write(self):
        try:
            return self._p.sizes_doc_write()
        except Exception:
            return err("Could not write the limits doc. Nothing was changed.")

    def sizes_link(self, key):
        # a size limit's source page in the browser (only the pages agent-panel-limits.py names)
        try:
            return self._p.sizes_link(str(key))
        except Exception:
            return err("Could not open this.")

    def scaled(self):
        # the page was resized: the scale it is drawn at may have changed (Windows' Text size); read on the poll loop
        self._p.events.put("scale")

    def click(self, sid):
        return self._p.card_press(sid)

    def quiet(self, on):
        self._p.quiet(bool(on))

    def front(self):
        self._p.raise_panel()  # a right-click on an open session's card: its menu takes the keyboard (quiet())

    def open(self, sid):
        self._p.pick_card(sid)
        return self._p.open(sid)

    def new_folders(self):
        try:
            return recent_folders(list(self._p.sessions), made=made_folders())
        except Exception:
            return []

    def new_parent(self):
        """New Folder…'s place to start with (default_parent()): {path, name}."""
        try:
            path = default_parent(recent_folders(list(self._p.sessions), made=made_folders()))
        except Exception:
            path = os.path.expanduser("~")
        return {"path": path, "name": folder_name(path)}

    def check_folder(self, parent, name):
        try:
            return name_problem(str(parent), str(name)) if name else None
        except Exception:
            return None

    def make_folder(self, parent, name):
        self._p.used = time.time()
        with new_lock:  # its card goes into Panel.fresh before another start picks a name (start_new())
            return make_folder(str(parent), str(name), sessions=list(self._p.sessions), watch=self._p.watch_launch,
                               remember=remember_made, fresh=self._p.add_fresh)

    def pick_parent(self, start):
        self._p.used = time.time()
        return self._p.pick_parent(str(start))

    def new_session(self, path):
        self._p.used = time.time()
        p = self._p
        with new_lock:  # the name is chosen and the card added in one step (start_new())
            return start_new(str(path), sessions=list(p.sessions), watch=p.watch_launch, fresh=p.add_fresh,
                             taken=lambda: titles_in_use(p.sessions, p.fresh))

    def drop_new(self, sid):
        # the page has shown a new session's failure long enough and taken its card out
        self._p.drop_fresh(str(sid))

    def pick_folder(self):
        self._p.used = time.time()
        return self._p.pick_folder()

    def set_hidden(self, sid, on):
        self._p.set_hidden(sid, on)

    def rename(self, sid, name):
        self._p.used = time.time()
        r = self._p.rename(sid, name)
        # one line per Rename from a card, so a name that did not reach a session can be traced afterwards; the
        # name itself stays out of the log
        said, given = str((r or {}).get("t") or ""), clean_name(name)
        said = said.replace(given, "<name>") if given else said
        append_log(PANEL_LOG, "rename", str(sid)[:8], "done" if r and not r.get("err") else "refused: " + said)
        return r

    def close(self, sid):
        return self._p.close(sid)

    def back(self, sid):
        return self._p.back(sid)

    def delete(self, sid):
        return self._p.delete(sid)

    def close_delete(self, sid):
        return self._p.close_delete(sid)

    def keep_here(self, sid):
        self._p.used = time.time()
        return self._p.keep_here(sid)

    def show_folder(self, sid):
        return self._p.show_folder(sid)

    def hide(self):
        """The panel's own hide button: always hides (it is clicked on a panel the user sees, even partly covered)."""
        self._p.events.put("hide")

    def drag(self, ox, oy):
        self._p.drag(ox, oy)

    def region(self, rects):
        self._p.region(rects)

    def hero(self, rect):
        """The header's mascot as the page lays it out ([x, y, w, h], css px): what the paste bubble's arrow aims at."""
        try:
            self._p.hero_css = tuple(float(v) for v in rect[:4])
        except (TypeError, ValueError):
            self._p.hero_css = None

    def peek(self, sid):
        try:
            return self._p.peek(sid)
        except Exception:
            return None

    def column(self, sid, top):
        try:
            self._p.column(sid, float(top))
        except Exception:
            self._p.column_off()

    def column_off(self):
        self._p.column_off()

    def strip(self):
        self._p.events.put("strip")

    def reply_window(self):
        self._p.events.put("reply-window")

    def servers_open(self, on):
        """The Servers section opened or closed: sampled often while open, and once at once on opening."""
        self._p.srv_open = bool(on)
        if on:
            self._p.srv_wake.set()

    def front_own(self):
        """The page lost the keyboard while a server's Close is being confirmed: whether the window in front now is
        one of this process's own, or none while Windows hands the foreground on (the confirm stays), or another
        program's (the user went on: it closes)."""
        fg = user32.GetForegroundWindow()
        return not fg or bool(own(fg))

    def server_close(self, key):
        """Yes, Close on one server: {"t", "err"} under its row (agent-panel-servers.py close())."""
        p = self._p
        if not p.servers:
            return err("The servers list is not available.")
        r = p.servers.close(str(key), p.session_pids())
        append_log(PANEL_LOG, "server close: %s" % ("closed" if not r.get("err") else r.get("t")))
        p.srv_wake.set()
        return r

    def server_keep(self, keep, on):
        """Keep on one server ("<port> <program>"): never marked idle, listed last; Keep again takes it back."""
        p = self._p
        kept = [k for k in (p.opts.get("servers_keep") or []) if k != keep]
        if on:
            kept.append(str(keep))
        p.opts["servers_keep"] = kept
        save_opts(p.opts)
        p.push()

    def status_page(self):
        try:
            os.startfile(STATUS_PAGE)  # the default browser
        except OSError:
            return err("Could not open the browser. The page is " + STATUS_PAGE)
        return None

    def spend_link(self, which):
        # a link icon in the spending section: claude.ai's usage page or platform.claude.com's billing
        try:
            return open_spend(str(which))
        except Exception:
            return err("Could not open this.")

    def set_balance(self, which, part, text):
        # an amount in the spending section, corrected in place to what the kind's own page shows
        try:
            return set_balance(str(which), str(part), text)
        except Exception:
            return err("Could not save this.")

    def about_link(self, which):
        # a link in the settings view's About section: the mail app, LinkedIn or the license on GitHub (open_credit())
        try:
            return open_credit(str(which))
        except Exception:
            return err("Could not open this.")

    def settings(self):
        try:
            return settings_rows()
        except Exception:
            return []

    def notes_toggle(self, port):
        # a server row's Page Notes button: opens or closes Page Notes on that server's page
        try:
            return self._p.notes_toggle(port)
        except Exception as e:
            return err("Page Notes failed: %s." % type(e).__name__)

    def notes_copy(self, which):
        # the Page Notes row's Copy ("bookmark") and Copy for the Console ("console"); Copy the Bookmark under a row
        try:
            m = self._p.reply_mod
            return notes_copy(str(which), lambda t: bool(m) and bool(m.set_clipboard_text(t)))
        except Exception:
            return err("Not copied.")

    def set_setting(self, key, value):
        try:
            out = set_setting(key, value)
        except Exception as e:
            return err("Not saved: %s" % e)
        if key in ("servers_idle_minutes", "keepalive_max", "keepalive") and not out.get("err"):
            self._p.push()  # the Servers list judges its samples again with the new time now; the cards' cache
            # marks and their tooltips take the new keep-alive setting now
        return out


class AlertApi:
    """What the alert page may call."""

    def __init__(self, panel):
        self._p = panel

    def ready(self):
        self._p.alert_up()

    def go(self, sid):
        self._p.alert_go(sid)

    def dismiss(self):
        self._p.alert_dismiss()


class StripApi:
    """What the screenshot strip may call; a screenshot is named by its capture time, its key in the keeper."""

    def __init__(self, panel):
        self._p = panel

    def act(self, kind, what):
        self._p.report_act("strip", kind, what)

    def ready(self):
        self._p.strip_up()

    def press(self):
        return self._p.strip_press("strip")

    def release(self, n):
        return self._p.strip_release(n)

    def resize(self, edge):
        # a press on any edge or corner of the strip (EDGES): the strip alone sized until the button is let go
        # (band_sizing_follow())
        self._p.band_resize("strip", edge)

    def unsize(self, edge):
        # a double click on an edge: that side forgets its size (the width its screenshots', the height its rows')
        self._p.band_unsize("strip", edge)

    def enlarge(self, at):
        self._p.view_toggle(at)

    def copy(self, at):
        shots = getattr(self._p, "shots", None)
        return bool(shots and shots.copy_text(at))

    def pin(self, at):
        self._p.events.put("pin:" + json.dumps(at))  # done on the poll loop's thread, as every other strip change

    def seen(self, at):
        self._p.events.put("seen:" + json.dumps(at))  # a new screenshot pointed at or clicked: its mark goes

    def close(self):
        self._p.events.put("strip-close")  # its x: the strip alone closes; the panel's button opens it again


def drop_state():
    """pywebview's list of the paths WebView2 handed it for dropped files ({"paths": [(name, path)]}, filled from a
    "FilesDropped" message while a drop listener is counted), with one listener counted; None when this pywebview
    has none (a drop then keeps only pictures, saved from their data)."""
    try:
        from webview.dom import _dnd_state
        if _dnd_state.get("num_listeners", 0) < 1:
            _dnd_state["num_listeners"] = 1
        return _dnd_state
    except Exception:
        return None


class ReplyApi:
    """What the reply window (agent-reply.html) may call."""

    def __init__(self, panel):
        self._p = panel

    def act(self, kind, what):
        self._p.report_act("reply", kind, what)

    def ready(self):
        self._p.reply_up()

    def press(self):
        # a press on the head (tabs, the line naming the session): it may drag the reply window, alone
        return self._p.strip_press("reply")

    def release(self, n):
        return self._p.strip_release(n)

    def tab(self, sid):
        # a tab: that session shown (done on the poll loop's thread), and its terminal brought forward as its card does
        self._p.events.put("tab:" + str(sid))
        self._p.tab_click(str(sid))

    def quiet(self, on):
        self._p.quiet(bool(on), self._p.reply_hwnd)

    def dragging(self, on):
        self._p.tab_drag(bool(on))

    def order(self, sids):
        # the tabs as a drag left them (saved on the poll loop's thread, in turn with the heads it sends)
        if isinstance(sids, list):
            self._p.events.put("order:" + json.dumps([str(s) for s in sids]))

    def exchange(self, sid, xid):
        # a row of the history list: that exchange's replies in place of the latest ({older}; xid "": Latest again)
        try:
            return self._p.reply_exchange(str(sid), str(xid or ""))
        except Exception as e:
            return err("Could not show it: %s." % e)

    def older(self, sid):
        # Show Older: PAGE more rows, read from the transcript on the poll loop's thread; they come with the state
        self._p.events.put("older:" + str(sid))

    def history_open(self, on):
        # the history list shown or hidden by its button: kept in claude-plus.local.json; laid out again, since the
        # list shown needs a wider least width (reply_min_w())
        self._p.hist_open = bool(on)
        try:
            save_local("reply_history", bool(on))
        except OSError:
            pass
        self._p.events.put("reply")

    def fold(self):
        self._p.events.put("fold")

    def close(self):
        self._p.events.put("reply-close")  # its x: the reply window alone closes; the panel's button opens it again

    def link(self, url, sid=None):
        # a link in a reply: a web address in the default browser, a file or folder with Windows' handler for it;
        # {ok} or {note} (agent-reply.py open_link: "File not found: <path>" and the like, shown at the link).
        # sid: the session shown, whose folder a relative or Linux path is found in (where_of(): a WSL session's
        # \\wsl.localhost\<distro>\...)
        m = self._p.reply_mod
        try:
            s = next((x for x in list(self._p.sessions or []) if x.get("id") == sid), None) if sid else None
            r = m.open_link(str(url), where_of(s) if s else None) if m else {"note": "Links cannot open here"}
            gone = r.pop("missing", None)
            if gone:  # on a drive or in a cloud folder not there now: say which
                away = away_cause(gone)
                r = {"note": away["why"]} if away else r
            return r
        except Exception:
            return {"note": "Could not open this"}

    def paths(self, paths):
        # the Windows paths the page found in a reply's text: those that exist become links (agent-reply.py)
        m = self._p.reply_mod
        try:
            return m.existing_paths(paths) if m else []
        except Exception:
            return []

    def size(self, h, head=0):
        # h: the page's natural height; head: its head's (tabs, pins, the line naming the session), which the lowest
        # place keeps whole above the taskbar (reply_box_at())
        try:
            self._p.reply_h = max(0, int(h))
            head = max(0, int(head or 0))
        except (TypeError, ValueError):
            return
        if head and head != self._p.head_h:
            self._p.head_h = head
            self._p.events.put("reply-head")
        self._p.events.put("reply")

    def resize(self, edge):
        # a press on any edge or corner of the window (EDGES): agent-panel.pyw follows the pointer and sizes it until
        # the button is let go; the strip is left as it is (band_sizing_follow())
        self._p.band_resize("reply", edge)

    def unsize(self, edge):
        # a double click on an edge: that side forgets its size (the width REPLY_W again, the height its content's)
        self._p.band_unsize("reply", edge)

    def boxes(self, sid, ids):
        # the replies of session sid with an answer box open now (the page's boxesSync(), on every change): their text
        # stays shown after the turn while one is open (agent-panel kept_ids())
        if isinstance(ids, list):
            self._p.reply_boxes[str(sid)] = {str(i) for i in ids[:500]}

    def draft(self, sid, key, passage, text, files=None):
        # files: the paths of the pictures and files in the box, in its order (agent-reply.py files_of())
        d = self._p.drafts
        if d:
            try:
                d.put(str(sid), str(key), str(passage), str(text), files)
            except Exception:
                pass  # held in the store (dirty) and the page; written again with the next pass (Drafts.flush())

    def forget(self, sid, key):
        # Saved Answers' trash, after its Yes, Delete: that answer leaves the drafts (the only way one not sent goes,
        # besides emptying its box)
        d = self._p.drafts
        if not d:
            return False
        try:
            d.clear(str(sid), [str(key)])
        except Exception:
            return False
        self._p.events.put("reply-state")
        return True

    def paste_clip(self, mode="any"):
        # a paste into an answer box while the clipboard holds no text (Ctrl+V), or Alt+V (mode "image"): the files
        # copied in File Explorer, or the picture saved as a PNG (agent-reply.py clip_files()); {files} or {note}
        m = self._p.reply_mod
        try:
            return m.clip_files("image" if mode == "image" else "any") if m else {"note": "Pasting is not available here."}
        except Exception:
            return {"note": "Could not read the clipboard."}

    def dropped(self, names):
        # files dropped on an answer box: the page posted them to WebView2 ("FilesDropped", as pywebview's own drop
        # does), which hands their paths to pywebview's drop list before this call comes; the paths of those named
        # (by file name), in the order named. {files}
        st, out = drop_state(), []
        want = [str(n) for n in names or []][:50]
        end = time.time() + DROP_WAIT
        while st is not None and want:
            for n in list(want):
                hit = next((x for x in st["paths"] if x[0] == n), None)
                if hit:
                    st["paths"].remove(hit)
                    want.remove(n)
                    out.append(hit[1])
            if not want or time.time() > end:
                break
            time.sleep(0.02)
        return {"files": out}

    def save_image(self, url):
        # a picture dropped with no file behind it (a browser's image), as a data: URL: saved as a PNG; {files} or {note}
        m = self._p.reply_mod
        try:
            return m.picture_from_data(str(url)) if m else {"note": "Pictures cannot be saved here."}
        except Exception:
            return {"note": "Could not read that picture."}

    def dictation(self, step):
        # Space held in an answer box: "ready" (is the speech-to-text server up; started when it is not: {up},
        # {starting} or {note}) and "wait" (for one starting: {up} or {note}); agent-reply.py Dictation
        d = self._p.dictation
        if not d:
            return {"note": "Dictation is not available here."}
        try:
            return d.wait() if step == "wait" else d.ready()
        except Exception:
            return {"note": "Voice to Text could not be reached."}

    def voice(self, step, why=""):
        # Space held in an answer box, through the hidden Claude Code (agent-voice-host.py Dictation): "hold" ({ok}
        # or {whisper: why}: this take goes to Voice to Text; {note} when no Voice to Text server is set: the take
        # ends with that line), "read" (the take's {phase, text, note, why}; an error with no server set also carries
        # {fallback: false, note}), "release" (Space let go), "drop" (the page gave the take to Voice to Text, why)
        p = self._p
        v = p.voice
        try:
            if step == "hold":
                server = p.server_set()
                if dictation_mode() == "whisper":
                    return {"whisper": ""} if server else {"note": WHISPER_UNSET}
                if not v:
                    a = {"whisper": "agent-voice-host.py did not load"}
                elif v.state == "off" and v.host is None:
                    v.keep(True)  # first need: start it now (after its restart gap); this take cannot use it
                    a = v.hold()
                else:
                    a = v.hold()
                if "whisper" in a:
                    voice_log("take to Voice to Text: %s" % a["whisper"] if server
                              else "take ended, no Voice to Text set: %s" % a["whisper"])
                    if not server:
                        return {"note": p.voice_mod.note_for(a["whisper"]) if p.voice_mod
                                else "Dictation is not available here."}
                return a
            if not v:
                return {"phase": "idle"}
            if step == "read":
                r = v.read()
                if r.get("phase") == "error" and not p.server_set():
                    r = dict(r, fallback=False, note=p.voice_mod.note_for(r.get("why")))
                return r
            if step == "release":
                return v.release()
            if step == "drop":
                return v.drop(str(why or ""))
        except Exception as e:
            voice_log("voice step", step, "failed:", repr(e))
            return {"whisper": "error: %r" % e} if step == "hold" else {"phase": "error", "why": repr(e)}
        return {}

    def dictate(self, audio, mime, kind="whole", context=""):
        # what was said (base64), a piece while Space is held or the rest when it is let go, to the server; answers
        # {text} or {note} (agent-reply.py Dictation.transcribe: kind, context)
        d = self._p.dictation
        if not d:
            return {"note": "Dictation is not available here."}
        try:
            return d.transcribe(base64.b64decode(str(audio)), str(mime), str(kind), str(context or ""))
        except Exception:
            return {"note": "Voice to Text could not be reached."}

    def settings(self, uri):
        # a click on the link in a dictation note: the Settings page it names, or Voice to Text (agent-reply.py
        # open_settings, which opens nothing else)
        m = self._p.reply_mod
        try:
            return bool(m and m.open_settings(str(uri), local("dictation_app")))
        except Exception:
            return False

    def send(self, sid, answers):
        try:
            return self._p.reply_send(str(sid), answers)
        except Exception as e:
            return err("Could not type it: %s. Use Copy and paste it yourself." % e)

    def notes(self, port):
        # the head's Page Notes button for the session shown: opens or closes Page Notes on that server's page
        try:
            return self._p.notes_toggle(port, sid=self._p.reply_sid)
        except Exception as e:
            return err("Page Notes failed: %s." % type(e).__name__)

    def notes_copy(self):
        # Copy the Bookmark, on the line a press without a bookmark left
        m = self._p.reply_mod
        return notes_copy("bookmark", lambda t: bool(m) and bool(m.set_clipboard_text(t)))

    def pin(self, sid, rid, text, mode, area=None, old=None):
        # Pin on a reply or a framed area (mode "pin"), the x on its chip ("unpin"), the answer to "8 pins is the
        # most" ("swap"), or a pinned area grown by a drag ("move": old, its id before)
        try:
            return self._p.reply_pin(str(sid), str(rid), str(text or ""), str(mode), str(area or ""), str(old or ""))
        except Exception as e:
            return err("Could not pin it: %s." % e)

    def pin_order(self, sid, rids):
        # the pins' chips as a drag left them, kept in that order by the pins' own store
        try:
            return self._p.reply_pin_order(str(sid), [str(r) for r in rids] if isinstance(rids, list) else [])
        except Exception as e:
            return err("Could not keep the order: %s." % e)

    def pin_name(self, sid, rid, name):
        # a pin's own name, typed in its chip after a double click ("" removes it: the chip shows its time again)
        try:
            return self._p.reply_pin_name(str(sid), str(rid), name if isinstance(name, str) else "")
        except Exception as e:
            return err("Could not rename it: %s." % e)

    def copy(self, sid, answers, own=False):
        # Copy: the same text Send to Session pastes (Panel.reply_text); own: Copy This Reply
        try:
            text = self._p.reply_text(str(sid), answers, True) if own else self._p.reply_text(str(sid), answers)
            return bool(text) and self._p.reply_mod.set_clipboard_text(text)
        except Exception:
            return False

    def copy_code(self, text):
        # Copy in a code block's head: the code's text as it stands, through the one clipboard writer
        try:
            return isinstance(text, str) and bool(text) and bool(self._p.reply_mod.set_clipboard_text(text))
        except Exception:
            return False

    def clip_seq(self):
        # the clipboard's sequence number now (it changes with every copy by any program)
        try:
            f = ctypes.windll.user32.GetClipboardSequenceNumber
            f.restype = ctypes.c_uint32
            return int(f())
        except Exception:
            return None

    def clip_log(self, how):
        # a path of the page that wrote nothing (a paste into an answer box), with the clipboard's number now
        append_log(CLIP_LOG, "page %s seq %s" % (re.sub(r"[^\w-]", "", str(how))[:24], self.clip_seq()))

    def copy_area(self, text, answers=None, expect=None, quick=False, since=None, fresh=False, how=""):
        # the area's copy: the blocks the rectangle touches, as their markdown (the page's areaClip()), quoted with the
        # answers inside them once one has text (agent-reply.py area_copy()). expect: the text the last copy of this
        # area answered; the copy is made only while the clipboard still holds it (None: something else was copied
        # since). quick: the copy made as the window is left. Answers the text written, or False when the clipboard is
        # busy. since: the clipboard's sequence number at the first key typed in a box no drag copied (clip_seq()); written
        # only while it is still that (None: something else was copied after the typing began). With neither (a drag's
        # release): fresh (a new area) writes over anything; else (the same area grown, shrunk or moved) only over an
        # empty clipboard or the last text written here (_wrote), so what the person copied meanwhile stays (None).
        # The Copy button's text is the person's copy too, so it never counts as _wrote. how: the page's path (release-new,
        # release-same, follow, leave, -first, -kept, not-copied), written to reply-clip.log with the outcome.
        why, seq, out = [], self.clip_seq(), None
        try:
            mod, rows = self._p.reply_mod, []
            num = mod.numbers()
            for a in answers or []:
                try:
                    line = int(a.get("line"))
                except (TypeError, ValueError):
                    line = -1
                rows.append((line, str(a.get("passage") or ""), mod.with_files(str(a.get("text") or ""), a.get("files"), num),
                             mod.span_of(str(a.get("key") or "").rpartition("#")[2])))  # a table row too
            out = mod.image_tail(mod.area_copy(str(text or ""), rows), num)
            done = bool(out) and mod.set_clipboard_text(
                out, None if expect is None else str(expect), quick=bool(quick), since=None if since is None else int(since),
                last=getattr(self, "_wrote", "") if expect is None and since is None and not fresh else None, why=why)
            if done:
                self._wrote = out
            return out if done else done
        except Exception:
            why.append("error")
            return False
        finally:
            append_log(CLIP_LOG, "copy %s %s seq %s>%s len %d expect %s since %s" % (
                re.sub(r"[^\w-]", "", str(how))[:24] or "-", why[-1] if why else "empty", seq, self.clip_seq(),
                len(out or ""), "-" if expect is None else len(str(expect)), "-" if since is None else since))


class ColumnApi:
    """What the column of an opened card (agent-column.html) may call."""

    def __init__(self, panel):
        self._p = panel

    def ready(self):
        self._p.col_up()

    def hover(self, on):
        # the panel's page keeps its card open while the pointer is in here (app.col), closes it once it left both
        try:
            self._p.window.evaluate_js("app.col(%s)" % ("true" if on else "false"))
        except Exception:
            pass


class ViewApi:
    """What the large preview may call."""

    def __init__(self, panel):
        self._p = panel

    def ready(self):
        self._p.view_up()

    def open(self, at):
        p = next((s["path"] for s in self._p.strip_items if s["at"] == at), None)
        self._p.view_close()
        if p and os.path.exists(p):
            os.startfile(p)  # the default viewer

    copy = StripApi.copy  # Copy as Text: the strip's Copy, the very same call: the same clipboard text

    def copy_image(self, at):  # Copy as Image: the picture itself
        shots = getattr(self._p, "shots", None)
        return bool(shots and shots.copy_image(at))

    def delete(self, at):
        return self._p.view_delete(at)

    def close(self):
        self._p.view_close()

    # numbered notes on the picture (memory/shot-notes.md)
    def annotate(self, on, at=None):  # Add Note pressed: the preview may take the keyboard while it is on
        return self._p.view_keys(bool(on))

    def keys(self):  # a note's field opened while the preview does not have the keyboard yet
        return self._p.view_take_keys()

    def save_notes(self, at, notes):
        return self._p.view_notes(at, notes)

    def sessions(self):
        return self._p.view_sessions()

    def send(self, at, sid, notes):
        return self._p.view_send(at, sid, notes)

    def copy_notes(self, at, notes):
        return self._p.view_copy_notes(at, notes)


def focus_page(window):
    """The keyboard inside a pywebview window's page (the WebView2 control's Focus(), on the window's UI thread), as
    pywebview gives it when a window shows. False when this pywebview has no such control."""
    form = getattr(window, "native", None)
    view = getattr(form, "webview", None)
    if view is None:
        return False
    try:
        from System import Func, Type

        def go():
            return view.Focus()
        form.Invoke(Func[Type](go))
        return True
    except Exception:
        return False


def animations_on():
    """Windows' "Show animations in Windows", the setting a browser reads as prefers-reduced-motion."""
    on = wt.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(on.value)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


# bound as prototypes of their own, so the argtypes pystray sets on the shared user32 functions never clash
MonitorFromRect = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.POINTER(wt.RECT), wt.DWORD)(("MonitorFromRect", user32))
MonitorFromWindow = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.HWND, wt.DWORD)(("MonitorFromWindow", user32))
GetMonitorInfo = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.POINTER(MONITORINFO))(("GetMonitorInfoW", user32))


class MONITORINFOEX(ctypes.Structure):
    _fields_ = MONITORINFO._fields_ + [("szDevice", wt.WCHAR * 32)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wt.RECT), wt.LPARAM)
EnumDisplayMonitors = ctypes.WINFUNCTYPE(wt.BOOL, wt.HDC, ctypes.POINTER(wt.RECT), MONITORENUMPROC, wt.LPARAM)(
    ("EnumDisplayMonitors", user32))
GetMonitorInfoEx = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.POINTER(MONITORINFOEX))(("GetMonitorInfoW", user32))
MonitorFromPoint = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.POINT, wt.DWORD)(("MonitorFromPoint", user32))


def monitor_info(mon):
    """(handle, monitor rect, work rect, device name, primary) of one display, rects in physical pixels. The work
    rect leaves out the taskbar on whichever edge it sits (and other docked bars); an auto-hidden taskbar reserves
    nothing, so then it is the whole monitor. None when Windows does not know the handle."""
    mi = MONITORINFOEX(cbSize=ctypes.sizeof(MONITORINFOEX))
    if not mon or not GetMonitorInfoEx(mon, ctypes.byref(mi)):
        return None
    return mon, mi.rcMonitor, mi.rcWork, mi.szDevice, bool(mi.dwFlags & 1)  # MONITORINFOF_PRIMARY


def monitors():
    """Every display, as monitor_info() gives it, in Windows' order."""
    out = []

    def each(h, dc, r, l):
        m = monitor_info(h)
        if m:
            out.append(m)
        return True
    EnumDisplayMonitors(None, None, MONITORENUMPROC(each), 0)
    return out


def pick_monitor(mons, screen):
    """The display the panel docks on: the one named screen (its device name, as Windows gives it) while it is attached,
    else the primary, else the first; None with no display."""
    return (next((m for m in mons if screen and m[3] == screen), None) or next((m for m in mons if m[4]), None)
            or (mons[0] if mons else None))


# What WebView2 multiplies a display's DPI scale by when it draws a page, as measured in the panel's own page
# (Panel.rescale(), page_extra()): Windows' Text size, which WebView2 puts into devicePixelRatio (measured
# 2026-12-02: Text size 125 % at 96 DPI gave devicePixelRatio 1.25 and the page laid out in 1/1.25 the CSS px, its
# text no larger on its own). 1.0 until the page has reported; never read from Windows' settings.
PAGE_EXTRA = 1.0


def page_extra(dpr, inner_w, client_w, dpi, zoom=1.0):
    """PAGE_EXTRA from what the panel's page reports (devicePixelRatio, innerWidth) and its window (client width in
    physical px, DPI, the zoom the panel set on it): devicePixelRatio over the window's DPI scale and that zoom. None
    when the two disagree (client_w / dpr is not innerWidth within a pixel: the window is being resized and the page
    has not followed yet; it reports again when it has) or a value is missing."""
    try:
        dpr, inner_w, client_w, dpi, zoom = float(dpr), float(inner_w), float(client_w), float(dpi), float(zoom)
    except (TypeError, ValueError):
        return None
    if dpr <= 0 or dpi <= 0 or zoom <= 0 or inner_w <= 0 or client_w <= 0 or abs(client_w / dpr - inner_w) > 1.0:
        return None
    return round(min(max(dpr / zoom / (dpi / 96.0), 0.5), 4.0), 4)


def monitor_scale(mon):
    """A display's page scale: CSS px to its physical px as WebView2 draws a page there at zoom 1, its effective DPI
    over 96 (Windows' Settings: 1.0 at 100 %, 1.25, 1.5, 1.75) times PAGE_EXTRA (measured: Windows' Text size);
    PAGE_EXTRA alone when the DPI cannot be read."""
    x, y = ctypes.c_uint(), ctypes.c_uint()
    try:
        if mon and ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(mon), 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            return (x.value / 96.0 or 1.0) * PAGE_EXTRA  # MDT_EFFECTIVE_DPI
    except Exception:
        pass
    return PAGE_EXTRA


def fit_zoom(s, need, room):
    """The zoom (1 or less) for a page laid out at its design size need = (w, h) CSS px (None for a side that follows
    its room) drawn at scale s, into room = (w, h) physical px: 1 when it fits, else the largest that fits, so the
    whole page is drawn smaller and never laid out again or cut off."""
    f = 1.0
    for n, r in zip(need, room):
        if n and r > 0 and n * s > r:
            f = min(f, r / (n * s))
    return f


def set_zoom(window, f):
    """WebView2's own zoom of a pywebview window's page (the WebView2 control's ZoomFactor, 1 = none): the page keeps
    its CSS layout and is drawn f times as large. Set on the window's UI thread. False when this pywebview has no
    such control (the page then stays at 1)."""
    form = getattr(window, "native", None)
    view = getattr(form, "webview", None)
    if view is None:
        return False
    try:
        from System import Func, Type

        def go():
            view.ZoomFactor = f
        form.Invoke(Func[Type](go))
        return True
    except Exception:
        return False


SHAPERS = {}  # window -> shaper(x, y, w, h): its rounded region for a new size, set before the size (Panel.shape_window)


def put(hwnd, after, x, y, w, h, flags):
    """SetWindowPos, then once more when the window did not end up at x, y, w, h: moved onto a monitor of another
    scale, Windows tells the window (WM_DPICHANGED) with a rectangle of its own, which a handler may apply on top
    of ours. The second call lands on the same monitor, so no second change follows. A rounded window (SHAPERS) gets
    its region for the new size first, so it never shows a frame with square or misplaced corners."""
    shaper = SHAPERS.get(hwnd)
    if shaper and not flags & 0x0001:  # not SWP_NOSIZE
        shaper(x, y, w, h)
    user32.SetWindowPos(hwnd, after, x, y, w, h, flags)
    if flags & 0x0003:  # SWP_NOSIZE or SWP_NOMOVE: nothing to compare
        return
    r = wt.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(r)) and (r.left, r.top, r.right - r.left, r.bottom - r.top) != (x, y, w, h):
        user32.SetWindowPos(hwnd, after, x, y, w, h, flags & ~0x0040)  # SWP_SHOWWINDOW done already
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
SetWindowsHookEx = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_int, HOOKPROC, ctypes.c_void_p, wt.DWORD)(
    ("SetWindowsHookExW", user32))
CallNextHookEx = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM)(
    ("CallNextHookEx", user32))
UnhookWindowsHookEx = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p)(("UnhookWindowsHookEx", user32))
GetModuleHandle = ctypes.WINFUNCTYPE(ctypes.c_void_p, wt.LPCWSTR)(("GetModuleHandleW", kernel32))
PostThreadMessage = ctypes.WINFUNCTYPE(wt.BOOL, wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)(("PostThreadMessageW", user32))


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class Outside:
    """While the large preview shows, without it ever taking the keyboard: Esc closes it (and reaches no other
    window), and so does a press of any mouse button outside the given windows (the preview and the strip; that
    press still goes where it was aimed). Low-level hooks on a thread of their own, removed by stop(). keys(): True
    while the preview has the keyboard itself (Add Note on, it in front); Esc then goes to its page, which closes the
    open field, then Add Note, then the preview, so a note being typed is never lost to an Esc."""

    def __init__(self, close, hwnds, keys=None):
        self.close, self.hwnds, self.keys, self.tid, self.up = close, hwnds, keys, None, threading.Event()
        threading.Thread(target=self.run, daemon=True).start()
        self.up.wait(2)

    def inside(self, pt):
        """The press lands on one of the windows, not merely inside its rectangle: the strip is not topmost, so
        another window may cover it."""
        h = user32.WindowFromPoint(pt)
        return bool(h) and user32.GetAncestor(h, 2) in self.hwnds  # GA_ROOT

    def later(self):
        threading.Thread(target=self.close, daemon=True).start()  # a hook must return at once

    def run(self):
        def key(code, wp, lp):
            if code == 0 and KBDLLHOOKSTRUCT.from_address(lp).vkCode == 0x1B and not (self.keys and self.keys()):
                if wp in (0x100, 0x104):  # WM_KEYDOWN, WM_SYSKEYDOWN
                    self.later()
                return 1
            return CallNextHookEx(None, code, wp, lp)

        def mouse(code, wp, lp):
            # WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_XBUTTONDOWN
            if code == 0 and wp in (0x201, 0x204, 0x207, 0x20B) and not self.inside(MSLLHOOKSTRUCT.from_address(lp).pt):
                self.later()
            return CallNextHookEx(None, code, wp, lp)
        self.procs = (HOOKPROC(key), HOOKPROC(mouse))  # kept alive as long as the hooks
        mod = GetModuleHandle(None)
        hooks = [SetWindowsHookEx(13, self.procs[0], mod, 0), SetWindowsHookEx(14, self.procs[1], mod, 0)]  # _LL
        self.tid = kernel32.GetCurrentThreadId()
        self.up.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in hooks:
            if h:
                UnhookWindowsHookEx(h)

    def stop(self):
        if self.tid:
            PostThreadMessage(self.tid, 0x0012, 0, 0)  # WM_QUIT


class Panel:
    def __init__(self):
        self.events = queue.Queue()
        self.cache = load_cache()
        self.sessions, self.hidden = [], load_hidden()
        self.hwnd, self.icon, self.visible, self.page_ready, self.dragging = None, None, True, False, False
        self.shaped, self.shape_lock, self.shape = {}, threading.Lock(), "right"  # rounded regions set (shape_window())
        self.halos = {}  # "panel", "strip", "reply" -> its Halo (watch_halos())
        self.zooms = {}  # the zoom each page is drawn at ("panel", "strip", "reply", "alert", "view", "col"; missing: 1)
        self.panel_zoomed = 0.0  # when the panel's own page was last zoomed (zoom(), rescale())
        self.place_miss = None  # a dock rectangle Windows would not give the panel (keep_placed())
        self.pushed, self.lock = None, threading.Lock()
        self.scanned, self.error = False, None  # the first scan has finished; the last scan's failure
        self.opts = load_opts()
        self.servers = load_servers()  # the local servers' sampler (watch_servers()), or None
        self.notes_busy, self.notes_unknown = {}, {}  # Page Notes: {port: since} opening now; pressed, never answered
        start_notes(self)  # Page Notes' server on 127.0.0.1 (memory/page-notes.md)
        self.srv_open, self.srv_wake = False, threading.Event()  # their section is open; a sample now
        self.rects = []  # what the page has open under the strip, in css px: [x, y, w, h, radius]
        self.lifts = []  # those of them the Shade gives the page's elevation shadow (the open Servers section)
        self.idle_since = {}  # GLM sessions on their way back to Claude: since when each has been idle
        self.returns = {}  # session id -> {"via": "GLM"/"Codex", "open": its window still runs it}; see watch_return()
        self.ret_lock = threading.Lock()  # the loop's watch_return() and the page's Back to Claude touch the same records
        self.claims_swept = 0
        self.nc = None  # the DWM frame policy last set (see frame())
        self.front = None  # the last window that came to the front, not counting the panel's own (follow_front())
        self.tidy_gen = 0  # foreground changes to a terminal so far; only the newest one tidies (tidy())
        # session terminals off the taskbar (hide_off_taskbar()): being minimised {window: since}, hidden [(window, pid)]
        self.to_hide, self.hidden_terms, self.shown_again, self.watchdog, self.hid_at = {}, [], 0.0, None, {}
        self.terms = load_terms()
        self.link_click = None  # (session window, time) of the last Ctrl+click on one (watch_clicks())
        self.links_used = set()  # the clicks a window was already brought forward for (on_flash())
        self.links_told = {}  # flashing window -> when links.log last said it was left flashing
        self.wins = {}  # pid of an open session -> the window showing it (window_of), kept between scans
        self.win_misses = {}  # pid of an open session with no window found -> when it was first missed (find_windows)
        self.paste_proc, self.paste_windows = None, None  # the paste key's process; the windows last written for it
        # numbers read in a prompt box before the Enter (watch_boxes()): (session id, N) -> {"sid", "n", "at", "path",
        # "title", "t", "gone"}; the pastes still being read; the paste key's records already taken
        self.boxed, self.box_jobs, self.box_seen, self.box_lock = {}, [], set(), threading.RLock()
        self.box_event = kernel32.CreateEventW(None, False, False, PASTED_EVENT)
        self.opening = threading.Lock()  # open() calls arrive on threads of their own, at once
        self.launched = {}  # session id -> when open() started it; cleared once ~/.claude/sessions shows it
        # session id -> a session the "+" menu started (add_fresh()): its card at once, pinned on top; kept in
        # FRESH_FILE, so one started before this panel (an install restarts it) keeps its card until its transcript
        self.fresh = load_fresh(running())
        self.given = load_given()  # session id -> the numbered title "+" gave it (save_given()), for scan()
        self.repairing, self.update_note = False, None  # a failed Claude Code update: being repaired; what is left
        # the note is a repair that failed (Try Again offered); Try Again pressed for the run going on; its success line
        self.update_retry, self.repair_asked, self.repaired = False, False, None
        self.claude_status = False  # status.claude.com, read every STATUS_EVERY by watch_status(); False: not read yet, None: unreadable
        self.turns = {}  # session id -> its current turn, for the working card's timer; see turn_start()
        self.bg_seen = {}  # session id -> first read that saw its background work (ms); see bg_start()
        self.cache_rung = None  # session id -> (its `at`, the highest cache stage sounded for it); see check_cache()
        self.kept = keepalive_load()  # session id -> its keep-alive record; see check_keepalive()
        self.keep_busy = False  # a keep-alive runs now (one at a time)
        self.metas = {}  # subagent meta files read so far: path -> (mtime, running agent or False); see subagents()
        self.live = {}  # the session files of the last live pass, for peek()
        self.cmds = {}  # (pid, parent, exe) -> outside agent it is, or None; see outside_agents()
        self.peeks = {}  # what peek() read so far, by transcript: last prompts, first prompts, background commands
        # claude-plus-fa's own update (agent-panel-update.py): the module and this copy's version (About shows it)
        self.upd_mod = load_updates()
        # Report a Bug: the module, the last actions the pages send (in memory only), the report being prepared
        self.report_mod = load_report()
        self.acts = self.report_mod.Actions() if self.report_mod else None
        self.report, self.report_lock = None, threading.Lock()
        self.bugs_mod = load_bugs()
        self.lim_mod = load_limits()  # Claude Code's size limits (agent-panel-limits.py); the line's state in its file
        self.login_run, self.login_keys, self.login_seen = None, None, (None, None, True)  # Claude Code's sign-in
        self.lim_lock = threading.Lock()  # one check or dismiss at a time on limits.json
        self.version = self.upd_mod.installed_version(os.path.dirname(os.path.abspath(__file__))) if self.upd_mod else None
        html = keep_credit(HTML)  # the About credit checked, and written back when a copy lost it
        threading.Thread(target=paste_default, daemon=True).start()  # Windows Terminal's long-paste warning, once
        if html is None:
            with open(HTML, encoding="utf-8") as f:
                html = f.read()
        html = html.replace("/*MASCOT*/", mascot_js(tuple(k + x for k in HEROES for x in ("", "@2x"))) + " window.DOCK = %s; window.VERSION = %s;" % (json.dumps(self.opts["dock"]), json.dumps(self.version)), 1)
        html, self.signup_due = signup_page(html)
        html = with_acts(report_page(html))
        # the gate (check_gate()): whether the page holds the form (only a switch on at start puts it there), and
        # whether it stands in the cards' place now, which also keeps the Reply window away
        self.signup_form, self.gated = 'id="signup"' in html, self.signup_due
        self.gate_looked = self.renew_tried = 0.0
        self.polled, self.polling, self.wait_seen = 0.0, False, None  # waiting for the verification e-mail's button
        # min_size=(0, 0) on every window: a minimum set as the form is made activates it (see quiet_forms())
        self.window = webview.create_window(TITLE, html=html, js_api=Api(self), width=WIDTH, height=600,
                                            min_size=(0, 0), frameless=True, easy_drag=False, background_color=BG)
        # the alert: its own window, made now and kept hidden until a session waits for an answer
        self.alert_hwnd, self.alert_ready, self.alert_ids, self.alerted = None, False, [], load_alerted()
        self.alert_away = set(self.alerted)  # announced before: back in the alert without a knock if still asked
        with open(ALERT_HTML, encoding="utf-8") as f:
            ahtml = f.read().replace("/*MASCOT*/", mascot_js(("hero-ask", "hero-ask@2x")), 1)
        self.alert = webview.create_window(ALERT_TITLE, html=ahtml, js_api=AlertApi(self), width=ALERT_W, height=130,
                                           min_size=(0, 0), frameless=True, easy_drag=False, on_top=True, hidden=True,
                                           focus=False, shadow=False, background_color="#FFFFFF")
        # the strip of the last three screenshots: likewise its own window, owned by the panel, never focused
        self.strip_hwnd, self.strip_ready, self.strip_items, self.strip_key = None, False, [], None
        self.strip_on, self.strip_seen, self.strip_shown = strip_wanted(), -1, False
        self.shot_fresh = {"known": None, "new": {}, "last": 0}  # the screenshots that arrived and are new (shot_arrivals())
        with open(SHOTS_HTML, encoding="utf-8") as f:
            shtml = f.read()
        shtml = with_acts(shtml)
        # min_size 0 x 0 also because pywebview's default 200 x 100 would hold the strip taller than it is drawn.
        # shadow=False: no DWM frame (it would square the corners round the rounded region); its Halo edges it
        self.strip = webview.create_window(SHOTS_TITLE, html=shtml, js_api=StripApi(self), width=360, height=82,
                                           min_size=(0, 0), frameless=True, easy_drag=False, on_top=False,
                                           hidden=True, focus=False, shadow=False, background_color="#FFFFFF")
        self.strip_at, self.strip_drag, self.strip_now = strip_at(), None, None
        # the reply window's own place and the strip's own size (each window placed and sized on its own)
        self.reply_at, self.strip_want = reply_at(), strip_sized()
        # the ":" reply's numbered lists, one per session (quote_poll): the clipboard's sequence number last read,
        # the lists ({session id: list}, kept in the hook's LIST file, read back at start so a restart keeps them)
        # and whether they are live, the mtime of each session's reset record last seen, the window and shown name in
        # front at the last turn; qlock: the poll loop and Send to Session both change the lists
        self.quote_mod, self.quote_seq = load_quote(), None
        self.qlists, self.quote_on, self.qreset = self.quote_load(), False, {}
        self.quote_before, self.qlock = None, threading.RLock()
        # the reply window left of the strip (agent-reply.html: the tabs, the line naming the session, its replies): its rules (agent-reply.py), the drafts,
        # each open session's transcript as read so far, the tabs and the session shown (followed: the one the user
        # last typed a prompt in; picked: (session id, when) of a tab pressed), whether it is open or folded, the
        # height its page asks for, what the head and the page were last sent
        self.reply_mod = load_reply()
        self.drafts = None
        if self.reply_mod:
            try:
                self.drafts = self.reply_mod.Drafts()
            except Exception:
                self.drafts = None
        self.reads, self.tabs, self.reply_sid, self.reply_pick = {}, [], None, None
        self.pick_why = "start"  # what made reply_pick, for reply-tab.log
        self.tab_started = False  # whether the first look at the listed sessions has chosen a tab (start_pick())
        self.presses, self.press_until = 0, 0.0  # a card or tab press bringing its terminal forward (pressed())
        self.tab_order, self.tab_dragging = [], False  # the tabs' order as last kept; a tab being dragged
        self.swept = 0.0  # when the pictures pasted into answer boxes were last swept (reply_tabs())
        self.front_key = None  # (window, shown name) in front at the last poll turn (follow_terminal)
        self.front_sid = None  # (window, session) last seen in the window in front: a new title alone is no switch
        self.acted = 0.0  # when a mouse button or a switching key was last down (watch_clicks())
        self.acted_how = None  # which, as reply-tab.log says it
        self.touch = None  # (window, time, how): the last click or key in the session terminal in front
        self.typed_seen = {}  # session -> when its last typed prompt was written (typed_here())
        self.terminals = []  # session terminals, newest in front first (note_terminal(), read by tray_click())
        self.used = 0.0  # when the panel was last used: a card clicked or opened, one of its windows in front (tray_stale)
        self.hid_view = None  # the screenshot the preview showed when the tray hid everything (hide_all(), show_all())
        # Show Desktop (arm_desktop(), desk_seen(), desk_hide()): the press seen (how, when, desktop raised then), when
        # it took the band away (None while not), the looks' thread, a hide queued, minimises since the press
        self.desk_armed, self.desk_away, self.desk_looking, self.desk_again = None, None, False, False
        self.desk_queued, self.desk_mins, self.desk_noted, self.desk_rest_said = False, 0, 0, False
        self.breath = None  # TrayBreath: the tray icon breathes while Show Desktop has taken the band away
        # a covered panel, strip or Reply window brought up (with the rest of the band) by the pointer resting on it
        # (hover_turn): {"above": the window that covered it, "fg": the foreground then, "at": when, "left": when the
        # pointer left them}, None otherwise; hover_on: the band window the pointer is on; hover_from: when it moved
        # onto it (False once that stay is decided); hover_pt: the pointer at the last look
        self.hover, self.hover_from, self.hover_pt, self.hover_on = None, None, None, None
        # every reply the page was handed, {(session id, message id): (text, at)}, newest last, SEEN_MAX at most: Send
        # to Session and Copy put in exactly the text the window showed, even one held while an answer box was typed in
        self.reply_seen = {}
        # the replies with an answer box open in the page, {session id: {message id}} (ReplyApi.boxes()): a text Claude
        # wrote between tool calls stays shown after its turn while one is open (kept_ids())
        self.reply_boxes = {}
        self.send_lock, self.send_to = threading.Lock(), None  # Send to Session: one paste at a time (reply_send())
        # the paste bubble: {session id: {name, at, base, changed, sign, box, shown, alerted}} (paste_mark());
        # last_prompt()'s cache; the prompt box before and after a send's paste (paste_reply())
        self.pastes, self.paste_last, self.paste_seen = {}, {}, {}
        # wake the pastes' and the bubble's watchers, which wait without polling while nothing needs them
        self.paste_wake, self.bubble_wake = threading.Event(), threading.Event()
        self.bubble, self.hero_css, self.bubble_memo, self.band_memo = None, None, (None, None), (0.0, None, ())
        self.bubble_on = None  # (session id, paste time) of the paste the bubble shows, for a click on it
        self.pinned = None  # the replies pinned per session (agent-reply.py Pins)
        if self.reply_mod:
            try:
                self.pinned = self.reply_mod.Pins()
            except Exception:
                self.pinned = None
        # dictation in an answer box (Space held): the hidden Claude Code's hold-to-talk (self.voice), and the page's
        # recording to a local speech-to-text server (self.dictation), its fallback only when claude-plus.local.json
        # names one (server_set())
        self.voice = None
        self.voice_mod = voice_mod = load_voice()
        if voice_mod:
            try:
                self.voice = voice_mod.Dictation(log=voice_log)
            except Exception as e:
                voice_log("could not set up dictation through Claude Code:", repr(e))
            adopt_voice(voice_mod)  # before the first scan, so an earlier one never shows (a few folder listings)
        self.dictation = None
        if self.reply_mod:
            try:
                self.dictation = self.reply_mod.Dictation(local)
            except Exception:
                self.dictation = None
        self.reply_open = local("reply_open") is not False
        # the history list at the reply window's left (asked 2026-12-06): "reply_history" true or false once the user
        # showed or hid it (the page decides by the window's width while it is None); per session the rows wanted
        # (PAGE, PAGE more per Show Older) and its History, read back a page at a time; reply_x: (session, exchange)
        # the window shows in place of Latest. hlock: the page's calls run on threads of their own
        hist = local("reply_history")
        self.hist_open = hist if isinstance(hist, bool) else None
        self.hists, self.hist_n, self.reply_x, self.hlock = {}, {}, None, threading.Lock()
        self.reply_on = reply_window_wanted()
        self.reply_hwnd, self.reply_ready, self.reply_shown, self.reply_h = None, False, False, 0
        self.head_h = 0  # logical pixels: the reply window's head as its page measured it (ReplyApi.size)
        self.reply_want = reply_wanted()  # [width, height] the user sized it to, None for a side never sized
        self.reply_sizing, self.size_queued = None, False  # the thread sizing the reply window or the strip
        self.reply_key, self.head_key, self.reply_box, self.reply_now = None, None, None, None
        self.reply = None
        if self.reply_mod:
            # shadow=False as the strip: rounded by its region, edged by its Halo. Not focus=False: the user types
            # into it, so a click activates it (quiet_forms() keeps it from taking the keyboard when it is made). Loaded
            # from its file, not as a string: a file page is a secure context, so it may record the microphone
            # (allow_microphone())
            rurl = "file:///" + os.path.abspath(REPLY_HTML).replace("\\", "/").replace(" ", "%20")
            drop_state()  # from the start, so the first drop on an answer box already has its paths
            self.reply = webview.create_window(REPLY_TITLE, url=rurl, js_api=ReplyApi(self), width=REPLY_W,
                                               height=200, min_size=(0, 0), frameless=True, easy_drag=False,
                                               on_top=False, hidden=True, shadow=False, background_color="#FFFFFF")
        self.pins = strip_pins()
        if self.pins != local("shot_pins") and local("shot_pins") is not None:  # a repeat or a bad entry: written clean
            try:
                save_local("shot_pins", self.pins)
            except OSError:
                pass
        # the large preview of a strip picture: the same page in view mode, its own window, never focused
        self.view_hwnd, self.view_ready, self.view_shown, self.view_at, self.view_sent = None, False, False, None, {}
        self.view_watch, self.view_lock = None, threading.RLock()
        # the preview has the keyboard (Add Note on, view_keys()); the window that had it before; its foot shows; where
        # it stands (x, y, w, h), kept when the same picture is laid out again (the foot came or went)
        self.view_typing, self.view_back, self.view_foot, self.view_rect = False, None, False, None
        self.view = webview.create_window(VIEW_TITLE, html=shtml.replace("/*MODE*/", 'window.MODE = "view";', 1),
                                          js_api=ViewApi(self), width=640, height=400, min_size=(0, 0),
                                          frameless=True, easy_drag=False, on_top=True, hidden=True, focus=False,
                                          shadow=False, background_color="#FFFFFF")
        # the column an opened card's "and n more" opens left of the panel on the right dock: its own window, as the
        # panel's ends at the card's edge; topmost while it shows, as a tooltip is, and never focused
        self.col_hwnd, self.col_ready, self.col_shown, self.col_lock = None, False, False, threading.Lock()
        with open(COL_HTML, encoding="utf-8") as f:
            chtml = f.read()
        self.col = webview.create_window(COL_TITLE, html=chtml, js_api=ColumnApi(self), width=COL_W, height=200,
                                         min_size=(0, 0), frameless=True, easy_drag=False, on_top=True, hidden=True,
                                         focus=False, shadow=False, background_color="#FFFFFF")
        # the update (self.upd_mod and self.version are set before the page is read): an update under way
        # ({phase, version, notes, got}); the last one that failed ({version, error, from}); "Updated to" shown since
        # (version, when); whether this panel is handing over to the updater (it then quits keeping what is open);
        # the preview last closed (picture, when); what the panel an update replaced had open (restore.json)
        self.upd_job, self.upd_failed, self.upd_done, self.updating, self.view_closed = None, None, None, False, None
        self.upd_current = None  # (version, when): Update on a release this copy already is ("Already on v<x>.")
        self.upd_check = None  # Check for Updates (About): {"phase": "checking"} or {"phase": "checkfail", "error"}
        self.ask_lock = threading.Lock()  # one ask to GitHub at a time (the hourly check, Check for Updates)
        self.upd_failed = self.failed_before()
        self.restoring = load_restore()
        if self.restoring:
            pick = self.restoring.get("pick")
            if isinstance(pick, list) and len(pick) == 2 and isinstance(pick[0], str):
                self.reply_pick = (pick[0], float(pick[1] or 0))
            upd_log("restoring what v%s had open" % self.restoring.get("from"))

    def run(self):
        quiet_forms()
        allow_microphone(REPLY_TITLE)
        webview.start(self.main, gui="edgechromium", private_mode=True)

    def show_at_start(self):
        """The panel's first show. With the sign-up form due it always shows, and comes to the front: it has to be
        seen without Ctrl+Alt+C, even when it was hidden before an update. Else hidden stays hidden, and a shown panel
        takes no keyboard."""
        if self.restoring and self.restoring.get("visible") is False and not self.signup_due:
            self.visible = False  # hidden before an update restarted it: it stays hidden (Ctrl+Alt+C, the tray)
            return
        user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE: the keyboard stays where the user has it
        if self.signup_due:
            self.raise_panel()

    def main(self):
        """Runs on its own thread once the window is up: placement, hotkey, tray, then the poll loop."""
        for _ in range(100):
            self.hwnd = own_window(TITLE)
            if self.hwnd:
                break
            time.sleep(0.1)
        if not self.hwnd:
            return self.quit()
        # out of the taskbar and Alt+Tab, like a tool window; the style takes effect on the next show
        user32.ShowWindow(self.hwnd, 0)
        ex = user32.GetWindowLongW(self.hwnd, -20)  # GWL_EXSTYLE
        user32.SetWindowLongW(self.hwnd, -20, (ex | 0x80) & ~0x40000)  # WS_EX_TOOLWINDOW, not WS_EX_APPWINDOW
        self.dock = Edge(self.hwnd, self.opts.get("screen"))
        self.shadow = Shade(self.hwnd)
        self.stand = StandIn(self.hwnd, self.hand_on).hwnd  # what Windows activates when a terminal in front goes
        self.homemark = HomeMark(self.hwnd)
        self.bubble = Bubble(self.bubble_closed)  # the paste bubble's own window (watch_bubble()); a click closes it
        SHAPERS[self.hwnd] = lambda x, y, w, h: self.shape_window("panel", self.hwnd, x, y, w, h)
        until = time.time() + SCALE_WAIT
        while self.rescale() is None and time.time() < until:  # sized by its page's own scale from the first show
            time.sleep(0.05)
        self.place()
        self.show_at_start()
        dog = self.dog = Watchdog()  # each long-lived thread by name: one that dies is said and started once more
        dog.start("front", self.follow_front)
        dog.start("releases", self.watch_releases)
        if self.bugs_mod:
            dog.start("bugs", self.watch_bugs)
        dog.start("limits", self.watch_limits)
        dog.start("links", self.follow_links)
        dog.start("clicks", self.watch_clicks)
        dog.start("hover", self.watch_hover)
        dog.start("halos", self.watch_halos)
        dog.start("hotkey", hotkey_loop, self.events)
        dog.start("status", self.watch_status)
        dog.start("servers", self.watch_servers)
        dog.start("paste", self.watch_paste)
        dog.start("pastes", self.watch_pastes)
        dog.start("boxes", self.watch_boxes)
        dog.start("bubble", self.watch_bubble)
        threading.Thread(target=dog.loop, name="watchdog", daemon=True).start()
        self.take_over_terminals()  # handed over by the panel an update replaced, else shown: a crash left them
        self.shown_again = 0.0
        self.icon = tray(self.events, self.opts, lambda: bool(self.hidden_terms))
        self.breath = TrayBreath(self.icon) if self.icon else None
        self.shots = load_shots()
        self.last_scan = self.last_live = 0
        self.dog.adopt("main", self.poll)  # the poll loop, on this thread; started again on its own if it dies

    def poll(self):
        """The poll loop: events (tray, hotkey, pages), the scans, the windows' places, every POLL_EVERY. Each turn runs
        under a LoopGuard, so one that fails is written to panel.log and the next turn comes as usual (2026-12-22: one
        exception here ended the loop without a word and nothing moved for hours)."""
        guard = LoopGuard("main", POLL_EVERY)
        woke = []  # the event that woke the loop from its wait, handled first
        while True:
            with guard:
                try:
                    while True:
                        ev = woke.pop() if woke else self.events.get_nowait()
                        if ev == "toggle":
                            self.toggle()
                        elif ev == "hide":
                            if self.visible:
                                self.hide_all()
                        elif ev.startswith("desktop:"):  # Show Desktop seen (desk_check()): every window goes
                            self.desk_hide(ev[8:])
                        elif ev.startswith("toggle:"):
                            self.toggle(float(ev[7:]))
                        elif ev.startswith("tray:"):
                            at, before = ev[5:].split(":")
                            self.tray_click(float(at), int(before))
                        elif ev == "refresh":
                            self.last_scan = 0
                        elif ev == "scale":
                            self.on_scale()
                        elif ev == "show-terminals":
                            self.show_terminals()
                        elif ev == "quit":
                            return self.quit()
                        elif ev == "strip":
                            self.toggle_strip()
                        elif ev == "strip-close":
                            self.toggle_strip(False)
                        elif ev == "reply-window":
                            self.toggle_reply()
                        elif ev == "reply-close":
                            self.toggle_reply(False)
                        elif ev.startswith("pin:"):
                            self.toggle_pin(float(ev[4:]))
                        elif ev.startswith("seen:"):
                            self.shot_seen(float(ev[5:]))
                        elif ev.startswith("card:"):  # a card pressed: its tab at once, whatever its terminal does
                            self.leave_box(ev[5:])
                            self.update_reply()
                            self.update_strip()
                        elif ev.startswith("reply-front:"):
                            self.reply_front(ev[12:])
                        elif ev.startswith("tab:"):
                            self.reply_pick, self.pick_why = (ev[4:], time.time()), "tab press"
                            self.update_reply()
                            if not self.reply_open:
                                self.set_reply_open(True)
                            else:
                                self.update_strip()
                        elif ev.startswith("order:"):
                            self.keep_tab_order(tab_dropped(self.arranged([x["s"]["id"] for x in self.tabs]),
                                                            json.loads(ev[6:])))
                            self.update_strip()
                        elif ev == "fold":
                            self.set_reply_open(not self.reply_open)
                        elif ev == "reply":
                            self.update_strip()  # the reply window's new height (place_reply()); the strip keeps its own
                        elif ev == "reply-head":
                            self.update_strip()  # the reply window's lowest place keeps its new head whole
                        elif ev == "band-size":
                            self.size_queued = False
                            self.update_strip()  # both windows at their new sizes and places
                        elif ev == "band-sized":
                            self.update_strip()
                            self.band_size_save()
                        elif ev == "reply-state":
                            self.update_reply()
                        elif ev.startswith("older:"):  # Show Older: PAGE more rows of that session's history
                            sid = ev[6:]
                            self.hist_n[sid] = self.hist_n.get(sid, self.reply_mod.PAGE) + self.reply_mod.PAGE
                            self.update_reply()
                        elif ev.startswith("dock:"):
                            self.set_dock(ev[5:])
                        elif ev.startswith("opt:"):
                            self.opts[ev[4:]] = not self.opts[ev[4:]]
                            save_opts(self.opts)
                            if not self.opts["alerts"]:
                                self.alert_dismiss()
                            if self.icon:
                                self.icon.update_menu()
                except queue.Empty:
                    pass
                if kernel32.WaitForSingleObject(QUIT_EVENT, 0) == 0:
                    return self.quit()
                if kernel32.WaitForSingleObject(SHOW_EVENT, 0) == 0:  # auto-reset: one show per start
                    self.show()
                now = time.time()
                if self.signup_form and now - self.gate_looked >= GATE_EVERY:
                    self.gate_looked = now
                    self.check_gate(now)
                if now - self.last_scan > SCAN_EVERY:
                    self.last_scan = self.last_live = now
                    try:
                        self.sessions = scan(self.cache, self.given)
                        self.merge_fresh()
                        save_cache(self.cache)
                        self.scanned, self.error = True, None
                    except Exception as e:
                        # stays on screen until a scan succeeds, so an old list is never taken for a current one
                        self.scanned = True
                        # worded once, at the first failure, so it is not re-announced every minute
                        if not self.error:
                            self.error = ("Could not read sessions at %s: %s. %s; it tries again every %d s." % (
                                time.strftime("%H:%M"), e,
                                "The list is from the last good read" if self.sessions else "No read has worked yet",
                                SCAN_EVERY))
                    self.find_windows(afresh=True)  # every scan looks each window up afresh (a tab dragged elsewhere)
                    self.background(running())
                    self.feed_shots()
                    self.watch_update()
                    self.push()
                    self.check_alerts()
                    self.watch_return()
                    self.update_reply()
                    self.update_strip()  # a file deleted meanwhile, a changed screen or switched-off keeper
                elif now - self.last_live > LIVE_EVERY:
                    self.last_live = now
                    self.update_live()
                    self.update_reply()
                    self.update_strip()
                if self.shots:
                    self.shots.flush_notes()  # a notes write that failed (a locked file) is tried again
                if self.shots and self.shots.version != self.strip_seen:  # a screenshot saved or moved: at once
                    self.strip_seen = self.shots.version
                    self.update_strip()
                self.restore_parts()  # after an update: the reply window's page and the preview, once each is up
                if self.upd_done and now - self.upd_done[1] >= self.upd_mod.DONE_SHOWN:
                    self.upd_done = None  # "Updated to v<x>." has been shown long enough
                    self.push()
                if self.upd_current and now - self.upd_current[1] >= self.upd_mod.CURRENT_SHOWN:
                    self.upd_current = None  # "Already on v<x>." has been shown long enough
                    self.push()
                # the window in front, read once a turn: the reply window follows a session's terminal coming to the
                # front, and a copy is tied to the tab it was made in
                fg = user32.GetForegroundWindow()
                self.keep_under(fg)  # a session's terminal in front stays over the band, whatever raised the band
                self.hide_off_taskbar()  # a session terminal just minimised leaves the taskbar
                self.keep_placed()  # a changed scale, resolution, display or taskbar: placed again
                title = window_title(fg) if fg else ""
                front = (fg, shown_name(title)) if fg else None
                if self.follow_terminal((fg, title), front) | self.quote_poll(front):
                    self.update_reply()  # a passage selected, or a ":" prompt used it: marked in the reply window
                try:  # POLL_EVERY between turns, but an event (a tray click, Ctrl+Alt+C) is taken at once
                    woke.append(self.events.get(timeout=POLL_EVERY))
                except queue.Empty:
                    pass

    # ----- placement -----
    def rescale(self):
        """Reads the scale the panel's page is drawn at (devicePixelRatio, innerWidth) against its window (client
        width, DPI) and keeps what WebView2 adds to the DPI scale as PAGE_EXTRA (page_extra()), so every window is sized
        by what its page really shows, Windows' Text size included. Asked once the page has loaded and whenever it
        reports a resize (a Text size changed in Settings changes its devicePixelRatio, and so its innerWidth). None
        when it could not be read now (the page is not up, or the window is still being resized); else whether the
        value changed."""
        global PAGE_EXTRA
        if not self.hwnd or not self.page_ready or time.time() - self.panel_zoomed < ZOOM_SETTLE:
            return None
        try:
            dpr, iw = json.loads(self.window.evaluate_js("JSON.stringify([devicePixelRatio, innerWidth])"))
        except Exception:
            return None
        r = wt.RECT()
        user32.GetClientRect(self.hwnd, ctypes.byref(r))
        extra = page_extra(dpr, iw, r.right - r.left, user32.GetDpiForWindow(self.hwnd), self.zooms.get("panel", 1.0))
        if extra is None:
            return None
        if abs(extra - PAGE_EXTRA) < 0.001:
            return False
        PAGE_EXTRA = extra
        return True

    def zoom(self, key, window, f):
        """The zoom one page is drawn at (fit_zoom(), band_fit()); set on its WebView2 only when it changes."""
        f = round(f, 4)
        if self.zooms.get(key, 1.0) != f and window and set_zoom(window, f):
            self.zooms[key] = f
            if key == "panel":  # its devicePixelRatio follows a moment later: read once it has
                self.panel_zoomed = time.time()
                threading.Timer(ZOOM_SETTLE, self.events.put, ("scale",)).start()

    def scale(self, at=None):
        """The scale of the display a rectangle (x, y, w, h, physical pixels) is on, else of the panel's window: a
        window sized for a display other than the panel's (the strip dragged there, the alert over another window)
        takes that display's scale."""
        if at:
            x, y, w, h = at
            return monitor_scale(MonitorFromRect(ctypes.byref(wt.RECT(x, y, x + max(w, 1), y + max(h, 1))), 2))
        return (user32.GetDpiForWindow(self.hwnd) / 96.0 or 1.0) * PAGE_EXTRA

    def place(self, dock=None):
        dock = dock or self.opts["dock"]
        x, y, w, h = self.dock.place(dock)
        self.zoom("panel", self.window, self.dock.zoom(dock))
        if dock == "top":
            self.clip(dock, w)  # shaped before it grows, so the tall window is never seen whole
        put(self.hwnd, 0, x, y, w, h, 0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE
        if dock != "top":
            self.clip(dock)

    def keep_placed(self):
        """Each poll turn: the panel stays where its dock puts it whatever changes under it, the scale of its display
        (Settings, Display, Scale), the resolution, a display added or removed, the taskbar moved, resized or set to
        hide. Its rectangle is compared with the one place() gives now; on a difference it is placed again (sized for
        its display's scale), and the strip, the reply window, the column, the preview and the alert follow. A
        rectangle Windows would not give it is not asked for again (no loop)."""
        if not self.visible or self.dragging or not self.hwnd:
            return False
        want = self.dock.place(self.opts["dock"])
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        if (r.left, r.top, r.right - r.left, r.bottom - r.top) == tuple(want) or want == self.place_miss:
            return False
        self.place()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        self.place_miss = None if (r.left, r.top, r.right - r.left, r.bottom - r.top) == tuple(want) else want
        self.replaced()
        return True

    def replaced(self):
        """After the panel was placed again for a new size or scale: the strip, the reply window and the alert follow,
        an opened column and the preview close."""
        self.column_off()
        self.view_close()
        self.strip_key = None
        self.update_strip()
        if self.alert_ids:
            self.show_alert()

    def on_scale(self):
        """The page reported a resize: when the scale it is drawn at changed (rescale()), every window is sized for it
        again."""
        if self.rescale() and self.visible and not self.dragging:
            self.place()
            self.replaced()

    def frame(self, dock):
        """pywebview's shadow=True forces DWM's frame on (DWMWA_NCRENDERING_POLICY = enabled): its shadow and
        1 px border. DWM draws them round the whole window rectangle and ignores the window region, so on top
        they traced the hidden 476 px room as a line across the screen, and on the right they would square the
        rounded top corners. The frame is off on both docks: on the right its Halo draws the shadow and edge."""
        policy = 1  # DWMNCRP_DISABLED
        if self.nc != policy:
            self.nc = policy
            dwmapi.DwmSetWindowAttribute(self.hwnd, 2, ctypes.byref(ctypes.c_int(policy)), 4)

    def clip(self, dock, width=None):
        """On top the window shows only the strip and what the page has open under it (a menu, a tooltip,
        the set-aside list); clicks anywhere else go to the windows below. On the right it shows whole."""
        self.frame(dock)
        with self.shape_lock:
            self.shape = dock
            self.shaped.pop(self.hwnd, None)  # the top dock's region replaces the rounded one, and back
        if dock != "top":
            r = wt.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            self.shape_window("panel", self.hwnd, r.left, r.top, r.right - r.left, r.bottom - r.top)
            self.shade(None)
            return
        s = self.dock.page_scale("top")
        if width is None:
            r = wt.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            width = r.right - r.left
        rgn = gdi32.CreateRectRgn(0, 0, width, int(round(STRIP * s)))
        for x, y, w, h, rad in self.rects:
            part = gdi32.CreateRoundRectRgn(int(x * s), int(y * s), int((x + w) * s) + 1, int((y + h) * s) + 1,
                                            int(rad * 2 * s), int(rad * 2 * s))
            gdi32.CombineRgn(rgn, rgn, part, 2)  # RGN_OR
            gdi32.DeleteObject(part)
        user32.SetWindowRgn(self.hwnd, rgn, True)  # the system owns the region from here
        self.shade("top")

    def shade(self, dock):
        """The strip's drop shadow follows the strip: under its bottom edge while the panel shows on top, gone
        while it is hidden, dragged as a column or docked on the right."""
        if not getattr(self, "shadow", None):
            return
        if dock != "top" or not self.visible:
            return self.shadow.set(None)
        _, _, work, _, _ = self.dock.monitor()
        s = self.dock.page_scale("top")
        self.shadow.set((work.left, work.top + int(round(STRIP * s)), work.right - work.left), self.rects, s,
                        self.lifts)

    def shape_window(self, key, hwnd, x, y, w, h):
        """The rounded region of the panel on the right ("panel"), the strip or the Reply window, for its size w x h
        at x, y: HALO_RADIUS at the scale of that place's display times the page's zoom, on the corners HALO_CORNERS
        names. Set only when the size or radius changed. Called by put() before a new size, and by watch_halos()
        when a window's size changed some other way (WM_DPICHANGED)."""
        if w <= 0 or h <= 0:
            return
        r = corner_radius(w, h, self.scale((x, y, w, h)) * self.zooms.get(key, 1.0))
        with self.shape_lock:
            if (key == "panel" and self.shape != "right") or self.shaped.get(hwnd) == (w, h, r):
                return
            self.shaped[hwnd] = (w, h, r)
            user32.SetWindowRgn(hwnd, round_region(w, h, r, HALO_CORNERS[key], 255), True)  # the system owns it

    def watch_halos(self):
        """Its own thread: every HALO_EVERY, the panel (on the right), the strip and the Reply window are looked up
        (shown, where, how large) and each one's Halo follows it: hidden with it, moved with it during a drag or
        glide, drawn again when its size or scale changes, never over the other two. Without Pillow there is no
        halo (the corners stay rounded)."""
        try:
            import PIL.ImageChops, PIL.ImageFilter  # noqa: F401  (halo_paint() needs them)
            for key in HALO_CORNERS:
                self.halos[key] = Halo(self.hwnd)
        except Exception as e:
            append_log(PANEL_LOG, "halo: none (%s)" % e)
            return
        said = set()  # each failure logged once, not every HALO_EVERY
        guard = LoopGuard("halos", HALO_EVERY)
        while True:
            with guard:
                wins = {"panel": self.hwnd if self.shape == "right" else None, "strip": self.strip_hwnd,
                        "reply": getattr(self, "reply_hwnd", None)}
                rects = {}
                for key, hwnd in wins.items():
                    r = wt.RECT()
                    if hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) \
                            and user32.GetWindowRect(hwnd, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top:
                        rects[key] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
                others = dict(rects)
                r = wt.RECT()
                if self.shape == "top" and user32.IsWindowVisible(self.hwnd) and user32.GetWindowRect(self.hwnd, ctypes.byref(r)):
                    # docked on top the panel has no halo of its own (its Shade), but no other shadow may fall on its strip
                    others["panel"] = (r.left, r.top, r.right - r.left, int(round(STRIP * self.dock.page_scale("top"))))
                for key, halo in self.halos.items():
                    at = rects.get(key)
                    try:
                        if at:
                            self.shape_window(key, wins[key], *at)
                            halo.follow(at, self.scale(at) * self.zooms.get(key, 1.0), HALO_CORNERS[key], HALO_RGB[key],
                                        [v for k, v in others.items() if k != key])
                        else:
                            halo.follow(None)
                    except Exception as e:  # a failed drawing never stops the others, nor the next look
                        if (key, str(e)) not in said:
                            said.add((key, str(e)))
                            append_log(PANEL_LOG, "halo %s: %s" % (key, e))
                time.sleep(HALO_EVERY)

    def region(self, rects):
        """The page reports what it has open under the strip."""
        try:
            self.rects = [[float(v) for v in r[:5]] for r in rects]
            self.lifts = [x for x, r in zip(self.rects, rects) if len(r) > 5 and r[5]]  # cast --shadow-pop (Shade)
        except (TypeError, ValueError):
            self.rects, self.lifts = [], []
        if self.opts["dock"] == "top" and not self.dragging:
            self.clip("top")

    def set_dock(self, dock, page=True):
        dock = "top" if dock == "top" else "right"
        self.opts["dock"] = dock
        save_opts(self.opts)
        self.rects, self.lifts = [], []
        if page:
            self.window.evaluate_js("app.dock(%s)" % json.dumps(dock))
        if self.visible:
            self.place()
        if self.icon:
            self.icon.update_menu()
        self.update_strip()

    def drag(self, ox, oy):
        """The header was dragged (ox, oy: where it was grabbed, in css px). Until the button is released the
        panel takes the shape it will have when dropped: near the top edge (outside the right column) the strip
        at the top, anywhere else the column, hanging from the pointer. Released, it docks in that shape on the
        display the pointer is on (kept as "screen" in options.json), sized for that display's scale."""
        if self.dragging:
            return
        self.dragging = True
        try:
            button = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: the primary button
            s = self.scale() * self.zooms.get("panel", 1.0)  # the page's px, zoomed on a narrow top strip
            ox, oy = int(ox * s), int(oy * s)
            shape = self.opts["dock"]
            pt = wt.POINT()
            held = True
            while held:
                # read the button first and the pointer after: a drag the page reports late, with the button
                # already released, still lands where the pointer was let go
                held = bool(user32.GetAsyncKeyState(button) & 0x8000)
                user32.GetCursorPos(ctypes.byref(pt))
                m = monitor_info(MonitorFromPoint(pt, 2))  # MONITOR_DEFAULTTONEAREST: the display under the pointer
                if m and m[3] != self.dock.screen:
                    self.dock.screen = m[3]  # the dock follows the pointer's display while dragged
                    if shape == "top":
                        self.place("top")
                work, s = self.dock.work(), self.dock.scale()
                side_w = int(round(WIDTH * s))
                want = "top" if pt.y < work.top + TOP_ZONE * s and pt.x < work.right - side_w else "right"
                if want != shape:
                    shape = want
                    self.window.evaluate_js("app.dock(%s)" % json.dumps(shape))
                    if shape == "top":
                        self.rects, self.lifts = [], []
                        self.place("top")
                    else:
                        # the column hangs from the pointer by its header
                        ox, oy = int(60 * s), int(26 * s)
                        self.clip("right")
                if shape == "right":
                    user32.SetWindowPos(self.hwnd, 0, pt.x - ox, pt.y - oy, side_w, work.bottom - work.top,
                                        0x0004 | 0x0010)
                if held:
                    time.sleep(0.01)
            if shape == "right":
                self.glide_to(self.dock.place("right"))
        finally:
            self.dragging = False
        self.opts["screen"] = self.dock.screen
        self.set_dock(shape, page=False)

    def glide_to(self, rect):
        """Move the window to its dock in 160 ms, easing out; at once when Windows animations are off."""
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        x0, y0 = r.left, r.top
        x1, y1, w, h = rect
        steps = 8 if animations_on() else 0
        for i in range(1, steps + 1):
            t = 1 - (1 - i / steps) ** 3
            user32.SetWindowPos(self.hwnd, 0, int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t), w, h, 0x0004 | 0x0010)
            time.sleep(0.02)

    def toggle(self, at=None):
        """The tray icon's left click, its menu's Show or Hide (at: when the click or the menu was) and Ctrl+Alt+C,
        all alike: while the panel shows in front (band_in_front()), every window of claude-plus showing goes
        (hide_all()); hidden, or covered by another window, they come (back) to the front where they were, with the
        session terminal last in front (show_all()), the preview a press on the tray closed included. In front is
        read from the z-order, never from the window in front: a click on the tray makes the taskbar the window in
        front, and the menu pystray's own, whatever was in front before."""
        if self.visible and self.band_in_front():
            self.hide_all(at)
            return
        if self.visible and self.view_at is None:
            self.hid_view = kept_view(None, self.view_closed, at)  # Outside closed it at the tray press
        self.show_all(terminal=True)

    def band_in_front(self):
        """The panel, and the strip and the Reply window when they show, are not covered: no ordinary window of
        another program stands over any of them (covered()), the session terminal show_all() puts in front left
        out, as the panel rides right under it (a terminal over part of the panel is the order show_all() makes,
        so the next click hides). Topmost windows (the taskbar, a tray menu) never count, so the tray click itself
        changes nothing here."""
        term = self.back_terminal()
        return not any(self.covered(w, term) for w in self.band() if user32.IsWindowVisible(w))

    def back_terminal(self):
        """The session terminal show_all() brings back: the last in front that still exists and shows an open
        session, else None."""
        wins = set(self.wins.values())
        return last_terminal(self.terminals, lambda h: h in wins and user32.IsWindow(h))

    def hide_all(self, at=None):
        """The panel hidden, and with it the screenshot strip, the Reply window, the preview, the open column and the
        shadow: hidden, never closed. The Reply window's page keeps its tabs, its drafts and what it shows; the strip
        and the Reply window keep their places and their own switches; the preview's screenshot is remembered
        (kept_view()). Session terminals are never touched."""
        self.hid_view = kept_view(self.view_at, self.view_closed, at)
        self.visible = False
        user32.ShowWindow(self.hwnd, 0)  # SW_HIDE
        self.shade(None)
        self.column_off()
        self.update_strip()  # the strip and the Reply window hide with the panel; the preview goes
        self.tray_update()  # its tooltip says it is hidden and that a click shows it

    def show_all(self, terminal=False):
        """The panel shown again, the strip and the Reply window as their own switches say, where they were, and the
        preview that was open. With terminal (the tray, Ctrl+Alt+C) the session terminal last in front comes back too
        (restored if minimised; with several tabs only the window, no key is sent), so the user is back where they
        were typing, and the panel goes right under it (lift(), as after a card click), the strip and the Reply
        window with it. A tray click gave this process the right to take the foreground: the poll loop wakes for it
        at once, so it is used before other input can take it away. After Show Desktop (desk_hide()) the tray icon's
        breath ends at once and the alert comes back if a session still asks."""
        away, self.desk_away = self.desk_away, None
        if away:
            if self.breath:
                self.breath.stop()
            append_log(PANEL_LOG, "show desktop: shown again", "after %d s" % (time.time() - away),
                       "terminal" if terminal else "no-terminal", self.breath.cost if self.breath else "no tray")
        self.visible = True
        self.push()  # what changed while it was hidden, before it shows
        self.place()
        user32.ShowWindow(self.hwnd, 5)  # SW_SHOW
        self.raise_panel()
        self.update_strip()  # shown beside the panel
        view, self.hid_view = self.hid_view, None
        if view is not None and any(i["at"] == view for i in self.strip_items):
            self.view_show(view)
        if away and self.alert_ids:
            self.show_alert()
        if not terminal:
            return
        hwnd = self.back_terminal()
        if hwnd:
            bring_front(hwnd)
            self.lift(hwnd)

    def tray_click(self, at, before):
        """A left click on the tray icon, made at `at` with the window `before` in front: toggle(). A click the user
        has already moved on from (a card clicked since) is dropped: tray_stale()."""
        if tray_stale(at, self.used, own(user32.GetForegroundWindow()), own(before)):
            return
        self.toggle(at)

    def show(self):
        """A second start (the desktop shortcut): never hides; a hidden panel shows as the tray shows it, without
        bringing a terminal forward."""
        if self.visible:
            self.raise_panel()
        else:
            self.show_all()

    def quiet(self, on, hwnd=None):
        """The pointer is on an open session's card, or on a tab of the Reply window (hwnd), (on) or has left it: a press there brings that session's terminal
        forward, so the panel takes no activation from it (WS_EX_NOACTIVATE). Activated, Windows would raise the
        panel with the strip and the Reply window it owns over that terminal at the press, and the click would put
        them back under it a moment later: all three flickered (measured 2026-12-06, tools/card-click-trial.py).
        Anywhere else on the panel or the Reply window a click activates it as before."""
        hwnd = hwnd or self.hwnd
        if not hwnd:
            return
        ex = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
        want = ex | 0x08000000 if on else ex & ~0x08000000  # WS_EX_NOACTIVATE
        if want != ex:
            user32.SetWindowLongW(hwnd, -20, want)

    def raise_panel(self):
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST, no move or size
        user32.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # back to HWND_NOTOPMOST
        user32.SetForegroundWindow(self.hwnd)
        if user32.GetForegroundWindow() != self.hwnd:
            press(0x12)  # a lone Alt lets this process take the foreground
            user32.SetForegroundWindow(self.hwnd)

    # ----- data to the page -----
    def update_live(self):
        """Refresh only which sessions are open and what they are doing, between full scans. An open
        session's transcript time is read again too, so a session that just started working moves to
        the top within LIVE_EVERY, not at the next full scan (up to SCAN_EVERY later)."""
        live = running()
        self.merge_fresh(live)
        known = {s["id"] for s in self.sessions}
        if any(sid not in known for sid in live):
            self.last_scan = 0  # a session the list does not have yet: scan now, not in up to 15 s
        for sid in [i for i in self.launched if i in live]:
            self.launched.pop(sid, None)  # it is running now: the status guards it from here on
        for s in self.sessions:
            run = live.get(s["id"]) or {}
            s["status"], s["pid"], s["waiting"], s["since"] = run.get("status"), run.get("pid"), run.get("waiting"), run.get("since")
            if run.get("name") and run["name"] != s.get("name"):  # renamed in its terminal (/rename) or from its card
                s["name"] = s["title"] = run["name"]
            if s["status"]:
                s["ctx"] = read_ctx(s["id"])
                try:  # the file changed: read its last real activity again (never the file's own time)
                    st = os.stat(s["path"])
                    key = "%s|%s" % (st.st_mtime, st.st_size)
                    if key != s.get("key"):
                        at, last = last_turn(s["path"], st.st_size)
                        s["key"], s["at"], s["signin"] = key, at or s["at"], signin_stop(last, at)
                        s["cache"] = cache_of(s["path"], st.st_size)
                except OSError:
                    pass
        self.sessions.sort(key=lambda s: s["at"], reverse=True)
        self.find_windows()
        self.background(live)
        self.feed_shots()
        self.push()
        self.check_alerts()
        self.check_cache()
        self.check_keepalive()
        self.watch_return()
        self.keep_voice()

    def server_set(self):
        """Whether claude-plus.local.json names a Voice to Text server (agent-reply.py server_set()), read each time:
        without one no take ever goes to a server."""
        m = self.reply_mod
        try:
            return bool(m and m.server_set(local))
        except Exception:
            return False

    def keep_voice(self):
        """The hidden Claude Code that dictates: started once the reply window has shown (or at the first hold),
        kept warm, started again when it died, stopped when "dictation" is set to "whisper"."""
        v = self.voice
        if v:
            try:
                v.keep(dictation_mode() == "claude" and self.reply_shown)
            except Exception as e:
                voice_log("keep failed:", repr(e))

    def background(self, live):
        """What each open session runs in the background, for the badge on its card: its child runs (from the
        process snapshot) and its subagents (from their meta files). Every live pass; closed sessions have none."""
        self.live = live
        try:
            table = procs()
            runs = child_runs(live, table)
        except Exception:
            table, runs = {}, {}
        try:
            agents = outside_agents(live, table, self.cmds)
        except Exception:
            agents = {}
        for s in self.sessions:
            s["agents"] = agents.get(s["id"], [])
            run = live.get(s["id"])
            work = list(runs.get(s["id"], []))
            if run:
                started = (run.get("started") or 0) / 1000.0
                if not started:
                    b = born(run["pid"])
                    started = (b - FT_EPOCH) / 1e7 if b else time.time()
                try:
                    work += subagents(s, started - 1, self.metas)
                except Exception:
                    pass
            s["bg"] = sorted(work, key=lambda w: w["since"])

    def feed_shots(self):
        """The open sessions, for the screenshot keeper: it reads what is pasted into their transcripts."""
        if getattr(self, "shots", None):
            self.shots.see([{"id": s["id"], "path": s["path"], "home": where_of(s), "title": s["title"]}
                            for s in self.sessions if s["status"] and not s["headless"]])

    # ----- a session's own window counts as part of the panel -----
    def follow_front(self):
        """Its own thread: a WinEvent hook on the foreground window. Out of context, so Windows calls back on this
        thread's message loop; the panel's own windows are skipped, so self.front keeps the window that was in front
        before a click on the panel made the panel the foreground window. Not WINEVENT_SKIPOWNPROCESS: that also
        drops the event when the panel itself brings a session's window forward (a card click), the very case
        where the panel must go right under it."""
        moves = [None]  # the hook on the front session window's moves, while one is in front

        def on_front(hook, event, hwnd, obj, child, thread, ms):
            if not hwnd or hwnd == getattr(self, "stand", None):  # the stand-in passes the foreground straight on
                return
            if own(hwnd):
                self.used = time.time()  # one of the panel's windows came forward: a tray click made before is stale
                return
            if class_of(hwnd) in DESK_FRONT:  # the desktop or the taskbar in front: Show Desktop may have raised it
                self.desk_look()
            self.before = (self.front, time.time())  # on_gone(): a closed window hands the foreground on first
            self.front = hwnd
            wins = set(self.wins.values())
            if tidy_window(hwnd, wins):
                self.tidy_soon(hwnd)
            self.terminals = note_terminal(self.terminals, hwnd, wins)  # at once, not at the next poll turn
            if getattr(self, "shots", None):
                self.shots.front(hwnd)  # a Desktop screenshot is named after the window in front
            if moves[0]:
                user32.UnhookWinEvent(moves[0])
                moves[0] = None
            if hwnd in wins:
                self.lift(hwnd)
                threading.Thread(target=self.stay_over, args=(hwnd,), daemon=True).start()
                # maximising, restoring or dragging the window already in front can raise it again without a
                # foreground event; Windows reports it as a location change. Only that window's process is followed, and only while
                # it is in front, as location changes come by the hundred while anything moves.
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                moves[0] = SetWinEventHook(0x800B, 0x800B, None, self.move_proc, pid.value, 0, 0)  # LOCATIONCHANGE

        def on_move(hook, event, hwnd, obj, child, thread, ms):
            if obj == 0 and hwnd == self.front and not self.beneath(hwnd) and not self.hover_holds():  # OBJID_WINDOW
                self.lift(hwnd)

        def on_min(hook, event, hwnd, obj, child, thread, ms):
            # a session window the panel rides under is being minimised: the panel stays on screen
            if obj != 0:
                return
            # Show Desktop minimising the windows (Win+M, Windows 10's button, Win+D): every claude-plus window goes
            # and nothing is held; the keys are read here too, as this event can come before watch_clicks() saw them
            if not own(hwnd):
                how = desk_keys()
                if how:
                    self.arm_desktop(how)
                a = self.desk_armed
                if a and time.time() - a[1] < DESK_WAIT:
                    self.desk_mins += 1
                if self.desk_check(minimised=True):
                    return
            known = hwnd in set(self.wins.values())
            now = time.time()
            # Windows activates the next window before it reports the minimise: the foreground event may come first
            was, when = getattr(self, "before", (None, 0))
            front = hwnd == getattr(self, "front", None) or (hwnd == was and now - when < MIN_FRONT_WAIT)
            gave, at, kept = getattr(self, "handed", (None, 0, False))
            handed = gave == hwnd and now - at < MIN_FRONT_WAIT  # the stand-in has dealt with it already (hand_on())
            tidied, then = getattr(self, "tidied", ((), 0))
            # tidy() minimising the terminals behind the one in front is not the person's minimise: no line for it
            note = (self.visible and front and terminal_window(hwnd)
                    and not (hwnd in tidied and now - then < MIN_FRONT_WAIT))
            # the panel covered before the minimise: nothing has risen over the band yet (the stand-in holds the
            # foreground until hand_on() has held the band) and Windows has moved the window that went to the bottom,
            # so beneath() can no longer say whether the band was under it
            before = "covered" if note and self.covered(but=hwnd) else "in-front"
            under = known and self.visible and (handed or self.beneath(hwnd))
            held = "standin" if handed and kept else "none"
            fg = user32.GetForegroundWindow()
            if fg and class_of(fg) in DESKTOP_CLASSES:
                under = False  # the desktop took the foreground: nothing can rise over the band but it, raised by
                self.desk_look()  # Show Desktop, never to be held against (desk_seen() decides)
            if known:
                self.minimised(hwnd)  # however it was minimised: hide_off_taskbar() may take it off the taskbar
                if under and not handed and not self.dragging:
                    self.hold_over()  # late: Windows has raised the next window by now; kept for a missing stand-in
                    threading.Thread(target=self.stay_on_screen, args=(hwnd, True), daemon=True).start()
                    held = "hook"
            if note:  # the terminal in front minimised while the panel showed: what became of the band, in panel.log
                threading.Thread(target=self.note_min, args=(hwnd, known, before, held), daemon=True).start()

        def on_gone(hook, event, hwnd, obj, child, thread, ms):
            # the session window in front is closed (its X, the last tab, exit): as for a minimise, the panel stays
            # on screen. The window is gone by now, so beneath() cannot be asked; a session window in front has the
            # panel right under it (lift(), keep_under()). DestroyWindow hides the window and activates the next one
            # before it reports the destroy, so the window in front until a moment ago counts too
            was, when = getattr(self, "before", (None, 0))
            front = hwnd == self.front or (hwnd == was and time.time() - when < MIN_FRONT_WAIT)
            if obj == 0 and self.visible and front and hwnd in set(self.wins.values()):
                threading.Thread(target=self.stay_on_screen, args=(hwnd,), daemon=True).start()
        hooks = LoopGuard("front hooks", 0)  # a failed callback is written to panel.log; Windows would drop it unsaid
        # started again by the watchdog: the dead thread's procedures stay alive, in case Windows still calls one
        KEPT_PROCS.extend(getattr(self, n) for n in ("front_proc", "move_proc", "min_proc", "gone_proc") if hasattr(self, n))
        self.front_proc, self.move_proc = WINEVENTPROC(guarded(hooks, on_front)), WINEVENTPROC(guarded(hooks, on_move))
        self.min_proc, self.gone_proc = WINEVENTPROC(guarded(hooks, on_min)), WINEVENTPROC(guarded(hooks, on_gone))
        fg = user32.GetForegroundWindow()
        self.front = None if not fg or own(fg) else fg
        if not SetWinEventHook(3, 3, None, self.front_proc, 0, 0, 0):  # EVENT_SYSTEM_FOREGROUND, WINEVENT_OUTOFCONTEXT
            return
        SetWinEventHook(0x16, 0x16, None, self.min_proc, 0, 0, 0)  # EVENT_SYSTEM_MINIMIZESTART
        SetWinEventHook(0x8001, 0x8001, None, self.gone_proc, 0, 0, 0)  # EVENT_OBJECT_DESTROY
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def tidy_soon(self, hwnd):
        """A Windows Terminal window has come to the front (a card, the taskbar, Alt+Tab, a click on it): tidy() in
        TIDY_WAIT on a thread of its own, as the hook's callback must return at once. A newer foreground change makes
        the waiting one give up."""
        self.tidy_gen += 1
        threading.Thread(target=self.tidy, args=(hwnd, self.tidy_gen), daemon=True).start()

    def tidy(self, hwnd, gen):
        """Only the terminal in front stays showing: every other terminal showing (tidy_window(): any Windows
        Terminal window, a classic console only when it shows a session) is minimised, still running, and comes back
        from its card. Where it goes is Windows Terminal's own choice (its "minimizeToNotificationArea"): the
        notification area when on, the taskbar when off, where hide_off_taskbar() then takes a session's off. Done
        once the window has stayed in front for TIDY_WAIT (Alt+Tab walking past terminals minimises nothing), while
        "minimize_other_terminals" in claude-plus.local.json is not false (read each time). SW_SHOWMINNOACTIVE leaves
        the foreground where it is, so no foreground event follows and nothing loops; ShowWindowAsync, so a hung
        terminal never holds this thread. True when it minimised any."""
        time.sleep(TIDY_WAIT)
        if gen != self.tidy_gen or user32.GetForegroundWindow() != hwnd:
            return False
        if user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd):
            return False
        if local("minimize_other_terminals") is False:
            return False
        wins = set(self.wins.values())
        away = to_tidy(hwnd, terminal_states(wins))
        self.tidied = (set(away), time.time())  # on_min() writes no panel.log line for these
        for h in away:
            user32.ShowWindowAsync(h, 7)  # SW_SHOWMINNOACTIVE
            if h in wins:
                self.minimised(h)
        return bool(away)

    # ----- session terminals off the taskbar -----
    def minimised(self, hwnd):
        """A session window is being minimised (on_min(), tidy()): hide_off_taskbar() watches it for HIDE_WAIT."""
        self.to_hide[hwnd] = time.time()

    def hide_off_taskbar(self):
        """Each poll turn. A session window minimised in the last HIDE_WAIT s that still has a taskbar button
        (off_taskbar(): Windows Terminal's "minimizeToNotificationArea" off, read each time, or a classic console) is
        hidden, as Windows Terminal does with that setting on: no button, still running, back from its card
        (bring_front() restores a hidden minimised window). Written to the record first (agent-panel-terminals.py),
        and a watchdog started, so a quit, a crash or an uninstall shows each one again; the tray's Show All
        Terminals does too. Not while "terminals_off_taskbar" is false, nor for SHOWN_AGAIN s after Show All
        Terminals. Also drops from the record the windows shown again (their card) or gone."""
        now = time.time()
        if self.to_hide:
            for h, at in list(self.to_hide.items()):
                if now - at > HIDE_WAIT:
                    self.to_hide.pop(h, None)
                elif user32.IsIconic(h):
                    self.to_hide.pop(h, None)
                    if (self.terms and now >= self.shown_again and local("terminals_off_taskbar") is not False
                            and off_taskbar(True, user32.IsWindowVisible(h), wt_window(h), wt_window(h) and wt_tray_on())):
                        self.hide_terminal(h)
        if self.hidden_terms:
            # ShowWindowAsync hides it a moment later: one hidden in the last HIDE_SETTLE s still counts as hidden
            left = [(h, p) for h, p in self.hidden_terms
                    if user32.IsWindow(h) and self.terms.owner(h) == p
                    and (not user32.IsWindowVisible(h) or now - self.hid_at.get(h, 0) < HIDE_SETTLE)]
            if left != self.hidden_terms:
                self.set_hidden_terms(left)

    def hide_terminal(self, hwnd):
        pid = self.terms.owner(hwnd)
        if not pid or any(h == hwnd for h, _ in self.hidden_terms):
            return
        try:
            self.set_hidden_terms(self.hidden_terms + [(hwnd, pid)])  # recorded before it is hidden, never after
        except OSError:
            return  # no record, no hiding: nothing could bring it back after a crash
        if not (self.watchdog and self.watchdog.poll() is None):
            self.watchdog = start_watchdog()
        self.hid_at[hwnd] = time.time()
        user32.ShowWindowAsync(hwnd, 0)  # SW_HIDE

    def set_hidden_terms(self, entries):
        was = bool(self.hidden_terms)
        self.terms.save(entries)
        self.hidden_terms = entries
        if was != bool(entries) and self.icon:
            self.icon.update_menu()  # Show All Terminals is in the tray menu only while any is hidden

    def show_terminals(self):
        """Every terminal the panel took off the taskbar comes back to it, minimised (the tray's Show All Terminals,
        a quit, a start after a crash)."""
        self.to_hide.clear()
        self.shown_again = time.time() + SHOWN_AGAIN
        if self.terms:
            try:
                self.terms.restore()
            except OSError:
                pass
        was, self.hidden_terms = bool(self.hidden_terms), []
        if was and self.icon:
            self.icon.update_menu()

    def take_over_terminals(self):
        """At start: terminals the panel an update replaced handed over (its record says so) stay off the taskbar and
        are this panel's now, with a watchdog of its own; any other record is a crash's, and they are shown again."""
        rec = self.terms.handed_over() if self.terms and hasattr(self.terms, "handed_over") else None
        if not rec:
            return self.show_terminals()
        kept = [(h, p) for h, p in rec if user32.IsWindow(h) and self.terms.owner(h) == p]
        try:
            self.terms.save(kept)  # no longer a hand-over: the old watchdog leaves them to this panel
        except OSError:
            return self.show_terminals()
        self.hidden_terms = kept
        if kept:
            self.watchdog = start_watchdog()
            if self.icon:
                self.icon.update_menu()

    def lift(self, hwnd):
        """A session's own window has come to the front: the panel, and with it the shadow it owns, go directly under
        that window, over every other ordinary window, without being activated, so the keyboard stays in the
        terminal and the terminal stays over the panel (session window > panel > the rest). Any other window in
        front covers the panel as before (it is not topmost). Never behind a topmost window: that would make the
        panel topmost too (focus_session sets the window topmost for a moment). Never while the pointer holds the
        band up (hover_holds()), whoever calls it (a scan finding the window, its foreground event coming again):
        the band goes back only once the pointer has left it (hover_back()). Nor while the window has yet to rise over
        what covers it (rising()): the panel would vanish behind that for a moment."""
        if not self.visible or self.dragging or not hwnd or user32.GetWindowLongW(hwnd, -20) & 0x8:  # WS_EX_TOPMOST
            return
        if self.hover_holds() or self.rising(hwnd):
            return
        if self.beneath(hwnd) and not self.own_over(hwnd):  # already right under it, all of it
            return
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(self.hwnd, hwnd, 0, 0, 0, 0, flags)  # hWndInsertAfter: right below that window

    def rising(self, hwnd):
        """The terminal is the one to go under, but it has not risen yet: its foreground event is out before its own
        thread has moved it, so the band is still above it, with another program's window between them. Put under the
        terminal now, the panel would go behind that window and come back once the terminal had risen: it flickered on
        a card press (measured 2026-12-10, tools/card-flick-trial.py). So it stays where it is, and click(),
        stay_over() and keep_under() ask again; a terminal that has not risen in RISE_WAIT gets the panel under it
        all the same."""
        if not self.between(hwnd):
            self.rise = None
            return False
        now, r = time.time(), getattr(self, "rise", None)
        if not r or r[0] != hwnd or now - r[1] > 2 * RISE_WAIT:  # a new wait, not one left from an earlier time
            r = self.rise = (hwnd, now)
        return now - r[1] < RISE_WAIT

    def between(self, hwnd):
        """The panel is above this window, and another program's ordinary window between the two shows where one of the
        band's windows does: going under this window would put that one over the band."""
        band = [r for r in (window_rect(w) for w in self.band() if user32.IsWindowVisible(w)) if r]
        found, h = False, user32.GetWindow(self.hwnd, 2)  # GW_HWNDNEXT
        while h:
            if h == hwnd:
                return found
            if (not found and not own(h) and user32.IsWindowVisible(h) and not user32.IsIconic(h) and not cloaked(h)
                    and not user32.GetWindowLongW(h, -20) & 0x8):
                b = window_box(h)
                found = bool(b) and any(b[0] < r[2] and r[0] < b[2] and b[1] < r[3] and r[1] < b[3] for r in band)
            h = user32.GetWindow(h, 2)
        return False

    def stay_over(self, hwnd):
        """The foreground event can arrive before the terminal has raised itself (its own thread does that, a moment
        later), so the panel, put under the window where it still was, can end up under other windows too. Look
        again a few times in the next 1.5 s, while that window stays in front, and put the panel back directly
        under it whenever it is not."""
        for wait in LIFT_AGAIN:
            time.sleep(wait)
            if user32.GetForegroundWindow() != hwnd:
                return
            if not self.beneath(hwnd) and not self.hover_holds():
                self.lift(hwnd)

    def hold_over(self):
        """A session window the band rides under is being minimised: Windows will make the next window in the z-order
        the foreground and raise it, and the panel, a tool window, is never that one. Raised over the band and the band
        then surfaced again, the band vanished and came back (the maintainer, 2026-12-12; panel.log's minimise line:
        the band under the terminal, Chrome in front after). So the band is made topmost now, not activated, and the
        next window rises under it; stay_on_screen() lets it down (let_down()). Measured (tools/minimise-hold-trial.py):
        TOPMOST alone, with another program's window above the panel (the terminal), makes only the windows it owns
        topmost and leaves the panel where it is; surface() first puts the band on top of the ordinary windows, from
        where TOPMOST takes the panel too."""
        self.surface()
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_TOPMOST, not activated

    def hand_on(self, lost):
        """The stand-in was activated (StandIn): the window in front went (minimised, closed) and Windows chose the
        stand-in as the next one. lost: the window that lost the foreground (WM_ACTIVATE's lParam; the last one in
        front when that is empty). The stand-in sits right above the band, so the window that went was right above
        the band too: unless another window covers the panel, the band is held topmost first (hold_over()), whatever
        that window was (a session's terminal, a terminal opened moments ago that the live pass has not found yet,
        any other program's window: the band went with a terminal minimised the first time after opening it, as
        only session windows were held until 2026-12-28, tools/minimise-band-trial.py); then the foreground goes to
        the window Windows would have chosen (next_active()), which rises under the band, never over it;
        stay_on_screen() lets the band down once it is on top. A panel covered by another window is left where it
        is (never brought up) and only the foreground is handed on, as before the stand-in."""
        if self.desk_check(minimised=True):  # Show Desktop minimised it: the band goes, nothing is held
            user32.SetForegroundWindow(user32.GetShellWindow())  # the desktop, where Show Desktop leaves the foreground
            return
        if not lost or not user32.IsWindow(lost):
            lost = getattr(self, "front", None)
        held = self.visible and not self.dragging and not self.covered(but=lost)
        self.handed = (lost, time.time(), held)  # on_min(), when its event comes, holds nothing more; note_min() reads it
        if held:
            self.hold_over()
        user32.SetForegroundWindow(next_active(self.stand, lost) or user32.GetShellWindow())
        if held:
            threading.Thread(target=self.stay_on_screen, args=(lost, True), daemon=True).start()

    # ----- Show Desktop takes every claude-plus window away, until the person brings them back -----
    def arm_desktop(self, how, now=None):
        """A press of Show Desktop seen as it is made (how: "button", Windows 10's Show desktop button pressed, read by
        watch_clicks(); "win+d", "win+m", the keys held, read by watch_clicks() and by on_min()): for DESK_WAIT a
        minimise, or the desktop raised over the other windows, is taken as its doing (desk_seen()). Whether the
        desktop stood raised already is kept: then this press brings the other windows back, and the desktop raised
        is never taken as Show Desktop. True when a new press was noted."""
        now = now or time.time()
        a = self.desk_armed
        if a and a[0] == how and now - a[1] < DESK_WAIT:
            return False  # the same press, still held
        if not self.visible:
            return False  # nothing to take away; a hidden band stays hidden as it was hidden
        self.desk_armed, self.desk_mins = (how, now, desk_state(self.hwnd)[0]), 0
        self.desk_look()
        return True

    def desk_seen(self, minimised=False, now=None):
        """Why Show Desktop is certain now, or None. When unsure the band stays (taken away for no reason is worse
        than the fault). Certain: the desktop stands over the panel (desk_state(): at rest it is the bottom window of
        all, so only Show Desktop puts it there); or, within DESK_WAIT of a press of it (arm_desktop()), a window
        minimised (minimised: on_min() or hand_on() for another program's window; Win+M and Windows 10's button
        minimise them, and the press that brings them back minimises none) or the desktop raised over the other
        windows when it was not at the press. A plain click on the desktop, the last window minimised by hand and
        Explorer coming to the front follow no such press and raise nothing."""
        if not self.visible or self.dragging or not self.hwnd:
            return None
        now = now or time.time()
        a = self.desk_armed
        fresh = bool(a) and now - a[1] < DESK_WAIT
        if minimised and fresh:
            return a[0] + " minimise"
        raised, over, _ = desk_state(self.hwnd)
        if over:
            return "desktop over the panel"
        if raised and fresh and not a[2]:
            return a[0] + " desktop raised"
        return None

    def desk_check(self, minimised=False):
        """desk_seen(); when certain, the band is taken away by the poll loop (event desktop:<why>, desk_hide()), and
        the caller holds nothing. True when it is."""
        why = self.desk_seen(minimised)
        if not why:
            return False
        if not self.desk_queued:
            self.desk_queued = True
            self.events.put("desktop:" + why)
        return True

    def desk_look(self):
        """The z-order read a few times over DESK_LOOKS on a thread of its own (Explorer raises the desktop a moment
        after the press or the foreground), desk_check() each time; one such thread at a time, a new reason starting
        its looks again. A press of Show Desktop that nothing came of writes one line to panel.log, and so does the
        first time in a run the desktop came in front at rest, so the person's own presses and clicks show what
        Windows did (classes and states only)."""
        if not self.visible:
            return
        if self.desk_looking:
            self.desk_again = True
            return
        self.desk_looking = True
        threading.Thread(target=self.desk_looks, daemon=True).start()

    def desk_looks(self):
        try:
            again = True
            while again:
                self.desk_again = False
                for wait in DESK_LOOKS:
                    time.sleep(wait)
                    if not self.visible or self.desk_check():
                        return
                again = self.desk_again
        finally:
            self.desk_looking = False
        a, fg = self.desk_armed, user32.GetForegroundWindow()
        if a and a[1] != self.desk_noted and time.time() - a[1] < 3 * DESK_WAIT:
            self.desk_noted = a[1]
            append_log(PANEL_LOG, "show desktop: %s pressed, not taken" % a[0], "front:" + (class_of(fg) if fg else "none"),
                       "desktop:" + ("raised" if desk_state()[0] else "rest"), "before:" + ("raised" if a[2] else "rest"),
                       "minimised:%d" % self.desk_mins)
        elif not a and fg and class_of(fg) in DESKTOP_CLASSES and not self.desk_rest_said:
            self.desk_rest_said = True
            append_log(PANEL_LOG, "show desktop: desktop in front", "front:" + class_of(fg),
                       "desktop:" + ("raised" if desk_state()[0] else "rest"))

    def desk_hide(self, why):
        """Show Desktop seen (desk_check()): every claude-plus window goes as the tray's click takes them (hide_all():
        the panel, the strip, the Reply window, the preview with its notes, the column, the shadow and the halos),
        and the alert and the paste bubble too. Windows itself never minimises them (tool windows and windows the
        panel owns): it only covers them with the desktop, and they came back as soon as any window came forward.
        They stay away whatever happens next, since nothing but show_all() shows the panel: only the person's own call
        (the tray icon's click, Show or Hide, Ctrl+Alt+C, the Field Agents desktop icon) brings them back, where they
        were. Meanwhile the tray icon breathes (TrayBreath) and its tooltip says a click shows it."""
        self.desk_queued = False
        if not self.visible:
            return
        a, fg = self.desk_armed, user32.GetForegroundWindow()
        self.desk_away = time.time()
        self.hide_all()
        if self.alert_hwnd and user32.IsWindowVisible(self.alert_hwnd):
            self.alert.hide()
        self.bubble_wake.set()  # watch_bubble() hides the paste bubble with the panel
        if self.breath:
            self.breath.start()
        append_log(PANEL_LOG, "show desktop: hidden (%s)" % why, "front:" + (class_of(fg) if fg else "none"),
                   "pressed:" + (a[0] if a and time.time() - a[1] < DESK_WAIT else "none"),
                   "minimised:%d" % self.desk_mins)

    def let_down(self):
        """End hold_over(): the band back among the ordinary windows (NOTOPMOST: on top of them, so over the window
        Windows brought forward, surface()'s place), then right under the window in front when that is a terminal or
        a session's window, which the band never covers. Inserted under a window while still topmost, the windows the
        panel owns would stay topmost (measured), so NOTOPMOST always comes first."""
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
        if self.desk_under():
            return
        fg = user32.GetForegroundWindow()
        if (fg and not own(fg) and not user32.IsIconic(fg) and not user32.GetWindowLongW(fg, -20) & 0x8
                and (fg in set(self.wins.values()) or terminal_window(fg))):
            user32.SetWindowPos(self.hwnd, fg, 0, 0, 0, 0, flags)  # right below it

    def stay_on_screen(self, hwnd, held=False):
        """A session window the panel rode under is being minimised (the caption button, its taskbar button,
        Win+Down) or closed (its X, the last tab): only that window goes. Windows makes the next window the foreground
        and raises it over the panel, which is not topmost, so the panel would vanish with the terminal. Wait for that
        window (none is in front for a moment after a close), then put the panel (and the strip, the reply window and
        the shadow it owns) over it, not activated, and look again as stay_over() does. Nothing is done when the
        panel itself or another session window comes forward (lift() puts the panel under that one), when any
        terminal does (a terminal in front is never covered by the band, a session's or not), or once the user has
        moved on to yet another window.
        held: on_min() made the band topmost at the minimise (hold_over()), so the next window rose under it; it is let
        down (let_down()) once that window is in front and on top of the ordinary windows, or after RISE_WAIT."""
        end = time.time() + MIN_FRONT_WAIT
        try:
            while user32.GetForegroundWindow() in (hwnd, None, 0, getattr(self, "stand", None)) and time.time() < end:
                time.sleep(0.01)
            fg = user32.GetForegroundWindow()
            if held and fg and fg != hwnd and not own(fg):
                # its raise comes from its own thread, a moment after the foreground; a window already the top
                # ordinary one (right under the band) rises all the same, unseen in the z-order: let down before that,
                # the band went behind it until the look below surfaced it (100 to 200 ms, measured 2026-12-28 with
                # tools/minimise-band-trial.py), so the band is held RISE_WAIT for it
                end, first = time.time() + RISE_WAIT, top_window() == fg
                while (first or top_window() != fg) and user32.GetForegroundWindow() == fg and time.time() < end:
                    time.sleep(0.01)
        finally:
            if held:
                self.let_down()
        fg = user32.GetForegroundWindow()
        if not fg or fg == hwnd or own(fg) or fg in set(self.wins.values()) or terminal_window(fg):
            return
        if class_of(fg) in DESKTOP_CLASSES:  # the desktop in front: at rest the bottom window, raised by Show Desktop
            self.desk_check()  # never surfaced over it: that kept the band on screen through Show Desktop's first press
            return
        for wait in (0,) + LIFT_AGAIN:
            time.sleep(wait)
            if not self.visible or self.dragging or user32.GetForegroundWindow() != fg:
                return
            if not self.over(fg) and not self.desk_under():
                self.surface()

    def desk_under(self):
        """Show Desktop raised the desktop (desk_state()) while the band was held topmost or surfaced after a minimise:
        the panel goes right under the desktop, where Show Desktop put it, instead of over it (on top of the ordinary
        windows the band stood over the desktop: the first press of Show Desktop left it on screen, the second took it,
        2026-12-29), and desk_check() then sees the desktop over the panel. True when the desktop stood raised."""
        raised, _, desk = desk_state()
        if not raised or not desk:
            return False
        user32.SetWindowPos(self.hwnd, desk, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # right below it, not activated
        self.desk_check()
        return True

    def note_min(self, hwnd, known, before, held="none"):
        """A terminal in front was minimised while the panel showed (on_min()): one line in panel.log MIN_NOTE_WAIT s
        later, once stay_on_screen() has done its part, so a band reported gone with a terminal names its cause next
        time: whether the panel knew the window as a session's at the minimise (known/unknown: a session opened
        moments ago is not in self.wins until the live pass finds it), whether the panel was covered just before
        (before: in-front or covered, measured by on_min()), the class of the window in front now, the panel shown or
        hidden, covered or in front, and what held the band (held: standin, hook, none). What the stand-in did is read
        now, not at the minimise event: hand_on() can run after on_min(). Classes and states only, never a title."""
        time.sleep(MIN_NOTE_WAIT)
        gave, at, kept = getattr(self, "handed", (None, 0, False))
        if held == "none" and gave == hwnd and kept and time.time() - at < MIN_NOTE_WAIT + MIN_FRONT_WAIT:
            held = "standin"
        fg = user32.GetForegroundWindow()
        shown = bool(user32.IsWindowVisible(self.hwnd))
        append_log(PANEL_LOG, "minimise", "known" if known else "unknown", "before:" + before,
                   "session-now" if hwnd in set(self.wins.values()) else "no-session-now",
                   "front:" + ("own" if fg and own(fg) else class_of(fg) if fg else "none"),
                   "panel:" + ("hidden" if not shown else "covered" if self.covered() else "in-front"), "held:" + held)

    def keep_under(self, fg):
        """Each poll turn, with the window in front: a session's terminal in front is never covered by the band. When
        the panel, the strip, the reply window or the shadow is above it (whatever raised them: the panel surfaced
        after a minimise, a terminal activated without being raised, the panel made topmost in a race with
        bring_front()), the panel goes back right under it (lift()). The band comes over a terminal only while one of
        its own windows is in front (a click on the reply window, the panel, Ctrl+Alt+C) or while the pointer rests on
        the panel (hover_holds()), and any other window the user brings forward is left alone. True when it lifted."""
        if not self.visible or self.dragging or not fg or fg not in set(self.wins.values()) or self.hover_holds():
            return False
        if user32.IsIconic(fg) or user32.GetWindowLongW(fg, -20) & 0x8:  # WS_EX_TOPMOST: bring_front()'s moment
            return False
        if not self.covers(fg):
            return False
        self.lift(fg)
        return True

    def covers(self, hwnd):
        """One of the panel's ordinary windows (the panel, the strip, the reply window, the shadow) shows above this
        window. Its topmost ones (the alert, the preview, the card column) are meant to be over everything; the panel
        itself counts even when topmost, which it only ever is by mistake."""
        h = user32.GetWindow(hwnd, 3)  # GW_HWNDPREV
        while h:
            if own(h) and user32.IsWindowVisible(h) and (h == self.hwnd or not user32.GetWindowLongW(h, -20) & 0x8):
                return True
            h = user32.GetWindow(h, 3)
        return False

    def over(self, hwnd):
        """The panel is somewhere above this window."""
        h = user32.GetWindow(self.hwnd, 2)  # GW_HWNDNEXT
        while h:
            if h == hwnd:
                return True
            h = user32.GetWindow(h, 2)
        return False

    def surface(self):
        """The panel over every ordinary window without being activated: HWND_TOP is refused to a process not in
        front, so topmost for a moment, then back."""
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, flags)  # HWND_TOPMOST
        user32.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST

    def own_over(self, hwnd):
        """One of this process's shown windows stands above this window (the reply window alone over the terminal, the
        rest of the band right under it: beneath() alone would call that in place)."""
        h = user32.GetWindow(hwnd, 3)  # GW_HWNDPREV
        while h:
            if own(h) and user32.IsWindowVisible(h):
                return True
            h = user32.GetWindow(h, 3)
        return False

    def beneath(self, hwnd):
        """The panel is directly under this window: below it, with nothing between them but this process's own
        windows (the shadow) and hidden ones."""
        h = user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
        while h:
            if h == self.hwnd:
                return True
            if user32.IsWindowVisible(h) and not own(h):
                return False
            h = user32.GetWindow(h, 2)
        return False

    # ----- a covered panel comes up while the pointer rests on it -----
    def watch_hover(self):
        """Its own thread: the pointer read every HOVER_EVERY while the panel shows (GetCursorPos, WindowFromPoint:
        no hook, the mouse never waits for this process), every 0.25 s while it is hidden. A failed look is written
        to panel.log (LoopGuard), never left unsaid."""
        guard = LoopGuard("hover", HOVER_EVERY)
        while True:
            time.sleep(HOVER_EVERY if self.visible else 0.25)
            with guard:
                pt = cursor_at()
                self.hover_turn(time.time(), pt)
                self.pointer_turn(pt)

    def pointer_turn(self, pt):
        """Tells the page (app.here(on, front)) whether the pointer is over the panel's own window, the one the user
        sees there (window_at: a window covering the panel counts as off it), and whether the panel is the window in
        front, each time either changes. The page holds the cards' order while the pointer is on the list or the
        keyboard on a card (agent-panel.html holdOrder()), and its own events cannot end that hold when the panel was
        never activated: a press on an open session's card is not activating (quiet()), so no blur ever comes,
        Chromium keeps the page focused with that card as the active element, and a pointer that leaves while
        another window covers the panel sends no pointerleave (the order froze for hours, 2026-12-22). Said again
        until the page took it (before it has loaded, app.here does not exist yet). What was said is kept as
        here_said: named "seen" it replaced the method seen() with a tuple, and the poll loop died at its next
        push_reply() (no Reply window, no tab change, no scan; 2026-12-22, tools/test-no-shadow.py)."""
        if not self.visible or not self.hwnd:
            return
        seen = (bool(pt) and window_at(pt) == self.hwnd, user32.GetForegroundWindow() == self.hwnd)
        if seen == getattr(self, "here_said", None):
            return
        if self.window.evaluate_js("window.app && app.here ? (app.here(%s, %s), 1) : 0"
                                   % tuple("true" if v else "false" for v in seen)):
            self.here_said = seen

    def hover_turn(self, now, pt):
        """One look at the pointer (pt, None when unreadable). A window (a terminal, a browser) covering part of the
        panel, the screenshot strip or the Reply window: the pointer moving onto that window's visible part and
        resting there HOVER_WAIT brings the band up over it, not activated, so the window the user types in keeps the
        keyboard (hover_raise()). The band comes up whole (the panel with the strip and the Reply window it owns):
        Windows moves an owner and its owned windows as one group, whichever of them is raised. Only a pointer that
        moved onto that window counts, not a window sliding off from under one standing still, and a pass across it
        does nothing; each of the three is decided once per stay on it. Away from the panel and its own windows
        (the strip, the Reply window, the column, the alert) for HOVER_WAIT, the band goes back right under the window
        that covered it (hover_back()); moving between them keeps it up. A click on the panel or any of its windows
        (self.used: a card clicked, one of its windows in front, which a right-click, a drag or typing in it also
        makes it) keeps it up, as today; the foreground having moved to another window by the time the pointer has
        left leaves the order to Windows. While the pointer is on any of the three nothing lowers the band, whatever
        the window in front does meanwhile (hover_holds()). Nothing while the panel is hidden or dragged, nor when
        nothing covers the window rested on."""
        h = self.hover
        if not self.visible or self.dragging:
            self.hover = self.hover_from = None
            return
        if h and self.used > h["at"]:
            self.hover = h = None  # used (clicked, typed in): it stays where it is
        where = window_at(pt) if pt else None
        moved, self.hover_pt = pt != self.hover_pt, pt
        if h:
            if where and own(where):
                h["left"] = None
            elif h["left"] is None:
                h["left"] = now
            elif now - h["left"] >= HOVER_WAIT:
                if user32.GetForegroundWindow() != h["fg"]:
                    self.hover = None  # the user went on to another window meanwhile: the order is Windows'
                else:
                    self.hover_back()
            return
        on = where if where and where in self.band() else None
        if on != getattr(self, "hover_on", None):
            self.hover_on, self.hover_from = on, (now if on and moved else None)  # a new stay, on another window
        elif on is None:
            self.hover_from = None
        elif self.hover_from is None:
            self.hover_from = now if moved else None
        elif self.hover_from is not False and now - self.hover_from >= HOVER_WAIT:
            self.hover_from = False  # decided once for this stay on this window
            if self.covered(on):
                self.hover_raise(now, on)

    def band(self):
        """The windows a resting pointer can bring up: the panel, the screenshot strip and the Reply window."""
        return {w for w in (self.hwnd, getattr(self, "strip_hwnd", None), getattr(self, "reply_hwnd", None)) if w}

    def hover_holds(self):
        """The pointer brought the band up over a window and has not left it for HOVER_WAIT yet, nor clicked it:
        lift() (so keep_under(), stay_over(), a scan finding the terminal, its foreground event coming again) and a
        session window's move leave the band where it is meanwhile, whatever the window in front does (a busy
        terminal, a turn ending, the foreground moving): it goes back only by hover_back(), once the pointer left."""
        h = self.hover
        return bool(h) and self.used <= h["at"]

    def hover_raise(self, now, on=None):
        """The band (the panel with the strip, the Reply window and the shadow it owns) over every ordinary window,
        not activated: the foreground window stays the foreground. Raised through the panel even when the pointer
        rests on the strip or the Reply window: Windows brings the whole group either way (measured), and through the
        panel the owned windows keep their order among themselves. The window right above the one rested on (on, the
        panel by default) is kept to go back under."""
        above = self.above_panel(on)
        if not above:
            return False
        self.surface()
        self.hover = {"above": above, "fg": user32.GetForegroundWindow(), "at": now, "left": None}
        return True

    def hover_back(self):
        """The band goes back right under the window that was above it before it came up (as lift() does): the panel
        is put there and the windows it owns go with it, not activated; left where it is when that window is gone,
        hidden, minimised or topmost now."""
        h, self.hover = self.hover, None
        a = h and h["above"]
        if (not a or not user32.IsWindow(a) or not user32.IsWindowVisible(a) or user32.IsIconic(a) or cloaked(a)
                or user32.GetWindowLongW(a, -20) & 0x8):  # WS_EX_TOPMOST
            return False
        user32.SetWindowPos(self.hwnd, a, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # NOSIZE | NOMOVE | NOACTIVATE
        return True

    def above_panel(self, hwnd=None):
        """The window right above the panel (or hwnd: the strip, the Reply window) in z-order that the user can see:
        the nearest one over it that is not the panel's own (the strip, the Reply window, the shadow), shown, not
        minimised, cloaked or topmost (raising never goes over a topmost window); None when there is none."""
        h = user32.GetWindow(hwnd or self.hwnd, 3)  # GW_HWNDPREV
        while h:
            if (not own(h) and user32.IsWindowVisible(h) and not user32.IsIconic(h) and not cloaked(h)
                    and not user32.GetWindowLongW(h, -20) & 0x8):
                return h
            h = user32.GetWindow(h, 3)
        return None

    def covered(self, hwnd=None, but=None):
        """A window above the panel (or hwnd: the strip, the Reply window) hides part of what it shows: an ordinary
        window (not topmost, not the panel's own, not `but`, shown, not minimised or cloaked) whose visible frame
        overlaps that window's visible part (on top, the panel's strip and what is open under it: its region's box).
        A window of no area hides nothing."""
        hwnd = hwnd or self.hwnd
        r = window_rect(hwnd)
        if not r:
            return False
        g = region_box(hwnd)
        if g:
            r = (r[0] + g[0], r[1] + g[1], r[0] + g[2], r[1] + g[3])
        h = user32.GetWindow(hwnd, 3)  # GW_HWNDPREV
        while h:
            if (h != but and not own(h) and user32.IsWindowVisible(h) and not user32.IsIconic(h) and not cloaked(h)
                    and not user32.GetWindowLongW(h, -20) & 0x8):
                b = window_box(h)
                if (b and b[0] < b[2] and b[1] < b[3]
                        and b[0] < r[2] and r[0] < b[2] and b[1] < r[3] and r[1] < b[3]):
                    return True
            h = user32.GetWindow(h, 3)
        return False

    # ----- a link opened from a session's terminal comes to the front -----
    def follow_links(self):
        """Its own thread: a hidden window on the shell hook (RegisterShellHookWindow). A Ctrl+clicked link in
        Windows Terminal is opened with ShellExecute; when the program that shows it was already running (Chrome,
        VS Code, ...), that program is refused the foreground by Windows' foreground lock and its window stays
        behind the terminal, its taskbar button flashing (HSHELL_FLASH). on_flash() brings such a window forward,
        and nothing else (see link_raise())."""
        shell = user32.RegisterWindowMessageW("SHELLHOOK")

        def proc(h, m, w, l):
            if m == shell and w == 0x8006:  # HSHELL_FLASH (HSHELL_REDRAW | HSHELL_HIGHBIT); lParam: the window
                try:
                    self.on_flash(int(l))
                except Exception as e:
                    links_log("error", repr(e))
                return 0
            return DefWindowProc(h, m, w, l)
        # kept alive with the window; started again by the watchdog, the class registered first keeps calling the
        # first procedure, so that one is kept, never replaced
        self.links_proc = getattr(self, "links_proc", None) or WNDPROC(proc)
        inst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self.links_proc, hInstance=inst, lpszClassName="ClaudePlusFAAgentPanelLinks")
        user32.RegisterClassW(ctypes.byref(wc))
        # never shown: WS_POPUP, WS_EX_TOOLWINDOW; top-level, as the shell hook wants (a message-only window is not)
        hwnd = CreateWindowEx(0x80, "ClaudePlusFAAgentPanelLinks", "Field Agents Links", 0x80000000, 0, 0, 0, 0,
                              None, None, inst, None)
        if not hwnd or not user32.RegisterShellHookWindow(hwnd):
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def watch_clicks(self):
        """Its own thread, every CLICK_EVERY, with GetAsyncKeyState (no hook: the mouse and the keyboard never wait
        for this process). It notes when a mouse button or a key that switches windows was last down (self.acted:
        follow_terminal() takes a terminal coming forward as the user's only just after one); while a session window
        is in front, a click on it or a key typed in it (self.touch, note_touch(): only that something went down,
        never which key, and nothing of it is kept); and the last Ctrl+click of the primary mouse button on a session window, as
        self.link_click = (that window, time). A press is the button going down between two looks, or Windows'
        pressed-since-last-look bit for a tap shorter than CLICK_EVERY; the window is the one under the cursor
        (WindowFromPoint's root), not only the foreground, so a Ctrl+click that also activates a terminal counts."""
        down, looking, pt = False, False, wt.POINT()
        at, held_before = None, set()  # the session window of the last look, and what was down then
        guard = LoopGuard("clicks", CLICK_EVERY)
        while True:
            with guard:
                keys = {k: user32.GetAsyncKeyState(k) for k in SWITCH_KEYS}
                if any(v & 0x8001 for v in keys.values()):
                    self.note_act(keys)
                fg = user32.GetForegroundWindow()
                if fg not in self.wins.values():
                    down = looking = False
                    at = None
                    time.sleep(CLICK_EVERY)
                    continue
                held_before = self.note_touch(fg, keys, held_before, fg == at)
                at = fg
                button = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: the primary button
                state = keys[button]
                if not looking:  # the pressed-since bit may be from a press made elsewhere: only a held button counts
                    state, looking = state & ~1, True
                held = bool(state & 0x8000)
                if (held and not down or state & 1) and user32.GetAsyncKeyState(0x11) & 0x8000:  # VK_CONTROL
                    user32.GetCursorPos(ctypes.byref(pt))
                    h = user32.WindowFromPoint(pt)
                    root = h and user32.GetAncestor(h, 2)  # GA_ROOT
                    if root and root in self.wins.values():
                        self.link_click = (root, time.time())
                down = held
                time.sleep(CLICK_EVERY)

    def note_act(self, keys):
        """A mouse button or a switching key is down: self.acted, which follow_terminal() takes as what brought a
        terminal forward. A mouse button over a window of this process (a card, a Reply window tab) is not: that
        press is no act toward a terminal, and it ends what an earlier one counted for, so a terminal that gets the
        foreground back right after it (a background session's card raises none) does not take the tab.
        A press of Show Desktop is noted here as it is made (arm_desktop()): Win+D or Win+M held (desk_keys(), read
        only while a Windows key is down), or a mouse button down on Windows 10's Show desktop button."""
        if keys[0x5B] & 0x8000 or keys[0x5C] & 0x8000:
            how = desk_keys()
            if how:
                self.arm_desktop(how)
        if not any(keys[k] & 0x8001 for k in (0x09, 0x12, 0x5B, 0x5C)):
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            h = user32.WindowFromPoint(pt)
            if h and class_of(h) == SHOW_DESKTOP_BUTTON and any(keys[k] & 0x8001 for k in (0x01, 0x02)):
                self.arm_desktop("button")
            root = h and user32.GetAncestor(h, 2)  # GA_ROOT
            if root and own(root):
                self.acted = 0.0
                return
        self.acted, self.acted_how = time.time(), switch_how(keys)

    def note_touch(self, fg, keys, before, same):
        """One look at the session window fg in front: a mouse button that went down over it, or a typing key that
        went down (with neither Alt nor a Windows key held: those switch windows), is self.touch. before: what was
        down at the last look; same: that look saw this window too, so what was already down when it came forward
        is no act in it. A key while a press brings a terminal forward may be the panel's own (the Ctrl+Tab walk).
        Returns what is down now."""
        look = {k: keys[k] if k in keys else user32.GetAsyncKeyState(k) for k in (0x01, 0x02, 0x04) + TYPING_KEYS}
        went = {k for k, v in look.items() if v & 0x8001} - before
        held = {k for k, v in look.items() if v & 0x8000}
        if not same or not went:
            return held
        if went & {0x01, 0x02, 0x04}:
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            h = user32.WindowFromPoint(pt)
            if h and user32.GetAncestor(h, 2) == fg:  # GA_ROOT: not a click on the panel or a Reply window tab
                self.touch = (fg, time.time(), "terminal-click")
        elif not any(keys[k] & 0x8000 for k in (0x12, 0x5B, 0x5C)) and not (self.presses or self.press_until):
            self.touch = (fg, time.time(), "terminal-key")
        return held

    def on_flash(self, flash):
        """A window flashed. When it is the link the user just Ctrl+clicked in the session window still in front
        (link_raise()), bring it forward with the same raise as a card click; otherwise leave it flashing. Only
        flashes of visible windows seen while a session window is in front are logged (WSLg's hidden window
        flashes every second, everywhere)."""
        now, fg = time.time(), user32.GetForegroundWindow()
        wins = set(self.wins.values())
        if fg not in wins or not flash or own(flash):
            return
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(flash, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
        shown = bool(user32.IsWindowVisible(flash) and not cloaked.value and user32.GetAncestor(flash, 2) == flash)
        if not shown:
            return

        def pid_of(h):
            p = wt.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(p))
            return p.value
        click = self.link_click
        self.links_used = {u for u in self.links_used if now - u[1] < 60}
        exe = os.path.basename(image_path(pid_of(flash)) or "?")
        if not link_raise(flash, shown, fg, wins, pid_of, click, now, self.links_used):
            if now - self.links_told.get(flash, 0) > 30:  # a window asking for attention flashes several times
                self.links_told = {h: t for h, t in self.links_told.items() if now - t <= 30}
                self.links_told[flash] = now
                links_log("left flashing:", exe, "(no Ctrl+click in this terminal in the last %d s)" % LINK_WAIT)
            return
        self.links_used.add(click)
        up = bring_front(flash)
        links_log("brought forward:" if up else "could not bring forward:", exe,
                  "%.2f s after the Ctrl+click" % (now - click[1]))

    def find_windows(self, afresh=False):
        """The window of every open session, looked up once per process and kept: lift() runs inside the hook's
        callback and must not attach to consoles. afresh (each full scan): every window is looked up again (a tab
        dragged into another window). A session window already in front when it is first found (just opened from the
        panel, before Claude Code wrote its session file) gets the panel under it at once; one known before this look
        is not new, afresh or not (a scan that took every window for new lowered the band every SCAN_EVERY).
        A process with no window found is looked at again at every pass for its first WINDOW_LATE seconds (a terminal
        still opening), then only at the full scans: each look attaches to its console, ~9 ms of this thread, and
        windowless sessions (an editor's, a background one) were looked up again every LIVE_EVERY (2026-12-28)."""
        live = {s["pid"] for s in self.sessions if s["status"] and s.get("pid")}
        before = set(self.wins.values())
        wins = {} if afresh else {p: h for p, h in self.wins.items() if p in live and user32.IsWindow(h)}
        now = time.monotonic()
        misses = {p: t for p, t in self.win_misses.items() if p in live}
        for pid in live - set(wins):
            if not afresh and pid in misses and now - misses[pid] > WINDOW_LATE:
                continue
            h = window_of(pid)
            if h:
                wins[pid] = h
                misses.pop(pid, None)
            else:
                misses.setdefault(pid, now)
        self.wins, self.win_misses = wins, misses
        windows = sorted(set(wins.values()))
        if windows != self.paste_windows:  # the paste key's process reads them from this file
            try:
                save_paste_windows(windows)
                self.paste_windows = windows
            except OSError:
                pass  # written again at the next pass
        fg = user32.GetForegroundWindow()
        if fg in wins.values() and fg not in before:
            self.lift(fg)

    def watch_paste(self):
        """Its own thread: keeps the paste key's process (agent-panel-paste.py) running while "paste_keys" is not
        false. Once a second its window must answer within PASTE_ANSWER; after two misses in a row (stuck, so Ctrl+V
        and Alt+V would stay dead in the terminal) it is ended, which frees its keys at once, and started again. It
        ends by itself when the panel ends."""
        misses, started = 0, 0.0
        guard = LoopGuard("paste", 1)
        while True:
            with guard:
                time.sleep(1)
                p = self.paste_proc
                alive = bool(p) and p.poll() is None
                if not paste_wanted():
                    if alive:
                        h = paste_window()
                        if h:
                            user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
                        else:
                            p.kill()
                    continue
                if alive:
                    h = paste_window()
                    if (h and answers(h)) or (not h and time.time() - started < 5):  # answering, or still starting
                        misses = 0
                        continue
                    misses += 1
                    if misses < 2:
                        continue
                    try:
                        p.kill()
                        p.wait(3)
                    except Exception:
                        pass
                misses = 0
                if time.time() - started >= PASTE_RESTART:
                    self.paste_proc, started = start_paste(), time.time()

    def window_for(self, s):
        h = window_of(s["pid"]) if s.get("pid") else None
        if h:
            wins = dict(self.wins)
            wins[s["pid"]] = h
            self.wins = wins
        return h

    def other_names(self, s):
        """The names every other listed session goes by (its name, its title), as a terminal tab would show them."""
        names = {shown_name(n) for o in self.sessions if o["id"] != s["id"] for n in (o.get("name"), o.get("title"))}
        return names - {"", shown_name(s.get("name"))}

    def shared(self, s, hwnd):
        """Another open session shows in the same window (tabs of one terminal). Only then does the title tell which
        tab shows: a terminal holding one session may carry any title (a new session's says "Claude Code")."""
        return any(h == hwnd for p, h in self.wins.items() if p != s.get("pid"))

    # ----- back to Claude after a GLM or Codex fallback (see RETURN_DIR) -----
    def watch_return(self):
        """Every live pass: each session glm-fallback.py moved to GLM or Codex, one step further on its way back.
        What the cards need (on GLM / on Codex, whether that window still runs it) is kept in self.returns."""
        try:
            names = [n for n in os.listdir(RETURN_DIR) if n.endswith(".json")]
        except OSError:
            names = []
        self.drop_old_claims()
        found = {}
        if names:
            snap = procs()
            par = {p: v[0] for p, v in snap.items()}
            with self.ret_lock:
                for n in names:
                    path = os.path.join(RETURN_DIR, n)
                    rec = read_record(path)
                    if not rec:
                        continue  # half written or foreign: left alone
                    try:
                        self.step_return(path, rec, par, snap)
                    except Exception:
                        pass  # never let it stop the panel's loop; the next pass tries again
                    if os.path.exists(path):
                        found[rec["session"]] = {"via": VIA.get(rec.get("via"), "GLM"), "open": rec.get("_open", False)}
        if found != self.returns:
            self.returns = found
            self.push()

    def drop_old_claims(self):
        """Claim files (glm-fallback.py claim()) outlive their record, so a reader that loaded the record a moment
        earlier still finds it taken; after CLAIM_KEEP nobody can still hold that record."""
        now = time.time()
        if now - self.claims_swept < 3600:
            return
        self.claims_swept = now
        for p in glob.glob(os.path.join(RETURN_DIR, "*.carried")) + glob.glob(os.path.join(RETURN_DIR, "*.quiet")):
            try:
                # a carry file holds how far Codex's turns were carried: kept while its record lives
                if now - os.path.getmtime(p) > CLAIM_KEEP and not os.path.exists(
                        os.path.join(RETURN_DIR, os.path.basename(p).split(".")[0] + ".json")):
                    os.remove(p)
            except OSError:
                pass

    def step_return(self, path, rec, par, snap=None):
        """One step of one session's way back. The record lives until a Claude process holds the session again
        (or the transcript is gone): Not Now, a closed GLM or Codex window and GLM or Codex left in its window no
        longer drop it; the card then offers Back to Claude, and a resume of any kind brings it back."""
        sid, now, console = rec["session"], time.time(), rec["console"]
        via = rec.get("via") or "glm"
        answer_file = path[:-len(".json")] + ".answer"
        s = self.find(sid)
        transcript = rec.get("transcript") or (s or {}).get("path")
        fb = fallback()

        def done():
            """The session is back on Claude (or gone): the record goes, and a question still open with it."""
            self.end_asker(rec)
            for p in (path, answer_file, path[:-len(".json")] + ".watched"):
                try:
                    os.remove(p)
                except OSError:
                    pass
            self.idle_since.pop(sid, None)

        if transcript and not os.path.exists(transcript):
            return done()  # the conversation itself is gone (deleted)
        procs_ = session_procs(sid)
        console_up = console_alive(rec)
        if rec.get("claude_cmd"):
            # Continue or Back to Claude was taken and Claude started: the GLM or Codex window closes only once
            # Claude holds the session, so it is never without a window, and it is idle, so two never write it at once
            if [p for p in procs_ if runs_under(p["pid"], rec["claude_cmd"], par)]:
                if console_up:
                    end_tree(console, par)
                if via == "codex" and fb and fb.pending(rec):
                    # Codex wrote a turn after the carry, before its window closed: the --carry hook brings it in
                    # at the next prompt (the Codex window is closed now), so the record stays for it
                    for k in ("claude_cmd", "switch_at", "go", "carry"):
                        rec.pop(k, None)
                    save_record(path, rec)
                    return
                return done()
            if now - rec.get("switch_at", now) > START_WAIT or not alive(rec["claude_cmd"]):
                # Claude did not start: the record stays, GLM or Codex as it is; Codex's turns were not carried
                for k in ("claude_cmd", "switch_at", "go"):
                    rec.pop(k, None)
                if via == "codex" and fb and rec.get("carry"):
                    fb.give_back(rec, rec.pop("carry"))
                save_record(path, rec)
            return
        if via == "codex":
            # Codex holds no Claude session: its own processes under the console are the sign it still runs
            snap = snap or procs()
            agent = [p for p, (pp, exe) in snap.items()
                     if console_up and p != console and exe.lower() in CODEX_EXES and runs_under(p, console, par)]
            glm = []
        else:
            agent = glm = [p for p in procs_ if console_up and runs_under(p["pid"], console, par)]
        orig = next((p for p in procs_ if p["pid"] == rec.get("orig_pid") and p not in glm), None)
        back = [p for p in procs_ if p not in glm and p is not orig]
        changed = False
        if agent and not rec.get("agent_seen") and via != "api":  # an API run is one `claude -p`, not a window to watch
            rec["agent_seen"], changed = True, True
        if orig and orig["status"] == "idle" and not rec.get("orig_idle"):
            rec["orig_idle"], changed = True, True  # the old window's turn has ended (the hook ran inside it)
        if orig and rec.get("orig_idle") and orig["status"] in ("busy", "waiting") and not rec.get("orig_used"):
            rec["orig_used"], changed = True, True  # typed into since: that window is the user's again, never closed
        # GLM or Codex still runs in its window (or is still starting there): a card click raises that window
        is_open = bool(console_up and (agent or not rec.get("agent_seen")))
        if rec.get("_open") != is_open:
            rec["_open"], changed = is_open, True
        if via == "api":
            # the API credit's run ends after its reply and its console stays up, closed or not: the record waits for
            # the reset as a window left open, and the question comes then, once no run is under way
            is_open = True
        # GLM or Codex runs in its window and the hook in the old Claude window has ended: that window closes, so it
        # can neither be typed into nor go on by itself at the reset beside them; never while it still runs work
        if fb and orig and orig["status"] == "idle" and is_open and rec.get("agent_seen") \
                and fb.watched(rec) and not rec.get("old_closed") and not rec.get("orig_used"):
            before = rec.get("old_work")
            if self.close_old(rec, orig, par, fb, transcript):
                changed, orig = True, None
            elif rec.get("old_work") != before:
                changed = True
        if back or (orig and (rec.get("orig_used") or rec.get("orig_idle") and orig["status"] in ("busy", "waiting"))):
            # a Claude window holds the session again (resumed by hand, or the old window typed into). GLM wrote
            # into the transcript itself; Codex's turns come in through the --carry hook on that window's start or
            # on a prompt typed once the Codex window has closed, so the record waits until Codex is closed and
            # nothing it did is left uncarried
            if via != "codex":
                return done()
            if self.asker_alive(rec):
                self.end_asker(rec)
                rec.pop("asker", None)
                changed = True
            if not is_open and fb and not fb.pending(rec):
                return done()
            if changed:
                save_record(path, rec)
            return
        asking = self.asker_alive(rec)
        if not is_open:
            if asking:
                self.end_asker(rec)  # its window closed under the question: nothing is left to ask about
                rec.pop("asker", None)
                changed = True
            if rec.pop("go", None):
                changed = True  # a Back to Claude waiting for it to be idle: the card's click resumes it now
            if fb and rec.get("agent_seen") and not rec.get("auto_back") and (fb.watched(rec) or not orig):
                # the GLM or Codex window was closed (or it ended there): the session comes back to Claude by itself,
                # reset or not; from Codex with everything it did, GLM wrote into the transcript itself. The old
                # window first; while it still runs work this waits, pass after pass (a prompt typed there makes it
                # the session's Claude window: Codex's turns then come in through the --carry hook)
                if orig and orig["status"] == "idle" and not rec.get("old_closed") and \
                        self.close_old(rec, orig, par, fb, transcript):
                    orig = None
                if not orig and (not s or folder_exists(s)):
                    rec["auto_back"], changed = now, True
                    if via == "codex" and now < rec["resets_at"]:
                        fb.set_quiet(sid, rec["resets_at"])  # its first prompt meets the limit: no way-out window
                    title = short(s["title"], 60) if s else rec.get("folder") or sid
                    try:
                        self.launch_back(rec, title, fb, transcript)
                    finally:
                        save_record(path, rec)
                    return
            if changed:
                save_record(path, rec)
            return
        answer = None
        try:
            with open(answer_file, encoding="utf-8") as f:
                answer = f.read().strip()
            os.remove(answer_file)
        except OSError:
            if rec.get("asker") and not asking:
                answer = "later"  # the window went without an answer
        if answer:
            rec.pop("asker", None)
            asking, changed = False, True
            if answer == "continue":
                rec["go"] = True
            elif rec.get("asked", 0) >= 2:
                rec["no_more"] = True  # Not Now twice: no more questions; the card keeps Back to Claude
            else:
                rec["next_ask"] = now + ASK_AGAIN
        if changed:
            save_record(path, rec)
        if asking:
            return
        if not rec.get("go") and (rec.get("no_more") or now < rec["resets_at"] or now < rec.get("next_ask", 0)):
            return
        # never cut GLM or Codex off mid-turn: only when it is idle, and has been for a moment. GLM: every GLM
        # process of the session says idle. Codex: the last turn in its thread file has ended and the file has
        # not been written for IDLE_FOR (a Codex just started has written its settings but no turn yet).
        if not self.agent_idle(rec, glm, agent, fb):
            self.idle_since.pop(sid, None)
            return
        if now - self.idle_since.setdefault(sid, now) < IDLE_FOR:
            return
        title = short(s["title"], 60) if s else rec.get("folder") or sid
        if rec.get("go"):
            if fb is None:
                return
            self.launch_back(rec, title, fb, transcript)
        else:
            script = next((f for f in FALLBACK if os.path.exists(f)), None)
            if not script:
                return
            name = VIA.get(via, "GLM")
            later = ("Not Now stays on %s and asks once more in %d minutes." % (name, ASK_AGAIN // 60)
                     if rec.get("asked", 0) == 0 else
                     "Not Now stays on %s and does not ask again; Back to Claude in its card's menu in "
                     "Field Agents brings it back." % name)
            p = subprocess.Popen([sys.executable, script, "--ask-return", answer_file, rec.get("folder") or "",
                                  title, later, name], creationflags=CREATE_NO_WINDOW, env=clean_env())
            rec["asker"], rec["asker_born"], rec["asked"] = p.pid, born(p.pid), rec.get("asked", 0) + 1
        self.idle_since.pop(sid, None)
        save_record(path, rec)

    def agent_idle(self, rec, glm, agent, fb):
        """GLM or Codex has no turn under way in its window (see step_return)."""
        if (rec.get("via") or "glm") == "codex":
            try:
                quiet = time.time() - os.path.getmtime(rec["codex_file"]) >= IDLE_FOR
            except (OSError, KeyError, TypeError):
                quiet = False
            return bool(agent) and quiet and fb is not None and fb.codex_idle(rec)
        if (rec.get("via") or "glm") == "api":
            return not glm  # an API run is under way while its claude process is under the console; none is idle
        return bool(glm) and all(p["status"] == "idle" for p in glm)

    def launch_back(self, rec, title, fb, transcript):
        """Resume the session with Claude in a new window: on its last Claude model (else default), and from Codex
        with the record of what happened there as the first prompt, unless the --carry hook has taken it already."""
        model = fb.claude_model(transcript)
        prompt = span = None
        if rec.get("via") == "codex":
            span = fb.take_carry(rec, "panel")  # every Codex turn not carried yet; None: nothing new
            if span:
                try:
                    prompt, rec["record_file"] = fb.codex_back_prompt(rec, span=span)
                except Exception:
                    fb.give_back(rec, span)
                    raise
        try:
            p = resume_claude(rec, title, model, prompt)
        except Exception:
            if span:
                fb.give_back(rec, span)
            raise
        rec["claude_cmd"], rec["switch_at"] = p.pid, time.time()
        if span:
            rec["carry"] = span
        return p

    def close_old(self, rec, orig, par, fb, transcript):
        """Close the old Claude window of a session moved to GLM or Codex: its console's whole tree, the console's first
        process last with exit code 0 (end_tree()), never WM_CLOSE. Not while it still runs work (fb.busy_work());
        that is kept in the record (old_work) and the window is looked at again on the next pass. True when it
        was closed."""
        work = fb.busy_work(rec["session"], orig["pid"], transcript)
        if work:
            rec["old_work"] = work
            return False
        root = console_root(orig["pid"], par)
        if runs_under(os.getpid(), root, par) or (rec.get("console") and runs_under(rec["console"], root, par)):
            root = orig["pid"]  # never the panel's own or the Codex window's ancestors
        end_tree(root, par)
        rec["old_closed"] = time.time()
        rec.pop("old_work", None)
        return True

    def asker_alive(self, rec):
        return bool(rec.get("asker") and alive(rec["asker"]) and born(rec["asker"]) == rec.get("asker_born"))

    def end_asker(self, rec):
        if self.asker_alive(rec):
            h = kernel32.OpenProcess(0x0001, False, int(rec["asker"]))
            if h:
                kernel32.TerminateProcess(h, 0)
                kernel32.CloseHandle(h)

    def back(self, sid):
        """Back to Claude from the card's menu. While GLM or Codex still runs in its window it goes the way the
        automatic way back goes (waits until GLM or Codex is idle, then resumes and closes that window), without
        waiting for the limit's reset: the user asked for it. With that window closed it resumes at once."""
        path = os.path.join(RETURN_DIR, sid + ".json")
        s = self.find(sid)
        title = short(s["title"], 60) if s else sid
        with self.ret_lock:
            if not read_record(path):
                return ok("It is already back on Claude.")
            snap = procs()
            par = {p: v[0] for p, v in snap.items()}
            try:
                self.step_return(path, read_record(path), par, snap)  # up to date first: it may be back already
            except Exception:
                pass
            rec = read_record(path)
            if not rec:
                return ok("It is back on Claude.")
            if rec.get("claude_cmd"):
                return ok("Going back to Claude…")
            fb = fallback()
            if fb is None:
                return err("glm-fallback.py is missing; reinstall claude-plus-fa.")
            name = VIA.get(rec.get("via"), "GLM")
            if rec.get("_open"):
                self.end_asker(rec)
                rec.pop("asker", None)
                rec["go"] = True
                save_record(path, rec)
                console = rec["console"]
                glm = [p for p in session_procs(sid) if runs_under(p["pid"], console, par)]
                agent = glm if rec.get("via") != "codex" else [
                    p for p, (pp, exe) in snap.items() if p != console and exe.lower() in CODEX_EXES
                    and runs_under(p, console, par)]
                if not self.agent_idle(rec, glm, agent, fb):
                    return ok("%s is in the middle of a turn; it goes back to Claude as soon as that turn ends." % name)
                return ok("Going back to Claude…")
            if s and not folder_exists(s):
                return away_err(away_of(s), s["cwd"]) or err("Its folder was deleted.")
            try:
                p = self.launch_back(rec, title, fb, rec.get("transcript") or (s or {}).get("path"))
            except Exception as e:
                return err("Could not start Claude (%s)." % e)
            save_record(path, rec)
            self.watch_shown(p, sid)
        return opening("Opening " + short(title, end="…") + " with Claude.", "Opening with Claude…")

    def return_window(self, sid):
        """The GLM or Codex window a card click raises while it still runs the session, else None."""
        r = self.returns.get(sid)
        if not r or not r.get("open"):
            return None
        rec = read_record(os.path.join(RETURN_DIR, sid + ".json"))
        return (rec and console_alive(rec) and window_of(rec["console"])) or None

    def watch_update(self):
        """Every scan: a failed Claude Code update not handled yet starts repair_update() on a thread of its own;
        one it could not repair keeps its message in the bottom line, with Try Again (retry_repair()), until Claude
        Code records a newer attempt."""
        if self.repairing:
            return
        rec = self.failed_update()
        if not rec:
            self.update_note, self.update_retry = None, False
            return
        try:
            with open(UPDATE_SEEN, encoding="utf-8") as f:
                seen = json.load(f)
        except Exception:
            seen = {}
        if seen.get("timestamp") == rec.get("timestamp"):
            # words saved before Try Again existed named the script first: it is the last resort now
            self.update_note = None if seen.get("ok") else (seen.get("message") or "").replace(
                "Reinstall it in PowerShell: " + REINSTALL, LAST_RESORT) or None
            self.update_retry = bool(self.update_note)
            return
        self.start_repair(rec, "Claude Code's last update failed; repairing it in the background.", False)

    def failed_update(self):
        """Claude Code's update record when it says the last attempt failed, else None."""
        try:
            with open(UPDATE_RESULT, encoding="utf-8") as f:
                rec = json.load(f)
        except Exception:
            return None
        return rec if isinstance(rec, dict) and rec.get("outcome") == "failed" else None

    def retry_repair(self):
        """Try Again in the bottom note: the same repair once more, on a thread, hidden; never a second one at once.
        {"busy": True} once it runs, else the reason it did not start."""
        if self.repairing:
            return {"busy": True}
        rec = self.failed_update()
        if not rec:  # Claude Code recorded a newer attempt that did not fail: nothing left to repair
            self.update_note, self.update_retry = None, False
            self.last_scan = 0
            return {"t": "Claude Code's update no longer shows as failed.", "err": False}
        self.start_repair(rec, "Repairing Claude Code's failed update in the background. Don't worry, your sessions "
                               "keep running.", True)
        return {"busy": True}

    def start_repair(self, rec, note, asked):
        self.repairing, self.repair_asked, self.update_retry, self.update_note = True, asked, False, note
        self.last_scan = 0  # the next pass pushes the bottom line at once

        def work():
            try:
                good, msg = repair_update(rec)
            except Exception as e:
                works = None
                try:
                    works = version_of(CLI)
                except Exception:
                    pass
                good, msg = False, "Could not repair Claude Code's failed update: %s.%s %s" % (
                    plain_error(e), " Don't worry, Claude Code %s still works." % works if works else "", LAST_RESORT)
            try:
                os.makedirs(STATE_DIR, exist_ok=True)
                save_unlocked(UPDATE_SEEN, {"timestamp": rec.get("timestamp"), "ok": good, "message": msg,
                                            "at": time.time()})
            except OSError:
                pass  # the note below still says how it went; the next scan offers the repair again
            if good and asked:
                self.repaired = {"t": msg, "at": time.time()}
            self.update_note, self.update_retry = (None, False) if good else (msg, True)
            self.repairing, self.repair_asked = False, False
            self.last_scan = 0
        threading.Thread(target=work, daemon=True).start()

    def repair_view(self, now):
        """The bottom note's Try Again and how the last one ended, or None: {"button": "ready" (a repair that
        failed), "busy" (the one Try Again started runs) or None, "done": that run's success line for 20 s, "n": its
        id, so the page says it once}."""
        if self.error:
            return None
        button = ("busy" if self.repair_asked else None) if self.repairing else (
            "ready" if self.update_retry and self.update_note else None)
        done = self.repaired if self.repaired and now - self.repaired["at"] < 20 else None
        if not button and not done:
            return None
        return {"button": button, "done": done and done["t"], "n": done and done["at"]}

    # ----- Claude Code's own sign-in (agent-panel-claude-login.py): the line, Sign In, the cards' reason -----
    def login_file(self):
        """(when the claude.ai sign-in ends or None, the credentials file's time or None, another way of signing in),
        looked at by the files' times and sizes, read again only when one changed (state() runs every push)."""
        mod = login_mod()
        if not mod:
            return None, None, True
        keys = []
        for f in (mod.CRED, mod.SETTINGS):
            try:
                st = os.stat(f)
                keys.append((st.st_mtime, st.st_size))
            except OSError:
                keys.append(None)
        if keys != self.login_keys:
            end, mtime = mod.login_end()
            self.login_keys, self.login_seen = keys, (end, mtime, mod.other_way())
        return self.login_seen

    def login_runner(self):
        """Sign In's runner (one per panel): Claude Code's own `claude auth login`, hidden, in a clean environment."""
        mod = login_mod()
        if mod and not self.login_run:
            argv = [CLI] if os.path.exists(CLI) else [shutil.which("claude") or "claude"]
            self.login_run = mod.Login(argv, env=clean_env, log=lambda t: append_log(PANEL_LOG, t))
        return self.login_run

    def signin_view(self, now, end, mtime, other):
        """The line in the panel (agent-panel-claude-login.py view()), or None. The newest turn of a session on this
        PC's Claude Code that stopped on an ended sign-in counts; one in a WSL distro (its own sign-in) or moved to
        GLM or Codex does not."""
        mod = login_mod()
        if not mod:
            return None
        stops = [s["signin"] for s in self.sessions
                 if s.get("signin") and not s.get("distro") and s["id"] not in self.returns]
        return mod.view(now, end, max(stops) if stops else None, mtime, self.login_run, other)

    def card_signin(self, s, now, end, mtime, other):
        """{"wsl": distro or None} when this session's card says its turn stopped on an ended sign-in, else None:
        not once Claude Code signed in again after it (on this PC; a WSL distro's own sign-in is not read)."""
        at = s.get("signin")
        mod = login_mod()
        if not at or not mod or (other and not s.get("distro")):
            return None
        if not s.get("distro") and mod.resolved(at, end, mtime, now):
            return None
        return {"wsl": s.get("distro")}

    def signin_start(self):
        """Sign In: Claude Code's own sign-in, with no window; the browser opens and the person approves there."""
        run = self.login_runner()
        if not run:
            return {"t": "Sign In is not available: a file of Field Agents is missing. Reinstall claude-plus.", "err": True}
        run.start()
        self.last_scan = 0
        return {"state": run.state}

    def signin_cancel(self):
        run = self.login_run
        if run:
            run.cancel()
        return {"state": run.state if run else "idle"}

    # ----- claude-plus-fa's own update: the check, the line, Update (agent-panel-update.py) -----
    def failed_before(self):
        """At start: the last update failed and this copy is the version it went back to (its progress.json says
        so, not yet dismissed): {version, error, from} for the line; else None."""
        mod = self.upd_mod
        if not mod or not self.version:
            return None
        p = mod.load_json(os.path.join(UPD_DIR, "progress.json"))
        if p.get("phase") != "failed" or p.get("seen") or mod.plain(p.get("from")) != self.version:
            return None
        return {"version": mod.plain(p.get("version")), "error": p.get("error") or "it did not finish",
                "from": self.version}

    def watch_releases(self):
        """Its own thread: asks GitHub for the latest release when check_due() says so (at start unless asked within
        the hour, then once an hour; a failed ask counts), and keeps the answer in updates.json. Failures are logged
        only. Also sweeps an earlier update's leftovers once."""
        mod, first = self.upd_mod, True
        guard = LoopGuard("releases", UPD_LOOK)
        if mod:
            with guard:
                mod.sweep(UPD_DIR)
        while mod and self.version:
            with guard:
                if updates_on():
                    if mod.check_due(time.time(), mod.load_json(UPD_STATE).get("checked"), not first):
                        if not self.ask_github() and (self.upd_check or {}).get("phase") == "checkfail":
                            self.upd_check = None  # an answer came since Check for Updates failed: the About line says it
                        self.push()
                first = False
                time.sleep(UPD_LOOK)

    def check_gate(self, now):
        """The sign-up gate while the panel runs: without a valid attestation (expired, deleted, edited) the form
        takes the cards' place and the Reply window goes; with one again, both come back. A day-old attestation is
        renewed on a thread of its own, tried again after RENEW_EVERY when the server cannot be reached. The switch
        turned off opens the gate. While the account waits for its e-mail, /status is asked on a thread of its own
        (poll_due()) and the screen follows what it says, the link's expiry included."""
        mod = signup_py()
        try:
            due = bool(mod) and mod.screen_due()
            if mod and now - self.renew_tried >= RENEW_EVERY and mod.renew_due():
                self.renew_tried = now
                threading.Thread(target=self.renew_signup, args=(mod,), daemon=True).start()
            if due and not self.polling and mod.poll_due(self.polled, now):
                self.polled, self.polling = now, True
                threading.Thread(target=self.poll_signup, args=(mod,), daemon=True).start()
            w = mod.wait_state(now) if due else None
        except Exception as e:
            append_log(PANEL_LOG, "sign-up check failed: %s" % type(e).__name__)
            return
        if w != self.wait_seen:
            self.wait_seen = w
            if w and self.gated:
                try:
                    self.window.evaluate_js("signupView.update(%s)" % json.dumps(mod.view()))
                except Exception:
                    pass
        if due == self.gated:
            return
        self.gated = due
        try:
            self.window.evaluate_js("signupView.show(%s, false, true)" % json.dumps(mod.view()) if due
                                    else "signupView.close()")
        except Exception:
            pass
        self.update_strip()

    def poll_signup(self, mod):
        """One /status ask. Verified: the gate is looked at again at once. Gone: the form is back, saying so."""
        try:
            r = mod.check_status()
            if r == "gone":
                self.window.evaluate_js("signupView.gone(%s)" % json.dumps(mod.view()))
            if r in ("verified", "gone"):
                upd_log("sign-up:", r)  # never an address or a token
                self.gate_looked = 0.0
        except Exception as e:
            upd_log("sign-up status failed:", type(e).__name__)
        finally:
            self.polling = False

    def renew_signup(self, mod):
        try:
            upd_log("sign-up renewal:", mod.renew())  # never an id or a token
        except Exception as e:
            upd_log("sign-up renewal failed:", type(e).__name__)

    def ask_github(self):
        """One ask for the latest release, the hourly check's or Check for Updates', one at a time: the answer and the
        time into updates.json (read again after the ask, so a Later pressed meanwhile stays). None, or what failed
        in words (check_failure()); every ask and failure one line in updates.log."""
        mod = self.upd_mod
        with self.ask_lock:
            failed, now = None, time.time()
            try:
                rel = mod.fetch_latest()
                upd_log("checked GitHub: latest release %s, this is v%s" % ("v" + rel["version"] if rel else "none",
                                                                            self.version))
            except Exception as e:
                upd_log("check failed:", repr(e)[:300])
                failed = mod.check_failure(e)
            st = mod.load_json(UPD_STATE)
            if not failed:
                st["latest"] = rel
            st["checked"] = now
            try:
                mod.save_json(UPD_STATE, st)
            except OSError as e:
                upd_log("could not save updates.json:", repr(e))
        return failed

    def check_now(self):
        """Check for Updates, in the About section: asks GitHub now, past CHECK_MIN. That limit keeps a panel
        restarted often from asking at every start; a press is the person asking, one ask at a time, each a real
        round trip, far under GitHub's 60 unauthenticated asks an hour (a refusal is said in place). The ask counts
        as the hour's check. The About line says "Checking for updates…" (CHECKING_SHOWN at least), then the
        answer: a newer release, up to date, or what failed."""
        mod = self.upd_mod
        if not mod or not self.version or not updates_on() or self.upd_job \
                or (self.upd_check or {}).get("phase") == "checking":
            return
        self.upd_check = {"phase": "checking"}
        self.push()

        def work():
            t0 = time.time()
            failed = self.ask_github()
            time.sleep(max(0.0, mod.CHECKING_SHOWN - (time.time() - t0)))
            self.upd_check = {"phase": "checkfail", "error": failed} if failed else None
            self.push()
        threading.Thread(target=work, daemon=True).start()

    # ----- Claude Code's own size limits: the watch, the line (agent-panel-limits.py) -----
    def watch_limits(self):
        """Its own thread: every LIMITS_LOOK (or at once when the switch is turned on) asks due() whether a check is
        due (first, weekly, a day after a failed read, or Claude Code changed) and runs it: three pages fetched and
        the installed Claude Code read as bytes, about 5 s. The values and the notice go to limits.json; a change is
        pushed to the page. Failures are logged only."""
        mod = self.lim_mod
        guard = LoopGuard("limits", LIMITS_LOOK)
        while mod:
            with guard:
                limits_wake.clear()
                if limits_on():
                    try:
                        st, now = mod.load(), time.time()
                        path = mod.cc_file()
                        why = mod.due(st, mod.cc_sig(path) if path else None, now)
                        if why:
                            limits_log("check (%s)" % why)
                            new = mod.check(st, now, cc_path=path or "", log=limits_log)
                            with self.lim_lock:
                                # dismissed while it ran: only what this check found new is shown
                                if "notice" in st and "notice" not in mod.load() and new.get("notice"):
                                    fresh = {k: c for k, c in new["notice"]["changes"].items() if c.get("at") == now}
                                    if fresh:
                                        new["notice"]["changes"] = fresh
                                    else:
                                        new.pop("notice")
                                mod.save(new)
                            limits_log("checked; failed: %s; notice: %s" % (", ".join(new.get("failed") or []) or "none",
                                                                            ", ".join(sorted((new.get("notice") or {}).get("changes") or {})) or "none"))
                            doc = limits_doc()
                            if doc and not new.get("notice") and not new.get("failed"):
                                # nothing new and nothing waiting: only the doc's Last checked line, silently
                                done = mod.doc_touch(doc, time.strftime("%Y-%m-%d", time.localtime(now)),
                                                     (new.get("cc") or {}).get("version"))
                                if done:
                                    limits_log(done)
                            self.push()
                    except Exception as e:
                        limits_log("check failed:", repr(e)[:300])
                limits_wake.wait(LIMITS_LOOK)

    def sizes_view(self):
        """The size limits line's state (agent-panel.html drawSizes()), or None: no notice, or the watch off."""
        mod = self.lim_mod
        if not mod or not limits_on():
            return None
        try:
            st = mod.load()
            return mod.doc_view(mod.notice_view(st), st, limits_doc())
        except Exception:
            return None

    # ----- Report a Bug (agent-panel-report.py; the form is agent-report.html) -----
    def report_act(self, where, kind, what):
        """One action from a page (agent-acts.js) into the ring of the last ones; nothing is written anywhere."""
        if self.acts:
            try:
                self.acts.add(where, kind, what)
            except Exception:
                pass

    def report_names(self):
        """What scrub() masks besides paths and keys: every listed session's title and name and its folder's name."""
        out = set()
        for s in list(self.sessions or []) + list((self.fresh or {}).values()):
            for v in (s.get("title"), s.get("name"), s.get("new_name"), os.path.basename((s.get("cwd") or "").rstrip("\\/"))):
                if isinstance(v, str) and v.strip():
                    out.add(v.strip())
        return out

    def report_scale(self):
        """"125 % display, 100 % text, docked on the right": the panel's display scale, Windows' Text size (PAGE_EXTRA)
        and the dock."""
        try:
            dpi = user32.GetDpiForWindow(self.hwnd) if self.hwnd else 96
        except Exception:
            dpi = 96
        return "%d %% display, %d %% text, docked %s" % (round((dpi or 96) / 96.0 * 100), round(PAGE_EXTRA * 100),
                                                        "at the top" if self.opts.get("dock") == "top" else "on the right")

    def report_open(self):
        """Report a Bug pressed: a picture of each claude-plus window open now (the panel, the Reply window, the
        screenshot strip), each masked by what its page reports (agent-acts.js __cpMask()); the version, the PC, the
        log's tail and the last actions, masked. Kept until sent or closed; returns what the form shows."""
        mod = self.report_mod
        if not mod:
            return {"err": True, "t": "Report a Bug is missing from this copy. Install claude-plus-fa again."}
        with self.report_lock:
            names, shots = self.report_names(), []
            for key, win, title in (("panel", self.window, TITLE), ("reply", self.reply, REPLY_TITLE),
                                    ("strip", self.strip, SHOTS_TITLE)):
                hwnd = own_window(title)  # visible ones only: a window not open now is not in the report
                if not win or not hwnd:
                    continue
                try:
                    info = json.loads(win.evaluate_js("window.__cpMask ? JSON.stringify(window.__cpMask()) : 'null'") or "null")
                except Exception:
                    info = None  # its page said nothing: the whole picture is covered
                try:
                    img = mod.capture(hwnd)
                    if img is not None:
                        shots.append((key, img, info, mod.client_box(hwnd)))
                except Exception as e:
                    append_log(PANEL_LOG, "report picture of %s failed: %s" % (key, type(e).__name__))
            try:
                self.report = mod.Report(self.version or "?", mod.windows_version() + "; " + mod.runtime(),
                                         self.report_scale(), mod.log_tail(PANEL_LOG, names),
                                         self.acts.lines(names) if self.acts else [], shots)
            except Exception as e:
                append_log(PANEL_LOG, "report could not be prepared: %s" % type(e).__name__)
                return {"err": True, "t": "The report could not be prepared. Try again."}
            return self.report.view()

    def report_image(self, key, show):
        r = self.report
        i = r and r.image(key)
        if not i:
            return None
        i["show"] = show
        return {"src": r.data_url(i)}

    def report_keep(self, key, on):
        r = self.report
        i = r and r.image(key)
        if i:
            i["on"] = on
        return bool(i)

    # ----- the bug inbox (agent-panel-bugs.py; the maintainer's PC only) -----
    def watch_bugs(self):
        """At the start (a minute in) and every PULL_EVERY: new reports fetched, a fix session for each the day allows."""
        mod = self.bugs_mod
        time.sleep(60)
        guard = LoopGuard("bugs", mod.PULL_EVERY)
        while True:
            with guard:
                if mod.enabled():
                    mod.cycle(log=lambda m: append_log(PANEL_LOG, m))
                    self.push()
                time.sleep(mod.PULL_EVERY)

    def bugs_view(self):
        """The bug inbox's lines (agent-report.html drawBugs()), or None."""
        mod = self.bugs_mod
        if not mod:
            return None
        try:
            return mod.view() or None
        except Exception:
            return None

    def bugs_open(self, rid):
        mod = self.bugs_mod
        path = mod and mod.summary_path(rid)
        if not path:
            return err("Its summary is not written yet.")
        try:
            os.startfile(path)
            return ok("Opened the summary of bug report %d." % int(rid))
        except OSError:
            return err("Could not open its summary.")

    def bugs_dismiss(self, rid):
        if self.bugs_mod:
            self.bugs_mod.dismiss(rid)
        self.push()

    def report_send(self, text, email):
        r, mod = self.report, self.report_mod
        if not r or not mod:
            return {"err": "gone", "t": "This report is no longer prepared. Press Back, then Report a Bug again."}
        out = mod.send(r, text, email)
        if out.get("ok"):
            append_log(PANEL_LOG, "report sent: %s" % out.get("id"))
            self.report = None
            return out
        if out.get("err") != "invalid" or "fields" not in out:
            out["t"] = mod.ERRORS.get(out.get("err"), mod.ERRORS["server"])
        return out

    def sizes_dismiss(self):
        """Dismiss: the line goes; the values found stay, and the budget keeps following them."""
        mod = self.lim_mod
        if not mod:
            return
        with self.lim_lock:
            try:
                mod.save(mod.dismiss(mod.load()))
                limits_log("notice dismissed")
            except OSError as e:
                limits_log("could not save limits.json:", repr(e))
        self.push()

    def sizes_doc_plan(self):
        """Update <doc>: the rows Write would change ({"name", "rows": [{label, unit, old, new}]}), or err() with why
        nothing may be written (no table, a row missing or twice, already up to date)."""
        mod, doc = self.lim_mod, limits_doc()
        if not mod or not doc:
            return err("No limits doc is set.")
        with self.lim_lock:
            plan = mod.doc_plan(doc, ((mod.load().get("notice") or {}).get("changes") or {}))
        if plan["why"]:
            return err(plan["why"])
        return dict(ok(""), name=plan["name"], checked=plan["checked"],
                  rows=[{k: r[k] for k in ("label", "unit", "old", "new")} for r in plan["rows"]])

    def sizes_doc_write(self):
        """Write: the doc's Value cells and its Last checked line rewritten from the file as it is now, the one file
        committed when its repo is clean; ok() or err() with what was written or why not."""
        mod, doc = self.lim_mod, limits_doc()
        if not mod or not doc:
            return err("No limits doc is set.")
        with self.lim_lock:
            st = mod.load()
            got = mod.doc_write(doc, ((st.get("notice") or {}).get("changes") or {}), time.strftime("%Y-%m-%d"),
                                (st.get("cc") or {}).get("version"))
        limits_log(got["t"])
        self.push()
        return ok(got["t"]) if got["ok"] else err(got["t"])

    def sizes_link(self, key):
        """A row's source page in the default browser; None when handed on, else err() for the panel's line."""
        mod = self.lim_mod
        spec = mod and mod.SPECS.get(key)
        if not spec:
            return err("Only a documentation page opens here.")
        url = mod.PAGES[spec[2]]
        try:
            ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # ASFW_ANY: the page was clicked, what opens comes up
            os.startfile(url)
        except OSError:
            return err("Could not open the browser. The page is " + url)
        return None

    def about_view(self):
        """The About line's update state (agent-panel.html drawAbout()), whether or not Later hides the line above
        Status: an update under way or failed (as the line says it), Check for Updates' checking or failure, a newer
        release ("ready"), "uptodate" once GitHub has answered, "unknown" before any answer. None when this copy
        cannot update or "updates" is false (an update under way still shows)."""
        mod = self.upd_mod
        if not mod or not self.version:
            return None
        if self.upd_job:
            return dict(self.upd_job, **{"from": self.version})
        if not updates_on():
            return None
        if self.upd_failed:
            return dict(self.upd_failed, phase="failed")
        if self.upd_check:
            return dict(self.upd_check)
        st = mod.load_json(UPD_STATE)
        rel = st.get("latest") if isinstance(st.get("latest"), dict) else None
        if rel and mod.newer(rel.get("version"), self.version):
            return {"phase": "ready", "version": rel["version"], "notes": rel.get("notes", "")}
        return {"phase": "uptodate" if "latest" in st else "unknown"}

    def update_view(self, now=None):
        """The update line's state for the page (agent-panel.html drawUpd()), or None for no line."""
        mod = self.upd_mod
        if not mod or not self.version:
            return None
        now = time.time() if now is None else now
        st = mod.load_json(UPD_STATE)
        rel = st.get("latest") if isinstance(st.get("latest"), dict) else None
        notes = (rel or {}).get("notes", "")
        if self.upd_job:
            return dict(self.upd_job, **{"from": self.version})
        if self.upd_done and now - self.upd_done[1] < mod.DONE_SHOWN:
            v = self.upd_done[0]
            return {"phase": "done", "version": v, "notes": notes if rel and rel.get("version") == v else ""}
        if self.upd_current and now - self.upd_current[1] < mod.CURRENT_SHOWN:
            return {"phase": "current", "version": self.upd_current[0]}
        if mod.later_on(st, now, (self.upd_failed or rel or {}).get("version")):
            return None  # Later hides the release it was pressed on; a newer one shows at once
        if self.upd_failed:
            return dict(self.upd_failed, phase="failed")
        if rel and updates_on() and mod.offered(rel.get("version"), self.version, st, own_releases()):
            view = {"phase": "ready", "version": rel["version"], "notes": notes}
            if not mod.newer(rel["version"], self.version):
                view["current"] = True  # show_own_releases: this copy already is that version; Update only closes it
            return view
        return None

    def update_later(self):
        """Later: the line hides for LATER while it offers the release it was pressed on (later_version); a newer
        release shows it again at once. A failure's line is dismissed, and its release hidden the same way."""
        mod = self.upd_mod
        if not mod:
            return
        st = mod.load_json(UPD_STATE)
        rel = st.get("latest") if isinstance(st.get("latest"), dict) else {}
        st["later"] = time.time() + mod.LATER
        st["later_version"] = mod.plain((self.upd_failed or rel).get("version"))
        upd_log("later on v%s" % st["later_version"])
        try:
            mod.save_json(UPD_STATE, st)
        except OSError:
            pass
        self.dismiss_failure()
        self.push()

    def dismiss_failure(self):
        if self.upd_failed:
            self.upd_failed = None
            p = self.upd_mod.load_json(os.path.join(UPD_DIR, "progress.json"))
            if p.get("phase") == "failed":
                p["seen"] = True
                try:
                    self.upd_mod.save_json(os.path.join(UPD_DIR, "progress.json"), p)
                except OSError:
                    pass

    def update_now(self):
        """Update (or Try Again): the newer release known from the check, downloaded and installed on a thread of
        its own (update_run()); nothing when one runs already or none is newer. With show_own_releases, Update on a
        release this copy already is (or is past) downloads nothing: the release is marked seen and the line says
        "Already on v<x>." for CURRENT_SHOWN."""
        mod = self.upd_mod
        if not mod or not self.version or self.upd_job:
            return
        st = mod.load_json(UPD_STATE)
        rel = st.get("latest") if isinstance(st.get("latest"), dict) else {}
        version = rel.get("version") or (self.upd_failed or {}).get("version")
        if not mod.newer(version, self.version):
            if rel.get("version") and own_releases() and mod.offered(rel["version"], self.version, st, True):
                st["seen"] = rel["version"]
                try:
                    mod.save_json(UPD_STATE, st)
                except OSError as e:
                    upd_log("could not save updates.json:", repr(e))
                self.upd_current = (rel["version"], time.time())
                upd_log("update to v%s asked; this is v%s already, nothing installed, marked seen" % (
                    rel["version"], self.version))
                self.push()
            return
        self.dismiss_failure()
        self.upd_job = {"phase": "download", "version": version, "notes": rel.get("notes", ""), "got": 0}
        self.upd_started = time.time()
        upd_log("update to v%s asked (this is v%s)" % (version, self.version))
        threading.Thread(target=self.update_run, args=(version,), daemon=True).start()
        self.push()

    def upd_step(self, phase, **more):
        self.upd_job = dict(self.upd_job or {}, phase=phase, **more)
        self.push()

    def update_run(self, version):
        """Update's steps (agent-panel-update.py's top): download, check, wait for a dictation take, save what is
        open, hand over to the updater and follow its progress until this panel is quit by the install. A step that
        fails says so in the line and leaves this version running."""
        mod = self.upd_mod
        zipped, into = os.path.join(UPD_DIR, "v%s.zip" % version), os.path.join(UPD_DIR, "v%s" % version)
        step = "download"
        try:
            last = [0]

            def got(n):
                if n - last[0] >= 128 * 1024:
                    last[0] = n
                    self.upd_step("download", got=n)
            mod.download(version, zipped, got)
            step = "verify"
            self.upd_step("verify")
            # the signature first, on the zip's bytes read once; those same bytes are unpacked, nothing before
            data, signed = mod.read_package(zipped, zipped + ".sig", version, self.version)
            upd_log("v%s: signature good, signed with the %s" % (version, signed["key"]))
            tree = mod.verify(data, version, into)
            del data
            step = "wait"
            while self.dictating():
                if self.upd_job.get("phase") != "wait":
                    upd_log("waiting for a dictation take to finish")
                    self.upd_step("wait")
                time.sleep(0.3)
            step = "save"
            self.upd_step("save")
            self.no_takes(True)
            self.updating = True
            self.save_restore()
            step = "install"
            self.upd_step("install")
            proc = self.launch_updater(tree, version, into, zipped)
        except Exception as e:
            self.updating = False
            self.no_takes(False)
            what = str(e) if isinstance(e, mod.Failed) else "something unexpected went wrong at %s (%r)" % (step, e)
            detail = getattr(e, "detail", None)
            upd_log("update to v%s failed at %s: %s%s" % (version, step, what, " (%s)" % detail if detail else ""))
            if step == "verify":  # a refused download is not kept
                for p in (zipped, zipped + ".sig"):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            self.upd_job, self.upd_failed = None, {"version": version, "error": what, "from": self.version}
            self.push()
            return
        self.follow_updater(proc, version)

    def follow_updater(self, proc, version):
        """Until the install quits this panel: the updater's progress. A failure before that (the copies could not be
        made) is said in the line; this version keeps running."""
        mod, path = self.upd_mod, os.path.join(UPD_DIR, "progress.json")
        while True:
            time.sleep(0.5)
            p = mod.load_json(path)
            if p.get("phase") == "failed" and mod.plain(p.get("version")) == version:
                self.updating = False
                self.no_takes(False)
                upd_log("the updater failed at %s: %s" % (p.get("step"), p.get("error")))
                self.upd_job, self.upd_failed = None, {"version": version, "error": p.get("error") or "it did not finish",
                                                       "from": self.version}
                p["seen"] = True
                try:
                    mod.save_json(path, p)
                except OSError:
                    pass
                self.push()
                return
            if proc.poll() is not None and p.get("phase") not in ("install", "starting", "done", "failed"):
                self.updating = False
                self.no_takes(False)
                self.upd_job, self.upd_failed = None, {"version": version, "from": self.version,
                                                       "error": "the updater ended early (exit code %s)" % proc.returncode}
                upd_log("the updater ended early:", proc.returncode)
                self.push()
                return

    def dictating(self):
        """Whether a dictation take is under way in the reply window (Space held, or its words still coming)."""
        if not self.reply or not self.reply_ready:
            return False
        try:
            return bool(self.reply.evaluate_js("reply.dictating()"))
        except Exception:
            return False

    def no_takes(self, on):
        """While the update restarts the panel, a new hold of Space starts no take (agent-reply.html)."""
        if self.reply and self.reply_ready:
            try:
                self.reply.evaluate_js("reply.updating(%s)" % json.dumps(bool(on)))
            except Exception:
                pass

    def keep_typed(self):
        """As the panel quits (an install, an update, Quit): what was typed in an answer box in the last 300 ms, which
        the page has not handed over yet (agent-reply.html pendingDrafts()), goes into the drafts now."""
        if not (self.drafts and self.reply and self.reply_ready):
            return
        try:
            v = self.reply.evaluate_js("JSON.stringify(reply.pendingDrafts())")
            for a in json.loads(v) if isinstance(v, str) else []:
                self.drafts.put(str(a.get("sid")), str(a.get("key")), str(a.get("passage") or ""),
                                str(a.get("text") or ""), a.get("files"))
        except Exception:
            pass

    def save_restore(self):
        """What the user has open, for the panel the update starts (load_restore()): whether the panel shows, its
        search, the reply window's tab (a tab pressed) and its page (the pin shown, the scroll, every open answer box
        with its text, caret and keyboard), the screenshot open in the preview (the one a press on Update closed too).
        The rest is kept as it always is: the windows' switches, places and sizes, the fold, pins and drafts in
        claude-plus.local.json and the state folder."""
        def page(window, js):
            try:
                v = window.evaluate_js(js)
                return json.loads(v) if isinstance(v, str) else v
            except Exception:
                return None
        view = self.view_at
        if view is None and self.view_closed and self.view_closed[1] >= getattr(self, "upd_started", 0) - CLOSED_BY_PRESS:
            view = self.view_closed[0]
        snap = {"for": "update", "at": time.time(), "from": self.version,
                "to": (self.upd_job or {}).get("version"), "visible": self.visible,
                "panel": page(self.window, "app.snapshot()") if self.page_ready else None,
                "pick": list(self.reply_pick) if self.reply_pick else None,
                "reply": page(self.reply, "reply.snapshot()") if self.reply and self.reply_ready else None,
                "view": view}
        self.upd_mod.save_json(RESTORE_FILE, snap)

    def launch_updater(self, tree, version, into, zipped):
        """The updater: agent-panel-update.py copied into the update's folder and run from there by pythonw, a
        process of its own (it outlives this panel), with the job it is to do."""
        mod = self.upd_mod
        os.makedirs(UPD_DIR, exist_ok=True)
        script = os.path.join(UPD_DIR, "run-update.py")
        shutil.copy2(UPDATE_PY, script)
        here = os.path.dirname(sys.executable)
        python = os.path.join(here, "python.exe")
        pythonw = os.path.join(here, "pythonw.exe")
        job = {"home": HOME, "tree": tree, "version": version, "from": self.version,
               "python": python if os.path.exists(python) else sys.executable, "work": UPD_DIR,
               "mutex": MUTEX, "quit_event": QUIT_NAME, "unpacked": into, "zip": zipped}
        path = os.path.join(UPD_DIR, "job.json")
        mod.save_json(path, job)
        mod.save_json(os.path.join(UPD_DIR, "progress.json"), {"phase": "begin", "version": version,
                                                                 "from": self.version, "at": time.time()})
        upd_log("starting the updater for v%s" % version)
        argv = [pythonw if os.path.exists(pythonw) else sys.executable, script, "run", path]
        # out of this panel's job object when it may leave it, so ending the panel never ends the updater
        for flags in (CREATE_NO_WINDOW | 0x01000000 | 0x00000200, CREATE_NO_WINDOW | 0x00000200):
            try:  # CREATE_BREAKAWAY_FROM_JOB, CREATE_NEW_PROCESS_GROUP
                return subprocess.Popen(argv, creationflags=flags, env=clean_env(), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            except OSError:
                if not flags & 0x01000000:
                    raise

    def after_update(self):
        """The page is up: when an update to this version is being installed, say it runs (the updater then keeps
        it), mark this version seen in updates.json (so show_own_releases does not offer the release just installed
        again) and show "Updated to v<x>."; put back the panel page's part of what the old panel had open."""
        mod = self.upd_mod
        if mod and self.version:
            try:
                if mod.say_started(UPD_DIR, self.version):
                    self.upd_done = (self.version, time.time())
                    upd_log("v%s started after the update" % self.version)
                    st = mod.load_json(UPD_STATE)
                    if not mod.newer(st.get("seen"), self.version):
                        st["seen"] = self.version
                        mod.save_json(UPD_STATE, st)
            except OSError as e:
                upd_log("could not record the start:", repr(e))
        r = self.restoring
        if r and r.get("panel"):
            try:
                self.window.evaluate_js("app.restore(%s)" % json.dumps(r["panel"]))
            except Exception:
                pass
            r["panel"] = None

    def restore_parts(self):
        """Each poll turn while restoring: the reply window's page once it is up, the preview once its picture is in
        the strip; anything still waiting after RESTORE_WAIT is dropped."""
        r = self.restoring
        if not r:
            return
        if r.get("reply") and self.reply and self.reply_ready:
            try:
                self.reply.evaluate_js("reply.restore(%s)" % json.dumps(r["reply"]))
            except Exception:
                pass
            r["reply"] = None
        if r.get("view") is not None and self.view_ready and self.strip_now \
                and any(i["at"] == r["view"] for i in self.strip_items):
            self.view_show(r["view"])
            r["view"] = None
        if (not r.get("reply") and r.get("view") is None and not r.get("panel")) \
                or time.time() - r.get("started", time.time()) > RESTORE_WAIT:
            self.restoring = None
        else:
            r.setdefault("started", time.time())

    # ----- the alert: a session waiting for an answer shows over every window, with a knock -----
    def check_alerts(self):
        """A question not announced before joins the alert, which shows and knocks, once: it is known by what the
        session waits for and since when, kept across restarts. It is forgotten only when the session is read open
        and not asking, so a read that misses a session for a moment knocks nothing again. A session that no longer
        waits leaves the alert, which goes once none is left. A session whose own window is already in front is not
        announced: its question is on screen."""
        waiting = [s for s in self.sessions if s["status"] and s.get("waiting")]
        ids = {s["id"] for s in waiting}
        before_known = dict(self.alerted)
        for s in self.sessions:
            if s["status"] and not s.get("waiting"):
                self.alerted.pop(s["id"], None)  # it asked and no longer does: its next question is announced
                self.alert_away.discard(s["id"])
        if not self.alert_ready:
            return  # nothing counts as announced before the alert can show it (a session waiting at start)
        # one whose window is in front is not marked announced, so it is announced once that window
        # is no longer in front, if it still waits
        item = {s["id"]: [str(s["waiting"]), s.get("since")] for s in waiting}
        fresh = [s for s in waiting if self.alerted.get(s["id"]) != item[s["id"]] and not self.in_front(s)]
        for s in fresh:
            self.alerted.pop(s["id"], None)  # to the end: the newest are the ones kept
            self.alerted[s["id"]] = item[s["id"]]
        if self.alerted != before_known:
            save_alerted(self.alerted)
        before = list(self.alert_ids)
        self.alert_away |= {i for i in self.alert_ids if i not in ids}  # unread for a moment, or closed
        self.alert_ids = [i for i in self.alert_ids if i in ids]
        back = [s["id"] for s in waiting if s["id"] in self.alert_away and self.alerted.get(s["id"]) == item[s["id"]]
                and not self.in_front(s)]
        self.alert_away -= ids
        if self.opts["alerts"]:
            for i in back + [s["id"] for s in fresh]:
                if i not in self.alert_ids:
                    self.alert_ids.append(i)
        if self.alert_ids != before or fresh:
            self.show_alert(knock=bool(fresh) and self.opts["alerts"])

    # ----- the cache warning: a card warns before its open session's prompt cache expires, with a sound -----
    def check_cache(self):
        """One sound per idle stretch of each session, when its mark first shows: cache-soon.wav at stage 1,
        cache-last.wav when stage 2 is the first seen, never again for the same stretch (a prompt starts a new one);
        "cache_second_sound": true in claude-plus.local.json adds cache-last.wav at stage 2. Several sessions
        crossing in the same pass make one sound, the more urgent. The first pass after start only notes where
        each session stands, so a restart (a reinstall) sounds nothing. Off with the setting; silent with the tray's
        Alert Sound off."""
        sound = cache_rings(self.cache_rung if self.cache_rung is not None else {}, self.sessions, time.time(),
                            cache_warning_on(), self.kept, keepalive_on(), set(self.returns),
                            local("cache_second_sound") is True)
        first, self.cache_rung = self.cache_rung is None, sound[1]
        if sound[0] and not first and self.opts["sound"] and os.path.exists(CACHE_SOUNDS[sound[0]]):
            import winsound
            winsound.PlaySound(CACHE_SOUNDS[sound[0]], winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    # ----- the keep-alive: an idle session's prompt cache refreshed before it expires (memory/keepalive.md) -----
    def check_keepalive(self):
        """After every live pass: the first open idle session whose cache has KEEPALIVE_LEAD or less left
        (keepalive_due()) gets a keep-alive on a thread of its own, one at a time. Off unless "keepalive" is true."""
        if self.keep_busy or not keepalive_on():
            return
        now = time.time()
        for s in self.sessions:
            if s.get("signin"):
                continue  # its turn stopped on an ended sign-in: a keep-alive would be refused the same way
            if keepalive_due(s, self.kept.get(s["id"]), now, True, s["id"] in self.returns) and folder_exists(s, True):
                self.keep_busy = True
                threading.Thread(target=self.keep_alive, args=(dict(s),), daemon=True).start()
                return

    def keep_alive(self, s):
        """One keep-alive (keepalive_argv()): its outcome goes into the session's record (KEEPALIVE_FILE) and one
        line into KEEPALIVE_LOG. Every attempt counts toward keepalive_max(); one that did not refresh the cache ends
        this idle stretch's keep-alives, so the card's warning comes back. The fork's id is in KEEPING and in the
        file's "forks" before it starts, so neither this panel nor the Google Drive pause takes it for a session."""
        sid, fork, t0 = s["id"], str(uuid.uuid4()), time.time()
        now = turn_over(s.get("pid"))
        if now is not True:  # never while a turn runs: the live pass's status may be 2 s old
            self.keep_busy = False
            keepalive_log(sid[:8], "keep-alive not sent: the session is %s now" % (now or "gone"))
            return
        old = self.kept.get(sid) or {}
        rec = dict(stretch_rec(s, old) or {"stretch": s["at"], "sent": 0})
        if old.get("missed_pid"):  # misses in a row outlive their stretch: see missed_for_good()
            rec["missed_pid"], rec["missed_by"], rec["misses"] = (old["missed_pid"], old.get("missed_by"),
                                                                  old.get("misses") or 1)
        tokens, code, out, errs, chrome = (s.get("cache") or {}).get("tokens"), None, b"", b"", False
        try:
            st = os.stat(s["path"])
            c = cache_of(s["path"], st.st_size)
            tokens = c.get("tokens") or tokens
            exe = shutil.which("claude") or os.path.expanduser(r"~\.local\bin\claude.exe")
            cwd = s["cwd"].replace("/", "\\") if s["cwd"].startswith("//") else s["cwd"]
            KEEPING.add(fork)
            self.kept = keepalive_save(self.kept, {fork: {"session": sid, "at": t0}})
            chrome = chrome_on(command_line(s.get("pid")))  # the fork's tool list as the session's (keepalive_argv())
            p = subprocess.Popen(keepalive_argv(exe, sid, fork, c.get("model"), chrome), cwd=cwd, env=keepalive_env(),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=CREATE_NO_WINDOW)
            try:
                out, errs = p.communicate(timeout=KEEPALIVE_WAIT)
                code = p.returncode
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                               stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
                p.communicate()
                errs = b"stopped after %d s" % KEEPALIVE_WAIT
            good, why, nums = keepalive_outcome(code, out.decode("utf-8", "replace"), errs.decode("utf-8", "replace"),
                                                tokens)
        except Exception as e:  # noqa: BLE001 - a keep-alive that cannot run must still count, or it is tried again
            good, why, nums = False, "could not run: %r" % e, {}
        secs = time.time() - t0
        rec["sent"], rec["last"] = rec.get("sent", 0) + 1, t0
        if good:
            rec["refreshed"] = t0
            for k in ("missed_pid", "missed_by", "misses"):  # a refresh ends a run of misses
                rec.pop(k, None)
        else:
            rec["failed"] = why
            if why.startswith("missed the cache") and s.get("pid"):
                same = rec.get("missed_pid") == s["pid"] and rec.get("missed_by") == KEEPALIVE_FORK
                rec["missed_pid"], rec["missed_by"] = s["pid"], KEEPALIVE_FORK
                rec["misses"] = (rec.get("misses") or 1) + 1 if same else 1  # KEEPALIVE_MISSES in a row in this
                # process: none again until it restarts (missed_for_good()), or a newer fork command
        self.kept[sid] = rec
        KEEPING.discard(fork)
        self.kept = keepalive_save(self.kept, {})
        self.keep_busy = False
        keepalive_log(sid[:8], "keep-alive %d/%d, context %s%s:" % (rec["sent"], keepalive_max(), k_tokens(tokens or 0),
                                                                   ", Chrome on" if chrome else ""),
                      ("refreshed (read %s, wrote %s, %s, %.1f s)" % (
                          k_tokens(nums["read"]), k_tokens(nums["wrote"]),
                          "refused %s" % ", ".join(nums["refused"]) if nums.get("refused") else
                          "reply %r" % nums["reply"], secs)) if good else
                      ("not refreshed, %s (%.1f s); %s" % (why, secs, "no more for this session until it is restarted"
                                                            if missed_for_good(s, rec) else
                                                            "no more in this idle stretch")))
        self.push()

    def in_front(self, s):
        hwnd = s.get("pid") and window_of(s["pid"])
        if not hwnd or user32.GetForegroundWindow() != hwnd:
            return False
        name = s.get("name")
        return not name or name in window_title(hwnd)  # a terminal showing another tab does not count

    def alert_up(self):
        """The alert page has loaded. Its window is looked up only now: pywebview makes a second window
        on another thread while main() runs, so at main()'s start it may not exist yet."""
        self.alert_hwnd = own_window(ALERT_TITLE, visible=False)
        if self.alert_hwnd:
            ex = user32.GetWindowLongW(self.alert_hwnd, -20)
            # a tool window (no taskbar button) that never takes the keyboard: WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            user32.SetWindowLongW(self.alert_hwnd, -20, (ex | 0x80 | 0x08000000) & ~0x40000)
            self.alert_ready = True

    def show_alert(self, knock=False):
        if not self.alert_hwnd or not self.alert_ready:
            return
        if self.desk_away:  # Show Desktop took every window away: the alert too, back with the panel (show_all())
            if user32.IsWindowVisible(self.alert_hwnd):
                self.alert.hide()
            return
        rows = [s for i in self.alert_ids for s in self.sessions if s["id"] == i]
        if not rows:
            self.alert.hide()
            return
        data = [{"id": s["id"], "title": s["title"], "path": where_of(s)} for s in rows]
        self.alert.evaluate_js("alertCard.update(%s, %s)" % (json.dumps(data), "true" if knock else "false"))
        # the card's height, as agent-alert.html lays it out: frame and top 93, 36 a row, 28 for "and n more"
        n = min(len(rows), ALERT_ROWS)
        h_css = 93 + 36 * n - 4 + (28 if len(rows) > ALERT_ROWS else 0)
        # top centre of the screen the user is working on (the one holding the window in front), sized for its scale
        mon = MonitorFromWindow(user32.GetForegroundWindow(), 2)  # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        GetMonitorInfo(mon, ctypes.byref(mi))
        wa, scale = mi.rcWork, monitor_scale(mon)
        # below the top strip when the panel is docked there, so it covers none of its tabs
        gap = int((24 + (STRIP if self.opts["dock"] == "top" and self.visible else 0)) * scale)
        zoom = fit_zoom(scale, (ALERT_W, h_css), (wa.right - wa.left, wa.bottom - wa.top - gap))
        self.zoom("alert", self.alert, zoom)  # drawn smaller only when the screen is too small for it
        scale *= zoom
        w, h = int(round(ALERT_W * scale)), int(round(h_css * scale))
        x, y = wa.left + (wa.right - wa.left - w) // 2, wa.top + gap
        # rounded as the panel, the strip and the Reply window (HALO_RADIUS, the cards' --r-card, at this scale)
        user32.SetWindowRgn(self.alert_hwnd, round_region(w, h, corner_radius(w, h, scale), (1, 1, 1, 1)), True)
        # HWND_TOPMOST, SWP_NOACTIVATE: over everything, the keyboard stays where it was. Shown by ShowWindow,
        # whose WM_SHOWWINDOW tells WinForms and so WebView2 (which draws nothing in a window shown by SetWindowPos
        # alone); not pywebview's show(), which activates it (Form.Activate) and so takes the keyboard
        put(self.alert_hwnd, -1, x, y, w, h, 0x0010)
        if not user32.IsWindowVisible(self.alert_hwnd):
            user32.ShowWindow(self.alert_hwnd, 4)  # SW_SHOWNOACTIVATE
            user32.SetWindowPos(self.alert_hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        if knock and self.opts["sound"] and os.path.exists(KNOCK):
            import winsound
            winsound.PlaySound(KNOCK, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def alert_go(self, sid):
        """A session clicked in the alert: its window comes forward, and it leaves the alert."""
        s = self.find(sid)
        self.alert_ids = [i for i in self.alert_ids if i != sid]
        self.alert_away.discard(sid)
        self.show_alert()
        if s and s["status"]:
            self.pick_card(sid)  # as a card: the click on the alert is no act in the terminal it raises
            if not focus_session(s, self.other_names(s)) and s.get("pid") and background_session(s["pid"]):
                self.show_in_reply(sid)

    def alert_dismiss(self):
        self.alert_ids = []
        self.alert_away = set()
        if self.alert_hwnd:
            self.alert.hide()

    # ----- the strip: the pinned screenshots and the last three, in the panel's z-order, where the user dragged it -----
    def keeping(self):
        """The screenshot keeper is loaded and switched on ("screenshots" in claude-plus.local.json)."""
        shots = getattr(self, "shots", None)
        return bool(shots and shots.on())

    @staticmethod
    def float_style(hwnd):
        """A tool window (no taskbar button) that never takes the keyboard: WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE."""
        ex = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, (ex | 0x80 | 0x08000000) & ~0x40000)

    def strip_up(self):
        """The strip's page has loaded; its window, made on pywebview's thread, is looked up only now (as alert_up)."""
        self.strip_hwnd = own_window(SHOTS_TITLE, visible=False)
        if self.strip_hwnd:
            self.float_style(self.strip_hwnd)
            hwnd = self.strip_hwnd
            SHAPERS[hwnd] = lambda x, y, w, h: self.shape_window("strip", hwnd, x, y, w, h)
            self.strip_ready = True
            self.strip_seen = -1  # the poll loop draws it on its next turn

    def view_up(self):
        """The preview's page has loaded (as strip_up); the poll loop hands it the strip's pictures next."""
        self.view_hwnd = own_window(VIEW_TITLE, visible=False)
        if self.view_hwnd:
            self.float_style(self.view_hwnd)
            self.view_sent, self.view_ready = {}, True
            self.strip_key = None

    def toggle_strip(self, on=None):
        """The panel's screenshot strip button (on=None: the other way), or the strip's own x (False): the strip
        shown or closed, the choice kept in claude-plus.local.json. The reply window is left as it is."""
        self.strip_on = (not self.strip_on) if on is None else on
        try:
            save_local("shot_strip", self.strip_on)
        except OSError:
            pass
        self.update_strip()
        self.push()

    def toggle_reply(self, on=None):
        """The panel's Reply window button (on=None: the other way), or the reply window's own x (False): it shown
        or closed, kept as "reply_window"; the strip is left as it is. The ":" reply's lists live only while it is
        on (quote_poll(), on the poll loop's next turn), as they show in it."""
        self.reply_on = (not self.reply_on) if on is None else on
        try:
            save_local("reply_window", self.reply_on)
        except OSError:
            pass
        self.update_strip()
        self.push()

    def toggle_pin(self, at):
        """A Pin button: the screenshot pinned (it stays in the strip, the pinned ones before the recent ones), or
        unpinned; kept in claude-plus.local.json and handed to the keeper, which then never trims it off its index."""
        self.save_pins([a for a in self.pins if a != at] if at in self.pins else self.pins + [at])
        self.update_strip()

    def save_pins(self, pins):
        self.pins = pins
        if getattr(self, "shots", None):
            self.shots.keep = set(pins)
        try:
            save_local("shot_pins", pins)
        except OSError:
            pass

    def wake(self, hwnd, topmost):
        """Shown once, off screen, by ShowWindow, and hidden again: WinForms reads WM_SHOWWINDOW and tells WebView2
        it is visible, after which WebView2 draws in it however it is shown. The panel later shows it with
        SetWindowPos, which sends no WM_SHOWWINDOW: a window only ever shown that way stays blank. Not pywebview's
        show(): that activates it (Form.Activate) and took the foreground."""
        if topmost:
            user32.SetWindowPos(hwnd, -1, -32000, -32000, 0, 0, 0x0001 | 0x0010)  # off screen meanwhile
        else:
            user32.SetWindowPos(hwnd, 0, -32000, -32000, 0, 0, 0x0001 | 0x0004 | 0x0010)  # the same, SWP_NOZORDER
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        user32.ShowWindow(hwnd, 0)

    def work_area(self, rect=None):
        """The work area of the screen nearest a rectangle (x, y, w, h), else of the panel's screen."""
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if rect:
            x, y, w, h = rect
            mon = MonitorFromRect(ctypes.byref(wt.RECT(x, y, x + w, y + h)), 2)  # MONITOR_DEFAULTTONEAREST
        else:
            mon = MonitorFromWindow(self.hwnd, 2)
        GetMonitorInfo(mon, ctypes.byref(mi))
        return mi.rcWork

    def strip_anchor(self, home=False):
        """(right, top, work area): the strip's top-right corner in screen pixels. Where the user dropped it, pulled
        back onto the nearest screen when it would leave it (a monitor gone, a smaller resolution); never dragged, or
        snapped back (home=True asks for this place whatever was dropped): at the top of the panel's screen, just left
        of the column when the panel is docked on the right (it covers none of it), just under the bar on the right
        when it is docked on top."""
        s = self.scale()
        gap = int(round(SHOT_GAP * s))
        if self.strip_at and not home:
            right, top = self.strip_at
            wa = self.work_area((right - 1, top, 1, 1))
            return min(max(right, wa.left + 1), wa.right), top, wa
        wa = self.work_area()
        right, top = wa.right, wa.top
        if self.opts["dock"] == "top":
            top += int(round(STRIP * s * self.zooms.get("panel", 1.0)))
        else:
            r = wt.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            right = min(right, r.left)
        return right - gap, top, wa

    def band_home(self):
        """The first places' layout, which neither window's place or size changes: (right, top, work area, zoom,
        room) with the strip's first top-right corner (strip_anchor(home=True)), the zoom both pages are drawn at
        (band_fit(): 1 unless the screen is too narrow for the first layout) and the room in logical px from that
        corner to the screen's left edge, laid out at that zoom."""
        right, top, wa = self.strip_anchor(home=True)
        s = self.scale((right - 1, top, 1, 1))
        zoom, room = band_fit((right - wa.left) / s, SHOT_N, True, low=reply_min_w(self.hist_open))
        return right, top, wa, zoom, room

    def strip_rect(self, n, head=False, anchor=None):
        """Screen pixels (x, y, w, h) of a strip of n screenshots (None with none), how many columns they take, and the
        zoom its page is drawn at. With head (a session is open) self.reply_box = (x, y, w, zoom) in screen pixels, the
        reply window's (reply_box_at()); without, None.
        The strip stands on its own (2026-12-06): it grows left from its top-right corner (anchor, else
        strip_anchor(): where it was dropped, else its first place) and wraps into rows below. Width: the user's
        (shot_strip_size), as many columns as it holds; else its first width (band_layout() in band_home()'s room:
        as many columns as it has screenshots, a full row as wide as the reply window's first width). Height: the
        user's, else its own rows; never the reply window's, whose place and size change nothing here. Wholly in the
        work area of the display it stands on (more rows than fit scroll inside), without rewriting the saved place.
        Sized for the scale of that display."""
        _, _, _, zoom, room = self.band_home()
        right, top, wa = anchor or self.strip_anchor()
        s = self.scale((right - 1, top, 1, 1)) * zoom
        swant = self.strip_want[0]
        cols, rows, sw, _ = band_layout(room, n, not swant, None, swant)
        rect = None
        if n:
            wb = self.work_area((right - 1, top, 1, 1))
            w = min(int(math.ceil(sw * s)), wb.right - wb.left)  # never a pixel short: the page would wrap early
            own = self.strip_want[1] or SHOT_VPAD + rows * (SHOT_H + SHOT_VPAD)  # the user's height, else its rows
            h = min(int(math.ceil(max(SHOT_VPAD + SHOT_H + SHOT_VPAD, own) * s)), wb.bottom - wb.top)
            x = right - w
            rect = (max(wb.left, min(x, wb.right - w)), max(wb.top, min(top, wb.bottom - h)), w, h)
        self.reply_box = self.reply_box_at() if head else None
        return rect, cols, zoom

    def reply_box_at(self):
        """(x, y, w, zoom) in screen pixels: the reply window where it was dropped (reply_at), else at its first place
        (flush with the work area's left edge, level with the strip's first place), at the user's width, else its
        first width (band_layout() in band_home()'s room); the strip's place and size change nothing here. In the
        work area of the display it stands on, its head (head_h, else 40) whole above REPLY_BELOW, so a drop past
        the bottom edge never leaves it under the taskbar."""
        _, top, hwa, zoom, room = self.band_home()
        x, y = self.reply_at or (hwa.left, top)
        wr = self.work_area((x, y, 1, 1))
        s = self.scale((x, y, 1, 1)) * zoom
        rw = self.reply_want[0] or band_layout(room, SHOT_N, True)[3]
        rw = max(rw, reply_min_w(self.hist_open))  # the History list shown in a narrower window widens it
        w = min(int(math.ceil(rw * s)), wr.right - wr.left)
        low = wr.bottom - int(math.ceil((REPLY_BELOW + max(self.head_h or 0, 40)) * s))  # its head shows whole
        return max(wr.left, min(x, wr.right - w)), max(wr.top, min(y, low)), w, zoom

    def shot_seen(self, at):
        """A new screenshot was pointed at or clicked on the strip: it is no longer new (shot_arrivals())."""
        self.shot_fresh["new"].pop(at, None)
        self.update_strip()

    def update_strip(self):
        """Draws the strip again when what it shows or where it sits has changed; hides it when it is closed (its x,
        the panel's button), the keeper is off, no screenshot is left or the panel is hidden. Left
        alone while it is being dragged. The strip is owned by the panel (GWLP_HWNDPARENT), so Windows keeps it
        directly above the panel in z-order: it sinks when another window covers the panel and comes forward with
        it (lift(), a click on the panel, Ctrl+Alt+C), never above a window the panel is under. Never topmost,
        never activated. The reply window, left of it, is handed its head and placed each time (place_reply())."""
        if not self.strip_ready or not self.hwnd or (self.strip_drag and self.strip_drag["thread"].is_alive()):
            return
        if not self.strip_shown:
            user32.SetWindowLongPtrW(self.strip_hwnd, -8, self.hwnd)  # GWLP_HWNDPARENT: the owner, before it shows
            self.wake(self.strip_hwnd, False)
            self.strip_shown = True
        if self.view_ready and not self.view_shown:
            self.wake(self.view_hwnd, True)
            self.view_shown = True
        if self.pins and self.keeping():  # a pinned file deleted (here or elsewhere) or gone loses its pin
            gone = [a for a in self.pins if not self.shots.alive(a)]
            if gone:
                self.save_pins([a for a in self.pins if a not in gone])
        on = self.keeping() and self.visible  # then each window by its own switch (its x, the panel's button)
        # what arrived is learnt whether the strip shows or not: one that came while it was hidden is marked when it shows
        shots = getattr(self, "shots", None)
        ranks = shot_arrivals(self.shot_fresh, [e["at"] for e in list(shots.index)], time.time()) \
            if shots and self.keeping() else {}
        items = self.shots.latest(SHOT_N, self.pins) if on and self.strip_on else []
        # no Reply window while the sign-up gate is closed (check_gate())
        head = self.head_state() if on and self.reply_on and not getattr(self, "gated", False) else None
        counts = {True: 0, False: 0}
        for i in items:  # two sequences: pinned 1.. by pin order, recent 1.. from the newest back
            counts[i["pin"]] += 1
            i["num"] = counts[i["pin"]]
            i["title"], i["when"] = shot_label(i["path"])  # in the key: "14:32" becomes "yesterday 14:32" at midnight
            i["paste"] = shot_pastes(i.pop("pastes", None), self.shots.open, self.boxed_for(i["at"]))
            i["new"] = ranks.get(i["at"])  # its mark's rank (0 the newest), None when it is not new
        self.reply_box = None
        rect, cols, zoom = self.strip_rect(len(items), bool(head)) if items or head else (None, 0, 1.0)
        ch = SHOT_H
        key = (json.dumps(items), rect, cols, ch, zoom)
        self.push_head(head)
        if key == self.strip_key:
            self.place_reply()
            return
        # the cards glide to their new places only in a window that keeps its size and place (a grown one keeps them
        # where they stood on screen by itself)
        glide = bool(self.strip_key) and key[1:] == self.strip_key[1:]
        fresh = self.strip_key is None or key[0] != self.strip_key[0] or key[2:] != self.strip_key[2:]
        self.strip_key, self.strip_items, self.strip_now = key, items, rect
        # the page first, hidden or not: a strip shown again later must not bring back cards it no longer has
        if fresh:
            data = [{"at": i["at"], "name": os.path.basename(i["path"]), "pin": i["pin"], "num": i["num"],
                     "title": i["title"], "when": i["when"], "paste": i["paste"], "new": i["new"]} for i in items]
            self.strip.evaluate_js("shotStrip.update(%s, %d, %d, %s)" % (json.dumps(data), cols, ch,
                                                                          json.dumps(glide)))
            self.strip.evaluate_js("shotStrip.open(%s)" % json.dumps(self.view_at))
        if not items:
            self.view_close()
        if not rect:
            user32.ShowWindow(self.strip_hwnd, 0)  # SW_HIDE
            self.place_reply()
            return
        x, y, w, h = rect
        self.zoom("strip", self.strip, zoom)  # the page drawn smaller when the band had to be (band_fit())
        # put() gives it its rounded region for the new size first; its Halo follows (watch_halos())
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW: the owner keeps it above the panel; the keyboard stays put
        put(self.strip_hwnd, 0, x, y, w, h, 0x0004 | 0x0010 | 0x0040)
        self.place_reply()
        if fresh:
            self.feed_view(items)  # after the strip shows: a large new picture takes a moment to hand over

    # ----- the reply window -----
    def reply_up(self):
        """The reply window's page has loaded; its window is looked up now (as strip_up). A tool window (no taskbar
        button), but not WS_EX_NOACTIVATE: the user types into it."""
        self.reply_hwnd = own_window(REPLY_TITLE, visible=False)
        if self.reply_hwnd:
            ex = user32.GetWindowLongW(self.reply_hwnd, -20)
            user32.SetWindowLongW(self.reply_hwnd, -20, (ex | 0x80) & ~0x40000 & ~0x08000000)
            hwnd = self.reply_hwnd
            SHAPERS[hwnd] = lambda x, y, w, h: self.shape_window("reply", hwnd, x, y, w, h)
            self.reply_ready, self.reply_key, self.head_key = True, None, None
            self.strip_seen = -1  # the poll loop hands it its head (update_strip()) on its next turn
            self.events.put("reply")

    def set_reply_open(self, on):
        """The fold button: the reply window folded to its head (tabs and the line naming the session) or opened
        again; kept in claude-plus.local.json."""
        self.reply_open = on
        try:
            save_local("reply_open", on)
        except OSError:
            pass
        self.update_strip()

    def reply_tabs(self):
        """The open sessions the reply window can show, each read up to now, newest prompt first. Not a headless
        run, nor a session Codex holds (its replies are in Codex, not in this transcript). A transcript is read
        every pass while its session is not busy, every LIVE_POLL seconds while it works (its text so far shows)."""
        tabs = []
        for s in self.sessions:
            if not s.get("status") or not s.get("pid") or s.get("headless"):
                continue
            ret = self.returns.get(s["id"]) or {}
            if ret.get("via") == "Codex" and ret.get("open"):
                continue
            t = self.reads.get(s["path"])
            if not t:
                t = self.reads[s["path"]] = self.reply_mod.Transcript(s["path"], typed_prompt)
            read = t.due(s["status"] == "busy")  # a busy session's text so far, every few seconds
            if read:
                try:
                    t.read()
                except OSError:
                    pass
            if self.drafts and t.prompt and t.prompt.get("at"):
                try:  # a pinned reply's answers stay while it is pinned, an exchange's while the history lists it;
                    # Latest's go with a newer prompt
                    v = self.latest_of(s, t)
                    shown = self.reply_mod.shown_ids(v["reps"], self.pinned.get(s["id"]) if self.pinned else [])
                    shown |= v["listed"]
                    shown |= self.left_ids(s)  # a rewind's branch: hidden with it, never deleted
                    self.drafts.expire(s["id"], t.prompt["at"], shown)
                    self.settle_drafts(s, t)  # what a later prompt carried counts as sent
                except OSError:
                    pass
            tabs.append({"s": s, "t": t, "typed": (t.prompt or {}).get("at") or 0, "read": read})
        live = {s["path"] for s in self.sessions if s.get("status")}
        for p in [p for p in self.reads if p not in live]:
            del self.reads[p]  # a closed session is read afresh when it opens again
        with self.hlock:
            for p in [p for p in self.hists if p not in live]:
                del self.hists[p]
        if self.drafts:
            try:
                self.drafts.flush()  # a save that failed is written again (agent-reply.py Drafts.save())
            except Exception:
                pass
        if self.drafts and time.time() - self.swept > SWEEP_EVERY:  # pictures no answer holds, a day after
            self.swept = time.time()
            try:
                with self.drafts.lock:
                    data = {k: dict(v) for k, v in self.drafts.data.items()}
                self.reply_mod.sweep_files(data)
            except Exception:
                pass
        tabs.sort(key=lambda x: (x["typed"], x["s"]["at"]), reverse=True)
        return tabs

    def follow_terminal(self, raw, front):
        """Each poll turn: when the user is at a session's terminal, the reply window shows that session, as a tab
        press does. That is: they brought it to the front (a click, the taskbar, Alt+Tab, another tab of a shared
        terminal: a mouse button or a switching key within ACT_WAIT), or they clicked or typed in it while it was in
        front (self.touch), however it got there. A window that comes forward with neither (a program raised it, a
        window over it closed) changes nothing until it is clicked or typed in, nor does a new title of the session
        already in front. The panel's own windows (the panel, the strip, the reply window) and windows that are no
        session's terminal leave the tab alone; nothing is focused. True when the tab changed.
        While a press brings a terminal forward (pressed()) the window in front is only noted: the press has chosen
        the session, and the terminal on its way may show another tab (a Ctrl+Tab walk, a session with no name)."""
        before, self.front_key = self.front_key, front
        # for tray_click(): follow_front() notes a terminal as it comes forward; this catches one found only later
        self.terminals = note_terminal(self.terminals, raw[0], set(self.wins.values()))
        if self.front_sid and self.front_sid[0] != raw[0]:
            self.front_sid = None
        window = lambda o: self.wins.get(o.get("pid"))
        s = front_session(raw, before, self.sessions, window, own)
        was = self.front_sid
        if s:
            self.front_sid = (raw[0], s["id"])
        new_window = not before or before[0] != raw[0]
        if self.presses:
            return False
        if self.press_until:  # at least one turn past PRESS_SETTLE notes what the press left in front
            if time.time() >= self.press_until:
                self.press_until = 0.0
            return False
        now, touch = time.time(), self.touch
        chosen = self.reply_pick[1] if self.reply_pick else 0.0  # a click or key older than this choice is spent
        if touch and (touch[0] != raw[0] or now - touch[1] > ACT_WAIT or touch[1] < chosen):
            self.touch = touch = None  # made in a window no longer in front, or before the choice
        if s and self.front_sid != was:
            if now - self.acted <= ACT_WAIT and self.acted >= chosen:
                return self.follow(s, self.acted_how or "terminal-click")
            if touch:  # a key switched the tab inside this window (Ctrl+PageDown)
                return self.follow(s, touch[2])
            self.ignored(s["id"], "no click or key of yours brought it forward")
        elif not s and new_window and raw[0] in self.wins.values():
            self.ignored(None, "the front terminal's title shows no session")
        if not touch or now - touch[1] < TOUCH_SETTLE:  # a click on another tab: its title comes a moment later
            return False
        self.touch = None
        s = front_session(raw, None, self.sessions, window, own)
        return self.follow(s, touch[2]) if s else False

    def follow(self, s, why):
        """The user is at s's terminal: its tab is the one chosen. True when that changes the tab shown."""
        if not self.reply_mod or s["id"] not in {x["s"]["id"] for x in self.tabs}:
            self.ignored(s["id"], "it has no tab")
            return False
        self.reply_pick, self.pick_why = (s["id"], time.time()), why
        return s["id"] != self.reply_sid

    def ignored(self, sid, why):
        """A terminal that came to the front and did not take the tab, in reply-tab.log."""
        if sid != self.reply_sid or sid is None:
            tab_log(TAB_LOG, self.reply_sid, sid, "ignored: " + why)

    def typed_here(self, tabs):
        """A prompt the user has just typed in the terminal in front shows its session. Only the transcript's typed
        prompts count (typed_prompt(): never a task's notice, another session's message or a scheduled prompt), and
        only while the user is at that terminal: a queued prompt sent later, or one that arrives in another session,
        moves nothing. The prompt counts from when it was typed, not from when it is read (seconds later): a card or
        tab the user pressed in between is the newer choice and stands."""
        fg = user32.GetForegroundWindow()
        for x in tabs:
            s, at = x["s"], x["typed"]
            before = self.typed_seen.get(s["id"])
            self.typed_seen[s["id"]] = max(at, before or 0)
            if before is None or at <= before or not fg or self.wins.get(s.get("pid")) != fg:
                continue
            if self.reply_pick and at < self.reply_pick[1]:
                continue
            seen = self.front_sid
            if seen and seen[0] == fg and seen[1] != s["id"]:  # a shared terminal showing another session's tab
                continue
            self.reply_pick, self.pick_why = (s["id"], time.time()), "user-prompt"

    def start_pick(self, ids):
        """The first look after the panel starts: the tab of the terminal in front, else the one shown before. A card
        or a tab the user has already pressed stands."""
        if self.pick_why != "start":
            return
        fg = user32.GetForegroundWindow()
        s = fg and front_session((fg, window_title(fg)), None, self.sessions,
                                 lambda o: self.wins.get(o.get("pid")), own)
        sid = start_tab(ids, s["id"] if s else None, self.reply_pick and self.reply_pick[0], load_shown(SHOWN_FILE))
        if sid:
            self.reply_pick = (sid, time.time())

    def update_reply(self):
        """Every live pass, scan and list change: the tabs and the session shown, and what the reply window shows
        (its head goes with update_strip()). The tab shown stays until the user changes it (shown_tab()): a tab or a
        card pressed, a terminal brought to the front, a prompt typed in the terminal in front."""
        if not self.reply_mod or not self.strip_ready:
            return
        self.tabs = tabs = self.reply_tabs()
        self.typed_here(tabs)
        ids = [x["s"]["id"] for x in tabs]
        start = self.scanned and not self.tab_started
        if start:
            self.tab_started = True
            self.start_pick(ids)
        pick = self.reply_pick[0] if self.reply_pick else None
        sid = shown_tab(ids, self.reply_sid, pick)
        if sid != self.reply_sid:
            why = (self.pick_why if sid == pick else "start" if start else
                   "session closed" if self.reply_sid else "new session")
            tab_log(TAB_LOG, self.reply_sid, sid, why)
            if sid:
                save_shown(SHOWN_FILE, sid)
        self.reply_sid = sid
        self.push_reply()

    @staticmethod
    def live_of(s, t=None):
        """Whether the session's own turn is still running (t: its Transcript): its replies are live. Busy and not
        waiting, unless only background work holds that busy (bg_only(): the Reply window is then as at rest)."""
        return s["status"] == "busy" and not s.get("waiting") and not bg_only(s, t)

    def arranged(self, ids):
        """The tabs' order for the open sessions ids (newest first): "reply_tab_order" as the file holds it now (what
        was last kept when it holds none), written back only when a session enters it. Nothing else moves a tab but a
        drag."""
        saved = local("reply_tab_order")
        if not isinstance(saved, list):
            saved = self.tab_order
        order = tab_order(saved, ids)
        if order != saved:
            self.keep_tab_order(order)
        return order

    def keep_tab_order(self, order):
        self.tab_order = order
        try:
            save_local("reply_tab_order", order)
        except OSError:
            pass

    def tab_drag(self, on):
        self.tab_dragging = on
        if on:
            threading.Thread(target=self.drag_escape, daemon=True).start()

    def drag_escape(self):
        """Escape cancels a tab's or a pin's chip's drag. A press on a tab leaves the keyboard in the window that had it (often a terminal,
        where Escape stops Claude), so for as long as the drag lasts and the button is held Escape is a hot key of
        ours: it reaches nothing else."""
        if not user32.RegisterHotKey(None, DRAG_ESC, 0x4000, 0x1B):  # MOD_NOREPEAT, VK_ESCAPE
            return
        try:
            msg, button = wt.MSG(), 2 if user32.GetSystemMetrics(23) else 1  # SM_SWAPBUTTON
            while self.tab_dragging and user32.GetAsyncKeyState(button) & 0x8000:
                if user32.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 1):  # WM_HOTKEY
                    self.reply.evaluate_js("reply.cancelDrag()")
                    break
                time.sleep(.02)
        finally:
            user32.UnregisterHotKey(None, DRAG_ESC)

    def head_state(self):
        """The reply window's head: a tab per open session, the shown one marked, and its folder and state line; None when no
        session is open."""
        if not self.reply_mod or not self.tabs:
            return None
        tabs, meta = [], None
        by = {x["s"]["id"]: x for x in self.tabs}
        hm = lambda at: time.strftime("%H:%M", time.localtime(at)) if at else None
        for x in [by[i] for i in self.arranged(list(by)) if i in by]:
            s = x["s"]
            name = s.get("name") or s.get("title") or "Claude Code"
            dot = "ask" if s.get("waiting") else "open"
            on = s["id"] == self.reply_sid
            tabs.append({"sid": s["id"], "name": name, "dot": dot, "on": on,
                         "full": "%s\n%s" % (name, where_of(s))})
            if on:
                # the prompt worked on: a newer one still without a reply's text (pending) or the one Latest answers;
                # a prompt cancelled with no reply is not named at all (latest_of())
                v = self.latest_of(s, x["t"])
                reps, pt = v["reps"], hm(v["pending"] or v["at"])
                when = hm(reps[-1]["at"]) if reps else None
                if self.live_of(s, x["t"]) and (v["pending"] or not v["back"]):
                    line = "working on your prompt of %s" % pt if pt else "working"
                elif reps and not v["pending"]:
                    line = "last reply %s" % (when or "") + (", after your prompt of %s" % pt if pt else "")
                else:
                    line = "no reply since your prompt of %s" % pt if pt else "no reply yet"
                if bg_only(s, x["t"]):  # the turn has ended, the input box is free: a quiet word, nothing locked
                    line += " · background work running"
                meta = {"where": where_of(s), "line": line, "notes": self.notes_head(s)}
        return {"tabs": tabs, "meta": meta, "open": self.reply_open, "hist": self.hist_open}

    def push_head(self, head):
        """Hands the reply window its head when it changed (None: no session is open, or the strip is off)."""
        if head == self.head_key or not self.reply_ready:
            return
        self.head_key = head
        try:
            h = self.reply.evaluate_js("reply.head(%s)" % json.dumps(head))
            self.reply_h = max(0, int(h or 0)) or self.reply_h
        except Exception:
            pass

    def push_reply(self):
        """Hands the reply window what it shows of the session shown, when that changed."""
        x = next((x for x in self.tabs if x["s"]["id"] == self.reply_sid), None)
        if not x or not self.reply_ready:
            return
        s, t = x["s"], x["t"]
        v = self.latest_of(s, t)
        live, now = v["live"], v["reps"]
        reps = [{"id": r["id"], "text": r["text"],
                 "when": time.strftime("%H:%M", time.localtime(r["at"])) if r["at"] else ""} for r in now]
        with self.qlock:
            lst = self.qlists.get(s["id"]) if self.quote_on else None
            sels = [{"n": i["n"], "text": i["text"]} for i in (lst or {}).get("items", [])]
        name = s.get("name") or s.get("title") or "Claude Code"
        pt = t.prompt and t.prompt.get("at") and time.strftime("%H:%M", time.localtime(t.prompt["at"]))
        if reps:
            note = ""
        elif s["status"] == "busy" and not bg_only(s, t):
            note = "Claude is working on your prompt%s. Its text shows here as it is written." % (" of " + pt if pt else "")
        else:
            note = "No reply since your prompt%s yet." % (" of " + pt if pt else "")
        # working: the turn runs while Latest still shows the last replies there are (a newer prompt has no reply text
        # yet): the page shows its Still working mark over them, which it answers as at rest (asked 2026-12-13)
        state = {"sid": s["id"], "name": name, "replies": reps, "live": live, "selections": sels, "note": note,
                 "working": self.live_of(s, t) and bool(v["pending"]) and not live,
                 "answers": self.drafts.get(s["id"]) if self.drafts else {}, "pins": self.pins_of(s["id"]),
                 "quick": quick_answers(), "history": {"rows": v["rows"], "more": v["more"]},
                 "older": self.older_of(s["id"]), "prompt": v["prompt"] if reps else None}
        for r in now:
            self.seen(s["id"], r["id"], r["text"], r["at"])
        for p in (self.pinned.get(s["id"]) if self.pinned else []):  # an area's pin holds its whole reply
            self.seen(s["id"], self.reply_mod.reply_of(p["id"]) if "area" in p else p["id"], p["text"], p.get("at"))
        key = json.dumps(state, sort_keys=True)
        if key == self.reply_key:
            return
        # another session shown (a card clicked, a tab pressed, a terminal followed): its head goes in the same call
        # as its replies, so the page swaps both in one paint, never the new replies under the old head
        drawn = next((t["sid"] for t in (self.head_key or {}).get("tabs", []) if t.get("on")), None)
        head = self.head_state() if self.head_key and drawn != self.reply_sid else None
        self.reply_key = key
        try:
            if head:
                self.head_key = head
                h = self.reply.evaluate_js("reply.head(%s), reply.show(%s)" % (json.dumps(head), key))
            else:
                h = self.reply.evaluate_js("reply.show(%s)" % key)
            self.reply_h = max(0, int(h or 0)) or self.reply_h
        except Exception:
            pass
        self.place_reply()

    def latest_of(self, s, t):
        """What the reply window shows for session s (t: its Transcript), one rule for the head, Latest, the history
        list and the drafts (asked 2026-12-13: a prompt with no reply text never blanks the view; agent-reply.py
        latest_view()): {"reps": Latest's replies, "live": they are the turn's text so far, "at": the time of the
        prompt they answer, "pending": the time of a newer prompt still without a reply's text, else None, "back":
        Latest is an older exchange than the newest prompt, "rows"/"more": the history list (hist_n rows, newest
        first, Latest first; its History reads on only when the transcript was read, so it and Latest stay one),
        "listed": the reply ids of the rows below Latest (their answers stay as a pinned reply's do), "prompt":
        {when, text} of Latest's prompt for the box at the page's end}. A prompt cancelled with no reply is no row and
        is named nowhere; with no reply at all yet, Latest is the newest prompt, as before."""
        mod, live, keep = self.reply_mod, self.live_of(s, t), self.kept_ids(s["id"])
        now = t.replies(live, keep)
        v = {"reps": now, "live": live, "at": (t.prompt or {}).get("at"), "pending": None, "back": False,
             "rows": [], "more": False, "listed": set(), "prompt": None}
        h = self.history_of(s, t)
        if h is None:
            return v
        n = self.hist_n.get(s["id"], mod.PAGE)
        with self.hlock:
            if not h.x:
                return v
            i, pend, kept = mod.latest_view(h.x, now, s["status"] == "busy" and not bg_only(s, t),
                                            lambda j: h.replies(j, keep))
            reps = lambda j: now if j == 0 else h.replies(j, keep)
            if i:
                v.update(reps=reps(i), live=False, at=h.x[i]["at"], back=True,
                         pending=h.x[pend]["at"] if pend is not None else None)
            e = h.x[i]
            v["prompt"] = {"when": mod.when_of(e["at"]), "text": e.get("full") or e["text"]}
            for j in kept[:n]:
                ids = [r["id"] for r in reps(j)]  # live text too: it takes answers as finished text does
                v["rows"].append({"id": h.x[j]["id"], "when": mod.when_of(h.x[j]["at"]), "text": h.x[j]["text"],
                                  "latest": j == i, "replies": ids})
                if j != i:
                    v["listed"] |= {r["id"] for r in reps(j)}
            v["more"] = len(kept) > n or not h.done
        return v

    def kept_ids(self, sid):
        """The replies of session sid whose text Claude wrote between tool calls stays shown after its turn (asked
        2026-12-27: an answer typed under it while Claude worked is never taken out of sight): those with an answer
        not sent in the drafts, or with an answer box open in the page (reply_boxes)."""
        mod, out = self.reply_mod, set(self.reply_boxes.get(sid) or ())
        if self.drafts:
            out |= {mod.reply_of(k) for k, a in self.drafts.get(sid).items() if not a.get("sent")}
        return out

    def history_of(self, s, t):
        """The session's History, read on to t.pos (where the transcript was read up to: refresh() does nothing while
        that has not moved) and back to hist_n + 1 exchanges; made at first need, for the drafts' rule as for the
        list. None before the transcript is read."""
        if t.pos is None:
            return None
        n = self.hist_n.get(s["id"], self.reply_mod.PAGE)
        with self.hlock:
            h = self.hists.get(s["path"])
            if h is None:
                h = self.hists[s["path"]] = self.reply_mod.History(s["path"], typed_prompt,
                                                                    lambda o: prompt_text(o, marks=True))
            try:
                h.refresh(t.pos)
                h.older(n + 1, t.pos)
            except OSError:
                pass
            return h

    def settle_drafts(self, s, t):
        """The session's answers its own later prompts are proven to hold are marked sent (agent-reply.py settle())."""
        if all(a.get("sent") for a in self.drafts.get(s["id"]).values()):
            return
        h = self.history_of(s, t)
        if h is None:
            return
        with self.hlock:
            keep = self.kept_ids(s["id"])
            exchanges = [(e["at"], e.get("full") or "", {r["id"] for r in h.replies(i, keep)})
                         for i, e in enumerate(h.x)]
        self.drafts.settle(s["id"], exchanges)

    def left_ids(self, s):
        """The reply ids of exchanges a rewind left (History.gone): their answers are kept, hidden with them."""
        with self.hlock:
            h = self.hists.get(s["path"])
            return set(h.gone) if h else set()

    def older_of(self, sid):
        """The exchange the reply window shows in place of Latest (reply_x), {id, replies: [{id, when, text}], prompt:
        {when, text}} (the prompt whole, prompt_text() with its pasted blocks marked, for the box over the replies:
        agent-reply.html shows a sent answer in it as the reply with the answers in place), its replies noted as handed
        (seen()) for Send to Session and Copy; None when it shows Latest or the exchange is not read."""
        if not self.reply_x or self.reply_x[0] != sid:
            return None
        x = next((x for x in self.tabs if x["s"]["id"] == sid), None)
        if not x:
            return None
        mod = self.reply_mod
        with self.hlock:
            h = self.hists.get(x["s"]["path"])
            i = h.find(self.reply_x[1]) if h else None
            reps = h.replies(i, self.kept_ids(sid)) if i else None
            e = h.x[i] if i else None
        if reps is None:
            return None
        for r in reps:
            self.seen(sid, r["id"], r["text"], r["at"])
        return {"id": self.reply_x[1], "replies": [{"id": r["id"], "text": r["text"], "when": mod.when_of(r["at"])}
                                                   for r in reps],
                "prompt": {"when": mod.when_of(e["at"]), "text": e.get("full") or e["text"]}}

    def reply_exchange(self, sid, xid):
        """A row of the history list pressed: that exchange's replies in place of the latest ones ({"older"}), and in
        the state the window is handed from now on; xid "": Latest again."""
        self.reply_x = (sid, xid) if xid else None
        older = self.older_of(sid) if xid else None
        if xid and not older:
            self.reply_x = None
            return err("That exchange is no longer in the history.")
        self.events.put("reply-state")
        return {"older": older}

    def pins_of(self, sid):
        """The session's pinned replies for its chips, in their chips' order: id, the chip's words, the
        reply's time (with the day when it is not today) and its text; a pinned part (an area, rows, or one block
        or row pinned from its own box) also "area" true, its chip's words its first line (area_label()); a pin the
        user named also "name"."""
        mod, out = self.reply_mod, []
        today = time.strftime("%Y-%m-%d")
        for p in (self.pinned.get(sid) if self.pinned else []):
            at = p.get("at")
            when = ""
            if at:
                lt = time.localtime(at)
                when = time.strftime("%H:%M" if time.strftime("%Y-%m-%d", lt) == today else "%d %b %H:%M", lt)
            if "area" in p:
                q = {"id": p["id"], "label": mod.area_label(p["area"], p["id"]), "when": when, "text": p["text"], "area": True}
            else:
                q = {"id": p["id"], "label": mod.pin_label(p["text"]), "when": when, "text": p["text"]}
            if p.get("name"):
                q["name"] = p["name"]
            out.append(q)
        return out

    def reply_pin_order(self, sid, rids):
        """The session's pins in the order a drag left their chips (agent-reply.py Pins.reorder()). Returns them."""
        if not self.pinned:
            return err("Pins are not available (the reply rules did not load).")
        self.pinned.reorder(sid, rids)
        self.reply_key = None
        self.events.put("reply-state")
        return {"pins": self.pins_of(sid)}

    def reply_pin_name(self, sid, rid, name):
        """A pin's own name, from its chip's field (agent-reply.py Pins.rename()); "" removes it. Returns the
        session's pins."""
        if not self.pinned:
            return err("Pins are not available (the reply rules did not load).")
        if not self.pinned.rename(sid, rid, name):
            return err("That pin is gone.")
        self.reply_key = None
        self.events.put("reply-state")
        return {"pins": self.pins_of(sid)}

    def reply_pin(self, sid, rid, text, mode, area="", old=""):
        """Pin, unpin, or unpin the oldest and pin (the page's answer to the limit); "move": a pinned area (old) grown
        into rid. A reply is pinned with its text and time as the transcript has them (the page's copy when the
        transcript no longer holds it); a part (rid "<message id>#<a>-<b>", or one block's own "<message id>#<n>",
        rows' or one row's; area its markdown) with its whole reply's. Returns the session's pins; "full" with the oldest one's words when PIN_MAX are pinned already."""
        if not self.pinned:
            return err("Pins are not available (the reply rules did not load).")
        x = next((x for x in self.tabs if x["s"]["id"] == sid), None)
        before = {p["id"] for p in self.pinned.get(sid)}
        if mode == "unpin":
            self.pinned.remove(sid, rid)
        elif mode == "move":
            self.pinned.move(sid, old, rid, area)
        else:
            base = self.reply_mod.reply_of(rid) if self.reply_mod.area_of(rid) else rid
            r = next((r for r in (self.latest_of(x["s"], x["t"])["reps"] if x else []) if r["id"] == base), None)
            at, text = (r["at"], r["text"]) if r else (self.seen_at(sid, base), text)
            res = (self.pinned.swap if mode == "swap" else self.pinned.add)(sid, rid, at, text, None,
                                                                             area if base != rid else None)
            if res == "full":
                pins, first = self.pins_of(sid), self.pinned.oldest(sid)
                return {"full": next((p for p in pins if p["id"] == first), None), "pins": pins}
        if self.drafts and x:  # an unpinned reply's answers go with it (unpin, swap), unless it is still under Latest
            after = self.pinned.get(sid)
            shown = self.reply_mod.shown_ids(self.latest_of(x["s"], x["t"])["reps"], after)
            for gone in before - {p["id"] for p in after}:
                try:
                    self.drafts.expire(sid, None, shown, gone)
                except OSError:
                    pass
        self.reply_key = None
        self.events.put("reply-state")  # the poll loop sends the page its state again
        return {"pins": self.pins_of(sid)}

    def place_reply(self):
        """The reply window at self.reply_box (reply_box_at(): where it was dropped, else flush with the screen's left
        edge level with the strip's first place), as tall as reply_height() says (the user's height, else its page's, up to REPLY_BELOW above the work
        area's bottom; then its replies scroll inside); hidden while no session is open or the strip is off. Folded,
        its page is the head alone. Owned by the panel as the strip is."""
        if not self.reply_ready or not self.hwnd or (self.strip_drag and self.strip_drag["thread"].is_alive()):
            return  # while dragged, strip_follow() moves it; the box is from before the drag
        box = self.reply_box
        if not (box and self.head_key and self.reply_sid):
            if self.reply_now:
                user32.ShowWindow(self.reply_hwnd, 0)  # SW_HIDE
                self.reply_now = None
            return
        if not self.reply_shown:
            user32.SetWindowLongPtrW(self.reply_hwnd, -8, self.hwnd)  # GWLP_HWNDPARENT, before it shows
            self.wake(self.reply_hwnd, False)
            self.reply_shown = True
        place = self.reply_place(box)
        self.zoom("reply", self.reply, box[3] if len(box) > 3 else 1.0)
        if place != self.reply_now or not user32.IsWindowVisible(self.reply_hwnd):
            self.reply_now = place
            put(self.reply_hwnd, 0, *place, 0x0004 | 0x0010 | 0x0040)

    def reply_place(self, box):
        """(x, y, w, h) in screen pixels of the reply window at box (x, y, w, zoom): as tall as reply_height() says
        there, for the scale of the display it stands on times the zoom its page is drawn at (strip_rect())."""
        x, y, w = box[:3]
        s = self.scale((x, y, w, 1)) * (box[3] if len(box) > 3 else 1.0)
        wa = self.work_area((x, y, w, 1))
        room = (wa.bottom - int(REPLY_BELOW * s) - y) / s
        return x, y, w, int(math.ceil(reply_height(self.reply_h, self.reply_want[1], room, not self.reply_open,
                                                   reply_low(self.head_h)) * s))

    def band_shown(self):
        """(reply, strip): each window's rectangle in screen pixels while it shows, else None."""
        r = self.reply_now if self.reply_hwnd and self.reply_now and user32.IsWindowVisible(self.reply_hwnd) else None
        st = self.strip_now if self.strip_hwnd and self.strip_now and user32.IsWindowVisible(self.strip_hwnd) else None
        return r, st

    def band_resize(self, who, edge):
        """A press on a resize grip of the reply window or the strip (who), any side or corner (edge): sizes that
        window alone until the button is let go (band_sizing_follow()). Folded, the reply window has no top or bottom
        to drag."""
        t = self.reply_sizing
        if (t and t.is_alive()) or edge not in EDGES:
            return
        box = self.band_shown()[0 if who == "reply" else 1]
        if not box:
            return
        if who == "reply" and not self.reply_open:
            edge = "".join(c for c in edge if c in "lr")
            if not edge:
                return
        self.reply_sizing = threading.Thread(target=self.band_sizing_follow, args=(who, edge, box), daemon=True)
        self.reply_sizing.start()

    def band_low(self, who, box):
        """The least size in screen pixels of the reply window (REPLY_MIN_W x reply_low(): its head as the page
        measures it now and REPLY_MIN_BODY) or the strip (one column by one row), at its scale and zoom."""
        s = self.scale(box) * self.zooms.get(who, 1.0)
        if who == "reply":
            return reply_min_w(self.hist_open) * s, reply_low(self.head_h) * s
        return (SHOT_PAD + SHOT_X + SHOT_W + SHOT_PAD) * s, (SHOT_VPAD + SHOT_H + SHOT_VPAD) * s

    def band_sizing_follow(self, who, edge, box):
        """While the button is held: the dragged sides of that window follow the pointer (sized(): its least size
        and the work area kept); the other window stays as it is. Each change is set into the state
        (band_sized_state()) and the poll loop lays the window out again ("band-size"). Let go, what shows is kept
        ("band-sized")."""
        button = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: the primary button
        w = self.work_area(box)
        wa = (w.left, w.top, w.right, w.bottom)
        p0, pt = wt.POINT(), wt.POINT()
        user32.GetCursorPos(ctypes.byref(p0))
        held, last = True, None
        while held:
            held = bool(user32.GetAsyncKeyState(button) & 0x8000)
            user32.GetCursorPos(ctypes.byref(pt))
            low = self.band_low(who, box)  # each step: narrowed, the chips wrap and the head grows, so the least height
            got = sized(edge, box, pt.x - p0.x, pt.y - p0.y, low, wa)
            if got != last:
                last = got
                self.band_sized_state(who, edge, box, got)
                if not self.size_queued:
                    self.size_queued = True
                    self.events.put("band-size")
            if held:
                time.sleep(0.01)
        self.events.put("band-sized")

    def band_sized_state(self, who, edge, box0, box):
        """Sets the state that lays that window out at box (screen pixels, from sized(); box0 at the press): the sizes
        of the sides dragged (logical pixels, at its scale and zoom) and where it stands (the reply window by its
        top-left, the strip by its top-right corner), set once its corner moved or when it was already dropped
        somewhere; the other window's state is left alone."""
        sides = "".join(c for c in edge if c in "lr")
        vert = "".join(c for c in edge if c in "tb")
        s = self.scale(box0) * self.zooms.get(who, 1.0)
        want = self.reply_want if who == "reply" else self.strip_want
        if sides:
            want[0] = int(round(box[2] / s))
        if vert:
            want[1] = int(round(box[3] / s))
        if who == "reply":
            if self.reply_at or box[:2] != box0[:2]:
                self.reply_at = (box[0], box[1])
        else:
            corner = (box[0] + box[2], box[1])
            if self.strip_at or corner != (box0[0] + box0[2], box0[1]):
                self.strip_at = corner

    def band_size_save(self):
        """After a resize: the sizes the windows show (the screen may have held them narrower or shorter than
        dragged) for the sides that were sized, and where they stand, kept in claude-plus.local.json."""
        reply, strip = self.band_shown()
        if reply and self.reply_want != [None, None]:
            s = self.scale(reply) * self.zooms.get("reply", 1.0)
            for i in (0, 1):
                if self.reply_want[i] is not None and not (i and not self.reply_open):
                    w = int(round(reply[2 + i] / s))
                    self.reply_want[i] = max(reply_min_w(self.hist_open) if i == 0 else reply_low(self.head_h), w)
        if strip and self.strip_want != [None, None]:
            s = self.scale(strip) * self.zooms.get("strip", 1.0)
            for i in (0, 1):
                if self.strip_want[i] is not None:
                    self.strip_want[i] = int(round(strip[2 + i] / s))
        self.band_save()
        self.update_strip()

    def band_save(self):
        """Where each window stands and how large the user made it, kept in claude-plus.local.json and read back at
        the next start: the strip's corner, the reply window's top-left, both sizes (None: the first place, the
        first size)."""
        for key, v in (("shot_strip_at", list(self.strip_at) if self.strip_at else None),
                       ("reply_at", list(self.reply_at) if self.reply_at else None),
                       ("shot_strip_size", list(self.strip_want) if self.strip_want != [None, None] else None),
                       ("reply_width", self.reply_want[0]), ("reply_height", self.reply_want[1])):
            try:
                save_local(key, v)
            except OSError:
                pass

    def band_unsize(self, who, edge):
        """A double click on a grip: the sides it sizes forget the user's size (the reply window's width its first
        width and height the content's; the strip's width its screenshots' and height its rows'); the other window
        is left as it is."""
        if edge not in EDGES:
            return
        want = self.reply_want if who == "reply" else self.strip_want
        if any(c in edge for c in "lr"):
            want[0] = None
        if any(c in edge for c in "tb"):
            want[1] = None
        self.band_save()
        self.events.put("band-size")

    def seen_at(self, sid, rid):
        """A reply's time as the window was last handed it (a pinned reply's, for an area pinned from it)."""
        return (self.reply_seen.get((sid, rid)) or (None, None))[1]

    def seen(self, sid, rid, text, at):
        k = (sid, rid)
        self.reply_seen.pop(k, None)
        self.reply_seen[k] = (text, at)
        while len(self.reply_seen) > SEEN_MAX:
            self.reply_seen.pop(next(iter(self.reply_seen)))

    def reply_text(self, sid, answers, own=False):
        """What Send to Session pastes and Copy copies: each reply answered, in the order its answers come
        ([{key "<message id>#<block>", passage, text, line}], as the page's sendList() gives them), its text as the
        window was handed it (reply_seen, by message id) with the answers inside it (agent-reply.py format_answered_replies()).
        A key "<message id>#" (no block: the page's bareReply(), a reply's own Send to Session or Copy with no answer
        typed) names a reply sent as it is; once another reply has an answer it is left out
        (agent-reply.py format_answered_replies()); a key
        "<message id>#<a>-<b>" an area answered as a whole (its blocks a to b, agent-reply.py area_size()); a key
        "<message id>#whole" the whole reply answered (the footer's box: last of all, agent-reply.py span_of()). An
        answer's pictures and files stand where they are in it as their numbers, named with their paths after its
        text (with_files()), the pictures' paths again at the end, each alone on a line, for Claude Code to attach them
        (image_tail()). Send to Session pastes this text whole, in one paste, as Copy copies it (2026-12-06). own
        (Copy This Reply): a reply with no answer is its own markdown, no heading and nothing quoted."""
        mod, order, by, num = self.reply_mod, [], {}, self.reply_mod.numbers()
        for a in answers:
            rid, _, block = str(a.get("key") or "").rpartition("#")
            if rid not in by:
                order.append(rid)
                by[rid] = []
            if not block:
                continue
            try:
                line = int(a.get("line"))
            except (TypeError, ValueError):
                line = -1
            by[rid].append((line, str(a.get("passage") or ""),
                            mod.with_files(str(a.get("text") or ""), a.get("files"), num),
                            mod.OLDER if a.get("older") and block == mod.WHOLE else mod.span_of(block)))
        groups = []
        for rid in order:
            text, at = self.reply_seen.get((sid, rid)) or (None, None)
            groups.append((text, mod.when_of(at), by[rid]))
        if own and len(groups) == 1 and not groups[0][2]:
            return (groups[0][0] or "").replace("\r\n", "\n").strip("\n")
        return mod.image_tail(mod.format_answered_replies(groups), num)

    def reply_send(self, sid, answers, raw=None, what=None, pics=None):
        """Send to Session (a reply's own, or Send All to Session; raw: Page Notes' text, pasted as it is): one paste at
        a time (send_lock: a second send while one runs is refused, never interleaved), the session's card saying
        "Pasting…" meanwhile and how it ended after (card_say()); the paste itself is paste_reply()."""
        s = next((o for o in self.sessions if o["id"] == sid), None)
        name = (s or {}).get("name") or (s or {}).get("title") or "the session"
        if not self.send_lock.acquire(blocking=False):
            return err("A paste into %s is still running. Press again once it is done." % (self.send_to or name))
        try:
            self.send_to = name
            self.card_say(sid, ok("Pasting…"), stay=True)
            base = self.prompt_id(s)  # the latest prompt before the paste: a different one later is the Enter
            if raw is None:
                self.keep_answers(sid, answers)  # as pasted, also one typed less than 300 ms ago
            r = self.paste_reply(sid, answers, raw, what, pics)
            if r["err"]:
                self.card_say(sid, r)
            else:
                self.card_say(sid, {"gone": True})  # a paste left waiting is the mascot's bubble, PASTE_LATE on
                before, after, text = self.paste_seen.pop(sid, (None, None, ""))
                self.paste_mark(sid, name, base, paste_sign(before, after, text), after)
                if raw is None:
                    self.keep_answers(sid, answers, sent=True)
            return r
        finally:
            self.send_to = None
            self.send_lock.release()

    def keep_answers(self, sid, answers, sent=False):
        """The answers of a send into the drafts' store: written as they are before the paste, marked sent once it
        went through (sent), so no History row counts them as unsent, also after a restart."""
        if not self.drafts:
            return
        try:
            if sent:
                self.drafts.mark_sent(sid, answers)
                self.events.put("reply-state")
                return
            for a in answers or []:
                key = str(a.get("key") or "")
                if key.rpartition("#")[2]:  # not a reply sent as it is
                    self.drafts.put(sid, key, str(a.get("passage") or ""), str(a.get("text") or ""), a.get("files"))
        except OSError:
            pass

    def card_say(self, sid, r, stay=False):
        """A line under the session's card in Field Agents (the page's say(): a success leaves after 5 s, an error
        stays until the next click; stay: until the next line replaces it); nothing when the card is not in the list."""
        try:
            self.window.evaluate_js("app.say(%s, %s)" % (json.dumps(dict(r, stay=stay, card=True)), json.dumps(sid)))
        except Exception:
            pass

    def prompt_id(self, s):
        """The id of the latest prompt typed in session s (last_prompt(), a prompt queued while Claude works counted
        from its enqueue), None when there is none or it cannot be read."""
        try:
            return (last_prompt(s["path"], self.paste_last, queued=True) or {}).get("id")
        except (OSError, KeyError, TypeError):
            return None

    def paste_mark(self, sid, name, base, sign=None, box=None):
        """A paste waits for its Enter (asked 2026-12-28: a bubble at once and every time stops being a warning): the
        mascot's bubble names the session only once the paste has waited PASTE_LATE seconds with no Enter and no change
        in its prompt box (paste_look()), and goes with the Enter (a new prompt in its transcript, paste_check()). One
        per session; a new paste replaces the older one. base: the latest prompt before the paste, so a paste already
        sent never counts; sign: what shows the paste in the box (paste_sign()); box: the box right after the paste
        (None: not read)."""
        now = time.time()
        self.pastes[sid] = {"name": name, "at": now, "base": base, "changed": now, "sign": sign,
                            "box": None if box is None else squeeze(box), "shown": 0, "alerted": False}
        self.paste_check()
        self.paste_wake.set()

    def paste_check(self):
        """Drops the pastes that were sent (the session's latest prompt is not the one before the paste), whose session
        closed or left the list, or whose prompt box showed no change for PASTE_BUBBLE_MAX seconds (a paste cleared on
        a screen that cannot be read leaves no trace). True when a shown bubble went."""
        now, gone = time.time(), []
        for sid, m in list(self.pastes.items()):
            s = self.find(sid)
            if not s or not s.get("status") or now - m["changed"] > PASTE_BUBBLE_MAX or self.prompt_id(s) != m["base"]:
                gone.append(sid)
        return any((self.pastes.pop(sid, None) or {}).get("shown") for sid in gone)

    def paste_look(self):
        """One look at each waiting paste's prompt box on its console's screen (console_rows(), the screen only, never
        a key): a box that shows the paste gone (taken out, or sent) drops it at once, before its bubble shows and
        while it shows (asked 2026-12-28: a bubble stood after its text was taken out); any other change (typed,
        deleted round it) starts the PASTE_LATE count again, and hides a bubble already shown until the count runs out
        again. Once it has run out, the bubble shows; a screen that cannot be read, or shows no prompt box, changes
        nothing, so the bubble then shows by time alone. True when a bubble showed or went."""
        now, moved = time.time(), False
        for sid, m in list(self.pastes.items()):
            pid = (self.find(sid) or {}).get("pid")
            rows = console_rows(pid) if pid else None
            box = None if rows is None else screen_prompt_text(rows)
            if paste_stands(m["sign"], box) is False:
                self.pastes.pop(sid, None)
                moved = moved or bool(m["shown"])
                continue
            if box is not None and squeeze(box) != m["box"]:
                if m["box"] is not None:  # the first box read after an unreadable one is no change
                    m["changed"] = now
                    moved = moved or bool(m["shown"])
                    m["shown"] = 0
                m["box"] = squeeze(box)
            if m["shown"] or now - m["changed"] < PASTE_LATE:
                continue
            m["shown"], moved = now, True
        return moved

    def paste_view(self):
        """The bubble's words for the page: the newest paste whose bubble shows, or None."""
        up = [kv for kv in self.pastes.items() if kv[1].get("shown")]
        if not up:
            return None
        sid, m = max(up, key=lambda kv: kv[1]["at"])
        return {"sid": sid, "name": m["name"], "t": "Still not sent. Press Enter to send it.", "at": int(m["at"] * 1000)}

    def watch_pastes(self):
        """On a thread of its own, waiting without a turn while no paste waits (paste_mark() wakes it). While one waits,
        every PASTE_LOOK seconds its transcript (one stat, the tail read only when the file changed) and its prompt
        box (paste_look(): one read of its console's screen, about 3 ms of CPU); while its bubble shows, both every
        PASTE_WATCH seconds, so the bubble goes within about a second of the Enter or of the text taken out."""
        guard, looked = LoopGuard("pastes", PASTE_WATCH), 0.0
        while True:
            if not self.pastes:
                self.paste_wake.wait()
                self.paste_wake.clear()
                continue
            shown = any(m.get("shown") for m in list(self.pastes.values()))
            self.paste_wake.wait(PASTE_WATCH if shown else PASTE_LOOK)
            self.paste_wake.clear()
            with guard:
                moved = self.paste_check()
                if self.pastes and time.time() - looked >= (PASTE_WATCH if shown else PASTE_LOOK) - 0.05:
                    looked = time.time()
                    moved = self.paste_look() or moved
                if moved:
                    self.push()
                    self.bubble_wake.set()

    # ----- a pasted picture's number read in the prompt box, before the Enter -----
    def watch_boxes(self):
        """On a thread of its own (asked 2026-12-28: a card showed no number while its [Image #N] sat in the prompt
        box, since the transcript has it only after the Enter): after a picture the panel knows went into a session
        (the paste key's, a Send's), that session's screen is read a few times (console_rows(), BOX_LOOKS) and the
        number new in its box since before the paste goes on the card, provisional; while one stands its box is read
        every BOX_EVERY, so a mark taken out or a prompt cleared takes it off, and the transcript confirms it on the
        Enter. Waits on the paste key's event: no paste waiting, no number standing, it costs nothing."""
        guard = LoopGuard("boxes", BOX_EVERY)
        while True:
            wait = self.box_wait()
            if self.box_event:
                kernel32.WaitForSingleObject(self.box_event, 0xFFFFFFFF if wait is None else max(0, int(wait * 1000)))
            else:
                time.sleep(BOX_EVERY if wait is None else wait)
            with guard:
                self.box_turn()

    def box_poke(self):
        if self.box_event:
            kernel32.SetEvent(self.box_event)

    def box_wait(self, now=None):
        """Seconds until the next look, None when nothing waits (then only the event wakes the thread)."""
        now = time.time() if now is None else now
        with self.box_lock:
            due = [j["next"] for j in self.box_jobs if j.get("next") is not None]
            if self.boxed:
                due.append(min(b["next"] for b in self.boxed.values()))
        return None if not due else max(0.0, min(due) - now)

    def box_session(self, sid):
        return next((o for o in self.sessions if o["id"] == sid and o.get("status") and o.get("pid")), None)

    def box_read(self, sid):
        s = self.box_session(sid)
        return box_marks(console_rows(s["pid"])) if s else None

    def box_turn(self, now=None):
        self.box_records()
        now = time.time() if now is None else now
        with self.box_lock:
            jobs = [j for j in self.box_jobs if j.get("next") is not None and j["next"] <= now]
            watch = bool(self.boxed) and min(b["next"] for b in self.boxed.values()) <= now
        for j in jobs:
            self.box_look(j)
        if watch:
            self.box_watch()

    def box_records(self):
        """The paste key's records (PASTED_IMAGES): a paste begun has the boxes of the sessions in its window read as
        they are before it; one the terminal read starts the looks after it. A box read only after the paste's Ctrl+V
        went is no box before it, so that paste gets no number until the Enter."""
        try:
            with open(PASTED_IMAGES, encoding="utf-8") as f:
                recs = json.load(f).get("pastes") or []
        except (OSError, ValueError, AttributeError):
            return
        now = time.time()
        for r in recs:
            if not isinstance(r, dict) or not r.get("id"):
                continue
            rid = str(r["id"])
            with self.box_lock:
                job = next((j for j in self.box_jobs if j["id"] == rid), None)
                seen = rid in self.box_seen
            if not seen:
                with self.box_lock:
                    self.box_seen.add(rid)
                if now - float(r.get("t") or 0) > BOX_STALE:
                    continue
                cands = [o["id"] for o in self.sessions if o.get("status") and o.get("pid")
                         and self.wins.get(o["pid"]) == int(r.get("hwnd") or 0)]
                before = {sid: self.box_read(sid) for sid in cands}
                job = {"id": rid, "cands": cands, "before": before, "read": time.time(), "pics": None,
                       "next": None, "t": float(r.get("t") or now)}
                if r.get("done"):  # already over when first read: its box before is not known
                    job["before"] = {}
                self.box_add(job)
            if job and r.get("done") and job["pics"] is None:
                sent = r.get("sent")
                if not r.get("path") or not job["cands"]:
                    self.box_drop(job, "paste not read" if not r.get("path") else "no session in that window")
                    continue
                if sent is None or job["read"] >= float(sent):
                    job["before"] = {}  # read too late to be the box before
                job["pics"] = [r["path"]]
                job["next"] = float(sent or now) + BOX_LOOKS[0]

    def box_sent(self, sid, before_rows, text, pics=None, sent=None):
        """A Send's paste into session sid (a reply's pictures, a picture's notes): its box as read right before the
        paste (paste_reply()'s last guard) and the pictures in the text (pics: capture times when the caller knows
        them, else the picture paths in it, pasted_pictures()); the looks start."""
        pics = list(pics) if pics else pasted_pictures(text)
        if not pics:
            return
        sent = time.time() if sent is None else sent
        job = {"id": "send-%d" % int(sent * 1000), "cands": [sid], "before": {sid: box_marks(before_rows)},
               "read": 0, "pics": pics, "next": sent + BOX_LOOKS[0], "t": sent}
        self.box_add(job)
        self.box_poke()

    def box_add(self, job):
        """A new paste being read; one still being read in the same session gives up (its number could be this one)."""
        with self.box_lock:
            old = [j for j in self.box_jobs if set(j["cands"]) & set(job["cands"])]
            self.box_jobs = [j for j in self.box_jobs if j not in old] + [job]
        for j in old:
            self.box_log("no number before the Enter: another paste came first")

    def box_drop(self, job, why):
        with self.box_lock:
            if job in self.box_jobs:
                self.box_jobs.remove(job)
        self.box_log("no number before the Enter:", why)

    def box_log(self, *a):
        shots = getattr(self, "shots", None)
        if shots:
            shots.log("box", *a)

    def box_look(self, job):
        """One look after a paste: certain only when one session's box shows exactly as many new numbers as the paste
        held pictures, and no other session in that window shows a new one; never a guess."""
        count, hits, other = len(job["pics"]), [], False
        for sid in job["cands"]:
            before = job["before"].get(sid)
            nums, final = box_numbers(before, self.box_read(sid), count)
            if nums:
                hits.append((sid, nums))
            elif final and before is not None:
                other = True  # more new numbers than pictures there
        if any(job["before"].get(sid) is None for sid in job["cands"]):  # a box before unknown: nothing is certain
            return self.box_drop(job, "the box before the paste could not be read")
        if len(hits) == 1 and not other:
            sid, nums = hits[0]
            with self.box_lock:
                if job in self.box_jobs:
                    self.box_jobs.remove(job)
            self.box_set(sid, nums, job["pics"], job["t"])
            return
        if len(hits) > 1 or other:
            return self.box_drop(job, "two candidates")
        later = [d for d in BOX_LOOKS if job["t"] + d > time.time()]  # bounded by time, however late a look ran
        if not later:
            return self.box_drop(job, "no new number in the box")
        job["next"] = job["t"] + later[0]

    def box_set(self, sid, nums, pics, t):
        shots = getattr(self, "shots", None)
        s = self.box_session(sid)
        title = (s or {}).get("name") or (s or {}).get("title") or ""
        now = time.time()
        for n, pic in zip(nums, pics):
            at = pic if isinstance(pic, (int, float)) else (shots.at_of(pic, t) if shots else None)
            with self.box_lock:
                self.boxed[(sid, n)] = {"sid": sid, "n": n, "at": at, "path": None if at is not None else pic,
                                        "title": title, "t": t, "gone": None, "next": now + BOX_EVERY}
            if shots and at is not None:
                shots.claim(sid, n, at)
            self.box_log("in the box as #%d" % n, sid[:8], "picture %s" % ("%.0f" % at if at is not None else "unknown"))
        self.box_changed()

    def box_changed(self):
        shots = getattr(self, "shots", None)
        if shots:
            shots.version += 1  # the strip redraws on its next poll

    def box_watch(self, now=None):
        """While numbers stand: each session's box read again; a number the transcript gave (the Enter) or one missing
        from a readable box for BOX_GONE leaves, as does one older than BOX_MAX or of a session closed."""
        shots = getattr(self, "shots", None)
        now = time.time() if now is None else now
        with self.box_lock:
            items = list(self.boxed.items())
        marks, changed = {}, False
        for key, b in items:
            sid, n = key
            if sid not in marks:
                marks[sid] = self.box_read(sid) if self.box_session(sid) else "closed"
            m = marks[sid]
            why = None
            if shots and shots.has_paste(sid, n):
                why = "sent"
            elif m == "closed":
                why = "session closed"
            elif now - b["t"] > BOX_MAX:
                why = "too old"
            elif m is not None:
                if n in m:
                    b["gone"] = None
                elif b["gone"] is None:
                    b["gone"] = now
                elif now - b["gone"] >= BOX_GONE:
                    why = "taken out of the box"
            if b["at"] is None and b.get("path") and shots:
                b["at"] = shots.at_of(b["path"], b["t"])
                if b["at"] is not None:
                    shots.claim(sid, n, b["at"])
                    changed = True
            if why:
                with self.box_lock:
                    self.boxed.pop(key, None)
                if shots and why != "sent":
                    shots.unclaim(sid, n)
                self.box_log("#%d left the card:" % n, why, sid[:8])
                changed = True
            else:
                b["next"] = now + BOX_EVERY
        if changed:
            self.box_changed()

    def boxed_for(self, at):
        """The numbers standing in prompt boxes for the screenshot taken at `at` (not yet in the transcript)."""
        shots = getattr(self, "shots", None)
        with self.box_lock:
            out = [dict(b) for b in self.boxed.values() if b["at"] == at]
        return [b for b in out if not (shots and shots.has_paste(b["sid"], b["n"]))]

    def watch_bubble(self):
        """On a thread of its own: while the bubble shows, every BUBBLE_EVERY it is put where bubble_place() says
        from the windows as they stand now, so it follows the panel when it moves, is resized, changes display or
        scale, and the strip and the Reply window when they move; hidden while the panel is (hidden, minimised, or
        dragged). No turn while no bubble shows: it waits for watch_pastes() to wake it."""
        guard = LoopGuard("bubble", BUBBLE_EVERY)
        while True:
            with guard:
                self.bubble_turn()
            if self.paste_view():
                time.sleep(BUBBLE_EVERY)
            else:
                self.bubble_wake.wait()
                self.bubble_wake.clear()

    def bubble_turn(self):
        b, view = self.bubble, self.paste_view()
        if not b:
            return
        if not view or not self.visible or self.dragging or not self.hwnd or not user32.IsWindowVisible(self.hwnd) \
                or user32.IsIconic(self.hwnd):
            b.hide()
            return
        m = self.pastes.get(view["sid"]) or {}
        s = self.scale()
        size = b.measure(view["name"], view["t"], s)
        geo = self.bubble_inputs(view["sid"], s)
        key = (size, round(s, 4), repr(geo))
        if self.bubble_memo[0] != key:
            self.bubble_memo = (key, bubble_place(size, s, **geo))
        place = self.bubble_memo[1]
        still, pointer = not animations_on(), bool(getattr(b, "pointer", False))
        if pointer:
            m["rested"] = True  # the × stops reminding for good once the pointer has been on the bubble
        since = time.time() - m.get("shown", 0) - BUBBLE_FADE[0] - BUBBLE_NUDGE[1]
        self.bubble_on = (view["sid"], m.get("at"))
        b.show(view["name"], view["t"], s, place, still=still, tint=close_tint(since, pointer, still, m.get("rested")))
        if not m.get("alerted") and m.get("shown") and time.time() - m["shown"] >= BUBBLE_FADE[0]:
            m["alerted"] = True  # once per paste, also when it shows again after a change in its prompt box
            self.paste_nudge(place, s)

    def bubble_closed(self):
        """A click on the bubble (asked 2026-12-28: one stood after its text was taken out, "close it"): the paste it
        shows is dropped, so its bubble never comes back; a later paste is a new one. Runs on the bubble's window
        thread, so it waits on nothing: the bubble's watcher hides it on its next turn (BUBBLE_EVERY) and the page
        hears it on a thread of its own."""
        sid, at = self.bubble_on or (None, None)
        m = self.pastes.get(sid)
        if m and m.get("at") == at and m.get("shown"):
            self.pastes.pop(sid, None)
        self.bubble_wake.set()
        threading.Thread(target=self.push, daemon=True).start()

    def paste_nudge(self, place, s):
        """A paste's one attention motion, once its bubble has faded in: the bubble's nudge toward the mascot. No
        sound (asked 2026-12-28)."""
        (bx, by, bw, bh), tri, _ = place
        ax, ay = (tri[0][0] + tri[1][0]) / 2.0, (tri[0][1] + tri[1][1]) / 2.0
        d = math.hypot(tri[2][0] - ax, tri[2][1] - ay) or 1.0
        self.bubble.alert(((tri[2][0] - ax) / d, (tri[2][1] - ay) / d), s, still=not animations_on())

    def bubble_inputs(self, sid, s):
        """What bubble_place() needs, in screen pixels, from the windows as they stand: the header's mascot (as the
        page reported it, hero()), what the panel shows (its column, or on top its strip and what is open under it),
        an opened card's column, the work area, the strip and the Reply window while they show, and the prompt line
        of the waiting session's terminal (prompt_band())."""
        dock = self.opts.get("dock", "right")
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        ps = self.dock.page_scale(dock) if self.dock else s
        hx, hy, hw, hh = self.hero_css or (16, 6, 36, 36)  # before the page has said: the header's hero at rest
        hero = (r.left + hx * ps, r.top + hy * ps, hw * ps, hh * ps)
        if dock == "top":
            panel = [(r.left, r.top, r.right - r.left, int(round(STRIP * ps)))]
            panel += [(r.left + int(x * ps), r.top + int(y * ps), int(math.ceil(w * ps)), int(math.ceil(h * ps)))
                      for x, y, w, h, _ in self.rects]
        else:
            panel = [(r.left, r.top, r.right - r.left, r.bottom - r.top)]

        def shown(hwnd):
            q = wt.RECT()
            if hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) \
                    and user32.GetWindowRect(hwnd, ctypes.byref(q)) and q.right > q.left:
                return (q.left, q.top, q.right - q.left, q.bottom - q.top)
            return None
        col = shown(getattr(self, "col_hwnd", None))
        if col:
            panel.append(col)
        wa = self.work_area()
        strip = shown(getattr(self, "strip_hwnd", None))
        reply = shown(getattr(self, "reply_hwnd", None))
        if reply:
            head = int(math.ceil(max(self.head_h or 0, 40) * self.scale(reply) * self.zooms.get("reply", 1.0)))
            reply = reply + (min(head, reply[3]),)
        return {"hero": hero, "panel": panel, "dock": dock, "work": (wa.left, wa.top, wa.right, wa.bottom),
                "strip": strip, "reply": reply, "avoid": self.prompt_band(sid)}

    def prompt_band(self, sid):
        """The waiting session's prompt line on screen, as rects to keep the bubble off (at most once a second): the
        rows of its prompt box (the rule above it, its first line, the rule under it) found in its console's screen
        (console_rows(), screen_prompt_text()'s rule), laid over its terminal window's text area (a Windows Terminal
        window's tab row left out: 40 px at its scale). () when it cannot be read; an estimate, as the console does not
        say where its rows are drawn."""
        at, was, band = self.band_memo
        if was == sid and time.time() - at < 1.0:
            return band
        band = ()
        s = self.find(sid) or {}
        hwnd = self.wins.get(s.get("pid")) if s.get("pid") else None
        rows = console_rows(s["pid"]) if hwnd else None
        if rows:
            at_row = next((i for i in range(len(rows) - 1, 0, -1)
                           if PROMPT_ROW.match(rows[i]) and PROMPT_RULE.match(rows[i - 1])), None)
            q = wt.RECT()
            if at_row is not None and user32.GetWindowRect(hwnd, ctypes.byref(q)):
                top = q.top + (int(round(40 * self.scale((q.left, q.top, 1, 1)))) if wt_window(hwnd) else 0)
                row = (q.bottom - top) / float(len(rows))
                band = ((q.left, int(top + (at_row - 1) * row), q.right - q.left, int(math.ceil(3 * row))),)
        self.band_memo = (time.time(), sid, band)
        return band

    def paste_reply(self, sid, answers, raw=None, what=None, pics=None):
        """Send to Session: each reply answered, whole, with the answers inside it (reply_text(), Copy's text: each
        picture as its number where it stands, its "[Image N: <path>]" line, and every picture's path alone at the
        end), pasted into the session's prompt in ONE paste through the paste key's process, at the cursor, without
        Enter, with its terminal in front. Claude Code takes the paths alone out and attaches those pictures as images
        (2.1.337, measured 2026-12-06, tools/one-paste-trial.py), shows the rest folded ("[Pasted text #1 +N lines]")
        and sends it whole. One paste, so no Enter can fall between pieces (asked 2026-12-06: the pieces pasted one
        after another let an Enter send half of it). The answers stay in their boxes and drafts (2026-11-25), so a
        press again pastes the same text once more. raw: a text pasted as it is (Page Notes' Send to Session; the
        preview's, a picture's notes with the marked copy's path); what: what the success line calls it; pics: the
        screenshots (capture times) the paste's pictures are, when the caller knows them (a picture's notes), else
        they are found from the picture paths in the text, for their numbers in the box (box_sent())."""
        s = next((o for o in self.sessions if o["id"] == sid and o.get("status") and o.get("pid")), None)
        if not s:
            return err("That session is closed. Use Copy and paste it where you need it.")
        if not self.reply_mod and raw is None:
            return err("The reply rules did not load. Use Copy.")
        text = raw if raw is not None else self.reply_text(sid, answers)
        if not text:
            return err("There is no reply here yet.")
        h = paste_window()
        if not h:
            return err('The paste key is not running ("paste_keys" is off), so nothing can be pasted. Use Copy.')
        hwnd = self.window_for(s)
        if not hwnd:
            if background_session(s["pid"]):
                return err("%s Use Copy." % BACKGROUND)
            return err("Its terminal window was not found. Use Copy.")
        name = s.get("name") or s.get("title") or "the session"

        def where():
            return front_state(hwnd, user32.GetForegroundWindow(), top_window(), window_title(hwnd), s.get("name"),
                               self.shared(s, hwnd))
        sent = [a for a in answers if str(a.get("text") or "").strip() or a.get("files")]
        self.paste_seen.pop(sid, None)
        seen = {"before": None}  # the prompt box right before the paste: its picture numbers (box_sent()), the bubble (paste_mark())

        def blocked():  # a question open in the session: never typed into (paste_block())
            seen["before"] = rows = console_rows(s["pid"])  # the last one is the box right before the paste
            why = paste_block(name, s.get("waiting") or session_waiting(s["pid"]), rows, s.get("status") == "busy")
            if why:
                send_log("blocked", why)
            return why
        why = blocked()
        if why:
            return err(why)
        send_log("send", sid[:8], "answers %d" % len(sent), "files %d" % sum(len(a.get("files") or []) for a in sent),
                 "characters %d" % len(text), "lines %d" % (text.count("\n") + 1))
        focus_session(s, self.other_names(s))
        start = time.time()
        again = True
        while True:  # in front, nothing over it, the session's own tab showing
            why = where()
            if not why or time.time() - start > SEND_FRONT:
                break
            if again and time.time() - start > SEND_FRONT / 2:
                again = False
                bring_front(hwnd)  # once more: a window that came up over it meanwhile, a foreground refused
            time.sleep(0.05)
        send_log("front", why or "ok", "%.2f s" % (time.time() - start))
        if why:
            return err("Could not bring the terminal of %s to the front: %s. Use Copy." % (name, why))
        time.sleep(SEND_SETTLE)
        why = blocked()  # again at the last moment: a question may have opened while the terminal came in front
        if why:
            return err(why)
        rid = int(time.time() * 1000) % 2000000000
        data = json.dumps({"id": rid, "hwnd": int(hwnd), "text": text}).encode("utf-8")
        buf = ctypes.create_string_buffer(data, len(data))
        cds = COPYDATASTRUCT(TYPE_TEXT, len(data), ctypes.cast(buf, ctypes.c_void_p))
        res = ctypes.c_size_t()
        t0 = time.time()
        if not user32.SendMessageTimeoutW(h, 0x004A, 0, ctypes.addressof(cds), 0x0002, 2000, ctypes.byref(res)) \
                or res.value != 1:  # WM_COPYDATA, SMTO_ABORTIFHUNG
            why = {2: "the paste key is busy", 3: "the terminal left the front",
                   4: "its window shows no Claude Code tab"}.get(res.value, "the paste key did not answer")
            send_log("paste key", why)
            return err("Could not paste it: %s. Use Copy." % why)
        got, end = 0, time.time() + SEND_WAIT
        while time.time() < end and not got:
            time.sleep(0.05)
            r = ctypes.c_size_t()
            if user32.SendMessageTimeoutW(h, 0x8002, rid, 0, 0x0002, 500, ctypes.byref(r)):  # WM_TYPED
                got = r.value
        send_log("typed", {1: "read"}.get(got, "not read (%d)" % got), "%.2f s" % (time.time() - t0))
        if got != 1:
            return err("The terminal did not take the paste. Use Copy.")
        self.box_sent(sid, seen["before"], text, pics, t0)  # its pictures' [Image #N] read in the box from now
        # a question that opened between the last look and the paste took it as its typed answer: said, never silent
        time.sleep(SEND_LOOK)
        rows = console_rows(s["pid"])
        if rows is not None and screen_prompt_text(rows) is None:
            send_log("after", "no prompt box: a question took the paste")
            return err("A question opened in %s as the paste went in, so the text may stand in its answer. Look there "
                       "before pressing Enter; your answers are still here." % name)
        before = seen.get("before")
        self.paste_seen[sid] = (None if before is None else screen_prompt_text(before),
                                None if rows is None else screen_prompt_text(rows), text)
        # the paste is in its prompt: the terminal stays where the user sees it, raised again if anything came over it
        after = where()
        if after:
            bring_front(hwnd)
            send_log("after", after, "raised again:", where() or "ok")
        if raw is not None:
            return ok("Pasted %s into %s. Press Enter there to send it." % (what or "the page notes", name))
        self.reply_key = None
        n, k = len(sent), len({str(a.get("key") or "").rpartition("#")[0] for a in answers})
        if not n:
            return ok("Pasted the %s into %s. Press Enter there to send it." % ("reply" if k < 2 else "%d replies" % k, name))
        return ok("Pasted into %s: %d answer%s inside the %s. Press Enter there to send it."
                  % (name, n, "" if n == 1 else "s", "reply" if k < 2 else "%d replies" % k))

    def quote_load(self):
        """The ":" reply's lists as the last run left them (LIST: {session id: list}), so a restart (a reinstall)
        keeps what each session had selected; none when there are none. A file of the one machine-wide list kept
        before 2026-11-20 holds no "lists" and is not read back (its selections have no session)."""
        q = self.quote_mod
        d = q.load(q.LIST) if q else None
        lists = {}
        for sid, lst in ((d.get("lists") if isinstance(d, dict) else None) or {}).items():
            try:
                items = [{"n": int(i["n"]), "seq": i.get("seq"), "at": float(i["at"]), "text": str(i["text"]),
                          "more": int(i.get("more") or 0)} for i in lst["items"]]
                if items:
                    lists[str(sid)] = {"gen": int(lst["gen"]), "name": lst.get("name"), "added": lst.get("added"),
                                       "next": max(int(lst.get("next") or 1), items[-1]["n"] + 1), "items": items}
            except (KeyError, TypeError, ValueError, AttributeError):
                pass
        return lists

    def quote_poll(self, front):
        """Keeps the ":" reply's numbered lists, one per session (quote-reply.py, the UserPromptSubmit hook, reads its
        own session's from LIST), while the strip is switched on, the keeper is on and the panel shows (else they are
        empty and "off", and a ":" prompt quotes the clipboard itself). Every new text clipboard joins the list of the
        session it was selected in (copied_in(): the window Windows Terminal names as the clipboard's owner, and the
        session whose name that window's title shows), as 1, 2, 3, ...; a copy that cannot be tied to exactly one
        session joins no list. Not listed either: no text, a password manager's private format, the same text as that
        list's last entry, and what was on the clipboard when the lists went live (copied while nobody watched). A
        prompt in a session (the hook writes its reset record, with the list's generation and its highest number)
        empties that session's list only. The reply window marks the list of the session it shows. The clipboard is
        opened only when its sequence number moved (well under a millisecond, once per copy); a clipboard another
        program still holds is read on a later turn. True when the lists changed."""
        q = self.quote_mod
        if not q:
            return False
        with self.qlock:
            return self.quote_turn(q, front)

    def quote_turn(self, q, front):
        lists, now, changed = self.qlists, time.time(), False
        for sid in list(lists):  # a prompt submitted in that session: its hook wrote a reset record
            path = q.reset_path(sid)
            try:
                m = os.stat(path).st_mtime
            except OSError:
                m = None
            if m != self.qreset.get(sid):
                self.qreset[sid] = m
                if m is not None and q.apply_reset(lists, sid, q.load(path)):
                    changed = True
        # the lists show in the reply window, so none while the sign-up gate keeps it away
        live = self.reply_on and self.keeping() and self.visible and not getattr(self, "gated", False)
        if not live:
            self.quote_seq = None
            if self.quote_on or lists:
                self.quote_on = False
                lists.clear()
                changed = True
        else:
            if not self.quote_on:
                self.quote_on, changed = True, True
                self.quote_seq = q.seq()  # on the clipboard before the lists went live: no telling where it was made
            n = q.seq()
            if n != self.quote_seq and user32.IsClipboardFormatAvailable(PASTE_MARK):
                self.quote_seq = n  # the paste key's own clipboard (a path, or the user's put back): no passage
            elif n != self.quote_seq:
                n, text, private = q.clip(tries=1)
                owner = user32.GetClipboardOwner()
                owner = owner and (user32.GetAncestor(owner, 3) or owner)  # GA_ROOTOWNER, as window_of() gives
                if private is not None and q.seq() == n:  # else another copy came meanwhile: read on the next turn
                    self.quote_seq = n
                    p = q.passage(text) if text and not private else None
                    o = p and copied_in(owner, window_title(owner), self.quote_before, self.sessions,
                                        lambda o: window_of(o["pid"]))
                    if o and q.add(lists, o["id"], o["name"], n, p[0], p[1], now):
                        changed = True
            self.quote_before = front
        if changed:
            self.quote_save()
        return changed

    def quote_save(self):
        """Writes the lists for the hook (whole, swapped in)."""
        try:
            self.quote_mod.write_json(self.quote_mod.LIST, {"on": self.quote_on, "mutex": MUTEX, "lists": self.qlists})
        except OSError:
            pass  # the hook then reads the last lists written; the next change writes again

    # ----- dragging the strip and the reply window -----
    def strip_press(self, who="strip"):
        """A press anywhere on the strip (who "strip") or on the reply window's head ("reply"). Returns its number,
        which the page hands back with strip_release()."""
        d = self.strip_drag
        if d and d["thread"].is_alive():
            return d["n"]
        d = {"n": (d["n"] + 1) if d else 1, "moved": False, "who": who}
        d["thread"] = threading.Thread(target=self.strip_follow, args=(d,), daemon=True)
        self.strip_drag = d
        d["thread"].start()
        return d["n"]

    def band_places(self, who, box, s):
        """What the dragged window (who, at box (left, top, right, bottom) at the press) may settle on, for snap():
        (places, xs, ys) in screen pixels. places: its own first place ("home": the strip by its top-right corner,
        the reply window by its top-left), whatever size it has now. Lines: the work area's four edges and the
        panel's edge (SHOT_GAP left of the column docked on the right, its strip's foot docked on top), all of the
        display the window starts on. Nothing of the other window: each settles on its own."""
        gap = int(round(SHOT_GAP * s))
        home = self.band_rects(who, **band_first(who)).get(who)
        places = []
        if home:
            if who == "strip":
                places.append({"name": "home", "to": (home[0], home[1]), "how": "tr", "w": home[2]})
            else:
                places.append({"name": "home", "to": (home[0], home[1]), "how": "tl"})
        wa = self.work_area((box[0], box[1], box[2] - box[0], box[3] - box[1]))
        xs = [(wa.left, "l"), (wa.right, "r")]
        ys = [(wa.top, "t"), (wa.bottom, "b")]
        if self.hwnd and self.visible:
            r = wt.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            if self.opts.get("dock") == "top":
                ys.append((self.strip_anchor(home=True)[1], "t"))
            else:
                xs.append((r.left - gap, "r"))
        return places, xs, ys

    def drop_state(self, who, name, x, y, box):
        """The state that settles a drop of that window (snap()'s name and its top-left x, y; box (left, top, right,
        bottom) at the press): near its first place ("home"), its first place AND its first size (band_first()); else its
        own place there (the reply window's top-left, the strip's top-right corner), its size as it is."""
        if name == "home":
            return band_first(who)
        if who == "reply":
            return {"reply_at": (x, y)}
        return {"strip_at": (x + box[2] - box[0], y)}

    def strip_follow(self, d):
        """While the button is held: once the pointer has gone SHOT_MOVE px, the dragged window (d["who"]: the strip,
        a press anywhere on it, or the reply window, a press on its head) moves with it, alone (moved with
        SWP_NOACTIVATE, so the keyboard stays where it was). Let go, it settles where snap() says (the magnet: SNAP
        logical px from its first place, where it takes its first place and first size; else a work-area or panel
        edge; none with Alt held), gliding there in 160 ms, and that place is kept in claude-plus.local.json
        (band_save()); while the drag is near its first place, the first place and size are outlined (home_mark())."""
        button = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: the primary button
        who = d.get("who", "strip")
        hwnd = self.strip_hwnd if who == "strip" else self.reply_hwnd
        # the window whenever it shows; never asked of reply_now, which the end of every drag clears until the poll
        # loop places it again: a press in that gap moved nothing (2026-12-04)
        if not (hwnd and user32.IsWindowVisible(hwnd)):
            return
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        box = (r.left, r.top, r.right, r.bottom)
        size = (box[2] - box[0], box[3] - box[1])
        s = self.scale((box[0], box[1]) + size)
        far, t = (SHOT_MOVE * s) ** 2, SNAP * s
        places = xs = ys = None  # measured once, when the drag starts to move
        p0, pt = wt.POINT(), wt.POINT()
        user32.GetCursorPos(ctypes.byref(p0))
        near, dx, dy = None, 0, 0
        held = True
        while held:
            # the button first, the pointer after: a release seen late still lands where the pointer was let go
            held = bool(user32.GetAsyncKeyState(button) & 0x8000)
            user32.GetCursorPos(ctypes.byref(pt))
            dx, dy = pt.x - p0.x, pt.y - p0.y
            if not d["moved"] and dx * dx + dy * dy >= far:
                d["moved"] = True
                self.view_close()
                places, xs, ys = self.band_places(who, box, s)
            if d["moved"]:
                user32.SetWindowPos(hwnd, 0, box[0] + dx, box[1] + dy, 0, 0, 0x0001 | 0x0004 | 0x0010)
                free = bool(user32.GetAsyncKeyState(VK_ALT) & 0x8000)
                name = None if free else snap((box[0] + dx, box[1] + dy) + size, places, [], [], t)[0]
                if name != near:
                    near = name
                    self.home_mark(self.band_rects(who, **band_first(who)) if name and held else None, who)
            if held:
                time.sleep(0.01)
        if not d["moved"]:
            return
        self.home_mark(None)
        drop = (box[0] + dx, box[1] + dy) + size
        if user32.GetAsyncKeyState(VK_ALT) & 0x8000:
            name, x, y = None, drop[0], drop[1]  # Alt held: no magnet, only kept in the work area
        else:
            name, x, y = snap(drop, places, xs, ys, t)
        state = self.drop_state(who, name, x, y, box)
        to = self.band_rects(who, **state).get(who)  # where strip_rect() settles it: in the work area
        self.glide_home([(hwnd, drop, to)])
        if to:  # the settled place is kept, so the next drag starts from what shows
            if state.get("strip_at"):
                state["strip_at"] = (to[0] + to[2], to[1])
            if state.get("reply_at"):
                state["reply_at"] = tuple(to[:2])
        for k, v in state.items():
            setattr(self, k, v)
        self.band_save()
        self.strip_seen = -1  # the poll loop places it again: pulled back onto the screen if let go off it
        self.reply_now = None

    def band_rects(self, who, **state):
        """{who: (x, y, w, h)} in screen pixels: where the strip (who "strip") or the reply window ("reply") stands
        with the state given (strip_at, strip_want, reply_at, reply_want) in place of the current one, at the size it
        would have there (strip_rect(), reply_place()); {} when it would not show. Nothing is moved."""
        keep = {k: getattr(self, k) for k in state}
        keep["reply_box"] = self.reply_box
        try:
            for k, v in state.items():
                setattr(self, k, v)
            if who == "strip":
                rect = self.strip_rect(len(self.strip_items))[0]
            else:
                box = self.reply_box_at()
                rect = self.reply_place(box) if box else None
        finally:
            for k, v in keep.items():
                setattr(self, k, v)
        return {who: rect} if rect else {}

    def home_mark(self, homes, who=None):
        """The outline of the first place and first size a drag would settle on (band_rects()) while it is near
        enough to snap; None hides it. who: the window being moved; only its own outline is drawn."""
        mark = getattr(self, "homemark", None)
        if mark:
            if homes and who is not None:
                homes = {k: v for k, v in homes.items() if k == who}
            try:
                mark.mark(list(homes.values()) if homes else None, self.scale())
            except Exception:
                pass

    def glide_home(self, moves):
        """moves: [(hwnd, (x, y, w, h) where it was let go, rect where it settles)]: each window glides there in
        160 ms, easing out (as the column to its dock), its size too when that changes (the first size, near its
        first place: put(), so its rounded region comes before each size); at once when Windows animations are off.
        A window already there stays put. The poll loop then places it exactly."""
        moves = [m for m in moves if m[0] and m[2] and tuple(m[1]) != tuple(m[2])]
        steps = 8 if animations_on() else 0
        for i in range(1, steps + 1):
            t = 1 - (1 - i / steps) ** 3
            for hwnd, a, b in moves:
                x, y, w, h = (int(round(p + (q - p) * t)) for p, q in zip(a, b))
                if (a[2], a[3]) == (b[2], b[3]):
                    user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # NOSIZE|NOZORDER|NOACTIVATE
                else:
                    put(hwnd, 0, x, y, w, h, 0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE
            time.sleep(0.02)

    def strip_release(self, n):
        """The page's release: True when press n became a drag (then the page fires no click)."""
        d = self.strip_drag
        if not d or d["n"] != n:
            return False
        d["thread"].join(2)
        return d["moved"]

    # ----- the large preview -----
    def feed_view(self, items):
        """The preview holds the strip's pictures at full size, decoded, so one shows at once on a click; only a new
        or changed file is sent."""
        if not self.view_ready:
            return
        data, sent = [], {}
        for i in items:
            try:
                st = os.stat(i["path"])
                k = (i["path"], st.st_size, st.st_mtime)
            except OSError:
                continue
            d = {"at": i["at"], "name": os.path.basename(i["path"]), "pin": i["pin"], "num": i["num"]}
            if self.view_sent.get(i["at"]) != k:
                d["src"] = full_src(i["path"])[0]
            sent[i["at"]] = k
            data.append(d)
        self.view.evaluate_js("shotView.update(%s)" % json.dumps(data))
        self.view_sent = sent
        if self.view_at is not None and self.view_at not in sent:
            self.view_close()

    def view_toggle(self, at):
        """A click on a strip picture: shown large, or closed when it is the one already shown."""
        if self.view_at == at:
            self.view_close()
        else:
            self.view_show(at)

    def view_show(self, at):
        """The picture at up to its own size, in the largest free part of the strip's screen beside the strip (above,
        below, left or right of it), so it never covers the strip. Topmost, never activated: a popup the user just
        opened, which closes on any press outside it and the strip, so it never stays over a window the user turned
        to. While it has notes or Add Note is on, a foot of VIEW_FOOT under the picture (and at least VIEW_MIN_H in
        all); the same picture laid out again (the foot came or went) keeps its top left corner where it can."""
        item = next((i for i in self.strip_items if i["at"] == at), None)
        if not item or not self.view_ready or not self.strip_now:
            return
        iw, ih = pic_size(item["path"])
        if not iw or not ih:
            return
        again = self.view_at == at
        if not again:
            self.view_keys(False, layout=False)  # another picture: Add Note starts off, the keyboard goes back
        shots = getattr(self, "shots", None)
        notes = shots.notes_of(at) if shots else []
        foot = bool(notes) or self.view_typing
        s = self.scale(self.strip_now)
        sx, sy, sw, sh = self.strip_now
        wa = self.work_area(self.strip_now)
        m, head, pad = int(round(VIEW_MARGIN * s)), (VIEW_HEAD + (VIEW_FOOT if foot else 0)) * s, VIEW_PAD * s
        L, T, R, B = wa.left + m, wa.top + m, wa.right - m, wa.bottom - m
        best = None
        for l, t, r, b in ((L, T, R, sy - m), (L, sy + sh + m, R, B), (L, T, sx - m, B), (sx + sw + m, T, R, B)):
            bw, bh = r - l - 2 * pad, b - t - head - pad
            if bw > 0 and bh > 0:
                f = min(bw / iw, bh / ih, 1.0)
                if not best or f > best[0]:
                    best = (f, l, t, r, b)
        if not best:
            return
        f, l, t, r, b = best
        zoom = fit_zoom(s, (VIEW_MIN_W, None), (r - l, 0))  # its head needs VIEW_MIN_W: drawn smaller when it has not
        if zoom < 1:
            s *= zoom
            head, pad = (VIEW_HEAD + (VIEW_FOOT if foot else 0)) * s, VIEW_PAD * s
            f = min((r - l - 2 * pad) / iw, (b - t - head - pad) / ih, 1.0)
        self.zoom("view", self.view, zoom)
        w = min(max(int(iw * f + 2 * pad), int(VIEW_MIN_W * s)), r - l)
        h = int(ih * f + head + pad)
        if foot:
            h = min(max(h, int(VIEW_MIN_H * s)), b - t)
        x, y = l + (r - l - w) // 2, t + (b - t - h) // 2
        if again and self.view_rect:
            x, y = min(max(self.view_rect[0], l), r - w), min(max(self.view_rect[1], t), b - h)
        with self.view_lock:
            self.view_at, self.view_foot, self.view_rect = at, foot, (x, y, w, h)
            if not self.view_watch:  # watching before it shows, so an Esc right away already closes it
                self.view_watch = Outside(self.view_close, (self.view_hwnd, self.strip_hwnd), self.view_has_keys)
            self.view.evaluate_js("shotView.show(%s, %s)" % (json.dumps(at), json.dumps({"notes": notes, "foot": foot})))
            # rounded as the panel, the strip and the Reply window (HALO_RADIUS, the cards' --r-card, at this scale)
            user32.SetWindowRgn(self.view_hwnd, round_region(w, h, corner_radius(w, h, s), (1, 1, 1, 1)), True)
            put(self.view_hwnd, -1, x, y, w, h, 0x0010 | 0x0040)  # topmost, shown, not activated
        self.strip.evaluate_js("shotStrip.open(%s)" % json.dumps(at))

    def view_delete(self, at):
        """Delete on the preview: the file, wherever it is now (the Desktop or a project), goes to the Recycle Bin,
        never deleted for good, and without asking, as the Recycle Bin is the undo. The preview closes and the
        strip fills up with the next older screenshot. A file already gone only leaves the strip. False when the
        Recycle Bin refused it (the preview then stays)."""
        shots = getattr(self, "shots", None)
        if not shots:
            return False
        p = shots.path(at)
        if p and not (recycle([p]) and not os.path.exists(p)):
            return False
        shots.drop(at)  # the poll loop redraws the strip at once (Shots.version)
        self.view_close()
        return True

    def view_close(self):
        """Hides the preview: Esc, a click on it or outside it, a second click on its picture, Open, Delete, a
        drag."""
        with self.view_lock:
            if self.view_at is None:
                return
            self.view_closed, self.view_at = (self.view_at, time.time()), None  # save_restore() may count it open
            user32.ShowWindow(self.view_hwnd, 0)  # SW_HIDE
            watch, self.view_watch = self.view_watch, None
            self.view_rect = None
        if watch:
            watch.stop()
        self.view.evaluate_js("shotView.hide()")  # an open note's field keeps its words and is handed over first
        self.view_keys(False, layout=False)
        self.strip.evaluate_js("shotStrip.open(null)")

    # ----- numbered notes on the preview's picture (memory/shot-notes.md) -----
    def view_has_keys(self):
        """For Outside's Esc: the preview has the keyboard itself now (Add Note on, it the foreground window)."""
        return bool(self.view_typing and self.view_hwnd and user32.GetForegroundWindow() == self.view_hwnd)

    def view_keys(self, on, layout=True):
        """Add Note on: the preview may take the keyboard, so a note can be typed. pywebview re-adds
        WS_EX_NOACTIVATE whenever the window is activated while its `focus` is False, so both change: focus True and
        the style cleared; a click on the picture then activates it as any window. Off (Add Note off, another
        picture, the preview closed): never activated again, and when it has the keyboard now, the window that had it
        before gets it back (give_back()). layout: the preview laid out again when its foot comes or goes. Returns
        {"foot": the foot shows}."""
        hwnd = self.view_hwnd
        if not hwnd:
            return {"foot": False}
        with self.view_lock:
            if on and not self.view_typing:
                fg = user32.GetForegroundWindow()
                self.view_back = fg if fg and fg != hwnd else None
                self.view.focus = True
                user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) & ~0x08000000)
                self.view_typing = True
            elif not on and self.view_typing:
                self.view_typing = False
                self.float_style(hwnd)
                self.view.focus = False
                back, self.view_back = self.view_back, None
                if user32.GetForegroundWindow() == hwnd:
                    give_back(back)
        shots = getattr(self, "shots", None)
        at = self.view_at
        foot = self.view_typing or bool(at is not None and shots and shots.notes_of(at))
        if layout and at is not None and foot != self.view_foot:
            self.view_show(at)
        return {"foot": foot}

    def view_take_keys(self):
        """A note's field opened (a number pressed) while the preview does not have the keyboard: it takes it, and
        the page inside it too. Only while Add Note is on."""
        hwnd = self.view_hwnd
        if not (hwnd and self.view_typing and self.view_at is not None):
            return False
        took = take_keys(hwnd)
        focus_page(self.view)
        return took

    def view_notes(self, at, notes):
        """The preview's notes for picture `at` as they stand (typed, changed or deleted), kept at once (Shots.put_notes:
        shot-notes.json, its backups). The preview laid out again when its foot comes or goes."""
        shots = getattr(self, "shots", None)
        if not shots:
            return {"foot": self.view_typing}
        try:
            shots.put_notes(at, notes if isinstance(notes, list) else [])
        except Exception as e:
            shots.log("notes not kept", at, repr(e))
        foot = self.view_typing or bool(shots.notes_of(at))
        if self.view_at == at and foot != self.view_foot:
            self.view_show(at)
        return {"foot": foot}

    def view_sessions(self):
        """The sessions the preview's notes may go to: the open ones with a terminal to paste into (not a headless run),
        named as their cards; shown: the one the Reply window shows, the first choice."""
        out = [{"sid": s["id"], "name": s.get("name") or s.get("title") or "Claude Code"} for s in self.sessions
               if s.get("status") and s.get("pid") and not s.get("headless")]
        return {"list": out, "shown": getattr(self, "reply_sid", None)}

    def view_send(self, at, sid, notes):
        """Send to Session on the preview: the marked copy (numbers and boxes drawn on a copy, never on the picture)
        and the numbered notes, in the one paste of a reply's Send (its guard against an open question, the terminal
        in front, never Enter: reply_send()). The preview closes first, so the topmost window never stands over the
        terminal; a refusal shows it again with the reason where Send was pressed."""
        shots = getattr(self, "shots", None)
        if not shots:
            return err("The screenshot keeper is off, so there is nothing to send.")
        try:
            shots.put_notes(at, notes if isinstance(notes, list) else [])
            m = shots.marked(at)
        except Exception as e:
            shots.log("marked copy failed", at, repr(e))
            return err("The picture could not be read, so nothing was pasted. Its notes are kept.")
        if not m:
            return err("Add a note first: press Add Note, then click the picture.")
        n = len(shots.notes_of(at))
        shots.log("send notes", at, "notes %d" % n)
        self.view_close()
        r = self.reply_send(str(sid), [], raw=m[1], what="the picture with its %d note%s" % (n, "" if n == 1 else "s"),
                            pics=[at])  # the marked copy's number is this picture's
        if r.get("err"):
            self.view_show(at)
            r = dict(r, t=r["t"].replace("Use Copy.", "Use Copy with Notes.")
                     .replace("your answers are still here", "your notes are kept"))
        return r

    def view_copy_notes(self, at, notes):
        """Copy with Notes: the notes as text with the marked copy's path, and the marked copy as a picture, on one
        clipboard (Shots.copy_notes())."""
        shots = getattr(self, "shots", None)
        if not shots:
            return False
        try:
            shots.put_notes(at, notes if isinstance(notes, list) else [])
        except Exception:
            pass
        return shots.copy_notes(at)

    def keep_notes(self):
        """As the panel quits: what was typed in a note in the last 300 ms, which the preview has not handed over yet
        (shotView.pending()), is kept now, as keep_typed() keeps the Reply window's."""
        shots = getattr(self, "shots", None)
        if not (shots and self.view_ready):
            return
        try:
            v = self.view.evaluate_js("JSON.stringify(shotView.pending())")
            for a in json.loads(v) if isinstance(v, str) else []:
                shots.put_notes(a.get("at"), a.get("notes") or [])
        except Exception:
            pass
        try:
            shots.flush_notes()
        except Exception:
            pass

    def turn_start(self, s, turns):
        """When the session's current turn began, in ms since the epoch, for the timer on a working card; None out of
        a turn. Claude Code stamps statusUpdatedAt at each status change and leaves it alone while a turn runs, so a
        change to busy is the turn's start. A question inside the turn (status "waiting", or waitingFor) changes the
        stamp twice: the session keeps its start while it asks and when it works again after a read that saw it
        asking, so the timer runs on through the answer. A new stamp on a working session seen working at the last
        read means an end missed between two reads: a new turn. Without a stamp (older Claude Code), the first read
        that saw it working stands in."""
        if s["status"] not in ("busy", "waiting"):
            return None
        t, since, ask = self.turns.get(s["id"]), s.get("since"), bool(s.get("waiting"))
        if not t or (since != t["since"] and not t["ask"] and not ask):
            t = {"start": since or int(time.time() * 1000)}
        t["since"], t["ask"] = since, ask
        turns[s["id"]] = t
        return t["start"]

    def peek(self, sid):
        """What the opened card shows for one session, read now for the card under the pointer only: the running
        work grouped by the prompt the user typed that started it, newest prompt first, each group {"prompt": its
        text (None when it was not found), "last": whether it is the session's last prompt, "bg": [{"kind", "what",
        "since" ms, and for a Workflow's agent "wf" and "flow"}] oldest first, as arrange() numbers them}. The last prompt comes first, with no work when it started none still running;
        work whose prompt was not found comes last. None for a session not in the list."""
        s = next((x for x in self.sessions if x["id"] == sid), None)
        if not s:
            return None
        c = self.peeks
        out, groups, last = {"id": sid, "groups": []}, {}, None
        try:
            last = last_prompt(s["path"], c.setdefault("last", {}))
        except OSError:
            pass
        if last:
            groups[last["id"]] = {"prompt": last["text"], "last": True, "at": float("inf"), "bg": []}
        work = list(s.get("bg") or []) if s["status"] else []
        run = self.live.get(sid) or {}
        if s["status"] and run.get("pid"):
            started = (run.get("started") or 0) / 1000.0
            if not started:
                b = born(run["pid"])
                started = (b - FT_EPOCH) / 1e7 if b else time.time()
            try:
                cmds = bg_commands(s["path"], started - 1, c.setdefault("commands", {}))
                if cmds and late_child(int(run["pid"]), started, procs()):
                    work += cmds
            except OSError:
                pass
        agents = [w for w in work if w["kind"] == "subagent" and w.get("file")]
        trig = c.setdefault("trig", {})
        for w in sorted(work, key=lambda w: w.get("since") or 0):
            p = None
            try:
                if w["kind"] == "subagent":
                    p = agent_trigger(s["path"], w, trig)
                elif w["kind"] == "run" and w.get("since"):
                    p = run_trigger(s["path"], w, agents, trig)
                elif w.get("use"):
                    p = settled(("use", s["path"], w["use"]), s["path"], call_of(w["use"]), trig)
            except (OSError, KeyError, TypeError, ValueError):
                p = None
            g = groups.setdefault(p and p["id"], {"prompt": p and p["text"], "last": False,
                                                  "at": p["at"] if p else float("-inf"), "bg": []})
            g["bg"].append({"kind": w["kind"], "what": w.get("what") or "", "wf": w.get("wf"),
                            "since": int(w["since"] * 1000) if w.get("since") else None})
        flows = c.setdefault("flow", {})
        out["groups"] = [{"prompt": g["prompt"], "last": g["last"], "bg": arrange(g["bg"], s["path"], sid, flows)}
                         for g in sorted(groups.values(), key=lambda g: -g["at"])]
        return out

    def col_up(self):
        """The column's page has loaded (as strip_up): its window is looked up only now."""
        self.col_hwnd = own_window(COL_TITLE, visible=False)
        if self.col_hwnd:
            self.float_style(self.col_hwnd)
            self.col_ready = True

    def column(self, sid, top):
        """The column of every piece of work running in one session, opened by its card's "and n more" on the right
        dock: left of the panel, its top at the card's (top: css px in the panel's page), as tall as its rows up to
        COL_BELOW above the work area's bottom (then it scrolls inside). Shown topmost and never activated."""
        if not self.col_ready or not self.hwnd or self.opts["dock"] == "top" or not self.visible:
            return
        d = self.peek(sid)
        groups = [g for g in (d or {}).get("groups") or [] if g["bg"]]
        if not groups:
            return self.column_off()
        with self.col_lock:
            need = self.col.evaluate_js("col.fill(%s)" % json.dumps(groups)) or 0
            s = self.scale()
            r, pt = wt.RECT(), wt.POINT(0, 0)
            user32.GetWindowRect(self.hwnd, ctypes.byref(r))
            user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
            y = pt.y + int(round(top * s))  # the card's top, in the panel's page
            wa = self.work_area((r.left - 1, y, 1, 1))
            zoom = fit_zoom(s, (COL_W, COL_MIN), (r.left - wa.left, wa.bottom - wa.top))  # smaller only when short of room
            self.zoom("col", self.col, zoom)
            s *= zoom
            w = int(round(COL_W * s))
            x = r.left - w
            y = max(wa.top, min(y, wa.bottom - int(round(COL_MIN * s))))  # a card near the bottom: room for a few rows
            h = max(1, min(int(math.ceil(float(need) * s)), wa.bottom - int(round(COL_BELOW * s)) - y))
            if not self.col_shown:
                self.wake(self.col_hwnd, True)
                self.col_shown = True
            rr = int(round(28 * s))
            user32.SetWindowRgn(self.col_hwnd, gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, rr, rr), True)
            user32.SetWindowPos(self.col_hwnd, -1, x, y, w, h, 0x0010 | 0x0040)  # topmost, shown, not activated

    def column_off(self):
        if not self.col_hwnd:
            return
        with self.col_lock:
            if user32.IsWindowVisible(self.col_hwnd):
                user32.ShowWindow(self.col_hwnd, 0)  # SW_HIDE
            try:
                self.col.evaluate_js("col.reset()")
            except Exception:
                pass

    def bg_start(self, s, seen):
        """When an open session's background work began, in ms since the epoch, for the timer on a card that shows as
        working because of it: the start of the oldest child run or subagent still running (a run's own process
        creation time, an agent's transcript creation time; see child_runs() and subagents()). None when nothing
        runs. Work without a start of its own falls back as the turn timer does: the first read that saw the
        session's background work stands in."""
        bg = (s.get("bg") or []) + (s.get("agents") or [])
        if not s["status"] or not bg:
            return None
        first = seen[s["id"]] = self.bg_seen.get(s["id"]) or int(time.time() * 1000)
        known = [int(w["since"] * 1000) for w in bg if w.get("since")]
        return min(known) if len(known) == len(bg) else min(known + [first])

    def state(self):
        lim, now, hours = read_limits(), time.time(), headless_hours()
        credit = credit_view(self.sessions, now)
        leads, models = lead_of(self.sessions, now)
        turns, seen, warn, keep = {}, {}, cache_warning_on(), keepalive_on()
        carried = continued(self.sessions)  # one card for a session and the background one that goes on with it
        end, mtime, other = self.login_file()
        stopped = {s["id"]: self.card_signin(s, now, end, mtime, other) for s in self.sessions if s.get("signin")}

        def usage(v, fmt):
            try:
                if v and float(v.get("resets_at")) > now:  # past its reset, the figure is stale
                    return {"pct": v.get("used_percentage"),
                            "note": time.strftime(fmt, time.localtime(float(v["resets_at"])))}
            except (TypeError, ValueError):
                pass
            return None
        out = {"sessions": [{"id": s["id"], "title": s["title"], "folder": s["folder"], "path": where_of(s),
                             "status": s["status"], "waiting": bool(s["status"] and s.get("waiting")),
                             "ctx": s.get("ctx"), "hidden": s["id"] in self.hidden, "turn": self.turn_start(s, turns),
                             "bgSince": self.bg_start(s, seen),
                             "here": (here := folder_exists(s, True)), "away": None if here else away_of(s),
                             "keep": keep_offer(s) if here else None,  # here: once per session (left to right)
                             "distro": s["distro"], "age": ago(s["at"]),
                             "headless": s.get("headless", False),
                             "cache": cache_view(s, now, self.kept.get(s["id"]), keep, warn, s["id"] in self.returns)
                             if (warn or keep) and not stopped.get(s["id"]) else None,  # its words say why instead
                             "signin": stopped.get(s["id"]),
                             "via": (self.returns.get(s["id"]) or {}).get("via"),
                             "viaOpen": bool((self.returns.get(s["id"]) or {}).get("open")),
                             "credit": credit.get(s["id"]), "lead": s["id"] in leads,
                             "bg": [{"kind": w["kind"], "what": w["what"], "for": lasted(w["since"])} for w in s.get("bg", [])],
                             "agents": [{"name": a["name"], "since": int(a["since"] * 1000), "runs": a.get("runs", 1)}
                                        for a in s.get("agents", [])] if s["status"] else [],
                             **self.fresh_view(s)}
                            for s in self.sessions if shown(s, now, hours) and s["id"] not in carried],
               "limits": {"five_hour": usage(lim.get("five_hour"), "%H:%M"),
                          "seven_day": usage(lim.get("seven_day"), "%a %H:%M"),
                          "hide5h": not five_hour_window(lim)},
               "scanned": self.scanned, "error": self.error or self.update_note, "repair": self.repair_view(now), "dbl": user32.GetDoubleClickTime(),
               "claude": self.claude_status, "strip": self.strip_on if self.keeping() else None,
               "reply": self.reply_on if self.keeping() and self.reply_mod else None,
               "update": self.update_view(now), "about": self.about_view(), "sizes": self.sizes_view(),
               "bugs": self.bugs_view(), "servers": self.servers_view(),
               "signin": self.signin_view(now, end, mtime, other)}
        out["spend"] = spend_of(credit, now)  # the spending section above Status, or None
        out["paste"] = self.paste_view()  # the mascot's "Pasted. Press Enter" bubble, or None
        out["models"] = models  # its lines on which model did the work in Opus lead sessions, or None
        self.turns = turns  # only the sessions in a turn now: one that left its turn starts afresh next time
        self.bg_seen = seen
        return out

    def watch_servers(self):
        """The local servers, sampled on a thread of their own: every SERVERS_OPEN while their section is open, else
        every SERVERS_EVERY (enough for the idle evidence, a millisecond each), and at once when asked (srv_wake)."""
        if not self.servers:
            return
        guard = LoopGuard("servers", SERVERS_EVERY)
        while True:
            with guard:
                fresh = self.srv_wake.is_set()
                self.srv_wake.clear()
                self.servers.sample(self.session_pids(), fresh_wsl=fresh)
                self.push()
                self.srv_wake.wait(SERVERS_OPEN if self.srv_open else SERVERS_EVERY)

    def session_pids(self):
        """Claude Code's open sessions: never listed as servers, never closed from there."""
        return {s["pid"] for s in self.sessions if s.get("status") and s.get("pid")}

    def servers_view(self):
        if not getattr(self, "servers", None):
            return None
        v = self.servers.view(time.time(), self.opts.get("servers_keep") or [], srv_idle_minutes() * 60)
        v["open"] = self.srv_open
        ports = {r.get("port") for r in v.get("rows") or []}
        for port in [p for p in self.notes_unknown if p not in ports]:  # the server is gone: so is the question
            self.notes_unknown.pop(port, None)
        for r in v.get("rows") or []:
            r["notes"] = self.notes_state(r.get("port"))  # a WSL server's page opens in Windows' browser too
        return v

    # Page Notes opened and closed from Field Agents (memory/page-notes.md § Opened from Field Agents)

    def notes_sessions(self, folder):
        """The open sessions a toolbar on a page of the server run in `folder` may send to: those whose folder is that
        folder or holds it, with a terminal to paste into (not a headless run). Their names as the cards show them."""
        if not folder or ":" not in folder[:3] and not folder.startswith("\\\\"):
            return []
        out = []
        for s in self.sessions:
            if s.get("status") and s.get("pid") and not s.get("headless") and in_folder(folder, where_of(s)):
                out.append({"sid": s["id"], "name": s.get("name") or s.get("title") or "Claude Code"})
        return out

    def notes_state(self, port):
        """A Page Notes button's state for the server on `port`: "busy" (opening now), "open" (a toolbar on its page is
        connected), "unknown" (pressed, but the page never answered: its rules may block the connection), "closed";
        None without the Hub."""
        hub = NOTES["hub"]
        if not hub or not NOTES["srv"] or not port:
            return None
        if port in self.notes_busy:
            return "busy"
        if hub.open_ports().get(port):
            return "open"
        return "unknown" if port in self.notes_unknown else "closed"

    def notes_head(self, s):
        """The Reply window's Page Notes button for session s: the servers run in its folder, each with its state."""
        if not NOTES["hub"] or not NOTES["srv"] or not getattr(self, "servers", None):
            return None
        rows = (self.servers.view(time.time(), [], 0) or {}).get("rows") or []
        here = where_of(s)
        return {"ports": [{"port": r["port"], "name": r.get("name") or "", "state": self.notes_state(r["port"])}
                          for r in rows if not r.get("wsl") and r.get("port") and in_folder(r.get("folder"), here)]}

    def notes_changed(self):
        """A toolbar came or went (the Hub, on its server's thread): the buttons follow."""
        hub = NOTES["hub"]
        for port in list(self.notes_unknown):
            if hub and hub.open_ports().get(port):
                self.notes_unknown.pop(port, None)
        self.push()
        self.events.put("reply-head")

    def notes_toggle(self, port, sid=None):
        """A Page Notes button, in a server's row or (sid) in the Reply window's head for the session shown. With a
        toolbar connected on that server's pages it closes them (their notes stay in the page). Else it brings up the
        server's tab in Chrome or Edge, opening the page in the default browser when none shows it, and presses the
        person's own Page Notes bookmark there (agent-panel-notes.py press()), with a token set aside for the toolbar
        that bookmark loads, bound to that server and the sessions it may send to. {"t", "err", "copy"}: copy, the
        line offers Copy the Bookmark."""
        mod, hub = NOTES["mod"], NOTES["hub"]
        if not mod or not hub or not NOTES["srv"]:
            return err(NOTES["why"] or "Page Notes is not running. Restart Field Agents.")
        try:
            port = int(port)
        except (TypeError, ValueError):
            return err("That server is not known.")
        if hub.open_ports().get(port):
            hub.close(port)
            gone = wait_for(lambda: not hub.open_ports().get(port), NOTES_CLOSE_WAIT)
            self.notes_unknown.pop(port, None)
            self.notes_changed()
            if not gone:
                return err("Page Notes on localhost:%d did not answer. Close it with × on the page." % port)
            return ok("Closed Page Notes on localhost:%d. Your notes stay in the page." % port)
        if port in self.notes_busy:
            return err("Page Notes is already opening on localhost:%d." % port)
        rows = ((self.servers.view(time.time(), [], 0) if getattr(self, "servers", None) else None) or {}).get("rows")
        row = next((r for r in rows or [] if r.get("port") == port), None)
        if not row:
            return err("Nothing is running on localhost:%d now." % port)
        if sid:
            s = self.find(sid)
            who = [{"sid": s["id"], "name": s.get("name") or s.get("title") or "Claude Code"}] if s and \
                s.get("status") and s.get("pid") and not s.get("headless") else []
        else:
            who = self.notes_sessions(row.get("folder"))
        hub.expect(port, who)
        self.notes_busy[port] = time.time()
        self.notes_changed()
        try:
            r = mod.press(port, open_url=os.startfile, front=bring_front)
        except Exception as e:
            r = {"ok": False, "why": "failed: %s" % type(e).__name__}
        append_log(PANEL_LOG, "page notes press: %s" % json.dumps({k: r.get(k) for k in ("ok", "why", "how", "ms")}))
        try:
            if r.get("ok"):
                if wait_for(lambda: hub.open_ports().get(port), NOTES_OPEN_WAIT):
                    self.notes_unknown.pop(port, None)
                    return ok("Page Notes is open on localhost:%d." % port)
                self.notes_unknown[port] = time.time()
                return err("Pressed Page Notes on localhost:%d, but the page did not answer. If it shows a message, "
                           "the page's security rules block Field Agents: Copy still works there." % port)
            return notes_refusal(r.get("why"), r.get("how"), port)
        finally:
            self.notes_busy.pop(port, None)
            self.notes_changed()

    def notes_send(self, sid, text, origin):
        """Send to Session from a toolbar (the Hub checked its token, the session and the text): taken only while the
        browser window in front shows that very page, so a page in the background, or a script of the page calling
        without the person at it, is refused; then the one paste of a reply's Send (its guard against an open question
        included), never Enter."""
        mod = NOTES["mod"]
        try:
            front = mod.front_shows(user32.GetForegroundWindow(), mod.port_of(origin))
        except Exception:
            front = False
        if not front:
            return err("Send works from the page in front. Click the page, then press Send to Session again.")
        return self.reply_send(sid, [], raw=text)

    def watch_status(self):
        """Reads status.claude.com now and every STATUS_EVERY on a thread of its own, so a slow network never holds
        up the list."""
        guard = LoopGuard("status", STATUS_EVERY)
        while True:
            with guard:
                self.claude_status = claude_status()
                self.push()
                time.sleep(STATUS_EVERY)

    def tray_update(self):
        """The tray follows the 5h figure (the weekly one without a 5h window) and whether any session works
        (working(), every live pass): the picture is redrawn only when working or not, the number, its window, its
        reset or the icon size changes, and goes back to the hero's head once the figure is gone or past its reset;
        the tooltip changes alone when only the count does."""
        if not self.icon:
            return
        count = sum(1 for s in self.sessions if working(s)) if self.scanned else None
        key = tray_key(None if count is None else count > 0)
        if key != self.icon.key:
            self.icon.key = key
            self.icon.icon = tray_image(key)
            if self.breath:
                self.breath.refresh()  # breathing: its pictures follow the new figure
        tip = tray_tip(key, count, hidden=not self.visible)
        if tip != self.icon.title:
            self.icon.title = tip

    def push(self, force=False):
        """The list's state to the page when it changed. Not while the panel is hidden (2026-12-28, the panel's CPU:
        the state of every session built and compared at each pass for a page no one sees): show_all() pushes it
        before the panel shows. The tray's icon follows either way."""
        self.tray_update()
        if not self.page_ready or not self.visible:
            return
        with self.lock:
            data = json.dumps(self.state())
            if data == self.pushed and not force:
                return
            self.pushed = data
            self.window.evaluate_js("app.update(%s)" % data)

    def find(self, sid):
        return next((s for s in self.sessions if s["id"] == sid), None)

    # ----- a session the "+" menu started: its card at once, on top -----
    def add_fresh(self, sid, name, cwd, distro, proc, typed=None, again=False):
        """start_new() started a session with this id: its card shows now (merge_fresh() after the scan this asks
        for), marked and pinned on top until the user works in another session; any earlier one loses its pin.
        typed: the name New Folder… gave it, which keeps its card after it ends with no transcript.
        again: started from that closed card (open_again())."""
        for f in self.fresh.values():
            f["pin"] = False
        self.launched[sid] = time.time()
        self.fresh[sid] = {"id": sid, "title": name, "name": typed, "cwd": cwd, "distro": distro, "proc": proc,
                           "born": time.time(),
                           "pin": True, "seen": False, "failed": None, "again": again}
        save_fresh(self.fresh)
        if not typed and name != folder_name(cwd):  # a numbered title: kept past this card (scan(), a restart)
            self.given = save_given(sid, name)
        self.events.put("refresh")
        if getattr(proc, "pid", None):
            threading.Thread(target=name_tab, args=(proc.pid, name, lambda: self.unwritten(sid)), daemon=True).start()

    def unwritten(self, sid):
        """Whether a session "+" started still runs in its console with no transcript written."""
        f = self.fresh.get(sid)
        if not f or f["failed"] or f["proc"] is None or f["proc"].poll() is not None:
            return False
        s = self.find(sid)
        if s and not s.get("placeholder"):
            return False
        return bool(f["distro"]) or not os.path.exists(os.path.join(CLAUDE, "projects", slug(f["cwd"]), sid + ".jsonl"))

    def merge_fresh(self, live=None):
        """Puts the sessions the "+" menu started into self.sessions: a card of their own (placeholder) until Claude
        Code writes a transcript, which scan() then lists under the same id. One whose console ended (or that closed)
        before it wrote any leaves, unless it has a typed name: that one stays as a closed card, in its place by age,
        until it is opened again (open_again()) or its folder is deleted. A failed one stays for the page to say so
        (drop_fresh()). The pin ends once another session starts a turn after it was started."""
        if not self.fresh:
            return
        live = running() if live is None else live
        before, dirty = set(self.fresh), False
        have = {s["id"]: s for s in self.sessions}
        now = time.time()
        for sid, f in list(self.fresh.items()):
            run = live.get(sid)
            f["seen"] = f["seen"] or bool(run)
            if f["pin"] and any(o.get("status") == "busy" and isinstance(o.get("since"), (int, float))
                                and o["since"] / 1000.0 > f["born"] for k, o in live.items() if k != sid):
                f["pin"] = False
            s = have.get(sid)
            if s and not s.get("placeholder"):  # its transcript is listed: the real card from here on
                if f.get("name"):  # which holds the name now: a Delete of it must not bring this card back
                    f["name"], dirty = None, True
                if not f["pin"]:
                    del self.fresh[sid]
                continue
            ended = f["proc"] is not None and f["proc"].poll() is not None
            # its session is over with nothing written. A console that ended within QUICK_EXIT is watch_launch()'s to
            # say (failed) first
            over = not run and (f["seen"] or (ended and now - f["born"] > QUICK_EXIT + 1))
            gone = over and not (f.get("name") and (f["distro"] or os.path.isdir(f["cwd"]) or away_of(f)))
            if over and not gone:
                self.launched.pop(sid, None)  # closed: a double click may start it again at once
            if f["failed"] and now - f["failed"] < FRESH_FAILED_KEEP:
                pass
            elif f["failed"] or gone:
                del self.fresh[sid]
                if s:
                    self.sessions.remove(s)
                continue
            if not s:
                s = {"id": sid, "cwd": f["cwd"], "distro": f["distro"], "title": f["title"], "folder": f["title"],
                     "path": "" if f["distro"] else os.path.join(CLAUDE, "projects", slug(f["cwd"]), sid + ".jsonl"),
                     "at": f["born"], "key": None, "headless": False, "cache": None, "ctx": None, "placeholder": True}
                # a closed card goes where its age puts it; a new or running one first
                at = next((i for i, o in enumerate(self.sessions) if o["at"] < f["born"]), len(self.sessions)) \
                    if over else 0
                self.sessions.insert(at, s)
            s["status"], s["pid"] = (run or {}).get("status"), (run or {}).get("pid")
            s["waiting"], s["since"] = (run or {}).get("waiting"), (run or {}).get("since")
            if (run or {}).get("name") and run["name"] != s.get("name"):
                s["name"] = s["title"] = run["name"]
        if dirty or set(self.fresh) != before:
            save_fresh(self.fresh)

    def held(self, s):
        """A closed card held by its typed name alone (merge_fresh()): no transcript, no session, and no console of
        this panel's still coming up. Its fresh entry, else None."""
        f = self.fresh.get(s["id"])
        if not (f and f.get("name") and s.get("placeholder") and not s["status"] and not f["failed"]):
            return None
        ended = f["proc"] is None or f["proc"].poll() is not None
        return f if f["seen"] or ended else None

    def open_again(self, sid, s, f):
        """A double click on a held() card: a new session in its folder with its name (--name), and the card is that
        session's from then on. Nothing to resume, so its id is a new one. A start that fails leaves the card."""
        with self.opening:
            if self.fresh.get(sid) is not f or time.time() - self.launched.get(sid, 0) < LAUNCH_WAIT:
                return None
            self.launched[sid] = time.time()
        r = start_new(where_of(s), sessions=list(self.sessions), watch=self.watch_launch,
                      fresh=lambda *a: self.add_fresh(*a, again=True), title=f["name"])
        if r["err"]:
            self.launched.pop(sid, None)
            return r
        new = r["fresh"]
        if sid in self.hidden:
            self.hidden.discard(sid)
            self.hidden.add(new)
            save_hidden(self.hidden)
        self.fresh.pop(sid, None)  # no push here: the refresh add_fresh() asked for swaps the two cards at once
        self.sessions = [x for x in self.sessions if x["id"] != sid]
        save_fresh(self.fresh)
        return r

    def fresh_view(self, s):
        """What the page needs of a session the "+" menu started: born (marked a short while), pin (kept on top),
        starting (Claude Code has not shown it yet), failed, noFile (no transcript yet: nothing to delete)."""
        f = self.fresh.get(s["id"])
        out = {}
        if f:
            out.update(born=int(f["born"] * 1000), pin=bool(f["pin"]))
            if f["failed"]:
                out["failed"] = True
        if s.get("placeholder"):
            out["noFile"] = True
            if f and not f["failed"] and not s["status"] and not f["seen"] and not self.held(s) and \
                    not (f["distro"] and time.time() - f["born"] > QUICK_EXIT):
                out["starting"] = True
        return out

    def unpin(self, sid):
        """The user works in another session (a click or a resume from its card): a new session leaves the top."""
        for k, f in self.fresh.items():
            if k != sid:
                f["pin"] = False

    def drop_fresh(self, sid):
        f = self.fresh.pop(sid, None)
        if f:
            save_fresh(self.fresh)
            self.sessions = [s for s in self.sessions if not (s["id"] == sid and s.get("placeholder"))]
            self.push()

    def fresh_ready(self, s, wait=None):
        """Rename on a session the "+" menu just started: waits (up to FRESH_RENAME_WAIT) until Claude Code shows it
        idle with its prompt drawn, since a name typed before that would be lost. None when ready, else why not."""
        if s["distro"]:
            return "It runs inside WSL. Rename it once its first prompt is sent, or type /rename there."
        end = time.time() + (FRESH_RENAME_WAIT if wait is None else wait)
        while True:
            run = running().get(s["id"])
            if run and run.get("status") == "idle" and not run.get("waiting"):
                rows = console_rows(run["pid"])
                if rows and screen_prompt_text(rows) is not None:
                    return None
            f = self.fresh.get(s["id"])
            if not f or f["failed"] or (f["proc"] is not None and f["proc"].poll() is not None and not run):
                return "It closed before it could be renamed."
            if time.time() > end:
                return ("Claude Code has not shown its prompt in %s yet. Look at its window (a question may be open "
                        "there), then rename it." % s["folder"])
            time.sleep(0.2)

    # ----- what the page asks for -----
    def card_press(self, sid):
        """A press on a card: the Reply window shows that session's tab at once, by the press itself (its terminal
        may already be in front, show another tab, or not be found), then the card's click."""
        self.pick_card(sid)
        return self.pressed(sid)

    def pick_card(self, sid):
        """The card's session is the one chosen. A closed one has no tab yet: it shows once it has opened (the
        double click that opens it), the tab shown staying until then."""
        if self.find(sid):
            self.reply_pick, self.pick_why = (sid, time.time()), "card"
            self.events.put("card:" + sid)

    def show_in_reply(self, sid):
        """A background session's card: its tab in the Reply window, the window switched on, opened and brought
        forward (the poll loop's "reply-front"). False when the Reply window cannot show it (no tab for it, the
        screenshot keeper off, the sign-up gate closed, its page not loaded)."""
        if not (self.reply_mod and self.reply_ready and self.keeping() and not getattr(self, "gated", False)
                and any(x["s"]["id"] == sid for x in self.tabs)):
            return False
        self.pick_card(sid)
        self.events.put("reply-front:" + sid)
        return True

    def reply_front(self, sid):
        """The Reply window on (kept, as its button does), unfolded and in front; when it does not come to the front,
        the background session's line under its card."""
        if not self.reply_on:
            self.toggle_reply(True)
        if not self.reply_open:
            self.set_reply_open(True)
        else:
            self.update_strip()
        came = bool(self.reply_now and user32.IsWindowVisible(self.reply_hwnd) and bring_front(self.reply_hwnd))
        append_log(PANEL_LOG, "reply-front", str(sid)[:8], "in front" if came else "did not come to the front")
        if not came:
            self.card_say(sid, ok(BACKGROUND))

    def pressed(self, sid):
        """click() with follow_terminal() quiet until what it brought forward has settled."""
        self.presses += 1
        try:
            return self.click(sid)
        finally:
            self.press_until = time.time() + PRESS_SETTLE
            self.presses -= 1

    def leave_box(self, sid):
        """An answer box holding the Reply window on another session is left (its draft kept), so the card pressed
        shows at once also when no terminal comes forward to take the keyboard."""
        if self.reply_ready:
            try:
                self.reply.evaluate_js("reply.leave(%s)" % json.dumps(sid))
            except Exception:
                pass

    def tab_click(self, sid):
        """A Reply window tab: the card's click, so the tab already shown brings its terminal forward too. What the
        card would say goes under that card, never in a popup."""
        r = self.pressed(sid)
        if r:
            self.card_say(sid, r)

    def click(self, sid):
        self.used = time.time()
        self.unpin(sid)
        s = self.find(sid)
        # still starting: its own console is coming up
        if not s or (s.get("placeholder") and not s["status"] and not self.held(s)):
            return None
        if not folder_exists(s):
            away = away_of(s)
            if not away:
                return err("Its folder was deleted. Hide or delete it from its menu.")
            if not s["status"] and not (sid in self.returns and self.returns[sid]["open"]):
                return away_err(away, s["cwd"])  # its drive or cloud app is not there: nothing is started
        if sid in self.returns and self.returns[sid]["open"]:
            return self.raise_return(sid)
        if s["status"]:
            # every click brings the session's window forward (or leaves it in front); a click never minimises it
            if not focus_session(s, self.other_names(s)):
                if s.get("pid") and background_session(s["pid"]):  # no terminal: the Reply window is its window
                    return None if self.show_in_reply(sid) else ok(BACKGROUND)
                return err(not_found(find_window(s["pid"])[1] if s.get("pid") else None))
            hwnd = self.window_for(s)
            self.lift(hwnd)  # the window was just put on top: the panel goes right under it
            return None
        return ok("Double-click to open it.")

    def pick_folder(self, dialog=None):
        """The "+" menu's Choose Folder…: Windows' own folder picker, owned by the panel, opening in the folder of the
        latest session (recent_folders()); the folder picked gets a new session (start_new()), Cancel does nothing."""
        recent = recent_folders(list(self.sessions), n=1, made=made_folders())
        start = recent[0]["path"] if recent else os.path.expanduser("~")
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG", 20)
        try:
            got = (dialog or self.window.create_file_dialog)(kind, directory=start)
        except Exception:
            return err("The folder picker could not open.")
        if not got:
            return None
        with new_lock:  # the name is chosen and the card added in one step (start_new())
            return start_new(got[0] if isinstance(got, (list, tuple)) else got, sessions=list(self.sessions),
                             watch=getattr(self, "watch_launch", None), fresh=getattr(self, "add_fresh", None),
                             taken=lambda: titles_in_use(self.sessions, getattr(self, "fresh", None)))

    def pick_parent(self, start, dialog=None):
        """New Folder…'s Change…: Windows' folder picker, owned by the panel, opening in the folder shown now; answers
        {path, name} of the folder picked, None on Cancel."""
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG", 20)
        start = start if start and os.path.isdir(start) else os.path.expanduser("~")
        try:
            got = (dialog or self.window.create_file_dialog)(kind, directory=start)
        except Exception:
            return err("The folder picker could not open.")
        if not got:
            return None
        path = got[0] if isinstance(got, (list, tuple)) else got
        return {"path": path, "name": folder_name(path)}

    def open(self, sid):
        """Start a closed session, once. Each call runs on its own thread, and a held Enter or Space on a card sends
        one call per key repeat (about 30 a second), so a launch under way blocks every further call for the same
        session until Claude Code registers it in ~/.claude/sessions (read here afresh, not the list's status, which
        can be LIVE_EVERY old) or LAUNCH_WAIT passes."""
        self.used = time.time()
        self.unpin(sid)
        s = self.find(sid)
        f = s and s.get("placeholder") and self.held(s)
        if f:
            if not folder_exists(s):
                return away_err(away_of(s), s["cwd"]) if away_of(s) else None
            return self.open_again(sid, s, f)
        if s and not s.get("placeholder") and not s["status"] and not folder_exists(s) and away_of(s):
            return away_err(away_of(s), s["cwd"])  # its drive or cloud app is not there: nothing is started
        if not s or not folder_exists(s) or s.get("placeholder"):  # a new session has nothing to resume yet
            return None
        if sid in self.returns:
            # on GLM or Codex: its window is raised while it still runs there, otherwise it comes back to Claude
            if self.returns[sid]["open"]:
                return self.raise_return(sid)
            if s["status"]:
                return None
            with self.opening:
                if sid in running() or time.time() - self.launched.get(sid, 0) < LAUNCH_WAIT:
                    return None
                self.launched[sid] = time.time()
            return self.back(sid)
        if s["status"]:
            return None
        with self.opening:
            if sid in running() or time.time() - self.launched.get(sid, 0) < LAUNCH_WAIT:
                return None
            self.launched[sid] = time.time()
        # outside the lock: resume_cmd() reads the whole transcript (2.35 s on a 1.3 GB one, measured 2026-12-16), and
        # another card's double click must not wait for it; launched already holds this session's second call off
        self.watch_launch(open_session(s, resume_cmd(s) if not s["distro"] else None), s["folder"], sid)
        return opening("Opening " + short(s["title"], end="…"), "Opening…")

    def watch_launch(self, proc, name, sid=None):
        """A console the panel started (a resume, sid; a new session, None) that ends within QUICK_EXIT s is said so
        where the panel says errors: under the card, else above the bottom link; a resume may then be tried again
        at once (LAUNCH_WAIT no longer holds it). A resume's card shows "Opening…" until its window is on screen
        (watch_shown())."""
        if sid:
            self.watch_shown(proc, sid)

        def run():
            code = ended_quickly(proc)
            if code is None:
                return
            if sid:
                self.launched.pop(sid, None)
            f = self.fresh.get(sid)
            # a new session's card says it did not start, on top, then goes (the page takes it out: drop_new()); one
            # started again from a held() card stays, closed, with the line under it
            if f and not f.get("again"):
                f["failed"] = time.time()
                for _ in range(40):  # a console that ended at once may come before its card: the line goes under it
                    if self.find(sid):
                        break
                    time.sleep(0.05)
                self.push()
                time.sleep(0.15)
            try:
                self.window.evaluate_js("app.say(%s, %s)" % (json.dumps(quick_exit_note(name, code)), json.dumps(sid)))
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def watch_shown(self, proc, sid):
        """A card showing "Opening…" (the page's opens) for the console proc started: app.opened(sid) once its window is
        on screen, or the console ended; after OPEN_CEILING without it, NO_WINDOW_YET under the card too."""
        def run():
            got = shown_when(proc)
            try:
                self.window.evaluate_js("app.opened(%s)" % json.dumps(sid))
                if got is False:
                    self.window.evaluate_js("app.say(%s, %s)" % (json.dumps(dict(ok(NO_WINDOW_YET), stay=True)),
                                                                 json.dumps(sid)))
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def raise_return(self, sid):
        """A click on the card of a session still running on GLM or Codex: that window comes up (or stays in front;
        a click never minimises it), as for an open session; the model does not change."""
        hwnd = self.return_window(sid)
        if not hwnd:
            return err("Its %s window was not found. Look for it on the taskbar." % self.returns[sid]["via"])
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() != hwnd:
            press(0x12)  # a lone Alt lets this process take the foreground
            user32.SetForegroundWindow(hwnd)
        self.lift(hwnd)
        return None

    def set_hidden(self, sid, on):
        (self.hidden.add if on else self.hidden.discard)(sid)
        save_hidden(self.hidden)
        self.push()

    def rename(self, sid, name):
        """Rename from the card: what /rename does (§ Rename above). An open session gets /rename typed into its own
        prompt, only while it is idle and its prompt shows empty, and counts as renamed once its session file shows
        the name; a closed one gets /rename's two lines appended. Under self.opening, so a resume never starts
        between the check and the write. The answer carries the name the card shows from now on."""
        name = clean_name(name)
        s = self.find(sid)
        if not name:
            return err("Type a name first.")
        if not s:
            return err("That session is gone.")
        if sid in self.returns and self.returns[sid].get("open"):
            return err("It is running on %s. Rename it once it is back on Claude." % self.returns[sid]["via"])
        f = s.get("placeholder") and self.held(s)
        if f:  # nothing to write it into yet: the card keeps it and the next start gives it to Claude Code
            name = name.replace('"', "'")  # it travels inside cmd's quotes (open_session())
            f["name"] = f["title"] = s["title"] = name
            save_fresh(self.fresh)
            self.push()
            return dict(ok("Renamed to %s" % short(name, end=".")), title=name)
        if s.get("placeholder"):
            why = self.fresh_ready(s)
            if why:
                return err(why)
        with self.opening:
            live = running().get(sid)
            if not live and s.get("placeholder"):
                return err("It closed before it could be renamed.")
            if not live and time.time() - self.launched.get(sid, 0) < LAUNCH_WAIT:
                return err("It is starting. Rename it in a moment.")
            if live:
                if live.get("waiting"):
                    return err("It is asking you something. Answer it there, then rename it.")
                if live.get("status") != "idle":
                    return err("Claude is working in it. Rename it once the turn ends.")
                rows = console_rows(live["pid"])
                typed = screen_prompt_text(rows) if rows else None
                if rows is None:
                    return err("Its terminal could not be read, so nothing was typed. Type /rename %s there." % name)
                if typed is None:
                    return err("Its prompt is not showing (a menu or question is open there). Close it, then rename.")
                if typed and not (PLACEHOLDER.match(typed) and not (self.cache.get(s["path"]) or {}).get("first")):
                    return err("Something is typed in its prompt. Send or clear it, then rename.")
                if not console_type(live["pid"], "/rename " + name):
                    return err("Could not type into its terminal. Type /rename %s there." % name)
                end = time.time() + RENAME_WAIT
                while session_name(live["pid"]) != name:
                    if time.time() > end:
                        return err("It did not take the name. Look at its terminal, or type /rename %s there." % name)
                    time.sleep(0.1)
            elif not append_once(s["path"], title_lines(sid, name)):
                return err("Could not write to its conversation file. Try again in a moment.")
        s["title"] = name
        if live:
            s["name"] = name
        hit = self.cache.get(s["path"])
        if hit:
            hit["title"] = name
        self.push()
        r = ok("Renamed to %s" % short(name, end="."))
        r["title"] = name
        return r

    def close(self, sid):
        s = self.find(sid)
        if s and close_session(s):
            threading.Timer(1.5, lambda: self.events.put("refresh")).start()
            return ok("Closed " + short(s["title"], end="."))
        return err("Could not close it. Close its window yourself.")

    def delete(self, sid):
        s = self.find(sid)
        if not s:
            return None
        if s["status"]:
            return err("It is still open. Use Delete again; it closes the session first.")
        if s["distro"]:
            return err("Stored inside WSL, so it cannot go to the Recycle Bin.")
        if recycle(session_files(s)) and not os.path.exists(s["path"]):
            self.hidden.discard(sid)
            save_hidden(self.hidden)
            self.sessions = [x for x in self.sessions if x["id"] != sid]
            self.push()
            return ok("Moved " + short(s["title"]) + " to the Recycle Bin.")
        return err("Could not delete it. A file in it may be in use; try again in a moment.")

    def keep_here(self, sid, pin=keep_folder, attrs=file_attrs):
        """The menu's Keep on This Device: the session's own folder, inside OneDrive, Dropbox or iCloud Drive, and
        everything in it pinned (keep_folder()), so files added later stay on the disk too. The answer stays under the
        card, with Show in Explorer."""
        s = self.find(sid)
        app = s and folder_exists(s) and keep_app(s["cwd"])
        if not app:
            return None
        _keep.pop(s["cwd"], None)
        failed = pin(s["cwd"])
        a = attrs(s["cwd"])
        if not a or not a & PINNED:
            r = err("Could not keep this folder on this device. Right-click it in File Explorer, then choose “%s”."
                    % KEEP_LABEL[app])
        elif failed:
            r = err("This folder now stays on this device, except %d item%s that could not be changed (in use or "
                    "not allowed), such as %s." % (len(failed), "" if len(failed) == 1 else "s",
                                                    os.path.basename(failed[0]) or failed[0]))
        else:
            r = dict(ok("This folder now stays on this device."), stay=True)
        self.push()
        return dict(r, show=(explorer_target(s["cwd"]) or (False,))[0])

    def show_folder(self, sid):
        """Show in Explorer: the session's folder selected in its parent, or the parent when only that is there."""
        s = self.find(sid)
        return show_in_explorer(s["cwd"]) if s and not s["distro"] else None

    def close_delete(self, sid):
        """Delete on an open session: close it, wait for its process to end, then delete it."""
        s = self.find(sid)
        if not s or not close_session(s):
            return err("Could not close it, so it was not deleted. Close its window yourself, then delete it.")
        for _ in range(40):  # up to 10 s
            time.sleep(0.25)
            if sid not in running():
                s["status"] = s["pid"] = None
                return self.delete(sid)
        return err("It did not close in time, so it was not deleted. Try again once its window is gone.")

    def quit(self):
        if getattr(self, "dog", None):
            self.dog.stopped = True  # the threads that end now are not started again
        self.keep_typed()
        self.keep_notes()
        if self.updating:
            # quit by the update's installer: what the user has open is saved as it is now (save_restore()), and the
            # terminals taken off the taskbar stay off it for the next panel to take on (take_over_terminals())
            try:
                self.save_restore()
            except Exception as e:
                upd_log("could not save what is open at quit:", repr(e))
            if self.hidden_terms and self.terms:
                try:
                    self.terms.save(self.hidden_terms, handover=True)
                except (OSError, TypeError):
                    self.show_terminals()
        else:
            self.show_terminals()  # every terminal taken off the taskbar is back on it before the panel goes
        if getattr(self, "voice", None):
            try:
                self.voice.stop()  # Ctrl+C twice ends it and its session file; then a forced end of its tree
            except Exception:
                pass
        if getattr(self, "dock", None):
            self.dock.release()
        if self.icon:
            self.icon.stop()
        if getattr(self, "shadow", None):
            self.shadow.close()
        if getattr(self, "homemark", None):
            self.homemark.close()
        if getattr(self, "bubble", None):
            self.bubble.close()
        for halo in list(getattr(self, "halos", {}).values()):
            halo.close()
        if getattr(self, "shots", None):
            self.shots.stop()
        if self.paste_proc and self.paste_proc.poll() is None and paste_window():
            user32.PostMessageW(paste_window(), 0x0010, 0, 0)  # WM_CLOSE; it also ends when this process does
        self.view_close()
        self.alert.destroy()  # a hidden window left behind keeps the program running
        self.strip.destroy()
        if self.reply:
            self.reply.destroy()
        self.view.destroy()
        self.col.destroy()
        self.window.destroy()


if __name__ == "__main__":
    Panel().run()
