# The Field Agents reply window's rules, loaded by agent-panel.pyw (importlib): Claude's replies in a session since
# the prompt the user last typed there, read from its transcript a piece at a time; the answers drafted under them,
# kept per session until they are sent; the replies pinned per session; the text Send to Session pastes into the
# session's prompt (each reply answered, whole, with the answers inside it), which Copy puts on the clipboard;
# Holding Space dictates through a local speech-to-text server (Dictation). A picture or file pasted or dropped into an
# answer box stands in its text where it went in, as a token (TOKEN) holding its path; it goes out as its number there
# and its path after the answer, then every picture's path alone at the end (with_files(), image_tail()), in one paste
# by Send to Session as in Copy; pictures saved by clip_files() in FILES.
#
# A reply is the text of one main-thread assistant message that ended its turn (stop_reason "end_turn"): its text
# blocks, joined. While the session's turn runs (live), the text of every main-thread message so far counts, also
# the text Claude writes between tool calls (a message that ended in "tool_use"; counts()), and goes when the turn
# ends, unless an answer not sent stands under it or its answer box is open (kept: counts()), so nothing typed under it
# leaves the window. Not a reply: thinking, tool calls and their results, a subagent's lines (isSidechain), Claude Code's own
# <synthetic> messages and API error messages. Several replies can follow one prompt (a background task's notification starts a turn
# of its own); every one since the prompt is kept, in order. A prompt the user types starts the list afresh.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import ctypes, datetime, json, ntpath, os, re, subprocess, threading, time, urllib.parse

TAIL = 4 * 1048576     # bytes read from a transcript's end at the first read; MORE when no prompt is in them
MORE = 32 * 1048576
LIVE_POLL = 3          # seconds between two reads of a transcript while its session works
DRAFTS = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "reply-drafts.json")
PINS = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "reply-pins.json")
FILES = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "reply-files")  # pictures pasted into a box
FILE_KEEP = 24 * 3600   # seconds a saved picture outlives the last answer holding it (sweep_files())
FILES_MAX = 20          # pictures and files one answer holds
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")  # what Claude Code attaches when a pasted line is only its path
# A picture or file inside an answer's text, where it was pasted or dropped: its path between two private-use marks
# (the page's chip; agent-reply.html TOK).
TOKEN = re.compile("\ue000([^\ue000\ue001]+)\ue001")
PIN_MAX = 8            # pinned replies per session
PIN_NAME_MAX = 80      # characters of a pin's own name (its chip shows it cut with "…", its tooltip whole)
MARKER = re.compile(r"(?<!\S):(\d+)(?!\S)")  # a ":N" as quote-reply.py reads it
# HEAD asks Claude to act (asked 2026-11-29: a heading that only explained the format sometimes drew a reply close
# to its own quoted one), and says that what was left without a comment stands as written while an unanswered question
# or choice is still open (asked 2026-12-04, answer-in-place.md); %s is "your reply of HH:MM", or "your reply" without a time.
HEAD = ('I read %s and wrote my answers inside it, each under the part it is about (your reply is quoted with "> ", '
        'my answers start with "My answer"). Act on my answers; do not repeat your reply. '
        'What I did not comment on stands as you wrote it; but any question or choice you put to me that I did not '
        'answer is still open, so ask it again instead of deciding it yourself.')
ANSWER = 'My answer to "%s":'  # leads a block's own answer inside the quoted reply, naming the block's first line
ANSWER_BARE = "My answer:"  # leads an answer whose passage has no text to name
PLAIN = '%s, quoted with "> ":'  # leads a reply sent with no answer in it, and each reply sent under TOGETHER
# Latest holding several replies is one answer to work on (asked 2026-12-02): once any has an answer, every reply goes
# under one TOGETHER line, each under its own PLAIN heading; %s is "your 3 replies of 21:57 to 22:20" (no times when
# one is unknown), as the whole answer's WHOLE_LEAD names them too.
TOGETHER = ('I read %s and wrote my answers inside them, each under the part it is about (each reply is quoted with '
            '"> " under its own heading, my answers start with "My answer"). Act on my answers; do not repeat your replies. '
            'What I did not comment on stands as you wrote them; but any question or choice you put to me that I did '
            'not answer is still open, so ask it again instead of deciding it yourself.')
AREA = 'My answer to all %d blocks from "%s" down to here, as a whole:'  # leads an area's answer, after its last line
# The whole reply answered (the footer's box, "Answer the whole reply"; asked 2026-11-29): its key's block part is WHOLE
# ("<message id>#whole"), and its answer goes last of all, after the reply's last quoted line, led by WHOLE_LEAD with
# the reply named as HEAD names it ("your whole reply of HH:MM", "your whole reply" without a time).
WHOLE = "whole"
OLDER = "older whole"  # the whole answer an older reply kept: as WHOLE, but together() leaves it under its own reply
WHOLE_LEAD = "My answer to %s, as a whole:"
# A table's body row is a block of its own (asked 2026-12-05, answer-in-place.md): its key's block part is
# "<table>.<row>" (ROW), rows a to b answered as a whole (a drag over them) "<table>.<a>-<b>" (ROWS). Their answers go
# after the table's last line, in the order handed (the page's: row order, then the table's own), so the quoted table
# stays whole; each names its row by the row's first cell.
ROW, ROWS = "row", "rows"
ROW_LEAD = 'My answer to row "%s" of the table:'
ROWS_LEAD = 'My answer to the %d rows from "%s" to "%s" of the table, as a whole:'
ROW_KEY = re.compile(r"\d+\.\d+(-\d+)?")
NAME_CUT = 60          # characters of the first line named in ANSWER and AREA
ROWS_LABEL = 'Rows "%s" to "%s" of the table'  # framed rows' chip words (area_label())
ROW_LABEL = 'Row "%s" of the table'  # one row pinned from its box
TABLE_SEP = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")  # a table's dash row, as the page's SEP reads it
FENCE = re.compile(r"(`{3,}|~{3,})")  # a code fence (a stripped line), as the page's blocks() opens a code block


def stamp(ts):
    """An ISO time from a transcript line ("2026-11-23T10:15:00.123Z") as epoch seconds, or None."""
    try:
        return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def reply_part(o):
    """(message id, [text, ...], stop_reason, epoch) of a transcript line that is part of a main-thread assistant
    message, else None. Claude Code writes one line per content block, each carrying the message's stop_reason."""
    if o.get("type") != "assistant" or o.get("isSidechain") or o.get("isApiErrorMessage"):
        return None
    m = o.get("message")
    if not isinstance(m, dict) or m.get("model") == "<synthetic>":
        return None
    c = m.get("content")
    texts = [c] if isinstance(c, str) else [b.get("text") or "" for b in c or []
                                             if isinstance(b, dict) and b.get("type") == "text"]
    return m.get("id") or o.get("uuid"), [t for t in texts if t.strip()], m.get("stop_reason"), stamp(o.get("timestamp"))


# Claude Code's line after a turn the user stopped with Esc ("[Request interrupted by user]", "... for tool use]"):
# a main-thread user line, measured over this PC's transcripts (2026-12-13).
INTERRUPT = "[Request interrupted by user"


def interrupt_line(o):
    """Whether a transcript line is Claude Code's INTERRUPT line: the user stopped the turn."""
    if o.get("type") != "user" or o.get("isSidechain"):
        return False
    c = (o.get("message") or {}).get("content")
    t = c if isinstance(c, str) else "".join(b.get("text") or "" for b in c or []
                                             if isinstance(b, dict) and b.get("type") == "text")
    return t.lstrip().startswith(INTERRUPT)


# Where a turn ends (asked 2026-12-13: with a background agent running the Reply view stayed Still working while the
# terminal took prompts). Claude Code 2.1.346 keeps "busy" in the session file for as long as a background agent runs,
# across the turns that end meanwhile; only the transcript tells the turn's end. Measured read-only over 450 transcripts
# of this PC's last 20 days (2.1.261 to 2.1.346): every interactive turn that ends writes a main-thread system line
# TURN_END (9,472 of them); one the user stops writes INTERRUPT instead (63 of 64 times the next line is a new prompt);
# a local command (/usage, /rename) after the end writes user lines starting with LOCAL that start no turn; any other
# main-thread user or assistant line is a turn running (also a meta line: a wake-up or a Stop hook's feedback resumes a
# turn through one). A headless run (sdk-cli) writes no TURN_END; it is never a tab.
TURN_END = "turn_duration"
LOCAL = ("<local-command-", "<command-name>", "<command-message>", "<command-args>")


def turn_mark(o):
    """What a transcript line says of the session's turn: True it has ended, False it runs, None nothing."""
    t = o.get("type")
    if o.get("isSidechain") or t not in ("user", "assistant", "system", "attachment"):
        return None
    if t == "system":
        return True if o.get("subtype") == TURN_END else None
    if t == "attachment":
        return False if (o.get("attachment") or {}).get("type") == "queued_command" else None
    if t == "user":
        if interrupt_line(o):
            return True
        c = (o.get("message") or {}).get("content")
        lead = (c if isinstance(c, str) else "".join(b.get("text") or "" for b in c or []
                                                      if isinstance(b, dict) and b.get("type") == "text")).lstrip()
        if lead.startswith(LOCAL):
            return None
    return False


def ignored(e, replies, busy):
    """Whether an exchange (History's {..., "asst", "cut"}) is left out of the reply window altogether (asked
    2026-12-13): a prompt cancelled with no reply. Measured read-only over 8,992 prompts of this PC's transcripts
    (2026-12-13), Claude Code leaves two kinds: Esc during the turn writes its INTERRUPT line after the prompt ("cut");
    Esc right after sending takes the prompt back into the input box and writes nothing more after it, no assistant
    line of any kind, not even its own error message ("asst" False), and the prompt sent next goes back to the same
    parent, so History already drops it as a rewind's branch (171 of 179 such prompts). busy: this is the newest
    exchange and the session's turn runs or waits, so its first line may still come."""
    return not replies and (bool(e.get("cut")) or not e.get("asst") and not busy)


