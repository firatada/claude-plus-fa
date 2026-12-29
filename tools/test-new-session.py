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
#   - Choose Folder… (the panel's pick_folder()): the picker opens in the latest session's folder, Cancel does nothing,
#     a picked folder starts a session, a picker that fails is said so;
#   - New Folder…: the name's checks (name_problem(): empty, characters and names Windows does not allow, a trailing
#     dot or space, a folder or file already there), where it goes unless changed (default_parent(): the folder holding
#     most recent folders, else home), Change… (the panel's pick_parent()), the folder made and a session started in
#     it the same way (make_folder(): cmd, PowerShell for a UNC folder, inside the distro for a WSL folder), nothing
#     made on a refused name, nothing deleted when the start fails, and the folder first in the menu next time
#     (remember_made(), made_folders(), recent_folders());
#   - a new session's card at once (start_new()'s --session-id and fresh(), the panel's add_fresh(), merge_fresh(),
#     fresh_view(), unpin(), drop_fresh(), fresh_ready()): shown before Claude Code writes anything, the same card once
#     it runs and once its transcript is listed, pinned on top until another session starts a turn or another card is
#     clicked, marked as starting until Claude Code shows it, gone when its console ends with nothing written, a
#     failed start said and taken out, Rename waiting for its prompt;
#   - a typed name keeps the card of a session closed with nothing written (held(), open_again()): closed, in its
#     place by age, back after a panel restart, renamed in place, started again with that name on the one card, gone
#     with its folder; a picked folder's still leaves.
# Run: python -I tools/test-new-session.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are taken out by
# ast. subprocess.Popen is a fake that records, so no console is ever opened; folders are made on a temp folder with
# the claude-plus-test- prefix and removed after.
import ast, atexit, copy, json, os, re, shlex, shutil, tempfile, threading, time, unittest, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
PYW = os.environ.get("NEW_SESSION_PYW") or os.path.join(ROOT, "agent-panel.pyw")  # another copy: the code before a change
# the command a new session starts with: its id chosen by the panel
NEW_RX = r"claude --dangerously-skip-permissions --session-id [0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}"
NAMES = ("RESUME", "NEW", "NEW_MAX", "WSL_UNC", "KEEP_OPEN", "PROBE_WAIT", "QUICK_EXIT", "LAUNCH_WAIT",
         "CREATE_NEW_CONSOLE", "CREATE_NO_WINDOW", "clean", "folder_exists", "_folders", "FOLDER_CHECK", "open_session", "where_of", "folder_name",
         "wsl_folder", "claude_in", "new_way", "ended_quickly", "quick_exit_note", "recent_folders", "start_new", "ok",
         "err", "opening", "NEW_FILE", "BAD_CHARS", "RESERVED", "name_problem", "default_parent", "made_folders",
         "remember_made", "make_folder", "slug", "FRESH_RENAME_WAIT", "FRESH_FAILED_KEEP", "FRESH_FILE",
         "save_fresh", "load_fresh", "NAME_VAR", "NEW_TAB_TITLE", "TAB_FAST", "console_title", "name_tab",
         # a picked folder's card named "<folder> V2" when another session shows the folder's name (Numbered below)
         "new_lock", "name_key", "numbered_title", "titles_in_use", "V_SUFFIX", "GIVEN_FILE", "GIVEN_MAX",
         "load_given", "save_given")
STATE = tempfile.mkdtemp(prefix="claude-plus-test-newstate-")  # the panel's state folder: new-folders.json
atexit.register(shutil.rmtree, STATE, True)


class Popen:
    """subprocess.Popen as open_session() uses it: every start recorded, nothing run. delay: how long a start takes;
    pid: the console's process id (None: add_fresh() starts no name_tab())."""
    starts, delay, pid = [], 0, None

    def __init__(self, args, **kw):
        if Popen.delay:
            time.sleep(Popen.delay)
        Popen.starts.append((args, kw))

    def poll(self):
        return None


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

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.waited.append(timeout)
        if self.code is None:
            raise TimeoutExpired()
        return self.code


class Webview:
    class FileDialog:
        FOLDER = 20


def panel():
    with open(PYW, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]

    def method(name, nargs, holds=""):  # the panel's, not Api's (or another window's) of the same name
        got = [f for c in tree.body if isinstance(c, ast.ClassDef) for f in c.body
               if isinstance(f, ast.FunctionDef) and f.name == name and len(f.args.args) == nargs
               and holds in ast.unparse(f)]
        assert len(got) == 1, "%s() not found once" % name
        return got
    def api(name, nargs):  # Api's method, renamed api_<name> so it never replaces a module function of that name
        got = [copy.deepcopy(f) for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Api" for f in c.body
               if isinstance(f, ast.FunctionDef) and f.name == name and len(f.args.args) == nargs]
        assert len(got) == 1, "Api.%s() not found once" % name
        got[0].name = "api_" + name
        return got
    sub = type("S", (), {"Popen": Popen, "run": Run(), "TimeoutExpired": TimeoutExpired, "DEVNULL": -3,
                         "SubprocessError": Exception})
    ns = {"os": os, "re": re, "shlex": shlex, "json": json, "time": time, "threading": threading, "subprocess": sub, "uuid": uuid,
          "clean_env": lambda: {}, "webview": Webview, "running": lambda: {}, "resume_cmd": lambda s: None,
          "trust_folder": lambda folder: None,  # the trust flag is agent-panel-trust.py's (test-trust.py), never the real ~/.claude.json here
          "away_of": lambda s: None, "save_hidden": lambda hidden: None,
          "short": lambda t, end="": t + end, "STATE_DIR": STATE, "CLAUDE": STATE,
          # Rename's own helpers (test-rename.py has them); the console is faked per test, nothing is typed anywhere
          "clean_name": lambda n: " ".join(str(n or "").split()), "PLACEHOLDER": re.compile(r'^Try "[^"]*"$'),
          "RENAME_WAIT": 0.3, "append_once": lambda path, text: False, "title_lines": lambda sid, name: ""}
    mod = ast.Module(body=keep + method("pick_folder", 2) + method("pick_parent", 3, "kind") + method("watch_launch", 4)
                     + method("open", 2, "self.launched") + method("add_fresh", 8) + method("merge_fresh", 2)
                     + method("fresh_view", 2) + method("unpin", 2) + method("drop_fresh", 2)
                     + method("fresh_ready", 3) + method("unwritten", 2) + method("click", 2, "focus_session")
                     + method("rename", 3, "fresh_ready") + method("held", 2) + method("open_again", 4)
                     + api("new_session", 2) + api("make_folder", 3),
                     type_ignores=[])
    exec(compile(mod, "agent-panel.pyw", "exec"), ns)
    ns["panel_open"] = ns.pop("open")  # the panel's method, out of the way of the builtin open() the functions use
    return ns


P = panel()


