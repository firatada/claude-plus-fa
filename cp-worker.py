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
#   the worker  `cp-worker [--resume [session id]] [brief file]` (cp-worker.exe, cp-worker.cmd and cp-worker in
#               ~/.local/bin): runs `claude -p --permission-mode bypassPermissions` in the current folder (a UNC one
#               too: cp-worker.exe and claude_argv() keep cmd.exe out of the way) with the brief (a file, or stdin)
#               and prints only the worker's final report and its session id. ANTHROPIC_API_KEY (glm-fallback.py
#               api_key()) goes into that child's environment only, never printed or logged. Every call starts a
#               fresh worker; --resume continues the last one of this folder (kept in
#               ~/.claude/state/cp-worker/workers.json), --resume <session id> that one, for a follow-up of its
#               own brief (a resumed worker re-reads its whole history at each step). Each run's cost and tokens go
#               to ~/.claude/state/cp-worker/runs.jsonl (no key, no brief, no report): what Claude Code's result
#               reports, less what it restored from the worker's earlier runs (a resume carries the session's
#               cost-state over), so a line is that run alone.
#   spending    spend_view() sums it all for Field Agents' section while a session is in the mode: the limit and
#               its reset, extra usage spent since the mode began (about: the sessions' own cost figures, from the
#               status line's records) and the API credit the worker spent since then and today. With a balance
#               read from the kind's own page ("balances" in claude-plus.local.json, typed in the section), the line
#               says about what is left of it instead: that balance less what claude-plus logged as spent after it
#               was read (the usage credits ledger, runs.jsonl), and for usage credits the monthly spend limit too.
#   Opus lead  `cp-opus-lead on|off` (cp-opus-lead.cmd and cp-opus-lead in ~/.local/bin; the /opus-lead-fa skill runs
#               it) marks or unmarks the session it is run from: ~/.claude/state/context/<session>.lead.json, found by
#               CLAUDE_CODE_SESSION_ID (else CLAUDE_PID's session file). While marked, --hook adds LEAD to each prompt;
#               with work on API credit on too, both texts and BOTH (the API credit wins for where the work runs).
#               Field Agents tags the card and, while a marked session is open, counts which model did the work
#               since the mark (model_view(): its own turns, its subagents', the claude -p runs it started).
#
# The setting: "work_on_api_credit" in claude-plus.local.json, on unless false (Field Agents' settings view); off
# means no instruction and no card flag. Opus lead has no setting: the mark is the switch.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import datetime, glob, hashlib, importlib.util, json, mmap, os, re, shutil, subprocess, sys, time

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".claude", "state", "context")               # statusline.py writes here
LIMITS_FILE = os.path.join(STATE, "rate_limits.json")
RETURN_DIR = os.path.join(HOME, ".claude", "state", "glm-return")       # glm-fallback.py's records and .quiet
LOCAL_FILE = os.path.join(HOME, ".claude", "claude-plus.local.json")
WORKER_DIR = os.path.join(HOME, ".claude", "state", "cp-worker")
WORKERS = os.path.join(WORKER_DIR, "workers.json")                       # folder -> its worker's session id
RUNS = os.path.join(WORKER_DIR, "runs.jsonl")                            # one line per worker run: its cost, tokens
PROJECTS = os.path.join(HOME, ".claude", "projects")                     # the worker's transcript, for its cost-state
LEDGER = os.path.join(WORKER_DIR, "usage-credits.jsonl")                # statusline.py: each rise of extra usage spent
HERE = os.path.dirname(os.path.abspath(__file__))
FALLBACK = (os.path.join(HERE, "glm-fallback.py"),                       # installed beside it, or the repo
            os.path.join(HOME, ".claude", "hooks", "glm-fallback.py"))
