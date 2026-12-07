# A click on a session's card changes only what must change: its terminal comes forward and the panel goes right under
# it, never a hide and show of the panel, the screenshot strip or the Reply window, never a region set again, never
# the page reloaded; a press on an open session's card takes no activation (Panel.quiet(): WS_EX_NOACTIVATE), so
# Windows does not raise the band over the terminal at the press for the click to put it back under (the flicker
# measured 2026-12-06 with tools/card-click-trial.py).
# Run: python -I tools/test-card-click.py   (a fake user32 and fake windows: no window is touched)
# The .pyw is never imported (that would trip its one-instance mutex): the functions are taken from it by ast; the
# page's half runs in node.
import ast, ctypes, json, os, re, subprocess, unittest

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
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


TERM, PANEL, STRIP, REPLY, OTHER = 10, 40, 41, 42, 11
BAND = {PANEL, STRIP, REPLY}


class User32:
    """A fake user32: a z-order (top first) and the foreground; SetWindowPos moves the panel and the windows it owns
    together (they stay right above it); every call is recorded."""

    def __init__(self, z, fg):
        self.z, self.fg, self.calls, self.ex = list(z), fg, [], {PANEL: 0x80}

    def rec(self, *a):
        self.calls.append(a)

    def IsIconic(self, h):
        return False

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
        ns = take({"focus_session", "bring_front", "put_away"},
                  {"click", "lift", "beneath", "own_over", "hover_holds", "quiet"})
        ns.update(user32=self.u, window_of=lambda pid: TERM, window_title=lambda h: "✳ invoice",
                  shown_name=lambda t: t[2:], folder_exists=lambda s: True, own=lambda h: h in BAND,
                  press=lambda *k: self.u.rec("press", k), err=lambda t: {"t": t, "err": True},
                  ok=lambda t: {"t": t, "err": False})
        self.ns = ns
        P = type("P", (), {k: ns[k] for k in ("click", "lift", "beneath", "own_over", "hover_holds", "quiet")})
        p = self.p = P()
        p.hwnd, p.visible, p.dragging, p.hover, p.used, p.raised, p.returns, p.wins = PANEL, True, False, None, 0, None, {}, {}
        s = {"id": "a", "pid": 7, "status": "idle", "name": "invoice"}
        p.find = lambda sid: s if sid == "a" else None
        p.unpin = lambda sid: None
        p.window_for = lambda s: TERM
        p.other_names = lambda s: []
        p.shown_in_front = lambda s, h: self.u.fg == h and self.u.z[0] == h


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
        self.assertEqual([c for c in h.u.calls if c[0] == "SetWindowPos" and c[1] in BAND],
                         [("SetWindowPos", PANEL, TERM, 0x13)])  # right under it, SWP_NOACTIVATE
        self.assertEqual(self.band_calls(h.u), [])

    def test_already_in_order_moves_nothing_of_the_band(self):
        h = Host(z=(TERM, REPLY, STRIP, PANEL, OTHER), fg=TERM)
        h.p.click("a")
        self.assertEqual([c for c in h.u.calls if c[0] == "SetWindowPos" and c[1] in BAND], [])
        self.assertEqual(self.band_calls(h.u), [])

    def test_the_same_card_again_only_puts_its_terminal_away(self):
        h = Host(z=(REPLY, STRIP, PANEL, TERM, OTHER), fg=OTHER)
        h.p.click("a")
        before = len(h.u.calls)
        h.p.click("a")  # the second click of the card's own toggle: its terminal is minimised, as before
        again = h.u.calls[before:]
        self.assertEqual(again, [("ShowWindow", TERM, 6)])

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
        extra = take(set(), {"tab_click"})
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

    def test_a_tab_is_not_the_cards_first_click(self):
        h = self.host()
        h.tab()
        h.p.click("a")  # raises it, as a first click does
        self.assertNotIn(("ShowWindow", TERM, 6), h.u.calls)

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
