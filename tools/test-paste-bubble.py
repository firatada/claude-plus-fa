# The mascot's "Still not sent. Press Enter to send it." bubble (agent-panel.pyw paste_mark(), paste_check(), paste_look(),
# paste_view(), watch_pastes(), watch_bubble(), paste_sign(), paste_stands()): asked 2026-12-28, it shows only once a
# paste has waited PASTE_LATE (30 s) with no Enter and no change in its prompt box, never when the pasted text was taken
# out of the box, by time alone when the screen cannot be read; it goes with the submit (the session's latest prompt
# is no longer the one before the paste), a replacing paste, the session closing, or the cap; no sound anywhere; no
# turn of its watchers while no paste waits. Fake sessions, a fake screen and a fake transcript reader; no window, no
# console, no session of the maintainer's. The guards marked "old code" fail on the bubble of 9a7c407.
# Since the maintainer's report of 2026-12-28 (a bubble stood after its text was taken out, "close it"): the text gone
# from the box takes a shown bubble away at once; a prompt queued while Claude works counts from its enqueue line, on
# a real transcript in Claude Code's real order of lines (last_prompt() itself); a click on the bubble closes it for
# that paste for good (bubble_closed()). The guards marked "6618b68" fail on the code before that.
#   python -I tools/test-paste-bubble.py
import ast, datetime, json, os, re, shutil, sys, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("prompt_id", "paste_mark", "paste_check", "paste_look", "paste_view", "find", "watch_pastes", "watch_bubble")
LATER = ("bubble_closed",)  # taken when there (the click, 2026-12-28); its tests fail without it
TOP = ("PASTE_LATE", "PASTE_BUBBLE_MAX", "PASTE_LOOK", "PASTE_WATCH", "BUBBLE_EVERY", "PROMPT_RULE", "PROMPT_ROW",
       "PASTED_TOKEN", "squeeze", "paste_sign", "paste_stands", "prompt_rows", "screen_prompt_text")
REAL = ("PEEK_TAIL", "PEEK_MORE", "PEEK_CHARS", "PASTED", "prompt_words", "flat", "typed_prompt", "text_of", "stamp",
        "last_prompt")  # the transcript reader itself, for the real order of lines
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)  # once: the file is large
RULE = "─" * 30


def rows(text):
    """A console screen with Claude Code's prompt box holding text."""
    return ["Claude did something.", "", RULE, "❯ " + text, RULE, "  ? for shortcuts"]


