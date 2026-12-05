# The 5h row of Field Agents' usage bars follows the plan: none on Ultra (the 5-hour limit does not apply there),
# shown on every other plan and whenever the plan cannot be read.
#   - plan_words() reads oauthAccount's planDisplayName, organizationType and organizationRateLimitTier from a
#     made-up ~/.claude.json (never the real one): Ultra, Max, Pro, and unknown (no file, no oauthAccount, empty
#     fields, a torn read that keeps the last answer);
#   - shows_five_hour() is the one rule (NO_FIVE_HOUR_PLANS);
#   - Panel.state() sends limits.hide5h;
#   - the real page (agent-panel.html) in headless Edge, on both docks: no 5h row when hide5h, both rows otherwise; a
#     5h row that leaves while the panel is up shrinks out, at once under reduced motion.
# Run: python -I tools/test-plan-5h.py
import ast
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)


def pyw(*names, cls_methods=()):
    """The named module-level functions and assignments of agent-panel.pyw (and class methods), run into one
    namespace; the .pyw itself is never imported (its one-instance mutex would raise the running panel)."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    for c in tree.body:
        if isinstance(c, ast.ClassDef):
            keep += [m for m in c.body if isinstance(m, ast.FunctionDef) and m.name in cls_methods]
    ns = {"os": os, "json": json, "time": time}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


ULTRA = {"planDisplayName": "Ultra", "organizationType": "claude_ultra", "organizationRateLimitTier": "default_claude_ultra"}
MAX = {"organizationType": "claude_max", "organizationRateLimitTier": "default_claude_max_20x"}  # as measured 2026-12-06
PRO = {"planDisplayName": "Pro", "organizationType": "claude_pro", "organizationRateLimitTier": "default_claude_pro"}


class Plan(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-plan-")
        self.ns = pyw("plan_words", "shows_five_hour", "NO_FIVE_HOUR_PLANS")
        self.ns["CLAUDE_JSON"] = self.path = os.path.join(self.d, ".claude.json")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def write(self, text, stamp):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)
        os.utime(self.path, (stamp, stamp))  # a new mtime each write, so the memo reads again

    def shows(self, account, stamp=1000):
        self.write(json.dumps({"numStartups": 3} if account is None else {"oauthAccount": account}), stamp)
        return self.ns["shows_five_hour"](self.ns["plan_words"]())

    def test_ultra_hides(self):
        self.assertFalse(self.shows(ULTRA))

    def test_ultra_by_any_one_field(self):
        self.assertFalse(self.shows({"planDisplayName": "Ultra"}, 1001))
        self.assertFalse(self.shows({"organizationType": "claude_ultra"}, 1002))
        self.assertFalse(self.shows({"organizationRateLimitTier": "default_claude_ultra_x"}, 1003))

    def test_max_shows(self):
        self.write(json.dumps({"oauthAccount": MAX}), 1000)
        self.assertEqual(self.ns["plan_words"](), "claude_max default_claude_max_20x")
        self.assertTrue(self.ns["shows_five_hour"](self.ns["plan_words"]()))

    def test_pro_shows(self):
        self.assertTrue(self.shows(PRO))

    def test_unknown_shows(self):
        self.assertTrue(self.ns["shows_five_hour"](self.ns["plan_words"]()))  # no file at all
        self.assertTrue(self.shows(None, 1001))  # no oauthAccount (API key, GLM)
        self.assertTrue(self.shows({"organizationType": None, "planDisplayName": ""}, 1002))
        self.assertEqual(self.ns["plan_words"](), "")

    def test_plan_change_is_read_again(self):
        self.assertTrue(self.shows(MAX, 1000))
        self.assertFalse(self.shows(ULTRA, 1001))  # Claude Code fetched the profile again

    def test_torn_read_keeps_the_last(self):
        self.assertFalse(self.shows(ULTRA, 1000))
        self.write('{"oauthAccount": {"planDisp', 1001)  # Claude Code half way through writing it
        self.assertFalse(self.ns["shows_five_hour"](self.ns["plan_words"]()))

    def test_credentials_are_not_read(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = f.read()
        body = src[src.index("def plan_words("):src.index("def shows_five_hour(")]
        self.assertNotIn("credentials", body.split('"""')[2])  # the docstring names it; the code never opens it


