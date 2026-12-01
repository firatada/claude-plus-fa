# Unit tests for Field Agents' "+" (a new session), its Python half in agent-panel.pyw:
#   - the menu's folders (recent_folders()): newest activity first, each folder once (Windows ignores case), only
#     folders still there, headless runs left out, at most NEW_MAX, a WSL distro's folder in its \\wsl.localhost form;
#   - the start (start_new()): claude --dangerously-skip-permissions, never --resume, in a new console in the folder,
#     through the same open_session() as a resumed session: cmd /k, PowerShell for a UNC folder, wsl.exe --cd --exec
#     for a folder inside a distro (claude followed by KEEP_OPEN, so a failing claude leaves its console open); a
#     \\wsl.localhost folder the way that folder's latest session ran (new_way(): inside the distro, or Windows'
#     Claude Code in the UNC folder), with no session there inside the distro only when claude is found in it; a
#     folder gone at launch is said so and nothing starts;
#   - a console that ends at once (ended_quickly(), the panel's watch_launch()): said so with its exit code, under the
#     card for a resume (which may then be tried again at once), above the bottom link for a new session;
#   - Choose folder… (the panel's pick_folder()): the picker opens in the latest session's folder, Cancel does nothing,
#     a picked folder starts a session, a picker that fails is said so.
# Run: python -I tools/test-new-session.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are taken out by
# ast. subprocess.Popen is a fake that records, so no console is ever opened; folders are made on a temp folder with
# the claude-plus-test- prefix and removed after.
import ast, json, os, re, shutil, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
NAMES = ("RESUME", "NEW", "NEW_MAX", "WSL_UNC", "KEEP_OPEN", "PROBE_WAIT", "QUICK_EXIT", "LAUNCH_WAIT",
         "CREATE_NEW_CONSOLE", "CREATE_NO_WINDOW", "clean", "folder_exists", "open_session", "where_of", "folder_name",
         "wsl_folder", "claude_in", "new_way", "ended_quickly", "quick_exit_note", "recent_folders", "start_new", "ok",
         "err", "opening")


class Popen:
    """subprocess.Popen as open_session() uses it: every start recorded, nothing run."""
    starts = []

    def __init__(self, args, **kw):
        Popen.starts.append((args, kw))


class TimeoutExpired(Exception):
    pass


class Run:
    """subprocess.run as claude_in() uses it: the call recorded, the answer set by the test."""
    calls, answer = [], None

    def __call__(self, args, **kw):
        Run.calls.append((args, kw))
        if isinstance(Run.answer, BaseException):
            raise Run.answer
        return Run.answer


class Proc:
    """A started console: wait() returns its exit code at once (it ended), or times out (it runs on)."""
    def __init__(self, code=None):
        self.code, self.waited = code, []

    def wait(self, timeout=None):
        self.waited.append(timeout)
        if self.code is None:
            raise TimeoutExpired()
        return self.code


class Webview:
    class FileDialog:
        FOLDER = 20


def panel():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]

    def method(name, nargs, holds=""):  # the panel's, not Api's (or another window's) of the same name
        got = [f for c in tree.body if isinstance(c, ast.ClassDef) for f in c.body
               if isinstance(f, ast.FunctionDef) and f.name == name and len(f.args.args) == nargs
               and holds in ast.unparse(f)]
        assert len(got) == 1, "%s() not found once" % name
        return got
    sub = type("S", (), {"Popen": Popen, "run": Run(), "TimeoutExpired": TimeoutExpired, "DEVNULL": -3,
                         "SubprocessError": Exception})
    ns = {"os": os, "re": re, "json": json, "time": time, "threading": threading, "subprocess": sub,
          "clean_env": lambda: {}, "webview": Webview, "running": lambda: {}, "resume_cmd": lambda s: None,
          "short": lambda t, end="": t + end}
    mod = ast.Module(body=keep + method("pick_folder", 2) + method("watch_launch", 4) + method("open", 2, "self.launched"),
                     type_ignores=[])
    exec(compile(mod, "agent-panel.pyw", "exec"), ns)
    return ns