class Guard:
    def __init__(self, *a):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make(real=False):
    """A stand-in panel with the real paste methods; real: with the real last_prompt() reading files."""
    tree = TREE
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in NAMES + LATER]
    have = {n.name for n in keep}
    missing = set(NAMES) - have
    if missing:
        raise AssertionError("Panel has no %s" % ", ".join(sorted(missing)))

    def named(n):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            return n.name in want
        return isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in want
    want = TOP + (REAL if real else ())
    top = [n for n in tree.body if named(n)]
    got = {getattr(n, "name", None) or n.targets[0].id for n in top}
    if set(want) - got:
        raise AssertionError("agent-panel.pyw has no %s" % ", ".join(sorted(set(want) - got)))
    last, screen = {}, {}
    ns = {"time": time, "re": re, "threading": threading, "LoopGuard": Guard, "os": os, "json": json,
          "datetime": datetime, "last_prompt": lambda path, cache, queued=False: last.get(path),
          "console_rows": lambda pid: screen.get(pid)}
    exec(compile(ast.Module(body=top + keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    pushed = []
    p = type("P", (), {n: ns[n] for n in NAMES + LATER if n in have})()
    p.sessions = [{"id": "a", "path": "pa", "status": "idle", "pid": 11},
                  {"id": "b", "path": "pb", "status": "idle", "pid": 22}]
    p.pastes, p.paste_last = {}, {}
    p.paste_wake, p.bubble_wake = threading.Event(), threading.Event()
    p.push = lambda: pushed.append(1)
    p.pushed, p.bubble_on = pushed, None
    last["pa"], last["pb"] = {"id": "u1"}, {"id": "w1"}
    return p, last, screen, ns


def age(p, sid, seconds):
    """As if the paste in sid had been made, and its box last changed, `seconds` ago."""
    p.pastes[sid]["at"] -= seconds
    p.pastes[sid]["changed"] -= seconds


TOKEN = "[Pasted text #1 +6 lines]"


class Late(unittest.TestCase):
    def test_the_value(self):
        _, _, _, ns = make()
        self.assertEqual(ns["PASTE_LATE"], 30)

    def test_nothing_before_30_s(self):  # old code: the bubble showed at once
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        self.assertIsNone(p.paste_view())
        age(p, "a", 29)
        self.assertFalse(p.paste_look())
        self.assertIsNone(p.paste_view())
        age(p, "a", 1.1)
        self.assertTrue(p.paste_look())
        self.assertEqual(p.paste_view()["name"], "alpha")

    def test_a_change_in_the_box_starts_the_count_again(self):  # old code: no count at all
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 20)
        p.paste_look()
        screen[11] = rows(TOKEN + " and one more thing")  # typed after the paste
        p.paste_look()
        age(p, "a", 20)  # 40 s after the paste, 20 s after the change
        p.paste_look()
        self.assertIsNone(p.paste_view())
        age(p, "a", 10.1)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())

    def test_a_wider_wrap_is_no_change(self):
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN + " and then")
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN + " and then")
        age(p, "a", 31)
        screen[11] = [RULE, "❯ [Pasted text #1", "+6 lines] and", "then", RULE]  # the same text wrapped elsewhere
        p.paste_look()
        self.assertIsNotNone(p.paste_view())

    def test_a_shown_bubble_hides_on_a_change_and_comes_back_30_s_later(self):
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 31)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())
        screen[11] = rows(TOKEN + " x")
        self.assertTrue(p.paste_look())
        self.assertIsNone(p.paste_view())
        age(p, "a", 30.1)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())

    def test_enter_at_5_s_shows_nothing_ever(self):  # old code: shown from the paste until the Enter
        p, last, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 5)
        last["pa"] = {"id": "u2"}  # the Enter: the transcript's newest prompt is a new one
        screen[11] = rows("")
        p.paste_check()
        self.assertEqual(p.pastes, {})  # gone before it could ever show
        for _ in range(3):
            p.paste_look()
            p.paste_check()
            self.assertIsNone(p.paste_view())

    def test_the_text_taken_out_shows_nothing(self):  # old code: shown, then left only at the cap
        p, _, screen, _ = make()
        screen[11] = rows("please look " + TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", "please look " + TOKEN)
        age(p, "a", 10)
        screen[11] = rows("please look ")  # the paste deleted, the typed words kept
        self.assertFalse(p.paste_look())  # nothing was shown, so nothing went
        self.assertEqual(p.pastes, {})  # 6618b68: kept, and dropped only 30 s later
        self.assertIsNone(p.paste_view())

    def test_an_emptied_box_without_a_sign_shows_nothing(self):
        p, _, screen, _ = make()
        screen[11] = rows("short text")
        p.paste_mark("a", "alpha", "u1", None, "short text")
        screen[11] = rows("")
        p.paste_look()
        self.assertEqual(p.pastes, {})
        self.assertIsNone(p.paste_view())

    def test_unreadable_shows_by_time_alone(self):
        p, _, screen, _ = make()  # no screen for pid 11: console_rows() gives None
        p.paste_mark("a", "alpha", "u1", None, None)
        age(p, "a", 29)
        p.paste_look()
        self.assertIsNone(p.paste_view())
        age(p, "a", 1.1)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())

    def test_a_question_in_the_box_place_counts_as_unreadable(self):
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        screen[11] = ["Do you want to proceed?", "❯ 1. Yes", "  2. No"]  # no prompt box
        age(p, "a", 30.1)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())


class Sign(unittest.TestCase):
    def test_the_new_folded_paste_is_the_sign(self):
        _, _, _, ns = make()
        sign = ns["paste_sign"]("[Pasted text #1 +3 lines] ok", "[Pasted text #1 +3 lines] ok [Pasted text #2 +9 lines]",
                                "whatever")
        self.assertEqual(sign, "[Pastedtext#2+9lines]")

    def test_an_inline_paste_is_its_own_start(self):
        _, _, _, ns = make()
        self.assertEqual(ns["paste_sign"]("", "yes do it", "yes do it"), "yesdoit")

    def test_unknown(self):
        _, _, _, ns = make()
        self.assertIsNone(ns["paste_sign"](None, None, "text"))
        self.assertIsNone(ns["paste_sign"]("", "something else", "text"))

    def test_stands(self):
        _, _, _, ns = make()
        st = ns["paste_stands"]
        self.assertTrue(st("[Pastedtext#2+9lines]", "go [Pasted text #2 +9 lines]"))
        self.assertFalse(st("[Pastedtext#2+9lines]", "go"))
        self.assertIsNone(st("[Pastedtext#2+9lines]", None))
        self.assertTrue(st(None, "x"))
        self.assertFalse(st(None, ""))


