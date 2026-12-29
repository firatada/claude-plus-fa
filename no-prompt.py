# Claude Code's safety-check questions, sent back to Claude instead of to the user. With permission prompts bypassed
# (--dangerously-skip-permissions), Claude Code still stops and asks the user about some commands: an rm on a path
# held in a variable, an rm -r of a command's output, a removal of the working folder, and more (memory/no-prompt.md).
# This one hook, registered twice, refuses such a command first and tells Claude how to rewrite it:
#
#   PreToolUse on Bash (no question ever drawn): the two checks measured on Claude Code 2.1.355, matched as it does
#       - rm or rmdir on "$VAR"/<a wildcard, a quote, another expansion, or nothing>  -> "${VAR:?}" or a literal path
#       - rm -r whose target is only a command substitution, $(...) or `...`       -> run it first, remove its paths
#   PermissionRequest on Bash and PowerShell (fires only when Claude Code is about to ask; in a terminal the question
#   shows for about a second and closes by itself): every other question, in bypass permissions mode, in a session
#   somebody runs (never claude -p or an SDK run: there Claude Code already refuses with its own reason)
#
#   in both: if this command was refused TWICE in this session, or BURST refusals fell in the last BURST_S seconds:
#            pass, so the question reaches the user; else refuse with the rewrite
#
# Off with "no_prompt": false in ~/.claude/claude-plus.local.json (the panel's settings view), read at every call.
# Any error: the call passes, and Claude Code asks as it would without this hook. Every refusal is logged to
# ~/.claude/state/no-prompt.log (time, session, which check; no command text).
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import hashlib, json, os, re, sys, time

HOME = os.path.expanduser("~")
CONFIG = os.path.join(HOME, ".claude", "claude-plus.local.json")
STATE = os.path.join(HOME, ".claude", "state", "context")  # <session_id>.no-prompt: "<time> <command's hash>" a refusal
LOG = os.path.join(HOME, ".claude", "state", "no-prompt.log")
LOG_MAX, LOG_KEEP = 64 * 1024, 32 * 1024
FIRST = (2, 1, 281)       # the first Claude Code with these checks (the command-output one; the variable one by 2.1.332)
TWICE = 2                 # refusals of one command in a session; after that it passes
BURST, BURST_S = 12, 120  # refusals of commands that keep changing, in that many seconds; after that they pass
TAIL = 256 * 1024         # how much of the transcript's end is read for Claude Code's version

# variables Claude Code calls normally set: "${VAR:?}" would not stop the removal, only a literal path does
ALWAYS_SET = {"PWD", "OLDPWD", "TMP", "TEMP", "TMPDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
              "PATH", "SHELL", "USER", "USERNAME", "LOGNAME"}
# what may stand before rm in the same command and still leave it the command (each one measured)
LEAD = {"time", "command", "env", "nohup", "xargs", "then", "do", "else", "!", "{"}
# "$VAR", "${VAR}", "${VAR%x}", "${VAR#x}", "${VAR:+x}", "$1", "$@", "$*", "$_" at the start of a word
VAR = re.compile(r'(")?\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)((?:%%?|##?|:\+)[^}]*)?\}|([0-9@*]))')
NAME_EQ = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.S)

HEAD = "Not run: Claude Code would stop and ask the user about this command, even with permission prompts off. "
TAILS = " Then run it again. If it cannot be done another way, do not run it: tell the user what you wanted to do and why."


# ---------- Bash, read as Claude Code reads it, as far as these two checks need

