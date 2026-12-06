# Unit tests for Opus lead and the commands that come with claude-plus:
#   - cp-opus-lead on|off (cp-worker.py --opus-lead): the calling session found by CLAUDE_CODE_SESSION_ID, else by
#     CLAUDE_PID's session file; the mark written with where the transcript stood; on twice keeps the first mark;
#     off removes it; no session or a wrong argument: one line and exit 2; both shims (cmd, Git Bash);
#   - the hook's words: Opus lead alone, work on API credit alone, both (the API credit winning for where the work
#     runs), nothing for Claude Code's own messages or on a gateway; the reminder under 80 words;
#   - which model did the work (model_view()): the session's own turns after the mark only, one per message id (Claude
#     Code writes a line per content block), <synthetic> left out, its subagents, a claude -p run it started (its
#     older turns from before the mark left out), read on incrementally; model names;
#   - the panel: lead_of() tags marked sessions, adds a child run's session to the mark, counts open ones only;
#   - the page in node: the card's tag words and label, the section's model lines;
#   - install's put_skills() and uninstall's remove_skills() on a temp home: written fresh, a copy the user changed
#     kept on reinstall and on uninstall, a file that was there before (never written by claude-plus) kept, an older
#     shipped copy updated; the shipped opus-lead-fa matches the maintainer's own copy when it is on this PC.
# Run: python -I tools/test-opus-lead.py
# Nothing real is touched: every profile is a temp folder (claude-plus-test-...), transcripts are made up.
import ast, contextlib, importlib.util, io, json, os, shutil, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SID = "aaaaaaaa-1111-2222-3333-444444444444"
KID = "bbbbbbbb-1111-2222-3333-444444444444"


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="") as f:
        f.write(text)


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int((t % 1) * 1000)


def turn(t, mid, model, tokens=(10, 5, 100, 20), blocks=1):
    """One API turn as Claude Code writes it: a line per content block, the same id and usage on each."""
    u = dict(zip(("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"), tokens))
    return "".join(json.dumps({"type": "assistant", "timestamp": iso(t), "message": {
        "id": mid, "model": model, "usage": u, "content": [{"type": "text", "text": "x"}]}}) + "\n"
        for _ in range(blocks))


