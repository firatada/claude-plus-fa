# Unit tests for the alert's knock (agent-panel.pyw check_alerts()): once per question.
#   - on, on, on, off, on, a new question: knocks at the 1st, 5th and 6th pass only;
#   - a read that misses the session for a moment, the alert hidden or dismissed, the window in front and back: no
#     second knock;
#   - a panel restarted while the question stays: the alert again, without a knock.
# Run: python -I tools/test-alert-once.py
# The .pyw is never imported; show_alert() is a fake, so no window shows and nothing plays.
import ast, json, os, shutil, tempfile, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def load(tmp):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = ("load_alerted", "save_alerted", "ALERTED_MAX")
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)]
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep += [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("check_alerts", "alert_dismiss")]
    ns = {"os": os, "json": json, "ALERTED_FILE": os.path.join(tmp, "alerted.json")}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


def asks(since=1, what="permission prompt"):
    return {"id": "a", "status": "waiting", "waiting": what, "since": since}


WORKS = {"id": "a", "status": "busy", "waiting": None, "since": 50}
UNREAD = {"id": "a", "status": None, "waiting": None, "since": None}


class Panel:
    def __init__(self, ns):
        self.ns, self.sessions, self.opts, self.front = ns, [], {"alerts": True}, False
        self.alert_hwnd, self.alert_ready, self.alert_ids, self.alerted = None, True, [], ns["load_alerted"]()
        self.alert_away = set(self.alerted)
        self.knocks, self.shown = 0, []

    def in_front(self, s):
        return self.front

    def show_alert(self, knock=False):
        self.knocks += bool(knock)
        self.shown = list(self.alert_ids)

    def push(self, s):
        before, self.sessions = self.knocks, [s] if s else []
        self.ns["check_alerts"](self)
        return self.knocks - before


class Once(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-alert-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ns = load(self.tmp)
        self.p = Panel(self.ns)

    def test_on_on_on_off_on_new(self):
        passes = [asks(1), asks(1), asks(1), WORKS, asks(2), asks(3, "dialog open")]
        self.assertEqual([self.p.push(s) for s in passes], [1, 0, 0, 0, 1, 1])

    def test_without_a_stamp_off_then_on_still_knocks(self):
        self.assertEqual([self.p.push(s) for s in (asks(None), asks(None), WORKS, asks(None))], [1, 0, 0, 1])

    def test_a_missed_read_knocks_nothing_and_the_row_comes_back(self):
        self.p.push(asks())
        for gone in (UNREAD, None):
            self.assertEqual((self.p.push(gone), self.p.shown), (0, []))
            self.assertEqual((self.p.push(asks()), self.p.shown), (0, ["a"]))

    def test_dismissed_or_window_in_front_and_back(self):
        self.p.push(asks())
        self.ns["alert_dismiss"](self.p)
        self.p.front = True
        self.assertEqual(self.p.push(asks()), 0)
        self.p.front = False
        self.assertEqual((self.p.push(asks()), self.p.alert_ids), (0, []))

    def test_a_restart_shows_it_again_without_a_knock(self):
        self.p.push(asks())
        again = Panel(self.ns)
        self.assertEqual(again.push(None), 0)  # before the first scan has the session
        self.assertEqual((again.push(asks()), again.shown), (0, ["a"]))
        self.assertEqual(again.push(asks(9)), 1)  # asked anew while the panel ran


if __name__ == "__main__":
    unittest.main(verbosity=1)
