# Report a Bug, the user's side (Field Agents, every install, no sign-up): what a report holds, how each picture is
# masked, and the one call that sends it. Loaded by agent-panel.pyw (load_report()); its form is agent-report.html,
# the page part that records the actions and reports what to cover is agent-acts.js.
#
# What a report holds, all shown in the form before Send and nothing sent before it:
#   - the words typed into "What happened?" and, if given, an e-mail for questions back;
#   - this copy's version, the Windows version, Python and pywebview, the display scale and Text size, the dock;
#   - the tail of panel.log and the last ACTIONS_MAX actions (which control was pressed, which key, which error was
#     shown; never typed text), both with paths, session names, keys and e-mail addresses masked (scrub());
#   - one picture per claude-plus window open at that moment (the panel, the Reply window, the screenshot strip),
#     taken from the window's own content (PrintWindow, PW_RENDERFULLCONTENT: a covered window is captured as it is
#     drawn, nothing on screen changes) and MASKED by default: the page reports the rectangles of every text and
#     picture (agent-acts.js __cpMask()), and every text that is not one of our own fixed strings (fixed()) and
#     every field, picture and frame is painted over. Default-deny: a forgotten element is covered, not shown. The
#     person can remove a picture, or choose "Show Text" to send that one unmasked.
import collections, ctypes, ctypes.wintypes as wt, html, io, json, os, re, struct, sys, threading, time
import urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = "https://claude-plus-api.firatada-com.workers.dev"
ACTIONS_MAX = 50          # actions kept in the ring, newest last
LOG_LINES = 200           # lines of panel.log a report carries at most
LOG_CHARS = 20000         # and characters (the server takes 24,000)
TEXT_MAX = 4000           # "What happened?" (the server's REPORT_TEXT_MAX)
IMAGE_MAX = 1150000       # bytes a picture may have; a larger one is drawn smaller until it fits (server: 1,200,000)
SEND_TIMEOUT = 60         # seconds Send waits for the server
MASK_RGB = (209, 213, 219)  # the grey painted over what is covered
MASK_PAD = 1              # physical pixels added round each covered rectangle
NUM = r"[0-9.,:%+−–/ ]{0,24}"  # what a template's ${...} or %s may stand for and still read as ours: digits
WINDOWS = (("panel", "Field Agents"), ("reply", "Reply Window"), ("strip", "Screenshot Strip"))
# our own files: these read as themselves at the end of a masked path; their literals make the fixed strings
SOURCES = ("agent-panel.html", "agent-reply.html", "agent-shots.html", "agent-signup.html", "agent-report.html",
           "agent-alert.html", "agent-column.html", "agent-acts.js", "agent-panel.pyw", "agent-reply.py",
           "agent-panel-shots.py", "agent-panel-signup.py", "agent-panel-report.py", "agent-panel-update.py",
           "agent-panel-limits.py", "agent-panel-claude-login.py", "agent-panel-signup-texts.json")
OWN_NAMES = set(SOURCES) | {".claude", "state", "agent-panel", "hooks", "panel.log", "options.json", "account.json",
                            "claude-plus.local.json", "settings.json", "agent-panel-mascot", "agent-voice-host.py",
                            "agent-panel-paste.py", "agent-panel-terminals.py", "agent-panel-trust.py",
                            "statusline.py", "glm-fallback.py", "context-guard.py", "prompt-recall.py",
                            "quote-reply.py", "cp-worker.py", "python.exe", "pythonw.exe"}


# ---------- the last actions ----------
class Actions:
    """The last ACTIONS_MAX actions in memory only (lost with the panel): (time, window, kind, what). The pages send
    them (agent-acts.js); what is kept of a control is its tag, id, classes and data key, and its label only when
    that label is one of our fixed strings."""

    def __init__(self, n=ACTIONS_MAX):
        self.q = collections.deque(maxlen=n)
        self.lock = threading.Lock()

    def add(self, where, kind, what):
        if kind not in ("click", "right-click", "key", "error", "shown") or not isinstance(what, dict):
            return
        with self.lock:
            self.q.append((time.time(), str(where)[:10], kind, {k: what.get(k) for k in
                           ("tag", "id", "cls", "key", "key2", "label", "message", "line")}))

    def lines(self, names=()):
        with self.lock:
            items = list(self.q)
        return [time.strftime("%H:%M:%S", time.localtime(t)) + " " + where + " " + describe(kind, w, names)
                for t, where, kind, w in items]


