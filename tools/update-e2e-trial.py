# Trial: a whole in-app update, end to end, on a throwaway copy only. A hidden test instance of the repo's panel
# (tools/instance-shots-trial.py: its own mutex and quit event, a claude-plus-test- profile as its home, its windows
# cloaked) gets a made-up release v1.0.1 in its updates.json, and its real update_now() runs: the "download" copies a
# local zip built from this working tree and its signature, made with a throwaway key that this instance's loaded
# agent-panel-update.py trusts in place of the shipped ones (the only faked steps: nothing asks GitHub, the real keys
# are never used), the real signature check reads it, the real check unpacks it, the
# real save of what is open writes restore.json, and the real updater (agent-panel-update.py copied and run by
# pythonw) copies the installed files aside and runs the release's install.py. That install.py is a stand-in: the real
# one registers the Run key, the desktop icon and pip packages for the whole user account. The stand-in does what
# matters here inside the test home only: it stops the test instance by its own quit event, copies every MANIFEST file
# into the test home, and starts a stand-in "new panel" that says it started as the real one does (say_started()).
#   python tools/update-e2e-trial.py ok     the update goes through: new files, restore.json kept, copies deleted
#   python tools/update-e2e-trial.py fail   the install fails half way: every file put back, the old panel started
#   python tools/update-e2e-trial.py altered  the zip altered after signing: refused before anything is unpacked, the
#                                             line says so, the instance keeps running v1.0.0, no updater started
#   python tools/update-e2e-trial.py unsigned no signature: the same refusal
# The installed "old panel" in the test home is a stand-in too (it only writes a marker), so a rollback never starts a
# real panel. Run without -I: pywebview is a user-site package. The profile is deleted at the end.
import base64, importlib.util, json, os, shutil, sys, tempfile, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)
spec = importlib.util.spec_from_file_location("agent_panel_update", os.path.join(ROOT, "agent-panel-update.py"))
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)
spec = importlib.util.spec_from_file_location("signing", os.path.join(HERE, "signing.py"))
SG = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SG)

OLD_PANEL = """import os, time
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "old-panel-started.txt"), "a").write("%f\\n" % time.time())
"""

STAND_IN = r'''# The stand-in installer of tools/update-e2e-trial.py: the test home only, never the real account.
import ctypes, importlib.util, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
if "claude-plus-test-" not in HOME:
    sys.exit("not a test home: " + HOME)
k = ctypes.windll.kernel32
k.OpenEventW.restype = k.OpenMutexW.restype = ctypes.c_void_p
h = k.OpenEventW(0x0002, False, "Local\\claude-plus-test-instance-panel-quit")
if h:
    k.SetEvent(ctypes.c_void_p(h))
for _ in range(150):
    m = k.OpenMutexW(0x00100000, False, "Local\\claude-plus-test-instance-panel")
    if not m:
        break
    k.CloseHandle(ctypes.c_void_p(m))
    time.sleep(0.1)
spec = importlib.util.spec_from_file_location("u", os.path.join(HERE, "agent-panel-update.py"))
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)
import shutil
for n, (src, dest, kind) in enumerate(u.MANIFEST):
    if os.path.exists(os.path.join(HERE, "fail-half")) and n == 9:
        print("error: stopped half way, as asked")
        sys.exit(1)
    to = os.path.join(HOME, *dest.split("/"))
    os.makedirs(os.path.dirname(to), exist_ok=True)
    if os.path.isdir(os.path.join(HERE, src)):
        if os.path.exists(to):
            u.rmtree(to)  # read-only parts too, as install.py's remove_tree()
        shutil.copytree(os.path.join(HERE, src), to)
    else:
        shutil.copy2(os.path.join(HERE, src), to)
print("copied into", HOME)
new_panel = ("import importlib.util, os, time\n"
             "c = os.path.join(os.path.expanduser('~'), '.claude')\n"
             "s = importlib.util.spec_from_file_location('u', os.path.join(c, 'agent-panel-update.py'))\n"
             "u = importlib.util.module_from_spec(s); s.loader.exec_module(u)\n"
             "time.sleep(1.5)\n"
             "u.say_started(os.path.join(c, 'state', 'agent-panel', 'updates'), u.installed_version(c))\n")
subprocess.Popen([sys.executable, "-c", new_panel], creationflags=0x08000008, close_fds=True)
print("started the new panel")
'''


def release_zip(path, version, fail):
    top = "claude-plus-fa-" + version
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        names = {src for src, _, _ in U.MANIFEST} | set(U.EXPECTED)
        for name in sorted(names):
            p = os.path.join(ROOT, name)
            if name == "VERSION":
                z.writestr(top + "/VERSION", version + "\n")
            elif name == "install.py":
                z.writestr(top + "/install.py", STAND_IN)
            elif os.path.isdir(p):
                for d, _, files in os.walk(p):
                    for f in files:
                        full = os.path.join(d, f)
                        z.write(full, top + "/" + os.path.relpath(full, ROOT).replace("\\", "/"))
            else:
                z.write(p, top + "/" + name)
        if fail:
            z.writestr(top + "/fail-half", "")


