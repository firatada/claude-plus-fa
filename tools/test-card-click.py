# A click on a session's card changes only what must change: its terminal comes forward and the panel goes right under
# it, never a hide and show of the panel, the screenshot strip or the Reply window, never a region set again, never
# the page reloaded; a press on an open session's card takes no activation (Panel.quiet(): WS_EX_NOACTIVATE), so
# Windows does not raise the band over the terminal at the press for the click to put it back under (the flicker
# measured 2026-12-06 with tools/card-click-trial.py).
# Run: python -I tools/test-card-click.py   (a fake user32 and fake windows: no window is touched)
# The .pyw is never imported (that would trip its one-instance mutex): the functions are taken from it by ast; the
# page's half runs in node.
import ast, ctypes, json, os, re, subprocess, tempfile, time, unittest
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
    SRC = f.read()
with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
    HTML = f.read()
TREE = ast.parse(SRC)


def take(names, methods):
    keep = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    for c in [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Panel"]:
        keep += [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    ns = {"ctypes": ctypes, "time": __import__("time")}
    # note_act(): no window here is the Show desktop button (tools/test-show-desktop.py)
    ns.update(class_of=lambda h: "", SHOW_DESKTOP_BUTTON="TrayShowDesktopButtonWClass")
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


TERM, PANEL, STRIP, REPLY, OTHER = 10, 40, 41, 42, 11
BAND = {PANEL, STRIP, REPLY}


class User32:
    """A fake user32: a z-order (top first) and the foreground; SetWindowPos moves the panel and the windows it owns
    together (they stay right above it); every call is recorded."""

    def __init__(self, z, fg):
        self.z, self.fg, self.calls, self.ex, self.iconic = list(z), fg, [], {PANEL: 0x80}, set()

    def rec(self, *a):
        self.calls.append(a)

    def IsIconic(self, h):
        return h in self.iconic

    def IsWindowVisible(self, h):
        return True

    def GetForegroundWindow(self):
        return self.fg

    def SetForegroundWindow(self, h):
        self.rec("SetForegroundWindow", h)
        self.fg = h
        self.top(h)
        return 1

    def top(self, h):
        group = [h] if h not in BAND else [REPLY, STRIP, PANEL]
        self.z = group + [w for w in self.z if w not in group]

    def SetWindowPos(self, h, after, x, y, w, hh, flags):
        self.rec("SetWindowPos", h, after, flags)
        group = [h] if h not in BAND else [REPLY, STRIP, PANEL]
        rest = [w for w in self.z if w not in group]
        if after in (-1, 0):
            self.z = group + rest
        elif after == -2:
            pass
        else:
            i = rest.index(after) + 1
            self.z = rest[:i] + group + rest[i:]
        return 1

    def ShowWindow(self, h, cmd):
        self.rec("ShowWindow", h, cmd)
        if cmd == 9:  # SW_RESTORE
            self.iconic.discard(h)
        return 1

    def SetWindowRgn(self, h, r, redraw):
        self.rec("SetWindowRgn", h)
        return 1

    def GetWindow(self, h, cmd):
        i = self.z.index(h) + (1 if cmd == 2 else -1)
        return self.z[i] if 0 <= i < len(self.z) else 0

    def GetWindowLongW(self, h, i):
        return self.ex.get(h, 0) if i == -20 else 0

    def SetWindowLongW(self, h, i, v):
        self.rec("SetWindowLongW", h, i, v)
        self.ex[h] = v
        return 1


class Host:
    """The panel's part a card click runs, on a fake user32."""

    def __init__(self, z=(TERM, REPLY, STRIP, PANEL, OTHER), fg=PANEL):
        self.u = User32(z, fg)
        ns = take({"focus_session", "bring_front"},
                  {"click", "lift", "beneath", "own_over", "hover_holds", "quiet", "rising", "between"})
        self.clock, self.later = [100.0], []
        ns.update(RISE_WAIT=0.6, MIN_FRONT_WAIT=0.5, cloaked=lambda h: False,
                  window_rect=lambda h: (0, 0, 10, 10), window_box=lambda h: (0, 0, 10, 10),
                  terminal_window=lambda h: False,
                  time=type("T", (), {"time": lambda s: self.clock[0], "sleep": lambda s, n: None})(),
                  threading=type("Th", (), {"Thread": lambda s, target, args, daemon: type(
                      "R", (), {"start": lambda r: self.later.append((target, args))})()})())
        ns.update(user32=self.u, window_of=lambda pid: TERM, window_title=lambda h: "✳ invoice",
                  shown_name=lambda t: t[2:], folder_exists=lambda s: True, own=lambda h: h in BAND,
                  press=lambda *k: self.u.rec("press", k), err=lambda t: {"t": t, "err": True},
                  ok=lambda t: {"t": t, "err": False}, background_session=lambda pid: False,
                  BACKGROUND="background line")
        self.ns = ns
        P = type("P", (), {k: ns[k] for k in ("click", "lift", "beneath", "own_over", "hover_holds", "quiet", "rising",
                                              "between")})
        p = self.p = P()
        p.hwnd, p.visible, p.dragging, p.hover, p.used, p.returns, p.wins = PANEL, True, False, None, 0, {}, {}
        s = {"id": "a", "pid": 7, "status": "idle", "name": "invoice"}
        p.find = lambda sid: s if sid == "a" else None
        p.band = lambda: BAND
        p.unpin = lambda sid: None
        p.window_for = lambda s: TERM
        p.other_names = lambda s: []


class CardClick(unittest.TestCase):
    def band_calls(self, u):
        return [c for c in u.calls if c[0] in ("ShowWindow", "SetWindowRgn") and c[1] in BAND]

    def test_terminal_comes_forward_and_the_band_is_never_hidden_or_shown(self):
        h = Host(z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER)
        self.assertIsNone(h.p.click("a"))
        self.assertEqual(h.u.z[:4], [TERM, REPLY, STRIP, PANEL])  # session window > band
        self.assertEqual(self.band_calls(h.u), [])                 # no hide, no show, no region
        # the terminal raised to the top leaves the band right under it already: nothing of the band moves
        self.assertEqual([c for c in h.u.calls if c[0] == "SetWindowPos" and c[1] in BAND], [])

    def test_band_not_right_under_is_put_there_without_activation(self):
        h = Host(z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER)
        h.ns["bring_front"] = lambda hwnd: True  # the terminal stayed under the band (a raise Windows refused)
        h.u.z = [REPLY, STRIP, PANEL, OTHER, TERM]
        h.p.click("a")
        moves = lambda: [c for c in h.u.calls if c[0] == "SetWindowPos" and c[1] in BAND]
        self.assertEqual(moves(), [])  # not yet: it would put the other window over the panel
        h.clock[0] += 0.7              # it never rose
        h.p.lift(TERM)
        self.assertEqual(moves(), [("SetWindowPos", PANEL, TERM, 0x13)])  # right under it, SWP_NOACTIVATE
        self.assertEqual(self.band_calls(h.u), [])

    def test_already_in_order_moves_nothing_of_the_band(self):
        h = Host(z=(TERM, REPLY, STRIP, PANEL, OTHER), fg=TERM)
        h.p.click("a")
        self.assertEqual([c for c in h.u.calls if c[0] == "SetWindowPos" and c[1] in BAND], [])
        self.assertEqual(self.band_calls(h.u), [])

    def test_the_same_card_again_never_minimises_its_terminal(self):
        """Every click on an open session's card brings its window forward or leaves it in front (2026-12-12): the
        second, third and later clicks never minimise it, and nothing of the band moves for them."""
        h = Host(z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER)
        h.p.click("a")
        before = len(h.u.calls)
        for _ in range(3):
            self.assertIsNone(h.p.click("a"))
        again = h.u.calls[before:]
        self.assertNotIn(("ShowWindow", TERM, 6), h.u.calls)  # SW_MINIMIZE never sent
        self.assertEqual([c for c in again if c[0] == "SetWindowPos" and c[1] in BAND], [])
        self.assertEqual(h.u.z[:4], [TERM, REPLY, STRIP, PANEL])
        self.assertEqual(h.u.fg, TERM)
        self.assertEqual(h.later, [])  # no thread left to put the panel back after a minimise

    def test_a_minimised_terminal_comes_back_on_any_click(self):
        h = Host(z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER)
        h.p.click("a")
        h.u.iconic.add(TERM)  # minimised by its own caption button
        h.p.click("a")
        self.assertIn(("ShowWindow", TERM, 9), h.u.calls)  # SW_RESTORE
        self.assertNotIn(("ShowWindow", TERM, 6), h.u.calls)

    def test_a_terminal_not_risen_yet_does_not_take_the_panel_behind_another_window(self):
        h = Host(z=(REPLY, STRIP, PANEL, OTHER, TERM), fg=TERM)  # its foreground event is out, it has not moved
        h.p.lift(TERM)
        self.assertEqual(h.u.z, [REPLY, STRIP, PANEL, OTHER, TERM])
        h.u.top(TERM)  # it has risen
        h.p.lift(TERM)
        self.assertEqual(h.u.z[0], TERM)
        self.assertLess(h.u.z.index(PANEL), h.u.z.index(OTHER))

    def test_quiet_takes_no_activation_and_gives_it_back(self):
        h = Host()
        h.p.quiet(True)
        self.assertTrue(h.u.ex[PANEL] & 0x08000000)
        self.assertTrue(h.u.ex[PANEL] & 0x80)  # the tool window style stays
        n = len(h.u.calls)
        h.p.quiet(True)
        self.assertEqual(len(h.u.calls), n)  # no change, no call
        h.p.quiet(False)
        self.assertEqual(h.u.ex[PANEL], 0x80)


class TabClick(unittest.TestCase):
    """A Reply window tab runs the card's click (ReplyApi.tab -> Panel.tab_click -> Panel.click)."""

    def host(self, z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER):
        h = Host(z=z, fg=fg)
        extra = take(set(), {"tab_click", "pressed"})
        extra["tab_click"].__globals__["PRESS_SETTLE"] = 0.5
        h.p.presses, h.p.press_until = 0, 0.0
        h.p.pressed = lambda sid: extra["pressed"](h.p, sid)
        h.p.said = []
        h.p.card_say = lambda sid, r: h.p.said.append((sid, r))
        h.tab = lambda sid="a": extra["tab_click"](h.p, sid)
        return h

    def test_tab_calls_the_cards_focus_and_leaves_the_same_order(self):
        h, seen = self.host(), []
        focus = h.ns["focus_session"]
        h.ns["focus_session"] = lambda s, others=(): seen.append(s["id"]) or focus(s, others)
        h.tab()
        self.assertEqual(seen, ["a"])
        self.assertEqual(h.u.z[:4], [TERM, REPLY, STRIP, PANEL])
        self.assertEqual([c for c in h.u.calls if c[0] in ("ShowWindow", "SetWindowRgn", "SetWindowPos")
                          and c[1] in BAND], [])
        self.assertEqual(h.p.said, [])

    def test_the_shown_tab_again_never_minimises(self):
        h = self.host()
        h.p.click("a")
        h.tab()
        h.tab()
        self.assertNotIn(("ShowWindow", TERM, 6), h.u.calls)
        self.assertEqual(h.u.z[0], TERM)

    def test_a_tab_then_the_card_never_minimises(self):
        h = self.host()
        h.tab()
        h.p.click("a")  # raises it, as every click does
        self.assertNotIn(("ShowWindow", TERM, 6), h.u.calls)

    def background(self, shows):
        h = self.host()
        h.p.window_for = lambda s: None
        h.ns.update(focus_session=lambda s, others=(): False, background_session=lambda pid: True)
        h.shown = []
        h.p.show_in_reply = lambda sid: h.shown.append(sid) or shows
        return h

    def test_a_background_session_opens_in_the_reply_window_with_no_line(self):
        h = self.background(True)
        self.assertIsNone(h.p.click("a"))
        self.assertEqual((h.shown, h.u.calls), (["a"], []))

    def test_a_background_session_the_reply_window_cannot_show_says_so_and_not_as_an_error(self):
        h = self.background(False)
        self.assertEqual(h.p.click("a"), {"t": "background line", "err": False})

    def test_the_reply_window_takes_a_background_session_only_when_it_has_its_tab(self):
        ns = take(set(), {"show_in_reply", "reply_front"})
        done = []
        u = type("U", (), {"IsWindowVisible": lambda self, h: True})()
        comes = [True]
        ns["show_in_reply"].__globals__.update(user32=u, bring_front=lambda h: done.append(("front", h)) or comes[0],
                                               append_log=lambda *a: None, PANEL_LOG="", BACKGROUND="background line",
                                               ok=lambda t: {"t": t, "err": False})
        p = type("P", (), {k: ns[k] for k in ("show_in_reply", "reply_front")})()
        p.reply_mod, p.reply_ready, p.gated, p.tabs = True, True, False, [{"s": {"id": "a"}}]
        p.reply_on, p.reply_open, p.reply_now, p.reply_hwnd = False, False, (0, 0, 1, 1), REPLY
        p.keeping = lambda: True
        p.pick_card = lambda sid: done.append(("pick", sid))
        p.events = type("Q", (), {"put": lambda self, e: done.append(("event", e))})()
        p.toggle_reply = lambda on: done.append(("switch", on))
        p.set_reply_open = lambda on: done.append(("open", on))
        self.assertFalse(p.show_in_reply("b"))  # no tab for it
        p.keeping = lambda: False
        self.assertFalse(p.show_in_reply("a"))  # the keeper is off: no Reply window
        self.assertEqual(done, [])
        p.keeping = lambda: True
        self.assertTrue(p.show_in_reply("a"))
        p.card_say = lambda sid, r: done.append(("say", sid, r["t"], r["err"]))
        p.reply_front("a")
        self.assertEqual(done, [("pick", "a"), ("event", "reply-front:a"), ("switch", True), ("open", True),
                                ("front", REPLY)])
        del done[:]
        comes[0] = False  # Windows kept it behind: the card says so, in the plain line
        p.reply_front("a")
        self.assertEqual(done[-1], ("say", "a", "background line", False))

    def test_no_terminal_window_says_the_cards_line_and_touches_nothing(self):
        h = self.host()
        h.p.window_for = lambda s: None
        h.ns.update(focus_session=lambda s, others=(): False, find_window=lambda pid: (None, "gone"),
                    not_found=lambda why: "Window not found: %s" % why)
        h.tab()
        self.assertEqual(h.p.said, [("a", {"t": "Window not found: gone", "err": True})])
        self.assertEqual(h.u.calls, [])
        h.tab("no-such-session")
        self.assertEqual(len(h.p.said), 1)

    def test_the_reply_window_takes_no_activation_on_a_tab(self):
        h = self.host()
        h.u.ex[REPLY] = 0x80
        h.p.quiet(True, REPLY)
        self.assertEqual((h.u.ex[REPLY], h.u.ex[PANEL]), (0x08000080, 0x80))
        h.p.quiet(False, REPLY)
        self.assertEqual(h.u.ex[REPLY], 0x80)
        with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
            self.assertIn('closest("#tabs .tab")', f.read())
        self.assertIn("self._p.tab_click(str(sid))", SRC)


class PressPicks(unittest.TestCase):
    """A card's press picks its tab itself (Panel.card_press), and what it brings forward is not followed."""

    def panel(self):
        ns = take({"front_session", "shown_name", "tab_session"},
                  {"card_press", "pick_card", "pressed", "follow_terminal", "follow", "ignored", "typed_here"})
        self.fg = [0]
        self.log = []
        ns.update(re=re, PRESS_SETTLE=0.5, ACT_WAIT=2.0, TOUCH_SETTLE=0.3, TAB_LOG="",
                  tab_log=lambda path, old, new, why: self.log.append((new, why)),
                  user32=type("U", (), {"GetForegroundWindow": lambda s: self.fg[0]})(), CLAUDE_TITLE=re.compile(r"^[^\w\s]{1,2}\s+\S"), own=lambda h: False,
                  note_terminal=lambda recent, h, wins: recent)
        sessions = {"a": {"id": "a", "status": "idle", "pid": 1}, "b": {"id": "b", "status": "idle", "pid": 2},
                    "shut": {"id": "shut", "status": None, "pid": None}}

        class P:
            reply_pick, pick_why, presses, press_until = None, "start", 0, 0.0
            front_key, terminals, reply_mod, reply_sid = None, [], True, "a"
            front_sid, acted = None, float("inf")  # the user has just clicked, unless a test says otherwise
            acted_how, touch = "terminal-click", None
            wins = {1: 10, 2: 20}
            tabs = [{"s": sessions["a"]}, {"s": sessions["b"]}]

        p = P()
        p.typed_seen = {}
        p.sessions = list(sessions.values())
        p.find = sessions.get
        p.events = type("Q", (list,), {"put": list.append})()
        p.clicked = []
        p.click = lambda sid: p.clicked.append((sid, p.presses))
        for n in ("card_press", "pick_card", "pressed", "follow_terminal", "follow", "ignored", "typed_here"):
            setattr(p, n, ns[n].__get__(p))
        return p

    def test_the_press_picks_before_any_window_moves(self):
        p = self.panel()
        p.card_press("b")
        self.assertEqual((p.reply_pick[0], p.pick_why, p.events), ("b", "card", ["card:b"]))
        self.assertEqual(p.clicked, [("b", 1)])
        self.assertEqual(p.presses, 0)

    def test_a_closed_card_is_picked_for_when_it_opens(self):
        p = self.panel()
        p.card_press("shut")
        self.assertEqual(p.reply_pick[0], "shut")

    def test_a_window_the_user_did_not_bring_forward_is_not_followed(self):
        p = self.panel()
        p.acted = 0.0
        p.follow_terminal((20, "✳ b"), (20, "b"))
        self.assertIsNone(p.reply_pick)
        self.assertEqual(self.log, [("b", "ignored: no click or key of yours brought it forward")])

    def test_a_key_in_the_terminal_already_in_front_shows_it(self):
        p = self.panel()
        p.acted = 0.0
        front = lambda: p.follow_terminal((20, "✳ b"), (20, "b"))
        front()  # raised by a program
        p.touch = (20, time.time(), "terminal-key")
        self.assertFalse(front())  # TOUCH_SETTLE not past yet
        p.touch = (20, time.time() - 0.5, "terminal-key")
        self.assertTrue(front())
        self.assertEqual((p.reply_pick[0], p.pick_why, p.touch), ("b", "terminal-key", None))

    def test_a_key_made_in_a_window_no_longer_in_front_is_dropped(self):
        p = self.panel()
        p.acted = 0.0
        p.touch = (10, time.time() - 0.5, "terminal-key")  # typed in a's terminal, then a program raised b's
        p.follow_terminal((20, "✳ b"), (20, "b"))
        self.assertEqual((p.reply_pick, p.touch), (None, None))

    def test_a_new_title_of_the_session_in_front_is_no_switch(self):
        p = self.panel()
        p.follow_terminal((10, "✳ a"), (10, "a"))
        p.reply_pick = ("b", 0)  # chosen elsewhere meanwhile
        p.follow_terminal((10, "✳ a, fixing it"), (10, "a, fixing it"))
        self.assertEqual(p.reply_pick[0], "b")

    def test_a_typed_prompt_counts_only_in_the_terminal_in_front(self):
        p = self.panel()
        tabs = lambda a, b: [{"s": p.find("a"), "typed": a}, {"s": p.find("b"), "typed": b}]
        p.typed_here(tabs(1, 1))  # first look
        self.fg[0] = 20
        p.typed_here(tabs(2, 1))  # in a session whose terminal is not in front
        self.assertIsNone(p.reply_pick)
        p.typed_here(tabs(2, 3))
        self.assertEqual((p.reply_pick[0], p.pick_why), ("b", "user-prompt"))

    def test_a_prompt_typed_before_a_card_press_never_takes_the_tab_back(self):
        p = self.panel()
        tabs = lambda b: [{"s": p.find("b"), "typed": b}]
        p.typed_here(tabs(1))  # first look
        self.fg[0] = 20  # Enter in b's terminal, then a's card before that terminal has left the front
        entered = time.time() - 1
        p.pick_card("a")
        p.typed_here(tabs(entered))  # read only now
        self.assertEqual((p.reply_pick[0], p.pick_why), ("a", "card"))
        p.typed_here(tabs(time.time() + 1))  # typed after the press: it counts
        self.assertEqual((p.reply_pick[0], p.pick_why), ("b", "user-prompt"))

    def test_what_the_press_brings_forward_is_not_followed_then_the_next_terminal_is(self):
        p = self.panel()
        p.card_press("b")
        front = lambda h, name: p.follow_terminal((h, "✳ " + name), (h, name))
        self.assertFalse(front(10, "x"))  # another tab on the way
        self.assertEqual(p.reply_pick[0], "b")
        p.press_until = 1.0  # PRESS_SETTLE has passed
        self.assertFalse(front(10, "y"))  # the last turn of the press: noted only
        self.assertFalse(front(10, "y"))
        self.assertEqual(p.reply_pick[0], "b")
        front(20, "b")
        front(10, "a")
        self.assertEqual((p.reply_pick[0], p.pick_why), ("a", "terminal-click"))


class BackgroundCardSticks(unittest.TestCase):
    """A background session's card (no window): the terminal that was in front stays the front one, or comes back to
    it, and only the user's own click or key in a terminal after the card moves the tab. Fake sessions, fake
    terminal."""

    CARD, TERMINAL = 40, 10  # the panel under the pointer, a's terminal

    def panel(self):
        p = PressPicks.panel(self)
        under = self.under = [self.CARD]
        fake = type("U", (), {"GetForegroundWindow": lambda s: self.fg[0], "GetCursorPos": lambda s, pt: 1,
                              "WindowFromPoint": lambda s, pt: under[0], "GetAncestor": lambda s, h, f: h})()
        ns = take({"switch_how"}, {"note_act"})
        ns.update(user32=fake, wt=wintypes, own=lambda h: h == self.CARD)
        p.note_act = ns["note_act"].__get__(p)
        p.acted, p.reply_sid = 0.0, "a"
        self.front = lambda h, name: p.follow_terminal((h, "\u2733 " + name), (h, name))
        self.front(self.TERMINAL, "a")
        return p

    def click(self, p, over):
        self.under[0] = over
        p.note_act({k: 0x8000 if k == 0x01 else 0 for k in (0x01, 0x02, 0x04, 0x09, 0x12, 0x5B, 0x5C)})

    def test_the_cards_own_click_is_no_act_in_a_terminal(self):
        p = self.panel()
        self.click(p, self.CARD)
        p.card_press("b")
        p.press_until = 0.0  # PRESS_SETTLE has passed
        p.reply_sid = "b"  # update_reply() on the "card:" event
        self.front(42, "Field Agents Reply")  # the Reply window came forward
        self.assertFalse(self.front(self.TERMINAL, "a"))  # and the foreground went back to the terminal
        self.assertEqual(p.reply_pick[0], "b")
        self.assertEqual(self.log[-1], ("a", "ignored: no click or key of yours brought it forward"))

    def test_an_act_older_than_the_card_never_takes_the_tab_back(self):
        p = self.panel()
        self.click(p, self.TERMINAL)
        p.touch = (self.TERMINAL, time.time() - 0.1, "terminal-click")
        time.sleep(0.05)
        p.card_press("b")  # by the keyboard: no mouse button
        p.press_until = 0.0
        self.front(42, "Field Agents Reply")
        self.front(self.TERMINAL, "a")
        p.touch = p.touch and (p.touch[0], p.touch[1] - 0.4, p.touch[2])
        self.front(self.TERMINAL, "a")
        self.assertEqual(p.reply_pick[0], "b")

    def test_a_click_in_the_terminal_after_the_card_shows_its_tab(self):
        p = self.panel()
        self.click(p, self.CARD)
        p.card_press("b")
        p.press_until = 0.0
        self.front(42, "Field Agents Reply")
        time.sleep(0.05)
        self.click(p, self.TERMINAL)
        self.front(self.TERMINAL, "a")
        self.assertEqual((p.reply_pick[0], p.pick_why), ("a", "terminal-click"))


class TabLog(unittest.TestCase):
    def test_the_panel_starts_on_the_front_terminals_tab_else_the_one_shown_before(self):
        ns = take({"start_tab", "load_shown", "save_shown"}, set())
        f = ns["start_tab"]
        self.assertEqual(f(["n", "a", "b"], "b", None, "a"), "b")
        self.assertEqual(f(["n", "a", "b"], None, None, "a"), "a")
        self.assertEqual(f(["n", "a", "b"], None, "b", "a"), "b")  # handed over by the panel an update replaced
        self.assertIsNone(f(["n"], None, None, "gone"))  # shown_tab() then takes the newest
        with tempfile.TemporaryDirectory(prefix="claude-plus-test-shown-") as d:
            path = os.path.join(d, "reply-shown.txt")
            self.assertIsNone(ns["load_shown"](path))
            ns["save_shown"](path, "a")
            self.assertEqual(ns["load_shown"](path), "a")

    def test_the_shown_tab_stays_until_the_user_chooses(self):
        f = take({"shown_tab"}, set())["shown_tab"]
        self.assertEqual(f(["n", "a", "b"], "a", None), "a")  # a newer prompt elsewhere moves nothing
        self.assertEqual(f(["n", "a", "b"], "a", "b"), "b")
        self.assertEqual(f(["n", "a"], "a", "gone"), "a")
        self.assertEqual(f(["n", "b"], "a", None), "n")  # the one shown has closed
        self.assertIsNone(f([], "a", "a"))

    def test_the_last_300_lines_ids_only(self):
        ns = take({"tab_log"}, set())
        ns["TAB_LOG_LINES"] = 300
        with tempfile.TemporaryDirectory(prefix="claude-plus-test-tablog-") as d:
            path = os.path.join(d, "reply-tab.log")
            for i in range(305):
                ns["tab_log"](path, "s%d" % i, "s%d" % (i + 1), "card")
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        self.assertEqual(len(lines), 300)
        self.assertRegex(lines[-1], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d s304 -> s305 card$")
        self.assertIn("s5 -> s6", lines[0])


PAGE = r"""
console.log(JSON.stringify({
  open: quietFor({status: "idle", here: true}),
  busy: quietFor({status: "busy", here: true}),
  away: quietFor({status: "idle", here: false, away: {}}),
  closed: quietFor({status: null, here: true}),
  starting: quietFor({status: "idle", starting: true, here: true}),
  gone: quietFor({status: "idle", here: false, away: null}),
  none: quietFor(undefined),
}));
"""


class Page(unittest.TestCase):
    def test_quiet_only_on_an_open_session_card(self):
        code = re.search(r"const quietFor = [^\n]*\n", HTML).group(0)
        r = json.loads(subprocess.run(["node", "-e", code + PAGE], capture_output=True, encoding="utf-8",
                                      check=True).stdout)
        self.assertEqual(r, {"open": True, "busy": True, "away": True, "closed": False, "starting": False,
                             "gone": False, "none": False})

    def test_card_click_reloads_nothing(self):
        # the card's click and double click handlers: no page reload, no navigation, no rebuild of the list
        a = HTML.index("for (const box of [list, $(\"drop\")]) {")
        b = HTML.index("addEventListener(\"contextmenu\", e => {\n  if (e.target.closest && e.target.closest(\"input\"))")
        handlers = HTML[a:b]
        for bad in ("location.reload", "location.href", "location =", "innerHTML", "render()"):
            self.assertNotIn(bad, handlers, bad)
        self.assertIn("api().quiet(on)", HTML)


if __name__ == "__main__":
    unittest.main()
