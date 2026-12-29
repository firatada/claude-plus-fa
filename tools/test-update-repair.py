# Claude Code's update repair (agent-panel.pyw repair_update(), Panel.watch_update()): a locked record is written again
# by itself, and a repair that failed keeps its warning in the bottom note with Try Again.
#   - save_unlocked() on a throwaway folder (never ~/.claude): the record held open without sharing by this test
#     (WinError 32) and then let go is written on the next try, 2 s later; held through every try it raises, the .tmp
#     it wrote is gone and the record held is unchanged; a .tmp it could not write is not its own and stays; an error
#     that is not a lock raises at once, without waiting;
#   - repair_update() with Claude Code's calls stubbed (no update is run): the success record written although the
#     record is held for a second (the old save_record() raised WinError 5/32 there, 2026-12-26);
#   - the words: every failure names the PowerShell script only after Try Again, as the last resort; a locked file in
#     plain words; the exception path says which version still works;
#   - Panel.retry_repair() and repair_view() on a stand-in panel, repair_update() stubbed: Try Again offered after a
#     failure, busy while it runs, a second press starting nothing, the new reason after a new failure, the warning
#     gone and the success line after a success, nothing offered while the first, automatic repair runs;
#   - the real page (agent-panel.html) in headless Edge, both docks: Try Again in the note, busy at the press
#     (aria-disabled, never disabled, a second press calling nothing), the new failure with Try Again back, the success
#     line with no button.
# Run: python -I tools/test-update-repair.py
import ast
import ctypes
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = ctypes.c_void_p
k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                            ctypes.c_uint32, ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]


