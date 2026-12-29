# The selected, active and focused look, one light set for every page (asked 2026-12-06: a heavy accent line round a
# selected chip read as a ballpoint pen line):
#   - every page (agent-panel.html, agent-reply.html, agent-shots.html, agent-alert.html, glm-fallback.py) carries the
#     same states block, word for word, between "/* states {" and "/* } states */": the tokens and the focus ring;
#   - --sel-line, the selected edge, is lighter than the accent and still 3:1 or more on the tint, on white and on the
#     #f9f9f9 page;
#   - no page stacks an outline on a selected edge (no outline in --sel-line) and none draws a blurred or see-through
#     ring in the accent or red round a control; the old --sel-w, --frame-line, --ring and --glow tokens are gone;
#   - in the real Reply window page in headless Edge, at a page scale of 1 and 1.5: the shown chip and History
#     row have their own 1 px border in --sel-line, no outline, no box-shadow, and the tint; the shown tab is a folder
#     tab with a grey edge a step darker than --line, no bottom border and a soft grey lift cut off at its foot; the chip's and the row's
#     words are semibold; the box being typed in has the 1 px --sel-line edge on its border, no outline; nothing moves
#     when a tab, chip or row is selected or the box is focused.
# Run: python -I tools/test-states.py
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
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
PAGES = ("agent-panel.html", "agent-reply.html", "agent-shots.html", "agent-alert.html", "glm-fallback.py")
BLOCK = re.compile(r"/\* states \{.*?/\* \} states \*/", re.S)


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def css_of(text):
    """The page's CSS: its <style> blocks with comments dropped."""
    css = "\n".join(re.findall(r"<style>(.*?)</style>", text, re.S))
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def luminance(hexc):
    c = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(x, y):
    a, b = sorted((luminance(x), luminance(y)))
    return (b + 0.05) / (a + 0.05)


class Block(unittest.TestCase):
    def test_every_page_carries_the_same_states_block(self):
        blocks = {p: BLOCK.findall(read(p)) for p in PAGES}
        for p, b in blocks.items():
            self.assertEqual(len(b), 1, p)
        first = blocks[PAGES[0]][0]
        for p in PAGES[1:]:
            self.assertEqual(blocks[p][0], first, p)
        for token in ("--sel-line", "--sel-bg", "--hover-bg", "--focus-line", "--focus-w", "--focus-gap"):
            self.assertIn(token + ":", first)
        for token in ("--sel-w", "--frame-line"):
            self.assertNotIn(token, first)

    def test_the_selected_edge_is_lighter_than_the_accent_and_still_3_to_1(self):
        first = BLOCK.findall(read(PAGES[0]))[0]
        tok = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-f]{6})", first))
        line, tint = tok["--sel-line"], tok["--sel-bg"]
        self.assertEqual(SEL, "rgb(%d, %d, %d)" % tuple(int(line[i:i + 2], 16) for i in (1, 3, 5)))
        self.assertLess(contrast(line, "#ffffff"), contrast("#1b4df5", "#ffffff") * 0.7)  # clearly lighter
        for ground in (tint, "#ffffff", "#f9f9f9"):
            self.assertGreaterEqual(contrast(line, ground), 3, ground)


