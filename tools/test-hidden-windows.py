# Unit tests for hidden-windows.py, the PreToolUse hook that keeps Claude's local commands from opening windows:
#   - a table of commands, refused or let through (foreground commands, hidden starts, documents opened in view);
#   - the cap of 2 per session, the off switch, a claude -p or bypass run only advised, bad input, the log's cut;
#   - install.py registers one PreToolUse entry (never doubled), uninstall.py removes it and the file's name is listed,
#     MANIFEST holds it; with a COPY of this account's settings.json every other entry stays as it was.
# The hook runs as Claude Code runs it: a subprocess with the JSON on stdin, in a throwaway home.
# Run: python -I tools/test-hidden-windows.py
import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
HOOK = os.path.join(ROOT, "hidden-windows.py")
REAL_SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")

DENY = [
    ("PowerShell", "Start-Process python -ArgumentList '-m','http.server'"),
    ("PowerShell", "Start-Process -FilePath 'C:\\Program Files\\Python312\\pythonw.exe' app.py"),
    ("PowerShell", "Start-Process node server.js -WindowStyle Minimized"),
    ("PowerShell", "saps npm -ArgumentList 'run dev' -WorkingDirectory C:\\x"),
    ("PowerShell", "start powershell -ArgumentList '-NoProfile','-File','a.ps1','-WindowStyle','Hidden'"),
    ("PowerShell", "$p = Start-Process -PassThru wsl.exe -ArgumentList '-e','bash','-lc','npm run dev'"),
    ("PowerShell", "if (-not $up) { Start-Process cmd -ArgumentList '/k npm run dev' }"),
    ("PowerShell", "Start-Process uvicorn app:app -Wait"),
    ("PowerShell", "cmd /c start python server.py"),
    ("PowerShell", "cmd /c 'start \"api\" /min dotnet run'"),
    ("Bash", "cmd //c start python server.py"),
    ("Bash", "start \"\" npx vite"),
    ("Bash", "cd /c/x && start cmd /k \"npm run dev\""),
    ("Bash", "powershell -NoProfile -Command \"Start-Process java -ArgumentList '-jar','s.jar'\""),
]
ALLOW = [
    ("Bash", "python script.py"),
    ("Bash", "git status && npm test"),
    ("Bash", "npm start"),
    ("Bash", "git commit -m 'Start-Process python no longer opens a window'"),
    ("Bash", "cat > run.ps1 <<'EOF'\nStart-Process python app.py\nEOF"),
    ("Bash", "start \"\" /b python server.py"),
    ("Bash", "start report.pdf"),
    ("Bash", "start \"\" http://localhost:5173/node"),
    ("Bash", "cmd //c start . "),
    ("PowerShell", "Start-Process python -ArgumentList 'a.py' -WindowStyle Hidden"),
    ("PowerShell", "Start-Process -WindowStyle:Hidden -FilePath node -ArgumentList server.js"),
    ("PowerShell", "Start-Process node @('a.js', '--port') -Win Hidden"),
    ("PowerShell", "Start-Process python `\n  -ArgumentList a.py `\n  -WindowStyle Hidden"),
    ("PowerShell", "Start-Process python -WorkingDirectory ${root} -NoNewWindow"),
    ("PowerShell", "Start-Process python a.py -Wait -RedirectStandardOutput out.txt"),
    ("PowerShell", "Start-Process https://github.com"),
    ("PowerShell", "Start-Process explorer.exe C:\\x"),
    ("PowerShell", "Start-Process chrome 'http://localhost:3000'"),
    ("PowerShell", "Start-Process notepad notes.txt; start msedge; Start-Process .\\plan.docx"),
    ("PowerShell", "Start-Service spooler; Get-Process | Select-Object StartTime"),
    ("PowerShell", "# Start-Process python a.py\nGet-Date"),
    ("PowerShell", "@'\nStart-Process python a.py\n'@ | Set-Content run.ps1"),
    ("PowerShell", "cmd /c start \"\" /b node server.js"),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-hidden-windows-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home, CLAUDE_CODE_ENTRYPOINT="cli")

    def run_hook(self, tool, command, sid="s1", mode="default", raw=None, **env):
        data = {"session_id": sid, "hook_event_name": "PreToolUse", "permission_mode": mode, "tool_name": tool,
                "tool_input": {"command": command}}
        r = subprocess.run([sys.executable, "-I", HOOK], input=raw if raw is not None else json.dumps(data).encode(),
                           env=dict(self.env, **env), capture_output=True)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    def log(self):
        with open(os.path.join(self.home, ".claude", "state", "hidden-windows.log"), encoding="utf-8") as f:
            return [line.rstrip("\n").split("\t")[1:] for line in f]


