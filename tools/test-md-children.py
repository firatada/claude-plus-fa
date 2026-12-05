# Unit tests for md-children.py, the PostToolUse hook that names a .md file's child files when Claude reads it:
#   - the list: children in the same folder and one folder down (memory/ beside memory.md), found by the Parent line
#     in its real format (relative links, a lineage `a › b` naming b), each with its relative path and teaser; files
#     naming another parent, files without a Parent line and the read file itself left out; children's bodies never
#     read (a child whose second line is huge changes nothing);
#   - once per file per session: a re-read says nothing, another session gets it, a child added, removed or renamed
#     adds the new list, context-guard.py's compaction and /clear modes make the next read add it again;
#   - a Parent line linking to a file that does not exist: one line naming it;
#   - the cap: 40 children listed and "and n more";
#   - silent: the switch off, another tool, a file that is not .md, a missing file, bad input, a folder out of bounds
#     (a drive root, the home folder, ~/.claude/projects); never blocks (exit 0);
#   - time: the scan of a folder of 50 .md files measured, under 100 ms; the whole hook process timed as well;
#   - install.py registers one PostToolUse entry on Read (never doubled), uninstall.py removes it, MANIFEST holds it.
# Hook input is shaped like Claude Code's real PostToolUse for Read (session_id, transcript_path, tool_input,
# tool_response.file). Run: python -I tools/test-md-children.py
# Every run uses a temp home (claude-plus-test- prefix) removed afterwards; the real ~/.claude is never touched.
import importlib.util, json, os, shutil, statistics, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
HOOK = os.path.join(ROOT, "md-children.py")
HEAD = ("This file has child files. Open only the ones that bear on your topic, and read each one whole; "
        "do not open them all.")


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
        self.proj = os.path.join(self.home, "apps", "proj")
        self.sid = "0b5c1d2e-1111-4222-8333-944455556666"

    def md(self, rel, first, body="Some text.\n"):
        p = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write((first + "\n" if first is not None else "") + body)
        return p

    def tree(self):
        self.parent = self.md("memory.md", "# Project memory", "## What it is\n- a thing\n")
        self.md("memory/settings.md", "Parent: [`memory.md`](../memory.md) — every setting and state file.")
        self.md("memory/reply.md", "Parent: [`memory.md`](../memory.md) — replying to Claude: the reply window; "
                "dictation: [`dictation.md`](./dictation.md).")
        self.md("memory/dictation.md", "Parent: [`memory.md`](../memory.md) › [`reply.md`](./reply.md) — dictation.")
        self.md("plan.md", "Parent: [`memory.md`](./memory.md) — the plan, beside it.")
        self.md("notes.md", "# Notes without a Parent line")
        self.md("other.md", "Parent: [`plan.md`](./plan.md) — a child of plan.md, not of memory.md.")

    def read_input(self, path, sid=None):
        return {"session_id": sid or self.sid,
                "transcript_path": os.path.join(self.home, ".claude", "projects", "C--proj", (sid or self.sid) + ".jsonl"),
                "cwd": self.proj, "permission_mode": "bypassPermissions", "hook_event_name": "PostToolUse",
                "tool_name": "Read", "tool_input": {"file_path": path},
                "tool_response": {"type": "text", "file": {"filePath": path, "content": "...", "numLines": 3,
                                                           "startLine": 1, "totalLines": 3}},
                "tool_use_id": "toolu_01ABC"}

    def hook(self, data):
        r = subprocess.run([sys.executable, "-I", HOOK], input=data if isinstance(data, str) else json.dumps(data),
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        if not r.stdout.strip():
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PostToolUse")
        return out["additionalContext"]

    def read(self, path, sid=None):
        return self.hook(self.read_input(path, sid))


class List(Base):
    def test_children_listed(self):
        self.tree()
        msg = self.read(self.parent)
        lines = msg.splitlines()
        self.assertEqual(lines[0], HEAD)
        self.assertEqual(lines[1:], [
            "- plan.md — the plan, beside it.",
            "- memory/reply.md — replying to Claude: the reply window; dictation: [`dictation.md`](./dictation.md).",
            "- memory/settings.md — every setting and state file.",
        ])

    def test_lineage_names_its_last_link(self):
        self.tree()
        msg = self.read(os.path.join(self.proj, "memory", "reply.md"))
        self.assertEqual(msg.splitlines()[1:], ["- dictation.md — dictation."])

    def test_bodies_never_read(self):
        self.tree()
        before = self.read(self.parent, sid="a")
        # a huge body after the Parent line changes nothing (only the first line is read)
        self.md("memory/settings.md", "Parent: [`memory.md`](../memory.md) — every setting and state file.",
                "x" * 3_000_000)
        self.assertEqual(self.read(self.parent, sid="b"), before)

    def test_url_encoded_link_and_long_teaser(self):
        p = self.md("my plan.md", "# plan")
        self.md("my plan/step.md", "Parent: [`my plan.md`](../my%20plan.md) — " + "word " * 60)
        msg = self.read(p)
        line = msg.splitlines()[1]
        self.assertTrue(line.startswith("- my plan/step.md — word word"))
        self.assertTrue(line.endswith("…"))
        self.assertLessEqual(len(line), len("- my plan/step.md — ") + 120)

    def test_no_children_silent(self):
        self.tree()
        self.assertIsNone(self.read(os.path.join(self.proj, "notes.md")))


class OncePerSession(Base):
    def test_reread_silent_then_changes(self):
        self.tree()
        self.assertIn(HEAD, self.read(self.parent))
        self.assertIsNone(self.read(self.parent), "a re-read in the same session says nothing")
        self.assertIn(HEAD, self.read(self.parent, sid="another-session"), "another session gets it")

        new = self.md("memory/limits.md", "Parent: [`memory.md`](../memory.md) — what it cannot do.")
        msg = self.read(self.parent)
        self.assertIn("- memory/limits.md — what it cannot do.", msg, "a child added: the new list")
        self.assertIsNone(self.read(self.parent))

        os.rename(new, os.path.join(self.proj, "memory", "known-limits.md"))
        msg = self.read(self.parent)
        self.assertIn("- memory/known-limits.md — what it cannot do.", msg, "a child renamed: the new list")
        self.assertNotIn("memory/limits.md", msg)

        os.remove(os.path.join(self.proj, "memory", "known-limits.md"))
        msg = self.read(self.parent)
        self.assertNotIn("known-limits", msg, "a child removed: the new list")
        self.assertIsNone(self.read(self.parent))

    def test_record_per_session_in_context_state(self):
        self.tree()
        self.read(self.parent)
        rec = os.path.join(self.home, ".claude", "state", "context", self.sid + ".children.json")
        with open(rec, encoding="utf-8") as f:
            seen = json.load(f)
        self.assertEqual(list(seen), [os.path.normcase(os.path.abspath(self.parent))])
        self.assertRegex(list(seen.values())[0], r"^[0-9a-f]{40}$")

    def guard(self, mode, sid):
        data = {"session_id": sid, "cwd": self.proj, "hook_event_name": "SessionStart",
                "source": "compact" if mode == "resumed" else "clear"}
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "context-guard.py"), mode],
                           input=json.dumps(data), env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_after_compaction_and_clear_said_again(self):
        self.tree()
        self.read(self.parent, sid="other")
        self.assertIn(HEAD, self.read(self.parent))
        for mode in ("resumed", "started"):
            self.assertIsNone(self.read(self.parent))
            self.guard(mode, self.sid)
            self.assertIn(HEAD, self.read(self.parent), "after %s the first read adds the list again" % mode)
        self.assertIsNone(self.read(self.parent, sid="other"), "another session's record is left alone")


