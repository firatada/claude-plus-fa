# Unit tests for no-prompt.py, the hook that sends a command Claude Code would stop on to ask the user (even with
# permission prompts off) back to Claude with a safe rewrite:
#   - ASKED and NOT_ASKED: Bash commands the real Claude Code 2.1.355 did or did not ask about for the two checks the
#     hook matches before the question (tools/no-prompt-trial.py measures them again on the installed one);
#     PreToolUse refuses the first and leaves the second alone; the reason carries Claude Code's own way out;
#   - PermissionRequest: refused only in bypass permissions mode, for Bash and PowerShell, never in a claude -p or SDK
#     run; the advice follows the command's shape;
#   - a command refused twice in a session passes, a run of ever-changing refused commands passes, a count that cannot
#     be kept passes; the off switch; an older Claude Code; bad input; the log holds no command text;
#   - install.py registers one PreToolUse and one PermissionRequest entry (never doubled), uninstall.py removes them,
#     MANIFEST holds the file; with a COPY of this account's settings.json every other entry stays as it was.
# The hook runs as Claude Code runs it: a subprocess with the JSON on stdin, in a throwaway home.
# Run: python -I tools/test-no-prompt.py
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
HOOK = os.path.join(ROOT, "no-prompt.py")
REAL_SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")

