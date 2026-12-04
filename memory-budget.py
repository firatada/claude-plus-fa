# PostToolUse hook: warns when a project's memory.md, or a file under its memory/ folder, passes
# BUDGET characters, so one Read still returns it whole. It only measures and reminds: it prints
# the clean-up order and the memory.md rules into Claude's context and never blocks.
# Files under ~/.claude are skipped (Claude Code's own auto-memory lives there).
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import json, os, re, sys, time

BUDGET = 50_000
HOME_CLAUDE = os.path.normcase(os.path.abspath(os.path.expanduser("~/.claude")))

# The same words close context-guard.py's 90 % warning (tools/test-memory-budget.py checks they match).
RULES = (
    "How memory.md works: it holds what is true now, one fact on one line in one place, under fixed "
    "topic headings; no dated narrative, no list of attempts. A change rewrites the line the new fact "
    "replaces and removes the old value everywhere; it never appends. What leaves memory.md goes "
    "somewhere first: attempts with their results to trials.md, lessons that outlive the project out "
    "of the project. Files under memory/ follow the same rules. Each file stays under 50,000 "
    "characters, so one Read returns it whole. Claude Code's own auto-memory "
    "(~/.claude/projects/<folder>/memory/) is separate: it is about the person and how they work, "
    "never a project fact.")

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


def is_budgeted(path):
    p = os.path.normcase(os.path.abspath(path))
    if p.startswith(HOME_CLAUDE + os.sep):
        return False
    name = os.path.basename(p)
    if name == "memory.md":
        return True
    return name.endswith(".md") and os.path.basename(os.path.dirname(p)) == "memory"


def size(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return len(f.read())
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
    over, seen = [], set()
    for p in candidates(data):
        key = os.path.normcase(os.path.abspath(p))
        if key in seen or not is_budgeted(p):
            continue
        seen.add(key)
        n = size(p)
        if n is not None and n > BUDGET:
            over.append("%s is %s characters" % (p, format(n, ",")))
    if not over:
        return
    msg = "memory.md budget: %s, over the %s budget. %s %s" % ("; ".join(over), format(BUDGET, ","), ORDER, RULES)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder, never a blocker
    sys.exit(0)