SID = "0a0b0c0d-1111-4222-8333-444455556666"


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
        self.assertRegex(args[2], "& " + NEW_RX + "$")
        self.assertIn("title claude: with space", args[2])
        self.assertNotIn("--resume", args[2])
        self.assertEqual(kw["cwd"], self.dirs["with space"])
        self.assertEqual(kw["creationflags"], P["CREATE_NEW_CONSOLE"])

    def test_picked_folder_unnamed(self):
        # a picked folder has no typed name: the list form, no --name, no variable
        P["start_new"](self.dirs["alpha"])
        args, kw = Popen.starts[0]
        self.assertIsInstance(args, list)
        self.assertNotIn("--name", args[2])
        self.assertNotIn(P["NAME_VAR"], kw["env"])

    def test_resume_never_named(self):
        # a listed session carries its session file's "name": a resume must not turn it into --name
        P["open_session"]({"id": SID, "cwd": self.dirs["alpha"], "distro": None, "title": "alpha", "name": "Kept"})
        P["open_session"]({"id": SID, "cwd": "/home/u/p", "distro": "Ubuntu", "title": "p", "name": "Kept"})
        P["open_session"]({"id": SID, "cwd": "\\\\host\\share\\p", "distro": None, "title": "p", "name": "Kept"})
        self.assertEqual(len(Popen.starts), 3)
        for args, kw in Popen.starts:
            self.assertNotIn("--name", " ".join(args))
            self.assertNotIn(P["NAME_VAR"], kw["env"])

    def test_named_inside_the_distro_shell_quoted(self):
        P["open_session"]({"id": None, "cwd": "/home/u/p", "distro": "Ubuntu", "title": "p", "new_name": "it's & ok"},
                          P["NEW"] % SID)
        args, kw = Popen.starts[0]
        line = args[-1][:-len("; " + P["KEEP_OPEN"])]
        self.assertEqual(shlex.split(line)[-2:], ["--name", "it's & ok"])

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
        P["open_session"]({"id": None, "cwd": "\\\\host\\share\\proj", "distro": None, "title": "proj"}, P["NEW"] % SID)
        P["open_session"]({"id": None, "cwd": "/home/u/proj", "distro": "Ubuntu", "title": "proj"}, P["NEW"] % SID)
        (a1, k1), (a2, k2) = Popen.starts
        self.assertEqual(a1[0], "powershell.exe")
        self.assertTrue(a1[-1].endswith("; " + P["NEW"] % SID))
        self.assertEqual(k1["cwd"], "\\\\host\\share\\proj")
        self.assertIn("-NoExit", a1)
        # --exec, not --: wsl.exe runs what follows -- through a shell of its own, which would expand $? and $ec
        self.assertEqual(a2, ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/u/proj", "--exec", "bash", "-lic",
                              P["NEW"] % SID + "; " + P["KEEP_OPEN"]])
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
        self.assertRegex(args[4], "; " + NEW_RX + "$")
        self.assertEqual(kw["cwd"], "\\\\host\\share\\proj")

    def test_watch_told_of_the_console(self):
        told = []
        proc = Proc()
        r = P["start_new"](self.dirs["alpha"], launch=lambda s, c: proc,
                           watch=lambda p, n, sid=None: told.append((p, n, sid)))
        self.assertFalse(r["err"])
        self.assertEqual(told, [(proc, "alpha", None)])  # no card of its own (no fresh): said above the bottom link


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
        self.assertRegex(args[4], "; " + NEW_RX + "$")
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
        self.assertRegex(args[-1], "^" + NEW_RX + "; ")
        self.assertTrue(args[-1].endswith("; " + P["KEEP_OPEN"]))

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
        me.launched, me.opening, me.fresh = {}, threading.Lock(), {}
        me.unpin, me.push = (lambda sid: None), (lambda: None)
        me.watch_launch = lambda proc, name, sid=None: P["watch_launch"](me, proc, name, sid)
        me.watch_shown = lambda proc, sid: None  # the card's "Opening…" until its window shows: test-opening.py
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
            r = P["panel_open"](me, "sid1")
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
            P["panel_open"](me, "sid2")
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


class Names(Base):
    def why(self, name):
        return P["name_problem"](self.tmp, name)

    def test_empty(self):
        self.assertEqual(self.why(""), "Type a name first.")

    def test_characters_windows_does_not_allow(self):
        for c in '\\/:*?"<>|':
            got = self.why("a%sb" % c)
            self.assertEqual(got, "Windows does not allow %s in a folder name." % c, c)
        self.assertEqual(self.why("a:b*c:"), "Windows does not allow : * in a folder name.")
        self.assertEqual(self.why("a\tb"), "Windows does not allow control characters in a folder name.")

    def test_reserved_names(self):
        for n in ("CON", "con", "Nul", "PRN", "aux", "COM1", "com9", "LPT1", "lpt9", "con.txt", "NUL.tar.gz"):
            self.assertEqual(self.why(n), "Windows keeps %s for itself. Choose another name." % n.split(".")[0].upper(), n)
        for n in ("console", "com10", "com0", "lpt", "nul-x", "icon", "aux2"):
            self.assertIsNone(self.why(n), n)

    def test_trailing_dot_or_space(self):
        self.assertEqual(self.why("notes."), "A folder name cannot end with a dot.")
        self.assertEqual(self.why("notes "), "A folder name cannot end with a space.")
        self.assertEqual(self.why("   "), "A folder name cannot end with a space.")

    def test_already_there(self):
        name = os.path.basename(self.tmp)
        self.assertEqual(self.why("alpha"), "%s already has a folder called alpha." % name)
        self.assertEqual(self.why("ALPHA"), "%s already has a folder called ALPHA." % name)  # Windows ignores case
        open(os.path.join(self.tmp, "notes.txt"), "w").close()
        self.assertEqual(self.why("notes.txt"), "%s already has a file called notes.txt." % name)

    def test_good_names(self):
        for n in ("new-project", "çalışma ğüşiöç", ".config", " leading", "a.b", "my project (2)", "x" * 100):
            self.assertIsNone(self.why(n), n)


