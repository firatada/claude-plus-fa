# The Reply window's one clipboard writer (agent-reply.py set_clipboard_text()) against a REAL Windows clipboard, in a
# window station of its own: a clipboard belongs to a window station, so a child process that moves itself to a new
# one (CreateWindowStation, SetProcessWindowStation, a desktop of its own) has an empty clipboard nobody else sees.
# The PC's own clipboard is never opened: the test reads only its sequence number before and after, and fails if it
# moved because of the child (asked 2026-12-29: never the maintainer's clipboard).
#
# Each case is a way the person's copy could be covered (the 2026-12-29 report): the follow or the leave reaching the
# clipboard after the person's copy, a check of the text passing though the number moved, a copy of the same text,
# Office and browsers rendering their copy late or writing it in several steps, Windows Terminal's copyOnSelect then
# Ctrl+C, a picture beside the text, a clipboard held open. Run: python -I tools/test-clip-station.py
import ctypes, ctypes.wintypes as wt, importlib.util, json, os, subprocess, sys, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CF_TEXT, CF_DIB = 13, 8
WM_RENDERFORMAT, WM_RENDERALLFORMATS, WM_DESTROYCLIPBOARD, WM_CLOSE = 0x0305, 0x0306, 0x0307, 0x0010


def interactive_seq():
    f = ctypes.windll.user32.GetClipboardSequenceNumber
    f.restype = ctypes.c_uint32
    return int(f())


