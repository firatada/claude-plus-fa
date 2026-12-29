# The update line under the header pulses while it is Ready, pinned in the real page (agent-panel.html) in headless Edge:
#   - the line sits right under the header (on top: under the strip's right end), filled light blue --upd-fill
#     (#dbeafe) with dark blue words (#1e3a8a), Update / Try Again solid --blue with white words, Later outlined in
#     dark blue, What's New a dark blue underlined link, every text 4.5:1 or more against what is under it, in every
#     state (failed too: no red), the keyboard focus ring dark blue;
#   - Ready (a newer release, not yet updated or put off with Later): the line carries .beckon and the layer under its
#     words (#upd::before) runs `beckon`, 1.8 s, ease-in-out, infinite, from opacity 0 to 1 at 50 % and back; the
#     layer is a deeper light blue (#bfdbfe, the dark words on it still 4.5:1) with a 2 px --blue border inside the box, hard-edged (no glow: the page's states
#     block), never red; the words never dim;
#   - leaving (no update any more) it fades while its height closes, then is hidden;
#   - the pointer on the line (pointerenter) stops it, leaving (pointerleave) starts it again;
#   - What's New open stops it, Hide Notes starts it again;
#   - an update under way (download, verify, save, install, wait) and done do not pulse; a failure does not either;
#   - the About line in Settings never pulses;
#   - on the top dock the same, the line keeps its pop shadow;
#   - under reduced motion nothing moves and the Ready line holds a still 2 px --blue border instead.
# The page runs in a frame (the panel's 280 css px, or a wide strip on top), fed made-up states through app.update().
# Run: python -I tools/test-update-pulse.py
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
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const base = {sessions: [], limits: {five_hour: null, seven_day: null}, scanned: true, error: null, dbl: 500,
                claude: null, strip: true, reply: true};
  const feed = (update, about) => app.update(Object.assign({}, base, {update, about: about || null}));
  const el = document.getElementById("upd");
  const look = () => {
    const b = getComputedStyle(el, "::before"), s = getComputedStyle(el);
    return {cls: el.className, hidden: el.hidden, anim: b.animationName, dur: b.animationDuration,
            ease: b.animationTimingFunction, count: b.animationIterationCount, layerBg: b.backgroundColor,
            layerShadow: b.boxShadow, layerOpacity: b.opacity, layerZ: b.zIndex, iso: s.isolation,
            border: s.borderTopColor, shadow: s.boxShadow, words: getComputedStyle(el.querySelector(".ut")).opacity,
            text: el.querySelector(".ut") ? el.querySelector(".ut").textContent : "", bg: s.backgroundColor,
            // every text on the line with its own colour and the colour under it (its button's, else the line's)
            safe: el.querySelector(".us").hidden ? null : el.querySelector(".us").textContent,
            ink: [...el.querySelectorAll(".ut, .us:not([hidden]), .ub")].map(e => {
              const c = getComputedStyle(e), under = c.backgroundColor === "rgba(0, 0, 0, 0)" ? s.backgroundColor : c.backgroundColor;
              return [e.textContent, c.color, under]; })};
  };
  const out = {reduced: matchMedia("(prefers-reduced-motion: reduce)").matches,
               top: document.body.classList.contains("top"), at: {}};
  const notes = "## Changes\n- the update line pulses";
  feed({phase: "ready", version: "1.0.3", from: "1.0.2", notes});
  await wait(30);
  out.at.ready = look();
  const box = q => { const r = el.querySelector(q).getBoundingClientRect(); return {l: r.left, r: r.right, t: r.top, b: r.bottom}; };
  const acts = () => [...el.querySelectorAll(".ub")].map(b => [b.parentElement.className, b.className, b.textContent]);
  out.layout = {ready: acts(), words: box(".ut"), link: box(".ua .ub"), line: box(".ul"), safe: box(".us"), bar: box(".ubar"),
                update: box('.ub[data-a="update"]'), later: box('.ub[data-a="later"]'),
                barBg: getComputedStyle(el.querySelector(".ubar")).backgroundColor,
                fill: getComputedStyle(el.querySelector('.ub[data-a="update"]')).backgroundColor,
                laterBorder: getComputedStyle(el.querySelector('.ub[data-a="later"]')).borderTopColor};
  for (const a of ["update", "later"]) {  // the keyboard focus ring on the fill
    const b = el.querySelector(`.ub[data-a="${a}"]`); b.focus({focusVisible: true});
    out.layout["ring_" + a] = [b.matches(":focus-visible"), getComputedStyle(b).outlineStyle, getComputedStyle(b).outlineColor];
    b.blur(); }
  { const b = el.querySelector(".ua .ub"); b.focus({focusVisible: true});
    out.layout.ring_notes = [b.matches(":focus-visible"), getComputedStyle(b).outlineStyle, getComputedStyle(b).outlineColor];
    out.layout.notesLine = getComputedStyle(b).textDecorationLine; b.blur(); }
  el.dispatchEvent(new PointerEvent("pointerenter"));
  await wait(30);
  out.at.hover = look();
  el.dispatchEvent(new PointerEvent("pointerleave"));
  await wait(30);
  out.at.left = look();
  el.querySelector('.ub[data-a="notes"]').click();
  await wait(30);
  out.at.notes = look();
  el.querySelector('.ub[data-a="notes"]').click();
  await wait(30);
  out.at.closed = look();
  for (const phase of ["wait", "download", "verify", "save", "install", "done"]) {
    feed({phase, version: "1.0.3", from: "1.0.2", notes, got: 2048});
    await wait(20);
    out.at[phase] = look();
    out.layout[phase] = {acts: acts(), bar: getComputedStyle(el.querySelector(".ubar")).display};
  }
  feed({phase: "failed", version: "1.0.3", from: "1.0.2", notes, error: "the download stopped"});
  await wait(20);
  out.at.failed = look();
  out.layout.failed = acts();
  feed({phase: "ready", version: "1.0.3", from: "1.0.2", notes}, {phase: "ready", version: "1.0.3", notes});
  await wait(20);
  out.at.again = look();
  el.style.animation = "none";  // its rise in (4 px under, scaled) left out: headless Edge holds it at its start
  const rect = e => { const r = e.getBoundingClientRect(); return {l: r.left, r: r.right, t: r.top, b: r.bottom}; };
  out.place = {upd: rect(el), header: rect(document.querySelector("header")), find: rect(document.getElementById("find")),
               foot: rect(document.getElementById("foot")), before: el.previousElementSibling.tagName};
  el.style.animation = "";
  const a = document.getElementById("aupd");
  out.about = {anim: [a, a.querySelector(".ut")].concat([...a.querySelectorAll(".ub")])
                 .map(e => [getComputedStyle(e).animationName, getComputedStyle(e, "::before").animationName]),
               text: a.textContent};
  const kf = [...document.styleSheets].flatMap(sh => [...sh.cssRules])
    .find(r => r.type === CSSRule.KEYFRAMES_RULE && r.name === "beckon");
  out.peak = kf ? [...kf.cssRules].map(r => [r.keyText, r.style.opacity]) : null;
  feed(null);
  await wait(30);
  out.leaving = {cls: el.className, hidden: el.hidden};
  await wait(250);
  out.left = {cls: el.className, hidden: el.hidden};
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
    w, h = (280, 900) if dock == "right" else (1600, 400)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-pulse-")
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
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


