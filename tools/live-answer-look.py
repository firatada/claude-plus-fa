"""Pictures of the reply window answered while Claude works (asked 2026-12-27), to look at: the real page (pywebview's
style, the test stub for the panel: no clipboard, no paste, no session) in a headless Edge driven by Playwright, so no
window opens and no key or click reaches any other window. A made-up live reply grows, is answered, sent, grows on,
then the turn ends.

  python -I tools/live-answer-look.py OUT_PREFIX

Writes OUT_PREFIX-1-live.png .. OUT_PREFIX-6-ended.png and prints what each step measured.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("test_reply", os.path.join(HERE, "test-reply.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)
from playwright.sync_api import sync_playwright  # noqa: E402

M1 = {"id": "m1", "when": "14:02", "text": "I will look at the failing test first.\n\n- read the log\n- find the line"}
M2 = {"id": "m2", "when": "14:02", "text": "The log points at the config loader. I will check which file it reads."}
M3 = {"id": "m3", "when": "14:03", "text": "It reads `config/prod.json` even in tests.\n\n```js\nload(process.env.CFG || \"prod\")\n```"}
M4 = {"id": "m4", "when": "14:04", "text": "Done: the tests now load `config/test.json`.\n\n| file | change |\n|---|---|\n| loader.js | reads CFG |\n| test.json | new |"}
HEAD = lambda live: {"tabs": [{"sid": "s1", "name": "gameclub", "dot": "open", "on": True, "full": "gameclub\nC:\\x"}],
                     "meta": {"where": "C:\\x", "line": ("working on your prompt of 14:01" if live else
                                                         "last reply 14:04, after your prompt of 14:01")},
                     "open": True, "hist": False}


def state(reps, live, answers=None):
    return {"sid": "s1", "name": "gameclub", "replies": reps, "live": live, "selections": [], "note": "",
            "answers": answers or {}, "pins": [], "quick": [{"text": "Agreed."}, {"text": "No."}],
            "history": {"rows": [{"id": "u1", "when": "14:01", "text": "Why does the test fail?", "latest": True,
                                  "replies": [r["id"] for r in reps]},
                                 {"id": "u0", "when": "13:50", "text": "Set up the project", "latest": False,
                                  "replies": ["m0"]}], "more": False},
            "older": None, "prompt": {"when": "14:01", "text": "Why does the test fail?"}}


MEASURE = """() => {
  const q = s => document.querySelector(s), box = k => q(`#replies .ansrow[data-for="${k}"]`);
  const b = box("m2#0");
  return {working: !q("#working").hidden, live: document.body.classList.contains("live"),
    ids: [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id),
    m2box: b ? [b.firstChild.value, b.previousElementSibling && b.previousElementSibling.dataset.key] : null,
    focus: document.activeElement && document.activeElement.className, say: q("#say").textContent,
    sent: [...document.querySelectorAll("#replies .rsent")].map(s => s.textContent),
    unsentRows: document.querySelectorAll("#hrows .hx.unsent").length,
    dimmed: [...document.querySelectorAll("#replies .rpin, #replies .rsend, #send")].filter(b => +getComputedStyle(b).opacity < 1).length};
}"""


def main(out):
    d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(tr.page_html("", pywebview=True))
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=tr.EDGE, headless=True, args=tr.SAFE_FLAGS)
            try:
                pg = b.new_page(viewport={"width": 820, "height": 760})
                errors = []
                pg.on("pageerror", lambda e: errors.append(str(e)))
                pg.goto("file:///" + path.replace("\\", "/"))
                show = lambda st, live: pg.evaluate("([h, s]) => { reply.head(h); reply.show(s); }", [HEAD(live), st])
                shot = lambda n: pg.screenshot(path="%s-%s.png" % (out, n))
                log = lambda n: print(n, json.dumps(pg.evaluate(MEASURE)), flush=True)
                show(state([M1, M2], True), True)
                pg.wait_for_timeout(300)
                pg.hover('#replies .para[data-key="m2#0"]')
                pg.wait_for_timeout(700)  # the hint's 400 ms
                shot("1-live"); log("1-live")
                pg.click('#replies .para[data-key="m2#0"]')
                pg.keyboard.type("Check config/test.json as well")
                pg.wait_for_timeout(400)
                shot("2-typing"); log("2-typing")
                # the text grows while the box has the keyboard: held, nothing moves under the caret
                show(state([M1, M2, M3], True, {"m2#0": {"text": "Check config/test.json as well", "passage": M2["text"]}}), True)
                pg.wait_for_timeout(300)
                log("3-held")
                pg.keyboard.press("Enter")  # leaves the box, the text kept: the held update is drawn
                pg.mouse.move(5, 740)
                pg.wait_for_timeout(400)
                shot("3-grown"); log("3-grown")
                pg.click("#send")
                pg.wait_for_timeout(500)
                shot("4-sent"); log("4-sent")
                show(state([M1, M2, M3, {"id": "m3b", "when": "14:03", "text": "Running the tests again."}], True,
                           {"m2#0": {"text": "Check config/test.json as well", "passage": M2["text"], "sent": True}}), True)
                pg.wait_for_timeout(400)
                shot("5-sent-grows"); log("5-sent-grows")
                # the turn ends: the text between tool calls goes; m2's answer went with the send, so it goes too
                show(state([M4], False, {"m2#0": {"text": "Check config/test.json as well", "passage": M2["text"], "sent": True}}), False)
                pg.wait_for_timeout(400)
                shot("6-ended"); log("6-ended")
                print("errors", errors)
            finally:
                b.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
