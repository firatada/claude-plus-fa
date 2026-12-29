# Unit tests for the trust flag Field Agents records for the folders it opens a session in (agent-panel-trust.py,
# memory/settings.md § Trust for the folders Field Agents opens). Every config file here is made up, in a throwaway
# claude-plus-test- folder; the maintainer's ~/.claude.json is never opened. The panel's open_session() and trust_folder()
# are taken out of agent-panel.pyw by ast (importing it would trip the one-instance mutex); its Popen is a fake that
# reads the config at the moment the console would start. The settings switch ("trust_folders" in a made-up
# claude-plus.local.json): off writes nothing at an open, on again records at the next one.
# Run: python -I tools/test-trust.py
import ast, importlib, importlib.util, json, os, shutil, tempfile, time, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
TRUST_PY = os.path.join(ROOT, "agent-panel-trust.py")


def load_trust():
    spec = importlib.util.spec_from_file_location("agent_panel_trust_under_test", TRUST_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = load_trust()


def config_text(projects, top=None):
    """A config laid out the way Claude Code writes it (two-space indent, no trailing newline)."""
    data = dict(top or {"numStartups": 512, "installMethod": "native"}, projects=projects)
    return json.dumps(data, indent=2, ensure_ascii=False)


class Profile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-trust-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, ".claude.json")

    def write(self, text):
        with open(self.path, "wb") as f:
            f.write(text.encode("utf-8"))

    def read_bytes(self, path=None):
        with open(path or self.path, "rb") as f:
            return f.read()

    def projects(self):
        return json.loads(self.read_bytes().decode("utf-8"))["projects"]


class KeyShape(unittest.TestCase):
    def test_keys_as_claude_code_writes_them(self):
        cases = {
            r"C:\Users\example\apps\alpha": "C:/Users/example/apps/alpha",
            "C:/Users/example/apps/alpha/": "C:/Users/example/apps/alpha",
            "c:/users/example/apps": "C:/users/example/apps",
            "c:\\": "C:/",
            r"\\wsl.localhost\Ubuntu\home\example\client-app": "//wsl.localhost/Ubuntu/home/example/client-app",
            "//wsl.localhost/Ubuntu/home/example/client-app": "//wsl.localhost/Ubuntu/home/example/client-app",
        }
        for folder, key in cases.items():
            self.assertEqual(T.key_of(folder), key, folder)

    def test_not_an_absolute_windows_or_unc_folder(self):
        for folder in ("relative/dir", "/home/example/x", "", "//", None):
            self.assertIsNone(T.key_of(folder) if folder is not None else None, folder)