SETTING = "work_on_api_credit"
LIMIT_NAMES = {"five_hour": "5-hour", "seven_day": "weekly"}
NEWER = 60          # seconds: a resets_at this much later than the mode's is a new window
LOCK_WAIT = 2       # seconds between looks at a folder's worker lock held by another call
RUNS_KEEP = 40 * 86400  # runs.jsonl keeps this long; older lines go when the file passes RUNS_TRIM bytes
RUNS_TRIM = 256 * 1024
TOKENS = (("inputTokens", "input"), ("outputTokens", "output"), ("cacheReadInputTokens", "cache_read"),
          ("cacheCreationInputTokens", "cache_write"))
MACHINE = ("<task-notification>", "<system-reminder>", "Keep-alive from claude-plus")  # not prompts of a person

STEER = (
    "Work on API credit (claude-plus): this session's %(limit)s usage limit is used up until %(until)s, so every "
    "turn here is paid from extra usage. Keep your own turns short. Do the actual work (reading many files, "
    "editing, running tests) through the worker, which runs on the API credit: write it a clear brief in a file "
    "(it does not see this conversation, so the brief says everything it needs: the goal, the files, the rules, "
    "what to report) and run `cp-worker <brief file>` with Bash or PowerShell, or pipe the brief to `cp-worker`. "
    "It prints only the worker's short report, ending with the worker's session id; read it and go on from there. "
    "Each call starts a fresh worker. Use `cp-worker --resume <brief file>` (the last worker in this folder) or "
    "`cp-worker --resume <session id> <brief file>` only for a follow-up of that worker's own brief (apply the "
    "draft it made, fix what its checks found); an unrelated brief never resumes, since a resumed worker re-reads "
    "its whole earlier history at every step. The conversation with the user and its decisions stay in this "
    "session.")
# the worker's standing instruction, added to its system prompt (the same text every call, so its cache holds);
# no double quote, percent sign or cmd operator, since a claude that is a .cmd passes it through cmd
WORKER_RULES = (
    "You are a worker for another Claude Code session in this folder, which sends you briefs through cp-worker. "
    "Do the work each brief asks for, following the project's CLAUDE.md. Your final reply is all that session "
    "reads, so keep it short: what you did, the files you changed, the checks you ran with their results, and "
    "anything left open or needing a decision.")
# Opus lead: the reminder on each prompt of a marked session (kept under 80 words), and the line added when work on
# API credit is on as well
LEAD = ("Opus lead (claude-plus, /opus-lead-fa): you keep the conversation with the user, the decisions and the plans. "
        "Heavy jobs (reading many files, editing several, tests, research) go to Sonnet 5.5: in this project a "
        "subagent with model \"sonnet\", in another project's folder `claude -p --model claude-sonnet-5-5`. A handful "
        "of tool calls stays here. Haiku 5.5 only when the user names it.")
BOTH = ("Both modes are on: for where the work runs, work on API credit wins, so heavy jobs go through cp-worker, not "
        "a Sonnet subagent.")
LEAD_SUFFIX = ".lead.json"                                               # <session>.lead.json in STATE
SESSIONS = os.path.join(HOME, ".claude", "sessions")                     # <pid>.json: the session a process holds
LEAD_USAGE = "usage: cp-opus-lead on|off\nMarks or unmarks the Claude Code session it is run from as Opus lead."
LEAD_CHUNK = 4 * 1024 * 1024  # bytes read at a time when counting a transcript's turns
USAGE = ("usage: cp-worker [--resume [session id]] [brief file]\n"
         "Runs a fresh Claude Code worker on the API credit in this folder with the brief (the file, or stdin when no "
         "file or - is given) and prints its report and its session id. --resume continues the last worker of this "
         "folder, --resume <session id> that one: only for a follow-up of its own brief.")
SESSION_LINE = "cp-worker session %s (a follow-up of this brief: cp-worker --resume %s <brief file>)"
SESSION_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
DP0_TARGET = re.compile(r'"%~?dp0%?\\?([^"%]+\.(?:js|cjs|mjs|exe))"', re.I)  # an npm shim's program, after %dp0%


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
    return {"limit": limit, "resets_at": resets, "at": at, "since": m.get("since"), "cost0": m.get("cost0"),
            "cost": m.get("cost"), "carried": m.get("carried"), "spend": m.get("spend")}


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