P = panel()


def sess(cwd, at, distro=None, headless=False):
    return {"cwd": cwd, "at": at, "distro": distro, "headless": headless, "folder": os.path.basename(cwd)}


LOAN = "\\\\wsl.localhost\\Ubuntu\\home\\firat\\my-project"


class WslIsDir:
    """os.path.isdir that says yes to every \\\\wsl folder (none of them is reachable from a test)."""
    def __enter__(self):
        self.real = P["os"].path.isdir
        P["os"].path.isdir = lambda p: True if p.replace("/", "\\").startswith("\\\\wsl") else self.real(p)

    def __exit__(self, *a):
        P["os"].path.isdir = self.real


class Base(unittest.TestCase):
    def setUp(self):
        Popen.starts.clear()
        Run.calls.clear()
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-new-")
        self.dirs = {}
        for n in ("alpha", "beta", "gamma", "gone", "with space"):
            self.dirs[n] = os.path.join(self.tmp, n)
            os.mkdir(self.dirs[n])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Folders(Base):
    def test_newest_first_once_and_present(self):
        d = self.dirs
        shutil.rmtree(d["gone"])
        ss = [sess(d["alpha"], 10), sess(d["beta"], 30), sess(d["alpha"].upper(), 40), sess(d["gone"], 50),
              sess(d["gamma"], 20), sess(d["beta"] + "\\", 5), sess(d["with space"], 1, headless=True)]
        got = P["recent_folders"](ss)
        self.assertEqual([f["path"].lower() for f in got], [d["alpha"].lower(), d["beta"].lower(), d["gamma"].lower()])
        self.assertEqual([f["name"].lower() for f in got], ["alpha", "beta", "gamma"])

    def test_at_most_ten(self):
        ss = []
        for i in range(15):
            p = os.path.join(self.tmp, "f%02d" % i)
            os.mkdir(p)
            ss.append(sess(p, i))
        got = P["recent_folders"](ss)
        self.assertEqual(len(got), 10)
        self.assertEqual(got[0]["name"], "f14")
        self.assertEqual(got[-1]["name"], "f05")

    def test_wsl_and_root(self):
        ss = [sess("/home/u/proj", 3, distro="Ubuntu"), sess("C:\\", 2), {"cwd": None, "at": 9, "distro": None,
              "folder": "x"}]
        got = P["recent_folders"](ss, exists=lambda s: True)
        self.assertEqual(got, [{"path": "\\\\wsl.localhost\\Ubuntu\\home\\u\\proj", "name": "proj"},
                               {"path": "C:\\", "name": "C:\\"}])

    def test_wsl_folder(self):
        w = P["wsl_folder"]
        self.assertEqual(w("\\\\wsl.localhost\\Ubuntu\\home\\u"), ("Ubuntu", "/home/u"))
        self.assertEqual(w("\\\\wsl$\\Debian"), ("Debian", "/"))
        self.assertEqual(w("//wsl.localhost/Ubuntu-22.04/srv/x"), ("Ubuntu-22.04", "/srv/x"))
        self.assertEqual(w("\\\\server\\share\\x"), (None, "\\\\server\\share\\x"))
        self.assertEqual(w("C:\\work"), (None, "C:\\work"))


