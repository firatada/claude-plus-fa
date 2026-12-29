"""The voice host: Claude Code's own hold-to-talk for the reply window's answer boxes.

A Claude Code of the panel's own runs hidden in a pseudo-console (ConPTY through pywinpty), in its own folder
(HOST_DIR), so its hold-to-talk records the microphone and writes the transcript into its prompt line. Space held in
an answer box goes to it as key repeats; its screen is read with a VT emulator (pyte). VoiceHost is the process and its
screen; Dictation is one take after another for the panel (agent-panel.pyw ReplyApi.voice). The experiment tools in
tools/ (voice-host-probe.py, voice-trial.pyw) load this file too.

Rules this module keeps: Enter (CR or LF) is never written to the hidden Claude Code's prompt; the only keys sent are
Space, Ctrl+U / Ctrl+K (clear the line), Ctrl+E (end of line), Ctrl+C (to end it), and the trust question's answer
when that question is on screen. Nothing is submitted, so no transcript is written. Nothing calls Anthropic directly.

Every hidden Claude Code started here is given its session id (--session-id) and recorded in RECORD before it
starts, with its process once it runs and the folder as Claude Code wrote it; the panel hides exactly the sessions
recorded there (agent-panel.pyw voice_record()), whatever their folder, name or Claude Code version.
"""
import json
import os
import re
import shutil
import threading
import time
import uuid

try:  # user packages (install.py); without them the panel's dictation needs a Voice to Text server
    import pyte
    from winpty import PtyProcess
    MISSING = ""
except Exception as _e:  # noqa: BLE001
    pyte = PtyProcess = None
    MISSING = "pywinpty or pyte is not installed (%s)" % _e

HOST_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "claude-plus", "voice-host")
# The sessions of every hidden Claude Code started here (note_session(), adopt()), read by the panel and by
# drive-pause.py: {"sessions": [{id, at, pid?, cwd?, kept?}], "cwds": [the folder as Claude Code wrote it]}
RECORD = os.path.join(os.path.expanduser(r"~\.claude"), "state", "agent-panel", "voice-host.json")
RECORD_KEEP = 200      # sessions kept in RECORD besides those with a transcript ("kept"), newest first
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
COLS, ROWS = 120, 40
VOICE_WORDS = ("keep holding", "listening", "transcribing", "speech", "audio", "voice", "microphone",
               "sign in", "log in", "/login", "not available", "unavailable", "failed", "error")
METER = "▁▂▃▄▅▆▇█"
PLAIN = ("default", "default", False, False, False)  # VoiceHost.style() of text typed into the prompt
# Sequences pyte does not know and would draw as text ('u', 'q') or misread as colours:
# the kitty keyboard protocol (CSI < u, CSI > 5 u, CSI ? u), XTVERSION (CSI > 0 q),
# modifyOtherKeys (CSI > 4 ; 2 m).
UNKNOWN = re.compile(r"\x1b\[[<>=?][0-9;]*[uqm]")
PARTIAL = re.compile(r"\x1b(\[[<>=?]?[0-9;]*)?$")
# voice on, hold mode, never submit; no hooks and no status line (the maintainer's SessionStart hooks and status
# line have nothing to do for a prompt that is never sent)
SETTINGS = {"voice": {"enabled": True, "mode": "hold", "autoSubmit": False}, "disableAllHooks": True}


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
    """As the panel's: no markers of a Claude session that may have started us."""
    keep = registry_env_names()
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CLAUDE", "ANTHROPIC")) or k.upper() in keep}
    # a panel started from Git Bash passes on MSYSTEM (UCRT64, MINGW64): Claude Code then takes its console for
    # mintty and its Space hold never records (seen on 2.1.334: "keep holding…", then nothing)
    for k in [k for k in env if k.upper() == "MSYSTEM" or k.upper().startswith(("MSYSTEM_", "MINGW_"))]:
        if k.upper() not in keep:
            env.pop(k)
    env["TERM"] = "xterm-256color"
    env.pop("NO_COLOR", None)
    return env


class Screen(pyte.Screen if pyte else object):
    """A pyte screen that answers the terminal's reports (cursor position, device attributes)."""

    def __init__(self, cols, rows, reply):
        super().__init__(cols, rows)
        self._reply = reply

    def write_process_input(self, data):
        self._reply(data)

    def set_title(self, param):
        self.title_text = param

    def select_graphic_rendition(self, *attrs, **kw):
        # pyte drops SGR 2 (dim); Claude Code up to 2.1.347 draws its placeholder dim, so keep it as italics. The
        # parameters of a 38/48 colour (5;n or 2;r;g;b) go through as they are: turning their 2 into 3 broke every
        # true colour (38;2;95;95;95 was read as 38, 3, 95: bright magenta) and hid 2.1.348's grey placeholder
        out, i = [], 0
        while i < len(attrs):
            a = attrs[i]
            if a in (38, 48) and i + 1 < len(attrs):
                n = {5: 3, 2: 5}.get(attrs[i + 1], 1)
                out += attrs[i:i + n]
                i += n
                continue
            if a == 2:
                out.append(3)
            elif a == 22:
                out += [22, 23]
            else:
                out.append(a)
            i += 1
        super().select_graphic_rendition(*out, **kw)