class NoGlow(unittest.TestCase):
    def test_no_outline_stacked_on_a_selected_edge(self):
        for p in PAGES:
            css = css_of(read(p))
            for m in re.finditer(r"outline(?:-color)?\s*:\s*([^;}]*)", css):
                self.assertNotIn("--sel-line", m.group(1), (p, m.group(0)))
            for token in ("--sel-w", "--frame-line"):
                self.assertNotIn(token, css, (p, token))

    def test_no_blurred_or_see_through_ring_in_the_accent_or_red(self):
        accent = r"(?:var\(--(?:blue|red|sel-line|focus-line|frame-line)\)|rgba?\(\s*(?:27, ?77, ?245|225, ?29, ?72))"
        for p in PAGES:
            css = css_of(read(p))
            for m in re.finditer(r"box-shadow\s*:\s*([^;}]*)", css):
                for part in re.split(r",(?![^(]*\))", m.group(1)):
                    nums = re.findall(r"-?[\d.]+px|\b0\b", part)
                    if re.search(accent, part):
                        self.assertNotIn("rgba", part, (p, part))
                        self.assertTrue("inset" in part or len(nums) < 3 or nums[2] in ("0", "0px"),
                                        (p, "a blurred accent shadow", part))
            for m in re.finditer(r"(?:outline|border(?:-\w+)?)\s*:\s*([^;}]*)", css):
                self.assertIsNone(re.search(r"rgba\(\s*(?:27, ?77, ?245|225, ?29, ?72)", m.group(1)), (p, m.group(0)))
            for token in ("--ring", "--glow:", "--glow-red", "--glow-blue", "var(--glow)"):
                self.assertNotIn(token, css, (p, token))


PROBE = """<script>
addEventListener("load", () => {
  const box = document.createElement("div");
  box.id = "probe";
  const LONG = "Which one is the oldest";
  box.innerHTML = '<div class="tabs" style="display:grid;grid-template-columns:repeat(2,120px)">'
    + '<button class="tab"><span class="nm">a</span></button><button class="tab on"><span class="nm">b</span></button></div>'
    + '<div class="chips" style="display:flex"><div class="chip"><button class="go"><span class="w" data-t="Latest">Latest</span></button></div>'
    + '<div class="chip on"><button class="go"><span class="w" data-t="Totals">Totals</span><span class="at">09:30</span></button></div>'
    + '<div class="chip" id="pchip"><button class="go"><span class="w" data-t="Release plan">Release plan</span></button></div></div>'
    + '<div id="hist" style="display:block;width:160px"><div class="hrows"><button class="hx"><span class="ht">t</span>'
    + '<span class="hw" data-t="' + LONG + '"><span>' + LONG + '</span></span></button>'
    + '<button class="hx on"><span class="ht">t</span><span class="hw" data-t="Which one"><span>Which one</span></span></button></div></div>'
    + '<div class="ansrow"><div class="ans has" contenteditable="true">yes</div></div>';
  document.body.prepend(box);
  const st = e => { const c = getComputedStyle(e); return {os: c.outlineStyle, sh: c.boxShadow, bg: c.backgroundColor,
    bw: [c.borderTopWidth, c.borderRightWidth, c.borderBottomWidth], bs: c.borderTopStyle, clip: c.clipPath,
    bc: [c.borderTopColor, c.borderRightColor, c.borderBottomColor]}; };
  const rect = e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
  const q = s => box.querySelector(s);
  const ans = q(".ans"), text = () => { const r = document.createRange(); r.selectNodeContents(ans); return rect(r); };
  const before = [rect(ans), text()];
  ans.focus();
  const out = {dpr: devicePixelRatio, tab: st(q(".tab.on")), tabOff: st(q(".tab:not(.on)")), chip: st(q(".chip.on")),
    chipAt: getComputedStyle(q(".chip.on .at")).color, hx: st(q(".hx.on")), hxAt: getComputedStyle(q(".hx.on .ht")).color,
    weights: [q(".chip.on .w"), q(".hx.on .hw"), q(".chip:not(.on) .w"), q(".hx:not(.on) .hw")].map(e => getComputedStyle(e).fontWeight),
    ans: st(ans), moved: JSON.stringify([rect(ans), text()]) !== JSON.stringify(before), focused: document.activeElement === ans};
  const t = q(".tab:not(.on)"), r0 = rect(t.querySelector(".nm"));
  t.classList.add("on");
  out.tabMoved = JSON.stringify(rect(t.querySelector(".nm"))) !== JSON.stringify(r0);
  // the row just as wide as its words in the regular weight: semibold, they would take a second line
  const c = q("#pchip"), h = q(".hx:not(.on)"), m = document.createElement("span");
  m.style.cssText = 'position: absolute; font: 400 12px/16px "Segoe UI", system-ui, sans-serif; white-space: nowrap';
  m.textContent = LONG;
  document.body.append(m);
  h.style.width = (m.getBoundingClientRect().width + 12 + 2 + 1) + "px";
  m.remove();
  const c0 = [rect(c), rect(q(".chips"))], h0 = [rect(h), rect(q(".hrows"))];
  c.classList.add("on"); h.classList.add("on");
  out.chipMoved = JSON.stringify([rect(c), rect(q(".chips"))]) !== JSON.stringify(c0);
  out.hxMoved = JSON.stringify([rect(h), rect(q(".hrows"))]) !== JSON.stringify(h0);
  out.semibold = [getComputedStyle(c.querySelector(".w")).fontWeight, getComputedStyle(h.querySelector(".hw")).fontWeight];
  document.getElementById("tout").textContent = JSON.stringify(out);
});
</script><pre id="tout"></pre>"""


