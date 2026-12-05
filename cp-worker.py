# Work on API credit: while a session's plan limit is used up and it goes on on extra usage, its own turns stay
# short and the actual work runs on the API credit, through a worker.
#
#   The mode    statusline.py writes ~/.claude/state/context/<session>.credit.json while the status line of that
#               session shows its 5-hour or weekly limit at 100 % (Claude Code caps the figure at 100; on extra
#               usage the session still gets replies, so its status line still refreshes). mode() reads it and
#               ends the mode by itself once a new window starts: that limit below 100 % in the newest
#               rate_limits.json, a later resets_at there, or its own resets_at passed. A session the limit stopped
#               (the way-out window was answered, or it moved to GLM, Codex or the API credit) is not on extra
#               usage, so it is not in the mode either.
#   --hook      UserPromptSubmit hook: while the mode is on, adds STEER to each prompt of that session. Silent
#               when the setting is off, for a session on a gateway or on an API key (GLM, the API credit's own
#               run, the worker itself), for Claude Code's own messages, and when no API key is found.
#   the worker  `cp-worker [--new] [brief file]` (cp-worker.cmd and cp-worker in ~/.local/bin): runs
#               `claude -p --permission-mode bypassPermissions` in the current folder with the brief (a file, or
#               stdin) and prints only the worker's final report. ANTHROPIC_API_KEY (glm-fallback.py api_key())
#               goes into that child's environment only, never printed or logged. One worker per folder: its
#               session id is kept in ~/.claude/state/cp-worker/workers.json and later calls resume it, so it
#               keeps its context and its prompt cache; --new starts a fresh one.
#
# The setting: "work_on_api_credit" in claude-plus.local.json, on unless false (Field Agents' settings view); off
# means no instruction and no card flag.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import hashlib, importlib.util, json, os, shutil, subprocess, sys, time

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".claude", "state", "context")               # statusline.py writes here
LIMITS_FILE = os.path.join(STATE, "rate_limits.json")
RETURN_DIR = os.path.join(HOME, ".claude", "state", "glm-return")       # glm-fallback.py's records and .quiet
LOCAL_FILE = os.path.join(HOME, ".claude", "claude-plus.local.json")
WORKER_DIR = os.path.join(HOME, ".claude", "state", "cp-worker")
WORKERS = os.path.join(WORKER_DIR, "workers.json")                       # folder -> its worker's session id
HERE = os.path.dirname(os.path.abspath(__file__))
FALLBACK = (os.path.join(HERE, "glm-fallback.py"),                       # installed beside it, or the repo
            os.path.join(HOME, ".claude", "hooks", "glm-fallback.py"))
SETTING = "work_on_api_credit"
LIMIT_NAMES = {"five_hour": "5-hour", "seven_day": "weekly"}
NEWER = 60          # seconds: a resets_at this much later than the mode's is a new window
LOCK_WAIT = 2       # seconds between looks at a folder's worker lock held by another call
MACHINE = ("<task-notification>", "<system-reminder>", "Keep-alive from claude-plus")  # not prompts of a person

STEER = (
    "Work on API credit (claude-plus): this session's %(limit)s usage limit is used up until %(until)s, so every "
    "turn here is paid from extra usage. Keep your own turns short. Do the actual work (reading many files, "
    "editing, running tests) through the worker, which runs on the API credit: write it a clear brief in a file "
    "(it does not see this conversation, so the brief says everything it needs: the goal, the files, the rules, "
    "what to report) and run `cp-worker <brief file>` with Bash or PowerShell, or pipe the brief to `cp-worker`. "
    "It prints only the worker's short report; read it and go on from there. The worker keeps its context "
    "between calls in this folder; `cp-worker --new <brief file>` starts a fresh one. The conversation with the "
    "user and its decisions stay in this session.")
# the worker's standing instruction, added to its system prompt (the same text every call, so its cache holds);
# no double quote, percent sign or cmd operator, since a claude that is a .cmd passes it through cmd
WORKER_RULES = (
    "You are a worker for another Claude Code session in this folder, which sends you briefs through cp-worker. "
    "Do the work each brief asks for, following the project's CLAUDE.md. Your final reply is all that session "
    "reads, so keep it short: what you did, the files you changed, the checks you ran with their results, and "
    "anything left open or needing a decision.")
