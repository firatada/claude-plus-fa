# Unit tests for the API credit way out (glm-fallback.py): the key's three sources and its failures, the window's
# state and text, the resume command's shape, the key only in the child's environment, and a fake `claude` that
# records what it gets:
#   - the key comes from ANTHROPIC_API_KEY or the key file's line (quotes, `export`, comments and a malformed file
#     handled), the key file is the local setting's "api_key_file" when given;
#   - the window is ready only with a key, says where the key goes when it is not, and never shows or logs the key;
#   - the run is `claude -p --resume <session>` (with --model and the skip flag when they apply), the key in its
#     environment only: the hook's environment and the parent process never get it;
#   - a record written for the run holds no key.
# Run: python -I tools/test-api-credit.py
# Nothing is spent: the fake `claude.cmd` stands in for Claude Code. glm-fallback.py is loaded as a module with
# HOME, the key file and the record folder on a temp folder; the window is replaced, so nothing opens.
import importlib.util, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="claude-plus-test-apicredit-")
KEY = "sk-ant-api03-TESTKEY-not-a-real-key-0123456789"
SID = "11111111-2222-3333-4444-555555555555"


def load():
    spec = importlib.util.spec_from_file_location("glm_fallback", os.path.join(HERE, "..", "glm-fallback.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HOME = TMP
    m.RETURN_DIR = os.path.join(TMP, "glm-return")
    m.LOCAL_FILE = os.path.join(TMP, "claude-plus.local.json")
    m.API_KEY_FILE = os.path.join(TMP, "claude-plus-api.env")
    m.LIMITS_FILE = os.path.join(TMP, "rate_limits.json")
    m.KEY_FILE = os.path.join(TMP, "glm.env")
    return m


fb = load()
os.environ.pop(fb.API_KEY_NAME, None)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def remove(path):
    if os.path.exists(path):
        os.remove(path)


class KeySource(unittest.TestCase):
    def setUp(self):
        os.environ.pop(fb.API_KEY_NAME, None)
        remove(fb.API_KEY_FILE)
        remove(fb.LOCAL_FILE)

    def test_missing_file_is_missing(self):
        self.assertEqual(fb.api_key(), (None, "missing"))

    def test_valid_line_in_file(self):
        write(fb.API_KEY_FILE, "# the Max API credit\nANTHROPIC_API_KEY=%s\n" % KEY)
        self.assertEqual(fb.api_key(), (KEY, fb.API_KEY_FILE))

    def test_quotes_and_export_are_read(self):
        write(fb.API_KEY_FILE, 'export ANTHROPIC_API_KEY="%s"\r\n' % KEY)
        self.assertEqual(fb.api_key()[0], KEY)
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY='%s'\n" % KEY)
        self.assertEqual(fb.api_key()[0], KEY)

    def test_malformed_files_are_malformed(self):
        for text in ("", "ANTHROPIC_API_KEY=\n", "ANTHROPIC_API_KEY=PASTE_YOUR_KEY_HERE\n",
                     "ANTHROPIC_API_KEY=sk-ant with a space\n", "OTHER=%s\n" % KEY, "just some text\n",
                     "ANTHROPIC_API_KEY=notakey\n"):
            write(fb.API_KEY_FILE, text)
            self.assertEqual(fb.api_key(), (None, "malformed"), repr(text))

    def test_binary_file_is_malformed(self):
        with open(fb.API_KEY_FILE, "wb") as f:
            f.write(b"\xff\xfe\x00\x81 ANTHROPIC_API_KEY")
        self.assertEqual(fb.api_key(), (None, "malformed"))

    def test_environment_wins_when_valid(self):
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY=sk-ant-api03-other-file-key\n")
        os.environ[fb.API_KEY_NAME] = KEY
        try:
            self.assertEqual(fb.api_key(), (KEY, "environment"))
        finally:
            os.environ.pop(fb.API_KEY_NAME, None)

    def test_local_setting_moves_the_file(self):
        other = os.path.join(TMP, "maintainer.env")
        write(other, "ANTHROPIC_API_KEY=%s\n" % KEY)
        write(fb.LOCAL_FILE, json.dumps({"api_key_file": other, "rule": "x"}))
        self.assertEqual(fb.api_key_file(), other)
        self.assertEqual(fb.api_key(), (KEY, other))

    def test_unreadable_local_setting_keeps_the_default(self):
        write(fb.LOCAL_FILE, "{ not json")
        self.assertEqual(fb.api_key_file(), fb.API_KEY_FILE)
        write(fb.LOCAL_FILE, json.dumps({"api_key_file": "   "}))
        self.assertEqual(fb.api_key_file(), fb.API_KEY_FILE)


class WindowState(unittest.TestCase):
    """The way-out window's Api object, captured where ask_out() would show it."""

    def window(self):
        seen = {}

        def fake_show(title, page, api, forward, activate=True, width=424):
            seen["page"], seen["api"] = page, api
        real = fb.show
        fb.show = fake_show
        try:
            fb.ask_out("example", forward=False, transcript=None, cwd=TMP)
        finally:
            fb.show = real
        return seen["api"], seen["page"]

    def setUp(self):
        os.environ.pop(fb.API_KEY_NAME, None)
        remove(fb.API_KEY_FILE)
        remove(fb.LOCAL_FILE)

    def test_not_ready_says_where_the_key_goes(self):
        api, page = self.window()
        st = api.state()["api"]
        self.assertFalse(st["ready"])
        self.assertEqual(st["path"], fb.API_KEY_FILE)
        self.assertEqual(st["why"], fb.API_WHY["missing"])
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY=\n")
        st = self.window()[0].state()["api"]
        self.assertEqual(st["why"], fb.API_WHY["malformed"])
        self.assertIn('id="api"', page)
        self.assertIn("Set Up API Credit", page)

    def test_ready_when_a_key_is_found_and_the_key_never_shown(self):
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY=%s\n" % KEY)
        api, page = self.window()
        state = api.state()
        self.assertTrue(state["api"]["ready"])
        self.assertEqual(state["api"]["why"], "")
        self.assertNotIn(KEY, json.dumps(state))
        self.assertNotIn(KEY, page)
        self.assertNotIn(KEY[10:], page)  # not even a part of it

    def test_pool_is_named_and_the_option_is_in_the_footer(self):
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY=%s\n" % KEY)
        _, page = self.window()
        self.assertIn("Runs on the API credit (Max, $100 promotional).", page)
        self.assertIn('<button class="btn" id="api"></button>', page)
        self.assertIn('id="pool" hidden', page)  # shown by the script when the key is found

    def test_go_without_a_key_refuses(self):
        api, _ = self.window()
        r = api.go("api")
        self.assertFalse(r["ok"])
        self.assertNotIn(KEY, r["error"])
        self.assertIn(fb.API_KEY_FILE, r["error"])


class Command(unittest.TestCase):
    def test_resume_shape(self):
        cmd = fb.api_command(SID, skip=False)
        self.assertTrue(cmd.startswith("claude -p --resume %s " % SID), cmd)
        self.assertNotIn("--model", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        self.assertNotIn(KEY, cmd)
        self.assertEqual(cmd.count('"'), 2)  # the prompt, once, in double quotes

    def test_model_and_skip_flag(self):
        cmd = fb.api_command(SID, skip=True, model="claude-opus-5-5")
        self.assertIn("--model claude-opus-5-5", cmd)
        self.assertIn("--dangerously-skip-permissions", cmd)
        self.assertNotIn("--model default", fb.api_command(SID, skip=False, model="default"))

    def test_prompt_has_no_quote_or_percent(self):
        cmd = fb.api_command(SID, skip=False, work=['a "quoted" 100% job'])
        self.assertEqual(cmd.count('"'), 2)
        self.assertNotIn("%", cmd)

    def test_child_environment_is_the_only_holder(self):
        os.environ["CLAUDE_CODE_CHILD_SESSION"] = "1"  # a marker clean_env() must strip
        try:
            env = fb.api_env(KEY)
        finally:
            os.environ.pop("CLAUDE_CODE_CHILD_SESSION", None)
        self.assertEqual(env[fb.API_KEY_NAME], KEY)
        self.assertNotIn("CLAUDE_CODE_CHILD_SESSION", env)
        self.assertNotIn(fb.API_KEY_NAME, os.environ)  # the hook's own environment never gets it

    def test_record_holds_no_key(self):
        write(fb.API_KEY_FILE, "ANTHROPIC_API_KEY=%s\n" % KEY)
        rec = fb.record_switch(SID, TMP, None, None, True, via="api", transcript=None, name="s", work=[])
        self.assertEqual(rec["via"], "api")
        with open(os.path.join(fb.RETURN_DIR, SID + ".json"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(KEY, text)


class FakeClaude(unittest.TestCase):
    """The run's command line as the console runs it, with a fake claude.cmd first on PATH. It records its
    arguments and whether the key is in its environment, never the key itself."""

    def test_fake_claude_gets_the_key_and_the_resume_only_in_its_own_environment(self):
        bin_dir = os.path.join(TMP, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        log = os.path.join(TMP, "fake-claude.log")
        with open(os.path.join(bin_dir, "claude.cmd"), "w", encoding="utf-8") as f:
            f.write('@echo off\r\n>> "%s" echo ARGS %%*\r\n' % log)
            f.write('if defined ANTHROPIC_API_KEY (>> "%s" echo KEY_SEEN=yes) else (>> "%s" echo KEY_SEEN=no)\r\n'
                    % (log, log))
        env = fb.api_env(KEY)
        env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
        cmd = "title test& " + fb.api_command(SID, skip=True, model="claude-opus-5-5")
        r = subprocess.run("cmd /c " + cmd, env=env, cwd=TMP, creationflags=0x08000000, timeout=60)
        self.assertEqual(r.returncode, 0)
        with open(log, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("-p --resume %s --model claude-opus-5-5 --dangerously-skip-permissions" % SID, text)
        self.assertIn("KEY_SEEN=yes", text)
        self.assertNotIn(KEY, text)
        self.assertNotIn(fb.API_KEY_NAME, os.environ)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1, exit=False)
    finally:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
