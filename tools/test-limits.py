# Unit tests for the watch on Claude Code's own size limits (agent-panel-limits.py) and the hooks that follow it:
#   - the pages: the saved copies in tools/limits-pages/ (excerpts of the three pages; tools-reference and the env-vars
#     row as reworded by 2026-12-17) give every number as measured; a changed number, a missing one and two different
#     ones by the same phrase, each said as such; a page that cannot be fetched changes nothing and brings the next check
#     a day later; the 2026-12-05 phrases (OLD_SPECS) find nothing on them, so SPECS going back to them fails;
#   - the installed Claude Code: a made-up file holding the Read tool's minified constants (other names than the real
#     one's) gives its tokens, lines and size; a name defined twice with two values, or a pattern gone, is not found;
#     its version from the versions/ file of the same size, or the npm package.json;
#   - due(): the first check, a week, a day after a failure, and at once when Claude Code's file changed (the version
#     change trigger);
#   - the notice: a change (old and new, the source page), a missing number, a change back that leaves no notice, the
#     budget line, Dismiss keeping the values; a docs phrase gone while Claude Code still gives that limit (SAME_LIMIT)
#     stays out of the notice, a changed number does not; a number missing twice keeps its last value; a state left
#     by the old phrases (stale "not found" entries, Claude Code's values stored as null) is checked again at once
#     after the update and cleared;
#   - the budget: budget_of() and memory-budget.py budget() agree; the hook warns past the budget the stored values give
#     (a changed token limit moves it, a missing number keeps the last one, Claude Code's own environment override
#     wins), and past the stored line limit; context-guard.py's rules carry the same budget;
#   - install's MANIFEST and uninstall name agent-panel-limits.py.
# Run: python -I tools/test-limits.py
# Every run uses a temp home (claude-plus-test- prefix) removed afterwards; nothing is fetched, the real Claude Code is
# never read and the real ~/.claude is never touched.
import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
PAGES_DIR = os.path.join(HERE, "limits-pages")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lim = load("limits_under_test", os.path.join(ROOT, "agent-panel-limits.py"))
hook = load("memory_budget_under_test", os.path.join(ROOT, "memory-budget.py"))


def saved(page):
    with open(os.path.join(PAGES_DIR, page + ".md"), encoding="utf-8") as f:
        return f.read()


PAGE_FILE = {"tools": "tools-reference", "env": "env-vars", "memory": "memory"}


def fetcher(edit=None, fail=()):
    """The saved pages as fetch() would return them; edit(page, text) changes one; a page in `fail` raises."""
    def get(url):
        page = next(p for p, u in lim.PAGES.items() if u == url)
        if page in fail:
            raise urllib.error.URLError("no connection")
        text = saved(PAGE_FILE[page])
        return edit(page, text) if edit else text
    return get


def fake_cc(path, tokens=25000, lines=2000, size=262144, names=("qZt", "Hk$", "w2I"), twice=False, gone=False):
    """A made-up Claude Code file: the Read tool's limits object and description as the real bundle has them."""
    a, b, c = names
    body = ("var x=1,%s=%d,y=2;function f(){};%s=%d;var %s=%d;" % (a, size, b, tokens, c, lines)
            + ("" if gone else "e.defaultFileReadingLimits??={maxSizeBytes:%s,maxTokens:o()??%s},e.x" % (a, b))
            + ";`Reads up to ${%s} lines by default.`" % c
            + (";z(%s=30000)" % b if twice else ""))
    with open(path, "wb") as f:
        f.write(b"\x00MZ" * 1000 + body.encode() + b"\x00" * 100)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.cc = fake_cc(os.path.join(self.home, "claude.exe"))

    def run_check(self, st=None, now=1000.0, **kw):
        kw.setdefault("fetcher", fetcher())
        kw.setdefault("cc_path", self.cc)
        return lim.check(st or {}, now, **kw)


