# PostToolUse hook: warns when an .md written passes the budget (budget(): characters and lines), so one
# Read still returns it whole, and when a CLAUDE.md passes Claude Code's recommended length
# (claude_md_lines()). It only measures and reminds, into Claude's context, and never blocks:
#   - a project's memory.md, or a file under its memory/ folder: the clean-up order and the memory.md
#     rules, on every write past the budget;
#   - any other .md: plan its split, show the user the plan and wait for a yes; once per file per session;
#   - a file named CLAUDE.md: plan moving the rules that apply only to one kind of task to on-demand mds,
#     show the plan and wait for a yes; once per file per session.
# Files under ~/.claude are skipped (Claude Code's own auto-memory lives there), except ~/.claude/CLAUDE.md.
# "Once per session" is kept in ~/.claude/state/md-budget/<session_id>.json (the paths warned about).
#
# The budget follows Claude Code's own Read limits as Field Agents last found them (agent-panel-limits.py
# writes LIMITS; Claude Code's CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS, when set, wins): characters =
# tokens x CHARS_PER_TOKEN, at most the whole-file size limit / BYTES_PER_CHAR, rounded down to a
# thousand; lines = Read's lines per call. Nothing stored: BUDGET characters and LINES lines.
#
# With "limits_doc" in ~/.claude/claude-plus.local.json (the person's own doc of Claude Code's limits), the steps
# give way to a pointer at that doc's section: MEMORY_SECTION for memory files, SPLITTING for the others.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import json, os, re, sys, time

BUDGET = 50_000
LINES = 2_000
CHARS_PER_TOKEN = 2   # measured 2.6 to 3.0 characters a token in our text; 2 keeps about a quarter as margin
BYTES_PER_CHAR = 2
LIMITS = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "limits.json")
CONFIG = os.path.join(os.path.expanduser("~"), ".claude", "claude-plus.local.json")
CLAUDE_MD_LINES = 200  # Claude Code's recommended CLAUDE.md length when the watch has stored none
SPLITTING = "Splitting an md that does not fit one read"  # the sections of the person's limits doc the warning names
MEMORY_SECTION = "memory.md over budget"
HOME_CLAUDE = os.path.normcase(os.path.abspath(os.path.expanduser("~/.claude")))
GLOBAL_CLAUDE_MD = os.path.join(HOME_CLAUDE, os.path.normcase("CLAUDE.md"))
STATE = os.path.join(os.path.expanduser("~"), ".claude", "state", "md-budget")
KEEP_DAYS = 7  # a session's record of files warned about is removed after this many days untouched

def stored(path=LIMITS):
    """A getter for the size-limit watch's stored numbers: val(key) is the positive int stored, else None."""
    try:
        with open(path, encoding="utf-8") as f:
            values = json.load(f).get("values") or {}
    except (OSError, ValueError, AttributeError):
        values = {}

    def val(k):
        v = values.get(k) if isinstance(values, dict) else None
        n = v.get("value") if isinstance(v, dict) else None
        return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None
    return val


def claude_md_lines(path=LIMITS):
    """Claude Code's recommended CLAUDE.md length as the watch last found it, else CLAUDE_MD_LINES."""
    return stored(path)("claude_md_lines") or CLAUDE_MD_LINES


