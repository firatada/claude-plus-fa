# Closing a session never moves its card (memory/order.md, "Groups"; the maintainer, 2026-12-27): open and closed
# share one group ordered by last real activity, under asking and working, so a closed card keeps its place until
# another session's activity lifts that one above it.
#   Page half: the real agent-panel.html in headless Edge driven by Playwright, made-up sessions, both docks:
#     - right: a card closed in the middle of open ones stays; another open one gets activity and rises above it;
#       asking and working still lead; a working one that finishes lands by its time among open and closed;
#     - top: the same order in the strip; when the row is full a closed tab gives its place to an open one, never
#       the other way round; while the pointer rests on the strip a tab closed there stays shown until it leaves.
#   Python half: scan() (taken out by ast, fakes only): a transcript with no prompt or reply keeps the time first seen
#     when closing appends Claude Code's metadata block (the file's time moves; the card must not).
# Run: python -I tools/test-close-order.py   (each throwaway folder carries the claude-plus-test- prefix)
import ast, json, os, re, shutil, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

STUB = r"""<script>window.DOCK = "%s"; window.calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { calls.push([k].concat(a)); return Promise.resolve(null); }})};
navigator.clipboard && (navigator.clipboard.writeText = () => Promise.resolve());
</script>"""

SETUP = r"""() => {
  window.S = (id, o) => Object.assign({id, title: "session " + id, here: true, bg: [], agents: [], path: "C:\\work\\" + id,
                                       where: "C:\\work\\" + id, age: "2h", status: "idle"}, o || {});
  window.base = {scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true};
  window.put = ss => app.update(Object.assign({}, base, {sessions: ss.map(([id, o]) => S(id, o))}));
  window.order = () => [...document.querySelectorAll("#list .card[data-id]")].map(c => c.dataset.id).join("");
  // every tab shown sits whole in the strip's one row
  window.oneRow = () => new Set([...document.querySelectorAll("#list .card[data-id]:not(.off)")].map(c => c.offsetTop)).size <= 1;
  window.tabsShown = () => [...document.querySelectorAll("#list .card[data-id]:not(.off)")].map(c => c.dataset.id).join("");
  dispatchEvent(new Event("pywebviewready"));
}"""
OPEN, CLOSED = {}, {"status": None}
BUSY = {"status": "busy", "turn": 1}
ASK = {"status": "busy", "waiting": True}


def page(dock, steps, viewport):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
        html = html.replace("<!--report-->", f.read(), 1)
    at = html.index("<script>")
    html = html[:at] + STUB % dock + html[at:]
    d = tempfile.mkdtemp(prefix="claude-plus-test-close-order-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            try:
                pg = b.new_page(viewport=viewport)
                pg.goto("file:///" + path.replace("\\", "/"))
                pg.evaluate(SETUP)
                pg.wait_for_timeout(200)
                return steps(pg, d)
            finally:
                b.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def putter(pg):
    # the sessions as agent-panel.pyw sends them: newest last activity first
    return lambda *ss: (pg.evaluate("ss => put(ss)", [list(s) for s in ss]), pg.wait_for_timeout(300))


SHOTS = os.environ.get("CLOSE_ORDER_SHOTS")  # a folder: the test also saves what it saw there, for a look by eye


def right(pg, d):
    o, put = {}, putter(pg)
    order = lambda: pg.evaluate("order()")
    pg.mouse.move(140, 5)  # the header: no hold
    put(("a", OPEN), ("b", OPEN), ("c", OPEN), ("d", OPEN), ("e", OPEN))
    o["start"] = order()
    put(("a", OPEN), ("b", OPEN), ("c", CLOSED), ("d", OPEN), ("e", OPEN))  # c closed, its time unchanged
    o["closed"] = order()
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "right-closed.png"))
    put(("e", OPEN), ("a", OPEN), ("b", OPEN), ("c", CLOSED), ("d", OPEN))  # e had activity: newest now
    o["risen"] = order()
    put(("d", BUSY), ("e", OPEN), ("a", OPEN), ("b", OPEN), ("c", CLOSED))  # d works
    o["working"] = order()
    put(("d", OPEN), ("e", OPEN), ("b", ASK), ("a", OPEN), ("c", CLOSED))  # d done, b asks
    o["asking"] = order()
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "right-asking.png"))
    return o