class Bubble(unittest.TestCase):
    def test_it_goes_with_the_prompt_in_the_transcript(self):
        p, last, screen, _ = make()
        p.paste_mark("a", "alpha", "u1")
        age(p, "a", 31)
        p.paste_look()
        self.assertEqual(p.paste_view()["name"], "alpha")
        self.assertFalse(p.paste_check())
        last["pa"] = {"id": "u2"}
        self.assertTrue(p.paste_check())  # a shown bubble went: the page and the bubble are told
        self.assertIsNone(p.paste_view())

    def test_a_paste_already_sent_shows_no_bubble(self):
        p, last, _, _ = make()
        last["pa"] = {"id": "u2"}  # sent before the send call came back
        p.paste_mark("a", "alpha", "u1")
        self.assertEqual(p.pastes, {})

    def test_a_first_prompt_in_a_session_with_none_ends_it_too(self):
        p, last, _, _ = make()
        last["pa"] = None
        p.paste_mark("a", "alpha", None)
        self.assertIn("a", p.pastes)
        last["pa"] = {"id": "u1"}
        p.paste_check()
        self.assertEqual(p.pastes, {})

    def test_a_second_paste_replaces_the_first_and_two_sessions_show_the_latest(self):
        p, last, _, _ = make()
        p.paste_mark("a", "alpha", "u1")
        time.sleep(0.01)
        p.paste_mark("b", "bravo", "w1")
        age(p, "a", 31)
        age(p, "b", 31)
        p.paste_look()
        self.assertEqual(p.paste_view()["name"], "bravo")
        last["pb"] = {"id": "w2"}
        p.paste_check()
        self.assertEqual(p.paste_view()["name"], "alpha")  # the older one is still waiting for its Enter
        p.paste_mark("a", "alpha again", "u1")  # a new paste in the same session replaces its own, counted afresh
        self.assertEqual((len(p.pastes), p.paste_view()), (1, None))

    def test_closing_the_session_removes_it(self):
        p, _, _, _ = make()
        p.paste_mark("a", "alpha", "u1")
        p.sessions[0]["status"] = None
        p.paste_check()
        self.assertEqual(p.pastes, {})
        p.paste_mark("b", "bravo", "w1")
        p.sessions = [s for s in p.sessions if s["id"] != "b"]  # gone from the list altogether
        p.paste_check()
        self.assertEqual(p.pastes, {})

    def test_the_cap_counts_from_the_last_change(self):
        p, _, _, ns = make()
        p.paste_mark("a", "alpha", "u1")
        self.assertEqual(ns["PASTE_BUBBLE_MAX"], 300)
        age(p, "a", 301)
        p.paste_check()
        self.assertEqual(p.pastes, {})

    def test_the_words(self):
        p, _, _, _ = make()
        p.paste_mark("a", "alpha", "u1")
        age(p, "a", 31)
        p.paste_look()
        v = p.paste_view()
        self.assertEqual((v["sid"], v["t"]), ("a", "Still not sent. Press Enter to send it."))


class Quiet(unittest.TestCase):
    def test_no_turn_of_the_watchers_while_no_paste_waits(self):  # old code: the bubble's loop every 0.25 s
        p, _, _, _ = make()
        turns = {"check": 0, "bubble": 0}
        p.paste_check = lambda: turns.__setitem__("check", turns["check"] + 1)
        p.bubble_turn = lambda: turns.__setitem__("bubble", turns["bubble"] + 1)
        for f in (p.watch_pastes, p.watch_bubble):
            threading.Thread(target=f, daemon=True).start()
        time.sleep(1.2)
        self.assertEqual(turns, {"check": 0, "bubble": 1})  # the bubble's first turn hides it, then it waits

    def test_no_sound_anywhere(self):  # old code: paste-enter.wav played through winsound
        tree = TREE
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        for m in cls.body:
            if isinstance(m, ast.FunctionDef) and (m.name.startswith("paste_") or "bubble" in m.name):
                self.assertNotIn("winsound", ast.unparse(m), m.name)
        self.assertNotIn("PASTE_SOUND", SRC)
        self.assertNotIn("paste-enter", SRC)
        self.assertFalse(os.path.exists(os.path.join(ROOT, "mascot", "paste-enter.wav")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "tools", "paste-sound.py")))
        for f in ("install.py", "uninstall.py", "agent-panel-update.py"):
            with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                self.assertNotIn("paste-enter", fh.read(), f)