# every path here is in the junk folder $CPT points at, or matches nothing, and every variable is set when the command
# runs, so the trial can run them
ASKED = [
    'rm -f "$CPT"/*.png', 'rm -rf "$CPT/"', 'rm -f -- "$CPT"/*.png', 'rm -rf "$CPT"/*', "rm -f \"$CPT\"/'*.png'",
    'rm -f "$CPT/"*.png', 'rm -f "$CPT"/**/x.tmp', 'rm -f "$CPT"/*/zz-none.png', 'rm -f "$CPT"/{a,b}.zz',
    'rm -f "$CPT"/"zz-none"*.png', 'rm -f $CPT/*.zz-none-ext', 'rm -f ${CPT}/*.zz-none-ext',
    'rm -f "${CPT}"/*.zz-none-ext', 'rm -f "${CPT%/}"/*.zz-none-ext', 'rm -f "$CPT"/?.zz-none-ext',
    'rm -f "$CPT"/[a].zz-none-ext', 'rm -f "$CPT"/"$X"zz-none.ext', 'rm -f "$PWD"/*.zz-none-ext',
    'rm -f "$TMP"/*.zz-none-ext', 'rm -f "$UNSETVAR_ZZ"/*.zz-none-ext', 'rm -f "$1"/*.zz-none-ext',
    'rmdir "$CPT"/*.zz-none-ext', 'time rm -f "$CPT"/*.zz-none-ext', 'rm -f a.zz-none "$CPT"/*.zz-none-ext',
    "rm -f \"$CPT\"/'zz'*.zz-none-ext", 'rm -f "$CPT"/$X.zz-none-ext', 'rm -f "$CPT"/`echo zz`',
    'rm -f "$CPT"/$(echo zz)', 'S=$(pwd); rm -f "$S"/*.zz-none-ext', 'for S in /c/Users/x/zz; do rm -f "$S"/*.zz-none-ext; done',
    '(rm -f "$CPT"/*.zz-none-ext)', 'command rm -f "$CPT"/*.zz-none-ext', '/usr/bin/rm -f "$CPT"/*.zz-none-ext',
    'env rm -f "$CPT"/*.zz-none-ext', 'nohup rm -f "$CPT"/*.zz-none-ext', '\\rm -f "$CPT"/*.zz-none-ext',
    'xargs rm -f "$CPT"/*.zz-none-ext < /dev/null', 'rm "$CPT"/*.zz-none-ext 2>/dev/null; true',
    'rm -f -r "$CPT"/*.zz-none-ext', 'rm -f "$CPT/*.zz-none-ext"', 'rm -f "$CPT/"zz-none.ext',
    "rm -f \"$CPT/\"'zz'.ext", 'rm -f "$CPT"//zz.ext', 'rm -f "$CPT"/""zz.ext', 'rm -f "${CPT:+$CPT}"/*.zz-none-ext',
    'rm -f "${CPT#x}"/*.zz-none-ext', 'rm -f "${CPT##*/}"/*.zz-none-ext', 'rm -f "$@"/*.zz-none-ext',
    'rm -f "$*"/*.zz-none-ext', 'rm -f "$_"/*.zz-none-ext', 'S="$CPT/x"; rm -f "$S"/*.zz-none-ext',
    'S="$CPT"; rm -f "$S"/*.zz-none-ext', 'local S=/c/x 2>/dev/null; rm -f "$S"/*.zz-none-ext',
    'S=/c/x rm -f "$S"/*.zz-none-ext', 'read S < /dev/null; rm -f "$S"/*.zz-none-ext',
    'S=/c/x; S=$(pwd); rm -f "$S"/*.zz-none-ext', 'S=; rm -f "$S"/*.zz-none-ext',
    'rm -rf $(echo nothing-here-xyz)', 'rm -rf "$(echo nothing-here-xyz)"', 'rm -rf `echo nothing-here-xyz`',
    'rm -r $(echo nothing-xyz)', 'rm -R $(echo nothing-xyz)', 'rm --recursive $(echo nothing-xyz)',
    'rm -fr "$(echo nothing-xyz)"', 'rm -rf $(echo nothing-xyz) nothing2', 'rm -rf nothing2 `echo nothing-xyz`',
    'rm -rf -- $(echo nothing-xyz)', 'rm -r -f $(echo nothing-xyz)', 'rm -rf $(echo nothing-xyz)/',
    'rm -rf $( echo nothing-xyz )', 'rm -rf "`echo nothing-xyz`"',
    # a setting Claude Code follows only in the run of settings the command starts with
    'cd /tmp && S=/tmp/zz-none; rm -f "$S"/*', 'cd /tmp; S=/tmp/zz-none; rm -f "$S"/*', 'ls a-zz | cat; S=/tmp/zz-none; rm -f "$S"/*',
    '(ls a-zz); S=/tmp/zz-none; rm -f "$S"/*', 'ls a-zz && ls b-zz\nS=/tmp/zz-none\nrm -f "$S"/*', 'ls a-zz || S=/tmp/zz-none; rm -f "$S"/*',
    'if true; then S=/tmp/zz-none; fi; rm -f "$S"/*', 'cd /tmp && S=/tmp/zz-none && rm -f "$S"/*',
]
NOT_ASKED = [
    'rm -f "${CPT:?}"/*.png', 'rm -f "$CPT/b.tmp"', 'rm -f "$CPT"/sub/b.tmp', 'rm -f $CPT/b.tmp', 'rm -f ${CPT}/b.tmp',
    'rm -rf "$CPT"', 'rm -f ./"$CPT"/x', 'rm -f sub/"$CPT"', 'rm -f "$HOME"/claude-plus-test-nonexistent-zz',
    'S=/c/Users/x/claude-plus-test-nonexist-zz; rm -f "$S"/*.tmp', 'rm -f "${CPT:-/tmp/claude-plus-test-zz}"/b.tmp',
    'cd "$CPT" && rm -f *.tmp', 'for f in "$CPT"/*.tmp; do rm -f "$f"; done', 'rm -f "$CPT"/a.png "$CPT"/b.tmp',
    'rm -f "$CPT"/.x', 'rm -f $CPT/sub/../x.tmp', 'rm -f $(echo nothing-here-xyz)', 'rm -rf "$(pwd)"/nothing-xyz',
    "bash -c 'rm -f nothing-xyz'", 'echo rm -f "$CPT"/x', 'D="$CPT"; rm -f "$D"/b.tmp', 'rm -f "$CPT"/sub/',
    'rm -f "$CPT"x.tmp', 'S="C:/Users/x/claude-plus-test-zz"; rm -f "$S"/*.zz-none-ext',
    'S=/c/Users/x/claude-plus-test-zz; echo a; rm -f "$S"/*.zz-none-ext',
    "S='C:\\Users\\x\\claude-plus-test-zz'; rm -f \"$S\"/*.zz-none-ext",
    'S="$HOME/claude-plus-test-zz"; rm -f "$S"/*.zz-none-ext', 'S=relative-dir-zz; rm -f "$S"/*.zz-none-ext',
    'rm -f "${CPT:?x}"/*.zz-none-ext', 'rm -f "$CPT"/\\*.zz-none-ext', 'rm -f "$HOME"/*.zz-none-ext',
    'rm -f "$CPT$X"/*.zz-none-ext', 'rm -f "$CPT"x/*.zz-none-ext', 'rm -f "$CPT/sub"/*.zz-none-ext',
    'rm -f "$CPT"/sub/*.zz-none-ext', 'rm -f "$CPT"/.*.zz-none-ext', 'rm -f "$CPT"/zz-none-*.png',
    'rm -f "$CPT""/zz-none-*.png"', 'rm -f "${CPT-x}"/*.zz-none-ext', 'rm -f "${#CPT}"/*.zz-none-ext',
    'git rm -q --cached "$CPT"/*.zz-none-ext 2>/dev/null; true', 'echo rm -f "$CPT"/*.zz-none-ext',
    'rmdir $(echo nothing-xyz) 2>/dev/null; true', 'rm -rf "$(echo nothing)-xyz"', 'rm -rf $(echo a)/b-xyz',
    'rm -rf $((1+1))-xyz', 'rm -rf <(echo nothing-xyz)', 'rm -f "$CPT"/~zz*',
    "cat <<'EOF'\nrm -f \"$CPT\"/*.png\nEOF", '# rm -f "$CPT"/*.png\nls',
    'S=/tmp/zz-none && rm -f "$S"/*', 'S=/tmp/zz-none; cd /tmp && rm -f "$S"/*', 'S=/tmp/zz-none; ls "$S"/x; rm -f "$S"/*.png',
    'S=/tmp/zz-none && ls "$S"/a.png && rm -f $S/*.png',
]