def hook_text(sid, prompt, env=None):
    """What --hook adds to a prompt, or "" for nothing.

        if the prompt is Claude Code's own message (a task notification, a reminder, a keep-alive): nothing
        credit = STEER while the mode is on and a key is found, unless on a gateway or an API key
                 (GLM, the API credit's own run and the worker are not on extra usage)
        lead = LEAD while the session is marked Opus lead, unless on a gateway (GLM is not Opus)
        both: the two texts and BOTH, the API credit deciding where the work runs
    """
    env = os.environ if env is None else env
    if prompt.lstrip().startswith(MACHINE):
        return ""
    parts = []
    if not env.get("ANTHROPIC_BASE_URL") and not env.get("ANTHROPIC_API_KEY"):
        m = mode(sid)
        if m and key_found()[0]:
            parts.append(steer_text(m))
    if not env.get("ANTHROPIC_BASE_URL") and lead(sid):
        parts.append(LEAD)
        if len(parts) == 2:
            parts.append(BOTH)
    return "\n\n".join(parts)


def hook():
    """UserPromptSubmit: the instructions while a mode is on; silent otherwise. Never blocks a prompt."""
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (OSError, ValueError):
        return
    text = hook_text(data.get("session_id") or "", data.get("prompt") or "")
    if not text:
        return
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))


# ---------- Opus lead: the mark, the command, and which model did the work ----------
def lead_path(sid):
    return os.path.join(STATE, sid + LEAD_SUFFIX)


def lead(sid):
    """The session's Opus lead mark ({at, transcript, from, kids}) while it is marked, else None."""
    v = read_json(lead_path(sid)) if sid else None
    return v if isinstance(v, dict) and v.get("at") is not None else None


