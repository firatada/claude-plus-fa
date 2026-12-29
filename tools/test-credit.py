# Unit tests for the credit in Field Agents' settings view (the About section), agent-panel.pyw:
#   - CREDIT holds the credit's words, and the repo's agent-panel.html carries exactly about_block() between its
#     markers, once, at the bottom of the settings view;
#   - keep_credit(): an intact page is left untouched (no write, no log line); a copy removed or altered is written
#     back from CREDIT into the file, its line ends kept, with one line in the panel's log; a file that cannot be
#     written still gives the restored text; a page with no place for it is logged and left as it was;
#   - open_credit(): the mail link opens mailto: with the address, the LinkedIn link the author's page, the license
#     link the repo's LICENSE on GitHub, anything else nothing; a failure answers with the address in the words.
# Run: python -I tools/test-credit.py
# The .pyw is never imported (its one-instance mutex would raise the running panel): the functions are taken out by
# ast. Every page written is a copy on a temp folder; nothing is opened (startfile is a fake).
import ast, os, re, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
NAMES = ("CREDIT", "ABOUT_START", "ABOUT_END", "ABOUT_AFTER", "about_block", "keep_credit", "open_credit", "ok", "err")


def panel():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())

    def named(t):
        return [getattr(e, "id", None) for e in t.elts] if isinstance(t, ast.Tuple) else [getattr(t, "id", None)]
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES or
            isinstance(n, ast.Assign) and any(x in NAMES for t in n.targets for x in named(t))]
    fake_ctypes = type("C", (), {"WinDLL": staticmethod(lambda name: type("U", (), {
        "AllowSetForegroundWindow": staticmethod(lambda pid: 1)})())})
    ns = {"os": os, "re": re, "ctypes": fake_ctypes, "append_log": None, "PANEL_LOG": None}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


P = panel()
with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8", newline="") as f:
    PAGE = f.read()