def _ident(w):
    s = lambda v, pat=r"^[\w:.-]{1,32}$": v if isinstance(v, str) and re.match(pat, v) else ""
    tag = s(w.get("tag"), r"^[a-z0-9-]{1,16}$") or "page"
    out = tag + ("#" + s(w.get("id")) if s(w.get("id")) else "")
    cls = [c for c in (w.get("cls") or []) if isinstance(c, str) and re.match(r"^[\w-]{1,24}$", c)][:2]
    out += "".join("." + c for c in cls)
    k = s(w.get("key")) or s(w.get("key2"))
    return out + ("[%s]" % k if k else "")


def describe(kind, w, names=()):
    """One action as a line: never a text the user typed or a name; an error's words masked (message())."""
    if kind in ("click", "right-click"):
        lab = w.get("label")
        lab = lab if isinstance(lab, str) and lab and fixed(lab) else ""
        return "%s %s%s" % (kind, _ident(w), ' "%s"' % lab if lab else "")
    if kind == "key":
        k = w.get("key")
        k = k if isinstance(k, str) and re.match(r"^((Ctrl|Alt|Win|Shift)\+){0,4}[\w]{1,12}$", k) else "?"
        return "key %s in %s" % (k, _ident(dict(w, key="", key2="")))
    if kind == "error":
        line = w.get("line") if isinstance(w.get("line"), int) else 0
        return "error %s%s" % (message(str(w.get("message") or ""), names), " (line %d)" % line if line else "")
    return "shown %s %s" % (_ident(dict(w, tag="div", key="", key2="")), message(str(w.get("message") or ""), names))


# ---------- our own fixed strings ----------
_FIXED = {"at": None, "set": set(), "res": [], "words": set()}
# the words of a browser's or Python's own error messages, kept readable in an error line (message())
ERROR_WORDS = set("""uncaught typeerror referenceerror syntaxerror rangeerror error exception traceback cannot read set
properties property of null undefined reading setting is not a an function defined object unexpected token end json
input position at line column in failed to fetch network timeout timed out abort aborted promise rejected
permission denied no such file or directory invalid value key index list dict str int none attribute has""".split())
_LIT = (re.compile(r'"((?:[^"\\\n]|\\.){1,500})"'), re.compile(r"'((?:[^'\\\n]|\\.){1,500})'"),
        re.compile(r"`((?:[^`\\]|\\.){1,2000})`", re.S), re.compile(r">([^<>{}]{1,500})<"))
_HOLE = re.compile(r"\$\{[^}]*\}|%\([a-z_]+\)[sdr]|%[-+0-9.]*[sdrfi]|\{[a-z_0-9]*(?::[^}]*)?\}")
_TAG = re.compile(r"<[^>]*>")


