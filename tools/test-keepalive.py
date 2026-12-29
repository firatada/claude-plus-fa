# Unit tests for Field Agents' keep-alive (agent-panel.pyw): an open idle session's prompt cache refreshed by a
# headless forked resume 10 minutes before it expires, 3 times at most per idle stretch.
#   - the conditions (keepalive_fits(), keepalive_due()) by fake clock: open, idle, not waiting, not on GLM or Codex,
#     not in WSL, not headless, a 1 h cache, a context over 100k, the setting on; due at 50 min, not at 49 nor once
#     the cache has expired; none at 200k or more while Claude Code's idle compaction is on (it compacts those
#     itself), none after a compaction no reply followed, none again in the process where one missed;
#   - the count: 3 per stretch, each 50 min after the last one; a failed one ends the stretch;
#   - the reset: a real prompt (a newer `at`) starts a new stretch with 3 again;
#   - the cache warning (cache_stage(), cache_view(), cache_rings()): stage 1 neither shown nor sounded while a
#     keep-alive is to come, the warning counted from the keep-alive, the kept mark's figures, the warning back after
#     the last one or a failure;
#   - the run (Panel.keep_alive() with a fake claude): the command, the fork listed before it starts and gone after,
#     the record and the log, the session's own `at` and transcript untouched, outcomes (refreshed, missed, failed);
#   - every consumer leaving the keep-alive out: running() (the panel's sessions), drive-pause.py's live sessions,
#     its prompt and Stop hooks, prompt-recall.py; the prefix the hooks test is the text the panel sends.
# Run: python -I tools/test-keepalive.py
# Times are fake; nothing is sent to Anthropic, no process is started (subprocess is a fake), every path is on a
# temp folder. The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are
# taken out by ast.
import ast, datetime, hashlib, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
NAMES = ("local", "_local_read", "LOCAL_CHECK", "json_of", "_json_read", "CACHE_LEAD", "CACHE_LOOK", "USAGE_LINE", "KEEPALIVE_LEAD", "KEEPALIVE_MAX", "KEEPALIVE_MIN_TOKENS",
         "KEEPALIVE_WAIT", "KEEPALIVE_TEXT", "stretch_rec", "cache_base", "keepalive_fits", "keepalive_due",
         "cache_stage", "cache_view", "cache_rings", "keepalive_on", "keepalive_argv", "k_tokens", "keepalive_outcome",
         "keepalive_forks", "keepalive_load", "keepalive_save", "keepalive_log", "append_log", "cache_of", "running",
         "KEEPALIVE_COMPACT_AT", "COMPACT_LINE", "idle_compaction_on", "KEEPALIVE_FORK", "chrome_default", "chrome_on",
         "command_line", "keepalive_why", "keepalive_max", "KEEPALIVE_MOST", "KEEPALIVE_MOST_HIGH", "times_most",
         "keep_hours", "keepalive_env", "missed_for_good", "turn_over", "KEEPALIVE_MISSES")
T0 = 1_800_000_000.0
MIN = 60


