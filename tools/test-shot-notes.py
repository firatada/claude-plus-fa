# Numbered notes on a screenshot (asked 2026-12-28: "numbered notes on a picture of the screenshot strip, so that
# notes work for PowerPoint, Excel, a PDF and every program"). Fails on the code before it (no ShotNotes, no marked
# copy, no Add Note). Covers:
#   - agent-panel-shots.py: a note cleaned (control and invisible characters out, a line break kept, the length held,
#     a box held inside the picture, a box with no area a point, at most NOTES_MAX); the notes file (written whole,
#     read back, a broken file set aside and the backup read, a deleted picture's notes gone); the text Claude gets
#     (a line naming the picture, "1. <note>" with its place, a long note's lines, the path alone and quoted last);
#     the marks (sized so the digits stand SEEN_NUMBER px tall in the copy Claude sees, on small, large and tall
#     pictures; red and white on a light, a dark and a busy picture; the original never written; the copy reused for
#     the same notes and old copies swept); Copy with Notes' clipboard (stubbed: the text first, the picture, the
#     paste mark) and the keeper skipping a clipboard with the mark;
#   - agent-panel.pyw on stand-ins: the keyboard taken and given back (pywebview's focus and WS_EX_NOACTIVATE, the
#     window before), Outside letting Esc through while the preview has the keyboard, Send to Session (the preview
#     closed, the one paste with the text and the marked copy, a refusal shown again where Send was pressed, "Use Copy
#     with Notes"), the sessions offered (named as the cards, the Reply window's first), notes kept at quit;
#   - agent-shots.html in headless Edge (Playwright) at a page scale of 1, 1.5 and 2.25: Add Note, a point, a box,
#     Enter, Shift+Enter, Esc, an empty Enter refused, a press elsewhere with words in the field, a number pressed to
#     change or delete it (numbers stay in order), a click on the picture closing the preview only while Add Note is
#     off, Send (the ring, the session chosen in the list), refusals where pressed, 1 and 20 notes, notes at each
#     edge, a long note, small, large and tall pictures, reduced motion, what is typed handed over at quit.
# Run: python -I tools/test-shot-notes.py   (SHOT_NOTES_SHOTS=<folder> keeps a picture of each state)
import ast, hashlib, http.server, importlib.util, json, os, shutil, socket, sys, tempfile, threading, time, types
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    TREE = ast.parse(f.read())
HTML = os.path.join(ROOT, "agent-shots.html")
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
SHOTS = os.environ.get("SHOT_NOTES_SHOTS")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sh = load("sh", "agent-panel-shots.py")
from PIL import Image, ImageDraw


