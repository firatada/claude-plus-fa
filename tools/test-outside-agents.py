# Unit tests for the outside agent a session waits on (agent-panel.pyw outside_agents(), agent_of(), job_session();
# agent-panel.html agentsSaid() and the card's look): fake process trees, fake creation times and fake command lines,
# so no process is started or read. The .pyw is never imported (that would trip its one-instance mutex): the
# functions are taken from it by ast. The page's half runs in node.
# Run: python -I tools/test-outside-agents.py
import ast, datetime, glob, json, os, re, shutil, subprocess, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
FT_EPOCH = 116444736000000000
FT = lambda unix: int(unix * 1e7) + FT_EPOCH
COMPANION = r"C:\Users\u\.claude\plugins\cache\openai-codex\codex\1.0.6\scripts\codex-companion.mjs"
BROKER = r"C:\Users\u\.claude\plugins\cache\openai-codex\codex\1.0.6\scripts\app-server-broker.mjs"
CODEX_JS = r"C:\Users\u\AppData\Roaming\npm/node_modules/@openai/codex/bin/codex.js"
GEMINI_JS = r"C:\Users\u\AppData\Roaming\npm\node_modules\@google\gemini-cli\dist\index.js"


def pyw(*names, cls_methods=()):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    for c in tree.body:
        if isinstance(c, ast.ClassDef):
            keep += [m for m in c.body if isinstance(m, ast.FunctionDef) and m.name in cls_methods]
    ns = {"os": os, "re": re, "json": json, "glob": glob, "time": time, "FT_EPOCH": FT_EPOCH}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class Tree:
    """A fake process table: pid -> (parent, exe, start in unix seconds, command line)."""

    def __init__(self, procs, jobs=()):
        self.p = procs
        self.ns = pyw("AGENT_IMAGES", "AGENT_SCRIPTS", "COMPANION_WORK", "SCRIPT_HOSTS", "agent_of", "job_session",
                      "outside_agents")
        self.ns["born"] = lambda pid: FT(self.p[pid][2]) if pid in self.p else None
        self.ns["command_line"] = lambda pid: self.p[pid][3]
        self.read = []
        real = self.ns["command_line"]
        self.ns["command_line"] = lambda pid: (self.read.append(pid), real(pid))[1]
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-agents-")
        jd = os.path.join(self.dir, "data", "codex-openai-codex", "state", "ws-1", "jobs")
        os.makedirs(jd)
        for job, sid in jobs:
            with open(os.path.join(jd, job + ".json"), "w", encoding="utf-8") as f:
                json.dump({"id": job, "status": "running", "sessionId": sid}, f)
        self.ns["CODEX_JOBS"] = (os.path.join(self.dir, "data", "*", "state", "*", "jobs"),)
        self.cache = {}

    def table(self):
        return {pid: (v[0], v[1]) for pid, v in self.p.items()}

    def run(self, live):
        return self.ns["outside_agents"](live, self.table(), self.cache)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


# a session (claude.exe 100) that ran Bash (bash 200) with the companion (node 300), which started the broker (301),
# which started codex app-server through bash, sh and node (302 to 305), codex.exe 306 at the end: measured
# 2026-12-03 on this machine
def codex_tree(t=1000):
    return {1: (0, "explorer.exe", 0, None),
            100: (1, "claude.exe", t, "claude --resume S"),
            200: (100, "bash.exe", t + 10, 'bash -c "node codex-companion.mjs task ..."'),
            300: (200, "node.exe", t + 11, '"C:\\Program Files\\nodejs\\node.exe" %s task --write "Draw it"' % COMPANION),
            301: (300, "node.exe", t + 12, '"node.exe" %s serve --endpoint pipe' % BROKER),
            302: (301, "bash.exe", t + 13, 'bash -c "codex app-server"'),
            304: (302, "sh.exe", t + 13, "sh codex app-server"),
            305: (304, "node.exe", t + 14, '"node.exe" %s app-server' % CODEX_JS),
            306: (305, "codex.exe", t + 14, None)}


LIVE = {"S": {"pid": 100}}