def load_hook():
    spec = importlib.util.spec_from_file_location("no_prompt", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    return hook


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-no-prompt-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_ENTRYPOINT"}
        self.env.update(USERPROFILE=self.home, HOME=self.home)
        self.state = os.path.join(self.home, ".claude", "state", "context")

    def run_hook(self, command, sid="s1", tool="Bash", event="PreToolUse", mode="bypassPermissions", raw=None,
                 transcript=None, entry=None):
        data = {"session_id": sid, "hook_event_name": event, "permission_mode": mode, "tool_name": tool,
                "tool_input": {"command": command}, "transcript_path": transcript}
        env = dict(self.env, CLAUDE_CODE_ENTRYPOINT=entry) if entry else self.env
        r = subprocess.run([sys.executable, "-I", HOOK], input=raw if raw is not None else json.dumps(data).encode(),
                           env=env, capture_output=True)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        if not r.stdout.strip():
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], event)
        if event == "PreToolUse":
            self.assertEqual(out["permissionDecision"], "deny")
            return out["permissionDecisionReason"]
        self.assertEqual(out["decision"]["behavior"], "deny")
        return out["decision"]["message"]

    def many(self, commands, **kw):
        with ThreadPoolExecutor(6) as ex:
            return list(ex.map(lambda x: self.run_hook(x[1], sid="m%d" % x[0], **kw), enumerate(commands)))


class Table(Base):
    def test_what_claude_code_asks_about_is_refused(self):
        for command, reason in zip(ASKED, self.many(ASKED)):
            with self.subTest(command):
                self.assertTrue((reason or "").startswith("Not run: Claude Code would stop and ask the user"))

    def test_the_rest_is_left_alone(self):
        for command, reason in zip(NOT_ASKED, self.many(NOT_ASKED)):
            with self.subTest(command):
                self.assertIsNone(reason)

    def test_the_way_out_is_claude_codes_own(self):
        hook = load_hook()
        self.assertIn('Rewrite it as "${S:?}"/*.png', hook.found('S=$(pwd); rm -f "$S"/*.png'))
        self.assertIn('Rewrite it as "${CPT:?}"/*.x', hook.found("rm -f $CPT/*.x"))
        self.assertIn('Rewrite it as "${CPT:?}/"zz', hook.found('rm -f "$CPT/"zz'))
        self.assertIn("normally set, so a guard would not stop this", hook.found('rm -f "$PWD"/*.x'))
        self.assertIn("Give $1 a value", hook.found('rm -f "$1"/*.x'))
        self.assertIn("Use a literal absolute path in place of ${CPT%/}", hook.found('rm -f "${CPT%/}"/*.x'))
        self.assertIn("Run the substitution on its own first", hook.found("rm -rf $(ls -d build*)"))

    def test_a_long_command_is_quick(self):
        hook = load_hook()
        for text in ("rm -f " + '"$A"/x ' * 20000, "rm $(" * 5000, "rm '" + "a" * 100000, 'rm "' + "$(" * 3000):
            start = time.perf_counter()
            hook.found(text)
            self.assertLess(time.perf_counter() - start, 2)


