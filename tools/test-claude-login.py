# Claude Code's own sign-in in Field Agents (agent-panel-claude-login.py, agent-panel.pyw, agent-panel.html), asked
# 2026-12-28 after a user's "Login reached its time limit · Please run /login":
#   - an ended sign-in is known from Claude Code's own line in the transcript (the words it uses for a claude.ai
#     sign-in that ended, a 403 Cloudflare challenge and an API key's refusal never), or from refreshTokenExpiresAt
#     having passed; 3 days before it a quiet line; nothing for whoever signs in another way (an API key, a gateway,
#     a cloud provider);
#   - only refreshTokenExpiresAt is taken from the credentials file; the module never names any other field;
#   - Sign In runs `claude auth login` with no window, no input and its output unread: one at a time; it worked, it
#     failed (why, in plain words, nothing token-like), it took too long, Cancel ends it — on a stand-in `claude`;
#   - the panel's parts (taken out by ast): a session's last turn stopping on it, the card's reason until Claude Code
#     signs in again after it, a WSL distro's session never "resolved" by this PC's file, the line counting only
#     this PC's sessions, the cache's red ! left out for such a card, Sign In and Cancel;
#   - the page in headless Edge, both docks and reduced motion: each state's words and buttons, red for ended and
#     failed, Sign In busy at the press with one call for two presses, Cancel, the drawn tick, the line leaving,
#     4.5:1 words, the card's "Sign-in ended" in dark red with its tooltip.
#   - it ships: the update MANIFEST, uninstall and the bug report's own-files list name it.
# Run: python -I tools/test-claude-login.py   (CLAUDE_LOGIN_ROOT=<folder> runs it on another copy)
import ast
import base64
import datetime
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("CLAUDE_LOGIN_ROOT") or os.path.dirname(HERE)
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(HERE, "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
MOD = os.path.join(ROOT, "agent-panel-claude-login.py")


def load():
    spec = importlib.util.spec_from_file_location("agent_panel_claude_login", MOD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def line(text, error="authentication_failed", status=None, synthetic=True, api=True, ts="2026-12-28T10:00:00.000Z"):
    o = {"type": "assistant", "timestamp": ts, "message": {"model": "<synthetic>" if synthetic else "claude-opus-5-5",
                                                           "content": [{"type": "text", "text": text}]}}
    if api:
        o["isApiErrorMessage"] = True
    if error:
        o["error"] = error
    if status:
        o["apiErrorStatus"] = status
    return o


class Recognised(unittest.TestCase):
    def setUp(self):
        self.m = load()

    def test_claude_codes_words_for_an_ended_sign_in(self):
        for t in ("Login reached its time limit · Please run /login", "Login expired · Please run /login",
                  "OAuth token revoked · Please run /login",
                  "Please run /login · API Error: 401 OAuth access token has expired. Re-authenticate to continue."):
            self.assertTrue(self.m.ended_line(line(t, status=401 if "401" in t else None)), t)

    def test_what_is_not_an_ended_sign_in(self):
        no = [line("Please run /login · API Error: 403 Attention Required! | Cloudflare", status=403),  # a challenge
              line("Invalid API key · Please run /login"),           # an API key's refusal: another way of signing in
              line("Login expired · Please run /login", error="rate_limit"),
              line("Login expired · Please run /login", api=False),  # Claude's own words about logins
              line("Login expired"),                                 # no /login: not Claude Code's notice
              {"type": "user", "message": {"content": "Login expired · Please run /login"}}, None, "x"]
        for o in no:
            self.assertFalse(self.m.ended_line(o), o)


class TheFile(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-login-")
        self.addCleanup(shutil.rmtree, self.d, True)

    def write(self, obj, name=".credentials.json"):
        p = os.path.join(self.d, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def test_only_the_end_is_taken(self):
        p = self.write({"mcpOAuth": {"x": {"accessToken": "made-up"}},
                        "claudeAiOauth": {"accessToken": "made-up-a", "refreshToken": "made-up-r", "expiresAt": 1,
                                          "refreshTokenExpiresAt": 1798000000123, "scopes": ["user:inference"]}})
        end, mtime = self.m.login_end(p)
        self.assertAlmostEqual(end, 1798000000.123, places=3)
        self.assertAlmostEqual(mtime, os.path.getmtime(p), places=3)

    def test_no_file_no_field(self):
        self.assertEqual(self.m.login_end(os.path.join(self.d, "none.json")), (None, None))
        p = self.write({"mcpOAuth": {}})
        self.assertIsNone(self.m.login_end(p)[0])

    def test_the_module_names_no_secret_field_and_keeps_nothing_else(self):
        with open(MOD, encoding="utf-8") as f:
            src = f.read()
        # no other field of the credentials file is ever named: not the tokens, not the block that holds them
        self.assertEqual(re.findall(r"\b(accessToken|refreshToken|claudeAiOauth|mcpOAuth)\b", src), [])
        body = src[src.index("def login_end("):src.index("def other_way(")]
        self.assertNotIn("json", body)  # the one field matched in its bytes; the file is never parsed whole
        self.assertIn("END_FIELD.search", body)
        self.assertNotIn("print(", src)
        self.assertNotIn("stdout.read", src)  # what `claude auth login` prints (the sign-in address) is never read

    def test_another_way_of_signing_in(self):
        none = self.write({}, "settings.json")
        self.assertFalse(self.m.other_way({}, none))
        for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
                  "CLAUDE_CODE_USE_VERTEX"):
            self.assertTrue(self.m.other_way({k: "1"}, none), k)
        self.assertFalse(self.m.other_way({"ANTHROPIC_API_KEY": ""}, none))
        self.assertTrue(self.m.other_way({}, self.write({"env": {"ANTHROPIC_BASE_URL": "https://gw"}}, "s2.json")))
        self.assertTrue(self.m.other_way({}, self.write({"apiKeyHelper": "x.cmd"}, "s3.json")))
        self.assertFalse(self.m.other_way({}, os.path.join(self.d, "missing.json")))


class FakeLogin:
    def __init__(self, state="idle", why=None, at=0, n=0):
        self.state, self.why, self.at, self.n = state, why, at, n

    def forget(self):
        if self.state in ("failed", "done"):
            self.state = "idle"


class TheLine(unittest.TestCase):
    NOW = 2_000_000_000.0
    D = 86400

    def setUp(self):
        self.m = load()

    def v(self, end, stop=None, mtime=None, login=None, other=False):
        return self.m.view(self.NOW, end, stop, mtime, login, other)

    def test_states(self):
        N, D = self.NOW, self.D
        self.assertIsNone(self.v(N + 10 * D, mtime=N - D))                      # nothing to say
        self.assertIsNone(self.v(None))                                          # no claude.ai sign-in
        soon = self.v(N + 2 * D, mtime=N - D)
        self.assertEqual(soon["state"], "soon")
        self.assertEqual(soon["end"], int((N + 2 * D) * 1000))
        self.assertIsNone(self.v(N + 3 * D + 60))                                # just over 3 days: not yet
        self.assertEqual(self.v(N - 1)["state"], "ended")                        # the end passed
        self.assertEqual(self.v(N + 20 * D, stop=N - 60, mtime=N - D)["state"], "ended")  # a turn stopped on it
        self.assertIsNone(self.v(N + 20 * D, stop=N - 60, mtime=N - 30))         # signed in after it
        self.assertEqual(self.v(None, stop=N - 60, mtime=N - 30)["state"], "ended")  # no sign-in left in the file
        for end in (N - 1, N + 2 * D):
            self.assertIsNone(self.v(end, other=True))                           # an API key: never
            self.assertIsNone(self.v(end, stop=N - 60, other=True))

    def test_the_run_wins(self):
        N, D = self.NOW, self.D
        self.assertEqual(self.v(N - 1, login=FakeLogin("waiting", n=3)), {"state": "waiting", "why": None, "n": 3,
                                                                          "soon": False, "end": int((N - 1) * 1000)})
        f = self.v(N - 1, login=FakeLogin("failed", "Claude could not be reached", n=4))
        self.assertEqual((f["state"], f["why"]), ("failed", "Claude could not be reached"))
        self.assertEqual(self.v(N + 20 * D, login=FakeLogin("done", at=N - 2))["state"], "done")
        self.assertIsNone(self.v(N + 20 * D, login=FakeLogin("done", at=N - 9)))  # the success line went
        lg = FakeLogin("failed", "x")
        self.assertIsNone(self.v(N + 20 * D, login=lg))                          # signed in some other way since
        self.assertEqual(lg.state, "idle")
        self.assertTrue(self.v(N + 2 * D, login=FakeLogin("waiting"))["soon"])   # Cancel goes back to the quiet line

    def test_plain_why(self):
        w = self.m.plain_why
        self.assertEqual(w(1, "Couldn't log in: connect ECONNREFUSED 127.0.0.1:9\n", False),
                         "Claude could not be reached. Check the internet connection")
        self.assertEqual(w(1, "", True), "nobody approved it in the browser within 10 minutes")
        self.assertEqual(w(1, "Couldn't log in: access_denied", False), "the sign-in was cancelled in the browser")
        said = w(1, "Couldn't log in: bad grant sk-ant-ort01-abcdefghijklmnopqrstuvwxyz0123456789 for x", False)
        self.assertNotIn("sk-ant", said)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123456789", said)
        self.assertTrue(said.startswith("Claude Code said: bad grant"))
        self.assertEqual(w(3, "", False), "Claude Code stopped (exit code 3)")


STAND_IN = r'''
import os, sys, time
d = os.path.dirname(os.path.abspath(__file__))
mode = open(os.path.join(d, "mode")).read().strip()
open(os.path.join(d, "ran"), "a").write(" ".join(sys.argv[1:]) + "|stdin:" + repr(sys.stdin.read() if sys.stdin else None) + "|%d\n" % os.getpid())
if mode == "ok":
    time.sleep(0.3); print("Login successful."); sys.exit(0)
if mode == "fail":
    print("Opening browser to sign in…"); sys.stderr.write("Couldn't log in: connect ECONNREFUSED 127.0.0.1:9\n"); sys.exit(1)
time.sleep(60)
'''


class Runner(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-login-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.script = os.path.join(self.d, "claude.py")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write(STAND_IN)
        self.logs = []

    def run_mode(self, mode, wait_max=30, **kw):
        with open(os.path.join(self.d, "mode"), "w") as f:
            f.write(mode)
        env = dict(os.environ)
        lg = self.m.Login([sys.executable, self.script], env=lambda: env, log=self.logs.append, wait_max=wait_max, **kw)
        return lg

    def until(self, lg, states, t=20):
        end = time.time() + t
        while lg.state not in states and time.time() < end:
            time.sleep(0.05)
        return lg.state

    def ran(self):
        p = os.path.join(self.d, "ran")
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return f.read().splitlines()

    def test_it_signs_in(self):
        lg = self.run_mode("ok")
        self.assertTrue(lg.start())
        self.assertEqual(lg.state, "waiting")
        self.assertEqual(self.until(lg, ("done", "failed")), "done")
        r = self.ran()
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0].startswith("auth login|stdin:''"), r)  # its own sign-in, no input at all
        self.assertEqual(self.logs, ["sign-in started", "sign-in worked"])

    def test_it_fails_with_why(self):
        lg = self.run_mode("fail")
        lg.start()
        self.assertEqual(self.until(lg, ("done", "failed")), "failed")
        self.assertEqual(lg.why, "Claude could not be reached. Check the internet connection")
        self.assertTrue(any("failed (exit code 1" in l for l in self.logs), self.logs)
        self.assertFalse(any("ECONNREFUSED" in l or "browser" in l for l in self.logs))  # no words of its own logged

    def test_one_at_a_time_and_cancel(self):
        lg = self.run_mode("hang")
        lg.start()
        lg.start()
        time.sleep(1.5)
        self.assertEqual(len(self.ran()), 1)
        pid = int(self.ran()[0].rsplit("|", 1)[1])
        n = lg.n
        self.assertTrue(lg.cancel())
        self.assertEqual(lg.state, "idle")
        self.assertGreater(lg.n, n)
        time.sleep(1.0)
        alive = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True).stdout
        self.assertNotIn(str(pid), alive)
        self.assertFalse(lg.cancel())  # nothing waits any more
        self.assertIn("sign-in cancelled", self.logs)

    def test_too_long(self):
        lg = self.run_mode("hang", wait_max=1)
        lg.start()
        self.assertEqual(self.until(lg, ("failed",), 25), "failed")
        self.assertEqual(lg.why, "nobody approved it in the browser within 10 minutes")

    def test_no_window_no_input_output_unread(self):
        got = {}

        class P:
            pid, stderr = 0, None
            def wait(self, timeout=None):
                return 0

        def popen(argv, **kw):
            got.update(kw, argv=argv)
            return P()
        lg = self.m.Login(["C:/x/claude.exe"], env=lambda: {"A": "1"}, popen=popen)
        lg.start()
        self.until(lg, ("done",), 5)
        self.assertEqual(got["argv"], ["C:/x/claude.exe", "auth", "login"])
        self.assertEqual(got["creationflags"], 0x08000000)
        self.assertEqual(got["stdin"], subprocess.DEVNULL)
        self.assertEqual(got["stdout"], subprocess.DEVNULL)
        self.assertEqual(got["stderr"], subprocess.PIPE)  # all three given: tools/test-std-handles.py
        self.assertEqual(got["env"], {"A": "1"})

    def test_cannot_start(self):
        def popen(argv, **kw):
            raise FileNotFoundError(2, "The system cannot find the file specified")
        lg = self.m.Login(["C:/none/claude.exe"], popen=popen)
        self.assertFalse(lg.start())
        self.assertEqual(lg.state, "failed")
        self.assertIn("could not be started", lg.why)


class Shipped(unittest.TestCase):
    def test_installed_updated_removed_and_known_to_the_report(self):
        spec = importlib.util.spec_from_file_location("upd_under_test", os.path.join(ROOT, "agent-panel-update.py"))
        upd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upd)
        self.assertIn(("agent-panel-claude-login.py", ".claude/agent-panel-claude-login.py", "panel"), upd.MANIFEST)
        for name in ("uninstall.py", "agent-panel-report.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                self.assertIn('"agent-panel-claude-login.py"', f.read(), name)


# ----- the panel's parts, taken out of agent-panel.pyw by ast -----
def pyw_ns(names, cls_methods=()):
    path = os.path.join(ROOT, "agent-panel.pyw")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            keep.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            keep.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "Panel":
            for m in node.body:
                if isinstance(m, ast.FunctionDef) and m.name in cls_methods:
                    keep.append(m)
    ns = {"os": os, "json": json, "re": re, "datetime": datetime, "time": time, "importlib": importlib,
          "__file__": path, "append_log": lambda *a: None, "PANEL_LOG": os.devnull}
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), ns)
    return ns