def pyw(*names, cls_methods=()):
    """The named module-level functions and assignments of agent-panel.pyw (and Panel methods), run into one
    namespace; the .pyw itself is never imported (its one-instance mutex would raise the running panel)."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    methods = [m for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "Panel"
               for m in c.body if isinstance(m, ast.FunctionDef) and m.name in cls_methods]
    ns = {"os": os, "json": json, "time": time, "re": re, "threading": threading,
          "datetime": __import__("datetime")}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    if methods:
        cls = ast.ClassDef(name="Panel", bases=[], keywords=[], body=methods, decorator_list=[], type_params=[])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


def hold(path, seconds=None):
    """Open path with no sharing at all, as another program holding it would; let go after `seconds` (on a thread),
    or when the returned function is called."""
    h = k32.CreateFileW(path, 0x80000000, 0, None, 4, 0x80, None)  # GENERIC_READ, no share, OPEN_ALWAYS
    if h in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "could not hold " + path)
    gone = threading.Event()

    def let_go():
        if not gone.is_set():
            gone.set()
            k32.CloseHandle(h)
    if seconds is not None:
        threading.Timer(seconds, let_go).start()
    return let_go


CONSTS = ("REINSTALL", "LAST_RESORT", "LOCKED", "LOCK_TRIES", "LOCK_WAIT", "UPDATE_WAIT")


class Unlocked(unittest.TestCase):
    def setUp(self):
        self.ns = pyw("save_unlocked", "plain_error", *CONSTS)
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-repair-")
        self.path = os.path.join(self.d, ".last-update-result.json")
        with open(self.path, "w") as f:
            f.write('{"outcome": "failed"}')
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def read(self):
        with open(self.path) as f:
            return json.load(f)

    def test_the_rule_is_three_tries_two_seconds_apart(self):
        self.assertEqual((self.ns["LOCK_TRIES"], self.ns["LOCK_WAIT"]), (3, 2))
        self.assertEqual(self.ns["LOCKED"], (5, 32))

    def test_a_lock_let_go_is_written_on_the_next_try(self):
        hold(self.path, 1.0)
        t = time.time()
        self.ns["save_unlocked"](self.path, {"outcome": "success"})
        self.assertGreaterEqual(time.time() - t, 1.9)  # one wait of 2 s, not at once
        self.assertEqual(self.read(), {"outcome": "success"})
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_held_through_every_try_raises_and_leaves_nothing_of_its_own(self):
        let_go = hold(self.path)
        try:
            with self.assertRaises(OSError) as c:
                self.ns["save_unlocked"](self.path, {"outcome": "success"}, wait=0.05)
        finally:
            let_go()
        self.assertTrue(isinstance(c.exception, PermissionError) or c.exception.winerror in (5, 32))
        self.assertFalse(os.path.exists(self.path + ".tmp"))  # the .tmp it wrote is removed
        self.assertEqual(self.read(), {"outcome": "failed"})  # the user's record is never deleted

    def test_a_tmp_it_could_not_write_is_not_removed(self):
        with open(self.path + ".tmp", "w") as f:
            f.write("someone else's")
        let_go = hold(self.path + ".tmp")
        try:
            with self.assertRaises(OSError):
                self.ns["save_unlocked"](self.path, {"outcome": "success"}, wait=0.05)
        finally:
            let_go()
        with open(self.path + ".tmp") as f:
            self.assertEqual(f.read(), "someone else's")
        self.assertEqual(self.read(), {"outcome": "failed"})

    def test_an_error_that_is_not_a_lock_raises_at_once(self):
        t = time.time()
        with self.assertRaises(FileNotFoundError):
            self.ns["save_unlocked"](os.path.join(self.d, "no-such-folder", "x.json"), {})
        self.assertLess(time.time() - t, 1)

    def test_a_locked_file_in_plain_words(self):
        e = PermissionError(13, "Access is denied", self.path + ".tmp", 5, self.path)
        self.assertEqual(self.ns["plain_error"](e), "another program had .last-update-result.json open")
        self.assertEqual(self.ns["plain_error"](ValueError("odd")), "odd")


class Repair(unittest.TestCase):
    """repair_update() with every call to Claude Code stubbed: no update or install is ever run."""

    def setUp(self):
        self.ns = pyw("repair_update", "save_unlocked", "save_record", "vkey", *CONSTS)
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-repair-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.ns["UPDATE_RESULT"] = self.path = os.path.join(self.d, ".last-update-result.json")
        with open(self.path, "w") as f:
            f.write('{"outcome": "failed"}')
        self.ns["CLI"] = os.path.join(self.d, "claude.exe")
        self.calls = []
        self.ns["run_cli"] = lambda exe, *a, **k: self.calls.append(a)
        self.ns["newest_intact"] = lambda: (os.path.join(self.d, "2.1.358"), "2.1.358")
        self.ns["version_of"] = lambda exe: "2.1.358"

    def test_the_success_record_is_written_although_the_record_was_held(self):
        hold(self.path, 1.0)  # 2026-12-26: another program had it open; the old save_record() raised here
        good, msg = self.ns["repair_update"]({"version_from": "2.1.358", "version_to": None})
        self.assertTrue(good, msg)
        with open(self.path) as f:
            rec = json.load(f)
        self.assertEqual((rec["outcome"], rec["status"], rec["version_to"]), ("success", "success", "2.1.358"))
        self.assertFalse(os.path.exists(self.path + ".tmp"))
        self.assertEqual(self.calls, [("update",)])

    def test_every_failure_offers_the_script_only_after_try_again(self):
        self.ns["newest_intact"] = lambda: (None, None)
        good, none = self.ns["repair_update"]({})
        self.ns["newest_intact"] = lambda: (os.path.join(self.d, "2.1.358"), "2.1.358")
        self.ns["version_of"] = lambda exe: None
        self.ns["os"] = type("O", (), {"replace": staticmethod(lambda a, b: None), "path": os.path})
        good2, dead = self.ns["repair_update"]({})
        self.assertFalse(good or good2)
        for msg in (none, dead):
            self.assertNotIn("Reinstall it in PowerShell", msg)
            self.assertIn("If Try Again fails too, reinstall it in PowerShell: irm https://claude.ai/install.ps1 | iex", msg)
            self.assertLess(msg.index("Try Again"), msg.index("irm "))


class Stand:
    """A stand-in panel with the real watch_update(), failed_update(), retry_repair(), start_repair(), repair_view()."""


class Note(unittest.TestCase):
    def setUp(self):
        self.ns = pyw("save_unlocked", "plain_error", *CONSTS, cls_methods=(
            "watch_update", "failed_update", "retry_repair", "start_repair", "repair_view"))
        self.d = tempfile.mkdtemp(prefix="claude-plus-test-repair-")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.ns["UPDATE_RESULT"] = self.result = os.path.join(self.d, ".last-update-result.json")
        self.ns["STATE_DIR"] = os.path.join(self.d, "state")
        self.ns["UPDATE_SEEN"] = os.path.join(self.d, "state", "update.json")
        self.ns["CLI"] = os.path.join(self.d, "claude.exe")
        self.ns["version_of"] = lambda exe: "2.1.358"
        with open(self.result, "w") as f:
            json.dump({"outcome": "failed", "timestamp": "2026-12-26T08:06:00.000Z", "version_from": "2.1.358",
                       "version_to": None}, f)
        self.go, self.runs, self.answers = threading.Event(), [], []

        def repair(rec):
            self.runs.append(rec["timestamp"])
            self.go.wait(5)
            self.go.clear()
            a = self.answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        self.ns["repair_update"] = repair
        p = self.p = self.ns["Panel"]()
        p.error, p.repairing, p.update_note, p.update_retry, p.repair_asked, p.repaired, p.last_scan = (
            None, False, None, False, False, None, 1)

    def settle(self):
        self.go.set()
        for _ in range(200):
            if not self.p.repairing:
                return
            time.sleep(0.02)
        self.fail("the repair did not end")

    def view(self):
        return self.p.repair_view(time.time())

    def test_try_again_after_a_failure_then_success(self):
        p = self.p
        self.answers = [PermissionError(13, "Access is denied", self.result + ".tmp", 5, self.result)]
        p.watch_update()  # the automatic repair: words in the note, no button yet
        self.assertTrue(p.repairing)
        self.assertEqual(p.update_note, "Claude Code's last update failed; repairing it in the background.")
        self.assertIsNone(self.view())
        self.settle()
        self.assertEqual(p.update_note, "Could not repair Claude Code's failed update: another program had "
                         ".last-update-result.json open. Don't worry, Claude Code 2.1.358 still works. If Try Again "
                         "fails too, reinstall it in PowerShell: irm https://claude.ai/install.ps1 | iex")
        self.assertEqual(self.view(), {"button": "ready", "done": None, "n": None})
        p.watch_update()  # the next scan: the same failure, already handled, keeps its note and Try Again
        self.assertEqual(self.view()["button"], "ready")
        self.assertEqual(len(self.runs), 1)

        self.answers = [(False, "Claude Code could not update to 2.1.360; 2.1.358 still works and tries again by itself.")]
        self.assertEqual(p.retry_repair(), {"busy": True})
        self.assertEqual(self.view(), {"button": "busy", "done": None, "n": None})
        self.assertIn("Don't worry, your sessions keep running.", p.update_note)
        self.assertEqual(p.retry_repair(), {"busy": True})  # a second press starts nothing
        p.watch_update()  # nor does a scan meanwhile
        self.settle()
        self.assertEqual(len(self.runs), 2)
        self.assertEqual(p.update_note, "Claude Code could not update to 2.1.360; 2.1.358 still works and tries again by itself.")
        self.assertEqual(self.view()["button"], "ready")

        self.answers = [(True, "Repaired Claude Code's failed update: 2.1.358 runs.")]
        p.retry_repair()
        self.settle()
        self.assertIsNone(p.update_note)
        v = self.view()
        self.assertEqual((v["button"], v["done"]), (None, "Repaired Claude Code's failed update: 2.1.358 runs."))
        self.assertIsNone(p.repair_view(time.time() + 30))  # the success line is offered for 20 s
        with open(self.ns["UPDATE_SEEN"]) as f:
            self.assertTrue(json.load(f)["ok"])

    def test_words_saved_before_try_again_name_the_script_last(self):
        os.makedirs(self.ns["STATE_DIR"])
        with open(self.ns["UPDATE_SEEN"], "w") as f:  # as the panel saved it on 2026-12-26
            json.dump({"timestamp": "2026-12-26T08:06:00.000Z", "ok": False, "message": "Could not repair Claude "
                       "Code's failed update ([WinError 5] Access is denied). Reinstall it in PowerShell: irm "
                       "https://claude.ai/install.ps1 | iex"}, f)
        self.p.watch_update()
        self.assertFalse(self.p.repairing)
        self.assertEqual(self.p.update_note, "Could not repair Claude Code's failed update ([WinError 5] Access is "
                         "denied). If Try Again fails too, reinstall it in PowerShell: irm https://claude.ai/install.ps1 | iex")
        self.assertEqual(self.view()["button"], "ready")

    def test_try_again_when_the_failure_is_gone(self):
        with open(self.result, "w") as f:
            json.dump({"outcome": "success"}, f)
        self.p.update_note, self.p.update_retry = "old", True
        r = self.p.retry_repair()
        self.assertFalse(r["err"])
        self.assertIsNone(self.p.update_note)
        self.assertEqual(self.runs, [])

    def test_a_failed_read_of_the_sessions_hides_the_button(self):
        self.p.update_note, self.p.update_retry, self.p.error = "x", True, "Could not read the sessions."
        self.assertIsNone(self.view())


STUB = r"""<script>
window.calls = 0;
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  if (k === "repair_again") { window.calls++; return Promise.resolve({busy: true}); }
  return Promise.resolve(null);
}})};
</script>"""
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  await wait(50);
  dispatchEvent(new Event("pywebviewready"));
  const base = {sessions: [], scanned: true, dbl: 500, claude: null, strip: true, reply: true,
                limits: {five_hour: null, seven_day: null, hide5h: false}};
  const FAIL = "Could not repair Claude Code's failed update: another program had .last-update-result.json open. If Try Again fails too, reinstall it in PowerShell: irm https://claude.ai/install.ps1 | iex";
  const n = document.getElementById("note");
  const look = () => {
    const b = n.querySelector("button");
    return {text: n.firstChild ? n.firstChild.textContent : "", cls: n.className,
            btn: b && {label: b.textContent, aria: b.getAttribute("aria-disabled"), disabled: b.disabled,
                       busy: b.classList.contains("busy"), tip: b.dataset.full,
                       ring: getComputedStyle(b, "::before").animationName}};
  };
  const out = {};
  app.update(Object.assign({}, base, {error: "Claude Code's last update failed; repairing it in the background.", repair: null}));
  await wait(20); out.auto = look();
  app.update(Object.assign({}, base, {error: FAIL, repair: {button: "ready", done: null, n: null}}));
  await wait(20); out.failed = look();
  n.querySelector("button").click();
  out.pressed = look(); out.callsAfterPress = window.calls;
  n.querySelector("button").click();
  await wait(20); out.callsAfterSecond = window.calls;
  out.stalePush = (app.update(Object.assign({}, base, {error: FAIL, repair: {button: "ready", done: null, n: null}})), look());
  app.update(Object.assign({}, base, {error: "Repairing Claude Code's failed update in the background. Don't worry, your sessions keep running.", repair: {button: "busy", done: null, n: null}}));
  await wait(20); out.busy = look();
  app.update(Object.assign({}, base, {error: "Claude Code could not update to 2.1.360; 2.1.358 still works and tries again by itself.", repair: {button: "ready", done: null, n: null}}));
  await wait(20); out.again = look();
  n.querySelector("button").click();
  app.update(Object.assign({}, base, {error: null, repair: {button: null, done: "Repaired Claude Code's failed update: 2.1.358 runs.", n: 7}}));
  await wait(20); out.done = look();
  app.update(Object.assign({}, base, {error: null, repair: {button: null, done: "Repaired Claude Code's failed update: 2.1.358 runs.", n: 7}}));
  await wait(20); out.doneOnce = look();
  parent.document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(dock):
    with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + STUB.replace("<script>", "<script>window.DOCK = %s;" % json.dumps(dock)) + page[at:]
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    w, h = (280, 900) if dock == "right" else (1600, 300)
    page = ('<pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (w, h, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-repair-page-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=5000", "--dump-dom",
                            "--window-size=1700,1000", "--force-device-scale-factor=1", "file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    def check(self, o):
        self.assertIsNone(o["auto"]["btn"])  # the first, automatic repair: words alone
        self.assertEqual(o["auto"]["cls"], "warn")
        f = o["failed"]
        self.assertTrue(f["text"].startswith("Could not repair"))
        self.assertEqual((f["cls"], f["btn"]["label"], f["btn"]["aria"], f["btn"]["busy"]), ("warn", "Try Again", None, False))
        self.assertIn("No session is closed", f["btn"]["tip"])
        p = o["pressed"]["btn"]
        self.assertEqual((p["label"], p["aria"], p["disabled"], p["busy"]), ("Trying Again…", "true", False, True))
        self.assertEqual(p["ring"], "spin")
        self.assertEqual((o["callsAfterPress"], o["callsAfterSecond"]), (1, 1))  # no double start
        self.assertEqual(o["stalePush"]["btn"]["label"], "Trying Again…")  # an older push does not undo the press
        self.assertEqual(o["busy"]["btn"]["label"], "Trying Again…")
        self.assertIn("Don't worry", o["busy"]["text"])
        a = o["again"]
        self.assertEqual((a["text"][:28], a["btn"]["label"], a["btn"]["aria"]), ("Claude Code could not update", "Try Again", None))
        d = o["done"]
        self.assertEqual((d["text"], d["cls"], d["btn"]), ("Repaired Claude Code's failed update: 2.1.358 runs.", "", None))

    def test_right_dock(self):
        self.check(edge_page("right"))

    def test_top_dock(self):
        self.check(edge_page("top"))


if __name__ == "__main__":
    unittest.main()