USAGE = ("usage: cp-worker [--new] [brief file]\n"
         "Runs a Claude Code worker on the API credit in this folder with the brief (the file, or stdin when no file "
         "or - is given) and prints its report. --new starts a fresh worker instead of resuming this folder's.")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def on():
    """The setting: on unless "work_on_api_credit" is false in claude-plus.local.json."""
    v = read_json(LOCAL_FILE)
    return not (isinstance(v, dict) and v.get(SETTING) is False)


def mode_path(sid):
    return os.path.join(STATE, sid + ".credit.json")


def stopped(sid, now):
    """The limit stopped this session (so it is not on extra usage): glm-fallback.py moved it (a way-back record) or
    its way-out window was answered for this limit (a .quiet still in force)."""
    if os.path.exists(os.path.join(RETURN_DIR, sid + ".json")):
        return True
    q = read_json(os.path.join(RETURN_DIR, sid + ".quiet"))
    try:
        return float(q["until"]) > now
    except (TypeError, KeyError, ValueError):
        return False


def mode(sid, now=None):
    """{"limit", "resets_at", "at"} while the session is in the mode, else None. Removes a record whose reset passed.

        if the setting is off or no record: none
        if its resets_at has passed: remove the record; none
        if the newest rate_limits.json shows that limit with a later resets_at (a new window): none
        if it is newer than the record and shows that limit below 100 %: none
        if the limit stopped the session (way-out answered, moved to GLM, Codex or the API credit): none
        else: the record
    """
    now = time.time() if now is None else now
    if not sid or not on():
        return None
    m = read_json(mode_path(sid))
    try:
        limit, resets, at = m["limit"], float(m["resets_at"]), float(m.get("at") or 0)
    except (TypeError, KeyError, ValueError):
        return None
    if resets <= now:
        try:
            os.remove(mode_path(sid))
        except OSError:
            pass
        return None
    rl = read_json(LIMITS_FILE)
    cur = rl.get(limit) if isinstance(rl, dict) else None
    if isinstance(cur, dict):
        try:
            if float(cur["resets_at"]) > resets + NEWER:
                return None
            if float(rl.get("at") or 0) > at and float(cur.get("used_percentage") or 0) < 100:
                return None
        except (TypeError, KeyError, ValueError):
            pass
    if stopped(sid, now):
        return None
    return {"limit": limit, "resets_at": resets, "at": at}


def until_text(m):
    """When the limit resets, as the status line says it: 14:00 for the 5-hour limit, Mon 09:00 for the weekly."""
    return time.strftime("%H:%M" if m["limit"] == "five_hour" else "%a %H:%M", time.localtime(m["resets_at"]))


