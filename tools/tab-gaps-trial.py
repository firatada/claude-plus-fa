# Trial: the reply window's session tabs and its "Still working…" (asked 2026-12-07), in instance-shots-trial.py's
# hidden test instance (cloaked windows, a made-up profile). The head is given six made-up tabs (one asking) and each
# tab's ink is measured in the window's own picture: the gap over the name's top and under its foot, in real pixels.
# Then the open session is idle, then working (its status file busy and a message ending in tool_use).
#   python tools/tab-gaps-trial.py OUT [DSF]
# OUT gets idle.png, working.png, asking.png and result.json. Look at them, then delete them.
# Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rewind_trial", os.path.join(HERE, "rewind-trial.py"))
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
ist = rt.ist
NAMES = ["Brand kit Hall", "billing_export_July", "dashboard", "Bulk upload helper for the Hall",
         "TOTAL", "Tidy the old photo library"]
RECTS = """JSON.stringify({dpr: devicePixelRatio, tabs: [...document.querySelectorAll(".tab")].map(t => {
  const r = t.getBoundingClientRect(), n = t.querySelector(".nm");
  return [n.textContent, r.left, r.top, r.width, r.height, n.className, !!t.querySelector(".dot")];
}), work: document.getElementById("working").hidden ? "" : document.getElementById("working").textContent})"""


def gaps(png, got):
    """[name, gap over the ink, gap under it] in picture pixels: dark pixels inside the border, the dot left out."""
    from PIL import Image
    im = Image.open(png).convert("RGB")
    d, out = got["dpr"], []
    for name, x, y, w, h, _, dot in got["tabs"]:
        x0, y0, x1, y1 = round(x * d), round(y * d), round((x + w) * d), round((y + h) * d)
        rows = []
        for py in range(y0 + round(2 * d), y1 - round(2 * d)):
            for px in range(x0 + round(4 * d), x1 - round((11 if dot else 4) * d)):
                if sum(im.getpixel((px, py))) < 450:
                    rows.append(py)
                    break
        out.append([name, rows[0] - y0, y1 - 1 - rows[-1]])
    return out


def act(out, home):
    def run(panel, ns):
        time.sleep(8)
        sid = "00000000-0000-0000-0000-000000000001"
        path = os.path.join(home, ".claude", "projects", "C--Windows", sid + ".jsonl")
        status = os.path.join(home, ".claude", "sessions", "%d.json" % os.getpid())
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        win = lambda: ns["own_window"](ns["REPLY_TITLE"])
        got = {}

        def shot(key):
            got[key] = json.loads(panel.reply.evaluate_js(RECTS))
            ist.capture(win(), os.path.join(out, key + ".png"))
        shot("idle")
        with open(status, encoding="utf-8") as f:
            o = json.load(f)
        o["status"] = "busy"
        with open(status, "w", encoding="utf-8") as f:
            json.dump(o, f)
        with open(path, "a", encoding="utf-8") as f:
            for line in ({"parentUuid": "s9", "type": "user", "uuid": "u20", "cwd": "C:\\Windows", "sessionId": sid,
                          "timestamp": ts, "message": {"role": "user", "content": "Run the full check."}},
                         {"parentUuid": "u20", "type": "assistant", "uuid": "a20", "cwd": "C:\\Windows", "sessionId": sid,
                          "timestamp": ts, "message": {"id": "m20", "role": "assistant", "model": "claude-opus-5-5",
                          "stop_reason": "tool_use", "content": [{"type": "text", "text": "Started the check."}]}}):
                f.write(json.dumps(line) + "\n")
        time.sleep(9)
        shot("working")
        head = {"tabs": [{"sid": sid if i == 0 else "x%d" % i, "name": n, "dot": "ask" if i == 2 else "work" if i == 1 else "open",
                          "on": i == 0, "full": n} for i, n in enumerate(NAMES)],
                "meta": {"name": "invoice check", "where": "C:\\Windows", "line": "working on your prompt"}, "open": True, "hist": False}
        panel.push_head = lambda *a, **k: None  # the made-up tabs stay
        time.sleep(1)
        panel.reply.evaluate_js("reply.head(%s)" % json.dumps(head))
        time.sleep(2)
        shot("asking")
        got["gaps"] = gaps(os.path.join(out, "asking.png"), got["asking"])
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, indent=1, ensure_ascii=False)
        print(json.dumps({"work": [got[k]["work"] for k in ("idle", "working")], "classes": [t[5] for t in got["asking"]["tabs"]],
                          "gaps": got["gaps"]}, ensure_ascii=False), flush=True)
    return run


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-tabs-")
    home = os.path.join(base, "home")

    class A:
        dsf = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
        dock = "right"
        pyw = os.path.join(HERE, "..", "agent-panel.pyw")
        wait = 8
    try:
        ist.run(A, out, base, act=act(out, home), setup=rt.setup_for(home))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