class Table(Base):
    def test_refused(self):
        for n, (tool, command) in enumerate(DENY):
            with self.subTest(command):
                out = self.run_hook(tool, command, sid="d%d" % n)
                self.assertEqual((out or {}).get("permissionDecision"), "deny")
                self.assertIn("Start-Process -WindowStyle Hidden", out["permissionDecisionReason"])

    def test_let_through(self):
        for n, (tool, command) in enumerate(ALLOW):
            with self.subTest(command):
                self.assertIsNone(self.run_hook(tool, command, sid="a%d" % n))


class Rules(Base):
    BAD = "Start-Process python app.py"

    def test_cap_then_pass_per_session(self):
        got = [self.run_hook("PowerShell", self.BAD) for _ in range(4)]
        self.assertEqual([(g or {}).get("permissionDecision") for g in got], ["deny", "deny", None, None])
        self.assertEqual(self.run_hook("PowerShell", self.BAD, sid="s2")["permissionDecision"], "deny")
        self.assertEqual([x[1] for x in self.log()], ["denied 1", "denied 2", "cap passed", "cap passed", "denied 1"])
        self.assertEqual(self.log()[0], ["s1", "denied 1", "PowerShell", "python"])

    def test_off_switch_read_at_every_call(self):
        config = os.path.join(self.home, ".claude", "claude-plus.local.json")
        for value, refused in ((False, False), (True, True), (None, True)):
            with open(config, "w", encoding="utf-8") as f:
                json.dump({} if value is None else {"hidden_windows": value}, f)
            self.assertEqual(self.run_hook("PowerShell", self.BAD, sid="o%s" % value) is not None, refused, value)

    def test_child_runs_are_only_advised(self):
        for sid, mode, env in (("c1", "default", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}),
                               ("c2", "bypassPermissions", {})):
            out = self.run_hook("PowerShell", self.BAD, sid=sid, mode=mode, **env)
            self.assertNotIn("permissionDecision", out)
            self.assertIn("Start-Process -WindowStyle Hidden", out["additionalContext"])
        self.assertEqual([x[1] for x in self.log()], ["reminded", "reminded"])

    def test_bad_input_and_other_tools_pass(self):
        self.assertIsNone(self.run_hook("PowerShell", "", raw=b"not json"))
        self.assertIsNone(self.run_hook("Read", self.BAD))

    def test_log_is_cut(self):
        path = os.path.join(self.home, ".claude", "state", "hidden-windows.log")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write("x\told\told\told\told\n" * 6000)
        self.run_hook("PowerShell", self.BAD)
        self.assertLess(os.path.getsize(path), 34 * 1024)
        self.assertEqual(self.log()[-1][1], "denied 1")


class Registration(Base):
    def run_in_home(self, script, call):
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('m', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.%s()" % call)
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(ROOT, script)], env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def hooks(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return [(event, e.get("matcher"), h["command"], h.get("timeout"))
                    for event, entries in json.load(f).get("hooks", {}).items() for e in entries for h in e["hooks"]]

    def ours(self):
        return [h for h in self.hooks() if "hidden-windows.py" in h[2]]

    def expected(self):
        return [("PreToolUse", "Bash|PowerShell",
                 'python "%s"' % os.path.join(self.home, ".claude", "hooks", "hidden-windows.py"), 10)]

    def test_install_rerun_uninstall(self):
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python my-own-check.py"}]}
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PreToolUse": [mine]}}, f)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected())
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected(), "a rerun adds nothing")
        self.run_in_home("uninstall.py", "clean_settings")
        self.assertEqual(self.hooks(), [("PreToolUse", "Bash", "python my-own-check.py", None)])

    @unittest.skipUnless(os.path.exists(REAL_SETTINGS), "no settings.json on this account")
    def test_a_copy_of_the_real_settings_keeps_every_other_hook(self):
        shutil.copyfile(REAL_SETTINGS, os.path.join(self.home, ".claude", "settings.json"))
        # claude-plus's own commands name this account's home; the copy's are rewritten to the test home, so compare
        # by the script and its argument
        def others():
            return sorted((e, m or "", os.path.basename(c.replace('"', "")), t or 0)
                          for e, m, c, t in self.hooks() if "hidden-windows.py" not in c)
        before = others()
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(others(), before)
        self.assertEqual(self.ours(), self.expected())
        print("\n  hooks in the copy: %d others kept, 1 added" % len(before))

    def test_manifest_and_uninstall_list(self):
        spec = importlib.util.spec_from_file_location("apu", os.path.join(ROOT, "agent-panel-update.py"))
        U = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(U)
        self.assertIn(("hidden-windows.py", ".claude/hooks/hidden-windows.py", "early"), U.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            self.assertIn('"hidden-windows.py"', f.read())


if __name__ == "__main__":
    unittest.main()
