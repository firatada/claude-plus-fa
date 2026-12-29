"""Claude Code's own sign-in, as Field Agents sees it: when it has ended or ends soon, and Sign In, which runs Claude
Code's own `claude auth login` with no console window (the browser opens, the person approves there).

Claude Code alone signs in. This file never reads, copies, logs, sends or writes a token, a code or a password:
from ~/.claude/.credentials.json it takes the one field `refreshTokenExpiresAt` (a time) and the file's own time;
`claude auth login` gets no standard input and its standard output (which carries the sign-in address) is thrown
away unread; only its error output's last line is kept for the failure's words, with anything token-like masked.

Measured on Claude Code 2.1.358, 2026-12-29 (trials.md that day):
- An ended sign-in reaches the transcript as a `<synthetic>` assistant line with `isApiErrorMessage` true, `error`
  "authentication_failed" and words such as "Login reached its time limit · Please run /login" (older:
  "Login expired · Please run /login", "OAuth token revoked · Please run /login", "Please run /login · API Error:
  401 OAuth access token has expired"). A Cloudflare challenge gets the same `error` with `apiErrorStatus` 403
  ("Please run /login · API Error: 403 Attention Required! | Cloudflare"): not an ended sign-in.
- `claude auth status` says "loggedIn": true after the end too (its "loginExpiresAt" is refreshTokenExpiresAt):
  it cannot tell an ended sign-in.
- `claude auth login` with no console and no input prints "Opening browser to sign in…", opens the browser
  (`rundll32 url,OpenURL <address>`), waits on a 127.0.0.1 port for the browser's return and ends by itself: 1 with
  "Couldn't log in: <why>" on its error output when the sign-in fails. No code is typed on the same PC: the browser
  returns to that port (its "Paste code here if prompted >" is only for a browser on another machine).
- Open sessions go on by themselves after a sign-in: the turn that failed stays failed, the next prompt works
  (2026-10-20: one session signed in with /login, another open one answered "devam" 6 s later with no /login).
"""
import os, re, subprocess, threading, time

HOME = os.path.expanduser("~")
CRED = os.path.join(HOME, ".claude", ".credentials.json")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
SOON = 3 * 86400       # the quiet line shows this long before the sign-in ends
WAIT_MAX = 600         # Sign In waits this long for the browser's approval, then says it took too long
DONE_FOR = 8           # the success line stays this long, then the line goes
CREATE_NO_WINDOW = 0x08000000
# Claude Code's words for an ended claude.ai sign-in (the line also says "/login"); an API key's refusal has others
ENDED_WORDS = ("Login expired", "Login reached its time limit", "OAuth token revoked",
               "OAuth access token has expired", "OAuth token has expired")
END_FIELD = re.compile(rb'"refreshTokenExpiresAt"\s*:\s*(\d{10,})')
# set in the environment or in settings.json "env", Claude Code signs in another way (an API key, a gateway, a
# cloud provider): the claude.ai sign-in's end does not stop it, so nothing is said
OTHER_WAY = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
             "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_OAUTH_TOKEN")
TOKENISH = re.compile(r"(sk-ant-[\w-]+|[A-Za-z0-9_\-]{32,})")