class Detect(unittest.TestCase):
    def tree(self, procs, jobs=()):
        t = Tree(procs, jobs)
        self.addCleanup(t.close)
        return t

    def test_codex_child(self):
        out = self.tree(codex_tree()).run(LIVE)
        self.assertEqual([a["name"] for a in out["S"]], ["Codex"])
        self.assertAlmostEqual(out["S"][0]["since"], 1011, places=3)  # the companion's start, the oldest
        self.assertEqual(out["S"][0]["pid"], 300)

    def test_codex_exec_straight_from_a_shell(self):
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                 200: (100, "cmd.exe", 1010, "cmd /c codex exec hi"), 210: (200, "codex.exe", 1011, None)}
        self.assertEqual([a["name"] for a in self.tree(procs).run(LIVE)["S"]], ["Codex"])

    def test_claude_p_child_is_not_one(self):
        # a claude -p run (child_runs(), the badge's) never lights the ring: only agents that are not Claude do
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                 200: (100, "bash.exe", 1010, "bash"), 400: (200, "claude.exe", 1500, "claude -p hi")}
        self.assertEqual(self.tree(procs).run(LIVE), {})

    def test_codex_and_claude_p(self):
        procs = codex_tree()
        procs[400] = (200, "claude.exe", 1500, "claude -p hi")
        out = self.tree(procs).run(LIVE)
        self.assertEqual([(a["name"], a["runs"]) for a in out["S"]], [("Codex", 1)])

    def test_one_run_counts_once_and_two_runs_twice(self):
        # the companion, codex.js and codex.exe under it are one run; a second codex exec beside it is a second
        out = self.tree(codex_tree()).run(LIVE)
        self.assertEqual(out["S"][0]["runs"], 1)
        procs = codex_tree()
        procs[420] = (200, "codex.exe", 1050, None)
        self.assertEqual(self.tree(procs).run(LIVE)["S"][0]["runs"], 2)

    def test_gemini_child(self):
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                 200: (100, "bash.exe", 1010, "bash"), 300: (200, "node.exe", 1011, '"node" "%s" -p hi' % GEMINI_JS)}
        self.assertEqual([a["name"] for a in self.tree(procs).run(LIVE)["S"]], ["Gemini"])

    def test_none(self):
        # MCP servers and a dev server are node too, under the session: none of them is an agent
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                 200: (100, "node.exe", 1001, '"node" npx-cli.js "@playwright/mcp@latest"'),
                 210: (100, "node.exe", 1002, '"node" C:\\app\\node_modules\\vite\\bin\\vite.js'),
                 220: (100, "bash.exe", 1003, 'bash -c "grep codex notes.md"')}
        self.assertEqual(self.tree(procs).run(LIVE), {})

    def test_ended_child_goes(self):
        t = self.tree(codex_tree())
        self.assertIn("S", t.run(LIVE))
        for pid in (200, 300):  # the task ended: the companion and its shell are gone
            del t.p[pid]
        # the broker and codex app-server stay up idle, their parent gone: not counted
        self.assertEqual(t.run(LIVE), {})
        self.assertFalse([k for k in t.cache if k[0] in (200, 300)])  # forgotten with their processes

    def test_quick_companion_commands_do_not_count(self):
        for sub in ("status", "result", "cancel", "transfer --source x.jsonl --json", "setup"):
            procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                     300: (100, "node.exe", 1011, '"node" "%s" %s' % (COMPANION, sub))}
            self.assertEqual(self.tree(procs).run(LIVE), {}, sub)

    def test_background_task_worker_by_its_job_record(self):
        # `task --background`: the companion started a detached task-worker and ended; the worker's parent is gone
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 1000, ""),
                 500: (999, "node.exe", 1100, '"node" "%s" task-worker --cwd C:\\w --job-id task-abc12' % COMPANION)}
        out = self.tree(procs, jobs=[("task-abc12", "S")]).run(LIVE)
        self.assertEqual([(a["name"], a["pid"]) for a in out["S"]], [("Codex", 500)])
        # a worker for a session not open, or with no record: nothing
        self.assertEqual(self.tree(procs, jobs=[("task-abc12", "OTHER")]).run(LIVE), {})
        self.assertEqual(self.tree(procs).run(LIVE), {})

    def test_reused_pid_breaks_the_chain(self):
        procs = {1: (0, "explorer.exe", 0, None), 100: (1, "claude.exe", 2000, ""),
                 210: (100, "codex.exe", 1500, None)}  # "parent" younger than the child: a number given again
        self.assertEqual(self.tree(procs).run(LIVE), {})

    def test_nearest_session_wins_and_one_per_agent(self):
        procs = codex_tree()
        procs[400] = (100, "claude.exe", 1200, "claude -p")  # a claude -p run with a session of its own (R)
        procs[410] = (400, "codex.exe", 1300, None)
        procs[420] = (200, "codex.exe", 1050, None)  # a second Codex under S
        out = self.tree(procs).run({"S": {"pid": 100}, "R": {"pid": 400}})
        self.assertEqual([a["name"] for a in out["S"]], ["Codex"])
        self.assertAlmostEqual(out["S"][0]["since"], 1011, places=3)
        self.assertEqual([a["name"] for a in out["R"]], ["Codex"])

    def test_command_line_read_once(self):
        t = self.tree(codex_tree())
        t.run(LIVE)
        first = sorted(t.read)
        t.run(LIVE)
        self.assertEqual(sorted(t.read), first)  # the second pass reads none again
        self.assertEqual(sorted(first), [300, 301, 305])  # only node.exe is read; codex.exe by its name

    def test_agent_of(self):
        a = pyw("AGENT_IMAGES", "AGENT_SCRIPTS", "COMPANION_WORK", "SCRIPT_HOSTS", "agent_of")["agent_of"]
        self.assertEqual(a("Codex.exe", None), ("Codex", None))
        self.assertEqual(a("node.exe", '"node" --no-warnings "%s" review' % COMPANION), ("Codex", None))
        self.assertIsNone(a("node.exe", '"node" "%s" serve' % BROKER))
        self.assertEqual(a("node.exe", '"node" %s task-worker --cwd x --job-id ../../x' % COMPANION), ("Codex", None))
        self.assertIsNone(a("node.exe", None))
        self.assertIsNone(a("python.exe", "python codex.py"))


