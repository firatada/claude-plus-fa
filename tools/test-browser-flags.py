"""Every Chrome or Edge a file in tools/ starts carries the safe flags of tools/browser_flags.py (asked 2026-12-28;
memory/gotchas.md, the Edge entry: a fresh Edge profile signs itself in to the Windows Microsoft account and syncs).

    python -I tools/test-browser-flags.py

What counts as starting a browser, read from each file's syntax tree (nothing is run):
- a Playwright `<...>.chromium.launch(...)`, `launch_persistent_context(...)` or `launch_server(...)`: its `args=`
  must name SAFE_FLAGS;
- any statement holding a string with `--user-data-dir` or `--headless` (a subprocess list, a command line built as
  one string for another desktop): the statement must name SAFE_FLAGS or SAFE;
- a call of subprocess's run, Popen, call, check_call or check_output, os.system or os.startfile whose arguments
  name a browser (EDGE, CHROME, EXES, msedge, chrome.exe): the same.
A file may not write SAFE or SAFE_FLAGS out again: it takes them from browser_flags.py. Docstrings are not read.
The last class starts one real headless Edge with the flags (skipped without Edge or Playwright): sync stays off and
an address outside this computer goes nowhere, while 127.0.0.1 still answers.
"""
import ast, http.server, json, os, re, runpy, shutil, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BF = runpy.run_path(os.path.join(HERE, "browser_flags.py"))
SAFE_FLAGS = BF["SAFE_FLAGS"]
NAMES = {"SAFE_FLAGS", "SAFE"}
LAUNCHERS = {"launch", "launch_persistent_context", "launch_server"}
SPAWNERS = {"run", "Popen", "call", "check_call", "check_output", "system", "startfile"}
MARKS = ("--user-" + "data-dir", "--head" + "less")  # split, so this file's own strings carry no mark
BROWSER = re.compile(r"msedge|chrome\.exe|\bEDGE\b|\bCHROME\b|\bEXES\b")


def names_safe(node):
    return any((isinstance(n, ast.Name) and n.id in NAMES) or (isinstance(n, ast.Attribute) and n.attr in NAMES)
               for n in ast.walk(node))


def docstrings(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def scan(src):
    """(starts, problems) of one file's source: every browser start found as (line, kind), and every one that lacks
    the flags, or a SAFE written out again, as (line, why)."""
    tree = ast.parse(src)
    parent = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            parent[c] = n
    docs = docstrings(tree)
    starts, problems, seen = [], [], set()
    loaded = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and "browser_flags" in ast.unparse(n.value)
              for t in n.targets if isinstance(t, ast.Name)}  # a name the module itself was loaded into (BF)

    def stmt_of(n):
        while n in parent and not isinstance(n, ast.stmt):
            n = parent[n]
        return n

    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in LAUNCHERS \
                and "chromium" in ast.unparse(n.func.value):
            starts.append((n.lineno, "playwright"))
            a = next((k.value for k in n.keywords if k.arg == "args"), None)
            if a is None or not names_safe(a):
                problems.append((n.lineno, "a Playwright %s() without args=SAFE_FLAGS" % n.func.attr))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs \
                and any(m in n.value for m in MARKS):
            s = stmt_of(n)
            if id(s) in seen:
                continue
            seen.add(id(s))
            starts.append((s.lineno, "command line"))
            if not names_safe(s):
                problems.append((s.lineno, "a browser command line without SAFE_FLAGS"))
        elif isinstance(n, ast.Call):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
            if name in SPAWNERS and n.args and BROWSER.search(ast.unparse(n.args[0])):
                s = stmt_of(n)
                if id(s) in seen:
                    continue
                seen.add(id(s))
                starts.append((n.lineno, "spawn"))
                if not names_safe(s):
                    problems.append((n.lineno, "a browser started without SAFE_FLAGS"))
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id in NAMES for t in targets) \
                    and "browser_flags" not in ast.unparse(n.value) \
                    and not any(isinstance(x, ast.Name) and x.id in loaded - NAMES for x in ast.walk(n.value)):
                problems.append((n.lineno, "SAFE written out again instead of taken from browser_flags.py"))
    return starts, problems


def tool_files():
    for d, dirs, files in os.walk(HERE):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for f in files:
            if f.endswith((".py", ".pyw")) and f != "browser_flags.py":
                yield os.path.join(d, f)


class FlagsAreTheGotchasSet(unittest.TestCase):
    def test_the_flags_are_the_set_in_gotchas_md(self):
        with open(os.path.join(ROOT, "memory", "gotchas.md"), encoding="utf-8") as f:
            text = f.read()
        m = re.search(r"Every throwaway Chrome or Edge run starts with `([^`]+)`", text)
        self.assertIsNotNone(m, "the Edge entry of memory/gotchas.md no longer names the flags")
        self.assertEqual(tuple(m.group(1).split()), SAFE_FLAGS)
        self.assertEqual(BF["SAFE"].split(), list(SAFE_FLAGS))

    def test_no_proxy_bypass_for_loopback(self):
        self.assertFalse(any("proxy-bypass-list" in x for x in SAFE_FLAGS))


