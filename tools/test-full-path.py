# Unit tests for full-path.py, the PreToolUse hook that hands a PowerShell command with a .. path back to Claude before
# Claude Code stops and asks the user about it:
#   - ASKED and NOT_ASKED: commands the real Claude Code 2.1.353 did or did not ask about (tools/full-path-trial.py
#     measures them again on the installed one); the hook refuses the first and leaves the second alone;
#   - a command refused twice in a session passes, a run of ever-changing refused commands passes, a count that cannot
#     be kept passes; the off switch; PowerShell 7 installed; an older Claude Code; the Bash tool; bad input;
#   - install.py registers one PreToolUse entry (never doubled), uninstall.py removes it, MANIFEST holds it; with a
#     COPY of this account's settings.json every other entry stays as it was.
# The hook runs as Claude Code runs it: a subprocess with the JSON on stdin, in a throwaway home.
# Run: python -I tools/test-full-path.py
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
HOOK = os.path.join(ROOT, "full-path.py")
REAL_SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
UP = "Get-Content ..\\up.txt; "

# every command here only prints or reads up.txt beside it, so the trial can run them
ASKED = [
    UP + "Write-Output '[a, b]'",
    UP + "Write-Output '[name,path]'",
    UP + "Write-Output '[a,]'",
    UP + "Write-Output 'x[a.b , 1]'",
    UP + "Write-Output '[a[b[c]], d]'",
    UP + "'x' -match '[a,z]'",
    UP + "$d=[System.Collections.Generic.Dictionary[string,int]]::new()",
    UP + "Write-Output 'configuration A {'",
    UP + "Write-Output 'the configuration is a { b'",
    UP + "Write-Output 'Configuration (x'",
    UP + "Write-Output 'using module x'",
    UP + "Write-Output 'Using  assembly x'",
    UP + "Write-Output '#requires -modules x'",
    UP + "Write-Output 'import-dscresource x'",
    "Write-Output '..\\x' '{\"configuration\": {\"a\": 1}}'",
    "Write-Output 'commit: moved ../docs, fixes [a, b]'",
    "Write-Output hi # ..\\ [a, b]",
    "$x = @'\n..\\up.txt\n[a, b]\n'@; $x.Length",
    "Set-Location ..\\; Write-Output '[a, b]'",
    "Write-Output '[a, b]' '.`./x'",
    "Write-Output '[a, b]' '..' '/x'",
    "Write-Output '[a, b]' '%2e%2E/'",
    "Write-Output '[a, b]' '\\u2e;'",
    "Write-Output 'import x from \"../lib\"; const [a, setA] = useState(0)'",
]
NOT_ASKED = [
    UP.strip("; "),
    "Write-Output '[a, b] configuration A {'",
    "Set-Location ..; Write-Output '[a, b]'",
    "Write-Output '[a, b]' 'a..b' (1..3) 'x\\..'",
    "Write-Output '[a, b]' \"`n\" 'C:\\a\\b' '\\u002e'",
    UP + "Write-Output 'configuration'",
    UP + "Write-Output 'class A { [b] $c }' 'enum A { b }'",
    UP + "Write-Output 'configuration = {' 'configurations A {'",
    UP + "Write-Output 'configuration | % {'",
    UP + "Write-Output 'using namespace x' 'I am using x'",
    UP + "[string]'a'; [System.IO.Path]::GetFileName('a/b')",
    UP + "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
    UP + "$a=@(1,2); Write-Output $a[0], $a[1]; $a[0,1]",
    UP + "Write-Output '[\"a\", \"b\"]' '[1, 2]' '[a-b, c]' '[a: b, c]' '[$a, $b]'",
    UP + "'abc' -match '[a-z]'; 'abc' -match '[^,]+'",
    "Get-ChildItem ..\\ -Filter *.txt | ForEach-Object { $_.Name }",
    "Write-Output 'see ../configuration.md' | ForEach-Object { $_ }",
]