class Record(Profile):
    def test_absent_file_is_not_created(self):
        self.assertEqual(T.record(r"C:\Users\example\apps\x", self.path), "absent")
        self.assertFalse(os.path.exists(self.path))

    def test_relative_folder_is_skipped(self):
        text = config_text({"C:/a": {"hasTrustDialogAccepted": False}})
        self.write(text)
        self.assertEqual(T.record("relative", self.path), "skipped")
        self.assertEqual(self.read_bytes().decode("utf-8"), text)

    def test_new_folder_gets_the_flag_and_nothing_else_moves(self):
        other = {"C:/Users/example/apps/alpha": {"hasTrustDialogAccepted": False, "lastCost": 1.5},
                 "C:/Users/example/apps/beta": {"hasTrustDialogAccepted": True, "allowedTools": ["Bash"]}}
        self.write(config_text(other))
        before = self.read_bytes()
        self.assertEqual(T.record(r"C:\Users\example\apps\new one", self.path), "recorded")
        after = self.read_bytes()
        projects = json.loads(after.decode("utf-8"))["projects"]
        self.assertEqual(list(projects), list(other) + ["C:/Users/example/apps/new one"])  # appended, order kept
        self.assertIs(projects["C:/Users/example/apps/new one"]["hasTrustDialogAccepted"], True)
        for k, v in other.items():  # other projects untouched
            self.assertEqual(projects[k], v)
        self.assertEqual(json.loads(after.decode("utf-8"))["numStartups"], 512)
        self.assertEqual(after.decode("utf-8"), config_text(dict(
            other, **{"C:/Users/example/apps/new one": T.NEW_ENTRY | {"hasTrustDialogAccepted": True}})),
            "only the new entry is added, the layout is Claude Code's")
        self.assertNotEqual(before, after)

    def test_existing_false_flag_is_set_in_place(self):
        self.write(config_text({"C:/a": {"allowedTools": [], "hasTrustDialogAccepted": False},
                                "C:/b": {"hasTrustDialogAccepted": False}}))
        self.assertEqual(T.record("C:/a", self.path), "recorded")
        projects = self.projects()
        self.assertEqual(list(projects), ["C:/a", "C:/b"])
        self.assertIs(projects["C:/a"]["hasTrustDialogAccepted"], True)
        self.assertEqual(projects["C:/a"]["allowedTools"], [])
        self.assertIs(projects["C:/b"]["hasTrustDialogAccepted"], False)

    def test_already_recorded_writes_nothing(self):
        self.write(config_text({"C:/a": {"hasTrustDialogAccepted": True}}))
        before = self.read_bytes()
        mtime = os.path.getmtime(self.path)
        self.assertEqual(T.record(r"c:\a", self.path), "already")
        self.assertEqual(self.read_bytes(), before)
        self.assertEqual(os.path.getmtime(self.path), mtime)
        self.assertFalse(os.path.exists(self.path + ".before-claude-plus-trust"))

    def test_key_variants_name_the_same_folder(self):
        # forward or back slashes, drive letter case, folder-name case: Windows treats them as one folder
        self.write(config_text({"C:\\Users\\example\\Apps\\Alpha": {"hasTrustDialogAccepted": True}}))
        self.assertEqual(T.record("c:/users/example/apps/alpha", self.path), "already")
        self.assertEqual(self.read_bytes().decode("utf-8"), config_text({"C:\\Users\\example\\Apps\\Alpha": {"hasTrustDialogAccepted": True}}))

    def test_unc_folder_gets_the_slash_key(self):
        self.write(config_text({}))
        self.assertEqual(T.record(r"\\wsl.localhost\Ubuntu\home\example\client-app", self.path), "recorded")
        self.assertIn("//wsl.localhost/Ubuntu/home/example/client-app", self.projects())
        self.assertEqual(T.record("//wsl.localhost/Ubuntu/home/example/client-app", self.path), "already")

    def test_folder_the_panel_did_not_open_stays_unchanged(self):
        self.write(config_text({"C:/opened": {"hasTrustDialogAccepted": False}}))
        T.record("C:/opened", self.path)
        self.assertNotIn("C:/not/opened", self.projects())
        self.assertEqual(len(self.projects()), 1)

    def test_backup_is_made_once_and_kept(self):
        original = config_text({"C:/a": {"hasTrustDialogAccepted": False}})
        self.write(original)
        T.record("C:/a", self.path)
        backup = self.path + ".before-claude-plus-trust"
        self.assertEqual(self.read_bytes(backup).decode("utf-8"), original)
        T.record("C:/b", self.path)  # a second write does not replace the backup
        self.assertEqual(self.read_bytes(backup).decode("utf-8"), original)

    def test_every_other_byte_stays_as_Claude_Code_wrote_it(self):
        # as found 2026-12-12: cached flag texts with \uXXXX escapes beside raw characters; JavaScript's number forms
        text = ('{\n  "cachedFlags": "a \\u2014 b \\u00b7 ·",\n  "cost": 1e-7,\n  "projects": {\n'
                '    "C:/a": {\n      "note": "\\u2588",\n      "hasTrustDialogAccepted": false\n    },\n'
                '    "C:/c": {\n      "allowedTools": []\n    }\n  },\n  "after": "\\u2591"\n}')
        self.write(text)
        self.assertEqual(T.record("C:/a", self.path), "recorded")
        flipped = text.replace('"hasTrustDialogAccepted": false', '"hasTrustDialogAccepted": true')
        self.assertEqual(self.read_bytes().decode("utf-8"), flipped)
        self.assertEqual(T.record("C:/c", self.path), "recorded")  # an entry without the flag gets it
        added = flipped.replace('"allowedTools": []', '"allowedTools": [],\n      "hasTrustDialogAccepted": true')
        self.assertEqual(self.read_bytes().decode("utf-8"), added)
        self.assertEqual(T.record("C:/b", self.path), "recorded")  # a new folder: its entry after the last one
        entry = json.dumps(T.NEW_ENTRY, indent=2).replace("\n", "\n    ")
        self.assertEqual(self.read_bytes().decode("utf-8"),
                         added.replace('\n  },\n  "after"', ',\n    "C:/b": %s\n  },\n  "after"' % entry))

    def test_formatting_Claude_Code_would_not_write_is_refused(self):
        compact = json.dumps({"projects": {"C:/a": {"hasTrustDialogAccepted": False}}})
        self.write(compact)
        self.assertTrue(T.record("C:/a", self.path).startswith("failed"))
        self.assertEqual(self.read_bytes().decode("utf-8"), compact)
        self.assertFalse(os.path.exists(self.path + ".claude-plus-tmp"))

    def test_no_projects_object_is_refused(self):
        self.write(json.dumps({"numStartups": 1}))
        self.assertTrue(T.record("C:/a", self.path).startswith("failed"))

    def test_lock_is_retried(self):
        self.write(config_text({}))
        real_replace = os.replace
        calls = []

        def locked_twice(src, dst):
            calls.append(src)
            if len(calls) <= 2:
                raise PermissionError(32, "in use")
            return real_replace(src, dst)
        with mock.patch.object(T.os, "replace", side_effect=locked_twice), mock.patch.object(T.time, "sleep"):
            self.assertEqual(T.record("C:/a", self.path), "recorded")
        self.assertEqual(len(calls), 3)
        self.assertIn("C:/a", self.projects())

    def test_always_locked_fails_and_leaves_the_file_alone(self):
        original = config_text({"C:/a": {"hasTrustDialogAccepted": False}})
        self.write(original)
        with mock.patch.object(T.os, "replace", side_effect=PermissionError(32, "in use")), \
                mock.patch.object(T.time, "sleep"):
            status = T.record("C:/b", self.path)
        self.assertTrue(status.startswith("failed"), status)
        self.assertEqual(self.read_bytes().decode("utf-8"), original)
        self.assertFalse(os.path.exists(self.path + ".claude-plus-tmp"))

    def test_half_written_file_is_waited_for(self):
        good = config_text({"C:/a": {"hasTrustDialogAccepted": False}})
        self.write(good[:20])  # Claude Code is writing it
        real_sleep = time.sleep

        def finish(_):
            self.write(good)
            real_sleep(0)
        with mock.patch.object(T.time, "sleep", side_effect=finish):
            self.assertEqual(T.record("C:/a", self.path), "recorded")
        self.assertIs(self.projects()["C:/a"]["hasTrustDialogAccepted"], True)

    def test_default_path_is_the_user_config(self):
        self.assertEqual(os.path.basename(T.CLAUDE_JSON), ".claude.json")
        self.assertEqual(os.path.dirname(T.CLAUDE_JSON), os.path.expanduser("~"))


