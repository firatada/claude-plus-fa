# Measurement of the trust flag at a real launch: agent-panel.pyw's open_session() and trust_folder() (taken out by ast)
# start a real cmd.exe and a real PowerShell in throwaway claude-plus-test- folders under %TEMP%. Their `claude` is a
# fake claude.exe, a native exe as this PC's claude is (compiled here with the .NET Framework's csc.exe), which records
# its working directory and a copy of the config file as it finds it at its start, then exits. USERPROFILE and HOME point
# at a throwaway profile, so the maintainer's ~/.claude.json is never opened: its size and time are read before and
# after to show that. The consoles run without a window (CREATE_NO_WINDOW in place of CREATE_NEW_CONSOLE) and each is
# ended after its record is read.
# Run: python -I tools/trust-launch-trial.py
import ast, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
CREATE_NO_WINDOW = 0x08000000
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
REAL_CONFIG = os.path.join(os.path.expanduser("~"), ".claude.json")  # read only for its size and time

FAKE_CLAUDE = r'''
using System; using System.IO;
class Fake {
    static int Main(string[] a) {
        string rec = Environment.GetEnvironmentVariable("FAKE_RECORD");
        string cfg = Path.Combine(Environment.GetEnvironmentVariable("USERPROFILE"), ".claude.json");
        string snap = rec + "." + Guid.NewGuid().ToString("N") + ".json";
        bool has = File.Exists(cfg);
        if (has) File.Copy(cfg, snap);
        File.AppendAllText(rec, Directory.GetCurrentDirectory() + "\t" + (has ? snap : "-") + "\t" +
                           string.Join(" ", a) + "\n");
        return 0;
    }
}
'''


def panel_functions(names):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    found = {n.name for n in body if isinstance(n, ast.FunctionDef)} | \
            {t.id for n in body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    assert found >= set(names), set(names) - found
    return body


def main():
    real = os.stat(REAL_CONFIG) if os.path.exists(REAL_CONFIG) else None
    tmp = tempfile.mkdtemp(prefix="claude-plus-test-trust-launch-")
    try:
        profile, bin_dir = os.path.join(tmp, "profile"), os.path.join(tmp, "bin")
        plain = os.path.join(tmp, "work", "plain folder")
        unc = "//localhost/c$/" + os.path.relpath(plain, "C:/").replace("\\", "/")  # the same folder via the admin share
        for d in (profile, bin_dir, plain):
            os.makedirs(d)
        cfg = os.path.join(profile, ".claude.json")
        made_up = {"numStartups": 3, "projects": {
            "C:/Users/example/apps/alpha": {"hasTrustDialogAccepted": True, "allowedTools": []},
            "C:/Users/example/apps/beta": {"hasTrustDialogAccepted": False, "lastCost": 0.25}}}
        text = json.dumps(made_up, indent=2, ensure_ascii=False)
        with open(cfg, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        src = os.path.join(tmp, "fake_claude.cs")
        with open(src, "w", encoding="utf-8") as f:
            f.write(FAKE_CLAUDE)
        built = subprocess.run([CSC, "/nologo", "/out:" + os.path.join(bin_dir, "claude.exe"), src],
                               capture_output=True, text=True)
        assert built.returncode == 0, built.stdout + built.stderr
        record = os.path.join(tmp, "record.txt")

        os.environ["USERPROFILE"] = os.environ["HOME"] = profile
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        os.environ["FAKE_RECORD"] = record

        spec = importlib.util.spec_from_file_location("trust_under_measure", os.path.join(ROOT, "agent-panel-trust.py"))
        trust = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(trust)

        ns = {"os": os, "json": json, "time": time, "subprocess": subprocess, "importlib": importlib, "re": re,
              "registry_env_names": lambda: set(), "KEEP_OPEN": None,
              "TRUST_PY": os.path.join(ROOT, "agent-panel-trust.py"), "PANEL_LOG": os.path.join(tmp, "panel.log")}
        logged = []
        ns["append_log"] = lambda path, *a: logged.append(a)
        body = panel_functions({"clean_env", "clean", "trust_folder", "open_session", "RESUME", "KEEP_OPEN",
                                "CREATE_NEW_CONSOLE"})
        exec(compile(ast.Module(body=body, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        ns["CREATE_NEW_CONSOLE"] = CREATE_NO_WINDOW  # the only change: no window appears on the desktop

        def launch(cwd, label):
            """open_session() as the panel calls it. Returns the folder the fake claude started in, and the flag the
            config held for that folder when it started (the key compared the way Claude Code writes it)."""
            n = launch.n
            proc = ns["open_session"]({"id": "5f0c3a2e-1111-4a2b-8c3d-000000000001", "title": label,
                                       "distro": None, "cwd": cwd})
            deadline = time.time() + 30
            while time.time() < deadline and not (os.path.exists(record) and
                                                  open(record, encoding="utf-8").read().count("\n") >= n):
                time.sleep(0.2)
            launch.n += 1
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            seen, snap, _args = open(record, encoding="utf-8").read().splitlines()[n - 1].split("\t")
            flags = {}
            if snap != "-":
                projects = json.load(open(snap, encoding="utf-8")).get("projects", {})
                want = trust.key_of(seen).lower()
                flags = {k: v.get("hasTrustDialogAccepted") for k, v in projects.items()
                         if (trust.key_of(k) or "").lower() == want}
            return seen, flags
        launch.n = 1

        print("config before: %d projects" % len(made_up["projects"]))
        seen, flags = launch(plain, "measure plain")
        print("1 cmd, plain folder      : started in", seen, "| entries for it at start:", flags)
        once = open(cfg, "rb").read()
        seen, flags = launch(plain, "measure again")
        print("2 same folder again      : entries at start:", flags, "| file unchanged by it:",
              open(cfg, "rb").read() == once)
        seen, flags = launch(unc, "measure unc")
        print("3 PowerShell, UNC folder : started in", seen, "| entries for it at start:", flags)
        final = json.load(open(cfg, encoding="utf-8"))
        print("keys now:", list(final["projects"]))
        print("backup equals the original:", open(cfg + ".before-claude-plus-trust", encoding="utf-8").read() == text)
        print("panel log:", logged)
        now = os.stat(REAL_CONFIG) if os.path.exists(REAL_CONFIG) else None
        same = (real is None and now is None) or (real and now and real.st_mtime == now.st_mtime and
                                                   real.st_size == now.st_size)
        print("maintainer's ~/.claude.json untouched:", same)
    finally:
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
