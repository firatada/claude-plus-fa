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
#     Settings row and its texts, See Balance's two pages;
#   - the page in headless Edge, on both docks: the section above Status with "about" on extra usage only, the
#     numbers as digits, See Balance at each row's end with its tooltip, its words patched in place, gone when the
#     mode ends (fading while its height closes), on top under the strip and in the window's region.
# Run: python -I tools/test-spend.py
# Nothing is spent and nothing real is touched: every profile is a temp folder (claude-plus-test-...), the key is
# made up, and `claude` is a fake .cmd first on PATH.
import ast, html, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "sk-ant-api03-TESTKEY-not-a-real-key-0123456789"
SID, SID2 = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"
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

    def worker(self, brief):
        env = profile_env(self.home)
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "cp-worker.py")], input=brief.encode(),
                           cwd=self.project, env=env, capture_output=True, timeout=120)
        return r.returncode

    def test_runs_recorded_without_key_brief_or_report(self):
        self.assertEqual(self.worker("COST 0.80 1000 200 secret brief words"), 0)
        session = self.m.workers()[self.m.folder_key(self.project)]["session"]
        # Claude Code writes the run's cost-state into the worker's transcript; the next run resumes from it
        write(os.path.join(self.m.PROJECTS, "C--project-one", session + ".jsonl"), json.dumps(
            {"type": "cost-state", "sessionId": session, "totalCostUSD": 0.80,
             "modelUsage": {"claude-opus-5-5": {"inputTokens": 1000, "outputTokens": 200,
                                                "cacheReadInputTokens": 1000, "cacheCreationInputTokens": 10}}}) + "\n")
        self.assertEqual(self.worker("COST 1.30 1500 260 more"), 0)
        self.assertEqual(self.worker("COST 1.50 1600 270 FAIL"), 1)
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


# ---------- the panel's half, taken out of agent-panel.pyw by ast ----------
NAMES = ("SPEND_PAGES", "spend_on", "spend_of", "open_spend", "settings_rows", "set_setting", "ok", "err")


def panel(local, mod, saved):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]
    fake_ctypes = type("C", (), {"WinDLL": staticmethod(lambda name: type("U", (), {
        "AllowSetForegroundWindow": staticmethod(lambda pid: 1)})())})
    ns = {"os": os, "ctypes": fake_ctypes, "local": lambda k: local.get(k), "credit_py": lambda: mod,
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

    def test_the_setting_row_and_its_texts(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"label": "Show What Extra Usage and API Credit Spend"', src)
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
                 ready: true, keyFile: "C:\\k.env"};
  const feed = s => app.update(Object.assign({}, base, {spend: s}));
  const el = document.getElementById("spend"), out = {top: document.body.classList.contains("top")};
  const look = () => ({hidden: el.hidden, cls: el.className,
    text: el.innerText.replace(/\s+/g, " ").replace(/\s*·\s*/g, " · ").trim(),
    tips: [...el.querySelectorAll("[data-tip]")].map(e => [e.tagName, e.textContent, e.dataset.full]),
    box: [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight], anim: getComputedStyle(el).animationName,
    pos: getComputedStyle(el).position, foot: document.getElementById("foot").getBoundingClientRect().top,
    me: el.getBoundingClientRect().bottom, spendh: document.body.style.getPropertyValue("--spendh")});
  feed(null);
  await wait(30);
  out.none = look();
  feed(spend);
  await wait(60);
  out.shown = look();
  const btn = el.querySelector('.ub[data-a="credit"]');
  btn.focus();
  feed(Object.assign({}, spend, {extra: 3.9, credit: {usd: 1.75, runs: 5, tokens: 1300000}}));
  await wait(30);
  out.patched = look();
  out.sameButton = el.querySelector('.ub[data-a="credit"]') === btn && document.activeElement === btn;
  btn.click();
  await wait(30);
  out.calls = window.CALLS || [];
  feed(Object.assign({}, spend, {extra: null, extraLeft: {used: 12, limit: 50, left: 38}, ready: false}));
  await wait(30);
  out.other = look();
  feed(Object.assign({}, spend, {extra: 1234.5}));
  await wait(30);
  out.big = look();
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
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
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

    def test_the_words(self):
        s = self.o["shown"]
        self.assertFalse(s["hidden"])
        self.assertEqual(s["text"], "5-hour limit used up until 14:00 Extra usage: about $3.40 since 11:20 · "
                                    "See Balance API credit: $1.25 since 11:20, $2.10 today · See Balance")
        self.assertEqual(s["anim"], "rise", "it fades in")

    def test_about_only_on_extra_usage(self):
        t = self.o["shown"]["text"]
        self.assertEqual(t.count("about"), 1)
        self.assertLess(t.index("about"), t.index("API credit"))

    def test_tooltips(self):
        tips = {(t[0], t[1].split(":")[0]): t[2] for t in self.o["shown"]["tips"]}
        self.assertTrue(tips[("SPAN", "Extra usage")].startswith("About: what the sessions on extra usage cost"))
        self.assertIn("4 runs by cp-worker since 11:20 (1,234,567 tokens), 6 runs today", tips[("SPAN", "API credit")])
        buttons = [t for t in self.o["shown"]["tips"] if t[0] == "BUTTON"]
        self.assertEqual([b[1] for b in buttons], ["See Balance", "See Balance"])
        self.assertIn("claude.ai", buttons[0][2])
        self.assertIn("platform.claude.com", buttons[1][2])

    def test_patched_in_place(self):
        self.assertIn("about $3.90", self.o["patched"]["text"])
        self.assertIn("$1.75 since 11:20", self.o["patched"]["text"])
        self.assertTrue(self.o["sameButton"], "the button and the keyboard on it stay")
        self.assertEqual([c for c in self.o["calls"] if c[0] == "spend_link"], [["spend_link", ["credit"]]])

    def test_no_figure_left_and_no_key(self):
        t = self.o["other"]["text"]
        self.assertIn("Extra usage: no figure yet since 11:20, $38.00 of $50.00 left", t)
        self.assertIn("API credit: not used, no API key", t)
        tip = [x[2] for x in self.o["other"]["tips"] if x[1].startswith("API credit")][0]
        self.assertIn("C:\\k.env", tip)
        self.assertIn("about $1,234.50", self.o["big"]["text"])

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
        rects = [r for c in self.o["calls"] if c[0] == "region" for r in c[1][0]]
        self.assertIn(s["box"], [r[:4] for r in rects], "in the window's region, so it can be seen and clicked")


if __name__ == "__main__":
    unittest.main(verbosity=1)