def fallback():
    """glm-fallback.py as a module, for its api_key() and api_env(); None when it is missing."""
    script = next((f for f in FALLBACK if os.path.exists(f)), None)
    if not script:
        return None
    spec = importlib.util.spec_from_file_location("glm_fallback", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def key_found():
    """(found, key file path) for the worker's API key; the key itself is never returned here."""
    fb = fallback()
    if not fb:
        return False, ""
    key, _ = fb.api_key()
    return key is not None, fb.api_key_file()


def steer_text(m):
    return STEER % {"limit": LIMIT_NAMES.get(m["limit"], m["limit"]), "until": until_text(m)}


def hook():
    """UserPromptSubmit: the instruction while the mode is on; silent otherwise. Never blocks a prompt."""
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (OSError, ValueError):
        return
    sid, prompt = data.get("session_id") or "", (data.get("prompt") or "").lstrip()
    # GLM (a gateway), the API credit's own run and the worker (an API key) are not on extra usage
    if os.environ.get("ANTHROPIC_BASE_URL") or os.environ.get("ANTHROPIC_API_KEY") or prompt.startswith(MACHINE):
        return
    m = mode(sid)
    if not m or not key_found()[0]:
        return
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": steer_text(m)}}))


# ---------- the worker ----------
def folder_key(folder):
    return os.path.normcase(os.path.abspath(folder))


def workers():
    v = read_json(WORKERS)
    return v if isinstance(v, dict) else {}


def save_worker(folder, session):
    os.makedirs(WORKER_DIR, exist_ok=True)
    v = workers()
    v[folder_key(folder)] = {"folder": folder, "session": session, "at": time.time()}
    with open(WORKERS + ".tmp", "w", encoding="utf-8") as f:
        json.dump(v, f, indent=1, ensure_ascii=False)
    os.replace(WORKERS + ".tmp", WORKERS)


def alive(pid):
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def take_lock(folder):
    """One call at a time per folder, so two calls never resume the same worker at once: a later call waits for the
    earlier one (a lock whose process has ended is taken over). Returns the lock's path."""
    os.makedirs(WORKER_DIR, exist_ok=True)
    path = os.path.join(WORKER_DIR, hashlib.sha1(folder_key(folder).encode("utf-8")).hexdigest()[:16] + ".lock")
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return path
        except FileExistsError:
            try:
                with open(path) as f:
                    pid = int(f.read().strip() or 0)
            except (OSError, ValueError):
                pid = 0
            if not pid or not alive(pid):
                try:
                    os.remove(path)
                except OSError:
                    time.sleep(LOCK_WAIT)
                continue
            time.sleep(LOCK_WAIT)


def say(text, key=None):
    """A line on stderr, with the key masked should it ever appear in what Claude Code printed."""
    if key:
        text = text.replace(key, "sk-…")
    sys.stderr.write("cp-worker: " + text.strip() + "\n")


def report_of(out):
    """(result text, session id, is_error) from `claude -p --output-format json` (one object, or a list of events
    ending in the result)."""
    try:
        v = json.loads(out)
    except ValueError:
        return None, None, True
    if isinstance(v, list):
        v = next((e for e in reversed(v) if isinstance(e, dict) and e.get("type") == "result"), None)
    if not isinstance(v, dict):
        return None, None, True
    return v.get("result"), v.get("session_id"), bool(v.get("is_error")) or v.get("subtype") not in (None, "success")


def worker(args):
    new = "--new" in args
    rest = [a for a in args if a != "--new"]
    if any(a in ("-h", "--help", "/?") for a in rest) or len(rest) > 1:
        sys.stderr.write(USAGE + "\n")
        return 2
    fb = fallback()
    key, _ = fb.api_key() if fb else (None, None)
    if not key:
        say("no API key found (ANTHROPIC_API_KEY in the environment or in %s); the worker needs one."
            % (fb.api_key_file() if fb else "the API credit's key file"))
        return 3
    try:
        if rest and rest[0] != "-":
            with open(rest[0], encoding="utf-8-sig") as f:
                brief = f.read()
        else:
            brief = sys.stdin.buffer.read().decode("utf-8-sig")
    except (OSError, UnicodeError) as e:
        say("could not read the brief: %s" % e)
        return 2
    if not brief.strip():
        say("the brief is empty.")
        return 2
    exe = shutil.which("claude")
    if not exe:
        say("Claude Code (claude) is not on PATH.")
        return 2
    folder = os.getcwd()
    lock = take_lock(folder)
    try:
        session = None if new else (workers().get(folder_key(folder)) or {}).get("session")
        argv = [exe, "-p", "--permission-mode", "bypassPermissions", "--output-format", "json",
                "--append-system-prompt", WORKER_RULES] + (["--resume", session] if session else [])
        try:
            r = subprocess.run(argv, input=brief.encode("utf-8"), capture_output=True, cwd=folder,
                               env=fb.api_env(key))
        except OSError as e:
            say("could not start Claude Code: %s" % e, key)
            return 1
        out = r.stdout.decode("utf-8", "replace")
        result, sid, failed = report_of(out)
        if sid and not failed:
            save_worker(folder, sid)
        if failed or r.returncode or result is None:
            why = (result or r.stderr.decode("utf-8", "replace") or out or "no output").strip()[-1500:]
            say("the worker failed (exit code %d): %s%s" % (r.returncode, why,
                "\nRun it again with --new to start a fresh worker." if session else ""), key)
            return 1
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        sys.stdout.write(result.replace(key, "sk-…").rstrip() + "\n")
        return 0
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


if __name__ == "__main__":
    if sys.argv[1:2] == ["--hook"]:
        try:
            hook()
        except Exception:
            pass  # never block a prompt over a convenience
        sys.exit(0)
    sys.exit(worker(sys.argv[1:]))