def panel(tmp):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("check_keepalive", "keep_alive")]
    state = os.path.join(tmp, "state")
    ns = {"os": os, "json": json, "re": re, "datetime": datetime, "time": time, "threading": threading, "copy": __import__("copy"),
          "subprocess": subprocess, "shutil": __import__("shutil"), "uuid": uuid, "CREATE_NO_WINDOW": 0x08000000,
          "LOCAL": os.path.join(tmp, "claude-plus.local.json"), "STATE_DIR": state, "CLAUDE": tmp,
          "CLAUDE_JSON": os.path.join(tmp, ".claude.json"),
          "KEEPALIVE_FILE": os.path.join(state, "keepalive.json"), "KEEPALIVE_LOG": os.path.join(state, "keepalive.log"),
          "KEEPING": set(), "clean_env": lambda: {"X": "1"}, "folder_exists": lambda s, cached=False: True,
          "alive": lambda pid: True, "is_voice": lambda o: False, "is_test_dir": lambda cwd: False}
    # the module-level constants first (their own assignments name STATE_DIR, which the test sets instead)
    body = [n for n in keep if not (isinstance(n, ast.Assign) and any(
        getattr(t, "id", None) in ("KEEPALIVE_FILE", "KEEPALIVE_LOG", "KEEPING") for t in n.targets))]
    exec(compile(ast.Module(body=body, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    exec(compile(ast.Module(body=meths, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    ns["LOCAL_CHECK"] = 0  # the tests write claude-plus.local.json and read it back at once
    return ns


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def stamp(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def session(idle_min=0, status="idle", tokens=150000, ttl=3600, now=T0, **kw):
    s = {"id": "s1", "status": status, "waiting": None, "at": now - idle_min * MIN, "distro": None, "headless": False,
         "cache": {"ttl": ttl, "tokens": tokens}, "cwd": "C:\\work", "path": None}
    s.update(kw)
    return s


def sent(s, n, last, ok=True):
    r = {"stretch": s["at"], "sent": n, "last": last}
    if ok:
        r["refreshed"] = last
    else:
        r["failed"] = "missed the cache"
    return r


class Conditions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)

    def due(self, s, rec=None, at=None, on=True, away=False):
        return self.p["keepalive_due"](s, rec, at if at is not None else T0, on, away)

    def test_due_at_50_minutes_not_at_49_nor_after_expiry(self):
        s = session()
        self.assertFalse(self.due(s, at=T0 + 49 * MIN))
        self.assertTrue(self.due(s, at=T0 + 50 * MIN))
        self.assertTrue(self.due(s, at=T0 + 59 * MIN))
        self.assertFalse(self.due(s, at=T0 + 60 * MIN))  # expired: a keep-alive would write it all, as a prompt would

    def test_only_an_open_session_whose_turn_is_over_on_claude(self):
        later = T0 + 52 * MIN
        for kw in ({"status": None}, {"status": "busy"}, {"status": "waiting"}, {"waiting": "permission"},
                   {"status": "shell", "waiting": "permission"}, {"status": "compacting"}, {"distro": "Ubuntu"},
                   {"headless": True}):
            self.assertFalse(self.due(session(**kw), at=later), kw)
        self.assertFalse(self.due(session(), at=later, away=True))  # on GLM or Codex
        self.assertTrue(self.due(session(), at=later))
        # "shell": the turn is over, a command it started still runs in the background (approved 2026-12-27)
        self.assertTrue(self.due(session(status="shell"), at=later))

    def test_the_cache_counts_from_the_newest_claude_reply(self):
        # seen 2026-12-25 and 2026-12-26: /model writes user lines (a local command, nothing sent) that moved `at`;
        # the keep-alive 50 min later reached a cache last used 20 h and 5 h before and read 0
        s = session(at=T0, cache={"ttl": 3600, "tokens": 340000, "used": T0 - 20 * 60 * MIN})
        self.assertEqual(self.p["cache_base"](s), T0 - 20 * 60 * MIN)
        self.assertFalse(self.due(s, at=T0 + 50 * MIN))  # long expired: a keep-alive would only write it again
        self.assertEqual(self.p["cache_stage"](s, T0 + 1 * MIN), 3)  # and the card says it has expired
        fresh = session(cache={"ttl": 3600, "tokens": 150000, "used": T0 - 2})  # the reply 2 s before `at`
        self.assertTrue(self.due(fresh, at=T0 + 50 * MIN))
        self.assertEqual(self.p["cache_base"](session()), T0)  # an older cache figure without "used": `at`

    def test_cache_of_gives_the_newest_claude_reply_time(self):
        path = os.path.join(self.tmp, "t.jsonl")
        reply = {"type": "assistant", "timestamp": stamp(T0 - 600), "message": {"model": "claude-opus-5-5", "usage": {
            "input_tokens": 2, "cache_read_input_tokens": 200000, "cache_creation_input_tokens": 1000,
            "cache_creation": {"ephemeral_1h_input_tokens": 1000}}}}
        local = [{"type": "user", "timestamp": stamp(T0), "message": {"content": c}} for c in (
            "<local-command-caveat>The command below was run directly in Claude Code</local-command-caveat>",
            "<command-name>/model</command-name>", "<local-command-stdout>Set model</local-command-stdout>")]
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o, separators=(",", ":")) + "\n" for o in [reply] + local))
        c = self.p["cache_of"](path, os.path.getsize(path))
        self.assertEqual((c["used"], c["tokens"], c["ttl"]), (T0 - 600, 201002, 3600))

    def test_context_over_100k_and_a_long_cache_only(self):
        later = T0 + 52 * MIN
        self.assertFalse(self.due(session(tokens=100000), at=later))
        self.assertTrue(self.due(session(tokens=100001), at=later))
        self.assertFalse(self.due(session(tokens=None), at=later))
        self.assertFalse(self.due(session(ttl=300), at=T0 + 1 * MIN))  # a 5-minute cache: never
        self.assertFalse(self.due(session(ttl=None), at=later))

    def test_none_where_claude_code_compacts_the_idle_session_itself(self):
        # idleCompaction (on unless set to false) compacts an idle session from about 200k at 55 min, before its
        # cache expires: a keep-alive at 50 min would be wasted (measured: trials.md, 2026-11-29)
        later, work = T0 + 52 * MIN, os.path.join(self.tmp, "work")
        big = session(tokens=200000, cwd=work)
        self.assertTrue(self.due(session(tokens=199999, cwd=work), at=later))
        self.assertFalse(self.due(big, at=later))  # no settings file: Claude Code's default, on
        user = os.path.join(self.tmp, "settings.json")
        with open(user, "w") as f:
            json.dump({"idleCompaction": False}, f)
        self.assertTrue(self.due(big, at=later))  # turned off for every folder
        os.makedirs(os.path.join(work, ".claude"))
        with open(os.path.join(work, ".claude", "settings.local.json"), "w") as f:
            json.dump({"idleCompaction": True}, f)
        self.assertFalse(self.due(big, at=later))  # the folder's own setting wins
        os.remove(os.path.join(work, ".claude", "settings.local.json"))
        self.assertTrue(self.due(big, at=later))

    def test_none_after_a_compaction_that_no_reply_followed(self):
        path = os.path.join(self.tmp, "c.jsonl")
        reply = {"type": "assistant", "timestamp": stamp(T0), "message": {"model": "claude-opus-5-5", "usage": {
            "input_tokens": 2, "cache_read_input_tokens": 340000, "cache_creation_input_tokens": 10000,
            "cache_creation": {"ephemeral_1h_input_tokens": 10000}}}}
        boundary = {"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted",
                    "timestamp": stamp(T0 + 55 * MIN), "compactMetadata": {"trigger": "auto", "preTokens": 350000}}
        summary = {"type": "user", "isCompactSummary": True, "timestamp": stamp(T0 + 55 * MIN),
                   "message": {"content": "This session is being continued ..."}}
        quoted = {"type": "user", "timestamp": stamp(T0 + 1), "message": {"content": [{"type": "tool_result",
                  "content": '{"type":"system","subtype":"compact_boundary"}'}]}}  # only text about one
        lines = lambda *objs: "".join(json.dumps(o, separators=(",", ":")) + "\n" for o in objs).encode()

        def of(*objs):
            with open(path, "wb") as f:
                f.write(lines(*objs))
            return self.p["cache_of"](path, os.path.getsize(path))
        self.assertEqual(of(reply, quoted)["ttl"], 3600)
        c = of(reply, boundary, summary)
        self.assertEqual((c["ttl"], c["tokens"], c.get("compacted")), (None, None, True))  # nothing cached to keep
        self.assertFalse(self.due(session(ttl=c["ttl"], tokens=c["tokens"]), at=T0 + 105 * MIN))
        self.assertEqual(of(reply, boundary, summary, dict(reply, timestamp=stamp(T0 + 70 * MIN)))["ttl"], 3600)

    def test_one_miss_ends_its_stretch_two_in_a_row_stop_them_until_a_restart(self):
        later = T0 + 52 * MIN
        s = session(pid=100)
        missed = dict(sent(dict(s, at=T0 - 300 * MIN), 1, T0 - 250 * MIN, ok=False), missed_pid=100, misses=1)
        self.assertTrue(self.due(s, missed, at=later))  # a newer stretch (a prompt since), the same process: tried again
        self.assertFalse(self.due(dict(s, at=T0 - 300 * MIN), missed, at=T0 - 300 * MIN + 100 * MIN))  # not in its own
        twice = dict(missed, misses=2)
        self.assertFalse(self.due(s, twice, at=later))  # 2 in a row in this process: none until it restarts
        self.assertTrue(self.due(dict(s, pid=200), twice, at=later))  # restarted: a new process
        self.assertTrue(self.due(s, dict(twice, missed_pid=None), at=later))

    def test_off_by_default_and_with_the_setting(self):
        self.assertFalse(self.p["keepalive_on"]())
        self.assertFalse(self.due(session(), at=T0 + 52 * MIN, on=False))
        with open(self.p["LOCAL"], "w") as f:
            json.dump({"keepalive": True}, f)
        self.assertTrue(self.p["keepalive_on"]())
        with open(self.p["LOCAL"], "w") as f:
            json.dump({"keepalive": "yes"}, f)
        self.assertFalse(self.p["keepalive_on"]())  # only true turns it on

    def test_three_per_stretch_each_50_minutes_after_the_last(self):
        s = session()
        self.assertTrue(self.due(s, sent(s, 1, T0 + 50 * MIN), at=T0 + 100 * MIN))
        self.assertFalse(self.due(s, sent(s, 1, T0 + 50 * MIN), at=T0 + 99 * MIN))
        self.assertTrue(self.due(s, sent(s, 2, T0 + 100 * MIN), at=T0 + 150 * MIN))
        self.assertFalse(self.due(s, sent(s, 3, T0 + 150 * MIN), at=T0 + 200 * MIN))  # the fourth: never

    def test_a_failed_one_ends_the_stretch(self):
        s = session()
        self.assertFalse(self.due(s, sent(s, 1, T0 + 50 * MIN, ok=False), at=T0 + 55 * MIN))
        self.assertFalse(self.due(s, sent(s, 1, T0 + 50 * MIN, ok=False), at=T0 + 100 * MIN))

    def test_a_real_prompt_resets_the_count(self):
        s = session()
        rec = sent(s, 3, T0 + 150 * MIN)
        self.assertFalse(self.due(s, rec, at=T0 + 200 * MIN))
        s2 = dict(s, at=T0 + 190 * MIN)  # a prompt (and its reply) at 190 min: a new idle stretch
        self.assertIsNone(self.p["stretch_rec"](s2, rec))
        self.assertTrue(self.due(s2, rec, at=T0 + 240 * MIN))
        self.assertFalse(self.due(s2, rec, at=T0 + 239 * MIN))


class Warning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)

    def stage(self, s, now, rec=None, keep=True):
        return self.p["cache_stage"](s, now, rec, keep and self.p["keepalive_fits"](s, rec))

    def test_stage_one_waits_for_the_keep_alive(self):
        s = session()
        self.assertEqual(self.stage(s, T0 + 46 * MIN), 0)  # a keep-alive comes at 50
        self.assertEqual(self.stage(s, T0 + 46 * MIN, keep=False), 1)
        self.assertEqual(self.stage(s, T0 + 56 * MIN), 2)  # it did not come: the last call shows
        self.assertEqual(self.stage(session(tokens=90000), T0 + 46 * MIN), 1)  # too small for one: warned as before

    def test_counted_from_the_keep_alive(self):
        s = session()
        rec = sent(s, 1, T0 + 50 * MIN)
        self.assertEqual(self.p["cache_base"](s, rec), T0 + 50 * MIN)
        self.assertEqual(self.stage(s, T0 + 100 * MIN, rec), 0)
        self.assertEqual(self.stage(s, T0 + 106 * MIN, rec), 2)
        self.assertEqual(self.stage(s, T0 + 111 * MIN, rec), 3)

    def test_after_the_last_one_or_a_failure_the_warning_is_back(self):
        s = session()
        last = sent(s, 3, T0 + 150 * MIN)
        self.assertEqual(self.stage(s, T0 + 196 * MIN, last), 1)
        failed = sent(s, 1, T0 + 50 * MIN, ok=False)
        self.assertEqual(self.p["cache_base"](s, failed), T0)  # a failed one refreshed nothing
        self.assertEqual(self.stage(s, T0 + 50.2 * MIN, failed), 1)

    def test_view_of_a_kept_cache(self):
        s = session()
        rec = sent(s, 1, T0 + 50 * MIN)
        v = self.p["cache_view"](s, T0 + 60 * MIN, rec, True, True)
        self.assertEqual(v, {"stage": 0, "ends": int((T0 + 110 * MIN) * 1000), "tokens": 150000,
                             "kept": {"n": 1, "of": 3, "last": int((T0 + 50 * MIN) * 1000), "ok": True, "left": 2,
                                      "missed": False}, "why": None})
        v = self.p["cache_view"](s, T0 + 106 * MIN, sent(s, 3, T0 + 50 * MIN), True, True)
        self.assertEqual((v["stage"], v["kept"]["left"]), (2, 0))
        # the warning's setting off: what keep-alives did still shows, no stage
        v = self.p["cache_view"](s, T0 + 106 * MIN, rec, True, False)
        self.assertEqual(v["stage"], 0)
        # a failed one at stage 0: nothing to show yet (its stage 1 comes at once, as above)
        self.assertIsNone(self.p["cache_view"](s, T0 + 30 * MIN, sent(s, 1, T0 + 20 * MIN, ok=False), True, True))
        # the record of an older stretch shows nothing
        self.assertIsNone(self.p["cache_view"](dict(s, at=T0 + 55 * MIN), T0 + 60 * MIN, rec, True, True))
        # closed: nothing
        self.assertIsNone(self.p["cache_view"](dict(s, status=None), T0 + 60 * MIN, rec, True, True))

    def test_no_chime_while_a_keep_alive_is_to_come(self):
        rings = self.p["cache_rings"]
        s = session()
        loud, rung = rings({}, [s], T0 + 46 * MIN, True, {}, True)
        self.assertEqual(loud, 0)
        loud, rung = rings({}, [s], T0 + 46 * MIN, True, {}, False)  # keep-alive off: as before
        self.assertEqual(loud, 1)
        # after the third, the warning counts from it and sounds again
        rec = {"s1": sent(s, 3, T0 + 150 * MIN)}
        loud, rung = rings(rung, [s], T0 + 196 * MIN, True, rec, True)
        self.assertEqual(loud, 1)
        self.assertEqual(rung["s1"], (T0 + 150 * MIN, 1))
        loud, rung = rings(rung, [s], T0 + 197 * MIN, True, rec, True)
        self.assertEqual(loud, 0)  # once per stage


class Reasons(unittest.TestCase):
    """The ! tooltip's reason line (keepalive_why()) for each cause, the setting for the most keep-alives, and the
    words the page builds from them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)

    def why(self, s, rec=None, away=False, on=True):
        code = self.p["keepalive_why"](s, rec, away, on, True)
        said = self.p["keepalive_why"](s, rec, away, on)
        self.assertEqual(code is None, said is None)
        self.assertEqual(self.p["keepalive_fits"](s, rec, away), code is None or (code == "off" and not on))
        return code, said

    def test_each_cause_has_its_own_plain_sentence(self):
        s = session()
        self.assertEqual(self.why(s), (None, None))
        missed = {"stretch": s["at"] - 9 * MIN, "sent": 1, "last": T0 - 5 * MIN, "failed": "missed the cache",
                  "missed_pid": 77, "misses": 2}
        cases = [
            ("wsl", session(distro="Ubuntu"), None, False, True, "inside WSL"),
            ("headless", session(headless=True), None, False, True, "headless"),
            ("away", session(), None, True, True, "GLM or Codex"),
            ("short", session(ttl=300), None, False, True, "5 minutes"),
            ("small", session(tokens=90000), None, False, True, "under 100k tokens"),
            ("off", session(), None, False, False, "is off. You can turn it on in Settings."),
            ("waiting", session(waiting="question"), None, False, True, "waits for your answer"),
            ("waiting", session(status="busy", waiting="permission"), None, False, True, "waits for your answer"),
            ("waiting", session(status="waiting"), None, False, True, "waits for your answer"),
            ("busy", session(status="busy"), None, False, True, "while it is working"),
            ("closed", session(status=None), None, False, True, "terminal is open"),
            ("other", session(status="compacting"), None, False, True, "does not report this session as idle"),
            ("missed", session(pid=77), missed, False, True, "2 times in a row, so Field Agents sends no more until "
                                                             "you close this session and open it again"),
            ("failed", s, sent(s, 1, T0 + 50 * MIN, ok=False), False, True, "until your next prompt"),
            ("most", s, sent(s, 3, T0 + 150 * MIN), False, True, "the most keep-alives since your last prompt (3)"),
            ("compact", session(tokens=250000), None, False, True, "“idleCompaction”"),
        ]
        seen = set()
        for code, ses, rec, away, on, words in cases:
            got, said = self.why(ses, rec, away, on)
            self.assertEqual(got, code, (code, ses, rec))
            self.assertIn(words, said, code)
            self.assertTrue(said.endswith("."), said)
            self.assertNotIn("stretch", said)  # no inner word on the screen
            seen.add(code)
        self.assertEqual(len(seen), 14)
        self.assertIsNone(self.why(session(status="shell"))[0])  # kept alive like an idle one
        # one miss in this process: no reason once a prompt started a new stretch (another try may come)
        self.assertIsNone(self.why(session(pid=77), dict(missed, misses=1))[0])
        # a missed process restarted: a new pid gets keep-alives again
        self.assertIsNone(self.why(session(pid=78), dict(missed, stretch=s["at"] - 9 * MIN))[0])
        # idle compaction off: 250k is kept alive
        with open(os.path.join(self.tmp, "settings.json"), "w") as f:
            json.dump({"idleCompaction": False}, f)
        self.assertIsNone(self.why(session(tokens=250000))[0])

    def test_only_a_session_waiting_for_the_user_is_said_to_wait(self):
        # seen 2026-12-27: a card whose status was "shell" (its turn over, a command still running in its background)
        # said "while it waits for your answer", which was false
        for status in ("shell", "busy", "idle", None, "compacting"):
            said = self.p["keepalive_why"](session(status=status), None, False, True) or ""
            self.assertNotIn("answer", said, status)
        self.assertIsNone(self.p["keepalive_why"](session(status="shell"), None, False, True))  # no reason: kept alive
        for kw in ({"status": "waiting"}, {"waiting": "question"}, {"status": "busy", "waiting": "permission"},
                   {"status": "shell", "waiting": "permission"}):
            self.assertIn("waits for your answer", self.p["keepalive_why"](session(**kw), None, False, True), kw)

    def test_the_most_is_the_setting(self):
        s = session()
        local = os.path.join(self.tmp, "claude-plus.local.json")
        for stored, most in ((None, 3), (5, 5), (1, 1), (10, 10), (0, 3), (11, 3), ("5", 3), (True, 3)):
            with open(local, "w") as f:
                json.dump({} if stored is None else {"keepalive_max": stored}, f)
            self.assertEqual(self.p["keepalive_max"](), most, stored)
            self.assertEqual(self.p["keepalive_fits"](s, sent(s, most - 1, T0 + 50 * MIN)), True, stored)
            self.assertEqual(self.p["keepalive_fits"](s, sent(s, most, T0 + 50 * MIN)), False, stored)
            self.assertIn("(%d)" % most, self.p["keepalive_why"](s, sent(s, most, T0 + 50 * MIN)))
            v = self.p["cache_view"](s, T0 + 60 * MIN, sent(s, 1, T0 + 50 * MIN), True, True)
            self.assertEqual((v["kept"]["of"], v["kept"]["left"]), (most, most - 1))
        # 5 allowed: the fourth goes 50 min after the third
        with open(local, "w") as f:
            json.dump({"keepalive_max": 5}, f)
        self.assertTrue(self.p["keepalive_due"](s, sent(s, 3, T0 + 150 * MIN), T0 + 200 * MIN, True))
        self.assertTrue(self.p["keepalive_due"](s, sent(s, 4, T0 + 200 * MIN), T0 + 250 * MIN, True))
        self.assertFalse(self.p["keepalive_due"](s, sent(s, 5, T0 + 250 * MIN), T0 + 300 * MIN, True))

    def test_the_view_carries_the_reason(self):
        s = session(tokens=90000)
        v = self.p["cache_view"](s, T0 + 46 * MIN, None, True, True)
        self.assertEqual(v["stage"], 1)  # no keep-alive comes, so stage 1 shows
        self.assertIn("under 100k tokens", v["why"])
        # a failed keep-alive of this stretch: the kept words say it, no second line
        s = session()
        v = self.p["cache_view"](s, T0 + 52 * MIN, sent(s, 1, T0 + 50 * MIN, ok=False), True, True)
        self.assertEqual((v["stage"], v["kept"]["ok"], v["why"]), (1, False, None))
        # one may still come: no reason
        v = self.p["cache_view"](s, T0 + 56 * MIN, None, True, True)
        self.assertEqual((v["stage"], v["why"]), (2, None))


import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
PAGE_STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => Promise.resolve(null)})};
</script>"""
PAGE_RUN = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const now = Date.now(), M = 60000;
  const S = o => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, where: "C:\\work\\" + o.id,
                                age: "1h", ctx: 40, status: "idle"}, o);
  const kept = (n, ok, missed) => ({n, of: 3, last: now - 4 * M, ok, left: ok ? 3 - n : 0, missed: !!missed});
  const set = [
    S({id: "warm", title: "kept warm", cache: {stage: 0, ends: now + 46 * M, tokens: 150000, kept: kept(1, true), why: null}}),
    S({id: "why", title: "under 100k", cache: {stage: 1, ends: now + 12 * M, tokens: 90000, kept: null,
       why: "Field Agents does not keep its cache alive: under 100k tokens, letting it expire costs little."}}),
    S({id: "fail", title: "failed one", cache: {stage: 1, ends: now + 11 * M, tokens: 150000, kept: kept(1, false), why: null}}),
    S({id: "miss", title: "missed one", cache: {stage: 2, ends: now + 4 * M, tokens: 150000, kept: kept(1, false, true), why: null}}),
  ];
  app.update({scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true, sessions: set});
  await wait(60);
  const out = {};
  for (const s of set) {
    const cw = document.querySelector(`.card[data-id="${s.id}"] .cw`);
    out[s.id] = {full: cw && cw.dataset.full, glyph: cw && cw.textContent, hidden: cw ? cw.hidden : null};
  }
  const show = SHOW_ID;
  if (show) {
    tipShow(document.querySelector(`.card[data-id="${show}"] .cw`));
    clearTimeout(tipEnd);  // kept up for the picture
    out.tip = (document.querySelector(".tip") || {}).textContent || null;
  }
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""

