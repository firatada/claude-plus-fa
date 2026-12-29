# PreToolUse hook on Bash and PowerShell: no stray console windows from Claude's own local commands. A call that
# would open a window for a shell, an interpreter or a server (Start-Process without -WindowStyle Hidden, cmd's
# start without /b) is refused with how to start it hidden, so windows do not pile up in the taskbar.
#
#   for each command in the call's text (also inside powershell -Command "..." and cmd /c "..."):
#       if it is Start-Process / saps (or `start` in PowerShell):
#           allowed with -WindowStyle Hidden, -NoNewWindow, or -Wait with a redirected stream
#       else if it is cmd's start (cmd /c start, or `start` in Bash): allowed with /b
#       else: allowed (a command run and waited for opens no window)
#       flagged only when what it starts is a shell, an interpreter or a server (PROGRAMS): a document, a URL,
#       File Explorer, a browser or an editor opened in view stays allowed
#   on a flag:
#       if this session was stopped CAP times already: pass
#       else if nobody could answer (claude -p, or permission prompts bypassed): add the advice, refuse nothing
#       else: refuse with the advice
#
# Only the command's own text is read: a script that opens a window itself, a program named by a variable and
# -EncodedCommand are not seen. Every flag is logged to ~/.claude/state/hidden-windows.log (no command text).
# Off with "hidden_windows": false in ~/.claude/claude-plus.local.json (the panel's settings view), read at every
# call. Any error: the call passes.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import json, os, re, sys, time

HOME = os.path.expanduser("~")
CONFIG = os.path.join(HOME, ".claude", "claude-plus.local.json")
COUNTS = os.path.join(HOME, ".claude", "state", "context")  # <session_id>.hidden-windows: flags so far
LOG = os.path.join(HOME, ".claude", "state", "hidden-windows.log")
LOG_MAX, LOG_KEEP = 64 * 1024, 32 * 1024
CAP = 2  # refusals per session; after that the call passes, so a session is never trapped
PROGRAMS = {"powershell", "pwsh", "cmd", "node", "npm", "npx", "wsl", "uvicorn", "flask", "vite", "java", "dotnet"}
PYTHON = re.compile(r"^(?:python|pythonw|py)(?:\d+(?:\.\d+)*)?$")
ADVICE = ("this would open a %s window that stays in the taskbar. Start it hidden: "
          "Start-Process -WindowStyle Hidden -FilePath <program> -ArgumentList <arguments> "
          "(add -RedirectStandardOutput <log file> to keep its output). From Bash or cmd, instead of `start`: "
          "powershell -NoProfile -Command \"Start-Process -WindowStyle Hidden -FilePath <program> "
          "-ArgumentList <arguments>\". A job you wait for needs no Start-Process: run it directly.")

# Start-Process's parameters (and the common ones a call may carry): True = the next word is its value
PARAMS = {"filepath": True, "argumentlist": True, "workingdirectory": True, "windowstyle": True, "verb": True,
          "credential": True, "redirectstandardinput": True, "redirectstandardoutput": True,
          "redirectstandarderror": True, "environment": True, "erroraction": True, "errorvariable": True,
          "warningaction": True, "outvariable": True, "wait": False, "nonewwindow": False, "passthru": False,
          "loaduserprofile": False, "usenewenvironment": False}
ALIASES = {"args": "argumentlist", "path": "filepath", "pspath": "filepath", "nnw": "nonewwindow",
           "rsi": "redirectstandardinput", "rso": "redirectstandardoutput", "rse": "redirectstandarderror",
           "ea": "erroraction", "lup": "loaduserprofile"}


