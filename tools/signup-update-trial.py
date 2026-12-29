# Trial: a person who updates from v1.14.0 (no sign-up then) meets the sign-up form, which is on for everyone since
# v1.15.0, at the panel's first start after the update, on a PC that cannot reach the server. On a desktop of its own
# (CreateDesktop), never the maintainer's: the repo's agent-panel.pyw as a hidden test instance
# (tools/instance-shots-trial.py) in a made-up profile whose claude-plus.local.json has NO "signup_screen" key, as an
# updater's has. The server is a closed port on 127.0.0.1: the instance loads a copy of agent-panel-signup.py with
# SERVER pointed there, so nothing reaches the real one. raise_panel() is left real (on its own desktop it cannot take
# the maintainer's foreground). Checked:
#   - the update's own finish while the form is due: progress.json at "starting" for this version, so the new panel
#     must write started.json (else the updater rolls back) and set "Updated to v<x>";
#   - the form is in the cards' place and the panel shows; the Reply window stays away;
#   - nothing of the person's is lost: their reply drafts, pins, sessions and settings are byte for byte the same after;
#   - Continue with a made-up address and the Terms ticked says the server cannot be reached, keeps what was typed, and
#     can be pressed again (the same answer, no account kept);
#   - toggle() twice (the tray's click and Show Desktop's way back call it) brings the panel back with the form.
#   python tools/signup-update-trial.py OUT   (not -I: pywebview is a user-site package)
# Prints the checks and writes OUT/result.json. Nothing is clicked or typed outside the instance's own page; no
# clipboard is used. The profile is deleted at the end.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
_spec = importlib.util.spec_from_file_location("minimise_band", os.path.join(HERE, "minimise-band-trial.py"))
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)
_spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inst)
u, k32, SI, PI = mb.u, mb.k32, mb.SI, mb.PI
DESKTOP = "claude-plus-test-signup-update-%d" % os.getpid()
OFFLINE = "http://127.0.0.1:9"  # the discard port: nothing listens, every call fails at once
MINE = {"reply-drafts.json": '{"s1": {"text": "my unsent answer", "at": 1}}',
        "reply-pins.json": '{"pins": [{"id": "p1", "name": "kept pin"}]}'}


def outer(args):
    u.CreateDesktopW.restype = wt.HANDLE
    u.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID]
    u.CloseDesktop.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    desk = u.CreateDesktopW(DESKTOP, None, None, 0, 0x10000000, None)  # GENERIC_ALL
    if not desk:
        sys.exit("CreateDesktop failed: %d" % ctypes.get_last_error())
    cmd = [sys.executable, os.path.abspath(__file__), out, "--inner"]
    si = SI(cb=ctypes.sizeof(SI), desk="WinSta0\\" + DESKTOP)
    pi = PI()
    if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd)), None, None,
                              False, 0x00000008, None, HERE, ctypes.byref(si), ctypes.byref(pi)):  # DETACHED
        sys.exit("CreateProcess failed: %d" % ctypes.get_last_error())
    if k32.WaitForSingleObject(pi.p, 180000):
        k32.TerminateProcess(wt.HANDLE(pi.p), 1)
        print("the instance did not end in 180 s")
    u.CloseDesktop(desk)
    try:
        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        with open(os.path.join(out, "inner.txt"), encoding="utf-8", errors="replace") as f:
            sys.exit("no result\n" + f.read()[-3000:])
    for k, v in r.items():
        print("%-28s %s" % (k, json.dumps(v, ensure_ascii=False)))
    checks = r.get("checks", {})
    print("checks: %d, as wanted: %d" % (len(checks), sum(1 for v in checks.values() if v)))