def leads():
    """{session id: mark} for every session marked Opus lead."""
    out = {}
    for path in glob.glob(os.path.join(STATE, "*" + LEAD_SUFFIX)):
        sid = os.path.basename(path)[:-len(LEAD_SUFFIX)]
        m = lead(sid)
        if m:
            out[sid] = m
    return out


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def calling_session(env=None):
    """The session id of the Claude Code that runs this command: CLAUDE_CODE_SESSION_ID, which Claude Code gives its
    tools' shells, else the session file of CLAUDE_PID. None when neither names one."""
    env = os.environ if env is None else env
    sid = (env.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    if sid:
        return sid
    v = read_json(os.path.join(SESSIONS, "%s.json" % (env.get("CLAUDE_PID") or "").strip())) \
        if (env.get("CLAUDE_PID") or "").strip().isdigit() else None
    return (v or {}).get("sessionId") if isinstance(v, dict) else None


def transcript_of(sid):
    """The session's transcript (the newest when a moved session has several), or None."""
    found = glob.glob(os.path.join(PROJECTS, "*", sid + ".jsonl"))
    return max(found, key=os.path.getmtime) if found else None


def opus_lead(args, env=None, now=None):
    """cp-opus-lead on|off: marks or unmarks the calling session. The mark keeps where its transcript stood, so the
    count of who did the work starts there."""
    if len(args) != 1 or args[0] not in ("on", "off"):
        sys.stderr.write(LEAD_USAGE + "\n")
        return 2
    sid = calling_session(env)
    if not sid:
        say("no Claude Code session found; run it from a session's Bash or PowerShell tool.")
        return 2
    path = lead_path(sid)
    if args[0] == "off":
        try:
            os.remove(path)
        except OSError:
            pass
        print("Opus lead is off for this session.")
        return 0
    if lead(sid):
        print("Opus lead is already on for this session.")
        return 0
    t = transcript_of(sid)
    try:
        size = os.path.getsize(t) if t else 0
    except OSError:
        size = 0
    write_json(path, {"at": round(time.time() if now is None else now, 3), "transcript": t, "from": size, "kids": []})
    print("Opus lead is on for this session; /opus-lead-fa off ends it.")
    return 0


def lead_kids(sid, kids):
    """Adds the claude -p runs Field Agents saw this marked session start (their session ids) to its mark, so their
    turns count after they end. True when the mark changed."""
    m = lead(sid)
    new = [k for k in kids if k and k != sid and k not in (m or {}).get("kids", [])]
    if not m or not new:
        return False
    m["kids"] = list(m.get("kids") or []) + new
    try:
        write_json(lead_path(sid), m)
    except OSError:
        return False
    return True


def model_name(mid):
    """claude-opus-5-5 -> Opus 5.5, claude-haiku-4-5-20251001 -> Haiku 4.5; any other id as it is."""
    m = re.match(r"^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$", mid or "")
    if not m:
        return mid
    return m.group(1).capitalize() + " " + m.group(2) + ("." + m.group(3) if m.group(3) else "")


_counted = {}  # path -> {"since", "pos", "ids", "models": {model: [turns, tokens]}}: what was read of each file


def count_file(path, since, start=0):
    """{model: [turns, tokens]} of a transcript's assistant turns written at or after `since` (epoch s), read on from
    where the last call stopped (whole lines only). Claude Code writes one line per content block of a reply, each
    with the same message id and usage, so a turn is counted once by its id. Tokens: input, output, cache reads
    and cache writes. Turns of model <synthetic> (Claude Code's own) are left out."""
    c = _counted.get(path)
    try:
        size = os.path.getsize(path)
    except OSError:
        return {}
    if not c or c["since"] != since or size < c["pos"]:
        c = _counted[path] = {"since": since, "pos": start, "ids": set(), "models": {}}
    if size <= c["pos"]:
        return c["models"]
    try:
        with open(path, "rb") as f:
            f.seek(c["pos"])
            while True:
                chunk = f.read(LEAD_CHUNK)
                if not chunk:
                    break
                end = chunk.rfind(b"\n")
                if end < 0:
                    if len(chunk) < LEAD_CHUNK:
                        break  # a line still being written
                    end = len(chunk) - 1  # a line longer than a chunk: skipped whole below
                for raw in chunk[:end + 1].split(b"\n"):
                    if b'"assistant"' not in raw:
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(d, dict) or d.get("type") != "assistant":
                        continue
                    msg = d.get("message") or {}
                    model = msg.get("model")
                    if not model or model == "<synthetic>":
                        continue
                    try:
                        at = datetime.datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        continue
                    if at < since or (msg.get("id") and msg["id"] in c["ids"]):
                        continue
                    if msg.get("id"):
                        c["ids"].add(msg["id"])
                    u = msg.get("usage") or {}
                    tok = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                           "cache_creation_input_tokens") if isinstance(u.get(k), int))
                    row = c["models"].setdefault(model, [0, 0])
                    row[0] += 1
                    row[1] += tok
                c["pos"] += end + 1
                f.seek(c["pos"])
    except OSError:
        pass
    return c["models"]


def agent_files(transcript, sid, since):
    """The session's subagent transcripts (any depth, Workflow runs included) written to since `since`."""
    out = []
    for root, _, names in os.walk(os.path.join(os.path.dirname(transcript), sid, "subagents")):
        for n in names:
            p = os.path.join(root, n)
            try:
                if n.startswith("agent-") and n.endswith(".jsonl") and os.path.getmtime(p) >= since:
                    out.append(p)
            except OSError:
                continue
    return out