class VoiceHost:
    def __init__(self, log=None, cols=COLS, rows=ROWS):
        self.log = log or (lambda *a: None)
        self.cols, self.rows = cols, rows
        self.lock = threading.Lock()
        self.proc = None
        self.screen = Screen(cols, rows, self._answer)
        self.stream = pyte.Stream(self.screen)
        self.changed = threading.Event()
        self.raw = []          # (t, chunk) of everything read, for the log
        self.t0 = time.monotonic()
        self.sid = None        # the session id it was started with (--session-id), recorded in RECORD
        self.trusted = False
        self.trust_seen = None  # when the unnumbered trust question was first seen
        self.trust_moved = 0.0  # when an arrow key last went to it
        self.pending = ""      # an escape sequence cut by a read, kept for the next one
        self.hint = set()      # the looks (style()) of the empty prompt's placeholder: never typed text (learn_empty())
        self.ghosts = set()    # the placeholder's texts as _ghost() reads them (learn_empty()): only these are left out

    # ---- process ----
    def start(self):
        if MISSING:
            raise RuntimeError(MISSING)
        os.makedirs(HOST_DIR, exist_ok=True)
        exe = shutil.which("claude") or os.path.expanduser(r"~\.local\bin\claude.exe")
        settings = os.path.join(HOST_DIR, "voice-host-settings.json")
        with open(settings, "w", encoding="utf-8") as f:
            json.dump(SETTINGS, f)
        # No tools, no MCP servers, a small model: should a prompt ever be submitted by accident
        # (Claude Code's double tap after release), it can do nothing and costs little.
        # Its session id is chosen here and recorded before it starts, so the panel knows it for certain
        # (it never takes a folder or a name for it: Claude Code writes a junction's target or an 8.3 name as given)
        self.sid = str(uuid.uuid4())
        note_session(self.sid)
        argv = [exe, "--session-id", self.sid, "--tools", "", "--strict-mcp-config", "--model", "haiku",
                "--settings", settings]
        self.proc = PtyProcess.spawn(argv, cwd=HOST_DIR, env=clean_env(), dimensions=(self.rows, self.cols))
        note_session(self.sid, pid=self.proc.pid)
        self.log("spawned", exe, "pid", self.proc.pid, "session", self.sid, "in", HOST_DIR)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            try:
                data = self.proc.read(65536)
            except EOFError:
                self.log("pty closed")
                break
            except Exception as e:  # noqa: BLE001
                self.log("read failed", repr(e))
                break
            if not data:
                time.sleep(0.01)
                continue
            with self.lock:
                self.raw.append((self.now(), data))
                data = self.pending + data
                m = PARTIAL.search(data)
                self.pending, data = (data[m.start():], data[:m.start()]) if m else ("", data)
                try:
                    self.stream.feed(UNKNOWN.sub("", data))
                except Exception as e:  # noqa: BLE001
                    self.log("pyte failed", repr(e))
            self.changed.set()

    def _answer(self, data):
        # replies to the terminal's queries (DSR, DA) go back as input; never CR/LF
        try:
            self.proc.write(data)
        except Exception:  # noqa: BLE001
            pass

    def alive(self):
        return bool(self.proc) and self.proc.isalive()

    def stop(self):
        if not self.proc:
            return
        pid = self.proc.pid
        # Ctrl+C twice on an empty prompt ends Claude Code itself, which removes its session file
        try:
            self.clear_line()
            self.proc.write("\x03")
            time.sleep(0.3)
            self.proc.write("\x03")
        except Exception:  # noqa: BLE001
            pass
        end = time.monotonic() + 4
        while time.monotonic() < end and self.alive():
            time.sleep(0.1)
        try:
            self.proc.terminate(force=True)
        except Exception:  # noqa: BLE001
            pass
        # the claude.exe tree: kill by pid in case terminate left it
        kill_tree(pid)  # no os.system: from the panel's windowless process cmd opened a console window
        self.log("stopped pid", pid)

    def now(self):
        return time.monotonic() - self.t0

    # ---- keys ----
    def key(self, s):
        assert "\r" not in s and "\n" not in s, "Enter is never sent"
        self.proc.write(s)

    def clear_line(self):
        """Empty the prompt: end of line, then delete to the start, once per row it is drawn on and one more: Ctrl+U
        deletes one wrapped row only (three pairs left the first 2 rows of an 11-row take, 2026-12-15)."""
        for _ in range(max(3, self.prompt_rows() + 1)):
            self.key("\x05")   # Ctrl+E
            self.key("\x15")   # Ctrl+U
            time.sleep(0.03)

    def prompt_rows(self):
        """How many screen rows the prompt's text is drawn on (0 when no prompt is drawn)."""
        pc = self.prompt_cells()
        if not pc:
            return 0
        y = pc[0] + 1
        with self.lock:
            buf = self.screen.buffer
            while y < self.rows and not "".join(buf[y][x].data for x in range(self.cols)).strip().startswith("─"):
                y += 1
        return y - pc[0]

    def hold_space(self, seconds, delay=0.5, rate=0.033, on_tick=None):
        """A held Space as this PC's keyboard repeats it: one press, ~500 ms, then every ~33 ms. (Dictation sends
        no first gap: the answer box has already waited for the keyboard's own repeat.)"""
        t_end = time.monotonic() + seconds
        self.key(" ")
        n = 1
        time.sleep(delay)
        while time.monotonic() < t_end:
            self.key(" ")
            n += 1
            if on_tick:
                on_tick(n)
            time.sleep(rate)
        return n

    # ---- screen ----
    def lines(self):
        with self.lock:
            return [line.rstrip() for line in self.screen.display]

    def text(self):
        return "\n".join(self.lines()).rstrip()

    def prompt_cells(self):
        """(row, [(char, dim)]) of the prompt's first line, or None."""
        with self.lock:
            buf = self.screen.buffer
            for y in range(self.rows):
                row = buf[y]
                s = "".join(row[x].data for x in range(self.cols))
                if s.lstrip().startswith(("❯", ">")) and y > 0:
                    above = "".join(buf[y - 1][x].data for x in range(self.cols)).strip()
                    if above.startswith("─"):
                        return y, [(row[x].data, row[x].italics) for x in range(self.cols)]
        return None

    @staticmethod
    def style(cell):
        return cell.fg, cell.bg, cell.bold, cell.italics, cell.reverse

    def learn_empty(self):
        """On a prompt known to be empty (a fresh Claude Code, cleared), what is drawn in it in a look other than the
        plain one is its placeholder: its look and its text are learned, and typed() leaves that text out from now
        on. Text in the plain look is never learned, so typed text is never hidden. Claude Code 2.1.347 draws the
        placeholder dim, 2.1.348 in a grey true colour; learning it works for either and for a version still to come.
        The text is learned with the look because 2.1.348 draws the words of a take still being heard in that same
        grey (2026-12-16). Answers what typed() reads now ("" when the placeholder is known)."""
        rows = self._prompt_rows()
        if rows is None:
            return None
        for cells in rows:
            self.hint |= {self.style(c) for c in cells if c.data.strip() and self.style(c) != PLAIN}
        ghost = self._ghost(rows)
        if ghost:
            self.ghosts.add(ghost)
        return self.typed()

    def _prompt_rows(self):
        """The prompt's rows as screen cells (its mark '❯ ' cut off the first), None when no prompt is drawn."""
        pc = self.prompt_cells()
        if not pc:
            return None
        y0, _ = pc
        out = []
        with self.lock:
            buf = self.screen.buffer
            y = y0
            while y < self.rows:
                row = [buf[y][x] for x in range(self.cols)]
                if y > y0 and "".join(c.data for c in row).strip().startswith("─"):
                    break
                if y == y0:
                    m = re.match(r"^\s*[>❯]\s?", "".join(c.data for c in row))
                    row = row[m.end():] if m else row
                out.append(row)
                y += 1
        return out

    def _faint(self, cell):
        return cell.italics or self.style(cell) in self.hint

    def _ghost(self, rows):
        """The prompt's text in a placeholder look (dim, or one learned), spaces collapsed, the level meter left out."""
        s = " ".join("".join(c.data if self._faint(c) else " " for c in r) for r in rows)
        return " ".join(s.replace("\xa0", " ").translate({ord(ch): " " for ch in METER}).split())

    def typed(self):
        """What is really in the prompt: the prompt's lines with the placeholder left out, None when no prompt is
        drawn. Text in a placeholder look (dim, or the look learned_empty() saw) is left out only when it is a
        placeholder's text, or before any was learned; otherwise it is words (2.1.348 draws the words of a take still
        being heard in its placeholder's grey)."""
        rows = self._prompt_rows()
        if rows is None:
            return None
        drop = not self.ghosts or self._ghost(rows) in self.ghosts
        parts = ["".join(" " if drop and self._faint(c) else c.data for c in r).strip() for r in rows]
        text = " ".join(x for x in parts if x).replace("\xa0", " ")
        return text.strip().strip(METER).strip()

    def prompt(self):
        """The prompt line's text, or None when no prompt is drawn.
        Claude Code draws the input between two horizontal rules, first line led by '>' (or '❯')."""
        ls = self.lines()
        rule = [i for i, s in enumerate(ls) if re.match(r"^\s*[─━]{10,}\s*$", s)]
        for a, b in zip(rule, rule[1:]):
            body = ls[a + 1:b]
            if body and re.match(r"^\s*[>❯›]\s?", body[0]):
                out = [re.sub(r"^\s*[>❯›]\s?", "", body[0], count=1)] + [s.strip() for s in body[1:]]
                return " ".join(x.strip() for x in out).strip()
        # older look: a box │ > text │
        for s in ls:
            m = re.match(r"^\s*│\s*[>❯]\s?(.*?)\s*│\s*$", s)
            if m:
                return m.group(1).strip()
        return None

    def metering(self):
        """True while Claude Code draws its level meter (METER) on the prompt line: it is recording. From 2.1.334
        on a hold shows 'keep holding…', then only the meter in the prompt, no 'listening…' under it."""
        pc = self.prompt_cells()
        if not pc:
            return False
        y0, _ = pc
        with self.lock:
            row = self.screen.buffer[y0]
            line = "".join(row[x].data for x in range(self.cols))
        return any(ch in METER for ch in line)

    def status(self):
        """Claude Code's voice line under the prompt: 'keep holding…', 'listening…', 'Transcribing…',
        'No speech detected.' and its other notes, as drawn; '' when none."""
        pc = self.prompt_cells()
        ls = self.lines()
        below = ls[pc[0] + 1:] if pc else ls
        found = []
        for line in below:
            for seg in re.split(r"\s{2,}|\s·\s", line.strip()):
                low = seg.lower()
                if any(w in low for w in VOICE_WORDS):
                    found.append(seg.strip())
        return " | ".join(found)

    def wait_for(self, pred, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if pred():
                return True
            self.changed.wait(0.1)
            self.changed.clear()
        return pred()

    def answer_trust(self):
        """The folder-trust question, answered Yes only while it is on screen. Older Claude Code numbers its options
        ('1. Yes, proceed'): the Yes option's own number key. Newer (2.1.3xx) lists 'No, exit' first, unnumbered,
        with the cursor (U+276F) on it, so a '1' or a bare Enter would answer No and end it: the arrow keys move the
        cursor to the Yes line, then Enter, only once the screen shows the cursor there. Claude Code 2.1.334 draws the
        question, then sets it up again within 0.3 s with the cursor back on No: a key sent in that time is lost or
        undone, and an Enter after it answers No. So nothing is sent until the question has been on screen
        TRUST_SETTLE_S, the arrow goes again every TRUST_RETRY_S while the cursor has not moved."""
        t = self.text()
        if not re.search(r"trust the files|trust this folder|Yes, proceed|Yes, I trust", t, re.I):
            return False
        m = re.search(r"(\d)\.\s*Yes\b", t)
        if m:
            self.log("trust question on screen; answering %s" % m.group(1))
            self.proc.write(m.group(1))
            self.trusted = True
            return True
        lines = t.splitlines()
        yes = next((i for i, l in enumerate(lines) if re.search(r"\bYes, (I trust|proceed)", l, re.I)), None)
        cur = next((i for i, l in enumerate(lines) if l.lstrip().startswith("❯")), None)
        if yes is None or cur is None:
            return False  # not fully drawn yet: looked at again on the next change
        now = time.monotonic()
        if self.trust_seen is None:
            self.trust_seen = now
        if now - self.trust_seen < TRUST_SETTLE_S:
            return False
        if yes != cur:
            if now - self.trust_moved >= TRUST_RETRY_S:
                self.trust_moved = now
                self.log("trust question on screen; moving %+d to Yes" % (yes - cur))
                self.proc.write("\x1b[B" * (yes - cur) if yes > cur else "\x1b[A" * (cur - yes))
            return False  # Enter only once the cursor shows on the Yes line
        self.log("trust question: the cursor is on Yes; confirming")
        self.proc.write("\r")
        self.trusted = True
        return True


# ---------- the panel's takes ----------
# Space held in an answer box of the reply window (agent-reply.html) drives the hidden Claude Code: the page asks for
# a take when its own rule sees a real hold ("hold"), reads the prompt line about every 100 ms while it lasts ("read":
# the words shown dim at the caret), says when Space is let go ("release") or when it gave the take to Voice to Text
# ("drop"). Every way out ends with the hidden prompt emptied; Enter is never sent.
RATE_S = 0.033         # one Space this often while held, as this PC's keyboard repeats it
GUARD_S = 0.6          # no Space this long after a release: Claude Code's double tap submits
SETTLE_S = 0.35        # after the release, the text must stay the same this long, with no voice word shown, to be final
RELEASE_MIN_S = 0.3    # ... and at least this long after the release (Claude Code waits 200 ms for repeats to stop)
FINAL_WAIT_S = 15      # no final text this long after the release: an error, the take goes to Voice to Text
LISTEN_WAIT_S = 4.0    # no "listening…" or level meter this long after the first Space: an error (0.2 to 0.3 s on 2.1.330, 1.6 s on 2.1.334)
BEAT_S = 1.5           # the page reads at least this often while Space is held; past it the hold is let go
MAX_HOLD_S = 300       # a hold is let go after this long whatever the page says
SLOT_WAIT_S = 2.0      # a new hold waits this long for the last take's prompt to be emptied
BASE_WAIT_S = 0.5      # a hold waits this long for text left in the prompt to go; what stays is left out of the take
CLEAR_ROUNDS = 10      # the prompt is cleared again up to this many times while each round still takes text out
NOT_EMPTIED = "the last take's prompt was not emptied yet"
TRUST_SETTLE_S = 1.0   # the unnumbered trust question gets no key until it has been on screen this long
TRUST_RETRY_S = 0.5    # the trust question's arrow key goes again this often while the cursor has not moved
START_WAIT_S = 30      # the prompt must be drawn this long after the start
RESTART_GAPS = (30, 60, 120, 300, 900, 1800)  # seconds before each further start after a start failed or it died
STEADY_S = 300         # up this long: the next death restarts after the first gap again
BUSY_WORDS = ("keep holding", "listening", "transcribing")
QUIET_NOTES = ("no speech detected",)  # Claude Code's notes that are not errors: shown as a short note
ERROR_WORDS = ("failed", "error", "not available", "unavailable", "sign in", "log in", "/login", "denied",
               "permission", "microphone", "not supported", "timed out")


def alive(pid):
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def same_dir(a, b):
    return os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b or ""))


