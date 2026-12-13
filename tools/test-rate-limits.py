"""rate_limits.json keeps the newest figure: every session's status line writes it, and a session idle for days still
refreshes with the figures of its last reply (2026-12-14: the tray showed a week at 82 % while it was at 96 %).
statusline.py is run as Claude Code runs it, on a temp profile (claude-plus-test-...), nothing real is touched.
Run: python -I tools/test-rate-limits.py"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A, B = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"
WEEK = int(time.time()) // 3600 * 3600 + 3 * 86400


def w(pct, reset=WEEK):
    return {"used_percentage": pct, "resets_at": reset}


class Newest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="claude-plus-test-ratelimits-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.file = os.path.join(self.home, ".claude", "state", "context", "rate_limits.json")

    def status(self, sid, limits):
        """statusline.py run for session sid with these rate_limits; what rate_limits.json holds afterwards."""
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(USERPROFILE=self.home, HOME=self.home)
        data = {"session_id": sid, "model": {"display_name": "Opus"}, "context_window": {"used_percentage": 10},
                "rate_limits": limits}
        subprocess.run([sys.executable, "-I", os.path.join(ROOT, "statusline.py")], input=json.dumps(data).encode(),
                       env=env, capture_output=True, check=True)
        with open(self.file) as f:
            return json.load(f)

    def test_first_write_and_who(self):
        got = self.status(A, {"seven_day": w(96)})
        self.assertEqual(got["seven_day"], w(96))
        self.assertEqual(got["sid"], A)

    def test_idle_session_with_an_older_figure_writes_nothing(self):
        """The bug: the active session wrote 96, an idle one refreshes with its 82 from days ago."""
        first = self.status(A, {"seven_day": w(96)})
        got = self.status(B, {"seven_day": w(82)})
        self.assertEqual(got, first)

    def test_higher_figure_in_the_same_window_wins(self):
        self.status(A, {"seven_day": w(82)})
        got = self.status(B, {"seven_day": w(96)})
        self.assertEqual((got["seven_day"], got["sid"]), (w(96), B))

    def test_a_new_window_wins_though_lower(self):
        self.status(A, {"seven_day": w(96)})
        got = self.status(B, {"seven_day": w(1, WEEK + 7 * 86400)})
        self.assertEqual(got["seven_day"], w(1, WEEK + 7 * 86400))

    def test_a_past_window_loses_though_higher(self):
        first = self.status(A, {"seven_day": w(3, WEEK + 7 * 86400)})
        self.assertEqual(self.status(B, {"seven_day": w(99)}), first)

    def test_stale_session_does_not_bring_back_a_window(self):
        """An Ultra account has no 5-hour window; an idle session from before still carries one: nothing written, so
        the tray keeps the weekly figure."""
        first = self.status(A, {"seven_day": w(96)})
        got = self.status(B, {"five_hour": w(40, WEEK - 2 * 86400), "seven_day": w(82)})
        self.assertEqual(got, first)

    def test_each_window_keeps_its_newest(self):
        five = int(time.time()) // 3600 * 3600 + 7200
        self.status(A, {"five_hour": w(10, five), "seven_day": w(96)})
        got = self.status(B, {"five_hour": w(30, five), "seven_day": w(82)})
        self.assertEqual((got["five_hour"], got["seven_day"]), (w(30, five), w(96)))

    def test_a_same_window_reset_a_few_seconds_off(self):
        first = self.status(A, {"seven_day": w(96)})
        self.assertEqual(self.status(B, {"seven_day": w(82, WEEK + 30)}), first)

    def test_unreadable_file_is_replaced(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write("{half")
        self.assertEqual(self.status(A, {"seven_day": w(50)})["seven_day"], w(50))


if __name__ == "__main__":
    unittest.main()