class Pages(Base):
    def test_saved_pages_give_every_number(self):
        found, failed = lim.read_pages(fetcher())
        self.assertEqual(failed, [])
        for key in lim.SPECS:
            self.assertEqual(found[key], (lim.KNOWN[key], None), key)

    def test_changed_number(self):
        found, _ = lim.read_pages(fetcher(lambda p, t: t.replace("at least 25,000 tokens", "at least 40,000 tokens")
                                          .replace("Whole file over 256 KB", "Whole file over 512 KB")))
        self.assertEqual(found["read_tokens"], (40000, None))
        self.assertEqual(found["read_tokens_env"], (40000, None))
        self.assertEqual(found["read_file_kb"], (512, None))

    def test_missing_number(self):
        found, _ = lim.read_pages(fetcher(lambda p, t: t.replace("Whole file over 256 KB,", "Whole file too large,")))
        # the notebook line's "more than 256 KB" and the row "Whole file over the token limit" are not taken
        self.assertEqual(found["read_file_kb"], (None, "not found on its page"))
        found, _ = lim.read_pages(fetcher(lambda p, t: t.replace("which is at least 25,000 tokens", "which depends")))
        self.assertEqual(found["read_tokens"], (None, "not found on its page"))

    def test_old_wording_still_read(self):
        found, _ = lim.read_pages(fetcher(lambda p, t: t.replace("which is at least 25,000", "which is 25,000")))
        self.assertEqual(found["read_tokens_env"], (25000, None))

    def test_guard_the_old_specs_fail_on_todays_pages(self):
        """The saved pages are the 2026-12-17 wording: the 2026-12-05 phrases find none of the three numbers there, so
        SPECS put back to them fails test_saved_pages_give_every_number; and no SPECS entry is an old one."""
        old_specs = {"read_tokens": ("tools", r"one call returns at most", r"at most ([\d,]+) tokens"),
                     "read_file_kb": ("tools", r"refuses a whole file over", r"over ([\d,]+) ?KB"),
                     "read_tokens_env": ("env", r"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS", r"which is ([\d,]+) tokens")}
        for key, (page, phrase, value) in old_specs.items():
            text = lim.plain(saved(PAGE_FILE[page]))
            self.assertEqual(lim.find(text, phrase, value), (None, "not found on its page"), key)
            self.assertNotEqual(lim.SPECS[key][2:], (page, phrase, value), key)

    def test_two_numbers_by_one_phrase(self):
        found, _ = lim.read_pages(fetcher(lambda p, t: t.replace("first 200 lines or 25KB of `MEMORY.md`, whichever",
                                                                 "first 300 lines or 25KB of `MEMORY.md`, whichever")))
        self.assertEqual(found["memory_lines"], (None, "two different numbers by its phrase"))
        self.assertEqual(found["memory_kb"], (25, None))

    def test_html_fallback(self):
        class Resp:
            def __init__(self, body, kind):
                self.body, self.headers = body.encode(), {"Content-Type": kind}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                return self.body
        asked = []

        def opener(req, timeout):
            asked.append(req.full_url)
            if req.full_url.endswith(".md"):
                raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
            return Resp("<tr><td><code>CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS</code></td><td>Override the default "
                        "token limit, which is at least <b>25,000</b> tokens</td></tr><script>x=1</script>", "text/html")
        text = lim.plain(lim.fetch(lim.PAGES["env"], opener))
        self.assertEqual(lim.find(text, lim.SPECS["read_tokens"][3], lim.SPECS["read_tokens"][4]), (25000, None))
        self.assertEqual(asked, [lim.PAGES["env"] + ".md", lim.PAGES["env"]])
        self.assertEqual(asked and asked[0].startswith("https://code.claude.com/docs/en/"), True)