def load(home):
    spec = importlib.util.spec_from_file_location("cp_worker", os.path.join(ROOT, "cp-worker.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.HOME = home
    m.STATE = os.path.join(home, ".claude", "state", "context")
    m.LIMITS_FILE = os.path.join(m.STATE, "rate_limits.json")
    m.RETURN_DIR = os.path.join(home, ".claude", "state", "glm-return")
    m.LOCAL_FILE = os.path.join(home, ".claude", "claude-plus.local.json")
    m.SESSIONS = os.path.join(home, ".claude", "sessions")
    m.PROJECTS = os.path.join(home, ".claude", "projects")
    return m


class Home(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-lead-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.m = load(self.home)
        self.proj = os.path.join(self.m.PROJECTS, "C--work-app")
        self.main = os.path.join(self.proj, SID + ".jsonl")

    def run_cmd(self, args, env):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.m.opus_lead(args, env=env)
        return code, out.getvalue(), err.getvalue()


class Command(Home):
    def test_on_off_by_the_session_id(self):
        write(self.main, turn(time.time() - 60, "m0", "claude-opus-5-5"))
        size = os.path.getsize(self.main)
        code, out, _ = self.run_cmd(["on"], {"CLAUDE_CODE_SESSION_ID": SID})
        self.assertEqual((code, out), (0, "Opus lead is on for this session; /opus-lead-fa off ends it.\n"))
        mark = self.m.lead(SID)
        self.assertEqual((mark["transcript"], mark["from"], mark["kids"]), (self.main, size, []))
        at = mark["at"]
        code, out, _ = self.run_cmd(["on"], {"CLAUDE_CODE_SESSION_ID": SID})
        self.assertEqual(out, "Opus lead is already on for this session.\n")
        self.assertEqual(self.m.lead(SID)["at"], at, "a second on keeps the first mark")
        self.assertEqual(self.run_cmd(["off"], {"CLAUDE_CODE_SESSION_ID": SID})[:2],
                         (0, "Opus lead is off for this session.\n"))
        self.assertIsNone(self.m.lead(SID))
        self.assertEqual(self.run_cmd(["off"], {"CLAUDE_CODE_SESSION_ID": SID})[0], 0, "off twice is fine")

    def test_by_claude_pid(self):
        write(os.path.join(self.m.SESSIONS, "4242.json"), json.dumps({"pid": 4242, "sessionId": SID}))
        self.assertEqual(self.run_cmd(["on"], {"CLAUDE_PID": "4242"})[0], 0)
        self.assertIsNotNone(self.m.lead(SID))
        self.assertIsNone(self.m.lead(SID)["transcript"], "no transcript yet: counted from its start once found")

    def test_no_session_and_usage(self):
        code, out, err = self.run_cmd(["on"], {})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no Claude Code session found", err)
        self.assertEqual(self.run_cmd(["maybe"], {"CLAUDE_CODE_SESSION_ID": SID})[0], 2)
        self.assertEqual(self.run_cmd([], {"CLAUDE_CODE_SESSION_ID": SID})[0], 2)
        self.assertEqual(os.listdir(self.home), [], "nothing written")

    def test_shims(self):
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks)
        shutil.copy2(os.path.join(ROOT, "cp-worker.py"), hooks)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(USERPROFILE=self.home, HOME=self.home, CLAUDE_CODE_SESSION_ID=SID)
        r = subprocess.run(["cmd", "/c", os.path.join(ROOT, "cp-opus-lead.cmd"), "on"], capture_output=True,
                           encoding="utf-8", env=env)
        self.assertEqual((r.returncode, r.stdout), (0, "Opus lead is on for this session; /opus-lead-fa off ends it.\n"))
        self.assertTrue(os.path.exists(os.path.join(self.m.STATE, SID + ".lead.json")))
        bash = shutil.which("bash") or r"C:\Program Files\Git\bin\bash.exe"
        if not os.path.exists(bash) or "system32" in bash.lower():
            self.skipTest("no Git Bash")
        env["HOME"] = "/" + self.home[0].lower() + self.home[2:].replace("\\", "/")
        r = subprocess.run([bash, os.path.join(ROOT, "cp-opus-lead").replace("\\", "/"), "off"], capture_output=True,
                           encoding="utf-8", env=env)
        self.assertEqual((r.returncode, r.stdout), (0, "Opus lead is off for this session.\n"))
        self.assertFalse(os.path.exists(os.path.join(self.m.STATE, SID + ".lead.json")))
        with open(os.path.join(ROOT, "cp-opus-lead"), "rb") as f:
            self.assertNotIn(b"\r", f.read(), "the Git Bash shim keeps LF line ends")


class Hook(Home):
    def setUp(self):
        super().setUp()
        self.m.key_found = lambda: (True, "k.env")

    def credit(self):
        write(self.m.mode_path(SID), json.dumps({"limit": "five_hour", "resets_at": time.time() + 3600,
                                                 "at": time.time()}))

    def lead(self):
        write(self.m.lead_path(SID), json.dumps({"at": time.time(), "transcript": None, "from": 0, "kids": []}))

    def test_words(self):
        self.assertEqual(self.m.hook_text(SID, "hi", env={}), "", "neither mode")
        self.lead()
        self.assertEqual(self.m.hook_text(SID, "hi", env={}), self.m.LEAD)
        self.assertLess(len(self.m.LEAD.split()), 80)
        for words in ("Opus lead", "Sonnet 5.5", 'model "sonnet"', "claude -p --model claude-sonnet-5-5",
                      "A handful of tool calls stays here", "Haiku 5.5 only when the user names it"):
            self.assertIn(words, self.m.LEAD)
        self.credit()
        both = self.m.hook_text(SID, "hi", env={})
        self.assertEqual(both, "\n\n".join([self.m.steer_text(self.m.mode(SID)), self.m.LEAD, self.m.BOTH]))
        self.assertIn("work on API credit wins", self.m.BOTH)
        os.remove(self.m.lead_path(SID))
        self.assertEqual(self.m.hook_text(SID, "hi", env={}), self.m.steer_text(self.m.mode(SID)), "credit alone")

    def test_silent(self):
        self.lead()
        self.credit()
        for p in ("<task-notification>x", " <system-reminder>x", "Keep-alive from claude-plus"):
            self.assertEqual(self.m.hook_text(SID, p, env={}), "", p)
        self.assertEqual(self.m.hook_text(SID, "hi", env={"ANTHROPIC_BASE_URL": "https://api.z.ai"}), "", "GLM")
        self.assertEqual(self.m.hook_text(SID, "hi", env={"ANTHROPIC_API_KEY": "sk-x"}), self.m.LEAD,
                         "on an API key Opus lead still holds, the API credit mode does not")

    def test_hook_prints_json(self):
        self.lead()
        r = subprocess.run([sys.executable, "-I", "-c", (
            "import importlib.util,sys,io;s=importlib.util.spec_from_file_location('c',sys.argv[1]);"
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m.STATE=sys.argv[2];m.mode=lambda s:None;"
            "m.hook()"), os.path.join(ROOT, "cp-worker.py"), self.m.STATE],
            input=json.dumps({"session_id": SID, "prompt": "go"}), capture_output=True, encoding="utf-8",
            env={k: v for k, v in os.environ.items() if not k.upper().startswith("ANTHROPIC")})
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["additionalContext"]), ("UserPromptSubmit", self.m.LEAD))