class Gone(unittest.TestCase):
    """The text gone from the prompt box takes the bubble away at once (the maintainer's report, 2026-12-28)."""

    def test_a_shown_bubble_goes_at_the_first_look_that_sees_the_text_gone(self):  # 6618b68: hidden, kept 30 s more
        p, _, screen, _ = make()
        screen[11] = rows("check this " + TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", "check this " + TOKEN)
        age(p, "a", 31)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())
        screen[11] = rows("check this ")  # the paste taken out of the box, the typed words left
        self.assertTrue(p.paste_look())  # a shown bubble went: the page and the bubble are told
        self.assertEqual(p.pastes, {})
        self.assertIsNone(p.paste_view())

    def test_an_emptied_box_takes_it_too(self):
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 31)
        p.paste_look()
        screen[11] = rows("")
        self.assertTrue(p.paste_look())
        self.assertEqual(p.pastes, {})

    def test_unreadable_while_shown_keeps_it(self):
        p, _, screen, _ = make()
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 31)
        p.paste_look()
        del screen[11]  # the console can no longer be read: nothing is known, nothing changes
        self.assertFalse(p.paste_look())
        self.assertIsNotNone(p.paste_view())

    def test_the_box_is_looked_at_every_half_second_while_the_bubble_shows(self):  # 6618b68: every 2 s
        p, _, _, ns = make()
        p.paste_mark("a", "alpha", "u1")
        p.pastes["a"]["shown"] = time.time()
        looks = []
        p.paste_look = lambda: looks.append(time.time()) and False
        p.paste_check = lambda: False
        threading.Thread(target=p.watch_pastes, daemon=True).start()
        time.sleep(1.3)
        p.pastes.clear()
        self.assertGreaterEqual(len(looks), 2, looks)
        self.assertLessEqual(ns["PASTE_WATCH"], 0.5)