def model_view(marks, now=None):
    """Which model did the work in the open sessions marked Opus lead (`marks`: {session id: mark}), since each was
    marked, or None when there are none.

        for each marked session:
            its own transcript from where it stood at the mark; its subagents' transcripts;
            each claude -p run it started (the mark's kids) and that run's subagents
            count every assistant turn written since the mark, once per message id (count_file())
        sum per model; lines ordered by tokens, most first
    """
    if not marks:
        return None
    now = time.time() if now is None else now
    total = {}
    for sid, m in marks.items():
        since = float(m["at"])
        own = m.get("transcript") if m.get("transcript") and os.path.exists(m["transcript"]) else transcript_of(sid)
        files = []
        if own:
            files.append((own, int(m.get("from") or 0) if own == m.get("transcript") else 0))
            files += [(p, 0) for p in agent_files(own, sid, since)]
        for kid in m.get("kids") or ():
            t = transcript_of(kid)
            if t:
                files += [(t, 0)] + [(p, 0) for p in agent_files(t, kid, since)]
        for path, start in files:
            for model, (turns, tok) in count_file(path, since, start).items():
                row = total.setdefault(model, [0, 0])
                row[0] += turns
                row[1] += tok
    first = min(float(m["at"]) for m in marks.values())
    return {"sessions": len(marks), "since": when_text(first, now),
            "models": [{"id": k, "name": model_name(k), "turns": v[0], "tokens": v[1]}
                       for k, v in sorted(total.items(), key=lambda kv: -kv[1][1])]}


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


def result_of(out):
    """The result object of `claude -p --output-format json` (one object, or a list of events ending in it), or
    None."""
    try:
        v = json.loads(out)
    except ValueError:
        return None
    if isinstance(v, list):
        v = next((e for e in reversed(v) if isinstance(e, dict) and e.get("type") == "result"), None)
    return v if isinstance(v, dict) else None


def report_of(out):
    """(result text, session id, is_error) from `claude -p --output-format json`."""
    v = result_of(out)
    if v is None:
        return None, None, True
    return v.get("result"), v.get("session_id"), bool(v.get("is_error")) or v.get("subtype") not in (None, "success")


# ---------- what each run cost (runs.jsonl) ----------
def usage_of(model_usage):
    """{input, output, cache_read, cache_write} summed over a modelUsage object's models."""
    out = {k: 0 for _, k in TOKENS}
    for u in (model_usage or {}).values() if isinstance(model_usage, dict) else ():
        for src, k in TOKENS:
            try:
                out[k] += int(u.get(src) or 0)
            except (AttributeError, TypeError, ValueError):
                pass
    return out