def slug(path):
    """Claude Code's folder name under ~/.claude/projects for a working folder: every non-alphanumeric character -."""
    return re.sub(r"[^A-Za-z0-9]", "-", path or "")


def long_path(p):
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        return buf.value if ctypes.windll.kernel32.GetLongPathNameW(p, buf, 1024) else p
    except (AttributeError, OSError):
        return p


def read_record(path=None):
    try:
        with open(path or RECORD, encoding="utf-8") as f:
            o = json.load(f)
    except Exception:  # noqa: BLE001
        o = {}
    if not isinstance(o, dict):
        o = {}
    ses = [x for x in o.get("sessions") or [] if isinstance(x, dict) and isinstance(x.get("id"), str)]
    cwds = [c for c in o.get("cwds") or [] if isinstance(c, str)]
    return {"sessions": ses, "cwds": cwds}


_record_lock = threading.Lock()


def note_session(sid, pid=None, cwd=None, kept=False, path=None, now=None):
    """Records a session of a hidden Claude Code (written whole, then swapped in): its id before it starts, its
    process once it runs, the folder as Claude Code wrote it, `kept` once a transcript of it was found. Sessions
    with a transcript stay; of the rest the newest RECORD_KEEP do."""
    path = path or RECORD
    with _record_lock:
        r = read_record(path)
        e = next((x for x in r["sessions"] if x["id"] == sid), None)
        if not e:
            e = {"id": sid, "at": now or time.time()}
            r["sessions"].insert(0, e)
        if pid:
            e["pid"] = int(pid)
        if cwd:
            e["cwd"] = cwd
            if not any(same_dir(cwd, c) for c in r["cwds"]):
                r["cwds"].append(cwd)
        if kept:
            e["kept"] = True
        rest = [x for x in r["sessions"] if not x.get("kept")]
        drop = {x["id"] for x in rest[RECORD_KEEP:]}
        r["sessions"] = [x for x in r["sessions"] if x["id"] not in drop]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(r, f)
            os.replace(tmp, path)
        except OSError:
            pass


