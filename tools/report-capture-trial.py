# Trial: Report a Bug in the real panel. Runs the repo's panel as instance-shots-trial.py's hidden test instance
# (cloaked windows, a made-up profile: two sessions, three screenshots, a reply ending in a question, so the panel,
# the Reply window and the screenshot strip are all open) and presses the bug button through the page (no OS input:
# nothing of the maintainer's is clicked, focused or raised). The windows are cloaked, never on screen, so every
# picture is taken the way a covered window's is.
#   python tools/report-capture-trial.py OUT [--live] [--dock top]
# OUT gets result.json (what each step left), <key>-masked.png and <key>-plain.png (each window's picture as the report
# holds it), and one picture of the panel per form state: busy.png, rest.png, empty.png (Send with nothing typed),
# email.png (a wrong address left), show.png (Show Text on the panel's picture), removed.png, sending.png, failed.png,
# sent.png. Without --live, report_send()'s request goes to a stand-in that waits 2 s and then fails or answers ok;
# with --live, the last Send goes to the real server with a made-up report, which is then fetched with the admin key
# (~/.claude/claude-plus-admin.key, never printed) and deleted (POST /admin/report-done). Run without -I: pywebview
# is a user-site package. The profile is deleted at the end.
# --bugs shows the bug inbox's lines instead (the maintainer's side, agent-panel-bugs.py): the made-up profile's
# claude-plus.local.json gets "bug_inbox" (the repo) and its state two made-up reports, one fixed and one waiting; no
# admin key, so nothing is pulled. OUT gets bugs.png, then bugs-dismissed.png after Dismiss on the waiting one.
import argparse, importlib.util, json, os, shutil, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)
KEY_FILE = os.path.join(os.path.expanduser("~"), ".claude", "claude-plus-admin.key")  # read before the profile moves

STATE = """JSON.stringify({
  open: document.body.classList.contains("report"),
  busy: document.getElementById("bug").classList.contains("busy"),
  about: [...document.querySelectorAll("#rabout div")].map(d => d.textContent),
  images: [...document.querySelectorAll("#rimgs .rimg")].map(c => c.textContent.replace(/\\s+/g, " ").trim()),
  log: document.getElementById("rlog-b").textContent, acts: document.getElementById("racts-b").textContent,
  actions: document.getElementById("racts").textContent,
  text_why: document.getElementById("rtext-why").hidden ? "" : document.getElementById("rtext-why").textContent,
  mail_why: document.getElementById("rmail-why").hidden ? "" : document.getElementById("rmail-why").textContent,
  send: document.getElementById("rsend").textContent, err: document.getElementById("rerr").textContent,
  done: !document.getElementById("rdone").hidden, focus: document.activeElement && document.activeElement.id,
  wide: [innerWidth, document.getElementById("report").scrollWidth]})"""