class InstalledClaudeCode(Base):
    def test_reads_the_constants(self):
        self.assertEqual(lim.read_cc(self.cc), {"cc_read_tokens": (25000, None), "cc_read_lines": (2000, None),
                                                "cc_read_kb": (256, None)})
        other = fake_cc(os.path.join(self.home, "b.exe"), 32000, 3000, 524288, names=("mYt", "bks", "Dxt"))
        self.assertEqual(lim.read_cc(other)["cc_read_tokens"], (32000, None))
        self.assertEqual(lim.read_cc(other)["cc_read_lines"], (3000, None))
        self.assertEqual(lim.read_cc(other)["cc_read_kb"], (512, None))

    def test_not_found(self):
        gone = lim.read_cc(fake_cc(os.path.join(self.home, "c.exe"), gone=True))
        self.assertEqual(gone["cc_read_tokens"], (None, "not found in Claude Code's code"))
        self.assertEqual(gone["cc_read_lines"], (2000, None))
        twice = lim.read_cc(fake_cc(os.path.join(self.home, "d.exe"), twice=True))
        self.assertIsNone(twice["cc_read_tokens"][0])  # the name set to two numbers: no guess

    def test_version_without_running_it(self):
        home = os.path.join(self.home, "h")
        vdir = os.path.join(home, ".local", "share", "claude", "versions")
        os.makedirs(vdir)
        for v, n in (("2.1.336", 10), ("2.1.337", 12), ("2.1.338", 11)):
            with open(os.path.join(vdir, v), "wb") as f:
                f.write(b"x" * n)
        exe = os.path.join(home, "claude.exe")
        with open(exe, "wb") as f:
            f.write(b"x" * 12)
        old, lim.HOME = lim.HOME, home
        try:
            self.assertEqual(lim.cc_version(exe), "2.1.337")
        finally:
            lim.HOME = old
        pkg = os.path.join(self.home, "npm", "node_modules", "@anthropic-ai", "claude-code")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "package.json"), "w") as f:
            json.dump({"version": "2.2.0"}, f)
        open(os.path.join(pkg, "cli.js"), "w").close()
        self.assertEqual(lim.cc_version(os.path.join(pkg, "cli.js")), "2.2.0")
        shim = os.path.join(self.home, "npm", "claude.cmd")
        open(shim, "w").close()
        old, lim.HOME = lim.HOME, os.path.join(self.home, "nobody")
        try:
            self.assertEqual(lim.cc_file(lambda n: shim), os.path.join(pkg, "cli.js"))
            self.assertIsNone(lim.cc_file(lambda n: None))
        finally:
            lim.HOME = old


class Due(Base):
    def test_when(self):
        sig = lim.cc_sig(self.cc)
        self.assertEqual(lim.due({}, sig, 0), "first")
        st = self.run_check(now=1000.0)
        self.assertIsNone(lim.due(st, sig, 1000.0 + lim.WEEK - 1))
        self.assertEqual(lim.due(st, sig, 1000.0 + lim.WEEK), "weekly")
        # the version change trigger: Claude Code's file replaced by an update
        fake_cc(self.cc, tokens=25000, names=("aa", "bb", "cc1"))
        os.utime(self.cc, (5000, 5000))
        self.assertEqual(lim.due(st, lim.cc_sig(self.cc), 1001.0), "claude code changed")
        # checked with other phrases (or before SPECS were signed): due at once
        self.assertEqual(lim.due(dict(st, specs="old"), sig, 1001.0), "phrases changed")
        self.assertEqual(lim.due({k: v for k, v in st.items() if k != "specs"}, sig, 1001.0), "phrases changed")
        sig = lim.cc_sig(self.cc)
        failed = self.run_check(now=1000.0, fetcher=fetcher(fail=("env",)))
        self.assertEqual(failed["failed"], ["env"])
        self.assertIsNone(lim.due(failed, sig, 1000.0 + lim.RETRY - 1))
        self.assertEqual(lim.due(failed, sig, 1000.0 + lim.RETRY), "retry")


