"""The panel's title, a brand word in its own face: Bahnschrift SemiBold, semi-condensed, 16 px, tracked .3 px, with
Segoe UI behind it; the body text stays Segoe UI. In headless Edge on the real agent-panel.html at a page scale of 1 and
1.5: the face is the one used (installed with Windows 10 and 11), the title stays on one line, and at the panel's
narrowest, 280 px, the header still holds the title, a three-digit count and every button inside its padding without
any two touching. Run: python -I tools/test-title.py"""
import base64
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
  app.update({sessions: [], scanned: true, error: null, dbl: 500, claude: null, strip: true, reply: true,
              limits: {five_hour: null, seven_day: {pct: 8, note: "Wed 15:00"}, hide5h: true}});
  await wait(50);
  document.querySelectorAll("header button[hidden]").forEach(e => e.hidden = false);
  document.getElementById("count").textContent = "999";
  await document.fonts.ready;
  const h1 = document.querySelector("h1"), cs = getComputedStyle(h1), head = document.querySelector("header");
  const hb = head.getBoundingClientRect(), pad = parseFloat(getComputedStyle(head).paddingRight);
  const items = [...head.children].filter(e => getComputedStyle(e).display !== "none")
    .map(e => { const r = e.getBoundingClientRect(); return {id: e.id || e.tagName, l: r.left, r: r.right}; });
  const range = document.createRange(); range.selectNodeContents(h1);
  const body = getComputedStyle(document.body);
  parent.document.getElementById("tout").textContent = JSON.stringify({
    family: cs.fontFamily, weight: cs.fontWeight, size: cs.fontSize, stretch: cs.fontStretch, spacing: cs.letterSpacing,
    has: document.fonts.check("600 16px Bahnschrift"), lines: range.getClientRects().length,
    bodyFamily: body.fontFamily, right: hb.right - pad, left: hb.left + parseFloat(getComputedStyle(head).paddingLeft),
    items, overflow: head.scrollWidth - head.clientWidth});
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def measure(scale):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    strips = {}
    for name in os.listdir(os.path.join(ROOT, "mascot")):  # the header's hero, 36 px, as the panel puts it in
        if name.endswith(".webp"):
            with open(os.path.join(ROOT, "mascot", name), "rb") as f:
                strips[name[:-5]] = "data:image/webp;base64," + base64.b64encode(f.read()).decode("ascii")
    page = page.replace("/*MASCOT*/", "window.MASCOT = %s;" % json.dumps(strips), 1)
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = 'right';") + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    page = ('<pre id="tout"></pre><iframe id="f" width="280" height="400" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % json.dumps(page).replace("</", r"<\/"))
    d = tempfile.mkdtemp(prefix="claude-plus-test-title-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=5000", "--dump-dom",
                            "--window-size=600,600", "--force-device-scale-factor=%s" % scale,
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


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Title(unittest.TestCase):
    def check(self, o):
        self.assertTrue(o["family"].startswith("Bahnschrift"), o["family"])
        self.assertIn("Segoe UI", o["family"])
        self.assertEqual((o["weight"], o["size"], o["stretch"], o["spacing"]), ("600", "16px", "87.5%", "0.3px"))
        self.assertTrue(o["has"], "Bahnschrift is not installed here")
        self.assertTrue(o["bodyFamily"].startswith('"Segoe UI"'), o["bodyFamily"])  # only the title changes
        self.assertEqual(o["lines"], 1)
        self.assertLessEqual(o["overflow"], 0)
        items = o["items"]
        self.assertGreaterEqual(items[0]["l"], o["left"] - 0.5)
        self.assertLessEqual(items[-1]["r"], o["right"] + 0.5, items)
        for a, b in zip(items, items[1:]):
            self.assertLess(a["r"], b["l"], (a, b))

    def test_at_100(self):
        self.check(measure(1))

    def test_at_150(self):
        self.check(measure(1.5))


if __name__ == "__main__":
    unittest.main()