class Dangling(Base):
    def test_parent_that_does_not_exist(self):
        self.tree()
        self.md("memory/orphan.md", "Parent: [`old-memory.md`](../old-memory.md) — moved away.")
        msg = self.read(self.parent)
        self.assertEqual(msg.splitlines()[-1], "memory/orphan.md names a parent that does not exist: ../old-memory.md")
        # reported whenever the folder is scanned, even from a file with no children
        msg = self.read(os.path.join(self.proj, "notes.md"))
        self.assertEqual(msg, "memory/orphan.md names a parent that does not exist: ../old-memory.md")


class Cap(Base):
    def test_forty_then_how_many_more(self):
        p = self.md("index.md", "# Index")
        for i in range(45):
            self.md("topics/t%02d.md" % i, "Parent: [`index.md`](../index.md) — topic %d." % i)
        lines = self.read(p).splitlines()
        self.assertEqual(lines[0], HEAD)
        self.assertEqual(len(lines), 1 + 40 + 1)
        self.assertEqual(lines[1], "- topics/t00.md — topic 0.")
        self.assertEqual(lines[40], "- topics/t39.md — topic 39.")
        self.assertEqual(lines[41], "- and 5 more, not listed")


class Silent(Base):
    def test_switch_off(self):
        self.tree()
        with open(os.path.join(self.home, ".claude", "claude-plus.local.json"), "w", encoding="utf-8") as f:
            json.dump({"child_files": False}, f)
        self.assertIsNone(self.read(self.parent))
        with open(os.path.join(self.home, ".claude", "claude-plus.local.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIsNotNone(self.read(self.parent), "an unreadable file leaves the default, on")

    def test_other_cases(self):
        self.tree()
        data = self.read_input(self.parent)
        self.assertIsNone(self.hook(dict(data, tool_name="Edit")))
        txt = os.path.join(self.proj, "memory.txt")
        open(txt, "w").close()
        self.assertIsNone(self.hook(self.read_input(txt)))
        self.assertIsNone(self.hook(self.read_input(os.path.join(self.proj, "missing.md"))))
        self.assertIsNone(self.hook("not json"))
        self.assertIsNone(self.hook("[]"))
        self.assertIsNone(self.hook({"tool_name": "Read"}))

    def test_relative_path_uses_cwd(self):
        self.tree()
        self.assertIn(HEAD, self.read("memory.md"))

    def test_out_of_bounds(self):
        m = load("md_children", HOOK)
        m.HOME = self.home
        drive = os.path.splitdrive(self.home)[0] + "\\"
        self.assertTrue(m.out_of_bounds(drive))
        self.assertTrue(m.out_of_bounds(self.home))
        self.assertTrue(m.out_of_bounds(os.path.join(self.home, ".claude", "projects", "C--proj", "memory")))
        self.assertTrue(m.out_of_bounds(os.path.join(self.home, ".claude", "state")))
        self.assertTrue(m.out_of_bounds(os.path.join(self.home, "AppData", "Local", "x")))
        self.assertFalse(m.out_of_bounds(self.proj))
        self.assertFalse(m.out_of_bounds(os.path.join(self.home, "mindmap")))
        self.assertFalse(m.out_of_bounds(os.path.join(self.home, ".claude", "skills", "x")))
        # a file in the home folder itself: no scan, no output
        p = os.path.join(self.home, "readme.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# home\n")
        with open(os.path.join(self.home, "child.md"), "w", encoding="utf-8") as f:
            f.write("Parent: [`readme.md`](./readme.md) — would be a child.\n")
        self.assertIsNone(self.read(p))


class Timing(Base):
    def test_fifty_files_under_100_ms(self):
        p = self.md("index.md", "# Index")
        for i in range(30):
            self.md("t%02d.md" % i, "Parent: [`index.md`](./index.md) — topic %d." % i, "body\n" * 2000)
        for i in range(19):
            self.md("sub/s%02d.md" % i, "Parent: [`index.md`](../index.md) — sub %d." % i, "body\n" * 2000)
        for d in range(5):  # other subfolders with files that are not .md
            for i in range(10):
                self.md("other%d/f%d.txt" % (d, i), "x")
        m = load("md_children_t", HOOK)
        m.report(p)  # warm the file cache, as a session's own reads have
        runs = []
        for _ in range(20):
            t = time.perf_counter()
            text = m.report(p)
            runs.append((time.perf_counter() - t) * 1000)
        self.assertEqual(len(text.splitlines()), 1 + 40 + 1)
        scan = statistics.median(runs)
        t = time.perf_counter()
        self.read(p)
        whole = (time.perf_counter() - t) * 1000
        print("\n  scan of 50 .md files: median %.1f ms, slowest %.1f ms; the whole hook process: %.0f ms"
              % (scan, max(runs), whole))
        self.assertLess(scan, 100)


class Registration(Base):
    def run_in_home(self, script, call):
        code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('m', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.%s()" % call)
        r = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(ROOT, script)], env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def settings(self):
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            return json.load(f)

    def ours(self):
        return [(e.get("matcher"), h["command"], h.get("timeout"))
                for e in self.settings().get("hooks", {}).get("PostToolUse", [])
                for h in e["hooks"] if "md-children.py" in h["command"]]

    def test_install_rerun_uninstall(self):
        mine = {"matcher": "Read", "hooks": [{"type": "command", "command": "python my-own-read-check.py"}]}
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"hooks": {"PostToolUse": [mine]}}, f)
        expected = [("Read", 'python "%s"' % os.path.join(self.home, ".claude", "hooks", "md-children.py"), 10)]
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), expected)
        self.run_in_home("install.py", "register_hook")
        self.assertEqual(self.ours(), expected, "a rerun adds nothing")
        self.run_in_home("uninstall.py", "clean_settings")
        self.assertEqual(self.ours(), [])
        self.assertEqual(self.settings()["hooks"]["PostToolUse"], [mine])

    def test_manifest_and_uninstall_list(self):
        U = load("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
        self.assertIn(("md-children.py", ".claude/hooks/md-children.py", "early"), U.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            self.assertIn('"md-children.py"', f.read())


if __name__ == "__main__":
    unittest.main()