def text_of(message):
    c = (message or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def ended_line(o):
    """True when this transcript line is Claude Code saying its claude.ai sign-in ended (the turn stopped there)."""
    if not isinstance(o, dict) or o.get("type") != "assistant" or not o.get("isApiErrorMessage"):
        return False
    if o.get("error") != "authentication_failed" or o.get("apiErrorStatus") == 403:
        return False
    t = text_of(o.get("message"))
    return "/login" in t and any(w in t for w in ENDED_WORDS)


def login_end(path=CRED):
    """(when the claude.ai sign-in ends, epoch seconds, or None; the file's time or None). Only the one field is
    matched in the file's bytes; nothing else in them is kept."""
    try:
        st = os.stat(path)
        with open(path, "rb") as f:
            m = END_FIELD.search(f.read())
    except OSError:
        return None, None
    return (int(m.group(1)) / 1000 if m else None), st.st_mtime


def other_way(env=None, settings=SETTINGS):
    """True when Claude Code here signs in another way than claude.ai (see OTHER_WAY, or an apiKeyHelper)."""
    env = os.environ if env is None else env
    if any(env.get(k) for k in OTHER_WAY):
        return True
    try:
        import json
        with open(settings, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(s, dict):
        return False
    if s.get("apiKeyHelper"):
        return True
    e = s.get("env")
    return isinstance(e, dict) and any(e.get(k) for k in OTHER_WAY)


def resolved(ended_at, end, mtime, now):
    """A turn that stopped at `ended_at` no longer means the sign-in is over: Claude Code wrote its sign-in after it
    and that sign-in has not ended."""
    return bool(mtime and end and mtime > ended_at and end > now)


def plain_why(code, err_text, timed_out):
    """The failure's words: why the sign-in did not finish, in plain words."""
    if timed_out:
        return "nobody approved it in the browser within 10 minutes"
    last = [l.strip() for l in (err_text or "").splitlines() if l.strip()]
    line = last[-1] if last else ""
    low = line.lower()
    if any(k in low for k in ("econnrefused", "enotfound", "etimedout", "eai_again", "network", "socket hang up")):
        return "Claude could not be reached. Check the internet connection"
    if "cancel" in low or "denied" in low or "access_denied" in low:
        return "the sign-in was cancelled in the browser"
    if line.startswith("Couldn't log in: "):
        line = line[len("Couldn't log in: "):]
    line = TOKENISH.sub("…", line).rstrip(".")[:160]
    return ("Claude Code said: " + line) if line else "Claude Code stopped (exit code %s)" % code


def kill_tree(pid):
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW,
                       timeout=15)
    except Exception:
        pass


class Login:
    """Sign In: one `claude auth login` at a time, hidden. state: "idle", "waiting" (the browser's approval),
    "done" (it signed in), "failed" (with why). Never more than one run."""

    def __init__(self, argv, env=None, log=None, popen=subprocess.Popen, clock=time.time, wait_max=WAIT_MAX):
        self.argv, self.env, self.log = list(argv), env, log or (lambda *a: None)
        self.popen, self.clock, self.wait_max = popen, clock, wait_max
        self.state, self.why, self.at, self.proc, self.n = "idle", None, 0, None, 0
        self.lock = threading.Lock()

    def start(self):
        """Runs Claude Code's own sign-in with no window. True once it runs (or already ran), else False with why."""
        with self.lock:
            if self.state == "waiting":
                return True
            try:
                p = self.popen(self.argv + ["auth", "login"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW,
                               env=self.env() if callable(self.env) else self.env, cwd=HOME)
            except OSError as e:
                self.state, self.why, self.at = "failed", "Claude Code could not be started (%s)" % (
                    e.strerror or type(e).__name__), self.clock()
                self.n += 1
                self.log("sign-in could not start: %s" % type(e).__name__)
                return False
            self.proc, self.state, self.why, self.at = p, "waiting", None, self.clock()
            self.n += 1
            n = self.n
        self.log("sign-in started")
        threading.Thread(target=self.wait, args=(p, n), daemon=True).start()
        return True

    def wait(self, p, n):
        err = []
        reader = threading.Thread(target=lambda: err.append(p.stderr.read() if p.stderr else b""), daemon=True)
        reader.start()
        timed_out = False
        try:
            code = p.wait(timeout=self.wait_max)
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_tree(p.pid)
            try:
                code = p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                code = None
        reader.join(5)
        if p.stderr:
            try:
                p.stderr.close()  # one pipe per sign-in, closed here whether it worked, failed or was cancelled
            except OSError:
                pass
        with self.lock:
            if n != self.n or self.state != "waiting":  # cancelled, or a newer run
                return
            raw = err[0] if err else b""
            text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
            if code == 0 and not timed_out:
                self.state, self.why = "done", None
            else:
                self.state, self.why = "failed", plain_why(code, text, timed_out)
            self.at, self.proc = self.clock(), None
        self.log("sign-in %s" % ("worked" if self.state == "done" else "failed (exit code %s%s)" % (
            code, ", timed out" if timed_out else "")))

    def cancel(self):
        """Cancel while waiting: the run is ended; the line goes back to how it was before Sign In."""
        with self.lock:
            p, waiting = self.proc, self.state == "waiting"
            if waiting:
                self.state, self.why, self.proc, self.at = "idle", None, None, self.clock()
                self.n += 1
        if waiting and p:
            kill_tree(p.pid)
            self.log("sign-in cancelled")
        return waiting

    def forget(self):
        """The sign-in is good again (signed in elsewhere too): a failure or success line has nothing left to say."""
        with self.lock:
            if self.state in ("failed", "done"):
                self.state, self.why = "idle", None


def view(now, end, ended_at, mtime, login, other=False):
    """The line's state for the page, or None: {"state": "waiting" | "failed" | "done" | "ended" | "soon",
    "why" (failed), "end" (soon: epoch ms), "n" (the run's id)}.
    ended_at: the newest turn of a Windows session that stopped on an ended sign-in, or None."""
    if other:
        return None
    over = (end is not None and end <= now) or bool(ended_at and not resolved(ended_at, end, mtime, now))
    soon = end is not None and not over and end - now < SOON
    st = login.state if login else "idle"
    if st == "done" and now - login.at >= DONE_FOR:
        st = "idle"
    if st == "failed" and not over and not soon:  # signed in some other way meanwhile
        login.forget()
        st = "idle"
    if st != "idle":
        return {"state": st, "why": login.why, "n": login.n, "soon": soon,
                "end": int(end * 1000) if end else None}
    if over:
        return {"state": "ended", "n": login.n if login else 0}
    if soon:
        return {"state": "soon", "end": int(end * 1000), "n": login.n if login else 0}
    return None