def admin(path, body=None):
    with open(KEY_FILE, encoding="utf-8") as f:
        key = f.read().strip()
    req = urllib.request.Request("https://claude-plus-api.firatada-com.workers.dev" + path, method="POST" if body else "GET",
                                 data=json.dumps(body).encode() if body else None)
    req.add_header("Authorization", "Bearer " + key)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "claude-plus-fa-trial")  # Cloudflare refuses Python's own (403)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def act(out, live, r):
    def run(panel, ns):
        time.sleep(8)
        js = panel.window.evaluate_js
        mod = panel.report_mod
        shot = lambda name: ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, name + ".png"))

        def step(name, pic=True):
            r[name] = json.loads(js(STATE))
            if pic:
                time.sleep(0.4)
                shot(name)

        r["windows"] = {k: bool(ns["own_window"](t)) for k, t in
                        (("panel", ns["TITLE"]), ("reply", ns["REPLY_TITLE"]), ("strip", ns["SHOTS_TITLE"]))}
        for w in (panel.reply, panel.strip):  # one key in each other window, for the action list (F6: no handler)
            try:
                w.evaluate_js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'F6', bubbles: true}))")
            except Exception:
                pass
        js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'F5', bubbles: true}))")
        js("document.getElementById('bug').click()")
        r["busy"] = json.loads(js(STATE))
        shot("busy")
        for _ in range(100):
            if json.loads(js(STATE))["open"]:
                break
            time.sleep(0.1)
        time.sleep(0.6)
        step("rest")
        rep = panel.report
        r["image_sizes"] = {}
        for i in rep.images:
            for kind in ("masked", "plain"):
                with open(os.path.join(out, "%s-%s.png" % (i["key"], kind)), "wb") as f:
                    f.write(i[kind])
            r["image_sizes"][i["key"]] = [i["size"], len(i["masked"]), len(i["plain"])]
        r["log_text"] = rep.log
        js("document.getElementById('rsend').click()")
        time.sleep(0.3)
        step("empty")
        js("const m = document.getElementById('rmail'); m.focus(); m.value = 'someone at example'; m.dispatchEvent(new Event('input'));"
           " m.dispatchEvent(new Event('blur'))")
        step("email")
        js("const m = document.getElementById('rmail'); m.value = ''; m.dispatchEvent(new Event('input')); m.blur();"
           " const t = document.getElementById('rtext'); t.value = 'Made-up trial report: the Rename box did not take Enter.';"
           " t.dispatchEvent(new Event('input'))")
        js("document.querySelector('#rimgs .rimg[data-key=panel] .rshow').click()")
        time.sleep(0.8)
        step("show")
        r["show_state"] = rep.image("panel")["show"]
        js("document.querySelector('#rimgs .rimg[data-key=panel] .rshow').click()")
        time.sleep(0.8)
        js("document.querySelector('#rimgs .rimg[data-key=strip] .rdrop') && document.querySelector('#rimgs .rimg[data-key=strip] .rdrop').click()")
        time.sleep(0.6)
        step("removed")
        r["kept"] = {i["key"]: i["on"] for i in rep.images}

        real_send = mod.send
        mode = {"fail": True}

        def stand_in(report, text, email, url=None, timeout=60):
            time.sleep(2)
            if mode["fail"]:
                return {"err": "server"}
            if live:
                got = real_send(report, text, email)
                r["live_send"] = got
                return got
            r["body_bytes"] = len(report.body(text, email))
            return {"ok": True, "id": 0}
        mod.send = stand_in
        js("document.getElementById('rsend').scrollIntoView({block: 'center'}); document.getElementById('rsend').click()")
        time.sleep(0.8)
        step("sending")
        time.sleep(2)
        step("failed")
        mode["fail"] = False
        js("document.getElementById('rsend').click()")
        for _ in range(300):
            if json.loads(js(STATE))["done"]:
                break
            time.sleep(0.1)
        step("sent")
        r["report_after"] = panel.report is None
        if live:
            rid = (r.get("live_send") or {}).get("id")
            if rid:
                full = admin("/admin/report?id=%s" % rid)
                r["live_head"] = {k: full.get(k) for k in ("text", "version", "windows", "scale", "images")}
                r["live_actions"] = full.get("actions")
                r["live_done"] = admin("/admin/report-done", {"id": rid})
        js("document.getElementById('rdone-back').click()")
        time.sleep(0.5)
        step("back", pic=False)
    return run


def bugs_setup(ns):
    claude = os.path.join(os.environ["USERPROFILE"], ".claude")
    local = os.path.join(claude, "claude-plus.local.json")
    with open(local) as f:
        d = json.load(f)
    d["bug_inbox"] = {"repo": ist.ROOT}
    with open(local, "w") as f:
        json.dump(d, f)
    state = os.path.join(claude, "state", "bug-reports")
    for rid, st in ((7, {"state": "fixed", "branch": "bugfix/report-7", "sha": "0" * 40, "seen": False}),
                    (8, {"state": "queued", "seen": False})):
        os.makedirs(os.path.join(state, str(rid)))
        with open(os.path.join(state, str(rid), "status.json"), "w") as f:
            json.dump(st, f)
        with open(os.path.join(state, str(rid), "summary.md"), "w") as f:
            f.write("# Bug report %d\n" % rid)
    ns["Panel"].watch_bugs = lambda self: None


def bugs_act(out, r):
    def run(panel, ns):
        time.sleep(8)
        js = panel.window.evaluate_js
        shot = lambda name: ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, name + ".png"))
        state = "JSON.stringify([...document.querySelectorAll('#bugs .bline')].map(b => b.textContent))"
        r["bugs"] = json.loads(js(state))
        shot("bugs")
        js("document.querySelector('#bugs .bline[data-id=\"8\"] [data-a=dismiss]').click()")
        time.sleep(1.5)
        r["bugs_dismissed"] = json.loads(js(state))
        shot("bugs-dismissed")
    return run


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--live", action="store_true")
    a.add_argument("--bugs", action="store_true")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--pyw", default=os.path.join(ist.ROOT, "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    r = {}
    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    try:
        if args.bugs:
            ist.run(args, out, base, act=bugs_act(out, r), setup=bugs_setup)
        else:
            ist.run(args, out, base, act=act(out, args.live, r))
    finally:
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, default=str, ensure_ascii=False)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