PREFS_RUN = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  app.update({scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true, sessions: []});
  openPrefs();
  drawRows(ROWS);
  await wait(30);
  const row = k => document.querySelector(`.prow[data-key="${k}"]`);
  const out = {};
  for (const k of ["keepalive_max", "servers_idle_minutes"]) {
    const el = row(k), inp = el.querySelector("input");
    out[k] = {unit: (el.querySelector(".pnum > span") || {}).textContent || "", value: inp.value,
              clear: el.querySelector(".pclr").dataset.full, label: el.querySelector(".pl").textContent};
  }
  // too many keep-alives typed: refused in the field with the reason, the value kept as typed
  const inp = row("keepalive_max").querySelector("input");
  inp.focus(); inp.value = "11"; inp.dispatchEvent(new Event("input")); inp.blur();
  await wait(30);
  const el = row("keepalive_max");
  out.refused = {bad: el.querySelector(".pbox").classList.contains("bad"), line: el.querySelector(".pbad").textContent,
                 shown: !el.querySelector(".pbad").hidden, value: inp.value,
                 invalid: inp.getAttribute("aria-invalid")};
  const si = row("servers_idle_minutes").querySelector("input");
  si.focus(); si.value = "999"; si.dispatchEvent(new Event("input")); si.blur();
  await wait(30);
  out.servers = row("servers_idle_minutes").querySelector(".pbad").textContent;
  row("keepalive_max").scrollIntoView({block: "center"});
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(show=None, shot=None, run=None):
    """The real agent-panel.html in headless Edge fed made-up cards: each cache mark's words, and the tooltip of
    `show` opened; `shot`: a PNG of it."""
    import html as htmlmod
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
        page = page.replace("<!--report-->", f.read(), 1)
    at = page.index("<script>")
    page = page[:at] + PAGE_STUB.replace("<script>", '<script>window.DOCK = "right";') + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + (run or PAGE_RUN.replace("SHOW_ID", json.dumps(show))) + page[at:]
    page = ('<body style="margin:0;background:#888"><pre id="tout" style="display:none"></pre><iframe id="f" '
            'width="300" height="560" style="border:0"></iframe><script>document.getElementById("f").srcdoc = %s;'
            '</script></body>' % json.dumps(page).replace("</", r"<\/"))
    d = tempfile.mkdtemp(prefix="claude-plus-test-kawords-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        base = [EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=2500",
                "--force-device-scale-factor=2", "--window-size=300,560"]
        url = "file:///" + path.replace("\\", "/")
        r = subprocess.run(base + ["--dump-dom", url], capture_output=True, text=True, encoding="utf-8", timeout=90)
        if shot:
            subprocess.run(base + ["--screenshot=" + shot, url], capture_output=True, timeout=90)
        m = re.search(r'<pre id="tout"[^>]*>(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        o = json.loads(htmlmod.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class PageWords(unittest.TestCase):
    """The cache mark's tooltips in the real page: the kept ↻ plain and reassuring with the live number, the reason
    line on the !, a failed and a missed keep-alive in plain words. KA_SHOT=<prefix> saves a picture of each."""

    def test_tooltips(self):
        shot = os.environ.get("KA_SHOT")
        o = edge_page("why", shot and shot + "-why.png")
        w = o["warm"]
        self.assertEqual(w["glyph"], "↻")
        self.assertRegex(w["full"], r"^At \d\d:\d\d Field Agents sent a short message to keep this session's cache "
                                    r"warm \(1 of 3\)\. It cost a few cents and did no work in the session\. The cache "
                                    r"now expires in 4\d min unless the next keep-alive runs\. Nothing for you to do; "
                                    r"you can change the most it sends in Settings\.$")
        self.assertEqual(o["why"]["glyph"], "!")
        self.assertTrue(o["why"]["full"].endswith(" Field Agents does not keep its cache alive: under 100k tokens, "
                                                  "letting it expire costs little."), o["why"]["full"])
        self.assertEqual(o["tip"], o["why"]["full"])
        self.assertIn("did not refresh the cache, so Field Agents sends no more until your next prompt.",
                      o["fail"]["full"])
        self.assertIn("so Field Agents sends no more until you close this session and open it again.",
                      o["miss"]["full"])
        for k in ("warm", "why", "fail", "miss"):
            self.assertNotIn("restarted", o[k]["full"])
            self.assertNotIn("stretch", o[k]["full"])
        if shot:
            edge_page("warm", shot + "-warm.png")

    def test_settings_field(self):
        """Most Keep-Alives per Idle Session in the settings view: no "min" after the box, its × says the default,
        11 refused in the field in red with the reason, the minutes row beside it unchanged."""
        rows = [{"key": "keepalive_max", "kind": "minutes", "unit": "", "label": "Most Keep-Alives per Idle Session",
                 "hint": "How many keep-alives a session gets at most until your next prompt. Each costs a few cents "
                         "and keeps its cache about 50 minutes longer. From 1 to 10.",
                 "value": 3, "default": 3, "min": 1, "max": 10, "high": self.high, "blocked": None},
                {"key": "servers_idle_minutes", "kind": "minutes", "label": "Mark a Server Idle After",
                 "hint": "In Servers, a server with no connection and no work for this long is marked Idle.",
                 "value": 15, "default": 15, "min": 5, "max": 240, "low": "Too short.", "blocked": None}]
        shot = os.environ.get("KA_SHOT")
        o = edge_page(run=PREFS_RUN.replace("ROWS", json.dumps(rows)), shot=shot and shot + "-prefs.png")
        self.assertEqual(o["keepalive_max"]["unit"], "")
        self.assertEqual(o["keepalive_max"]["clear"], "Clear the box. Left empty, it goes back to 3.")
        self.assertEqual(o["servers_idle_minutes"]["unit"], "min")
        self.assertEqual(o["servers_idle_minutes"]["clear"], "Clear the box. Left empty, it goes back to 15 min.")
        self.assertEqual(o["refused"], {"bad": True, "shown": True, "value": "11", "invalid": "true",
                                        "line": "Not saved: 10 at most. " + self.high})
        self.assertEqual(o["servers"], "Not saved: 240 min at most.")

    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.high = panel(tmp)["KEEPALIVE_MOST_HIGH"]


class Outcome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)

    def res(self, read, wrote=1404, result="ok", turns=1, error=False):
        return json.dumps({"result": result, "num_turns": turns, "is_error": error,
                           "usage": {"input_tokens": 2, "cache_read_input_tokens": read,
                                     "cache_creation_input_tokens": wrote}})

    def test_outcomes(self):
        out = self.p["keepalive_outcome"]
        self.assertEqual(out(0, self.res(118630), "", 118632)[:2], (True, None))  # the measured run
        good, why, _ = out(0, self.res(31694), "", 118632)
        self.assertFalse(good)
        self.assertIn("missed the cache: read 32k of 119k", why)
        self.assertFalse(out(1, self.res(0, result="API Error: 529"), "", 118632)[0])
        self.assertIn("no answer (exit 1)", out(1, "", "boom", 118632)[1])
        self.assertIn("did more than reply", out(0, self.res(118630, turns=2), "", None)[1])  # context unknown
        self.assertFalse(out(None, "", "stopped after 180 s", 118632)[0])
        # a model that tried a tool anyway: refused, then --max-turns 1 ends the run (measured: exit 1,
        # subtype error_max_turns, is_error, no result, 2 turns). The cache was read, which is what keeps it:
        # refreshed (until 2026-12-27 counted as failed)
        capped = json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "num_turns": 2,
                             "usage": {"input_tokens": 2, "cache_read_input_tokens": 104516,
                                       "cache_creation_input_tokens": 15529}})
        self.assertEqual(out(1, capped, "", 104518)[:2], (True, None))
        self.assertEqual(out(0, self.res(104516, 12814, result="ok"), "", 104518)[:2], (True, None))  # measured

    def stream(self, read, wrote, diag=None):
        """stream-json as the fork prints it: init, the reply (with the API's diagnostics), the result."""
        usage = {"input_tokens": 2, "cache_read_input_tokens": read, "cache_creation_input_tokens": wrote}
        return "\n".join(json.dumps(o) for o in (
            {"type": "system", "subtype": "init"},
            {"type": "assistant", "message": {"diagnostics": diag, "input_transformations": [], "usage": usage}},
            {"type": "rate_limit_event"},
            {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "ok",
             "usage": usage})) + "\n"

    def test_outcomes_from_stream_json(self):
        out = self.p["keepalive_outcome"]
        self.assertEqual(out(0, self.stream(224611, 2695), "", 227306)[:2], (True, None))  # measured 2026-11-29
        good, why, nums = out(0, self.stream(37132, 164407, {"cache_miss_reason": {
            "type": "tools_changed", "cache_missed_input_tokens": 127413}}), "", 201539)
        self.assertFalse(good)
        self.assertEqual(why, "missed the cache: read 37k of 202k (API: tools_changed, 127k not read)")
        self.assertEqual(nums["api"], "tools_changed, 127k not read")
        why = out(0, self.stream(35017, 73174, {"cache_miss_reason": {"type": "system_changed"}}), "", 108191)[1]
        self.assertTrue(why.endswith("(API: system_changed)"))
        self.assertEqual(out(0, self.stream(17000, 90000), "", 108191)[1], "missed the cache: read 17k of 108k")
        self.assertIn("no answer", out(1, "not json\n", "", 108191)[1])

    def test_a_refused_tool_after_the_cache_was_read_is_a_refresh(self):
        # a session whose command still runs in the background ("shell"): the fork may ask to read its output; the
        # tool is refused, --max-turns 1 ends the run (error_max_turns, exit 1), but the first request read the cache
        out = self.p["keepalive_outcome"]
        first = {"input_tokens": 2, "cache_read_input_tokens": 224611, "cache_creation_input_tokens": 2735}
        lines = [{"type": "system", "subtype": "init"},
                 {"type": "assistant", "message": {"usage": first, "content": [
                     {"type": "tool_use", "name": "TaskOutput", "input": {}}]}},
                 {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True}]}},
                 {"type": "result", "subtype": "error_max_turns", "is_error": True, "num_turns": 2,
                  "permission_denials": [{"tool_name": "TaskOutput"}],
                  "usage": dict(first, cache_read_input_tokens=449222)}]
        good, why, nums = out(1, "\n".join(json.dumps(o) for o in lines), "", 227346)
        self.assertEqual((good, why), (True, None))
        self.assertEqual((nums["read"], nums["refused"]), (224611, ["TaskOutput"]))  # the first request's figures
        # the same with a first request that did not read it: a miss, not a failure
        lines[1]["message"]["usage"] = dict(first, cache_read_input_tokens=19375)
        good, why, _ = out(1, "\n".join(json.dumps(o) for o in lines), "", 227346)
        self.assertFalse(good)
        self.assertTrue(why.startswith("missed the cache: read 19k of 227k"), why)
        # an API error: its stand-in reply carries no tokens, so it failed and is no miss
        err = [{"type": "assistant", "message": {"model": "<synthetic>", "usage": {
                    "input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}},
               {"type": "result", "subtype": "success", "is_error": True, "num_turns": 1,
                "result": "API Error: 529 Overloaded", "usage": {"input_tokens": 0}}]
        good, why, _ = out(1, "\n".join(json.dumps(o) for o in err), "", 227346)
        self.assertFalse(good)
        self.assertTrue(why.startswith("failed (exit 1): API Error: 529"), why)

    def test_a_fork_that_compacted_first_says_so(self):
        # measured 2026-12-27 (tools/keepalive-compact-trial.py, the fork pushed over its auto-compact size):
        # a compact_boundary, then the request read only the system prompt, the API naming system_changed
        out = self.p["keepalive_outcome"]
        usage = {"input_tokens": 2, "cache_read_input_tokens": 19375, "cache_creation_input_tokens": 67273}
        lines = [{"type": "system", "subtype": "init"}, {"type": "system", "subtype": "status"},
                 {"type": "system", "subtype": "compact_boundary"}, {"type": "user"},
                 {"type": "assistant", "message": {"usage": usage, "diagnostics": {"cache_miss_reason": {
                     "type": "system_changed", "cache_missed_input_tokens": 77368}}}},
                 {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "result": "ok",
                  "usage": usage}]
        good, why, nums = out(0, "\n".join(json.dumps(o) for o in lines), "", 113259)
        self.assertFalse(good)
        self.assertEqual(why, "missed the cache: read 19k of 113k (API: system_changed, 77k not read, compacted first)")
        self.assertTrue(nums["compacted"])

    def test_the_fork_never_compacts(self):
        env = self.p["keepalive_env"]()
        self.assertEqual(env["DISABLE_AUTO_COMPACT"], "1")  # measured: off, the over-size fork read it all
        self.assertEqual(env["X"], "1")  # clean_env() kept
        self.assertNotIn("DISABLE_COMPACT", env)  # that one would also refuse a manual /compact; not needed

    def test_text(self):
        text = self.p["KEEPALIVE_TEXT"]
        self.assertEqual(text, "Keep-alive from claude-plus. This is not a task: use no tool, do not continue or "
                               "check any work, and do not read the output of a command still running. Reply with "
                               "the single word ok.")
        self.assertTrue(text.startswith("Keep-alive from claude-plus"))  # what the hooks know it by

    def test_command(self):
        argv = self.p["keepalive_argv"]("claude.exe", "SID", "FORK", "claude-opus-5-5")
        self.assertEqual(argv[:4], ["claude.exe", "-p", "--resume", "SID"])
        for flag in ("--fork-session", "--no-session-persistence"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--session-id") + 1], "FORK")
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")  # the API's miss reason
        self.assertIn("--verbose", argv)  # stream-json needs it with -p
        self.assertEqual(json.loads(argv[argv.index("--settings") + 1]),
                         {"disableAllHooks": True, "permissions": {"ask": ["*"]}})  # every tool would ask ...
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")  # ... and nobody may: refused
        self.assertEqual(argv[argv.index("--max-turns") + 1], "1")  # one refused round at most
        for flag in ("--tools", "--disallowedTools", "--allowedTools", "--setting-sources"):
            self.assertNotIn(flag, argv)  # the tool list stays as it is, so the cache prefix does
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(argv[-1], self.p["KEEPALIVE_TEXT"])
        self.assertNotIn("--dangerously-skip-permissions", argv)  # the fork may not run tools unasked
        self.assertNotIn("--model", self.p["keepalive_argv"]("claude.exe", "SID", "FORK", None))
        self.assertNotIn("--chrome", argv)  # a -p run has Claude in Chrome off unless asked
        chrome = self.p["keepalive_argv"]("claude.exe", "SID", "FORK", "claude-opus-5-5", True)
        self.assertEqual(chrome, argv[:-1] + ["--chrome", argv[-1]])  # only the flag added

    def test_chrome_as_the_session_has_it(self):
        on, path = self.p["chrome_on"], self.p["CLAUDE_JSON"]
        self.assertFalse(on("claude --resume X --dangerously-skip-permissions"))  # no ~/.claude.json: off
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"claudeInChromeDefaultEnabled": True, "other": 1}, f)
        self.assertTrue(on("claude --resume X --dangerously-skip-permissions"))  # the default every session gets
        self.assertTrue(on(""))  # a command line that cannot be read: the default
        self.assertFalse(on("claude --no-chrome --resume X"))  # the session's own flag wins
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"claudeInChromeDefaultEnabled": False}, f)
        os.utime(path, (T0, T0))  # a new mtime: read again
        self.assertFalse(on("claude --resume X"))
        self.assertTrue(on("claude --chrome --resume X"))
        self.assertFalse(on("claude --resume X --chromeless"))  # whole words only