def inner(args):
    out = os.path.abspath(args.out)
    sys.stdout = sys.stderr = open(os.path.join(out, "inner.txt"), "w", encoding="utf-8")
    base = tempfile.mkdtemp(prefix="claude-plus-test-signup-update-")
    result, checks = {}, {}
    result["checks"] = checks
    version = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    offline_py = os.path.join(base, "agent-panel-signup.py")
    src = open(os.path.join(ROOT, "agent-panel-signup.py"), encoding="utf-8").read()
    old = 'SERVER = "https://claude-plus-api.firatada-com.workers.dev"'
    assert old in src
    with open(offline_py, "w", encoding="utf-8") as f:
        f.write(src.replace(old, "SERVER = %r" % OFFLINE).replace('os.path.join(HERE, "agent-panel-signup-texts.json")',
                                                                   repr(os.path.join(ROOT, "agent-panel-signup-texts.json")))
                .replace('os.path.join(HERE, "agent-signup.html")', repr(os.path.join(ROOT, "agent-signup.html"))))
    before = {}

    def setup(ns):
        home = os.environ["USERPROFILE"]
        assert home.startswith(base), "not the throwaway profile"
        claude = os.path.join(home, ".claude")
        local = os.path.join(claude, "claude-plus.local.json")
        with open(local, encoding="utf-8") as f:
            d = json.load(f)
        d.pop("signup_screen", None)  # an updater's settings: v1.14.0 never wrote the key
        with open(local, "w", encoding="utf-8") as f:
            json.dump(d, f)
        state = os.path.join(claude, "state", "agent-panel")
        for name, text in MINE.items():
            with open(os.path.join(state, name), "w", encoding="utf-8") as f:
                f.write(text)
        work = os.path.join(state, "updates")
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "progress.json"), "w", encoding="utf-8") as f:
            json.dump({"phase": "starting", "version": version, "from": "1.14.0"}, f)
        for rel in list(MINE) + ["../../claude-plus.local.json", "../../sessions"]:
            p = os.path.normpath(os.path.join(state, rel))
            before[rel] = sorted(os.listdir(p)) if os.path.isdir(p) else open(p, "rb").read()
        ns["SIGNUP_PY"] = offline_py
        result["home"] = home

    def act(panel, ns):
        t0 = time.time()
        while not getattr(panel, "page_ready", False) and time.time() - t0 < 30:
            time.sleep(0.2)
        time.sleep(2)
        js = lambda s: panel.window.evaluate_js(s)
        state = os.path.join(result["home"], ".claude", "state", "agent-panel")
        started = os.path.join(state, "updates", "started.json")
        checks["started.json written (no rollback)"] = os.path.exists(started) and \
            json.load(open(started)).get("version") == version
        checks["Updated to v<x> set"] = bool(panel.upd_done) and panel.upd_done[0] == version
        checks["form due and in the page"] = bool(panel.signup_due and panel.signup_form and panel.gated)
        checks["body has the signup class"] = js("document.body.classList.contains('signup')") is True
        checks["panel shown"] = bool(u.IsWindowVisible(panel.hwnd))
        checks["no Reply window"] = not (panel.reply and getattr(panel, "reply_hwnd", None)
                                         and u.IsWindowVisible(panel.reply_hwnd))
        mail = "claudeplus-trial@example.invalid"
        js("(() => { const e = document.getElementById('su-email'); e.value = %s;"
           " e.dispatchEvent(new Event('input', {bubbles: true}));"
           " const t = document.getElementById('su-terms'); if (!t.checked) t.click(); })()" % json.dumps(mail))
        time.sleep(0.5)
        answers = []
        for _ in range(2):
            js("document.getElementById('su-go').click()")
            t1 = time.time()
            text = ""
            while time.time() - t1 < 20:
                time.sleep(0.5)
                text = js("document.getElementById('su-err').textContent") or ""
                busy = js("document.getElementById('su-go').getAttribute('aria-busy')")
                if text and busy != "true":
                    break
            answers.append(text)
            js("document.getElementById('su-err').textContent = ''")
            time.sleep(0.3)
        offline = json.load(open(os.path.join(ROOT, "agent-panel-signup-texts.json"), encoding="utf-8"))
        said = {offline["en"]["errors"]["offline"], offline["tr"]["errors"]["offline"]}
        result["continue_answers"] = answers
        checks["Continue says the server cannot be reached"] = answers[0] in said
        checks["Continue can be pressed again"] = answers[1] in said
        checks["typed address kept"] = js("document.getElementById('su-email').value") == mail
        checks["no account kept"] = not os.path.exists(os.path.join(state, "account.json"))
        panel.toggle()
        time.sleep(1)
        hidden = not u.IsWindowVisible(panel.hwnd)
        panel.toggle()
        time.sleep(1)
        checks["toggle hides and brings back"] = hidden and bool(u.IsWindowVisible(panel.hwnd))
        checks["form still there after"] = js("document.body.classList.contains('signup')") is True and panel.gated
        lost = []
        for rel, was in before.items():
            p = os.path.normpath(os.path.join(state, rel))
            now = sorted(os.listdir(p)) if os.path.isdir(p) else open(p, "rb").read()
            if rel.endswith("local.json"):
                continue  # the panel may add its own keys; what was there must stay
            if now != was:
                lost.append(rel)
        d_now = json.load(open(os.path.join(result["home"], ".claude", "claude-plus.local.json"), encoding="utf-8"))
        d_was = json.loads(before["../../claude-plus.local.json"])
        lost += ["local:" + k for k, v in d_was.items() if d_now.get(k) != v]
        result["changed"] = lost
        checks["nothing of theirs lost"] = not lost
        checks["no signup_screen written"] = "signup_screen" not in d_now

    try:
        a = type("A", (), {"dsf": None, "dock": "right", "pyw": os.path.join(ROOT, "agent-panel.pyw"), "wait": 6})()
        def guarded(panel, ns):
            try:
                act(panel, ns)
            except Exception as e:
                import traceback
                result["act_error"] = traceback.format_exc()[-1500:]
        inst.run(a, out, base, act=guarded, setup=setup)
    except BaseException as e:
        result["error"] = repr(e)
    finally:
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, default=str, ensure_ascii=False)
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--inner", action="store_true")
    args = a.parse_args()
    (inner if args.inner else outer)(args)


if __name__ == "__main__":
    main()