def budget(env=None, path=LIMITS):
    """(characters, lines) an md read on demand may hold so one Read returns it whole (the arithmetic is
    agent-panel-limits.py budget_of()'s; tools/test-limits.py checks they agree)."""
    val = stored(path)
    env = os.environ if env is None else env
    try:
        tokens = int(env.get("CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS") or 0)
    except ValueError:
        tokens = 0
    tokens = tokens if tokens > 0 else val("cc_read_tokens") or val("read_tokens")
    kb = val("cc_read_kb") or val("read_file_kb")
    if not tokens:
        chars = BUDGET
    else:
        chars = tokens * CHARS_PER_TOKEN
        if kb:
            chars = min(chars, kb * 1024 // BYTES_PER_CHAR)
        chars = max(1000, chars // 1000 * 1000)
    return chars, val("cc_read_lines") or LINES


def rules(chars=BUDGET):
    """The memory.md rules in short. The same words close context-guard.py's 90 % warning
    (tools/test-memory-budget.py checks they match)."""
    return (
        "How memory.md works: it holds what is true now, one fact on one line in one place, under fixed "
        "topic headings; no dated narrative, no list of attempts. A change rewrites the line the new fact "
        "replaces and removes the old value everywhere; it never appends. What leaves memory.md goes "
        "somewhere first: attempts with their results to trials.md, lessons that outlive the project out "
        "of the project. Files under memory/ follow the same rules. Each file stays under %s "
        "characters, so one Read returns it whole. Claude Code's own auto-memory "
        "(~/.claude/projects/<folder>/memory/) is separate: it is about the person and how they work, "
        "never a project fact." % format(chars, ","))


RULES = rules()

ORDER = (
    "Before going on, bring it under, in this order: delete lines a newer line replaces or that "
    "repeat one; move attempts and dated narrative to that folder's trials.md; move lessons that "
    "outlive the project out of the project; delete what the code states whole, keeping one line "
    "saying where in the code. Only if it still does not fit, move the largest topic heading whole "
    "to memory/<topic>.md, opening with a Parent: line and a ## Scope section, and leave one line in "
    "memory.md with what it holds and its link. On the first split, memory.md says it is an index "
    "(before changing or answering anything about a topic, open that topic's file and read it whole; "
    "a new fact goes into its topic file, never into memory.md), and the project's CLAUDE.md, where "
    "it points at memory.md, says the same: read it before any change and before answering any "
    "question.")


def limits_doc(path=CONFIG):
    """The person's own limits doc ("limits_doc" in claude-plus.local.json), or None."""
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f).get("limits_doc")
    except (OSError, ValueError, AttributeError):
        return None
    return os.path.expanduser(v.strip()) if isinstance(v, str) and v.strip() else None


def steps(doc=None):
    """How to bring a memory file under: a pointer to the limits doc's memory.md steps when the person keeps one,
    else ORDER."""
    if doc:
        return "Before going on, bring it under: see %s § %s." % (doc, MEMORY_SECTION)
    return ORDER


def split_steps(doc=None):
    """What to do about any other md past the budget: plan the split, show it, wait for a yes."""
    if doc:
        return ("Open %s § %s and follow it: plan the split (each topic group to an existing md whose ## Scope "
                "covers it, or to a new child md), show the user the plan and wait for a yes; nothing moves "
                "before it." % (doc, SPLITTING))
    return ("Before going on, plan its split: group its sections by topic; each group goes whole to an existing "
            "md whose ## Scope covers it, or to a new child md opening with a Parent: line and a ## Scope "
            "section, and the file keeps one line per moved group saying when to open its md. Show the user "
            "the plan (each group, where it goes, the sizes after) and wait for a yes; nothing moves before it.")


def claude_steps(doc=None):
    """What to do about a CLAUDE.md past the recommended length."""
    text = ("Find the rules that apply only to one kind of task; plan moving each to the on-demand md whose "
            "## Scope covers it (or a new one), leaving one line in the CLAUDE.md saying when to open it. Show "
            "the user the plan and wait for a yes; nothing moves before it.")
    return text + (" The steps: %s § %s." % (doc, SPLITTING) if doc else "")


def kind(path):
    """"memory" (a project's memory.md or memory/*.md), "claude" (a CLAUDE.md), "md" (any other .md) or None
    (not an md, or under ~/.claude other than ~/.claude/CLAUDE.md)."""
    p = os.path.normcase(os.path.abspath(path))
    name = os.path.basename(p)
    if not name.lower().endswith(".md"):
        return None
    if p.startswith(HOME_CLAUDE + os.sep):
        return "claude" if p == GLOBAL_CLAUDE_MD else None
    if name.lower() == "claude.md":
        return "claude"
    if name == "memory.md" or os.path.basename(os.path.dirname(p)) == "memory":
        return "memory"
    return "md"


def seen_file(sid):
    return os.path.join(STATE, re.sub(r"[^\w.-]", "_", sid) + ".json")


def first_time(sid, key):
    """True when this session has not been warned about `key` yet (and records it). No session id: always True."""
    if not sid:
        return True
    p = seen_file(sid)
    try:
        with open(p, encoding="utf-8") as f:
            seen = json.load(f)
        if not isinstance(seen, list):
            seen = []
    except (OSError, ValueError):
        seen = None
    if seen is not None and key in seen:
        return False
    try:
        os.makedirs(STATE, exist_ok=True)
        if seen is None:  # a new session: remove the records of sessions long gone
            old = time.time() - KEEP_DAYS * 86400
            for name in os.listdir(STATE):
                q = os.path.join(STATE, name)
                if name.endswith(".json") and os.path.getmtime(q) < old:
                    os.remove(q)
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump((seen or []) + [key], f)
        os.replace(tmp, p)
    except OSError:
        pass
    return True


def size(path):
    """(characters, lines) of the file, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        return len(text), len(text.splitlines())
    except OSError:
        return None


def candidates(data):
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    if tool in ("Edit", "Write", "MultiEdit"):
        fp = ti.get("file_path")
        return [fp] if fp else []
    if tool in ("Bash", "PowerShell"):
        cmd = ti.get("command") or ""
        if "memory" not in cmd:
            return []
        found = []
        for m in re.finditer(r"[^\s\"'`|;&<>()]*memory(?:\.md|[\\/][^\s\"'`|;&<>()]+\.md)", cmd):
            p = m.group(0)
            found.append(p if os.path.isabs(p) else os.path.join(cwd, p))
        found.append(os.path.join(cwd, "memory.md"))
        # a shell command may only have read the file: check only files changed just now
        now = time.time()
        return [p for p in found if os.path.exists(p) and now - os.path.getmtime(p) < 60]
    return []


def over(p, n, chars, lines):
    """Why the file does not fit one read, or None."""
    if n[0] > chars:
        return "%s is %s characters, over the %s budget" % (p, format(n[0], ","), format(chars, ","))
    if n[1] > lines:
        return "%s has %s lines, over the %s lines one Read returns" % (p, format(n[1], ","), format(lines, ","))
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    sid = str(data.get("session_id") or "")
    memory, other, claude, seen, chars, lines = [], [], [], set(), None, None
    for p in candidates(data):
        key = os.path.normcase(os.path.abspath(p))
        k = kind(p)
        if key in seen or not k:
            continue
        seen.add(key)
        n = size(p)
        if n is None:
            continue
        if k == "claude":
            limit = claude_md_lines()
            if n[1] > limit and first_time(sid, key):
                claude.append("%s has %s lines, past the %s lines Claude Code recommends for a CLAUDE.md"
                              % (p, format(n[1], ","), format(limit, ",")))
            continue
        if chars is None:
            chars, lines = budget()
        why = over(p, n, chars, lines)
        if not why:
            continue
        if k == "memory":
            memory.append(why)
        elif first_time(sid, key):
            other.append(why)
    if not (memory or other or claude):
        return
    doc = limits_doc()
    parts = []
    if memory:
        parts.append("memory.md budget: %s. %s %s" % ("; ".join(memory), steps(doc), rules(chars)))
    if other:
        parts.append("md size: %s; this file no longer fits one read. %s" % ("; ".join(other), split_steps(doc)))
    if claude:
        parts.append("CLAUDE.md length: %s. %s" % ("; ".join(claude), claude_steps(doc)))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": " ".join(parts)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder, never a blocker
    sys.exit(0)