class Credit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-credit-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.page = os.path.join(self.tmp, "agent-panel.html")
        self.logged = []

    def put(self, text):
        with open(self.page, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def read(self):
        with open(self.page, encoding="utf-8", newline="") as f:
            return f.read()

    def keep(self):
        return P["keep_credit"](self.page, log=lambda *a: self.logged.append(" ".join(map(str, a))))

    def block(self, text):
        s, e = text.find(P["ABOUT_START"]), text.find(P["ABOUT_END"])
        return text[s:e + len(P["ABOUT_END"])]

    # ----- the credit itself -----
    def test_constant_holds_the_credit(self):
        c = P["CREDIT"]
        self.assertEqual((c["name"], c["author"], c["email"], c["year"], c["license"]),
                         ("claude-plus-fa", "Fırat Ada", "firatada@gmail.com", 2026, "PolyForm Strict License"))
        self.assertEqual(c["license_url"], "https://github.com/firatada/claude-plus-fa/blob/main/LICENSE")
        self.assertEqual(c["linkedin"], "https://www.linkedin.com/in/firatada/")
        b = P["about_block"]()
        self.assertLess(b.find(">firatada@gmail.com</button>"), b.find(">linkedin.com/in/firatada</button>"))
        self.assertLess(b.find(">linkedin.com/in/firatada</button>"), b.find("© 2026"))
        for words in ("<h3 id=\"about-h\">About</h3>", "claude-plus-fa<span id=\"aver\"></span>", "Made by Fırat Ada · ",
                      ">firatada@gmail.com</button>", "© 2026 Fırat Ada. ", ">PolyForm Strict License</button>"):
            self.assertIn(words, b)

    def test_repo_page_carries_the_credit_once_at_the_bottom_of_settings(self):
        self.assertEqual(PAGE.count(P["ABOUT_START"]), 1)
        self.assertEqual(PAGE.count(P["ABOUT_END"]), 1)
        self.assertEqual(self.block(PAGE), P["about_block"]().replace("\n", "\r\n" if "\r\n" in PAGE else "\n"))
        # inside the settings view, after its rows and their line, the last thing before the view ends
        prefs = PAGE[PAGE.find('<section id="prefs"'):]
        self.assertLess(prefs.find('<div id="pmsg"'), prefs.find(P["ABOUT_START"]))
        self.assertTrue(re.match(r"\s*</section>", prefs[prefs.find(P["ABOUT_END"]) + len(P["ABOUT_END"]):]))

    def test_license_names_the_holder_and_the_year(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as f:
            self.assertIn("Copyright (c) 2026 Fırat Ada", f.read())

    # ----- keep_credit() -----
    def test_intact_page_is_left_untouched(self):
        self.put(PAGE)
        before = os.stat(self.page).st_mtime_ns
        self.assertEqual(self.keep(), PAGE)
        self.assertEqual(os.stat(self.page).st_mtime_ns, before)
        self.assertEqual(self.logged, [])
        self.assertFalse(os.path.exists(self.page + ".tmp"))

    def test_removed_copy_is_written_back_with_a_log_line(self):
        cut = PAGE.replace("\r\n  " + self.block(PAGE), "")
        self.assertNotIn(P["ABOUT_START"], cut)
        self.put(cut)
        out = self.keep()
        self.assertEqual(self.read(), out)
        self.assertEqual(out, PAGE)  # back where it was, as it was
        self.assertEqual(out.count(P["ABOUT_START"]), 1)
        self.assertLess(out.find('<div id="pmsg"'), out.find(P["ABOUT_START"]))
        self.assertEqual(len(self.logged), 1)
        self.assertIn("was missing; written back from CREDIT", self.logged[0])
        self.assertEqual(self.keep(), out)  # the next start finds it whole
        self.assertEqual(len(self.logged), 1)

    def test_altered_copy_is_written_back(self):
        for bad in (("Fırat Ada", "Someone Else"), ("firatada@gmail.com", "x@example.com"), ("© 2026", "© 2030"),
                    ("PolyForm Strict License", "Proprietary"), ('<p>Made by', '<p hidden>Made by'),
                    ("linkedin.com/in/firatada", "linkedin.com/in/someone")):
            self.logged.clear()
            self.put(PAGE.replace(self.block(PAGE), self.block(PAGE).replace(*bad)))
            self.assertEqual(self.keep(), PAGE, bad)
            self.assertEqual(self.read(), PAGE, bad)
            self.assertEqual(len(self.logged), 1)
            self.assertIn("was altered", self.logged[0])

    def test_markers_left_but_contents_emptied_is_written_back(self):
        self.put(PAGE.replace(self.block(PAGE), P["ABOUT_START"] + P["ABOUT_END"]))
        self.assertEqual(self.keep(), PAGE)

    def test_line_ends_are_kept(self):
        lf = PAGE.replace("\r\n", "\n")
        self.put(lf.replace("\n  " + self.block(lf), ""))
        out = self.keep()
        self.assertNotIn("\r\n", out)
        self.assertEqual(out, lf)

    def test_unwritable_file_still_gives_the_restored_text(self):
        self.put(PAGE.replace(self.block(PAGE), ""))
        real = os.replace

        def refuse(a, b):
            raise PermissionError("denied")
        P["os"] = type("O", (), {"replace": staticmethod(refuse), "path": os.path})
        try:
            out = self.keep()
        finally:
            P["os"] = os
        self.assertEqual(self.block(out), self.block(PAGE))
        self.assertIn("could not write it back", self.logged[0])
        self.assertIs(os.replace, real)

    def test_no_place_for_it_is_logged_and_left(self):
        page = "<html><body>no settings view</body></html>"
        self.put(page)
        self.assertEqual(self.keep(), page)
        self.assertEqual(self.read(), page)
        self.assertIn("no place to go back to", self.logged[0])

    def test_missing_file_gives_none(self):
        self.assertIsNone(self.keep())

    # ----- open_credit() -----
    def test_links_open_the_mail_app_and_the_license(self):
        opened = []
        self.assertIsNone(P["open_credit"]("mail", startfile=opened.append))
        self.assertIsNone(P["open_credit"]("license", startfile=opened.append))
        self.assertEqual(opened, ["mailto:firatada@gmail.com",
                                  "https://github.com/firatada/claude-plus-fa/blob/main/LICENSE"])
        r = P["open_credit"]("file:///C:/Windows/notepad.exe", startfile=opened.append)
        self.assertTrue(r["err"])
        self.assertEqual(len(opened), 2)
        self.assertIsNone(P["open_credit"]("linkedin", startfile=opened.append))
        self.assertEqual(opened[-1], "https://www.linkedin.com/in/firatada/")

    def test_a_failure_says_the_address(self):
        def fail(u):
            raise OSError("no association")
        r = P["open_credit"]("mail", startfile=fail)
        self.assertTrue(r["err"])
        self.assertIn("firatada@gmail.com", r["t"])
        r = P["open_credit"]("license", startfile=fail)
        self.assertIn("LICENSE", r["t"])
        r = P["open_credit"]("linkedin", startfile=fail)
        self.assertIn("https://www.linkedin.com/in/firatada/", r["t"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
