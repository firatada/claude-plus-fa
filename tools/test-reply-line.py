# The line between two replies in the Reply window (asked 2026-12-29: the hairline under a reply's Send to Session was
# hardly seen, so which part the button sends was not clear). In the real agent-reply.html in headless Edge, at device
# scales 1, 1.5 and 2.25, under Latest, an exchange shown from History and a pinned view:
#   - between two replies a line of at least 2 CSS px, drawn whole in device pixels, at least 3:1 against the page
#     under it (measured on the screenshot's pixels, not read from the CSS);
#   - the distances say the line ends the reply above it: its Send to Session is closer to its own text and to the
#     line than the next reply's time is to the line;
#   - grey and apart from what frames or parts things: not a frame's --sel-line, not a table's or the bottom bar's
#     --line;
#   - no line under the last reply (the bottom bar's edge ends it) and none in a pinned view's single reply;
#   - its ends fade (asked 2026-12-29): along the line, each end reaches the page's own colour, the middle (40 px in
#     from each end) is one colour at least 3:1, and the two ends are mirror images; also at the Reply window's least
#     width; the fade moves nothing (every reply, time and Send to Session where it is with the fade taken away);
#   - in Windows' high contrast mode (forced-colors) the line is still drawn, at least 3:1 against the page.
# Fails on the code before (a 1 px --line hairline, 1.2:1; the button 10 px over it and the next time 8 px under it);
# the fade's tests fail on the solid 2 px line that came next (its ends are full colour).
# Run: python -I tools/test-reply-line.py
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("test_reply_page", os.path.join(HERE, "test-reply.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)  # its page_html(), contrast(), EDGE and SAFE_FLAGS; its tests are not run
try:
    from playwright.sync_api import sync_playwright
    from PIL import Image
except ImportError:
    sync_playwright = None

NARROW = 480  # the Reply window's least width (REPLY_MIN_W in agent-panel.pyw, the History list folded)
R1 = "First reply, with a paragraph of text that runs on.\\n\\n- one\\n- two"
R2 = "Second reply.\\n\\n| a | b |\\n|---|---|\\n| 1 | 2 |"
R3 = "Third reply, the last one.\\n\\n```js\\nconst x = 1;\\n```"
TEST = r"""<script>
T_API.exchange = (sid, id) => Promise.resolve(id ? {older: {id, replies: [{id: "o1", when: "09:00", text: "Older one.\n\nMore."},
  {id: "o2", when: "09:01", text: "Older two."}, {id: "o3", when: "09:02", text: "Older three."}]}} : null);
reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "%s"}, {id: "m2", when: "10:01", text: "%s"},
  {id: "m3", when: "10:02", text: "%s"}], answers: {}, selections: [], note: "",
  pins: [{id: "m1", label: "a pin", when: "10:00", text: "%s"}]});
window.measure = () => {
  const reps = [...document.querySelectorAll("#replies .reply")];
  return reps.map((r, i) => {
    const cs = getComputedStyle(r), n = reps[i + 1], f = r.querySelector(".rfoot"), b = f && f.querySelector(".rsend");
    const last = f && f.previousElementSibling.getBoundingClientRect(), bb = b && b.getBoundingClientRect();
    const o = {top: cs.borderTopWidth, topColor: cs.borderTopColor, bottom: cs.borderBottomWidth, rect: r.getBoundingClientRect().toJSON()};
    if (n) {
      const nr = n.getBoundingClientRect(), nw = parseFloat(getComputedStyle(n).borderTopWidth);
      o.textToBtn = bb.top - last.bottom; o.btnToLine = nr.top - bb.bottom;
      o.lineToNext = n.querySelector(".rtop").getBoundingClientRect().top - (nr.top + nw);
      o.lineY = nr.top; o.lineW = nw; o.x = (nr.left + nr.right) / 2; o.left = nr.left; o.right = nr.right;
    }
    return o;
  });
};
window.boxes = () => [...document.querySelectorAll("#replies .reply, #replies .rtop, #replies .rsend")]
  .map(e => e.getBoundingClientRect().toJSON());
window.unfaded = () => {  // where everything is with the fade taken away
  const st = document.createElement("style");
  st.textContent = ".reply + .reply { border-image: none !important; }";
  document.head.append(st);
  const b = boxes();
  st.remove();
  return b;
};
window.css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
window.done = true;
</script>""" % (R1, R2, R3, R1)


def rgb(c):
    import re
    return tuple(int(v) for v in re.findall(r"\d+", c)[:3])


@unittest.skipUnless(tr.EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class Line(unittest.TestCase):
    seen = {}

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="claude-plus-test-line-")
        try:
            path = os.path.join(d, "page.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(tr.page_html(TEST, pywebview=True))
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=tr.EDGE, headless=True, args=list(tr.SAFE_FLAGS),
                                       ignore_default_args=["--hide-scrollbars"])
                for width, scale in [(w, sc) for w in (820, NARROW) for sc in (1, 1.5, 2.25)] + [(820, "hc")]:
                    dpr = 1 if scale == "hc" else scale
                    p = b.new_page(viewport={"width": width, "height": 900}, device_scale_factor=dpr)
                    if scale == "hc":
                        p.emulate_media(forced_colors="active")
                    p.goto("file:///" + path.replace("\\", "/"))
                    p.wait_for_function("window.done")
                    for view, go in (("latest", None), ("history", "showExchange('x1')"), ("pinned", "showView('m1')")):
                        if go:
                            p.evaluate(go)
                        p.wait_for_timeout(300)
                        m = p.evaluate("measure()")
                        shot = Image.open(io.BytesIO(p.screenshot(scale="device"))).convert("RGB")
                        px = []
                        for r in m:
                            if "lineY" not in r:
                                continue
                            x, y0 = round(r["x"] * dpr), round(r["lineY"] * dpr)
                            col = [shot.getpixel((x, y)) for y in range(y0 - 4, y0 + round(4 * dpr) + 4)]
                            ym = int((r["lineY"] + r["lineW"] / 2) * dpr)  # the line's middle device row
                            x0, x1 = round(r["left"] * dpr), round(r["right"] * dpr)
                            row = [shot.getpixel((x, ym)) for x in range(x0, x1)]
                            bg = shot.getpixel((x0 + 1, round((r["lineY"] - 3) * dpr)))  # the page just over the line
                            px.append({"col": col, "y0": y0 - 4, "row": row, "bg": bg, "dpr": dpr})
                        cls.seen[(width, scale, view)] = {
                            "m": m, "px": px, "faint": p.evaluate("css('--faint')"),
                            "sel": p.evaluate("css('--sel-line')"), "line": p.evaluate("css('--line')"),
                            "foot": p.evaluate("getComputedStyle(document.getElementById('foot')).borderTopColor"),
                            "boxes": p.evaluate("boxes()"), "unfaded": p.evaluate("unfaded()"),
                            "image": p.evaluate("(e => e ? getComputedStyle(e).borderImageSource : '')"
                                                "(document.querySelector('#replies .reply + .reply'))")}
                    p.close()
                b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def cases(self, views=("latest", "history"), hc=False):
        for (width, scale, view), s in sorted(self.seen.items(), key=lambda kv: str(kv[0])):
            if view in views and (scale == "hc") == hc:
                yield (width, scale), view, s

    def test_a_line_between_two_replies_and_none_under_the_last(self):
        for scale, view, s in self.cases():
            m = s["m"]
            self.assertEqual(len(m), 3, (scale, view))
            self.assertEqual(m[0]["top"], "0px")
            for r in m[1:]:
                self.assertGreaterEqual(float(r["top"][:-2]), 2, (scale, view, r))
            for r in m:
                self.assertEqual(r["bottom"], "0px", (scale, view))

    def test_the_line_is_3_to_1_against_the_page_and_whole_in_device_pixels(self):
        for scale, view, s in self.cases():
            for p in s["px"]:
                col = p["col"]
                bg = col[0]
                dark = [c for c in col if tr.contrast("rgb%s" % (c,), "rgb%s" % (bg,)) >= 3]
                self.assertGreaterEqual(len(dark), 2, (scale, view, col))  # at least 2 device px at 3:1 or more
                self.assertTrue(all(c == dark[0] for c in dark), (scale, view, col))  # one colour, no blur
                # its ink, edge rows a fractional scale shares with the page counted by how dark they are: 2 CSS px
                ink = sum((bg[1] - c[1]) / (bg[1] - dark[0][1]) for c in col)
                self.assertGreaterEqual(ink, 2 * p["dpr"] - 0.25, (scale, view, col))

    def test_the_distances_say_the_line_ends_the_reply_above(self):
        for scale, view, s in self.cases():
            for r in s["m"][:-1]:
                self.assertLess(r["textToBtn"], r["lineToNext"], (scale, view, r))
                self.assertLess(r["btnToLine"], r["lineToNext"], (scale, view, r))

    def test_grey_and_apart_from_frames_tables_and_the_bottom_bar(self):
        for scale, view, s in self.cases():
            c = rgb(s["m"][1]["topColor"])
            self.assertEqual(len(set(c)) <= 3 and max(c) - min(c) <= 40, True, c)  # a grey, not the blue
            for other in (s["sel"], s["line"], s["foot"]):
                o = rgb(other) if other.startswith("rgb") else tuple(int(other.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
                self.assertNotEqual(c, o, (scale, view, other))
            self.assertEqual(c, tuple(int(s["faint"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)))  # look.md's own grey

    def test_a_pinned_view_shows_its_reply_with_no_line(self):
        for scale, view, s in self.cases(("pinned",)):
            self.assertEqual(len(s["m"]), 1, scale)
            self.assertEqual((s["m"][0]["top"], s["m"][0]["bottom"]), ("0px", "0px"))

    def test_each_end_fades_to_the_page_and_the_middle_is_full(self):
        for scale, view, s in self.cases():
            for p in s["px"]:
                row, bg, dpr = p["row"], p["bg"], p["dpr"]
                self.assertGreater(len(row), 2 * 40 * dpr, (scale, view))
                for end in (row[0], row[-1]):  # the outermost device pixel: the page's colour, or all but
                    self.assertLessEqual(tr.contrast("rgb%s" % (end,), "rgb%s" % (bg,)), 1.1, (scale, view, end, bg))
                full = round(40 * dpr) + 1
                mid = row[full:-full]
                self.assertTrue(mid and all(c == mid[0] for c in mid), (scale, view, set(mid)))
                self.assertGreaterEqual(tr.contrast("rgb%s" % (mid[0],), "rgb%s" % (bg,)), 3, (scale, view, mid[0]))
                lum = [sum(c) for c in row[:full]]  # from the end inwards it only darkens
                self.assertTrue(all(a >= b - 3 for a, b in zip(lum, lum[1:])), (scale, view, lum))

    def test_the_two_ends_are_mirror_images(self):
        for scale, view, s in self.cases():
            for p in s["px"]:
                row = list(p["row"])
                while row and row[0] == p["bg"]:  # a fractional scale may leave a device column of page at an end
                    row.pop(0)
                while row and row[-1] == p["bg"]:
                    row.pop()
                n = len(row)
                for d in range(round(48 * p["dpr"])):  # a fractional scale may put the ends a device pixel apart
                    a = row[d]
                    near = min(max(abs(x - y) for x, y in zip(a, row[n - 1 - e])) for e in (d - 1, d, d + 1) if 0 <= e < n)
                    self.assertLessEqual(near, 3, (scale, view, d, a, row[n - 1 - d]))

    def test_the_fade_moves_nothing(self):
        for scale, view, s in self.cases(("latest", "history", "pinned")):
            self.assertEqual(s["boxes"], s["unfaded"], (scale, view))

    def test_high_contrast_mode_still_draws_the_line(self):
        cases = list(self.cases(hc=True))
        self.assertTrue(cases)
        for scale, view, s in cases:
            if view == "pinned":
                continue
            self.assertEqual(s["image"], "none", view)  # the system's border colour, not the fade
            for p in s["px"]:
                row, bg = p["row"], p["bg"]
                for c in (row[1], row[len(row) // 2], row[-2]):
                    self.assertGreaterEqual(tr.contrast("rgb%s" % (c,), "rgb%s" % (bg,)), 3, (view, c, bg))


if __name__ == "__main__":
    unittest.main()