class StateSendsIt(unittest.TestCase):
    """Panel.state() carries limits.hide5h from the rule, with no sessions and stubs for everything else."""

    def state(self, plan):
        ns = pyw("shows_five_hour", "NO_FIVE_HOUR_PLANS", cls_methods=("state",))
        ns.update(plan_words=lambda: plan, read_limits=lambda: {}, headless_hours=lambda: 24, credit_view=lambda ss, now: {},
                  cache_warning_on=lambda: False, keepalive_on=lambda: False, spend_of=lambda c, now: None,
                  user32=type("U", (), {"GetDoubleClickTime": staticmethod(lambda: 500)}))

        class P:
            state = ns["state"]
            sessions, kept, returns, update_note, error, scanned, claude_status, strip_on = [], {}, {}, None, None, True, None, None
            turns, bg_seen = {}, {}
            keeping = lambda self: False
            update_view = lambda self, now=None: None
            about_view = lambda self: None
            sizes_view = lambda self: None
        return P().state()["limits"]

    def test_flag(self):
        self.assertTrue(self.state("ultra claude_ultra")["hide5h"])
        self.assertFalse(self.state("claude_max default_claude_max_20x")["hide5h"])
        self.assertFalse(self.state("claude_pro")["hide5h"])
        self.assertFalse(self.state("")["hide5h"])


STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => Promise.resolve(null)})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const reset = Date.now() / 1000 + 3600;
  const base = {sessions: [], scanned: true, error: null, dbl: 500, claude: null, strip: true, reply: true};
  const lim = hide => ({five_hour: {pct: 12, note: "14:00"}, seven_day: {pct: 2, note: "Tue 07:00"}, hide5h: hide});
  // headless Edge's virtual time runs no animation frames: each animation is ended by hand and its finish handler
  // called (the real window was looked at in the hidden test instance)
  const settle = async () => {
    document.getAnimations().forEach(a => { const f = a.onfinish; a.onfinish = null; a.finish(); if (f) f.call(a); });
    await wait(30);
  };
  const rows = () => [...document.querySelectorAll("#usage .u")].map(u => u.firstElementChild.textContent);
  const out = {};
  for (const [name, hide] of [["max", false], ["ultra", true], ["unknown", false]]) {
    app.update(Object.assign({}, base, {limits: lim(hide)}));
    await settle();
    out[name] = rows();
  }
  // shown, then the plan turns into Ultra while the panel is up: the 5h row shrinks out, then is gone
  app.update(Object.assign({}, base, {limits: lim(false)}));
  await settle();
  const five = document.querySelector("#usage .u");
  app.update(Object.assign({}, base, {limits: lim(true)}));
  out.leaving = {animating: five.getAnimations().length, stillThere: five.isConnected, rows: rows()};
  await settle();
  out.left = rows();
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(dock, reduced=False):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 46)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-plan-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=5000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1"] +
                           (["--force-prefers-reduced-motion"] if reduced else []) + ["file:///" + path.replace("\\", "/")],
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


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    def check(self, o, animated):
        self.assertEqual(o["max"], ["5h", "Week"])
        self.assertEqual(o["ultra"], ["Week"])
        self.assertEqual(o["unknown"], ["5h", "Week"])
        self.assertEqual(o["left"], ["Week"])
        if animated:
            self.assertEqual((o["leaving"]["animating"], o["leaving"]["stillThere"]), (1, True))
        else:
            self.assertEqual((o["leaving"]["animating"], o["leaving"]["rows"]), (0, ["Week"]))

    def test_right_dock(self):
        self.check(edge_page("right"), True)

    def test_top_dock(self):
        self.check(edge_page("top"), True)

    def test_reduced_motion(self):
        self.check(edge_page("right", reduced=True), False)


if __name__ == "__main__":
    unittest.main()