def latest_view(x, now, busy, replies):
    """Which exchanges the reply window shows (asked 2026-12-13: a prompt with no reply text never blanks the view).
    x: History.x, newest first; now: the newest's replies as Latest takes them (Transcript.replies(live)); busy: the
    session's turn runs or waits; replies(i): the replies of x[i] (History.replies). Returns (latest, pending, kept):
    latest the index Latest shows, the newest exchange with replies that is not ignored(); pending the index of a newer
    prompt still without a reply's text (the head says it is worked on), else None; kept the indexes the history list
    holds, newest first, from latest on, ignored() ones left out. No reply at all yet: (0, None, every index), as
    before."""
    reps = lambda i: now if i == 0 else replies(i)
    kept = [i for i in range(len(x)) if not ignored(x[i], reps(i), busy and i == 0)]
    shown = next((i for i in kept if reps(i)), None)
    if shown is None:
        return 0, None, list(range(len(x)))
    return shown, kept[0] if kept[0] < shown else None, [i for i in kept if i >= shown]


def counts(m, live, kept=False):
    """Whether a message (as Transcript keeps it) is a reply shown. The one place that picks them: a message that ended
    its turn; while the turn runs (live) every main-thread message with text, also one that ended in tool_use; after
    it, such a text still while it is kept (asked 2026-12-27: an answer typed under it while Claude worked must not
    disappear when the turn ends): an answer not sent stands under it, or its answer box is open (the panel's
    kept_ids()). A filter on the live text is a change here alone."""
    return bool(m["texts"]) and (live or m["stop"] == "end_turn" or kept)


class Transcript:
    """One session's transcript, read from where the last read stopped: the prompt last typed ({"at", "text"}) and
    the assistant messages since it. typed(o) is the panel's typed_prompt(): the text of a line the user typed, else
    None."""

    def __init__(self, path, typed):
        self.path, self.typed = path, typed
        self.pos, self.prompt, self.msgs, self.seen = None, None, {}, set()
        self.ended = None  # the turn has ended (turn_mark()) by the last line read; None: nothing read says
        self.at = 0  # when it was last read (due())

    def read(self):
        """Reads what was written since the last read (the first time, the end of the file back to the prompt);
        a file that got shorter is read again from the start. True when anything new was read."""
        self.at = time.time()
        size = os.path.getsize(self.path)
        if self.pos is not None and size < self.pos:
            self.pos, self.prompt, self.msgs, self.seen, self.ended = None, None, {}, set(), None
        if self.pos == size:
            return False
        if self.pos is None:
            for n in (TAIL, MORE):
                start = max(0, size - n)
                self.prompt, self.msgs, self.seen, self.ended = None, {}, set(), None
                end = self.feed(start, size, whole=start == 0)
                if self.prompt or start == 0:
                    break
        else:
            end = self.feed(self.pos, size, whole=True)
        changed = self.pos != end
        self.pos = end
        return changed

    def feed(self, start, size, whole):
        """Reads bytes start..size, line by line; returns the offset after the last whole line (a line still being
        written waits for the next read). whole: start is at the beginning of a line."""
        with open(self.path, "rb") as f:
            f.seek(start)
            data = f.read(size - start)
        cut = data.rfind(b"\n") + 1
        lines = data[:cut].split(b"\n")
        if not whole and lines:
            lines = lines[1:]  # a tail starts inside a line
        for line in lines:
            if (b'"assistant"' not in line and b'"user"' not in line and b'"queued_command"' not in line
                    and b'"turn_duration"' not in line):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict):
                self.line(o)
        return start + cut

    def line(self, o):
        uid = o.get("uuid")
        if uid and uid in self.seen:
            return
        if uid:
            self.seen.add(uid)
        mark = turn_mark(o)
        if mark is not None:
            self.ended = mark
        t = self.typed(o)
        if t:
            self.prompt, self.msgs = {"at": stamp(o.get("timestamp")), "text": t}, {}
            return
        part = reply_part(o)
        if not part:
            return
        mid, texts, stop, at = part
        m = self.msgs.setdefault(mid, {"texts": [], "stop": None, "at": at})
        m["texts"] += texts
        m["stop"] = stop or m["stop"]
        m["at"] = at or m["at"]

    def due(self, busy):
        """Whether the transcript is read now: always when its session is not busy and at first sight; while the
        session works, every LIVE_POLL seconds (the turn's text shows as it is written)."""
        return not busy or self.pos is None or time.time() - self.at >= LIVE_POLL

    def replies(self, live=False, keep=()):
        """[{"id", "at", "text"}], every reply since the prompt, oldest first. live: the session's turn is still
        running, so its text so far is shown too; keep: message ids whose text stays after the turn (counts())."""
        return [{"id": mid, "at": m["at"], "text": "\n\n".join(m["texts"])} for mid, m in self.msgs.items()
                if counts(m, live, mid in keep)]


# ---------- the history list: a session's earlier exchanges ----------
# An exchange is one prompt the user typed and Claude's replies to it (asked 2026-12-06). The reply window lists a
# session's exchanges at its left, newest first, PAGE at a time; Show Older adds PAGE more. They are read from the
# transcript's end back, BLOCK bytes at a time, never the whole file at once: a call stops once it knows the exchanges
# asked for, at the file's start, or after LOOK bytes (the next press goes on from there). Nothing goes to a model.
PAGE = 10              # exchanges a page of the history list holds
BLOCK = 1048576        # bytes read at a time, from the end back
LOOK = 32 * 1048576    # bytes one call reads back at most
PROMPT_CUT = 300       # characters of a prompt kept for its row (the row shows its first words, its tooltip more)


def _new_msg():
    return {"texts": [], "stop": None, "at": None}


def replies_ids(msgs):
    """The ids of an exchange's messages that are replies (replies_of())."""
    return {r["id"] for r in replies_of(msgs)}


def replies_of(msgs, keep=()):
    """[{"id", "at", "text"}] of an exchange's messages, as Transcript.replies() gives them at rest."""
    return [{"id": mid, "at": m["at"], "text": "\n\n".join(m["texts"])} for mid, m in msgs.items()
            if counts(m, False, mid in keep)]


class History:
    """One session's exchanges, newest first: x = [{"id", "at", "text", "msgs", "off", "asst", "cut"}], asst: an
    assistant line of any kind followed the prompt, cut: Claude Code's INTERRUPT line did (ignored()); id the prompt line's uuid
    (its offset when it has none), text the prompt cut at PROMPT_CUT, full the whole prompt as full(o) gives it (the
    box over an older exchange's replies; left out without full), msgs its messages as Transcript keeps them, off the
    prompt line's offset. Read back from `end` (the offset Transcript read up to, so the newest exchange here is the
    one the window shows as Latest) by older(), and on as Transcript reads on by refresh(end). typed(o) is the
    panel's typed_prompt(), full(o) its prompt_text().

    Only the conversation as it stands is listed (asked 2026-12-06): a rewind (Esc Esc, /rewind) writes nothing until
    the next prompt, which Claude Code chains (parentUuid) to the line the conversation went back to, so every line
    between that line and the prompt in the file is a branch the rewind left. Read back, a prompt's parent is looked
    for and everything after it up to the prompt is passed over (`skip`); read on, a prompt whose parent stands before
    exchanges already listed drops them. Their replies' ids are kept in `gone`, so their answers are kept (hidden)."""

    def __init__(self, path, typed, full=None):
        self.path, self.typed, self.full = path, typed, full
        self.gone = set()
        self.reset()

    def reset(self):
        self.x, self.pending, self.seen = [], {}, set()
        self.flags = {"asst": False, "cut": False}  # read back: what the lines after the next prompt read showed
        self.top = self.low = None  # read from low up to top
        self.carry = b""  # the start of the line the last block read back began inside
        self.done = False  # read back to the file's start
        self.skip = None  # read back: the parent of the last prompt read, until it is found (a rewind's branch)
        self.passed = []  # the lines passed over meanwhile, newest first (read again when that line is not found)
        self.where = {}  # uuid -> offset of every line of the conversation read (read on: a prompt's parent)

    def events(self, data, base):
        """(kind, value, uuid, parent) of the whole lines in data (base: data's offset in the file), in file order:
        ("prompt", {id, at, text, off}), ("part", reply_part()) and ("line", None) for any other line of the
        conversation (Claude Code writes "parentUuid" first on each; its parent is followed through a rewind); a line
        seen before (its uuid) and a sidechain's are left out."""
        out, at = [], base
        for line in data.split(b"\n"):
            off, at = at, at + len(line) + 1
            if b'"assistant"' not in line and b'"user"' not in line and b'"queued_command"' not in line \
                    and not line.startswith(b'{"parentUuid"'):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            uid = o.get("uuid")
            if uid:
                if uid in self.seen:
                    continue
                self.seen.add(uid)
                self.where[uid] = off
            parent = o.get("parentUuid") or o.get("logicalParentUuid")
            t = self.typed(o)
            if t:
                e = {"id": uid or "@%d" % off, "at": stamp(o.get("timestamp")), "text": t[:PROMPT_CUT], "off": off}
                if self.full:
                    e["full"] = self.full(o)
                # a rewind writes a typed prompt (a user line); a prompt queued while Claude works is never one
                out.append(("prompt", e, uid, parent if o.get("type") == "user" else None))
                continue
            if interrupt_line(o):
                out.append(("cut", None, uid, parent))
                continue
            p = reply_part(o)
            kind = "part" if p else "asst" if o.get("type") == "assistant" else "line"  # asst: <synthetic>, API error
            out.append((kind, p, uid, parent))
        return out

    def older(self, want, end=None, look=LOOK):
        """Reads back until want exchanges are known, the file's start is reached, or look bytes were read in this
        call. end: where the first call starts (Transcript.pos); the file's last whole line when None. True when
        anything new came."""
        with open(self.path, "rb") as f:
            if self.top is None:
                if end is None:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - BLOCK))
                    tail = f.read()
                    end = size - len(tail) + tail.rfind(b"\n") + 1
                self.top = self.low = end
                self.done = end == 0
            n, read = len(self.x), 0
            while len(self.x) < want and not self.done and read < look:
                start = max(0, self.low - BLOCK)
                f.seek(start)
                data = f.read(self.low - start) + self.carry
                read += self.low - start
                self.low = start
                if start:
                    cut = data.find(b"\n") + 1
                    if not cut:  # one line longer than BLOCK: all of it waits for the next block
                        self.carry = data
                        continue
                    self.carry, data = data[:cut], data[cut:]
                else:
                    self.carry, cut, self.done = b"", 0, True
                for ev in reversed(self.events(data, start + cut)):
                    self.back(ev)
            if self.done and self.skip:  # the line went back to is not in the file: nothing was a rewind's branch
                self.skip, passed, self.passed = None, self.passed, []
                for ev in passed:
                    self.back(ev, replay=True)
        return len(self.x) > n

    def back(self, ev, replay=False):
        """One line read back (events()' tuple, newest first)."""
        kind, v, uid, parent = ev
        if self.skip:  # on a branch a rewind left: passed over up to the line the prompt went back to
            if uid != self.skip:
                self.passed.append(ev)
                return
            self.skip = None
            for k, w, _, _ in self.passed:
                if k == "part" and w[2] == "end_turn" and w[1]:
                    self.gone.add(w[0])
            self.passed = []
        if kind == "prompt":
            v["msgs"], self.pending = self.pending, {}
            v["asst"], v["cut"] = bool(v["msgs"]) or self.flags["asst"], self.flags["cut"]
            self.flags = {"asst": False, "cut": False}
            self.x.append(v)
            if not replay:
                self.skip = parent
            return
        if kind == "line":
            return
        if kind in ("cut", "asst"):
            self.flags[kind] = True
            return
        mid, texts, stop, at = v
        m = self.pending.get(mid)
        if m is None:
            m = _new_msg()
            self.pending = {mid: m, **self.pending}
        m["texts"] = texts + m["texts"]
        m["stop"] = m["stop"] or stop  # read back: the newest line's word stands
        m["at"] = m["at"] or at

    def refresh(self, end):
        """Reads on from where the last read stopped up to end (Transcript.pos, always after a whole line): a prompt
        starts a new newest exchange, a message joins the newest. A file read again from its start (end below what
        was read) starts afresh. True when anything changed."""
        if self.top is None or end == self.top:
            return False
        if end < self.top:
            self.reset()
            return True
        with open(self.path, "rb") as f:
            f.seek(self.top)
            data = f.read(end - self.top)
        evs = self.events(data, self.top)
        self.top = end
        for kind, v, uid, parent in evs:
            if kind == "prompt":
                back = self.where.get(parent) if parent else None
                if parent and back is None:  # went back before anything read: read back again, the branch passed over
                    for e in self.x:
                        self.gone.update(replies_ids(e["msgs"]))
                    self.reset()
                    return True
                while self.x and back is not None and self.x[0]["off"] > back:  # a rewind: the exchanges it left go
                    self.gone.update(replies_ids(self.x.pop(0)["msgs"]))
                v["msgs"], v["asst"], v["cut"] = {}, False, False
                self.x.insert(0, v)
                continue
            if kind == "line":
                continue
            if kind in ("cut", "asst") or kind == "part":
                (self.x[0] if self.x else self.flags)["cut" if kind == "cut" else "asst"] = True
                if kind != "part":
                    continue
            mid, texts, stop, at = v
            m = (self.x[0]["msgs"] if self.x else self.pending).setdefault(mid, _new_msg())
            m["texts"] += texts
            m["stop"] = stop or m["stop"]
            m["at"] = at or m["at"]
        return bool(evs)

    def replies(self, i, keep=()):
        """The replies of the exchange at i (0: the newest); keep: as Transcript.replies()'s."""
        return replies_of(self.x[i]["msgs"], keep) if 0 <= i < len(self.x) else []

    def find(self, xid):
        """The index of the exchange xid, or None."""
        return next((i for i, e in enumerate(self.x) if e["id"] == xid), None)