def cost_base(session):
    """What a --resume of `session` starts its counters from: the last cost-state line of its transcript (Claude Code
    2.1.337 restores it on a resume, -p included, so the result's total_cost_usd and modelUsage run on from there).
    (cost, tokens); (0, zeros) for a new worker or a transcript without one."""
    zero = (0.0, usage_of(None))
    if not session:
        return zero
    found = glob.glob(os.path.join(PROJECTS, "*", session + ".jsonl"))
    if not found:
        return zero
    try:
        with open(found[0], "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            at = len(m)
            while True:  # the last line whose type is cost-state (the words may stand inside other lines too)
                at = m.rfind(b'"cost-state"', 0, at)
                if at < 0:
                    return zero
                start = m.rfind(b"\n", 0, at) + 1
                end = m.find(b"\n", at)
                try:
                    line = json.loads(m[start:end if end >= 0 else len(m)].decode("utf-8"))
                except ValueError:
                    continue
                if isinstance(line, dict) and line.get("type") == "cost-state":
                    return float(line.get("totalCostUSD") or 0), usage_of(line.get("modelUsage"))
    except (OSError, ValueError, TypeError):
        return zero


def record_run(result, base, folder, ok, now=None):
    """One line in runs.jsonl for a finished run: when, its worker session, what it cost and its tokens, that run
    alone (the result's totals less `base`, what the resume restored). Nothing of the key, the brief or the report.
    Never raises: a run whose cost could not be recorded is still a run that worked."""
    now = time.time() if now is None else now
    try:
        total = float(result.get("total_cost_usd"))
    except (AttributeError, TypeError, ValueError):
        return None
    b_cost, b_tok = base
    tok = usage_of(result.get("modelUsage"))
    if total + 1e-9 >= b_cost:
        cost = total - b_cost
        tok = {k: max(0, v - b_tok.get(k, 0)) for k, v in tok.items()}
    else:  # the counter did not run on from the transcript's: the result is this run alone
        cost = total
    line = {"at": round(now, 3), "session": result.get("session_id"), "folder": os.path.basename(folder.rstrip("\\/")),
            "cost_usd": round(max(0.0, cost), 6), "tokens": tok, "ok": bool(ok)}
    try:
        os.makedirs(WORKER_DIR, exist_ok=True)
        with open(RUNS, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
        if os.path.getsize(RUNS) > RUNS_TRIM:
            keep = [r for r in runs() if r["at"] >= now - RUNS_KEEP]
            with open(RUNS + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in keep)
            os.replace(RUNS + ".tmp", RUNS)
    except OSError:
        pass
    return line


def runs():
    """Every recorded run, oldest first; lines that cannot be read are skipped."""
    out = []
    try:
        with open(RUNS, encoding="utf-8") as f:
            for raw in f:
                try:
                    r = json.loads(raw)
                    r["at"], r["cost_usd"] = float(r["at"]), float(r["cost_usd"])
                    out.append(r)
                except (ValueError, TypeError, KeyError):
                    continue
    except OSError:
        pass
    return out


# ---------- the spending section in Field Agents ----------
def extra_spent(m):
    """About what one session spent on extra usage since its mode began (statusline.py record_credit()): Claude Code's
    own cost figure for it, at API prices. None when the status line never gave one."""
    try:
        if m.get("cost") is None or m.get("cost0") is None:
            return None
        return max(0.0, float(m.get("carried") or 0) + float(m["cost"]) - float(m["cost0"]))
    except (TypeError, ValueError):
        return None


def day_start(now):
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def when_text(ts, now):
    """14:00 today, Mon 14:00 on another day."""
    return time.strftime("%H:%M" if day_start(ts) == day_start(now) else "%a %H:%M", time.localtime(ts))


def read_at(text):
    """An ISO time from claude-plus.local.json as epoch seconds (no offset: local time); None when it is not one."""
    try:
        return datetime.datetime.fromisoformat(str(text)).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def money(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if 0 <= v < 1e7 else None


def ledger():
    """The usage credits ledger (statusline.py spent_on_credits()): [{at, usd}], oldest first; bad lines skipped."""
    out = []
    try:
        with open(LEDGER, encoding="utf-8") as f:
            for raw in f:
                try:
                    r = json.loads(raw)
                    out.append({"at": float(r["at"]), "usd": float(r["usd"])})
                except (ValueError, TypeError, KeyError):
                    continue
    except OSError:
        pass
    return out


def month_start(now):
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def balance_view(now, rows, spent_of_row, kind):
    """About what is left of one kind's balance, or None when none was read (or it cannot be read).

        b = "balances"[kind] in claude-plus.local.json: amount and the time it was read (`at`)
        spent = the logged rows after `at` (strictly), each counted once
        left = amount - spent, never below 0
        usage credits: month = the monthly spend limit's left, limit - (spent then + logged after its own `at`);
            from a later calendar month on, limit - logged since that month's first day
        api credit: the grants it was read as, for the tooltip
    """
    v = read_json(LOCAL_FILE)
    b = ((v or {}).get("balances") or {}).get(kind) if isinstance(v, dict) else None
    if not isinstance(b, dict):
        return None
    amount, at = money(b.get("amount")), read_at(b.get("at"))
    if amount is None or at is None:
        return None
    after = [r for r in rows if r["at"] > at]
    spent = sum(spent_of_row(r) for r in after)
    out = {"left": round(max(0.0, amount - spent), 6), "amount": amount, "spent": round(spent, 6),
           "count": len(after), "read": when_text(at, now)}
    if kind == "usage_credits":
        m = b.get("month") if isinstance(b.get("month"), dict) else {}
        limit, m_spent, m_at = money(m.get("limit")), money(m.get("spent")), read_at(m.get("at"))
        if limit is not None and m_spent is not None and m_at is not None:
            if month_start(now) > m_at:  # a new month: its spend starts from nothing
                m_spent, m_at = 0.0, month_start(now) - 1e-3
            used = m_spent + sum(spent_of_row(r) for r in rows if r["at"] > m_at)
            out["month"] = {"left": round(max(0.0, limit - used), 6), "limit": limit}
    else:
        out["grants"] = [{"name": str(g.get("name")), "amount": money(g.get("amount")), "of": money(g.get("of"))}
                         for g in b.get("grants") or () if isinstance(g, dict) and money(g.get("amount")) is not None]
    return out


def spend_view(open_ids, now=None):
    """What Field Agents' spending section says, or None when no open session in `open_ids` is in the mode.

        in mode = every session whose record mode() keeps (open or closed: its spending happened)
        if none of open_ids is in it: none
        limit, until = the record whose reset is latest (all are used up until then)
        since = the earliest mode start among them
        extra = the sum of extra_spent() of those records (about); known = whether any gave a figure
        left = the latest record's spend_limit (a gateway sign-in only): used and limit in USD, exact
        credit = the worker runs since `since`, and since the start of today: cost, runs, tokens
        usageLeft, creditLeft = balance_view() of each kind: about what is left, when a balance was read
    """
    now = time.time() if now is None else now
    found = {}
    for path in glob.glob(os.path.join(STATE, "*.credit.json")):
        sid = os.path.basename(path)[:-len(".credit.json")]
        m = mode(sid, now)
        if m:
            found[sid] = m
    if not any(sid in found for sid in open_ids):
        return None
    last = max(found.values(), key=lambda m: m["resets_at"])
    since = min(m.get("since") or m["at"] for m in found.values())
    spent = [x for x in (extra_spent(m) for m in found.values()) if x is not None]
    newest = max(found.values(), key=lambda m: m["at"])
    left = None
    sp = newest.get("spend") or {}
    try:
        if sp.get("limit_usd") is not None and sp.get("used_usd") is not None:
            left = {"used": float(sp["used_usd"]), "limit": float(sp["limit_usd"]),
                    "left": max(0.0, float(sp["limit_usd"]) - float(sp["used_usd"]))}
    except (TypeError, ValueError):
        left = None
    rs, today = runs(), day_start(now)

    def total(rows):
        tok = sum(sum((r.get("tokens") or {}).values()) for r in rows if isinstance(r.get("tokens"), dict))
        return {"usd": round(sum(r["cost_usd"] for r in rows), 6), "runs": len(rows), "tokens": tok}
    ready, path = key_found()
    return {"limit": LIMIT_NAMES.get(last["limit"], last["limit"]), "until": until_text(last),
            "since": when_text(since, now), "sinceAt": since,
            "extra": round(sum(spent), 6) if spent else None, "extraLeft": left,
            "credit": total([r for r in rs if r["at"] >= since]), "today": total([r for r in rs if r["at"] >= today]),
            "ready": ready, "keyFile": path,
            "usageLeft": balance_view(now, ledger(), lambda r: r["usd"], "usage_credits"),
            "creditLeft": balance_view(now, rs, lambda r: r["cost_usd"], "api_credit")}


def parse_args(args):
    """(resume, brief file) from the command line, or None for a usage error. resume: None for a fresh worker (the
    default; --new, the default before 2026-12-12, is still accepted), "last" for --resume alone, else the session
    id given after it."""
    resume, rest, i = None, [], 0
    while i < len(args):
        a = args[i]
        if a == "--new":
            pass
        elif a == "--resume":
            if resume is not None:
                return None
            resume = "last"
            if i + 1 < len(args) and SESSION_ID.match(args[i + 1]):
                resume = args[i + 1].lower()
                i += 1
        elif a in ("-h", "--help", "/?"):
            return None
        else:
            rest.append(a)
        i += 1
    if len(rest) > 1 or ("--new" in args and resume):
        return None
    return resume, (rest[0] if rest else None)


def unc(folder):
    return folder.startswith(("\\\\", "//"))


def claude_argv(exe, folder):
    """How to start Claude Code in `folder` without cmd.exe changing it: cmd.exe cannot stand in a UNC folder
    (\\\\wsl.localhost\\...) and runs in the Windows folder instead, so a claude that is a .cmd (an npm install) is
    run as the program its shim names (node with the package's .js, or an .exe) there. [exe] in a local folder or for
    a claude.exe; None when a .cmd's program cannot be found."""
    if not unc(folder) or not exe.lower().endswith((".cmd", ".bat")):
        return [exe]
    try:
        with open(exe, encoding="utf-8", errors="replace") as f:
            found = [m for m in DP0_TARGET.findall(f.read()) if os.path.basename(m).lower() != "node.exe"]
    except OSError:
        return None
    if not found:
        return None
    target = os.path.join(os.path.dirname(exe), found[-1])
    if not os.path.isfile(target):
        return None
    if target.lower().endswith(".exe"):
        return [target]
    node = os.path.join(os.path.dirname(exe), "node.exe")
    node = node if os.path.isfile(node) else shutil.which("node")
    return [node, target] if node else None


def windows_folder(folder):
    """True for the Windows folder itself, where cmd.exe runs whatever it is given from a UNC folder."""
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    return folder_key(folder) == folder_key(root)


def worker(args):
    parsed = parse_args(args)
    if parsed is None:
        sys.stderr.write(USAGE + "\n")
        return 2
    resume, brief_file = parsed
    folder = os.getcwd()
    if windows_folder(folder):
        say("started in %s, where cmd.exe lands when it is called from a UNC folder (\\\\wsl.localhost\\...). Call "
            "cp-worker from that folder in PowerShell (cp-worker.exe) or Git Bash; reinstall claude-plus if "
            "cp-worker.exe is missing." % folder)
        return 2
    fb = fallback()
    key, _ = fb.api_key() if fb else (None, None)
    if not key:
        say("no API key found (ANTHROPIC_API_KEY in the environment or in %s); the worker needs one."
            % (fb.api_key_file() if fb else "the API credit's key file"))
        return 3
    try:
        if brief_file and brief_file != "-":
            with open(brief_file, encoding="utf-8-sig") as f:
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
    start = claude_argv(exe, folder)
    if not start:
        say("%s is a .cmd whose program could not be found, and cmd.exe cannot run in the UNC folder %s; nothing "
            "was started." % (exe, folder))
        return 2
    lock = take_lock(folder)
    try:
        session = resume
        if resume == "last":
            session = (workers().get(folder_key(folder)) or {}).get("session")
            if not session:
                say("no earlier worker in this folder to resume; run it without --resume for a fresh one.")
                return 2
        base = cost_base(session)  # what the resume will restore, so the run's own cost can be told apart
        argv = start + ["-p", "--permission-mode", "bypassPermissions", "--output-format", "json",
                        "--append-system-prompt", WORKER_RULES] + (["--resume", session] if session else [])
        try:
            r = subprocess.run(argv, input=brief.encode("utf-8"), capture_output=True, cwd=folder,
                               env=fb.api_env(key))
        except OSError as e:
            say("could not start Claude Code: %s" % e, key)
            return 1
        out = r.stdout.decode("utf-8", "replace")
        result, sid, failed = report_of(out)
        record_run(result_of(out), base, folder, not failed and not r.returncode and result is not None)
        if sid and not failed:
            save_worker(folder, sid)
        if failed or r.returncode or result is None:
            why = (result or r.stderr.decode("utf-8", "replace") or out or "no output").strip()[-1500:]
            say("the worker failed (exit code %d): %s%s" % (r.returncode, why,
                "\nRun it again without --resume to start a fresh worker." if session else ""), key)
            return 1
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        sys.stdout.write(result.replace(key, "sk-…").rstrip() + "\n" + ("\n" + SESSION_LINE % (sid, sid) + "\n"
                                                                         if sid else ""))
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
    if sys.argv[1:2] == ["--opus-lead"]:
        sys.exit(opus_lead(sys.argv[2:]))
    sys.exit(worker(sys.argv[1:]))