def host_folders(record=None):
    """Every way this PC's Claude Code may have written HOST_DIR: as made, in its long form, through a junction to
    its target (realpath), and the forms its sessions really wrote (RECORD "cwds")."""
    forms = [HOST_DIR, long_path(HOST_DIR)]
    try:
        forms.append(os.path.realpath(HOST_DIR))
    except (OSError, ValueError):
        pass
    forms += (record or read_record())["cwds"]
    out = []
    for f in forms:
        if f and not any(same_dir(f, o) for o in out):
            out.append(f)
    return out


def own_cwd(sid, claude_dir=None):
    """The folder Claude Code wrote for session `sid` in its ~/.claude/sessions/<pid>.json; None when not there."""
    folder = os.path.join(claude_dir or os.path.expanduser(r"~\.claude"), "sessions")
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for n in names:
        try:
            with open(os.path.join(folder, n), encoding="utf-8") as f:
                o = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(o, dict) and o.get("sessionId") == sid:
            return o.get("cwd")
    return None


def adopt(claude_dir=None, path=None):
    """Transcripts in the hidden Claude Code's own project folders (host_folders()) are its sessions: recorded as
    kept, so the panel hides them too. A session listed before the record existed is hidden from the next start on.
    Reads names only; nothing is moved or deleted. Answers the ids it recorded."""
    projects = os.path.join(claude_dir or os.path.expanduser(r"~\.claude"), "projects")
    r = read_record(path)
    known = {x["id"] for x in r["sessions"] if x.get("kept")}
    got = []
    for f in host_folders(r):
        try:
            names = os.listdir(os.path.join(projects, slug(f)))
        except OSError:
            continue
        for n in names:
            if n.endswith(".jsonl") and UUID.match(n[:-6]) and n[:-6] not in known:
                got.append(n[:-6])
                known.add(n[:-6])
    for sid in got:
        note_session(sid, kept=True, path=path)
    return got