# ---------- drafts ----------
def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def locked(f):
    """A store's method, run under its lock."""
    def run(self, *a, **k):
        with self.lock:
            return f(self, *a, **k)
    run.__doc__ = f.__doc__
    return run


class Drafts:
    """The answers typed under a session's paragraphs, kept in DRAFTS across closes, restarts and sends: {session id:
    {paragraph key: {"text", "passage", "at"[, "sent"]}}}. "sent": what the answer holds now has gone to the session
    (mark_sent(), or settle() from the session's own prompts); a changed answer is written afresh without it. A key is
    "<message id>#<block>". An answer not sent is never dropped by the panel (asked 2026-12-27: "unsent answers must
    NEVER be lost"): only the user empties it (put() with nothing) or deletes it (Saved Answers' trash); a sent one lives
    as long as the reply it answers can be shown (stale()). The file is written whole and swapped in, merged with what
    another writer put there meanwhile, and the copy it replaces is kept (BACKUPS); a file that cannot be read is set
    aside and the newest good backup read instead (load_store())."""

    def __init__(self, path=DRAFTS):
        self.path = path
        # pywebview runs every page call on a thread of its own, beside the panel's loop (expire, get): one at a time
        self.lock = threading.RLock()
        self.data = {sid: {k: a for k, a in (d or {}).items() if isinstance(a, dict) and (a.get("text") or a.get("files"))}
                     for sid, d in load_store(path).items() if isinstance(d, dict)}
        self.gone = set()     # (sid, key) this process dropped: a merge with the file never brings them back
        self.dirty = False    # a save failed: the next call that can writes again (flush())
        self.backed = 0.0     # when this process last kept the file as a backup (0: not yet)

    @locked
    def get(self, sid):
        return dict(self.data.get(sid) or {})

    @locked
    def put(self, sid, key, passage, text, files=None, now=None):
        """One answer typed, changed or emptied (no text and no file: gone). files: the paths of the pictures and
        files in its box (files_of()), kept as "files" only when there are any. True when the store changed."""
        d = self.data.setdefault(sid, {})
        text, files = (text or "").strip(), files_of(files)
        old = d.get(key)
        if not text and not files:
            if not old:
                if not d:
                    del self.data[sid]
                return False
            del d[key]
            self.gone.add((sid, key))
        elif old and old["text"] == text and old["passage"] == passage and old.get("files", []) == files:
            self.flush()
            return False
        else:
            d[key] = {"text": text, "passage": passage, "at": now or time.time()}
            self.gone.discard((sid, key))
            if files:
                d[key]["files"] = files
        if not d:
            del self.data[sid]
        self.save()
        return True

    @locked
    def mark_sent(self, sid, answers):
        """A paste went through: each answer in it (the page's [{key, text, files}]) is marked "sent" while the store
        still holds what was pasted; one changed meanwhile stays unsent."""
        d, hit = self.data.get(sid) or {}, False
        for a in answers or []:
            old = d.get(str(a.get("key")))
            if old and not old.get("sent") and held(old) == held(a):
                old["sent"] = hit = True
        if hit:
            self.save()
        return hit

    @locked
    def settle(self, sid, exchanges):
        """Marks "sent" the answers a later prompt of the session is proven to have carried (sent_in()): a paste made
        by hand after Copy, or a send of a run before the mark was kept. exchanges: [(prompt's time, prompt's whole
        text, [its reply ids])], newest first. Only a prompt typed after the answer and after its reply counts; an
        answer with no proof stays as it is."""
        d, hit, said = self.data.get(sid) or {}, False, {}
        for i, (_, _, ids) in enumerate(exchanges):
            for key, a in d.items():
                if a.get("sent") or reply_of(key) not in ids:
                    continue
                for j in range(i):
                    at, prompt, _ = exchanges[j]
                    if at and at >= (a.get("at") or 0):
                        if j not in said:
                            said[j] = sent_answers(prompt)
                        if sent_in(key, a, said[j]):
                            a["sent"] = hit = True
                            break
        if hit:
            self.save()
        return hit

    @locked
    def clear(self, sid, keys=None):
        """The session's answers go (only those keys, when given): expire()'s and Saved Answers' trash. Sending keeps
        them (2026-11-25)."""
        d = self.data.get(sid)
        if not d:
            return False
        for k in list(d) if keys is None else keys:
            if d.pop(k, None) is not None:
                self.gone.add((sid, k))
        if not d:
            del self.data[sid]
        self.save()
        return True

    @locked
    def expire(self, sid, prompt_at, shown=(), gone=None):
        """Every pass (prompt_at: the session's last typed prompt) and on an unpin (gone: that reply): stale()'s
        answers go, sent ones only. shown: the replies the window can still show (shown_ids())."""
        d = self.data.get(sid)
        old = stale(d, prompt_at, shown, gone) if d else []
        return self.clear(sid, old) if old else False

    @locked
    def flush(self):
        """A save that failed is tried again (every pass and with the page's next call)."""
        if self.dirty:
            self.save()

    @locked
    def save(self):
        """The store written whole: under the file's lock, merged first with what another writer (a second panel, the
        one an update is replacing) put there that this one does not hold and did not drop, the copy replaced kept as a
        backup (keep_backup()), then the new text swapped in (write_atomic()). A failure leaves the old file as it was
        and marks the store dirty, so the next call writes again."""
        try:
            with file_lock(self.path):
                disk = read_store(self.path)
                if disk is not None:
                    merge_into(self.data, disk, self.gone)
                keep_backup(self.path, disk, self.data, self)
                write_atomic(self.path, self.data)
            self.dirty = False
        except Exception:
            self.dirty = True
            raise


BACKUPS = 3             # reply-drafts.json.bak1 (newest) .. .bak3: the copies a save replaced
BACKUP_EVERY = 15 * 60  # seconds between two backups of one process; a smaller store or the first save always keeps one


def count_answers(store):
    return sum(len(d) for d in (store or {}).values() if isinstance(d, dict))


def read_store(path):
    """The drafts file as a dict; {} when there is none; None when it is there but cannot be read (cut short,
    garbled, not an object): never taken for an empty store."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def backup_paths(path):
    return ["%s.bak%d" % (path, i) for i in range(1, BACKUPS + 1)]


def load_store(path):
    """The drafts at start: the file; when it cannot be read (cut short, garbled) or is missing while backups exist,
    the newest backup that can be read (a bad file is first set aside as <path>.bad-<time>, so nothing written later
    replaces it); none readable: {}."""
    d = read_store(path)
    if d is not None and (os.path.exists(path) or not any(os.path.exists(b) for b in backup_paths(path))):
        return d
    if d is None:
        try:
            os.replace(path, "%s.bad-%s" % (path, time.strftime("%Y%m%d-%H%M%S")))
        except OSError:
            pass
    for b in backup_paths(path):
        got = read_store(b)
        if got:
            return got
    return {}


def merge_into(data, disk, gone):
    """What another writer saved that this store lacks joins it: an answer this store does not hold and did not drop
    (gone), or one the file holds newer (its "at" later). data changes in place."""
    for sid, d in disk.items():
        if not isinstance(d, dict):
            continue
        for k, a in d.items():
            if not isinstance(a, dict) or not (a.get("text") or a.get("files")) or (sid, k) in gone:
                continue
            mine = (data.get(sid) or {}).get(k)
            if mine is None or (a.get("at") or 0) > (mine.get("at") or 0):
                data.setdefault(sid, {})[k] = a


def keep_backup(path, disk, data, store, now=None):
    """The file about to be replaced is kept as .bak1 (the older ones move down, the oldest goes) on this process's
    first save, every BACKUP_EVERY, and always when the new store holds fewer answers than the file (a save that would
    shrink it never goes without the old copy). An unreadable or missing file is never kept."""
    now = now or time.time()
    if not disk:
        return
    if store.backed and now - store.backed < BACKUP_EVERY and count_answers(data) >= count_answers(disk):
        return
    bs = backup_paths(path)
    for i in range(len(bs) - 1, 0, -1):
        if os.path.exists(bs[i - 1]):
            retry(lambda: os.replace(bs[i - 1], bs[i]))
    tmp = "%s.%d.%d.tmp" % (bs[0], os.getpid(), threading.get_ident())
    with open(path, "rb") as src, open(tmp, "wb") as dst:
        dst.write(src.read())
        dst.flush()
        os.fsync(dst.fileno())
    retry(lambda: os.replace(tmp, bs[0]))
    store.backed = now


def retry(fn, tries=40, wait=0.005):
    """fn (an os.replace) tried again while Windows refuses it because another process has the file open (a reader,
    a virus scanner): as the update record's save_json() does."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)