def load_hook():
    spec = importlib.util.spec_from_file_location("full_path", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    return hook


# the hook run as a subprocess finds a PowerShell 7 this PC really has, and then rightly refuses nothing
@unittest.skipIf(load_hook().has_pwsh(), "PowerShell 7 is installed here: the hook stays out of the way")
class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-full-path-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home, PATH=self.home)
        self.state = os.path.join(self.home, ".claude", "state", "context")

    def run_hook(self, command, sid="s1", tool="PowerShell", raw=None, transcript=None):
        data = {"session_id": sid, "hook_event_name": "PreToolUse", "permission_mode": "bypassPermissions",
                "tool_name": tool, "tool_input": {"command": command}, "transcript_path": transcript}
        r = subprocess.run([sys.executable, "-I", HOOK], input=raw if raw is not None else json.dumps(data).encode(),
                           env=self.env, capture_output=True)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        if not r.stdout.strip():
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny"))
        return out["permissionDecisionReason"]

    def many(self, commands):
        with ThreadPoolExecutor(6) as ex:
            return list(ex.map(lambda x: self.run_hook(x[1], sid="m%d" % x[0]), enumerate(commands)))


class Table(Base):
    def test_what_claude_code_asks_about_is_refused(self):
        for command, reason in zip(ASKED, self.many(ASKED)):
            with self.subTest(command):
                self.assertIn("Write the full path in place of the ..", reason or "")

    def test_the_rest_is_left_alone(self):
        for command, reason in zip(NOT_ASKED, self.many(NOT_ASKED)):
            with self.subTest(command):
                self.assertIsNone(reason)

    def test_the_reason_names_both_parts(self):
        reason = self.run_hook("Get-Content ..\\..\\docs\\a.txt -Raw; python -c 'x=[a, b]'")
        self.assertIn("(..\\..\\docs\\a.txt)", reason)
        self.assertIn("([a,)", reason)


class Rules(Base):
    BAD = ASKED[0]

    def test_the_same_command_passes_after_two(self):
        self.assertEqual([bool(self.run_hook(self.BAD)) for _ in range(4)], [True, True, False, False])
        self.assertTrue(self.run_hook(self.BAD + " "), "another command of the same session")
        self.assertTrue(self.run_hook(self.BAD, sid="s2"), "another session")

    def test_a_run_of_changing_commands_passes(self):
        got = [bool(self.run_hook(self.BAD + "; %d" % n)) for n in range(14)]
        self.assertEqual(got, [True] * 12 + [False] * 2)
        path = os.path.join(self.state, "s1.full-path")
        with open(path, encoding="ascii") as f:
            old = ["%d %s" % (int(line.split()[0]) - 200, line.split()[1]) for line in f]
        with open(path, "w", encoding="ascii") as f:
            f.write("\n".join(old) + "\n")
        self.assertTrue(self.run_hook(self.BAD + "; 99"), "minutes later it refuses again")

    def test_no_count_no_refusal(self):
        os.makedirs(os.path.join(self.state, "s1.full-path"))  # a folder where the count goes: it cannot be written
        self.assertIsNone(self.run_hook(self.BAD))

    def test_off_switch_read_at_every_call(self):
        config = os.path.join(self.home, ".claude", "claude-plus.local.json")
        for n, (text, refused) in enumerate((('{"full_paths": false}', False), ('{"full_paths": true}', True),
                                             ("{}", True), ("not json", True))):
            with open(config, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(bool(self.run_hook(self.BAD, sid="o%d" % n)), refused, text)

    def test_powershell_7_is_never_asked_about(self):
        # Program Files is looked at in this process: Windows gives a child process its own ProgramFiles back
        hook, folder = load_hook(), os.path.join(self.home, "PowerShell", "7")
        os.makedirs(folder)
        with mock.patch.dict(os.environ, ProgramFiles=self.home, PATH=self.home):
            self.assertFalse(hook.has_pwsh())
            open(os.path.join(folder, "pwsh.exe"), "w").close()
            self.assertTrue(hook.has_pwsh(), "in Program Files")
        open(os.path.join(self.home, "pwsh.exe"), "w").close()
        self.assertIsNone(self.run_hook(self.BAD), "on PATH")

    def test_an_older_claude_code_is_left_alone(self):
        path = os.path.join(self.home, "t.jsonl")
        for n, (versions, refused) in enumerate(((["2.1.347"], False), (["2.0.9"], False), (["2.1.348"], True),
                                                 (["2.1.340", "2.1.353"], True), (["2.2.0"], True), ([], True),
                                                 (["odd"], True))):
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"type":"mode"}\n' + "".join('{"type":"user","version":"%s"}\n' % v for v in versions))
                f.write('{"type":"last"}\n')
            self.assertEqual(bool(self.run_hook(self.BAD, sid="v%d" % n, transcript=path)), refused, versions)
        self.assertTrue(self.run_hook(self.BAD, sid="none", transcript=os.path.join(self.home, "missing.jsonl")))

    def test_the_bash_tool_and_bad_input_pass(self):
        self.assertIsNone(self.run_hook(self.BAD, tool="Bash"))
        self.assertIsNone(self.run_hook('powershell -Command "%s"' % self.BAD, tool="Bash"))
        self.assertIsNone(self.run_hook("", raw=b"not json"))

    def test_a_long_command_is_quick(self):
        hook = load_hook()
        for text in ("[a" * 15000, "[a[b]" * 6000, "configuration x " * 2000):
            start = time.perf_counter()
            hook.found("..\\ " + text)
            self.assertLess(time.perf_counter() - start, 2)