def host_pids(claude_dir=None, record=None):
    """Live hidden Claude Codes (their ~/.claude/sessions/<pid>.json names a recorded session, or a folder of
    host_folders()): a host left by a panel that was stopped by force, or this one's own."""
    folder = os.path.join(claude_dir or os.path.expanduser(r"~\.claude"), "sessions")
    r = record or read_record()
    ids, dirs = {x["id"] for x in r["sessions"]}, host_folders(r)
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, n), encoding="utf-8") as f:
                o = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(o, dict) and o.get("pid") and alive(o["pid"]) and (
                o.get("sessionId") in ids or any(same_dir(o.get("cwd"), d) for d in dirs)):
            out.append(int(o["pid"]))
    return out


def kill_tree(pid):
    import subprocess
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], stdin=subprocess.DEVNULL, capture_output=True,
                   creationflags=0x08000000)  # CREATE_NO_WINDOW


def segments(status):
    return [x.strip() for x in (status or "").split(" | ") if x.strip()]


def base_of(status):
    """What the voice line shows before a take: left out of what the take reports, except Claude Code's quiet notes
    ("No speech detected." of the last take), which must count when they come again."""
    return {x for x in segments(status) if not any(q in x.lower() for q in QUIET_NOTES)}


def without_base(text, base):
    """A take's words: the prompt's text less what it held before the take began (`base`, which a take never reads).
    A placeholder base is gone once words come; text left by a clear stays in front of them."""
    if base and text.startswith(base):
        return text[len(base):].lstrip()
    return text


