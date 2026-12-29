# Every Copy path against the real clipboard, each starting from a foreign picture (a text for Copy as Image):
# afterwards the clipboard offers only what was copied. Paths: the Reply window's Copy, the area's copy and its
# follow, the screenshot strip's Copy (the preview's Copy as Text is the same call), Copy as Image, and the paste
# Send to Session makes. Also a refused write (simulated): never reported as copied.
#   python -I tools/test-copy.py --clipboard
# Without --clipboard everything is skipped. The user's clipboard is saved first and put back at the end. Every
# picture written carries the paste mark, so the running panel's screenshot keeper skips it.
import ast, ctypes, importlib.util, os, re, shutil, sys, tempfile, time, types, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CLIPBOARD = "--clipboard" in sys.argv
if CLIPBOARD:
    sys.argv.remove("--clipboard")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


shots, paste, ar = load("sh", "agent-panel-shots.py"), load("pp", "agent-panel-paste.py"), load("ar", "agent-reply.py")
from PIL import Image

TEXT = [1, 7, 13, 16]  # CF_UNICODETEXT and what Windows makes from it


def formats():
    n, a = ctypes.c_uint(), (ctypes.c_uint * 128)()
    ctypes.windll.user32.GetUpdatedClipboardFormats(a, 128, ctypes.byref(n))
    return sorted((paste.fmt_name(a[i]) or a[i] for i in range(n.value)), key=str)


def text():
    got = ar.clipboard_text(*dlls())
    return got and got[0]


def dlls():
    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    k.GlobalLock.restype = u.GetClipboardData.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = k.GlobalSize.argtypes = [ctypes.c_void_p]
    k.GlobalSize.restype = ctypes.c_size_t
    u.GetClipboardData.argtypes = [ctypes.c_uint]
    return u, k


def reply_api(name):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReplyApi")
    ns = {"append_log": lambda *a: None, "CLIP_LOG": "", "re": re}  # copy_area's reply-clip.log line, not written here
    exec(compile(ast.Module(body=[next(n for n in api.body if getattr(n, "name", "") == name)], type_ignores=[]),
                 "agent-panel.pyw", "exec"), ns)
    return ns[name]


@unittest.skipUnless(CLIPBOARD, "real clipboard: run with --clipboard")
class EveryCopy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved, _ = paste.save_clip(None)
        assert cls.saved is not None, "the clipboard is busy: nothing done"
        cls.dir = tempfile.mkdtemp(prefix="claude-plus-test-copy-")
        cls.png = os.path.join(cls.dir, "foreign.png")
        Image.new("RGB", (60, 40), (200, 30, 30)).save(cls.png)
        cls.me = types.SimpleNamespace(_p=types.SimpleNamespace(reply_mod=ar, reply_text=lambda sid, a: "Uygundur ğ"), clip_seq=lambda: 0)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)
        assert paste.open_clip(None, wait=2), "clipboard NOT restored: busy"
        try:
            paste.user32.EmptyClipboard()
            for f, name, data in cls.saved:
                if f == paste.CF_ENHMETAFILE:
                    paste.user32.SetClipboardData(f, data)
                else:
                    paste.put(paste.user32.RegisterClipboardFormatW(name) if name else f, data)
            paste.mark_quiet()
        finally:
            paste.user32.CloseClipboard()
        print("\nclipboard restored")

    def foreign(self):
        self.assertTrue(shots.set_clipboard(shots.image_formats(self.png)))
        self.assertIn("PNG", formats())

    def own(self):  # the clipboard holds the panel's own last copy, so a release may write over it
        self.assertTrue(ar.set_clipboard_text("own"))
        self.me._wrote = "own"

    def only_text(self, want):
        self.assertEqual(formats(), sorted(TEXT, key=str))
        self.assertEqual(text(), want)

    def shot(self):
        return types.SimpleNamespace(path=lambda at: self.png, ocr=types.SimpleNamespace(read=lambda p: ""),
                                     log=lambda *a: None)

    def test_reply_copy(self):
        self.foreign()
        self.assertTrue(reply_api("copy")(self.me, "s", [{}]))
        self.only_text("Uygundur ğ")

    def test_area_copy_and_its_follow(self):
        self.foreign()
        self.assertIsNone(reply_api("copy_area")(self.me, "A block."))  # the person's own copy stays
        self.assertIn("PNG", formats())
        self.own()
        was = reply_api("copy_area")(self.me, "A block.")
        self.assertEqual(was, "A block.")
        self.only_text("A block.")
        answer = [{"key": "m#0", "passage": "A block.", "text": "Uygundur", "line": 0}]
        follow = reply_api("copy_area")  # read from the source before the clock starts
        t = time.perf_counter()
        self.assertTrue(follow(self.me, "A block.", answer, was, True))  # as the window is left
        self.assertLess(time.perf_counter() - t, 0.1)
        self.only_text('> A block.\n\nMy answer to "A block.": Uygundur')

    def test_the_follow_leaves_a_newer_picture_and_says_so(self):
        self.own()
        was = reply_api("copy_area")(self.me, "A block.")
        self.foreign()
        self.assertIsNone(reply_api("copy_area")(self.me, "A block. more", [], was, True))  # the page: "Not copied"
        self.assertIn("PNG", formats())
        self.assertTrue(ar.set_clipboard_text("foreign text"))
        self.assertIsNone(reply_api("copy_area")(self.me, "A block. more", [], was, True))
        self.only_text("foreign text")

    def test_strip_copy(self):
        self.foreign()
        self.assertIs(shots.Shots.copy_text(self.shot(), 0), True)
        self.only_text(shots.shot_text(self.png, ""))

    def test_copy_as_image_drops_the_text(self):
        self.assertTrue(ar.set_clipboard_text("stale text"))
        self.assertTrue(shots.Shots.copy_image(self.shot(), 0))
        self.assertNotIn(13, formats())
        self.assertIn("PNG", formats())

    def test_the_sends_paste_holds_no_picture(self):
        make = ctypes.windll.user32.CreateWindowExW
        make.restype = ctypes.c_void_p
        hwnd = make(0, "STATIC", None, 0, 0, 0, 0, 0, ctypes.c_void_p(-3), None, None, None)
        try:
            self.foreign()
            k = paste.Keys()
            k.hwnd = hwnd
            self.assertTrue(k.set_path("sent text", hwnd))
            got = formats()  # the text is offered, rendered only when the terminal reads it
            self.assertIn(13, got)
            self.assertFalse({"PNG", 2, 8, 17} & set(got), got)
            ar.set_clipboard_text("done")
        finally:
            ctypes.windll.user32.DestroyWindow(ctypes.c_void_p(hwnd))

    def test_a_refused_write_is_not_a_copy(self):
        self.foreign()
        was, ar.open_clipboard = ar.open_clipboard, lambda *a: False
        try:
            self.assertIs(reply_api("copy")(self.me, "s", [{}]), False)
            self.assertFalse(reply_api("copy_area")(self.me, "A block."))
        finally:
            ar.open_clipboard = was
        shots._writer = lambda t: False
        try:
            self.assertIs(shots.Shots.copy_text(self.shot(), 0), False)
        finally:
            shots._writer = None


if __name__ == "__main__":
    unittest.main()