def top(pg, d):
    o, put = {}, putter(pg)
    rows = []
    def shown():
        rows.append(pg.evaluate("oneRow()"))
        return pg.evaluate("tabsShown()")
    pg.mouse.move(5, 300)  # below the strip, off the list
    # 1600 px wide: room for some tabs only, so the strip must choose
    ids = "abcdefghij"
    put(*[(i, OPEN) for i in ids])
    o["room"] = len(shown())
    full = shown()
    o["full"] = full
    # the last shown tab closed: an open hidden one takes its place, the closed one leaves the row
    last = full[-1]
    put(*[(i, CLOSED if i == last else OPEN) for i in ids])
    o["closedLast"] = (last, shown())
    # a tab in the middle closed while the pointer rests on the strip: it stays shown, then gives way once it leaves
    mid = full[1]
    r = pg.evaluate("""id => { const r = document.querySelector(`.card[data-id="${id}"]`).getBoundingClientRect();
                         return [r.left + r.width / 2, r.top + r.height / 2]; }""", mid)
    pg.mouse.move(*r)
    pg.mouse.move(r[0] + 1, r[1])
    put(*[(i, CLOSED if i in (last, mid) else OPEN) for i in ids])
    o["heldShown"] = shown()
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "top-held.png"), clip={"x": 0, "y": 0, "width": 1600, "height": 60})
    pg.mouse.move(5, 300)
    pg.wait_for_timeout(300)
    o["afterLeave"] = shown()
    o["order"] = pg.evaluate("order()")
    if SHOTS:
        pg.screenshot(path=os.path.join(SHOTS, "top-after.png"), clip={"x": 0, "y": 0, "width": 1600, "height": 60})
    # few tabs: a closed one keeps its place among open ones, as on the right
    put(("a", OPEN), ("b", CLOSED), ("c", OPEN))
    o["few"] = shown()
    o["oneRow"] = rows
    return o


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class Page(unittest.TestCase):
    r = t = None

    @classmethod
    def setUpClass(cls):
        cls.r = page("right", right, {"width": 280, "height": 900})
        cls.t = page("top", top, {"width": 1600, "height": 500})

    def test_closed_card_keeps_its_place(self):
        self.assertEqual(self.r["start"], "abcde")
        self.assertEqual(self.r["closed"], "abcde")  # the old order put c last: "abdec"

    def test_activity_lifts_another_above_it(self):
        self.assertEqual(self.r["risen"], "eabcd")

    def test_asking_and_working_still_lead(self):
        self.assertEqual(self.r["working"], "deabc")
        self.assertEqual(self.r["asking"], "bdeac")  # asking first, then open and closed by time

    def test_strip_gives_a_closed_tabs_place_first(self):
        t = self.t
        self.assertGreater(t["room"], 2)
        self.assertLess(t["room"], 10)  # the strip really had to choose
        last, shown = t["closedLast"]
        self.assertNotIn(last, shown)
        self.assertEqual(len(shown), t["room"])
        self.assertEqual(shown, "abcdefghij".replace(last, "")[:t["room"]])

    def test_strip_holds_under_the_pointer(self):
        t = self.t
        mid = t["full"][1]
        self.assertIn(mid, t["heldShown"])  # closed under the pointer: still shown
        self.assertNotIn(mid, t["afterLeave"])  # the pointer left: an open tab takes its place
        self.assertEqual(t["order"], "abcdefghij")  # the order itself never changed

    def test_strip_few_tabs_same_order(self):
        self.assertEqual(self.t["few"], "abc")

    def test_strip_tabs_whole_in_one_row(self):
        self.assertTrue(all(self.t["oneRow"]), self.t["oneRow"])


def scan_fn():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "scan")
    ns = {"os": os, "re": re, "SESSION_FILE": re.compile(r"^[0-9a-f-]{36}\.jsonl$"),
          "wsl_roots": lambda: [], "running": lambda: {}, "voice_record": lambda: (set(),),
          "parse": lambda path: {"cwds": ["C:\\work"], "title": "t", "first": "t", "entry": "cli", "at": None,
                                 "cache": None, "next": None},
          "find_home": lambda *a: None, "home_of": lambda folder, cwds, home: "C:\\work", "slug": lambda c: c,
          "is_test_dir": lambda c: False, "read_ctx": lambda sid: None}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class ScanTime(unittest.TestCase):
    def test_no_turn_line_keeps_the_first_time(self):
        ns = scan_fn()
        d = tempfile.mkdtemp(prefix="claude-plus-test-close-order-")
        try:
            ns["CLAUDE"] = d
            folder = os.path.join(d, "projects", "C--work")
            os.makedirs(folder)
            path = os.path.join(folder, "11111111-0000-4000-8000-000000000001.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"type": "custom-title", "customTitle": "t"}) + "\n")
            first = time.time() - 3600
            os.utime(path, (first, first))
            cache = {}
            at1 = ns["scan"](cache)[0]["at"]
            with open(path, "a", encoding="utf-8") as f:  # closing: Claude Code's metadata block, no turn
                f.write(json.dumps({"type": "last-prompt", "lastPrompt": "x"}) + "\n")
            os.utime(path, (first + 1800, first + 1800))
            at2 = ns["scan"](cache)[0]["at"]
            self.assertAlmostEqual(at1, first, delta=1)
            self.assertEqual(at2, at1)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