class PanelOpens(Profile):
    """The panel's own launch: open_session() (and trust_folder()) as agent-panel.pyw has them. The fake Popen reads the
    config at the moment a console would start: the flag must already be there."""

    def setUp(self):
        super().setUp()
        self.env = {k: os.environ.get(k) for k in ("USERPROFILE", "HOME")}
        for k in self.env:
            os.environ[k] = self.dir  # expanduser() reads the profile: the config the module sees is ours
        self.addCleanup(self.restore_env)
        # a UNC folder named below cannot be made here: it counts as there; every other path is the real check
        # (shutil.copy2 asks it too, for the backup)
        real_isdir = os.path.isdir
        isdir = mock.patch("os.path.isdir", side_effect=lambda p: p.startswith(("\\\\", "//")) or real_isdir(p))
        isdir.start()
        self.addCleanup(isdir.stop)
        self.started = []
        self.log = []

    def restore_env(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def namespace(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        wanted = {"trust_folder", "open_session", "trust_on", "local"}
        body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        assert {n.name for n in body} == wanted
        ns = {"os": os, "json": json, "time": time, "importlib": importlib,
              "subprocess": mock.Mock(), "clean": lambda s: s, "clean_env": lambda: None,
              "CREATE_NEW_CONSOLE": 0x10, "KEEP_OPEN": "read -r _",
              "RESUME": "claude --resume %s --dangerously-skip-permissions",
              "TRUST_PY": TRUST_PY, "PANEL_LOG": os.path.join(self.dir, "panel.log"),
              "LOCAL": os.path.join(self.dir, "claude-plus.local.json"),
              "append_log": lambda path, *a: self.log.append(a),
              "copy": __import__("copy"), "_local_read": [None, None, 0.0], "LOCAL_CHECK": 0}  # local()'s kept read
        mod = ast.Module(body=body, type_ignores=[])
        exec(compile(mod, "agent-panel.pyw", "exec"), ns)
        ns["subprocess"].Popen.side_effect = self.popen
        return ns

    def popen(self, argv, cwd=None, **kw):
        # the moment the console starts: what Claude Code would read at its start
        cfg = json.loads(self.read_bytes().decode("utf-8"))["projects"]
        self.started.append((cwd, cfg.get(T.key_of(cwd), {}).get("hasTrustDialogAccepted")))
        return mock.Mock()

    def test_the_flag_is_in_place_before_the_console_starts(self):
        self.write(config_text({"C:/Users/example/apps/old": {"hasTrustDialogAccepted": True}}))
        folder = os.path.join(self.dir, "new")
        os.makedirs(folder)
        ns = self.namespace()
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})
        self.assertEqual(self.started, [(folder, True)])
        self.assertIs(self.projects()[T.key_of(folder)]["hasTrustDialogAccepted"], True)

    def test_unc_folder_launch_records_the_slash_key(self):
        self.write(config_text({}))
        ns = self.namespace()
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": "//wsl.localhost/Ubuntu/home/example/x"})
        self.assertEqual(self.started[0][1], True)
        self.assertIn("//wsl.localhost/Ubuntu/home/example/x", self.projects())

    def test_a_folder_that_is_gone_gets_no_entry(self):
        self.write(config_text({}))
        before = self.read_bytes()
        ns = self.namespace()
        with mock.patch("os.path.isdir", return_value=False):
            ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": r"G:\My Drive\gone"})
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.read_bytes(), before)
        self.assertEqual(self.log, [])

    def test_a_session_inside_wsl_writes_nothing_here(self):
        self.write(config_text({}))
        ns = self.namespace()
        ns["open_session"]({"id": "abc", "title": "t", "distro": "Ubuntu", "cwd": "/home/example/x"})
        self.assertEqual(self.projects(), {})
        self.assertFalse(os.path.exists(self.path + ".before-claude-plus-trust"))

    def test_a_failure_never_stops_the_launch(self):
        self.write(config_text({"C:/a": {"hasTrustDialogAccepted": False}}))
        folder = os.path.join(self.dir, "x")
        os.makedirs(folder)
        ns = self.namespace()
        with mock.patch.object(T.os, "replace", side_effect=OSError(5, "denied")):
            ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})
        self.assertEqual(len(self.started), 1)  # the console started anyway
        self.assertTrue(any(a[0] == "trust" and str(a[2]).startswith("failed") for a in self.log), self.log)

    def set_switch(self, value):
        with open(os.path.join(self.dir, "claude-plus.local.json"), "w", encoding="utf-8") as f:
            json.dump({"rule": "keep", "trust_folders": value}, f)

    def test_switch_off_writes_nothing_and_on_again_records(self):
        self.write(config_text({"C:/Users/example/apps/old": {"hasTrustDialogAccepted": True}}))
        before = self.read_bytes()
        folder = os.path.join(self.dir, "new")
        os.makedirs(folder)
        ns = self.namespace()
        self.set_switch(False)
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})
        self.assertEqual(self.started, [(folder, None)], "the console starts; Claude Code asks")
        self.assertEqual(self.read_bytes(), before, "off: the config is not touched")
        self.assertFalse(os.path.exists(self.path + ".before-claude-plus-trust"))
        self.assertEqual(self.log, [])
        self.set_switch(True)
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})
        self.assertEqual(self.started[1], (folder, True), "on again: recorded at the next open")
        self.assertIs(self.projects()["C:/Users/example/apps/old"]["hasTrustDialogAccepted"], True)

    def test_switch_off_leaves_flags_already_written(self):
        folder = os.path.join(self.dir, "kept")
        os.makedirs(folder)
        self.write(config_text({}))
        ns = self.namespace()
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})  # no key: on
        after = self.read_bytes()
        self.assertIs(self.projects()[T.key_of(folder)]["hasTrustDialogAccepted"], True)
        self.set_switch(False)
        ns["open_session"]({"id": "abc", "title": "t", "distro": None, "cwd": folder})
        self.assertEqual(self.read_bytes(), after, "the flag written before stays as it is")


if __name__ == "__main__":
    unittest.main(verbosity=1)