def take(funcs=(), consts=(), methods=(), classes=(), **extra):
    """The named top-level functions, constants and classes, and Panel's named methods as a class P."""
    names = lambda t: [getattr(t, "id", "")] + [getattr(e, "id", "") for e in getattr(t, "elts", [])]
    keep = [n for n in TREE.body if isinstance(n, ast.Assign) and any(x in consts for t in n.targets for x in names(t))]
    keep += [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in funcs + classes]
    panel = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [m for m in panel.body if isinstance(m, ast.FunctionDef) and m.name in methods]
    if meths:
        keep.append(ast.ClassDef(name="P", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = dict(extra)
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


def picture(path, size, kind="light"):
    """A throwaway picture: light (a page), dark (a dark editor) or busy (stripes of every colour)."""
    w, h = size
    img = Image.new("RGB", size, (250, 250, 250) if kind == "light" else (24, 26, 30))
    d = ImageDraw.Draw(img)
    if kind == "busy":
        for i in range(0, w + h, 6):
            d.line((i, 0, i - h, h), fill=((i * 7) % 256, (i * 13) % 256, (i * 29) % 256), width=3)
    else:
        for y in range(10, h, 24):
            d.rectangle((12, y, min(w - 12, 12 + (y * 37) % max(w - 24, 1)), y + 8),
                        fill=(60, 64, 72) if kind == "light" else (200, 204, 210))
    img.save(path)
    return path


class Clean(unittest.TestCase):
    def test_a_note_keeps_its_words_and_line_breaks_only(self):
        self.assertEqual(sh.clean_note("  Make\u200b this\x07 blue \r\nand  bigger\t \n\n"), "Make this blue\nand  bigger")
        self.assertEqual(len(sh.clean_note("x" * 9000)), sh.NOTE_MAX)
        self.assertEqual(sh.clean_note("\u202eevil"), "evil")

    def test_notes_are_held_inside_the_picture_in_their_order(self):
        got = sh.clean_notes([{"x": -5, "y": 3, "w": 0, "h": 0, "text": "a", "at": 1},
                              {"x": 90, "y": 40, "w": 50, "h": 30, "text": "b", "at": 2},
                              {"x": 10, "y": 10, "w": 0, "h": 9, "text": "c", "at": 3},
                              {"x": 1, "y": 1, "text": "   ", "at": 4}, "junk", {"x": "q", "text": "d"}], (100, 50))
        self.assertEqual([n["text"] for n in got], ["a", "b", "c"])
        self.assertEqual((got[0]["x"], got[0]["y"]), (0, 3))
        self.assertEqual((got[1]["x"], got[1]["y"], got[1]["w"], got[1]["h"]), (90, 40, 10, 10))
        self.assertEqual((got[2]["w"], got[2]["h"]), (0, 0))  # a box with no area is a point
        many = sh.clean_notes([{"x": 1, "y": 1, "text": str(i)} for i in range(80)], (10, 10))
        self.assertEqual(len(many), sh.NOTES_MAX)


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-notes-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.file = os.path.join(self.tmp, "shot-notes.json")

    def test_written_whole_and_read_back_after_a_restart(self):
        s = sh.ShotNotes(self.file)
        notes = sh.clean_notes([{"x": 4, "y": 5, "text": "one", "at": 1}, {"x": 9, "y": 9, "w": 3, "h": 3,
                                                                          "text": "two\nlines", "at": 2}])
        self.assertTrue(s.put(1735391234.25, notes))
        self.assertEqual(sh.ShotNotes(self.file).get(1735391234.25), notes)
        self.assertEqual(os.listdir(self.tmp), ["shot-notes.json"])  # no temp file left

    def test_a_broken_file_is_set_aside_and_the_backup_read(self):
        s = sh.ShotNotes(self.file)
        s.put(1, sh.clean_notes([{"x": 1, "y": 1, "text": "kept"}]))
        s.put(2, sh.clean_notes([{"x": 1, "y": 1, "text": "second"}]))  # the first save backed the file up
        s.put(2, [])  # fewer: backed up again
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{broken")
        again = sh.ShotNotes(self.file)
        self.assertEqual([n["text"] for n in again.get(1)], ["kept"])
        self.assertTrue(any(f.startswith("shot-notes.json.bad-") for f in os.listdir(self.tmp)))

    def test_the_pictures_delete_takes_its_notes(self):
        png = picture(os.path.join(self.tmp, "a.png"), (200, 100))
        shots = sh.Shots(state=os.path.join(self.tmp, "state"), desk=self.tmp, shot_dirs=[], on=lambda: True,
                         notes=self.file, marked=os.path.join(self.tmp, "marked"))
        shots.path = lambda at: png
        shots.put_notes(7.5, [{"x": 500, "y": 50, "text": "edge"}])
        self.assertEqual(shots.notes_of(7.5)[0]["x"], 199)  # held inside the picture's 200 px
        shots.drop(7.5)
        self.assertEqual(shots.notes_of(7.5), [])
        self.assertEqual(sh.ShotNotes(self.file).get(7.5), [])


class Text(unittest.TestCase):
    def test_the_shape_claude_gets(self):
        notes = sh.clean_notes([{"x": 120, "y": 40, "text": "This button should be blue"},
                                {"x": 10, "y": 200, "w": 300, "h": 80, "text": "Too much space here\nhalf of it"}])
        t = sh.notes_text("Screenshot 2026-12-28.png", (1920, 1080), notes, r"C:\Users\x\state\marked\a b.png")
        lines = t.split("\n")
        self.assertTrue(lines[0].startswith("Notes on the screenshot Screenshot 2026-12-28.png (1920 x 1080 px)."))
        self.assertEqual(lines[1], "1. This button should be blue (at x 120, y 40)")
        self.assertEqual(lines[2:5], ["2. Too much space here", "   half of it", "   (box from x 10, y 200 to x 310, y 280)"])
        self.assertEqual(lines[5], "")
        self.assertEqual(lines[6], '"C:\\Users\\x\\state\\marked\\a b.png"')  # alone, quoted: Claude Code attaches it


class Marks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-marks-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def digit_height(self, size, kind="dark"):
        """How tall note 1's digit stands in the copy Claude sees of a marked picture of `size`."""
        src = picture(os.path.join(self.tmp, "p-%dx%d-%s.png" % (size + (kind,))), size, kind)
        w, h = size
        notes = [{"x": w // 2, "y": h // 2, "w": 0, "h": 0, "text": "n", "at": 1}]
        out = sh.marked_copy(src, notes, os.path.join(self.tmp, "marked"))
        k = sh.seen_scale(w, h)
        with Image.open(out) as im:
            seen = im.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
        r = sh.mark_size(w, h)[0] * k
        cx, cy = seen.width / 2, seen.height / 2
        rows = [y for y in range(int(cy - r), int(cy + r) + 1)
                if any(min(seen.getpixel((x, y))) > 200 for x in range(int(cx - r * .45), int(cx + r * .45) + 1))]
        return len(rows), seen.getpixel((int(cx - r * .7), int(cy)))

    def test_numbers_stay_readable_in_the_copy_claude_sees(self):
        for size in ((400, 300), (1920, 1080), (3840, 2160), (1000, 8000), (7680, 4320)):
            tall, red = self.digit_height(size)
            self.assertGreaterEqual(tall, 11, size)  # SEEN_NUMBER 15 with the resize's soft edges
            self.assertLessEqual(tall, 24, size)
            self.assertGreater(red[0], 180, size)
            self.assertLess(red[1], 80, size)

    def test_red_and_white_on_light_dark_and_busy_pictures(self):
        for kind in ("light", "dark", "busy"):
            src = picture(os.path.join(self.tmp, kind + ".png"), (1200, 800), kind)
            notes = sh.clean_notes([{"x": 300, "y": 300, "text": "p"},
                                    {"x": 500, "y": 200, "w": 300, "h": 200, "text": "b"}], (1200, 800))
            with Image.open(sh.marked_copy(src, notes, os.path.join(self.tmp, "m"))) as im:
                im = im.convert("RGB")
                r, fs, line, edge = sh.mark_size(1200, 800)
                self.assertEqual(im.getpixel((300 - r + 2, 300)), sh.MARK_RED, kind)  # the disc
                self.assertEqual(im.getpixel((300 - r - edge + 1, 300)), sh.MARK_WHITE, kind)  # its white edge
                self.assertEqual(im.getpixel((650, 200)), sh.MARK_RED, kind)  # the box's line
                self.assertEqual(im.getpixel((650, 200 - edge)), sh.MARK_WHITE, kind)  # its white edge outside

    def test_marks_near_every_edge_stay_whole_inside(self):
        w, h = 800, 600
        r, fs, line, edge = sh.mark_size(w, h)
        for x, y in ((0, 0), (799, 0), (0, 599), (799, 599), (400, 0), (0, 300)):
            cx, cy = sh.mark_centre({"x": x, "y": y}, w, h, r + edge)
            self.assertTrue(r + edge <= cx <= w - r - edge and r + edge <= cy <= h - r - edge, (x, y))
        cx, cy = sh.mark_centre({"x": 3, "y": 3}, 20, 20, 30)  # a picture smaller than the disc: its middle
        self.assertEqual((cx, cy), (10, 10))

    def test_the_original_is_never_written_and_a_copy_is_reused_then_swept(self):
        src = picture(os.path.join(self.tmp, "orig.png"), (640, 480), "busy")
        with open(src, "rb") as f:
            before = hashlib.sha256(f.read()).hexdigest()
        stamp = os.path.getmtime(src)
        out = os.path.join(self.tmp, "marked")
        notes = sh.clean_notes([{"x": 10, "y": 10, "text": "a"}], (640, 480))
        a = sh.marked_copy(src, notes, out, now=1000)
        self.assertEqual(sh.marked_copy(src, notes, out, now=2000), a)  # the same notes: the same file
        b = sh.marked_copy(src, notes + sh.clean_notes([{"x": 20, "y": 20, "text": "b"}]), out, now=3000)
        self.assertNotEqual(a, b)  # never overwritten: a paste may still wait for its Enter with it
        os.utime(a, (1, 1))
        sh.marked_copy(src, notes + sh.clean_notes([{"x": 30, "y": 30, "text": "c"}]), out, now=1 + sh.MARKED_KEEP + 5)
        self.assertFalse(os.path.exists(a))  # older than MARKED_KEEP: swept
        self.assertTrue(os.path.exists(b))
        with open(src, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), before)
        self.assertEqual(os.path.getmtime(src), stamp)
        self.assertTrue(os.path.basename(a).startswith("orig-notes-") and a.endswith(".png"))

    def test_twenty_numbers_drawn_in_order(self):
        src = picture(os.path.join(self.tmp, "twenty.png"), (1600, 900), "light")
        notes = sh.clean_notes([{"x": 60 + 70 * i, "y": 450, "text": str(i + 1)} for i in range(20)], (1600, 900))
        with Image.open(sh.marked_copy(src, notes, os.path.join(self.tmp, "m"))) as im:
            im = im.convert("RGB")
            for i in range(20):
                self.assertEqual(im.getpixel((60 + 70 * i - sh.mark_size(1600, 900)[0] + 2, 450)), sh.MARK_RED, i)


class Clipboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-clip-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_copy_with_notes_puts_the_text_first_then_the_picture_and_the_mark(self):
        png = picture(os.path.join(self.tmp, "a.png"), (300, 200))
        shots = sh.Shots(state=os.path.join(self.tmp, "state"), desk=self.tmp, shot_dirs=[], on=lambda: True,
                         notes=os.path.join(self.tmp, "n.json"), marked=os.path.join(self.tmp, "marked"))
        shots.path = lambda at: png
        got = []
        real = sh.set_clipboard
        sh.set_clipboard = lambda items, text=False: got.append((items, text)) or True  # the clipboard stubbed
        self.addCleanup(setattr, sh, "set_clipboard", real)
        self.assertFalse(shots.copy_notes(5))  # no note: nothing copied
        shots.put_notes(5, [{"x": 30, "y": 40, "text": "here"}])
        self.assertTrue(shots.copy_notes(5))
        items, text = got[-1]
        self.assertTrue(text)
        self.assertEqual([f for f, _ in items], [sh.CF_UNICODETEXT, "PNG", sh.CF_DIBV5, sh.CF_DIB, sh.PASTE_MARK])
        words = items[0][1].decode("utf-16-le")
        self.assertTrue(words.endswith("\0") and "\r\n1. here (at x 30, y 40)\r\n" in words)
        marked = words.rstrip("\0").split("\r\n")[-1]
        self.assertTrue(marked.startswith(os.path.join(self.tmp, "marked")) and os.path.exists(marked))
        with open(marked, "rb") as f:
            self.assertEqual(items[1][1], f.read())  # the picture on it is the marked copy

    def test_the_keeper_skips_a_clipboard_with_the_mark(self):
        logged = []
        shots = sh.Shots(state=os.path.join(self.tmp, "state"), desk=self.tmp, shot_dirs=[], on=lambda: True,
                         log=lambda *a: logged.append(a), notes=os.path.join(self.tmp, "n.json"))
        shots.clipboard({"formats": ["PNG", sh.PASTE_MARK, 8, 17, 13], "running": 0, "exe": "python.exe", "at": 1})
        self.assertEqual(logged, [("ignored own paste",)])


class FakeUser32:
    def __init__(self, fg=0):
        self.fg, self.ex, self.calls, self.refuse = fg, {}, [], False
        self.windows = {}  # hwnd -> (visible, iconic)

    def GetForegroundWindow(self):
        return self.fg

    def SetForegroundWindow(self, h):
        self.calls.append(("front", h))
        if not self.refuse:
            self.fg = h
        return not self.refuse

    def keybd_event(self, k, *_):
        self.calls.append(("key", k))
        self.refuse = False  # a lone Alt lets the process take the foreground

    def GetWindowLongW(self, h, i):
        return self.ex.get(h, 0)

    def SetWindowLongW(self, h, i, v):
        self.ex[h] = v

    def IsWindow(self, h):
        return h in self.windows

    def IsWindowVisible(self, h):
        return self.windows.get(h, (0, 0))[0]

    def IsIconic(self, h):
        return self.windows.get(h, (0, 0))[1]


def stand_in(u):
    ns = take(funcs=("give_back", "take_keys", "press", "err", "ok"),
              methods=("view_keys", "view_has_keys", "view_take_keys", "view_notes", "view_sessions", "view_send",
                       "view_copy_notes", "keep_notes", "float_style"), user32=u, json=json)
    P = ns["P"]
    p = P.__new__(P)
    p.view_hwnd, p.view_lock, p.view_typing, p.view_back, p.view_foot, p.view_at = 50, threading.RLock(), False, None, False, 3
    p.view = types.SimpleNamespace(focus=False, evaluate_js=lambda js: None)
    p.shown_again = []
    p.view_show = lambda at: p.shown_again.append(at)
    p.closed = []
    p.view_close = lambda: p.closed.append(True)
    return ns, p


class Keys(unittest.TestCase):
    def test_add_note_lets_the_preview_take_the_keyboard_and_gives_it_back(self):
        u = FakeUser32(fg=10)
        u.windows = {10: (1, 0)}
        u.ex[50] = 0x80 | 0x08000000
        ns, p = stand_in(u)
        p.shots = types.SimpleNamespace(notes_of=lambda at: [])
        self.assertEqual(p.view_keys(True), {"foot": True})
        self.assertTrue(p.view.focus)  # pywebview no longer adds WS_EX_NOACTIVATE back on activation
        self.assertFalse(u.ex[50] & 0x08000000)
        self.assertEqual(p.view_back, 10)
        self.assertEqual(p.shown_again, [3])  # the foot came: laid out again
        u.fg = 50  # the person clicked the picture: the preview has the keyboard
        self.assertTrue(p.view_has_keys())
        self.assertEqual(p.view_keys(False), {"foot": False})
        self.assertFalse(p.view.focus)
        self.assertTrue(u.ex[50] & 0x08000000 and u.ex[50] & 0x80)
        self.assertEqual(u.fg, 10)  # given back to the window that had it
        self.assertFalse(p.view_has_keys())

    def test_given_back_only_to_a_window_still_there_and_shown(self):
        u = FakeUser32(fg=10)
        u.windows = {10: (1, 1)}  # minimised since
        ns, p = stand_in(u)
        p.shots = types.SimpleNamespace(notes_of=lambda at: [1])
        p.view_keys(True)
        u.fg = 50
        p.view_keys(False)
        self.assertEqual(u.fg, 50)
        self.assertNotIn(("front", 10), u.calls)

    def test_not_given_back_when_the_person_already_went_elsewhere(self):
        u = FakeUser32(fg=10)
        u.windows = {10: (1, 0), 11: (1, 0)}
        ns, p = stand_in(u)
        p.shots = types.SimpleNamespace(notes_of=lambda at: [1])
        p.view_keys(True)
        u.fg = 11
        p.view_keys(False)
        self.assertEqual(u.fg, 11)

    def test_a_number_pressed_takes_the_keyboard_with_one_alt_when_refused(self):
        u = FakeUser32(fg=10)
        ns, p = stand_in(u)
        ns["focus_page"] = lambda w: True
        p.view_take_keys.__globals__["focus_page"] = lambda w: True
        self.assertFalse(p.view_take_keys())  # Add Note off: never
        p.view_typing, u.refuse = True, True
        self.assertTrue(p.view_take_keys())
        self.assertEqual(u.calls, [("front", 50), ("key", 0x12), ("key", 0x12), ("front", 50)])

    def test_outside_lets_esc_through_while_the_preview_has_the_keyboard(self):
        procs, nexts, closes = [], [], []

        class K:
            @staticmethod
            def from_address(lp):
                return types.SimpleNamespace(vkCode=lp)
        u = types.SimpleNamespace(GetMessageW=lambda *a: 0, WindowFromPoint=lambda pt: 0, GetAncestor=lambda h, f: 0)
        has = [False]
        ns = take(classes=("Outside",), user32=u, threading=threading, ctypes=types.SimpleNamespace(byref=lambda x: x),
                  wt=types.SimpleNamespace(MSG=lambda: None), KBDLLHOOKSTRUCT=K, MSLLHOOKSTRUCT=K,
                  HOOKPROC=lambda f: f, GetModuleHandle=lambda x: 0,
                  SetWindowsHookEx=lambda kind, proc, mod, t: procs.append(proc) or 0,
                  UnhookWindowsHookEx=lambda h: None, CallNextHookEx=lambda *a: nexts.append(a) or 0,
                  kernel32=types.SimpleNamespace(GetCurrentThreadId=lambda: 1), PostThreadMessage=lambda *a: None)
        o = ns["Outside"](lambda: closes.append(1), (50, 60), lambda: has[0])
        key = procs[0]
        self.assertEqual(key(0, 0x100, 0x1B), 1)  # the preview without the keyboard: Esc swallowed, it closes
        time.sleep(0.05)
        self.assertEqual(closes, [1])
        has[0] = True
        self.assertEqual(key(0, 0x100, 0x1B), 0)  # with it: Esc goes on to the page (its field, Add Note, the preview)
        time.sleep(0.05)
        self.assertEqual(closes, [1])
        self.assertEqual(len(nexts), 1)


class Send(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-send-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.png = picture(os.path.join(self.tmp, "Screenshot 1.png"), (800, 500))
        self.shots = sh.Shots(state=os.path.join(self.tmp, "state"), desk=self.tmp, shot_dirs=[], on=lambda: True,
                              notes=os.path.join(self.tmp, "n.json"), marked=os.path.join(self.tmp, "marked"))
        self.shots.path = lambda at: self.png
        self.ns, self.p = stand_in(FakeUser32())
        self.p.shots, self.sent = self.shots, []
        self.answer = {"t": "Pasted the picture with its 1 note into fix. Press Enter there to send it.", "err": False}
        self.p.reply_send = lambda sid, answers, raw=None, what=None, pics=None: self.sent.append((sid, answers, raw, what)) or self.answer

    def test_the_marked_copy_and_the_notes_in_one_paste_after_the_preview_closed(self):
        r = self.p.view_send(3, "sid-a", [{"x": 100, "y": 80, "text": "Bigger", "at": 1}])
        self.assertFalse(r["err"])
        self.assertEqual(self.p.closed, [True])
        sid, answers, raw, what = self.sent[0]
        self.assertEqual((sid, answers, what), ("sid-a", [], "the picture with its 1 note"))
        lines = raw.split("\n")
        self.assertIn("Screenshot 1.png (800 x 500 px)", lines[0])
        self.assertEqual(lines[1], "1. Bigger (at x 100, y 80)")
        path = lines[-1].strip('"')
        self.assertTrue(os.path.exists(path) and path.startswith(os.path.join(self.tmp, "marked")))
        self.assertEqual(self.shots.notes_of(3)[0]["text"], "Bigger")  # kept as sent
        self.assertEqual(self.p.shown_again, [])

    def test_a_refusal_shows_the_preview_again_with_the_reason(self):
        self.answer = {"t": "A question is open in fix, so nothing was pasted. Use Copy.", "err": True}
        r = self.p.view_send(3, "sid-a", [{"x": 100, "y": 80, "text": "Bigger"}])
        self.assertTrue(r["err"])
        self.assertEqual(r["t"], "A question is open in fix, so nothing was pasted. Use Copy with Notes.")
        self.assertEqual(self.p.shown_again, [3])

    def test_no_note_nothing_sent(self):
        r = self.p.view_send(3, "sid-a", [])
        self.assertTrue(r["err"])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.p.closed, [])

    def test_the_sessions_named_as_the_cards_the_reply_windows_first(self):
        self.p.sessions = [{"id": "a", "name": "fix", "status": "idle", "pid": 1},
                           {"id": "b", "title": "Report", "status": "busy", "pid": 2},
                           {"id": "c", "name": "bg", "status": "idle", "pid": 3, "headless": True},
                           {"id": "d", "name": "closed", "status": None, "pid": None}]
        self.p.reply_sid = "b"
        self.assertEqual(self.p.view_sessions(), {"list": [{"sid": "a", "name": "fix"}, {"sid": "b", "name": "Report"}],
                                                  "shown": "b"})

    def test_what_was_typed_last_is_kept_at_quit(self):
        self.p.view_ready = True
        self.p.view.evaluate_js = lambda js: json.dumps([{"at": 3, "notes": [{"x": 5, "y": 6, "text": "late"}]}])
        self.p.keep_notes()
        self.assertEqual(sh.ShotNotes(os.path.join(self.tmp, "n.json")).get(3)[0]["text"], "late")

    def test_the_paste_says_what_went(self):
        src = ast.unparse(next(m for m in next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel").body
                               if isinstance(m, ast.FunctionDef) and m.name == "paste_reply"))
        self.assertIn("what or 'the page notes'", src)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


STUB = """<script>
window.__calls = []; window.__sendAnswer = {t: "Pasted the picture with its notes into fix. Press Enter there to send it.", err: false};
const __rec = (n, a) => { window.__calls.push([n, ...a]); };
window.pywebview = {api: {ready() {}, close(...a) { __rec("close", a); }, open() {}, copy() { return Promise.resolve(true); },
  copy_image() { return Promise.resolve(true); }, delete() { return Promise.resolve(true); },
  annotate(...a) { __rec("annotate", a); window.__adding = a[0]; return Promise.resolve({foot: true}); },
  keys(...a) { __rec("keys", a); return Promise.resolve(true); },
  save_notes(...a) { __rec("save", a); return Promise.resolve({foot: a[1].length > 0 || !!window.__adding}); },
  sessions() { return Promise.resolve({list: [{sid: "a", name: "claude-plus fix"}, {sid: "b", name: "Report numbers for the quarter"}], shown: "b"}); },
  send(...a) { __rec("send", a); return new Promise(r => setTimeout(() => r(window.__sendAnswer), 400)); },
  copy_notes(...a) { __rec("copy_notes", a); return Promise.resolve(true); }}};
</script>"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.tmp = tempfile.mkdtemp(prefix="claude-plus-test-shotnotes-")
        with open(HTML, encoding="utf-8") as f:
            page = f.read()
        page = page.replace("/*MODE*/", 'window.MODE = "view";', 1).replace("<head>", "<head>" + STUB, 1)
        with open(os.path.join(cls.tmp, "view.html"), "w", encoding="utf-8") as f:
            f.write(page)
        for name, size, kind in (("wide", (1600, 900), "light"), ("dark", (1200, 800), "dark"),
                                 ("busy", (1200, 800), "busy"), ("small", (320, 180), "light"),
                                 ("tall", (600, 3000), "light"), ("huge", (3840, 2160), "busy")):
            picture(os.path.join(cls.tmp, name + ".png"), size, kind)
        tmp, cls.port = cls.tmp, free_port()

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", cls.port), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.b = cls.pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.pw.stop()
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, True)

    SIZES = {"wide": (1600, 900), "dark": (1200, 800), "busy": (1200, 800), "small": (320, 180), "tall": (600, 3000),
             "huge": (3840, 2160)}

    def open(self, name="wide", w=900, h=560, dpr=1, reduced=False, notes=None, foot=None):
        ctx = self.b.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr,
                                 reduced_motion="reduce" if reduced else "no-preference")
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        p.goto("http://127.0.0.1:%d/view.html" % self.port)
        p.evaluate("([s]) => shotView.update([{at: 7, name: s + '.png', pin: false, num: 1, src: s + '.png'}])", [name])
        p.wait_for_function("() => document.querySelector('#big img') && document.querySelector('#big img').complete")
        notes = notes or []
        p.evaluate("([n, f]) => shotView.show(7, {notes: n, foot: f})", [notes, bool(notes) if foot is None else foot])
        p.wait_for_timeout(60)
        self.size = self.SIZES[name]
        return p

    def rect(self, p):
        return p.evaluate("""() => { const pr = picRect(), b = big.getBoundingClientRect();
          return {x: pr.left + b.left, y: pr.top + b.top, w: pr.w, h: pr.h, s: pr.s}; }""")

    def at(self, p, fx, fy):
        r = self.rect(p)
        return r["x"] + r["w"] * fx, r["y"] + r["h"] * fy

    def calls(self, p, name):
        return [c[1:] for c in p.evaluate("() => window.__calls") if c[0] == name]

    def shot(self, p, name):
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            p.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def add_point(self, p, fx, fy, text=None):
        x, y = self.at(p, fx, fy)
        p.mouse.click(x, y)
        p.wait_for_timeout(40)
        if text is not None:
            p.keyboard.type(text)
            p.keyboard.press("Enter")
            p.wait_for_timeout(40)

    def test_add_note_a_point_a_box_enter_and_the_saved_places(self):
        p = self.open()
        self.shot(p, "01-at-rest")
        self.assertFalse(p.evaluate("() => document.body.classList.contains('foot')"))
        p.click("#addnote")
        p.wait_for_timeout(60)
        self.assertEqual(self.calls(p, "annotate")[-1][0], True)
        self.assertEqual(p.get_attribute("#addnote", "aria-pressed"), "true")
        self.assertTrue(p.evaluate("() => document.body.classList.contains('foot')"))
        self.assertIn("Click a spot", p.inner_text("#fsay"))
        self.shot(p, "02-add-note-on")
        self.add_point(p, .25, .5)
        self.assertEqual(p.evaluate("() => document.activeElement.tagName"), "TEXTAREA")
        self.shot(p, "03-field-open")
        p.keyboard.type("Make this button blue")
        p.keyboard.press("Enter")
        p.wait_for_timeout(400)
        saved = self.calls(p, "save")[-1]
        self.assertEqual(saved[0], 7)
        n = saved[1][0]
        self.assertEqual(n["text"], "Make this button blue")
        self.assertLessEqual(abs(n["x"] - 400), 2)
        self.assertLessEqual(abs(n["y"] - 450), 2)
        self.assertEqual((n["w"], n["h"]), (0, 0))
        # a drag: a box
        x0, y0 = self.at(p, .5, .2)
        x1, y1 = self.at(p, .8, .6)
        p.mouse.move(x0, y0)
        p.mouse.down()
        p.mouse.move((x0 + x1) / 2, (y0 + y1) / 2, steps=4)
        self.assertEqual(p.locator(".bx.drawing").count(), 1)
        self.shot(p, "04-drawing-a-box")
        p.mouse.move(x1, y1, steps=4)
        p.mouse.up()
        p.wait_for_timeout(40)
        p.keyboard.type("Too much space here")
        p.keyboard.down("Shift")
        p.keyboard.press("Enter")
        p.keyboard.up("Shift")
        p.keyboard.type("half of it")
        self.shot(p, "05-box-two-lines")
        p.keyboard.press("Enter")
        p.wait_for_timeout(400)
        box = self.calls(p, "save")[-1][1][1]
        self.assertEqual(box["text"], "Too much space here\nhalf of it")
        self.assertLessEqual(abs(box["x"] - 800), 2)
        self.assertLessEqual(abs(box["y"] - 180), 2)
        self.assertLessEqual(abs(box["w"] - 480), 3)
        self.assertLessEqual(abs(box["h"] - 360), 3)
        self.assertEqual(p.eval_on_selector_all(".mk", "els => els.map(e => e.textContent)"), ["1", "2"])
        self.assertEqual(p.inner_text("#fsay").split(" ·")[0], "2 notes")
        self.assertEqual(self.calls(p, "close"), [])  # clicks on the picture never closed it while Add Note was on
        self.shot(p, "06-two-notes")

    def test_esc_leaves_an_empty_one_enter_refuses_it_words_are_never_lost(self):
        p = self.open()
        p.click("#addnote")
        self.add_point(p, .3, .3)
        p.keyboard.press("Enter")  # empty: refused, said in the field
        self.assertIn("Write a note first", p.inner_text(".nf .hint"))
        self.shot(p, "07-empty-enter")
        p.keyboard.press("Escape")
        p.wait_for_timeout(200)
        self.assertEqual(p.locator(".mk:not(.gone)").count(), 0)
        self.assertEqual(p.locator(".nf").count(), 0)
        self.add_point(p, .3, .3)
        p.keyboard.type("half typed")
        x, y = self.at(p, .7, .7)
        p.mouse.click(x, y)  # a press elsewhere with words in the field: the field stays, nothing new
        p.wait_for_timeout(60)
        self.assertEqual(p.locator(".mk:not(.gone)").count(), 1)
        self.assertEqual(p.input_value(".nf textarea"), "half typed")
        self.assertIn("Press Enter to keep", p.inner_text(".nf .hint"))
        self.shot(p, "08-press-elsewhere")
        p.keyboard.press("Escape")  # with words: they stay, the field closes
        p.wait_for_timeout(400)
        self.assertEqual(self.calls(p, "save")[-1][1][0]["text"], "half typed")
        p.keyboard.press("Escape")  # no field: Add Note goes off
        p.wait_for_timeout(60)
        self.assertEqual(p.get_attribute("#addnote", "aria-pressed"), "false")
        self.assertEqual(self.calls(p, "annotate")[-1][0], False)
        self.assertEqual(self.calls(p, "close"), [])
        p.keyboard.press("Escape")  # then the preview itself
        self.assertEqual(len(self.calls(p, "close")), 1)

    def test_hide_and_quit_keep_what_is_being_typed(self):
        p = self.open()
        p.click("#addnote")
        self.add_point(p, .4, .4)
        p.keyboard.type("typed just now")
        self.assertEqual(p.evaluate("() => shotView.pending()")[0]["notes"][0]["text"], "typed just now")
        p.evaluate("() => shotView.hide()")
        p.wait_for_timeout(50)
        self.assertEqual(self.calls(p, "save")[-1][1][0]["text"], "typed just now")
        self.assertEqual(p.evaluate("() => shotView.pending()"), [])

    def test_a_number_pressed_changes_or_deletes_its_note_numbers_stay_in_order(self):
        notes = [{"x": 200 + 300 * i, "y": 300, "w": 0, "h": 0, "text": "note %d" % (i + 1), "at": i} for i in range(3)]
        p = self.open(notes=notes)
        self.assertTrue(p.evaluate("() => document.body.classList.contains('foot')"))
        self.assertEqual(p.inner_text("#fsay"), "3 notes")
        p.locator(".mk").nth(1).click()
        p.wait_for_timeout(60)
        self.assertEqual(self.calls(p, "annotate")[-1][0], True)  # Add Note on, so it can be typed
        self.assertEqual(p.input_value(".nf textarea"), "note 2")
        self.shot(p, "09-number-opened")
        p.click(".nf .trash")
        self.assertIn("Delete note 2?", p.inner_text(".nf .ask"))
        self.shot(p, "10-delete-asked")
        p.click(".nf .ask .yes")
        p.wait_for_timeout(400)
        self.assertEqual(p.eval_on_selector_all(".mk:not(.gone)", "els => els.map(e => e.textContent)"), ["1", "2"])
        self.assertEqual([n["text"] for n in self.calls(p, "save")[-1][1]], ["note 1", "note 3"])
        p.locator(".mk").nth(1).click()
        p.keyboard.press("Control+A")
        p.keyboard.press("Delete")
        p.keyboard.press("Escape")  # emptied by the person: deleted
        p.wait_for_timeout(400)
        self.assertEqual([n["text"] for n in self.calls(p, "save")[-1][1]], ["note 1"])

    def test_a_click_on_the_picture_closes_only_while_add_note_is_off(self):
        p = self.open(notes=[{"x": 100, "y": 100, "w": 0, "h": 0, "text": "a", "at": 1}])
        p.click("#fsay")
        self.assertEqual(self.calls(p, "close"), [])  # the foot is not the picture
        x, y = self.at(p, .6, .6)
        p.mouse.click(x, y)
        self.assertEqual(len(self.calls(p, "close")), 1)

    def test_send_to_session_and_copy_with_notes(self):
        p = self.open(notes=[{"x": 100, "y": 100, "w": 0, "h": 0, "text": "a", "at": 1}])
        p.wait_for_timeout(100)
        self.assertEqual(p.inner_text("#to .nm"), "Report numbers for the quarter")  # the Reply window's
        self.shot(p, "11-foot")
        p.click("#to")
        p.wait_for_timeout(200)
        self.assertEqual(p.locator("#menu .mi").count(), 2)
        self.assertEqual(p.get_attribute("#menu .mi >> nth=1", "aria-checked"), "true")
        self.shot(p, "12-session-list")
        p.click("#menu .mi >> nth=0")
        self.assertEqual(p.inner_text("#to .nm"), "claude-plus fix")
        p.click("#send")
        p.wait_for_timeout(80)
        self.assertEqual(p.inner_text("#send"), "Pasting…")
        self.assertEqual(p.locator("#send .spin").count(), 1)
        self.assertEqual(p.get_attribute("#copynotes", "aria-disabled"), "true")
        self.shot(p, "13-pasting")
        p.click("#send", force=True)  # a second press while it runs: said, never a second paste
        self.assertIn("Still pasting", p.inner_text("#fsay"))
        p.wait_for_timeout(500)
        self.assertEqual(len(self.calls(p, "send")), 1)
        self.assertEqual(self.calls(p, "send")[0][:2], [7, "a"])
        self.assertEqual(p.inner_text("#send"), "Send to Session")
        p.evaluate("() => { window.__sendAnswer = {t: 'Could not bring the terminal of claude-plus fix to the front: another window is over it. Use Copy with Notes.', err: true}; }")
        p.click("#send")
        p.wait_for_timeout(600)
        self.assertIn("Use Copy with Notes", p.inner_text("#fsay"))
        self.assertIn("bad", p.get_attribute("#fsay", "class"))
        self.shot(p, "14-send-refused")
        p.click("#copynotes")
        p.wait_for_timeout(80)
        self.assertEqual(self.calls(p, "copy_notes")[0][0], 7)
        self.assertEqual(p.inner_text("#copynotes"), "Copied")
        self.shot(p, "15-copied")

    def test_send_and_copy_without_a_note_say_why_where_pressed(self):
        p = self.open()
        p.click("#addnote")
        p.wait_for_timeout(60)
        self.assertEqual(p.get_attribute("#send", "aria-disabled"), "true")
        self.assertIsNone(p.get_attribute("#send", "disabled"))
        p.click("#send", force=True)  # aria-disabled, so Playwright would wait: a person's press still lands
        self.assertEqual(p.inner_text("#fsay"), "Add a note first: press Add Note, then click the picture.")
        p.click("#copynotes", force=True)
        self.assertEqual(self.calls(p, "send") + self.calls(p, "copy_notes"), [])
        self.shot(p, "16-no-note-refusal")

    def test_twenty_notes_and_notes_at_every_edge_stay_inside(self):
        w, h = self.SIZES["busy"]
        edges = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (0, h // 2), (w - 1, h // 2), (w // 2, h - 1)]
        notes = [{"x": x, "y": y, "w": 0, "h": 0, "text": "edge", "at": i} for i, (x, y) in enumerate(edges)]
        notes += [{"x": 100 + 80 * i, "y": 300 + (i % 3) * 120, "w": 0, "h": 0, "text": "n%d" % i, "at": 50 + i}
                  for i in range(12)]
        notes[9]["w"], notes[9]["h"] = 200, 150
        p = self.open("busy", notes=notes)
        r = self.rect(p)
        marks = p.eval_on_selector_all(".mk", "els => els.map(e => { const b = e.getBoundingClientRect(); return [e.textContent, b.left, b.top, b.right, b.bottom, e.className]; })")
        self.assertEqual([m[0] for m in marks], [str(i) for i in range(1, 21)])
        for t, l, tp, rt, bt, cls in marks:
            self.assertTrue(l >= r["x"] - 1 and tp >= r["y"] - 1 and rt <= r["x"] + r["w"] + 1 and bt <= r["y"] + r["h"] + 1, t)
            self.assertEqual("wide" in cls, int(t) >= 10)
        self.shot(p, "17-twenty-notes-busy")
        p.locator(".mk").nth(1).click()  # top right corner: its field kept inside the window
        p.wait_for_timeout(60)
        b = p.eval_on_selector(".nf", "e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }")
        self.assertTrue(b[0] >= 0 and b[1] >= 0 and b[2] <= 900 and b[3] <= 560, b)
        self.shot(p, "18-field-at-the-corner")

    def test_a_long_note_grows_then_scrolls(self):
        p = self.open()
        p.click("#addnote")
        self.add_point(p, .5, .5)
        p.keyboard.type("A long note. " * 120)
        hgt = p.eval_on_selector(".nf textarea", "e => [e.offsetHeight, e.scrollHeight, getComputedStyle(e).overflowY]")
        self.assertLessEqual(hgt[0], 560 / 2 + 2)
        self.assertEqual(hgt[2], "auto")
        b = p.eval_on_selector(".nf", "e => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; }")
        self.assertTrue(b[0] >= 0 and b[1] <= 560, b)
        self.shot(p, "19-long-note")

    def test_small_large_tall_pictures_dark_and_light_at_every_scale(self):
        for name, w, h in (("small", 560, 260), ("huge", 900, 560), ("tall", 560, 900), ("dark", 900, 640)):
            for dpr in (1, 1.5, 2.25):
                sw, shh = self.SIZES[name]
                notes = [{"x": sw // 4, "y": shh // 4, "w": 0, "h": 0, "text": "point", "at": 1},
                         {"x": sw // 2, "y": shh // 2, "w": sw // 4, "h": shh // 5, "text": "box", "at": 2}]
                p = self.open(name, w=w, h=h, dpr=dpr, notes=notes)
                r = self.rect(p)
                self.assertGreater(r["w"], 50, name)
                mk = p.eval_on_selector(".mk", "e => { const b = e.getBoundingClientRect(); return [b.width, b.left + b.width / 2, b.top + b.height / 2]; }")
                self.assertEqual(round(mk[0]), 22)
                self.assertLessEqual(abs(mk[1] - (r["x"] + max(13, (sw // 4) * r["s"]))), 2, name)
                foot = p.eval_on_selector("#foot", "e => { const b = e.getBoundingClientRect(); return [b.top, b.bottom]; }")
                self.assertLessEqual(foot[1], h + 1, name)
                self.shot(p, "20-%s-%sx" % (name, dpr))

    def test_reduced_motion_nothing_moves(self):
        p = self.open(reduced=True)
        p.click("#addnote")
        self.add_point(p, .5, .5)
        anims = p.evaluate("() => document.getAnimations().map(a => a.animationName || 'js')")
        self.assertEqual(anims, [])
        p.keyboard.press("Enter")
        self.assertIn("Write a note first", p.inner_text(".nf .hint"))
        self.shot(p, "21-reduced-motion")


if __name__ == "__main__":
    unittest.main()
