# The panel's standard handles stay valid after it reads a session's console (the bug inbox's first real report,
# 2026-12-28: its fix session failed at once with "[WinError 6] The handle is invalid"). The panel runs windowless
# (pythonw, started detached: no standard handles at all). AttachConsole pointed them at the session's console and
# FreeConsole left them pointing at handles closed with it; every later subprocess given one or two of stdin, stdout
# and stderr (git in the bug inbox, `wsl -l --running`) then failed. Fails on the code before: the live case (the
# five readers leave the handles stale, the bug inbox's git fails) and the scan (five places attach, six calls give
# part of the handles, one os.system).
#
#   python -I tools/test-std-handles.py
#
# STD_HANDLES_ROOT=<folder> runs it on another copy of the files. The .pyw is never imported (its one-instance mutex
# would raise the running panel): the console functions are taken out by ast and run in a child started as the panel
# is (pythonw, detached), against a console of its own with no window (ping, never a session's).
import ast, json, os, subprocess, sys, tempfile, textwrap, time, unittest

ROOT = os.environ.get("STD_HANDLES_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PYW = os.path.join(ROOT, "agent-panel.pyw")
# every file the panel's own process runs (loaded with importlib by agent-panel.pyw)
IN_PANEL = ["agent-panel.pyw", "agent-reply.py", "agent-voice-host.py", "quote-reply.py", "drive-pause.py",
            "paste_warning.py", "cp-worker.py"] + sorted(n for n in os.listdir(ROOT)
                                                     if n.startswith("agent-panel-") and n.endswith(".py"))
SPAWN = {"run", "Popen", "call", "check_call", "check_output"}
READERS = ("console_title", "find_window", "console_root", "console_rows", "console_type")
NO_WINDOW = 0x08000000


def spawns(path):
    """(line, name, handles given) for each subprocess call in path, handles a set of "in", "out", "err"."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in SPAWN
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"):
            continue
        kw = {k.arg for k in n.keywords}
        if None in kw:  # **kwargs: read where they are made
            kw = {"stdin", "stdout", "stderr"}
        given = set()
        if kw & {"stdin", "input"}:
            given.add("in")
        if kw & {"stdout", "capture_output"} or n.func.attr == "check_output":
            given.add("out")
        if kw & {"stderr", "capture_output"}:
            given.add("err")
        yield n.lineno, n.func.attr, given


class Scan(unittest.TestCase):
    def test_every_call_gives_none_or_all_three(self):
        """With none given the child gets its own (Python asks Windows for none); with one or two, Python duplicates
        this process's own for the rest, which fails while they are stale, and, while the panel is attached to a
        session's console, hands that console to the child."""
        bad = ["%s:%d %s gives only %s" % (name, line, call, ", ".join(sorted(given)) or "none")
               for name in IN_PANEL for line, call, given in spawns(os.path.join(ROOT, name))
               if given and given != {"in", "out", "err"}]
        self.assertEqual(bad, [])

    def test_no_os_system(self):
        bad = []
        for name in IN_PANEL:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            bad += ["%s:%d os.%s" % (name, n.lineno, n.func.attr) for n in ast.walk(tree)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("system", "popen")
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "os"]
        self.assertEqual(bad, [])

    def test_one_place_attaches(self):
        """AttachConsole only inside attached(), which puts the handles back."""
        where = []
        for name in IN_PANEL:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for fn in ast.walk(tree):
                if isinstance(fn, ast.FunctionDef):
                    for n in ast.walk(fn):
                        if isinstance(n, ast.Attribute) and n.attr == "AttachConsole":
                            where.append("%s %s" % (name, fn.name))
        self.assertEqual(sorted(set(where)), ["agent-panel.pyw attached"])


CHILD = textwrap.dedent(r'''
    import ast, ctypes, importlib.util, json, os, subprocess, sys, tempfile, threading, time
    import contextlib, ctypes.wintypes as wt
    pyw, bugs_py, out = sys.argv[1:4]
    res = {}
    try:
        tree = ast.parse(open(pyw, encoding="utf-8").read())
        keep, names = [], {"console_lock", "STD_HANDLES", "std32", "k32", "INVALID_HANDLE", "RENAME_KEYS"}
        funcs = {"attached", "alive", "born", "class_of", "key_records"} | set(%(readers)r)
        for n in tree.body:
            text = ast.unparse(n.targets[0]) if isinstance(n, ast.Assign) and len(n.targets) == 1 else ""
            if isinstance(n, ast.Assign) and (text in names or text.startswith(("k32.", "std32."))
                                              or text.startswith("kernel32.") and text.endswith(("restype", "argtypes"))):
                keep.append(n)
            elif isinstance(n, ast.FunctionDef) and n.name in funcs:
                keep.append(n)
            elif isinstance(n, ast.ClassDef) and n.name in ("COORD", "SMALL_RECT", "SCREEN_INFO", "KEY_EVENT",
                                                             "INPUT_RECORD"):
                keep.append(n)
        ns = {"ctypes": ctypes, "wt": wt, "contextlib": contextlib, "threading": threading, "time": time, "os": os,
              "user32": ctypes.windll.user32, "kernel32": ctypes.windll.kernel32}
        keep.sort(key=lambda n: (0 if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("k32", "std32") else
                                 1 if isinstance(n, ast.ClassDef) else 2))
        for n in keep:
            try:
                exec(compile(ast.fix_missing_locations(ast.Module(body=[n], type_ignores=[])), pyw, "exec"), ns)
            except NameError:  # a signature naming a structure these functions do not use
                if not ast.unparse(n.targets[0]).startswith("kernel32."):
                    raise
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetStdHandle.restype = wt.HANDLE
        k.GetStdHandle.argtypes = [wt.DWORD]
        std = lambda: [k.GetStdHandle(n) for n in (-10, -11, -12)]

        def spawn():
            try:
                r = subprocess.run(["cmd", "/c", "echo ok"], capture_output=True, text=True, creationflags=0x08000000)
                return r.stdout.strip()
            except OSError as e:
                return str(e)

        host = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], creationflags=0x08000000,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.8)
        res["start"] = std()
        calls = {"console_title": lambda: ns["console_title"](host.pid),
                 "find_window": lambda: ns["find_window"](host.pid),
                 "console_root": lambda: ns["console_root"](host.pid, {}),
                 "console_rows": lambda: ns["console_rows"](host.pid) is not None,
                 "console_type": lambda: ns["console_type"](host.pid, "x")}
        for name, call in calls.items():
            got = call()
            res[name] = {"answer": repr(got)[:80], "handles": std(), "spawn": spawn()}
        res["no console"] = {"answer": repr(ns["console_title"](os.getpid())), "handles": std(), "spawn": spawn()}
        # the fault itself, made on purpose: attached and freed without putting the handles back
        kernel32 = ctypes.windll.kernel32
        kernel32.FreeConsole(); kernel32.AttachConsole(host.pid); kernel32.FreeConsole()
        res["stale"] = {"handles": std(), "spawn": spawn()}
        # the bug inbox's own git calls while the handles are stale
        spec = importlib.util.spec_from_file_location("bugs", bugs_py)
        bugs = importlib.util.module_from_spec(spec); spec.loader.exec_module(bugs)
        repo = tempfile.mkdtemp(prefix="claude-plus-test-stdh-")
        try:
            with open(os.path.join(repo, "a.txt"), "w") as f:
                f.write("a")
            for args in (["init", "-q"], ["add", "a.txt"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                                            "commit", "-q", "-m", "x"]):
                subprocess.run(["git", "-C", repo] + args, stdin=subprocess.DEVNULL, capture_output=True,
                               creationflags=0x08000000, check=True)
            try:
                sha = bugs._git(repo, "rev-parse", "HEAD")
                dest = os.path.join(repo, "copy")
                os.makedirs(dest)
                bugs.work_copy(repo, sha, dest)
                res["bugs git"] = "ok" if os.path.exists(os.path.join(dest, "a.txt")) else "no copy"
            except Exception as e:
                res["bugs git"] = str(e)
        finally:
            import shutil
            shutil.rmtree(repo, ignore_errors=True)
        host.kill()
    except Exception as e:
        import traceback
        res["error"] = traceback.format_exc()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f)
''') % {"readers": READERS}


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="claude-plus-test-stdh-")
        child, out = os.path.join(cls.dir, "child.py"), os.path.join(cls.dir, "out.json")
        with open(child, "w", encoding="utf-8") as f:
            f.write(CHILD)
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        # as install.py and the updater start the panel: pythonw, detached, no standard handles of its own
        subprocess.Popen([pythonw, "-I", child, PYW, os.path.join(ROOT, "agent-panel-bugs.py"), out],
                         creationflags=0x00000008, cwd=cls.dir)
        end = time.time() + 60
        while time.time() < end and not os.path.exists(out):
            time.sleep(0.2)
        time.sleep(0.2)
        with open(out, encoding="utf-8") as f:
            cls.res = json.load(f)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_ran(self):
        self.assertNotIn("error", self.res, self.res.get("error"))

    def test_started_as_the_panel(self):
        self.assertEqual(self.res["start"], [None, None, None])

    def test_the_fault_is_seen_here(self):
        """Without the fix the same steps give the report's error: the child can show the fault."""
        self.assertNotEqual(self.res["stale"]["handles"], [None, None, None])
        self.assertIn("The handle is invalid", self.res["stale"]["spawn"])

    def test_readers_put_the_handles_back(self):
        for name in READERS + ("no console",):
            with self.subTest(name):
                self.assertEqual(self.res[name]["handles"], self.res["start"])
                self.assertEqual(self.res[name]["spawn"], "ok")

    def test_readers_still_read(self):
        self.assertNotEqual(self.res["console_title"]["answer"], "None")
        self.assertEqual(self.res["console_rows"]["answer"], "True")
        self.assertEqual(self.res["console_type"]["answer"], "True")
        self.assertEqual(self.res["no console"]["answer"], "None")

    def test_bug_inbox_git_with_stale_handles(self):
        self.assertEqual(self.res["bugs git"], "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
