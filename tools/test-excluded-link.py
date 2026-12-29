# The link under the list that shows or hides the excluded sessions (hidden, deleted and headless ones, kept out of
# the main list), in the real page (agent-panel.html) in headless Edge:
#   - closed it reads "Show Excluded Sessions (n)", open "Hide Excluded Sessions (n)", the count kept in both, on both
#     docks (on top with its ▾ / ▴), and aria-expanded follows;
#   - on top "Show" and "Hide" take the same width, so the strip does not shift when the list opens;
#   - its tooltip says in one line what an excluded session is; a label cut with "…" shows in full as its first line;
#   - the right dock's section heading and the empty list's words use the same term.
# Run: python -I tools/test-excluded-link.py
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
TIP = "Excluded sessions are the hidden, deleted and headless ones, kept out of the main list."
STUB = r"""<script>
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => Promise.resolve(null)})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  const S = o => Object.assign({here: true, bg: [], agents: [], path: "C:\\work\\" + o.id, where: "C:\\work\\" + o.id,
                                age: "2h", ctx: 40, status: null}, o);
  const base = {scanned: true, ready: true, error: null, dbl: 500, claude: null, strip: true, reply: true};
  const set = [S({id: "a", title: "main one"}), S({id: "h", title: "hidden one", hidden: true}),
               S({id: "d", title: "deleted one", here: false}), S({id: "x", title: "headless one", headless: true})];
  const f = document.getElementById("footer");
  const look = () => ({text: f.textContent.replace(/\s+/g, " ").trim(), label: f.dataset.label, full: f.dataset.full,
                       expanded: f.getAttribute("aria-expanded"), width: f.getBoundingClientRect().width,
                       sect: (document.getElementById("sect") || {}).textContent || null});
  const tipText = () => { const t = document.querySelector(".tip"); return t ? t.textContent : null; };
  const out = {};
  app.update(Object.assign({}, base, {sessions: set}));
  await wait(30);
  out.closed = look();
  f.click();
  await wait(30);
  out.open = look();
  f.click();
  await wait(30);
  // the tooltip, with the label cut: the row made narrow so the words end in "…"
  if (!document.body.classList.contains("top")) {
    f.style.maxWidth = "60px";
    tipShow(f);
    out.cutTip = tipText();
    tipHide();
    f.style.maxWidth = "";
    tipShow(f);
    out.wholeTip = tipText();
    tipHide();
  }
  // every session excluded: the empty list says so in the same term
  app.update(Object.assign({}, base, {sessions: set.slice(1)}));
  await wait(30);
  out.empty = (document.querySelector("#list .empty") || {}).textContent || null;
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(dock):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(ROOT, "agent-report.html"), encoding="utf-8") as f:  # as the panel puts it in (report_page()):
        page = page.replace("<!--report-->", f.read(), 1)  # the foot's bug button is styled there
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 486)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-excluded-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=5000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1", "file:///" + path.replace("\\", "/")],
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
class Link(unittest.TestCase):
    def test_right_dock(self):
        o = edge_page("right")
        self.assertEqual(o["closed"]["text"], "Show Excluded Sessions (3)")
        self.assertEqual(o["open"]["text"], "Hide Excluded Sessions (3)")
        self.assertEqual((o["closed"]["expanded"], o["open"]["expanded"]), ("false", "true"))
        self.assertEqual((o["closed"]["label"], o["open"]["label"]), ("Show Excluded Sessions (3)", "Hide Excluded Sessions (3)"))
        self.assertEqual(o["closed"]["full"], TIP)
        self.assertEqual(o["open"]["full"], TIP)
        self.assertEqual(o["open"]["sect"], "EXCLUDED SESSIONS")
        self.assertEqual(o["cutTip"], "Show Excluded Sessions (3)\n" + TIP)
        self.assertEqual(o["wholeTip"], TIP)
        self.assertEqual(o["empty"].replace("Show Them", "").strip(), "All 3 sessions are excluded (hidden, deleted or headless).")

    def test_top_dock(self):
        o = edge_page("top")
        self.assertEqual(o["closed"]["text"], "ShowHide Excluded Sessions (3) ▾")  # one word of the two is invisible
        self.assertEqual(o["open"]["text"], "ShowHide Excluded Sessions (3) ▴")
        self.assertEqual((o["closed"]["label"], o["open"]["label"]), ("Show Excluded Sessions (3)", "Hide Excluded Sessions (3)"))
        self.assertEqual((o["closed"]["expanded"], o["open"]["expanded"]), ("false", "true"))
        self.assertEqual(o["closed"]["full"], TIP)
        self.assertEqual(o["closed"]["width"], o["open"]["width"])


if __name__ == "__main__":
    unittest.main()
