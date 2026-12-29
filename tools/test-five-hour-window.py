# The 5h row of Field Agents' usage bars and the 5h figure in the tray's tooltip follow the limit data, not the plan's
# name: shown while rate_limits.json carries a five_hour window, left out while it carries another window and none, back
# when a window appears again, kept when the data cannot tell (only a verified Ultra account has no 5-hour limit).
#   - five_hour_window() over made-up limit data: present (current, past its reset), absent, absent then present
#     again, unreadable (no file, a torn read, not an object, no window at all);
#   - read_limits() on a made-up rate_limits.json (never the real one) feeding it;
#   - Panel.state() sends limits.hide5h; the tray's key and tooltip show the weekly figure in the 5h one's place
#     and bring the 5h back; a weekly figure past its reset or missing says nothing;
#   - the real page (agent-panel.html) in headless Edge, on both docks: no 5h row when hide5h, both rows otherwise; a
#     5h row that leaves while the panel is up shrinks out, one that comes back grows in, both at once under reduced
#     motion.
# Run: python -I tools/test-five-hour-window.py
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
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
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


NOW = 1796500000.0
WEEK = {"used_percentage": 3, "resets_at": NOW + 3 * 86400}
FIVE = {"used_percentage": 37, "resets_at": NOW + 3600}
NO_WINDOW = {"seven_day": WEEK, "at": NOW}  # as measured on this PC's account, 2026-12-06
WINDOW = {"five_hour": FIVE, "seven_day": WEEK, "at": NOW}