class Start(Base):
    def test_plain_folder_cmd(self):
        r = P["start_new"](self.dirs["with space"])
        self.assertFalse(r["err"])
        self.assertIn("with space", r["t"])
        self.assertEqual(len(Popen.starts), 1)
        args, kw = Popen.starts[0]
        self.assertEqual(args[:2], ["cmd.exe", "/k"])
        self.assertTrue(args[2].endswith("& claude --dangerously-skip-permissions"), args[2])
        self.assertIn("title claude: with space", args[2])
        self.assertNotIn("--resume", args[2])
        self.assertEqual(kw["cwd"], self.dirs["with space"])
        self.assertEqual(kw["creationflags"], P["CREATE_NEW_CONSOLE"])

    def test_gone_at_launch(self):
        p = self.dirs["gone"]
        shutil.rmtree(p)
        r = P["start_new"](p)
        self.assertTrue(r["err"])
        self.assertIn(p, r["t"])
        self.assertEqual(Popen.starts, [])

    def test_empty(self):
        self.assertIsNone(P["start_new"]("  "))
        self.assertEqual(Popen.starts, [])

    def test_launch_fails(self):
        def bad(s, cmd):
            raise FileNotFoundError(2, "The system cannot find the file specified")
        r = P["start_new"](self.dirs["alpha"], launch=bad)
        self.assertTrue(r["err"])
        self.assertIn("could not start", r["t"])

    def test_same_launcher_unc_and_wsl(self):
        # the kinds start_new() hands on, through open_session() as a resumed session uses it
        P["open_session"]({"id": None, "cwd": "\\\\host\\share\\proj", "distro": None, "title": "proj"}, P["NEW"])
        P["open_session"]({"id": None, "cwd": "/home/u/proj", "distro": "Ubuntu", "title": "proj"}, P["NEW"])
        (a1, k1), (a2, k2) = Popen.starts
        self.assertEqual(a1[0], "powershell.exe")
        self.assertTrue(a1[-1].endswith("; claude --dangerously-skip-permissions"))
        self.assertEqual(k1["cwd"], "\\\\host\\share\\proj")
        self.assertIn("-NoExit", a1)
        # --exec, not --: wsl.exe runs what follows -- through a shell of its own, which would expand $? and $ec
        self.assertEqual(a2, ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/u/proj", "--exec", "bash", "-lic",
                              "claude --dangerously-skip-permissions; " + P["KEEP_OPEN"]])
        self.assertEqual(k2["creationflags"], P["CREATE_NEW_CONSOLE"])

    def test_keep_open_words(self):
        k = P["KEEP_OPEN"]
        self.assertTrue(k.startswith("ec=$?;"))
        self.assertIn("[ $ec -ne 0 ]", k)
        self.assertIn("Press Enter to close.", k)
        self.assertIn("read;", k)

    def test_unc_share_powershell(self):
        # a plain UNC share (not WSL): PowerShell -NoExit standing in the share; WSL is never asked
        real = P["os"].path.isdir
        P["os"].path.isdir = lambda p: True
        try:
            r = P["start_new"]("\\\\host\\share\\proj", probe=lambda d: self.fail("probed"))
        finally:
            P["os"].path.isdir = real
        self.assertFalse(r["err"])
        args, kw = Popen.starts[0]
        self.assertEqual(args[:4], ["powershell.exe", "-NoLogo", "-NoExit", "-Command"])
        self.assertTrue(args[4].endswith("; claude --dangerously-skip-permissions"))
        self.assertEqual(kw["cwd"], "\\\\host\\share\\proj")

    def test_watch_told_of_the_console(self):
        told = []
        proc = Proc()
        r = P["start_new"](self.dirs["alpha"], launch=lambda s, c: proc, watch=lambda p, n: told.append((p, n)))
        self.assertFalse(r["err"])
        self.assertEqual(told, [(proc, "alpha")])


