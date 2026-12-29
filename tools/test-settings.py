# Unit tests for Field Agents' settings view (the gear right of Status), its Python half in agent-panel.pyw:
#   - the rows: the cache warning's switch (on unless set to false, saved like the others, no task run); the Google Drive pause's switch and its idle delay, with the values in force, the default when unset or
#     not a positive number, and the switch blocked with its reason when Google Drive for desktop is not installed
#     (still able to turn off a pause that was turned on by hand);
#   - persistence: a change is written to claude-plus.local.json at once, beside the user's other keys, and read back
#     by a fresh start; a file that is not valid JSON is left alone and the change is refused with what to do;
#   - effect: turning the pause on or off runs drive-pause.py's `task` mode (the watcher task registered or removed),
#     and drive-pause.py itself then reads the new choice; nothing is saved for a value out of range;
#   - the installer never writes claude-plus.local.json, so a reinstall keeps the choice;
#   - Windows Terminal's warning before a long paste: a switch showing the value its (fake) settings file holds, which
#     writes that file and records the choice; a line without a switch when Windows Terminal is not installed or its
#     file cannot be read (the module itself: test-paste-warning.py);
#   - the trust prompt's switch: on by default (absent or anything but false), off saved and read back, its texts in
#     both states (the off text says folders already marked stay trusted); what it does at an open: test-trust.py;
#   - the size limits watch's switch: on by default, off saved and read back, its texts, turning it on wakes the watch
#     (the watch itself: test-limits.py);
#   - the child files switch: on by default, off saved and read back, its texts, and md-children.py reading the same
#     key (the hook itself: test-md-children.py);
#   - the hidden windows switch: on by default, off saved and read back, its texts, and hidden-windows.py reading the
#     same key (the hook itself: test-hidden-windows.py);
#   - the full path switch: the same, with full-path.py (the hook itself: test-full-path.py);
#   - Mark a Server Idle After: 15 min by default, 5 to 240 saved and read back, a value outside refused with the
#     reason and never clamped (nothing written), a stored value out of range read as the default.
# Run: python -I tools/test-settings.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are taken out by
# ast. Every path is on a temp folder; subprocess is a fake, so no scheduled task is made and Drive is never touched.
import ast, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest, winreg
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
NAMES = ("local", "save_local", "DRIVE_MINUTES", "MINUTES_MAX", "NO_DRIVE", "drive_pause_py", "drive_found",
         "idle_minutes", "settings_rows", "setting_rows", "COMMANDS", "drive_task", "set_setting", "ok", "err", "cache_warning_on", "keepalive_on",
         "NO_WT", "paste_warning_py", "paste_row", "trust_on", "credit_on", "limits_on", "spend_on", "children_on",
         "autostart_py", "autostart_row", "hidden_windows_on", "full_paths_on", "no_prompt_on", "signup_on", "signup_py", "signup_page", "signup_press", "account_rows",
         "SRV_IDLE", "SRV_IDLE_LOW", "srv_idle_minutes", "keepalive_max", "KEEPALIVE_MAX", "KEEPALIVE_MOST",
         "KEEPALIVE_MOST_HIGH", "times_most", "keep_hours", "NOTES", "NOTES_HINT", "notes_row", "notes_copy")

FAKE_DRIVE = """IDLE_MINUTES = 30
import os
def find_exe():
    flag = os.path.join(os.path.dirname(os.path.abspath(__file__)), "installed")
    return r"C:\\fake\\GoogleDriveFS.exe" if os.path.exists(flag) else None
"""


class Proc:
    """subprocess as the panel uses it: run() recorded, never started."""
    DEVNULL, SubprocessError = subprocess.DEVNULL, subprocess.SubprocessError

    def __init__(self):
        self.runs = []

    def run(self, args, **kw):
        self.runs.append((args, kw))
        return subprocess.CompletedProcess(args, 0, "", "")