def without_blocks(text):
    """The text without here-documents and here-strings: what they hold is data, not a command of this call."""
    text = re.sub(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", "''", text, flags=re.S)
    return re.sub(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*\r?$", r"\3", text,
                  flags=re.S | re.M)


def split(text, shell):
    """The commands in `text`, each a list of (word, began with a quote). `shell` is "ps", "bash" or "cmd"."""
    commands, words, word, quoted, i, n = [], [], None, False, 0, len(text)

    def end_word():
        nonlocal word, quoted
        if word is not None:
            words.append((word, quoted))
        word, quoted = None, False

    def end_command():
        nonlocal words
        end_word()
        if words:
            commands.append(words)
        words = []

    escape = {"ps": "`", "bash": "\\", "cmd": "^"}[shell]
    while i < n:
        c = text[i]
        if c == '"' or (c == "'" and shell != "cmd"):
            if word is None:
                word, quoted = "", True
            i += 1
            while i < n:
                d = text[i]
                if d == c:
                    if shell == "ps" and text[i + 1:i + 2] == c:  # '' and "" are one quote inside
                        word += c
                        i += 2
                        continue
                    break
                if c == '"' and d == escape and shell != "cmd" and i + 1 < n:
                    follows = text[i + 1]
                    if shell == "ps" or follows in '"\\$`':
                        word += follows
                        i += 2
                        continue
                word += d
                i += 1
            i += 1
            continue
        if c == escape and text[i + 1:i + 2] in ("\n", "\r"):  # a line carried on
            end_word()
            i += 3 if text[i + 1:i + 3] == "\r\n" else 2
            continue
        if c == "#" and word is None and shell != "cmd":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "$" and text[i + 1:i + 2] == "{":  # ${name} is part of a word
            close = text.find("}", i)
            close = n - 1 if close < 0 else close
            word = (word or "") + text[i:close + 1]
            i = close + 1
            continue
        if c in ";\n|{}" or (c == "&" and text[i - 1:i] != ">"):
            end_command()
        elif c in " \t\r":
            end_word()
        else:
            word = (word or "") + c
        i += 1
    end_command()
    return commands


def program(word):
    """The shell, interpreter or server `word` names, or None for anything else (a document, a URL, another app)."""
    if "://" in word:
        return None
    name = re.split(r"[\\/]", word.strip().rstrip("),"))[-1].lower()
    name = re.sub(r"\.(exe|cmd|bat)$", "", name)
    return name if name in PROGRAMS or PYTHON.match(name) else None


def parameter(word):
    """(Start-Process parameter, value after a colon or None) for a -word; (None, None) when it is none of them."""
    name, colon, value = word[1:].partition(":")
    name = name.lower()
    name = ALIASES.get(name, name)
    if name not in PARAMS:
        found = [p for p in PARAMS if name and p.startswith(name)]
        if len(found) != 1:
            return None, None
        name = found[0]
    return name, value if colon else None


def start_process(words):
    """The program a Start-Process with these words would open a window for, or None."""
    given, positional, i = {}, None, 0
    while i < len(words):
        word, quoted = words[i]
        i += 1
        if not quoted and re.match(r"^-[A-Za-z]", word):
            name, value = parameter(word)
            if name is None:
                continue
            if value is None and PARAMS[name] and i < len(words) and not (
                    not words[i][1] and re.match(r"^-[A-Za-z]", words[i][0])):
                value = words[i][0]
                i += 1
            given[name] = value or ""
        elif not quoted and re.match(r"^@[A-Za-z_]", word):
            return None  # splatted parameters: they cannot be read here
        elif positional is None:
            positional = word
    style = given.get("windowstyle", "").strip("'\")").lower()
    if style in ("hidden", "1") or style.startswith("$") or "nonewwindow" in given:
        return None
    if "wait" in given and any(p.startswith("redirectstandard") for p in given):
        return None
    return program(given.get("filepath") or positional or "")


def cmd_start(words):
    """The program cmd's start with these words would open a window for, or None."""
    i = 1 if words and words[0][1] else 0  # a quoted first word is the window's title
    while i < len(words):
        word, quoted = words[i]
        switch = re.match(r"^//?([A-Za-z]+)$", word)
        if quoted or not switch:
            break
        name = switch.group(1).lower()
        if name == "b":
            return None
        i += 2 if name == "d" else 1
    return program(words[i][0]) if i < len(words) else None


def flagged(text, shell, depth=0):
    """The first program in `text` that would get a window of its own, or None."""
    if depth > 3:
        return None
    if shell != "cmd":
        text = without_blocks(text)
    for words in split(text, shell):
        found = command(words, shell, depth)
        if found:
            return found
    return None


def command(words, shell, depth):
    words = list(words)
    while words:  # what may stand before the command itself: $p =, (, &, ., env settings, then/do/else
        word, quoted = words[0]
        if not quoted:
            word = re.sub(r"^(?:\$[\w:]+\+?=)?(?:[$@]?\(+)?", "", word)
            if word in ("", "&", ".", "=", "+=", "then", "do", "else", "exec", "nohup", "call") or \
                    re.match(r"^\$[\w:]+$|^[A-Za-z_]\w*=", word):
                words.pop(0)
                continue
        break
    if not words:
        return None
    name, rest = word.lstrip("@").lower(), words[1:]
    if shell == "ps" and (name in ("start-process", "saps") or (name == "start" and not (rest and rest[0] == ("", True)))):
        return start_process(rest)
    if name == "start":
        return cmd_start(rest)
    base = program(word)
    if base in ("powershell", "pwsh"):
        for i, (w, _) in enumerate(rest):
            if re.match(r"^[-/]c(o(m(m(a(n(d)?)?)?)?)?)?$", w, re.I):
                return flagged(" ".join(x for x, _ in rest[i + 1:]), "ps", depth + 1)
    if base == "cmd":
        for i, (w, _) in enumerate(rest):
            if re.match(r"^//?[ck]$", w, re.I):
                inner = rest[i + 1:]
                if len(inner) == 1 and inner[0][1]:
                    return flagged(inner[0][0], "cmd", depth + 1)
                return command(inner, "cmd", depth + 1) if inner and depth < 3 else None
    return None


def is_on():
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            data = json.load(f)
        return not (isinstance(data, dict) and data.get("hidden_windows") is False)
    except (OSError, ValueError):
        return True


def is_child(data):
    """A run nobody can answer (claude -p, an SDK run, permission prompts bypassed): advised, never refused."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli" or data.get("permission_mode") == "bypassPermissions"


def log(session, action, tool, name):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > LOG_MAX:
            with open(LOG, "rb") as f:
                f.seek(-LOG_KEEP, os.SEEK_END)
                tail = f.read().split(b"\n", 1)[-1]
            with open(LOG, "wb") as f:
                f.write(tail)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\t%s\t%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), session[:8], action, tool, name))
    except OSError:
        pass


def count_up(session):
    """How many times this session was flagged before, counting this one in; CAP when it cannot be written, so a
    count that cannot be kept never refuses for ever."""
    path = os.path.join(COUNTS, re.sub(r"[^\w.-]", "_", session) + ".hidden-windows")
    try:
        try:
            with open(path, encoding="ascii") as f:
                n = int(f.read() or 0)
        except (FileNotFoundError, ValueError):
            n = 0
        if n < CAP:
            os.makedirs(COUNTS, exist_ok=True)
            with open(path, "w", encoding="ascii") as f:
                f.write(str(n + 1))
        return n
    except OSError:
        return CAP


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    tool = data.get("tool_name")
    if tool not in ("Bash", "PowerShell") or not is_on():
        return
    text = (data.get("tool_input") or {}).get("command") or ""
    if not re.search(r"start|saps", text, re.I):
        return
    name = flagged(text, "ps" if tool == "PowerShell" else "bash")
    if not name:
        return
    session = data.get("session_id") or "unknown"
    n = count_up(session)
    if n >= CAP:
        log(session, "cap passed", tool, name)
        return
    out = {"hookEventName": "PreToolUse"}
    if is_child(data):
        log(session, "reminded", tool, name)
        out["additionalContext"] = "Reminder: " + ADVICE % name
    else:
        log(session, "denied %d" % (n + 1), tool, name)
        out["permissionDecision"] = "deny"
        out["permissionDecisionReason"] = "Not run: " + ADVICE % name
    print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a guard is never worth breaking a tool call for
    sys.exit(0)