class Models(Home):
    def test_count(self):
        t0 = time.time() - 600
        write(self.main, turn(t0, "before", "claude-opus-5-5"))  # before the mark: not counted
        mark = {"at": t0 + 100, "transcript": self.main, "from": os.path.getsize(self.main), "kids": [KID]}
        write(self.main, turn(t0 + 200, "o1", "claude-opus-5-5", blocks=3) + turn(t0 + 210, "s0", "<synthetic>") +
              turn(t0 + 220, "o2", "claude-opus-5-5"), "a")
        agent = os.path.join(self.proj, SID, "subagents", "agent-a1.jsonl")
        write(agent, turn(t0 + 230, "a1", "claude-sonnet-5-5", (1, 1, 1, 1)) + turn(t0 + 240, "a2",
              "claude-sonnet-5-5", (1, 1, 1, 1), blocks=2))
        kid = os.path.join(self.m.PROJECTS, "C--other", KID + ".jsonl")
        write(kid, turn(t0 - 3600, "k0", "claude-sonnet-5-5") + turn(t0 + 250, "k1", "claude-sonnet-5-5"))
        v = self.m.model_view({SID: mark}, now=t0 + 300)
        self.assertEqual(v["sessions"], 1)
        got = {r["name"]: (r["turns"], r["tokens"]) for r in v["models"]}
        self.assertEqual(got, {"Opus 5.5": (2, 270), "Sonnet 5.5": (3, 8 + 135)})
        self.assertEqual([r["name"] for r in v["models"]], ["Opus 5.5", "Sonnet 5.5"], "most tokens first")
        # read on: only what was added counts, once
        write(self.main, turn(t0 + 260, "o3", "claude-opus-5-5"), "a")
        with open(self.main, "a", encoding="utf-8") as f:
            f.write('{"type": "assistant", "timestamp"')  # a line still being written
        got = {r["name"]: r["turns"] for r in self.m.model_view({SID: mark}, now=t0 + 300)["models"]}
        self.assertEqual(got, {"Opus 5.5": 3, "Sonnet 5.5": 3})
        self.assertIsNone(self.m.model_view({}))

    def test_names(self):
        for mid, name in (("claude-opus-5-5", "Opus 5.5"), ("claude-sonnet-5-5", "Sonnet 5.5"),
                          ("claude-haiku-4-5-20251001", "Haiku 4.5"), ("claude-fable-5-2", "Fable 5.2"),
                          ("claude-opus-4", "Opus 4"), ("glm-4.7", "glm-4.7")):
            self.assertEqual(self.m.model_name(mid), name)

    def test_kids_added_once(self):
        write(self.m.lead_path(SID), json.dumps({"at": 1, "transcript": None, "from": 0, "kids": []}))
        self.assertTrue(self.m.lead_kids(SID, [KID, SID, ""]))
        self.assertFalse(self.m.lead_kids(SID, [KID]))
        self.assertEqual(self.m.lead(SID)["kids"], [KID])
        self.assertFalse(self.m.lead_kids("none", [KID]), "an unmarked session gets no mark")