class WslWay(Base):
    """A folder inside a WSL distro starts the way that folder's own sessions run (new_way())."""

    def start(self, path, sessions, found):
        asked = []

        def probe(d):
            asked.append(d)
            return found
        with WslIsDir():
            r = P["start_new"](path, sessions=sessions, probe=probe)
        self.assertFalse(r["err"], r)
        self.assertEqual(len(Popen.starts), 1)
        return Popen.starts[0], asked

    def test_windows_claude_in_unc_folder(self):
        # the maintainer's my-project: its sessions were started by Windows' Claude Code in the UNC folder
        ss = [sess(LOAN, 50), sess(self.dirs["alpha"], 99)]
        (args, kw), asked = self.start(LOAN, ss, found=True)
        self.assertEqual(asked, [])  # the folder's own sessions decide; WSL is not asked
        self.assertEqual(args[:4], ["powershell.exe", "-NoLogo", "-NoExit", "-Command"])
        self.assertTrue(args[4].endswith("; claude --dangerously-skip-permissions"))
        self.assertIn("claude: my-project", args[4])
        self.assertEqual(kw["cwd"], LOAN)

    def test_wsl_dollar_form_matches(self):
        (args, kw), asked = self.start("\\\\wsl$\\ubuntu\\home\\firat\\my-project\\", [sess(LOAN, 50)], found=True)
        self.assertEqual(args[0], "powershell.exe")
        self.assertEqual(asked, [])

    def test_started_inside_the_distro(self):
        ss = [sess("/home/firat/my-project", 60, distro="Ubuntu"), sess(LOAN, 10)]
        (args, kw), asked = self.start(LOAN, ss, found=False)
        self.assertEqual(asked, [])
        self.assertEqual(args[:6], ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/firat/my-project", "--exec"])
        self.assertEqual(args[-1], "claude --dangerously-skip-permissions; " + P["KEEP_OPEN"])

    def test_latest_session_wins(self):
        ss = [sess("/home/firat/my-project", 10, distro="Ubuntu"), sess(LOAN, 60)]
        (args, kw), _ = self.start(LOAN, ss, found=True)
        self.assertEqual(args[0], "powershell.exe")

    def test_no_session_claude_inside(self):
        (args, kw), asked = self.start("\\\\wsl.localhost\\Ubuntu\\home\\u\\fresh", [sess(LOAN, 5)], found=True)
        self.assertEqual(asked, ["Ubuntu"])
        self.assertEqual(args[:5], ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/u/fresh"])

    def test_no_session_no_claude_inside(self):
        path = "\\\\wsl.localhost\\Ubuntu\\home\\u\\fresh"
        (args, kw), asked = self.start(path, [], found=False)
        self.assertEqual(asked, ["Ubuntu"])
        self.assertEqual(args[0], "powershell.exe")
        self.assertIn("-NoExit", args)
        self.assertEqual(kw["cwd"], path)

    def test_claude_in_probe(self):
        Run.answer = type("R", (), {"returncode": 0, "stdout": b"/home/u/.local/bin/claude\n"})()
        self.assertTrue(P["claude_in"]("Ubuntu"))
        args, kw = Run.calls[-1]
        self.assertEqual(args, ["wsl.exe", "-d", "Ubuntu", "--exec", "bash", "-lic", "command -v claude"])
        self.assertEqual(kw["creationflags"], P["CREATE_NO_WINDOW"])  # hidden: no console flashes
        self.assertEqual(kw["timeout"], P["PROBE_WAIT"])
        Run.answer = type("R", (), {"returncode": 1, "stdout": b""})()
        self.assertFalse(P["claude_in"]("Ubuntu"))
        Run.answer = TimeoutExpired()
        self.assertFalse(P["claude_in"]("Ubuntu"))
        Run.answer = FileNotFoundError(2, "no wsl.exe")
        self.assertFalse(P["claude_in"]("Ubuntu"))


class QuickExit(Base):
    """A console that ends right after starting is said so, never left to vanish."""

    def panel(self):
        said = []
        win = type("W", (), {"evaluate_js": lambda self, js: said.append(js)})()
        me = type("Panel", (), {"window": win, "returns": {}, "used": 0})()
        me.launched, me.opening = {}, threading.Lock()
        me.watch_launch = lambda proc, name, sid=None: P["watch_launch"](me, proc, name, sid)
        return me, said

    def wait_for(self, said):
        for _ in range(100):
            if said:
                return
            time.sleep(0.02)

    def test_ended_quickly(self):
        p = Proc(127)
        self.assertEqual(P["ended_quickly"](p), 127)
        self.assertEqual(p.waited, [P["QUICK_EXIT"]])
        self.assertIsNone(P["ended_quickly"](Proc(None)))
        self.assertEqual(P["QUICK_EXIT"], 3)

    def test_note(self):
        r = P["quick_exit_note"]("my-project", 1)
        self.assertTrue(r["err"])
        self.assertEqual(r["t"], "Claude Code closed right after starting in my-project (exit code 1).")
        # wsl.exe's own failure (no such distro) ends with 4294967295, which Windows means as -1
        self.assertIn("(exit code -1).", P["quick_exit_note"]("x", 4294967295)["t"])

    def test_new_session_said_above_the_bottom_link(self):
        me, said = self.panel()
        me.watch_launch(Proc(1), "proj")
        self.wait_for(said)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("app.say("))
        self.assertIn("closed right after starting in proj", said[0])
        self.assertTrue(said[0].endswith(", null)"))

    def test_running_console_says_nothing(self):
        me, said = self.panel()
        me.watch_launch(Proc(None), "proj", "sid1")
        time.sleep(0.2)
        self.assertEqual(said, [])

    def test_resume_inside_distro_watched_under_its_card(self):
        me, said = self.panel()
        s = {"id": "sid1", "cwd": "/home/u/proj", "distro": "Ubuntu", "title": "My work", "folder": "proj",
             "status": None}
        me.find = lambda sid: s
        dead = Proc(1)
        real = P["open_session"]

        def launch(x, cmd=None):
            real(x, cmd)
            return dead
        P["open_session"] = launch
        try:
            r = P["open"](me, "sid1")
        finally:
            P["open_session"] = real
        self.assertEqual(r["opening"], "Opening…")
        args, kw = Popen.starts[0]
        self.assertEqual(args[:6], ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/u/proj", "--exec"])
        self.assertEqual(args[-1], "claude --resume sid1 --dangerously-skip-permissions; " + P["KEEP_OPEN"])
        self.wait_for(said)
        self.assertIn("closed right after starting in proj", said[0])
        self.assertTrue(said[0].endswith(', "sid1")'))
        self.assertNotIn("sid1", me.launched)  # LAUNCH_WAIT no longer holds a retry

    def test_resume_unc_session_powershell(self):
        # a session Windows' Claude Code ran in a \\wsl.localhost folder resumes the Windows way, as before
        me, said = self.panel()
        s = {"id": "sid2", "cwd": LOAN, "distro": None, "title": "Loan", "folder": "my-project", "status": None}
        me.find = lambda sid: s
        with WslIsDir():
            P["open"](me, "sid2")
        args, kw = Popen.starts[0]
        self.assertEqual(args[:3], ["powershell.exe", "-NoLogo", "-NoExit"])
        self.assertTrue(args[-1].endswith("; claude --resume sid2 --dangerously-skip-permissions"))
        self.assertEqual(kw["cwd"], LOAN)


class Pick(Base):
    def me(self):
        d = self.dirs
        return type("Panel", (), {"sessions": [sess(d["alpha"], 1), sess(d["beta"], 9)]})()

    def test_starts_in_latest_and_launches(self):
        asked = []

        def dialog(kind, directory):
            asked.append((kind, directory))
            return (self.dirs["gamma"],)
        r = P["pick_folder"](self.me(), dialog)
        self.assertEqual(asked, [(20, self.dirs["beta"])])
        self.assertFalse(r["err"])
        self.assertEqual(Popen.starts[0][1]["cwd"], self.dirs["gamma"])

    def test_cancel(self):
        self.assertIsNone(P["pick_folder"](self.me(), lambda kind, directory: None))
        self.assertEqual(Popen.starts, [])

    def test_no_sessions_starts_home(self):
        asked = []
        P["pick_folder"](type("Panel", (), {"sessions": []})(), lambda kind, directory: asked.append(directory))
        self.assertEqual(asked, [os.path.expanduser("~")])

    def test_picker_fails(self):
        def dialog(kind, directory):
            raise RuntimeError("no")
        r = P["pick_folder"](self.me(), dialog)
        self.assertTrue(r["err"])
        self.assertEqual(Popen.starts, [])

    def test_picked_then_gone(self):
        p = self.dirs["gone"]
        r = P["pick_folder"](self.me(), lambda kind, directory: (shutil.rmtree(p), (p,))[1])
        self.assertTrue(r["err"])
        self.assertEqual(Popen.starts, [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