class Notice(Base):
    def test_first_check_as_measured_says_nothing(self):
        st = self.run_check()
        self.assertNotIn("notice", st)
        self.assertIsNone(lim.notice_view(st))
        self.assertEqual(st["failed"], [])
        self.assertEqual({k: v["value"] for k, v in st["values"].items()}, lim.KNOWN)

    def test_a_change(self):
        st = self.run_check()
        st = self.run_check(st, 2000.0, fetcher=fetcher(lambda p, t: t.replace("at least 25,000 tokens", "at least 30,000 tokens")),
                            cc_path=fake_cc(os.path.join(self.home, "new.exe"), tokens=30000))
        view = lim.notice_view(st, version="2.1.400")
        rows = {r["key"]: r for r in view["rows"]}
        self.assertEqual(set(rows), {"read_tokens", "read_tokens_env", "cc_read_tokens"})
        r = rows["read_tokens"]
        self.assertEqual((r["label"], r["old"], r["new"], r["unit"], r["url"]),
                         ("Read, one call", 25000, 30000, "tokens", "https://code.claude.com/docs/en/env-vars"))
        self.assertEqual(rows["cc_read_tokens"]["label"], "Read in Claude Code 2.1.400, one call")
        self.assertIsNone(rows["cc_read_tokens"]["url"])
        self.assertEqual(view["budget"], {"old": 50000, "new": 60000, "old_lines": 2000, "new_lines": 2000})
        self.assertEqual([r["key"] for r in view["rows"]], ["read_tokens", "read_tokens_env", "cc_read_tokens"])
        # dismissed: no line, the values stay
        gone = lim.dismiss(st)
        self.assertIsNone(lim.notice_view(gone))
        self.assertEqual(gone["values"]["read_tokens"]["value"], 30000)
        # the same numbers next week: nothing new
        again = self.run_check(gone, 3000.0, fetcher=fetcher(lambda p, t: t.replace("at least 25,000 tokens", "at least 30,000 tokens")),
                               cc_path=fake_cc(os.path.join(self.home, "new.exe"), tokens=30000))
        self.assertIsNone(lim.notice_view(again))

    def test_a_missing_number(self):
        st = self.run_check()
        st = self.run_check(st, 2000.0, fetcher=fetcher(lambda p, t: t.replace("skips a CLAUDE.md file over 4 MiB", "skips a huge CLAUDE.md file")))
        view = lim.notice_view(st)
        self.assertEqual([(r["key"], r["old"], r["new"], r["why"]) for r in view["rows"]],
                         [("claude_md_mib", 4, None, "not found on its page")])
        self.assertIsNone(view["budget"])
        self.assertEqual(st["values"]["claude_md_mib"], {"value": 4, "at": 1000.0, "missing": True,
                                                         "why": "not found on its page"})
        # still missing next time: not said again as a new change
        st2 = self.run_check(lim.dismiss(st), 3000.0, fetcher=fetcher(lambda p, t: t.replace("skips a CLAUDE.md file over 4 MiB", "x")))
        self.assertIsNone(lim.notice_view(st2))

    def test_a_change_back_leaves_no_notice(self):
        st = self.run_check()
        st = self.run_check(st, 2000.0, fetcher=fetcher(lambda p, t: t.replace("target under 200 lines", "target under 300 lines")))
        self.assertEqual(lim.notice_view(st)["rows"][0]["new"], 300)
        st = self.run_check(st, 3000.0)
        self.assertIsNone(lim.notice_view(st))

    def test_a_page_that_fails_changes_nothing(self):
        st = self.run_check()
        st = self.run_check(st, 2000.0, fetcher=fetcher(fail=("tools", "env", "memory")), cc_path="")
        self.assertIsNone(lim.notice_view(st))
        self.assertEqual(sorted(st["failed"]), ["claude code", "env", "memory", "tools"])
        self.assertEqual(st["values"]["read_tokens"]["value"], 25000)

    def test_reworded_page_with_claude_code_still_giving_the_limit(self):
        """SAME_LIMIT: the docs phrase gone while Claude Code's own number for that limit is known: no notice, the
        value kept as missing, the log naming the wording; Claude Code not giving it: the notice as before."""
        st, said = self.run_check(), []
        gone = fetcher(lambda p, t: t.replace("Whole file over 256 KB,", "Whole file too large,")
                       .replace("which is at least 25,000 tokens", "which depends on the model"))
        st2 = self.run_check(st, 2000.0, fetcher=gone, log=said.append)
        self.assertIsNone(lim.notice_view(st2))
        for key, last in (("read_tokens", 25000), ("read_tokens_env", 25000), ("read_file_kb", 256)):
            self.assertEqual(st2["values"][key], {"value": last, "at": 1000.0, "missing": True,
                                                  "why": "not found on its page"}, key)
        self.assertTrue(any("read_file_kb" in l and "not in the notice: cc_read_kb still gives 256" in l and "SPECS" in l
                            for l in said), said)
        # the same, Claude Code unreadable this time but its numbers stored and known
        st3 = self.run_check(st, 2000.0, fetcher=gone, cc_path="")
        self.assertIsNone(lim.notice_view(st3))
        # Claude Code's own pattern gone too: nothing else gives the limit, so the notice says it
        st4 = self.run_check(st, 2000.0, fetcher=gone, cc_path=fake_cc(os.path.join(self.home, "g.exe"), gone=True))
        keys = [r["key"] for r in lim.notice_view(st4)["rows"]]
        self.assertEqual(keys, ["read_tokens", "read_file_kb", "read_tokens_env", "cc_read_tokens", "cc_read_kb"])
        # a docs number that is found and different still notices, Claude Code agreeing or not
        st5 = self.run_check(st, 2000.0, fetcher=fetcher(lambda p, t: t.replace("Whole file over 256 KB", "Whole file over 512 KB")))
        self.assertEqual([(r["key"], r["old"], r["new"]) for r in lim.notice_view(st5)["rows"]], [("read_file_kb", 256, 512)])

    def test_missing_twice_keeps_the_last_value(self):
        st = self.run_check()
        for now in (2000.0, 3000.0):
            st = self.run_check(st, now, cc_path=fake_cc(os.path.join(self.home, "g.exe"), gone=True))
        self.assertEqual(st["values"]["cc_read_tokens"], {"value": 25000, "at": 1000.0, "missing": True,
                                                          "why": "not found in Claude Code's code"})

    def stale_state(self, dismissed):
        """What the 2026-12-05 phrases left on 2026-12-17: the three docs numbers stored missing, Claude Code's own
        stored as null (Claude Code 2.1.348 and later hold no readable pattern; a second miss overwrote the value), the
        notice with the three rows unless dismissed, and no SPECS signature."""
        miss = {"at": 900.0, "missing": True, "why": "not found on its page"}
        values = {k: {"value": v, "at": 900.0} for k, v in lim.KNOWN.items()}
        values.update(read_tokens=dict(miss, value=25000), read_file_kb=dict(miss, value=256),
                      read_tokens_env=dict(miss, value=25000))
        values.update({k: {"value": None, "at": 900.0} for k in lim.CC_SPECS})
        st = {"values": values, "cc": {"sig": lim.cc_sig(self.cc), "version": "2.1.351"}, "checked": 950.0,
              "failed": []}
        if not dismissed:
            st["notice"] = {"changes": {k: {"old": lim.KNOWN[k], "new": None, "why": "not found on its page", "at": 950.0}
                                        for k in ("read_tokens", "read_file_kb", "read_tokens_env")},
                            "budget_was": [50000, 2000]}
        return st

    def test_stale_not_found_cleared_after_the_update(self):
        for dismissed in (False, True):
            for cc in (self.cc, fake_cc(os.path.join(self.home, "g.exe"), gone=True)):
                st = self.stale_state(dismissed)
                self.assertEqual(lim.due(st, st["cc"]["sig"], 1000.0), "phrases changed")
                said = []
                new = self.run_check(st, 1000.0, cc_path=cc, log=said.append)
                self.assertIsNone(lim.notice_view(new), (dismissed, cc, said))
                for key in ("read_tokens", "read_file_kb", "read_tokens_env"):
                    self.assertEqual(new["values"][key], {"value": lim.KNOWN[key], "at": 1000.0}, key)
                for key in lim.CC_SPECS:  # null repaired: found again, or the last known value kept as missing
                    self.assertEqual(new["values"][key]["value"], lim.KNOWN[key], key)
                self.assertIsNone(lim.due(new, new["cc"]["sig"], 1001.0))

    def test_save_and_load(self):
        p = os.path.join(self.home, "s", "limits.json")
        lim.save(self.run_check(), p)
        self.assertEqual(lim.load(p)["values"]["cc_read_lines"]["value"], 2000)
        self.assertEqual(lim.load(os.path.join(self.home, "none.json")), {})


