# Guard test for the settings view's message line (#pmsg) and the lines like it: a message of any length, one line or
# several, never covers anything and is never covered, in any row, on both docks, at the panel's widths and Windows
# Text sizes; it sits inside the pressed row's card; it opens and folds (no jump at once).
#   - the rows are the real ones: every dict literal with "key", "kind" and "label" in agent-panel.pyw's row builders,
#     taken out by ast (the .pyw is never imported), with an Account section (signup_screen on) after them;
#   - the messages are the real ones too: every text agent-panel.pyw hands to ok() or err() (what #pmsg can show),
#     the page's own, the longest first, and one three times the longest;
#   - headless Edge, the panel page with a stub bridge (no clipboard is touched: Copy's answer is the stub's),
#     280 px wide (the right column, never zoomed) at 480, 700 and 900 px high and at devicePixelRatio 1, 1.25, 1.5,
#     1.75 and 2.25 (WebView2 draws Windows' Text size as devicePixelRatio, memory/gotchas.md); on top, the settings
#     drop of 320 px under a 1280 px strip;
#   - checked mid-opening and at rest: the view's parts in order with no overlap, none spilling out of its own box,
#     the rows apart, the line's words inside the line and the line inside the pressed row's card; About's line.
# Run: python -I tools/test-settings-lines.py
#      SETTINGS_LINES_HTML=<file>   runs it on another copy of agent-panel.html (the old one fails)
#      SETTINGS_LINES_SHOTS=<folder> keeps a picture of each state named in SHOTS below
import ast, http.server, os, shutil, socket, tempfile, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
HTML = os.environ.get("SETTINGS_LINES_HTML") or os.path.join(ROOT, "agent-panel.html")
SHOTS = os.environ.get("SETTINGS_LINES_SHOTS")
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
BUILDERS = ("setting_rows", "paste_row", "autostart_row", "notes_row", "account_rows")
PAGE_OWN = ["Drag Page Notes to your browser's bookmarks bar."]


def source():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            t = text_of(n.value)
            if t is not None:
                CONSTANTS[n.targets[0].id] = t
    return tree


CONSTANTS = {}  # the .pyw's module-level strings (NOTES_HINT and the like), filled by source()


def text_of(n):
    """A string literal, a module-level string's name, an f-string with its values as XXXX, or None."""
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.Name) and n.id in CONSTANTS:
        return CONSTANTS[n.id]
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "XXXXXXXXXXXX" for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = text_of(n.left), text_of(n.right)
        return a + b if a is not None and b is not None else (a or b)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
        a = text_of(n.left)
        return a.replace("%s", "XXXXXXXXXXXX").replace("%d", "123") if a else None
    return None


ACCOUNT = [  # agent-panel-signup.py account_rows(), its words from a texts file: made-up ones of the same length
    {"key": "account_email", "section": "account", "kind": "note", "label": "E-mail",
     "hint": "someone.with.a.long.name@example.com · verified", "value": None, "blocked": None, "why": None},
    {"key": "account_marketing", "section": "account", "kind": "switch", "label": "News About claude-plus-fa",
     "hint": "Now and then an e-mail about what is new. Turn it off at any time.", "value": False, "blocked": None,
     "why": None, "tip": "Turns it on."},
    {"key": "account_delete", "section": "account", "kind": "button", "label": "Delete My Data",
     "hint": "Deletes your account and everything kept with it on the server.", "value": None, "blocked": None,
     "why": None, "tip": "Asks first", "button": "Delete My Data", "busy": "Deleting", "title": "Delete your data?",
     "text": "This cannot be undone.", "ok": "Yes, Delete", "outcome": ""},
]