class Parent(Base):
    def test_folder_holding_most(self):
        d, apps, other = self.dirs, os.path.join(self.tmp, "apps"), os.path.join(self.tmp, "other")
        for p in (apps, other):
            os.mkdir(p)
        fs = [{"path": os.path.join(other, "x")}, {"path": os.path.join(apps, "a")}, {"path": os.path.join(apps, "b")},
              {"path": d["alpha"]}, {"path": os.path.join(other, "y")}, {"path": os.path.join(apps.upper(), "c")}]
        self.assertEqual(P["default_parent"](fs).lower(), apps.lower())

    def test_tie_goes_to_newest(self):
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        for p in (a, b):
            os.mkdir(p)
        fs = [{"path": os.path.join(b, "1")}, {"path": os.path.join(a, "1")}, {"path": os.path.join(a, "2")},
              {"path": os.path.join(b, "2")}]
        self.assertEqual(P["default_parent"](fs), b)

    def test_home_when_nothing_or_gone(self):
        home = os.path.expanduser("~")
        self.assertEqual(P["default_parent"]([]), home)
        self.assertEqual(P["default_parent"]([{"path": "C:\\"}]), home)  # a drive root has nothing above it
        gone = os.path.join(self.tmp, "gone-parent", "x")
        self.assertEqual(P["default_parent"]([{"path": gone}], home="H"), "H")

    def test_unc_and_wsl(self):
        fs = [{"path": "\\\\wsl.localhost\\Ubuntu\\home\\u\\p1"},
              {"path": "\\\\wsl.localhost\\Ubuntu\\home\\u\\p2"}, {"path": "\\\\host\\share\\p3"}]
        self.assertEqual(P["default_parent"](fs, isdir=lambda p: True), "\\\\wsl.localhost\\Ubuntu\\home\\u")

    def test_pick_parent(self):
        me, asked = type("Panel", (), {})(), []

        def dialog(kind, directory):
            asked.append((kind, directory))
            return (self.dirs["beta"],)
        self.assertEqual(P["pick_parent"](me, self.dirs["alpha"], dialog), {"path": self.dirs["beta"], "name": "beta"})
        self.assertEqual(asked, [(20, self.dirs["alpha"])])
        self.assertIsNone(P["pick_parent"](me, self.dirs["alpha"], lambda kind, directory: None))
        asked.clear()
        P["pick_parent"](me, os.path.join(self.tmp, "nowhere"), lambda kind, directory: asked.append(directory))
        self.assertEqual(asked, [os.path.expanduser("~")])

        def bad(kind, directory):
            raise RuntimeError("no")
        self.assertTrue(P["pick_parent"](me, self.dirs["alpha"], bad)["err"])
        self.assertEqual(Popen.starts, [])


class Make(Base):
    def setUp(self):
        super().setUp()
        self.kept = []

    def make(self, parent, name, **kw):
        return P["make_folder"](parent, name, remember=self.kept.append, **kw)

    def test_made_and_started_in_it(self):
        r = self.make(self.tmp, "fresh one")
        path = os.path.join(self.tmp, "fresh one")
        self.assertTrue(os.path.isdir(path))
        self.assertFalse(r["err"])
        self.assertNotIn("field", r)
        self.assertEqual(r["t"], "Starting a new session in fresh one…")
        args, kw = Popen.starts[0]
        # named as typed: one command line written out whole, the name in a variable inside quotes
        self.assertRegex(args, '^cmd\\.exe /k "title claude: fresh one& ' + NEW_RX + ' --name "%CLAUDE_PLUS_NAME%""$')
        self.assertEqual(kw["env"][P["NAME_VAR"]], "fresh one")
        self.assertEqual(kw["cwd"], path)
        self.assertEqual(self.kept, [path])

    def test_typed_name_to_launch_and_card(self):
        got, cards = [], []
        r = self.make(self.tmp, "Quiet Garden & Notes", launch=lambda s, c: got.append((s, c)),
                      fresh=lambda sid, name, cwd, distro, proc, typed: cards.append(typed))
        self.assertFalse(r["err"])
        (s, c), = got
        self.assertEqual(s["new_name"], "Quiet Garden & Notes")
        self.assertEqual(s["title"], "Quiet Garden & Notes")
        self.assertRegex(c, "^" + NEW_RX + "$")
        self.assertEqual(cards, ["Quiet Garden & Notes"])

    def test_refused_names_make_nothing(self):
        before = sorted(os.listdir(self.tmp))
        for n in ("", "a:b", "CON", "x.", "x ", "alpha"):
            r = self.make(self.tmp, n)
            self.assertTrue(r["err"], n)
            self.assertTrue(r["field"], n)
        self.assertEqual(sorted(os.listdir(self.tmp)), before)
        self.assertEqual(Popen.starts, [])
        self.assertEqual(self.kept, [])

    def test_parent_gone(self):
        gone = self.dirs["gone"]
        shutil.rmtree(gone)
        r = self.make(gone, "x")
        self.assertTrue(r["field"])
        self.assertIn("not there any more", r["t"])
        self.assertFalse(os.path.exists(gone))
        self.assertEqual(Popen.starts, [])

    def test_windows_refuses(self):
        real = os.mkdir

        def refuse(p, *a):
            raise PermissionError(5, "Access is denied")
        os.mkdir = refuse
        try:
            r = self.make(self.tmp, "locked")
        finally:
            os.mkdir = real
        self.assertTrue(r["field"])
        self.assertEqual(r["t"], "Windows could not make the folder: Access is denied")
        self.assertEqual(Popen.starts, [])

    def test_start_fails_folder_stays(self):
        def bad(s, cmd):
            raise FileNotFoundError(2, "The system cannot find the file specified")
        r = self.make(self.tmp, "kept", launch=bad)
        self.assertTrue(r["err"])
        self.assertNotIn("field", r)  # said above the bottom link, the form closed
        self.assertIn("could not start", r["t"])
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "kept")))  # never deleted

    def test_watched(self):
        seen = []
        self.make(self.tmp, "watched", launch=lambda s, cmd: "proc", watch=lambda p, n, sid=None: seen.append((p, n, sid)))
        self.assertEqual(seen, [("proc", "watched", None)])

    def unc(self, parent, name, found):
        made, real_mkdir, real_isdir, real_lexists = [], os.mkdir, os.path.isdir, os.path.lexists
        os.mkdir = lambda p, *a: made.append(p)
        os.path.isdir = lambda p: True if p.startswith("\\\\") else real_isdir(p)
        P["name_problem"].__defaults__ = (lambda p: False,)
        try:
            r = self.make(parent, name, probe=lambda d: found)
        finally:
            os.mkdir, os.path.isdir = real_mkdir, real_isdir
            P["name_problem"].__defaults__ = (real_lexists,)
        return r, made

    def test_unc_share_powershell(self):
        r, made = self.unc("\\\\host\\share\\work", "proj", False)
        self.assertFalse(r["err"])
        self.assertEqual(made, ["\\\\host\\share\\work\\proj"])
        args, kw = Popen.starts[0]
        self.assertEqual(args[0], "powershell.exe")
        self.assertTrue(args[-1].endswith(" --name $env:CLAUDE_PLUS_NAME"))
        self.assertEqual(kw["env"]["CLAUDE_PLUS_NAME"], "proj")
        self.assertEqual(kw["cwd"], "\\\\host\\share\\work\\proj")

    def test_wsl_folder_inside_the_distro(self):
        r, made = self.unc("\\\\wsl.localhost\\Ubuntu\\home\\u", "proj", True)
        self.assertFalse(r["err"])
        self.assertEqual(made, ["\\\\wsl.localhost\\Ubuntu\\home\\u\\proj"])
        args, kw = Popen.starts[0]
        self.assertEqual(args[:6], ["wsl.exe", "-d", "Ubuntu", "--cd", "/home/u/proj", "--exec"])
        self.assertRegex(args[-1], "^" + NEW_RX + " --name proj; ")

    def test_wsl_folder_without_claude_inside(self):
        r, made = self.unc("\\\\wsl.localhost\\Ubuntu\\home\\u", "proj", False)
        args, kw = Popen.starts[0]
        self.assertEqual(args[0], "powershell.exe")
        self.assertEqual(kw["cwd"], "\\\\wsl.localhost\\Ubuntu\\home\\u\\proj")


