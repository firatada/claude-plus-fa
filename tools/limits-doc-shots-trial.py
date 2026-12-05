# Trial: the size limits notice compared with the person's own limits doc ("limits_doc"), and Update's confirm in
# place, in a hidden test instance (tools/instance-shots-trial.py: its own mutex and event names, a throwaway
# claude-plus-test- profile, every window cloaked) with a made-up notice and a made-up md-limits.md in that profile;
# nothing is fetched and Claude Code is not read (the watch thread is stubbed). Captures the panel in these states:
#   notice.png    the notice with "md-limits.md says 25,000; Claude Code now uses 30,000" under the rows and
#                 "Update md-limits.md" before Dismiss
#   plan.png      after Update: the rows Write would change, old and new, with the Write (primary) and Cancel buttons (Cancel focused)
#   cancel.png    after Esc: the confirm gone, the notice as it was
#   written.png   after Update, then Write: what was written, the notice without the doc's lines and without Update
#   refused.png   a changed number with no row in the doc beside one that differs: the row says so, Update says why
#                 nothing is written, and the doc is unchanged
# and writes the texts, the doc before and after, and the focus into limits-doc.json.
#   python tools/limits-doc-shots-trial.py OUT [--dock right|top]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end; delete OUT after looking.
import argparse, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

DOC = """# Claude Code's size limits

## Current limits

| Limit | Value | Unit | Source |
|---|---|---|---|
| Read, one call | 25,000 | tokens | https://code.claude.com/docs/en/tools-reference |
| Read in Claude Code, one call | 25,000 | tokens | Claude Code 2.1.337 |
| Lines one Read returns | 2,000 | lines | Claude Code 2.1.337 |

Last checked: 2026-12-01 against Claude Code 2.1.337.
"""
LOOK = ("JSON.stringify({line: (e => e && !e.hidden ? e.innerText : null)(document.getElementById('sizes')),"
        " buttons: [...document.querySelectorAll('#sizes button')].map(b => [b.textContent, b.dataset.full, b.className]),"
        " lefts: [...new Set([...document.querySelectorAll('#sizes .shead, #sizes .srow, #sizes .sconf > div:not(.sbtns)')]"
        "  .flatMap(e => { const r = document.createRange(); r.selectNodeContents(e); const q = [...r.getClientRects()];"
        "   const m = new Map(); q.forEach(c => { const k = Math.round(c.top / 8); m.set(k, Math.min(m.has(k) ? m.get(k) : 1e9, c.left)); });"
        "   return [...m.values()].map(Math.round); }))],"
        " focus: (e => e && e.tagName === 'BUTTON' ? e.textContent : e && e.tagName)(document.activeElement),"
        " alert: (e => e && e.textContent)(document.querySelector('#sizes .sconf [role=alert]'))})")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.dsf, args.pyw = None, os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-limits-doc-")
    result = {}

    def setup(ns):
        ns["Panel"].watch_limits = lambda self: None  # nothing fetched, Claude Code not read

    def act(panel, ns):
        time.sleep(args.wait)
        mod = panel.lim_mod
        doc = os.path.join(os.environ["USERPROFILE"], "mindmap", "md-limits.md")
        os.makedirs(os.path.dirname(doc), exist_ok=True)
        with open(doc, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(DOC)
        with open(ns["LOCAL"], encoding="utf-8") as f:
            local = json.load(f)
        local["limits_doc"] = doc
        with open(ns["LOCAL"], "w", encoding="utf-8") as f:
            json.dump(local, f)
        now = time.time()
        values = {k: {"value": v, "at": now} for k, v in mod.KNOWN.items()}
        values["cc_read_tokens"]["value"] = 30000
        mod.save({"checked": now, "failed": [], "cc": {"sig": None, "version": "2.1.400"}, "values": values,
                  "notice": {"budget_was": [50000, 2000], "changes": {
                      "cc_read_tokens": {"old": 25000, "new": 30000, "why": None, "at": now}}}})

        def shot(name, settle=0.9, push=True):
            if push:
                panel.push(force=True)
            time.sleep(settle)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name] = json.loads(panel.window.evaluate_js(LOOK))

        def click(a):
            panel.window.evaluate_js("document.querySelector('#sizes [data-a=%s]').click()" % a)

        shot("notice")
        click("doc")
        shot("plan", 1.2, push=False)
        panel.window.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        shot("cancel", 0.6, push=False)
        with open(doc, "rb") as f:
            result["doc_before"] = f.read().decode("utf-8")
        click("doc")
        time.sleep(1.2)
        click("write")
        shot("written", 2.0, push=False)
        with open(doc, "rb") as f:
            result["doc_after"] = f.read().decode("utf-8")
        # a number with no row in the doc beside one that differs: Update says why, and changes nothing
        values["cc_read_tokens"]["value"] = 35000
        st = mod.load()
        st["notice"]["changes"]["cc_read_tokens"].update(new=35000)
        st["notice"]["changes"]["memory_kb"] = {"old": 25, "new": 30, "why": None, "at": now}
        st["values"] = values
        mod.save(st)
        panel.push(force=True)
        time.sleep(1.0)
        with open(doc, "rb") as f:
            before = f.read()
        click("doc")
        shot("refused", 1.2, push=False)
        with open(doc, "rb") as f:
            result["refused_unchanged"] = f.read() == before

    try:
        inst.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    with open(os.path.join(out, "limits-doc.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)
    print(json.dumps(result, indent=1, ensure_ascii=True))


if __name__ == "__main__":
    main()
