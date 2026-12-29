# Context safety net: nothing learned in a session is lost to auto-compaction.
# One script, four hook modes, picked by the first argument:
#
#   stop        Stop hook. Once per climb past WARN_AT %, exit 2 so Claude keeps
#               going and runs the context-warning steps. Re-arms once the window
#               has been compacted (usage back under REARM_BELOW %).
#   precompact  PreCompact hook. Stdout is appended to the compaction instructions.
#   resumed     SessionStart hook, matcher "compact".
#   started     SessionStart hook, matcher "startup|clear". If the project has a
#               handoff.md, tells Claude to read it and memory.md (and, when the project has a
#               memory/ folder, the topic file it works on) before working.
#               (--resume needs nothing: the conversation itself comes back.)
#   resumed and started also delete md-children.py's record of the child files it named in that
#   session, so the first read after a compaction or a /clear names them again.
#   Both answer in JSON: systemMessage is shown to the user (which files will be read),
#   additionalContext goes to Claude (read them, then name what was read).
#
# The usage figure comes from statusline.py, which writes it per session; Claude
# itself never sees the gauge.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import json, os, sys, time

WARN_AT = 90      # auto-compaction measured at about 96.7 % of a 1M window
REARM_BELOW = 50  # after compaction usage drops to a few percent
STATE = os.path.join(os.path.expanduser("~"), ".claude", "state", "context")

CONFIG = os.path.join(os.path.expanduser("~"), ".claude", "claude-plus.local.json")

# The built-in steps. Someone who keeps their own procedure (for example in their
# CLAUDE.md) points at it instead with {"rule": "<where it lives>"} in CONFIG; the
# installer never writes that file, so an update cannot overwrite it.
WARN_STEPS = (
    "write everything down, because auto-compaction is close and only a summary survives it: "
    "commit the work that is verified, never half-done work; update the current state only "
    "(current state, new files, commands, open questions) in the file that holds each fact, the "
    "project's memory.md or its memory/<topic>.md, each fact on one line rewritten in place, never "
    "decisions or history; write each attempt not yet "
    "written down, with its result, to trials.md in that attempt's folder (or the project root); "
    "write the decisions taken and their reasons to the project's own decisions doc if it has "
    "one, else to the decision timeline in handoff.md; write handoff.md in the project root "
    "(goal, current focus, decision timeline, abandoned approaches, work in flight, the exact "
    "next step; link memory.md, never copy it); commit those documents; tell the user a new "
    "session can start from handoff.md")
RESUME_STEPS = (
    "check git log for commits made after memory.md (or the memory/<topic>.md files) was last "
    "updated and write down what they left out, each fact in the file that holds it, then write down every decision, dead end and trap the summary holds that no "
    "document does, the attempts it holds with their results in trials.md")

# The memory.md rules in short, for someone with no CLAUDE.md of their own that states them. The
# same words close memory-budget.py's warning (tools/test-memory-budget.py checks they match); the
# character budget in them is memory-budget.py's budget() (Claude Code's Read limit as last found),
# read through rules_now(); RULES is the text with the default budget, used when that file is missing.
RULES = (
    "How memory.md works: it holds what is true now, one fact on one line in one place, under fixed "
    "topic headings; no dated narrative, no list of attempts. A change rewrites the line the new fact "
    "replaces and removes the old value everywhere; it never appends. What leaves memory.md goes "
    "somewhere first: attempts with their results to trials.md, lessons that outlive the project out "
    "of the project. Files under memory/ follow the same rules. Each file stays under 50,000 "
    "characters, so one Read returns it whole. Claude Code's own auto-memory "
    "(~/.claude/projects/<folder>/memory/) is separate: it is about the person and how they work, "
    "never a project fact.")


def rules_now():
    """RULES with the budget memory-budget.py (beside this file) computes now; RULES when it cannot."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "memory_budget", os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory-budget.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.rules(mod.budget()[0])
    except Exception:
        return RULES


def own_rule():
    """The user's own procedure, from CONFIG, or None for the built-in steps."""
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f).get("rule") or None
    except (OSError, ValueError, AttributeError):
        return None


