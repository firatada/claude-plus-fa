# Unit tests for work on API credit (cp-worker.py, statusline.py's record, Field Agents' card flag and Settings row):
#   - the mode: statusline.py records a session whose own status line shows its 5-hour or weekly limit at 100 % with a
#     reset ahead (below 100: no record; both used up: the later reset), and mode() ends it by itself: its reset
#     passed (the record removed), the newest rate_limits.json below 100 or with a later reset (a new window), the
#     limit stopping the session (a way-back record, a .quiet in force), the setting off;
#   - the hook: the instruction while the mode is on, nothing when it is off, without a key, for a session on a
#     gateway or an API key, or for Claude Code's own messages;
#   - the worker with a fake claude: the key only in the child's environment and never printed (masked even when the
#     fake echoes it), the brief from a file or stdin, a fresh worker on every call, --resume continuing the folder's
#     last worker, --resume <id> that one, the old --new still accepted, the session id printed after the report, a
#     failure said in one line, no key: one line and a non-zero exit with the fake never started; both shims
#     (cp-worker.cmd through cmd, cp-worker through Git Bash) on a temp profile;
#   - a UNC folder (a real \\wsl.localhost\<distro>\tmp folder, skipped when no distro runs; none is started):
#     cp-worker.exe (install.py's launcher) called from PowerShell there, Git Bash's shim there and an npm-style
#     claude.cmd all start claude in that folder; the .cmd alone lands in the Windows folder and is refused;
#   - the panel: credit_view() and the Settings row (on by default, off and on again, saved); the card's flags and
#     tooltip words in node;
#   - install and uninstall name the new files and the hook.
# Run: python -I tools/test-cp-worker.py
# Nothing is spent and nothing real is touched: every profile is a temp folder (claude-plus-test-...), the key is
# made up, and `claude` is a fake .cmd first on PATH.
import ast, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "sk-ant-api03-TESTKEY-not-a-real-key-0123456789"
SID = "11111111-2222-3333-4444-555555555555"
TMP = tempfile.mkdtemp(prefix="claude-plus-test-cpworker-")
FAKE = r'''import json, os, sys, uuid
log = os.environ.get("FAKE_LOG")
brief = sys.stdin.buffer.read().decode("utf-8")
args = sys.argv[1:]
rec = {"args": args, "cwd": os.getcwd(), "brief": brief, "has_key": "ANTHROPIC_API_KEY" in os.environ,
       "key_ok": os.environ.get("ANTHROPIC_API_KEY") == os.environ.get("FAKE_EXPECT"),
       "claude_vars": sorted(k for k in os.environ if k.upper().startswith("CLAUDE"))}
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec) + "\n")
sid = args[args.index("--resume") + 1] if "--resume" in args else str(uuid.uuid4())
if "FAIL" in brief:
    print(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "it broke",
                      "session_id": sid}))
    sys.exit(1)
text = "REPORT: done " + brief.strip()[:20]
if "ECHO KEY" in brief:
    text += " " + os.environ.get("ANTHROPIC_API_KEY", "")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": sid}))
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def remove(path):
    if os.path.exists(path):
        os.remove(path)


def load(home):
    spec = importlib.util.spec_from_file_location("cp_worker", os.path.join(ROOT, "cp-worker.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HOME = home
    m.STATE = os.path.join(home, ".claude", "state", "context")
    m.LIMITS_FILE = os.path.join(m.STATE, "rate_limits.json")
    m.RETURN_DIR = os.path.join(home, ".claude", "state", "glm-return")
    m.LOCAL_FILE = os.path.join(home, ".claude", "claude-plus.local.json")
    m.WORKER_DIR = os.path.join(home, ".claude", "state", "cp-worker")
    m.WORKERS = os.path.join(m.WORKER_DIR, "workers.json")
    return m


def profile_env(home, **extra):
    """The environment of a child on the temp profile: no real key, no Claude markers of this session."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    env.update(dict(USERPROFILE=home, HOME=home), **extra)
    return env


class Mode(unittest.TestCase):
    """statusline.py's record and mode()'s decision."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-cpmode-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.m = load(self.home)
        self.now = time.time()

    def status(self, limits):
        """statusline.py run for SID on the temp profile with these rate_limits."""
        data = {"session_id": SID, "model": {"display_name": "Opus"}, "context_window": {"used_percentage": 10},
                "rate_limits": limits}
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "statusline.py")], input=json.dumps(data).encode(),
                       env=profile_env(self.home), capture_output=True, check=True)
        return self.m.read_json(self.m.mode_path(SID))

    def test_below_100_writes_nothing(self):
        rec = self.status({"five_hour": {"used_percentage": 99.9, "resets_at": self.now + 3600},
                           "seven_day": {"used_percentage": 80, "resets_at": self.now + 86400}})
        self.assertIsNone(rec)
        self.assertIsNone(self.m.mode(SID))

    def test_five_hour_at_100(self):
        reset = int(self.now + 3600)
        rec = self.status({"five_hour": {"used_percentage": 100, "resets_at": reset},
                           "seven_day": {"used_percentage": 60, "resets_at": self.now + 86400}})
        self.assertEqual((rec["limit"], rec["resets_at"]), ("five_hour", reset))
        m = self.m.mode(SID)
        self.assertEqual(m["limit"], "five_hour")
        self.assertEqual(self.m.until_text(m), time.strftime("%H:%M", time.localtime(reset)))
        self.assertIn("5-hour usage limit is used up until " + self.m.until_text(m), self.m.steer_text(m))
        # back under 100 at the next refresh: the record goes
        self.assertIsNone(self.status({"five_hour": {"used_percentage": 3, "resets_at": reset + 18000}}))
        self.assertIsNone(self.m.mode(SID))

    def test_seven_day_at_100(self):
        reset = int(self.now + 3 * 86400)
        rec = self.status({"five_hour": {"used_percentage": 20, "resets_at": self.now + 3600},
                           "seven_day": {"used_percentage": 100, "resets_at": reset}})
        self.assertEqual(rec["limit"], "seven_day")
        m = self.m.mode(SID)
        self.assertEqual(self.m.until_text(m), time.strftime("%a %H:%M", time.localtime(reset)))
        self.assertIn("weekly usage limit", self.m.steer_text(m))

    def test_both_used_up_the_later_reset_wins(self):
        rec = self.status({"five_hour": {"used_percentage": 100, "resets_at": self.now + 3600},
                           "seven_day": {"used_percentage": 100, "resets_at": self.now + 86400}})
        self.assertEqual(rec["limit"], "seven_day")

    def test_reset_already_passed_writes_nothing(self):
        self.assertIsNone(self.status({"five_hour": {"used_percentage": 100, "resets_at": self.now - 5}}))

    def test_mode_ends_when_its_reset_passes(self):
        reset = self.now + 3600
        self.status({"five_hour": {"used_percentage": 100, "resets_at": reset}})
        self.assertIsNotNone(self.m.mode(SID, now=reset - 1))
        self.assertIsNone(self.m.mode(SID, now=reset + 1))
        self.assertFalse(os.path.exists(self.m.mode_path(SID)), "a passed record is removed")

    def test_mode_ends_when_another_session_sees_a_new_window(self):
        reset = self.now + 3600
        self.status({"five_hour": {"used_percentage": 100, "resets_at": reset}})
        rec = self.m.read_json(self.m.mode_path(SID))
        # another session's status line, later: the same window below 100
        write(self.m.LIMITS_FILE, json.dumps({"five_hour": {"used_percentage": 4, "resets_at": reset},
                                              "at": rec["at"] + 10}))
        self.assertIsNone(self.m.mode(SID))
        # an older figure below 100 does not end it
        write(self.m.LIMITS_FILE, json.dumps({"five_hour": {"used_percentage": 4, "resets_at": reset},
                                              "at": rec["at"] - 10}))
        self.assertIsNotNone(self.m.mode(SID))
        # a later reset: a new window, whatever its figure
        write(self.m.LIMITS_FILE, json.dumps({"five_hour": {"used_percentage": 100, "resets_at": reset + 18000},
                                              "at": rec["at"] - 10}))
        self.assertIsNone(self.m.mode(SID))

    def test_a_session_the_limit_stopped_is_not_in_the_mode(self):
        self.status({"five_hour": {"used_percentage": 100, "resets_at": self.now + 3600}})
        quiet = os.path.join(self.m.RETURN_DIR, SID + ".quiet")
        write(quiet, json.dumps({"until": self.now + 3600}))
        self.assertIsNone(self.m.mode(SID), "the way-out window was answered: it stopped")
        write(quiet, json.dumps({"until": self.now - 60}))
        self.assertIsNotNone(self.m.mode(SID), "an old .quiet says nothing about now")
        write(os.path.join(self.m.RETURN_DIR, SID + ".json"), json.dumps({"session": SID, "via": "api"}))
        self.assertIsNone(self.m.mode(SID), "moved to GLM, Codex or the API credit")

    def test_setting_off(self):
        self.status({"five_hour": {"used_percentage": 100, "resets_at": self.now + 3600}})
        for v, on in ((False, False), (True, True), (None, True), ("no", True)):
            write(self.m.LOCAL_FILE, json.dumps({"work_on_api_credit": v}))
            self.assertEqual(self.m.mode(SID) is not None, on, v)


class Hook(unittest.TestCase):
    """The UserPromptSubmit hook, run as Claude Code runs it, on a temp profile."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-cphook-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.m = load(self.home)
        self.reset = int(time.time() + 3600)
        write(self.m.mode_path(SID), json.dumps({"limit": "five_hour", "resets_at": self.reset, "at": time.time()}))
        self.keyfile = os.path.join(self.home, ".claude", "claude-plus-api.env")
        write(self.keyfile, "ANTHROPIC_API_KEY=%s\n" % KEY)

    def run_hook(self, prompt="fix the tests", **env):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "cp-worker.py"), "--hook"],
                           input=json.dumps({"session_id": SID, "prompt": prompt, "cwd": self.home}).encode(),
                           env=profile_env(self.home, **env), capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn(KEY, r.stdout.decode() + r.stderr.decode())
        return r.stdout.decode("utf-8").strip()

    def test_on_adds_the_instruction(self):
        out = json.loads(self.run_hook())["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        text = out["additionalContext"]
        self.assertEqual(text, self.m.steer_text({"limit": "five_hour", "resets_at": self.reset}))
        for words in ("Keep your own turns short", "cp-worker <brief file>", "Each call starts a fresh worker",
                      "cp-worker --resume <brief file>", "cp-worker --resume <session id> <brief file>",
                      "stay in this session", "paid from extra usage"):
            self.assertIn(words, text)

    def test_off_says_nothing(self):
        write(self.m.LOCAL_FILE, json.dumps({"work_on_api_credit": False}))
        self.assertEqual(self.run_hook(), "")

    def test_no_mode_says_nothing(self):
        remove(self.m.mode_path(SID))
        self.assertEqual(self.run_hook(), "")

    def test_no_key_says_nothing(self):
        remove(self.keyfile)
        self.assertEqual(self.run_hook(), "")

    def test_gateway_api_key_and_machine_messages_say_nothing(self):
        self.assertEqual(self.run_hook(ANTHROPIC_BASE_URL="https://api.z.ai/api/anthropic"), "")
        self.assertEqual(self.run_hook(ANTHROPIC_API_KEY=KEY), "")
        self.assertEqual(self.run_hook("<task-notification>done</task-notification>"), "")

    def test_bad_input_never_blocks(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "cp-worker.py"), "--hook"], input=b"{not json",
                           env=profile_env(self.home), capture_output=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout), (0, b""))


class Worker(unittest.TestCase):
    """cp-worker with a fake claude.cmd first on PATH."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-cpwork-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.bin = os.path.join(self.home, "bin")
        write(os.path.join(self.bin, "fake_claude.py"), FAKE)
        write(os.path.join(self.bin, "claude.cmd"),
              '@echo off\r\n"%s" "%s" %%*\r\n' % (sys.executable, os.path.join(self.bin, "fake_claude.py")))
        self.log = os.path.join(self.home, "fake.log")
        self.keyfile = os.path.join(self.home, ".claude", "claude-plus-api.env")
        write(self.keyfile, 'export ANTHROPIC_API_KEY="%s"\n' % KEY)
        self.project = os.path.join(self.home, "project one")
        os.makedirs(self.project)
        self.m = load(self.home)

    def env(self, **extra):
        e = profile_env(self.home, FAKE_LOG=self.log, FAKE_EXPECT=KEY, CLAUDECODE="1",
                        CLAUDE_CODE_ENTRYPOINT="cli", **extra)  # the calling session's markers
        e["PATH"] = self.bin + os.pathsep + e.get("PATH", "")
        return e

    def worker(self, *args, brief="read the files", cwd=None, argv=None, **env):
        cmd = argv or [sys.executable, "-I", os.path.join(ROOT, "cp-worker.py")]
        r = subprocess.run(cmd + list(args), input=brief.encode("utf-8"), cwd=cwd or self.project,
                           env=self.env(**env), capture_output=True, timeout=120)
        out, err = r.stdout.decode("utf-8"), r.stderr.decode("utf-8")
        self.assertNotIn(KEY, out + err, "the key is never printed")
        return r.returncode, out, err

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(l) for l in f]

    def said(self, out, sid):
        """The report as cp-worker prints it: the worker's words, then its session id."""
        return out.endswith("\n\n" + self.m.SESSION_LINE % (sid, sid) + "\n")

    def test_fresh_by_default(self):
        code, out, err = self.worker(brief="read the files ü")
        self.assertEqual((code, err), (0, ""))
        first = self.m.workers()[self.m.folder_key(self.project)]["session"]
        self.assertTrue(out.startswith("REPORT: done read the files ü\n"), out)
        self.assertTrue(self.said(out, first), "the session id after the report: " + out)
        c = self.calls()[0]
        self.assertEqual(c["args"][:6], ["-p", "--permission-mode", "bypassPermissions", "--output-format", "json",
                                         "--append-system-prompt"])
        self.assertNotIn("--resume", c["args"])
        self.assertEqual(c["brief"], "read the files ü")
        self.assertEqual(os.path.normcase(c["cwd"]), os.path.normcase(self.project))
        self.assertTrue(c["has_key"] and c["key_ok"], "the key in the child's environment")
        self.assertEqual(c["claude_vars"], [], "the calling session's markers are not passed on")
        code, out, _ = self.worker(brief="an unrelated brief")
        self.assertNotIn("--resume", self.calls()[1]["args"], "a second call starts fresh too")
        second = self.m.workers()[self.m.folder_key(self.project)]["session"]
        self.assertNotEqual(second, first, "workers.json keeps the folder's last worker")
        self.assertTrue(self.said(out, second))

    def test_resume_last(self):
        self.worker(brief="draft it")
        last = self.m.workers()[self.m.folder_key(self.project)]["session"]
        code, out, _ = self.worker("--resume", brief="apply the draft")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[1]["args"][-2:], ["--resume", last], "the folder's last worker resumed")
        self.assertTrue(self.said(out, last))
        path = os.path.join(self.home, "follow-up.md")
        write(path, "fix what the checks found")
        self.assertEqual(self.worker("--resume", path, brief="")[0], 0)
        self.assertEqual(self.calls()[2]["args"][-2:], ["--resume", last])
        self.assertEqual(self.calls()[2]["brief"], "fix what the checks found", "--resume then the brief file")

    def test_resume_id(self):
        self.worker(brief="one")
        one = self.m.workers()[self.m.folder_key(self.project)]["session"]
        self.worker(brief="two")
        code, out, _ = self.worker("--resume", one.upper(), brief="follow up on one")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[2]["args"][-2:], ["--resume", one], "the session named, not the last")
        self.assertTrue(self.said(out, one))

    def test_old_new_still_accepted(self):
        self.worker(brief="first")
        code, out, err = self.worker("--new", brief="start over")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("--resume", self.calls()[1]["args"], "--new is the default now")
        self.assertEqual(self.worker("--new", "--resume", brief="x")[0], 2, "the two together make no sense")

    def test_resume_with_no_earlier_worker(self):
        other = os.path.join(self.home, "project two")
        os.makedirs(other)
        self.worker()
        code, out, err = self.worker("--resume", cwd=other)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no earlier worker in this folder", err)
        self.assertEqual(len(self.calls()), 1, "nothing started for it")

    def test_windows_folder_refused(self):
        code, out, err = self.worker(cwd=os.environ.get("SystemRoot") or r"C:\Windows")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("where cmd.exe lands when it is called from a UNC folder", err)
        self.assertEqual(self.calls(), [])

    def test_brief_from_a_file(self):
        path = os.path.join(self.home, "brief.md")
        write(path, "the brief in a file")
        code, out, _ = self.worker(path, brief="")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[0]["brief"], "the brief in a file")
        self.assertNotIn("--resume", self.calls()[0]["args"])

    def test_key_never_printed_even_when_echoed(self):
        code, out, _ = self.worker(brief="ECHO KEY")
        self.assertEqual(code, 0)
        self.assertIn("sk-…", out)

    def test_parent_environment_never_gets_the_key(self):
        self.worker()
        self.assertNotIn("ANTHROPIC_API_KEY", os.environ)

    def test_no_key(self):
        remove(self.keyfile)
        code, out, err = self.worker()
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("no API key found", err)
        self.assertEqual(self.calls(), [], "Claude Code is never started")

    def test_failure_is_one_message(self):
        code, out, err = self.worker(brief="FAIL fresh")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("the worker failed", err)
        self.assertNotIn("without --resume", err)
        self.worker()
        code, out, err = self.worker("--resume", brief="FAIL now")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("without --resume", err, "a failed resume points at a fresh worker")

    def test_empty_brief_and_usage(self):
        self.assertEqual(self.worker(brief="  ")[0], 2)
        self.assertEqual(self.worker("a", "b")[0], 2)
        self.assertEqual(self.worker("--resume", "--resume")[0], 2)
        self.assertEqual(self.calls(), [])

    def test_shims(self):
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks)
        for f in ("cp-worker.py", "glm-fallback.py"):
            shutil.copy2(os.path.join(ROOT, f), hooks)
        code, out, _ = self.worker(brief="through cmd", argv=["cmd", "/c", os.path.join(ROOT, "cp-worker.cmd")])
        self.assertTrue(code == 0 and out.startswith("REPORT: done through cmd\n\ncp-worker session "), out)
        bash = shutil.which("bash") or r"C:\Program Files\Git\bin\bash.exe"
        if not os.path.exists(bash) or "system32" in bash.lower():
            self.skipTest("no Git Bash")
        msys = "/" + self.home[0].lower() + self.home[2:].replace("\\", "/")
        code, out, _ = self.worker(brief="through bash", argv=[bash, os.path.join(ROOT, "cp-worker").replace("\\", "/")],
                                   HOME=msys)
        self.assertTrue(code == 0 and out.startswith("REPORT: done through bash\n\ncp-worker session "), out)
        with open(os.path.join(ROOT, "cp-worker"), "rb") as f:
            self.assertNotIn(b"\r", f.read(), "the Git Bash shim keeps LF line ends")


NPM_SHIM = r"""@ECHO off
GOTO start
:find_dp0
SET dp0=%~dp0
EXIT /b
:start
SETLOCAL
CALL :find_dp0

IF EXIST "%dp0%\node.exe" (
  SET "_prog=%dp0%\node.exe"
) ELSE (
  SET "_prog=node"
  SET PATHEXT=%PATHEXT:;.JS;=;%
)

endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\node_modules\@anthropic-ai\claude-code\cli.js" %*
"""
FAKE_JS = r"""const fs = require("fs"), crypto = require("crypto");
const brief = fs.readFileSync(0, "utf8"), args = process.argv.slice(2);
fs.appendFileSync(process.env.FAKE_LOG, JSON.stringify({args, cwd: process.cwd(), brief,
  has_key: "ANTHROPIC_API_KEY" in process.env, key_ok: process.env.ANTHROPIC_API_KEY === process.env.FAKE_EXPECT,
  claude_vars: []}) + "\n");
const i = args.indexOf("--resume");
console.log(JSON.stringify({type: "result", subtype: "success", is_error: false,
  result: "REPORT: node " + brief.trim().slice(0, 20), session_id: i >= 0 ? args[i + 1] : crypto.randomUUID()}));
"""


def installer():
    spec = importlib.util.spec_from_file_location("cp_install", os.path.join(ROOT, "install.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class ClaudeArgv(unittest.TestCase):
    """claude_argv(): how claude is started so cmd.exe never changes the folder."""

    def setUp(self):
        self.m = load(TMP)
        self.bin = tempfile.mkdtemp(prefix="claude-plus-test-cpargv-")
        self.addCleanup(shutil.rmtree, self.bin, True)
        self.cmd = os.path.join(self.bin, "claude.cmd")
        write(self.cmd, NPM_SHIM)
        self.js = os.path.join(self.bin, "node_modules", "@anthropic-ai", "claude-code", "cli.js")
        write(self.js, "// fake")

    def test_local_folder_and_exe_unchanged(self):
        self.assertEqual(self.m.claude_argv(self.cmd, r"C:\work"), [self.cmd], "cmd.exe is fine outside UNC")
        exe = os.path.join(self.bin, "claude.exe")
        self.assertEqual(self.m.claude_argv(exe, r"\\wsl.localhost\Ubuntu\home"), [exe])

    def test_npm_shim_in_a_unc_folder(self):
        argv = self.m.claude_argv(self.cmd, r"\\wsl.localhost\Ubuntu\home")
        self.assertEqual(os.path.normcase(argv[1]), os.path.normcase(self.js), "node with the package's cli.js")
        self.assertEqual(argv[0], shutil.which("node"), "node from PATH when the shim's folder has none")
        write(os.path.join(self.bin, "node.exe"), "")
        self.assertEqual(self.m.claude_argv(self.cmd, "//wsl.localhost/Ubuntu/home")[0],
                         os.path.join(self.bin, "node.exe"), "the shim's own node.exe first")

    def test_shim_naming_an_exe(self):
        exe = os.path.join(self.bin, "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
        write(exe, "")
        write(self.cmd, '@ECHO off\r\n"%~dp0\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe"   %*\r\n')
        self.assertEqual(os.path.normcase(self.m.claude_argv(self.cmd, r"\\host\share")[0]), os.path.normcase(exe))

    def test_unknown_cmd_refused(self):
        write(self.cmd, "@echo off\r\nsomething %*\r\n")
        self.assertIsNone(self.m.claude_argv(self.cmd, r"\\host\share"))


def running_distro():
    """The first WSL distro already running, or None (a test never starts one)."""
    try:
        r = subprocess.run(["wsl.exe", "-l", "--running", "-q"], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    names = [l.strip() for l in r.stdout.decode("utf-16-le", "ignore").replace("\x00", "").splitlines() if l.strip()]
    return names[0] if r.returncode == 0 and names else None


class Unc(unittest.TestCase):
    """From a real \\\\wsl.localhost folder: claude starts there, never in the Windows folder."""

    @classmethod
    def setUpClass(cls):
        cls.distro = running_distro()
        if not cls.distro:
            raise unittest.SkipTest("no WSL distro running")
        r = subprocess.run(["wsl.exe", "-d", cls.distro, "-e", "mktemp", "-d", "/tmp/claude-plus-test-unc-XXXXXX"],
                           capture_output=True, timeout=60)
        cls.linux = r.stdout.decode().strip()
        if r.returncode or not cls.linux.startswith("/tmp/claude-plus-test-unc-"):
            raise unittest.SkipTest("could not make a folder in " + cls.distro)
        cls.unc = "\\\\wsl.localhost\\" + cls.distro + cls.linux.replace("/", "\\")

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["wsl.exe", "-d", cls.distro, "-e", "rm", "-rf", cls.linux], capture_output=True, timeout=60)

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-cpunc-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.bin = os.path.join(self.home, "bin")
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks)
        for f in ("cp-worker.py", "glm-fallback.py"):
            shutil.copy2(os.path.join(ROOT, f), hooks)
        os.makedirs(self.bin)
        for f in ("cp-worker.cmd", "cp-worker"):  # the shims beside cp-worker.exe, as install puts them
            shutil.copy2(os.path.join(ROOT, f), self.bin)
        self.inst = installer()
        self.claude = os.path.join(self.home, "claude-bin")
        self.assertTrue(self.inst.launcher_exe(os.path.join(self.claude, "claude.exe"), FAKE),
                        "a fake claude.exe made like cp-worker.exe")
        self.log = os.path.join(self.home, "fake.log")
        write(os.path.join(self.home, ".claude", "claude-plus-api.env"), "ANTHROPIC_API_KEY=%s\n" % KEY)
        self.brief = os.path.join(self.home, "brief.md")
        write(self.brief, "work in the wsl folder")
        self.m = load(self.home)

    def env(self, *dirs, **extra):
        e = profile_env(self.home, FAKE_LOG=self.log, FAKE_EXPECT=KEY, **extra)
        e["PATH"] = os.pathsep.join(dirs + (e.get("PATH", ""),))
        return e

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(l) for l in f]

    def powershell(self, env):
        script = "Set-Location -LiteralPath '%s'; cp-worker '%s'; exit $LASTEXITCODE" % (self.unc, self.brief)
        return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                               "-Command", script], env=env, capture_output=True, timeout=180)

    def assert_in_unc(self, r, words="REPORT: done work in the wsl"):
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out + r.stderr.decode("utf-8", "replace"))
        self.assertNotIn(KEY, out + r.stderr.decode("utf-8", "replace"))
        self.assertIn(words, out)
        self.assertIn("cp-worker session ", out)
        c = self.calls()[-1]
        self.assertEqual(os.path.normcase(c["cwd"]), os.path.normcase(self.unc), "claude ran in the UNC folder")
        self.assertIn(self.m.folder_key(self.unc), self.m.workers(), "workers.json keeps the UNC folder")

    def test_exe_from_powershell(self):
        self.assertTrue(self.inst.launcher_exe(os.path.join(self.bin, "cp-worker.exe"), self.inst.WORKER_MAIN))
        self.assert_in_unc(self.powershell(self.env(self.bin, self.claude)))

    def test_git_bash_shim(self):
        bash = shutil.which("bash") or r"C:\Program Files\Git\bin\bash.exe"
        if not os.path.exists(bash) or "system32" in bash.lower():
            self.skipTest("no Git Bash")
        msys = lambda p: "/" + p[0].lower() + p[2:].replace("\\", "/")
        cmd = "cd '%s' && cp-worker '%s'" % (self.unc.replace("\\", "/"), msys(self.brief))
        r = subprocess.run([bash, "-c", cmd], env=self.env(self.bin, self.claude, HOME=msys(self.home)),
                           capture_output=True, timeout=180)
        self.assert_in_unc(r)

    def test_npm_claude_cmd(self):
        npm = os.path.join(self.home, "npm")
        write(os.path.join(npm, "claude.cmd"), NPM_SHIM)
        write(os.path.join(npm, "node_modules", "@anthropic-ai", "claude-code", "cli.js"), FAKE_JS)
        with open(self.brief, encoding="utf-8") as f:
            brief = f.read()
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "cp-worker.py")], input=brief.encode(),
                           cwd=self.unc, env=self.env(npm), capture_output=True, timeout=180)
        self.assert_in_unc(r, "REPORT: node work in the wsl")
        self.assertEqual(self.calls()[-1]["args"][0], "-p")

    def test_cmd_alone_lands_in_windows_and_is_refused(self):
        r = self.powershell(self.env(self.bin, self.claude))  # no cp-worker.exe: PowerShell takes cp-worker.cmd
        err = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 2, err)
        self.assertIn("UNC paths are not supported", err, "cmd.exe's own words: the cause")
        self.assertIn("where cmd.exe lands when it is called from a UNC folder", err)
        self.assertEqual(self.calls(), [], "no worker started in the Windows folder")


def pyw(*names):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    ns = {"os": os, "json": json, "time": time, "copy": __import__("copy")}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class Panel(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-cppanel-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.m = load(self.home)
        self.local = os.path.join(self.home, "local.json")
        self.ns = pyw("credit_view", "credit_on", "local", "_local_read", "LOCAL_CHECK", "save_local", "set_setting", "ok", "err")
        self.ns.update(LOCAL=self.local, credit_py=lambda: self.m, settings_rows=lambda: [])
        write(self.m.mode_path("in"), json.dumps({"limit": "five_hour", "resets_at": time.time() + 3600, "at": 0}))
        write(self.m.mode_path("closed"), json.dumps({"limit": "five_hour", "resets_at": time.time() + 3600, "at": 0}))
        write(os.path.join(self.home, ".claude", "claude-plus-api.env"), "ANTHROPIC_API_KEY=%s\n" % KEY)
        # glm-fallback.py's key file follows this test's profile
        fb = self.m.fallback()
        fb.API_KEY_FILE = os.path.join(self.home, ".claude", "claude-plus-api.env")
        fb.LOCAL_FILE = self.local
        self.m.fallback = lambda: fb

    def sessions(self):
        return [{"id": "in", "status": "busy"}, {"id": "out", "status": "idle"}, {"id": "closed", "status": None},
                {"id": "in-run", "status": "busy", "headless": True}]

    def test_credit_view(self):
        v = self.ns["credit_view"](self.sessions(), time.time())
        self.assertEqual(list(v), ["in"], "open sessions in the mode only")
        self.assertEqual(v["in"]["limit"], "5-hour")
        self.assertTrue(v["in"]["ready"])
        self.assertNotIn(KEY, json.dumps(v))
        os.remove(os.path.join(self.home, ".claude", "claude-plus-api.env"))
        self.assertFalse(self.ns["credit_view"](self.sessions(), time.time())["in"]["ready"])
        write(self.local, json.dumps({"work_on_api_credit": False}))
        self.m.LOCAL_FILE = self.local
        self.assertEqual(self.ns["credit_view"](self.sessions(), time.time()), {}, "off: no flag")

    def test_settings_switch(self):
        self.assertIs(self.ns["credit_on"](), True, "on by default")
        out = self.ns["set_setting"]("work_on_api_credit", False)
        self.assertFalse(out["err"], out)
        self.assertEqual(out["t"], "Off. Sessions on extra usage do all the work there.")
        with open(self.local, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"work_on_api_credit": False})
        self.assertIs(self.ns["credit_on"](), False)
        out = self.ns["set_setting"]("work_on_api_credit", True)
        self.assertEqual(out["t"], "On. A session on extra usage sends its work to the API credit.")
        self.assertIs(self.ns["credit_on"](), True)
        self.assertTrue(self.ns["set_setting"]("work_on_api_credit", "no")["err"])


class Page(unittest.TestCase):
    """The card's flags and their tooltip words, from the page's own code, in node."""

    def test_flags_and_tooltip(self):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        code = page[page.index('// "on extra usage · work on API credit"'):page.index("// how long a new session's card")]
        code += r'''