def _unescape(s):
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\[nrt]", " ", s)
    s = re.sub(r"\\(.)", r"\1", s)
    return html.unescape(s)


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def load_fixed(folder=HERE):
    """Every string literal and page text in our own files (SOURCES, as installed beside this file): the strings a
    picture may show readable. A piece with a placeholder (${...}, %s, {name}) becomes a pattern whose holes take
    only digits, so "3 sessions" reads and "Renamed to <a name>" does not. Read again when a file changes."""
    paths = [os.path.join(folder, n) for n in SOURCES if os.path.exists(os.path.join(folder, n))]
    stamp = tuple((p, os.path.getmtime(p)) for p in paths)
    if _FIXED["at"] == stamp:
        return _FIXED
    lits, res, code = set(), set(), set()
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                src = f.read()
        except OSError:
            continue
        if p.endswith(".json"):
            try:
                found = []
                def walk(v):
                    if isinstance(v, str):
                        found.append(v)
                    elif isinstance(v, dict):
                        [walk(x) for x in v.values()]
                    elif isinstance(v, list):
                        [walk(x) for x in v]
                walk(json.loads(src))
            except ValueError:
                found = []
        else:
            found = [m.group(1) for r in _LIT for m in r.finditer(src)]
            code.update(w.lower() for w in re.findall(r"[A-Za-z_$][\w$]{2,40}", src))  # our own names, for errors
        for raw in found:
            for piece in _TAG.split(_unescape(raw)):
                piece = _norm(piece)
                if not piece:
                    continue
                if _HOLE.search(piece):
                    parts = [_norm(x) for x in _HOLE.split(piece)]
                    lits.update(x for x in parts if x)
                    if not re.search(r"[A-Za-z]", "".join(parts)):
                        continue  # holes and signs only ("${n}%"): it would read any number, a reply's amounts too
                    res.add("".join(re.escape(x) + (NUM if i < len(parts) - 1 else "")
                                    for i, x in enumerate(_HOLE.split(piece))))
                else:
                    lits.add(piece)
    words = {w.lower() for s in lits for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", s)} | code | ERROR_WORDS
    compiled = []
    for r in res:
        try:
            compiled.append(re.compile(r"^\s*" + r + r"\s*$"))
        except re.error:
            pass
    _FIXED.update(at=stamp, set=lits, res=compiled, words=words)
    return _FIXED


def fixed(text, folder=HERE):
    """Whether a text, as a page shows it, is one of our own fixed strings (load_fixed())."""
    t = _norm(text)
    if not t:
        return True
    if not re.search(r"[^\W\d_]", t):  # no letter: a number, a time, an amount; ours or the user's, it is covered
        return False
    f = load_fixed(folder)
    return t in f["set"] or any(r.match(t) for r in f["res"])


def message(text, names=()):
    """An error's words as a report may carry them: ours as they are; otherwise masked (scrub()) and every word that
    never appears in our own strings replaced, so a name or a folder typed into it does not read."""
    if fixed(text):
        return _norm(text)
    words = load_fixed()["words"]
    s = scrub(text, names)
    return re.sub(r"[A-Za-zÀ-ɏ][\wÀ-ɏ'’-]*", lambda m: m.group(0) if m.group(0).rstrip("'’").lower() in words or "‹" in m.group(0) else "‹…›", s)


# ---------- masking text: paths, session names, keys, e-mail addresses ----------
_KEY = re.compile(r"(?:sk-ant-[\w-]{8,}|sk-[A-Za-z0-9_-]{20,}|re_[A-Za-z0-9_]{8,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                  r"xox[abpr]-[\w-]{8,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}|"
                  r"Bearer\s+[\w.~+/=-]{8,}|[A-Za-z0-9+/_-]{40,}={0,2})")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PATH_START = re.compile(r"(?<![\w/\\])(?:[A-Za-z]:[\\/]|\\\\[^\\\s/]+[\\/]|//[^/\s]+/|/(?:mnt/)?[a-z]/|/home/|/Users/|~[\\/]|file:/+)")
_PATH_STOP = re.compile(r"\s+(?=(?:recorded|failed|done|refused|denied|not|in|at|from|to|on|is|was|could|exited|ended|"
                        r"with|for|and|but|because|->|=>|\())|[:;,)\]](?=\s|$)|[\"'<>|*?\r\n]")


def _mask_path(p):
    parts = [x for x in re.split(r"[\\/]+", p) if x]
    last = parts[-1] if parts else ""
    return "‹path›" + ("\\" + last if last in OWN_NAMES else "")


def scrub(text, names=()):
    """A log line or an error with paths, session names, keys and e-mail addresses masked: a path becomes ‹path›
    (with its last part kept when that is one of our own files), each of `names` (session names and titles, their
    folders' names) and the Windows user and PC names ‹name›, a key or long token ‹key›, an address ‹e-mail›."""
    s = str(text)
    s = _KEY.sub("‹key›", s)
    s = _MAIL.sub("‹e-mail›", s)
    out, i = [], 0
    for m in _PATH_START.finditer(s):
        if m.start() < i:
            continue
        end = m.end()
        stop = _PATH_STOP.search(s, end)
        j = stop.start() if stop else len(s)
        out.append(s[i:m.start()])
        out.append(_mask_path(s[m.start():j]))
        i = j
    s = "".join(out) + s[i:]
    who = [os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")]
    for n in sorted({str(x).strip() for x in list(names) + who if x and len(str(x).strip()) >= 3}, key=len, reverse=True):
        s = re.sub(re.escape(n), "‹name›", s, flags=re.I)
    return s


def log_tail(path, names=()):
    """The last LOG_LINES lines of panel.log (at most LOG_CHARS), each masked (scrub()); "" when there is none."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read()[-LOG_CHARS * 3:].splitlines()[-LOG_LINES:]
    except OSError:
        return ""
    text = "\n".join(scrub(l, names) for l in lines)
    return text[-LOG_CHARS:]


# ---------- what the PC is ----------
def windows_version():
    """"Windows 10 Pro 22H2 (build 19045.6456)": edition, release and build from the registry (a build of 22000 or
    more is Windows 11, which the registry still names Windows 10)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            def val(n, d=""):
                try:
                    return winreg.QueryValueEx(k, n)[0]
                except OSError:
                    return d
            name, rel, build, ubr = val("ProductName", "Windows"), val("DisplayVersion") or val("ReleaseId"), val("CurrentBuild", "?"), val("UBR", "")
        if str(build).isdigit() and int(build) >= 22000:
            name = name.replace("Windows 10", "Windows 11")
        return ("%s %s (build %s%s)" % (name, rel, build, ".%s" % ubr if ubr != "" else "")).replace("  ", " ")
    except Exception:
        import platform
        return "Windows " + platform.version()


def runtime():
    try:
        import webview
        wv = getattr(webview, "__version__", "") or ""
    except Exception:
        wv = ""
    return "Python %d.%d.%d" % sys.version_info[:3] + ("; pywebview %s" % wv if wv else "")


# ---------- the pictures ----------
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32


def capture(hwnd):
    """The window's own picture as Windows' compositor keeps it (PrintWindow with PW_RENDERFULLCONTENT): what its
    page draws, even under another window, without bringing it up or changing anything on screen. A PIL image of
    the whole window, or None (no window, a failed print, or a blank one)."""
    from PIL import Image
    r = wt.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None
    dc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(dc)
    bmp = gdi32.CreateCompatibleBitmap(dc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    ok = user32.PrintWindow(hwnd, mdc, 2)
    bi = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, bi, 0)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(0, dc)
    if not ok:
        return None
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    return img if img.getextrema() != ((0, 0), (0, 0), (0, 0)) else None


def client_box(hwnd):
    """(left, top, width, height) of the window's client area inside its own picture, physical pixels."""
    r, c, p = wt.RECT(), wt.RECT(), wt.POINT(0, 0)
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    user32.GetClientRect(hwnd, ctypes.byref(c))
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x - r.left, p.y - r.top, c.right - c.left, c.bottom - c.top


def covers(info, box, folder=HERE):
    """The rectangles to paint, in the picture's pixels: every text not ours (fixed()) and every box the page
    reported, scaled from its CSS pixels by the client area's size over the page's. None when the page reported
    nothing usable: then the whole picture is covered."""
    if not isinstance(info, dict) or not info.get("iw") or not info.get("ih"):
        return None
    ox, oy, cw, ch = box
    rx, ry = cw / float(info["iw"]), ch / float(info["ih"])
    out = []

    def add(r):
        try:
            x, y, w, h = (float(v) for v in r)
        except (TypeError, ValueError):
            return
        out.append((int(ox + x * rx) - MASK_PAD, int(oy + y * ry) - MASK_PAD,
                    int(ox + (x + w) * rx + 0.999) + MASK_PAD, int(oy + (y + h) * ry + 0.999) + MASK_PAD))
    for item in info.get("texts") or []:
        if isinstance(item, list) and len(item) == 2 and isinstance(item[0], str):
            if not fixed(item[0], folder):
                for r in item[1] or []:
                    add(r)
    for r in info.get("boxes") or []:
        add(r)
    return out


def painted(img, rects):
    """A copy of the picture with each rectangle painted MASK_RGB; all of it when rects is None."""
    from PIL import ImageDraw
    out = img.copy()
    d = ImageDraw.Draw(out)
    if rects is None:
        d.rectangle((0, 0, out.width, out.height), fill=MASK_RGB)
    for r in rects or []:
        d.rectangle(r, fill=MASK_RGB)
    return out


def png(img):
    """PNG bytes of at most IMAGE_MAX: drawn 0.8 times smaller each time until it fits."""
    while True:
        b = io.BytesIO()
        img.save(b, "PNG", optimize=True)
        data = b.getvalue()
        if len(data) <= IMAGE_MAX or img.width < 64:
            return data, img.size
        img = img.resize((int(img.width * 0.8), int(img.height * 0.8)))


# ---------- the report ----------
class Report:
    """One report being prepared: taken when Report a Bug is pressed, kept in memory until it is sent or closed."""

    def __init__(self, version, windows, scale, log, actions, shots):
        """shots: [(key, picture, page report or None, client box)] of the windows open at the press."""
        self.version, self.windows, self.scale, self.log, self.actions = version, windows, scale, log, actions
        self.images = []
        for key, img, info, box in shots:
            title = dict(WINDOWS).get(key, key)
            masked, size = png(painted(img, covers(info, box)))
            plain, _ = png(img)
            self.images.append({"key": key, "title": title, "masked": masked, "plain": plain, "size": size,
                                "show": False, "on": True})

    def image(self, key):
        return next((i for i in self.images if i["key"] == key), None)

    def data_url(self, i):
        import base64
        return "data:image/png;base64," + base64.b64encode(i["plain"] if i["show"] else i["masked"]).decode()

    def about(self):
        return ["claude-plus-fa v%s" % self.version, self.windows, self.scale]

    def view(self):
        """What the form shows: every part of what Send sends, exactly."""
        return {"about": self.about(), "log": self.log, "log_lines": len(self.log.splitlines()) if self.log else 0,
                "actions": self.actions,
                "images": [{"key": i["key"], "title": i["title"], "src": self.data_url(i), "show": i["show"],
                            "on": i["on"], "w": i["size"][0], "h": i["size"][1]} for i in self.images]}

    def body(self, text, email):
        """The request body: 4 bytes giving the head's length, the head (JSON), then each picture kept."""
        kept = [i for i in self.images if i["on"]]
        head = {"text": text, "version": str(self.version)[:40], "windows": self.windows[:120],
                "scale": self.scale[:120], "log": self.log[-LOG_CHARS:], "actions": [a[:300] for a in self.actions][-ACTIONS_MAX:],
                "images": [{"name": i["key"], "masked": not i["show"],
                            "bytes": len(i["plain"] if i["show"] else i["masked"])} for i in kept]}
        if email:
            head["email"] = email
        h = json.dumps(head, ensure_ascii=False).encode("utf-8")
        return struct.pack(">I", len(h)) + h + b"".join(i["plain"] if i["show"] else i["masked"] for i in kept)


EMAIL = re.compile(r"^[^\s@<>\"',;:\\()]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+$", re.I)


def check(text, email):
    """None when the form may be sent, else {field: key}: "text" empty or too long, "email" not an address."""
    bad = {}
    if not text.strip():
        bad["text"] = "empty"
    elif len(text) > TEXT_MAX:
        bad["text"] = "long"
    if email and (len(email) > 254 or not EMAIL.match(email)):
        bad["email"] = "email"
    return bad or None


def send(report, text, email, url=None, timeout=SEND_TIMEOUT):
    """Sends it: {"ok": True, "id": n} or {"err": key}: "invalid" (a field, with "fields"), "limit" (too many from this
    PC this minute), "day" (the day's reports are full), "full" (the server holds too many), "large", "server" (not
    reached or another answer)."""
    text, email = (text or "").strip(), (email or "").strip()
    bad = check(text, email)
    if bad:
        return {"err": "invalid", "fields": bad}
    req = urllib.request.Request((url or SERVER) + "/report", data=report.body(text, email), method="POST")
    req.add_header("Content-Type", "application/octet-stream")
    req.add_header("User-Agent", "claude-plus-fa/%s" % report.version)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
            return {"ok": True, "id": out.get("id")}
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8")).get("error", "")
        except Exception:
            err = ""
        return {"err": {429: "limit", 413: "large"}.get(e.code) or {"reports_day_limit": "day", "reports_full": "full"}.get(err)
                or ("invalid" if e.code == 400 else "server")}
    except Exception:
        return {"err": "server"}


ERRORS = {
    "limit": "Too many reports from this PC in the last minute. Wait a minute, then press Send again.",
    "day": "We have had as many reports as we can take today. Please send it again tomorrow.",
    "full": "We cannot take more reports right now. Please send it again in a few days.",
    "large": "The report is too large to send. Remove a picture, then press Send again.",
    "invalid": "The server did not accept the report. Press Send again; if it says this again, remove the pictures.",
    "server": "The report could not be sent: the server could not be reached. Check the connection, then press Send again.",
}