def write_atomic(path, data):
    """data written to a temp file of its own (per process and thread), flushed to the disk, then swapped in: a reader
    or a power cut sees the old file or the new one, never half of one. The temp file goes when the swap fails."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        retry(lambda: os.replace(tmp, path))
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


class file_lock:
    """A lock on <path>.lock between processes (msvcrt, one byte), waited for up to LOCK_WAIT seconds; past that the
    save goes on without it (a writer that died holding it frees it with its process anyway)."""
    LOCK_WAIT = 2.0

    def __init__(self, path):
        self.path, self.fd, self.held = path + ".lock", None, False

    def __enter__(self):
        try:
            import msvcrt
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
            end = time.time() + self.LOCK_WAIT
            while True:
                try:
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                    self.held = True
                    break
                except OSError:
                    if time.time() > end:
                        break
                    time.sleep(0.01)
        except (ImportError, OSError):
            pass
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            if self.held:
                try:
                    import msvcrt
                    os.lseek(self.fd, 0, 0)
                    msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
                except (ImportError, OSError):
                    pass
            os.close(self.fd)
        return False


def files_of(files):
    """The paths an answer holds, as the page hands them: strings, in order, each once, at most FILES_MAX."""
    out = []
    for f in files if isinstance(files, (list, tuple)) else []:
        p = str((f.get("path") if isinstance(f, dict) else f) or "").strip()
        if p and p not in out:
            out.append(p)
    return out[:FILES_MAX]


def held(a):
    """What an answer holds, in one form: its text with every picture and file standing in it."""
    return with_legacy(str(a.get("text") or ""), a.get("files")).strip()


def squeeze(s):
    """An answer or a piece of a prompt as the two compare: pictures' and files' numbers left out (they count through
    the whole paste) and every blank, since Claude Code drops blank lines from a paste holding a picture."""
    return re.sub(r"\s+", "", re.sub(r"\[(Image|File) \d+(?=[\]:])", r"[\1", s))


def sent_answers(prompt):
    """The answers inside a prompt that is a send or a Copy pasted: each from its "My answer" line down to the next
    quoted line, answer, reply heading or the paste's end (prompt_text()'s marks), squeezed."""
    out, cur = [], None
    for line in re.split("\n|(\ue004|\ue005)", prompt or ""):
        if line is None:
            continue
        stop = line in ("\ue004", "\ue005") or line.startswith(">") or re.match(r'Your reply\b.*, quoted with "> ":$', line)
        if cur is not None and (stop or line.startswith("My answer")):
            out.append(squeeze("\n".join(cur)))
            cur = None
        if line.startswith("My answer") and not stop:
            cur = [line]
        elif cur is not None:
            cur.append(line)
    if cur is not None:
        out.append(squeeze("\n".join(cur)))
    return out


def sent_in(key, a, said):
    """Whether said (sent_answers()) holds the answer a of key exactly as a send writes it: its lead and its words."""
    span = span_of(str(key).rpartition("#")[2])
    body = squeeze(mine(with_files(str(a.get("text") or ""), a.get("files"), numbers())))
    if not body:
        return False
    if span == WHOLE:
        return any(re.fullmatch(r"Myanswerto(your(?:(?!,asawhole:).)*),asawhole:" + re.escape(body), s) for s in said)
    passage = str(a.get("passage") or "")
    name = row_lead(passage, span) if span in (ROW, ROWS) else lead(passage, span)
    return squeeze(name) + body in said


def file_kind(path):
    """"image" for a picture Claude Code attaches when its path is pasted on a line of its own, else "file"."""
    return "image" if str(path).lower().endswith(IMAGE_EXT) else "file"


def tokens(text):
    """The paths of the pictures and files standing in an answer's text, in reading order (repeats kept)."""
    return [m.group(1) for m in TOKEN.finditer(text or "")]


def with_legacy(text, files):
    """An answer's text with every path of files (a draft written before 2026-11-27 kept them in a list beside its
    text) that does not stand in it put at its end, in their order."""
    t, have = text or "", set(tokens(text))
    extra = ["\ue000%s\ue001" % p for p in files_of(files) if p not in have]
    if not extra:
        return t
    return (t.rstrip() + " " if t.strip() else "") + " ".join(extra)


def numbers():
    """The numbering of what one paste or copy sends: pictures and files counted apart, in reading order."""
    return {"image": [], "file": []}


def number_of(path, num):
    """The path's number in num (its kind's list, which this extends; the same path keeps its number)."""
    seen = num[file_kind(path)]
    if path not in seen:
        seen.append(path)
    return seen.index(path) + 1


def with_files(text, files, num):
    """An answer's text as it goes out: each picture or file where it stands, as its number ("[Image 1]", "[File 1]";
    num numbers them through everything sent at once), then one line per picture and file naming its path, in
    reading order ("[Image 1: <path>]"). Such a line holds text besides the path, so Claude Code keeps it as text
    (2.1.332, measured). files: an older draft's list, put at the end of its text (with_legacy())."""
    t = with_legacy(text, files).strip()
    names = []

    def put(m):
        p = m.group(1)
        label = "%s %d" % ("Image" if file_kind(p) == "image" else "File", number_of(p, num))
        if label not in [n[0] for n in names]:
            names.append((label, p))
        return "[%s]" % label
    body = TOKEN.sub(put, t)
    return "\n".join(([body] if body.strip() else []) + ["[%s: %s]" % n for n in names])


def image_tail(text, num):
    """The end of a copy or a send holding pictures: each picture's path alone on a line, in their numbers' order
    (quoted when it holds a space, as Windows Terminal drops one). Pasted into Claude Code, such a line is taken out of
    the text and the picture attached as an image ([Image #N], shown before the text; 2.1.337, measured 2026-12-06:
    Claude sees both pictures without a tool and names the word before each right), the "[Image N: <path>]" line
    saying where it belongs; Claude Code then drops the paste's blank lines too. num: numbers() as with_files() filled
    it (or a plain list of the pictures' paths)."""
    images = num["image"] if isinstance(num, dict) else num
    if not text or not images:
        return text
    return text + "\n\n" + "\n".join(quote_path(p) for p in images)


def quote_path(p):
    """A path as a paste of it alone must read: quoted when it holds a space."""
    return '"%s"' % p if " " in p else p


def save_picture(im, folder=None, now=None):
    """A picture from the clipboard (a PIL image) saved as a PNG in FILES; its path."""
    folder = folder or FILES
    os.makedirs(folder, exist_ok=True)
    t = now or time.time()
    base = os.path.join(folder, "answer-%s-%03d" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(t)), int(t * 1000) % 1000))
    path, n = base + ".png", 2
    while os.path.exists(path):
        path, n = "%s-%d.png" % (base, n), n + 1
    if im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
        im = im.convert("RGBA")
    im.save(path, "PNG", compress_level=1)
    return path


def clip_files(mode="any", grab=None, folder=None):
    """What a paste into an answer box takes from the clipboard when it holds no text: {"files": [paths]} or
    {"note": why not}. Files copied in File Explorer (CF_HDROP) go as their own paths, as Windows Terminal pastes
    them; a picture (a screenshot, an image copied in a browser) is saved in FILES as a PNG and goes as that file's
    path. mode "image" (Alt+V, Claude Code's own image paste key on Windows) takes only a picture. grab stands in for
    PIL.ImageGrab.grabclipboard in tests."""
    if grab is None:
        from PIL import ImageGrab
        grab = ImageGrab.grabclipboard
    try:
        got = grab()
    except Exception:
        got = None
    if isinstance(got, list):
        paths = [p for p in got if isinstance(p, str) and os.path.exists(p)]
        if mode == "image":
            paths = [p for p in paths if file_kind(p) == "image"]
        if paths:
            return {"files": files_of(paths)}
        got = None
    if got is not None and hasattr(got, "save"):
        try:
            return {"files": [save_picture(got, folder)]}
        except (OSError, ValueError):
            return {"note": "Could not save the picture."}
    return {"note": "No picture on the clipboard." if mode == "image" else
            "Nothing to paste: no text, picture or file on the clipboard."}


def picture_from_data(url, folder=None):
    """A picture dropped from somewhere with no file on this PC (a browser's image): its data: URL saved as a PNG in
    FILES; {"files": [path]} or {"note"}."""
    import base64, io
    from PIL import Image
    try:
        head, _, data = str(url).partition(",")
        if not head.startswith("data:image/") or ";base64" not in head:
            return {"note": "Only pictures and files from this PC can go in an answer."}
        with Image.open(io.BytesIO(base64.b64decode(data))) as im:
            im.load()
            return {"files": [save_picture(im, folder)]}
    except Exception:
        return {"note": "Could not read that picture."}


def sweep_files(data, folder=None, now=None, keep=FILE_KEEP):
    """The pictures saved in FILES that no answer holds any more go keep seconds after an answer last held them (each
    sweep renews the time of those held), so a picture taken out of a box is there for undo and for the session that
    may still read a path it was sent. data: the drafts' store ({sid: {key: answer}}). Answers how many went."""
    folder, now = folder or FILES, now or time.time()
    held = {os.path.normcase(os.path.abspath(p)) for d in (data or {}).values() for a in (d or {}).values()
            if isinstance(a, dict) for p in list(a.get("files") or []) + tokens(a.get("text"))}
    gone = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for n in names:
        p = os.path.join(folder, n)
        try:
            if os.path.normcase(os.path.abspath(p)) in held:
                os.utime(p, (now, now))  # held now: once taken out (undo can bring its chip back) it is kept keep more
                continue
            if not os.path.isfile(p) or now - os.path.getmtime(p) < keep:
                continue
            os.remove(p)
            gone += 1
        except OSError:
            pass
    return gone