class Registration(Base):
    def run_in_home(self, script, call):
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('m', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.%s()" % call)
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(ROOT, script)],
                           env=dict(self.env, PATH=os.environ["PATH"]), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def hooks(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return [(event, e.get("matcher"), h["command"], h.get("timeout"))
                    for event, entries in json.load(f).get("hooks", {}).items() for e in entries for h in e["hooks"]]

    def ours(self):
        return [h for h in self.hooks() if "full-path.py" in h[2]]

    def expected(self):
        return [("PreToolUse", "PowerShell",
                 'python "%s"' % os.path.join(self.home, ".claude", "hooks", "full-path.py"), 10)]

    def test_install_rerun_uninstall(self):
        mine = {"matcher": "PowerShell", "hooks": [{"type": "command", "command": "python my-own-check.py"}]}
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PreToolUse": [mine]}}, f)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected())
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected(), "a rerun adds nothing")
        self.assertEqual(len([h for h in self.hooks() if "hidden-windows.py" in h[2]]), 1, "the other PreToolUse hook")
        self.run_in_home("uninstall.py", "clean_settings")
        self.assertEqual(self.hooks(), [("PreToolUse", "PowerShell", "python my-own-check.py", None)])

    @unittest.skipUnless(os.path.exists(REAL_SETTINGS), "no settings.json on this account")
    def test_a_copy_of_the_real_settings_keeps_every_other_hook(self):
        shutil.copyfile(REAL_SETTINGS, os.path.join(self.home, ".claude", "settings.json"))

        def others():
            return sorted((e, m or "", os.path.basename(c.replace('"', "")), t or 0)
                          for e, m, c, t in self.hooks() if "full-path.py" not in c)
        before = others()
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(others(), before)
        self.assertEqual(self.ours(), self.expected())

    def test_manifest_and_uninstall_list(self):
        spec = importlib.util.spec_from_file_location("apu", os.path.join(ROOT, "agent-panel-update.py"))
        U = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(U)
        self.assertIn(("full-path.py", ".claude/hooks/full-path.py", "early"), U.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            self.assertIn('"full-path.py"', f.read())


if __name__ == "__main__":
    unittest.main()
