# A new screenshot makes itself known in the strip (asked 2026-12-28: "When a new picture is added to the picture
# strip, the added box should make itself known there ... The user cannot tell where it was added"). Fails on the code
# before it (no shot_arrivals(), no mark in the page). Covers:
#   - agent-panel.pyw shot_arrivals(): nothing there at the panel's start is new; a capture time the keeper adds later
#     is, ranked newest first; it stays new through redraws, until seen, SHOT_NEW_FOR, or a newer one more than
#     SHOT_BURST after it;
#   - Panel.update_strip() on a stand-in panel: the pictures at start unmarked; one saved later handed to the page as
#     new; one saved while the strip is hidden handed over when it shows; a card seen (shot_seen()) unmarked for good;
#     StripApi.seen() queues it for the poll loop;
#   - agent-shots.html in headless Edge (Playwright, real time) at a page scale of 1, 1.5 and 2.25: a new card opens in
#     its place with three pulses, the cards it moved glide, the one pushed out fades, then the quiet mark stays; a
#     redraw mid-arrival goes on where it was, a redraw with only the marks changed keeps the elements; shown again it
#     does not arrive again, one that came while hidden arrives when shown; several new: the newest the strongest;
#     pointed at for 400 ms or pressed: seen, said to the panel, unmarked though the panel still sends it; the mark
#     leaving on the panel's word fades; out of sight: scrolled to, or with the pointer on the strip a sign at that
#     edge and nothing scrolled until the pointer leaves; reduced motion: the mark alone; the mark covers no
#     neighbour and moves nothing.
# Run: python -I tools/test-strip-arrival.py   (STRIP_ARRIVAL_SHOTS=<folder> keeps a picture of each state)
import ast, http.server, json, os, queue, shutil, socket, tempfile, threading, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
HTML = os.path.join(ROOT, "agent-shots.html")
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
SHOTS = os.environ.get("STRIP_ARRIVAL_SHOTS")


def take(funcs=(), consts=(), methods=(), classes=(), **extra):
    """The named top-level functions, constants and classes, and Panel's named methods as a class P."""
    names = lambda t: [getattr(t, "id", "")] + [getattr(e, "id", "") for e in getattr(t, "elts", [])]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(x in consts for t in n.targets for x in names(t))]
    keep += [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in funcs + classes]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


class Arrivals(unittest.TestCase):
    def setUp(self):
        ns = take(funcs=("shot_arrivals",), consts=("SHOT_NEW_FOR", "SHOT_BURST"))
        self.arr, self.limit, self.burst = ns["shot_arrivals"], ns["SHOT_NEW_FOR"], ns["SHOT_BURST"]
        self.f = {"known": None, "new": {}, "last": 0}

    def test_what_is_there_at_start_is_never_new(self):
        self.assertEqual(self.arr(self.f, [1.0, 2.0, 3.0], 100), {})
        self.assertEqual(self.arr(self.f, [1.0, 2.0, 3.0], 101), {})

    def test_one_saved_later_is_new_and_stays_new_through_redraws(self):
        self.arr(self.f, [1.0, 2.0], 100)
        self.assertEqual(self.arr(self.f, [1.0, 2.0, 5.0], 105), {5.0: 0})
        for t in (106, 150, 300):
            self.assertEqual(self.arr(self.f, [1.0, 2.0, 5.0], t), {5.0: 0})

    def test_several_at_once_newest_first(self):
        self.arr(self.f, [1.0], 100)
        self.assertEqual(self.arr(self.f, [1.0, 5.0, 6.0], 105), {6.0: 0, 5.0: 1})

    def test_quick_succession_keeps_both_and_a_later_one_takes_the_mark(self):
        self.arr(self.f, [1.0], 100)
        self.arr(self.f, [1.0, 5.0], 105)
        self.assertEqual(self.arr(self.f, [1.0, 5.0, 6.0], 105 + self.burst), {6.0: 0, 5.0: 1})
        self.assertEqual(self.arr(self.f, [1.0, 5.0, 6.0, 7.0], 106 + 2 * self.burst), {7.0: 0})

    def test_the_time_limit(self):
        self.arr(self.f, [], 100)
        self.arr(self.f, [5.0], 100)
        self.assertEqual(self.arr(self.f, [5.0], 100 + self.limit), {5.0: 0})
        self.assertEqual(self.arr(self.f, [5.0], 101 + self.limit), {})
        self.assertEqual(self.limit, 600)

    def test_seen_never_comes_back(self):
        self.arr(self.f, [], 100)
        self.arr(self.f, [5.0], 101)
        self.f["new"].pop(5.0)
        self.assertEqual(self.arr(self.f, [5.0], 102), {})

    def test_a_newer_one_seen_still_takes_the_older_ones_mark(self):
        self.arr(self.f, [], 100)
        self.arr(self.f, [5.0], 101)
        self.arr(self.f, [5.0, 6.0], 101 + self.burst + 5)
        self.f["new"].pop(6.0)
        self.assertEqual(self.arr(self.f, [5.0, 6.0], 130), {})