def measure(dsf):
    page = read("agent-reply.html")
    at = page.rindex("</body>")
    page = page[:at] + PROBE + page[at:]
    d = tempfile.mkdtemp(prefix="claude-plus-test-states-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=3000", "--dump-dom",
                            "--window-size=900,700", "--force-device-scale-factor=%s" % dsf,
                            "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


BLUE, SEL, TINT, MUTED = "rgb(27, 77, 245)", "rgb(99, 131, 245)", "rgb(237, 242, 255)", "rgb(75, 86, 114)"


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ReplyPage(unittest.TestCase):
    def edge(self, o, dsf, tinted=True):
        """One border of one screen pixel or more, in --sel-line, nothing on it: no outline, no shadow."""
        self.assertEqual(o["os"], "none")
        self.assertEqual(o["sh"], "none")
        self.assertEqual(o["bs"], "solid")
        self.assertEqual(o["bc"], [SEL] * 3)
        for w in o["bw"]:
            self.assertTrue(1 <= round(float(w[:-2]) * dsf, 3) <= 1.5, o["bw"])  # 1 CSS px, never the old 2 or 3
        if tinted:
            self.assertEqual(o["bg"], TINT)

    def check(self, dsf):
        o = measure(dsf)
        self.assertAlmostEqual(o["dpr"], dsf, places=2)
        for k in ("chip", "hx"):
            self.edge(o[k], dsf)
        tab = o["tab"]  # a folder tab: the darker grey edge on its top and sides, none under it, the head's grey, a soft lift
        self.assertEqual((tab["os"], tab["sh"], tab["bs"], tab["bg"]),
                         ("none", "rgba(0, 0, 0, 0.22) 0px 1px 6px 0px", "solid", "rgb(249, 249, 249)"))
        self.assertEqual(tab["clip"], "inset(-6px -6px 0px)")
        self.assertEqual((tab["bc"][:2], tab["bw"][2]), (["rgb(110, 110, 110)"] * 2, "0px"))
        for w in tab["bw"][:2]:
            self.assertTrue(1 <= round(float(w[:-2]) * dsf, 3) <= 1.5, tab["bw"])
        self.assertEqual(o["tabOff"]["os"], "none")
        self.assertEqual((o["tabOff"]["bc"][0], o["tabOff"]["sh"]), ("rgb(232, 232, 232)", "none"))
        self.assertEqual((o["chipAt"], o["hxAt"]), (MUTED, MUTED))  # --faint would fall under 4.5:1 on the tint
        self.assertEqual(o["weights"], ["600", "600", "400", "400"])  # the shown chip's and row's words semibold
        self.assertEqual(o["semibold"], ["600", "600"])
        self.assertTrue(o["focused"])
        self.edge(o["ans"], dsf, tinted=False)
        self.assertFalse(o["moved"])
        self.assertFalse(o["tabMoved"])
        self.assertFalse(o["chipMoved"])
        self.assertFalse(o["hxMoved"])

    def test_at_scale_1(self):
        self.check(1)

    def test_at_scale_1_5(self):
        self.check(1.5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
