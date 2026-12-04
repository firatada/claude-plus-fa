# Unit tests for paste_warning.py: Windows Terminal's warning before a paste over 5 KiB, turned off once, then the
# person's choice. Every settings file here is made up, on a temp folder with the claude-plus-test- prefix; the
# environment (USERPROFILE, HOME, LOCALAPPDATA, SCOOP) points there too, so no real Windows Terminal file and no
# real record is ever read or written.
#   - the edit: JSON with comments, trailing commas, CRLF and a BOM; the key missing (one line added, every other
#     byte kept), present true or false, under its older name ("largePasteWarning"), both names, a nested copy;
#   - the one-time default: a backup once, recorded per file, a file already off recorded and not written, never
#     repeated after the person turned the warning back on (by hand in the file, or through choose());
#   - status(): no Windows Terminal, mixed files, an unreadable file;
#   - install.py's terminal_paste() on a fake home, and uninstall.py leaving the choice and the record as they are.
# Run: python -I tools/test-paste-warning.py
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))

JSONC = """{
    "$help": "https://aka.ms/terminal-documentation",
    // the person's own comment, kept
    "copyOnSelect": true, /* inline */
    "profiles":
    {
        "defaults": { "warning.largePaste": true },
        "list": [ { "name": "x, y: {z}" }, ],
    },
    "theme": "dark",
}
"""


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PasteWarning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-paste-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"USERPROFILE": self.tmp, "HOME": self.tmp,
                                           "LOCALAPPDATA": os.path.join(self.tmp, "local"),
                                           "SCOOP": os.path.join(self.tmp, "scoop")})
        env.start()
        self.addCleanup(env.stop)
        self.pw = load("paste_warning_test", os.path.join(ROOT, "paste_warning.py"))
        self.state = os.path.join(self.tmp, ".claude", "state", "large-paste.json")
        self.assertTrue(self.pw.STATE.startswith(self.tmp), "the record is on the temp folder")
        self.n = 0

    def file(self, text, where="stable", raw=None):
        sub = {"stable": ("local", "Packages", "Microsoft.WindowsTerminal_8wekyb3d8bbwe", "LocalState"),
               "preview": ("local", "Packages", "Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe", "LocalState"),
               "unpackaged": ("local", "Microsoft", "Windows Terminal")}[where]
        d = os.path.join(self.tmp, *sub)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "settings.json")
        with open(path, "wb") as f:
            f.write(raw if raw is not None else text.encode("utf-8"))
        return path

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def parses(self, path):
        """The file still reads as one object, and its root members as a dict (comments skipped)."""
        text = self.read(path).decode("utf-8")
        ms = self.pw.C.members(text)[0]
        return {m["key"]: text[m["vs"]:m["ve"]] for m in ms}

    def default(self, paths=None):
        return self.pw.apply_default(paths, state=self.state)

    # ----- the edit -----
    def test_missing_key_adds_one_line_and_keeps_every_other_byte(self):
        path = self.file(JSONC)
        lines = self.default()
        self.assertIn("turned off", lines[0])
        got = self.read(path).decode("utf-8")
        self.assertEqual(got, JSONC.replace("{\n", '{\n    "warning.largePaste": false,\n', 1))
        self.assertEqual(self.parses(path)["warning.largePaste"], "false")
        self.assertEqual(self.read(path + self.pw.BACKUP), JSONC.encode("utf-8"), "the backup is the file before")
        self.assertIn('"defaults": { "warning.largePaste": true }', got, "a nested copy is not the root's")

    def test_present_true_is_set_in_place(self):
        text = JSONC.replace('"theme": "dark",', '"warning.largePaste": true, // asks\n    "theme": "dark",')
        path = self.file(text)
        self.default()
        self.assertEqual(self.read(path).decode("utf-8"), text.replace('"warning.largePaste": true, // asks',
                                                                       '"warning.largePaste": false, // asks'))

    def test_present_false_is_recorded_and_not_written(self):
        text = JSONC.replace('"theme": "dark",', '"warning.largePaste": false,\n    "theme": "dark",')
        path = self.file(text)
        before = os.stat(path).st_mtime_ns
        lines = self.default()
        self.assertIn("already off", lines[0])
        self.assertEqual(self.read(path), text.encode("utf-8"))
        self.assertEqual(os.stat(path).st_mtime_ns, before)
        self.assertFalse(os.path.exists(path + self.pw.BACKUP), "no change, no backup")
        rec = self.pw.load(self.state)
        self.assertEqual([(r["changed"], r["before"]) for r in rec.values()], [(False, False)])

    def test_older_name_is_the_one_set(self):
        text = '{\n\t"largePasteWarning": true,\n\t"theme": "dark"\n}'
        path = self.file(text)
        self.default()
        self.assertEqual(self.read(path).decode("utf-8"), text.replace("true", "false", 1))
        self.assertNotIn("warning.largePaste", self.read(path).decode("utf-8"))
        # the older name alone, already false: off
        self.assertFalse(self.pw.warns('{"largePasteWarning": false}'))

    def test_both_names_are_set_and_the_current_one_wins_when_read(self):
        text = '{\n  "largePasteWarning": false,\n  "warning.largePaste": true\n}\n'
        self.assertTrue(self.pw.warns(text), "the current name wins")
        path = self.file(text)
        self.default()
        self.assertEqual(self.parses(path), {"largePasteWarning": "false", "warning.largePaste": "false"})

    def test_crlf_bom_and_empty_object(self):
        crlf = JSONC.replace("\n", "\r\n")
        path = self.file(None, raw=b"\xef\xbb\xbf" + crlf.encode("utf-8"))
        self.default()
        got = self.read(path)
        self.assertTrue(got.startswith(b"\xef\xbb\xbf{\r\n    \"warning.largePaste\": false,\r\n"))
        self.assertEqual(got.count(b"\r\n"), crlf.count("\r\n") + 1)
        self.assertNotIn(b"\n", got.replace(b"\r\n", b""), "no bare line ending added")
        empty = self.file("{}", where="preview")
        self.default([empty])
        self.assertEqual(self.read(empty).decode("utf-8"), '{\n    "warning.largePaste": false\n}')

    def test_values_that_are_not_false_mean_on(self):
        for v in ("true", "null", '"no"', "0"):
            self.assertTrue(self.pw.warns('{"warning.largePaste": %s}' % v), v)
        self.assertTrue(self.pw.warns("{}"), "absent: Windows Terminal warns")

    def test_broken_file_is_skipped_and_not_recorded(self):
        path = self.file('{ "warning.largePaste": tru')
        before = self.read(path)
        lines = self.default()
        self.assertTrue(lines[0].startswith("SKIPPED"))
        self.assertEqual(self.read(path), before)
        self.assertEqual(self.pw.load(self.state), {})

    # ----- once, then the person's choice -----
    def test_default_is_never_repeated_after_the_person_turns_it_on(self):
        path = self.file(JSONC)
        self.default()
        # turned back on by hand (as Windows Terminal's own Settings would write it)
        text = self.read(path).decode("utf-8").replace('"warning.largePaste": false', '"warning.largePaste": true')
        with open(path, "wb") as f:
            f.write(text.encode("utf-8"))
        self.assertEqual(self.default(), [], "a recorded file is left alone")
        self.assertEqual(self.read(path).decode("utf-8"), text)
        # turned off, then on again, through the Settings row
        self.assertEqual(self.pw.choose(False, state=self.state), [])
        self.assertFalse(self.pw.status()["on"])
        self.assertEqual(self.pw.choose(True, state=self.state), [])
        self.assertTrue(self.pw.status()["on"])
        self.default()
        self.assertTrue(self.pw.status()["on"], "still on after another start")
        self.assertEqual(self.read(path + self.pw.BACKUP), JSONC.encode("utf-8"), "the backup is never replaced")

    def test_a_choice_on_a_new_file_counts_as_its_default(self):
        path = self.file(JSONC, where="preview")
        self.assertEqual(self.pw.choose(True, state=self.state), [])  # already on: nothing written
        self.assertEqual(self.read(path), JSONC.encode("utf-8"))
        self.default()
        self.assertTrue(self.pw.warns(self.read(path).decode("utf-8")), "the person's on stays on")
        rec = self.pw.load(self.state)
        self.assertEqual([r["by"] for r in rec.values()], ["you"])

    def test_choose_reports_a_file_it_cannot_write(self):
        self.file(JSONC)
        bad = self.file("{ nope", where="unpackaged")
        failed = self.pw.choose(False, state=self.state)
        self.assertEqual([p for p, _ in failed], [bad])
        self.assertFalse(self.pw.status()["on"] is None)

    # ----- what the row shows -----
    def test_status(self):
        self.assertEqual(self.pw.status(), {"files": 0, "on": None, "bad": []}, "no Windows Terminal")
        self.file('{"warning.largePaste": false}')
        self.assertIs(self.pw.status()["on"], False)
        self.file("{}", where="preview")
        self.assertIs(self.pw.status()["on"], True, "on in any file: on")
        self.file("{ broken", where="unpackaged")
        st = self.pw.status()
        self.assertEqual((st["files"], st["on"], len(st["bad"])), (3, True, 1))
        for p in self.pw.files():
            os.remove(p)
        self.file("{ broken")
        self.assertIsNone(self.pw.status()["on"], "none readable")

    # ----- install and uninstall -----
    def test_install_turns_it_off_once_and_uninstall_leaves_it(self):
        path = self.file(JSONC)
        sys.modules.pop("copy_on_select", None)
        inst = load("install_test", os.path.join(ROOT, "install.py"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            inst.terminal_paste()
        self.assertIn("turned off", out.getvalue())
        self.assertFalse(self.pw.warns(self.read(path).decode("utf-8")))
        rec = os.path.join(self.tmp, ".claude", "state", "large-paste.json")
        self.assertTrue(os.path.exists(rec), "install records it in the temp home")
        with contextlib.redirect_stdout(io.StringIO()) as again:
            inst.terminal_paste()
        self.assertEqual(again.getvalue(), "", "a reinstall says and writes nothing")
        uninst = load("uninstall_test", os.path.join(ROOT, "uninstall.py"))
        self.assertIn(os.path.join(self.tmp, ".claude", "paste_warning.py"), uninst.FILES)
        self.assertIn(os.path.join(self.tmp, ".claude", "copy_on_select.py"), uninst.FILES)
        before = self.read(path)
        with contextlib.redirect_stdout(io.StringIO()):
            uninst.terminal_copy()  # the only step that edits Windows Terminal's file
        self.assertEqual(self.read(path), before, "uninstall leaves the choice as it is")
        self.assertTrue(os.path.exists(rec), "and the record, so a reinstall keeps it")

    def test_manifest_installs_both_modules_beside_the_panel(self):
        upd = load("agent_panel_update_test", os.path.join(ROOT, "agent-panel-update.py"))
        dest = {src: d for src, d, _ in upd.MANIFEST}
        self.assertEqual(dest.get("paste_warning.py"), ".claude/paste_warning.py")
        self.assertEqual(dest.get("copy_on_select.py"), ".claude/copy_on_select.py")


if __name__ == "__main__":
    unittest.main(verbosity=1)