class MadeFirst(Base):
    def setUp(self):
        super().setUp()
        if os.path.exists(P["NEW_FILE"]):
            os.remove(P["NEW_FILE"])
        self.addCleanup(lambda: os.path.exists(P["NEW_FILE"]) and os.remove(P["NEW_FILE"]))

    def test_remembered_first_next_time(self):
        d = self.dirs
        P["remember_made"](d["gamma"], now=100)
        got = P["recent_folders"]([sess(d["alpha"], 50), sess(d["beta"], 200)], made=P["made_folders"]())
        self.assertEqual([f["name"] for f in got], ["beta", "gamma", "alpha"])
        P["remember_made"](d["with space"], now=300)
        got = P["recent_folders"]([sess(d["alpha"], 50), sess(d["beta"], 200)], made=P["made_folders"]())
        self.assertEqual(got[0], {"path": d["with space"], "name": "with space"})

    def test_once_and_only_while_there(self):
        d = self.dirs
        P["remember_made"](d["alpha"], now=100)
        P["remember_made"](d["gone"], now=150)
        shutil.rmtree(d["gone"])
        got = P["recent_folders"]([sess(d["alpha"].upper(), 120)], made=P["made_folders"]())
        self.assertEqual([f["path"].lower() for f in got], [d["alpha"].lower()])

    def test_kept_newest_first_at_most_ten(self):
        for i in range(14):
            P["remember_made"](os.path.join(self.tmp, "m%02d" % i), now=i)
        P["remember_made"](os.path.join(self.tmp, "M03"), now=99)
        got = P["made_folders"]()
        self.assertEqual(len(got), P["NEW_MAX"])
        self.assertEqual(os.path.basename(got[0]["path"]), "M03")
        self.assertEqual([os.path.basename(m["path"]) for m in got].count("m03"), 0)

    def test_unreadable_file(self):
        with open(P["NEW_FILE"], "w") as f:
            f.write("{not json")
        self.assertEqual(P["made_folders"](), [])


