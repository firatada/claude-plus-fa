# Unit tests for the person's own limits doc ("limits_doc", agent-panel-limits.py doc_*) and the budget warning's pointer:
#   - the comparison: a changed number against its row ("md-limits.md says 25,000; Claude Code now uses 30,000"), a row
#     found by its Limit name or, named otherwise, by its unit, source and old value; Update offered only where a row
#     differs; a row missing, a row named twice, a table missing, a file missing: said, no Update or nothing written;
#   - Write: only the Value cells that change and the Last checked line are rewritten (date and Claude Code version), every
#     other byte as it was, CRLF and LF files both, thousands commas kept as the cell had them; a doc already holding
#     the numbers writes nothing;
#   - Last checked only (a check that found nothing new): only that line, nothing when the date is the same or the line
#     is missing;
#   - git: in a temp repo, Write and the Last checked update commit only that file (another staged file stays staged);
#     a doc with changes of the person's own is written but not committed, and says so; outside a repo, no commit;
#   - memory-budget.py: with limits_doc set, the memory.md warning points at "<doc> § memory.md over budget"
#     instead of the clean-up order; the panel's limits_doc() reads the same key;
#   - the person's own table: on a temp copy of the doc "limits_doc" names, every watched number's row is found by its
#     name, and a change of each in turn offers Update and writes that row (skipped without "limits_doc").
# Run: python -I tools/test-limits-doc.py
# Every doc under test is a temp copy (claude-plus-test- prefix); the person's own doc is only copied, never written.
import ast, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lim = load("limits_doc_under_test", os.path.join(ROOT, "agent-panel-limits.py"))

DOC = """Parent: [`mindmap.md`](./mindmap.md) — Claude Code's size limits, as last checked.

# Claude Code's size limits

Some words about them | with a bar.

## Current limits

| Limit | Value | Unit | Source |
|---|---|---|---|
| Read, one call | 25,000 | tokens | [tools-reference](https://code.claude.com/docs/en/tools-reference) |
| Read, largest whole file | 256 | KB | https://code.claude.com/docs/en/tools-reference |
| Read's default token limit (env var) | 25,000 | tokens | https://code.claude.com/docs/en/env-vars |
| Read in Claude Code, one call | 25000 | tokens | Claude Code 2.1.337 (claude.exe) |
| Lines one Read returns | 2,000 | lines | Claude Code 2.1.337 |

Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs.

## Splitting an md that does not fit one read
1. Clear out the history first.
"""