class FakePopen:
    """claude -p as keep_alive() starts it: records the call and what the world looked like while it ran."""
    calls, answer, seen = [], None, []

    def __init__(self, argv, **kw):
        FakePopen.calls.append((argv, kw))
        self.pid, self.returncode = 4242, None
        self.argv = argv

    def communicate(self, timeout=None):
        ns = FakePopen.ns
        fork = self.argv[self.argv.index("--session-id") + 1]
        FakePopen.seen.append({"listed": fork in ns["keepalive_forks"](), "keeping": fork in ns["KEEPING"]})
        code, out = FakePopen.answer
        self.returncode = code
        return out.encode(), b""


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)
        FakePopen.ns, FakePopen.calls, FakePopen.seen = self.p, [], []
        fake = type(subprocess)("subprocess")
        fake.Popen, fake.PIPE, fake.DEVNULL = FakePopen, subprocess.PIPE, subprocess.DEVNULL
        fake.TimeoutExpired, fake.run = subprocess.TimeoutExpired, lambda *a, **k: None
        self.p["subprocess"] = fake
        self.p["shutil"] = type(sys)("shutil")
        self.p["shutil"].which = lambda name: r"C:\fake\claude.exe"
        self.path = os.path.join(self.tmp, "s1.jsonl")
        with open(self.path, "w", encoding="utf-8") as f:
            compact = (",", ":")  # as Claude Code writes its lines
            f.write(json.dumps({"type": "user", "timestamp": stamp(T0 - 1), "message": {"content": "go"}},
                               separators=compact) + "\n")
            f.write(json.dumps({"type": "assistant", "timestamp": stamp(T0), "message": {
                "id": "m", "model": "claude-opus-5-5", "usage": {
                    "input_tokens": 2, "cache_read_input_tokens": 31694, "cache_creation_input_tokens": 86936,
                    "cache_creation": {"ephemeral_1h_input_tokens": 86936}}}}, separators=compact) + "\n")
        p = self.p

        class P:
            check_keepalive, keep_alive = p["check_keepalive"], p["keep_alive"]
            returns = {}

            def push(self):
                pass
        self.panel = P()
        self.cmds = []
        self.real_command_line = p["command_line"]
        p["command_line"] = lambda pid: self.cmds.append(pid) or "claude --resume s1 --dangerously-skip-permissions"
        self.panel.kept, self.panel.keep_busy = p["keepalive_load"](), False
        self.s = session(path=self.path, tokens=118632, now=T0, pid=4242)
        for pid in (4242, 5151):
            self.live(pid, "idle")

    def live(self, pid, status, waiting=None):
        """The session file Claude Code keeps for a running process (~/.claude/sessions/<pid>.json)."""
        os.makedirs(os.path.join(self.tmp, "sessions"), exist_ok=True)
        with open(os.path.join(self.tmp, "sessions", "%d.json" % pid), "w", encoding="utf-8") as f:
            json.dump({"pid": pid, "sessionId": "s1", "status": status, "waitingFor": waiting}, f)

    def answer(self, read, code=0):
        FakePopen.answer = (code, json.dumps({"result": "ok", "num_turns": 1, "is_error": code != 0, "usage": {
            "input_tokens": 2, "cache_read_input_tokens": read, "cache_creation_input_tokens": 1404}}))

    def test_a_refresh_is_recorded_and_the_fork_listed_only_while_it_runs(self):
        self.answer(118630)
        before = digest(self.path)
        self.panel.keep_alive(dict(self.s))
        argv, kw = FakePopen.calls[0]
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-5")  # the transcript's model
        self.assertEqual(kw["cwd"], "C:\\work")
        self.assertEqual(kw["creationflags"], 0x08000000)  # no window
        self.assertEqual(kw["env"], {"X": "1", "DISABLE_AUTO_COMPACT": "1"})  # clean_env(), never compacting
        self.assertEqual(FakePopen.seen, [{"listed": True, "keeping": True}])
        self.assertEqual(self.p["keepalive_forks"](), set())
        self.assertEqual(self.p["KEEPING"], set())
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual((rec["stretch"], rec["sent"]), (T0, 1))
        self.assertTrue(rec["refreshed"] and "failed" not in rec)
        self.assertEqual(digest(self.path), before)
        log = text(self.p["KEEPALIVE_LOG"])
        self.assertRegex(log, r"s1 keep-alive 1/3, context 119k: refreshed \(read 119k, wrote 1k, reply 'ok'")
        self.assertFalse(self.panel.keep_busy)

    def test_a_miss_ends_the_stretch(self):
        self.answer(31694)
        self.panel.keep_alive(dict(self.s))
        rec = self.p["keepalive_load"]()["s1"]
        self.assertIn("missed the cache", rec["failed"])
        self.assertNotIn("refreshed", rec)
        self.assertIn("no more in this idle stretch", text(self.p["KEEPALIVE_LOG"]))
        self.assertFalse(self.p["keepalive_due"](self.s, rec, T0 + 55 * MIN, True))

    def test_two_misses_in_a_row_stop_them_for_the_session_until_it_restarts(self):
        def cached(s):  # the session's own reply in a stretch: the cache last used then
            return dict(s, cache={"ttl": 3600, "tokens": 118632, "used": s["at"]})
        self.answer(31694)
        self.panel.keep_alive(dict(self.s))
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual((rec["missed_pid"], rec["missed_by"], rec["misses"]), (4242, self.p["KEEPALIVE_FORK"], 1))
        self.assertIn("no more in this idle stretch", text(self.p["KEEPALIVE_LOG"]))
        self.assertFalse(self.p["cache_view"](self.s, T0 + 52 * MIN, rec, True, True)["kept"]["missed"])
        newer = cached(dict(self.s, at=T0 + 70 * MIN))  # the user's next prompt: a new stretch, the same process
        self.assertTrue(self.p["keepalive_due"](newer, rec, T0 + 122 * MIN, True))  # one more try
        self.panel.keep_alive(newer)  # misses again
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual((rec["stretch"], rec["sent"], rec["misses"]), (T0 + 70 * MIN, 1, 2))
        self.assertIn("no more for this session until it is restarted", text(self.p["KEEPALIVE_LOG"]))
        self.assertTrue(self.p["cache_view"](newer, T0 + 122 * MIN, rec, True, True)["kept"]["missed"])
        third = cached(dict(self.s, at=T0 + 200 * MIN))
        self.assertFalse(self.p["keepalive_due"](third, rec, T0 + 252 * MIN, True))  # none in this process
        restarted = dict(third, pid=5151)
        self.assertTrue(self.p["keepalive_due"](restarted, rec, T0 + 252 * MIN, True))
        self.answer(118630)  # in the restarted process: refreshed, and the run of misses is over
        self.panel.keep_alive(restarted)
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual((rec["stretch"], rec["sent"]), (T0 + 200 * MIN, 1))
        self.assertIn("refreshed", rec)
        self.assertNotIn("missed_pid", rec)
        self.assertTrue(self.p["cache_view"](restarted, T0 + 255 * MIN, rec, True, True)["kept"]["ok"])

    def test_a_refresh_between_two_misses_starts_the_count_again(self):
        self.answer(31694)
        self.panel.keep_alive(dict(self.s))
        s2 = dict(self.s, at=T0 + 70 * MIN, cache={"ttl": 3600, "tokens": 118632, "used": T0 + 70 * MIN})
        self.answer(118630)
        self.panel.keep_alive(s2)
        self.assertNotIn("misses", self.p["keepalive_load"]()["s1"])
        s3 = dict(s2, at=T0 + 200 * MIN, cache={"ttl": 3600, "tokens": 118632, "used": T0 + 200 * MIN})
        self.answer(31694)
        self.panel.keep_alive(s3)
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual(rec["misses"], 1)  # not 2: they were not in a row
        self.assertIn("no more in this idle stretch", text(self.p["KEEPALIVE_LOG"]).splitlines()[-1])

    def test_never_while_a_turn_runs(self):
        # the live pass's status may be 2 s old: the session file is read again just before the fork starts
        self.answer(118630)
        os.makedirs(self.p["STATE_DIR"], exist_ok=True)  # the panel makes it at start
        for status, waiting in (("busy", None), ("idle", "permission"), ("waiting", None)):
            self.live(4242, status, waiting)
            self.panel.keep_alive(dict(self.s, status="idle"))
            self.assertEqual(FakePopen.calls, [], status)
            self.assertNotIn("s1", self.p["keepalive_load"]())  # nothing sent, nothing counted
            self.assertFalse(self.panel.keep_busy)
        self.assertIn("keep-alive not sent: the session is busy now", text(self.p["KEEPALIVE_LOG"]))
        os.remove(os.path.join(self.tmp, "sessions", "4242.json"))
        self.panel.keep_alive(dict(self.s))
        self.assertEqual(FakePopen.calls, [])  # the process is gone
        self.live(4242, "shell")  # the turn is over, a command still runs in its background: sent
        self.panel.keep_alive(dict(self.s, status="shell"))
        self.assertEqual(len(FakePopen.calls), 1)
        self.assertEqual(self.p["keepalive_load"]()["s1"]["sent"], 1)

    def test_a_refused_tool_is_logged_with_the_refresh(self):
        first = {"input_tokens": 2, "cache_read_input_tokens": 118630, "cache_creation_input_tokens": 1404}
        FakePopen.answer = (1, "\n".join(json.dumps(o) for o in (
            {"type": "assistant", "message": {"usage": first}},
            {"type": "result", "subtype": "error_max_turns", "is_error": True, "num_turns": 2,
             "permission_denials": [{"tool_name": "TaskOutput"}], "usage": first})))
        self.panel.keep_alive(dict(self.s, status="shell"))
        rec = self.p["keepalive_load"]()["s1"]
        self.assertIn("refreshed", rec)
        self.assertNotIn("failed", rec)
        self.assertIn("refreshed (read 119k, wrote 1k, refused TaskOutput", text(self.p["KEEPALIVE_LOG"]))

    def test_a_command_line_that_cannot_be_read(self):
        # the real command_line(), Windows refusing the process: "", so the keep-alive runs with the Chrome default
        self.p["command_line"] = self.real_command_line
        self.p["kernel32"] = type(sys)("kernel32")
        self.p["kernel32"].OpenProcess = lambda *a: 0
        self.assertEqual((self.p["command_line"](4242), self.p["command_line"](None)), ("", ""))
        with open(self.p["CLAUDE_JSON"], "w", encoding="utf-8") as f:
            json.dump({"claudeInChromeDefaultEnabled": True}, f)
        self.answer(118630)
        self.panel.keep_alive(dict(self.s, pid=4242))
        self.assertIn("--chrome", FakePopen.calls[-1][0])
        self.assertNotIn("could not run", text(self.p["KEEPALIVE_LOG"]))

    def test_command_line_is_defined_once(self):
        # a second definition silently replaces the first, and with it what its callers were written for
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            names = [n.name for n in ast.parse(f.read()).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        self.assertEqual(names.count("command_line"), 1)

    def test_the_fork_gets_chrome_as_the_session_has_it(self):
        self.answer(118630)
        self.panel.keep_alive(dict(self.s, pid=4242))  # no ~/.claude.json: off
        self.assertNotIn("--chrome", FakePopen.calls[-1][0])
        self.assertEqual(self.cmds, [4242])  # the session's own process asked
        self.assertNotIn("Chrome on", text(self.p["KEEPALIVE_LOG"]))
        with open(self.p["CLAUDE_JSON"], "w", encoding="utf-8") as f:
            json.dump({"claudeInChromeDefaultEnabled": True}, f)
        self.panel.keep_alive(dict(self.s, pid=4242))
        argv = FakePopen.calls[-1][0]
        self.assertEqual(argv[-2:], ["--chrome", self.p["KEEPALIVE_TEXT"]])
        self.assertIn("s1 keep-alive 2/3, context 119k, Chrome on: refreshed", text(self.p["KEEPALIVE_LOG"]))

    def test_a_miss_under_an_older_fork_command_no_longer_stops_them(self):
        os.makedirs(self.p["STATE_DIR"], exist_ok=True)
        old = {"stretch": T0 - 100 * MIN, "sent": 1, "last": time.time(), "failed": "missed the cache", "missed_pid": 4242}
        with open(self.p["KEEPALIVE_FILE"], "w", encoding="utf-8") as f:
            json.dump({"sessions": {"s1": old, "s2": dict(old, missed_by=self.p["KEEPALIVE_FORK"], misses=2)},
                       "forks": {}}, f)
        recs = self.p["keepalive_load"]()
        self.assertNotIn("missed_pid", recs["s1"])  # recorded before missed_by: an older command
        self.assertEqual(recs["s2"]["missed_pid"], 4242)  # this command's miss still holds
        later = dict(self.s, pid=4242)
        self.assertTrue(self.p["keepalive_due"](later, recs["s1"], T0 + 55 * MIN, True))
        self.assertFalse(self.p["keepalive_due"](dict(later, id="s2"), recs["s2"], T0 + 55 * MIN, True))

    def test_a_run_that_cannot_start_still_counts(self):
        def boom(*a, **k):
            raise OSError("not found")
        self.p["subprocess"].Popen = boom
        self.panel.keep_alive(dict(self.s))
        rec = self.p["keepalive_load"]()["s1"]
        self.assertEqual(rec["sent"], 1)
        self.assertIn("could not run", rec["failed"])
        self.assertEqual(self.p["keepalive_forks"](), set())

    def test_check_starts_one_when_due_and_only_when_on(self):
        started = []
        self.p["threading"] = type(sys)("threading")
        self.p["threading"].Thread = lambda target, args, daemon: type("T", (), {"start": lambda _s: started.append(args[0]["id"])})()
        real_time = self.p["time"]
        self.p["time"] = type(sys)("time")
        self.p["time"].time = lambda: T0 + 50 * MIN
        self.p["time"].monotonic = real_time.monotonic
        try:
            self.panel.sessions = [self.s]
            self.panel.check_keepalive()
            self.assertEqual(started, [])  # off
            with open(self.p["LOCAL"], "w") as f:
                json.dump({"keepalive": True}, f)
            self.panel.returns = {"s1": {"via": "codex"}}
            self.panel.check_keepalive()
            self.assertEqual(started, [])  # on Codex
            self.panel.returns = {}
            self.panel.check_keepalive()
            self.assertEqual(started, ["s1"])
            self.panel.check_keepalive()
            self.assertEqual(started, ["s1"])  # one at a time
        finally:
            self.p["time"] = real_time

    def test_counts_survive_a_restart(self):
        self.answer(118630)
        self.panel.keep_alive(dict(self.s))
        self.assertEqual(self.p["keepalive_load"]()["s1"]["sent"], 1)
        self.panel.kept = self.p["keepalive_load"]()  # a restarted panel
        s = dict(self.s)
        self.assertFalse(self.p["keepalive_due"](s, self.panel.kept["s1"], T0 + 60 * MIN, True))  # refreshed at "now"


class Consumers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-ka-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.p = panel(self.tmp)
        self.sessions = os.path.join(self.tmp, "sessions")
        os.makedirs(self.sessions)
        for pid, sid in ((100, "real"), (200, "fork")):
            with open(os.path.join(self.sessions, "%d.json" % pid), "w") as f:
                json.dump({"pid": pid, "sessionId": sid, "cwd": "C:\\work", "status": "idle",
                           "statusUpdatedAt": T0 * 1000}, f)

    def test_the_panel_leaves_a_running_fork_out(self):
        self.p["KEEPING"].add("fork")
        self.assertEqual(set(self.p["running"]()), {"real"})
        self.p["KEEPING"].clear()
        self.assertEqual(set(self.p["running"]()), {"real", "fork"})

    def test_drive_pause_leaves_keep_alives_out(self):
        dp = load("drive_pause", os.path.join(ROOT, "drive-pause.py"))
        dp.SESSIONS, dp.LOCAL = self.sessions, os.path.join(self.tmp, "claude-plus.local.json")
        dp.STATE_DIR = os.path.join(self.tmp, "dp")
        dp.ACTIVITY, dp.STATE = os.path.join(dp.STATE_DIR, "activity.json"), os.path.join(dp.STATE_DIR, "state.json")
        dp.LOG = os.path.join(dp.STATE_DIR, "drive-pause.log")
        dp.KEEPALIVE_FILE = self.p["KEEPALIVE_FILE"]
        dp.alive = lambda pid: True
        self.assertEqual(len(dp.sessions()), 2)
        self.p["keepalive_save"]({}, {"fork": {"session": "real", "at": T0}})  # as keep_alive() lists it
        self.assertEqual(len(dp.sessions()), 1)
        with open(dp.LOCAL, "w") as f:
            json.dump({"drive_pause": True}, f)
        spawned = []
        dp.spawn = lambda argv: spawned.append(argv)
        dp.on_prompt({"session_id": "fork", "prompt": self.p["KEEPALIVE_TEXT"]})
        dp.on_stop({"session_id": "fork"})
        self.assertFalse(os.path.exists(dp.ACTIVITY))
        self.assertEqual(spawned, [])
        dp.on_stop({"session_id": "real"})  # a real reply still counts
        self.assertTrue(os.path.exists(dp.ACTIVITY))
        self.assertTrue(self.p["KEEPALIVE_TEXT"].startswith(dp.KEEPALIVE_PREFIX))

    def test_prompt_recall_leaves_the_keep_alive_out(self):
        home = os.path.join(self.tmp, "home")
        env = dict(os.environ, USERPROFILE=home, HOME=home)
        script = os.path.join(ROOT, "prompt-recall.py")
        for sid, text in (("a", self.p["KEEPALIVE_TEXT"]), ("b", "a real prompt")):
            subprocess.run([sys.executable, "-I", script], input=json.dumps({"session_id": sid, "prompt": text}).encode(),
                           env=env, capture_output=True, timeout=30)
        state = os.path.join(home, ".claude", "state", "context")
        self.assertFalse(os.path.exists(os.path.join(state, "a.prompt.json")))
        self.assertTrue(os.path.exists(os.path.join(state, "b.prompt.json")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
