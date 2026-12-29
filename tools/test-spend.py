# Unit tests for Field Agents' spending section (work on API credit: what extra usage and the API credit spent):
#   - statusline.py's record: the first refresh at 100 % keeps when the mode began and the session's cost then;
#     later refreshes move only the cost; a counter that starts again from nothing is carried over; a new window
#     starts afresh; spend_limit (a gateway sign-in only) is kept;
#   - cp-worker.py: each run's cost and tokens in runs.jsonl, less what a resume restored from the worker's
#     transcript (its last cost-state), never the key, the brief or the report; a failed run recorded as such;
#   - spend_view(): shown only while an open session is in the mode; the latest reset, the earliest start, extra usage
#     summed over every session in the mode, what is left only from spend_limit, the worker's runs since the start
#     and today; gone when the mode ends;
#   - the panel's half (taken out of agent-panel.pyw by ast): spend_of() follows the switch and the flag, the
#     Settings row and its texts, the link icons' two pages (a fake opener), a balance typed in saved and refused;
#   - balances: statusline.py's usage credits ledger (one line per rise of the spent figure, none on a first refresh
#     or a new window); balance_view(): unset, set, only what was logged after the reading taken off (each run once),
#     the monthly spend limit and a new month, the API credit's grants; set_balance(): saved with the time, the
#     grants dropped, the month kept as its spend, refusals;
#   - the page in headless Edge, on both docks: the section above Status, "about" wherever claude-plus counts, the
#     spent-since wording without a balance, what is left with one, the link icon at each line's end (its tooltip and
#     accessible name, the right page asked for), an amount edited in place (Enter saves, the comma key types the
#     point, grouped as typed, Esc puts it back, an empty one refused, nothing moves), its words patched in place,
#     gone when the mode ends (fading while its height closes), on top under the strip and in the window's region.
# Run: python -I tools/test-spend.py
# Nothing is spent and nothing real is touched: every profile is a temp folder (claude-plus-test-...), the key is
# made up, and `claude` is a fake .cmd first on PATH.
import ast, html, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "sk-ant-api03-TESTKEY-not-a-real-key-0123456789"
SID, SID2 = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
# a fake claude: the brief "COST <total> <input> <output>" makes the result report that total, as a real one would
# after restoring the transcript's cost-state on a resume
FAKE = r'''import json, os, sys, uuid
brief = sys.stdin.buffer.read().decode("utf-8")
args = sys.argv[1:]
sid = args[args.index("--resume") + 1] if "--resume" in args else str(uuid.uuid4())
w = brief.split()
total, tin, tout = (float(w[1]), int(w[2]), int(w[3])) if w and w[0] == "COST" else (0.25, 100, 50)
usage = {"claude-opus-5-5": {"inputTokens": tin, "outputTokens": tout, "cacheReadInputTokens": 1000,
                             "cacheCreationInputTokens": 10, "costUSD": total}}
failed = "FAIL" in brief
print(json.dumps({"type": "result", "subtype": "error_during_execution" if failed else "success", "is_error": failed,
                  "result": "REPORT " + brief[:40], "session_id": sid, "total_cost_usd": total, "modelUsage": usage}))
sys.exit(1 if failed else 0)
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def load(home):
    spec = importlib.util.spec_from_file_location("cp_worker", os.path.join(ROOT, "cp-worker.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HOME = home
    m.STATE = os.path.join(home, ".claude", "state", "context")
    m.LIMITS_FILE = os.path.join(m.STATE, "rate_limits.json")
    m.RETURN_DIR = os.path.join(home, ".claude", "state", "glm-return")
    m.LOCAL_FILE = os.path.join(home, ".claude", "claude-plus.local.json")
    m.WORKER_DIR = os.path.join(home, ".claude", "state", "cp-worker")
    m.WORKERS = os.path.join(m.WORKER_DIR, "workers.json")
    m.RUNS = os.path.join(m.WORKER_DIR, "runs.jsonl")
    m.PROJECTS = os.path.join(home, ".claude", "projects")
    m.LEDGER = os.path.join(m.WORKER_DIR, "usage-credits.jsonl")
    m.key_found = lambda: (True, os.path.join(home, ".claude", "claude-plus-api.env"))
    return m


def profile_env(home, **extra):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    env.update(dict(USERPROFILE=home, HOME=home), **extra)
    return env


class Home(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-spend-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.m = load(self.home)
        self.now = time.time()

    def status(self, limits, cost, sid=SID):
        """statusline.py run for `sid` on the temp profile with these rate_limits and this cost figure."""
        data = {"session_id": sid, "model": {"display_name": "Opus"}, "context_window": {"used_percentage": 10},
                "rate_limits": limits, "cost": {"total_cost_usd": cost}}
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "statusline.py")], input=json.dumps(data).encode(),
                       env=profile_env(self.home), capture_output=True, check=True)
        return self.m.read_json(self.m.mode_path(sid))


class Record(Home):
    """statusline.py record_credit(): when the mode began and what the session cost since."""

    def test_first_refresh_keeps_the_start_later_ones_the_cost(self):
        reset = int(self.now + 3600)
        lim = {"five_hour": {"used_percentage": 100, "resets_at": reset}}
        a = self.status(lim, 12.5)
        self.assertEqual((a["cost0"], a["cost"], a["carried"]), (12.5, 12.5, 0))
        self.assertAlmostEqual(a["since"], time.time(), delta=30)
        time.sleep(0.05)
        b = self.status(lim, 14.0)
        self.assertEqual(b["since"], a["since"], "the start stays")
        self.assertEqual((b["cost0"], b["cost"]), (12.5, 14.0))
        self.assertGreater(b["at"], a["at"])
        self.assertAlmostEqual(self.m.extra_spent(self.m.mode(SID)), 1.5)

    def test_a_counter_that_starts_again_is_carried(self):
        lim = {"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 3600)}}
        self.status(lim, 10.0)
        self.status(lim, 11.0)
        r = self.status(lim, 0.4)  # a new process that did not restore the session's cost
        self.assertEqual((r["carried"], r["cost0"], r["cost"]), (1.0, 0, 0.4))
        r = self.status(lim, 0.9)
        self.assertAlmostEqual(self.m.extra_spent(self.m.mode(SID)), 1.9)

    def test_a_new_window_starts_afresh(self):
        self.status({"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 3600)}}, 5.0)
        first = self.m.read_json(self.m.mode_path(SID))["since"]
        time.sleep(0.05)
        r = self.status({"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 3600 + 5 * 3600)}}, 9.0)
        self.assertGreater(r["since"], first)
        self.assertEqual(r["cost0"], 9.0)

    def test_without_a_cost_figure(self):
        r = self.status({"seven_day": {"used_percentage": 100, "resets_at": int(self.now + 86400)}}, None)
        self.assertIsNone(r["cost0"])
        self.assertIsNone(self.m.extra_spent(self.m.mode(SID)))
        r = self.status({"seven_day": {"used_percentage": 100, "resets_at": int(self.now + 86400)}}, 3.0)
        self.assertEqual((r["cost0"], r["cost"]), (3.0, 3.0), "the first figure seen is the start")

    def test_each_rise_goes_to_the_usage_credits_ledger(self):
        lim = {"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 3600)}}
        self.status(lim, 10.0)
        self.assertEqual(self.m.ledger(), [], "the first refresh only marks the start")
        self.status(lim, 10.0)
        self.status(lim, 11.5)
        self.status(lim, 0.25)  # a counter that started again: what it reached now is new spend
        self.status({"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 7 * 3600)}}, 4.0)  # new window
        self.assertEqual([r["usd"] for r in self.m.ledger()], [1.5, 0.25])
        with open(self.m.LEDGER, encoding="utf-8") as f:
            self.assertEqual(set(json.loads(f.readline())), {"at", "session", "usd"})

    def test_spend_limit_is_kept(self):
        r = self.status({"five_hour": {"used_percentage": 100, "resets_at": int(self.now + 3600)},
                         "spend_limit": {"used_percentage": 24, "resets_at": int(self.now + 20 * 86400),
                                         "used_usd": 12.0, "limit_usd": 50.0, "period": "monthly"}}, 1.0)
        self.assertEqual(r["spend"]["used_usd"], 12.0)
        self.assertEqual(r["spend"]["limit_usd"], 50.0)


class Runs(Home):
    """cp-worker.py: each run's own cost and tokens in runs.jsonl."""

    def transcript(self, session, *totals):
        lines = [json.dumps({"type": "user", "message": {"content": "a brief"}})]
        for t in totals:
            lines.append(json.dumps({"type": "cost-state", "sessionId": session, "totalCostUSD": t,
                                     "modelUsage": {"claude-opus-5-5": {"inputTokens": 10, "outputTokens": 20,
                                                                        "cacheReadInputTokens": 300,
                                                                        "cacheCreationInputTokens": 4}}}))
        write(os.path.join(self.m.PROJECTS, "C--some-folder", session + ".jsonl"), "\n".join(lines) + "\n")

    def test_cost_base_is_the_last_cost_state(self):
        self.assertEqual(self.m.cost_base(None)[0], 0)
        self.assertEqual(self.m.cost_base("no-such-session")[0], 0)
        self.transcript("w1", 0.5, 1.75)
        cost, tok = self.m.cost_base("w1")
        self.assertEqual(cost, 1.75)
        self.assertEqual(tok, {"input": 10, "output": 20, "cache_read": 300, "cache_write": 4})

    def test_a_run_is_its_total_less_what_the_resume_restored(self):
        res = {"session_id": "w1", "total_cost_usd": 2.0,
               "modelUsage": {"m": {"inputTokens": 30, "outputTokens": 70, "cacheReadInputTokens": 900,
                                    "cacheCreationInputTokens": 6}}}
        line = self.m.record_run(res, (1.75, {"input": 10, "output": 20, "cache_read": 300, "cache_write": 4}),
                                 r"C:\work\proj", True, now=self.now)
        self.assertAlmostEqual(line["cost_usd"], 0.25)
        self.assertEqual(line["tokens"], {"input": 20, "output": 50, "cache_read": 600, "cache_write": 2})
        self.assertEqual(line["folder"], "proj")
        # a counter that did not run on from the transcript's: the result alone
        line = self.m.record_run(dict(res, total_cost_usd=0.4), (1.75, {}), r"C:\work\proj", False, now=self.now)
        self.assertAlmostEqual(line["cost_usd"], 0.4)
        self.assertFalse(line["ok"])
        self.assertIsNone(self.m.record_run({"session_id": "x"}, (0, {}), "C:\\", True), "no cost: no line")
        self.assertEqual([round(r["cost_usd"], 6) for r in self.m.runs()], [0.25, 0.4])

    def test_old_runs_go_when_the_file_grows(self):
        self.m.RUNS_TRIM = 600
        old = self.now - self.m.RUNS_KEEP - 10
        for i in range(8):
            self.m.record_run({"session_id": "s", "total_cost_usd": 0.01}, (0, {}), "C:\\x", True, now=old)
        self.m.record_run({"session_id": "s", "total_cost_usd": 0.02}, (0, {}), "C:\\x", True, now=self.now)
        self.assertEqual([r["cost_usd"] for r in self.m.runs()], [0.02])


class WorkerRuns(Home):
    """The worker end to end with a fake claude.cmd: what it records, and what it never does."""

    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.home, "bin")
        write(os.path.join(self.bin, "fake_claude.py"), FAKE)
        write(os.path.join(self.bin, "claude.cmd"),
              '@echo off\r\n"%s" "%s" %%*\r\n' % (sys.executable, os.path.join(self.bin, "fake_claude.py")))
        write(os.path.join(self.home, ".claude", "claude-plus-api.env"), 'ANTHROPIC_API_KEY="%s"\n' % KEY)
        self.project = os.path.join(self.home, "project one")
        os.makedirs(self.project)

    def worker(self, brief, *args):
        env = profile_env(self.home)
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "cp-worker.py")] + list(args), input=brief.encode(),
                           cwd=self.project, env=env, capture_output=True, timeout=120)
        return r.returncode

    def test_runs_recorded_without_key_brief_or_report(self):
        self.assertEqual(self.worker("COST 0.80 1000 200 secret brief words"), 0)
        session = self.m.workers()[self.m.folder_key(self.project)]["session"]
        # Claude Code writes the run's cost-state into the worker's transcript; a --resume of it starts from there
        write(os.path.join(self.m.PROJECTS, "C--project-one", session + ".jsonl"), json.dumps(
            {"type": "cost-state", "sessionId": session, "totalCostUSD": 0.80,
             "modelUsage": {"claude-opus-5-5": {"inputTokens": 1000, "outputTokens": 200,
                                                "cacheReadInputTokens": 1000, "cacheCreationInputTokens": 10}}}) + "\n")
        self.assertEqual(self.worker("COST 1.30 1500 260 more", "--resume"), 0)
        self.assertEqual(self.worker("COST 1.50 1600 270 FAIL", "--resume", session), 1)
        rs = self.m.runs()
        self.assertEqual([round(r["cost_usd"], 6) for r in rs], [0.8, 0.5, 0.7])
        self.assertEqual(rs[1]["tokens"], {"input": 500, "output": 60, "cache_read": 0, "cache_write": 0})
        self.assertEqual([r["ok"] for r in rs], [True, True, False])
        with open(self.m.RUNS, encoding="utf-8") as f:
            raw = f.read()
        for secret in (KEY, "secret brief", "REPORT"):
            self.assertNotIn(secret, raw)


class View(Home):
    """spend_view(): the section's figures."""

    def rec(self, sid, limit="five_hour", reset=3600, since=-1800, cost0=10.0, cost=12.5, carried=0, spend=None):
        r = {"limit": limit, "resets_at": self.now + reset, "at": self.now - 5, "since": self.now + since,
             "cost0": cost0, "cost": cost, "carried": carried}
        if spend:
            r["spend"] = spend
        write(self.m.mode_path(sid), json.dumps(r))

    def add_run(self, ago, usd, tokens=100):
        os.makedirs(self.m.WORKER_DIR, exist_ok=True)
        with open(self.m.RUNS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": self.now - ago, "session": "w", "folder": "p", "cost_usd": usd,
                                "tokens": {"input": tokens, "output": 0, "cache_read": 0, "cache_write": 0},
                                "ok": True}) + "\n")

    def test_hidden_without_an_open_session_in_the_mode(self):
        self.assertIsNone(self.m.spend_view([SID], self.now))
        self.rec(SID2)
        self.assertIsNone(self.m.spend_view([SID], self.now), "only a closed session is in the mode")
        self.assertIsNotNone(self.m.spend_view([SID2], self.now))

    def test_sums(self):
        self.rec(SID, since=-1800, cost0=10.0, cost=12.5)                    # 2.50
        self.rec(SID2, since=-600, cost0=0.0, cost=0.4, carried=1.1)         # 1.50
        self.add_run(3600, 9.0)            # before the mode began: today only (if today)
        self.add_run(1000, 0.25, 400)
        self.add_run(100, 1.0, 600)
        v = self.m.spend_view([SID], self.now)
        self.assertAlmostEqual(v["extra"], 4.0)
        self.assertEqual(v["sinceAt"], self.now - 1800, "the earliest start")
        self.assertEqual(v["since"], self.m.when_text(self.now - 1800, self.now))
        self.assertEqual((v["credit"]["usd"], v["credit"]["runs"], v["credit"]["tokens"]), (1.25, 2, 1000))
        midnight = self.m.day_start(self.now)
        want = sum(u for ago, u in ((3600, 9.0), (1000, 0.25), (100, 1.0)) if self.now - ago >= midnight)
        self.assertAlmostEqual(v["today"]["usd"], want)
        self.assertEqual(v["limit"], "5-hour")
        self.assertIsNone(v["extraLeft"], "no spend_limit: what is left is not known")
        self.assertTrue(v["ready"])

    def test_the_latest_reset_names_the_limit(self):
        self.rec(SID, limit="five_hour", reset=3600)
        self.rec(SID2, limit="seven_day", reset=3 * 86400)
        v = self.m.spend_view([SID], self.now)
        self.assertEqual(v["limit"], "weekly")
        self.assertEqual(v["until"], time.strftime("%a %H:%M", time.localtime(self.now + 3 * 86400)))

    def test_left_only_from_spend_limit(self):
        self.rec(SID, spend={"used_usd": 12.0, "limit_usd": 50.0})
        v = self.m.spend_view([SID], self.now)
        self.assertEqual(v["extraLeft"], {"used": 12.0, "limit": 50.0, "left": 38.0})

    def test_no_cost_figure_is_none_not_zero(self):
        self.rec(SID, cost0=None, cost=None)
        self.assertIsNone(self.m.spend_view([SID], self.now)["extra"])

    def test_gone_when_the_mode_ends(self):
        self.rec(SID)
        self.assertIsNotNone(self.m.spend_view([SID], self.now))
        write(self.m.LIMITS_FILE, json.dumps({"five_hour": {"used_percentage": 3, "resets_at": self.now + 5 * 3600},
                                              "at": self.now}))
        self.assertIsNone(self.m.spend_view([SID], self.now), "a new window")
        os.remove(self.m.LIMITS_FILE)
        self.assertIsNone(self.m.spend_view([SID], self.now + 7200), "its reset passed")
        self.rec(SID)
        write(self.m.LOCAL_FILE, json.dumps({"work_on_api_credit": False}))
        self.assertIsNone(self.m.spend_view([SID], self.now), "the work on API credit setting off")


class Balances(View):
    """balance_view() through spend_view(): about what is left of a balance read from its page."""

    def bal(self, **kinds):
        write(self.m.LOCAL_FILE, json.dumps({"balances": kinds}))

    def iso(self, ts):
        import datetime
        return datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")

    def ledger_line(self, ago, usd):
        os.makedirs(self.m.WORKER_DIR, exist_ok=True)
        with open(self.m.LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": self.now - ago, "session": SID, "usd": usd}) + "\n")

    def test_unset_is_none(self):
        self.rec(SID)
        v = self.m.spend_view([SID], self.now)
        self.assertIsNone(v["usageLeft"])
        self.assertIsNone(v["creditLeft"])
        self.bal(api_credit={"amount": "lots", "at": self.iso(self.now)}, usage_credits={"amount": 5, "at": "yesterday"})
        v = self.m.spend_view([SID], self.now)
        self.assertEqual((v["usageLeft"], v["creditLeft"]), (None, None), "unreadable figures count as unset")

    def test_left_is_the_reading_less_what_was_logged_after_it(self):
        self.rec(SID)
        self.add_run(1000, 9.0)     # before the reading: already in it
        self.add_run(600, 1.25)
        self.add_run(100, 0.5)
        self.ledger_line(1000, 4.0)
        self.ledger_line(300, 0.75)
        self.bal(api_credit={"amount": 182.31, "at": self.iso(self.now - 800),
                             "grants": [{"name": "Purchased", "amount": 8.15}, {"name": "Max", "amount": 72.26, "of": 100}]},
                 usage_credits={"amount": 67.47, "at": self.iso(self.now - 800)})
        v = self.m.spend_view([SID], self.now)
        c, u = v["creditLeft"], v["usageLeft"]
        self.assertAlmostEqual(c["left"], 182.31 - 1.75)
        self.assertEqual((c["count"], c["amount"]), (2, 182.31))
        self.assertEqual(c["read"], self.m.when_text(int(self.now - 800), self.now))
        self.assertEqual([g["name"] for g in c["grants"]], ["Purchased", "Max"])
        self.assertAlmostEqual(u["left"], 67.47 - 0.75)
        self.assertNotIn("month", u, "no monthly limit kept")
        self.assertAlmostEqual(v["credit"]["usd"], 1.75 + 9.0 * (self.now - 1000 >= self.now - 1800),
                               msg="the spent-since figures stay as they were")

    def test_each_run_once_and_only_after_the_reading(self):
        self.rec(SID)
        at = int(self.now - 500)
        self.bal(api_credit={"amount": 10, "at": self.iso(at)})
        self.add_run(self.now - at, 3.0)  # logged in the very second it was read: already in the reading
        self.add_run(200, 1.0)
        v = self.m.spend_view([SID], self.now)
        self.assertAlmostEqual(v["creditLeft"]["left"], 9.0)
        self.assertAlmostEqual(v["credit"]["usd"], 4.0, msg="since 'since', each run counted once")
        self.add_run(100, 50.0)
        self.assertEqual(self.m.spend_view([SID], self.now)["creditLeft"]["left"], 0.0, "never below zero")

    def test_the_monthly_spend_limit(self):
        self.rec(SID)
        at = self.iso(self.now - 600)
        self.bal(usage_credits={"amount": 67.47, "at": at, "month": {"spent": 32.53, "limit": 40.0, "at": at}})
        self.ledger_line(300, 1.0)
        u = self.m.spend_view([SID], self.now)["usageLeft"]
        self.assertAlmostEqual(u["left"], 66.47)
        self.assertAlmostEqual(u["month"]["left"], 6.47)
        self.assertEqual(u["month"]["limit"], 40.0)
        # a later month: its spend starts from nothing, so only what was logged since its first day counts
        nxt = self.m.month_start(self.now) + 40 * 86400
        start = self.m.month_start(nxt)
        os.remove(self.m.LEDGER)
        self.ledger_line(self.now - (start + 3600), 2.0)
        self.ledger_line(self.now - (start - 3600), 5.0)
        self.assertAlmostEqual(self.m.balance_view(nxt, self.m.ledger(), lambda r: r["usd"], "usage_credits")
                               ["month"]["left"], 38.0)


# ---------- the panel's half, taken out of agent-panel.pyw by ast ----------
NAMES = ("SPEND_PAGES", "spend_on", "spend_of", "open_spend", "settings_rows", "set_setting", "ok", "err",
         "BALANCE_KINDS", "BALANCE_NAMES", "set_balance")


def panel(local, mod, saved):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]
    fake_ctypes = type("C", (), {"WinDLL": staticmethod(lambda name: type("U", (), {
        "AllowSetForegroundWindow": staticmethod(lambda pid: 1)})())})
    import datetime
    ns = {"os": os, "re": re, "time": time, "datetime": datetime, "ctypes": fake_ctypes, "local": lambda k: local.get(k),
          "credit_py": lambda: mod,
          "save_local": lambda k, v: (saved.__setitem__(k, v), local.__setitem__(k, v), True)[-1]}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class Panel(unittest.TestCase):
    def setUp(self):
        self.local, self.saved, self.calls = {}, {}, []
        mod = type("M", (), {"spend_view": staticmethod(lambda ids, now: self.calls.append(ids) or {"ids": ids})})
        self.p = panel(self.local, mod, self.saved)

    def test_spend_of_follows_the_flag_and_the_switch(self):
        self.assertIsNone(self.p["spend_of"]({}, 0), "no session with the flag")
        self.assertEqual(self.p["spend_of"]({SID: {}}, 0), {"ids": [SID]})
        self.local["spend_section"] = False
        self.assertIsNone(self.p["spend_of"]({SID: {}}, 0))
        self.assertEqual(self.calls, [[SID]])

    def test_the_pages(self):
        opened = []
        self.assertIsNone(self.p["open_spend"]("extra", opened.append))
        self.assertIsNone(self.p["open_spend"]("credit", opened.append))
        self.assertEqual(opened, ["https://claude.ai/settings/usage", "https://platform.claude.com/settings/billing"])
        self.assertTrue(self.p["open_spend"]("file:///c:/x", opened.append)["err"])

        def fail(url):
            raise OSError("no browser")
        r = self.p["open_spend"]("credit", fail)
        self.assertTrue(r["err"])
        self.assertIn("https://platform.claude.com/settings/billing", r["t"])

    def test_a_balance_typed_in(self):
        when = time.mktime((2026, 12, 5, 23, 10, 0, 0, 0, -1))
        self.local["balances"] = {"api_credit": {"amount": 182.31, "at": "x", "grants": [{"name": "Max", "amount": 1}]},
                                  "usage_credits": {"amount": 67.47, "at": "y",
                                                    "month": {"spent": 32.53, "limit": 40.0, "at": "y"}}}
        self.assertIsNone(self.p["set_balance"]("credit", "amount", "1,180.5", when))
        b = self.saved["balances"]
        self.assertEqual(b["api_credit"]["amount"], 1180.5)
        self.assertNotIn("grants", b["api_credit"], "the grants were read with the old figure")
        self.assertTrue(b["api_credit"]["at"].startswith("2026-12-05T23:10:00"))
        self.assertEqual(b["usage_credits"]["amount"], 67.47, "the other kind untouched")
        self.assertIsNone(self.p["set_balance"]("extra", "month", "7.00", when))
        m = self.saved["balances"]["usage_credits"]
        self.assertEqual(m["month"]["spent"], 33.0)
        self.assertEqual((m["month"]["limit"], m["amount"], m["at"]), (40.0, 67.47, "y"), "the balance keeps its reading")
        self.assertIsNone(self.p["set_balance"]("extra", "amount", "$66.10", when))
        self.assertEqual(self.saved["balances"]["usage_credits"]["month"]["spent"], 33.0, "the month kept")

    def test_a_balance_refused(self):
        for which, part, text, word in (("extra", "amount", "", "Type the amount"), ("extra", "amount", "12.345", "digits"),
                                        ("extra", "amount", "-3", "digits"), ("credit", "amount", "ten", "digits"),
                                        ("extra", "month", "5", "No monthly spend limit"),
                                        ("credit", "month", "5", "Only the two"), ("file", "amount", "5", "Only the two")):
            r = self.p["set_balance"](which, part, text)
            self.assertTrue(r and r["err"], (which, part, text))
            self.assertIn(word, r["t"])
        self.local["balances"] = {"usage_credits": {"month": {"spent": 1, "limit": 40, "at": "y"}}}
        r = self.p["set_balance"]("extra", "month", "40.01")
        self.assertIn("more than this month's $40.00 limit", r["t"])
        self.assertEqual(self.saved, {}, "nothing written")

    def test_the_setting_row_and_its_texts(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"label": "Show What Is Left of Usage Credits and API Credit"', src)
        self.assertIn('"Turns it off. No section; the worker\'s runs are still recorded."', src)
        self.assertIn('elif key == "spend_section":', src)
        self.assertIn('out["spend"] = spend_of(credit, now)', src)


# ---------- the page in headless Edge ----------
STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { (window.CALLS = window.CALLS || []).push([k, a]); return Promise.resolve(null); }})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  window.dispatchEvent(new Event("pywebviewready"));
  const base = {sessions: [], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500,
                claude: null, strip: true, reply: true, update: null, about: null};
  const spend = {limit: "5-hour", until: "14:00", since: "11:20", sinceAt: 0, extra: 3.4, extraLeft: null,
                 credit: {usd: 1.25, runs: 4, tokens: 1234567}, today: {usd: 2.1, runs: 6, tokens: 2000000},
                 ready: true, keyFile: "C:\\k.env", usageLeft: null, creditLeft: null};
  const left = {usageLeft: {left: 67.47, amount: 67.47, spent: 0, count: 0, read: "22:57", month: {left: 7.47, limit: 40}},
                creditLeft: {left: 182.31, amount: 182.31, spent: 0, count: 0, read: "22:58",
                             grants: [{name: "Purchased", amount: 8.15, of: null}, {name: "API credit (Max)", amount: 72.26, of: 100},
                                      {name: "API credit (Ultra)", amount: 101.88, of: 101.88}]}};
  const feed = s => app.update(Object.assign({}, base, {spend: s}));
  const el = document.getElementById("spend"), out = {top: document.body.classList.contains("top")};
  const row = k => el.querySelector(`.srow[data-k="${k}"]`);
  const box = e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
  const look = () => ({hidden: el.hidden, cls: el.className,
    text: el.innerText.replace(/\s+/g, " ").trim(),
    tips: [...el.querySelectorAll("[data-tip]")].map(e => [e.className || e.tagName, e.textContent, e.dataset.full, e.getAttribute("aria-label")]),
    box: [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight], anim: getComputedStyle(el).animationName,
    pos: getComputedStyle(el).position, foot: document.getElementById("foot").getBoundingClientRect().top,
    me: el.getBoundingClientRect().bottom, spendh: document.body.style.getPropertyValue("--spendh"),
    rows: el.querySelector(".srow") ? ["extra", "credit"].map(k => box(row(k))) : [],
    cursors: [...el.querySelectorAll(".amt, .lk")].map(e => getComputedStyle(e).cursor)});
  const key = (t, k) => t.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true}));
  feed(null);
  await wait(30);
  out.none = look();
  feed(spend);
  await wait(60);
  for (let i = 0; i < 100 && out.top && !document.body.style.getPropertyValue("--spendh"); i++) await wait(20);  // set on a frame
  out.shown = look();
  const lk = row("credit").querySelector(".lk");
  lk.focus();
  feed(Object.assign({}, spend, {extra: 3.9, credit: {usd: 1.75, runs: 5, tokens: 1300000}}));
  await wait(30);
  out.patched = look();
  out.focusKept = document.activeElement && document.activeElement.classList.contains("lk") &&
    document.activeElement.dataset.a === "credit";
  document.activeElement.click();
  row("extra").querySelector(".lk").click();
  await wait(30);
  out.calls = (window.CALLS || []).filter(c => c[0] === "spend_link");
  out.regions = (window.CALLS || []).filter(c => c[0] === "region");
  // the icon follows the last word on its line
  const nw = row("extra").querySelector(".nw");
  out.iconWithWord = Math.abs(nw.querySelector(".lk").getBoundingClientRect().bottom - nw.getBoundingClientRect().bottom) < 4;
  feed(Object.assign({}, spend, {extra: null, extraLeft: {used: 12, limit: 50, left: 38}, ready: false}));
  await wait(30);
  out.other = look();
  feed(Object.assign({}, spend, {extra: 1234.5}));
  await wait(30);
  out.big = look();
  feed(Object.assign({}, spend, left));
  await wait(30);
  out.left = look();
  // edit usage credits in place, measured at rest (the fade-in's scale would move every figure)
  el.style.animation = "none";
  await wait(20);
  const a = row("extra").querySelector('.amt[data-p="amount"]'), aBox = box(a), creditTop = box(row("credit"))[1];
  const rowH = box(row("extra"))[3];
  a.click();
  await wait(30);
  let f = row("extra").querySelector("input.ed");
  out.edit = {open: !!f, value: f && f.value, focus: document.activeElement === f, box: f && box(f), was: aBox,
              rowH: box(row("extra"))[3], wasRowH: rowH, creditTop: box(row("credit"))[1], wasCreditTop: creditTop,
              hint: row("extra").querySelector(".edh").textContent, label: f && f.getAttribute("aria-label"),
              font: f && [getComputedStyle(f).fontSize, getComputedStyle(f).fontFamily] + "",
              aFont: [getComputedStyle(row("credit").querySelector(".amt")).fontSize,
                      getComputedStyle(row("credit").querySelector(".amt")).fontFamily] + "",
              cursor: f && getComputedStyle(f).cursor};
  feed(Object.assign({}, spend, left, {creditLeft: Object.assign({}, left.creditLeft, {left: 181.0}),
                                       usageLeft: Object.assign({}, left.usageLeft, {left: 60})}));
  await wait(30);
  out.duringPush = {stillOpen: row("extra").querySelector("input.ed") === f, credit: row("credit").innerText.replace(/\s+/g, " ")};
  f.value = ""; f.setSelectionRange(0, 0);
  for (const c of "1234") { f.setRangeText(c, f.selectionStart, f.selectionEnd, "end"); f.dispatchEvent(new Event("input")); }
  out.grouped = f.value;
  key(f, ",");
  f.setRangeText("5", f.selectionStart, f.selectionEnd, "end"); f.dispatchEvent(new Event("input"));
  key(f, ",");  // a second point is not taken
  out.typed = f.value;
  key(f, "Enter");
  await wait(40);
  out.saved = {open: !!row("extra").querySelector("input.ed"), text: row("extra").innerText.replace(/\s+/g, " ").trim(),
               focus: document.activeElement && document.activeElement.dataset.p,
               calls: (window.CALLS || []).filter(c => c[0] === "set_balance")};
  // the month's amount: Esc puts it back and saves nothing
  row("extra").querySelector('.amt[data-p="month"]').click();
  await wait(20);
  f = row("extra").querySelector("input.ed");
  out.monthEdit = {value: f.value, label: f.getAttribute("aria-label"), others: [...row("extra").querySelectorAll(".sx span:not(.nw):not(.edh), .sx .amt, .sx .lk")]
    .filter(e => e.offsetParent !== null).map(e => e.textContent)};
  f.value = "1"; f.dispatchEvent(new Event("input"));
  key(f, "Escape");
  await wait(30);
  out.cancelled = {open: !!row("extra").querySelector("input.ed"), text: row("extra").innerText.replace(/\s+/g, " ").trim(),
                   calls: (window.CALLS || []).filter(c => c[0] === "set_balance").length, sectionOpen: !el.hidden};
  // the API credit's amount: empty is refused and the field stays
  row("credit").querySelector(".amt").click();
  await wait(20);
  f = row("credit").querySelector("input.ed");
  f.value = ""; f.dispatchEvent(new Event("input"));
  key(f, "Enter");
  await wait(30);
  out.refused = {open: row("credit").querySelector("input.ed") === f, bad: f.classList.contains("bad"),
                 hint: row("credit").querySelector(".edh").textContent,
                 calls: (window.CALLS || []).filter(c => c[0] === "set_balance").length};
  key(f, "Escape");
  await wait(20);
  feed(null);
  await wait(40);
  out.leaving = look();
  out.leavingStyle = [getComputedStyle(el).opacity, getComputedStyle(el).transitionDuration];
  await wait(250);
  out.gone = look();
  feed(spend);
  await wait(40);
  out.back = look();
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(dock):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 400)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-spendpage-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=5000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1",
                            "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


class Page:
    def test_hidden_until_a_session_works_on_api_credit(self):
        self.assertTrue(self.o["none"]["hidden"])

    def test_the_words_without_a_balance(self):
        s = self.o["shown"]
        self.assertFalse(s["hidden"])
        self.assertEqual(s["text"], "5-hour limit used up until 14:00 Usage credits: about $3.40 spent since 11:20 "
                                    "API credit: $1.25 spent since 11:20, $2.10 today")
        self.assertEqual(s["anim"], "rise", "it fades in")
        self.assertNotIn("See Balance", s["text"])
        self.assertEqual(s["text"].count("about"), 1, "the API credit's runs are Claude Code's own figures")

    def test_the_words_with_a_balance(self):
        self.assertIn("Usage credits: about $67.47 left · $7.47 of this month's $40 limit left API credit: about $182.31 left",
                      self.o["left"]["text"])

    def test_tooltips(self):
        tips = {(t[0], t[1]): t for t in self.o["shown"]["tips"]}
        self.assertTrue(tips[("amt", "3.40")][2].startswith("About: what the sessions on extra usage cost"))
        self.assertIn("Click to type the usage credits the page shows", tips[("amt", "3.40")][2])
        self.assertIn("4 runs by cp-worker since 11:20 (1,234,567 tokens), 6 runs today", tips[("amt", "1.25")][2])
        links = [t for t in self.o["shown"]["tips"] if t[0] == "lk"]
        self.assertEqual([(l[2], l[3]) for l in links], [("Open the usage credits page",) * 2, ("Open the API credit page",) * 2])
        left = {t[1]: t[2] for t in self.o["left"]["tips"] if t[0] == "amt"}
        self.assertTrue(left["67.47"].startswith("About: $67.47 as read on the usage credits page at 22:57, less $0.00"))
        self.assertIn("this month's $40.00 spend limit", left["7.47"])
        self.assertIn("as read on the API credit page at 22:58 (Purchased $8.15, API credit (Max) $72.26 of $100.00, "
                      "API credit (Ultra) $101.88), less 0 runs by cp-worker since ($0.00)", left["182.31"])

    def test_every_control_looks_clickable(self):
        self.assertTrue(self.o["shown"]["cursors"])
        self.assertEqual(set(self.o["shown"]["cursors"]), {"pointer"})
        self.assertEqual(self.o["edit"]["cursor"], "text", "the field being edited keeps the writing cursor")

    def test_the_link_icon_opens_its_page(self):
        self.assertEqual(self.o["calls"], [["spend_link", ["credit"]], ["spend_link", ["extra"]]])
        self.assertTrue(self.o["iconWithWord"], "the icon after the last word, on its line")

    def test_patched_in_place(self):
        self.assertIn("about $3.90", self.o["patched"]["text"])
        self.assertIn("$1.75 spent since 11:20", self.o["patched"]["text"])
        self.assertTrue(self.o["focusKept"], "the keyboard stays on the link icon")

    def test_no_figure_left_and_no_key(self):
        t = self.o["other"]["text"]
        self.assertIn("Usage credits: no figure yet spent since 11:20, $38.00 of $50.00 left", t)
        self.assertIn("API credit: not used, no API key", t)
        tip = [x[2] for x in self.o["other"]["tips"] if x[1] == "not used, no API key"][0]
        self.assertIn("C:\\k.env", tip)
        self.assertIn("about $1,234.50", self.o["big"]["text"])

    def test_edited_in_place(self):
        e = self.o["edit"]
        self.assertTrue(e["open"] and e["focus"])
        self.assertEqual(e["value"], "67.47")
        self.assertEqual(e["box"][0], e["was"][0], "the field takes the amount's place")
        self.assertLessEqual(abs(e["box"][1] - e["was"][1]), 1, "within the rounding of a fractional position")
        self.assertGreaterEqual(e["box"][2], e["was"][2])
        self.assertEqual(e["rowH"], e["wasRowH"], "the line keeps its height")
        self.assertEqual(e["creditTop"], e["wasCreditTop"], "nothing under it moves")
        self.assertEqual(e["hint"], "Enter to save · Esc to cancel")
        self.assertEqual(e["label"], "Usage credits left, in dollars")
        self.assertEqual(e["font"], e["aFont"], "the same type as the amount")

    def test_a_push_leaves_the_field_alone(self):
        self.assertTrue(self.o["duringPush"]["stillOpen"])
        self.assertIn("about $181.00 left", self.o["duringPush"]["credit"], "the other line still follows")

    def test_typed_grouped_and_saved(self):
        self.assertEqual(self.o["grouped"], "1,234")
        self.assertEqual(self.o["typed"], "1,234.5", "the comma key types the point, once")
        s = self.o["saved"]
        self.assertFalse(s["open"])
        self.assertEqual(s["calls"], [["set_balance", ["extra", "amount", "1234.5"]]])
        self.assertTrue(s["text"].startswith("Usage credits: about $1,234.50 left · $7.47 of this month's $40 limit left"))
        self.assertEqual(s["focus"], "amount", "the keyboard back on the amount")

    def test_esc_puts_it_back(self):
        m = self.o["monthEdit"]
        self.assertEqual((m["value"], m["label"]), ("7.47", "Left of this month's spend limit, in dollars"))
        self.assertEqual(m["others"], ["Usage credits: about $", "1,234.50", " left · ", "$"],
                         "what follows the field gives way to the hint")
        c = self.o["cancelled"]
        self.assertFalse(c["open"])
        self.assertIn("$7.47 of this month's", c["text"])
        self.assertEqual(c["calls"], 1, "nothing more saved")
        self.assertTrue(c["sectionOpen"], "Esc in the field touches nothing else")

    def test_empty_is_refused(self):
        r = self.o["refused"]
        self.assertTrue(r["open"] and r["bad"])
        self.assertEqual(r["hint"], "Type the amount the page shows.")
        self.assertEqual(r["calls"], 1)

    def test_leaves_fading_then_hidden_and_comes_back(self):
        self.assertIn("going", self.o["leaving"]["cls"])
        self.assertTrue(self.o["gone"]["hidden"])
        self.assertFalse(self.o["back"]["hidden"])
        self.assertNotIn("going", self.o["back"]["cls"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class RightDock(Page, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page("right")

    def test_above_status(self):
        s = self.o["shown"]
        self.assertFalse(self.o["top"])
        self.assertLessEqual(s["me"], s["foot"], "the section ends above the row holding Status")
        self.assertEqual(s["pos"], "static")


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TopDock(Page, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page("top")

    def test_under_the_strip(self):
        s = self.o["shown"]
        self.assertTrue(self.o["top"])
        self.assertEqual(s["pos"], "fixed")
        self.assertEqual(s["box"][2], 360)
        self.assertTrue(s["spendh"].endswith("px") and s["spendh"] != "0px", "a message floats under it")
        rects = [r for c in self.o["regions"] for r in c[1][0]]
        self.assertIn(s["box"], [r[:4] for r in rects], "in the window's region, so it can be seen and clicked")


if __name__ == "__main__":
    unittest.main(verbosity=1)
