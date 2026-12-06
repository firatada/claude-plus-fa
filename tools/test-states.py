# The selected, active and focused look, one hard-edged set for every page (asked 2026-12-06: a blurred blue glow round
# the selected chip read as ink bled past its edge):
#   - every page (agent-panel.html, agent-reply.html, agent-shots.html, agent-alert.html, glm-fallback.py) carries the
#     same states block, word for word, between "/* states {" and "/* } states */": the tokens and the focus ring;
#   - no page draws a blurred or see-through ring in the accent or red round a control: no box-shadow with a blur
#     radius in --blue or --red, no rgba accent in a box-shadow, outline or border; the old --ring and --glow tokens are
#     gone (elevation shadows, which are neutral navy, stay);
#   - in the real Reply window page in headless Edge, the shown tab, chip and History row and the answer box being
#     typed in have the accent edge as an outline over their own edge (offset minus its width, so nothing moves), no
#     box-shadow, and the tint; whole screen pixels, 2 of them at a page scale of 1 (the 2 px token) and at 1.5 (its
#     1.5 px rounded down to 2 pixels, 1.333 px); nothing moves when one is selected.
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


class Block(unittest.TestCase):
    def test_every_page_carries_the_same_states_block(self):
        blocks = {p: BLOCK.findall(read(p)) for p in PAGES}
        for p, b in blocks.items():
            self.assertEqual(len(b), 1, p)
        first = blocks[PAGES[0]][0]
        for p in PAGES[1:]:
            self.assertEqual(blocks[p][0], first, p)
        for token in ("--sel-line", "--sel-w", "--sel-bg", "--hover-bg", "--focus-line", "--focus-w", "--focus-gap", "--frame-line"):
            self.assertIn(token + ":", first)


class NoGlow(unittest.TestCase):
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
  box.innerHTML = '<div class="tabs" style="display:grid;grid-template-columns:repeat(2,120px)">'
    + '<button class="tab"><span class="nm">a</span></button><button class="tab on"><span class="nm">b</span></button></div>'
    + '<div class="chips" style="display:flex"><div class="chip"><button class="go"><span class="w">Latest</span></button></div>'
    + '<div class="chip on"><button class="go"><span class="w">09:30</span><span class="at">09:30</span></button></div></div>'
    + '<div id="hist" style="display:block"><div class="hrows"><button class="hx"><span class="ht">t</span></button>'
    + '<button class="hx on"><span class="ht">t</span></button></div></div>'
    + '<div class="ansrow"><div class="ans has" contenteditable="true">yes</div></div>';
  document.body.prepend(box);
  const st = e => { const c = getComputedStyle(e); return {ow: c.outlineWidth, os: c.outlineStyle, oc: c.outlineColor,
    off: c.outlineOffset, sh: c.boxShadow, bg: c.backgroundColor, bc: c.borderTopColor}; };
  const rect = e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
  const q = s => box.querySelector(s);
  const ans = q(".ans");
  const before = rect(ans);
  ans.focus();
  const out = {dpr: devicePixelRatio, tab: st(q(".tab.on")), tabOff: st(q(".tab:not(.on)")), chip: st(q(".chip.on")),
    chipAt: getComputedStyle(q(".chip.on .at")).color, hx: st(q(".hx.on")), hxAt: getComputedStyle(q(".hx.on .ht")).color,
    ans: st(ans), moved: JSON.stringify(rect(ans)) !== JSON.stringify(before), focused: document.activeElement === ans};
  const t = q(".tab:not(.on)"), r0 = rect(t.querySelector(".nm"));
  t.classList.add("on");
  out.tabMoved = JSON.stringify(rect(t.querySelector(".nm"))) !== JSON.stringify(r0);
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
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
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


BLUE, TINT, MUTED = "rgb(27, 77, 245)", "rgb(237, 242, 255)", "rgb(75, 86, 114)"


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ReplyPage(unittest.TestCase):
    def edge(self, o, w, tinted=True):
        self.assertEqual((o["os"], o["oc"]), ("solid", BLUE))
        self.assertAlmostEqual(float(o["ow"][:-2]), w, places=3)
        self.assertAlmostEqual(float(o["off"][:-2]), -w, places=3)
        self.assertEqual(o["sh"], "none")
        self.assertEqual(o["bc"], BLUE)
        if tinted:
            self.assertEqual(o["bg"], TINT)

    def check(self, dsf, w):
        o = measure(dsf)
        self.assertAlmostEqual(o["dpr"], dsf, places=2)
        for k in ("tab", "chip", "hx"):
            self.edge(o[k], w)
        self.assertEqual(o["tabOff"]["os"], "none")
        self.assertEqual((o["chipAt"], o["hxAt"]), (MUTED, MUTED))  # --faint would fall under 4.5:1 on the tint
        self.assertTrue(o["focused"])
        self.edge(o["ans"], w, tinted=False)
        self.assertFalse(o["moved"])
        self.assertFalse(o["tabMoved"])

    def test_at_scale_1_the_edge_is_2_screen_pixels(self):
        self.check(1, 2)

    def test_at_scale_1_5_the_edge_is_2_screen_pixels(self):
        self.check(1.5, 2 / 1.5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
