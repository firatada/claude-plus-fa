"""Unit tests of agent-voice-host.py's Dictation (the panel's takes through the hidden Claude Code), with a fake host
that plays Claude Code's hold-to-talk from the Spaces it gets: no Claude Code, no microphone, no window.

    python -I tools/test-voice-host.py
"""
import ast
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("agent_voice_host", os.path.join(ROOT, "agent-voice-host.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.MISSING = ""  # under -I pywinpty and pyte (user packages) are not importable; the fake host needs neither
# the record of the hidden Claude Code's sessions, and its projects and sessions folders, on a temp home: the real
# ~/.claude is never read or written by these tests
HOME_T = tempfile.mkdtemp(prefix="claude-plus-test-voice-home-")
m.RECORD = os.path.join(HOME_T, "state", "agent-panel", "voice-host.json")
_real_adopt, _real_own_cwd = m.adopt, m.own_cwd
m.adopt = lambda claude_dir=None, path=None: _real_adopt(claude_dir or HOME_T, path)
m.own_cwd = lambda sid, claude_dir=None: _real_own_cwd(sid, claude_dir or HOME_T)
# everything ten times faster or so
m.RATE_S, m.GUARD_S, m.SETTLE_S, m.RELEASE_MIN_S = 0.01, 0.2, 0.08, 0.08
m.FINAL_WAIT_S, m.LISTEN_WAIT_S, m.BEAT_S, m.SLOT_WAIT_S = 1.2, 0.5, 0.4, 0.6
m.RESTART_GAPS = (0.2, 0.4)
m.BASE_WAIT_S = 0.2

fails = 0
count = 0


def check(name, ok, detail=""):
    global fails, count
    count += 1
    if not ok:
        fails += 1
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)))