def pyw(*names):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    ns = {"os": os, "json": json, "time": time}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class Panel(Home):
    def test_lead_of(self):
        t0 = time.time() - 600
        write(self.main, turn(t0 + 200, "o1", "claude-opus-5-5"))
        write(self.m.lead_path(SID), json.dumps({"at": t0, "transcript": self.main, "from": 0, "kids": []}))
        write(self.m.lead_path("closed"), json.dumps({"at": t0, "transcript": None, "from": 0, "kids": []}))
        ns = pyw("lead_of")
        ns["credit_py"] = lambda: self.m
        sessions = [{"id": SID, "status": "idle", "bg": [{"kind": "run", "sid": KID}, {"kind": "agent"}]},
                    {"id": "closed", "status": None}, {"id": "plain", "status": "busy"}]
        leads, models = ns["lead_of"](sessions, time.time())
        self.assertEqual(leads, {SID, "closed"}, "every marked card gets the tag, closed too")
        self.assertEqual(self.m.lead(SID)["kids"], [KID], "the child run's session is kept on the mark")
        self.assertEqual((models["sessions"], models["models"][0]["name"], models["models"][0]["turns"]),
                         (1, "Opus 5.5", 1), "only the open marked session is counted")
        os.remove(self.m.lead_path(SID))
        self.assertEqual(ns["lead_of"](sessions, time.time())[1], None, "no open marked session: no lines")
        ns["credit_py"] = lambda: None
        self.assertEqual(ns["lead_of"](sessions, time.time()), (set(), None))