def note_for(why):
    """The line the answer box shows when the hidden Claude Code cannot do a take and no Voice to Text server is set
    (so nothing takes it over): `why` (hold()'s or read()'s reason) in the user's words."""
    w = (why or "").lower()
    if "not installed" in w:
        return ("Dictation needs pywinpty and pyte. Double-click install.cmd in the claude-plus-fa folder, then hold "
                "Space again.")
    if "starting" in w or "not started yet" in w or "restarts soon" in w:
        return "Dictation is starting. Hold Space again in a few seconds."
    if "not emptied" in w:
        return "The last dictation is still finishing. Hold Space again."
    return "Dictation stopped: %s. Hold Space again." % (why or "no reason given").rstrip(".")


class Dictation:
    """The panel's one hidden Claude Code and its takes. `log(line)` writes the panel's voice.log (never the text);
    `make` builds the host (tests pass a fake). Every method is safe from any thread."""

    def __init__(self, log=None, make=None, pids=None):
        self.log = log or (lambda s: None)
        self.make = make or (lambda: VoiceHost(log=lambda *a: self.log("host: " + " ".join(map(str, a)))))
        self.pids = pids or host_pids
        self.lock = threading.RLock()
        self.host = None
        self.state = "off"        # off, starting, ready, failed
        self.why = "the hidden Claude Code has not started yet"
        self.fails, self.next_start, self.up_since = 0, 0.0, 0.0
        self.take = None          # the take in hand, until its prompt is emptied
        self.guard_until = 0.0
        self.n = 0                # takes so far, for the log

    # ---- the process ----
    def keep(self, want):
        """Every live pass: start it when wanted and not running (again after RESTART_GAPS when it died or did not
        start); stop it when not wanted. Never blocks."""
        with self.lock:
            if not want:
                if self.host:
                    self.log("not wanted (dictation is set to whisper): stopping")
                    self.stop(wait=False)
                return
            if MISSING:
                self.why = MISSING
                return
            now = time.monotonic()
            if self.state == "starting":
                return
            if self.host and self.host.alive() and self.state == "ready":
                if self.fails and now - self.up_since > STEADY_S:
                    self.fails = 0
                return
            if self.host:  # it stopped, or its screen could not be read
                self.log("the hidden Claude Code %s; restarting in %d s" % (
                    "stopped" if not self.host.alive() else "is not usable (%s)" % self.why, self.gap()))
                old, self.host = self.host, None
                threading.Thread(target=self._end, args=(old,), daemon=True).start()
                self.next_start = now + self.gap()
                self.fails += 1
                self.state, self.why = "off", "the hidden Claude Code stopped; it restarts soon"
                return
            if now < self.next_start:
                return
            self.state, self.why = "starting", "the hidden Claude Code is starting"
            threading.Thread(target=self._start, daemon=True).start()

    def gap(self, i=None):
        i = self.fails if i is None else i
        return RESTART_GAPS[min(max(i, 0), len(RESTART_GAPS) - 1)]

    def _start(self):
        t0 = time.monotonic()
        for pid in self.pids():
            self.log("a hidden Claude Code left by an earlier panel (pid %d): ended" % pid)
            kill_tree(pid)
        try:
            h = self.make()
            h.start()
        except Exception as e:  # noqa: BLE001
            return self._failed(None, "could not start Claude Code: %s" % e)

        def drawn():
            if not h.trusted and h.answer_trust():
                return False
            return h.prompt_cells() is not None
        if not h.wait_for(drawn, START_WAIT_S):
            return self._failed(h, "Claude Code did not show its prompt within %d s" % START_WAIT_S)
        time.sleep(1.0)  # let it finish drawing
        h.clear_line()
        time.sleep(0.3)
        # nothing was ever typed into this prompt: what it shows now is the placeholder, whatever its look
        left = h.learn_empty() if hasattr(h, "learn_empty") else ""
        if left:
            self.log("its empty prompt reads %d characters in the plain look; takes leave them out" % len(left))
        with self.lock:
            if self.state != "starting":  # stopped meanwhile
                threading.Thread(target=self._end, args=(h,), daemon=True).start()
                return
            self.host, self.state, self.why, self.up_since = h, "ready", "", time.monotonic()
        self.log("ready in %.2f s (pid %s)" % (time.monotonic() - t0, h.proc.pid))
        self.remember(h)

    def remember(self, h):
        """The folder this Claude Code wrote for its session goes into RECORD, then any transcript in it is adopted
        (adopt()): a junction or an 8.3 name on this PC is then known as it is written."""
        try:
            cwd = getattr(h, "sid", None) and own_cwd(h.sid)
            if cwd:
                note_session(h.sid, cwd=cwd)
            got = adopt()
            if got:
                self.log("recorded %d earlier session(s) of the hidden Claude Code, now kept out of the list" % len(got))
        except Exception as e:  # noqa: BLE001
            self.log("could not record the hidden Claude Code's folder: %r" % e)

    def _failed(self, h, why):
        with self.lock:
            gap = self.gap()
            self.fails += 1
            self.next_start = time.monotonic() + gap
            self.state, self.why = "off", why
        self.log("%s; next try in %d s" % (why, gap))
        if h:
            self._end(h)

    def _end(self, h):
        try:
            h.stop()
        except Exception as e:  # noqa: BLE001
            self.log("stop failed: %r" % e)

    def stop(self, wait=True):
        """The panel exits (or dictation is set to whisper): the take let go, the hidden Claude Code ended."""
        with self.lock:
            t, self.take = self.take, None
            if t:
                t["stop"].set()
            h, self.host = self.host, None
            self.state, self.why = "off", "the hidden Claude Code was stopped"
        if h:
            if wait:
                self._end(h)
            else:
                threading.Thread(target=self._end, args=(h,), daemon=True).start()

    def usable(self):
        """'' when a take can start now, else why not."""
        h = self.host
        if self.state != "ready" or not h:
            return self.why or "the hidden Claude Code is not ready"
        if not h.alive():
            self.state, self.why = "failed", "the hidden Claude Code stopped"
            return self.why
        if h.prompt_cells() is None:
            self.state, self.why = "failed", "its screen could not be read (no prompt line)"
            return self.why
        return ""

    # ---- takes ----
    def hold(self):
        """A real hold began in an answer box: Space goes to the hidden Claude Code from now on (after the guard).
        {"ok": True}, or {"whisper": why} when this take must go to Voice to Text."""
        end = time.monotonic() + SLOT_WAIT_S
        while True:
            with self.lock:
                if not self.take:
                    break
            if time.monotonic() > end:
                return self._whisper(NOT_EMPTIED)
            time.sleep(0.05)
        with self.lock:
            why = self.usable()
            if why:
                return self._whisper(why)
            h = self.host
        # what a take reads is the whole prompt: text an earlier clear left there would come back as this take's
        # start, in whatever answer box this hold is in (2026-12-15), so the prompt is emptied before a Space goes.
        # Whatever stays (text no Ctrl+U takes out, a placeholder drawn in a look not known) is the take's `base`:
        # read() leaves it out, so it never goes into an answer box, and it never stops a take (2026-12-16: 2.1.348's
        # grey placeholder read as 25 characters made every take "not emptied")
        base = h.typed() or ""
        if base:
            self.log("text left in the hidden prompt before a take (%d characters): emptying it" % len(base))
            h.clear_line()
            h.wait_for(lambda: not h.typed(), BASE_WAIT_S)
            base = h.typed() or ""
            if base and hasattr(h, "learn_empty"):
                # what a clear leaves in a placeholder look is a placeholder whose text changed: learned, it reads ""
                base = h.learn_empty() or ""
            if base:
                self.log("%d characters stay in the hidden prompt: left out of this take" % len(base))
                h.key("\x05")  # Ctrl+E: the take's words go after them
        with self.lock:
            if self.take or self.host is not h:
                return self._whisper(NOT_EMPTIED if self.take else "the hidden Claude Code changed")
            self.n += 1
            now = time.monotonic()
            t = self.take = {"n": self.n, "t0": now, "beat": now, "released": None, "listened": None, "first": None,
                             "text": "", "changed": now, "status": base_of(h.status()), "stop": threading.Event(),
                             "host": h, "end": None, "spaces": 0, "base": base}
        threading.Thread(target=self._spaces, args=(t,), daemon=True).start()
        return {"ok": True}

    def _whisper(self, why):
        self.log("take not taken: %s" % why)
        return {"whisper": why}

    def _spaces(self, t):
        h = t["host"]
        wait = self.guard_until - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        while not t["stop"].is_set():
            now = time.monotonic()
            if now - t["beat"] > BEAT_S or now - t["t0"] > MAX_HOLD_S:
                self.log("take %d: let go (%s)" % (t["n"], "the page stopped reading" if now - t["beat"] > BEAT_S
                                                   else "held over %d s" % MAX_HOLD_S))
                self.release()
                break
            try:
                h.key(" ")
                t["spaces"] += 1
            except Exception as e:  # noqa: BLE001
                self.log("take %d: Space could not be sent: %r" % (t["n"], e))
                break
            t["stop"].wait(RATE_S)

    def release(self):
        """Space was let go: no more Spaces; the take ends when the text settles (read())."""
        with self.lock:
            t = self.take
            if not t or t["released"]:
                return {"ok": bool(t)}
            t["released"] = time.monotonic()
            t["stop"].set()
            self.guard_until = t["released"] + GUARD_S
        return {"ok": True}

    def drop(self, why=""):
        """The page gave this take to Voice to Text, or the hold ended before anything was heard: let go, and empty
        the prompt once whatever Claude Code still writes into it has settled."""
        with self.lock:
            t = self.take
            if not t or t["end"]:
                return {"ok": False}
            t["end"] = time.monotonic()
            self.log("take %d dropped%s" % (t["n"], ": " + why if why else ""))
        self.release()
        threading.Thread(target=self._settle_then_clear, args=(t,), daemon=True).start()
        return {"ok": True}

    def _settle_then_clear(self, t):
        h = t["host"]
        end = time.monotonic() + FINAL_WAIT_S
        last, since = None, time.monotonic()
        while time.monotonic() < end and h.alive():
            cur = (h.typed(), h.status())
            if cur != last:
                last, since = cur, time.monotonic()
            busy = any(w in (cur[1] or "").lower() for w in BUSY_WORDS)
            if (not busy and time.monotonic() - since >= SETTLE_S
                    and time.monotonic() - (t["released"] or 0) >= RELEASE_MIN_S):
                break
            time.sleep(0.05)
        self._clear(t)

    def _clear(self, t):
        """Empty the hidden prompt after a take: rounds of clear_line() while each still takes text out; what is left
        is logged (its length, never the text), and hold() refuses to start on it."""
        h = t["host"]
        left = None
        try:
            for _ in range(CLEAR_ROUNDS):
                if not h.alive():
                    break
                h.clear_line()
                # back to what it held before the take (a placeholder of a look not known, text no clear takes out)
                if h.wait_for(lambda: h.typed() in ("", None, t.get("base") or ""), 1.0):
                    left = None
                    break
                n = len(h.typed() or "")
                if left is not None and n >= left:
                    left = n
                    break
                left = n
            if left:
                self.log("take %d: the prompt could not be emptied (%d characters left)" % (t["n"], left))
        except Exception as e:  # noqa: BLE001
            self.log("take %d: the prompt could not be emptied: %r" % (t["n"], e))
        with self.lock:
            if self.take is t:
                self.take = None

    def read(self):
        """The take as the page shows it: {"phase": "warm" | "listening" | "transcribing" | "done" | "error" |
        "idle", "text": the prompt's words, "note": a short note (Claude Code's "No speech detected."),
        "why": the error}. "done" and "error" end the take (its prompt is emptied right after)."""
        with self.lock:
            t = self.take
            if not t or t["end"]:
                return {"phase": "idle", "text": "", "note": "", "why": ""}
            now = time.monotonic()
            t["beat"] = now
            h = t["host"]
            err, status = "", ""
            text = t["text"]
            if not h.alive():
                err = "the hidden Claude Code stopped"
                self.state, self.why = "failed", err
            else:
                typed, status = h.typed(), h.status()
                if typed is None:
                    err = "its screen could not be read (no prompt line)"
                    self.state, self.why = "failed", err
                else:
                    text = without_base(typed, t["base"])
            new = [s for s in segments(status) if s not in t["status"]]
            low = " | ".join(new).lower()
            note = "" if (text or "").strip() else next((s for s in new if any(q in s.lower() for q in QUIET_NOTES)), "")
            if not err and not note:
                bad = [s for s in new if any(e in s.lower() for e in ERROR_WORDS)]
                if bad:
                    err = "Claude Code says: " + " | ".join(bad)
            if t["listened"] is None and ("listening" in low or (not err and h.metering())):
                t["listened"] = now
            if text != t["text"]:
                t["text"], t["changed"] = text, now
                if text.strip() and t["first"] is None:
                    t["first"] = now
            r = t["released"]
            if not err and r is None and t["listened"] is None and now - t["t0"] > LISTEN_WAIT_S:
                err = "no \"listening…\" within %.1f s of the first Space" % LISTEN_WAIT_S
            if not err and r is not None and now - r > FINAL_WAIT_S:
                err = "no final text within %d s of the release" % FINAL_WAIT_S
            done = (not err and r is not None and now - r >= RELEASE_MIN_S and now - t["changed"] >= SETTLE_S
                    and not any(w in status.lower() for w in BUSY_WORDS))
            if err or done:
                t["end"] = now
                t["stop"].set()
                if r is None:
                    t["released"] = now
                    self.guard_until = now + GUARD_S
                self._log_take(t, err, note)
                threading.Thread(target=self._settle_then_clear if err else self._clear, args=(t,),
                                 daemon=True).start()
                return {"phase": "error" if err else "done", "text": t["text"].strip(), "note": note, "why": err}
            phase = "transcribing" if r is not None else "listening" if t["listened"] is not None else "warm"
            return {"phase": phase, "text": text.strip(), "note": "", "why": ""}

    def _log_take(self, t, err, note):
        def at(k):
            return ("%.2f s" % (t[k] - t["t0"])) if t[k] is not None else "never"
        self.log("take %d: %s; listening at %s, first words at %s, held %.2f s (%d Spaces), ended %.2f s after the "
                 "release, %d characters%s" % (
                     t["n"], "ERROR " + err if err else "done", at("listened"), at("first"),
                     t["released"] - t["t0"], t["spaces"], t["end"] - t["released"], len(t["text"].strip()),
                     ", note %r" % note if note else ""))
