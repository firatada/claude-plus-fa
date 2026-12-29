# PreToolUse hook on PowerShell: a command Claude Code would stop on to ask the user, even with permission prompts
# bypassed, goes back to Claude first with "write the full path", so nobody has to answer.
#
# Claude Code (2.1.348 and later) asks about a command for Windows PowerShell 5.1 whose text, quoted text and comments
# too, holds both a .. path and something PowerShell may read as a type. DOTS and TYPES are its own conditions, read
# from the installed Claude Code 2.1.353 and checked against it on over 200 commands (memory/full-path.md).
#
#   if the command holds both, and PowerShell 7 is not installed (Claude Code then uses it and never asks),
#   and this Claude Code is not known to be older than FIRST:
#       if this command was refused TWICE in this session, or BURST refusals fell in the last BURST_S seconds: pass
#       else: refuse, naming both parts and the full path as the way out
#
# The Bash tool is left alone: Claude Code does not ask there, not even for powershell -Command "...".
# Off with "full_paths": false in ~/.claude/claude-plus.local.json (the panel's settings view), read at every call.
# Any error: the call passes, and Claude Code asks as it would without this hook.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import hashlib, json, os, re, shutil, sys, time

HOME = os.path.expanduser("~")
CONFIG = os.path.join(HOME, ".claude", "claude-plus.local.json")
STATE = os.path.join(HOME, ".claude", "state", "context")  # <session_id>.full-path: "<time> <command's hash>" a refusal
FIRST = (2, 1, 348)       # the first Claude Code that asks
TWICE = 2                 # refusals of one command in a session; after that it passes
BURST, BURST_S = 12, 120  # refusals of commands that keep changing, in that many seconds; after that they pass
TAIL = 256 * 1024         # how much of the transcript's end is read for Claude Code's version

# a .. path, looked for with quotes and backticks taken out; \u...; and %2e are escapes that can spell one
DOTS = re.compile(r"\.\.[\s\u0085\u180e]*[/\\]|\\u[\da-f]*;|%2e", re.I)
# what cannot stand in a type's name, so [a-b, c] and ["a", "b"] are not types
NOT_NAME = r"""\[\],$(){}'"=;|&<>@%!~*?^/:\-\u2018-\u201f"""
TYPES = re.compile(
    r"\[(?!\s*[\[,\d.\\+])[^%s]*(?:\[(?:[^\[\]]|\[[^\[\]]*\])*\][^%s]*)*,"  # [a, b], [a[b], c]
    r"|configuration[\s`\x80-\uffff]*[$@]?[(<#]"                          # configuration (
    r"|configuration(?! *[|=])[^A-Z.{][^{]*\{"                            # configuration A {, "configuration": {
    r"|dscproperty|dscresource|#requires"
    r"|using[\s`\x80-\uffff]+(?:module|assembly)" % (NOT_NAME, NOT_NAME), re.I)

REASON = ("Not run: Claude Code would stop and ask the user about this command, because it has a .. path (%s) and text "
          "that Windows PowerShell may read as a type (%s). Write the full path in place of the .. and run it again. "
          "Quoted text and comments count too: where the .. is not a path, reword that text, or write it to a file "
          "with the Write tool and use the file.")


def short(text):
    text = " ".join(text.split())
    return text if len(text) <= 40 else text[:39] + "…"


def found(command):
    """(the .. path, the type-like text) Claude Code would ask about in this command, or None."""
    kind = TYPES.search(command)
    dots = kind and DOTS.search(re.sub(r"['\"`]", "", command))
    if not dots:
        return None
    text = dots.string
    start = max(re.search(r"\S*$", text[:dots.start()]).start(), dots.start() - 20)
    return short(text[start:dots.end()] + re.match(r"\S*", text[dots.end():]).group()), short(kind.group())


def is_on():
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            data = json.load(f)
        return not (isinstance(data, dict) and data.get("full_paths") is False)
    except (OSError, ValueError):
        return True


def has_pwsh():
    """PowerShell 7 where Claude Code looks for it: its PowerShell tool then runs that, and the question never comes."""
    base = os.path.join(os.environ.get("ProgramFiles") or r"C:\Program Files", "PowerShell")
    return bool(shutil.which("pwsh")) or any(os.path.exists(os.path.join(base, v, "pwsh.exe")) for v in ("7", "7-preview"))


def too_old(transcript):
    """True when the session's transcript names a Claude Code older than FIRST; not known: False."""
    try:
        with open(transcript, "rb") as f:
            f.seek(max(0, os.path.getsize(transcript) - TAIL))
            lines = f.read().split(b"\n")
    except (OSError, TypeError, ValueError):
        return False
    for line in reversed(lines):
        if b'"version"' in line:
            try:
                return tuple(int(n) for n in json.loads(line)["version"].split(".")[:3]) < FIRST
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return False


def may_refuse(session, command):
    """Counts this refusal in, unless the command had its two or refusals keep coming; False: let it through (also
    when the count cannot be kept, so nothing is ever refused for ever)."""
    path = os.path.join(STATE, re.sub(r"[^\w.-]", "_", session) + ".full-path")
    mark, now = hashlib.sha256(command.encode("utf-8", "replace")).hexdigest()[:16], int(time.time())
    try:
        try:
            with open(path, encoding="ascii") as f:
                past = [line.split() for line in f if len(line.split()) == 2]
        except FileNotFoundError:
            past = []
        if sum(m == mark for _, m in past) >= TWICE or sum(now - int(t) < BURST_S for t, _ in past) >= BURST:
            return False
        os.makedirs(STATE, exist_ok=True)
        with open(path, "a", encoding="ascii") as f:
            f.write("%d %s\n" % (now, mark))
        return True
    except (OSError, ValueError):
        return False


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    if data.get("tool_name") != "PowerShell":
        return
    command = (data.get("tool_input") or {}).get("command") or ""
    parts = found(command)
    if not parts or not is_on() or has_pwsh() or too_old(data.get("transcript_path")):
        return
    if may_refuse(data.get("session_id") or "unknown", command):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": REASON % parts}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a guard is never worth breaking a tool call for
    sys.exit(0)