class FakeShots:
    def __init__(self, ats):
        self.index = [{"at": a} for a in ats]
        self.open, self.dropped = [], set()

    def on(self):
        return True

    def alive(self, at):
        return True

    def latest(self, n, pins):
        recent = [e["at"] for e in reversed(self.index)][:n]
        return [{"at": a, "path": r"C:\x\app_title_2026-12-28_1432.png", "pin": False, "pastes": []} for a in recent]


class Strip:
    def __init__(self):
        self.calls = []

    def evaluate_js(self, js):
        self.calls.append(js)

    def items(self):
        js = [c for c in self.calls if c.startswith("shotStrip.update(")][-1]
        return json.JSONDecoder().raw_decode(js[len("shotStrip.update("):])[0]


class Panel(unittest.TestCase):
    """Panel.update_strip() on a stand-in panel: what the page is handed."""

    def make(self, ats):
        user32 = type("U", (), {"ShowWindow": lambda *a: 0, "SetWindowLongPtrW": lambda *a: 0})()
        ns = take(funcs=("shot_arrivals", "shot_pastes"), consts=("SHOT_NEW_FOR", "SHOT_BURST", "SHOT_N", "SHOT_H"),
                  methods=("update_strip", "keeping", "shot_seen", "boxed_for"), classes=("StripApi",),
                  json=json, os=os, time=__import__("time"), user32=user32, put=lambda *a: None,
                  shot_label=lambda p: ("title", "14:32"))
        p = ns["P"]()
        p.__dict__.update(strip_ready=True, hwnd=1, strip_hwnd=2, strip_drag=None, strip_shown=True, view_ready=False, view_shown=True,
                          pins=[], shots=FakeShots(ats), visible=True, strip_on=True, reply_on=False, strip_key=None,
                          view_at=None, strip=Strip(), shot_fresh={"known": None, "new": {}, "last": 0},
                          events=queue.Queue(), boxed={}, box_lock=threading.RLock())
        for m in ("push_head", "place_reply", "view_close", "feed_view", "zoom", "save_pins"):
            setattr(p, m, lambda *a, **k: None)
        p.head_state = lambda: None
        p.strip_rect = lambda n, head=False: ((0, 0, 500, 72), max(1, n), 1.0)
        return p, ns

    def news(self, p):
        return {i["at"]: i["new"] for i in p.strip.items()}

    def test_start_then_a_new_one_then_seen(self):
        p, ns = self.make([1.0, 2.0, 3.0])
        p.update_strip()
        self.assertEqual(self.news(p), {3.0: None, 2.0: None, 1.0: None})
        p.shots.index.append({"at": 4.0})
        p.update_strip()
        self.assertEqual(self.news(p), {4.0: 0, 3.0: None, 2.0: None})
        self.assertIn(", true)", p.strip.calls[-2])  # same window: the cards glide
        p.update_strip()  # a redraw: still new
        self.assertEqual(self.news(p)[4.0], 0)
        api = ns["StripApi"](p)
        api.seen(4.0)
        self.assertEqual(p.events.get_nowait(), "seen:4.0")
        p.shot_seen(4.0)
        self.assertEqual(self.news(p)[4.0], None)
        p.update_strip()
        self.assertEqual(self.news(p)[4.0], None)

    def test_one_saved_while_the_strip_is_hidden_is_new_when_it_shows(self):
        p, _ = self.make([1.0])
        p.update_strip()
        p.strip_on = False
        p.update_strip()
        p.shots.index.append({"at": 2.0})
        p.update_strip()
        self.assertEqual(p.strip.items(), [])
        p.strip_on = True
        p.update_strip()
        self.assertEqual(self.news(p), {2.0: 0, 1.0: None})

    def test_a_restart_marks_nothing(self):
        p, _ = self.make([1.0, 2.0])
        p.shots.index.append({"at": 9.0})
        p.update_strip()
        self.assertEqual(set(self.news(p).values()), {None})


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


