# Unit tests for context-guard.py's built-in steps and the "rule" override:
#   - stop at 90 % gives WARN_STEPS: memory.md holds the current state only (never decisions or history),
#     attempts go to trials.md, decisions to the project's decisions doc or handoff.md's decision timeline;
#   - resumed gives RESUME_STEPS, which puts the attempts the summary holds in trials.md;
#   - {"rule": ...} in claude-plus.local.json replaces both with "run the ... steps in <rule>".
# Run: python -I tools/test-context-guard.py
# Every run uses a temp home (claude-plus-test- prefix) removed afterwards; the real ~/.claude is never touched.
import json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "..", "context-guard.py")


class ContextGuard(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-")
        os.makedirs(os.path.join(self.home, ".claude", "state", "context"))
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def rule(self, text):
        with open(os.path.join(self.home, ".claude", "claude-plus.local.json"), "w", encoding="utf-8") as f:
            json.dump({"rule": text}, f)

    def run_mode(self, mode, data):
        return subprocess.run([sys.executable, "-I", GUARD, mode], input=json.dumps(data), env=self.env,
                              capture_output=True, text=True, encoding="utf-8")

    def warn(self):
        with open(os.path.join(self.home, ".claude", "state", "context", "s1.json"), "w") as f:
            json.dump({"used_percentage": 91}, f)
        r = self.run_mode("stop", {"session_id": "s1"})
        self.assertEqual(r.returncode, 2)
        return r.stderr

    def resume(self):
        r = self.run_mode("resumed", {"cwd": self.home})
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_warn_steps(self):
        text = self.warn()
        self.assertIn("memory.md with the current state only", text)
        self.assertIn("never decisions or history", text)
        self.assertIn("rewritten in place", text)
        self.assertIn("trials.md in that attempt's folder (or the project root)", text)
        self.assertIn("decisions doc if it has one, else to the decision timeline in handoff.md", text)
        self.assertIn("link memory.md, never copy it", text)
        self.assertNotIn("each decision with its reason", text)
        self.assertLess(text.index("commit the work that is verified"), text.index("commit those documents"))

    def test_resume_steps(self):
        self.assertIn("the attempts it holds with their results in trials.md", self.resume())

    def test_rule_override(self):
        self.rule("my CLAUDE.md")
        text = self.warn()
        self.assertIn('run the "on a context warning from the hook" steps in my CLAUDE.md', text)
        self.assertNotIn("trials.md", text)
        self.assertIn('run the "on resuming a session that opens with a summary" steps in my CLAUDE.md',
                      self.resume())

    def test_warns_once(self):
        self.warn()
        self.assertEqual(self.run_mode("stop", {"session_id": "s1"}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