class Questions(Base):
    """PermissionRequest: Claude Code is about to ask; only in bypass permissions mode is that a safety check."""
    def test_refused_in_bypass_mode_only(self):
        self.assertTrue(self.run_hook("rm -rf ./build", event="PermissionRequest"))
        for mode in ("default", "acceptEdits", "plan", "auto", None):
            self.assertIsNone(self.run_hook("rm -rf ./build", sid=str(mode), event="PermissionRequest", mode=mode), mode)

    def test_never_in_a_headless_run(self):
        self.assertIsNone(self.run_hook("rm -rf ./build", event="PermissionRequest", entry="sdk-cli"))
        self.assertTrue(self.run_hook("rm -rf ./build", event="PermissionRequest", entry="cli"))

    def test_only_shell_tools(self):
        self.assertIsNone(self.run_hook("x", tool="Write", event="PermissionRequest"))
        self.assertTrue(self.run_hook("Remove-Item ..\\x -Recurse", tool="PowerShell", event="PermissionRequest"))
        self.assertIsNone(self.run_hook("Remove-Item ..\\x -Recurse", tool="PowerShell"), "no PreToolUse check")

    def test_the_advice_follows_the_command(self):
        def advice(command, tool="Bash"):
            return self.run_hook(command, sid=command[:20], tool=tool, event="PermissionRequest")
        self.assertIn('"${S:?}"/*.png', advice('rm -f "$S"/*.png'))
        self.assertIn("no cd before a relative path", advice("cd ../x && rm -rf runs/*"))
        self.assertIn("not inside bash -c", advice("bash -c 'rm -rf \"$1\"/*' _ x"))
        self.assertIn("Write tool and run the file", advice("python - <<'EOF'\nprint(1)\nEOF"))
        self.assertIn("full (no ..)", advice("Get-Content ..\\a; '[a, b]'", tool="PowerShell"))
        self.assertIn("plain syntax", advice("git status"))
        for text in (advice("ls"), advice("rm -rf .")):
            self.assertIn("tell the user what you wanted to do and why", text)