def reply_of(key):
    """The reply an answer's key names: "<message id>#<block>" or "<message id>#<a>-<b>" (an area)."""
    return key.rpartition("#")[0] or key


def shown_ids(replies, pins):
    """The replies the window can show for a session: those since its last prompt (Latest) and its pinned ones; a
    pinned area is named by its own id ("<message id>#<a>-<b>"), so only what stands inside it is shown with it."""
    return {r["id"] for r in replies or []} | {p["id"] for p in pins or []}


AREA_ID = re.compile(r"^(.*)#(\d+)(?:-(\d+))?$")


ROWS_ID = re.compile(r"^(.*)#(\d+)\.(\d+)(?:-(\d+))?$")


def area_of(pid):
    """A pinned part's id: an area of blocks ("<message id>#<a>-<b>"), or one block pinned from its own answer box
    ("<message id>#<n>", asked 2026-12-06), as (message id, a, b); rows of a table framed as a whole ("<message
    id>#<table>.<a>-<b>"), or one row pinned from its box ("<message id>#<table>.<row>"), as (message id, table, a, b);
    None for a reply's own id."""
    m = AREA_ID.match(str(pid or ""))
    if m:
        return (m.group(1), int(m.group(2)), int(m.group(3) or m.group(2)))
    m = ROWS_ID.match(str(pid or ""))
    return (m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4) or m.group(3))) if m else None


def inside(key, area):
    """An answer's key stands inside a pinned part (area_of()): in an area of blocks, a block's own answer or an area
    within its blocks; in framed rows, a row's own answer or rows framed within them (the table's own answer is not:
    it answers the whole table). The whole reply's answer never does."""
    rid, _, block = str(key).rpartition("#")
    if not area or rid != area[0]:
        return False
    if len(area) == 4:
        m = re.match(r"^(\d+)\.(\d+)(?:-(\d+))?$", block)
        return bool(m) and int(m.group(1)) == area[1] and area[2] <= int(m.group(2)) and int(m.group(3) or m.group(2)) <= area[3]
    m = re.match(r"^(\d+)(?:-(\d+)|\.\d+(?:-\d+)?)?$", block)  # a table row ("3.2", "3.2-4") stands where its table does
    if not m:
        return False
    a = int(m.group(1))
    return area[1] <= a and int(m.group(2) or a) <= area[2]


def stale(answers, prompt_at, shown, gone=None):
    """The keys of the sent answers that go; an answer not sent never does (asked 2026-12-27). A sent answer lives as
    long as the text it answers can be shown: one on a reply in shown (pinned, or under Latest), or inside a pinned
    area in shown, always stays, across prompts, restarts and sends. One not shown goes once a prompt newer than the answer was typed (prompt_at), or at once when what held it
    is gone (a reply or an area just unpinned, and not shown otherwise). No prompt known: only gone's go."""
    areas = [a for a in map(area_of, shown) if a]
    gone_area = area_of(gone)
    out = []
    for k, a in (answers or {}).items():
        rid = reply_of(k)
        if not a.get("sent") or rid in shown or any(inside(k, x) for x in areas):
            continue  # an answer not sent never goes here (asked 2026-12-27): only the user empties or deletes it
        if (inside(k, gone_area) if gone_area else rid == gone) or (prompt_at and (a.get("at") or 0) < prompt_at):
            out.append(k)
    return out


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())  # two threads never share one
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


# ---------- pinned replies ----------
class Pins:
    """The replies pinned per session, kept in PINS across restarts and after the session closes: {session id:
    [{"id", "at", "text", "pinned"}]}, in their chips' order (a new pin last; a drag reorders them: reorder()). A pin holds the reply's own text, so it stays
    whatever the transcript does afterwards (newer prompts, compaction). A pinned area (asked 2026-12-04: part of a
    reply, framed by a drag) is a pin like any: its id is the area's key ("<message id>#<a>-<b>"), text the whole
    reply's, and "area" the area's own markdown (its chip's words). At most PIN_MAX per session, areas counted: a pin
    past it is refused ("full") until one goes; swap() unpins the oldest (by "pinned", wherever its chip stands) and
    pins the new one in one step. A pin the
    user named (a double click on its chip, asked 2026-12-06) also holds "name", kept with it as the pin is. The page's
    API thread changes it while the poll loop reads it: a lock."""

    def __init__(self, path=None):
        self.path = path or PINS
        self.lock = threading.Lock()
        self.data = {}
        for sid, lst in load_json(self.path).items():
            keep = []
            for p in lst or []:
                if isinstance(p, dict) and p.get("id") and p.get("text"):
                    q = {"id": str(p["id"]), "at": p.get("at"), "text": str(p["text"]), "pinned": p.get("pinned") or 0}
                    if area_of(q["id"]):
                        q["area"] = str(p.get("area") or "")
                    name = pin_name(p.get("name"))
                    if name:
                        q["name"] = name
                    keep.append(q)
            if keep:
                self.data[str(sid)] = keep[-PIN_MAX:]

    def get(self, sid):
        with self.lock:
            return [dict(p) for p in self.data.get(sid) or []]

    def oldest(self, sid):
        """The id of the pin made first, wherever its chip stands; None with no pin."""
        with self.lock:
            p = min(self.data.get(sid) or [], key=lambda p: p["pinned"], default=None)
        return p and p["id"]

    def reorder(self, sid, ids):
        """The pins in the order a drag left their chips (ids); one it does not name stays last, as a new pin is."""
        with self.lock:
            lst = self.data.get(sid) or []
            rank = {i: n for n, i in enumerate(ids)}
            new = sorted(lst, key=lambda p: rank.get(p["id"], len(rank)))
            if new != lst:
                self.data[sid] = new
                self.save()

    def add(self, sid, rid, at, text, now=None, area=None):
        """"added", "already" (that reply or area is pinned), "full" (PIN_MAX pinned: nothing changed) or "empty"
        (no text). area: a pinned area's own markdown (rid is then the area's key)."""
        if not (text or "").strip():
            return "empty"
        with self.lock:
            lst = self.data.setdefault(sid, [])
            if any(p["id"] == rid for p in lst):
                return "already"
            if len(lst) >= PIN_MAX:
                return "full"
            p = {"id": rid, "at": at, "text": text, "pinned": time.time() if now is None else now}
            if area_of(rid):
                p["area"] = area or ""
            lst.append(p)
            self.save()
        return "added"

    def swap(self, sid, rid, at, text, now=None, area=None):
        """The oldest pin goes and this reply is pinned in its place (the answer to "full")."""
        with self.lock:
            lst = self.data.get(sid) or []
            if lst and len(lst) >= PIN_MAX and not any(p["id"] == rid for p in lst):
                lst.remove(min(lst, key=lambda p: p["pinned"]))
        return self.add(sid, rid, at, text, now, area)

    def move(self, sid, old, new, area):
        """A pinned area grown by a drag (two areas never overlap, so a new one takes it in): the pin follows the
        grown area, in its place in the pin order; when that area is pinned already, the old pin just goes."""
        with self.lock:
            lst = self.data.get(sid) or []
            i = next((i for i, p in enumerate(lst) if p["id"] == old), None)
            if i is None or old == new:
                return False
            if any(p["id"] == new for p in lst):
                lst.pop(i)
            else:
                lst[i] = dict(lst[i], id=new, area=area or "")
            self.save()
        return True

    def rename(self, sid, rid, name):
        """The pin's own name (pin_name()); an empty one removes it, so its chip shows its time again. True when the
        pin is there (whether or not the name changed)."""
        name = pin_name(name)
        with self.lock:
            p = next((p for p in self.data.get(sid) or [] if p["id"] == rid), None)
            if p is None:
                return False
            if (p.get("name") or "") != name:
                if name:
                    p["name"] = name
                else:
                    p.pop("name", None)
                self.save()
        return True

    def remove(self, sid, rid):
        with self.lock:
            lst = self.data.get(sid) or []
            keep = [p for p in lst if p["id"] != rid]
            if len(keep) == len(lst):
                return False
            if keep:
                self.data[sid] = keep
            else:
                self.data.pop(sid, None)
            self.save()
        return True

    def save(self):
        save_json(self.path, self.data)


def pin_name(name):
    """A pin's name as kept: text only, whitespace runs as one space, at most PIN_NAME_MAX characters; "" for none."""
    return " ".join(str(name).split())[:PIN_NAME_MAX].rstrip() if isinstance(name, str) else ""


