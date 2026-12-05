# PostToolUse hook: warns when a project's memory.md, or a file under its memory/ folder, passes
# the budget (budget(): characters and lines), so one Read still returns it whole. It only measures
# and reminds: it prints the clean-up order and the memory.md rules into Claude's context and never
# blocks. Files under ~/.claude are skipped (Claude Code's own auto-memory lives there).
#
# The budget follows Claude Code's own Read limits as Field Agents last found them (agent-panel-limits.py
# writes LIMITS; Claude Code's CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS, when set, wins): characters =
# tokens x CHARS_PER_TOKEN, at most the whole-file size limit / BYTES_PER_CHAR, rounded down to a
# thousand; lines = Read's lines per call. Nothing stored: BUDGET characters and LINES lines.
#
# With "limits_doc" in ~/.claude/claude-plus.local.json (the person's own doc of Claude Code's limits), the clean-up
# order gives way to a pointer at that doc's section SPLITTING.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import json, os, re, sys, time

BUDGET = 50_000
LINES = 2_000
CHARS_PER_TOKEN = 2   # measured 2.6 to 3.0 characters a token in our text; 2 keeps about a quarter as margin
BYTES_PER_CHAR = 2
LIMITS = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "limits.json")
CONFIG = os.path.join(os.path.expanduser("~"), ".claude", "claude-plus.local.json")
SPLITTING = "Splitting an md that does not fit one read"  # the section of the person's limits doc the warning names
HOME_CLAUDE = os.path.normcase(os.path.abspath(os.path.expanduser("~/.claude")))

def budget(env=None, path=LIMITS):
    """(characters, lines) a memory file may hold so one Read returns it whole (the arithmetic is
    agent-panel-limits.py budget_of()'s; tools/test-limits.py checks they agree)."""
    try:
        with open(path, encoding="utf-8") as f:
            values = json.load(f).get("values") or {}
    except (OSError, ValueError, AttributeError):
        values = {}

    def val(k):
        v = values.get(k) if isinstance(values, dict) else None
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
    """How to bring a file under: a pointer to the limits doc's splitting steps when the person keeps one, else ORDER."""
    if doc:
        return "Before going on, bring it under: see %s § %s." % (doc, SPLITTING)
    return ORDER


def is_budgeted(path):
    p = os.path.normcase(os.path.abspath(path))
    if p.startswith(HOME_CLAUDE + os.sep):
        return False
    name = os.path.basename(p)
    if name == "memory.md":
        return True
    return name.endswith(".md") and os.path.basename(os.path.dirname(p)) == "memory"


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


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    over, seen, chars, lines = [], set(), None, None
    for p in candidates(data):
        key = os.path.normcase(os.path.abspath(p))
        if key in seen or not is_budgeted(p):
            continue
        seen.add(key)
        n = size(p)
        if n is None:
            continue
        if chars is None:
            chars, lines = budget()
        if n[0] > chars:
            over.append("%s is %s characters, over the %s budget" % (p, format(n[0], ","), format(chars, ",")))
        elif n[1] > lines:
            over.append("%s has %s lines, over the %s lines one Read returns" % (p, format(n[1], ","), format(lines, ",")))
    if not over:
        return
    msg = "memory.md budget: %s. %s %s" % ("; ".join(over), steps(limits_doc()), rules(chars))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder, never a blocker
    sys.exit(0)