class EveryStartInTools(unittest.TestCase):
    def test_every_browser_start_carries_the_flags(self):
        bad, found = [], {}
        for p in tool_files():
            with open(p, encoding="utf-8") as f:
                starts, problems = scan(f.read())
            rel = os.path.relpath(p, ROOT)
            if starts:
                found[os.path.basename(p)] = len(starts)
            bad += ["%s:%d %s" % (rel, line, why) for line, why in problems]
        self.assertEqual(bad, [], "\n".join(bad))
        # the scan sees what it must: the files known to start a browser (2026-12-28), so a scan that went blind fails
        for f in ("test-reply.py", "test-page-notes.py", "test-signup.py", "test-keepalive.py", "test-shot-notes.py",
                  "test-page-notes-e2e.py", "page-notes-press-trial.py", "live-answer-look.py", "test-browser-flags.py"):
            self.assertIn(f, found)
        self.assertGreaterEqual(sum(found.values()), 30, found)


class ScanItself(unittest.TestCase):
    """The scan on made-up sources: each start without the flags is caught, each with them passes."""

    def problems(self, src):
        return [why for _, why in scan(src.replace("{U}", MARKS[0]).replace("{H}", MARKS[1]))[1]]

    def test_a_subprocess_start_without_the_flags(self):
        self.assertTrue(self.problems('subprocess.run([EDGE, "{H}=new", "{U}=" + d, "file:///x"])\n'))
        self.assertTrue(self.problems('subprocess.Popen([exe, "{U}=" + d, "--no-first-run", url])\n'))
        self.assertFalse(self.problems('subprocess.run([EDGE, "{H}=new", *SAFE_FLAGS, "{U}=" + d])\n'))
        self.assertFalse(self.problems('subprocess.Popen([a["exe"], "{U}=" + p] + SAFE.split() + [url])\n'))

    def test_a_browser_started_on_the_persons_own_profile(self):
        self.assertTrue(self.problems('subprocess.Popen([EDGE, url])\n'))
        self.assertTrue(self.problems('os.startfile(r"C:\\\\x\\\\msedge.exe")\n'))

    def test_a_command_line_written_as_one_string(self):
        self.assertTrue(self.problems('base = \'"%s" {U}="%s" --window-size=9,9\' % (exe, prof)\n'))
        self.assertFalse(self.problems('base = \'"%s" {U}="%s" %s\' % (exe, prof, SAFE)\n'))

    def test_a_playwright_launch(self):
        self.assertTrue(self.problems("b = pw.chromium.launch(executable_path=EDGE, headless=True)\n"))
        self.assertTrue(self.problems('b = pw.chromium.launch(executable_path=EDGE, args=["--no-first-run"])\n'))
        self.assertTrue(self.problems("c = pw.chromium.launch_persistent_context(d, executable_path=EDGE)\n"))
        self.assertFalse(self.problems("b = cls.pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)\n"))
        self.assertFalse(self.problems("b = pw.chromium.launch(executable_path=tr.EDGE, args=tr.SAFE_FLAGS)\n"))
        self.assertFalse(self.problems('b = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")\n'))

    def test_the_flags_written_out_again(self):
        self.assertTrue(self.problems('SAFE = "--no-first-run --disable-sync"\n'))
        self.assertTrue(self.problems('SAFE_FLAGS = ["--no-first-run"]\n'))
        self.assertFalse(self.problems('SAFE_FLAGS = runpy.run_path(os.path.join(H, "browser_flags.py"))["SAFE_FLAGS"]\n'))
        self.assertFalse(self.problems('BF = runpy.run_path("browser_flags.py")\nSAFE_FLAGS = BF["SAFE_FLAGS"]\n'))
        self.assertTrue(self.problems('BF = {}\nSAFE_FLAGS = BF["SAFE_FLAGS"]\n'))

    def test_a_docstring_is_not_a_start(self):
        self.assertFalse(self.problems('"""Starts msedge with {U} and {H}."""\n'))


EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class TheFlagsHold(unittest.TestCase):
    """One real headless Edge on a fresh profile with the flags: its sync service stays off, the profile never sets
    sync up, an outside address goes to the dead proxy, and a page on 127.0.0.1 still loads."""

    def test_sync_off_outside_dead_loopback_alive(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-flags-")
        self.addCleanup(shutil.rmtree, d, True)

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s):
                s.send_response(200)
                s.send_header("Content-Type", "text/html")
                s.end_headers()
                s.wfile.write(b"<p id=here>here</p>")

            def log_message(s, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        prof = os.path.join(d, "profile")
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(prof, executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            try:
                pg = ctx.new_page()
                pg.goto("edge://sync-internals/")
                time.sleep(3)
                t = pg.evaluate("() => document.body.innerText")
                m = re.search(r"Transport State\s+([^\n]*)", t)
                self.assertTrue(m is None or m.group(1).strip().lower().startswith("disabled"), t[:400])
                pg.goto("http://127.0.0.1:%d/" % srv.server_address[1])
                self.assertEqual(pg.text_content("#here"), "here")
                out = ctx.new_page()  # a page of its own: the failed load leaves its error page navigating
                with self.assertRaises(Exception) as e:
                    out.goto("http://example.invalid/", timeout=15000)
                self.assertIn("ERR_PROXY_CONNECTION_FAILED", str(e.exception))
            finally:
                ctx.close()
        with open(os.path.join(prof, "Default", "Preferences"), encoding="utf-8") as f:
            self.assertFalse((json.load(f).get("sync") or {}).get("has_setup_completed"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