class Fresh(Base):
    """A session the "+" menu starts: its card at once, the same card all along, on top until the user works elsewhere."""

    class Proc:
        def __init__(self):
            self.code = None

        def poll(self):
            return self.code

    def panel(self, live=None):
        me = type("Panel", (), {})()
        me.fresh, me.launched, me.sessions, me.pushed = {}, {}, [], []
        me.events = type("Q", (), {"put": lambda q, ev: me.pushed.append(ev)})()
        me.push = lambda: me.pushed.append("push")
        me.find = lambda i: next((x for x in me.sessions if x["id"] == i), None)
        me.watch_shown = lambda proc, sid: None  # the card's "Opening…" until its window shows: test-opening.py
        self.live = live if live is not None else {}
        P["running"] = lambda: self.live
        for name in ("add_fresh", "merge_fresh", "fresh_view", "unpin", "drop_fresh", "fresh_ready",
                     "unwritten", "held", "open_again"):
            setattr(me, name, P[name].__get__(me))
        return me

    def tearDown(self):
        P["running"] = lambda: {}
        super().tearDown()

    def start(self, me, folder="alpha"):
        proc = self.Proc()
        got = []
        r = P["start_new"](self.dirs[folder], launch=lambda s, cmd: got.append(cmd) or proc, fresh=me.add_fresh,
                           watch=lambda p, n, sid=None: got.append(("watch", n, sid)))
        return r, proc, got

    def test_start_names_its_id_and_shows_a_card_at_once(self):
        me = self.panel()
        r, proc, got = self.start(me)
        sid = r["fresh"]
        self.assertRegex(got[0], NEW_RX + "$")
        self.assertTrue(got[0].endswith(sid))
        self.assertEqual(got[1], ("watch", "alpha", sid))  # a quick exit is said under its card
        self.assertIn("refresh", me.pushed)  # the poll loop scans now, not in up to 15 s
        me.merge_fresh()
        self.assertEqual([s["id"] for s in me.sessions], [sid])
        s = me.sessions[0]
        self.assertEqual((s["title"], s["cwd"], s["status"]), ("alpha", self.dirs["alpha"], None))
        v = me.fresh_view(s)
        self.assertTrue(v["pin"] and v["starting"] and v["noFile"])
        self.assertLessEqual(abs(v["born"] / 1000 - time.time()), 2)

    def test_the_same_card_once_running_and_once_listed(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        me.merge_fresh()
        self.live[sid] = {"status": "idle", "pid": 77, "name": "alpha-3f", "waiting": None, "since": None}
        me.merge_fresh()
        self.assertEqual(len(me.sessions), 1)
        s = me.sessions[0]
        self.assertEqual((s["status"], s["pid"], s["title"]), ("idle", 77, "alpha-3f"))
        self.assertNotIn("starting", me.fresh_view(s))  # Claude Code shows it: open, no longer starting
        # its first prompt: scan() lists its transcript under the same id; the placeholder goes, the pin stays
        me.sessions = [{"id": sid, "cwd": self.dirs["alpha"], "title": "alpha-3f", "status": "idle", "at": time.time()}]
        me.merge_fresh()
        self.assertEqual([x["id"] for x in me.sessions], [sid])
        self.assertNotIn("placeholder", me.sessions[0])
        v = me.fresh_view(me.sessions[0])
        self.assertTrue(v["pin"])
        self.assertNotIn("noFile", v)

    def test_the_tab_takes_the_cards_name_until_claude_code_has_a_title(self):
        title, sets, looks, waits, now = ["claude: alpha"], [], [], [], [0.0]
        # what Claude Code does to the title between two looks (measured: tools/tab-title-trial.py)
        steps = ["claude: alpha", "Claude Code", "\u2733 Claude Code", None, "\u25d0 Claude Code", "\u25d0 Garden haiku", None, None]

        def console(pid, new=None):
            self.assertEqual(pid, 55)
            if new is not None:
                sets.append(new)
                title[0] = new
            return title[0]

        def going():
            if len(looks) == len(steps):
                return False
            title[0] = steps[len(looks)] or title[0]
            looks.append(title[0])
            return True

        def wait(s):
            waits.append(s)
            now[0] += 10

        P["name_tab"](55, "alpha", going, console=console, wait=wait, clock=lambda: now[0])
        self.assertEqual(sets, ["alpha", "\u2733 alpha", "\u25d0 alpha"])  # only "Claude Code" is replaced, never a real title
        self.assertEqual(title[0], "\u25d0 Garden haiku")
        self.assertEqual(waits, [0.2, 0.2, 0.2, 2, 2, 2, 2, 2])
        P["name_tab"](55, "alpha", lambda: not looks.clear() and False, console=self.fail)  # nothing to watch

    def test_the_tab_is_watched_only_while_nothing_is_written(self):
        me = self.panel()
        got, proc = [], self.Proc()
        proc.pid = 55
        real, P["name_tab"] = P["name_tab"], lambda *a: got.append(a)
        try:
            sid = P["start_new"](self.dirs["alpha"], launch=lambda s, cmd: proc, fresh=me.add_fresh)["fresh"]
            end = time.time() + 2
            while not got and time.time() < end:
                time.sleep(0.01)
        finally:
            P["name_tab"] = real
        pid, name, going = got[0]
        self.assertEqual((pid, name), (55, "alpha"))
        self.assertTrue(going())
        me.sessions = [{"id": sid}]  # its transcript is listed
        self.assertFalse(going())
        me.sessions = []
        path = os.path.join(STATE, "projects", P["slug"](self.dirs["alpha"]), sid + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
        self.assertFalse(going())  # written, though not listed yet
        os.remove(path)
        proc.code = 0
        self.assertFalse(going())  # its console ended

    def test_pin_ends_when_another_session_starts_a_turn(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        born = me.fresh[sid]["born"]
        self.live["other"] = {"status": "busy", "since": (born - 60) * 1000}  # working since before: not the user here
        me.merge_fresh()
        self.assertTrue(me.fresh[sid]["pin"])
        self.live["other"] = {"status": "busy", "since": (born + 5) * 1000}  # a prompt typed there after the start
        me.merge_fresh()
        self.assertFalse(me.fresh[sid]["pin"])
        self.assertFalse(me.fresh_view(me.sessions[0])["pin"])

    def test_pin_ends_on_a_click_on_another_card_and_on_a_newer_start(self):
        me = self.panel()
        a = self.start(me, "alpha")[0]["fresh"]
        me.unpin(a)  # its own card clicked: it keeps the top
        self.assertTrue(me.fresh[a]["pin"])
        me.unpin("someone-else")
        self.assertFalse(me.fresh[a]["pin"])
        me.fresh[a]["pin"] = True
        b = self.start(me, "beta")[0]["fresh"]
        self.assertEqual((me.fresh[a]["pin"], me.fresh[b]["pin"]), (False, True))

    def test_click_on_a_starting_card_does_nothing(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        me.merge_fresh()
        me.used = 0
        self.assertIsNone(P["click"](me, sid))

    def test_console_ended_with_nothing_written_leaves(self):
        me = self.panel()
        r, proc, _ = self.start(me)
        me.merge_fresh()
        proc.code = 0
        me.merge_fresh()  # within QUICK_EXIT: watch_launch() is to say it failed, the card stays meanwhile
        self.assertEqual(len(me.sessions), 1)
        me.fresh[r["fresh"]]["born"] -= P["QUICK_EXIT"] + 2
        me.merge_fresh()
        self.assertEqual((me.sessions, me.fresh), ([], {}))

    def test_closed_before_its_first_prompt_leaves(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        self.live[sid] = {"status": "idle", "pid": 5}
        me.merge_fresh()
        del self.live[sid]
        me.merge_fresh()
        self.assertEqual(me.sessions, [])

    def named(self, me, name="Quiet Garden"):
        """A New Folder… session that ran and was closed before any prompt: its card, held by the name alone."""
        proc = self.Proc()
        sid = P["start_new"](self.dirs["alpha"], launch=lambda s, cmd: proc, fresh=me.add_fresh, title=name)["fresh"]
        self.live[sid] = {"status": "idle", "pid": 5}
        me.merge_fresh()
        del self.live[sid]
        proc.code = 0
        me.merge_fresh()
        me.returns, me.opening, me.cache, me.hidden, me.used = {}, threading.Lock(), {}, set(), 0
        me.watch_launch = lambda *a: None
        return sid

    def test_a_typed_name_keeps_the_closed_card(self):
        me = self.panel()
        older = {"id": "older", "at": time.time() - 100, "status": None}
        newer = {"id": "newer", "at": time.time() + 100, "status": None}
        sid = self.start(me)[0]["fresh"]  # a picked folder: no name, so it leaves
        self.live[sid] = {"status": "idle", "pid": 4}
        me.merge_fresh()
        del self.live[sid]
        me.merge_fresh()
        self.assertEqual(me.fresh, {})
        me.sessions = [newer, older]
        sid = self.named(me)
        me.sessions = [newer, older]  # a full scan lists it nowhere: it comes back in its place by age
        me.merge_fresh()
        self.assertEqual([s["id"] for s in me.sessions], ["newer", sid, "older"])
        s = me.sessions[1]
        self.assertEqual((s["title"], s["status"]), ("Quiet Garden", None))
        v = me.fresh_view(s)
        self.assertTrue(v["noFile"])
        self.assertNotIn("starting", v)
        self.assertNotIn(sid, me.launched)
        self.assertEqual(P["click"](me, sid)["t"], "Double-click to open it.")

    def test_a_double_click_starts_it_again_with_its_name_on_one_card(self):
        me = self.panel()
        sid = self.named(me)
        me.hidden.add(sid)
        Popen.starts.clear()
        r = P["panel_open"](me, sid)
        self.assertIsNone(P["panel_open"](me, sid))  # a held Enter starts nothing more
        self.assertEqual(len(Popen.starts), 1)
        args, kw = Popen.starts[0]
        new = r["fresh"]
        self.assertNotEqual(new, sid)
        self.assertIn("--session-id " + new, args)
        self.assertIn('--name "%CLAUDE_PLUS_NAME%"', args)
        self.assertEqual((kw["env"]["CLAUDE_PLUS_NAME"], kw["cwd"]), ("Quiet Garden", self.dirs["alpha"]))
        me.merge_fresh()
        self.assertEqual([(s["id"], s["title"]) for s in me.sessions], [(new, "Quiet Garden")])
        self.assertEqual((list(me.fresh), me.hidden), ([new], {new}))

    def test_started_again_and_not_coming_up_it_stays(self):
        said = []
        me = self.panel()
        sid = self.named(me)
        me.window = type("W", (), {"evaluate_js": lambda w, js: said.append(js)})()
        new = P["panel_open"](me, sid)["fresh"]
        me.fresh[new]["proc"] = Proc(1)  # in place of the fake console open_session() made
        me.merge_fresh()
        P["watch_launch"](me, Proc(1), "alpha", new)
        for _ in range(100):
            if said:
                break
            time.sleep(0.02)
        self.assertFalse(me.fresh[new]["failed"])
        me.fresh[new]["born"] -= P["QUICK_EXIT"] + 2
        me.merge_fresh()
        self.assertEqual([s["id"] for s in me.sessions], [new])
        self.assertTrue(me.held(me.sessions[0]))

    def test_renamed_while_closed_and_gone_with_its_folder_or_its_transcript(self):
        me = self.panel()
        sid = self.named(me)
        r = P["rename"](me, sid, 'The "Old" Mill')
        self.assertEqual((r["err"], r["title"]), (False, "The 'Old' Mill"))
        self.assertEqual(me.fresh[sid]["name"], "The 'Old' Mill")
        me.sessions = [{"id": sid, "at": time.time(), "status": None}]  # its transcript is listed
        me.fresh[sid]["pin"] = True
        me.merge_fresh()
        me.sessions = []  # and deleted: the name must not bring the card back
        me.merge_fresh()
        self.assertEqual((me.sessions, me.fresh), ([], {}))
        self.named(me)
        shutil.rmtree(self.dirs["alpha"])
        me.merge_fresh()
        self.assertEqual((me.sessions, me.fresh), ([], {}))

    def test_failed_start_said_then_taken_out(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        me.merge_fresh()
        me.fresh[sid]["failed"] = time.time()  # watch_launch(): the console ended within QUICK_EXIT
        me.fresh[sid]["proc"].code = 1
        me.merge_fresh()
        v = me.fresh_view(me.sessions[0])
        self.assertTrue(v["failed"])
        self.assertNotIn("starting", v)
        me.drop_fresh(sid)  # the page has shown it and taken the card out
        self.assertEqual((me.sessions, me.fresh), ([], {}))
        self.assertIn("push", me.pushed)

    def test_watch_launch_marks_the_card_failed(self):
        said = []
        me = self.panel()
        me.window = type("W", (), {"evaluate_js": lambda w, js: said.append(js)})()
        sid = self.start(me)[0]["fresh"]
        me.merge_fresh()  # its card is there: the line goes under it at once
        P["watch_launch"](me, Proc(1), "alpha", sid)
        for _ in range(100):
            if said:
                break
            time.sleep(0.02)
        self.assertTrue(me.fresh[sid]["failed"])
        self.assertTrue(me.fresh[sid]["pin"])  # it says so on top, where it was
        self.assertTrue(said[0].endswith(", %s)" % json.dumps(sid)))  # under its card

    def test_rename_waits_for_its_prompt(self):
        me = self.panel()
        sid = self.start(me)[0]["fresh"]
        me.merge_fresh()
        s = me.sessions[0]
        P["console_rows"] = lambda pid: ["x"]
        P["screen_prompt_text"] = lambda rows: ""
        self.assertIn("has not shown its prompt", me.fresh_ready(s, wait=0.3) or "")
        later = threading.Timer(0.4, lambda: self.live.update({sid: {"status": "idle", "pid": 9}}))
        later.start()
        t = time.time()
        self.assertIsNone(me.fresh_ready(s, wait=3))
        self.assertGreater(time.time() - t, 0.3)
        me.fresh[sid]["proc"].code = 1
        del self.live[sid]
        self.assertEqual(me.fresh_ready(s, wait=1), "It closed before it could be renamed.")
        self.assertIn("WSL", me.fresh_ready(dict(s, distro="Ubuntu"), wait=0))


class FreshAfterRestart(Fresh):
    """A session the "+" menu started keeps its card when the panel starts again before its first prompt (an install
    restarts the panel): measured 2026-12-05, a new session started at 23:18:48 lost its card when an install
    restarted the panel 3 min later, so Rename could no longer type /rename into it and its name never changed."""

    def setUp(self):
        super().setUp()
        if os.path.exists(P["FRESH_FILE"]):
            os.remove(P["FRESH_FILE"])

    def restarted(self):
        """A panel started again: nothing in memory, Panel.fresh read back as __init__ does."""
        me = self.panel(self.live)
        me.fresh = P["load_fresh"](self.live)
        return me

    def screen(self, me, rows):
        typed = []
        P["console_rows"] = lambda pid: rows
        P["screen_prompt_text"] = lambda r: r[1].lstrip("❯  ") if r and len(r) > 1 else None
        P["console_type"] = lambda pid, text: typed.append((pid, text)) or self.live[pid_sid[pid]].update(
            name=text[len("/rename "):]) or True
        P["session_name"] = lambda pid: self.live[pid_sid[pid]].get("name")
        me.returns, me.opening, me.cache = {}, threading.Lock(), {}
        pid_sid = {}
        for sid, o in self.live.items():
            pid_sid[o["pid"]] = sid
        return typed

    def test_card_and_rename_after_a_restart(self):
        me = self.panel()
        sid = self.start(me, "alpha")[0]["fresh"]
        self.live[sid] = {"status": "idle", "pid": 4242, "name": None, "waiting": None, "since": None}
        me.merge_fresh()
        again = self.restarted()  # no transcript yet: scan() lists nothing for it
        again.merge_fresh()
        self.assertEqual([s["id"] for s in again.sessions], [sid])
        s = again.sessions[0]
        self.assertEqual((s["title"], s["status"], s["pid"]), ("alpha", "idle", 4242))
        v = again.fresh_view(s)
        self.assertTrue(v["noFile"])
        self.assertNotIn("starting", v)  # it is open, not starting
        self.assertFalse(v["pin"])  # a restart does not put it back on top
        rule = "─" * 40
        typed = self.screen(again, [rule, '❯ Try "how do I log an error?"', rule])
        r = P["rename"](again, sid, "Alpha Ledger")
        self.assertFalse(r["err"], r)
        self.assertEqual(typed, [(4242, "/rename Alpha Ledger")])
        self.assertEqual(s["title"], "Alpha Ledger")

    def test_closed_meanwhile_or_failed_not_brought_back(self):
        me = self.panel()
        a = self.start(me, "alpha")[0]["fresh"]
        b = self.start(me, "beta")[0]["fresh"]
        me.fresh[b]["failed"] = time.time()
        P["save_fresh"](me.fresh)
        self.live[b] = {"status": "idle", "pid": 6}  # a failed start is never brought back
        self.assertEqual(P["load_fresh"](self.live), {})  # a is not running any more
        self.live[a] = {"status": "idle", "pid": 5}
        self.assertEqual(list(P["load_fresh"](self.live)), [a])

    def test_a_typed_name_is_brought_back_closed(self):
        me = self.panel()
        sid = P["start_new"](self.dirs["alpha"], launch=lambda s, cmd: self.Proc(), fresh=me.add_fresh,
                             title="Quiet Garden")["fresh"]
        again = self.restarted()  # it closed while no panel ran
        again.merge_fresh()
        self.assertEqual([(s["id"], s["title"], s["status"]) for s in again.sessions], [(sid, "Quiet Garden", None)])
        self.assertTrue(again.held(again.sessions[0]))
        self.assertEqual(list(P["load_fresh"]({})), [sid])

    def test_file_follows_the_cards(self):
        me = self.panel()
        sid = self.start(me, "alpha")[0]["fresh"]
        self.live[sid] = {"status": "idle", "pid": 5}
        self.assertEqual(list(P["load_fresh"](self.live)), [sid])
        me.merge_fresh()
        me.fresh[sid]["pin"] = False
        me.sessions = [{"id": sid, "cwd": self.dirs["alpha"], "title": "alpha", "status": "idle", "at": time.time()}]
        me.merge_fresh()  # its transcript is listed: an ordinary card from here on
        self.assertEqual(P["load_fresh"](self.live), {})
        other = self.start(me, "beta")[0]["fresh"]
        self.live[other] = {"status": "idle", "pid": 6}
        me.drop_fresh(other)
        self.assertEqual(P["load_fresh"](self.live), {})

    def test_unreadable_file(self):
        with open(P["FRESH_FILE"], "w", encoding="utf-8") as f:
            f.write("not json")
        self.assertEqual(P["load_fresh"]({"x": {}}), {})
        with open(P["FRESH_FILE"], "w", encoding="utf-8") as f:
            json.dump({"x": {"cwd": 3}}, f)
        self.assertEqual(P["load_fresh"]({"x": {}}), {})


def scan_ns():
    """scan() and what it reads, taken out as tools/test-sessions.py does, on the same copy of the .pyw."""
    import runpy
    names = runpy.run_path(os.path.join(HERE, "test-sessions.py"), run_name="sessions_names")["NAMES"]
    with open(PYW, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    import ctypes, datetime
    ns = {"os": os, "re": re, "json": json, "datetime": datetime, "time": time, "tempfile": tempfile, "ctypes": ctypes,
          "trust_folder": lambda folder: None}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    # is_test_dir(): these folders carry the test prefix, which scan() leaves out everywhere else
    ns.update(wsl_roots=lambda: [], running=lambda: {}, read_ctx=lambda sid: None, voice_record=lambda: (frozenset(), {}),
              is_test_dir=lambda cwd: False, login_mod=lambda: None)  # sign-in: tools/test-claude-login.py
    return ns


class Numbered(Base):
    """Asked 2026-12-28: "+" on a folder whose name another session already shows gives the new one "<folder> V2",
    then V3 and on, one above the highest in use; the plain name when nothing clashes. Every test here fails on the
    code before (NEW_SESSION_PYW=<the old agent-panel.pyw>)."""

    def setUp(self):
        super().setUp()
        for f in (P["FRESH_FILE"], os.path.join(STATE, "new-titles.json")):
            if os.path.exists(f):
                os.remove(f)
        self.tabs, self.name_tab = [], P["name_tab"]
        P["name_tab"] = lambda pid, name, going: self.tabs.append(name)  # the tab's title, never a real console
        Popen.delay, Popen.pid = 0, 4321

    Proc, panel = Fresh.Proc, Fresh.panel  # Fresh's stand-in panel, without running Fresh's own tests again

    def tearDown(self):
        Popen.delay, Popen.pid = 0, None
        P["name_tab"] = self.name_tab
        P["running"] = lambda: {}
        super().tearDown()

    def known(self, *titles, **kw):
        """A panel that knows sessions with these titles (closed, in their own folders unless named otherwise)."""
        me = self.panel()
        for i, t in enumerate(titles):
            me.sessions.append(dict({"id": "known-%d" % i, "cwd": self.dirs["gamma"], "distro": None, "title": t,
                                     "status": None, "at": time.time() - 100 - i}, **kw))
        return me

    def pick(self, me, folder="alpha"):
        """Choose Folder… -> `folder`, through the panel's own pick_folder() and the real open_session()."""
        me.watch_launch = lambda proc, name, sid=None: None
        r = P["pick_folder"](me, lambda kind, directory: (self.dirs[folder],))
        self.assertFalse(r["err"], r)
        return me.fresh[r["fresh"]]["title"]

    def listed(self, me, folder="alpha"):
        """A folder of the "+" menu's list, through Api.new_session() (the page's call)."""
        me.watch_launch = lambda proc, name, sid=None: None
        r = P["api_new_session"](type("Api", (), {"_p": me})(), self.dirs[folder])
        self.assertFalse(r["err"], r)
        return me.fresh[r["fresh"]]["title"]

    def test_no_clash_keeps_the_plain_name(self):
        self.assertEqual(self.pick(self.known("beta", "alpha project", "alphas")), "alpha")
        self.assertEqual(self.listed(self.known("beta")), "alpha")

    def test_one_clash_gives_v2_on_card_tab_console_and_file(self):
        me = self.known("alpha")
        self.assertEqual(self.pick(me), "alpha V2")
        sid = next(iter(me.fresh))
        args = Popen.starts[-1][0]
        self.assertIn("title claude: alpha V2& ", args[-1] if isinstance(args, list) else args)  # the console's cmd title
        self.assertNotIn("--name", args[-1])  # still unnamed: Claude Code's own summary may replace the title
        self.assertEqual(self.tabs, ["alpha V2"])  # name_tab() writes it into the terminal's tab
        me.merge_fresh()
        self.assertEqual(me.find(sid)["title"], "alpha V2")  # the card from its first moment
        with open(P["FRESH_FILE"], encoding="utf-8") as f:
            self.assertEqual(json.load(f)[sid]["title"], "alpha V2")
        self.assertEqual(me.sessions[1]["title"], "alpha")  # the session there before is not renamed

    def test_the_list_gives_v2_too(self):
        self.assertEqual(self.listed(self.known("alpha")), "alpha V2")

    def test_v2_taken_gives_v3(self):
        self.assertEqual(self.pick(self.known("alpha", "alpha V2")), "alpha V3")

    def test_a_gap_goes_one_above_the_highest(self):
        self.assertEqual(self.pick(self.known("alpha", "alpha V3")), "alpha V4")
        self.assertEqual(self.pick(self.known("alpha V3", "alpha")), "alpha V4")

    def test_hidden_closed_and_excluded_count(self):
        self.assertEqual(self.pick(self.known("alpha", hidden=True)), "alpha V2")
        self.assertEqual(self.pick(self.known("alpha", headless=True)), "alpha V2")
        self.assertEqual(self.pick(self.known("alpha", cwd=os.path.join(self.tmp, "deleted"))), "alpha V2")
        me = self.known("alpha", status="idle", pid=5)
        me.sessions.append({"id": "known-x", "cwd": self.dirs["gamma"], "distro": None, "title": "alpha V2",
                            "status": None, "at": 1, "hidden": True})
        self.assertEqual(self.pick(me), "alpha V3")

    def test_a_plus_card_not_listed_yet_counts(self):
        me = self.known()
        me.fresh["other"] = {"id": "other", "title": "alpha", "name": None, "cwd": self.dirs["alpha"], "distro": None,
                             "proc": None, "born": time.time(), "pin": False, "seen": True, "failed": None}
        self.assertEqual(self.pick(me), "alpha V2")

    def test_case_spaces_and_turkish_i(self):
        self.assertEqual(self.pick(self.known("ALPHA")), "alpha V2")
        self.assertEqual(self.pick(self.known("  alpha  ")), "alpha V2")
        self.assertEqual(self.pick(self.known("alpha", "ALPHA v2")), "alpha V3")
        os.mkdir(os.path.join(self.tmp, "İzmir"))
        self.dirs["izmir"] = os.path.join(self.tmp, "İzmir")
        self.assertEqual(self.pick(self.known("izmir"), "izmir"), "İzmir V2")
        self.assertEqual(self.pick(self.known("IZMIR"), "izmir"), "İzmir V2")
        self.assertEqual(self.pick(self.known("ızmır"), "izmir"), "İzmir V2")

    def test_two_quick_starts_get_two_names(self):
        for taken, want in (((), ["alpha", "alpha V2"]), (("alpha",), ["alpha V2", "alpha V3"])):
            me = self.known(*taken)
            me.watch_launch = lambda proc, name, sid=None: None
            Popen.delay = 0.2  # each console takes a while to start: the second click lands meanwhile
            got = []
            api = type("Api", (), {"_p": me})()
            ts = [threading.Thread(target=lambda: got.append(P["api_new_session"](api, self.dirs["alpha"])))
                  for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            self.assertEqual(sorted(f["title"] for f in me.fresh.values()), want)

    def test_a_folder_ending_in_v2(self):
        os.mkdir(os.path.join(self.tmp, "app V2"))
        self.dirs["app"] = os.path.join(self.tmp, "app V2")
        self.assertEqual(self.pick(self.known("app"), "app"), "app V2")  # no clash: its own name
        self.assertEqual(self.pick(self.known("app V2"), "app"), "app V3")
        self.assertEqual(self.pick(self.known("app v2"), "app"), "app V3")
        self.assertEqual(self.pick(self.known("app V2", "app V5"), "app"), "app V6")

    def test_a_typed_name_stays_as_typed(self):
        me = self.known("Quiet Garden")
        me.watch_launch = lambda proc, name, sid=None: None
        r = P["api_make_folder"](type("Api", (), {"_p": me})(), self.tmp, "Quiet Garden")
        self.assertFalse(r["err"], r)
        self.assertEqual(me.fresh[r["fresh"]]["title"], "Quiet Garden")

    def test_a_restart_keeps_v2(self):
        me = self.known("alpha")
        self.assertEqual(self.pick(me), "alpha V2")
        sid = next(iter(me.fresh))
        self.live[sid] = {"status": "idle", "pid": 4242, "name": None, "waiting": None, "since": None}
        again = self.panel(self.live)  # a panel started again: Panel.fresh read back as __init__ does
        again.fresh = P["load_fresh"](self.live)
        again.sessions.append({"id": "known-0", "cwd": self.dirs["gamma"], "distro": None, "title": "alpha",
                               "status": None, "at": 1})
        again.merge_fresh()
        self.assertEqual(again.find(sid)["title"], "alpha V2")
        self.assertEqual(self.pick(again), "alpha V3")  # and V2 is still in use

    def write_no_prompt(self, sid):
        """The transcript Claude Code writes when the first thing typed is a local command (/model): no prompt, no
        title, so the card's title would come from the folder."""
        d = os.path.join(STATE, "projects", P["slug"](self.dirs["alpha"]))
        os.makedirs(d, exist_ok=True)
        cwd = self.dirs["alpha"]
        with open(os.path.join(d, sid + ".jsonl"), "w", encoding="utf-8") as f:
            for o in ({"type": "user", "cwd": cwd, "sessionId": sid, "timestamp": "2026-12-28T10:00:00.000Z",
                       "message": {"role": "user", "content": "<command-name>/model</command-name>\n"
                                   "<command-message>model</command-message>\n<command-args></command-args>"}},
                      {"type": "user", "cwd": cwd, "sessionId": sid, "timestamp": "2026-12-28T10:00:01.000Z",
                       "message": {"role": "user", "content": "<local-command-stdout>Set model to Haiku</local-command-stdout>"}}):
                f.write(json.dumps(o) + "\n")
        self.addCleanup(shutil.rmtree, os.path.join(STATE, "projects"), True)

    def scan(self, given):
        ns = scan_ns()
        ns["CLAUDE"] = STATE
        try:
            return ns["scan"]({}, given)
        except TypeError:  # the code before: scan(cache) alone
            return ns["scan"]({})

    def given(self):
        return P["load_given"]() if "load_given" in P else {}

    def test_placeholder_to_listed_keeps_v2(self):
        me = self.known("alpha")
        self.assertEqual(self.pick(me), "alpha V2")
        sid = next(iter(me.fresh))
        self.live[sid] = {"status": "idle", "pid": 4242, "name": None, "waiting": None, "since": None}
        me.merge_fresh()
        self.write_no_prompt(sid)
        listed = [s for s in self.scan(self.given()) if s["id"] == sid]
        self.assertEqual([s["title"] for s in listed], ["alpha V2"])
        me.sessions = listed + [x for x in me.sessions if not x.get("placeholder")]
        me.fresh[sid]["pin"] = False
        me.merge_fresh()  # the placeholder goes, the listed card stays
        self.assertNotIn(sid, me.fresh)
        self.assertEqual(me.find(sid)["title"], "alpha V2")
        # and after a restart, with no "+" card left to say it
        self.assertEqual([s["title"] for s in self.scan(self.given()) if s["id"] == sid], ["alpha V2"])

    def test_a_prompt_or_a_summary_still_replaces_it(self):
        me = self.known("alpha")
        self.assertEqual(self.pick(me), "alpha V2")
        sid = next(iter(me.fresh))
        self.write_no_prompt(sid)
        path = os.path.join(STATE, "projects", P["slug"](self.dirs["alpha"]), sid + ".jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "cwd": self.dirs["alpha"], "sessionId": sid,
                                "timestamp": "2026-12-28T10:01:00.000Z",
                                "message": {"role": "user", "content": "Fix the totals"}}) + "\n")
        self.assertEqual([s["title"] for s in self.scan(self.given()) if s["id"] == sid], ["Fix the totals"])
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "ai-title", "aiTitle": "Invoice totals", "sessionId": sid}) + "\n")
        self.assertEqual([s["title"] for s in self.scan(self.given()) if s["id"] == sid], ["Invoice totals"])

    def test_numbered_titles_kept_to_the_newest(self):
        if "save_given" not in P:
            self.fail("no save_given(): the code before keeps no numbered title")
        for i in range(P["GIVEN_MAX"] + 5):
            P["save_given"]("s%d" % i, "alpha V%d" % (i + 2))
        got = P["load_given"]()
        self.assertEqual(len(got), P["GIVEN_MAX"])
        self.assertNotIn("s0", got)
        self.assertEqual(got["s%d" % (P["GIVEN_MAX"] + 4)], "alpha V%d" % (P["GIVEN_MAX"] + 6))
        self.assertEqual(self.given(), got)


if __name__ == "__main__":
    unittest.main(verbosity=1)