class Budget(Base):
    def stored(self, **values):
        p = os.path.join(self.home, "limits.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"values": {k: v if isinstance(v, dict) else {"value": v} for k, v in values.items()}}, f)
        return p

    def test_the_two_agree(self):
        cases = [{}, {"read_tokens": 30000}, {"cc_read_tokens": 40000, "read_tokens": 30000},
                 {"cc_read_tokens": 200000, "cc_read_kb": 256}, {"cc_read_lines": 3000},
                 {"cc_read_tokens": {"value": 25000, "missing": True}}, {"cc_read_tokens": "x"}]
        for c in cases:
            p = self.stored(**c)
            with open(p, encoding="utf-8") as f:
                values = json.load(f)["values"]
            for env in ({}, {"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS": "60000"}):
                self.assertEqual(hook.budget(env, p), lim.budget_of(values, env), (c, env))
        self.assertEqual(hook.budget({}, self.stored()), (50000, 2000))
        self.assertEqual(hook.budget({}, self.stored(cc_read_tokens=30000)), (60000, 2000))
        self.assertEqual(hook.budget({}, self.stored(cc_read_tokens=200000, cc_read_kb=256)), (131000, 2000))
        self.assertEqual(hook.budget({"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS": "60000"}, self.stored(cc_read_tokens=30000)),
                         (120000, 2000))
        self.assertEqual(hook.budget({}, os.path.join(self.home, "missing.json")), (50000, 2000))
        self.assertEqual(hook.budget({}, self.stored(cc_read_tokens={"value": 30000, "missing": True})), (60000, 2000))
        self.assertEqual((lim.CHARS_PER_TOKEN, lim.BYTES_PER_CHAR, lim.DEFAULT_BUDGET, lim.DEFAULT_LINES),
                         (hook.CHARS_PER_TOKEN, hook.BYTES_PER_CHAR, hook.BUDGET, hook.LINES))
        self.assertEqual(os.path.relpath(hook.LIMITS, os.path.expanduser("~")),
                         os.path.relpath(lim.LIMITS_FILE, lim.HOME))


class HookReadsStoredValue(unittest.TestCase):
    """memory-budget.py and context-guard.py run as Claude Code runs them, on a temp home whose limits.json says
    what Field Agents found."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.state = os.path.join(self.home, ".claude", "state", "agent-panel")
        os.makedirs(self.state)
        self.env = dict(os.environ, USERPROFILE=self.home, HOME=self.home)
        self.env.pop("CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS", None)

    def store(self, **values):
        with open(os.path.join(self.state, "limits.json"), "w", encoding="utf-8") as f:
            json.dump({"values": {k: {"value": v} for k, v in values.items()}}, f)

    def edit(self, chars, lines=1, env=None):
        p = os.path.join(self.home, "proj", "memory.md")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(("x" * (chars // lines - 1) + "\n") * lines)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "memory-budget.py")],
                           input=json.dumps({"tool_name": "Write", "tool_input": {"file_path": p}, "cwd": self.home}),
                           env=env or self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None

    def test_budget_follows_the_stored_token_limit(self):
        self.assertIn("over the 50,000 budget", self.edit(55_000))                  # nothing stored: the default
        self.store(cc_read_tokens=30000, read_tokens=30000)
        self.assertIsNone(self.edit(55_000))                                         # under 60,000 now
        msg = self.edit(61_000)
        self.assertIn("over the 60,000 budget", msg)
        self.assertIn("Each file stays under 60,000 characters", msg)
        env = dict(self.env, CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS="20000")      # Claude Code's own override wins
        self.assertIn("over the 40,000 budget", self.edit(41_000, env=env))

    def test_line_limit(self):
        self.store(cc_read_lines=100)
        msg = self.edit(20_000, lines=200)
        self.assertIn("has 200 lines, over the 100 lines one Read returns", msg)
        self.store()
        self.assertIsNone(self.edit(20_000, lines=200))

    def test_context_guard_carries_the_same_budget(self):
        self.store(cc_read_tokens=30000)
        guard = load("context_guard_under_test", os.path.join(ROOT, "context-guard.py"))
        old = hook.LIMITS
        r = subprocess.run([sys.executable, "-I", "-c",
                            "import importlib.util as u,sys;s=u.spec_from_file_location('g',sys.argv[1]);m=u.module_from_spec(s);"
                            "s.loader.exec_module(m);print(m.rules_now())", os.path.join(ROOT, "context-guard.py")],
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertIn("Each file stays under 60,000 characters", r.stdout)
        self.assertEqual(guard.RULES, hook.rules(50_000))
        self.assertEqual(hook.LIMITS, old)


class Install(unittest.TestCase):
    def test_manifest_and_uninstall(self):
        upd = load("upd_under_test", os.path.join(ROOT, "agent-panel-update.py"))
        self.assertIn(("agent-panel-limits.py", ".claude/agent-panel-limits.py", "panel"), upd.MANIFEST)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            self.assertIn('"agent-panel-limits.py"', f.read())


if __name__ == "__main__":
    unittest.main(verbosity=1)