BLUE = "rgb(27, 77, 245)"
WHITE = "rgb(255, 255, 255)"
INK = "rgb(30, 58, 138)"
FILL = "rgb(219, 234, 254)"
PEAK = "rgb(191, 219, 254)"
STILL = ("wait", "download", "verify", "save", "install", "done", "failed")


def rgb(c):
    m = re.match(r"rgba?\((\d+), (\d+), (\d+)", c)
    return tuple(int(x) for x in m.groups())


def contrast(a, b):
    def lum(c):
        v = [x / 255 for x in rgb(c)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Common:
    def pulses(self, k):
        s = self.o["at"][k]
        self.assertIn("beckon", s["cls"].split(), k)
        self.assertEqual((s["anim"], s["dur"], s["ease"], s["count"]), ("beckon", "1.8s", "ease-in-out", "infinite"), k)

    def still(self, k):
        s = self.o["at"][k]
        self.assertEqual(s["anim"], "none", k)
        self.assertEqual(s["layerOpacity"], "0", k)

    def test_ready_pulses(self):
        self.assertFalse(self.o["reduced"])
        self.assertTrue(self.o["at"]["ready"]["text"].startswith("Update available: v1.0.3"))
        self.pulses("ready")
        self.pulses("again")

    def test_the_layer_is_a_deeper_light_blue_and_a_hard_blue_border_under_the_words(self):
        s = self.o["at"]["ready"]
        self.assertEqual(s["layerBg"], PEAK)
        self.assertEqual(s["layerShadow"], BLUE + " 0px 0px 0px 2px inset")  # no blurred glow round it
        self.assertGreaterEqual(contrast(INK, PEAK), 4.5)  # the words at the pulse's peak
        self.assertGreaterEqual(contrast(BLUE, FILL), 3)  # the peak's border is seen against the fill
        self.assertEqual((s["layerZ"], s["iso"]), ("-1", "isolate"))
        self.assertEqual(s["words"], "1")
        self.assertEqual(self.o["peak"], [["50%", "1"]])

    def test_the_pointer_on_the_line_stops_it_and_leaving_starts_it(self):
        self.assertIn("hold", self.o["at"]["hover"]["cls"].split())
        self.still("hover")
        self.pulses("left")
        self.assertNotIn("hold", self.o["at"]["left"]["cls"].split())

    def test_whats_new_open_stops_it(self):
        self.assertIn("open", self.o["at"]["notes"]["cls"].split())
        self.assertNotIn("beckon", self.o["at"]["notes"]["cls"].split())
        self.still("notes")
        self.pulses("closed")

    def test_updating_done_and_failed_stay_still(self):
        for k in STILL:
            self.assertNotIn("beckon", self.o["at"][k]["cls"].split(), k)
            self.still(k)
        self.assertIn("err", self.o["at"]["failed"]["cls"].split())

    def test_whats_new_beside_the_words_and_the_decisions_as_buttons_in_one_strip(self):
        o = self.o["layout"]
        self.assertEqual(o["ready"], [["ua", "ub", "What's New"], ["ubar", "ub btn go", "Update"], ["ubar", "ub btn", "Later"]])
        self.assertLess(o["link"]["t"], o["words"]["b"])  # one line
        self.assertAlmostEqual(o["link"]["r"], o["line"]["r"], delta=1)
        self.assertGreaterEqual(o["bar"]["t"], o["line"]["b"])
        self.assertEqual(o["update"]["t"], o["later"]["t"])
        self.assertAlmostEqual(o["update"]["r"] - o["update"]["l"], o["later"]["r"] - o["later"]["l"], delta=1)
        self.assertEqual((o["barBg"], o["fill"], o["laterBorder"]), ("rgba(0, 0, 0, 0)", BLUE, INK))
        self.assertEqual(o["notesLine"], "underline")

    def test_keyboard_focus_ring_dark_blue_on_the_fill(self):
        o = self.o["layout"]
        for k in ("ring_update", "ring_later", "ring_notes"):
            self.assertEqual(o[k], [True, "solid", INK], k)
        self.assertGreaterEqual(contrast(INK, FILL), 3)
        self.assertEqual(o["failed"], [["ubar", "ub btn go", "Try Again"], ["ubar", "ub btn", "Later"]])
        for k in ("wait", "download", "verify", "save", "install", "done"):
            self.assertEqual((o[k]["acts"], o[k]["bar"]), ([["ua", "ub", "What's New"]], "none"), k)

    def test_light_blue_dark_words_readable_in_every_state(self):
        for k in ("ready", "hover", "notes") + STILL:
            s = self.o["at"][k]
            self.assertEqual(s["bg"], FILL, k)
            for text, color, under in s["ink"]:
                self.assertNotIn(rgb(color), [(225, 29, 72), (190, 18, 60)], (k, text))  # never red
                self.assertGreaterEqual(contrast(color, under), 4.5, (k, text, color, under))
        ink = {t: (c, u) for t, c, u in self.o["at"]["ready"]["ink"]}
        self.assertEqual(ink["Update"], (WHITE, BLUE))
        self.assertEqual(ink["Later"], (INK, FILL))
        self.assertEqual(ink["What's New"], (INK, FILL))
        self.assertEqual(ink["Update available: v1.0.3"], (INK, FILL))
        self.assertEqual({t: (c, u) for t, c, u in self.o["at"]["failed"]["ink"]}["Try Again"], (WHITE, BLUE))

    def test_what_stays_safe_under_the_words_while_offered_and_under_way(self):
        for k in ("ready", "notes", "wait", "download", "verify", "save", "install"):
            self.assertEqual(self.o["at"][k]["safe"], "Don't worry, your open sessions keep running.", k)
        for k in ("done", "failed"):
            self.assertIsNone(self.o["at"][k]["safe"], k)
        o = self.o["layout"]
        self.assertGreaterEqual(o["safe"]["t"], o["line"]["b"] - 1)  # under "Update available" and What's New
        self.assertGreaterEqual(o["bar"]["t"], o["safe"]["b"])  # above the buttons

    def test_leaving_fades_then_hides(self):
        self.assertIn("going", self.o["leaving"]["cls"].split())
        self.assertFalse(self.o["leaving"]["hidden"])
        self.assertTrue(self.o["left"]["hidden"])
        self.assertNotIn("going", self.o["left"]["cls"].split())

    def test_the_about_line_never_pulses(self):
        self.assertIn("v1.0.3 available", self.o["about"]["text"])
        for anim in self.o["about"]["anim"]:
            self.assertEqual(anim, ["none", "none"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class RightDock(Common, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page("right")

    def test_no_pop_shadow_on_the_right_dock(self):
        self.assertFalse(self.o["top"])
        self.assertEqual(self.o["at"]["ready"]["border"], "rgb(96, 165, 250)")  # the box's own mid-blue edge at rest
        self.assertNotIn("rgba(10, 26, 64", self.o["at"]["ready"]["shadow"])

    def test_right_under_the_header_above_the_search(self):
        p = self.o["place"]
        self.assertEqual(p["before"], "HEADER")
        self.assertGreaterEqual(p["upd"]["t"], p["header"]["b"])
        self.assertLessEqual(p["upd"]["t"] - p["header"]["b"], 2)
        self.assertLess(p["upd"]["b"], p["find"]["t"])
        self.assertLess(p["upd"]["b"], p["foot"]["t"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TopDock(Common, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page("top")

    def test_the_line_keeps_its_pop_shadow(self):
        self.assertTrue(self.o["top"])
        self.assertEqual(self.o["place"]["upd"]["t"], 46 + 6)  # right under the strip
        self.assertIn("rgba(10, 26, 64, 0.16) 0px 10px 30px", self.o["at"]["ready"]["shadow"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ReducedMotion(unittest.TestCase):
    def test_no_pulse_a_still_blue_border(self):
        for dock in ("right", "top"):
            o = edge_page(dock, reduced=True)
            self.assertTrue(o["reduced"])
            r = o["at"]["ready"]
            self.assertIn("beckon", r["cls"].split())
            self.assertEqual(r["anim"], "none", dock)
            self.assertEqual(r["layerOpacity"], "0", dock)
            self.assertEqual(r["border"], BLUE, dock)
            self.assertIn(BLUE + " 0px 0px 0px 1px inset", r["shadow"], dock)
            if dock == "top":
                self.assertIn("rgba(10, 26, 64, 0.16) 0px 10px 30px", r["shadow"])
            for k in STILL + ("notes",):  # only Ready holds the border
                self.assertNotEqual(o["at"][k]["border"], BLUE, (dock, k))


if __name__ == "__main__":
    unittest.main(verbosity=1)
