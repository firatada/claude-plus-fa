# Unit tests for context-guard.py's built-in steps and the "rule" override:
#   - stop at 90 % gives WARN_STEPS: the current state goes into the file that holds each fact (memory.md or its
#     memory/<topic>.md), never decisions or history; attempts go to trials.md, decisions to the project's decisions
#     doc or handoff.md's decision timeline; then the memory.md rules in short (RULES);
#   - resumed gives RESUME_STEPS, which puts the attempts the summary holds in trials.md;
#   - resumed and started name the memory/ topic file to read whole when the project has a memory/ folder, and
#     only then;
#   - {"rule": ...} in claude-plus.local.json replaces both with "run the ... steps in <rule>", without RULES.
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

    def project(self, topics):
        proj = os.path.join(self.home, "proj")
        os.makedirs(os.path.join(proj, ".git"))
        for name in ("handoff.md", "memory.md"):
            open(os.path.join(proj, name), "w").close()
        if topics:
            os.makedirs(os.path.join(proj, "memory"))
        return proj

    def session_start(self, mode, cwd):
        out = json.loads(self.run_mode(mode, {"cwd": cwd}).stdout)
        return out["systemMessage"], out["hookSpecificOutput"]["additionalContext"]

    def test_warn_steps(self):
        text = self.warn()
        self.assertIn("update the current state only", text)
        self.assertIn("in the file that holds each fact, the project's memory.md or its memory/<topic>.md", text)
        self.assertIn("never decisions or history", text)
        self.assertIn("rewritten in place", text)
        self.assertIn("trials.md in that attempt's folder (or the project root)", text)
        self.assertIn("decisions doc if it has one, else to the decision timeline in handoff.md", text)
        self.assertIn("link memory.md, never copy it", text)
        self.assertNotIn("each decision with its reason", text)
        self.assertLess(text.index("commit the work that is verified"), text.index("commit those documents"))
        self.assertTrue(text.endswith("then continue the work. " + self.guard_rules()))

    def guard_rules(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("context_guard", GUARD)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.RULES

    def test_rules_text(self):
        rules = self.guard_rules()
        for words in ("holds what is true now, one fact on one line in one place, under fixed topic headings",
                      "no dated narrative, no list of attempts", "removes the old value everywhere; it never appends",
                      "attempts with their results to trials.md", "lessons that outlive the project out of the project",
                      "Files under memory/ follow the same rules", "50,000 characters, so one Read returns it whole",
                      "about the person and how they work, never a project fact"):
            self.assertIn(words, rules)
        for private in ("mindmap", "CLAUDE.md", "Ada", "firat"):
            self.assertNotIn(private, rules)

    def test_topic_files_named_when_memory_folder(self):
        proj = self.project(topics=True)
        for mode in ("started", "resumed"):
            user, claude = self.session_start(mode, proj)
            self.assertIn("and, for the topic you work on, its file under memory/ whole", claude)
            self.assertIn("and the memory/ file of the topic it works on", user)

    def test_topic_files_not_named_without_folder(self):
        proj = self.project(topics=False)
        for mode in ("started", "resumed"):
            user, claude = self.session_start(mode, proj)
            self.assertIn("handoff.md and memory.md in %s" % proj, claude)
            self.assertNotIn("its file under memory/", claude)
            self.assertNotIn("memory/", user)

    def test_resume_steps(self):
        text = self.resume()
        self.assertIn("the attempts it holds with their results in trials.md", text)
        self.assertIn("after memory.md (or the memory/<topic>.md files) was last updated", text)

    def test_rule_override(self):
        self.rule("my CLAUDE.md")
        text = self.warn()
        self.assertIn('run the "on a context warning from the hook" steps in my CLAUDE.md', text)
        self.assertNotIn("trials.md", text)
        self.assertNotIn("How memory.md works", text)
        self.assertIn('run the "on resuming a session that opens with a summary" steps in my CLAUDE.md',
                      self.resume())

    def test_warns_once(self):
        self.warn()
        self.assertEqual(self.run_mode("stop", {"session_id": "s1"}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