class Working(unittest.TestCase):
    def test_tray_counts_it_as_working(self):
        w = pyw("working")["working"]
        self.assertTrue(w({"status": "idle", "agents": [{"name": "Codex"}]}))
        self.assertFalse(w({"status": "idle", "agents": []}))
        self.assertFalse(w({"status": "idle", "waiting": True, "agents": [{"name": "Codex"}]}))
        self.assertFalse(w({"status": None, "agents": [{"name": "Codex"}]}))
        # a claude -p run alone: no ring, still working through the badge's work
        self.assertTrue(w({"status": "idle", "bg": [{"kind": "run"}], "agents": []}))

    def test_timer_starts_with_the_agent(self):
        ns = pyw(cls_methods=("bg_start",))

        class P:
            bg_start = ns["bg_start"]
        p = P()
        p.bg_seen = {}
        s = {"id": "a", "status": "idle", "bg": [], "agents": [{"name": "Codex", "since": 900.5}]}
        self.assertEqual(p.bg_start(s, {}), 900500)


PAGE_TESTS = r"""
const NOW = Date.UTC(2026, 11, 3, 11, 30), T0 = Date.UTC(2026, 11, 3, 11, 2);
Date.now = () => NOW;
const S = (o) => Object.assign({id: o.title, here: true, bg: [], agents: []}, o);
const codex = {name: "Codex", since: T0, runs: 1}, codex2 = {name: "Codex", since: T0, runs: 2};
const gem = {name: "Gemini", since: T0, runs: 1};
console.log(JSON.stringify({
  one: agentsSaid(S({title: "a", status: "idle", agents: [codex]})),
  oneTwo: agentsSaid(S({title: "a", status: "idle", agents: [codex2]})),
  two: agentsSaid(S({title: "a", status: "idle", agents: [codex2, gem]})),
  three: agentsSaid(S({title: "a", status: "idle", agents: [codex, gem, {name: "Qwen Code", since: T0}]})),
  unknown: agentsSaid(S({title: "a", status: "idle", agents: [{since: T0}]})),
  tipOne: agentsTip(S({title: "a", status: "idle", agents: [codex]})),
  tipTwo: agentsTip(S({title: "a", status: "idle", agents: [codex2]})),
  none: agentsSaid(S({title: "a", status: "idle"})),
  bgOnly: groupOf(S({title: "a", status: "idle", bg: [{kind: "run", what: "claude -p", for: "1 min"}]})),
  bgOnlyRing: agentsSaid(S({title: "a", status: "idle", bg: [{kind: "run", what: "claude -p", for: "1 min"}]})),
  group: groupOf(S({title: "a", status: "idle", agents: [codex]})),
  dot: stateOf(S({title: "a", status: "idle", agents: [codex]})),
  figure: figureOf(S({title: "a", status: "idle", agents: [codex]})),
  since: runSince(S({title: "a", status: "idle", agents: [codex], bgSince: T0})),
  label: cardLabel(S({title: "a", status: "idle", path: "C:/a", age: "2h", agents: [codex], bgSince: T0}), "idle"),
}));
"""


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            html = f.read()
        cut = lambda a, b: html[html.index(a):html.index(b)]
        # cardLabel() reads the opening map (a card being opened says "Opening…"): none is opening here
        code = ("const opens = new Map();\n" + cut("// hidden by the user, its folder is gone", "// green under 50 %") +
                cut("const pct = ", "\n// the search hits") +
                cut('// "on extra usage · work on API credit"', "// Cards are kept and patched") +
                cut("const hm = ", "function keptSaid") +
                cut("// what a screen reader hears for a card", "// Each second the timers move on") +
                re.search(r"const figureOf = [^\n]*\n", html).group(0))
        # node's own en-GB times are in its zone: pin it so 11:02 UTC reads 11:02
        env = dict(os.environ, TZ="UTC")
        out = subprocess.run(["node", "-e", code + PAGE_TESTS], capture_output=True, encoding="utf-8", check=True, env=env)
        cls.r = json.loads(out.stdout)

    def test_words(self):
        self.assertEqual(self.r["one"], "Waiting on Codex")
        self.assertEqual(self.r["oneTwo"], "Waiting on Codex, 2 runs")
        self.assertEqual(self.r["two"], "Waiting on Codex (2 runs) and Gemini")
        self.assertEqual(self.r["three"], "Waiting on Codex, Gemini and Qwen Code")
        self.assertEqual(self.r["unknown"], "Waiting on another model")
        self.assertEqual(self.r["tipOne"], "Waiting on Codex. The session started it and waits for its answer.")
        self.assertEqual(self.r["tipTwo"], "Waiting on Codex, 2 runs. The session started them and waits for their answers.")
        self.assertEqual(self.r["none"], "")

    def test_claude_p_only_is_the_badge(self):
        self.assertEqual(self.r["bgOnly"], "busy")     # still sorts and breathes as working, through the badge
        self.assertEqual(self.r["bgOnlyRing"], "")     # no ring

    def test_card(self):
        self.assertEqual(self.r["group"], "busy")       # sorts with the working cards, green tint and ring
        self.assertEqual(self.r["dot"], "idle")         # its own state stays open: the dashes take the dot's place
        self.assertEqual(self.r["figure"], "bg")        # the hero conducts
        self.assertEqual(self.r["since"], Date_T0)      # the time's place counts from the agent's start
        self.assertIn("waiting on codex", self.r["label"])


Date_T0 = int(datetime.datetime(2026, 12, 3, 11, 2, tzinfo=datetime.timezone.utc).timestamp() * 1000)


class Markup(unittest.TestCase):
    def test_card_has_the_dashes_with_a_tooltip(self):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn('<span class="ox" role="img" data-tip hidden>', html)
        self.assertIn('closest(".cw, .bgw, .ox, .dot, .op")', html)  # its tooltip, not the opened card, under a pointer resting on it
        self.assertIn("body.top #list .av:not([hidden]) + .body :is(.dot, .ox)", html)


if __name__ == "__main__":
    unittest.main(verbosity=1)
