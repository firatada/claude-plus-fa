# Where a Field Agents card shows its status signs and its time, and how a working card breathes, pinned in the real
# page (agent-panel.html) in headless Edge:
#   - an open session that is not working shows no dot (its still violet ring is gone, 2026-12-04); its card's label
#     still says "open, waiting for you"; a working one shows the turning arc, a closed one the grey dot;
#   - every status sign (the dot in each state, the outside agent's dashes, the background-work badge, the cache mark,
#     kept or warning) sits in one slot (.st) at the right end of the title row, sharing its vertical centre; right to
#     left: the dot (or the dashes in its place), the dashes, the badge, the cache mark;
#   - the time (age or turn timer) sits at the right end of the ctx line, its right edge under the slot's;
#   - the title starts at the body's left edge, the ctx line under it; several signs cut the title with …, never a
#     wrap, never a taller card (74 px); the full title stays in the card's label;
#   - cards without a ctx reading (closed, headless, away) keep the time on the second line, in the same place;
#   - on the top dock a tab reads title, signs, then bar and percent; the cache mark keeps its corner;
#   - a working card (and one whose background work runs) breathes: 1.8 s, from the green tint and 1.5 px ring to a
#     deeper tint, a 3 px ring and a glow; asking keeps its red pulse, open and closed cards stay still; under reduced
#     motion a working card holds the tint with a 2.5 px ring. The peak is a layer under the words (the card's
#     ::before) whose opacity alone moves (2026-12-28, the panel's CPU: compositor-only, no repaint per frame).
# The page runs in a 280 css px frame (the panel's width), fed made-up sessions through app.update().
# Run: python -I tools/test-card-glyphs.py
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => Promise.resolve(null)})};
</script>"""
MEASURE = r"""<script>
(async () => {
  await new Promise(r => setTimeout(r, 50));
  const now = Date.now(), min = 60000;
  const S = (o) => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, where: "C:\\work\\" + o.id,
                                  age: "2h", ctx: 79}, o);
  const kept = {stage: 0, ends: now + 48 * min, tokens: 120000,
                kept: {n: 1, of: 3, last: now - 2 * min, ok: true, left: 2}};
  const codex = {name: "Codex", since: now - 5 * min};
  const bg = n => Array.from({length: n}, (_, i) => ({kind: "agent", since: now - min}));
  app.update({sessions: [
      S({id: "work", title: "invoice_check", status: "busy", turn: now - 26000}),
      S({id: "workbg", title: "working with background", status: "busy", turn: now - 26000, bg: bg(2), bgSince: now - min}),
      S({id: "agent", title: "waiting on codex", status: "idle", agents: [codex], bgSince: codex.since}),
      S({id: "kept", title: "kept alive", status: "idle", cache: kept}),
      S({id: "open", title: "open and idle", status: "idle"}),
      S({id: "starting", title: "just started", status: null, starting: true, born: now, ctx: null}),
      S({id: "ask", title: "asking you", status: "busy", waiting: true}),
      S({id: "all", title: "everything at once in one long session name", status: "busy", turn: now - 26000, bg: bg(12), agents: [codex],
         bgSince: now - min, via: "GLM", cache: {stage: 2, ends: now + 4 * min, tokens: 200000, kept: null}}),
      S({id: "closed", title: "closed session", status: null, ctx: null}),
      S({id: "closedctx", title: "closed with context", status: null}),
      S({id: "away", title: "away folder", status: null, ctx: null, here: false, away: {flag: "drive E: not connected"}}),
    ], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500, claude: null,
    strip: true, reply: true});
  await new Promise(r => setTimeout(r, 50));
  const sheetRule = (kind, name) => {
    for (const sh of document.styleSheets) for (const r of sh.cssRules) {
      if (r.type === CSSRule.KEYFRAMES_RULE && r.name === name) return r;
      if (r.media) for (const q of r.cssRules) if (q.selectorText === name && kind === "media") return q;
    }
    return null;
  };
  const kf = sheetRule("kf", "breathe");
  const peak = kf && [...kf.cssRules].find(r => r.keyText === "50%");
  const breathe = peak ? {opacity: peak.style.opacity, props: [...peak.style].sort().join(",")} : null;
  const cs = getComputedStyle(document.documentElement);
  const tokens = {breath: cs.getPropertyValue("--green-breath").trim(), tint: cs.getPropertyValue("--green-tint").trim(),
                  glow: cs.getPropertyValue("--glow-green").trim()};
  const R = e => { const r = e.getBoundingClientRect(); return {l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height}; };
  const shown = e => e && getComputedStyle(e).display !== "none";
  const out = {top: document.body.classList.contains("top"), cards: {}, breathe, tokens,
               reduced: matchMedia("(prefers-reduced-motion: reduce)").matches};
  for (const c of document.querySelectorAll("#list .card[data-id]")) {
    const q = s => c.querySelector(s), st = q(".st");
    const signs = [...st.children].filter(shown).map(e => [e.classList[0], R(e)]);
    const bar = q(".meta > .bar");
    out.cards[c.dataset.id] = {
      card: R(c), body: R(q(".body")), title: R(q(".name")), age: R(q(".age")), meta: R(q(".meta")), st: R(st),
      row: R(q(".t")), cut: q(".name").scrollWidth > q(".name").clientWidth, ageText: q(".age").textContent,
      ageIn: q(".age").parentElement.className, cls: c.className,
      anim: getComputedStyle(c, "::before").animationName, dur: getComputedStyle(c, "::before").animationDuration,
      bg: getComputedStyle(c).backgroundColor, shadow: getComputedStyle(c).boxShadow,
      peakBg: getComputedStyle(c, "::before").backgroundColor, peakShadow: getComputedStyle(c, "::before").boxShadow,
      peakClip: getComputedStyle(c, "::before").backgroundClip, peakOpacity: getComputedStyle(c, "::before").opacity,
      peakZ: getComputedStyle(c, "::before").zIndex,
      pc: shown(q(".pc")) ? R(q(".pc")) : null, cx: shown(q(".cx")) ? R(q(".cx")) : null,
      flags: q(".flags").textContent, flagsBox: R(q(".flags")), bar: shown(bar) ? R(bar) : null,
      inTitle: [...q(".t").querySelectorAll(".dot, .ox, .bgw, .cw")].length,
      inMeta: [...q(".meta").querySelectorAll(".dot, .ox, .bgw, .cw")].length,
      signs, order: [...st.children].map(e => e.classList[0]),
      dot: q(".dot").className, dotShown: shown(q(".dot")), dotLabel: q(".dot").getAttribute("aria-label"),
      ox: q(".ox").dataset.full || null, cw: q(".cw").textContent, cwTip: q(".cw").dataset.full || null,
      bgwTip: q(".bgw").dataset.full || null, dotTip: q(".dot").dataset.full || null,
      cwPos: getComputedStyle(q(".cw")).position, label: c.getAttribute("aria-label"),
    };
  }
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
    # headless Edge will not make a window narrower than about 500 px: the page runs in a frame of its own, the
    # panel's 280 css px on the right dock, a wide strip on top
    w, h = (280, 900) if dock == "right" else (1600, 46)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-glyphs-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=3000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1"] +
                           (["--force-prefers-reduced-motion"] if reduced else []) + [
                            "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def mid(b):
    return (b["t"] + b["b"]) / 2


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class RightDock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page("right")

    def card(self, k):
        self.assertNotIn("error", self.o)
        return self.o["cards"][k]

    def all(self):
        self.assertNotIn("error", self.o)
        return self.o["cards"].items()

    def signs(self, k):
        return [n for n, _ in self.card(k)["signs"]]

    def test_the_signs_end_the_title_row_and_the_title_keeps_the_left_edge(self):
        for k, c in self.all():
            self.assertEqual(c["inMeta"], 0, k)
            self.assertGreaterEqual(c["inTitle"], 1, k)
            self.assertAlmostEqual(c["title"]["l"], c["body"]["l"], delta=0.5, msg=k)
            self.assertAlmostEqual(c["st"]["r"], c["body"]["r"], delta=0.5, msg=k)
            self.assertLessEqual(c["title"]["r"], c["st"]["l"], k)  # the title stops before the signs
            for n, b in c["signs"]:  # one vertical centre with the title row, nothing wrapped
                self.assertAlmostEqual(mid(b), mid(c["row"]), delta=0.5, msg=(k, n))
                self.assertAlmostEqual(mid(b), mid(c["title"]), delta=1, msg=(k, n))
                self.assertGreaterEqual(b["l"], c["body"]["l"], (k, n))
            if c["cx"]:  # the ctx line starts under the title
                self.assertAlmostEqual(c["cx"]["l"], c["title"]["l"], delta=0.5, msg=k)
            self.assertEqual(round(c["card"]["h"]), 74, k)  # the card does not grow

    def test_the_time_ends_the_ctx_line_under_the_signs(self):
        for k, c in self.all():
            self.assertEqual(c["ageIn"], "meta", k)
            self.assertTrue(c["ageText"], k)
            self.assertAlmostEqual(c["age"]["r"], c["st"]["r"], delta=0.5, msg=k)  # right edges shared
            self.assertAlmostEqual(c["age"]["r"], c["body"]["r"], delta=0.5, msg=k)
            self.assertAlmostEqual(mid(c["age"]), mid(c["meta"]), delta=1, msg=k)
            self.assertGreater(c["age"]["t"], c["row"]["b"] - 0.5, k)  # under the title row
            if c["pc"]:
                self.assertAlmostEqual(mid(c["pc"]), mid(c["meta"]), delta=1, msg=k)
                self.assertLessEqual(c["pc"]["r"], c["age"]["l"], k)  # the percent stays clear of the time
        self.assertRegex(self.card("work")["ageText"], r"^0:2\d$")  # the turn timer

    def test_each_state_shows_its_own_signs(self):
        self.assertEqual(self.signs("work"), ["dot"])
        self.assertEqual(self.card("work")["dot"], "dot busy")
        self.assertEqual(self.card("work")["dotLabel"][:9], "Working, ")
        self.assertEqual(self.signs("workbg"), ["bgw", "dot"])
        self.assertEqual(self.signs("agent"), ["ox"])  # the dashes in the dot's place
        # the agent by name, no start time (2026-12-06: the ring only for agents that are not Claude)
        self.assertEqual(self.card("agent")["ox"], "Waiting on Codex. The session started it and waits for its answer.")
        # each mark's tooltip says what it means and what its number counts (asked 2026-12-06)
        self.assertEqual(self.card("workbg")["bgwTip"], "2 background runs still going (subagents or tasks this session started), "
                                                         "the oldest for 1:00. Rest the pointer on the card to see them.")
        self.assertTrue(self.card("work")["dotTip"].startswith("Working: Claude is on your prompt in this session, for "))
        self.assertEqual(self.card("ask")["dotTip"], "Asking: a prompt in this session waits for your answer.")
        self.assertEqual(self.card("closed")["dotTip"], "Closed: this session is not running. Double-click the card to open it.")
        self.assertEqual(self.signs("kept"), ["cw"])  # open and idle: the cache mark alone, no dot
        self.assertEqual(self.card("kept")["cw"], "↻")
        self.assertRegex(self.card("kept")["cwTip"], r"^At \d\d:\d\d Field Agents sent a short message to keep this session's cache warm ")
        self.assertEqual(self.signs("ask"), ["dot"])
        self.assertEqual(self.card("ask")["dot"], "dot ask")
        for k in ("closed", "closedctx", "away"):
            self.assertEqual(self.signs(k), ["dot"], k)
            self.assertEqual(self.card(k)["dot"], "dot ", k)  # the grey dot, unchanged

    def test_an_open_idle_session_shows_no_sign_and_still_says_open(self):
        for k in ("open", "starting"):
            c = self.card(k)
            self.assertEqual(self.signs(k), [], k)
            self.assertFalse(c["dotShown"], k)
            self.assertEqual(c["st"]["w"], 0, k)  # the empty slot takes no room from the title
            self.assertAlmostEqual(c["st"]["r"], c["body"]["r"], delta=0.5, msg=k)
        self.assertIn("open and idle, open, waiting for you, ", self.card("open")["label"])
        self.assertEqual(self.card("open")["dotLabel"], "Open, waiting for you")
        self.assertIn("just started, starting, ", self.card("starting")["label"])
        self.assertTrue(self.card("work")["dotShown"])
        self.assertTrue(self.card("closed")["dotShown"])
        self.assertEqual(self.signs("agent"), ["ox"])  # the dashes still stand in the dot's place

    def test_right_to_left_the_dot_the_dashes_the_badge_the_cache_mark(self):
        c = self.card("all")
        self.assertEqual(self.signs("all"), ["cw", "bgw", "ox", "dot"])
        xs = [b["l"] for _, b in c["signs"]]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(c["cw"], "!")
        self.assertIn("everything at once in one long session name, working, ", c["label"])  # the words are unchanged
        self.assertIn("12 background runs", c["label"])
        self.assertIn("waiting on codex", c["label"])
        self.assertIn("cache expires in", c["label"])

    def test_several_signs_cut_the_title_never_wrap(self):
        full, all_ = self.card("work"), self.card("all")
        self.assertFalse(full["cut"])
        self.assertTrue(all_["cut"])  # the long title gives way, cut with …
        self.assertTrue(all_["label"].startswith("everything at once in one long session name, "))  # the full title stays in the label
        self.assertEqual(round(all_["bar"]["w"]), 56)  # the ctx line no longer carries the signs
        self.assertEqual(all_["flags"], "on GLM")

    def test_a_card_without_a_ctx_line_keeps_the_time_in_place(self):
        a, b = self.card("closed"), self.card("closedctx")
        self.assertIsNone(a["cx"])
        self.assertAlmostEqual(a["age"]["r"], b["age"]["r"], delta=0.5)
        self.assertAlmostEqual(mid(a["age"]) - a["card"]["t"], mid(b["age"]) - b["card"]["t"], delta=0.5)
        self.assertAlmostEqual(mid(a["st"]) - a["card"]["t"], mid(b["st"]) - b["card"]["t"], delta=0.5)
        self.assertEqual(self.card("away")["flags"], "drive E: not connected")
        self.assertLessEqual(self.card("away")["flagsBox"]["r"], self.card("away")["age"]["l"])

    def test_the_cache_mark_is_in_the_slot(self):
        self.assertEqual(self.card("kept")["cwPos"], "static")

    def test_only_working_cards_breathe(self):
        self.assertFalse(self.o["reduced"])
        for k in ("work", "workbg", "agent", "all"):  # working, or its background work or outside agent runs
            c = self.card(k)
            self.assertIn("busy", c["cls"].split(), k)
            self.assertEqual((c["anim"], c["dur"]), ("breathe", "1.8s"), k)
        self.assertEqual((self.card("ask")["anim"], self.card("ask")["dur"]), ("breathe", "1.2s"))
        for k in ("kept", "open", "closed", "closedctx", "away"):
            self.assertEqual(self.card(k)["anim"], "none", k)

    def test_the_breath_swells_to_a_deeper_tint_a_thicker_ring_and_a_glow(self):
        t, b = self.o["tokens"], self.o["breathe"]
        self.assertEqual(t["tint"], "#e7f6ec")
        self.assertEqual(t["breath"], "#c2ead0")
        self.assertEqual(t["glow"], "0 0 14px 2px rgba(22, 163, 74, .45)")
        self.assertIsNotNone(b)
        self.assertEqual((b["opacity"], b["props"]), ("1", "opacity"), "only the layer's opacity moves")
        w = self.card("work")  # the layer at its peak: the deeper tint inside the 1 px border, the 3 px ring, the glow
        self.assertEqual(w["peakBg"], "rgb(194, 234, 208)")
        self.assertEqual(w["peakClip"], "padding-box")
        self.assertIn("rgb(22, 163, 74) 0px 0px 0px 3px", w["peakShadow"])
        self.assertIn("rgba(22, 163, 74, 0.45) 0px 0px 14px 2px", w["peakShadow"])
        self.assertEqual(w["peakZ"], "-1")  # under the words
        self.assertIn("rgb(22, 163, 74) 0px 0px 0px 1.5px", w["shadow"])  # the still ring, on the card
        self.assertEqual(w["bg"], "rgb(231, 246, 236)")  # the still tint
        a = self.card("ask")  # the asking card's layer: the red tint and its 2 px ring
        self.assertEqual(a["peakBg"], "rgb(253, 232, 236)")
        self.assertIn("rgb(225, 29, 72) 0px 0px 0px 2px", a["peakShadow"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ReducedMotion(unittest.TestCase):
    def test_a_working_card_holds_a_stronger_ring_instead_of_breathing(self):
        o = edge_page("right", reduced=True)
        self.assertNotIn("error", o)
        self.assertTrue(o["reduced"])
        w = o["cards"]["work"]
        self.assertEqual(w["anim"], "none")
        self.assertEqual(w["bg"], "rgb(231, 246, 236)")  # the tint
        self.assertIn("rgb(22, 163, 74) 0px 0px 0px 2.5px", w["shadow"])  # the 2.5 px ring
        a = o["cards"]["ask"]
        self.assertEqual(a["anim"], "none")
        self.assertIn("rgb(225, 29, 72) 0px 0px 0px 2px", a["shadow"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TopDock(unittest.TestCase):
    def test_a_tab_reads_title_signs_then_ctx_and_the_cache_mark_keeps_its_corner(self):
        o = edge_page("top")
        self.assertNotIn("error", o)
        self.assertTrue(o["top"])
        cards = o["cards"]
        wb = cards["workbg"]
        self.assertEqual(wb["inMeta"], 0)
        # no mascot strips in this page, so the dot stands in for the hero, as on a tab without one
        self.assertEqual([n for n, _ in wb["signs"]], ["bgw", "dot"])
        for n, b in wb["signs"]:  # after the title, before the bar, on the tab's one centre
            self.assertGreaterEqual(b["l"], wb["title"]["r"], n)
            self.assertLessEqual(b["r"], wb["bar"]["l"], n)
            self.assertAlmostEqual(mid(b), mid(wb["card"]), delta=1, msg=n)
        self.assertEqual(cards["kept"]["cwPos"], "absolute")
        self.assertEqual(cards["open"]["signs"], [])  # an open idle tab shows no dot either
        self.assertFalse(cards["open"]["dotShown"])
        self.assertTrue(cards["closed"]["dotShown"])
        self.assertEqual([n for n, _ in cards["work"]["signs"]], ["dot"])
        self.assertEqual(wb["anim"], "breathe")  # a working tab breathes too
        for k, c in cards.items():
            self.assertEqual(round(c["card"]["h"]), 34, k)
            self.assertLessEqual(c["pc"]["r"] if c["pc"] else c["st"]["r"], c["card"]["r"], k)


if __name__ == "__main__":
    unittest.main(verbosity=1)
