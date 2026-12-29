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
# Reworded on the pages by 2026-12-17 (the numbers unchanged): tools-reference no longer gives the one-call token
# number ("One Read call returns up to a token limit"), so read_tokens is read from the env-vars row as
# read_tokens_env is; the whole-file size is the table row "Whole file over 256 KB, or an offset or limit read over the
# token limit" (the phrase holds the number, so the notebook line's "more than 256 KB" and the row "Whole file over the
# token limit" are never taken); the env-vars row says "which is at least 25,000 tokens".
SPECS = {
    "read_tokens": ("Read, one call", "tokens", "env", r"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS",
                    r"which is (?:at least )?([\d,]+) tokens"),
    "read_file_kb": ("Read, largest whole file", "KB", "tools", r"Whole file over [\d,]+ ?KB", r"over ([\d,]+) ?KB"),
    "read_tokens_env": ("Read, default token limit", "tokens", "env", r"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS",
                        r"which is (?:at least )?([\d,]+) tokens"),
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

# The same limit from two sources: a docs number whose phrase is gone while Claude Code's own number for that limit is
# known (found in this check, else stored and not missing) is the docs being reworded, not the limit changing, so it
# stays out of the notice (stored as missing and logged, see check()). A number found and different always notices.
SAME_LIMIT = {"read_tokens": "cc_read_tokens", "read_tokens_env": "cc_read_tokens", "read_file_kb": "cc_read_kb"}


def specs_sig():
    """What tells today's SPECS from the ones the last check used: a check is due at once when they differ, so stale
    "not found" entries are read again right after an update that rewords a phrase."""
    import hashlib
    return hashlib.sha1(json.dumps(sorted((k, v[2], v[3], v[4]) for k, v in SPECS.items())).encode()).hexdigest()[:12]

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
    """Why a check is due now ("first", "claude code changed", "phrases changed", "weekly", "retry"), or None."""
    checked = st.get("checked")
    if not isinstance(checked, (int, float)):
        return "first"
    if sig and sig != (st.get("cc") or {}).get("sig"):
        return "claude code changed"
    if st.get("specs") != specs_sig():
        return "phrases changed"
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
    def other_source(key):
        """Claude Code's own number for the same limit (SAME_LIMIT), when known: found now, else stored and not
        missing."""
        sib = SAME_LIMIT.get(key)
        if sib in found:
            return found[sib][0]
        v = values.get(sib)
        return v.get("value") if isinstance(v, dict) and not v.get("missing") else None

    for key, (new, why) in found.items():
        was = values.get(key) if isinstance(values.get(key), dict) else {"value": KNOWN.get(key)}
        # the last number known; a value stored as null (a miss before 2026-12-17 overwrote it) counts as missing
        last = was.get("value") if was.get("value") is not None else KNOWN.get(key)
        missing = bool(was.get("missing")) or was.get("value") is None
        old = None if missing else last
        if new == old:
            if new is not None:
                values[key] = {"value": new, "at": now}
            elif not was.get("missing"):  # still not found: keep the last number known, marked missing
                values[key] = {"value": last, "at": was.get("at"), "missing": True, "why": why}
            continue
        if new is None:
            values[key] = {"value": last, "at": was.get("at"), "missing": True, "why": why}
        else:
            values[key] = {"value": new, "at": now}
        sib = other_source(key) if new is None else None
        # not in the notice: found again at the number it had before it went missing, or (SAME_LIMIT) its phrase
        # gone while Claude Code still gives the limit
        quiet = (new is not None and new == last) or sib is not None
        ch = notice["changes"].get(key)
        if ch is not None and ch.get("old") == new:
            del notice["changes"][key]
        elif ch is not None and new is not None:  # a number found always updates its row
            ch.update(new=new, why=why, at=now)
        elif ch is not None and not quiet:
            ch.update(new=new, why=why, at=now)
        elif ch is None and not quiet:
            notice["changes"][key] = {"old": last, "new": new, "why": why, "at": now}
        if log:
            log("%s: %s -> %s%s%s" % (key, old, new, " (%s)" % why if why else "",
                                      " (found again: not in the notice)" if new is not None and quiet else
                                      " (not in the notice: %s still gives %s; the page's wording changed, update "
                                      "SPECS)" % (SAME_LIMIT[key], sib) if quiet else ""))
    if notice["changes"]:
        notice.setdefault("budget_was", before)  # the budget when this notice began
        st["notice"] = notice
    else:
        st.pop("notice", None)
    st["checked"], st["failed"], st["specs"] = now, failed, specs_sig()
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


# ---------- the person's own limits doc ("limits_doc" in claude-plus.local.json) ----------
# A markdown file of the person's that keeps the same numbers in a table under "## Current limits" (columns
# Limit | Value | Unit | Source, one row per number) followed by a line starting "Last checked:". When the notice
# holds a change, each changed number is compared with its row; Update shows the rows that would change and Write
# rewrites only those Value cells and the Last checked line (nothing else, the file's line endings kept), then commits
# that one file when it sits in a git repo. A check that found nothing new rewrites only the Last checked line.
# A table that cannot be found, a row that cannot be found or matches twice: said, and nothing changed.
DOC_HEADING = "## Current limits"
DOC_COLUMNS = ("limit", "value", "unit", "source")
LAST_CHECKED = "Last checked:"
GIT_WAIT = 20                 # seconds for one git command


def doc_name(path):
    return os.path.basename(path or "") or "the limits doc"


def doc_read(path):
    """(text, None) or (None, why)."""
    if not path:
        return None, "no limits doc is set"
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return None, "%s was not found at %s" % (doc_name(path), path)
    except OSError as e:
        return None, "%s could not be read (%s)" % (doc_name(path), e.strerror or e)
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "%s is not UTF-8 text" % doc_name(path)


def cells(line):
    """A markdown table row's cells as (text, start, end) in the line, or None for a line that is no table row."""
    s = line.rstrip("\r\n")
    if not s.strip().startswith("|"):
        return None
    bars = [i for i, c in enumerate(s) if c == "|" and (i == 0 or s[i - 1] != "\\")]
    if len(bars) < 2:
        return None
    return [(s[a + 1:b].strip(), a + 1, b) for a, b in zip(bars, bars[1:])]


def doc_table(text):
    """The table under DOC_HEADING: {"rows": [{"line", "cells", "limit", "value", "unit", "source"}], "checked": line
    index of Last checked or None, "lines": the lines with their ends}, or (None, why) as {"why": ...}."""
    lines = text.splitlines(keepends=True)
    head = [i for i, l in enumerate(lines) if l.strip().lower() == DOC_HEADING.lower()]
    if not head:
        return {"why": "it has no heading \"%s\"" % DOC_HEADING}
    if len(head) > 1:
        return {"why": "it has the heading \"%s\" twice" % DOC_HEADING}
    end = next((i for i in range(head[0] + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    i = head[0] + 1
    while i < end and cells(lines[i]) is None:
        i += 1
    hdr = cells(lines[i]) if i < end else None
    cols = [c[0].lower() for c in hdr] if hdr else []
    if not hdr or cols[:4] != list(DOC_COLUMNS):
        return {"why": "no table with the columns Limit | Value | Unit | Source under \"%s\"" % DOC_HEADING}
    i += 1
    if i >= end or not re.fullmatch(r"[\s|:\-]+", lines[i].rstrip("\r\n")):
        return {"why": "the table under \"%s\" has no separator row" % DOC_HEADING}
    rows = []
    i += 1
    while i < end and cells(lines[i]) is not None:
        c = cells(lines[i])
        if len(c) >= 4:
            rows.append({"line": i, "cells": c, "limit": c[0][0], "value": c[1][0], "unit": c[2][0],
                         "source": c[3][0]})
        i += 1
    checked = [j for j in range(i, end) if lines[j].lstrip().startswith(LAST_CHECKED)]
    return {"rows": rows, "checked": checked[0] if len(checked) == 1 else None,
            "checked_twice": len(checked) > 1, "lines": lines}


def norm_label(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("`", "")).strip()


def cell_number(s):
    m = re.search(r"\d[\d,]*", s)
    return number(m.group(0)) if m else None


def spec_of(key):
    """(label, unit, source words) for a SPECS or CC_SPECS key."""
    if key in SPECS:
        label, unit, page = SPECS[key][0], SPECS[key][1], SPECS[key][2]
        return label, unit, PAGES[page].rsplit("/", 1)[-1]
    label, unit = CC_SPECS[key]
    return label, unit, None


def doc_row(table, key, old):
    """(row, None) for the one row that holds key, else (None, why). A row holds key when its Limit names key's label
    (or the key itself); without such a row, the one row of key's unit and source whose value is the old one (its
    source names the docs page, or Claude Code for Claude Code's own numbers)."""
    label, unit, page = spec_of(key)
    want = {norm_label(label), norm_label(key)}
    named = [r for r in table["rows"] if norm_label(r["limit"]) in want or "`%s`" % key in r["limit"]]
    if len(named) == 1:
        return named[0], None
    if len(named) > 1:
        return None, "two rows are named %s" % label

    def same_source(r):
        src = r["source"].lower()
        if page:
            return page in src
        return "claude code" in src and "code.claude.com" not in src
    guess = [r for r in table["rows"] if norm_label(r["unit"]) == norm_label(unit) and same_source(r)
             and old is not None and cell_number(r["value"]) == old]
    if len(guess) == 1:
        return guess[0], None
    if len(guess) > 1:
        return None, "two rows could be %s" % label
    return None, "no row for %s" % label


def doc_compare(path, changes):
    """How the doc's table stands against the notice's changes ({key: {old, new}}): {"name", "why" (the doc or its
    table cannot be used, else None), "rows": {key: {"doc": number in the doc or None, "why": None or why the row is
    not usable, "differs": bool}}}."""
    out = {"name": doc_name(path), "path": path, "why": None, "rows": {}}
    text, why = doc_read(path)
    table = doc_table(text) if text is not None else {"why": why}
    if "why" in table:
        out["why"] = (table["why"] if text is None else "%s: %s" % (out["name"], table["why"]))
        return out
    for key, ch in changes.items():
        row, why = doc_row(table, key, ch.get("old"))
        if not row:
            out["rows"][key] = {"doc": None, "why": why, "differs": False}
            continue
        v = cell_number(row["value"])
        new = ch.get("new")
        out["rows"][key] = {"doc": v, "why": None if v is not None else "its row has no number",
                            "differs": new is not None and v != new}
    return out


def doc_plan(path, changes):
    """What Write would do: {"name", "why" (nothing may be written, and why), "rows": [{"key", "label", "unit", "old",
    "new", "line"}], "checked": bool}. A row that cannot be found or matches twice stops the whole write."""
    text, why = doc_read(path)
    if text is None:
        return {"name": doc_name(path), "why": why, "rows": []}
    table = doc_table(text)
    if "why" in table:
        return {"name": doc_name(path), "why": "%s: %s. Nothing was changed." % (doc_name(path), table["why"]),
                "rows": []}
    rows, problems = [], []
    for key in list(SPECS) + list(CC_SPECS):
        ch = changes.get(key)
        if not ch or ch.get("new") is None:
            continue
        row, why = doc_row(table, key, ch.get("old"))
        if not row:
            problems.append(why)
            continue
        v = cell_number(row["value"])
        if v is None:
            problems.append("the row for %s has no number" % spec_of(key)[0])
        elif v != ch["new"]:
            rows.append({"key": key, "label": row["limit"] or spec_of(key)[0], "unit": row["unit"] or spec_of(key)[1],
                         "old": v, "new": ch["new"], "line": row["line"]})
    if len({r["line"] for r in rows}) < len(rows):
        problems.append("two numbers point at one row")
    why = None
    if problems:
        why = "%s: %s. Nothing was changed." % (doc_name(path), "; ".join(problems))
    elif not rows:
        why = "%s already holds these numbers." % doc_name(path)
    return {"name": doc_name(path), "why": why, "rows": [] if why else rows,
            "checked": table["checked"] is not None}


def with_value(line, cell, new):
    """The line with the number in its Value cell replaced by new (thousands commas kept when the old had them),
    everything else on the line as it was."""
    text, a, b = cell
    seg = line[a:b]
    m = re.search(r"\d[\d,]*", seg)
    fmt = format(new, ",") if "," in m.group(0) else str(new)
    return line[:a] + seg[:m.start()] + fmt + seg[m.end():] + line[b:]


def checked_line(line, today, version=None):
    """The Last checked line with today's date in place of its date (or as its text when it has none), and the
    Claude Code version in place of the one it names, if it names one; its line end kept."""
    body = line.rstrip("\r\n")
    end = line[len(body):]
    if re.search(r"\d{4}-\d{2}-\d{2}", body):
        body = re.sub(r"\d{4}-\d{2}-\d{2}", today, body, count=1)
    else:
        lead = body[:body.index(LAST_CHECKED) + len(LAST_CHECKED)]
        body = lead + " " + today
    if version:
        body = re.sub(r"(Claude Code (?:v)?)\d+\.\d+\.\d+", lambda m: m.group(1) + version, body, count=1)
    return body + end


def doc_save(path, text):
    """The file written whole as bytes, so nothing but the changed characters differs (line ends, a BOM kept)."""
    tmp = path + ".claude-plus-tmp"
    with open(tmp, "wb") as f:
        f.write(text.encode("utf-8"))
    os.replace(tmp, path)


def git(folder, *args, run=None):
    import subprocess
    return (run or subprocess.run)(["git", "-C", folder] + list(args), capture_output=True, text=True,
                                   timeout=GIT_WAIT, stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def git_state(path, run=None):
    """("none", None) outside a repo; ("clean", None) tracked with no change of the person's own; ("dirty", why)
    otherwise (changed but not committed, or not tracked)."""
    folder = os.path.dirname(os.path.abspath(path))
    try:
        r = git(folder, "rev-parse", "--show-toplevel", run=run)
    except Exception:  # no git, or it did not answer
        return "none", None
    if r.returncode != 0:
        return "none", None
    name = os.path.basename(path)
    if git(folder, "ls-files", "--error-unmatch", "--", name, run=run).returncode != 0:
        return "dirty", "%s is not tracked in its git repo" % name
    if git(folder, "diff", "--quiet", "HEAD", "--", name, run=run).returncode != 0:
        return "dirty", "%s had changes of your own not yet committed" % name
    return "clean", None


def git_commit(path, message, run=None):
    """Commits only that file (its other staged files left as they were). (True, short id) or (False, why)."""
    folder = os.path.dirname(os.path.abspath(path))
    name = os.path.basename(path)
    try:
        r = git(folder, "commit", "--only", "-m", message, "--", name, run=run)
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or "git commit failed").strip().splitlines()[-1][:200]
        h = git(folder, "rev-parse", "--short", "HEAD", run=run)
        return True, h.stdout.strip()
    except Exception as e:
        return False, repr(e)[:200]


def doc_write(path, changes, today, version=None, run=None):
    """Write: the plan made again from the file as it is now, only its Value cells and the Last checked line rewritten,
    then the one file committed when its repo allows. {"ok": bool, "t": what to say, "rows": what was written}."""
    plan = doc_plan(path, changes)
    if plan["why"]:
        return {"ok": False, "t": plan["why"], "rows": []}
    text, why = doc_read(path)
    if text is None:
        return {"ok": False, "t": why, "rows": []}
    table = doc_table(text)
    lines = table["lines"]
    state, dirty = git_state(path, run=run)
    for r in plan["rows"]:
        row = next(x for x in table["rows"] if x["line"] == r["line"])
        lines[r["line"]] = with_value(lines[r["line"]], row["cells"][1], r["new"])
    if table["checked"] is not None:
        lines[table["checked"]] = checked_line(lines[table["checked"]], today, version)
    try:
        doc_save(path, "".join(lines))
    except OSError as e:
        return {"ok": False, "t": "%s could not be written (%s). Nothing was changed." %
                (plan["name"], e.strerror or e), "rows": []}
    said = "; ".join("%s %s → %s" % (r["label"], format(r["old"], ","), format(r["new"], ",")) for r in plan["rows"])
    t = "Written to %s: %s%s." % (plan["name"], said,
                                   "" if table["checked"] is not None else " (no Last checked line to update)")
    if state == "clean":
        ok, got = git_commit(path, "%s: %s" % (plan["name"], said.replace("→", "->")), run=run)
        t += " Committed %s." % got if ok else " Not committed: %s." % got
    elif state == "dirty":
        t += " Not committed: %s." % dirty
    return {"ok": True, "t": t, "rows": plan["rows"]}


def doc_touch(path, today, version=None, run=None):
    """After a check that found nothing new: only the Last checked line rewritten (when the doc and its table and that
    line are there and the date differs), and committed alone when its repo is clean. Returns what was done, for the
    log, or None."""
    text, why = doc_read(path)
    if text is None:
        return None
    table = doc_table(text)
    if "why" in table or table["checked"] is None:
        return None
    lines = table["lines"]
    new = checked_line(lines[table["checked"]], today, version)
    if new == lines[table["checked"]]:
        return None
    state, _ = git_state(path, run=run)
    lines[table["checked"]] = new
    doc_save(path, "".join(lines))
    done = "Last checked written in %s" % doc_name(path)
    if state == "clean":
        ok, got = git_commit(path, "%s: last checked %s" % (doc_name(path), today), run=run)
        done += "; committed %s" % got if ok else "; not committed: %s" % got
    return done


def doc_view(view, st, path):
    """The notice's view with the doc's side added: each row's "doc" line where the doc differs from the new number
    ("md-limits.md says 25,000; Claude Code now uses 30,000") or its row cannot be used, and "doc" {"name", "why",
    "update"} (update: a row differs; Update then shows the rows, or why nothing may be written). The view
    unchanged without a path."""
    if not view or not path:
        return view
    changes = (st.get("notice") or {}).get("changes") or {}
    cmp = doc_compare(path, changes)
    name = cmp["name"]
    for r in view["rows"]:
        d = cmp["rows"].get(r["key"])
        if not d or cmp["why"]:
            continue
        if d["why"]:
            r["doc"] = "%s: %s" % (name, d["why"])
        elif d["differs"]:
            who = "Claude Code now uses" if r["key"] in CC_SPECS else "its page now says"
            r["doc"] = "%s says %s; %s %s" % (name, format(d["doc"], ","), who, format(r["new"], ","))
    update = not cmp["why"] and any(d["differs"] for d in cmp["rows"].values())
    view["doc"] = {"name": name, "why": cmp["why"], "update": update}
    return view