STUB = """<script>
window.__seen = []; window.__n = 0;
window.pywebview = {api: {ready() {}, press() { return Promise.resolve(++window.__n); }, release() { return Promise.resolve(false); },
  seen(at) { window.__seen.push(at); window.__seenT = performance.now(); }, enlarge() {}, pin() {}, copy() { return Promise.resolve(true); }, close() {},
  resize() {}, unsize() {}}};
</script>"""


def card(at, new=None, title=None):
    return {"at": at, "name": "app_t%d_2026-12-28_1432.png" % at, "pin": False, "num": 1,
            "title": title or "Window title %d" % at, "when": "14:32", "paste": None, "new": new}


# the state of every card and the mark's geometry, read in the page
READ = """() => [...document.querySelectorAll('#shots .shot:not(.ghost)')].map(el => {
  const pic = el.querySelector('.pic'), cs = getComputedStyle(pic), tag = el.querySelector('.new-tag');
  return {at: Number(el.dataset.at), cls: el.className, tag: tag ? tag.className : null,
    border: cs.borderTopColor, shadow: cs.boxShadow, label: pic.getAttribute('aria-label'),
    anims: el.getAnimations({subtree: true}).map(a => a.animationName || 'js'),
    rect: (r => [r.left, r.top, r.width, r.height])(el.getBoundingClientRect()),
    layout: [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight],
    pin: (r => [r.left, r.top])(el.querySelector('.pin').getBoundingClientRect()),
    copy: (r => [r.left, r.top, r.right])(el.querySelector('.copy').getBoundingClientRect()),
    bar: el.querySelector('.bar').getBoundingClientRect().right,
    pulse: el.getAnimations({subtree: true}).filter(a => a.animationName === 'shot-pulse').map(a => a.effect.getTiming().iterations)};
})"""
BLUE = "rgb(27, 77, 245)"


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.tmp = tempfile.mkdtemp(prefix="claude-plus-test-arrival-")
        with open(HTML, encoding="utf-8") as f:
            page = f.read()
        # pywebview adds user-select: none; cursor: default to body; the bridge is the stub above
        with open(os.path.join(cls.tmp, "strip.html"), "w", encoding="utf-8") as f:
            f.write(page.replace("<head>", "<head>" + STUB, 1))
        tmp, cls.port = cls.tmp, free_port()

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", cls.port), H)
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

    def open(self, w=498, h=72, dpr=1, reduced=False):
        ctx = self.b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr,
                                 reduced_motion="reduce" if reduced else "no-preference")
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        p.goto("http://127.0.0.1:%d/strip.html" % self.port)
        p.mouse.move(w + 50, h + 50)  # the pointer off the strip
        return p

    def up(self, p, items, cols=3, glide=True):
        p.evaluate("([i, c, g]) => shotStrip.update(i, c, 64, g)", [items, cols, glide])
        return {c["at"]: c for c in p.evaluate(READ)}

    def shot(self, p, name):
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            p.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def check_arrival(self, dpr):
        p = self.open(dpr=dpr)
        at_start = self.up(p, [card(3), card(2), card(1)], glide=False)
        self.assertTrue(all("fresh" not in c["cls"] and not c["tag"] for c in at_start.values()), dpr)
        before = {a: c["layout"] for a, c in at_start.items()}
        now = self.up(p, [card(4, 0), card(3), card(2)])
        n = now[4]
        self.assertIn("landing", n["cls"])
        self.assertIn("top", n["cls"])
        self.assertEqual(n["tag"], "new-tag")
        self.assertEqual(n["pulse"], [3], "three pulses")
        self.assertTrue(n["label"].startswith("New screenshot. "))
        self.assertIn("js", now[3]["anims"], "the moved cards glide")
        self.assertIn("js", now[2]["anims"])
        self.assertEqual(p.evaluate("document.querySelectorAll('.shot.ghost').length"), 1, "the pushed-out one fades")
        p.wait_for_timeout(500)
        self.shot(p, "1-arriving-dpr%s" % dpr)
        # a redraw mid-arrival (another card's paste number came): the arrival goes on, not again from the start
        mid = self.up(p, [card(4, 0), card(3, title="Renamed"), card(2)])
        p.wait_for_timeout(50)
        t = p.evaluate("(a => a.currentTime - a.effect.getTiming().delay)(document.querySelector('.shot[data-at=\"4\"]')"
                       ".getAnimations({subtree: true}).find(a => a.animationName === 'shot-ring'))")
        self.assertGreater(t, 450, "a redraw restarted the arrival")
        self.assertIn("landing", mid[4]["cls"])
        self.assertEqual(p.evaluate("document.querySelectorAll('.shot.ghost').length"), 0)
        p.wait_for_timeout(1400)
        quiet = {c["at"]: c for c in p.evaluate(READ)}
        self.assertEqual(quiet[4]["border"], BLUE)
        self.assertIn("inset", quiet[4]["shadow"])
        self.assertEqual(quiet[4]["tag"], "new-tag")
        self.assertEqual([a for a in quiet[4]["anims"] if a != "js"], [], "nothing moves once it is marked")
        self.shot(p, "2-marked-dpr%s" % dpr)
        # nothing covered, nothing moved: the layout is the one of three plain cards; the mark at most 1 px out
        self.assertEqual([quiet[a]["layout"] for a in (4, 3, 2)], [before[a] for a in (3, 2, 1)])
        for c in quiet.values():
            self.assertLessEqual(c["copy"][2], c["bar"] + 0.5, "Copy stays inside the card")
        p.evaluate("document.querySelector('.shot[data-at=\"4\"]').__kept = 1")
        # only the marks change (the panel was told it was seen elsewhere): patched, the element kept, the mark fading
        gone = self.up(p, [card(4), card(3, title="Renamed"), card(2)])
        self.assertEqual(p.evaluate("document.querySelector('.shot[data-at=\"4\"]').__kept"), 1)
        self.assertNotIn("fresh", gone[4]["cls"])
        self.assertEqual(gone[4]["tag"], "new-tag bye", "the tag fades out")
        p.wait_for_timeout(300)
        self.assertIsNone(p.evaluate(READ)[0]["tag"])
        self.assertEqual(gone[4]["layout"], quiet[4]["layout"])
        self.shot(p, "3-seen-dpr%s" % dpr)

    def test_arrival_at_each_scale(self):
        for dpr in (1, 1.5, 2.25):
            with self.subTest(dpr=dpr):
                self.check_arrival(dpr)

    def test_the_ring_covers_no_neighbour(self):
        p = self.open()
        self.up(p, [card(3), card(2), card(1)], glide=False)
        self.up(p, [card(4, 0), card(3), card(2)])
        p.wait_for_timeout(400)  # the ring at its widest
        shadow = p.evaluate("getComputedStyle(document.querySelector('.shot[data-at=\"4\"] .pic')).boxShadow")
        self.assertIn("0px 0px 0px 1px", shadow)  # 1 px out of a card; the gaps are 6 px across and 4 px down
        gaps = p.evaluate("getComputedStyle(document.getElementById('shots')).gap")
        self.assertEqual(gaps, "4px 6px")

    def test_shown_again_does_not_arrive_again_and_one_that_came_hidden_does(self):
        p = self.open()
        self.up(p, [card(3), card(2), card(1)], glide=False)
        self.up(p, [card(4, 0), card(3), card(2)])
        p.wait_for_timeout(1800)
        self.up(p, [], glide=False)  # hidden
        back = self.up(p, [card(4, 0), card(3), card(2)], glide=False)
        self.assertNotIn("landing", back[4]["cls"])
        self.assertIn("fresh", back[4]["cls"])
        self.assertEqual(back[4]["tag"], "new-tag")
        self.up(p, [], glide=False)
        came = self.up(p, [card(5, 0), card(4, 1), card(3)], glide=False)  # saved while the strip was hidden
        self.assertIn("landing", came[5]["cls"])
        self.assertNotIn("landing", came[4]["cls"])

    def test_several_the_newest_strongest(self):
        p = self.open()
        self.up(p, [card(3), card(2), card(1)], glide=False)
        both = self.up(p, [card(5, 0), card(4, 1), card(3)])
        self.assertIn("top", both[5]["cls"])
        self.assertNotIn("top", both[4]["cls"])
        self.assertIn("fresh", both[4]["cls"])
        self.assertEqual(both[5]["pulse"], [3])
        self.assertEqual(both[4]["pulse"], [], "only the newest pulses")
        p.wait_for_timeout(1800)
        c = {c["at"]: c for c in p.evaluate(READ)}
        self.assertEqual(c[5]["border"], BLUE)
        self.assertEqual(c[4]["border"], "rgb(99, 131, 245)")  # --sel-line
        self.shot(p, "4-several")

    def test_pointed_at_or_pressed_is_seen(self):
        p = self.open()
        self.up(p, [card(3), card(2), card(1)], glide=False)
        self.up(p, [card(5, 0), card(4, 1), card(3)])
        p.wait_for_timeout(1800)
        # a pass: the pointer on it for 150 ms, then on the next card (events dispatched, so the timing is exact)
        p.evaluate("""async () => {
          const move = el => el.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, pointerType: 'mouse',
            clientX: Math.random() * 100, clientY: Math.random() * 50}));
          move(document.querySelector('.shot[data-at="5"] .pic'));
          await new Promise(r => setTimeout(r, 150));
          move(document.querySelector('.shot[data-at="3"] .pic'));
          await new Promise(r => setTimeout(r, 500));
        }""")
        self.assertEqual(p.evaluate("window.__seen"), [], "a pass is not seeing it")
        # resting on it with the real mouse: seen once it has been on it 400 ms
        r = p.evaluate("(r => [r.left, r.top, r.width, r.height])(document.querySelector('.shot[data-at=\"5\"]').getBoundingClientRect())")
        t0 = p.evaluate("performance.now()")
        p.mouse.move(r[0] + 60, r[1] + 45)
        p.wait_for_function("window.__seen.length > 0", timeout=3000)
        self.assertEqual(p.evaluate("window.__seen"), [5])
        self.assertGreaterEqual(p.evaluate("window.__seenT") - t0, 390)
        again = self.up(p, [card(5, 0), card(4, 1), card(3)])  # the panel has not heard yet
        self.assertNotIn("fresh", again[5]["cls"])
        r4 = p.evaluate("(r => [r.left, r.top])(document.querySelector('.shot[data-at=\"4\"] .copy').getBoundingClientRect())")
        p.mouse.move(r4[0] + 5, r4[1] + 5)
        p.mouse.down()
        p.mouse.up()
        self.assertEqual(p.evaluate("window.__seen"), [5, 4])
        self.assertIsNone(p.evaluate(READ)[1]["tag"], "a press takes the tag at once")

    def test_out_of_sight_scrolled_to_or_signed_while_the_pointer_is_on_it(self):
        # one row in sight, the new card in the third row (two pinned rows above it)
        p = self.open(w=186, h=72)
        pinned = [dict(card(a), pin=True) for a in (10, 11)]
        self.up(p, pinned + [card(3), card(2)], cols=1, glide=False)
        p.mouse.move(90, 40)  # the pointer on the strip
        p.evaluate("document.getElementById('strip').scrollTop = 0")
        self.up(p, pinned + [card(4, 0), card(3)], cols=1)
        p.wait_for_timeout(300)
        self.assertEqual(p.evaluate("document.getElementById('strip').scrollTop"), 0, "scrolled under the pointer")
        self.assertEqual(p.evaluate("document.getElementById('newer').className"), "down")
        self.assertTrue(p.evaluate("getComputedStyle(document.getElementById('newer')).display !== 'none'"))
        p.wait_for_function("getComputedStyle(document.getElementById('newer')).opacity === '1'")  # frames come by rAF
        self.shot(p, "5-out-of-view-sign")
        p.mouse.move(400, 300)  # off the strip
        p.wait_for_timeout(600)
        st = p.evaluate("document.getElementById('strip').scrollTop")
        self.assertGreater(st, 0)
        self.assertEqual(p.evaluate("document.getElementById('newer').className"), "")
        r = p.evaluate("(r => [r.top, r.bottom])(document.querySelector('.shot[data-at=\"4\"]').getBoundingClientRect())")
        self.assertGreaterEqual(r[0], 0)
        self.assertLessEqual(r[1], 72)
        self.shot(p, "6-out-of-view-scrolled")
        # the pointer away from the start: scrolled at once, no sign
        p2 = self.open(w=186, h=72)
        self.up(p2, pinned + [card(3), card(2)], cols=1, glide=False)
        self.up(p2, pinned + [card(4, 0), card(3)], cols=1)
        p2.wait_for_timeout(600)
        self.assertGreater(p2.evaluate("document.getElementById('strip').scrollTop"), 0)
        self.assertEqual(p2.evaluate("document.getElementById('newer').className"), "")

    def test_reduced_motion_the_mark_alone(self):
        p = self.open(reduced=True)
        self.up(p, [card(3), card(2), card(1)], glide=False)
        c = self.up(p, [card(4, 0), card(3), card(2)])
        self.assertNotIn("landing", c[4]["cls"])
        self.assertEqual(c[4]["pulse"], [])
        self.assertEqual([x for x in c[3]["anims"]], [], "no glide")
        self.assertEqual(p.evaluate("document.querySelectorAll('.shot.ghost').length"), 0)
        self.assertEqual(c[4]["border"], BLUE)
        self.assertEqual(c[4]["tag"], "new-tag")


if __name__ == "__main__":
    unittest.main(verbosity=1)