class Panel(unittest.TestCase):
    NOW = 2_000_000_000.0

    def setUp(self):
        self.ns = pyw_ns({"TURN_LINE", "AT_LOOK", "last_at", "last_turn", "signin_stop", "login_mod", "_LOGIN", "LOGIN_PY"},
                         ("card_signin", "signin_view", "signin_start", "signin_cancel"))
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-login-")
        self.addCleanup(shutil.rmtree, self.d, True)

    def transcript(self, *objs):
        p = os.path.join(self.d, "t.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            for o in objs:
                f.write(json.dumps(o, separators=(",", ":"), ensure_ascii=False) + "\n")  # as Claude Code writes
        return p

    def turn(self, p):
        at, o = self.ns["last_turn"](p, os.path.getsize(p))
        return at, self.ns["signin_stop"](o, at)

    def test_a_turn_that_stopped_on_it(self):
        prompt = {"type": "user", "timestamp": "2026-12-28T09:59:00.000Z", "message": {"content": "go on"}}
        stop = line("Login reached its time limit · Please run /login")
        system = {"type": "system", "subtype": "turn_duration", "timestamp": "2026-12-28T10:00:01.000Z"}
        at, si = self.turn(self.transcript(prompt, stop, system))
        self.assertEqual(si, at)
        self.assertAlmostEqual(at, datetime.datetime(2026, 12, 28, 10, tzinfo=datetime.timezone.utc).timestamp())
        later = {"type": "user", "timestamp": "2026-12-28T10:05:00.000Z", "message": {"content": "devam"}}
        self.assertIsNone(self.turn(self.transcript(prompt, stop, system, later))[1])  # it went on
        cf = line("Please run /login · API Error: 403 Attention Required! | Cloudflare", status=403)
        self.assertIsNone(self.turn(self.transcript(prompt, cf))[1])
        p = self.transcript(prompt)
        self.assertEqual(self.ns["last_at"](p, os.path.getsize(p)),  # last_at() still gives the time alone
                         datetime.datetime(2026, 12, 28, 9, 59, tzinfo=datetime.timezone.utc).timestamp())

    def panel(self, sessions, login=None):
        ns = self.ns

        class P:
            card_signin, signin_view = ns["card_signin"], ns["signin_view"]
            signin_start, signin_cancel = ns["signin_start"], ns["signin_cancel"]
        p = P()
        p.sessions, p.returns, p.login_run, p.last_scan = sessions, {"glm": {}}, login, 5
        return p

    def test_cards_and_the_line(self):
        N, D = self.NOW, 86400
        s_win = {"id": "a", "signin": N - 60, "distro": None}
        s_wsl = {"id": "b", "signin": N - 30, "distro": "Ubuntu"}
        s_glm = {"id": "glm", "signin": N - 10, "distro": None}
        p = self.panel([s_win, s_wsl, s_glm, {"id": "c", "distro": None}])
        self.assertEqual(p.card_signin(s_win, N, N + 20 * D, N - D, False), {"wsl": None})
        self.assertIsNone(p.card_signin(s_win, N, N + 20 * D, N - 5, False))            # signed in after it
        self.assertEqual(p.card_signin(s_wsl, N, N + 20 * D, N - 5, False), {"wsl": "Ubuntu"})  # its own sign-in
        self.assertIsNone(p.card_signin(s_win, N, N + 20 * D, N - D, True))             # an API key here
        self.assertIsNone(p.card_signin({"id": "c"}, N, N + 20 * D, N - D, False))
        # the line counts this PC's sessions on Claude: the WSL and GLM ones' stops do not end it
        self.assertEqual(p.signin_view(N, N + 20 * D, N - 45, False), None)  # signed in after a's stop (N - 60)
        self.assertEqual(p.signin_view(N, N + 20 * D, N - 90, False)["state"], "ended")
        self.assertIsNone(self.panel([s_wsl, s_glm]).signin_view(N, N + 20 * D, N - D, False))

    def test_sign_in_and_cancel_calls(self):
        calls = []

        class R:
            state = "idle"
            def start(self):
                calls.append("start"); self.state = "waiting"; return True
            def cancel(self):
                calls.append("cancel"); self.state = "idle"; return True
        p = self.panel([], R())
        p.login_runner = lambda: p.login_run
        self.assertEqual(p.signin_start(), {"state": "waiting"})
        self.assertEqual(p.last_scan, 0)  # pushed at once
        self.assertEqual(p.signin_cancel(), {"state": "idle"})
        self.assertEqual(calls, ["start", "cancel"])
        q = self.panel([], None)
        q.login_runner = lambda: None
        self.assertTrue(q.signin_start()["err"])

    def test_state_and_cache(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = f.read()
        body = src[src.index("    def state(self):"):src.index("        out[\"spend\"] = spend_of(")]
        self.assertIn('if (warn or keep) and not stopped.get(s["id"]) else None', body)  # no red ! on such a card
        self.assertIn('"signin": stopped.get(s["id"]),', body)
        self.assertIn('"signin": self.signin_view(now, end, mtime, other)', body)
        ka = src[src.index("    def check_keepalive(self):"):src.index("    def keep_alive(self, s):")]
        self.assertIn('if s.get("signin"):', ka)  # no keep-alive for it either


# ----- the page in headless Edge -----
STUB = r"""<script>
window.calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  calls.push([k].concat(a));
  return new Promise(() => {});  // never answers: the page holds its own state until the panel pushes
}})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const out = {};
  try {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  window.dispatchEvent(new Event("pywebviewready"));
  const base = {sessions: [], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500,
                claude: null, strip: true, reply: true};
  const feed = (signin, sessions) => app.update(Object.assign({}, base, {signin, sessions: sessions || []}));
  const el = document.getElementById("login");
  const lum = c => { const v = c.match(/[\d.]+/g).slice(0, 3).map(Number).map(x => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; });
                     return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
  const look = () => {
    const s = getComputedStyle(el), r = el.getBoundingClientRect();
    return {hidden: el.hidden, cls: el.className, t: (el.querySelector(".lt") || {}).textContent || "",
            sub: el.querySelector(".ls") && !el.querySelector(".ls").hidden ? el.querySelector(".ls").textContent : "",
            btns: [...el.querySelectorAll("button")].map(b => [b.textContent, b.dataset.a, b.className, b.getAttribute("aria-disabled"),
                                                              b.dataset.full || "", getComputedStyle(b, "::before").animationName]),
            tick: !!el.querySelector(".tick svg"), tickAnim: el.querySelector(".tick circle") ? getComputedStyle(el.querySelector(".tick circle")).animationName : null,
            contrast: el.querySelector(".lt") ? Math.min(ratio(getComputedStyle(el.querySelector(".lt")).color, s.backgroundColor),
                                                       el.querySelector(".ls").hidden ? 99 : ratio(getComputedStyle(el.querySelector(".ls")).color, s.backgroundColor)) : null,
            bg: s.backgroundColor, top: r.top, bottom: r.bottom, left: r.left, right: r.right, w: r.width,
            status: el.querySelector(".lt") ? el.querySelector(".lt").getAttribute("role") : null};
  };
  out.strip = document.body.classList.contains("top") ? parseFloat(getComputedStyle(document.body).getPropertyValue("--strip")) : 0;
  feed(null); await wait(30); out.none = look();
  feed({state: "ended", n: 0}); await wait(50); out.ended = look();
  out.updBelow = document.getElementById("upd").getBoundingClientRect().bottom;
  const press = a => el.querySelector(`button[data-a="${a}"]`).click();
  press("signin"); await wait(20); out.pressed = look(); out.callsAfterPress = calls.filter(c => c[0] === "signin").length;
  press("busy"); el.querySelector("button[aria-disabled]").click(); await wait(20);
  out.callsAfterSecond = calls.filter(c => c[0] === "signin").length;
  feed({state: "ended", n: 0}); await wait(20); out.olderPush = look();  // an older push does not undo the press
  feed({state: "waiting", n: 1, soon: false}); await wait(20); out.waiting = look();
  press("cancel"); await wait(20); out.cancelled = look(); out.cancelCalls = calls.filter(c => c[0] === "signin_cancel").length;
  feed({state: "failed", why: "Claude could not be reached. Check the internet connection", n: 2}); await wait(20); out.failed = look();
  feed({state: "done", n: 3}); await wait(80); out.done = look();
  feed(null); await wait(400); out.gone = look();
  feed({state: "soon", end: Date.now() + 2 * 86400000 + 60000, n: 3}); await wait(50); out.soon = look();
  feed({state: "soon", end: Date.now() + 5 * 3600000, n: 3}); await wait(20); out.soonHours = look().t;
  feed(null); await wait(300);
  const S = o => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, age: "2h", status: "idle", ctx: 40, cache: null}, o);
  feed(null, [S({id: "w", title: "on this PC", signin: {wsl: null}}), S({id: "u", title: "in Ubuntu", distro: "Ubuntu", signin: {wsl: "Ubuntu"}}),
              S({id: "p", title: "plain"})]);
  await wait(80);
  const card = id => [...document.querySelectorAll(".card[data-id]")].find(c => c.dataset.id === id);
  out.cards = ["w", "u", "p"].map(id => { const f = card(id).querySelector(".flags"), c = getComputedStyle(f);
    return [f.textContent, f.classList.contains("stop"), f.dataset.full || "", c.color, card(id).getAttribute("aria-label")]; });
  out.cardBg = getComputedStyle(card("w")).backgroundColor;
  } catch (e) { out.error = String(e && e.stack || e); }
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})();
</script>"""


def edge_page(dock, still=False):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
        page = page.replace("<!--report-->", f.read(), 1)
    strips = {}  # the heroes, as the panel puts them in (mascot_js())
    for name in ("hero-sleep", "hero-idle", "hero-sleep@2x", "hero-idle@2x"):
        with open(os.path.join(ROOT, "mascot", name + ".webp"), "rb") as f:
            strips[name] = "data:image/webp;base64," + base64.b64encode(f.read()).decode("ascii")
    page = page.replace("/*MASCOT*/", "window.MASCOT = %s;" % json.dumps(strips), 1)
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 486)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-login-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=10000",
                            "--dump-dom", "--window-size=1700,1000", "--force-device-scale-factor=1"] +
                           (["--force-prefers-reduced-motion"] if still else []) + ["file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    def check(self, o, still=False, top=False):
        self.assertTrue(o["none"]["hidden"])
        e = o["ended"]
        self.assertFalse(e["hidden"])
        self.assertEqual(e["cls"], "bad")
        self.assertEqual(e["t"], "Your sign-in to Claude has ended, so your sessions can't answer.")
        self.assertIn("Don't worry, your sessions and their work stay as they are.", e["sub"])
        self.assertEqual([b[:3] for b in e["btns"]], [["Sign In", "signin", "btn go"]])
        self.assertIn("Opens your browser", e["btns"][0][4])
        self.assertGreaterEqual(e["contrast"], 4.5)
        self.assertEqual(e["status"], "status")
        p = o["pressed"]  # busy at the press, before the panel answers
        self.assertEqual([b[:4] for b in p["btns"]], [["Signing In…", "busy", "btn go busy", "true"], ["Cancel", "cancel", "btn", None]])
        self.assertEqual(p["t"], "Waiting for you to approve the sign-in in your browser…")
        self.assertEqual(p["btns"][0][5], "none" if still else "spin")
        self.assertEqual(o["callsAfterPress"], 1)
        self.assertEqual(o["callsAfterSecond"], 1)
        self.assertEqual(o["olderPush"]["btns"][0][0], "Signing In…")
        self.assertEqual(o["waiting"]["btns"][0][0], "Signing In…")
        self.assertEqual(o["waiting"]["cls"], "")
        c = o["cancelled"]
        self.assertEqual(o["cancelCalls"], 1)
        self.assertEqual((c["cls"], c["btns"][0][0]), ("bad", "Sign In"))
        f = o["failed"]
        self.assertEqual(f["t"], "The sign-in did not finish: Claude could not be reached. Check the internet connection.")
        self.assertEqual([b[:2] for b in f["btns"]], [["Try Again", "signin"]])
        self.assertEqual(f["cls"], "bad")
        self.assertGreaterEqual(f["contrast"], 4.5)
        d = o["done"]
        self.assertTrue(d["tick"])
        self.assertEqual(d["t"], "Signed in. Your open sessions go on with your next prompt.")
        self.assertEqual(d["btns"], [])
        self.assertEqual(d["tickAnim"], "none" if still else "tickGrow")
        self.assertTrue(o["gone"]["hidden"])
        s = o["soon"]
        self.assertEqual(s["cls"], "")
        self.assertRegex(s["t"], r"^Your sign-in to Claude ends on \w+day at \d\d:\d\d \(in 2 days\)\.$")
        self.assertEqual(s["btns"][0][:2], ["Sign In", "signin"])
        self.assertGreaterEqual(s["contrast"], 4.5)
        self.assertRegex(o["soonHours"], r"\(in 5 hours\)\.$")
        w, u, pl = o["cards"]
        self.assertEqual((w[0], w[1]), ("Sign-in ended", True))
        self.assertIn("Press Sign In at the top of Field Agents", w[2])
        self.assertIn("Sign-in ended", w[4])  # heard with the card
        self.assertEqual(w[3], "rgb(190, 18, 60)")  # --red-deep
        self.assertIn("Claude Code's sign-in in Ubuntu ended", u[2])
        self.assertIn("type /login there", u[2])
        self.assertEqual((pl[0], pl[1], pl[2]), ("", False, ""))
        if top:
            self.assertGreaterEqual(e["top"], o["strip"])
            self.assertLessEqual(e["w"], 361)
        else:
            self.assertLessEqual(e["right"], 280)

    def test_right(self):
        self.check(edge_page("right"))

    def test_top(self):
        self.check(edge_page("top"), top=True)

    def test_reduced_motion(self):
        self.check(edge_page("right", still=True), still=True)


if __name__ == "__main__":
    unittest.main()