def real_rows(tree):
    """The commands (COMMANDS), the settings in their order (by line, Page Notes last as setting_rows() puts it), then
    the Account rows."""
    cmds = next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "COMMANDS" for t in n.targets))
    rows = [{"key": "cmd:" + a, "kind": "command", "label": a, "hint": b} for a, b in cmds]
    dicts, seen = [], set()
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in BUILDERS):
        dicts += [n for n in ast.walk(fn) if isinstance(n, ast.Dict)]
    dicts.sort(key=lambda d: (text_of(d.values[0]) == "page_notes", d.lineno))
    for d in dicts:
        keys = [k.value for k in d.keys if isinstance(k, ast.Constant)]
        if not {"key", "kind", "label"} <= set(keys):
            continue
        r = {}
        for k, v in zip(d.keys, d.values):
            if isinstance(k, ast.Constant):
                t = text_of(v)
                r[k.value] = t if t is not None else (v.value if isinstance(v, ast.Constant) else None)
        if not isinstance(r.get("key"), str) or r.get("kind") not in ("switch", "minutes", "bookmark", "button", "note"):
            continue
        if r["key"] in seen:  # a builder's other form: its control wins over the line it falls back to (kind note)
            if r["kind"] == "note":
                continue
            rows = [x for x in rows if x["key"] != r["key"]]
        seen.add(r["key"])
        r.update(blocked=None, why=None, value=r.get("value") if isinstance(r.get("value"), (bool, int)) else
                 (15 if r["kind"] == "minutes" else True), min=r.get("min") or 1, max=r.get("max") or 999,
                 default=r.get("default") or 15)
        if r["kind"] == "bookmark":  # with the reason it is not serving under it, as on a taken port
            r["line"] = "javascript:void 0"
            r["why"] = ("Page Notes could not start: port 47615 on this computer is taken by another program "
                        "(10048).")
        rows.append(r)
    return rows + ACCOUNT


def real_messages(tree):
    out = set(PAGE_OWN)
    for c in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
              and n.func.id in ("ok", "err") and n.args):
        t = text_of(c.args[0])
        if t and len(t) > 20:
            out.add(t)
    out = sorted(out, key=len, reverse=True)
    return out


STUB = r"""<script>
window.__calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  window.__calls.push([k, ...a]);
  if (k === "settings") return Promise.resolve(window.__rows);
  if (k === "notes_copy") return Promise.resolve(window.__copy[a[0]]);
  if (k === "set_setting") return Promise.resolve({t: window.__said, err: window.__bad, rows: window.__rows});
  return Promise.resolve(null);
}})};
</script>"""