# ---------- the child: alone in its own window station ----------
def child():
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.CreateWindowStationW.restype = wt.HANDLE
    u.CreateWindowStationW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]
    u.SetProcessWindowStation.argtypes = [wt.HANDLE]
    u.CreateDesktopW.restype = wt.HANDLE
    u.CreateDesktopW.argtypes = [wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
    u.SetThreadDesktop.argtypes = [wt.HANDLE]
    # with no name Windows gives the logon session's own non-interactive station (Service-0x0-<id>$; a named one is
    # refused here, access denied): not WinSta0, so not the clipboard the person uses; earlier runs may have left a
    # text there, so every case sets the clipboard itself, and the run empties it at the end
    ws = u.CreateWindowStationW(None, 0, 0x37F, None)
    if not ws or not u.SetProcessWindowStation(ws):
        print(json.dumps({"skip": "no window station of its own: %d" % ctypes.get_last_error()}))
        return
    desk = u.CreateDesktopW("claude-plus-clip-test", None, None, 0, 0x000F01FF, None)
    if not desk or not u.SetThreadDesktop(desk):
        print(json.dumps({"skip": "no desktop of its own: %d" % ctypes.get_last_error()}))
        return
    u.GetClipboardSequenceNumber.restype = ctypes.c_uint32
    name = ctypes.create_unicode_buffer(256)
    u.GetUserObjectInformationW(wt.HANDLE(ws), 2, name, ctypes.sizeof(name), None)  # UOI_NAME
    if not name.value or name.value.lower() == "winsta0":
        print(json.dumps({"skip": "the station is the interactive one: %s" % name.value}))
        return
    spec = importlib.util.spec_from_file_location("agent_reply", os.path.join(ROOT, "agent-reply.py"))
    ar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ar)
    W, K = ctypes.windll.user32, ctypes.windll.kernel32  # the writer's own (it sets their prototypes)
    K.GlobalAlloc.restype = K.GlobalLock.restype = ctypes.c_void_p
    K.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    K.GlobalLock.argtypes = K.GlobalUnlock.argtypes = [ctypes.c_void_p]
    W.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    W.SetClipboardData.restype = ctypes.c_void_p

    def hglobal(data):
        h = K.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(K.GlobalLock(h), data, len(data))
        K.GlobalUnlock(h)
        return h

    def text_data(t):
        return t.encode("utf-16-le") + b"\0\0"

    def person(*texts, picture=False):  # another program's copy; several texts: several writes, one after another
        for t in texts:
            assert ar.open_clipboard(W)
            W.EmptyClipboard()
            W.SetClipboardData(CF_TEXT, hglobal(text_data(t)))
            if picture:  # a 1x1 DIB beside the text
                W.SetClipboardData(CF_DIB, hglobal(bytes([40, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 24, 0]) + bytes(28)))
            W.CloseClipboard()

    def board():
        got = ar.clipboard_text(W, K)
        return got[0] if got else None

    def seq():
        return int(W.GetClipboardSequenceNumber())

    def write(text, **kw):
        why = []
        out = ar.set_clipboard_text(text, why=why, **kw)
        return [None if out is None else bool(out), why[-1] if why else ""]

    ar.VERIFY_AFTER = 0.05
    o = {}
    # the copy following the answer, after the person's copy: expect is the panel's last text
    write("BOX 1")
    person("mine 1")
    o["follow"] = write("BOX 2", expect="BOX 1") + [board()]
    # the copy as the window is left (quick), reaching the clipboard after the person's copy
    write("BOX 1")
    person("mine 2")
    o["leave"] = write("BOX 2", expect="BOX 1", quick=True) + [board()]
    # a typed box's first write: the number at its first key
    n = seq()
    person("mine 3")
    o["first"] = write("BOX 3", since=n) + [board()]
    # nothing copied since the first key: the first write goes (the main use)
    n = seq()
    o["firstQuiet"] = write("BOX 3", since=n) + [board()]
    # a box that held an answer from before: only over an empty clipboard or the panel's own last copy
    person("mine 4")
    o["kept"] = write("BOX 4", last="BOX 3") + [board()]
    write("BOX 3")
    o["keptOverOwn"] = write("BOX 4", last="BOX 3") + [board()]
    # the person copies exactly the text the panel last wrote (the number moved, the text did not)
    write("BOX 5")
    person("BOX 5")
    o["sameText"] = write("BOX 6", expect="BOX 5") + [board()]
    # copyOnSelect then Ctrl+C (Windows Terminal), or Office writing twice: two writes, the number moved twice
    write("BOX 7")
    n = seq()
    person("mi", "mine 7")
    o["twoWrites"] = write("BOX 8", expect="BOX 7") + [board(), seq() - n]
    o["twoWritesSince"] = write("BOX 8", since=n) + [board()]
    # the same text with a picture beside it
    write("BOX 9")
    person("BOX 9", picture=True)
    o["picture"] = write("BOX 10", expect="BOX 9") + [ar.holds_picture(W)]

    # Office and browsers: the copy offered at once, its text rendered only when asked (delayed rendering), by a
    # window of another thread with its own message loop
    ready, done = threading.Event(), threading.Event()
    owner = {}
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    u.DefWindowProcW.restype = ctypes.c_ssize_t
    u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]

    def proc(h, msg, wp, lp):
        if msg == WM_RENDERFORMAT and wp == CF_TEXT:
            owner["rendered"] = owner.get("rendered", 0) + 1
            u.SetClipboardData(CF_TEXT, ctypes.c_void_p(hglobal(text_data("mine late"))))
            return 0
        if msg == WM_RENDERALLFORMATS:
            return 0
        return u.DefWindowProcW(h, msg, wp, lp)
    keep = WNDPROC(proc)

    def office():
        u.SetThreadDesktop(desk)

        class WC(ctypes.Structure):
            _fields_ = [("style", wt.UINT), ("proc", WNDPROC), ("cls", ctypes.c_int), ("wnd", ctypes.c_int),
                        ("inst", wt.HINSTANCE), ("icon", wt.HICON), ("cur", wt.HANDLE), ("bg", wt.HBRUSH),
                        ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]
        u.RegisterClassW.argtypes = [ctypes.POINTER(WC)]
        u.CreateWindowExW.restype = wt.HWND
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        u.SetClipboardData.restype = ctypes.c_void_p
        u.OpenClipboard.argtypes = [wt.HWND]
        wc = WC(0, keep, 0, 0, k.GetModuleHandleW(None), None, None, None, None, "claude-plus-clip-office")
        u.RegisterClassW(ctypes.byref(wc))
        h = u.CreateWindowExW(0, "claude-plus-clip-office", "office", 0, 0, 0, 10, 10, None, None, wc.inst, None)
        owner["hwnd"] = h
        u.OpenClipboard(h)
        u.EmptyClipboard()
        u.SetClipboardData(CF_TEXT, None)  # delayed: rendered on WM_RENDERFORMAT
        u.CloseClipboard()
        ready.set()
        m = wt.MSG()
        while not done.is_set() and u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(m))
            u.DispatchMessageW(ctypes.byref(m))

    write("BOX 11")
    n = seq()
    th = threading.Thread(target=office, daemon=True)
    th.start()
    ready.wait(5)
    o["lateFollow"] = write("BOX 12", expect="BOX 11") + [board(), owner.get("rendered", 0) > 0]
    o["lateSince"] = write("BOX 12", since=n) + [board()]
    o["lateKept"] = write("BOX 12", last="BOX 11") + [board()]
    done.set()
    if owner.get("hwnd"):
        u.PostMessageW(owner["hwnd"], WM_CLOSE, 0, 0)

    # the clipboard held open by another program while the window is left: given up quickly, nothing written
    write("BOX 13")
    held, let = threading.Event(), threading.Event()

    def holder():  # with a window of its own: two threads of one process opening it with no window both get it
        u.SetThreadDesktop(desk)
        h = u.CreateWindowExW(0, "claude-plus-clip-office", "holder", 0, 0, 0, 10, 10, None, None, k.GetModuleHandleW(None), None)
        owner["held"] = bool(u.OpenClipboard(h))
        held.set()
        let.wait(2)
        u.CloseClipboard()
    th = threading.Thread(target=holder, daemon=True)
    th.start()
    held.wait(2)
    t = time.perf_counter()
    o["busy"] = write("BOX 14", expect="BOX 13", quick=True) + [round(time.perf_counter() - t, 3)]
    let.set()
    th.join(2)
    o["busyAfter"] = [board(), owner.get("held")]
    o["station"] = name.value.split("-")[0]
    if ar.open_clipboard(W):  # nothing of the run left behind
        W.EmptyClipboard()
        W.CloseClipboard()
    print(json.dumps(o))


