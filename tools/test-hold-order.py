# The cards' order held while the pointer is on the list or the keyboard on a card (memory.md, "Field Agents: order")
# never outlives that reason: agent-panel.pyw tells the page where the pointer is and whether the panel is in front
# (pointer_turn() -> app.here(on, front)), since the page's own events miss both when the panel was never activated
# (a press on an open session's card is not activating: no blur comes, Chromium keeps the page focused with that card
# as the active element; a pointer leaving while another window covers the panel sends no pointerleave).
#   Python half: pointer_turn() (taken out by ast, fakes only) says it once per change, again until the page took it.
#   Page half: the real agent-panel.html in headless Edge driven by Playwright with a real mouse, made-up sessions:
#     - pointer resting on the list: a card turning green stays where it is (the intent), and moves up the moment
#       the panel says the pointer is off it, though the page heard no pointerleave;
#     - the pointer leaving the list the ordinary way still applies the order;
#     - a clicked card keeping the keyboard in a page Chromium counts focused: held while the panel is in front,
#       applied once it is not, the card keeping the keyboard;
#     - an opened card (resting the pointer on a card): closed and the order applied once the pointer is off the panel.
# Run: python -I tools/test-hold-order.py   (each throwaway folder carries the claude-plus-test- prefix)
import ast, os, shutil, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def pointer_turn():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    fn = next(m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name == "pointer_turn")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


class PointerTurn(unittest.TestCase):
    def test_said_once_per_change_and_again_until_taken(self):
        ns = pointer_turn()
        world = {"under": 7, "fg": 99, "took": 0}
        ns["window_at"] = lambda pt: world["under"]
        ns["user32"] = type("U", (), {"GetForegroundWindow": lambda s: world["fg"]})()
        said = []

        class Win:
            def evaluate_js(self, js):
                said.append(js)
                return world["took"]

        p = type("P", (), {"visible": True, "hwnd": 7, "window": Win()})()
        turn = lambda pt=(5, 5): ns["pointer_turn"](p, pt)
        turn()  # the page not loaded yet: said again on the next look
        turn()
        world["took"] = 1
        turn()
        turn()  # nothing changed: nothing said
        world["under"] = 12  # a window covering the panel, or the pointer elsewhere
        turn()
        world["fg"] = 7
        turn()
        turn(None)  # the pointer unreadable (the lock screen): off the panel
        p.visible = False
        world["under"] = 7
        turn()  # hidden: nothing
        args = [js[js.index("app.here(") + 9:js.index(")")] for js in said]
        self.assertEqual(args, ["true, false"] * 3 + ["false, false", "false, true"])


STUB = r"""<script>window.DOCK = "right"; window.calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  calls.push([k].concat(a));
  if (k === "peek") return Promise.resolve({groups: [{last: true, prompt: "the prompt", bg: [{kind: "Agent", what: "x"}]}]});
  return Promise.resolve(null);
}})};
</script>"""