def stop(data):
    if data.get("stop_hook_active"):  # already continuing because of a Stop hook
        return 0
    sid = data.get("session_id") or ""
    try:
        pct = json.load(open(os.path.join(STATE, sid + ".json")))["used_percentage"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    flag = os.path.join(STATE, sid + ".warned")
    if pct is None:
        return 0
    if pct < REARM_BELOW and os.path.exists(flag):
        os.remove(flag)
        return 0
    if pct < WARN_AT or os.path.exists(flag):
        return 0
    open(flag, "w").close()
    rule = own_rule()
    steps = ("run the \"on a context warning from the hook\" steps in %s" % rule) if rule else WARN_STEPS
    sys.stderr.write("Context window is at %d %%. Before anything else, %s, then continue the work.%s"
                     % (pct, steps, "" if rule else " " + rules_now()))
    return 2


def precompact(data):
    print("Preserve in the summary: every decision and its reason, approaches tried and "
          "abandoned and why, files being edited and their state, open questions, and the "
          "exact next step. Name files by path.")
    return 0


def find_handoff_dir(cwd):
    """The nearest folder at or above cwd holding handoff.md, not climbing past the git root."""
    d = cwd
    while True:
        if os.path.isfile(os.path.join(d, "handoff.md")):
            return d
        parent = os.path.dirname(d)
        if os.path.exists(os.path.join(d, ".git")) or parent == d:
            return None
        d = parent


TOPIC = " and, for the topic you work on, its file under memory/ whole"
TOPIC_USER = ", and the memory/ file of the topic it works on"


def project_docs(data):
    """('handoff.md and memory.md in <dir>', 'last written ... (today)', [full paths], has memory/), or None."""
    root = find_handoff_dir(data.get("cwd") or os.getcwd())
    if not root:
        return None
    written = os.path.getmtime(os.path.join(root, "handoff.md"))
    days = int((time.time() - written) // 86400)
    age = "today" if days == 0 else "1 day ago" if days == 1 else "%d days ago" % days
    names = ["handoff.md"] + (["memory.md"] if os.path.isfile(os.path.join(root, "memory.md")) else [])
    return ("%s in %s" % (" and ".join(names), root),
            "last written %s (%s)" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(written)), age),
            [os.path.join(root, n) for n in names],
            os.path.isdir(os.path.join(root, "memory")))


NAME_THEM = (" Then, before anything else, tell the user in one line which files you read, by full "
             "path, or that you read none.")


def answer(to_user, to_claude):
    """SessionStart JSON: systemMessage is shown to the user, additionalContext goes to Claude."""
    print(json.dumps({"systemMessage": to_user,
                      "hookSpecificOutput": {"hookEventName": "SessionStart",
                                             "additionalContext": to_claude}}))


def forget_children(data):
    """md-children.py names a doc's child files once per session; after a compaction or a /clear the context no
    longer holds what it said, so its record for the session goes and the next read names them again."""
    sid = data.get("session_id") or ""
    if sid:
        try:
            os.remove(os.path.join(STATE, "".join(c if c.isalnum() or c in "_.-" else "_" for c in sid)
                                   + ".children.json"))
        except OSError:
            pass


def resumed(data):
    forget_children(data)
    docs = project_docs(data)
    read = ("read %s%s (handoff.md %s), because the summary is short and the documents are the "
            "full record, then " % (docs[0], TOPIC if docs[3] else "", docs[1])) if docs else ""
    if docs:
        to_user = ("claude-plus-fa: after compaction Claude reads " + ", ".join(docs[2])
                   + (TOPIC_USER if docs[3] else ""))
    else:
        to_user = ("claude-plus-fa: after compaction no handoff.md was found above %s; Claude runs the "
                   "resume steps only" % (data.get("cwd") or os.getcwd()))
    rule = own_rule()
    steps = ("run the \"on resuming a session that opens with a summary\" steps in %s" % rule
             if rule else RESUME_STEPS)
    answer(to_user, "This session continues from a compaction summary. Before continuing, %s%s.%s"
           % (read, steps, NAME_THEM))
    return 0


def started(data):
    forget_children(data)
    docs = project_docs(data)
    if docs:
        answer("claude-plus-fa: this project has a handoff.md (%s); Claude reads %s first%s"
               % (docs[1], ", ".join(docs[2]), TOPIC_USER if docs[3] else ""),
               "This project has a handoff.md, %s. Before the first task, read %s%s to see where the "
               "previous session stopped. Check git log for commits made after it.%s"
               % (docs[1], docs[0], TOPIC if docs[3] else "", NAME_THEM))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    handler = {"stop": stop, "precompact": precompact, "resumed": resumed,
               "started": started}.get(mode)
    sys.exit(handler(json.load(sys.stdin)) if handler else 0)