def pin_label(text, words=5, cap=32):
    """A pin's chip: the first words of the reply's first line with text, markdown's marks left out."""
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(#{1,6}\s+|>\s?|[-*+]\s+|\d{1,3}[.)]\s+|\|)", "", line)
        line = " ".join(re.sub(r"[`*_~|]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", line).split())
        if line:
            cut = " ".join(line.split(" ")[:words])
            if len(cut) > cap:
                cut = cut[:cap].rstrip()
            return cut + ("…" if cut != line else "")
    return "Reply"


def area_label(passage, pid=None):
    """A pinned area's chip: the area's first line, named as ANSWER names a block (lead()): the first non-blank line
    (a code block's first line of code), cut at NAME_CUT with "…", its double quotes single; markdown's marks left
    out, as a chip shows text, not its source. Framed rows (the table's header and separator lines, then the rows, as
    their copy builds them; pid, when given, a rows id) are named by their first and last row's first cell
    (ROWS_LABEL), one row by its first cell (ROW_LABEL); a block or area that is or starts with a table, by its words."""
    lines = [l.strip() for l in (passage or "").split("\n") if l.strip()]
    first = lines[0] if lines else ""
    if (pid is None or ROWS_ID.match(str(pid))) and len(lines) >= 3 and "|" in first and TABLE_SEP.match(lines[1]):
        if len(lines) == 3:
            return ROW_LABEL % (first_cell(lines[2]) or "…")
        return ROWS_LABEL % (first_cell(lines[2]) or "…", first_cell(lines[-1]) or "…")
    fence = FENCE.match(first)
    if fence and len(lines) > 1 and not lines[1].startswith(fence.group(1)):
        first = lines[1]
    first = re.sub(r"^\s*(#{1,6}\s+|>\s?|[-*+]\s+|\|)", "", first)
    first = " ".join(re.sub(r"[`*_~|]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", first).split())
    if not first:
        return "Part of a reply"
    if len(first) > NAME_CUT:
        first = first[:NAME_CUT].rstrip() + "…"
    return first.replace('"', "'")


# ---------- the text sent, the text copied ----------
def when_of(at, now=None):
    """A reply's time as its heading names it: "17:42" today, "22 Nov 17:42" another day; "" when unknown."""
    if not at:
        return ""
    lt, now = time.localtime(at), time.localtime(now if now is not None else time.time())
    return time.strftime("%H:%M" if lt[:3] == now[:3] else "%d %b %H:%M", lt)


def mine(text):
    """An answer as it goes inside the reply: its lines as typed (trailing spaces and blank lines at either end
    left out). A ":N" in it goes in backticks and a line starting with ">" gets a backslash, so quote-reply.py
    never takes it for a marker and nobody takes it for a quoted line of the reply."""
    lines = [l.rstrip() for l in (text or "").replace("\r\n", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines:
        lines[0] = lines[0].lstrip()  # it follows its lead ("My answer to "…": ")
    lines =["\\" + l if l.lstrip().startswith(">") else l for l in lines]
    return MARKER.sub(lambda m: "`%s`" % m.group(0), "\n".join(lines))


def place(lines, line, passage):
    """Where an answer goes: after line (the index of its block's last line, as the page's blocks() counted it)
    when that line is the passage's last; else after the first line that is; None when no line is."""
    want = [l for l in (passage or "").split("\n") if l.strip()]
    if not want:
        return None
    key = lambda l: l.strip().lstrip(">").strip()
    if isinstance(line, int) and 0 <= line < len(lines) and key(lines[line]) == key(want[-1]):
        return line
    return next((k for k, l in enumerate(lines) if l.strip() and key(l) == key(want[-1])), None)


def area_size(block):
    """The number of blocks an area answer covers, from the block part of its key ("3-6": 4); 0 for a paragraph's
    own answer ("3") or a reply sent whole ("")."""
    m = re.fullmatch(r"(\d+)-(\d+)", block or "")
    return int(m.group(2)) - int(m.group(1)) + 1 if m and int(m.group(2)) >= int(m.group(1)) else 0


def span_of(block):
    """What an answer's key says it answers, from its block part: WHOLE for the whole reply ("whole"), ROW for a table
    row ("3.2"), ROWS for rows of a table answered as a whole ("3.2-4"), else area_size()'s number of blocks (0 for a
    block's own answer or a reply sent whole)."""
    if block == WHOLE:
        return WHOLE
    m = ROW_KEY.fullmatch(block or "")
    return (ROWS if m.group(1) else ROW) if m else area_size(block)


def cells(row):
    """A table row's cells as the page's cells() splits them: the outer pipes dropped, split at every "|" not
    escaped as "\\|"."""
    r = (row or "").strip()
    if r.startswith("|"):
        r = r[1:]
    if r.endswith("|") and not r.endswith("\\|"):
        r = r[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", r)]


def first_cell(row):
    """What names a row: its first cell with text, markdown's marks dropped (as a chip shows text), cut at NAME_CUT with
    "…", double quotes single, a ":N" in backticks; "" when no cell has text."""
    for c in cells(row):
        c = " ".join(re.sub(r"[`*_~]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", c).split())
        if c:
            if len(c) > NAME_CUT:
                c = c[:NAME_CUT].rstrip() + "…"
            return MARKER.sub(lambda m: "`%s`" % m.group(0), c.replace('"', "'"))
    return ""


def row_lead(passage, span):
    """What leads a row's answer (ROW_LEAD) or the answer of rows answered as a whole (ROWS_LEAD); passage: the rows'
    own lines."""
    rows = [l for l in (passage or "").split("\n") if l.strip()]
    if not rows or not first_cell(rows[0]):
        return ANSWER_BARE
    if span == ROWS and len(rows) >= 2:
        return ROWS_LEAD % (len(rows), first_cell(rows[0]), first_cell(rows[-1]) or "…")
    return ROW_LEAD % first_cell(rows[0])


def table_end(lines, k):
    """The table's last line from one of its rows at k: every following non-blank line holding a "|" (as the page's
    blocks() reads a table)."""
    while k + 1 < len(lines) and lines[k + 1].strip() and "|" in lines[k + 1]:
        k += 1
    return k


def lead(passage, n):
    """What leads an answer, naming the first non-blank line of what it answers, so Claude reads which block it
    belongs to: ANSWER for a block's own answer (and a one-block area), AREA with their number for an area of several
    blocks; ANSWER_BARE when the passage has no text. The line is cut at NAME_CUT with "…", its double quotes become
    single ones, and a ":N" in it goes in backticks, so quote-reply.py never takes it for a marker. A passage that
    starts with a code fence is named by its first line of code (the fence itself when the code is empty)."""
    lines = [l.strip() for l in (passage or "").split("\n") if l.strip()]
    first = lines[0] if lines else ""
    fence = FENCE.match(first)
    if fence and len(lines) > 1 and not lines[1].startswith(fence.group(1)):
        first = lines[1]
    if not first:
        return ANSWER_BARE
    if len(first) > NAME_CUT:
        first = first[:NAME_CUT].rstrip() + "…"
    first = MARKER.sub(lambda m: "`%s`" % m.group(0), first.replace('"', "'"))
    return AREA % (n, first) if n >= 2 else ANSWER % first


def quote(lines):
    return ["> " + l if l.strip() else ">" for l in lines]


def answer_block(text, when, answers, head=True):
    """One reply with the user's answers inside it, as Send to Session pastes it: a heading line, then the reply's
    lines exactly as stored, each quoted with "> ", and each answer unquoted right after the line that ends the block
    it answers, led by lead() (ANSWER: My answer to "<the block's first line>":) and parted from the quoted lines by
    a blank line (the quoted blank lines that stood there are left out). answers: [(line, passage, answer[, n])], n the blocks of an area answered as a whole
    (area_size()): its passage is the area's markdown, line its last line, and its answer is led by AREA, so Claude
    reads it as one answer to every block from the area's first line down to it; a block's own answer at that same
    line comes first. An answer whose block is not found in text (a reply no longer stored) goes at the end after its
    own passage, quoted. An answer whose n is WHOLE (the footer's box) answers the whole reply: it goes last of all,
    after the last quoted line and every answer placed there, led by WHOLE_LEAD ("My answer to your whole reply of
    HH:MM, as a whole:"); alone, it still comes under HEAD. "" when no answer has text. No answers at all (answers
    []): the reply alone, quoted under PLAIN ("" when it holds no text). head False leaves the heading line out
    (area_copy())."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    if not answers:
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        name = "Your reply of " + when if when else "Your reply"
        return "\n".join([PLAIN % name, ""] + quote(lines)) if lines else ""
    at, loose, whole = {}, [], []
    name = "your reply of " + when if when else "your reply"
    for line, passage, a, *n in answers:
        a = mine(a)
        if not a:
            continue
        if n and n[0] in (WHOLE, OLDER):
            whole.append(WHOLE_LEAD % name.replace("your reply", "your whole reply", 1) + " " + a)
            continue
        row = n and n[0] in (ROW, ROWS)
        a = (row_lead(passage, n[0]) if row else lead(passage, n[0] if n else 0)) + " " + a
        k = place(lines, line, passage)
        if row and k is not None:
            k = table_end(lines, k)  # after the table's last line: the quoted table stays whole
        if k is None:
            loose.append((passage, a))
        else:
            at.setdefault(k, []).append(a)
    if not at and not loose and not whole:
        return ""
    out = [HEAD % name, ""] if head else []
    gap = True  # after the heading or an answer: the reply's blank lines there are left out
    for k, l in enumerate(lines if text else []):
        if gap and not l.strip():
            continue
        gap = False
        out += quote([l])
        for a in at.get(k, []):
            out += ([] if out[-1] == "" else [""]) + [a, ""]  # two answers at one line: one blank line between
            gap = True
    for passage, a in loose:
        out += [""] + quote(passage.strip("\n").split("\n")) + ["", a, ""]
    while out and out[-1] in ("", ">"):
        out.pop()
    for a in whole:  # last of all
        out += ([""] if out else []) + [a]
    return "\n".join(out)


def area_copy(text, answers):
    """What the area's copy puts on the clipboard (the page's areaClip()): text, the markdown of the blocks in the frame
    (or of the one paragraph a drag opened), as it is while no answer in it has text; once one has, those lines quoted
    with "> " and every answer right after its block as answer_block() places them (the area's own after its last
    line, led by AREA, or by ANSWER for one block). No heading line: the quoted lines and the leads say what it is.
    answers: [(line in text's own lines, passage, answer, n)] as in answer_block()."""
    return (answer_block(text, "", answers, head=False) if answers else "") or (text or "")


def format_answered_replies(replies):
    """Send to Session's paste and Copy's text. replies: [(text, when, answers)], in the order shown (oldest first).
    Once any has an answer, those without one are left out (asked 2026-12-05); several answered: together(). Else
    answer_block() of each, a blank line between them (one reply answered; replies sent as they are, each under
    PLAIN)."""
    answered = [r for r in replies if any(mine(a[2]) for a in r[2])]
    if len(answered) >= 2:
        return together(answered)
    replies = answered or replies
    return "\n\n".join(b for b in (answer_block(*r) for r in replies) if b)


def together(replies):
    """Several answered replies as one: TOGETHER naming how many and each one's time, then each reply in order under
    its own PLAIN heading, quoted whole with its answers inside it as answer_block() places them; the newest reply's
    whole answer (the footer's box answers the newest; it is then the last here) last of all, led by WHOLE_LEAD naming
    the replies as TOGETHER does. An older reply's whole answer (OLDER) stays after its own quoted lines."""
    whens = [w for _, w, _ in replies]
    name = "your %d replies" % len(replies)
    if all(whens):
        name += " of %s and %s" % (", ".join(whens[:-1]), whens[-1])
    out, last = [TOGETHER % name], []
    for i, (text, when, answers) in enumerate(replies):
        if i == len(replies) - 1:
            last = [mine(a[2]) for a in answers if a[3:] == (WHOLE,) and mine(a[2])]
            answers = [a for a in answers if a[3:] != (WHOLE,)]
        body = answer_block(text, when, answers, head=False) if answers else ""
        if body:
            out += ["", PLAIN % ("Your reply of " + when if when else "Your reply"), "", body]
        else:  # nothing but the whole answer, which goes last: the reply quoted as it is
            plain = answer_block(text, when, [])
            out += ["", plain] if plain else []
    for a in last:
        out += ["", WHOLE_LEAD % name + " " + a]
    return "\n".join(out)


VERIFY_AFTER = 0.15  # seconds a copy is left before it is read back: another program putting its own over it shows by then


QUICK = (3, 0.02)  # tries and pause of the copy made as the window is left: done well under 0.1 s, or not copied


def open_clipboard(user32, tries=10, pause=0.05):
    for _ in range(tries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(pause)
    return False


def open_text(user32, kernel32):
    """The text of the clipboard, which is open; None when it holds none."""
    h = user32.GetClipboardData(13)
    p = h and kernel32.GlobalLock(h)
    if not p:
        return None
    try:
        return ctypes.wstring_at(p, kernel32.GlobalSize(h) // 2).split("\0")[0]
    finally:
        kernel32.GlobalUnlock(h)


def clipboard_text(user32, kernel32, pace=()):
    """(the clipboard's text or None, its sequence number) read with the clipboard open; None when it stays busy."""
    if not open_clipboard(user32, *pace):
        return None
    try:
        return open_text(user32, kernel32), user32.GetClipboardSequenceNumber()
    finally:
        user32.CloseClipboard()


def holds_picture(user32):
    """Whether the clipboard offers a picture (asked without opening it): CF_BITMAP, CF_DIB, CF_DIBV5 or PNG."""
    return any(user32.IsClipboardFormatAvailable(f) for f in (2, 8, 17, user32.RegisterClipboardFormatW("PNG")))


def set_clipboard_text(text, expect=None, user32=None, kernel32=None, quick=False, since=None, last=None, why=None):
    """The one writer of every text Copy (the Reply window's and the screenshot strip's). Text alone on the clipboard
    (emptied first, then CF_UNICODETEXT), then read back after VERIFY_AFTER: answers the clipboard's
    sequence number then (True when Windows gives none) only while it still holds that text; None when another
    program has put something else there meanwhile or a picture is still beside it (2026-12-06: "Copied" must mean the
    clipboard holds it, and nothing else a paste could take), False when another program keeps it busy or refuses. expect, the text this panel wrote there before: the clipboard is written
    only while it still holds that text and no picture (checked with the clipboard open, so nothing can come in
    between), else None and nothing changes (the area's copy following its answer never covers what the user copied
    since). since, a clipboard sequence number (a typed box's first write, the number at its first key): written only while
    the clipboard's number is still that one, else None; what was there before it stands. quick: QUICK tries and read back, for the copy made as the window is left. why, a list: gets
    the outcome's one word (wrote, busy, since, expect, last, readback) for the panel's reply-clip.log. user32 and
    kernel32 stand in for Windows' in tests."""
    why = why if isinstance(why, list) else []
    user32, kernel32 = user32 or ctypes.windll.user32, kernel32 or ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = user32.GetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardSequenceNumber.restype = ctypes.c_uint32
    data = text.encode("utf-16-le") + b"\0\0"
    pace = QUICK if quick else ()
    if not open_clipboard(user32, *pace):
        why.append("busy")
        return False
    try:
        if since is not None and user32.GetClipboardSequenceNumber() != since:
            why.append("since")
            return None
        if expect is not None and (open_text(user32, kernel32) != expect.split("\0")[0] or holds_picture(user32)):
            why.append("expect")
            return None
        # last ("" when it never wrote one): the panel's own last copy; anything else there is the person's and stays
        if last is not None and user32.CountClipboardFormats() and (
                open_text(user32, kernel32) != last.split("\0")[0] or holds_picture(user32)):
            why.append("last")
            return None
        if not user32.EmptyClipboard():  # never write beside what is there
            why.append("busy")
            return False
        h = kernel32.GlobalAlloc(0x0002, len(data))
        if not h:
            why.append("busy")
            return False
        ctypes.memmove(kernel32.GlobalLock(h), data, len(data))
        kernel32.GlobalUnlock(h)
        if not user32.SetClipboardData(13, h):
            kernel32.GlobalFree(h)
            why.append("busy")
            return False
    finally:
        user32.CloseClipboard()
    time.sleep(min(VERIFY_AFTER, QUICK[1]) if quick else VERIFY_AFTER)
    got = clipboard_text(user32, kernel32, pace)
    if got is None:
        why.append("busy")
        return False
    if got[0] != text.split("\0")[0] or holds_picture(user32):
        why.append("readback")
        return None
    why.append("wrote")
    return got[1] or True


# ---------- Dictation in an answer box (Space held) ----------
# The page records the microphone while Space is held in an answer box (agent-reply.html, MediaRecorder) and hands
# the recording here when Space comes up; it goes to a local speech-to-text server (Voice to Text) and its text comes
# back to be typed at the caret. Nothing is kept: the sound lives only in memory for the one request. The server's
# contract: POST <url>/api/dictate, body the audio of one utterance (WebM/Opus or WAV), query parameters `language`
# and `prompt` (words the recogniser should spell as given), answer {"text", "language", "ms"}; errors as JSON with
# an "error" (or "message"); GET <url>/api/health answers 200 while it runs. claude-plus.local.json (outside the repo):
# "dictation_url" (the server's address; no default), "dictation_server" (the server's start script, started hidden
# when it is not running), "dictation_app" (what the note's link opens when the server cannot be reached),
# "dictation_language" (sent as `language`; none by default, so the server decides) and "dictation_terms" (the word
# list sent as the prompt; none by default). With neither "dictation_url" nor "dictation_server" set (server_set()),
# dictation never calls a server: the hidden Claude Code does every take.
DICTATE_START_WAIT = 30   # seconds the server gets to answer its health check after it is started
DICTATE_WAIT = 120        # seconds one transcription may take
DICTATE_RECHECK = 30      # seconds a server found not running (and with no start script) is not asked again
DICTATE_NO_URL = "Voice to Text has no address: set \"dictation_url\" in claude-plus.local.json."
DICTATE_NOT_RUNNING = "Voice to Text is not running at {url}."
DICTATE_NOT_STARTED = "Voice to Text did not start."
DICTATE_OPEN = " Open Voice to Text to see why, then hold Space again."  # after either, when "dictation_app" is set
DICTATE_START = " Start it, then hold Space again."  # after DICTATE_NOT_RUNNING without it
DICTATE_FAILED = "Voice to Text could not turn this into text: {why}"
DICTATE_EMPTY = "Nothing was heard. Hold Space and speak again."
DICTATE_CONTEXT = 200      # characters of the words already in the box sent with a piece as the prompt
# What a note's link may open (open_settings): the two Windows Settings pages the page's microphone notes name, and
# APP_LINK, the "dictation_app" the user set (its words in the note: "Open Voice to Text").
APP_LINK = "app:voice-to-text"
SETTINGS_LINKS = ("ms-settings:privacy-microphone", "ms-settings:sound")


def dictation_settings(local):
    """(url, server, app, language, terms) from claude-plus.local.json through `local` (key -> value or None); url,
    server, app and language None when not set, terms [] when not set."""
    url = local("dictation_url")
    url = url.strip().rstrip("/") if isinstance(url, str) and url.strip().startswith(("http://", "https://")) else None
    server, app = local("dictation_server"), local("dictation_app")
    lang = local("dictation_language")
    terms = local("dictation_terms")
    terms = [str(t).strip() for t in terms if str(t).strip()] if isinstance(terms, list) else []
    return (url, server if isinstance(server, str) and server else None, app if isinstance(app, str) and app else None,
            lang.strip() if isinstance(lang, str) and lang.strip() else None, terms)


def server_set(local):
    """Whether claude-plus.local.json names a Voice to Text server ("dictation_url" or "dictation_server"): only
    then may a take go to it."""
    url, server, _, _, _ = dictation_settings(local)
    return bool(url or server)


def dictate_query(language, terms, context=""):
    """The query string of a dictation request: the language (when set), and as the prompt the term list joined by
    ", ", then `context` (the words this hold already put in the box, its last DICTATE_CONTEXT characters), so a piece
    sent while Space is still held reads on from them."""
    from urllib.parse import urlencode
    q = {"language": language} if language else {}
    context = " ".join(str(context or "").split())[-DICTATE_CONTEXT:]
    prompt = ", ".join(terms) if terms else ""
    if context:
        prompt = (prompt + ". " if prompt else "") + context
    if prompt:
        q["prompt"] = prompt
    return urlencode(q)


def answer_text(body):
    """The text of the server's answer, or ValueError with the server's own reason."""
    v = json.loads(body.decode("utf-8"))
    if not isinstance(v, dict):
        raise ValueError("an answer that is not a JSON object")
    if v.get("error") or v.get("message"):
        raise ValueError(str(v.get("error") or v.get("message")))
    return str(v.get("text") or "").strip()


def start_hidden(path):
    """Starts a server script with no window, in its own folder, detached from the panel (it keeps running when the
    panel ends): a .py or .pyw with the pythonw.exe beside this Python, anything else as it is."""
    import subprocess, sys
    folder = os.path.dirname(os.path.abspath(path))
    if path.lower().endswith((".py", ".pyw")):
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        cmd = [exe if os.path.exists(exe) else sys.executable, path]
    else:
        cmd = [path]
    subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=0x00000008 | 0x00000200 | 0x08000000)  # DETACHED, NEW_PROCESS_GROUP, NO_WINDOW


class Dictation:
    """The reply window's way to the local speech-to-text server: is it up, start it when it is not, and one
    recording in, its text out. `local` reads a key of claude-plus.local.json. With no "dictation_url" it calls
    nothing and answers DICTATE_NO_URL."""

    def __init__(self, local, start=start_hidden):
        self.local, self.start = local, start
        self.lock = threading.Lock()
        self.started = -1e9  # monotonic time of the last start this panel made
        self.down_until = -1e9  # found not running, with no start script: not asked again before this

    def settings(self):
        return dictation_settings(self.local)

    @staticmethod
    def up(url, timeout=1.0):
        from urllib.request import urlopen
        try:
            with urlopen(url + "/api/health", timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    @staticmethod
    def note(text, app):
        """A note about the server; with "dictation_app" set it ends by naming it, and those words are the link."""
        if app:
            return {"note": text + DICTATE_OPEN, "link": {"text": "Open Voice to Text", "uri": APP_LINK}}
        return {"note": text + (DICTATE_START if text.startswith("Voice to Text is not running") else "")}

    def starting(self):
        return time.monotonic() - self.started < DICTATE_START_WAIT

    def ready(self):
        """{"up"} when the server answers; {"starting"} when it was not running and has been started (now or less
        than DICTATE_START_WAIT ago); else the note that says why it cannot be reached. No address set: that note,
        nothing called. Found not running with no start script: the same note for DICTATE_RECHECK s, nothing called."""
        url, server, app, _, _ = self.settings()
        if not url:
            return {"note": DICTATE_NO_URL}
        if time.monotonic() < self.down_until:
            return self.note(DICTATE_NOT_RUNNING.format(url=url), app)
        if self.up(url):
            return {"up": True}
        with self.lock:
            if self.starting():
                return {"starting": True}
            if not server or not os.path.exists(server):
                self.down_until = time.monotonic() + DICTATE_RECHECK
                return self.note(DICTATE_NOT_RUNNING.format(url=url), app)
            try:
                self.start(server)
            except OSError:
                return self.note(DICTATE_NOT_STARTED, app)
            self.started = time.monotonic()
        return {"starting": True}

    def wait(self):
        """Waits for a server ready() started to answer its health check: {"up"} or the note."""
        url, _, app, _, _ = self.settings()
        if not url:
            return {"note": DICTATE_NO_URL}
        while True:
            if self.up(url):
                return {"up": True}
            if not self.starting():
                return self.note(DICTATE_NOT_STARTED, app)
            time.sleep(0.25)

    def transcribe(self, audio, mime, kind="whole", context=""):
        """One recording (bytes) to {"text"} or the note; starts the server, or waits for it, when it is down. `kind`:
        "whole" (all that was said in one hold, as before text came while speaking), "part" (the open piece while Space
        is held, cut in the middle of speech: sent without the term list, which with a few seconds of Turkish cut
        mid-word made the recogniser loop for 6 to 32 s and answer garbage, trials.md 2026-11-24) or "close" (a piece
        that ends in a pause or where Space was let go). Only "whole" turns an empty text into the "Nothing was heard"
        note; the others answer {"text": ""}. `context`: see dictate_query()."""
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        url, _, app, language, terms = self.settings()
        w = self.ready()
        if w.get("starting"):
            w = self.wait()
        if not w.get("up"):
            return w
        req = Request(url + "/api/dictate?" + dictate_query(language, [] if kind == "part" else terms, context),
                      data=audio, method="POST",
                      headers={"Content-Type": mime or "application/octet-stream"})
        try:
            with urlopen(req, timeout=DICTATE_WAIT) as r:
                text = answer_text(r.read())
        except HTTPError as e:
            try:
                answer_text(e.read())
                why = f"it answered {e.code}."
            except ValueError as v:
                why = str(v)
            return {"note": DICTATE_FAILED.format(why=why)}
        except ValueError as v:
            return {"note": DICTATE_FAILED.format(why=str(v))}
        except Exception:
            return self.note(DICTATE_NOT_RUNNING.format(url=url), app)
        return {"text": text} if text or kind != "whole" else {"note": DICTATE_EMPTY}


def open_settings(uri, app=None):
    """Opens what a note's link names, in front: one of SETTINGS_LINKS, or APP_LINK, the "dictation_app" the user
    set (`app`); no other address. The click on the link made the reply window the foreground, so the panel may hand
    the foreground on (ASFW_ANY) to what it starts."""
    if uri == APP_LINK and app:
        target = app
    elif uri in SETTINGS_LINKS:
        target = uri
    else:
        return False
    ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # ASFW_ANY
    try:
        if target.lower().endswith((".py", ".pyw")) and os.path.exists(target):
            start_hidden(target)
        else:
            os.startfile(target)
    except OSError:
        return False
    return True


# ---------- links in a reply ----------
# Claude Code prints a markdown link to a file as "text (url)" and wraps long lines itself, so Ctrl+click in Windows
# Terminal opens only the half of a long file:/// address on the first line. The reply window shows the same replies,
# so its links open here instead (ReplyApi.link): a web address in the default browser, a file or folder with
# Windows' own handler for it (os.startfile), never inside the WebView. A Windows path Claude wrote as text or inline
# code is a link only when it exists, checked here (existing_paths), never guessed by the page.
# A path relative to the session's folder (plan/x.md, ./x.md, x.md#heading) or a Linux one (/home/..., file:///home/...)
# is found from the folder the panel hands (where_of(): \\wsl.localhost\<distro>\... for a session inside WSL).
LINK_MISSING = "File not found"            # + ": <the path looked for>"
LINK_FAILED = "Could not open this"
LINK_UNKNOWN = "Only web and file links open here"
LINK_PROGRAM = "Programs and scripts do not open from a link"
LINK_OUTSIDE = "This path leads out of the session's folder, so it does not open"
LINK_LINUX = "A Linux path, and this session does not run in WSL"
LINK_ANCHOR = "This link points at a heading, not a file"
LINK_NO_FOLDER = "The session's folder is not known, so this path cannot open"
# a file of these kinds never opens from a link (a note says so): a click on a reply's text never starts a program
# or a script
RUN_EXT = {".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta",
           ".msi", ".msp", ".scr", ".pif", ".lnk", ".url", ".reg", ".py", ".pyw", ".jar", ".cpl", ".appref-ms"}
WIN_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\[^\\/\s]+[\\/][^\\/\s]+)")  # C:\ or C:/, or \\host\share
WSL_ROOT = re.compile(r"\\\\(?:wsl\.localhost|wsl\$)\\[^\\]+", re.I)  # a distro's root, written the Windows way
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+-]*:(?!\d)")  # mailto:, vscode:...; not README.md:12, not C:\
LINE_AT = re.compile(r":\d+(?::\d+)?$")  # a file's line (and column) Claude writes after it: a.py:42
PATHS_MAX = 200        # paths checked in one call


def link_path(url):
    r"""The file or folder a link names, as a Windows path: file:///C:/a%20b/x.png -> C:\a b\x.png (escapes
    decoded), file://host/share/x -> \\host\share\x, a Windows path as written (C:\x, C:/x, \\host\share)
    with its slashes turned; None for anything else (a web address, a relative path, a bare name)."""
    u = str(url or "").strip()
    if u[:7].lower() == "file://":
        host, _, rest = u[7:].partition("/")
        rest = urllib.parse.unquote(rest)
        host = urllib.parse.unquote(host)
        u = rest if not host or host.lower() == "localhost" else "\\\\" + host + "\\" + rest
        if re.match(r"/[A-Za-z]:", u):  # file:////C:/x
            u = u[1:]
    if not WIN_PATH.match(u) or "\0" in u:
        return None
    return u.replace("/", "\\")


def existing_paths(paths):
    """Those of the paths (as the page found them in a reply) that name a file or folder on this PC."""
    out = []
    for p in list(paths or [])[:PATHS_MAX]:
        q = link_path(p) if isinstance(p, str) else None
        try:
            if q and os.path.exists(q):
                out.append(p)
        except (OSError, ValueError):
            pass
    return out


def under_folder(path, folder):
    """Whether a normalised Windows path is the folder or under it (compared as Windows compares names)."""
    p, f = ntpath.normcase(path), ntpath.normcase(folder).rstrip("\\")
    return p == f or p.startswith(f + "\\")


def link_target(url, base=None):
    r"""What a link in a reply names: ("web", url), ("path", the Windows path) or ("note", why it does not open).
    base: the session's folder written the Windows way (where_of()). A Windows path or file:// URL is taken as
    written; a relative one (plan/x.md, ./x.md#heading, x.md%20y) is found in base; a Linux one (/home/a/x.md,
    file:///home/a/x.md) in base's WSL distro (\\wsl.localhost\<distro>\home\a\x.md). A URL's #heading and ?query
    are left out. A path with .. may not lead out of base, nor may a relative one."""
    u = str(url or "").strip()
    if re.match(r"https?://", u, re.I):
        return "web", u
    if u.startswith("#"):
        return "note", LINK_ANCHOR
    url_form = u[:7].lower() == "file://"
    if url_form:
        u = u.split("#", 1)[0].split("?", 1)[0]  # a literal # or ? in a name is %23 or %3F
    p, rel, posix = link_path(u), False, None
    if p is None:
        if url_form:
            rest = u[7:]
            rest = rest[9:] if rest[:9].lower() == "localhost" else rest
            if not rest.startswith("/"):
                return "note", LINK_UNKNOWN
            posix = urllib.parse.unquote(rest)
        elif SCHEME.match(u):
            return "note", LINK_UNKNOWN  # mailto:, javascript:, an app's own scheme
        else:
            plain = urllib.parse.unquote(u.split("#", 1)[0].split("?", 1)[0])  # a markdown link's own form
            if not plain:
                return "note", LINK_ANCHOR
            posix, rel = (plain, False) if plain.startswith("/") else (None, True)
        if "\0" in (posix or "") or "\0" in u:
            return "note", LINK_UNKNOWN
        if posix is not None:
            root = WSL_ROOT.match(base or "")
            if not root:
                return "note", LINK_LINUX
            p = root.group(0) + posix.replace("/", "\\")
        else:
            if not base:
                return "note", LINK_NO_FOLDER
            p = base.rstrip("\\/") + "\\" + plain.replace("/", "\\").lstrip("\\")
    up = ".." in re.split(r"[\\/]", p)
    p = ntpath.normpath(p)
    if (rel or up) and not (base and under_folder(p, ntpath.normpath(base))):
        return "note", LINK_OUTSIDE
    return "path", p


def let_front():
    """The click on the link made the reply window the foreground; what it opens may take the front (ASFW_ANY)."""
    ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)


def open_link(url, base=None, startfile=None, front=let_front):
    """A click on a link in a reply: {"ok": True} when it was handed on, or {"note": ...}, the short line the page
    shows at the link; a file or folder not there adds "missing", the path looked for (the panel asks whether its
    drive or cloud folder is away). base: the session's folder (link_target()). A program or script never opens."""
    startfile = startfile or os.startfile
    try:
        kind, x = link_target(url, base)
        if kind == "note":
            return {"note": x}
        if kind == "web":
            front()
            startfile(x)
            return {"ok": True}
        # Claude writes a heading or a line after a Windows path too: C:\a\x.md#plan, src\a.py:42
        found = next((q for q in (x, x.split("#", 1)[0], LINE_AT.sub("", x)) if q and os.path.exists(q)), None)
        if not found:
            return {"note": "%s: %s" % (LINK_MISSING, x), "missing": x}
        if os.path.isfile(found) and os.path.splitext(found)[1].lower() in RUN_EXT:
            return {"note": LINK_PROGRAM}
        front()
        startfile(found)
        return {"ok": True}
    except (OSError, ValueError):
        return {"note": LINK_FAILED}
