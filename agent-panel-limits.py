# Claude Code's own size limits for the files claude-plus writes (memory.md and its topic files), watched so the
# budgets follow the real numbers. Loaded by the panel (agent-panel.pyw watch_limits()); the hooks memory-budget.py and
# context-guard.py read only the file it writes (LIMITS_FILE).
#
# Twice the sources: Claude Code's documentation pages (PAGES, fetched as their markdown, the number found near its
# phrase in SPECS) and the installed Claude Code itself (its executable or cli.js read as bytes, never run: the Read
# tool's token, line and size limits are constants in its code, CC_SPECS). Nothing costs usage: no claude -p, no API
# call; three GETs to code.claude.com with only a User-Agent.
#
# A check runs at most once a week (WEEK), sooner after a failed fetch (RETRY) and at once when the installed Claude
# Code changed (its path, size or time). A number that differs from the last one known, or is no longer found, goes
# into the notice the panel shows (notice_view()) until the person dismisses it. A page that could not be fetched, or
# a Claude Code that could not be found or read, changes nothing.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import html, json, mmap, os, re, shutil, time, urllib.error, urllib.request

HOME = os.path.expanduser("~")
LIMITS_FILE = os.path.join(HOME, ".claude", "state", "agent-panel", "limits.json")  # the hooks read this path
AGENT = "claude-plus-fa"
NET_WAIT = 20                 # seconds for one page
PAGE_MAX = 4 * 1024 * 1024    # bytes read of one page at most
WEEK = 7 * 86400              # a check at most this often
RETRY = 86400                 # after a page or Claude Code could not be read: again after a day
WINDOW = 120                  # characters on either side of a phrase where its number is looked for

# The memory.md budget: characters = Read's token limit x CHARS_PER_TOKEN, at most the whole-file size limit in bytes
# / BYTES_PER_CHAR, rounded down to a thousand. Measured in our text: 2.6 to 3.0 characters a token; 2 leaves about a
# quarter of the limit as margin. Up to 2 UTF-8 bytes a character (Turkish letters), so the size limit never binds first
# at today's numbers. The same arithmetic is in memory-budget.py budget() (tools/test-limits.py checks they agree).
CHARS_PER_TOKEN = 2
BYTES_PER_CHAR = 2
DEFAULT_BUDGET = 50_000
DEFAULT_LINES = 2_000

DOCS = "https://code.claude.com/docs/en/"
PAGES = {"tools": DOCS + "tools-reference", "env": DOCS + "env-vars", "memory": DOCS + "memory"}

# key: (what it limits as the notice says it, unit, page, phrase, number). The number is the first group of its regex,
# looked for within WINDOW characters of every place the phrase stands; one value everywhere, or it is not found.
SPECS = {
    "read_tokens": ("Read, one call", "tokens", "tools", r"one call returns at most", r"at most ([\d,]+) tokens"),
    "read_file_kb": ("Read, largest whole file", "KB", "tools", r"refuses a whole file over", r"over ([\d,]+) ?KB"),
    "read_tokens_env": ("Read, default token limit", "tokens", "env", r"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS",
                        r"which is ([\d,]+) tokens"),
    "claude_md_lines": ("CLAUDE.md, recommended length", "lines", "memory", r"lines per CLAUDE\.md file",
                        r"under ([\d,]+) lines per"),
    "claude_md_mib": ("CLAUDE.md, skipped over", "MiB", "memory", r"skips a CLAUDE\.md file over",
                      r"over ([\d,]+) ?MiB"),
    "memory_lines": ("MEMORY.md, lines loaded", "lines", "memory", r"of MEMORY\.md", r"first ([\d,]+) lines or"),
    "memory_kb": ("MEMORY.md, size loaded", "KB", "memory", r"of MEMORY\.md", r"lines or ([\d,]+) ?KB of"),
}
# The installed Claude Code (measured on 2.1.336 and 2.1.337, whose minified names differ): the Read tool's default
# limits object `defaultFileReadingLimits??={maxSizeBytes:A,maxTokens:f()??B}` and its description's
# `Reads up to ${C} lines`, each name then resolved to its one `NAME=<digits>` in the file.
CC_SPECS = {
    "cc_read_tokens": ("Read in Claude Code, one call", "tokens"),
    "cc_read_lines": ("Read in Claude Code, lines per call", "lines"),
    "cc_read_kb": ("Read in Claude Code, largest whole file", "KB"),
}
ID = rb"[A-Za-z_$][\w$]*"
CC_LIMITS = re.compile(rb"defaultFileReadingLimits\?\?=\{maxSizeBytes:(" + ID + rb"),maxTokens:" + ID +
                       rb"\(\)\?\?(" + ID + rb")\}")