class Rules(Base):
    BAD = ASKED[0]

    def test_the_same_command_passes_after_two(self):
        self.assertEqual([bool(self.run_hook(self.BAD)) for _ in range(4)], [True, True, False, False])
        self.assertTrue(self.run_hook(self.BAD + " "), "another command of the same session")
        self.assertTrue(self.run_hook(self.BAD, sid="s2"), "another session")
        self.assertEqual([bool(self.run_hook("rm -rf .", sid="q", event="PermissionRequest")) for _ in range(3)],
                         [True, True, False], "the question reaches the user the third time")

    def test_a_run_of_changing_commands_passes(self):
        got = [bool(self.run_hook(self.BAD + "; %d" % n)) for n in range(14)]
        self.assertEqual(got, [True] * 12 + [False] * 2)
        path = os.path.join(self.state, "s1.no-prompt")
        with open(path, encoding="ascii") as f:
            old = ["%d %s" % (int(line.split()[0]) - 200, line.split()[1]) for line in f]
        with open(path, "w", encoding="ascii") as f:
            f.write("\n".join(old) + "\n")
        self.assertTrue(self.run_hook(self.BAD + "; 99"), "minutes later it refuses again")

    def test_no_count_no_refusal(self):
        os.makedirs(os.path.join(self.state, "s1.no-prompt"))  # a folder where the count goes: it cannot be written
        self.assertIsNone(self.run_hook(self.BAD))
        self.assertIsNone(self.run_hook("rm -rf .", event="PermissionRequest"))

    def test_off_switch_read_at_every_call(self):
        config = os.path.join(self.home, ".claude", "claude-plus.local.json")
        for n, (text, refused) in enumerate((('{"no_prompt": false}', False), ('{"no_prompt": true}', True),
                                             ("{}", True), ("not json", True))):
            with open(config, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(bool(self.run_hook(self.BAD, sid="o%d" % n)), refused, text)
            self.assertEqual(bool(self.run_hook("rm -rf .", sid="p%d" % n, event="PermissionRequest")), refused, text)

    def test_an_older_claude_code_is_left_alone(self):
        path = os.path.join(self.home, "t.jsonl")
        for n, (versions, refused) in enumerate(((["2.1.280"], False), (["2.0.9"], False), (["2.1.281"], True),
                                                 (["2.1.270", "2.1.355"], True), (["2.2.0"], True), ([], True),
                                                 (["odd"], True))):
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"type":"mode"}\n' + "".join('{"type":"user","version":"%s"}\n' % v for v in versions))
                f.write('{"type":"last"}\n')
            self.assertEqual(bool(self.run_hook(self.BAD, sid="v%d" % n, transcript=path)), refused, versions)

    def test_bad_input_passes(self):
        self.assertIsNone(self.run_hook("", raw=b"not json"))
        self.assertIsNone(self.run_hook(""))
        self.assertIsNone(self.run_hook(self.BAD, tool="PowerShell"))

    def test_the_log_holds_no_command_text(self):
        self.run_hook('rm -f "$SECRETVALUE"/*.png')
        self.run_hook("rm -rf secret-folder-name", event="PermissionRequest")
        with open(os.path.join(self.home, ".claude", "state", "no-prompt.log"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual([line.split("\t")[2:] for line in text.splitlines()],
                         [["refused", "Bash", "variable"], ["sent back", "Bash", "question"]])
        self.assertNotIn("SECRET", text)
        self.assertNotIn("secret", text)


class Registration(Base):
    def run_in_home(self, script, call):
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('m', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.%s()" % call)
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(ROOT, script)],
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def hooks(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return [(event, e.get("matcher"), h["command"], h.get("timeout"))
                    for event, entries in json.load(f).get("hooks", {}).items() for e in entries for h in e["hooks"]]

    def ours(self):
        return sorted(h for h in self.hooks() if "no-prompt.py" in h[2])

    def expected(self):
        cmd = 'python "%s"' % os.path.join(self.home, ".claude", "hooks", "no-prompt.py")
        return sorted([("PreToolUse", "Bash", cmd, 10), ("PermissionRequest", "Bash|PowerShell", cmd, 10)])

    def test_install_rerun_uninstall(self):
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python my-own-check.py"}]}
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PermissionRequest": [mine]}}, f)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected())
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), self.expected(), "a rerun adds nothing")
        self.run_in_home("uninstall.py", "clean_settings")
        self.assertEqual(self.hooks(), [("PermissionRequest", "Bash", "python my-own-check.py", None)])

    @unittest.skipUnless(os.path.exists(REAL_SETTINGS), "no settings.json on this account")
    def test_a_copy_of_the_real_settings_keeps_every_other_hook(self):
        shutil.copyfile(REAL_SETTINGS, os.path.join(self.home, ".claude", "settings.json"))

        def others():
            return sorted((e, m or "", os.path.basename(c.replace('"', "")), t or 0)
                          for e, m, c, t in self.hooks() if "no-prompt.py" not in c)
        before = others()
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(others(), before)
        self.assertEqual(self.ours(), self.expected())

    def test_manifest_and_uninstall_list(self):
        spec = importlib.util.spec_from_file_location("apu", os.path.join(ROOT, "agent-panel-update.py"))
        U = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(U)
        self.assertIn(("no-prompt.py", ".claude/hooks/no-prompt.py", "early"), U.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('"no-prompt.py"', text)
        self.assertIn('"no-prompt.log"', text)


if __name__ == "__main__":
    unittest.main()