class Rule(unittest.TestCase):
    def setUp(self):
        self.ns = pyw("five_hour_window", "read_limits")
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-5h-")
        self.ns["LIMITS_FILE"] = self.path = os.path.join(self.d, "rate_limits.json")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def window(self, text=None):
        if text is not None:
            with open(self.path, "w") as f:
                f.write(text)
        return self.ns["five_hour_window"](self.ns["read_limits"]())

    def test_present(self):
        self.assertTrue(self.window(json.dumps(WINDOW)))
        self.assertTrue(self.window(json.dumps({"five_hour": FIVE, "at": NOW})))

    def test_present_past_its_reset_keeps_the_row(self):
        self.assertTrue(self.window(json.dumps(dict(WINDOW, five_hour={"used_percentage": 80, "resets_at": NOW - 60}))))

    def test_absent(self):
        self.assertFalse(self.window(json.dumps(NO_WINDOW)))

    def test_absent_then_present_again(self):
        self.assertTrue(self.window(json.dumps(WINDOW)))
        self.assertFalse(self.window(json.dumps(NO_WINDOW)))
        self.assertTrue(self.window(json.dumps(WINDOW)))  # a temporary limit came back: so does the row

    def test_unreadable_keeps_the_row(self):
        self.assertTrue(self.window())  # no file
        self.assertTrue(self.window('{"seven_day": {"used_perc'))  # torn
        self.assertTrue(self.window("[1, 2]"))  # not an object
        self.assertTrue(self.window(json.dumps({"at": NOW})))  # no window at all
        self.assertTrue(self.window(""))

    def test_no_plan_is_read(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            src = f.read()
        for gone in ("plan_words", "shows_five_hour", "NO_FIVE_HOUR_PLANS"):
            self.assertNotIn(gone, src)
        body = src[src.index("def five_hour_window("):]
        body = body[:body.index("\n\n\n")].split('"""')[2]
        self.assertNotIn("CLAUDE_JSON", body)
        self.assertNotIn("ultra", body.lower())


class StateSendsIt(unittest.TestCase):
    """Panel.state() carries limits.hide5h from the rule, with no sessions and stubs for everything else."""

    def state(self, lim):
        ns = pyw("five_hour_window", "continued", cls_methods=("state",))
        ns.update(read_limits=lambda: lim, headless_hours=lambda: 24, credit_view=lambda ss, now: {},
                  cache_warning_on=lambda: False, keepalive_on=lambda: False, spend_of=lambda c, now: None,
                  lead_of=lambda ss, now: (set(), None),
                  user32=type("U", (), {"GetDoubleClickTime": staticmethod(lambda: 500)}))

        class P:
            state = ns["state"]
            sessions, kept, returns, update_note, error, scanned, claude_status, strip_on = [], {}, {}, None, None, True, None, None
            turns, bg_seen = {}, {}
            keeping = lambda self: False
            update_view = lambda self, now=None: None
            paste_view = lambda self: None
            about_view = lambda self: None
            sizes_view = lambda self: None
            bugs_view = lambda self: None
            servers_view = lambda self: None
            repair_view = lambda self, now: None
            login_file = lambda self: (None, None, True)  # Claude Code's sign-in: tools/test-claude-login.py
            card_signin = lambda self, s, now, end, mtime, other: None
            signin_view = lambda self, now, end, mtime, other: None
        return P().state()["limits"]

    def test_flag(self):
        self.assertFalse(self.state(WINDOW)["hide5h"])
        self.assertTrue(self.state(NO_WINDOW)["hide5h"])
        self.assertIsNone(self.state(NO_WINDOW)["five_hour"])
        self.assertFalse(self.state({})["hide5h"])


class Tray(unittest.TestCase):
    """The tray's key and tooltip: the 5h figure while there is a window, the weekly one while there is not, back
    after."""

    def ns(self, lim):
        ns = pyw("five_hour_window", "five_hour", "tray_key", "tray_tip")
        ns.update(read_limits=lambda: lim, tray_size=lambda: 16, light_taskbar=lambda: False)
        ns["time"] = type("T", (), {"time": staticmethod(lambda: NOW), "strftime": time.strftime,
                                    "localtime": time.localtime})
        return ns

    def tip(self, lim, count):
        ns = self.ns(lim)
        return ns["tray_tip"](ns["tray_key"](None if count is None else count > 0), count)

    def test_window(self):
        reset = time.strftime("%H:%M", time.localtime(FIVE["resets_at"]))
        self.assertEqual(self.tip(WINDOW, 2), "Field Agents: 2 working · 5h 37 %%, resets %s" % reset)
        self.assertEqual(self.tip(dict(WINDOW, five_hour={"used_percentage": 9, "resets_at": NOW - 1}), 0),
                         "Field Agents: all idle · 5h no figure yet")

    def test_no_window_shows_the_week(self):
        """Only seven_day (a verified Ultra account): the weekly figure takes the 5h one's place, its reset with
        the day, as the Week row shows it."""
        reset = time.strftime("%a %H:%M", time.localtime(WEEK["resets_at"]))
        self.assertEqual(self.tip(NO_WINDOW, 2), "Field Agents: 2 working · Week 3 %%, resets %s" % reset)
        self.assertEqual(self.tip(NO_WINDOW, 0), "Field Agents: all idle · Week 3 %%, resets %s" % reset)
        self.assertEqual(self.tip(NO_WINDOW, None), "Field Agents: Week 3 %%, resets %s" % reset)
        self.assertEqual(self.ns(NO_WINDOW)["tray_key"](True)[3:], ("Week", 3, reset))

    def test_week_past_its_reset_says_nothing(self):
        """Never a stale figure: the weekly one past its reset, or missing, leaves no figure and no words."""
        stale = {"seven_day": {"used_percentage": 40, "resets_at": NOW - 1}, "at": NOW}
        self.assertEqual(self.tip(stale, 2), "Field Agents: 2 working")
        self.assertEqual(self.ns(stale)["tray_key"](True)[3:], ("Week", None, None))
        empty = {"seven_day": {"resets_at": NOW + 60}, "at": NOW}
        self.assertEqual(self.tip(empty, 0), "Field Agents: all idle")

    def test_five_hour_wins_over_the_week(self):
        self.assertEqual(self.ns(WINDOW)["tray_key"](True)[3:5], ("5h", 37))

    def test_absent_then_present_again(self):
        self.assertTrue(self.tip(NO_WINDOW, 1).startswith("Field Agents: 1 working · Week 3 %, resets "))
        self.assertTrue(self.tip(WINDOW, 1).startswith("Field Agents: 1 working · 5h 37 %, resets "))

    def test_unreadable_keeps_the_figure(self):
        self.assertEqual(self.tip({}, 0), "Field Agents: all idle · 5h no figure yet")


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
  for (const [name, hide] of [["window", false], ["none", true], ["unreadable", false]]) {
    app.update(Object.assign({}, base, {limits: lim(hide)}));
    await settle();
    out[name] = rows();
  }
  // shown, then the data loses its window while the panel is up: the 5h row shrinks out, then is gone
  app.update(Object.assign({}, base, {limits: lim(false)}));
  await settle();
  const five = document.querySelector("#usage .u");
  app.update(Object.assign({}, base, {limits: lim(true)}));
  out.leaving = {animating: five.getAnimations().length, stillThere: five.isConnected, rows: rows()};
  await settle();
  out.left = rows();
  // a window appears again: the 5h row is back, growing in; the Week row does not move in from nothing
  app.update(Object.assign({}, base, {limits: lim(false)}));
  const [back, week] = document.querySelectorAll("#usage .u");
  out.coming = {rows: rows(), animating: back.getAnimations().length, week: week.getAnimations().length};
  await settle();
  out.back = rows();
  out.backClean = back.style.overflow === "";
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
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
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
        self.assertEqual(o["window"], ["5h", "Week"])
        self.assertEqual(o["none"], ["Week"])
        self.assertEqual(o["unreadable"], ["5h", "Week"])
        self.assertEqual(o["left"], ["Week"])
        self.assertEqual(o["coming"]["rows"], ["5h", "Week"])
        self.assertEqual(o["back"], ["5h", "Week"])
        self.assertEqual(o["coming"]["week"], 0)
        self.assertTrue(o["backClean"])
        if animated:
            self.assertEqual((o["leaving"]["animating"], o["leaving"]["stillThere"]), (1, True))
            self.assertEqual(o["coming"]["animating"], 1)
        else:
            self.assertEqual((o["leaving"]["animating"], o["leaving"]["rows"]), (0, ["Week"]))
            self.assertEqual(o["coming"]["animating"], 0)

    def test_right_dock(self):
        self.check(edge_page("right"), True)

    def test_top_dock(self):
        self.check(edge_page("top"), True)

    def test_reduced_motion(self):
        self.check(edge_page("right", reduced=True), False)


if __name__ == "__main__":
    unittest.main()