CC_LINES = re.compile(rb"Reads up to \$\{(" + ID + rb")\} lines")
CC_LINES_PLAIN = re.compile(rb"Reads up to (\d+) lines")

# What was measured on 2026-12-05 (the docs and Claude Code 2.1.337): the last known values before any check.
KNOWN = {"read_tokens": 25000, "read_file_kb": 256, "read_tokens_env": 25000, "claude_md_lines": 200,
         "claude_md_mib": 4, "memory_lines": 200, "memory_kb": 25, "cc_read_tokens": 25000, "cc_read_lines": 2000,
         "cc_read_kb": 256}


# ---------- the state file ----------
def load(path=LIMITS_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def save(st, path=LIMITS_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(path + ".tmp", path)


def known(st, key):
    """The last value known for key: what a check stored, else KNOWN's."""
    v = (st.get("values") or {}).get(key)
    return v.get("value") if isinstance(v, dict) else KNOWN.get(key)


def budget_of(values, env=None):
    """(characters, lines) one Read returns whole, from stored values ({key: {"value": n}}) and the environment's
    CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS (Claude Code's own override, which the hooks inherit)."""
    def val(k):
        v = (values or {}).get(k)
        n = v.get("value") if isinstance(v, dict) else None
        return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None
    env = os.environ if env is None else env
    try:
        tokens = int(env.get("CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS") or 0)
    except ValueError:
        tokens = 0
    tokens = tokens if tokens > 0 else val("cc_read_tokens") or val("read_tokens")
    kb = val("cc_read_kb") or val("read_file_kb")
    if not tokens:
        chars = DEFAULT_BUDGET
    else:
        chars = tokens * CHARS_PER_TOKEN
        if kb:
            chars = min(chars, kb * 1024 // BYTES_PER_CHAR)
        chars = max(1000, chars // 1000 * 1000)
    return chars, val("cc_read_lines") or DEFAULT_LINES


# ---------- the documentation pages ----------
def fetch(url, opener=None):
    """The page as markdown (Mintlify serves <page>.md); the HTML with its tags taken out when that is refused.
    Raises on a failure to fetch either."""
    def get(u):
        req = urllib.request.Request(u, headers={"User-Agent": AGENT})
        with (opener or urllib.request.urlopen)(req, timeout=NET_WAIT) as r:
            return r.read(PAGE_MAX).decode("utf-8", "replace"), (r.headers.get("Content-Type") or "")
    try:
        text, kind = get(url + ".md")
        if "html" not in kind.lower():
            return text
    except urllib.error.HTTPError as e:
        if e.code not in (403, 404, 406):
            raise
    text, _ = get(url)
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def plain(text):
    """Markdown as plain prose: links as their words, no code ticks or emphasis marks, one space between words."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "").replace("**", "")
    return re.sub(r"\s+", " ", text)


def number(s):
    return int(s.replace(",", ""))


def find(text, phrase, value):
    """(number, None) when every place the phrase stands has the same number near it, else (None, why)."""
    found = set()
    for m in re.finditer(phrase, text):
        near = text[max(0, m.start() - WINDOW):m.end() + WINDOW]
        found.update(number(v.group(1)) for v in re.finditer(value, near))
    if len(found) == 1:
        return found.pop(), None
    return None, ("two different numbers by its phrase" if found else "not found on its page")


def read_pages(fetcher=None, log=None):
    """{key: (number or None, why)} for every SPECS key whose page was fetched; a page that failed leaves its keys
    out (and is named in the second value, a list)."""
    out, failed = {}, []
    for page, url in PAGES.items():
        try:
            text = plain((fetcher or fetch)(url))
        except Exception as e:
            failed.append(page)
            if log:
                log("could not fetch %s: %r" % (url, e))
            continue
        for key, (_, _, p, phrase, value) in SPECS.items():
            if p == page:
                out[key] = find(text, phrase, value)
    return out, failed


# ---------- the installed Claude Code ----------
def cc_file(which=None):
    """The installed Claude Code's code: the native ~/.local/bin/claude.exe, else what `claude` on PATH is (an .exe,
    or the npm package's cli.js beside its shim). None when there is none."""
    native = os.path.join(HOME, ".local", "bin", "claude.exe")
    if os.path.isfile(native):
        return native
    found = (which or shutil.which)("claude")
    if not found:
        return None
    if found.lower().endswith(".exe"):
        return found
    js = os.path.join(os.path.dirname(found), "node_modules", "@anthropic-ai", "claude-code", "cli.js")
    return js if os.path.isfile(js) else None


def cc_sig(path):
    """What tells a new Claude Code from the last: its file, size and time; None without one."""
    try:
        st = os.stat(path)
        return [os.path.normcase(path), st.st_size, int(st.st_mtime)]
    except (OSError, TypeError):
        return None


def cc_version(path):
    """The installed version without running it: the native install's versions/ file of the same size (claude.exe is a
    copy of the newest), or the npm package's package.json. None when neither says."""
    try:
        if path.lower().endswith("cli.js"):
            with open(os.path.join(os.path.dirname(path), "package.json"), encoding="utf-8") as f:
                return json.load(f).get("version")
        size = os.path.getsize(path)
        vdir = os.path.join(HOME, ".local", "share", "claude", "versions")
        names = [n for n in os.listdir(vdir) if re.fullmatch(r"\d+\.\d+\.\d+", n)]
        same = [n for n in names if os.path.getsize(os.path.join(vdir, n)) == size]
        return max(same, key=lambda v: tuple(int(x) for x in v.split("."))) if same else None
    except (OSError, ValueError, AttributeError):
        return None


def define(data, name):
    """The one number a minified name is set to (`NAME=123,` or `;`), else None (none, or two different)."""
    vals = {int(m.group(1)) for m in re.finditer(rb"[,; {(]" + re.escape(name) + rb"=(\d+)[,;)}]", data)}
    return vals.pop() if len(vals) == 1 else None


def read_cc(path):
    """{key: (number or None, why)} for CC_SPECS from the file's bytes (never run). Raises OSError when it cannot be
    read. About 3.5 s on the 381 MB claude.exe of 2.1.337."""
    with open(path, "rb") as f:
        data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            out = {}
            m = CC_LIMITS.search(data)
            size = define(data, m.group(1)) if m else None
            tokens = define(data, m.group(2)) if m else None
            m = CC_LINES.search(data)
            lines = define(data, m.group(1)) if m else None
            if lines is None:
                p = CC_LINES_PLAIN.search(data)
                lines = int(p.group(1)) if p else None
            missing = "not found in Claude Code's code"
            out["cc_read_tokens"] = (tokens, None if tokens else missing)
            out["cc_read_lines"] = (lines, None if lines else missing)
            kb = size // 1024 if size and size % 1024 == 0 else None
            out["cc_read_kb"] = (kb, None if kb else missing)
            return out
        finally:
            data.close()


# ---------- the check ----------
def due(st, sig, now):
    """Why a check is due now ("first", "claude code changed", "weekly", "retry"), or None."""
    checked = st.get("checked")
    if not isinstance(checked, (int, float)):
        return "first"
    if sig and sig != (st.get("cc") or {}).get("sig"):
        return "claude code changed"
    if now - checked >= WEEK:
        return "weekly"
    if st.get("failed") and now - checked >= RETRY:
        return "retry"
    return None


def check(st, now=None, fetcher=None, cc_path=None, log=None):
    """One check: the pages and the installed Claude Code read, each value compared with the last known one, a change
    added to the notice (the oldest old value kept, the newest new; one back where it was leaves it). Returns the new
    state (the caller saves it); never raises for a page or a file that cannot be read."""
    now = time.time() if now is None else now
    st = json.loads(json.dumps(st or {}))
    values, notice = st.setdefault("values", {}), st.get("notice") or {"changes": {}}
    before = list(budget_of(values, env={}))
    found, failed = read_pages(fetcher, log)
    path = cc_file() if cc_path is None else cc_path
    sig = cc_sig(path) if path else None
    if path and sig:
        try:
            found.update(read_cc(path))
            st["cc"] = {"sig": sig, "version": cc_version(path)}
        except OSError as e:
            failed.append("claude code")
            if log:
                log("could not read %s: %r" % (path, e))
    else:
        failed.append("claude code")
        if log:
            log("no installed Claude Code found")
    for key, (new, why) in found.items():
        was = values.get(key) if isinstance(values.get(key), dict) else {"value": KNOWN.get(key)}
        old = None if was.get("missing") else was.get("value")
        if new == old:
            values[key] = {"value": new, "at": now}
            continue
        if new is None:
            values[key] = {"value": was.get("value"), "at": was.get("at"), "missing": True, "why": why}
        else:
            values[key] = {"value": new, "at": now}
        ch = notice["changes"].get(key)
        if ch is None:
            notice["changes"][key] = {"old": old, "new": new, "why": why, "at": now}
        elif ch.get("old") == new:
            del notice["changes"][key]
        else:
            ch.update(new=new, why=why, at=now)
        if log:
            log("%s: %s -> %s%s" % (key, old, new, " (%s)" % why if why else ""))
    if notice["changes"]:
        notice.setdefault("budget_was", before)  # the budget when this notice began
        st["notice"] = notice
    else:
        st.pop("notice", None)
    st["checked"], st["failed"] = now, failed
    return st


def dismiss(st):
    """The notice gone; the values stay as found."""
    st = dict(st or {})
    st.pop("notice", None)
    return st


def notice_view(st, version=None):
    """The notice for the page (agent-panel.html drawLimits()), or None: one row per change, in SPECS' order, with
    the source's link (None for Claude Code itself), and the memory.md budget when it moved."""
    changes = (st.get("notice") or {}).get("changes") or {}
    if not changes:
        return None
    rows = []
    for key in list(SPECS) + list(CC_SPECS):
        ch = changes.get(key)
        if not ch:
            continue
        if key in SPECS:
            label, unit, page = SPECS[key][0], SPECS[key][1], SPECS[key][2]
            url, where = PAGES[page], PAGES[page].replace("https://", "")
        else:
            label, unit = CC_SPECS[key]
            v = (st.get("cc") or {}).get("version") or version
            if v:
                label = label.replace("Claude Code,", "Claude Code %s," % v)
            url, where = None, "the installed Claude Code"
        rows.append({"key": key, "label": label, "unit": unit, "old": ch.get("old"), "new": ch.get("new"),
                     "why": ch.get("why"), "url": url, "where": where})
    now_b = budget_of(st.get("values") or {}, env={})
    was_b = (st.get("notice") or {}).get("budget_was")
    budget = None
    if isinstance(was_b, list) and len(was_b) == 2 and list(now_b) != was_b:
        budget = {"old": was_b[0], "new": now_b[0], "old_lines": was_b[1], "new_lines": now_b[1]}
    return {"rows": rows, "budget": budget}