def notice(**changes):
    return {"notice": {"changes": {k: {"old": o, "new": n, "why": None, "at": 1} for k, (o, n) in changes.items()}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-limits-doc-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "md-limits.md")

    def doc(self, text=DOC, crlf=False, folder=None):
        p = os.path.join(folder, "md-limits.md") if folder else self.path
        with open(p, "wb") as f:
            f.write((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
        return p

    def raw(self, p=None):
        with open(p or self.path, "rb") as f:
            return f.read()

    def changed_lines(self, before, after):
        a, b = before.split(b"\n"), after.split(b"\n")
        self.assertEqual(len(a), len(b))
        return [(x, y) for x, y in zip(a, b) if x != y]


class Compare(Base):
    def view(self, st):
        return lim.doc_view(lim.notice_view(st), st, self.path)

    def test_differs_said_on_the_row(self):
        self.doc()
        st = notice(cc_read_tokens=(25000, 30000), read_tokens=(25000, 30000))
        v = self.view(st)
        rows = {r["key"]: r for r in v["rows"]}
        self.assertEqual(rows["cc_read_tokens"]["doc"], "md-limits.md says 25,000; Claude Code now uses 30,000")
        self.assertEqual(rows["read_tokens"]["doc"], "md-limits.md says 25,000; its page now says 30,000")
        self.assertEqual(v["doc"], {"name": "md-limits.md", "why": None, "update": True})

    def test_row_named_otherwise_found_by_unit_source_and_value(self):
        self.doc()
        v = self.view(notice(read_tokens_env=(25000, 32000), cc_read_lines=(2000, 2500)))
        rows = {r["key"]: r for r in v["rows"]}
        self.assertIn("says 25,000", rows["read_tokens_env"]["doc"])
        self.assertIn("says 2,000; Claude Code now uses 2,500", rows["cc_read_lines"]["doc"])

    def test_doc_already_holds_the_new_number(self):
        self.doc(DOC.replace("| 256 |", "| 512 |"))
        v = self.view(notice(read_file_kb=(256, 512)))
        self.assertNotIn("doc", v["rows"][0])
        self.assertFalse(v["doc"]["update"])
        self.assertEqual(lim.doc_plan(self.path, notice(read_file_kb=(256, 512))["notice"]["changes"])["why"],
                         "md-limits.md already holds these numbers.")

    def test_row_missing(self):
        self.doc()
        before = self.raw()
        ch = notice(memory_kb=(25, 30), cc_read_tokens=(25000, 30000))
        rows = {r["key"]: r for r in self.view(ch)["rows"]}
        self.assertEqual(rows["memory_kb"]["doc"], "md-limits.md: no row for MEMORY.md, size loaded")
        plan = lim.doc_plan(self.path, ch["notice"]["changes"])
        self.assertEqual(plan["why"], "md-limits.md: no row for MEMORY.md, size loaded. Nothing was changed.")
        got = lim.doc_write(self.path, ch["notice"]["changes"], "2026-12-05")
        self.assertFalse(got["ok"])
        self.assertEqual(self.raw(), before, "nothing written")

    def test_row_named_twice(self):
        self.doc(DOC.replace("| Read, largest whole file | 256 |", "| Read, one call | 256 |"))
        before = self.raw()
        ch = notice(read_tokens=(25000, 30000))["notice"]["changes"]
        self.assertEqual(lim.doc_plan(self.path, ch)["why"],
                         "md-limits.md: two rows are named Read, one call. Nothing was changed.")
        self.assertFalse(lim.doc_write(self.path, ch, "2026-12-05")["ok"])
        self.assertEqual(self.raw(), before)

    def test_table_missing(self):
        for text, why in ((DOC.replace("## Current limits", "## Limits now"), 'it has no heading "## Current limits"'),
                          (DOC.replace("| Limit | Value | Unit | Source |", "| Name | Value | Unit | Source |"),
                           "no table with the columns Limit | Value | Unit | Source"),
                          (DOC.replace("|---|---|---|---|\n", ""), "has no separator row")):
            self.doc(text)
            before = self.raw()
            st = notice(cc_read_tokens=(25000, 30000))
            v = self.view(st)
            self.assertIn(why, v["doc"]["why"])
            self.assertTrue(v["doc"]["why"].startswith("md-limits.md: "))
            self.assertFalse(v["doc"]["update"])
            self.assertNotIn("doc", v["rows"][0])
            got = lim.doc_write(self.path, st["notice"]["changes"], "2026-12-05")
            self.assertFalse(got["ok"])
            self.assertTrue(got["t"].endswith("Nothing was changed."), got["t"])
            self.assertEqual(self.raw(), before)

    def test_file_missing_and_no_path(self):
        v = self.view(notice(cc_read_tokens=(25000, 30000)))
        self.assertEqual(v["doc"]["why"], "md-limits.md was not found at %s" % self.path)
        st = notice(cc_read_tokens=(25000, 30000))
        self.assertNotIn("doc", lim.doc_view(lim.notice_view(st), st, None), "no path: no comparison, no Update")


class Write(Base):
    def check_write(self, crlf):
        self.doc(crlf=crlf)
        before = self.raw()
        ch = notice(cc_read_tokens=(25000, 30000), read_tokens=(25000, 30000), read_file_kb=(256, 512))
        plan = lim.doc_plan(self.path, ch["notice"]["changes"])
        self.assertIsNone(plan["why"])
        self.assertEqual([(r["label"], r["old"], r["new"]) for r in plan["rows"]],
                         [("Read, one call", 25000, 30000), ("Read, largest whole file", 256, 512),
                          ("Read in Claude Code, one call", 25000, 30000)])
        self.assertTrue(plan["checked"])
        got = lim.doc_write(self.path, ch["notice"]["changes"], "2026-12-05", "2.1.400")
        self.assertTrue(got["ok"])
        self.assertEqual(got["t"], "Written to md-limits.md: Read, one call 25,000 → 30,000; Read, largest whole file "
                                   "256 → 512; Read in Claude Code, one call 25,000 → 30,000.")
        after = self.raw()
        end = b"\r" if crlf else b""
        self.assertEqual(self.changed_lines(before, after), [
            (b"| Read, one call | 25,000 | tokens | [tools-reference](https://code.claude.com/docs/en/tools-reference) |" + end,
             b"| Read, one call | 30,000 | tokens | [tools-reference](https://code.claude.com/docs/en/tools-reference) |" + end),
            (b"| Read, largest whole file | 256 | KB | https://code.claude.com/docs/en/tools-reference |" + end,
             b"| Read, largest whole file | 512 | KB | https://code.claude.com/docs/en/tools-reference |" + end),
            (b"| Read in Claude Code, one call | 25000 | tokens | Claude Code 2.1.337 (claude.exe) |" + end,
             b"| Read in Claude Code, one call | 30000 | tokens | Claude Code 2.1.337 (claude.exe) |" + end),
            (b"Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs." + end,
             b"Last checked: 2026-12-05, against Claude Code 2.1.400 and the docs." + end),
        ])
        self.assertEqual(after.count(b"\r\n"), before.count(b"\r\n"), "line ends kept")
        self.assertIsNone(lim.doc_plan(self.path, ch["notice"]["changes"])["rows"] or None)

    def test_lf(self):
        self.check_write(False)

    def test_crlf(self):
        self.check_write(True)

    def test_no_last_checked_line(self):
        self.doc(DOC.replace("Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs.\n", ""))
        got = lim.doc_write(self.path, notice(cc_read_tokens=(25000, 30000))["notice"]["changes"], "2026-12-05")
        self.assertTrue(got["ok"])
        self.assertIn("(no Last checked line to update)", got["t"])


class LastCheckedOnly(Base):
    def test_only_that_line(self):
        self.doc(crlf=True)
        before = self.raw()
        self.assertEqual(lim.doc_touch(self.path, "2026-12-08", "2.1.337"), "Last checked written in md-limits.md")
        self.assertEqual(self.changed_lines(before, self.raw()), [
            (b"Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs.\r",
             b"Last checked: 2026-12-08, against Claude Code 2.1.337 and the docs.\r")])
        self.assertIsNone(lim.doc_touch(self.path, "2026-12-08", "2.1.337"), "the same date: nothing")

    def test_without_a_date_or_line(self):
        self.doc(DOC.replace("Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs.", "Last checked:"))
        lim.doc_touch(self.path, "2026-12-08")
        self.assertIn(b"\nLast checked: 2026-12-08\n", self.raw())
        self.doc(DOC.replace("Last checked: 2026-12-01, against Claude Code 2.1.337 and the docs.\n", ""))
        before = self.raw()
        self.assertIsNone(lim.doc_touch(self.path, "2026-12-08"))
        self.assertEqual(self.raw(), before)
        os.remove(self.path)
        self.assertIsNone(lim.doc_touch(self.path, "2026-12-08"))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class Git(Base):
    def git(self, *a):
        r = subprocess.run(["git", "-C", self.repo] + list(a), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "docs")
        os.makedirs(self.repo)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgsign", "false")
        self.path = self.doc(folder=self.repo)
        with open(os.path.join(self.repo, "other.md"), "w") as f:
            f.write("one\n")
        self.git("add", "md-limits.md", "other.md")
        self.git("commit", "-q", "-m", "start")

    def test_write_commits_only_that_file(self):
        with open(os.path.join(self.repo, "other.md"), "w") as f:
            f.write("two\n")
        self.git("add", "other.md")  # staged by the person: left staged
        got = lim.doc_write(self.path, notice(cc_read_tokens=(25000, 30000))["notice"]["changes"], "2026-12-05")
        head = self.git("rev-parse", "--short", "HEAD").strip()
        self.assertTrue(got["t"].endswith(" Committed %s." % head), got["t"])
        self.assertEqual(self.git("show", "--name-only", "--format=%s", "HEAD").split(),
                         "md-limits.md: Read in Claude Code, one call 25,000 -> 30,000 md-limits.md".split())
        self.assertEqual(self.git("diff", "--cached", "--name-only").split(), ["other.md"])
        self.assertEqual(self.git("status", "--porcelain", "md-limits.md"), "")

    def test_own_changes_written_not_committed(self):
        with open(self.path, "ab") as f:
            f.write(b"A line of the person's own.\n")
        got = lim.doc_write(self.path, notice(cc_read_tokens=(25000, 30000))["notice"]["changes"], "2026-12-05")
        self.assertTrue(got["ok"])
        self.assertTrue(got["t"].endswith(" Not committed: md-limits.md had changes of your own not yet committed."))
        self.assertEqual(self.git("log", "--format=%s").split("\n")[0], "start")
        self.assertIn(b"30000", self.raw())

    def test_last_checked_committed_alone(self):
        done = lim.doc_touch(self.path, "2026-12-08")
        head = self.git("rev-parse", "--short", "HEAD").strip()
        self.assertEqual(done, "Last checked written in md-limits.md; committed %s" % head)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "md-limits.md: last checked 2026-12-08\n")

    def test_outside_a_repo_no_commit(self):
        self.path = self.doc(folder=self.tmp)  # beside the repo, not in it
        got = lim.doc_write(self.path, notice(cc_read_tokens=(25000, 30000))["notice"]["changes"], "2026-12-05")
        self.assertNotIn("ommitted", got["t"])


class WatchTouches(Base):
    """The panel's watch_limits(): after a check with nothing new and nothing failed, the doc's Last checked line
    alone; after one that found a change, or failed, the doc is left alone."""
    def watch(self, found_notice, failed):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "watch_limits")
        logged, saved = [], []

        class Wake:
            def clear(self): pass
            def wait(self, s): raise StopIteration

        class Mod:
            def load(self): return {}
            def cc_file(self): return None
            def cc_sig(self, p): return None
            def due(self, st, sig, now): return "weekly"
            def check(self, st, now, cc_path, log):
                return dict({"checked": now, "failed": failed, "cc": {"version": "2.1.337"}},
                            **({"notice": {"changes": {"read_tokens": {"at": now}}}} if found_notice else {}))
            def save(self, st): saved.append(st)
            doc_touch = staticmethod(lim.doc_touch)
        import threading, time as _time
        ns = {"limits_wake": Wake(), "limits_on": lambda: True, "limits_log": lambda *a: logged.append(" ".join(a)),
              "limits_doc": lambda: self.path, "time": _time, "LIMITS_LOOK": 300,
              "LoopGuard": lambda *a, **k: __import__("contextlib").nullcontext()}  # Wake's StopIteration ends the loop
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        me = type("P", (), {"lim_mod": Mod(), "lim_lock": threading.Lock(), "push": lambda self: None})()
        with self.assertRaises(StopIteration):
            ns["watch_limits"](me)
        return logged

    def test_nothing_new_touches_last_checked(self):
        self.doc()
        before = self.raw()
        logged = self.watch(False, [])
        self.assertIn("Last checked written in md-limits.md", logged)
        changed = self.changed_lines(before, self.raw())
        self.assertEqual(len(changed), 1)
        self.assertTrue(changed[0][1].startswith(b"Last checked: 20"))

    def test_a_change_or_a_failure_leaves_it(self):
        self.doc()
        before = self.raw()
        self.watch(True, [])
        self.watch(False, ["tools"])
        self.assertEqual(self.raw(), before)


class BudgetPointer(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home)
        self.mem = os.path.join(self.home, "proj", "memory.md")
        os.makedirs(os.path.dirname(self.mem))
        with open(self.mem, "w", encoding="utf-8") as f:
            f.write("x" * 60_000)

    def warn(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "memory-budget.py")], env=self.env,
                           input=json.dumps({"tool_name": "Write", "tool_input": {"file_path": self.mem}}),
                           capture_output=True, text=True, encoding="utf-8")
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_points_at_the_doc_when_set(self):
        self.assertIn("delete lines a newer line replaces", self.warn())
        doc = os.path.join(self.home, "mindmap", "md-limits.md")
        with open(os.path.join(self.home, ".claude", "claude-plus.local.json"), "w", encoding="utf-8") as f:
            json.dump({"limits_doc": doc}, f)
        msg = self.warn()
        self.assertIn("Before going on, bring it under: see %s § memory.md over budget." % doc, msg)
        self.assertNotIn("delete lines a newer line replaces", msg)
        self.assertIn("How memory.md works", msg, "the rules still close it")

    def test_panel_reads_the_same_key(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("local", "limits_doc")]
        local = os.path.join(self.home, "local.json")
        # local() keeps what it read (_local_read); LOCAL_CHECK 0: this test rewrites the file and reads it back at once
        ns = {"os": os, "json": json, "LOCAL": local, "time": __import__("time"), "copy": __import__("copy"),
              "_local_read": [None, None, 0.0], "LOCAL_CHECK": 0}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        self.assertIsNone(ns["limits_doc"]())
        with open(local, "w", encoding="utf-8") as f:
            json.dump({"limits_doc": "  ~/mindmap/md-limits.md "}, f)
        self.assertEqual(ns["limits_doc"](), os.path.expanduser("~/mindmap/md-limits.md"))
        with open(local, "w", encoding="utf-8") as f:
            json.dump({"limits_doc": ""}, f)
        self.assertIsNone(ns["limits_doc"]())


