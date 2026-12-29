# A held scroll bar thumb follows the pointer's height wherever the pointer goes (asked 2026-12-29: dragging the Reply
# window's bar, the scroll jumped back when the mouse slipped a little to the right of it). Chromium on Windows puts a
# held thumb back where its drag began once the pointer is some eight bar widths to the side, and the page hears no
# pointer move while its bar is dragged; the thumb drag block (the same in agent-reply.html, agent-panel.html,
# agent-shots.html and agent-column.html: memory/look.md § Scroll bars) lays a see-through cover on a thumb while the
# mouse rests on it and drives the drag itself.
#
# In the real pages in headless Edge with their scroll bars shown, with Playwright's mouse (CDP input, through the
# browser's whole input path, as a real mouse):
#   - Drags, at scales 1 and 1.5: the Reply window's replies, its History list, a table's sideways bar and the bar kept
#     at the bottom edge for it (#hbar), the panel's list and settings, the strip, the opened card's column: the thumb
#     held, the pointer 5, 50, 200 and 500 px to the right and to the left (a sideways bar: above and below), outside
#     the page, and back: the scroll never moves while the pointer only goes sideways, follows its height off the bar,
#     reaches both ends past the window's edges, and is where it was when the pointer comes back.
#   - What the bar did stays: a press in the track still pages, the wheel over the thumb still scrolls, the box being
#     typed in keeps the keyboard, the window's grip beside the bar is still pressed and never taken by a thumb drag,
#     a reply arriving during the drag does not move the replies under the held thumb, the replies hear no
#     pointerleave for the cover and one when the pointer really leaves, the thumb looks hovered as Chromium draws it.
#   - The cover lies on the thumb Chromium paints (found on the screenshot's pixels) at scales 1, 1.5 and 2.25, on
#     a scrollbar-width bar, a ::-webkit-scrollbar bar and a bar in the system's own look; it is gone once the pointer
#     leaves; the four copies of the block are the same.
# Fails on the code before (no block: the scroll goes back to where the drag began at 200 and 500 px).
# Run: python -I tools/test-thumb-drag.py
import importlib.util
import io
import os
import re
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("test_reply_page", os.path.join(HERE, "test-reply.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)  # its page_html(), EDGE and SAFE_FLAGS; its tests are not run
try:
    from playwright.sync_api import sync_playwright
    from PIL import Image
except ImportError:
    sync_playwright = None

PAGES = ("agent-reply.html", "agent-panel.html", "agent-shots.html", "agent-column.html")
BLOCK = re.compile(r"/\* thumb drag \{.*?/\* \} thumb drag \*/", re.S)

# the reply page: 40 replies, a wide and tall table, the History list long enough to scroll
def table(rows, cols=48):  # wider than the page however its words break: each cell keeps its padding and borders
    return "| " + " | ".join("c%d" % i for i in range(cols)) + " |\\n|" + "---|" * cols + "\\n" + \
        "".join("| " + " | ".join("%d" % r for i in range(cols)) + " |\\n" for r in range(rows))
REPLY = r"""<script>
T_API.resize = edge => { (T.resizes = T.resizes || []).push(edge); return Promise.resolve(null); };
const reps = n => Array.from({length: n}, (_, i) => ({id: "m" + i, when: "10:" + String(i).padStart(2, "0"),
  text: "Reply " + i + ", a paragraph of text that runs on for a while so the page is long.\n\nMore of reply " + i + "."}));
window.st = n => ({sid: "s1", name: "x", replies: reps(n), answers: {}, selections: [], note: "", pins: [],
  history: {more: false, rows: [{id: "", latest: true, when: "", text: "the last prompt"}].concat(Array.from({length: 60},
    (_, i) => ({id: "h" + i, when: "09:" + String(i % 60).padStart(2, "0"), text: "prompt " + i})))}});
reply.show(st(40));
window.wide = () => reply.show(Object.assign(st(1), {replies: [{id: "w1", when: "11:00", text: "A wide table.\n\n%s"}]}));
window.tall = () => reply.show(Object.assign(st(1), {replies: [{id: "w2", when: "11:01", text: "A wide, tall table.\n\n%t"}]}));
window.done = true;
</script>""".replace("%s", table(3)).replace("%t", table(40))

PANEL_STUB = r"""<script>window.DOCK = "right"; window.calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { calls.push(k); return Promise.resolve(null); }})};
</script>"""
PANEL_SETUP = r"""() => {
  const S = (id, o) => Object.assign({id, title: "session " + id, here: true, bg: [], agents: [], path: "C:\\work\\" + id,
                                      folder: "w" + id, age: "2h", hidden: false, headless: false}, o || {});
  const ss = [];
  for (let i = 0; i < 60; i++) ss.push(S("s" + i, i < 20 ? {status: "idle"} : {status: null}));
  dispatchEvent(new Event("pywebviewready"));
  app.update({scanned: true, ready: true, error: null, dbl: 500, claude: null, limits: {}, sessions: ss});
}"""
STRIP_STUB = """<script>
window.pywebview = {api: {ready() {}, press() { return Promise.resolve(1); }, release() { return Promise.resolve(false); },
  seen() {}, enlarge() {}, pin() {}, copy() { return Promise.resolve(true); }, close() {}, resize() {}, unsize() {}}};
</script>"""
CARDS = [{"at": i, "name": "app_t_2026-12-28_14%02d.png" % i, "pin": False, "num": i + 1, "title": "Window %d" % i,
          "when": "14:%02d" % i, "paste": None, "new": None} for i in range(30)]
GROUPS = [{"last": i == 0, "prompt": "prompt %d" % i, "bg": [{"kind": "Agent", "what": "work %d.%d" % (i, j)} for j in range(4)]}
          for i in range(12)]

# the bar of el (v: the vertical one) in client px, its scroll and its range
BAR = r"""([expr, v]) => {
  const el = eval(expr), d = document.documentElement, view = el === d;
  let x0, y0, cw, ch, t;
  if (view) { x0 = 0; y0 = 0; cw = d.clientWidth; ch = d.clientHeight; t = v ? innerWidth - cw : innerHeight - ch; }
  else { const r = el.getBoundingClientRect(), cs = getComputedStyle(el); x0 = r.left + el.clientLeft; y0 = r.top + el.clientTop;
    cw = el.clientWidth; ch = el.clientHeight;
    t = v ? r.width - el.clientLeft - cw - parseFloat(cs.borderRightWidth) : r.height - el.clientTop - ch - parseFloat(cs.borderBottomWidth); }
  return {x: v ? x0 + cw : x0, y: v ? y0 : y0 + ch, w: v ? t : cw, h: v ? ch : t,
          s: v ? el.scrollTop : el.scrollLeft, max: v ? el.scrollHeight - ch : el.scrollWidth - cw};
}"""
SCROLL = "([expr, v, s]) => { const el = eval(expr); if (s !== null) { if (v) el.scrollTop = s; else el.scrollLeft = s; } return v ? el.scrollTop : el.scrollLeft; }"
COVER = "() => { const c = document.getElementById('thumbcover'); if (!c || getComputedStyle(c).display === 'none') return null; const r = c.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }"


IN = 2.5  # where across a bar the pointer goes: on the thumb, clear of a grip over its far edge (the strip's covers 6 px)
SCAN = 0.5  # where across a bar its pixels are read, as a share of its width: inside every kind of thumb, past the
#            strip's close buttons, which lie on the near part of its bar (the grip over the far part is see-through)


def thumb_run(p, bar, v, scale):
    """The thumb Chromium painted on the bar, from the screenshot: (start, end) along the bar in client px."""
    img = Image.open(io.BytesIO(p.screenshot(scale="device"))).convert("L")
    if v:
        x = round((bar["x"] + bar["w"] * SCAN) * scale)
        line = [img.getpixel((x, y)) for y in range(round(bar["y"] * scale), round((bar["y"] + bar["h"]) * scale))]
    else:
        y = round((bar["y"] + bar["h"] * SCAN) * scale)
        line = [img.getpixel((x, y)) for x in range(round(bar["x"] * scale), round((bar["x"] + bar["w"]) * scale))]
    track = max(set(line), key=line.count)
    runs, st = [], None
    for i, c in enumerate(line + [track]):
        dark = c < track - 6
        if dark and st is None:
            st = i
        if not dark and st is not None:
            runs.append((st, i))
            st = None
    if not runs:
        raise AssertionError("no thumb painted on the bar %s (track %s)" % (bar, track))
    a, b = max(runs, key=lambda r: r[1] - r[0])
    base = bar["y"] if v else bar["x"]
    return base + a / scale, base + b / scale


FREE = """([expr, v, a, z, across]) => {  // a point on the thumb that the page leaves open (the strip's close buttons lie on its bar)
  const el = eval(expr), mid = (a + z) / 2;
  for (let i = 0; i <= (z - a) / 2; i += 1)
    for (const at of [mid + i, mid - i]) {
      const t = v ? document.elementFromPoint(across, at) : document.elementFromPoint(at, across);
      if (t === el) return at;
    }
  return null;
}"""


def free(p, expr, v, a, z, across):
    at = p.evaluate(FREE, [expr, v, a, z, across])
    if at is None:
        raise AssertionError("the whole thumb lies under something else")
    return at


class Pages:
    """Every page under test, written once with its stand-in panel API."""
    def __init__(self, d):
        self.d = d
        with open(os.path.join(d, "reply.html"), "w", encoding="utf-8") as f:
            f.write(tr.page_html(REPLY, pywebview=True))
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:
            page = page.replace("<!--report-->", f.read(), 1)
        at = page.index("<script>")
        with open(os.path.join(d, "panel.html"), "w", encoding="utf-8") as f:
            f.write(page[:at] + PANEL_STUB + page[at:])
        with open(os.path.join(ROOT, "agent-shots.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(d, "strip.html"), "w", encoding="utf-8") as f:
            f.write(page.replace("<head>", "<head>" + STRIP_STUB, 1))
        with open(os.path.join(ROOT, "agent-column.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(d, "column.html"), "w", encoding="utf-8") as f:
            f.write(page.replace("<head>", "<head><script>window.pywebview = {api: {hover() {}, ready() {}}};</script>", 1))

    def url(self, name):
        return "file:///" + os.path.join(self.d, name).replace("\\", "/")

    def open(self, b, which, scale=1):
        size = {"reply": (820, 700), "panel": (280, 600), "strip": (186, 150), "column": (300, 200)}[which]
        p = b.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=scale)
        p.goto(self.url(which + ".html"))
        if which == "reply":
            p.wait_for_function("window.done")
        elif which == "panel":
            p.evaluate(PANEL_SETUP)
        elif which == "strip":
            p.evaluate("(i) => shotStrip.update(i, 1, 64, false)", CARDS)
        else:
            p.evaluate("(g) => col.fill(g)", GROUPS)
        p.wait_for_timeout(400)
        return p


# (name, page, element, vertical, preparation)
CASES = (
    ("replies", "reply", "document.getElementById('body')", True, None),
    ("History list", "reply", "document.querySelector('.hrows')", True, None),
    ("a table's sideways bar", "reply", "document.querySelector('#replies div.table')", False,
     "wide(); setTimeout(() => { const b = document.getElementById('body'); b.scrollTop = 0; }, 50)"),
    ("the bar kept at the bottom edge", "reply", "document.getElementById('hbar')", False,
     "tall(); setTimeout(() => { const b = document.getElementById('body'); b.scrollTop = 200; b.dispatchEvent(new Event('scroll')); }, 50)"),
    ("panel list", "panel", "document.getElementById('list')", True, None),
    ("settings", "panel", "document.getElementById('prefs')", True,
     "openPrefs(); document.getElementById('prefs').insertAdjacentHTML('beforeend', '<div style=\"height:3000px\"></div>')"),
    ("strip", "strip", "document.getElementById('strip')", True, None),
    ("opened card's column", "column", "document.body", True, None),
)


def drag(p, expr, v):
    """The thumb held and the pointer taken sideways, out of the page, to both ends and back; what the scroll did."""
    bar = p.evaluate(BAR, [expr, v])
    if bar["max"] < 50 or min(bar["w"], bar["h"]) <= 0:
        return {"error": "no bar to drag: %s" % bar}
    across = bar["x"] + IN if v else bar["y"] + IN
    for frac in [0.3 + i / 40 for i in range(16)]:  # a place where the page leaves some of the thumb open (the strip's close buttons)
        p.evaluate(SCROLL, [expr, v, round(bar["max"] * frac)])
        p.wait_for_timeout(50)
        bar = p.evaluate(BAR, [expr, v])
        a, b = thumb_run(p, bar, v, p.evaluate("devicePixelRatio"))
        along = p.evaluate(FREE, [expr, v, a, b, across])
        if along is not None:
            break
    else:
        raise AssertionError("the whole thumb lies under something else")
    at = (lambda al, ac: (ac, al)) if v else (lambda al, ac: (al, ac))
    s = lambda: p.evaluate(SCROLL, [expr, v, None])
    W, H = p.evaluate("[innerWidth, innerHeight]")
    o = {"steps": []}
    p.mouse.move(2, 2)
    p.mouse.move(*at(along, across), steps=3)
    p.wait_for_timeout(30)
    s0 = s()
    p.mouse.down()
    p.mouse.move(*at(along + 30, across), steps=4)
    s1 = s()
    o["moved"] = s1 - s0
    for off in (5, 50, 200, 500, -5, -50, -200, -500):
        p.mouse.move(*at(along + 30, across + off), steps=5)
        side = s()
        p.mouse.move(*at(along + 45, across + off), steps=3)
        further = s()
        p.mouse.move(*at(along + 30, across), steps=5)
        back = s()
        o["steps"].append({"off": off, "side": side - s1, "further": further - s1, "back": back - s1})
    lo, hi = (-300, (H if v else W) + 300)
    p.mouse.move(*at(lo, across + 200), steps=6)
    o["top"] = s()
    p.mouse.move(*at(hi, across + 200), steps=6)
    o["bottom"] = s() - bar["max"]
    p.mouse.move(*at(lo, across - 500), steps=6)
    o["top2"] = s()
    p.mouse.move(*at(along + 30, across), steps=6)
    o["home"] = s() - s1
    p.mouse.up()
    p.mouse.move(2, 2)
    p.wait_for_timeout(50)
    o["cover after"] = p.evaluate(COVER)
    return o


@unittest.skipUnless(tr.EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class ThumbDrag(unittest.TestCase):
    o = {}

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="claude-plus-test-thumb-")
        try:
            pages = Pages(d)
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=tr.EDGE, headless=True, args=list(tr.SAFE_FLAGS),
                                       ignore_default_args=["--hide-scrollbars"])
                try:
                    for scale in (1, 1.5):
                        for name, which, expr, v, prep in CASES:
                            p = pages.open(b, which, scale)
                            if prep:
                                p.evaluate(prep)
                                p.wait_for_timeout(300)
                            try:
                                cls.o[("drag", name, scale)] = drag(p, expr, v)
                            except Exception as e:  # noqa: BLE001 - reported by the test that reads it
                                cls.o[("drag", name, scale)] = {"error": repr(e)}
                            p.close()
                    cls.o["kept"] = cls.kept(b, pages)
                    cls.o["geometry"] = cls.geometry(b, pages)
                finally:
                    b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @staticmethod
    def kept(b, pages):
        """What the bar did before stays: track, wheel, keyboard, grip, a new reply, leave events, the hovered look."""
        o = {}
        body = "document.getElementById('body')"
        p = pages.open(b, "reply")
        p.evaluate("""() => { window.leaves = 0; document.getElementById('body').addEventListener('pointerleave', () => leaves++);
          document.querySelector('#foot .ans').focus(); }""")
        o["focus before"] = p.evaluate("document.activeElement.className")
        bar = p.evaluate(BAR, [body, True])
        p.evaluate(SCROLL, [body, True, round(bar["max"] * 0.3)])
        bar = p.evaluate(BAR, [body, True])
        a, z = thumb_run(p, bar, True, 1)
        x, y = bar["x"] + IN, (a + z) / 2
        p.mouse.move(300, 300)
        p.mouse.move(x, y, steps=4)  # from the replies onto the thumb
        p.wait_for_timeout(50)
        o["leaves onto the thumb"] = p.evaluate("leaves")
        o["hovered look"] = Image.open(io.BytesIO(p.screenshot(clip={"x": bar["x"] + bar["w"] * SCAN - 1, "y": y - 1, "width": 2, "height": 2}))).convert("RGB").getpixel((1, 1))
        s0 = p.evaluate(SCROLL, [body, True, None])
        first = p.evaluate("() => { const b = document.getElementById('body').getBoundingClientRect(); const r = [...document.querySelectorAll('#replies .reply')].find(e => e.getBoundingClientRect().bottom > b.top); return [r.dataset.id, r.getBoundingClientRect().top]; }")
        p.mouse.down()
        p.mouse.move(x, y + 20, steps=3)
        held = p.evaluate(SCROLL, [body, True, None])
        firstHeld = p.evaluate("() => { const b = document.getElementById('body').getBoundingClientRect(); const r = [...document.querySelectorAll('#replies .reply')].find(e => e.getBoundingClientRect().bottom > b.top); return [r.dataset.id, r.getBoundingClientRect().top]; }")
        p.evaluate("reply.show(st(41))")  # a new reply arrives while the thumb is held
        p.wait_for_timeout(100)
        o["new reply under the held thumb"] = [held, p.evaluate(SCROLL, [body, True, None]), firstHeld,
            p.evaluate("() => { const b = document.getElementById('body').getBoundingClientRect(); const r = [...document.querySelectorAll('#replies .reply')].find(e => e.getBoundingClientRect().bottom > b.top); return [r.dataset.id, r.getBoundingClientRect().top]; }")]
        W = p.evaluate("innerWidth")
        p.mouse.move(W - 2, y + 20, steps=3)  # over the right grip, the thumb still held
        p.mouse.up()
        p.wait_for_timeout(100)
        o["grip taken by the drag"] = p.evaluate("T.resizes || []")
        o["focus after"] = p.evaluate("document.activeElement.className")
        p.evaluate("document.activeElement.blur()")  # the box being typed in holds the replies too
        p.wait_for_timeout(300)
        o["replies after release"] = p.evaluate("document.querySelectorAll('#replies .reply').length")
        o["s0"] = s0
        del first
        # the grip beside the bar, pressed on its own, sizes the window
        p.mouse.move(W - 2, 300, steps=3)
        p.mouse.down()
        p.mouse.up()
        o["grip pressed"] = p.evaluate("T.resizes || []")
        # off the thumb to the History list: one leave
        p.evaluate("leaves = 0")
        bar = p.evaluate(BAR, [body, True])
        a, z = thumb_run(p, bar, True, 1)
        p.mouse.move(bar["x"] + IN, (a + z) / 2, steps=3)
        p.wait_for_timeout(30)
        p.mouse.move(60, 300, steps=6)
        p.wait_for_timeout(30)
        o["leaves off the thumb"] = p.evaluate("leaves")
        o["cover at rest"] = p.evaluate(COVER)
        # a press in the track pages; the wheel over the thumb scrolls
        p.evaluate(SCROLL, [body, True, 0])
        bar = p.evaluate(BAR, [body, True])
        a, z = thumb_run(p, bar, True, 1)
        p.mouse.move(bar["x"] + IN, z + 60, steps=3)
        p.mouse.down()
        p.wait_for_timeout(60)
        p.mouse.up()
        p.wait_for_timeout(300)
        o["track"] = p.evaluate(SCROLL, [body, True, None])
        bar = p.evaluate(BAR, [body, True])
        a, z = thumb_run(p, bar, True, 1)
        s1 = p.evaluate(SCROLL, [body, True, None])
        p.mouse.move(bar["x"] + IN, (a + z) / 2, steps=3)
        p.wait_for_timeout(30)
        o["cover on the thumb"] = p.evaluate(COVER)
        p.mouse.wheel(0, 100)
        p.wait_for_timeout(400)
        p.mouse.wheel(0, 100)
        p.wait_for_timeout(400)
        o["wheel"] = p.evaluate(SCROLL, [body, True, None]) - s1
        p.close()
        # the panel's list: hovered as its own :hover draws it
        p = pages.open(b, "panel")
        lst = "document.getElementById('list')"
        bar = p.evaluate(BAR, [lst, True])
        a, z = thumb_run(p, bar, True, 1)
        p.mouse.move(bar["x"] + IN, (a + z) / 2, steps=3)
        p.wait_for_timeout(50)
        o["list hovered look"] = Image.open(io.BytesIO(p.screenshot(clip={"x": bar["x"] + bar["w"] * SCAN - 1, "y": (a + z) / 2 - 1, "width": 2, "height": 2}))).convert("RGB").getpixel((1, 1))
        o["thumb-hover"] = p.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--thumb-hover').trim()")
        p.close()
        return o

    @staticmethod
    def geometry(b, pages):
        """The cover against the thumb Chromium painted, per kind of bar and scale."""
        out = []
        for scale in (1, 1.5, 2.25):
            # the kinds of bar: scrollbar-width with colours (the replies, a table's sideways one), ::-webkit-scrollbar
            # (the panel's list), the system's own (the settings); the strip's thin one lies under its close buttons
            for name, which, expr, v, prep in (CASES[0], CASES[4], CASES[5], CASES[2]):
                p = pages.open(b, which, scale)
                if prep:
                    p.evaluate(prep)
                    p.wait_for_timeout(300)
                for frac in (0, 0.5, 1):
                    bar = p.evaluate(BAR, [expr, v])
                    p.evaluate(SCROLL, [expr, v, round(bar["max"] * frac)])
                    p.mouse.move(2, 2)
                    p.wait_for_timeout(30)
                    bar = p.evaluate(BAR, [expr, v])
                    try:
                        a, z = thumb_run(p, bar, v, scale)
                        at = free(p, expr, v, a, z, bar["x"] + IN if v else bar["y"] + IN)
                    except AssertionError as e:
                        out.append({"case": name, "scale": scale, "frac": frac, "error": str(e)})
                        continue
                    mid = (bar["x"] + IN, at) if v else (at, bar["y"] + IN)
                    p.mouse.move(*mid, steps=2)
                    p.wait_for_timeout(30)
                    c = p.evaluate(COVER)
                    out.append({"case": name, "scale": scale, "frac": frac, "painted": [a, z], "bar": bar, "cover": c})
                p.close()
        return out

    def test_the_four_copies_of_the_block_are_the_same(self):
        found = []
        for name in PAGES:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                found.append(BLOCK.findall(f.read()))
        self.assertTrue(all(len(f) == 1 for f in found), [len(f) for f in found])
        self.assertEqual(len({f[0] for f in found}), 1)

    def test_the_held_thumb_follows_the_pointer_wherever_it_goes(self):
        for (kind, name, scale), o in sorted((k, v) for k, v in self.o.items() if isinstance(k, tuple)):
            with self.subTest(case=name, scale=scale):
                self.assertNotIn("error", o)
                self.assertGreater(o["moved"], 5)  # the thumb was held
                for st in o["steps"]:
                    self.assertLessEqual(abs(st["side"]), 1, st)  # only sideways: the scroll stays
                    self.assertGreater(st["further"], 5, st)  # off the bar: it follows the pointer's height
                    self.assertLessEqual(abs(st["back"]), 2, st)  # back: where it was
                self.assertLessEqual(o["top"], 1)
                self.assertGreaterEqual(o["bottom"], -1)
                self.assertLessEqual(o["top2"], 1)
                self.assertLessEqual(abs(o["home"]), 2)
                self.assertIsNone(o["cover after"])  # nothing left over the page at rest

    def test_what_the_bar_did_stays(self):
        k = self.o["kept"]
        self.assertEqual(k["leaves onto the thumb"], 0)  # the replies still have the pointer
        self.assertEqual(k["leaves off the thumb"], 1)  # and lose it once
        self.assertEqual(k["hovered look"], (174, 174, 174))  # Chromium's hovered --line thumb
        held, after, first_held, first_after = k["new reply under the held thumb"]
        self.assertEqual(held, after)
        self.assertEqual(first_held, first_after)
        self.assertEqual(k["replies after release"], 41)
        self.assertEqual(k["grip taken by the drag"], [])
        self.assertEqual(k["grip pressed"], ["r"])
        self.assertEqual(k["focus before"], k["focus after"])
        self.assertIsNone(k["cover at rest"])
        self.assertGreater(k["track"], 200)  # a page
        self.assertIsNotNone(k["cover on the thumb"])
        self.assertGreater(k["wheel"], 100)
        hx = k["thumb-hover"].lstrip("#")
        self.assertEqual(k["list hovered look"], tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4)))

    def test_the_cover_lies_on_the_painted_thumb(self):
        for g in self.o["geometry"]:
            with self.subTest(case=g["case"], scale=g["scale"], frac=g["frac"]):
                self.assertNotIn("error", g)
                c, (a, z), bar = g["cover"], g["painted"], g["bar"]
                self.assertIsNotNone(c)
                v = bar["h"] > bar["w"]
                c0, c1 = (c["y"], c["y"] + c["h"]) if v else (c["x"], c["x"] + c["w"])
                self.assertLessEqual(c0, a + 0.5)
                self.assertGreaterEqual(c1, z - 0.5)
                self.assertLessEqual(a - c0, 4)
                self.assertLessEqual(c1 - z, 4)
                across = (c["x"], c["w"], bar["x"], bar["w"]) if v else (c["y"], c["h"], bar["y"], bar["h"])
                self.assertLessEqual(abs(across[0] - across[2]), 1)
                self.assertLessEqual(abs(across[1] - across[3]), 1)


if __name__ == "__main__":
    unittest.main()