class Fake:
    """Claude Code's hold-to-talk as phase 1 measured it: the 5th quick Space starts listening; words come while
    Spaces keep coming; 200 ms without one ends the hold, "Transcribing…" for a moment, then the final text."""

    def __init__(self, words="merhaba dünya nasılsın", listen=True, note="", error="", unreadable=False,
                 start_fails=False, meter_only=False, wrap=0, stuck=False, placeholder=""):
        self.words, self.listen, self.note, self.error = words.split() if words else [], listen, note, error
        self.meter_only, self.meter = meter_only, False  # 2.1.334: no "listening…", only the level meter
        self.unreadable, self.start_fails = unreadable, start_fails
        self.keys, self.spaces, self.cleared, self.dead = [], [], 0, False
        self.text, self.st, self.trusted = "", "", True
        self.proc = SimpleNamespace(pid=4242)
        self.lock = threading.Lock()
        self.base_status = "ctrl+y to paste deleted text"
        # wrap: the prompt wraps every `wrap` characters and Ctrl+U deletes one wrapped row only, as Claude Code does
        # (the real clear_line() is used); stuck: Ctrl+U deletes nothing; left: what the last clear left in the prompt
        self.wrap, self.stuck, self.left = wrap, stuck, ""
        # placeholder: what an empty prompt reads as when its placeholder's look is not known (2.1.348's grey one
        # before 2026-12-16): no Ctrl+U takes it out, the first words replace it
        self.placeholder = placeholder
        self.final = False  # the hold's final text is in: it stays as it is until a key changes it
        if wrap or stuck:
            self.clear_line = lambda: m.VoiceHost.clear_line(self)

    def start(self):
        if self.start_fails:
            raise OSError("no claude here")

    def alive(self):
        return not self.dead

    def stop(self):
        self.dead = True

    def answer_trust(self):
        return False

    def key(self, s):
        assert "\r" not in s and "\n" not in s, "Enter is never sent"
        with self.lock:
            self.keys.append(s)
            if s == " ":
                if not self.spaces or time.monotonic() - self.spaces[-1] > 0.2:  # Claude Code's hold ends at 200 ms
                    self.left, self.spaces, self.final = self.text, [], False  # on whatever the prompt holds
                self.spaces.append(time.monotonic())
            elif s == "\x15" and not self.stuck:  # Ctrl+U: the last wrapped row goes
                cut = len(self.text) % self.wrap or self.wrap if self.wrap else len(self.text)
                self.text = self.text[:-cut].rstrip() if cut < len(self.text) else ""
                if not self.text:
                    self.spaces, self.st = [], ""

    def prompt_rows(self):
        return -(-len(self.text) // self.wrap) if self.wrap and self.text else 1

    def clear_line(self):
        with self.lock:
            self.text, self.cleared, self.spaces = "", self.cleared + 1, []
            self.st = ""

    def prompt_cells(self):
        return None if self.unreadable else (5, [])

    def sim(self):
        with self.lock:
            sp = self.spaces
            if len(sp) < 5:
                self.st = "keep holding…" if len(sp) >= 2 else self.st
                return
            now = time.monotonic()
            if self.error:
                self.st = self.error
                return
            if not self.listen:
                self.st = "keep holding…"
                return
            held = sp[-1] - sp[4]
            self.meter = False
            if now - sp[-1] < 0.06:  # still held
                self.st, self.meter = ("", True) if self.meter_only else ("listening…", False)
                n = min(len(self.words), int(held / 0.05))
                self.text = " ".join([self.left] + self.words[:n]).strip()
            elif now - sp[-1] < 0.2:
                self.st = "Transcribing…"
            elif not self.final:
                self.st, self.final = self.note, True
                self.text = " ".join([self.left] + self.words).strip()

    def typed(self):
        self.sim()
        return None if self.unreadable else self.text or self.placeholder

    def metering(self):
        self.sim()
        return self.meter

    def status(self):
        self.sim()
        return " | ".join(x for x in (self.base_status, self.st) if x)

    def wait_for(self, pred, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if pred():
                return True
            time.sleep(0.01)
        return pred()


def make_dictation(*fakes):
    made = list(fakes)
    log = []
    d = m.Dictation(log=log.append, make=lambda: made.pop(0), pids=lambda: [])
    return d, log


def ready(d, timeout=4):
    d.keep(True)
    end = time.monotonic() + timeout
    while time.monotonic() < end and d.state != "ready":
        time.sleep(0.02)
    return d.state == "ready"


def take(d, held, read_every=0.04, released_cb=None):
    """Hold for `held` s reading as the page does, let go, read until done or error: (phases, last read)."""
    phases, r = [], None
    t0 = time.monotonic()
    a = d.hold()
    if not a.get("ok"):
        return a, None
    while time.monotonic() - t0 < held:
        r = d.read()
        if not phases or phases[-1] != r["phase"]:
            phases.append(r["phase"])
        if r["phase"] in ("done", "error"):
            return phases, r
        time.sleep(read_every)
    d.release()
    if released_cb:
        released_cb()
    end = time.monotonic() + 3
    while time.monotonic() < end:
        r = d.read()
        if not phases or phases[-1] != r["phase"]:
            phases.append(r["phase"])
        if r["phase"] in ("done", "error", "idle"):
            break
        time.sleep(read_every)
    return phases, r


def slot_free(d, timeout=3):
    end = time.monotonic() + timeout
    while time.monotonic() < end and d.take:
        time.sleep(0.02)
    return d.take is None


# 1. an ordinary take: warm, listening with words, transcribing, done; the prompt emptied; never Enter
f = Fake()
d, log = make_dictation(f)
check("starts and gets ready", ready(d), d.why)
check("emptied the prompt once ready", f.cleared >= 1)
live = []
phases, r = take(d, 0.5)
check("phases warm, listening, transcribing, done", phases[:1] == ["warm"] and "listening" in phases
      and "transcribing" in phases and phases[-1] == "done", phases)
check("final text is what Claude Code wrote", r and r["text"] == "merhaba dünya nasılsın", r)
check("no note, no error", r and not r["note"] and not r["why"], r)
check("prompt emptied after the take", slot_free(d) and f.text == "", (d.take, f.text))
check("only Spaces and line keys sent, never Enter", all(k in (" ",) for k in f.keys), set(f.keys))
check("the log has the take, no text", any(x.startswith("take 1: done") for x in log)
      and not any("merhaba" in x for x in log), log)

# 2. words while held come through read()
f = Fake(words="bir iki üç dört beş altı")
d, _ = make_dictation(f)
ready(d)
d.hold()
seen = set()
for _ in range(20):
    r = d.read()
    if r["text"]:
        seen.add(r["text"])
    time.sleep(0.04)
d.release()
while d.read()["phase"] not in ("done", "error", "idle"):
    time.sleep(0.03)
check("several interim texts while held", len(seen) >= 3, seen)

# 3. "No speech detected." is a note, not an error
f = Fake(words="", note="No speech detected.")
d, _ = make_dictation(f)
ready(d)
phases, r = take(d, 0.4)
check("no speech: done with the note", r and r["phase"] == "done" and r["note"] == "No speech detected."
      and r["text"] == "", r)

# 4. an error on Claude Code's voice line ends the take as an error
f = Fake(error="Voice transcription failed: network error")
d, log = make_dictation(f)
ready(d)
phases, r = take(d, 0.6)
check("error on the voice line: error phase", r and r["phase"] == "error" and "failed" in r["why"], r)
check("error take released at once", d.take is None or d.take["released"] is not None)
check("error logged", any("ERROR" in x for x in log), log)
check("prompt emptied after an error", slot_free(d) and f.text == "")

# 5. no "listening…" within LISTEN_WAIT_S: error, even while still held
f = Fake(listen=False)
d, _ = make_dictation(f)
ready(d)
t0 = time.monotonic()
phases, r = take(d, 2.0)
check("never listening: error while held", r and r["phase"] == "error" and "listening" in r["why"]
      and time.monotonic() - t0 < 1.2, (r, time.monotonic() - t0))

# 5b. Claude Code 2.1.334: no "listening…", only the level meter on the prompt line: it counts as listening
f = Fake(meter_only=True)
d, _ = make_dictation(f)
ready(d)
phases, r = take(d, 0.8)
check("meter alone: listening, then done with the words", "listening" in phases and r and r["phase"] == "done"
      and r["text"] == "merhaba dünya nasılsın", (phases, r))

# 6. a screen that cannot be read: the take goes to Voice to Text
f = Fake()
d, log = make_dictation(f)
ready(d)
f.unreadable = True
a = d.hold()
check("unreadable screen: hold answers whisper", "whisper" in a and "screen" in a["whisper"], a)
check("take not taken, logged with its reason", any("not taken" in x and "screen" in x for x in log), log)

# 7. not started / starting: whisper with the reason
d, _ = make_dictation(Fake())
a = d.hold()
check("not started: whisper", "whisper" in a, a)

# 8. it dies: hold says whisper, keep() restarts after the gap
f1, f2 = Fake(), Fake()
d, log = make_dictation(f1, f2)
ready(d)
f1.dead = True
a = d.hold()
check("dead host: whisper", "whisper" in a and "stopped" in a["whisper"], a)
d.keep(True)  # notices, schedules
check("restart scheduled, not at once", d.host is None and d.state == "off", d.state)
time.sleep(0.25)
check("restarted after the gap", ready(d) and d.host is f2, (d.state, d.why))
phases, r = take(d, 0.4)
check("the restarted host takes holds", r and r["phase"] == "done" and r["text"], r)

# 9. a start that fails backs off
d, log = make_dictation(Fake(start_fails=True), Fake())
d.keep(True)
time.sleep(0.1)
check("failed start: off with the reason", d.state == "off" and "could not start" in d.why, d.why)
d.keep(True)
check("no new start inside the gap", d.state == "off")
time.sleep(0.25)
check("next start after the gap works", ready(d))

# 10. dictation set to whisper: stopped
f = Fake()
d, log = make_dictation(f)
ready(d)
d.keep(False)
time.sleep(0.1)
check("not wanted: host stopped", f.dead and d.host is None and d.state == "off", d.state)

# 11. the page stops reading while Space is "held": let go after BEAT_S
f = Fake()
d, log = make_dictation(f)
ready(d)
d.hold()
time.sleep(0.7)
n = len(f.spaces)
time.sleep(0.15)
check("no reads: Spaces stop", d.take["released"] is not None and len(f.spaces) == n, (d.take["released"], n,
                                                                                      len(f.spaces)))
check("logged why", any("stopped reading" in x for x in log), log)

# 12. the guard: a hold right after a release sends no Space for GUARD_S
f = Fake()
d, _ = make_dictation(f)
ready(d)
phases, r = take(d, 0.3)
slot_free(d)
rel = d.guard_until - m.GUARD_S
d.hold()
time.sleep(0.05)
first = f.spaces[0] if f.spaces else None
check("first Space waits for the guard", first is None or first >= rel + m.GUARD_S - 0.01, (first, rel))
time.sleep(m.GUARD_S)
check("Spaces flow after the guard", len(f.spaces) > 0)
d.release()

# 13. drop: let go, the prompt emptied once settled, the slot free; a second hold waits for it
f = Fake()
d, log = make_dictation(f)
ready(d)
d.hold()
for _ in range(10):
    d.read()
    time.sleep(0.04)
d.drop("given to Voice to Text")
check("dropped take reads idle", d.read()["phase"] == "idle")
check("drop logged", any("dropped: given to Voice to Text" in x for x in log), log)
a = d.hold()  # waits for the slot (SLOT_WAIT_S)
check("hold after drop waits, then works", a.get("ok") and f.text == "", (a, f.text))
d.release()

# 13b. 2026-12-15: a long take's text wraps over more rows than the old clear (3 x 3 Ctrl+U) deleted; its first rows
# stayed in the hidden prompt and the next take, in another answer box, came back with them in front of its own words
long_words = ("Burası zihnimde netleşmedi. Pep örneğinde pep boş olan herkes pep yes satırına uyardı dedik. O yüzden en "
              "iyi sunmadık. İyi de biz bunu kendimiz bilerek yaptık. Normalde böyle durumda olan olmayan bir kolonu "
              "nasıl fark edebilecek ki sistem? Burayı bana best min şeklinde pek çok örnek vererek anlat.")
f = Fake(words=long_words, wrap=12)
d, log = make_dictation(f)
ready(d)
phases, r = take(d, 0.4 + 0.05 * len(long_words.split()))
check("long take: its whole text", r and r["phase"] == "done" and r["text"] == long_words, r)
check("long take: the prompt emptied, every wrapped row", slot_free(d) and f.text == "", f.text)
f.words = "buradaki".split()
phases, r = take(d, 0.6)
check("the next take holds only its own words", r and r["phase"] == "done" and r["text"] == "buradaki", r)

# 13c. text the clear could not take out is never a take's start, and never stops a take: the next take leaves it
# out and holds only its own words (before 2026-12-16 it was refused, "not emptied")
f = Fake(words=long_words, stuck=True)
d, log = make_dictation(f)
ready(d)
phases, r = take(d, 0.4 + 0.05 * len(long_words.split()))
slot_free(d)
check("stuck prompt: the failed clear is logged with what was left", any(
    "could not be emptied" in x and "characters left" in x for x in log), log)
f.words = "buradaki".split()
seen = []
_read = d.read
d.read = lambda: seen.append(_read()) or seen[-1]
phases, r = take(d, 0.6)
d.read = _read
check("stuck prompt: the next take is taken and holds only its own words",
      r and r["phase"] == "done" and r["text"] == "buradaki", (phases, r))
check("stuck prompt: no read of that take shows the old text", seen and not any(
    "Burası" in x["text"] for x in seen), [x["text"][:30] for x in seen])
check("stuck prompt: what stayed is logged as left out", any("left out of this take" in x for x in log), log)

# 13d. 2026-12-16: Claude Code 2.1.348 drew its placeholder grey, not dim; read as 25 characters of text it made
# every hold "not emptied" and each take went to Voice to Text. A placeholder whose look is not known never stops a
# take and never comes into the answer box
f = Fake(words="merhaba dünya", placeholder='Try "refactor <filepath>"')
d, log = make_dictation(f)
ready(d)
seen = []
_read = d.read
d.read = lambda: seen.append(_read()) or seen[-1]
phases, r = take(d, 0.6)
d.read = _read
check("unknown placeholder: the take is taken, its own words only",
      r and r["phase"] == "done" and r["text"] == "merhaba dünya", (phases, r))
check("unknown placeholder: no read shows it", seen and not any("Try" in x["text"] for x in seen),
      [x["text"] for x in seen])
f.words = []
phases, r = take(d, 0.6)
check("unknown placeholder, nothing said: nothing goes in", r and r["phase"] == "done" and r["text"] == "", (phases, r))

# 14. pywinpty or pyte missing: never starts, whisper with the reason
m.MISSING = "pywinpty or pyte is not installed (test)"
d, _ = make_dictation(Fake())
d.keep(True)
a = d.hold()
check("missing packages: whisper with the reason", "not installed" in a.get("whisper", ""), a)
m.MISSING = ""

# 15. host_pids(): a live session file naming a recorded session, or written in one of the host's folders
tmp = tempfile.mkdtemp(prefix="claude-plus-test-voice-")
rec = os.path.join(tmp, "voice-host.json")
try:
    os.makedirs(os.path.join(tmp, "sessions"))
    m.note_session("11111111-1111-4111-8111-111111111111", pid=777, path=rec, now=1000.0)
    for name, o in (("a.json", {"pid": os.getpid(), "cwd": m.HOST_DIR + "\\"}),
                    ("b.json", {"pid": os.getpid(), "cwd": r"C:\elsewhere"}),
                    ("c.json", {"pid": 999999, "cwd": m.HOST_DIR}),
                    ("d.json", {"pid": os.getpid(), "cwd": r"D:\moved\voice-host",
                                "sessionId": "11111111-1111-4111-8111-111111111111"})):
        with open(os.path.join(tmp, "sessions", name), "w") as fh:
            json.dump(o, fh)
    got = m.host_pids(tmp, m.read_record(rec))
    check("host_pids: the live one in HOST_DIR and the live recorded one, whatever its folder",
          got == [os.getpid(), os.getpid()], got)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 15b. the record: an id before the start, the process once it runs, the folder Claude Code wrote, older ones dropped
tmp = tempfile.mkdtemp(prefix="claude-plus-test-voice-")
rec = os.path.join(tmp, "voice-host.json")
try:
    m.note_session("aaaaaaaa-0000-4000-8000-000000000001", path=rec, now=1.0)
    r = m.read_record(rec)
    check("record: the id is there before the process", [x["id"] for x in r["sessions"]] ==
          ["aaaaaaaa-0000-4000-8000-000000000001"] and "pid" not in r["sessions"][0], r)
    m.note_session("aaaaaaaa-0000-4000-8000-000000000001", pid=55, cwd=r"C:\X\Voice-Host", path=rec)
    r = m.read_record(rec)
    check("record: pid and folder added to the same entry", r["sessions"][0].get("pid") == 55 and
          r["cwds"] == [r"C:\X\Voice-Host"] and len(r["sessions"]) == 1, r)
    m.note_session("aaaaaaaa-0000-4000-8000-000000000001", cwd="c:\\x\\voice-host\\", path=rec)
    check("record: a folder written twice is kept once", len(m.read_record(rec)["cwds"]) == 1, m.read_record(rec))
    keep = m.RECORD_KEEP
    m.RECORD_KEEP = 3
    m.note_session("bbbbbbbb-0000-4000-8000-000000000000", kept=True, path=rec)
    for i in range(5):
        m.note_session("cccccccc-0000-4000-8000-00000000000%d" % i, path=rec)
    ids = [x["id"] for x in m.read_record(rec)["sessions"]]
    m.RECORD_KEEP = keep
    check("record: the newest RECORD_KEEP kept, and every session with a transcript",
          ids[:3] == ["cccccccc-0000-4000-8000-00000000000%d" % i for i in (4, 3, 2)] and
          "bbbbbbbb-0000-4000-8000-000000000000" in ids and len(ids) == 4, ids)
    with open(rec, "w") as fh:
        fh.write("not json")
    check("record: an unreadable file reads as empty", m.read_record(rec) == {"sessions": [], "cwds": []})
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 15c. adopt(): transcripts in the host's own project folders (as made, and as Claude Code wrote it on this PC)
tmp = tempfile.mkdtemp(prefix="claude-plus-test-voice-")
rec = os.path.join(tmp, "voice-host.json")
try:
    moved = r"D:\Profiles\someone\AppData\Local\claude-plus\voice-host"  # a junction's target, as written
    m.note_session("dddddddd-0000-4000-8000-000000000000", cwd=moved, path=rec)
    old = "eeeeeeee-0000-4000-8000-000000000000"  # a 2.1.334 transcript from before the record existed
    for folder, files in ((m.slug(m.HOST_DIR), [old + ".jsonl", "notes.txt"]),
                          (m.slug(moved), ["ffffffff-0000-4000-8000-000000000000.jsonl"]),
                          (m.slug(r"C:\Users\x\apps\work"), ["99999999-0000-4000-8000-000000000000.jsonl"])):
        os.makedirs(os.path.join(tmp, "projects", folder))
        for f in files:
            open(os.path.join(tmp, "projects", folder, f), "w").close()
    got = _real_adopt(tmp, rec)
    r = m.read_record(rec)
    kept = {x["id"] for x in r["sessions"] if x.get("kept")}
    check("adopt: the host's transcripts in both folders, nothing else",
          sorted(got) == sorted([old, "ffffffff-0000-4000-8000-000000000000"]) and kept == set(got), (got, r))
    check("adopt: a second run finds nothing new", _real_adopt(tmp, rec) == [])
    check("adopt: nothing moved or deleted", os.path.exists(os.path.join(tmp, "projects", m.slug(m.HOST_DIR), old + ".jsonl")))
    check("slug: as Claude Code names a project folder", m.slug(r"C:\Users\a b\AppData") == "C--Users-a-b-AppData")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 16. the panel: a recorded session is never one of its sessions, whatever its folder or name; "dictation" read as
# claude unless whisper
src = open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8").read()
tree = ast.parse(src)
ns = {"os": os, "json": json, "VOICE_PID_S": 120, "VOICE_RECORD": os.path.join(HOME_T, "panel-voice-host.json"),
      "_voice_seen": {"key": None, "ids": frozenset(), "pids": {}}}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in ("voice_record", "is_voice", "dictation_mode"):
        exec(compile(ast.Module([node], []), "agent-panel.pyw", "exec"), ns)
check("is_voice: no record, nothing is the host", not ns["is_voice"]({"sessionId": "x", "pid": 1, "cwd": m.HOST_DIR}))
m.note_session("12121212-0000-4000-8000-000000000000", path=ns["VOICE_RECORD"], now=5000.0)
m.note_session("12121212-0000-4000-8000-000000000000", pid=4321, path=ns["VOICE_RECORD"])
check("is_voice: a recorded id, in any folder, under any name",
      ns["is_voice"]({"sessionId": "12121212-0000-4000-8000-000000000000", "cwd": r"D:\elsewhere", "name": "x"}))
check("is_voice: its process, started with the record",
      ns["is_voice"]({"sessionId": "other", "pid": 4321, "startedAt": 5001000}))
check("is_voice: a later process given the same number is not",
      not ns["is_voice"]({"sessionId": "other", "pid": 4321, "startedAt": 9000000}))
check("is_voice: the host's folder alone is not enough (no folder test)",
      not ns["is_voice"]({"sessionId": "other", "pid": 1, "cwd": m.HOST_DIR}))
for value, want in ((None, "claude"), ("claude", "claude"), ("Whisper", "whisper"), (" whisper ", "whisper"),
                    ("other", "claude"), (1, "claude")):
    ns["local"] = lambda k, v=value: v
    check("dictation_mode(%r) is %s" % (value, want), ns["dictation_mode"]() == want)

# 17. note_for(): the reason in the user's words, when no Voice to Text server is set
check("note_for: starting", m.note_for("the hidden Claude Code is starting").startswith("Dictation is starting."))
check("note_for: not started yet", "starting" in m.note_for("the hidden Claude Code has not started yet"))
check("note_for: missing packages names install.cmd", "install.cmd" in m.note_for(m.MISSING or "pyte is not installed"))
check("note_for: slot", m.note_for("the last take's prompt was not emptied yet").startswith("The last dictation"))
n = m.note_for("Claude Code says: Voice mode requires sign in.")
check("note_for: other reasons quoted, one full stop", n == "Dictation stopped: Claude Code says: Voice mode requires "
      "sign in. Hold Space again.", n)

# 18. the panel's ReplyApi.voice(): a take goes to Voice to Text only when claude-plus.local.json names a server;
# without one it ends with a note, and nothing else is called
ns2 = {"os": os, "VOICE_DIR": m.HOST_DIR, "base64": None, "json": json}
for node in tree.body:
    if (isinstance(node, ast.FunctionDef) and node.name == "dictation_mode" or isinstance(node, ast.ClassDef)
            and node.name == "ReplyApi" or isinstance(node, ast.Assign)
            and any(getattr(t, "id", "") == "WHISPER_UNSET" for t in node.targets)):
        exec(compile(ast.Module([node], []), "agent-panel.pyw", "exec"), ns2)
vlog = []
ns2["voice_log"] = lambda *a: vlog.append(" ".join(map(str, a)))


def api_for(voice, server, mode=None):
    ns2["local"] = lambda k: mode if k == "dictation" else None
    p = SimpleNamespace(voice=voice, voice_mod=m, server_set=lambda: server)
    return ns2["ReplyApi"](p)


class NotReady:  # a host that cannot take it, and fails if anything but hold() and keep() is asked
    state, host = "starting", None

    def hold(self):
        return {"whisper": "the hidden Claude Code is starting"}

    def keep(self, want):
        pass

    def read(self):
        return {"phase": "error", "text": "", "note": "", "why": "no \"listening…\" within 2.5 s of the first Space"}


a = api_for(NotReady(), server=False).voice("hold")
check("no server set, host not ready: a note, no whisper", a == {"note": m.note_for("the hidden Claude Code is starting")}, a)
a = api_for(NotReady(), server=True).voice("hold")
check("server set, host not ready: whisper as before", a == {"whisper": "the hidden Claude Code is starting"}, a)
a = api_for(None, server=False).voice("hold")
check("no server set, no voice host module: a note", "note" in a and "whisper" not in a, a)
a = api_for(NotReady(), server=False, mode="whisper").voice("hold")
check("no server set, dictation=whisper: the setting's note", a == {"note": ns2["WHISPER_UNSET"]}, a)
a = api_for(NotReady(), server=True, mode="whisper").voice("hold")
check("server set, dictation=whisper: whisper", a == {"whisper": ""}, a)
r = api_for(NotReady(), server=False).voice("read")
check("no server set, an error mid-take: fallback false with the note",
      r.get("fallback") is False and r.get("note", "").startswith("Dictation stopped: no \"listening…\""), r)
r = api_for(NotReady(), server=True).voice("read")
check("server set, an error mid-take: no fallback flag (Voice to Text takes it)", "fallback" not in r, r)

# the trust question (VoiceHost.answer_trust on a scripted screen): numbered, the number; unnumbered, nothing until
# it has stood TRUST_SETTLE_S, the arrow (again only after TRUST_RETRY_S), Enter only once the cursor shows on Yes
def trust_host(screen):
    h = m.VoiceHost.__new__(m.VoiceHost)
    h.log, h.trusted, h.trust_seen, h.trust_moved = (lambda *a: None), False, None, 0.0
    h.sent, h.screen_text = [], screen
    h.proc = SimpleNamespace(write=h.sent.append)
    h.text = lambda: h.screen_text
    return h


m.TRUST_SETTLE_S, m.TRUST_RETRY_S = 0.15, 0.1
ON_NO = " Quick safety check: Is this a project you created or one you trust?\n ❯ No, exit\n   Yes, I trust this folder\n"
ON_YES = " Quick safety check: Is this a project you created or one you trust?\n   No, exit\n ❯ Yes, I trust this folder\n"
h = trust_host(" Do you trust the files in this folder?\n ❯ 1. Yes, proceed\n   2. No, exit\n")
check("trust, numbered: its number at once", h.answer_trust() and h.sent == ["1"] and h.trusted, h.sent)
h = trust_host(ON_NO)
r1 = h.answer_trust()
check("trust, unnumbered: no key before it has stood", not r1 and h.sent == [] and not h.trusted, h.sent)
time.sleep(0.2)
r2, r3 = h.answer_trust(), h.answer_trust()
check("trust, unnumbered: one arrow down, no Enter while the cursor is on No",
      not r2 and not r3 and h.sent == ["\x1b[B"] and not h.trusted, h.sent)
time.sleep(0.12)
h.answer_trust()
check("trust, unnumbered: the arrow again when the cursor has not moved", h.sent == ["\x1b[B", "\x1b[B"], h.sent)
h.screen_text = ON_YES
check("trust, unnumbered: Enter once the cursor shows on Yes",
      h.answer_trust() and h.sent[-1] == "\r" and h.sent.count("\r") == 1 and h.trusted, h.sent)
h = trust_host(" Some other screen\n")
check("no trust question: nothing sent", not h.answer_trust() and h.sent == [], h.sent)

# the real screen (pyte, a user package: the user site is added for this part only): Claude Code's empty prompt as
# 2.1.347 (dim) and 2.1.348 (grey true colour) draw it, bytes as captured on 2026-12-16; after learn_empty() it reads
# empty, typed text still reads, and true colours are read as colours
import site  # noqa: E402
if site.getusersitepackages() not in sys.path:
    sys.path.append(site.getusersitepackages())
s2 = importlib.util.spec_from_file_location("agent_voice_host_screen", os.path.join(ROOT, "agent-voice-host.py"))
ms = importlib.util.module_from_spec(s2)
s2.loader.exec_module(ms)
RULE = "\x1b[38;2;138;138;138m" + "─" * 120 + "\x1b[39m"
EMPTY = {
    "2.1.347": '❯\xa0\x1b[2mTry\x1b[7G"write\x1b[14Ga\x1b[16Gtest\x1b[21Gfor\x1b[25G<filepath>"\x1b[22m',
    "2.1.348": '❯\xa0\x1b[38;2;95;95;95mTry\x1b[7G"refactor\x1b[17G<filepath>"\x1b[39m',
}
if ms.MISSING:
    check("pyte and pywinpty importable for the screen checks", False, ms.MISSING)
else:
    for ver, line in EMPTY.items():
        h = ms.VoiceHost(cols=120, rows=10)
        h.proc = SimpleNamespace(write=lambda d: None)
        h.stream.feed("\r\n" + RULE + "\r\n" + line + "\r\n" + RULE)
        left = h.learn_empty()
        check(ver + ": the empty prompt reads empty", left == "" and h.typed() == "", (left, h.typed()))
        h.stream.feed("\x1b[3;3Habc def\x1b[K")
        check(ver + ": typed text still reads", h.typed() == "abc def", h.typed())
        # 2026-12-16: 2.1.348 draws the words of a take still being heard (its interim range) in the placeholder's
        # grey; read as placeholder they showed only once final, after Space was let go. Words in the placeholder's
        # look read as words; only the placeholder's own text is left out
        look = line[2:line.index("Try")]
        h.stream.feed("\x1b[3;3H" + look + "merhaba dünya\x1b[0m\x1b[K")
        check(ver + ": words in the placeholder's look read while held", h.typed() == "merhaba dünya", h.typed())
        h.stream.feed("\x1b[3;3Hbir iki " + look + "üç dört\x1b[0m\x1b[K")
        check(ver + ": final words and words still heard read together", h.typed() == "bir iki üç dört", h.typed())
        h.stream.feed("\x1b[3;1H\x1b[K" + line + "\x1b[0m\x1b[3;60H\x1b[38;2;95;95;95m▂▅▃\x1b[0m")
        check(ver + ": the placeholder beside the level meter still reads empty", h.typed() == "", h.typed())
    # a placeholder whose text changes (another example, a later version): learned again once a clear leaves it
    h = ms.VoiceHost(cols=120, rows=10)
    h.proc = SimpleNamespace(write=lambda d: None)
    h.stream.feed("\r\n" + RULE + "\r\n" + EMPTY["2.1.348"] + "\r\n" + RULE)
    h.learn_empty()
    h.stream.feed('\x1b[3;3H\x1b[38;2;95;95;95mTry "fix lint errors"\x1b[0m\x1b[K')
    check("a new placeholder text reads until learned", h.typed() == 'Try "fix lint errors"', h.typed())
    check("a new placeholder text, learned, reads empty", h.learn_empty() == "" and h.typed() == "", h.typed())

    class ScreenFake(Fake):
        """The fake hold-to-talk drawn on the real screen as 2.1.348 draws it: the grey placeholder on an empty
        prompt, the words still being heard in the same grey, the final words plain."""

        def __init__(self, **kw):
            super().__init__(**kw)
            self.scr = ms.VoiceHost(cols=120, rows=10)
            self.scr.proc = SimpleNamespace(write=lambda d: None)

        def draw(self):
            grey = "\x1b[38;2;95;95;95m"
            body = grey + 'Try "refactor <filepath>"' if not self.text else (
                self.text if self.final else grey + self.text)
            self.scr.stream.feed("\x1b[H\x1b[2J\r\n" + RULE + "\r\n❯\xa0" + body + "\x1b[0m\r\n" + RULE)

        def learn_empty(self):
            self.draw()
            return self.scr.learn_empty()

        def typed(self):
            self.sim()
            self.draw()
            return self.scr.typed()

    f = ScreenFake(words="bir iki üç dört beş altı")
    d, log = make_dictation(f)
    ready(d)
    seen = []
    d.hold()
    for _ in range(20):
        r = d.read()
        if r["phase"] == "listening" and r["text"]:
            seen.append(r["text"])
        time.sleep(0.04)
    d.release()
    while d.read()["phase"] not in ("done", "error", "idle"):
        time.sleep(0.03)
    check("2.1.348's screen: words show while Space is held", len(set(seen)) >= 3, seen)
    check("2.1.348's screen: no read shows the placeholder", not any("Try" in x for x in seen), seen)
    import re  # noqa: E402
    got = [re.search(r"first words at ([\d.]+) s, held ([\d.]+) s", x) for x in log if "take 1: done" in x]
    check("2.1.348's screen: the take's first words are logged before the release",
          got and got[0] and float(got[0].group(1)) < float(got[0].group(2)), log)
    f.words = []
    phases, r = take(d, 0.4)
    check("2.1.348's screen, nothing said: nothing goes in", r and r["phase"] == "done" and r["text"] == "", r)
    h = ms.VoiceHost(cols=120, rows=10)
    h.stream.feed("\x1b[38;2;95;95;95mx\x1b[38;5;196my\x1b[2mz")
    b = h.screen.buffer[0]
    check("true colour and 256 colours read as colours, dim kept as italics",
          (b[0].fg, b[0].italics, b[1].fg, b[1].italics, b[2].italics) == ("5f5f5f", False, "ff0000", False, True),
          [(b[i].fg, b[i].italics) for i in range(3)])

shutil.rmtree(HOME_T, ignore_errors=True)
print("%d checks, %d failed" % (count, fails))
sys.exit(1 if fails else 0)
