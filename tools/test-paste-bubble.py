# The mascot's "Pasted. Press Enter to send it." bubble (agent-panel.pyw paste_mark(), paste_check(), paste_view(),
# watch_pastes()): it stands while the pasted text waits for its Enter and goes with the submit (the session's latest
# prompt is no longer the one before the paste), a replacing paste, the session closing, or the cap. Fake sessions and
# a fake transcript reader; no window, no session of the maintainer's.
#   python -I tools/test-paste-bubble.py
import ast, os, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = ("prompt_id", "paste_mark", "paste_check", "paste_view", "find")


def make():
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    consts = [n for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id in ("PASTE_BUBBLE_MAX", "PASTE_WATCH")]
    last = {}
    ns = {"time": time, "last_prompt": lambda path, cache: last.get(path)}
    exec(compile(ast.Module(body=consts + keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    pushed = []
    p = type("P", (), {n: ns[n] for n in NAMES})()
    p.sessions = [{"id": "a", "path": "pa", "status": "idle"}, {"id": "b", "path": "pb", "status": "idle"}]
    p.pastes, p.paste_last = {}, {}
    p.push = lambda: pushed.append(1)
    last["pa"], last["pb"] = {"id": "u1"}, {"id": "w1"}
    return p, last, ns


class Bubble(unittest.TestCase):
    def test_it_stands_until_the_prompt_shows_in_the_transcript(self):
        p, last, _ = make()
        p.paste_mark("a", "alpha", "u1")
        self.assertEqual(p.paste_view()["name"], "alpha")
        self.assertFalse(p.paste_check())
        last["pa"] = {"id": "u2"}  # the Enter: the transcript's newest prompt is a new one
        self.assertTrue(p.paste_check())
        self.assertIsNone(p.paste_view())

    def test_a_paste_already_sent_shows_no_bubble(self):
        p, last, _ = make()
        last["pa"] = {"id": "u2"}  # sent before the send call came back
        p.paste_mark("a", "alpha", "u1")
        self.assertIsNone(p.paste_view())

    def test_a_first_prompt_in_a_session_with_none_ends_it_too(self):
        p, last, _ = make()
        last["pa"] = None
        p.paste_mark("a", "alpha", None)
        self.assertIsNotNone(p.paste_view())
        last["pa"] = {"id": "u1"}
        p.paste_check()
        self.assertIsNone(p.paste_view())

    def test_a_second_paste_replaces_the_first_and_two_sessions_show_the_latest(self):
        p, last, _ = make()
        p.paste_mark("a", "alpha", "u1")
        time.sleep(0.01)
        p.paste_mark("b", "bravo", "w1")
        self.assertEqual(p.paste_view()["name"], "bravo")
        last["pb"] = {"id": "w2"}
        p.paste_check()
        self.assertEqual(p.paste_view()["name"], "alpha")  # the older one is still waiting for its Enter
        p.paste_mark("a", "alpha again", "u1")  # a new paste in the same session replaces its own
        self.assertEqual((len(p.pastes), p.paste_view()["name"]), (1, "alpha again"))

    def test_closing_the_session_removes_it(self):
        p, _, _ = make()
        p.paste_mark("a", "alpha", "u1")
        p.sessions[0]["status"] = None
        self.assertTrue(p.paste_check())
        self.assertIsNone(p.paste_view())
        p.paste_mark("b", "bravo", "w1")
        p.sessions = [s for s in p.sessions if s["id"] != "b"]  # gone from the list altogether
        self.assertTrue(p.paste_check())

    def test_the_cap(self):
        p, _, ns = make()
        p.paste_mark("a", "alpha", "u1")
        self.assertEqual(ns["PASTE_BUBBLE_MAX"], 300)
        p.pastes["a"]["at"] -= 301
        self.assertTrue(p.paste_check())
        self.assertIsNone(p.paste_view())

    def test_the_words(self):
        p, _, _ = make()
        p.paste_mark("a", "alpha", "u1")
        v = p.paste_view()
        self.assertEqual((v["sid"], v["t"]), ("a", "Pasted. Press Enter to send it."))


if __name__ == "__main__":
    unittest.main(verbosity=1)
