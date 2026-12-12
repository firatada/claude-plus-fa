# Unit tests for the memory.md budget hook (memory-budget.py) and its registration:
#   - the warning: a project memory.md or memory/<topic>.md over 50,000 characters gets the clean-up order and the
#     memory.md rules on every write; under it, or a file under ~/.claude, says nothing; a shell command counts only a
#     file changed just now; bad input never blocks (exit 0, no output);
#   - any other .md over the budget gets the plan-the-split message (or the limits doc's section), once per file per
#     session; a CLAUDE.md past 200 lines (or the stored claude_md_lines) gets its own message, once per file per
#     session, ~/.claude/CLAUDE.md included and every other file under ~/.claude still skipped;
#   - the rules are word for word the same in memory-budget.py and context-guard.py;
#   - install.py registers exactly one PostToolUse entry: on fresh settings, on settings already holding a hand-made
#     entry for ~/.claude/hooks/memory-budget.py (replaced, never doubled), and on a rerun; other hooks are kept;
#   - uninstall.py removes it and keeps the user's own PostToolUse hooks.
# Run: python -I tools/test-memory-budget.py
# Every run uses a temp home (claude-plus-test- prefix) removed afterwards; the real ~/.claude is never touched.
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
HOOK = os.path.join(ROOT, "memory-budget.py")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home)

    def write(self, rel, chars, text=None):
        p = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("x" * chars if text is None else text)
        return p