# the view's parts in order, apart; nothing spilling out of its box; the rows apart; the line's words inside it and the
# line inside the pressed row's card (when one was pressed); the About line inside About
CHECK = r"""(rowKey) => {
  const bad = [], R = e => e.getBoundingClientRect(), shown = e => e.offsetParent !== null && R(e).height > 0;
  const clipped = e => getComputedStyle(e).overflow !== "visible";  // what overflows it is not drawn (a line opening)
  const name = e => e.id ? "#" + e.id : e.className ? "." + String(e.className).split(" ")[0] : e.tagName;
  const view = document.getElementById("prefs");
  const kids = [...view.children].filter(shown);
  for (let i = 1; i < kids.length; i++)
    if (R(kids[i - 1]).bottom > R(kids[i]).top + 0.5)
      bad.push(`${name(kids[i - 1])} (bottom ${R(kids[i - 1]).bottom.toFixed(1)}) over ${name(kids[i])} (top ${R(kids[i]).top.toFixed(1)})`);
  for (const e of [...kids, ...view.querySelectorAll(".prow, .pline, #amsg, h3")].filter(shown))
    if (!clipped(e) && e.scrollHeight > e.clientHeight + 1) bad.push(`${name(e)} spills: ${e.scrollHeight} in ${e.clientHeight}`);
  const rows = [...view.querySelectorAll(".prow")].filter(shown);
  for (let i = 1; i < rows.length; i++)
    if (rows[i - 1].parentNode === rows[i].parentNode && R(rows[i - 1]).bottom > R(rows[i]).top + 0.5)
      bad.push(`row ${rows[i - 1].dataset.key} over row ${rows[i].dataset.key}`);
  for (const m of [...view.querySelectorAll(".pline, #amsg, .pbad, .pwhy")].filter(shown)) {
    const box = R(m), rg = document.createRange();
    rg.selectNodeContents(m);
    for (const r of clipped(m) ? [] : rg.getClientRects())
      // a glyph's box stands up to 2 px past its line's (the font's ascent over a tight line-height): not drawn over
      if (r.top < box.top - 2 || r.bottom > box.bottom + 2 || r.right > box.right + 0.5 || r.left < box.left - 0.5)
        bad.push(`${name(m)}: words outside it (${r.top.toFixed(1)}-${r.bottom.toFixed(1)} in ${box.top.toFixed(1)}-${box.bottom.toFixed(1)})`);
    for (const e of [...view.querySelectorAll(".prow, h3, #about, .pbm, .pl, .ph")].filter(shown)) {
      if (e.contains(m) || m.contains(e)) continue;
      const o = R(e);
      if (o.top < box.bottom - 0.5 && o.bottom > box.top + 0.5 && o.left < box.right - 0.5 && o.right > box.left + 0.5)
        bad.push(`${name(m)} covers ${name(e)}${e.dataset && e.dataset.key ? " " + e.dataset.key : ""}`);
    }
    if (box.right > innerWidth + 0.5) bad.push(`${name(m)} cut at the right`);
  }
  const m = document.getElementById("pmsg");
  if (rowKey && m.textContent) {
    const row = view.querySelector(`.prow[data-key="${rowKey}"]`);
    if (!row.contains(m)) bad.push(`#pmsg is not inside the ${rowKey} row's card`);
  }
  return bad;
}"""

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Lines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        tree = source()
        cls.rows, cls.msgs = real_rows(tree), real_messages(tree)
        cls.longest = cls.msgs[:6] + [" ".join([cls.msgs[0]] * 3)]
        cls.tmp = tempfile.mkdtemp(prefix="claude-plus-test-lines-")
        with open(HTML, encoding="utf-8") as f:
            page = f.read().replace("<head>", "<head>" + STUB, 1)
        for dock in ("right", "top"):
            with open(os.path.join(cls.tmp, dock + ".html"), "w", encoding="utf-8") as f:
                f.write(page.replace("<head>", "<head><script>window.DOCK = %r;</script>" % dock, 1))
        port = cls.port = free_port()
        tmp = cls.tmp

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.b = cls.pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.pw.stop()
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, True)

    def open(self, dock, w, h, dpr):
        ctx = self.b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr)
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        p.goto("http://127.0.0.1:%d/%s.html" % (self.port, dock))
        p.evaluate("rows => { window.__rows = rows; window.__copy = {}; bridged = true;"
                   " app.update({scanned: true, sessions: []}); }", self.rows)
        p.click("#gear")
        p.locator(".prow[data-key=page_notes] .pbc[data-w=console]").wait_for()
        return p

    def say(self, p, t, bad, key):
        """The line as a pressed row's answer (or none, under the rows), checked mid-opening and at rest."""
        p.evaluate("([t, bad, key]) => pmsg(t, bad, key ? document.querySelector(`.prow[data-key=\"${key}\"]`) : null)",
                   [t, bad, key])
        p.wait_for_timeout(60)
        mid = p.evaluate(CHECK, key)
        p.wait_for_timeout(400)
        return mid + p.evaluate(CHECK, key)

    def run_all(self, dock, w, h, dpr):
        p = self.open(dock, w, h, dpr)
        where = "%s %dx%d dpr %s" % (dock, w, h, dpr)
        bad = ["at rest: " + x for x in p.evaluate(CHECK, None)]
        # Copy and Copy for the Console pressed for real, their answers the longest texts
        for which, t in (("bookmark", self.msgs[1]), ("console", self.longest[-1])):
            p.evaluate("([w, t]) => { window.__copy[w] = {t, err: false}; }", [which, t])
            p.locator(".prow[data-key=page_notes] .pbc[data-w=%s]" % which).click()
            p.wait_for_function("t => document.getElementById('pmsg').textContent === t", arg=t)
            p.wait_for_timeout(60)
            bad += p.evaluate(CHECK, "page_notes")
            p.wait_for_timeout(400)
            bad += p.evaluate(CHECK, "page_notes")
        keys = [r["key"] for r in self.rows]
        for i, t in enumerate(self.longest):
            for key in (keys[0], keys[len(keys) // 2], "page_notes", keys[-1], None):
                bad += [("%r on %s: " % (t[:30], key)) + x for x in self.say(p, t, i % 2 == 1, key)]
        # a minute count refused (its own line in the row), then About's line (a link that could not open)
        p.evaluate("t => refuse(document.querySelector('.prow[data-key=servers_idle_minutes]'), t)", self.msgs[0])
        bad += [".pbad: " + x for x in p.evaluate(CHECK, None)]
        p.evaluate("t => { document.getElementById('amsg').textContent = t; }", self.msgs[0])
        bad += ["#amsg: " + x for x in p.evaluate(CHECK, None)]
        self.assertEqual(bad, [], where)
        return p

    def test_right_dock(self):
        for h in (480, 700, 900):
            for dpr in (1, 1.25, 1.5, 1.75, 2.25):
                with self.subTest(height=h, dpr=dpr):
                    self.run_all("right", 280, h, dpr)

    def test_top_dock(self):
        for dpr in (1, 1.25, 1.5, 1.75, 2.25):
            with self.subTest(dpr=dpr):
                self.run_all("top", 1280, 486, dpr)

    def test_line_is_animated(self):
        """It opens from no height and folds to none (design-motion.md); under reduced motion it is simply there."""
        p = self.open("right", 280, 700, 1)
        p.evaluate("pmsg('Copied. In your browser, add a bookmark and paste this as its URL.', false,"
                   " document.querySelector('.prow[data-key=page_notes]'))")
        self.assertTrue(p.evaluate("document.getElementById('pmsg').getAnimations().length > 0"))
        p.wait_for_timeout(300)
        p.evaluate("pmsg('')")
        self.assertEqual(p.evaluate("document.querySelectorAll('#prefs .pline[aria-hidden=true]').length"), 1)
        p.wait_for_timeout(300)
        self.assertEqual(p.evaluate("document.querySelectorAll('#prefs .pline[aria-hidden=true]').length"), 0)
        p.emulate_media(reduced_motion="reduce")
        p.evaluate("pmsg('Saved.', false, document.querySelector('.prow[data-key=page_notes]'))")
        self.assertFalse(p.evaluate("document.getElementById('pmsg').getAnimations().length > 0"))

    def timed(self):
        """The page on Playwright's clock (setTimeout and performance.now faked, paused), the settings view open."""
        ctx = self.b.new_context(viewport={"width": 280, "height": 700})
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        p.clock.install()
        p.goto("http://127.0.0.1:%d/right.html" % self.port)
        p.evaluate("rows => { window.__rows = rows; window.__copy = {}; bridged = true;"
                   " app.update({scanned: true, sessions: []}); }", self.rows)
        p.click("#gear")
        p.clock.pause_at(p.evaluate("Date.now()") + 500)  # from here only run_for() moves it, never Playwright's waits
        p.mouse.move(140, 5)  # off the rows, on the header
        return p

    def shown(self, p, t):
        return p.evaluate("t => document.getElementById('pmsg').textContent === t", t)

    def lives(self, p, t, key="page_notes"):
        """How long a success line stays with nothing holding it, to the nearest 250 ms tick."""
        p.evaluate("([t, key]) => pmsg(t, false, document.querySelector(`.prow[data-key=\"${key}\"]`))", [t, key])
        ms = 0
        while self.shown(p, t) and ms < 60000:
            p.clock.run_for(250)
            ms += 250
        return ms

    def test_line_stays_to_be_read(self):
        """A success line stays 1.5 s plus its characters at 12 a second, at least 5 s (the old code: 5 s for all)."""
        p = self.timed()
        # the shortest success set_setting() gives, a middle one, and the longest (Copy for the Console's)
        shortest = "Off. No keep-alives are sent."
        middle = "On. A card warns 15 and 5 minutes before its cache expires."
        console = next(m for m in real_messages(source()) if m.startswith("Copied. On your page"))
        self.assertEqual(len(console), 126)
        for t, want in ((shortest, 5000), (middle, 1500 + 1000 * len(middle) / 12), (console, 12000)):
            with self.subTest(t=t[:30]):
                self.assertAlmostEqual(p.evaluate("t => lineLife(t)", t), want, delta=1)
                got = self.lives(p, t)
                self.assertGreaterEqual(got, want - 250)  # the clock looks every 250 ms
                self.assertLessEqual(got, want + 500)

    def test_line_held_by_pointer_focus_and_window(self):
        """Not gone while the pointer or the keyboard's focus is on its card, nor while Field Agents is not the window
        in use; then it counts on. An error stays."""
        p = self.timed()
        t = next(m for m in real_messages(source()) if m.startswith("Copied. On your page"))
        row = p.locator(".prow[data-key=page_notes]")
        say = "t => pmsg(t, false, document.querySelector('.prow[data-key=page_notes]'))"
        # the pointer on the card: held; off it: the rest of its time
        p.evaluate(say, t)
        row.hover(position={"x": 20, "y": 8})
        self.assertTrue(row.evaluate("e => e.matches(':hover')"))
        p.clock.run_for(60000)
        self.assertTrue(self.shown(p, t), "gone with the pointer on its card")
        p.mouse.move(140, 5)
        p.clock.run_for(11000)
        self.assertTrue(self.shown(p, t), "the time it stood still was counted")
        p.clock.run_for(1500)
        self.assertFalse(self.shown(p, t), "not gone once the pointer left")
        # the keyboard's focus in the card: held
        p.evaluate(say, t)
        p.locator(".prow[data-key=page_notes] .pbc[data-w=console]").focus()
        p.keyboard.press("Shift+Tab")
        p.keyboard.press("Tab")
        self.assertTrue(p.evaluate("document.activeElement.matches(':focus-visible')"))
        p.clock.run_for(60000)
        self.assertTrue(self.shown(p, t), "gone with the keyboard's focus in its card")
        p.evaluate("document.activeElement.blur()")
        p.clock.run_for(12500)
        self.assertFalse(self.shown(p, t), "not gone once the focus left")
        # another window in use (agent-panel.pyw's app.here(on, front)): held; back in front, it counts on
        p.evaluate(say, t)
        p.evaluate("app.here(false, false)")
        p.clock.run_for(60000)
        self.assertTrue(self.shown(p, t), "gone while another window was in use")
        p.evaluate("app.here(false, true)")
        p.clock.run_for(12500)
        self.assertFalse(self.shown(p, t), "not gone once Field Agents was in front again")
        # an error stays
        p.evaluate("t => pmsg(t, true, document.querySelector('.prow[data-key=page_notes]'))", "Not copied.")
        p.clock.run_for(120000)
        self.assertTrue(self.shown(p, "Not copied."))

    def test_shots(self):
        """The states to look at: at rest, after Copy, after Copy for the Console, an error."""
        if not SHOTS:
            self.skipTest("SETTINGS_LINES_SHOTS not set")
        os.makedirs(SHOTS, exist_ok=True)
        for dock, w, h in (("right", 280, 700), ("top", 1280, 486)):
            p = self.open(dock, w, h, 1)
            row = p.locator(".prow[data-key=page_notes]")
            row.scroll_into_view_if_needed()
            p.wait_for_timeout(300)
            p.screenshot(path=os.path.join(SHOTS, dock + "-1-rest.png"))
            for n, which in ((2, "bookmark"), (3, "console")):
                t = [m for m in self.msgs if m.startswith("Copied. " + ("In your" if which == "bookmark" else "On your"))][0]
                p.evaluate("([w, t]) => { window.__copy[w] = {t, err: false}; }", [which, t])
                p.locator(".prow[data-key=page_notes] .pbc[data-w=%s]" % which).click()
                p.wait_for_timeout(500)
                p.screenshot(path=os.path.join(SHOTS, "%s-%d-%s.png" % (dock, n, which)))
            p.evaluate("t => { window.__copy.console = {t, err: true}; }",
                       "Not copied: another program is using the clipboard. Try again.")
            p.locator(".prow[data-key=page_notes] .pbc[data-w=console]").click()
            p.wait_for_timeout(500)
            p.screenshot(path=os.path.join(SHOTS, dock + "-4-error.png"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