def without_blocks(text):
    """The text without here-document bodies: what they hold is data, not a command of this call."""
    return re.sub(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*\r?$", r"\3", text, flags=re.S | re.M)


def closing(text, i, opener, closer):
    """The index just past the `closer` that balances the `opener` at text[i]; len(text) when there is none."""
    depth, n, quote = 0, len(text), None
    while i < n:
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 1
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def commands(text):
    """The simple commands in `text`, in order, each (the separators before it, its words as written, quotes kept)."""
    out, words, word, i, n, before = [], [], None, 0, len(text), ""

    def end_word():
        nonlocal word
        if word is not None:
            words.append(word)
        word = None

    def end_command():
        nonlocal words, before
        end_word()
        if words:
            out.append((before, words))
            before = ""
        words = []

    while i < n:
        c = text[i]
        if c == "'":
            j = text.find("'", i + 1)
            j = n if j < 0 else j + 1
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                if text[j] == "\\":
                    j += 1
                elif text.startswith("$(", j):
                    j = closing(text, j + 1, "(", ")") - 1
                elif text[j] == "`":
                    k = text.find("`", j + 1)
                    j = n if k < 0 else k
                j += 1
            j = min(j + 1, n)
        elif c == "$" and text[i + 1:i + 2] == "(":
            j = closing(text, i + 1, "(", ")")
        elif c == "$" and text[i + 1:i + 2] == "{":
            j = closing(text, i + 1, "{", "}")
        elif c == "`":
            j = text.find("`", i + 1)
            j = n if j < 0 else j + 1
        elif c == "\\":
            if text[i + 1:i + 2] == "\n":  # a line carried on
                i += 2
                continue
            j = i + 2
        elif c == "#" and word is None:
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif c in ";\n&|()":
            end_command()
            before += c
            i += 1
            continue
        elif c in " \t\r":
            end_word()
            i += 1
            continue
        else:
            j = i + 1
        word = (word or "") + text[i:j]
        i = j
    end_command()
    return out


def value_kind(value):
    """How Claude Code takes a variable set to `value` earlier in the command: "literal" (it knows it is not empty,
    and asks nothing), "unknown" (it may be empty)."""
    if value in ("", '""', "''"):
        return "unknown"  # set to empty: Claude Code asks (about a critical path)
    if "`" in value or "$(" in value:
        return "unknown"
    names = re.findall(r"\$\{?(\w+|[@*#?])", value)
    return "literal" if all(name == "HOME" for name in names) else "unknown"


def rm_words(words):
    """(the program, its arguments) when these words run rm or rmdir, else None."""
    i = 0
    while i < len(words):
        w = words[i]
        if w in LEAD or NAME_EQ.match(w):
            i += 1
            continue
        name = w.lstrip("\\").rsplit("/", 1)[-1]
        return (name, words[i + 1:]) if name in ("rm", "rmdir") else None
    return None


def targets(args):
    """(the arguments rm takes as paths, whether it removes recursively)."""
    paths, recursive, options, skip = [], False, True, False
    for a in args:
        if skip:
            skip = False
            continue
        if re.match(r"^\d*[<>]", a):  # a redirection; its target is the next word when it stands alone
            skip = bool(re.match(r"^\d*[<>]+&?$", a))
            continue
        if options and a == "--":
            options = False
        elif options and a.startswith("-") and len(a) > 1:
            recursive = recursive or a == "--recursive" or (not a.startswith("--") and bool(re.search(r"[rR]", a)))
        else:
            paths.append(a)
    return paths, recursive


def var_path(word, known):
    """(the variable, Claude Code's way out) when `word` is a path that becomes / or a top-level path if a variable it
    starts with is empty, the way Claude Code 2.1.355 sees it; else None."""
    m = VAR.match(word)
    if not m:
        return None
    quoted, name = m.group(1), m.group(2) or m.group(3) or m.group(5)
    rest = word[m.end():]
    if quoted and rest.startswith('"/'):
        after = rest[2:]
    elif rest.startswith("/"):
        after = rest[1:]
    else:
        return None
    if after and after[0] not in "*?[{'\"$/`":
        return None  # a plain name follows: Claude Code takes it as one top-level path, and asks nothing
    if name == "HOME" or known.get(name) == "literal":
        return None
    shown = "$" + name
    if name in "0123456789@*":
        fix = "Give %s a value in this command first, or use a literal absolute path in place of %s." % (shown, shown)
    elif name in ALWAYS_SET:
        fix = "Use a literal absolute path in place of %s: it is normally set, so a guard would not stop this." % shown
    elif m.group(4):
        fix = "Use a literal absolute path in place of %s." % m.group(0).lstrip('"')
    else:
        guarded = ('"${%s:?}' % name) + (rest if quoted else '"' + rest)
        fix = ("Rewrite it as %s, which makes the shell stop with an error instead of removing anything when %s is "
               "empty, or use a literal absolute path." % (guarded, shown))
    return name, ("`%s` removes from a path held in %s; if %s is unset or empty, that becomes / or a top-level path. "
                  % (word, shown, shown)) + fix


def substitution(word):
    """True when `word` is only a command substitution ($(...) or `...`), quoted or not, with or without a / after."""
    w = word[1:] if word.startswith('"') else word
    if w.startswith("$(") and not w.startswith("$(("):
        end = closing(w, 1, "(", ")")
    elif w.startswith("`"):
        end = w.find("`", 1) + 1
        if end == 0:
            return False
    else:
        return False
    return w[end:] in ("", "/", '"', '/"', '"/') and (w[end:].count('"') == (1 if word.startswith('"') else 0))


def found(command):
    """Claude Code's reason to ask about this Bash command, for the two checks matched here; or None."""
    if not re.search(r"\brm(dir)?\b", command):
        return None
    known, leading = {}, True
    for before, words in commands(without_blocks(command)):
        head = words[0]
        if before.replace("&&", "").strip(";\n") or not all(NAME_EQ.match(w) for w in words):
            leading = False
        if all(NAME_EQ.match(w) for w in words):
            # S=value on its own: Claude Code follows it only in the run of such settings the command starts with,
            # joined by ; && or a new line; after any other command (even cd /x;) or a || | ( it asks
            for w in words:
                name, value = NAME_EQ.match(w).groups()
                known[name] = value_kind(value) if leading else "unknown"
            continue
        if head in ("for", "read", "local"):  # it does not follow these: the variable may be empty
            for w in words[1:]:
                name = NAME_EQ.match(w).group(1) if NAME_EQ.match(w) else w
                if re.match(r"^[A-Za-z_]\w*$", name):
                    known[name] = "unknown"
            continue
        if head in ("export", "declare", "typeset", "readonly"):  # not measured: keep out of the way
            for w in words[1:]:
                m = NAME_EQ.match(w) or re.match(r"^([A-Za-z_]\w*)$", w)
                if m:
                    known[m.group(1)] = "literal"
            continue
        run = rm_words(words)
        if not run:
            continue
        program, args = run
        paths, recursive = targets(args)
        for path in paths:
            hit = var_path(path, known)
            if hit:
                return hit[1]
            if program == "rm" and recursive and substitution(path):
                return ("the rm -r target `%s` is the output of a command substitution, which Claude Code cannot check "
                        "before it runs. Run the substitution on its own first, then remove the literal paths it "
                        "prints." % path)
    return None


# ---------- the questions only Claude Code knows: advice from the command's shape

def advice(command, tool):
    """What to try, for a question this hook cannot name (PermissionRequest carries no reason)."""
    tips = []
    if tool == "PowerShell":
        tips.append("Write every path in full (no ..), and put long text or a script in a file with the Write tool "
                    "and use the file.")
    else:
        reason = found(command)
        if reason:
            return reason
        if re.search(r"\brm(dir)?\b", command):
            tips.append("Name every path rm or rmdir removes as a literal absolute path: no variable (or guard it as "
                        "\"${NAME:?}\"), no $(...) or backticks (run those first and remove the paths they print), and "
                        "no cd before a relative path. Never remove the working folder or a folder above it; remove "
                        "only what is inside it.")
        if re.search(r"\b(?:ba|z|da)?sh\s+(?:-\w+\s+)*-\w*c\b", command):
            tips.append("Run the commands directly with literal paths, not inside bash -c or sh -c.")
        if "<<" in command or len(command) > 2000:
            tips.append("Put a long script in a file with the Write tool and run the file, so the command stays plain.")
        if not tips:
            tips.append("Rewrite it in plain syntax with literal absolute paths, or put a script in a file with the "
                        "Write tool and run the file.")
    return " ".join(tips)


# ---------- switch, version, the count, the log

def is_on():
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            data = json.load(f)
        return not (isinstance(data, dict) and data.get("no_prompt") is False)
    except (OSError, ValueError):
        return True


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
    path = os.path.join(STATE, re.sub(r"[^\w.-]", "_", session) + ".no-prompt")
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


def log(session, action, tool, kind):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > LOG_MAX:
            with open(LOG, "rb") as f:
                f.seek(-LOG_KEEP, os.SEEK_END)
                tail = f.read().split(b"\n", 1)[-1]
            with open(LOG, "wb") as f:
                f.write(tail)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\t%s\t%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), session[:8], action, tool, kind))
    except OSError:
        pass


def kind_of(reason):
    return "variable" if "held in $" in reason else "substitution" if "command substitution" in reason else "other"


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    event, tool = data.get("hook_event_name"), data.get("tool_name")
    command = (data.get("tool_input") or {}).get("command") or ""
    if tool not in ("Bash", "PowerShell") or not command or not is_on():
        return
    session = data.get("session_id") or "unknown"
    if event == "PreToolUse":
        reason = found(command) if tool == "Bash" else None
        if not reason or too_old(data.get("transcript_path")):
            return
        if not may_refuse(session, command):
            log(session, "passed", tool, kind_of(reason))
            return
        log(session, "refused", tool, kind_of(reason))
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": HEAD + reason + TAILS}}))
    elif event == "PermissionRequest":
        # a question in bypass permissions mode is one of Claude Code's safety checks; nobody answers a claude -p
        # or SDK run, and there Claude Code already refuses with its own reason
        if data.get("permission_mode") != "bypassPermissions" or os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli":
            return
        if not may_refuse(session, command):
            log(session, "asked", tool, "question")
            return
        log(session, "sent back", tool, "question")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {
            "behavior": "deny", "message": HEAD + advice(command, tool) + TAILS}}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a guard is never worth breaking a tool call for
    sys.exit(0)