class Warning(Base):
    def hook(self, data):
        r = subprocess.run([sys.executable, "-I", HOOK], input=data if isinstance(data, str) else json.dumps(data),
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None

    def edit(self, path, sid=None):
        data = {"tool_name": "Edit", "tool_input": {"file_path": path}, "cwd": self.home}
        if sid:
            data["session_id"] = sid
        return self.hook(data)

    def set_doc(self):
        doc = os.path.join(self.home, "docs", "md-limits.md")
        with open(os.path.join(self.home, ".claude", "claude-plus.local.json"), "w", encoding="utf-8") as f:
            json.dump({"limits_doc": doc}, f)
        return doc

    def lines(self, rel, n):
        return self.write(rel, 0, "rule\n" * n)

    def test_over_budget(self):
        p = self.write("proj/memory.md", 50_001)
        msg = self.edit(p)
        self.assertIn("%s is 50,001 characters, over the 50,000 budget" % p, msg)
        for words in ("delete lines a newer line replaces", "to that folder's trials.md",
                      "move the largest topic heading whole to memory/<topic>.md",
                      "opening with a Parent: line and a ## Scope section", "memory.md says it is an index",
                      "a new fact goes into its topic file, never into memory.md",
                      "the project's CLAUDE.md, where it points at memory.md, says the same",
                      "one fact on one line in one place", "removes the old value everywhere",
                      "Claude Code's own auto-memory"):
            self.assertIn(words, msg)
        self.assertLess(msg.index("delete lines"), msg.index("move the largest topic heading"))
        for private in ("mindmap", "global CLAUDE.md", "Ada", "firat"):
            self.assertNotIn(private, msg.replace(self.home, ""))

    def test_topic_file_counts(self):
        self.assertIsNotNone(self.edit(self.write("proj/memory/reply.md", 60_000)))

    def test_silent(self):
        self.assertIsNone(self.edit(self.write("proj/memory.md", 50_000)))          # at the budget
        self.assertIsNone(self.edit(self.write("proj/notes.md", 50_000)))
        self.assertIsNone(self.edit(self.write("proj/notes.txt", 90_000)))          # not an md
        self.assertIsNone(self.edit(self.write(".claude/projects/x/memory/MEMORY.md", 90_000)))  # auto-memory
        self.assertIsNone(self.edit(self.write(".claude/memory.md", 90_000)))
        self.assertIsNone(self.edit(self.write(".claude/notes.md", 90_000)))
        self.assertIsNone(self.edit(self.lines(".claude/plugins/x/CLAUDE.md", 300)))  # only ~/.claude/CLAUDE.md
        self.assertIsNone(self.hook("not json"))
        self.assertIsNone(self.hook({"tool_name": "Read", "tool_input": {"file_path": "memory.md"}}))

    def test_shell_counts_only_a_fresh_change(self):
        p = self.write("proj/memory.md", 70_000)
        cmd = {"tool_name": "Bash", "tool_input": {"command": "cat memory.md"}, "cwd": os.path.dirname(p)}
        self.assertIsNotNone(self.hook(cmd))
        old = time.time() - 300
        os.utime(p, (old, old))
        self.assertIsNone(self.hook(cmd))

    def test_any_md_over_budget(self):
        p = self.write("proj/docs/notes.md", 60_000)
        msg = self.edit(p)
        self.assertTrue(msg.startswith("md size: %s is 60,000 characters, over the 50,000 budget; "
                                       "this file no longer fits one read." % p), msg)
        for words in ("plan its split", "an existing md whose ## Scope covers it", "a new child md",
                      "Parent: line", "Show the user the plan", "wait for a yes; nothing moves before it"):
            self.assertIn(words, msg)
        self.assertNotIn("How memory.md works", msg)
        self.assertNotIn("delete lines a newer line replaces", msg)
        p = self.lines("proj/long.md", 2_001)
        self.assertIn("%s has 2,001 lines, over the 2,000 lines one Read returns" % p, self.edit(p))
        for private in ("mindmap", "global CLAUDE.md", "Ada", "firat"):
            self.assertNotIn(private, msg.replace(self.home, ""))

    def test_any_md_points_at_the_doc(self):
        doc = self.set_doc()
        msg = self.edit(self.write("proj/notes.md", 60_000))
        self.assertIn("Open %s § Splitting an md that does not fit one read and follow it: plan the split" % doc, msg)
        self.assertIn("show the user the plan and wait for a yes; nothing moves before it", msg)

    def test_once_per_file_per_session(self):
        p = self.write("proj/notes.md", 60_000)
        q = self.write("proj/other.md", 60_000)
        self.assertIsNotNone(self.edit(p, "s-one"))
        self.assertIsNone(self.edit(p, "s-one"))
        self.assertIsNotNone(self.edit(q, "s-one"))          # another file
        self.assertIsNotNone(self.edit(p, "s-two"))          # another session
        self.assertIsNotNone(self.edit(p))                   # no session id: no record
        self.assertTrue(os.path.isfile(os.path.join(self.home, ".claude", "state", "md-budget", "s-one.json")))
        m = self.write("proj/memory.md", 60_000)              # memory.md: every write, as before
        self.assertIsNotNone(self.edit(m, "s-one"))
        self.assertIsNotNone(self.edit(m, "s-one"))

    def test_old_session_records_go(self):
        state = os.path.join(self.home, ".claude", "state", "md-budget")
        os.makedirs(state)
        old = os.path.join(state, "s-old.json")
        with open(old, "w", encoding="utf-8") as f:
            json.dump(["x"], f)
        t = time.time() - 8 * 86400
        os.utime(old, (t, t))
        self.edit(self.write("proj/notes.md", 60_000), "s-new")
        self.assertFalse(os.path.exists(old))

    def test_claude_md(self):
        self.assertIsNone(self.edit(self.lines("proj/CLAUDE.md", 200)))
        self.assertIsNone(self.edit(self.write("proj/x/CLAUDE.md", 0, "x" * 90_000)))  # one long line: its length only
        p = self.lines("proj/CLAUDE.md", 201)
        msg = self.edit(p, "s-one")
        self.assertTrue(msg.startswith("CLAUDE.md length: %s has 201 lines, past the 200 lines Claude Code "
                                       "recommends for a CLAUDE.md." % p), msg)
        for words in ("rules that apply only to one kind of task", "the on-demand md whose ## Scope covers it",
                      "leaving one line in the CLAUDE.md saying when to open it", "wait for a yes"):
            self.assertIn(words, msg)
        self.assertNotIn("§", msg)
        self.assertIsNone(self.edit(p, "s-one"))
        g = self.lines(".claude/CLAUDE.md", 250)               # the user's global CLAUDE.md
        self.assertIn("%s has 250 lines" % g, self.edit(g, "s-one"))
        doc = self.set_doc()
        self.assertIn("The steps: %s § Splitting an md that does not fit one read." % doc, self.edit(g, "s-two"))

    def test_claude_md_follows_the_watch(self):
        state = os.path.join(self.home, ".claude", "state", "agent-panel")
        os.makedirs(state)
        with open(os.path.join(state, "limits.json"), "w", encoding="utf-8") as f:
            json.dump({"values": {"claude_md_lines": {"value": 150}}}, f)
        self.assertIsNone(self.edit(self.lines("proj/CLAUDE.md", 150)))
        self.assertIn("past the 150 lines", self.edit(self.lines("proj/CLAUDE.md", 151)))

    def test_rules_match_context_guard(self):
        hook = load("memory_budget", HOOK)
        guard = load("context_guard", os.path.join(ROOT, "context-guard.py"))
        self.assertEqual(hook.RULES, guard.RULES)


MAINTAINER_ENTRY = {"matcher": "Edit|Write|MultiEdit|Bash|PowerShell",
                    "hooks": [{"type": "command", "command": None, "timeout": 10}]}


class Registration(Base):
    def run_in_home(self, script, call):
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('m', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.%s()" % call)
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(ROOT, script)], env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    @property
    def settings_path(self):
        return os.path.join(self.home, ".claude", "settings.json")

    def settings(self):
        with open(self.settings_path, encoding="utf-8") as f:
            return json.load(f)

    def budget_hooks(self):
        return [(e.get("matcher"), h["command"]) for e in self.settings().get("hooks", {}).get("PostToolUse", [])
                for h in e["hooks"] if "memory-budget.py" in h["command"]]

    def expected(self):
        return ("Edit|Write|MultiEdit|Bash|PowerShell",
                'python "%s"' % os.path.join(self.home, ".claude", "hooks", "memory-budget.py"))

    def test_fresh_settings(self):
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.budget_hooks(), [self.expected()])
        self.run_in_home("install.py", "register_hook")  # a rerun adds nothing
        self.assertEqual(self.budget_hooks(), [self.expected()])

    def test_hand_made_entry_replaced_not_doubled(self):
        mine = {"matcher": "Write", "hooks": [{"type": "command", "command": "python my-own-check.py"}]}
        entry = json.loads(json.dumps(MAINTAINER_ENTRY))
        entry["hooks"][0]["command"] = 'python "%s"' % os.path.join(self.home, ".claude", "hooks", "memory-budget.py")
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PostToolUse": [entry, mine]}}, f)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.budget_hooks(), [self.expected()])
        self.assertIn(mine, self.settings()["hooks"]["PostToolUse"])

    def test_uninstall_removes_it(self):
        mine = {"matcher": "Write", "hooks": [{"type": "command", "command": "python my-own-check.py"}]}
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PostToolUse": [mine]}}, f)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(len(self.budget_hooks()), 1)
        self.run_in_home("uninstall.py", "clean_settings")
        self.assertEqual(self.budget_hooks(), [])
        self.assertEqual(self.settings()["hooks"]["PostToolUse"], [mine])
        self.assertNotIn("memory-budget.py", json.dumps(self.settings()))

    def test_manifest_and_uninstall_list(self):
        U = load("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
        self.assertIn(("memory-budget.py", ".claude/hooks/memory-budget.py", "early"), U.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            self.assertIn('"memory-budget.py"', f.read())


if __name__ == "__main__":
    unittest.main()