class Thread:
    """threading.Thread that runs its target at once, so a test sees what it did."""

    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def panel(tmp, proc, signup=False):
    """The settings functions out of agent-panel.pyw, with claude-plus.local.json and drive-pause.py on `tmp`. The
    sign-up is on when the key is absent, so it is held off here (no Account rows, never a call to the server) unless
    signup is True (test-signup.py, which hands in its own module and stand-in server)."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NAMES for t in n.targets)]
    fake_threading = type("T", (), {"Thread": Thread, "Lock": threading.Lock})
    ns = {"os": os, "json": json, "sys": sys, "importlib": importlib, "subprocess": proc, "threading": fake_threading,
          "LOCAL": os.path.join(tmp, "claude-plus.local.json"), "DRIVE_PY": (os.path.join(tmp, "drive-pause.py"),),
          "PASTE_PY": (os.path.join(ROOT, "paste_warning.py"),),
          "AUTOSTART_PY": (os.path.join(ROOT, "agent-panel-autostart.py"),),
          "INSTALLED_PANEL": os.path.join(tmp, ".claude", "agent-panel.pyw"),
          "SIGNUP_PY": os.path.join(ROOT, "agent-panel-signup.py"),
          "CREATE_NO_WINDOW": 0x08000000, "task_lock": threading.Lock(), "limits_wake": threading.Event(),
          # local()'s kept read, looked at each call: these tests rewrite the file and read it back at once
          "time": __import__("time"), "copy": __import__("copy"), "_local_read": [None, None, 0.0], "LOCAL_CHECK": 0}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    load = ns["autostart_py"]
    ns["autostart_py"] = lambda: on_test_key(load())  # never the account's real Run key
    if not signup:
        ns["signup_on"] = lambda: False
    return ns


TEST_KEY = r"Software\claude-plus-test-autostart-%d" % os.getpid()  # a throwaway key under HKCU


def on_test_key(mod):
    mod.KEY = TEST_KEY
    return mod


def drop_test_key():
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    except FileNotFoundError:
        pass


def run_value():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as k:
            return winreg.QueryValueEx(k, "ClaudePlusFA agent panel")[0]
    except FileNotFoundError:
        return None


def real_drive_pause(local):
    """The real drive-pause.py, reading `local` as its claude-plus.local.json."""
    spec = importlib.util.spec_from_file_location("drive_pause_real", os.path.join(ROOT, "drive-pause.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.LOCAL = local
    return m


class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-settings-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(drop_test_key)
        # Windows Terminal's settings files and claude-plus's record looked for on the temp folder only
        env = mock.patch.dict(os.environ, {"USERPROFILE": self.tmp, "HOME": self.tmp,
                                           "SCOOP": os.path.join(self.tmp, "scoop"),
                                           "LOCALAPPDATA": os.path.join(self.tmp, "local")})
        env.start()
        self.addCleanup(env.stop)
        with open(os.path.join(self.tmp, "drive-pause.py"), "w", encoding="utf-8") as f:
            f.write(FAKE_DRIVE)
        self.proc = Proc()
        self.p = panel(self.tmp, self.proc)
        self.local = self.p["LOCAL"]

    def installed(self, on=True):
        flag = os.path.join(self.tmp, "installed")
        if on:
            open(flag, "w").close()
        elif os.path.exists(flag):
            os.remove(flag)

    def write_local(self, obj_or_text):
        with open(self.local, "w", encoding="utf-8") as f:
            f.write(obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text))

    def read_local(self):
        with open(self.local, encoding="utf-8") as f:
            return json.load(f)

    def rows(self):
        return {r["key"]: r for r in self.p["settings_rows"]()}

    # ----- the rows -----
    def test_default_is_off_with_30_minutes(self):
        self.installed()
        r = self.rows()
        self.assertEqual(list(r), ["cmd:/save-context-fa", "cmd:/opus-lead-fa",
                                  "autostart", "cache_warning", "keepalive", "keepalive_max", "drive_pause", "drive_idle_minutes",
                                  "paste_warning", "trust_folders", "work_on_api_credit", "spend_section", "limits_watch",
                                  "child_files", "hidden_windows", "full_paths", "no_prompt", "servers_idle_minutes",
                                  "page_notes"])
        self.assertIs(r["drive_pause"]["value"], False)
        self.assertEqual(r["drive_pause"]["kind"], "switch")
        self.assertIsNone(r["drive_pause"]["blocked"])
        self.assertEqual(r["drive_idle_minutes"]["value"], 30)
        self.assertEqual(r["drive_idle_minutes"]["default"], 30)
        self.assertEqual(r["drive_idle_minutes"]["kind"], "minutes")
        self.assertFalse(os.path.exists(self.local), "showing the rows writes nothing")

    def test_commands_come_first_as_plain_text(self):
        """The commands that come with claude-plus: one row each, its name as typed and one line, no control."""
        self.installed()
        cmds = [r for r in self.p["settings_rows"]() if r["kind"] == "command"]
        self.assertEqual([r["label"] for r in cmds], ["/save-context-fa", "/opus-lead-fa"])
        for r in cmds:
            self.assertTrue(r["hint"] and len(r["hint"].splitlines()) == 1, r)
            self.assertNotIn("value", r)
        with open(os.path.join(ROOT, "agent-panel-update.py"), encoding="utf-8") as f:
            shipped = f.read()
        for r in cmds:  # each names a skill claude-plus ships
            self.assertIn('".claude/skills/%s", "skill")' % r["label"][1:], shipped)

    def test_rows_show_the_values_in_force(self):
        self.installed()
        self.write_local({"drive_pause": True, "drive_idle_minutes": 45, "rule": "keep"})
        r = self.rows()
        self.assertIs(r["drive_pause"]["value"], True)
        self.assertEqual(r["drive_idle_minutes"]["value"], 45)
        self.assertIn("Turns it off", r["drive_pause"]["tip"])

    def test_bad_minutes_read_as_the_default(self):
        self.installed()
        for bad in (0, -5, "45", True, None, [1]):
            self.write_local({"drive_idle_minutes": bad})
            self.assertEqual(self.rows()["drive_idle_minutes"]["value"], 30, bad)

    def test_no_drive_blocks_both_rows_with_the_reason(self):
        self.installed(False)
        r = self.rows()
        self.assertEqual(r["drive_pause"]["blocked"], self.p["NO_DRIVE"])
        self.assertEqual(r["drive_idle_minutes"]["blocked"], self.p["NO_DRIVE"])
        out = self.p["set_setting"]("drive_pause", True)
        self.assertTrue(out["err"])
        self.assertFalse(os.path.exists(self.local), "a refused change writes nothing")
        self.assertEqual(self.proc.runs, [])

    def test_no_drive_but_on_by_hand_can_still_be_turned_off(self):
        self.installed(False)
        self.write_local({"drive_pause": True})
        r = self.rows()["drive_pause"]
        self.assertIsNone(r["blocked"])
        self.assertEqual(r["why"], self.p["NO_DRIVE"])
        out = self.p["set_setting"]("drive_pause", False)
        self.assertFalse(out["err"])
        self.assertIs(self.read_local()["drive_pause"], False)

    # ----- the cache warning's switch -----
    def test_cache_warning_is_on_by_default(self):
        r = self.rows()["cache_warning"]
        self.assertEqual(r["kind"], "switch")
        self.assertIs(r["value"], True)
        self.assertIsNone(r["blocked"], "it needs nothing installed")
        self.assertIn("Turns it off", r["tip"])
        self.assertFalse(os.path.exists(self.local), "showing the rows writes nothing")
        for v in (None, 0, "no", True):  # only false turns it off
            self.write_local({"cache_warning": v})
            self.assertIs(self.rows()["cache_warning"]["value"], True, v)

    def test_cache_warning_off_is_saved_and_survives_a_restart(self):
        self.write_local({"rule": "keep"})
        out = self.p["set_setting"]("cache_warning", False)
        self.assertFalse(out["err"], out)
        self.assertEqual(self.read_local(), {"rule": "keep", "cache_warning": False})
        self.assertIs(self.p["cache_warning_on"](), False)
        again = panel(self.tmp, Proc())
        self.assertIs({r["key"]: r for r in again["settings_rows"]()}["cache_warning"]["value"], False)
        self.assertIn("Turns it on", self.rows()["cache_warning"]["tip"])
        out = self.p["set_setting"]("cache_warning", True)
        self.assertFalse(out["err"], out)
        self.assertIs(self.p["cache_warning_on"](), True)
        self.assertEqual(self.proc.runs, [], "no task: the panel reads the switch on every pass")

    def test_cache_warning_wrong_type_or_bad_file_is_refused(self):
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("cache_warning", bad)["err"], bad)
        self.assertFalse(os.path.exists(self.local))
        self.write_local("{not json")
        self.assertTrue(self.p["set_setting"]("cache_warning", False)["err"])
        self.assertIs(self.p["cache_warning_on"](), True, "an unreadable file leaves the default")

    # ----- persistence -----
    def test_switch_on_is_saved_beside_other_keys_and_survives_a_restart(self):
        self.installed()
        self.write_local({"rule": "C:/somewhere/CLAUDE.md", "paste_keys": False})
        out = self.p["set_setting"]("drive_pause", True)
        self.assertFalse(out["err"], out)
        self.assertIn("30 min", out["t"])
        self.assertEqual(self.read_local(), {"rule": "C:/somewhere/CLAUDE.md", "paste_keys": False, "drive_pause": True})
        self.assertIs({r["key"]: r for r in out["rows"]}["drive_pause"]["value"], True)
        # a fresh panel (a restart) reads the same choice
        again = panel(self.tmp, Proc())
        self.assertIs({r["key"]: r for r in again["settings_rows"]()}["drive_pause"]["value"], True)

    def test_minutes_saved_and_read_back(self):
        self.installed()
        out = self.p["set_setting"]("drive_idle_minutes", 45)
        self.assertFalse(out["err"], out)
        self.assertEqual(self.read_local(), {"drive_idle_minutes": 45})
        self.assertEqual(self.rows()["drive_idle_minutes"]["value"], 45)
        self.assertEqual(self.proc.runs, [], "the delay needs no task change: drive-pause.py reads it every run")

    def test_minutes_out_of_range_are_refused(self):
        self.installed()
        for bad in (0, -1, 1000, 4.5, "45", True, None):
            out = self.p["set_setting"]("drive_idle_minutes", bad)
            self.assertTrue(out["err"], bad)
        self.assertFalse(os.path.exists(self.local))
        self.assertFalse(self.p["set_setting"]("drive_idle_minutes", 999)["err"])
        self.assertFalse(self.p["set_setting"]("drive_idle_minutes", 1)["err"])

    def test_page_notes_row(self):
        """Page Notes (trial): a line with the reason while its module is not loaded; the bookmark row (the link's
        line, both Copy buttons' tooltips) once it is, with the reason it is not serving under it; Copy and Copy for
        the Console put the line or the script through the one clipboard writer and say what to do next."""
        self.installed()
        notes = self.p["NOTES"]
        notes.update(mod=None, srv=None, why=None)
        r = self.rows()["page_notes"]
        self.assertEqual((r["kind"], r["label"]), ("note", "Page Notes"))
        self.assertIn("Restart Field Agents", r["why"])
        spec = importlib.util.spec_from_file_location("agent_panel_notes", os.path.join(ROOT, "agent-panel-notes.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        notes.update(mod=mod, why=None)
        self.addCleanup(notes.update, mod=None, srv=None, why=None)
        r = self.rows()["page_notes"]
        self.assertEqual(r["kind"], "bookmark")
        self.assertEqual(r["line"], mod.bookmark())
        self.assertIsNone(r["why"])
        self.assertTrue(r["tip"] and r["ctip"])
        notes["why"] = "Page Notes could not start: port 47615 on this computer is taken by another program (10048)."
        self.assertEqual(self.rows()["page_notes"]["why"], notes["why"])
        got = []
        out = self.p["notes_copy"]("bookmark", lambda t: got.append(t) or True)
        self.assertFalse(out["err"]); self.assertIn("paste this as its URL", out["t"])
        out = self.p["notes_copy"]("console", lambda t: got.append(t) or True)
        self.assertFalse(out["err"]); self.assertIn("allow pasting", out["t"])
        self.assertEqual(got, [mod.bookmark(), mod.console_text()])
        self.assertTrue(self.p["notes_copy"]("bookmark", lambda t: False)["err"])
        self.assertTrue(self.p["notes_copy"]("other", lambda t: True)["err"])
        self.assertFalse(os.path.exists(self.local), "showing the row and copying write nothing")

    def test_servers_idle_minutes(self):
        """Mark a Server Idle After: a minutes row, 15 by default, 5 to 240; outside is refused, never clamped."""
        self.installed()
        r = self.rows()["servers_idle_minutes"]
        self.assertEqual((r["kind"], r["label"], r["value"], r["default"], r["min"], r["max"]),
                         ("minutes", "Mark a Server Idle After", 15, 15, 5, 240))
        self.assertIn("once a minute", r["low"])
        for good in (5, 30, 240):
            out = self.p["set_setting"]("servers_idle_minutes", good)
            self.assertFalse(out["err"], out)
            self.assertIn("%d min" % good, out["t"])
            self.assertEqual(self.read_local(), {"servers_idle_minutes": good})
            self.assertEqual({x["key"]: x for x in out["rows"]}["servers_idle_minutes"]["value"], good)
        for bad, why in ((4, "5 min at least"), (0, "5 min at least"), (241, "240 min at most"), (999, "240 min at most"),
                         (4.5, "whole number"), ("15", "whole number"), (True, "whole number"), (None, "whole number")):
            out = self.p["set_setting"]("servers_idle_minutes", bad)
            self.assertTrue(out["err"], bad)
            self.assertIn(why, out["t"], bad)
            self.assertEqual(self.read_local(), {"servers_idle_minutes": 240}, "refused, not clamped: %r" % (bad,))
        self.assertIn("once a minute", self.p["set_setting"]("servers_idle_minutes", 3)["t"])
        for stored in (4, 241, "30", True, 12.5, None):
            self.write_local({"servers_idle_minutes": stored})
            self.assertEqual(self.p["srv_idle_minutes"](), 15, stored)

    def test_keepalive_max(self):
        """Most Keep-Alives per Idle Session: a count row (no unit), 3 by default, 1 to 10; outside is refused with
        the reason, never clamped; the keep-alive switch's words quote the number in force."""
        self.installed()
        r = self.rows()["keepalive_max"]
        self.assertEqual((r["kind"], r["unit"], r["label"], r["value"], r["default"], r["min"], r["max"]),
                         ("minutes", "", "Most Keep-Alives per Idle Session", 3, 3, 1, 10))
        self.assertIn("until your next prompt", r["hint"])
        self.assertIn("From 1 to 10.", r["hint"])
        self.assertIn("re-read", r["high"])
        self.assertIn("3 times at most until your next prompt", self.rows()["keepalive"]["hint"])
        for good, said in ((1, "1 keep-alive at most"), (5, "5 keep-alives at most"), (10, "10 keep-alives at most")):
            out = self.p["set_setting"]("keepalive_max", good)
            self.assertFalse(out["err"], out)
            self.assertIn(said, out["t"])
            self.assertEqual(self.read_local(), {"keepalive_max": good})
            self.assertEqual({x["key"]: x for x in out["rows"]}["keepalive_max"]["value"], good)
            self.assertEqual(self.p["keepalive_max"](), good)
        self.assertIn("10 times at most until your next prompt", self.rows()["keepalive"]["hint"])
        for bad, why in ((0, "1 at least"), (11, "10 at most"), (99, "re-read"), (2.5, "whole number"),
                         ("3", "whole number"), (True, "whole number"), (None, "whole number")):
            out = self.p["set_setting"]("keepalive_max", bad)
            self.assertTrue(out["err"], bad)
            self.assertIn(why, out["t"], bad)
            self.assertEqual(self.read_local(), {"keepalive_max": 10}, "refused, not clamped: %r" % (bad,))
        self.assertIn("turn off Keep Idle Sessions' Cache Alive", self.p["set_setting"]("keepalive_max", 0)["t"])
        for stored in (0, 11, "5", True, 4.0, None):
            self.write_local({"keepalive_max": stored})
            self.assertEqual(self.p["keepalive_max"](), 3, stored)
        self.assertEqual((self.p["keep_hours"](1), self.p["keep_hours"](3), self.p["keep_hours"](6)),
                         ("50 min", "2 h 30 min", "5 h"))

    def test_invalid_json_is_left_alone(self):
        self.installed()
        self.write_local("{not json")
        out = self.p["set_setting"]("drive_pause", True)
        self.assertTrue(out["err"])
        self.assertIn("not valid JSON", out["t"])
        with open(self.local, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{not json")
        self.assertEqual(self.proc.runs, [])

    def test_unknown_key_and_wrong_type_are_refused(self):
        self.installed()
        self.assertTrue(self.p["set_setting"]("nope", 1)["err"])
        self.assertTrue(self.p["set_setting"]("drive_pause", 1)["err"])
        self.assertFalse(os.path.exists(self.local))

    # ----- effect -----
    def test_switch_runs_the_task_mode_of_drive_pause(self):
        self.installed()
        self.p["set_setting"]("drive_pause", True)
        self.p["set_setting"]("drive_pause", False)
        self.assertEqual(len(self.proc.runs), 2)
        for args, kw in self.proc.runs:
            self.assertEqual(args, [sys.executable, os.path.join(self.tmp, "drive-pause.py"), "task"])
            self.assertEqual(kw.get("creationflags"), 0x08000000, "no console window")
            self.assertEqual(kw.get("stdin"), subprocess.DEVNULL)

    def test_drive_pause_reads_the_choice_and_its_task_mode_follows_it(self):
        self.installed()
        self.p["set_setting"]("drive_pause", True)
        self.p["set_setting"]("drive_idle_minutes", 12)
        dp = real_drive_pause(self.local)
        self.assertEqual(dp.settings(), (True, 12 * 60))
        did = []
        dp.register_task = lambda: did.append("register") or True
        dp.remove_task = lambda: did.append("remove") or True
        dp.find_exe = lambda: r"C:\fake\GoogleDriveFS.exe"
        dp.print = lambda *a, **k: None
        dp.main(["drive-pause.py", "task"])
        self.p["set_setting"]("drive_pause", False)
        self.assertEqual(dp.settings(), (False, 12 * 60))
        dp.main(["drive-pause.py", "task"])
        self.assertEqual(did, ["register", "remove"])

    # ----- Windows Terminal's warning before a long paste -----
    def terminal(self, text):
        d = os.path.join(self.tmp, "local", "Packages", "Microsoft.WindowsTerminal_8wekyb3d8bbwe", "LocalState")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "settings.json")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def test_paste_row_without_windows_terminal_is_a_line_not_a_switch(self):
        r = self.rows()["paste_warning"]
        self.assertEqual(r["kind"], "note")
        self.assertEqual(r["why"], self.p["NO_WT"])
        self.assertEqual(r["label"], "Warn before a Long Paste in Windows Terminal")
        out = self.p["set_setting"]("paste_warning", False)
        self.assertTrue(out["err"])
        self.assertEqual(out["t"], self.p["NO_WT"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, ".claude", "state", "large-paste.json")))

    def test_paste_row_shows_the_file_and_the_switch_writes_it(self):
        text = '{\n    // mine\n    "warning.largePaste": true,\n    "copyOnSelect": true\n}\n'
        path = self.terminal(text)
        r = self.rows()["paste_warning"]
        self.assertEqual(r["kind"], "switch")
        self.assertIs(r["value"], True)
        self.assertIn("Turns it off", r["tip"])
        out = self.p["set_setting"]("paste_warning", False)
        self.assertFalse(out["err"])
        self.assertIs(self.rows()["paste_warning"]["value"], False)
        with open(path, encoding="utf-8", newline="") as f:
            self.assertEqual(f.read(), text.replace("true,", "false,", 1))
        with open(os.path.join(self.tmp, ".claude", "state", "large-paste.json"), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual([v["by"] for v in rec.values()], ["you"])
        self.assertFalse(os.path.exists(self.local), "the choice lives in Windows Terminal's file, not ours")
        out = self.p["set_setting"]("paste_warning", True)
        self.assertFalse(out["err"])
        self.assertIs(self.rows()["paste_warning"]["value"], True)
        self.assertTrue(self.p["set_setting"]("paste_warning", "no")["err"])

    def test_paste_row_with_an_unreadable_file_says_so(self):
        self.terminal('{ "warning.largePaste": tru')
        r = self.rows()["paste_warning"]
        self.assertEqual(r["kind"], "note")
        self.assertIn("cannot be read", r["why"])

    # ----- the trust prompt's switch -----
    def test_trust_switch_is_on_by_default(self):
        r = self.rows()["trust_folders"]
        self.assertEqual(r["kind"], "switch")
        self.assertIs(r["value"], True)
        self.assertIsNone(r["blocked"])
        self.assertEqual(r["label"], "Open Sessions without the Trust Prompt")
        self.assertEqual(r["hint"], "Marks each folder Field Agents opens a session in as trusted in Claude Code, so "
                                    "Claude Code does not ask “Do you trust the files in this folder?”.")
        self.assertEqual(r["tip"], "Turns it off. No folder is marked any more; folders already marked stay trusted.")
        self.assertFalse(os.path.exists(self.local), "showing the rows writes nothing")
        for v in (None, 0, "no", True):  # an existing install without the key, or anything but false: on
            self.write_local({"trust_folders": v})
            self.assertIs(self.rows()["trust_folders"]["value"], True, v)
            self.assertIs(self.p["trust_on"](), True, v)

    def test_trust_switch_off_and_on_again(self):
        self.write_local({"rule": "keep"})
        out = self.p["set_setting"]("trust_folders", False)
        self.assertFalse(out["err"], out)
        self.assertEqual(out["t"], "Off. No folder is marked any more; folders already marked stay trusted.")
        self.assertEqual(self.read_local(), {"rule": "keep", "trust_folders": False})
        self.assertIs(self.p["trust_on"](), False)
        again = panel(self.tmp, Proc())
        r = {r["key"]: r for r in again["settings_rows"]()}["trust_folders"]
        self.assertIs(r["value"], False)
        self.assertEqual(r["tip"], "Turns it on. The next session Field Agents opens marks its folder as trusted.")
        out = self.p["set_setting"]("trust_folders", True)
        self.assertFalse(out["err"], out)
        self.assertEqual(out["t"], "On. Each folder Field Agents opens a session in is marked as trusted.")
        self.assertIs(self.p["trust_on"](), True)
        self.assertEqual(self.proc.runs, [], "no task: the panel reads the switch at every open")
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("trust_folders", bad)["err"], bad)
        self.write_local("{not json")
        self.assertTrue(self.p["set_setting"]("trust_folders", False)["err"])
        self.assertIs(self.p["trust_on"](), True, "an unreadable file leaves the default")

    def test_limits_watch_switch(self):
        r = self.rows()["limits_watch"]
        self.assertEqual((r["kind"], r["value"], r["blocked"]), ("switch", True, None))
        self.assertEqual(r["label"], "Watch Claude Code's Size Limits")
        self.assertIn("Once a week, and after Claude Code updates", r["hint"])
        self.assertIn("the memory.md budget follows Read's limit", r["hint"])
        self.assertEqual(r["tip"], "Turns it off. No checks and no line; the memory.md budget keeps the last limits found.")
        self.assertFalse(os.path.exists(self.local), "showing the rows writes nothing")
        self.write_local({"rule": "keep"})
        out = self.p["set_setting"]("limits_watch", False)
        self.assertEqual((out["err"], out["t"]), (False, "Off. No checks and no line; the memory.md budget keeps the last limits found."))
        self.assertEqual(self.read_local(), {"rule": "keep", "limits_watch": False})
        self.assertFalse(self.p["limits_wake"].is_set())
        again = panel(self.tmp, Proc())
        r = {r["key"]: r for r in again["settings_rows"]()}["limits_watch"]
        self.assertIs(r["value"], False)
        self.assertEqual(r["tip"], "Turns it on. Checks now if a week has passed, then once a week.")
        out = self.p["set_setting"]("limits_watch", True)
        self.assertEqual((out["err"], out["t"]), (False, "On. Claude Code's size limits are checked once a week and after it updates."))
        self.assertTrue(self.p["limits_wake"].is_set(), "turned on: the watch looks at once")
        self.assertIs(self.p["limits_on"](), True)
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("limits_watch", bad)["err"], bad)

    def test_hidden_windows_switch(self):
        r = self.rows()["hidden_windows"]
        self.assertEqual((r["kind"], r["value"], r["label"]),
                         ("switch", True, "Keep Claude's Local Commands From Opening Windows"))
        self.assertEqual(r["hint"], "Asks Claude to start servers and scripts hidden so no window piles up in the taskbar.")
        self.assertTrue(r["tip"].startswith("Turns it off."))
        self.write_local({"rule": "keep"})
        self.assertFalse(self.p["set_setting"]("hidden_windows", False)["err"])
        self.assertEqual(self.read_local(), {"rule": "keep", "hidden_windows": False})
        spec = importlib.util.spec_from_file_location("hidden_windows_real", os.path.join(ROOT, "hidden-windows.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        hook.CONFIG = self.local
        self.assertFalse(hook.is_on())
        r = {r["key"]: r for r in panel(self.tmp, self.proc)["settings_rows"]()}["hidden_windows"]
        self.assertEqual((r["value"], r["tip"].startswith("Turns it on.")), (False, True))
        self.assertFalse(self.p["set_setting"]("hidden_windows", True)["err"])
        self.assertTrue(hook.is_on())
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("hidden_windows", bad)["err"], bad)

    def test_full_paths_switch(self):
        r = self.rows()["full_paths"]
        self.assertEqual((r["kind"], r["value"], r["label"]),
                         ("switch", True, "Avoid Claude Code's Question about “..” Paths"))
        self.assertTrue(r["tip"].startswith("Turns it off."))
        self.write_local({"rule": "keep"})
        self.assertFalse(self.p["set_setting"]("full_paths", False)["err"])
        self.assertEqual(self.read_local(), {"rule": "keep", "full_paths": False})
        spec = importlib.util.spec_from_file_location("full_path_real", os.path.join(ROOT, "full-path.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        hook.CONFIG = self.local
        self.assertFalse(hook.is_on())
        r = {r["key"]: r for r in panel(self.tmp, self.proc)["settings_rows"]()}["full_paths"]
        self.assertEqual((r["value"], r["tip"].startswith("Turns it on.")), (False, True))
        self.assertFalse(self.p["set_setting"]("full_paths", True)["err"])
        self.assertTrue(hook.is_on())
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("full_paths", bad)["err"], bad)

    def test_no_prompt_switch(self):
        r = self.rows()["no_prompt"]
        self.assertEqual((r["kind"], r["value"], r["label"]),
                         ("switch", True, "Avoid Claude Code's Safety Check Questions"))
        self.assertTrue(r["tip"].startswith("Turns it off."))
        self.write_local({"rule": "keep"})
        self.assertFalse(self.p["set_setting"]("no_prompt", False)["err"])
        self.assertEqual(self.read_local(), {"rule": "keep", "no_prompt": False})
        spec = importlib.util.spec_from_file_location("no_prompt_real", os.path.join(ROOT, "no-prompt.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        hook.CONFIG = self.local
        self.assertFalse(hook.is_on())
        r = {r["key"]: r for r in panel(self.tmp, self.proc)["settings_rows"]()}["no_prompt"]
        self.assertEqual((r["value"], r["tip"].startswith("Turns it on.")), (False, True))
        self.assertFalse(self.p["set_setting"]("no_prompt", True)["err"])
        self.assertTrue(hook.is_on())
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("no_prompt", bad)["err"], bad)

    def test_child_files_switch(self):
        r = self.rows()["child_files"]
        self.assertEqual((r["kind"], r["value"], r["blocked"]), ("switch", True, None))
        self.assertEqual(r["label"], "Tell Claude About a Doc's Child Files")
        self.assertIn("name that file on their first line (Parent:)", r["hint"])
        self.assertEqual(r["tip"], "Turns it off. Claude is not told about child files.")
        self.assertFalse(os.path.exists(self.local), "showing the rows writes nothing")
        self.write_local({"rule": "keep"})
        out = self.p["set_setting"]("child_files", False)
        self.assertEqual((out["err"], out["t"]), (False, "Off. Claude is not told about child files."))
        self.assertEqual(self.read_local(), {"rule": "keep", "child_files": False})
        spec = importlib.util.spec_from_file_location("md_children_real", os.path.join(ROOT, "md-children.py"))
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        hook.CONFIG = self.local
        self.assertIs(hook.is_on(), False, "the hook reads the switch's key")
        again = panel(self.tmp, Proc())
        r = {r["key"]: r for r in again["settings_rows"]()}["child_files"]
        self.assertIs(r["value"], False)
        self.assertEqual(r["tip"], "Turns it on. Claude is told a doc's child files the first time it reads it in a session.")
        out = self.p["set_setting"]("child_files", True)
        self.assertEqual((out["err"], out["t"]),
                         (False, "On. Claude is told a doc's child files the first time it reads it in a session."))
        self.assertIs(hook.is_on(), True)
        for bad in (1, "off", None):
            self.assertTrue(self.p["set_setting"]("child_files", bad)["err"], bad)

    # ----- the sign-in switch -----
    def test_autostart_switch_follows_the_registry(self):
        r = self.rows()["autostart"]
        self.assertEqual((r["kind"], r["label"], r["value"]), ("switch", "Start Field Agents When Windows Starts", False))
        self.assertEqual(r["hint"], "Adds or removes the sign-in entry for the current user.")
        self.assertIsNone(run_value(), "showing the rows writes nothing")
        self.write_local({"rule": "keep"})
        out = self.p["set_setting"]("autostart", True)
        self.assertFalse(out["err"], out)
        self.assertEqual(self.read_local(), {"rule": "keep", "autostart": True})
        self.assertEqual(run_value(), '"%s" "%s"' % (os.path.join(os.path.dirname(sys.executable), "pythonw.exe"),
                                                    self.p["INSTALLED_PANEL"]))
        self.assertIs(self.rows()["autostart"]["value"], True)
        out = self.p["set_setting"]("autostart", False)
        self.assertFalse(out["err"], out)
        self.assertIsNone(run_value())
        self.assertIs(self.read_local()["autostart"], False)
        self.assertFalse(self.p["set_setting"]("autostart", False)["err"], "a missing value is fine")
        # removed by someone else while the key says on: shown off, and not written back by looking
        self.write_local({"autostart": True})
        self.assertIs(self.rows()["autostart"]["value"], False)
        self.assertIsNone(run_value())

    def test_autostart_refused_by_windows_changes_nothing(self):
        mod = self.p["autostart_py"]()
        mod.write = mock.Mock(side_effect=PermissionError(13, "Access is denied"))
        self.p["autostart_py"] = lambda: mod
        self.write_local({"autostart": False})
        out = self.p["set_setting"]("autostart", True)
        self.assertTrue(out["err"])
        self.assertIn("Access is denied", out["t"])
        self.assertIs(self.read_local()["autostart"], False)
        self.assertIs({r["key"]: r for r in out["rows"]}["autostart"]["value"], False)

    def test_install_honours_the_choice(self):
        spec = importlib.util.spec_from_file_location("install_real", os.path.join(ROOT, "install.py"))
        inst = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inst)
        inst.CLAUDE_DIR, inst.PANEL = self.tmp, self.p["INSTALLED_PANEL"]
        said = []
        inst.print = said.append
        mod = on_test_key(inst.autostart())
        self.write_local({"autostart": False})
        inst.sign_in_entry(mod)
        self.assertIsNone(run_value())
        self.assertEqual(said[-1], "skip    Field Agents sign-in entry (turned off in Settings)")
        for choice in ({}, {"autostart": True}):  # absent: on
            drop_test_key()
            self.write_local(choice)
            inst.sign_in_entry(mod)
            self.assertIn(inst.PANEL, run_value(), choice)
            self.assertTrue(said[-1].startswith("ok      Field Agents starts at sign-in"))
        os.remove(self.local)  # a first install
        drop_test_key()
        inst.sign_in_entry(mod)
        self.assertIn(inst.PANEL, run_value())

    def test_installer_never_writes_the_local_settings(self):
        for name in ("install.py", "uninstall.py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                src = f.read()
            for line in src.splitlines():
                if "local.json" in line:
                    self.assertNotRegex(line, r"open\(.*['\"]w['\"]|os\.remove|unlink", name + ": " + line)


if __name__ == "__main__":
    unittest.main(verbosity=1)