# ---------- the test: runs the child, checks the PC's clipboard number did not move because of it ----------
class Station(unittest.TestCase):
    o = None
    moved = None

    @classmethod
    def setUpClass(cls):
        tries = []
        for _ in range(3):  # another program may copy while it runs: the number is checked around a quiet run
            before = interactive_seq()
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--child"], capture_output=True,
                               text=True, timeout=60)
            after = interactive_seq()
            tries.append((before, after))
            if r.returncode or not r.stdout.strip():
                raise AssertionError("the child failed: " + r.stderr[-2000:])
            cls.o = json.loads(r.stdout.strip().splitlines()[-1])
            if before == after:
                cls.moved = False
                return
        cls.moved = tries

    def setUp(self):
        if "skip" in self.o:
            self.skipTest(self.o["skip"])

    def test_the_pcs_own_clipboard_was_never_touched(self):
        self.assertIs(self.moved, False, "the PC's clipboard number moved on every run: %s" % self.moved)
        self.assertEqual(self.o["station"], "Service")

    def test_the_follow_and_the_leave_after_the_persons_copy_write_nothing(self):
        self.assertEqual(self.o["follow"], [None, "expect", "mine 1"])
        self.assertEqual(self.o["leave"], [None, "expect", "mine 2"])

    def test_a_typed_boxs_first_write_after_the_persons_copy_writes_nothing(self):
        self.assertEqual(self.o["first"], [None, "since", "mine 3"])
        self.assertEqual(self.o["firstQuiet"], [True, "wrote", "BOX 3"])

    def test_a_kept_box_writes_only_over_the_panels_own_copy(self):
        self.assertEqual(self.o["kept"], [None, "last", "mine 4"])
        self.assertEqual(self.o["keptOverOwn"], [True, "wrote", "BOX 4"])

    def test_the_same_text_copied_again_is_written_over_nothing_lost(self):
        # the number moved but the text is the panel's own: the follow writes; the person's text was that very text
        self.assertEqual(self.o["sameText"], [True, "wrote", "BOX 6"])

    def test_two_writes_copy_on_select_then_ctrl_c(self):
        self.assertEqual(self.o["twoWrites"][:3], [None, "expect", "mine 7"])
        self.assertGreaterEqual(self.o["twoWrites"][3], 2)  # each write moves the number (more than once)
        self.assertEqual(self.o["twoWritesSince"], [None, "since", "mine 7"])

    def test_a_picture_beside_the_same_text_writes_nothing(self):
        self.assertEqual(self.o["picture"], [None, "expect", True])

    def test_a_copy_rendered_late_by_its_program_writes_nothing(self):
        self.assertEqual(self.o["lateFollow"], [None, "expect", "mine late", True])
        self.assertEqual(self.o["lateSince"], [None, "since", "mine late"])
        self.assertEqual(self.o["lateKept"], [None, "last", "mine late"])

    def test_a_clipboard_held_open_is_given_up_quickly(self):
        out, why, took = self.o["busy"]
        self.assertEqual((out, why), (False, "busy"))
        self.assertLess(took, 0.2)
        self.assertEqual(self.o["busyAfter"], ["BOX 13", True])


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        unittest.main()