def own_doc():
    """The doc "limits_doc" names in the person's claude-plus.local.json, when it is there; else None."""
    try:
        with open(os.path.expanduser("~/.claude/claude-plus.local.json"), encoding="utf-8") as f:
            v = json.load(f).get("limits_doc")
    except (OSError, ValueError, AttributeError):
        return None
    p = os.path.expanduser(v.strip()) if isinstance(v, str) and v.strip() else None
    return p if p and os.path.isfile(p) else None


@unittest.skipUnless(own_doc(), 'no "limits_doc" set on this PC')
class OwnTable(Base):
    def test_every_watched_number_has_its_row_by_name(self):
        with open(own_doc(), "rb") as f:
            original = f.read()
        table = lim.doc_table(original.decode("utf-8"))
        self.assertNotIn("why", table, table.get("why"))
        keys = list(lim.SPECS) + list(lim.CC_SPECS)
        self.assertEqual(len(keys), 10)
        found = {k: lim.doc_row(table, k, None) for k in keys}  # no old value: only the name can find a row
        self.assertEqual([why for row, why in found.values() if not row], [])
        for key, (row, _) in found.items():
            with self.subTest(key):
                self.doc(original.decode("utf-8"))
                old = lim.cell_number(row["value"])
                st = notice(**{key: (old, old + 1)})
                self.assertTrue(lim.doc_view(lim.notice_view(st), st, self.path)["doc"]["update"])
                got = lim.doc_write(self.path, st["notice"]["changes"], "2099-01-01")
                self.assertTrue(got["ok"], got["t"])
                self.assertEqual([(r["label"], r["old"], r["new"]) for r in got["rows"]],
                                 [(row["limit"], old, old + 1)])
                changed = self.changed_lines(original, self.raw())
                self.assertEqual(len(changed), 2, "that row and the Last checked line")
                self.assertTrue(changed[1][1].startswith(b"Last checked: 2099-01-01"))


if __name__ == "__main__":
    unittest.main()