def install_old(home):
    """The "installed" v1.0.0 in the test home: every MANIFEST file, the panel a stand-in, settings.json made up."""
    for src, dest, _ in U.MANIFEST:
        to = os.path.join(home, *dest.split("/"))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        if src == "agent-panel.pyw":
            with open(to, "w") as f:
                f.write(OLD_PANEL)
        elif src == "VERSION":
            with open(to, "w") as f:
                f.write("1.0.0\n")
        elif os.path.isdir(os.path.join(ROOT, src)):
            shutil.copytree(os.path.join(ROOT, src), to, dirs_exist_ok=True)
        else:
            shutil.copy2(os.path.join(ROOT, src), to)
    with open(os.path.join(home, ".claude", "settings.json"), "w") as f:
        json.dump({"old": True}, f)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "ok"
    base = tempfile.mkdtemp(prefix="claude-plus-test-e2e-")
    args = type("A", (), {"dsf": None, "dock": "right", "pyw": os.path.join(ROOT, "agent-panel.pyw"), "wait": 6})()
    out = os.path.join(base, "out")
    os.makedirs(out)
    res = {"mode": mode}
    zpath = os.path.join(base, "release.zip")
    release_zip(zpath, "1.0.1", mode == "fail")
    private, public = SG.new_pair()  # throwaway, for this run only
    with open(zpath, "rb") as f:
        signed = f.read()
    with open(zpath + ".sig", "wb") as f:
        f.write(SG.sign(private, "1.0.1", signed, U))
    if mode == "altered":
        with zipfile.ZipFile(zpath, "a") as z:
            z.writestr("claude-plus-fa-1.0.1/planted.txt", "not in the signed release")
    if mode == "unsigned":
        os.remove(zpath + ".sig")
    seen = {}

    def act(panel, ns):
        home = ns["HOME"]
        seen["home"], seen["ns"] = home, ns
        assert "claude-plus-test-" in home, home
        install_old(home)
        panel.version = "1.0.0"  # the version the test home has installed (the repo's VERSION is what runs)
        mod = panel.upd_mod
        mod.PUBLIC_KEYS = (("throwaway trial key", base64.b64encode(public).decode()),)

        def download(version, dest, progress=None, opener=None):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.exists(zpath + ".sig"):
                shutil.copy2(zpath + ".sig", dest + ".sig")
            shutil.copy2(zpath, dest)
            progress and progress(1)
            return "asset"
        mod.download = download
        mod.save_json(ns["UPD_STATE"], {"checked": time.time(), "latest": {"version": "1.0.1", "notes": "- e2e", "url": ""}})
        panel.window.evaluate_js("(() => { const q = document.getElementById('q'); q.value = 'invoice'; q.dispatchEvent(new Event('input')); })()")
        panel.push(force=True)
        time.sleep(0.5)
        panel.update_now()
        if mode in ("altered", "unsigned"):
            until = time.time() + 20
            while time.time() < until and not panel.upd_failed:
                time.sleep(0.2)
            time.sleep(1)
            seen["refused"] = {"failed": panel.upd_failed, "view": panel.update_view(),
                               "line": panel.window.evaluate_js("(document.getElementById('upd')||{}).innerText||''"),
                               "unpacked": os.path.exists(os.path.join(ns["UPD_DIR"], "v1.0.1")),
                               "job": os.path.exists(os.path.join(ns["UPD_DIR"], "job.json")),
                               "updating": panel.updating, "version": panel.version}
            return
        until = time.time() + 60
        while time.time() < until:  # the stand-in installer quits this instance by its quit event
            time.sleep(0.3)
        seen["timeout"] = True

    t0 = time.time()
    try:
        inst.run(args, out, base, act=act)
        res["instance_quit_after"] = round(time.time() - t0, 1)
        home = seen["home"]
        work = os.path.join(home, ".claude", "state", "agent-panel", "updates")
        if "refused" in seen:
            res["refused"] = seen["refused"]
            res["installed_version"] = U.installed_version(os.path.join(home, ".claude"))
            res["work_left"] = sorted(os.listdir(work))
            log = os.path.join(home, ".claude", "state", "agent-panel", "updates.log")
            res["panel_log"] = [l.strip()[20:] for l in open(log, encoding="utf-8")][-3:]
            return
        until = time.time() + 120
        while time.time() < until:
            p = U.load_json(os.path.join(work, "progress.json"))
            if p.get("phase") in ("done", "failed"):
                break
            time.sleep(0.5)
        time.sleep(1.5)
        res["progress"] = {k: p.get(k) for k in ("phase", "version", "from", "step", "error")}
        res["installed_version"] = U.installed_version(os.path.join(home, ".claude"))
        with open(os.path.join(home, ".claude", "agent-panel.pyw"), encoding="utf-8") as f:
            res["panel_is_new"] = "class Panel" in f.read()
        with open(os.path.join(home, ".claude", "settings.json")) as f:
            res["settings"] = json.load(f)
        r = U.load_json(os.path.join(home, ".claude", "state", "agent-panel", "restore.json"))
        res["restore"] = {k: r.get(k) for k in ("for", "from", "to", "visible", "panel")} if r else None
        res["work_left"] = sorted(os.listdir(work))
        res["old_panel_started"] = os.path.exists(os.path.join(home, ".claude", "old-panel-started.txt"))
        res["local_json_untouched"] = json.load(open(os.path.join(home, ".claude", "claude-plus.local.json")))
        with open(os.path.join(work, "install.log"), encoding="utf-8", errors="replace") as f:
            res["install_log"] = f.read().strip().splitlines()[-2:]
        log = os.path.join(home, ".claude", "state", "agent-panel", "updates.log")
        res["panel_log"] = [l.strip()[20:] for l in open(log, encoding="utf-8")][-6:] if os.path.exists(log) else None
    finally:
        print(json.dumps(res, indent=1, default=str))
        for _ in range(20):
            try:
                U.rmtree(base)  # read-only parts too (the mascot folder's copies)
            except OSError:
                pass
            if not os.path.exists(base):
                break
            time.sleep(0.5)
        print("profile deleted:", not os.path.exists(base))


if __name__ == "__main__":
    main()