class Page(unittest.TestCase):
    def test_words(self):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        kt = page[page.index("const kTokens"):page.index("// A keep-alive's words")]
        mh = page[page.index("const turnsSaid"):page.index("function drawSpend()")]
        ls = page[page.index("const LEAD_SAID"):page.index("// the flags' tooltip while")]
        code = "const esc = s => String(s);\n" + kt + ls + mh + r'''
console.log(JSON.stringify({
  one: modelHtml({sessions: 1, since: "14:02", models: [
    {name: "Opus 5.5", turns: 42, tokens: 1234567}, {name: "Sonnet 5.5", turns: 1, tokens: 812}]}),
  two: modelHtml({sessions: 2, since: "14:02", models: []}), said: LEAD_SAID}));'''
        r = json.loads(subprocess.run(["node", "-e", code], capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn('<div class="sh">Opus lead since 14:02</div>', r["one"])
        self.assertIn(">Opus 5.5: 42 turns, 1.2M tokens</span>", r["one"])
        self.assertIn(">Sonnet 5.5: 1 turn, 812 tokens</span>", r["one"])
        self.assertIn("Opus lead in 2 sessions since 14:02", r["two"])
        self.assertIn("No turns yet", r["two"])
        self.assertEqual(r["said"], "Opus lead: Claude here keeps the conversation and the decisions, and hands heavy "
                                    "jobs to Sonnet 5.5 workers. /opus-lead-fa off ends it.")
        for marker in ('<span class="lead" data-tip hidden>Opus lead</span>', 's.lead ? "Opus lead" : ""',
                       "ld.hidden = !s.lead", 'body.top #list .lead'):
            self.assertIn(marker, page)


class Skills(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-skills-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.ins = self.module("install.py")
        self.ins.HOME = self.home
        self.ins.SKILLS_RECORD = os.path.join(self.home, ".claude", "state", "skills.json")
        self.un = self.module("uninstall.py")
        self.un.SKILLS = os.path.join(self.home, ".claude", "skills")
        self.un.SKILLS_RECORD = self.ins.SKILLS_RECORD
        self.dest = {n: os.path.join(self.home, ".claude", "skills", n, "SKILL.md")
                     for n in ("save-context-fa", "opus-lead-fa")}
        self.src = {n: os.path.join(ROOT, "skills", n, "SKILL.md") for n in self.dest}

    @staticmethod
    def module(name):
        spec = importlib.util.spec_from_file_location(name[:-3], os.path.join(ROOT, name))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def put(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.ins.put_skills()
        return out.getvalue()

    def remove(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.un.remove_skills()
        return out.getvalue()

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def test_fresh_edited_kept_updated_removed(self):
        self.put()
        for n in self.dest:
            self.assertEqual(self.read(self.dest[n]), self.read(self.src[n]), n)
        # the user changes one; a reinstall keeps it and says so
        write(self.dest["save-context-fa"], "my own steps\n")
        out = self.put()
        self.assertIn("kept    your own %s" % self.dest["save-context-fa"], out)
        self.assertNotIn("copied  save-context-fa", out, "a kept skill is not said to be copied")
        self.assertEqual(self.read(self.dest["save-context-fa"]), b"my own steps\n")
        self.assertEqual(self.read(self.dest["opus-lead-fa"]), self.read(self.src["opus-lead-fa"]))
        # an older shipped text (one claude-plus wrote) is replaced by the new one
        with open(self.ins.SKILLS_RECORD, encoding="utf-8") as f:
            rec = json.load(f)
        write(self.dest["opus-lead-fa"], "older release\n")
        rec["opus-lead-fa/SKILL.md"].insert(0, self.ins.digest(self.dest["opus-lead-fa"]))
        write(self.ins.SKILLS_RECORD, json.dumps(rec))
        self.assertNotIn("opus-lead-fa", self.put().replace("copied  opus-lead-fa", ""))
        self.assertEqual(self.read(self.dest["opus-lead-fa"]), self.read(self.src["opus-lead-fa"]))
        # uninstall removes what is still ours, keeps the changed one
        out = self.remove()
        self.assertFalse(os.path.exists(os.path.dirname(self.dest["opus-lead-fa"])))
        self.assertIn("kept    %s (you changed it)" % self.dest["save-context-fa"], out)
        self.assertEqual(self.read(self.dest["save-context-fa"]), b"my own steps\n")
        self.assertFalse(os.path.exists(self.ins.SKILLS_RECORD))
        self.assertEqual(self.remove(), "", "a second uninstall finds nothing")

    def test_a_copy_there_before_is_kept(self):
        """A skill of that name the user already had (never written by claude-plus) stays as it is."""
        write(self.dest["save-context-fa"], "the maintainer's own steps\n")
        self.assertIn("kept    your own", self.put())
        self.assertEqual(self.read(self.dest["save-context-fa"]), b"the maintainer's own steps\n")
        self.remove()
        self.assertEqual(self.read(self.dest["save-context-fa"]), b"the maintainer's own steps\n")

    def test_shipped_texts(self):
        save = self.read(self.src["save-context-fa"]).decode("utf-8")
        self.assertIn("name: save-context-fa", save)
        self.assertNotIn("firat", save.lower(), "the shipped copy names no one's own path")
        self.assertNotIn("mindmap", save)
        self.assertIn("context-warning steps of the user's own setup", save)
        mine = os.path.join(os.path.expanduser("~"), ".claude", "skills", "opus-lead-fa", "SKILL.md")
        if os.path.exists(mine):  # read only: the shipped copy is the maintainer's, word for word
            self.assertEqual(self.read(self.src["opus-lead-fa"]), self.read(mine))
        for n in self.src:
            self.assertNotIn(b"\r", self.read(self.src[n]), "LF, as Claude Code writes skills")


if __name__ == "__main__":
    unittest.main(verbosity=1)