const c = {limit: "5-hour", until: "14:00", ready: true, keyFile: "C:\\k.env"};
console.log(JSON.stringify({
  on: flagsOf({here: true, credit: c}),
  withGlm: flagsOf({here: true, credit: c, via: "GLM"}),
  noKey: flagsOf({here: true, credit: Object.assign({}, c, {ready: false})}),
  off: flagsOf({here: true}),
  tip: creditSaid(c), tipNoKey: creditSaid(Object.assign({}, c, {ready: false}))}));'''
        r = json.loads(subprocess.run(["node", "-e", code], capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(r["on"], "on extra usage · work on API credit")
        self.assertEqual(r["withGlm"], "on extra usage · work on API credit · on GLM")
        self.assertEqual(r["noKey"], "on extra usage")
        self.assertEqual(r["off"], "")
        self.assertEqual(r["tip"], "Its 5-hour limit is used up until 14:00, so this session runs on extra usage. Claude "
                                   "here keeps its own turns short and has a worker on the API credit do the work "
                                   "(cp-worker).")
        self.assertIn("No API key was found in C:\\k.env", r["tipNoKey"])
        for marker in ("fl.dataset.tip", "creditSaid(s.credit)"):
            self.assertIn(marker, page, "the flags carry the tooltip only in the mode")


class Install(unittest.TestCase):
    def test_files_and_hook_named(self):
        spec = importlib.util.spec_from_file_location("apu", os.path.join(ROOT, "agent-panel-update.py"))
        apu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(apu)
        dests = {src: dest for src, dest, _ in apu.MANIFEST}
        self.assertEqual(dests["cp-worker.py"], ".claude/hooks/cp-worker.py")
        self.assertEqual(dests["cp-worker.cmd"], ".local/bin/cp-worker.cmd")
        self.assertEqual(dests["cp-worker"], ".local/bin/cp-worker")
        with open(os.path.join(ROOT, "install.py"), encoding="utf-8") as f:
            self.assertIn('put_hook(settings, "UserPromptSubmit", None, "cp-worker.py", "--hook", timeout=10)', f.read())
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            src = f.read()
        for words in ('"cp-worker.py",', '"cp-worker.cmd"', '"bin", "cp-worker")', '"glm-return", "cp-worker"',
                      '"cp-worker.exe")'):
            self.assertIn(words, src)
        with open(os.path.join(ROOT, "install.py"), encoding="utf-8") as f:
            self.assertIn("worker_exe()  # cp-worker.exe beside cp-worker.cmd", f.read())


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