def line(**o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")) + "\n"  # compact, as Claude Code writes


def user(uuid, text, at="2026-12-28T10:00:00.000Z"):
    return line(type="user", uuid=uuid, timestamp=at, message={"role": "user", "content": text})


def enqueue(text, at="2026-12-28T10:01:00.000Z"):
    return line(type="queue-operation", operation="enqueue", timestamp=at, sessionId="s", content=text)


def absorbed(text, uuid, at="2026-12-28T10:02:00.000Z"):
    """What Claude Code writes when its turn takes a queued prompt in: the remove, then the attachment that carries it
    (its timestamp the enqueue's, written later). Measured 2026-12-28 on the maintainer's transcripts, structure only."""
    return line(type="queue-operation", operation="remove", reason="absorbed_mid_turn", timestamp=at, sessionId="s",
                content=text, commandUuid="c-" + uuid, deliveryId="d") + \
        line(type="attachment", uuid=uuid, timestamp="2026-12-28T10:01:00.000Z",
             attachment={"type": "queued_command", "prompt": text, "origin": {"kind": "human"}})


class Queue(unittest.TestCase):
    """A prompt sent while Claude works, on a real transcript file read by the real last_prompt(), lines in the order
    Claude Code writes them: "enqueue" at the Enter, "remove" "absorbed_mid_turn" and the queued_command attachment
    only when the turn takes it in (0.04 s to 337 s later, median 6.5 s, over 257 measured)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cpfa-paste-")
        self.path = os.path.join(self.dir, "s.jsonl")
        self.p, _, self.screen, self.ns = make(real=True)
        self.p.sessions[0]["path"] = self.path
        self.write(user("u1", "an earlier prompt"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, text):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(text)
        st = os.stat(self.path)
        os.utime(self.path, (st.st_atime, st.st_mtime + 1))  # the reader's cache keys on size and time

    def paste(self, shown=False):
        p = self.p
        p.paste_mark("a", "alpha", p.prompt_id(p.sessions[0]))
        if shown:
            age(p, "a", 31)
            p.paste_look()
            self.assertIsNotNone(p.paste_view())
        self.assertIn("a", p.pastes)

    def test_the_enqueue_is_the_enter(self):  # 6618b68: the bubble stood until the turn took the prompt in
        self.paste(shown=True)
        self.write(enqueue("the pasted answer"))
        self.assertTrue(self.p.paste_check())
        self.assertEqual(self.p.pastes, {})
        self.write(absorbed("the pasted answer", "a1"))  # later, as Claude Code writes it: nothing comes back
        self.p.paste_check()
        self.p.paste_look()
        self.assertIsNone(self.p.paste_view())

    def test_before_it_shows_too(self):
        self.paste()
        self.write(enqueue("the pasted answer"))
        self.p.paste_check()
        self.assertEqual(self.p.pastes, {})

    def test_a_prompt_queued_before_the_paste_is_not_its_enter(self):  # 6618b68: its attachment ended the paste
        self.write(enqueue("typed while it worked", "2026-12-28T10:00:30.000Z"))
        self.paste()
        self.write(absorbed("typed while it worked", "a0"))
        self.p.paste_check()
        self.assertIn("a", self.p.pastes)
        self.write(enqueue("the pasted answer", "2026-12-28T10:03:00.000Z"))  # then its own Enter
        self.p.paste_check()
        self.assertEqual(self.p.pastes, {})

    def test_a_task_notification_is_not_an_enter(self):
        self.paste()
        self.write(enqueue("<task-notification>\n<task-id>x</task-id>\n</task-notification>"))
        self.write(line(type="queue-operation", operation="dequeue", timestamp="2026-12-28T10:01:01.000Z",
                        sessionId="s"))
        self.p.paste_check()
        self.assertIn("a", self.p.pastes)

    def test_a_prompt_at_rest_still_counts(self):
        self.paste()
        self.write(enqueue("the pasted answer") + line(type="queue-operation", operation="dequeue",
                                                       timestamp="2026-12-28T10:01:00.000Z", sessionId="s") +
                   user("u2", "the pasted answer", "2026-12-28T10:01:02.000Z"))
        self.p.paste_check()
        self.assertEqual(self.p.pastes, {})

    def test_the_cards_reader_is_unchanged(self):
        self.write(enqueue("the pasted answer"))
        got = self.ns["last_prompt"](self.path, {})
        self.assertEqual(got["id"], "u1")  # without queued, an enqueue is no prompt (the opened card's groups)


class Close(unittest.TestCase):
    """A click on the bubble closes it for that paste, for good (asked 2026-12-28)."""

    def shown(self):
        p, last, screen, _ = make()
        if not hasattr(p, "bubble_closed"):
            self.fail("Panel has no bubble_closed(): a click on the bubble does nothing")  # 6618b68
        screen[11] = rows(TOKEN)
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#1+6lines]", TOKEN)
        age(p, "a", 31)
        p.paste_look()
        p.bubble_on = ("a", p.pastes["a"]["at"])  # as bubble_turn() records the paste it shows
        return p, last, screen

    def test_a_click_closes_it_and_it_never_comes_back(self):
        p, _, screen = self.shown()
        p.bubble_wake.clear()
        p.bubble_closed()
        self.assertIsNone(p.paste_view())
        self.assertTrue(p.bubble_wake.is_set())  # its watcher hides it on its next turn
        for extra in (31, 300):  # no change, a change, time passing: the same paste never shows again
            screen[11] = rows(TOKEN + " x" * (extra // 31))
            p.paste_look()
            p.paste_check()
            self.assertIsNone(p.paste_view())
        time.sleep(0.05)
        self.assertTrue(p.pushed)  # the page heard it

    def test_a_new_paste_after_it_has_its_own_bubble(self):
        p, _, screen = self.shown()
        p.bubble_closed()
        screen[11] = rows(TOKEN + " [Pasted text #2 +3 lines]")
        p.paste_mark("a", "alpha", "u1", "[Pastedtext#2+3lines]", TOKEN + " [Pasted text #2 +3 lines]")
        age(p, "a", 31)
        p.paste_look()
        self.assertIsNotNone(p.paste_view())

    def test_a_click_meant_for_a_replaced_paste_closes_nothing(self):
        p, _, _ = self.shown()
        p.bubble_on = ("a", p.pastes["a"]["at"] - 50)  # the bubble showed an older paste of the same session
        p.bubble_closed()
        self.assertIn("a", p.pastes)

    def test_it_waits_on_nothing(self):
        p, _, _ = self.shown()
        p.push = lambda: time.sleep(5)  # a slow page must not hold the bubble's window thread
        t0 = time.time()
        p.bubble_closed()
        self.assertLess(time.time() - t0, 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
