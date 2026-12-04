# Where a Field Agents card shows its status signs, pinned in the real page (agent-panel.html) in headless Edge:
#   - the title row holds the title, the hover arrow and the time only; the title starts at the body's left edge, and
#     the ctx line starts under it;
#   - every status sign (the dot in each state, the outside agent's dashes, the background-work badge, the cache mark,
#     kept or warning) sits in one slot (.st) at the right end of the second line, its right edge under the time's,
#     sharing the ctx line's vertical centre; right to left: the dot (or the dashes in its place), the dashes, the
#     badge, the cache mark;
#   - several at once never wrap and never grow the card (74 px): the bar gives way first, down to 20 px;
#   - cards without a ctx reading (closed, headless, away) keep the slot at the same place;
#   - on the top dock the signs end the tab's row after the percent, and the cache mark keeps its corner.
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
      S({id: "ask", title: "asking you", status: "busy", waiting: true}),
      S({id: "all", title: "everything at once", status: "busy", turn: now - 26000, bg: bg(12), agents: [codex],
         bgSince: now - min, via: "GLM", cache: {stage: 2, ends: now + 4 * min, tokens: 200000, kept: null}}),
      S({id: "closed", title: "closed session", status: null, ctx: null}),
      S({id: "closedctx", title: "closed with context", status: null}),
      S({id: "away", title: "away folder", status: null, ctx: null, here: false, away: {flag: "drive E: not connected"}}),
    ], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500, claude: null,
    strip: true, reply: true});
  await new Promise(r => setTimeout(r, 50));
  const R = e => { const r = e.getBoundingClientRect(); return {l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height}; };
  const shown = e => e && getComputedStyle(e).display !== "none";
  const out = {top: document.body.classList.contains("top"), cards: {}};
  for (const c of document.querySelectorAll("#list .card[data-id]")) {
    const q = s => c.querySelector(s), st = q(".st");
    const signs = [...st.children].filter(shown).map(e => [e.classList[0], R(e)]);
    const bar = q(".meta > .bar");
    out.cards[c.dataset.id] = {
      card: R(c), body: R(q(".body")), title: R(q(".name")), age: R(q(".age")), meta: R(q(".meta")), st: R(st),
      pc: shown(q(".pc")) ? R(q(".pc")) : null, cx: shown(q(".cx")) ? R(q(".cx")) : null,
      flags: q(".flags").textContent, flagsBox: R(q(".flags")), bar: shown(bar) ? R(bar) : null,
      inTitle: [...q(".t").querySelectorAll(".dot, .ox, .bgw, .cw")].length,
      signs, order: [...st.children].map(e => e.classList[0]),
      dot: q(".dot").className, dotLabel: q(".dot").getAttribute("aria-label"),
      ox: q(".ox").dataset.full || null, cw: q(".cw").textContent, cwTip: q(".cw").dataset.full || null,
      cwPos: getComputedStyle(q(".cw")).position, label: c.getAttribute("aria-label"),
    };
  }
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(dock):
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
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=3000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1",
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

    def test_the_title_row_holds_no_sign_and_the_title_starts_at_the_left_edge(self):
        for k, c in self.all():
            self.assertEqual(c["inTitle"], 0, k)
            self.assertAlmostEqual(c["title"]["l"], c["body"]["l"], delta=0.5, msg=k)
            if c["cx"]:  # the ctx line starts under the title
                self.assertAlmostEqual(c["cx"]["l"], c["title"]["l"], delta=0.5, msg=k)

    def test_the_signs_sit_under_the_time_on_the_ctx_line(self):
        for k, c in self.all():
            self.assertAlmostEqual(c["st"]["r"], c["age"]["r"], delta=0.5, msg=k)  # right edge under the time's
            self.assertAlmostEqual(c["st"]["r"], c["body"]["r"], delta=0.5, msg=k)
            for n, b in c["signs"]:  # one vertical centre with the line, nothing wrapped
                self.assertAlmostEqual(mid(b), mid(c["meta"]), delta=0.5, msg=(k, n))
                self.assertGreaterEqual(b["l"], c["body"]["l"], (k, n))
            if c["pc"]:
                self.assertAlmostEqual(mid(c["pc"]), mid(c["meta"]), delta=1, msg=k)
                self.assertLessEqual(c["pc"]["r"], c["st"]["l"], k)  # the percent stays clear of the signs
            self.assertEqual(round(c["card"]["h"]), 74, k)  # the card does not grow

    def test_each_state_shows_its_own_signs(self):
        self.assertEqual(self.signs("work"), ["dot"])
        self.assertEqual(self.card("work")["dot"], "dot busy")
        self.assertEqual(self.card("work")["dotLabel"][:9], "Working, ")
        self.assertEqual(self.signs("workbg"), ["bgw", "dot"])
        self.assertEqual(self.signs("agent"), ["ox"])  # the dashes in the dot's place
        self.assertEqual(self.card("agent")["ox"][:24], "Waiting on Codex (starte")
        self.assertEqual(self.signs("kept"), ["cw", "dot"])
        self.assertEqual(self.card("kept")["cw"], "↻")
        self.assertTrue(self.card("kept")["cwTip"].startswith("Kept alive at "))
        self.assertEqual(self.signs("ask"), ["dot"])
        self.assertEqual(self.card("ask")["dot"], "dot ask")
        for k in ("closed", "closedctx", "away"):
            self.assertEqual(self.signs(k), ["dot"], k)
            self.assertEqual(self.card(k)["dot"], "dot ", k)

    def test_right_to_left_the_dot_the_dashes_the_badge_the_cache_mark(self):
        c = self.card("all")
        self.assertEqual(self.signs("all"), ["cw", "bgw", "ox", "dot"])
        xs = [b["l"] for _, b in c["signs"]]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(c["cw"], "!")
        self.assertIn("everything at once, working, ", c["label"])  # the words are unchanged
        self.assertIn("12 background runs", c["label"])
        self.assertIn("waiting on codex", c["label"])
        self.assertIn("cache expires in", c["label"])

    def test_several_at_once_shrink_the_bar_never_wrap(self):
        full, all_ = self.card("work"), self.card("all")
        self.assertEqual(round(full["bar"]["w"]), 56)
        self.assertLess(all_["bar"]["w"], 56)
        self.assertGreaterEqual(round(all_["bar"]["w"]), 20)
        self.assertEqual(all_["flags"], "on GLM")  # still there, cut with … only when no room is left

    def test_a_card_without_a_ctx_line_keeps_the_slot_in_place(self):
        a, b = self.card("closed"), self.card("closedctx")
        self.assertIsNone(a["cx"])
        self.assertAlmostEqual(a["st"]["r"], b["st"]["r"], delta=0.5)
        self.assertAlmostEqual(mid(a["st"]) - a["card"]["t"], mid(b["st"]) - b["card"]["t"], delta=0.5)
        self.assertEqual(self.card("away")["flags"], "drive E: not connected")
        self.assertLessEqual(self.card("away")["flagsBox"]["r"], self.card("away")["st"]["l"])

    def test_the_cache_mark_is_in_the_slot(self):
        self.assertEqual(self.card("kept")["cwPos"], "static")


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TopDock(unittest.TestCase):
    def test_the_signs_end_the_tab_and_the_cache_mark_keeps_its_corner(self):
        o = edge_page("top")
        self.assertNotIn("error", o)
        self.assertTrue(o["top"])
        cards = o["cards"]
        wb = cards["workbg"]
        self.assertEqual(wb["inTitle"], 0)
        # no mascot strips in this page, so the dot stands in for the hero, as on a tab without one
        self.assertEqual([n for n, _ in wb["signs"]], ["bgw", "dot"])
        for n, b in wb["signs"]:  # after the percent, on the tab's one centre
            self.assertGreaterEqual(b["l"], wb["pc"]["r"], n)
            self.assertAlmostEqual(mid(b), mid(wb["card"]), delta=1, msg=n)
        self.assertEqual(cards["kept"]["cwPos"], "absolute")
        for k, c in cards.items():
            if c["signs"]:
                self.assertLessEqual(c["st"]["r"], c["card"]["r"], k)
            self.assertEqual(round(c["card"]["h"]), 34, k)


if __name__ == "__main__":
    unittest.main(verbosity=1)