SETUP = r"""() => {
  window.S = (id, o) => Object.assign({id, title: "session " + id, here: true, bg: [], agents: [], path: "C:\\work\\" + id,
                                       where: "C:\\work\\" + id, age: "2h", status: "idle"}, o || {});
  window.base = {scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true};
  window.put = (...ss) => app.update(Object.assign({}, base, {sessions: ss}));
  window.order = () => [...document.querySelectorAll("#list .card[data-id]")].map(c => c.dataset.id).join("");
  dispatchEvent(new Event("pywebviewready"));
  put(S("a"), S("b"), S("c"), S("d"));
}"""
BUSY = {"status": "busy", "turn": 1}
ASK = {"status": "busy", "waiting": True}


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class Page(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
            page = page.replace("<!--report-->", f.read(), 1)
        at = page.index("<script>")
        page = page[:at] + STUB + page[at:]
        d = tempfile.mkdtemp(prefix="claude-plus-test-hold-")
        try:
            path = os.path.join(d, "page.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(page)
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
                try:
                    pg = b.new_page(viewport={"width": 280, "height": 900})
                    pg.goto("file:///" + path.replace("\\", "/"))
                    cls.o = cls.drive(pg)
                finally:
                    b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @staticmethod
    def drive(pg):
        o = {}
        pg.evaluate(SETUP)
        pg.wait_for_timeout(300)
        order = lambda: pg.evaluate("order()")
        put = lambda *ss: (pg.evaluate("ss => put(...ss.map(([id, o]) => S(id, o)))", [list(s) for s in ss]),
                           pg.wait_for_timeout(250))
        mid = lambda sid: pg.evaluate("""id => { const r = document.querySelector(`.card[data-id="${id}"]`).getBoundingClientRect();
                                        return [r.left + r.width / 2, r.top + r.height / 2]; }""", sid)
        here = lambda on, front: (pg.evaluate("([on, front]) => app.here(on, front)", [on, front]), pg.wait_for_timeout(250))
        o["start"] = order()
        # 1. the pointer resting on the list: d turning green stays where it is
        pg.mouse.move(*mid("c"))
        pg.mouse.move(*[v + 1 for v in mid("c")])
        put(("a", {}), ("b", {}), ("c", {}), ("d", BUSY))
        o["resting"] = order()
        # the panel says the pointer is on it: still held
        here(True, False)
        o["sayOn"] = order()
        # the pointer went to another window and the page heard nothing: the panel says so, the order comes in
        here(False, False)
        o["sayOff"] = order()
        # 2. back on the list (the panel says so too): held again; leaving the list the ordinary way applies it
        pg.mouse.move(*mid("b"))
        pg.mouse.move(*[v + 1 for v in mid("b")])
        here(True, False)
        put(("a", {}), ("b", {}), ("c", ASK), ("d", BUSY))
        o["back"] = order()
        pg.mouse.move(140, 20)  # the header, out of the list
        pg.wait_for_timeout(250)
        o["left"] = order()
        here(False, False)
        # 3. a click on a card leaves it the keyboard, in a page Chromium counts focused
        pg.mouse.click(*mid("a"))
        pg.mouse.move(140, 20)
        pg.wait_for_timeout(250)
        o["focus"] = pg.evaluate("() => [document.hasFocus(), document.activeElement.dataset.id || null]")
        here(False, True)  # the panel in front: the keyboard's hold stands
        put(("a", {}), ("b", BUSY), ("c", ASK), ("d", BUSY))
        o["kbdFront"] = order()
        here(False, False)  # another window in front: the order comes in, the card keeps the keyboard
        o["kbdAway"] = order()
        o["kbdKept"] = pg.evaluate("() => document.activeElement.dataset.id || null")
        # 4. an opened card (the pointer resting on a card) holds it until the pointer is off the panel
        pg.mouse.move(*mid("a"))
        pg.mouse.move(*[v + 1 for v in mid("a")])
        here(True, False)
        pg.wait_for_timeout(1500)
        o["peek"] = pg.evaluate("() => !!document.querySelector('.xp, .xbox')")
        put(("a", ASK), ("b", BUSY), ("c", ASK), ("d", BUSY))
        o["peekHeld"] = order()
        here(False, False)
        pg.wait_for_timeout(300)
        o["peekGone"] = pg.evaluate("() => !document.querySelector('.xp:not(.gone), .xbox')")
        o["peekAway"] = order()
        return o

    def test_resting_pointer_holds_until_the_panel_says_it_left(self):
        o = self.o
        self.assertEqual(o["start"], "abcd")
        self.assertEqual(o["resting"], "abcd")  # nothing jumps under the pointer
        self.assertEqual(o["sayOn"], "abcd")
        self.assertEqual(o["sayOff"], "dabc")  # the working card up, without a pointerleave

    def test_leaving_the_list_still_applies_it(self):
        self.assertEqual(self.o["back"], "dabc")
        self.assertEqual(self.o["left"], "cdab")  # asking first, then working

    def test_keyboard_hold_only_while_in_front(self):
        o = self.o
        self.assertEqual(o["focus"], [True, "a"])  # the stuck state: focused page, the card active
        self.assertEqual(o["kbdFront"], "cdab")
        self.assertEqual(o["kbdAway"], "cbda")
        self.assertEqual(o["kbdKept"], "a")

    def test_opened_card_closes_and_lets_go(self):
        o = self.o
        self.assertTrue(o["peek"])
        self.assertEqual(o["peekHeld"], "cbda")
        self.assertTrue(o["peekGone"])
        self.assertEqual(o["peekAway"], "acbd")  # asking a before c (stable: a came first), then working b, d


if __name__ == "__main__":
    unittest.main(verbosity=1)
