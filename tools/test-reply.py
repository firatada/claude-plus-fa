# Unit tests for agent-reply.py, the reply window's rules: which transcript lines are a reply (end_turn text of the
# main thread; not tool_use narration, thinking, a subagent, <synthetic> or an API error), every reply since the
# last typed prompt, two text blocks of one message joined, reading on from where the last read stopped; the
# drafts kept per session; the pinned replies; the line Send to Session types and the text Copy puts on the
# clipboard; which session's terminal came to the front (front_session, taken from agent-panel.pyw by ast); the
# dictation client against a stand-in speech-to-text server on 127.0.0.1 (no microphone, nothing recorded).
# Run: python -I tools/test-reply.py
# Every transcript here is made up, in a temporary folder; the drafts file too. The prompt rule is the panel's own
# typed_prompt(), taken out of agent-panel.pyw by ast (importing it would trip its one-instance mutex).
import ast, ctypes, http.server, importlib.util, json, os, re, shutil, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
spec = importlib.util.spec_from_file_location("agent_reply", os.path.join(ROOT, "agent-reply.py"))
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)


def pyw(*names):
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    keep += [n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("PEEK_CHARS",) + names for t in n.targets)]
    ns = {"re": re, "os": os, "json": json, "time": __import__("time"), "copy": __import__("copy"), "_local_read": [None, None, 0.0], "LOCAL_CHECK": 0}  # local()'s kept read, looked at each call
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


typed = pyw("typed_prompt", "text_of", "flat", "prompt_words", "PASTED")["typed_prompt"]
n = [0]


def ts(sec):
    return "2026-11-23T10:%02d:%02d.000Z" % (sec // 60, sec % 60)


def user(text, sec=0):
    n[0] += 1
    return {"type": "user", "uuid": "u%d" % n[0], "timestamp": ts(sec), "message": {"role": "user", "content": text}}


def tool_result(sec=0):
    n[0] += 1
    return {"type": "user", "uuid": "u%d" % n[0], "timestamp": ts(sec), "toolUseResult": {"stdout": "ok"},
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}}


def part(mid, block, stop, sec=0, **extra):
    """One line of an assistant message: Claude Code writes one per content block."""
    n[0] += 1
    o = {"type": "assistant", "uuid": "a%d" % n[0], "timestamp": ts(sec),
         "message": {"id": mid, "model": extra.pop("model", "claude-opus-5-5"), "role": "assistant",
                     "stop_reason": stop, "content": [block]}}
    o.update(extra)
    return o


def text(t):
    return {"type": "text", "text": t}


THINK = {"type": "thinking", "thinking": "hmm"}
TOOL = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.path = os.path.join(self.dir, "s.jsonl")
        open(self.path, "w").close()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def add(self, *objs, raw=b""):
        with open(self.path, "ab") as f:
            for o in objs:
                f.write(json.dumps(o).encode("utf-8") + b"\n")
            f.write(raw)

    def replies(self, t=None):
        t = t or ar.Transcript(self.path, typed)
        t.read()
        return [r["text"] for r in t.replies()]


class Replies(Base):
    def test_end_turn_text_is_the_reply(self):
        self.add(user("fix the build", 1), part("m1", THINK, "end_turn", 2), part("m1", text("Done. It builds."), "end_turn", 3))
        self.assertEqual(self.replies(), ["Done. It builds."])

    def test_tool_use_narration_and_tool_results_skipped(self):
        self.add(user("fix it", 1),
                 part("m1", THINK, "tool_use", 2), part("m1", text("Let me look at the file."), "tool_use", 2),
                 part("m1", TOOL, "tool_use", 2), tool_result(3),
                 part("m2", text("Fixed in two places."), "end_turn", 4))
        self.assertEqual(self.replies(), ["Fixed in two places."])

    def test_synthetic_api_error_and_sidechain_skipped(self):
        self.add(user("go", 1),
                 part("m1", text("No response requested."), "end_turn", 2, model="<synthetic>"),
                 part("m2", text("API Error: 529 overloaded"), "end_turn", 3, isApiErrorMessage=True),
                 part("m3", text("subagent's summary"), "end_turn", 4, isSidechain=True),
                 part("m4", text("The real answer."), "end_turn", 5))
        self.assertEqual(self.replies(), ["The real answer."])

    def test_two_replies_since_the_prompt(self):
        # a background task's notification is not a typed prompt: its turn's reply joins the list
        self.add(user("start the tests in the background", 1), part("m1", text("Started; I will report."), "end_turn", 2),
                 user("<task-notification>\n<task-id>b1</task-id> done</task-notification>", 30),
                 part("m2", text("All 54 tests pass."), "end_turn", 31))
        t = ar.Transcript(self.path, typed)
        self.assertEqual(self.replies(t), ["Started; I will report.", "All 54 tests pass."])
        self.assertEqual(t.prompt["text"], "start the tests in the background")

    def test_two_text_blocks_of_one_message_joined(self):
        self.add(user("explain", 1), part("m1", text("First part."), "end_turn", 2), part("m1", THINK, "end_turn", 2),
                 part("m1", text("Second part."), "end_turn", 2))
        self.assertEqual(self.replies(), ["First part.\n\nSecond part."])

    def test_a_new_prompt_starts_afresh(self):
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2), user("two", 3),
                 part("m2", text("Reply two."), "end_turn", 4))
        self.assertEqual(self.replies(), ["Reply two."])

    def test_a_pasted_prompt_starts_afresh(self):
        # Claude Code 2.1.278+ wraps a paste; a prompt starting with one was missed, so Latest kept the old reply
        pasted = '\n\n<pasted_content id="f0e9">\nMy answers inside your reply of 22:39:\n> x\n</pasted_content id="f0e9">\n'
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2), user(pasted, 3))
        t = ar.Transcript(self.path, typed)
        self.assertEqual(self.replies(t), [])
        self.assertEqual(t.prompt["text"], "My answers inside your reply of 22:39: > x")
        self.assertEqual(t.prompt["at"], ar.stamp(ts(3)))

    def test_a_pasted_prompt_under_the_new_heading_starts_afresh(self):
        # the heading changed on 2026-11-29, 2026-12-03 and 2026-12-04 (HEAD); a prompt sent under any of them is
        # the user's prompt
        dec03 = ('I read %s and wrote my answers inside it, each under the part it is about (your reply is quoted with '
                 '"> ", my answers start with "My answer"). Act on my answers; do not repeat your reply. What I left '
                 'unanswered is neither approved nor rejected: do not act on it, and ask me where a decision is still '
                 'needed.')
        for head, end in ((ar.HEAD, "instead of deciding it yourself. > x"),
                          (dec03, "ask me where a decision is still needed. > x")):
            with self.subTest(end=end):
                with open(self.path, "w", encoding="utf-8"):
                    pass
                pasted = ('\n\n<pasted_content id="a1b2">\n%s\n\n> x\n</pasted_content id="a1b2">\n'
                          % (head % "your reply of 22:39"))
                self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2), user(pasted, 3))
                t = ar.Transcript(self.path, typed)
                self.assertEqual(self.replies(t), [])
                self.assertTrue(t.prompt["text"].startswith("I read your reply of 22:39 and wrote my answers inside it"))
                self.assertTrue(t.prompt["text"].endswith(end))

    def test_a_pasted_prompt_under_the_2026_11_29_heading_starts_afresh(self):
        old = ('I read your reply of 22:39 and wrote my answers inside it, each under the part it is about (your reply '
               'is quoted with "> ", my answers start with "My answer"). Act on my answers; do not repeat your reply.')
        pasted = '\n\n<pasted_content id="a1b3">\n%s\n\n> x\n</pasted_content id="a1b3">\n' % old
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2), user(pasted, 3))
        t = ar.Transcript(self.path, typed)
        self.assertEqual(self.replies(t), [])
        self.assertEqual(t.prompt["text"], old + " > x")

    def test_no_reply_yet(self):
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2), user("two", 3),
                 part("m2", text("Looking."), "tool_use", 4))
        t = ar.Transcript(self.path, typed)
        self.assertEqual(self.replies(t), [])
        self.assertEqual(t.prompt["text"], "two")

    def test_reads_on_from_where_it_stopped(self):
        t = ar.Transcript(self.path, typed)
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2))
        self.assertEqual(self.replies(t), ["Reply one."])
        self.assertFalse(t.read())  # nothing new
        line = json.dumps(part("m2", text("Reply two."), "end_turn", 3)).encode("utf-8")
        self.add(raw=line[:20])  # a line still being written waits
        self.assertEqual(self.replies(t), ["Reply one."])
        self.add(raw=line[20:] + b"\n")
        self.assertEqual(self.replies(t), ["Reply one.", "Reply two."])
        self.add(user("three", 5))
        self.assertEqual(self.replies(t), [])

    def test_a_line_seen_twice_counts_once(self):
        o = part("m1", text("Once."), "end_turn", 2)
        self.add(user("go", 1), o, o)
        self.assertEqual(self.replies(), ["Once."])

    def test_first_read_starts_inside_a_line(self):
        old = ar.TAIL
        try:
            self.add(user("x" * 3000, 1), part("m0", text("old"), "end_turn", 2), user("now", 3),
                     part("m1", text("new reply"), "end_turn", 4))
            ar.TAIL = 600  # the tail starts inside a line; the prompt is in it
            t = ar.Transcript(self.path, typed)
            self.assertEqual(self.replies(t), ["new reply"])
            ar.TAIL = 100  # no prompt in the tail: read further back
            t = ar.Transcript(self.path, typed)
            self.assertEqual(self.replies(t), ["new reply"])
            self.assertEqual(t.prompt["text"], "now")
        finally:
            ar.TAIL = old

    def test_a_shorter_file_is_read_again(self):
        t = ar.Transcript(self.path, typed)
        self.add(user("one", 1), part("m1", text("Reply one."), "end_turn", 2))
        self.replies(t)
        with open(self.path, "w") as f:
            f.write(json.dumps(user("b", 1)) + "\n" + json.dumps(part("m9", text("B."), "end_turn", 2)) + "\n")
        self.assertEqual(self.replies(t), ["B."])


class HistoryRead(Base):
    """The history list's reader (asked 2026-12-06): a session's exchanges, newest first, read from the transcript's
    end back a block at a time, never the whole file for the first page; Show Older reads on back; new lines join on
    the way Transcript reads them."""

    def setUp(self):
        super().setUp()
        self.block = ar.BLOCK

    def tearDown(self):
        ar.BLOCK = self.block
        super().tearDown()

    def big(self, n=30, filler=120000):
        """n exchanges, each a prompt, a tool call with a large result (filler bytes), a narration that ended in
        tool_use and a reply in two text blocks of one message."""
        for k in range(n):
            self.add(user("prompt %d" % k, k * 2), part("t%d" % k, TOOL, "tool_use", k * 2),
                     tool_result(k * 2), part("n%d" % k, text("looking %d" % k), "tool_use", k * 2))
            with open(self.path, "ab") as f:  # a big tool output, as a real session has
                f.write(json.dumps({"type": "user", "uuid": "big%d" % k, "toolUseResult": {"stdout": "x"},
                                    "message": {"content": [{"type": "tool_result", "tool_use_id": "t",
                                                             "content": "y" * filler}]}}).encode() + b"\n")
            self.add(part("m%d" % k, text("reply %d a" % k), "end_turn", k * 2 + 1),
                     part("m%d" % k, text("reply %d b" % k), "end_turn", k * 2 + 1))

    def test_the_first_page_is_read_from_the_end_without_reading_the_whole_file(self):
        self.big()
        size = os.path.getsize(self.path)
        h = ar.History(self.path, typed)
        h.older(ar.PAGE + 1)
        self.assertGreaterEqual(len(h.x), ar.PAGE + 1)
        self.assertGreater(h.low, size // 3)  # 11 of 30 exchanges: about a third read, from the end back
        self.assertFalse(h.done)
        self.assertEqual([e["text"] for e in h.x[:3]], ["prompt 29", "prompt 28", "prompt 27"])
        self.assertEqual(h.replies(1), [{"id": "m28", "at": ar.stamp(ts(57)), "text": "reply 28 a\n\nreply 28 b"}])

    def test_show_older_reads_on_back_a_page_at_a_time_to_the_start(self):
        self.big()
        h = ar.History(self.path, typed)
        h.older(11)
        low = h.low
        h.older(21)
        self.assertLess(h.low, low)
        self.assertGreaterEqual(len(h.x), 21)
        h.older(100)
        self.assertTrue(h.done)
        self.assertEqual(len(h.x), 30)
        self.assertEqual(h.x[-1]["text"], "prompt 0")
        self.assertEqual([r["text"] for r in h.replies(29)], ["reply 0 a\n\nreply 0 b"])  # narration is no reply
        self.assertEqual(h.find(h.x[5]["id"]), 5)

    def test_one_call_reads_at_most_look_bytes_and_the_next_goes_on(self):
        self.big(n=12)
        h = ar.History(self.path, typed)
        h.older(100, look=ar.BLOCK)
        self.assertFalse(h.done)
        n = len(h.x)
        h.older(100)
        self.assertTrue(h.done)
        self.assertEqual(len(h.x), 12)
        self.assertLess(n, 12)

    def test_lines_cut_by_a_block_and_a_line_longer_than_a_block_are_read_whole(self):
        ar.BLOCK = 512  # every few lines a block starts inside one; the filler is longer than a block
        self.big(n=8, filler=3000)
        h = ar.History(self.path, typed)
        h.older(100)
        self.assertTrue(h.done)
        self.assertEqual([e["text"] for e in h.x], ["prompt %d" % k for k in range(7, -1, -1)])
        for i, k in enumerate(range(7, -1, -1)):
            self.assertEqual([r["text"] for r in h.replies(i)], ["reply %d a\n\nreply %d b" % (k, k)])
        # the same as reading forward: the newest exchange's replies are Transcript's
        t = ar.Transcript(self.path, typed)
        t.read()
        self.assertEqual(h.replies(0), t.replies())

    def test_it_starts_where_transcript_stopped_and_reads_on_as_it_does(self):
        self.add(user("one", 1), part("m1", text("r1"), "end_turn", 2))
        end = os.path.getsize(self.path)
        self.add(user("two", 3))  # typed while the session works: Transcript has not read it yet
        h = ar.History(self.path, typed)
        h.older(11, end)
        self.assertEqual([e["text"] for e in h.x], ["one"])
        self.add(part("m2", text("r2"), "end_turn", 4))
        self.assertTrue(h.refresh(os.path.getsize(self.path)))
        self.assertEqual([e["text"] for e in h.x], ["two", "one"])
        self.assertEqual([r["text"] for r in h.replies(0)], ["r2"])
        self.add(part("m3", text("r3"), "end_turn", 5))
        h.refresh(os.path.getsize(self.path))
        self.assertEqual([r["text"] for r in h.replies(0)], ["r2", "r3"])
        self.assertFalse(h.refresh(os.path.getsize(self.path)))

    def test_a_shorter_file_starts_afresh_and_a_line_seen_twice_counts_once(self):
        a = part("m1", text("r1"), "end_turn", 2)
        self.add(user("one", 1), a, a)
        h = ar.History(self.path, typed)
        h.older(11)
        self.assertEqual([r["text"] for r in h.replies(0)], ["r1"])
        open(self.path, "w").close()
        self.add(user("new", 1))
        self.assertTrue(h.refresh(os.path.getsize(self.path)))
        h.older(11, os.path.getsize(self.path))
        self.assertEqual([e["text"] for e in h.x], ["new"])

    def test_a_queued_prompt_and_a_pasted_one_start_an_exchange_and_tool_results_do_not(self):
        self.add(user("one", 1), tool_result(2), part("m1", text("r1"), "end_turn", 3),
                 {"type": "attachment", "uuid": "q1", "timestamp": ts(4),
                  "attachment": {"type": "queued_command", "prompt": "queued two"}},
                 part("m2", text("r2"), "end_turn", 5))
        h = ar.History(self.path, typed)
        h.older(11)
        self.assertEqual([e["text"] for e in h.x], ["queued two", "one"])
        self.assertEqual(h.x[0]["id"], "q1")


class PromptText(unittest.TestCase):
    """prompt_text(): an older exchange's prompt whole, for the box over its replies (asked 2026-12-06)."""
    ns = pyw("prompt_text", "prompt_words", "PASTED", "PROMPT_FULL", "PASTE_OPEN", "PASTE_SHUT")

    def full(self, content):
        return self.ns["prompt_text"]({"type": "user", "message": {"role": "user", "content": content}})

    def test_its_lines_are_kept_and_runs_of_blank_lines_are_one(self):
        self.assertEqual(self.full("first line\nsecond line\n\n\n \nafter the gap\r\nlast"),
                         "first line\nsecond line\n\nafter the gap\nlast")

    def test_a_pasted_block_is_unwrapped(self):
        self.assertEqual(self.full('look:\n<pasted_content id="a1">\nline one\nline two\n</pasted_content>'),
                         "look:\nline one\nline two")

    def test_a_picture_is_claude_codes_own_label_or_image_and_a_document_its_title(self):
        img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBOR"}}
        self.assertEqual(self.full([text("[Image #1] Is this the right button?"), img]), "[Image #1] Is this the right button?")
        self.assertEqual(self.full([text("My answers are inside."), img, img]), "My answers are inside.\n[image] [image]")
        self.assertEqual(self.full([text("A report."), {"type": "document", "title": "march.pdf", "source": {}}]),
                         "A report.\n[march.pdf]")

    def test_marks_keep_what_was_pasted_apart_from_what_was_typed(self):
        o = {"type": "user", "message": {"role": "user", "content":
             'look:\n<pasted_content id="a1">\nline one\nline two\n</pasted_content id="a1">\n\n then this'}}
        self.assertEqual(self.ns["prompt_text"](o, True), "look:\nline one\nline two\n\n then this")
        self.assertEqual(self.ns["prompt_text"](o), "look:\nline one\nline two\n\n then this")  # the box's words

    def test_a_queued_prompt_and_the_cut(self):
        q = {"type": "attachment", "attachment": {"type": "queued_command", "prompt": [text("queued\nprompt")]}}
        self.assertEqual(self.ns["prompt_text"](q), "queued\nprompt")
        long = self.full("x" * (self.ns["PROMPT_FULL"] + 50))
        self.assertEqual((len(long), long[-1]), (self.ns["PROMPT_FULL"], "…"))

    def test_history_keeps_it_beside_the_rows_words_and_the_panel_hands_it_with_the_exchange(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        try:
            path = os.path.join(d, "s.jsonl")
            lines = [user("line one\nline two\nline three\nline four", 1), part("m1", text("r1"), "end_turn", 2),
                     user("now", 3), part("m2", text("r2"), "end_turn", 4)]
            with open(path, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(o) + "\n" for o in lines))
            bare = ar.History(path, typed)
            bare.older(11)
            self.assertNotIn("full", bare.x[1])  # without full(o) nothing more is kept
            h = ar.History(path, typed, self.ns["prompt_text"])
            h.older(11)
            self.assertEqual((h.x[1]["text"], h.x[1]["full"]),
                             ("line one line two line three line four", "line one\nline two\nline three\nline four"))
            t = ar.Transcript(path, typed)
            t.read()
            p = history_panel()
            p.hists[path] = h
            p.tabs = [{"s": {"id": "s1", "path": path}, "t": t}]
            r = p.reply_exchange("s1", h.x[1]["id"])
            self.assertEqual(r["older"]["prompt"], {"when": ar.when_of(ar.stamp(ts(1))),
                                                    "text": "line one\nline two\nline three\nline four"})
            self.assertEqual([x["id"] for x in r["older"]["replies"]], ["m1"])
        finally:
            shutil.rmtree(d)


def node_page(js):
    """The page's pure section (from its markdown to its drawing) in node, then js, which prints JSON; its output."""
    import subprocess
    with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
        page = f.read()
    keep = [l for l in page.splitlines() if l.startswith(("const esc =", "const CHEV ="))]
    a, b = page.index("// ---------- Claude's markdown"), page.index("// ---------- drawing ----------")
    d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
    try:
        path = os.path.join(d, "sent.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(keep) + "\n" + page[a:b] + "\n" + js)
        r = subprocess.run([shutil.which("node"), path], capture_output=True, text=True, encoding="utf-8", timeout=30)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


# A reply with every kind of block an answer goes under, and the answers the page would hand the panel for it, by key
# ("<block>", "<table>.<row>", "<a>-<b>", "<table>.<a>-<b>", "whole"); texts with what mine() changes on the way
# (a ":N", a line starting with ">", a blank line inside), a picture and a file.
SENT_A = ("Here is the plan for the release.\n\n## Scope\n\n1. **Pricing:** monthly or yearly?\n2. Ship it on Thursday?\n"
          "   It depends on QA.\n3. Keep the old export for a month.\n\n| Step | Owner | Due |\n|---|---|---|\n"
          "| Build | Ada | Mon |\n| Test `:2` cases | Deniz | Tue |\n| Ship | Ada | Thu |\n\n```python\nprint(\"ready\")\n```\n\n"
          "---\n\n> A note quoted by Claude.\n> Its second line.\n\nShall I start? Say \"go\" or wait.")
SENT_B = "Second reply.\n\n- one\n- two"
PIC, DOC = "C:\\x\\shots\\shot one.png", "C:\\x\\notes.txt"
SENT_A_ANSWERS = [("2", "Monthly. :3 is fine\n> not a quote", []), ("3", "Yes,\n\nif QA passes", []),
                  ("2-4", "All three are fine.", []), ("5.2", "Deniz is away that week.", []),
                  ("5.2-3", "Move both a day.", []), ("5", "The table looks right.", []),
                  ("6", "Use logging, as in \ue000%s\ue001 here." % PIC, [PIC]), ("8", "Agreed.", []),
                  ("9", "Go.", []), ("whole", "Thanks, see \ue000%s\ue001." % DOC, [DOC])]
SENT_KEYS_JS = r"""
const want = %s;
const out = [];
for (const [rid, text, list] of want) {
  const bs = blocks(text);
  for (const [k, answer] of list) {
    let line = -1, passage = "";
    const rr = /^(\d+)\.(\d+)-(\d+)$/.exec(k), r1 = /^(\d+)\.(\d+)$/.exec(k), ar = /^(\d+)-(\d+)$/.exec(k);
    if (rr) { const t = bs[+rr[1]]; passage = t.rowSrc.slice(rr[2] - 1, +rr[3]).join("\n"); line = t.rowAt[rr[3] - 1]; }
    else if (r1) { const t = bs[+r1[1]]; passage = t.rowSrc[r1[2] - 1]; line = t.rowAt[r1[2] - 1]; }
    else if (ar) { passage = areaMarkdown([text], [[0, span(+ar[1], +ar[2])]]); line = bs[+ar[2]].to; }
    else if (k !== "whole") { passage = bs[+k].src; line = bs[+k].last; }
    out.push({key: rid + "#" + k, line, passage, text: answer[0], files: answer[1]});
  }
}
console.log(JSON.stringify(out));
"""
SENT_VIEW_JS = r"""
const texts = %s, out = [];
for (const t of texts) {
  const v = sentView(t);
  if (!v) { out.push(null); continue; }
  out.push(v.parts.map(p => {
    if (p.kind === "text") return {text: p.text};
    const pl = sentPlace(p), got = [];
    for (const [n, as] of Object.entries(pl.own)) for (const a of as) got.push([n, a.text, a.files]);
    for (const [n, as] of Object.entries(pl.rows)) for (const a of as) got.push([n, a.text, a.files]);
    for (const g of pl.areas) got.push([g.a + "-" + g.b, g.ans.text, g.ans.files]);
    for (const g of pl.rowAreas) got.push([g.n + "." + g.a + "-" + g.b, g.ans.text, g.ans.files]);
    for (const a of pl.whole) got.push(["whole", a.text, a.files]);
    return {when: p.when, srcs: pl.bs.map(b => b.src === undefined ? b.kind : b.src), got: got.sort(),
      plain: Object.entries(pl.plain).map(([n, as]) => [n, as.map(a => a.text)]), loose: pl.loose.map(a => (a.lead ? a.lead + " " : "") + a.text)};
  }));
}
out.push(%s.map(t => blocks(t).map(b => b.src === undefined ? b.kind : b.src)));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SentView(unittest.TestCase):
    """An older exchange's prompt that Send to Session (or Copy) pasted, read back by the page's sentView() and
    sentPlace() (asked 2026-12-06): built with the real send code (the page's keys and lines, the panel's
    reply_text() and the paste as Claude Code stores it, prompt_text(marks=True)), parsed back, compared: the reply's
    blocks as they were, each answer under the block, row, area or rows it answers, as typed. Since 2026-12-06 Send to
    Session pastes Copy's text in one paste ("send"); prompts it pasted in pieces before ("pieces") are still read."""
    ns = pyw("prompt_text", "prompt_words", "PASTED", "PROMPT_FULL", "PASTE_OPEN", "PASTE_SHUT")

    @classmethod
    def setUpClass(cls):
        want = [["mA", SENT_A, [[k, [t, f]] for k, t, f in SENT_A_ANSWERS]],
                ["mB", SENT_B, [["1", ["ok, one", []]], ["whole", ["Both fine.", []]]]]]
        cls.keys = node_page(SENT_KEYS_JS % json.dumps(want))

    def build(self, answers, how, at=(None, None)):
        """What the panel pasted, as Claude Code keeps the prompt, then prompt_text(). how: "send" (one paste of
        reply_text(): Claude Code takes the pictures' paths alone at its end out, attaches them as images, shows them
        as [Image #N] before the paste and drops the paste's blank lines: 2.1.337, measured 2026-12-06,
        tools/one-paste-trial.py), "copy" (the same text pasted with no picture Claude Code attaches) or "pieces"
        (Send to Session before 2026-12-06: the text up to a picture, the picture's path alone, which became
        [Image #N] there, the text after it, ..., no number and no naming line for a picture)."""
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "mA", SENT_A, at[0])
        p.seen("s1", "mB", SENT_B, at[1])
        text = p.reply_text("s1", answers)
        wrap = lambda t, k: '<pasted_content id="p%d">\n%s\n</pasted_content id="p%d">' % (k, t, k)
        content = None
        if how == "send" and PIC in text:
            body, tail = text.rsplit("\n\n", 1)
            pics = len(tail.split("\n"))
            body = "\n".join(l for l in body.split("\n") if l.strip())
            content = [{"type": "text", "text": " ".join("[Image #%d]" % (k + 1) for k in range(pics)) + "\n\n"
                        + wrap(body, 0) + "\n\n Typed after it."}] + [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}}] * pics
        elif how == "pieces":  # each picture's naming line gone, the paste split at the picture
            body = text.rsplit("\n\n", 1)[0] if PIC in text else text
            body = "\n".join(l for l in body.split("\n") if not l.startswith("[Image "))
            out, n = [], 0
            for k, piece in enumerate(re.split(r"\[Image \d+\]", body)):
                if k:
                    n += 1
                    out.append("[Image #%d]" % n)
                out.append(wrap(piece, k))
            text = "\n\n" + "".join(out)
        else:
            text = "\n\n" + wrap(text, 1)
        if content is None:
            content = text + "\n\n Typed after it."
        return self.ns["prompt_text"]({"type": "user", "message": {"role": "user", "content": content}}, True)

    def view(self, *texts):
        return node_page(SENT_VIEW_JS % (json.dumps(list(texts)), json.dumps([SENT_A, SENT_B])))

    def test_one_reply_sent_every_answer_under_what_it_answers(self):
        sent = [a for a in self.keys if a["key"].startswith("mA#")]
        v = self.view(self.build(sent, "send", at=(ar.stamp("2026-12-06T10:00:00Z"), None)))
        parts, orig = v[0], v[1]
        # one paste: the pictures Claude Code attached before it ([Image #1]) are the answer's own [Image 1], not words
        self.assertEqual([list(p) for p in parts], [["when", "srcs", "got", "plain", "loose"], ["text"]])
        self.assertEqual(parts[1], {"text": "Typed after it."})  # typed round the paste: plain text, never an answer
        r = parts[0]
        self.assertEqual(r["srcs"], orig[0])  # the reply's blocks exactly as they were
        self.assertEqual((r["plain"], r["loose"]), ([], []))
        got = {k: (t, f) for k, t, f in r["got"]}
        self.assertEqual(sorted(got), sorted(k for k, _, _ in SENT_A_ANSWERS))
        self.assertEqual(got["2"], ("Monthly. :3 is fine\n> not a quote", {}))  # mine()'s `:3` and "\>" undone
        self.assertEqual(got["3"], ("Yes,\nif QA passes", {}))  # Claude Code dropped the paste's blank lines
        self.assertEqual(got["6"], ("Use logging, as in [Image 1] here.", {"Image 1": PIC}))  # its thumbnail named
        self.assertEqual(got["whole"], ("Thanks, see [File 1].", {"File 1": DOC}))
        for k in ("2-4", "5.2", "5.2-3", "5", "8", "9"):
            self.assertEqual(got[k][0], dict((a, b) for a, b, _ in SENT_A_ANSWERS)[k], k)

    def test_a_prompt_pasted_in_pieces_before_is_still_read(self):
        sent = [a for a in self.keys if a["key"].startswith("mA#")]
        v = self.view(self.build(sent, "pieces", at=(ar.stamp("2026-12-06T10:00:00Z"), None)))
        r = v[0][0]
        self.assertEqual((r["srcs"], r["plain"], r["loose"]), (v[1][0], [], []))
        got = {k: (t, f) for k, t, f in r["got"]}
        self.assertEqual(got["3"], ("Yes,\n\nif QA passes", {}))
        self.assertEqual(got["6"], ("Use logging, as in [Image #1] here.", {}))  # pasted alone: Claude Code's own

    def test_copy_names_its_picture_and_file_with_their_paths(self):
        sent = [a for a in self.keys if a["key"].startswith("mA#")]
        r = self.view(self.build(sent, "copy"))[0][0]
        got = {k: (t, f) for k, t, f in r["got"]}
        self.assertEqual(got["6"], ("Use logging, as in [Image 1] here.", {"Image 1": PIC}))
        # the picture's path alone at the copy's end (for Claude Code to attach it) is no one's words
        self.assertEqual(got["whole"], ("Thanks, see [File 1].", {"File 1": DOC}))
        self.assertEqual(r["srcs"], self.view()[0][0])

    def test_two_replies_sent_as_one_each_its_own_answers_the_whole_answer_after_the_newest(self):
        sent = [a for a in self.keys if a["key"] in ("mA#8", "mB#1", "mB#whole")]
        v = self.view(self.build(sent, "send", at=(ar.stamp("2026-12-06T10:00:00Z"), ar.stamp("2026-12-06T10:05:00Z"))))
        a, b = v[0][0], v[0][1]
        self.assertEqual((a["when"], b["when"]), (ar.when_of(ar.stamp("2026-12-06T10:00:00Z")), ar.when_of(ar.stamp("2026-12-06T10:05:00Z"))))
        self.assertEqual((a["srcs"], b["srcs"]), (v[1][0], v[1][1]))
        self.assertEqual(a["got"], [["8", "Agreed.", {}]])
        self.assertEqual(b["got"], [["1", "ok, one", {}], ["whole", "Both fine.", {}]])

    def test_a_reply_sent_as_it_is_has_no_answer(self):
        v = self.view(self.build([{"key": "mB#", "line": -1, "passage": "", "text": ""}], "send"))
        self.assertEqual((v[0][0]["srcs"], v[0][0]["got"]), (v[1][1], []))

    def test_what_it_cannot_place_stays_as_plain_text(self):
        sent = ar.format_answered_replies([(SENT_B, "10:05", [(2, "- one", "ok", 0)])])
        odd = sent.replace("> - two", "a line of my own\n\n> - two") + '\n\nMy answer to row "Nowhere" of the table: lost?'
        r = self.view(odd)[0][0]
        self.assertEqual(r["got"], [["1", "ok\n\na line of my own", {}]])  # after an answer: part of it, as it was typed
        odd = sent.replace(">\n> - one", ">\nstray words\n> - one")
        r = self.view(odd)[0][0]
        self.assertEqual(r["plain"], [["0", ["stray words"]]])  # in place, as plain text
        r = self.view(sent + '\n\nMy answer to row "Nowhere" of the table: lost?')[0][0]
        self.assertEqual(r["loose"], ['My answer to row "Nowhere" of the table: lost?'])

    def test_a_prompt_in_another_format_stays_plain(self):
        self.assertEqual(self.view("Run the totals again.", "> a quote\n\nwhat do you think of it?",
                                   "\ue004pasted log\nline\ue005 what is this?")[:3], [None, None, None])

    def test_an_areas_copy_and_the_older_heading_are_read_too(self):
        copy = ar.area_copy("- one\n- two", [(1, "- one\n- two", "Both fine.", 2)])  # no heading: quoted from the start
        old = ar.format_answered_replies([(SENT_B, "10:05", [(2, "- one", "ok", 0)])]).split("\n", 1)[1]
        v = self.view(copy, 'My answers inside your reply of 10:05 (your reply is quoted with "> "):' + old)
        self.assertEqual((v[0][0]["when"], v[0][0]["got"]), ("", [["0-1", "Both fine.", {}]]))
        self.assertEqual((v[1][0]["when"], v[1][0]["got"]), ("10:05", [["1", "ok", {}]]))


def history_panel():
    """The panel's history methods on a stand-in panel (taken out of agent-panel.pyw by ast)."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    names = ("latest_of", "history_of", "older_of", "reply_exchange", "seen", "live_of", "kept_ids")
    keep = [n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"SEEN_MAX": 400, "typed_prompt": typed, "err": lambda t: {"err": True, "t": t}, "bg_only": pyw("bg_only")["bg_only"],
          "prompt_text": pyw("prompt_text", "prompt_words", "PASTED", "PROMPT_FULL", "PASTE_OPEN", "PASTE_SHUT")["prompt_text"]}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    import queue
    p = type("P", (), {n: ns[n] for n in names})()
    p.reply_mod, p.reply_seen, p.hists, p.hist_n, p.reply_x = ar, {}, {}, {}, None
    p.drafts, p.reply_boxes = None, {}
    p.hlock, p.events = threading.Lock(), queue.Queue()
    return p


def view(p, x, status="idle"):
    """What the panel's latest_of() hands for tab x, its session idle (or as status says)."""
    x["s"].setdefault("status", status)
    return p.latest_of(x["s"], x["t"])


class Rewind(Base):
    """A rewind (Esc Esc, /rewind; asked 2026-12-06): Claude Code writes nothing until the next prompt, which it chains
    (parentUuid) to the line the conversation went back to; the file only grows (measured on this PC's transcripts).
    The history list shows only the conversation as it stands; the branch left goes, its replies' ids in gone."""

    def chain(self, *objs, parent="last"):
        """Lines as Claude Code writes them: "parentUuid" first, each chained to the line before (or to parent)."""
        out = []
        for o in objs:
            p = self.last if parent == "last" else parent
            parent = "last"
            out.append({"parentUuid": p, **o})
            self.last = o["uuid"]
        self.add(*out)

    def setUp(self):
        super().setUp()
        self.last, self.block = None, ar.BLOCK

    def tearDown(self):
        ar.BLOCK = self.block
        super().tearDown()

    def exchange(self, k, sec, extra=0):
        """Prompt k, a tool call, its result, a status line, and reply m<k>; returns the reply's last line's uuid."""
        self.chain(user("prompt %s" % k, sec), part("t%s" % k, TOOL, "tool_use", sec), tool_result(sec),
                   {"type": "system", "uuid": "s%s" % k, "subtype": "status"},
                   part("m%s" % k, text("reply %s" % k), "end_turn", sec + 1))
        if extra:
            with open(self.path, "ab") as f:  # a long tool output inside the exchange, so it spans blocks
                f.write(json.dumps({"parentUuid": self.last, "type": "user", "uuid": "big%s" % k,
                                    "toolUseResult": {"stdout": "x"}, "message": {"content": [
                                        {"type": "tool_result", "tool_use_id": "t", "content": "y" * extra}]}}).encode() + b"\n")
            self.last = "big%s" % k
            self.chain(part("m%sb" % k, text("reply %s again" % k), "end_turn", sec + 1))
        return self.last

    def rows(self, h):
        return [e["text"] for e in h.x]

    def test_a_rewind_then_a_new_prompt_leaves_the_branch_out(self):
        after1 = self.exchange(1, 10)
        self.exchange(2, 20)
        self.exchange(3, 30)
        self.last = after1  # back to the end of exchange 1: 2 and 3 are the branch left
        self.exchange(4, 40)
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["prompt 4", "prompt 1"])
        self.assertEqual(h.gone, {"m2", "m3"})
        self.assertEqual([r["text"] for r in h.replies(1)], ["reply 1"])
        t = ar.Transcript(self.path, typed)  # Latest: the new prompt's reply
        t.read()
        self.assertEqual([r["text"] for r in t.replies()], ["reply 4"])
        self.assertEqual(h.replies(0), t.replies())

    def test_a_rewind_with_no_new_prompt_yet_changes_nothing_in_the_file(self):
        self.exchange(1, 10)
        self.exchange(2, 20)
        size = os.path.getsize(self.path)
        h = ar.History(self.path, typed)
        h.older(20)
        # nothing is written until the next prompt (measured): the list stays as the file says
        self.assertEqual(os.path.getsize(self.path), size)
        self.assertEqual(self.rows(h), ["prompt 2", "prompt 1"])

    def test_two_rewinds_in_a_row(self):
        after1 = self.exchange(1, 10)
        self.exchange(2, 20)
        self.last = after1
        after3 = self.exchange(3, 30)
        self.exchange(4, 40)
        self.last = after1  # back again, before 3
        self.exchange(5, 50)
        self.last = after1  # and again
        self.exchange(6, 60)
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["prompt 6", "prompt 1"])
        self.assertEqual(h.gone, {"m2", "m3", "m4", "m5"})
        self.assertNotEqual(after3, None)

    def test_a_rewind_to_the_middle_keeps_what_came_before(self):
        self.exchange(1, 10)
        after2 = self.exchange(2, 20)
        self.exchange(3, 30)
        self.last = after2
        self.exchange(4, 40)
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["prompt 4", "prompt 2", "prompt 1"])

    def test_a_long_branch_across_blocks_and_show_older(self):
        ar.BLOCK = 2048  # the branch left spans many blocks; the line gone back to is blocks away
        after = [self.exchange(k, k * 10, extra=1500) for k in range(1, 6)]
        for k in range(6, 12):
            self.exchange(k, k * 10, extra=1500)
        self.last = after[-1]  # back to the end of exchange 5
        self.exchange(12, 200, extra=1500)
        h = ar.History(self.path, typed)
        h.older(3)
        self.assertEqual(self.rows(h)[:3], ["prompt 12", "prompt 5", "prompt 4"])
        h.older(100)
        self.assertTrue(h.done)
        self.assertEqual(self.rows(h), ["prompt 12"] + ["prompt %d" % k for k in range(5, 0, -1)])
        self.assertEqual(h.gone, {"m%d" % k for k in range(6, 12)} | {"m%db" % k for k in range(6, 12)})

    def test_read_on_a_rewind_drops_the_rows_it_left(self):
        after1 = self.exchange(1, 10)
        self.exchange(2, 20)
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["prompt 2", "prompt 1"])
        self.last = after1
        self.exchange(3, 30)
        self.assertTrue(h.refresh(os.path.getsize(self.path)))
        self.assertEqual(self.rows(h), ["prompt 3", "prompt 1"])
        self.assertEqual(h.gone, {"m2"})

    def test_read_on_a_rewind_further_back_than_read_reads_back_again(self):
        after1 = self.exchange(1, 10)
        for k in range(2, 6):
            self.exchange(k, k * 10)
        end = os.path.getsize(self.path)
        h = ar.History(self.path, typed)
        h.older(2, end)  # only the last exchanges read
        h.low = h.where[after1] + 1  # as if the read stopped right after exchange 1
        h.where.pop(after1)
        self.last = after1
        self.exchange(6, 60)
        self.assertTrue(h.refresh(os.path.getsize(self.path)))
        h.older(20, os.path.getsize(self.path))
        self.assertEqual(self.rows(h), ["prompt 6", "prompt 1"])
        self.assertTrue({"m2", "m3", "m4", "m5"} <= h.gone)

    def test_a_parent_in_no_line_hides_nothing(self):
        self.exchange(1, 10)
        self.exchange(2, 20)
        self.last = "not-in-this-file"
        self.exchange(3, 30)
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["prompt 3", "prompt 2", "prompt 1"])
        self.assertEqual(h.gone, set())

    def test_a_queued_prompt_is_never_a_rewind(self):
        self.exchange(1, 10)
        mid = self.last
        self.chain(user("prompt 2", 20), part("t2", TOOL, "tool_use", 20))
        # a prompt typed while Claude works: an attachment chained to the line then last, the work going on beside it
        self.chain({"type": "attachment", "uuid": "q1", "timestamp": ts(21),
                    "attachment": {"type": "queued_command", "prompt": "queued words", "commandMode": "prompt"}},
                   parent=mid)
        self.chain(part("m2", text("reply 2"), "end_turn", 22), parent="t2-line")
        h = ar.History(self.path, typed)
        h.older(20)
        self.assertEqual(self.rows(h), ["queued words", "prompt 2", "prompt 1"])


def interrupt(sec=0, tool=False):
    """Claude Code's line after a turn the user stopped with Esc."""
    n[0] += 1
    t = "[Request interrupted by user%s]" % (" for tool use" if tool else "")
    return {"type": "user", "uuid": "i%d" % n[0], "timestamp": ts(sec), "message": {"role": "user", "content": [text(t)]}}


class Cancelled(Base):
    """A prompt with no reply text never blanks the reply window (asked 2026-12-13). Measured read-only over 8,992
    prompts of this PC's transcripts: Esc during the turn leaves Claude Code's INTERRUPT line; Esc right after sending
    takes the prompt back into the input box and leaves nothing after it, and the next prompt goes back to the same
    parent (a rewind's branch); a prompt typed and still waiting for its first text is worked on. Latest keeps the last
    reply there is; a cancelled prompt is ignored altogether; a session with no reply at all is as before."""

    chain, exchange = Rewind.chain, Rewind.exchange

    def setUp(self):
        super().setUp()
        self.last = None

    def tab(self, status="idle"):
        t = ar.Transcript(self.path, typed)
        t.read()
        return {"s": {"id": "s1", "path": self.path, "status": status}, "t": t, "read": True}

    def look(self, p, x):
        x["t"].read()
        v = p.latest_of(x["s"], x["t"])
        return ([r["id"] for r in v["reps"]], v["pending"], [r["text"] for r in v["rows"]], v["prompt"]["text"] if v["prompt"] else None)

    def test_history_marks_a_stopped_turn_and_an_assistant_line_read_back_and_on(self):
        self.exchange(1, 1)
        self.chain(user("stopped at once", 10), interrupt(11))
        self.chain(user("stopped mid work", 20), part("t3", TOOL, "tool_use", 21), interrupt(22, tool=True))
        self.chain(user("api error", 30), part("e4", text("API Error: 500"), "end_turn", 31, model="<synthetic>"))
        h = ar.History(self.path, typed)
        h.older(20)
        flags = lambda: [(e["text"], e["asst"], e["cut"]) for e in h.x]
        want = [("api error", True, False), ("stopped mid work", True, True), ("stopped at once", False, True),
                ("prompt 1", True, False)]
        self.assertEqual(flags(), want)
        self.chain(user("taken back", 40))  # read on: nothing after it yet
        h.refresh(os.path.getsize(self.path))
        self.assertEqual(flags()[0], ("taken back", False, False))
        self.chain(interrupt(41))
        h.refresh(os.path.getsize(self.path))
        self.assertEqual(flags()[0], ("taken back", False, True))

    def test_the_rule(self):
        e = lambda asst, cut: {"asst": asst, "cut": cut}
        self.assertTrue(ar.ignored(e(False, True), [], False))  # stopped at once
        self.assertTrue(ar.ignored(e(True, True), [], False))  # stopped mid work, no reply
        self.assertFalse(ar.ignored(e(True, True), [{"id": "m"}], False))  # stopped after a reply: kept
        self.assertTrue(ar.ignored(e(False, False), [], False))  # taken back into the input box
        self.assertFalse(ar.ignored(e(False, False), [], True))  # just sent: its first line may still come
        self.assertFalse(ar.ignored(e(True, False), [], False))  # an API error or work with no text: not cancelled
        x = [{"asst": False, "cut": False}, {"asst": True, "cut": False}, {"asst": True, "cut": True}, {"asst": True, "cut": False}]
        reps = {1: [], 2: [], 3: [{"id": "m3"}]}
        self.assertEqual(ar.latest_view(x, [], True, reps.get), (3, 0, [3]))  # working on 0; 1 waits too; 2 ignored
        self.assertEqual(ar.latest_view(x, [], False, reps.get), (3, 1, [3]))  # 0 taken back, 1 had no reply
        self.assertEqual(ar.latest_view(x, [{"id": "m0"}], False, reps.get), (0, None, [0, 1, 3]))
        self.assertEqual(ar.latest_view(x, [], False, {}.get), (0, None, [0, 1, 2, 3]))  # no reply at all: as before

    def test_a_prompt_working_without_text_keeps_the_last_reply_until_its_first_text(self):
        self.exchange(1, 1)
        p, x = history_panel(), self.tab("busy")
        self.chain(user("prompt 2", 10), part("t2", TOOL, "tool_use", 11))
        self.assertEqual(self.look(p, x), (["m1"], ar.stamp(ts(10)), ["prompt 1"], "prompt 1"))
        self.chain(part("n2", text("first words"), "tool_use", 12))  # live text: the switch
        self.assertEqual(self.look(p, x), (["n2"], None, ["prompt 2", "prompt 1"], "prompt 2"))

    def test_a_prompt_stopped_at_once_is_ignored_with_or_without_the_line(self):
        self.exchange(1, 1)
        p, x = history_panel(), self.tab()
        self.chain(user("stopped", 10), interrupt(11))
        self.assertEqual(self.look(p, x), (["m1"], None, ["prompt 1"], "prompt 1"))
        x["s"]["status"] = "busy"  # the line already says it was stopped
        self.assertEqual(self.look(p, x)[:3], (["m1"], None, ["prompt 1"]))
        self.chain(user("stopped mid work", 20), part("t3", TOOL, "tool_use", 21), interrupt(22, tool=True))
        x["s"]["status"] = "idle"
        self.assertEqual(self.look(p, x), (["m1"], None, ["prompt 1"], "prompt 1"))

    def test_a_prompt_taken_back_into_the_input_box_and_sent_again(self):
        self.exchange(1, 1)
        p, x = history_panel(), self.tab()
        back_to = self.last
        self.chain(user("first try", 10))  # Esc at once: back in the input box, the session idle, nothing after it
        self.assertEqual(self.look(p, x), (["m1"], None, ["prompt 1"], "prompt 1"))
        x["s"]["status"] = "busy"  # sent again, edited: a sibling of the first try
        self.chain(user("second try", 20), parent=back_to)
        self.assertEqual(self.look(p, x), (["m1"], ar.stamp(ts(20)), ["prompt 1"], "prompt 1"))
        self.chain(part("m2", text("done"), "end_turn", 21))
        x["s"]["status"] = "idle"
        self.assertEqual(self.look(p, x), (["m2"], None, ["second try", "prompt 1"], "second try"))

    def test_an_api_error_is_no_reply_but_not_cancelled(self):
        self.exchange(1, 1)
        p, x = history_panel(), self.tab()
        self.chain(user("api error", 10), part("e2", text("API Error: 500"), "end_turn", 11, model="<synthetic>"))
        self.assertEqual(self.look(p, x), (["m1"], ar.stamp(ts(10)), ["prompt 1"], "prompt 1"))
        self.exchange(3, 20)  # it stays in the list once a reply follows it
        self.assertEqual(self.look(p, x)[2], ["prompt 3", "api error", "prompt 1"])

    def test_no_reply_at_all_yet_is_as_before(self):
        p = history_panel()
        self.chain(user("first", 1))
        x = self.tab("busy")
        v = p.latest_of(x["s"], x["t"])
        self.assertEqual((v["reps"], v["pending"], v["back"], [r["text"] for r in v["rows"]]), ([], None, False, ["first"]))

    def test_answers_on_the_shown_last_reply_outlive_the_switch(self):
        self.exchange(1, 1)
        p, x = history_panel(), self.tab("busy")
        d = ar.Drafts(os.path.join(self.dir, "drafts.json"))
        d.put("s1", "m1#0", "reply 1", "typed while it works")
        self.chain(user("prompt 2", 10))
        for more in ([], [part("n2", text("first words"), "tool_use", 11)], [part("m2", text("done"), "end_turn", 12)]):
            self.chain(*more) if more else None
            x["t"].read()
            v = p.latest_of(x["s"], x["t"])
            d.expire("s1", x["t"].prompt["at"], ar.shown_ids(v["reps"], []) | v["listed"])
            self.assertEqual(set(d.get("s1")), {"m1#0"}, more)


def turn_end(sec=0):
    """Claude Code's line once a turn has ended (2.1.261 to 2.1.346, interactive sessions)."""
    n[0] += 1
    return {"type": "system", "subtype": "turn_duration", "uuid": "d%d" % n[0], "timestamp": ts(sec), "durationMs": 1000}


class BackgroundOnly(Base):
    """The session's turn has ended while a background agent it started runs (asked 2026-12-13): Claude Code keeps
    "busy" in the session file meanwhile (measured on 2.1.346), its input box is free, and the Reply window is as at
    rest; a turn of its own (a prompt, a background task's notification, a wake-up) locks it again. When unsure, locked."""

    chain, exchange = Rewind.chain, Rewind.exchange
    AGENT = [{"kind": "agent", "what": "", "since": 1}]

    def setUp(self):
        super().setUp()
        self.last = None

    def tab(self, bg=AGENT, status="busy", **s):
        t = ar.Transcript(self.path, typed)
        t.read()
        return {"s": {"id": "s1", "path": self.path, "status": status, "bg": bg, **s}, "t": t}

    def state(self, p, x):
        """(live_of, the page's live, its Still working over finished replies) as push_reply() derives them."""
        x["t"].read()
        v = p.latest_of(x["s"], x["t"])
        live = p.live_of(x["s"], x["t"])
        return live, v["live"], live and bool(v["pending"]) and not v["live"]

    def test_turn_mark(self):
        meta = dict(user("<system-reminder>wake up</system-reminder>"), isMeta=True)
        cases = [(turn_end(), True), (interrupt(), True), (interrupt(tool=True), True), (user("go"), False),
                 (tool_result(), False), (meta, False), (part("m", text("x"), "end_turn"), False),
                 (user("<task-notification>\n<task-id>b1</task-id></task-notification>"), False),
                 (user("<command-name>/usage</command-name>\n<command-message>usage</command-message>"), None),
                 (user("<local-command-stdout>ok</local-command-stdout>"), None),
                 (dict(user("<local-command-caveat>Caveat</local-command-caveat>"), isMeta=True), None),
                 ({"type": "attachment", "attachment": {"type": "queued_command", "prompt": "x"}}, False),
                 ({"type": "attachment", "attachment": {"type": "hook_additional_context"}}, None),
                 ({"type": "system", "subtype": "stop_hook_summary"}, None), ({"type": "last-prompt"}, None),
                 (dict(turn_end(), isSidechain=True), None), (dict(part("m", text("x"), "end_turn"), isSidechain=True), None)]
        for o, want in cases:
            self.assertEqual(ar.turn_mark(o), want, o)

    def test_transcript_follows_the_turn(self):
        t = ar.Transcript(self.path, typed)
        self.add(user("go", 1))
        t.read()
        self.assertFalse(t.ended)
        self.add(part("m1", TOOL, "tool_use", 2), tool_result(3), part("m2", text("Started."), "end_turn", 4))
        t.read()
        self.assertFalse(t.ended)
        self.add(turn_end(5))
        t.read()
        self.assertTrue(t.ended)
        self.add(user("<local-command-stdout>ok</local-command-stdout>", 6))
        t.read()
        self.assertTrue(t.ended)  # a local command starts no turn
        self.add(user("<task-notification>\n<task-id>a1</task-id></task-notification>", 7))
        t.read()
        self.assertFalse(t.ended)
        t2 = ar.Transcript(self.path, typed)  # a first read finds the same
        t2.read()
        self.assertFalse(t2.ended)
        self.assertIsNone(ar.Transcript(self.path, typed).ended)  # nothing read yet: unknown

    def test_busy_with_an_agent_after_the_turn_ended_is_at_rest(self):
        p = history_panel()
        self.chain(user("start an agent", 1), part("t1", TOOL, "tool_use", 2), tool_result(2),
                   part("m1", text("Started it in the background."), "end_turn", 3))
        x = self.tab()
        self.assertEqual(self.state(p, x), (True, True, False))  # the turn has not ended yet: locked, live
        self.chain(turn_end(4))
        self.assertEqual(self.state(p, x), (False, False, False))  # ended, the agent runs: at rest
        v = p.latest_of(x["s"], x["t"])
        self.assertEqual(([r["id"] for r in v["reps"]], v["pending"]), (["m1"], None))
        self.chain(user("a prompt typed meanwhile", 10))  # the user's own turn: locked
        self.assertEqual(self.state(p, x), (True, False, True))
        self.chain(part("m2", text("Answered."), "end_turn", 11), turn_end(12))
        self.assertEqual(self.state(p, x), (False, False, False))
        self.chain(user("<task-notification>\n<task-id>a1</task-id> done</task-notification>", 20))
        self.assertEqual(self.state(p, x)[0], True)  # the agent's end starts a turn by itself: busy again
        self.chain(part("m3", text("The agent finished."), "end_turn", 21), turn_end(22))
        self.assertEqual(self.state(p, x)[0], False)

    def test_unsure_stays_locked(self):
        p = history_panel()
        self.chain(user("go", 1), part("m1", text("Done."), "end_turn", 2), turn_end(3))
        self.assertTrue(self.state(p, self.tab(bg=[]))[0])  # busy with no background work seen
        self.assertTrue(self.state(p, self.tab(waiting="question"))[0] is False)  # asking: never live, as before
        self.assertFalse(ar.Transcript(self.path, typed).ended)  # unread: unknown
        self.assertTrue(p.live_of({"status": "busy", "bg": self.AGENT}, ar.Transcript(self.path, typed)))
        self.assertTrue(p.live_of({"status": "busy", "bg": self.AGENT}))  # no transcript at all
        self.assertTrue(self.state(p, self.tab(bg=[], agents=[{"name": "Codex"}]))[0] is False)  # an outside agent counts
        self.chain(user("taken back into the input box", 10))  # no line after it: may still be starting, locked
        self.assertTrue(self.state(p, self.tab())[0])
        self.chain(interrupt(11))  # stopped: the turn is over
        self.assertFalse(self.state(p, self.tab())[0])

    def test_idle_and_shell_unchanged(self):
        p = history_panel()
        self.chain(user("go", 1), part("m1", text("Done."), "end_turn", 2))
        for status in ("idle", "shell"):  # a background command alone leaves the session "shell" (measured): at rest
            self.assertFalse(self.state(p, self.tab(status=status))[0])


class HistoryPanel(Base):
    """The rows the reply window is handed, Show Older's rows, and an exchange shown in place of Latest."""

    def test_rows_newest_first_the_first_latest_with_its_reply_ids_and_more(self):
        for k in range(14):
            self.add(user("prompt %d" % k, k * 2), part("m%d" % k, text("reply %d" % k), "end_turn", k * 2 + 1))
        t = ar.Transcript(self.path, typed)
        t.read()
        p = history_panel()
        x = {"s": {"id": "s1", "path": self.path}, "t": t, "read": True}
        p.tabs = [x]
        h = view(p, x)
        self.assertEqual(len(h["rows"]), 10)
        self.assertTrue(h["more"])
        self.assertEqual(h["rows"][0]["latest"], True)
        self.assertEqual([(r["text"], r["replies"]) for r in h["rows"][:2]], [("prompt 13", ["m13"]), ("prompt 12", ["m12"])])
        p.hist_n["s1"] = 20  # Show Older
        h = view(p, x)
        self.assertEqual((len(h["rows"]), h["more"]), (14, False))
        self.assertEqual(h["rows"][-1]["text"], "prompt 0")
        # an older exchange shown in place of Latest: its replies, noted as handed for Send to Session
        r = p.reply_exchange("s1", h["rows"][3]["id"])
        self.assertEqual(r["older"]["replies"], [{"id": "m10", "text": "reply 10", "when": ar.when_of(ar.stamp(ts(21)))}])
        self.assertEqual(p.reply_seen[("s1", "m10")][0], "reply 10")
        self.assertEqual(p.older_of("s1")["id"], h["rows"][3]["id"])
        self.assertIsNone(p.older_of("s2"))
        self.assertEqual(p.reply_exchange("s1", ""), {"older": None})
        self.assertIsNone(p.older_of("s1"))
        self.assertTrue(p.reply_exchange("s1", "gone")["err"])

    def test_an_answer_lives_while_the_list_holds_its_exchange(self):
        # Drafts' rule with the listed exchanges counted as shown: an answer to a listed exchange's reply outlives a
        # newer prompt as a pinned reply's does; one to an exchange past the list goes as before
        for k in range(14):
            self.add(user("prompt %d" % k, k * 2), part("m%d" % k, text("reply %d" % k), "end_turn", k * 2 + 1))
        t = ar.Transcript(self.path, typed)
        t.read()
        p = history_panel()
        s = {"id": "s1", "path": self.path}
        listed = view(p, {"s": s, "t": t})["listed"]
        self.assertEqual(listed, {"m%d" % k for k in range(4, 13)})  # rows 2 to 10; m13 is Latest's
        d = ar.Drafts(os.path.join(self.dir, "drafts.json"))
        d.put("s1", "m10#0", "reply 10", "keep this")
        d.put("s1", "m2#0", "reply 2", "past the list")
        d.put("s1", "m1#0", "reply 1", "past the list, never sent")
        d.mark_sent("s1", [{"key": "m2#0", "text": "past the list"}])
        d.expire("s1", time.time() + 60, ar.shown_ids(t.replies(), []) | listed)  # a newer prompt typed
        self.assertEqual(set(d.get("s1")), {"m10#0", "m1#0"})  # the sent one goes; the unsent one never (2026-12-27)
        p.hist_n["s1"] = 20  # Show Older: the older exchanges are listed too
        self.assertIn("m2", view(p, {"s": s, "t": t})["listed"])

    def test_while_the_session_works_the_list_waits_for_the_transcript(self):
        self.add(user("one", 1), part("m1", text("r1"), "end_turn", 2))
        t = ar.Transcript(self.path, typed)
        t.read()
        p = history_panel()
        x = {"s": {"id": "s1", "path": self.path}, "t": t, "read": True}
        p.tabs = [x]
        view(p, x)
        x["s"]["status"] = "busy"
        self.add(user("two", 3))  # a prompt typed: the session works, Transcript is not read (read False)
        x["read"] = False
        self.assertEqual([r["text"] for r in view(p, x)["rows"]], ["one"])
        t.read()
        x["read"] = True
        # read: "two" has no reply's text yet, so Latest still shows "one" (asked 2026-12-13); its first text makes it Latest
        self.assertEqual([r["text"] for r in view(p, x)["rows"]], ["one"])
        self.add(part("m2", text("first words"), "tool_use", 4))
        t.read()
        self.assertEqual([r["text"] for r in view(p, x)["rows"]], ["two", "one"])

    def test_latests_prompt_is_the_one_its_replies_answer(self):
        self.add(user("one", 1), part("m1", text("r1"), "end_turn", 2))
        t = ar.Transcript(self.path, typed)
        t.read()
        p = history_panel()
        x = {"s": {"id": "s1", "path": self.path, "status": "busy"}, "t": t, "read": True}
        self.assertEqual(view(p, x)["prompt"], {"when": ar.when_of(ar.stamp(ts(1))), "text": "one"})
        self.add(user("two", 3))  # not read yet: the finished exchange is still shown, with its own prompt
        v = view(p, x)
        self.assertEqual(([r["id"] for r in v["reps"]], v["prompt"]["text"]), (["m1"], "one"))
        t.read()  # read: "two" has no reply's text yet, so Latest keeps "one" with its own prompt (asked 2026-12-13)
        v = view(p, x)
        self.assertEqual(([r["id"] for r in v["reps"]], v["prompt"]["text"], v["pending"]), (["m1"], "one", ar.stamp(ts(3))))



class LiveRead(Base):
    """While a session works its text so far is read every LIVE_POLL seconds and shown (asked 2026-12-07)."""

    def test_the_text_of_a_message_that_ends_in_tool_use_shows_only_while_the_turn_runs(self):
        self.add(user("go", 1), part("m1", text("I will check the log."), "tool_use", 2), part("m1", TOOL, "tool_use", 2),
                 tool_result(3), part("m2", text("Asking you: A or B?"), "tool_use", 4), part("m2", TOOL, "tool_use", 4))
        t = ar.Transcript(self.path, typed)
        t.read()
        self.assertEqual([r["text"] for r in t.replies(True)], ["I will check the log.", "Asking you: A or B?"])
        self.assertEqual(t.replies(), [])  # not live: only what ended a turn, as before

    def test_not_a_subagent_an_error_or_thinking_even_live(self):
        self.add(user("go", 1), part("m1", text("sub"), "tool_use", 2, isSidechain=True),
                 part("m2", text("API Error"), "end_turn", 3, isApiErrorMessage=True),
                 part("m3", THINK, "tool_use", 4), part("m4", text("real"), "tool_use", 5))
        t = ar.Transcript(self.path, typed)
        t.read()
        self.assertEqual([r["text"] for r in t.replies(True)], ["real"])

    def test_the_ids_stay_when_the_turn_ends(self):
        self.add(user("go", 1), part("m1", text("First, a look."), "tool_use", 2), part("m1", TOOL, "tool_use", 2),
                 part("m2", text("Writing it up."), "tool_use", 3))
        t = ar.Transcript(self.path, typed)
        t.read()
        live = {r["id"]: r for r in t.replies(True)}
        self.add(part("m2", text(" More."), "end_turn", 4), part("m3", text("All done."), "end_turn", 5))
        t.read()
        final = {r["id"]: r for r in t.replies()}
        self.assertEqual(list(live), ["m1", "m2"])
        self.assertEqual(list(final), ["m2", "m3"])
        self.assertEqual(final["m2"]["text"], "Writing it up.\n\n More.")  # one message, one id, no second copy of its text
        self.assertEqual([r["id"] for r in t.replies(True)], ["m1", "m2", "m3"])

    def test_a_read_while_busy_loses_no_line_and_waits_for_a_whole_one(self):
        self.add(user("go", 1), part("m1", text("one"), "tool_use", 2))
        t = ar.Transcript(self.path, typed)
        t.read()
        line = json.dumps(part("m2", text("two"), "tool_use", 3)).encode("utf-8")
        self.add(raw=line[:30])  # a line still being written
        self.assertFalse(t.read())
        self.assertEqual([r["text"] for r in t.replies(True)], ["one"])
        self.add(raw=line[30:] + b"\n")
        self.assertTrue(t.read())
        self.assertEqual([r["text"] for r in t.replies(True)], ["one", "two"])
        self.add(part("m3", text("three"), "tool_use", 4))
        t.read()
        self.assertEqual([r["text"] for r in t.replies(True)], ["one", "two", "three"])

    def test_a_busy_session_is_read_every_few_seconds_a_resting_one_every_pass(self):
        self.add(user("go", 1), part("m1", text("one"), "tool_use", 2))
        t = ar.Transcript(self.path, typed)
        self.assertTrue(t.due(True))  # first sight
        t.read()
        self.assertFalse(t.due(True))
        self.assertTrue(t.due(False))
        t.at -= ar.LIVE_POLL + 1
        self.assertTrue(t.due(True))

    def test_another_session_not_working_shows_what_it_showed(self):
        self.add(user("go", 1), part("m1", text("narration"), "tool_use", 2), part("m2", text("Done."), "end_turn", 3))
        t = ar.Transcript(self.path, typed)
        self.assertEqual(self.replies(t), ["Done."])

    def test_live_text_never_makes_an_exchange_of_its_own(self):
        self.add(user("one", 1), part("m1", text("r1"), "end_turn", 2), user("two", 3),
                 part("m2", text("working on it"), "tool_use", 4))
        t = ar.Transcript(self.path, typed)
        t.read()
        p = history_panel()
        x = {"s": {"id": "s1", "path": self.path, "status": "busy"}, "t": t, "read": True}
        p.tabs = [x]
        rows = view(p, x)["rows"]
        # the live text is the typed prompt's exchange (Latest's row), which counts its answers (2026-12-27)
        self.assertEqual([(r["text"], r["replies"]) for r in rows], [("two", ["m2"]), ("one", ["m1"])])
        self.add(part("m3", text("finished"), "end_turn", 5))
        t.read()
        x["s"]["status"] = "idle"  # the turn has ended: the text between tool calls goes
        rows = view(p, x)["rows"]
        self.assertEqual([(r["text"], r["replies"]) for r in rows], [("two", ["m3"]), ("one", ["m1"])])


class KeptLive(Base):
    """A text Claude wrote between tool calls answered while the turn ran (asked 2026-12-27): it stays shown, in its
    place, after the turn while an answer not sent stands under it or its box is open; sent or emptied, it goes as
    before. Each test fails on the code before 2026-12-27 (the text went when the turn ended)."""

    def turn(self):
        self.add(user("go", 1), part("m1", text("I will check the log."), "tool_use", 2), part("m1", TOOL, "tool_use", 2),
                 tool_result(3), part("m2", text("Now the config."), "tool_use", 4), part("m2", TOOL, "tool_use", 4),
                 tool_result(5), part("m3", text("All done."), "end_turn", 6))

    def test_the_rule_keeps_a_kept_text_in_its_place(self):
        self.turn()
        t = ar.Transcript(self.path, typed)
        t.read()
        self.assertEqual([r["id"] for r in t.replies()], ["m3"])
        self.assertEqual([r["id"] for r in t.replies(False, {"m1"})], ["m1", "m3"])  # where it stood, not at the end
        self.assertEqual([r["id"] for r in t.replies(True, {"m1"})], ["m1", "m2", "m3"])
        h = ar.History(self.path, typed)
        h.older(5)
        self.assertEqual([r["id"] for r in h.replies(0, {"m2"})], ["m2", "m3"])
        self.assertFalse(ar.counts({"texts": [], "stop": "tool_use"}, False, True))  # a tool call alone: no text, nothing

    def panel(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = history_panel()
        p.drafts = ar.Drafts(os.path.join(self.dir, "reply-drafts.json"))
        x = {"s": {"id": "s1", "path": self.path, "status": "idle"}, "t": ar.Transcript(self.path, typed), "read": True}
        p.tabs = [x]
        return p, x

    def ids(self, p, x):
        x["t"].read()
        v = p.latest_of(x["s"], x["t"])
        return [r["id"] for r in v["reps"]], [r["replies"] for r in v["rows"]]

    def test_an_unsent_answer_keeps_its_text_after_the_turn_until_sent(self):
        self.add(user("go", 1), part("m1", text("I will check the log."), "tool_use", 2), part("m1", TOOL, "tool_use", 2))
        p, x = self.panel()
        x["s"]["status"] = "busy"
        self.assertEqual(self.ids(p, x)[0], ["m1"])  # live
        p.drafts.put("s1", "m1#0", "I will check the log.", "check the other log too", now=3)
        self.add(tool_result(3), part("m3", text("All done."), "end_turn", 6))
        x["s"]["status"] = "idle"
        self.assertEqual(self.ids(p, x), (["m1", "m3"], [["m1", "m3"]]))  # kept, in place, and in Latest's row
        p.drafts.mark_sent("s1", [{"key": "m1#0", "text": "check the other log too"}])
        self.assertEqual(self.ids(p, x)[0], ["m3"])  # sent: it goes as before

    def test_an_open_box_keeps_its_text_and_an_emptied_answer_lets_it_go(self):
        self.turn()
        p, x = self.panel()
        p.reply_boxes["s1"] = {"m2"}
        self.assertEqual(self.ids(p, x)[0], ["m2", "m3"])
        p.reply_boxes["s1"] = set()
        self.assertEqual(self.ids(p, x)[0], ["m3"])
        p.drafts.put("s1", "m1#0", "p", "an answer", now=7)
        self.assertEqual(self.ids(p, x)[0], ["m1", "m3"])
        p.drafts.put("s1", "m1#0", "p", "", now=8)  # emptied by the user
        self.assertEqual(self.ids(p, x)[0], ["m3"])

    def test_a_kept_text_stays_in_its_exchange_after_a_new_prompt(self):
        self.turn()
        p, x = self.panel()
        p.drafts.put("s1", "m1#0", "p", "not sent yet", now=7)
        self.add(user("next", 10), part("n1", text("Next reply."), "end_turn", 11))
        reps, rows = self.ids(p, x)
        self.assertEqual((reps, rows), (["n1"], [["n1"], ["m1", "m3"]]))  # its History row still shows it
        self.assertIn("m1", p.latest_of(x["s"], x["t"])["listed"])  # listed: never under Saved Answers


class PasteBlock(unittest.TestCase):
    """Send to Session pastes while Claude works (asked 2026-12-27) but never into a question: the screens are the ones
    tools/send-working-trial.py read from Claude Code 2.1.358 in a hidden pseudo-console."""
    RULE = "─" * 60
    WORKING = ["● Writing the list…", "✻ Cooking… (4s)", RULE, "❯ [Pasted text #1 +6 lines]", RULE, "  Haiku 5.5"]
    EMPTY = ["✻ Cooking… (9s)", RULE, "❯", RULE, "  ⏵⏵ accept edits on"]
    QUESTION = ["❯ Use the AskUserQuestion tool …", RULE, "  Ask · Color", "  Red or blue?", "  ❯ 1. Red", "    2. Blue",
                "    3. Type something else", "  ↑/↓ to navigate · enter to select · esc to cancel"]

    def setUp(self):
        self.f = pyw("paste_block", "screen_prompt_text", "prompt_rows", "PROMPT_RULE", "PROMPT_ROW")["paste_block"]

    def test_a_prompt_box_on_screen_takes_the_paste_while_working(self):
        self.assertIsNone(self.f("s", False, self.WORKING, True))
        self.assertIsNone(self.f("s", False, self.EMPTY, True))

    def test_a_question_or_a_waiting_session_is_never_pasted_into(self):
        self.assertIn("question or a menu", self.f("s", False, self.QUESTION, True))
        self.assertIn("question or a menu", self.f("s", False, self.QUESTION, False))  # at rest too
        self.assertIn("is asking you something", self.f("s", "input needed", self.WORKING, True))

    def test_an_unreadable_screen_refuses_only_while_working(self):
        self.assertIn("could not be checked", self.f("s", False, None, True))
        self.assertIsNone(self.f("s", False, None, False))  # at rest: as before


class PasteGuard(unittest.TestCase):
    """paste_reply() itself (taken out of agent-panel.pyw by ast, the windows and the paste key stood in): a question on
    screen before the terminal is brought forward, or one that opens while it comes in front, stops the paste before
    anything is typed; one that opens as the paste goes in is said. Each fails on the code before 2026-12-27."""

    def run_paste(self, screens, waiting=False, status="busy"):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        fn = next(n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name == "paste_reply")
        calls, shots = [], list(screens)
        ns = pyw("paste_block", "screen_prompt_text", "prompt_rows", "PROMPT_RULE", "PROMPT_ROW")

        class U:
            def GetForegroundWindow(self):
                return 7

            def SendMessageTimeoutW(self, h, msg, wp, lp, flags, ms, res):
                calls.append(("message", msg))
                ctypes.cast(res, ctypes.POINTER(ctypes.c_size_t)).contents.value = 1
                return 1

        ns.update(err=lambda t: {"err": True, "t": t}, ok=lambda t: {"err": False, "t": t}, paste_window=lambda: 5,
                  background_session=lambda pid: False, BACKGROUND="", user32=U(), front_state=lambda *a: None,
                  top_window=lambda: 7, window_title=lambda h: "", send_log=lambda *a: None, bring_front=lambda h: None,
                  focus_session=lambda s, names: calls.append(("front",)), time=time, ctypes=ctypes, json=json,
                  COPYDATASTRUCT=type("C", (ctypes.Structure,), {"_fields_": [("d", ctypes.c_size_t), ("n", ctypes.c_ulong),
                                                                               ("p", ctypes.c_void_p)]}),
                  TYPE_TEXT=1, SEND_FRONT=0.2, SEND_SETTLE=0, SEND_WAIT=0.3, SEND_LOOK=0,
                  console_rows=lambda pid: shots.pop(0) if len(shots) > 1 else shots[0],
                  session_waiting=lambda pid: waiting)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        s = {"id": "s1", "status": status, "pid": 9, "name": "gameclub"}
        p = type("P", (), {"paste_reply": ns["paste_reply"]})()
        p.sessions, p.reply_mod, p.reply_key, p.paste_seen = [s], ar, None, {}
        p.reply_text = lambda sid, answers: "the text"
        p.window_for, p.shared, p.other_names = (lambda s: 7), (lambda s, h: False), (lambda s: [])
        p.box_sent = lambda sid, rows, text, pics, t: calls.append(("box", rows))  # its pictures' numbers: watch_boxes()
        return p.paste_reply("s1", [{"key": "m1#0", "text": "yes"}]), calls

    def test_a_question_on_screen_stops_it_before_the_terminal_comes_forward(self):
        r, calls = self.run_paste([PasteBlock.QUESTION])
        self.assertTrue(r["err"])
        self.assertEqual(calls, [])  # nothing brought forward, nothing typed

    def test_a_question_that_opens_while_the_terminal_comes_forward_stops_it(self):
        r, calls = self.run_paste([PasteBlock.EMPTY, PasteBlock.QUESTION])
        self.assertIn("question or a menu", r["t"])
        self.assertEqual(calls, [("front",)])  # brought forward, never typed into

    def test_a_waiting_session_is_never_pasted_into(self):
        r, calls = self.run_paste([PasteBlock.EMPTY], waiting="input needed")
        self.assertIn("is asking you something", r["t"])
        self.assertEqual(calls, [])

    def test_a_prompt_box_takes_it_while_working_and_a_late_question_is_said(self):
        r, calls = self.run_paste([PasteBlock.EMPTY, PasteBlock.EMPTY, PasteBlock.WORKING])
        self.assertFalse(r["err"], r)
        self.assertIn(("message", 0x004A), calls)
        r, calls = self.run_paste([PasteBlock.EMPTY, PasteBlock.EMPTY, PasteBlock.QUESTION])
        self.assertTrue(r["err"])
        self.assertIn("A question opened in gameclub as the paste went in", r["t"])


class Drafts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.file = os.path.join(self.dir, "sub", "reply-drafts.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_kept_across_restarts_until_cleared(self):
        d = ar.Drafts(self.file)
        self.assertTrue(d.put("A", "m1#0", "Ship it today?", "  yes, behind the flag  ", now=100))
        self.assertFalse(d.put("A", "m1#0", "Ship it today?", "yes, behind the flag", now=101))  # unchanged
        d.put("B", "m7#2", "Other?", "no", now=100)
        again = ar.Drafts(self.file)
        self.assertEqual(again.get("A"), {"m1#0": {"text": "yes, behind the flag", "passage": "Ship it today?", "at": 100}})
        self.assertTrue(again.clear("A"))
        self.assertEqual(ar.Drafts(self.file).get("A"), {})
        self.assertEqual(list(ar.Drafts(self.file).get("B")), ["m7#2"])  # another session's draft stays

    def test_emptied_answer_goes(self):
        d = ar.Drafts(self.file)
        d.put("A", "k", "p", "x", now=1)
        self.assertTrue(d.put("A", "k", "p", "   ", now=2))
        self.assertEqual(ar.Drafts(self.file).data, {})
        self.assertFalse(d.put("A", "k", "p", ""))

    def test_a_newer_prompt_expires_older_sent_answers_only(self):
        d = ar.Drafts(self.file)
        d.put("A", "old#0", "p", "x", now=100)
        d.put("A", "unsent#0", "p", "never sent", now=100)
        d.put("A", "new#0", "p", "y", now=300)
        d.mark_sent("A", [{"key": "old#0", "text": "x"}])
        self.assertTrue(d.expire("A", 200))
        self.assertEqual(sorted(d.get("A")), ["new#0", "unsent#0"])  # the unsent one stays, old as it is
        self.assertFalse(d.expire("A", 200))

    def test_an_answer_lives_as_long_as_its_text_can_be_shown(self):
        # the pure rule: a reply shown (pinned or under Latest) keeps its answers whatever their age
        S = {"at": 100, "sent": True}
        A = {"pin#0": S, "pin#2-4": S, "cur#1": S, "old#0": S, "new#0": {"at": 300, "sent": True}, "mine#0": {"at": 100}}
        self.assertEqual(ar.stale(A, 200, {"pin", "cur"}), ["old#0"])  # mine#0 is not sent: never stale
        self.assertEqual(ar.stale(A, None, {"pin", "cur"}), [])  # no prompt known: nothing goes
        self.assertEqual(sorted(ar.stale(A, None, {"cur"}, gone="pin")), ["pin#0", "pin#2-4"])  # unpinned
        self.assertEqual(ar.stale(A, None, {"cur"}, gone="mine"), [])  # unpinned, but not sent: stays
        self.assertEqual(ar.stale(A, None, {"pin", "cur"}, gone="cur"), [])  # unpinned but still under Latest
        self.assertEqual(ar.reply_of("a#b#12-30"), "a#b")
        self.assertEqual(ar.shown_ids([{"id": "cur"}], [{"id": "pin"}]), {"cur", "pin"})

    def test_a_new_prompt_keeps_a_pinned_replys_answers(self):
        d = ar.Drafts(self.file)
        d.put("A", "pin#0", "p", "keep me", now=100)
        d.put("A", "pin#1-3", "p", "the area's", now=100)
        d.put("A", "latest#0", "p", "goes", now=100)
        d.mark_sent("A", [{"key": "latest#0", "text": "goes"}])
        d.put("B", "latest#0", "p", "another session's", now=100)
        # prompt at 200: Latest is now "new"; "pin" is pinned and no longer in the transcript's Latest
        self.assertTrue(d.expire("A", 200, ar.shown_ids([{"id": "new"}], [{"id": "pin"}])))
        self.assertEqual(sorted(d.get("A")), ["pin#0", "pin#1-3"])
        self.assertFalse(d.expire("A", 900, {"pin"}))  # more prompts: still there
        self.assertEqual(list(d.get("B")), ["latest#0"])

    def test_restart_keeps_a_pinned_replys_answers(self):
        pins_file = os.path.join(self.dir, "sub", "reply-pins.json")
        ar.Pins(pins_file).add("A", "pin", 50, "Ship it today?", now=60)
        ar.Drafts(self.file).put("A", "pin#0", "Ship it today?", "yes", now=100)
        # a restart: both files read back, the first pass with a newer prompt and no reply under Latest yet
        d, pins = ar.Drafts(self.file), ar.Pins(pins_file)
        self.assertFalse(d.expire("A", 500, ar.shown_ids([], pins.get("A"))))
        self.assertEqual(ar.Drafts(self.file).get("A")["pin#0"]["text"], "yes")

    def test_unpin_drops_its_answers_unless_the_reply_is_under_latest(self):
        d = ar.Drafts(self.file)
        d.put("A", "pin#0", "p", "typed after the prompt", now=300)
        d.put("A", "cur#0", "p", "on Latest", now=300)
        d.put("A", "other#0", "p", "another pin", now=100)
        self.assertFalse(d.expire("A", None, {"cur", "other"}, gone="pin"))  # not sent: stays though unpinned
        d.mark_sent("A", [{"key": "pin#0", "text": "typed after the prompt"}])
        self.assertTrue(d.expire("A", None, {"cur", "other"}, gone="pin"))  # unpinned, sent, not under Latest: goes
        self.assertEqual(sorted(d.get("A")), ["cur#0", "other#0"])
        self.assertFalse(d.expire("A", None, {"cur", "other"}, gone="cur"))  # a pin of a reply still under Latest
        self.assertEqual(sorted(ar.Drafts(self.file).get("A")), ["cur#0", "other#0"])

    def test_page_calls_on_threads_of_their_own_lose_nothing(self):
        # pywebview runs each api.draft() on a thread of its own, beside the panel's loop
        import threading
        d = ar.Drafts(self.file)

        def typing(t):
            for k in range(40):
                d.put("A", "m#%d-%d" % (t, k), "p", "answer %d" % k)
                d.expire("A", 1)  # the loop's pass meanwhile (an old prompt: nothing goes)
        threads = [threading.Thread(target=typing, args=(t,)) for t in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(d.get("A")), 240)
        self.assertEqual(len(ar.Drafts(self.file).get("A")), 240)  # the file as well
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.file)) if f.endswith(".tmp")], [])

    def test_a_broken_file_with_no_backup_starts_empty_and_is_set_aside(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write("{not json")
        d = ar.Drafts(self.file)
        self.assertEqual(d.data, {})
        d.put("A", "k#0", "p", "new")
        bad = [f for f in os.listdir(os.path.dirname(self.file)) if ".bad-" in f]
        self.assertEqual(len(bad), 1)  # the broken file is kept aside, never written over
        with open(os.path.join(os.path.dirname(self.file), bad[0])) as f:
            self.assertEqual(f.read(), "{not json")


class DraftsKept(unittest.TestCase):
    """Asked 2026-12-27: "Unsent answers in the Reply window must NEVER be lost: not on a restart, not in any
    situation." Each test fails on the code before that day. A throwaway folder; never the real state."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-drafts-kept-")
        self.file = os.path.join(self.dir, "agent-panel", "reply-drafts.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def names(self):
        return sorted(os.listdir(os.path.dirname(self.file)))

    def test_restart_keeps_an_old_unsent_answer_whose_reply_left_the_list(self):
        d = ar.Drafts(self.file)
        d.put("A", "old#3", "Which name?", "Call it Inbox", now=100)
        d.put("A", "old#4", "Is it done?", "Uygundur", now=100)
        d.mark_sent("A", [{"key": "old#4", "text": "Uygundur"}])
        # a restart: Show Older forgotten, so "old" is in no row; a prompt typed since
        again = ar.Drafts(self.file)
        again.expire("A", 500, {"latest", "row2"})
        self.assertEqual(list(ar.Drafts(self.file).get("A")), ["old#3"])  # the sent one may go, the unsent never
        self.assertEqual(ar.Drafts(self.file).get("A")["old#3"]["text"], "Call it Inbox")

    def test_a_truncated_file_is_read_back_from_the_backup(self):
        d = ar.Drafts(self.file)
        d.put("A", "m#0", "p", "first", now=100)
        d.put("A", "m#1", "p", "second", now=101)  # the first save of the process kept no backup (no file yet)
        d2 = ar.Drafts(self.file)
        d2.put("A", "m#2", "p", "third", now=102)  # a new process: its first save keeps the file as .bak1
        self.assertIn("reply-drafts.json.bak1", self.names())
        with open(self.file, "r+", encoding="utf-8") as f:  # a power cut: the file cut in half
            data = f.read()
            f.seek(0)
            f.truncate()
            f.write(data[:len(data) // 2])
        got = ar.Drafts(self.file).get("A")
        self.assertEqual(sorted(got), ["m#0", "m#1"])  # what the backup held; the cut file set aside
        self.assertTrue(any(".bad-" in n for n in self.names()))

    def test_a_failed_save_keeps_the_old_file_and_writes_later(self):
        d = ar.Drafts(self.file)
        d.put("A", "m#0", "p", "kept", now=100)
        with open(self.file, encoding="utf-8") as f:
            before = f.read()
        real = ar.json.dump

        def boom(*a, **k):
            raise OSError("disk full")
        ar.json.dump = boom
        try:
            with self.assertRaises(OSError):
                d.put("A", "m#1", "p", "typed while the disk was full", now=101)
        finally:
            ar.json.dump = real
        with open(self.file, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)  # the old file untouched
        self.assertEqual([n for n in self.names() if n.endswith(".tmp")], [])  # no temp left behind
        self.assertTrue(d.dirty)
        d.flush()  # the next pass
        self.assertEqual(sorted(ar.Drafts(self.file).get("A")), ["m#0", "m#1"])

    def test_a_save_that_shrinks_the_store_keeps_the_old_copy(self):
        d = ar.Drafts(self.file)
        for i in range(5):
            d.put("A", "m#%d" % i, "p", "answer %d" % i, now=100 + i)
        d2 = ar.Drafts(self.file)
        d2.put("A", "m#9", "p", "one more", now=200)  # first save of the process: a backup
        d2.backed = time.time()  # as if the last backup were a moment ago
        d2.clear("A")  # every answer gone at once (a bug, or the user): the copy it replaces is kept
        with open(self.file + ".bak1", encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["A"]), 6)
        self.assertLessEqual(len([n for n in self.names() if ".bak" in n]), ar.BACKUPS)

    def test_backups_rotate_and_stay_few(self):
        d = ar.Drafts(self.file)
        d.put("A", "m#0", "p", "x", now=1)
        for i in range(8):
            d.backed = 0.0  # each save a backup
            d.put("A", "m#%d" % (i + 1), "p", "x%d" % i, now=2 + i)
        self.assertEqual([n for n in self.names() if ".bak" in n],
                         ["reply-drafts.json.bak1", "reply-drafts.json.bak2", "reply-drafts.json.bak3"])

    def test_a_second_writer_does_not_lose_a_key(self):
        one, two = ar.Drafts(self.file), ar.Drafts(self.file)  # two panels (an update's hand-over), each its own copy
        one.put("A", "m#0", "p", "typed in the old panel", now=100)
        two.put("A", "m#1", "p", "typed in the new panel", now=101)
        one.put("B", "n#0", "p", "and again in the old", now=102)
        got = ar.Drafts(self.file)
        self.assertEqual(sorted(got.get("A")), ["m#0", "m#1"])
        self.assertEqual(list(got.get("B")), ["n#0"])
        two.put("A", "m#1", "p", "")  # the user empties a box: it stays gone, the other writer does not bring it back
        one.put("A", "m#0", "p", "typed in the old panel, edited", now=103)
        self.assertEqual(sorted(ar.Drafts(self.file).get("A")), ["m#0", "m#1"])  # one still held m#1: kept, not lost
        self.assertNotIn("m#1", two.get("A"))

    def test_concurrent_processes_lose_nothing(self):
        import subprocess, sys
        code = ("import importlib.util,sys;s=importlib.util.spec_from_file_location('a',sys.argv[1]);m=importlib.util."
                "module_from_spec(s);s.loader.exec_module(m);d=m.Drafts(sys.argv[2])\n"
                "for i in range(30): d.put('S', sys.argv[3]+'#%d'%i, 'p', 'x%d'%i)")
        procs = [subprocess.Popen([sys.executable, "-I", "-c", code, os.path.join(ROOT, "agent-reply.py"), self.file, w],
                                  creationflags=0x08000000) for w in ("p1", "p2", "p3")]
        for p in procs:
            self.assertEqual(p.wait(60), 0)
        self.assertEqual(len(ar.Drafts(self.file).get("S")), 90)

    def test_an_emptied_box_is_the_only_way_an_unsent_answer_goes(self):
        d = ar.Drafts(self.file)
        d.put("A", "m#0", "p", "mine", now=100)
        for prompt_at, shown, gone in ((10 ** 10, set(), None), (None, set(), "m"), (10 ** 10, {"x"}, "m")):
            self.assertFalse(d.expire("A", prompt_at, shown, gone))
        self.assertIn("m#0", ar.Drafts(self.file).get("A"))
        self.assertTrue(d.clear("A", ["m#0"]))  # Saved Answers' trash, after Yes, Delete
        self.assertEqual(ar.Drafts(self.file).get("A"), {})


PLAN = ("Here is the plan for the release.\n\n1. **Pricing:** monthly or yearly?\n2. Ship it on Thursday?\n"
        "   It depends on QA.\n3. Tell the team.\n\n| Item | Owner |\n|---|---|\n| Docs | Ada |\n| Tests | Deniz |\n\n"
        "Reply with :1 yes or :2 no if you like.")
PLAN_ENDS = [0, 2, 4, 5, 10, 12]  # the last line of each block of PLAN, as the page's blocks() counts them (Markdown)
PLAN_SENT = (
    'I read your reply of 17:42 and wrote my answers inside it, each under the part it is about (your reply is quoted '
    'with "> ", my answers start with "My answer"). Act on my answers; do not repeat your reply. What I did '
    'not comment on stands as you wrote it; but any question or choice you put to me that I did not answer is still '
    'open, so ask it again instead of deciding it yourself.\n'
    "\n"
    "> Here is the plan for the release.\n"
    "\n"
    'My answer to "Here is the plan for the release.": Both, monthly first.\n'
    "\n"
    "> 1. **Pricing:** monthly or yearly?\n"
    "> 2. Ship it on Thursday?\n"
    ">    It depends on QA.\n"
    "\n"
    'My answer to "2. Ship it on Thursday?": Yes,\n'
    "if QA passes `:3` cases\n"
    "\n"
    "> 3. Tell the team.\n"
    ">\n"
    "> | Item | Owner |\n"
    "> |---|---|\n"
    "> | Docs | Ada |\n"
    "> | Tests | Deniz |\n"
    "\n"
    'My answer to "| Item | Owner |": Add a row for Release notes.\n'
    "\n"
    "> Reply with :1 yes or :2 no if you like.")
PLAN_ANSWERS = [(0, "Here is the plan for the release.", "Both, monthly first."),
                (4, "2. Ship it on Thursday?\n   It depends on QA.", "  Yes,\nif QA passes :3 cases\n\n"),
                (10, "| Item | Owner |\n|---|---|\n| Docs | Ada |\n| Tests | Deniz |", "Add a row for Release notes.")]


def panel_methods(*names):
    """Methods of agent-panel.pyw's Panel, in a class of their own (importing it would trip its one-instance mutex)."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    keep = [n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"SEEN_MAX": 400}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return type("P", (), {n: ns[n] for n in names})


class SendOnce(unittest.TestCase):
    """agent-panel.pyw reply_send() (asked 2026-12-06): one paste at a time, a second send while one runs refused with
    why; the session's card says "Pasting…" (kept until the outcome) and then how it ended."""

    def panel(self, paste):
        import threading
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        keep = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("reply_send", "card_say")]
        helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("ok", "err")]
        ns = {"json": json, "paste_sign": lambda before, after, text: None}
        exec(compile(ast.Module(body=helpers + keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        said = []
        p = type("P", (), {"reply_send": ns["reply_send"], "card_say": ns["card_say"]})()
        p.sessions, p.send_lock, p.send_to = [{"id": "s1", "name": "gameclub"}], threading.Lock(), None
        p.window = type("W", (), {"evaluate_js": lambda self, js: said.append(js)})()
        p.paste_reply = lambda sid, answers, raw=None, what=None, pics=None: paste(p)
        p.marked = []
        p.prompt_id = lambda s: "u0"
        p.keep_answers = lambda sid, answers, sent=False: None
        p.paste_mark = lambda sid, name, base, sign=None, box=None: p.marked.append((sid, name, base))
        p.paste_seen = {}
        return p, said

    def test_the_card_says_pasting_then_the_mascot_takes_over(self):
        p, said = self.panel(lambda p: {"t": "Pasted into gameclub: 1 answer inside the reply. Press Enter there to send it.", "err": False})
        r = p.reply_send("s1", [])
        self.assertFalse(r["err"])
        self.assertEqual([json.loads(js[len("app.say("):js.rindex(", ")]) for js in said],
                         [{"t": "Pasting…", "err": False, "stay": True, "card": True},
                          {"gone": True, "stay": False, "card": True}])  # "Still not sent. Press Enter to send it." is the mascot's bubble
        self.assertTrue(said[0].endswith(', "s1")'))
        self.assertEqual(p.marked, [("s1", "gameclub", "u0")])  # marked with the prompt before the paste

    def test_a_failure_shows_on_the_card(self):
        p, said = self.panel(lambda p: {"t": "Could not paste it: the terminal left the front. Use Copy.", "err": True})
        self.assertTrue(p.reply_send("s1", [])["err"])
        self.assertIn('"Could not paste it: the terminal left the front. Use Copy.", "err": true, "stay": false', said[-1])
        self.assertEqual(p.marked, [])  # a failed paste has no bubble

    def test_a_second_send_while_one_runs_is_refused(self):
        inner = []
        p, said = self.panel(lambda p: inner.append(p.reply_send("s1", [])) or {"t": "Pasted", "err": False})
        p.reply_send("s1", [])
        self.assertEqual(inner, [{"t": "A paste into gameclub is still running. Press again once it is done.", "err": True}])
        self.assertEqual(len(said), 2)  # the refused one says nothing on the card
        self.assertFalse(p.send_lock.locked())  # and the lock is free again after


class Sent(unittest.TestCase):
    """What Send to Session pastes and Copy copies: each reply answered, whole, quoted, with the answers inside."""

    def test_one_reply_three_answers_in_a_paragraph_a_list_item_and_a_table(self):
        self.assertEqual(ar.format_answered_replies([(PLAN, "17:42", PLAN_ANSWERS)]), PLAN_SENT)

    def test_the_hook_takes_no_marker_from_the_pasted_reply(self):
        # a live list holding :1 :2 :3 (terminal selections): the ":1" and ":2" of Claude's quoted text and the ":3"
        # inside the answer are no markers, so the prompt goes untouched; a ":2" typed after the paste still is one
        qr = load_quote_reply()
        self.assertEqual(qr.parse(PLAN_SENT, {1, 2, 3}), ([], [], False))
        answers, unknown, _ = qr.parse(PLAN_SENT + "\n\n:2 and this selection is fine", {1, 2, 3})
        self.assertEqual((answers, unknown), ([(2, "and this selection is fine")], []))

    def test_several_answered_replies_go_together_and_one_without_an_answer_is_left_out(self):
        # asked 2026-12-05: a reply with no answer, quoted whole, was wasted context; the heading names those sent
        text = ar.format_answered_replies([("First reply.\n\nSecond paragraph.", "09:05", [(2, "Second paragraph.", "ok")]),
                               ("Not answered.", "09:10", [(0, "Not answered.", "   ")]),
                               ("Last one.", "09:20", [(0, "Last one.", "fine")])])
        self.assertEqual(text, 'I read your 2 replies of 09:05 and 09:20 and wrote my answers inside them, each under the '
                               'part it is about (each reply is quoted with "> " under its own heading, my answers start '
                               'with "My answer"). Act on my answers; do not repeat your replies. What I did '
                               'not comment on stands as you wrote them; but any question or choice you put to me '
                               'that I did not answer is still open, so ask it again instead of deciding it yourself.\n\n'
                               'Your reply of 09:05, quoted with "> ":\n\n> First reply.\n>\n> Second paragraph.\n\n'
                               'My answer to "Second paragraph.": ok\n\n'
                               'Your reply of 09:20, quoted with "> ":\n\n> Last one.\n\nMy answer to "Last one.": fine')
        self.assertTrue(ar.format_answered_replies([(x, w, [(0, x, "y")]) for x, w in
                                                    (("A.", "09:05"), ("B.", "09:10"), ("C.", "09:20"))]).startswith(
            "I read your 3 replies of 09:05, 09:10 and 09:20 and wrote"))
        self.assertEqual(ar.format_answered_replies([("x", "1", [(0, "x", " ")])]), "")
        # no answer in any (Copy): each as it is, as before; one answered alone: the one-reply sentence
        self.assertEqual(ar.format_answered_replies([("A.", "09:05", []), ("B.", "09:10", [])]),
                         'Your reply of 09:05, quoted with "> ":\n\n> A.\n\nYour reply of 09:10, quoted with "> ":\n\n> B.')
        self.assertEqual(ar.format_answered_replies([("A.", "09:05", [(0, "A.", "y")]), ("B.", "09:10", [])]),
                         ar.answer_block("A.", "09:05", [(0, "A.", "y")]))
        self.assertTrue(ar.format_answered_replies([("A.", "", [(0, "A.", "y")]), ("B.", "09:10", [(0, "B.", "z")])]).startswith(
            "I read your 2 replies and wrote my answers inside them"))

    def test_a_reply_with_no_answer_is_left_out_by_the_panel(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "Plan A.\n\nShall I build it?", None)
        p.seen("s1", "m2", "Done in the background.", None)
        text = p.reply_text("s1", [{"key": "m1#1", "passage": "Shall I build it?", "text": "Yes, build it.", "line": 2},
                                   {"key": "m2#", "passage": "", "text": "", "line": -1}])
        self.assertTrue(text.startswith(ar.HEAD % "your reply"), text)
        self.assertNotIn("Done in the background.", text)

    def test_the_whole_answer_of_the_newest_goes_last_of_all_named_as_the_heading_names_them(self):
        text = ar.format_answered_replies([("One.", "09:05", [(0, "One.", "a1"), (-1, "", "older whole", ar.OLDER)]),
                                           ("Two.", "09:10", [(-1, "", "all of it", ar.WHOLE)])])
        self.assertTrue(text.startswith(ar.TOGETHER % "your 2 replies of 09:05 and 09:10"), text[:120])
        self.assertTrue(text.endswith('Your reply of 09:05, quoted with "> ":\n\n> One.\n\nMy answer to "One.": a1\n\n'
                                      'My answer to your whole reply of 09:05, as a whole: older whole\n\n'
                                      'Your reply of 09:10, quoted with "> ":\n\n> Two.\n\n'
                                      'My answer to your 2 replies of 09:05 and 09:10, as a whole: all of it'), text)

    def test_an_older_replys_whole_answer_stays_under_it_when_the_newest_is_left_out(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "One.", None)
        p.seen("s1", "m2", "Two.", None)
        text = p.reply_text("s1", [{"key": "m1#0", "passage": "One.", "text": "a1", "line": 0},
                                   {"key": "m2#whole", "passage": "", "text": "w2", "line": -1, "older": True}])
        self.assertTrue(text.endswith("> Two.\n\nMy answer to your whole reply, as a whole: w2"), text)
        self.assertNotIn("your 2 replies, as a whole", text)

    def test_a_block_found_by_its_text_when_the_line_does_not_match_and_one_not_found_goes_last(self):
        text = ar.answer_block("A\n\nB\n\nC", "", [(0, "B", "b!"), (9, "Gone", "g!")])
        self.assertEqual(text.split("\n")[2:], ["> A", ">", "> B", "", 'My answer to "B": b!', "", "> C", "", "> Gone", "",
                                                'My answer to "Gone": g!'])

    def test_a_quoted_line_typed_in_an_answer_stays_the_users(self):
        self.assertEqual(ar.mine("> not Claude's\nmine"), "\\> not Claude's\nmine")

    def test_time_today_and_another_day(self):
        import time as t
        now = t.mktime((2026, 11, 23, 18, 0, 0, 0, 0, -1))
        self.assertEqual(ar.when_of(t.mktime((2026, 11, 23, 17, 42, 0, 0, 0, -1)), now), "17:42")
        self.assertEqual(ar.when_of(t.mktime((2026, 11, 22, 9, 5, 0, 0, 0, -1)), now), "22 Nov 09:05")
        self.assertEqual(ar.when_of(None, now), "")

    def test_the_panel_uses_the_text_the_window_was_handed_pinned_replies_too(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", PLAN, None)
        p.seen("s1", "pin", "An old pinned reply.\n\nIts question?", None)
        p.seen("s2", "m1", "another session's text", None)
        answers = [{"key": "m1#%d" % [0, 2, 4][k], "passage": a[1], "text": a[2], "line": a[0]}
                   for k, a in enumerate(PLAN_ANSWERS)]
        answers.append({"key": "pin#1", "passage": "Its question?", "text": "Yes.", "line": 2})
        text = p.reply_text("s1", answers)
        body = PLAN_SENT.split("\n", 2)[2]
        self.assertTrue(text.startswith(ar.TOGETHER % "your 2 replies" + '\n\nYour reply, quoted with "> ":\n\n' + body))
        self.assertTrue(text.endswith("> An old pinned reply.\n>\n> Its question?\n\nMy answer to \"Its question?\": Yes."))
        self.assertNotIn("another session", text)

    def test_with_no_answer_the_reply_goes_as_it_is(self):
        # Copy and Send to Session are never off: with no answer the page hands "<message id>#" per reply shown
        self.assertEqual(ar.answer_block("\nFirst.\n\nSecond?\n", "09:05", []),
                         'Your reply of 09:05, quoted with "> ":\n\n> First.\n>\n> Second?')
        self.assertEqual(ar.answer_block("", "09:05", []), "")
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "One.", None)
        p.seen("s1", "m2", "Two.", None)
        self.assertEqual(p.reply_text("s1", [{"key": "m1#", "passage": "", "text": "", "line": -1},
                                             {"key": "m2#", "passage": "", "text": "", "line": -1}]),
                         'Your reply, quoted with "> ":\n\n> One.\n\nYour reply, quoted with "> ":\n\n> Two.')
        self.assertEqual(p.reply_text("s1", [{"key": "m1#0", "passage": "One.", "text": "  ", "line": 0}]), "")

    def test_a_send_keeps_the_drafts(self):
        # asked 2026-11-25: a paste deleted by mistake in the terminal must not take the answers with it
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        send = next(n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name == "reply_send")
        self.assertNotIn("self.drafts", ast.unparse(send))

    def test_the_store_keeps_the_newest(self):
        P = panel_methods("seen")
        p = P()
        p.reply_seen = {}
        for k in range(405):
            p.seen("s", "m%d" % k, "t", None)
        self.assertEqual(len(p.reply_seen), 400)
        self.assertNotIn(("s", "m4"), p.reply_seen)
        p.seen("s", "m5", "t", None)  # seen again: the newest, so the next to go is m6
        p.seen("s", "m405", "t", None)
        self.assertIn(("s", "m5"), p.reply_seen)
        self.assertNotIn(("s", "m6"), p.reply_seen)

    def test_a_300_line_reply(self):
        lines = []
        for k in range(100):
            lines += ["Paragraph %d says :%d here." % (k, k % 7), "and goes on.", ""]
        text = "\n".join(lines[:-1])  # 299 lines
        text += "\n" + "Last line."   # 300
        self.assertEqual(len(text.split("\n")), 300)
        out = ar.format_answered_replies([(text, "12:00", [(1, "Paragraph 0 says :0 here.\nand goes on.", "first"),
                                               (151, "Paragraph 50 says :1 here.\nand goes on.", "middle"),
                                               (299, "Last line.", "last")])])
        quoted = [l[2:] if l.startswith("> ") else "" for l in out.split("\n") if l.startswith(">")]
        self.assertEqual([l for l in quoted if l], [l for l in text.split("\n") if l])
        self.assertEqual(out.count('My answer to "'), 3)
        self.assertTrue(out.endswith('> Last line.\n\nMy answer to "Last line.": last'))
        self.assertIn('> and goes on.\n\nMy answer to "Paragraph 50 says `:1` here.": middle\n\n> Paragraph 51', out)
        self.assertEqual(load_quote_reply().parse(out, set(range(10))), ([], [], False))


class Whole(unittest.TestCase):
    """The whole reply answered (the bottom bar's "Answer the whole reply" box, key "<message id>#whole"): kept as any
    answer, sent last of all after its reply's quoted text, under the "I read your reply" heading even alone."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def panel(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        return p

    def test_kept_across_restarts_and_while_its_reply_is_shown(self):
        path = os.path.join(self.dir, "drafts.json")
        ar.Drafts(path).put("s1", "m1#whole", "", "Ship it all.", now=100)
        d = ar.Drafts(path)  # a restart
        self.assertEqual(d.get("s1")["m1#whole"]["text"], "Ship it all.")
        self.assertFalse(d.expire("s1", 200, shown={"m1"}))  # a newer prompt, the reply still shown (pinned)
        self.assertIn("m1#whole", d.get("s1"))
        self.assertFalse(d.expire("s1", 200, shown=set()))  # its reply no longer shown, but never sent: it stays
        d.mark_sent("s1", [{"key": "m1#whole", "text": "Ship it all."}])
        self.assertTrue(d.expire("s1", 200, shown=set()))  # sent: it goes as any sent answer
        self.assertEqual(d.get("s1"), {})

    def test_sent_last_of_all_after_the_last_quoted_line_and_its_answer(self):
        self.assertEqual(ar.span_of("whole"), ar.WHOLE)
        self.assertEqual((ar.span_of("3-6"), ar.span_of("3"), ar.span_of("")), (4, 0, 0))
        out = ar.format_answered_replies([(PLAN, "17:42", [(-1, "", "Ship it all.", ar.WHOLE)] + PLAN_ANSWERS +
                                           [(12, "Reply with :1 yes or :2 no if you like.", "no")])])
        self.assertTrue(out.endswith('> Reply with :1 yes or :2 no if you like.\n\nMy answer to "Reply with `:1` yes or `:2` '
                                     'no if you like.": no\n\nMy answer to your whole reply of 17:42, as a whole: Ship it all.'), out[-300:])
        self.assertEqual(out.count("as a whole"), 1)
        self.assertEqual(ar.answer_block("A", "", [(-1, "", "a :3 note", ar.WHOLE)]).split("\n")[-1],
                         "My answer to your whole reply, as a whole: a `:3` note")  # no marker for quote-reply.py

    def test_only_the_whole_answer_comes_under_the_i_read_your_reply_heading(self):
        out = ar.format_answered_replies([(PLAN, "17:42", [(-1, "", "Fine by me.", ar.WHOLE)])])
        head = PLAN_SENT.split("\n")[0]
        self.assertTrue(out.startswith(head + "\n\n> Here is the plan for the release.\n>\n> 1. **Pricing:**"), out[:300])
        self.assertTrue(out.endswith("> Reply with :1 yes or :2 no if you like.\n\nMy answer to your whole reply of 17:42, as a whole: Fine by me."))
        self.assertNotIn("Your reply of", out)
        self.assertEqual(ar.format_answered_replies([(PLAN, "17:42", [(-1, "", "  ", ar.WHOLE)])]), "")  # emptied
        self.assertEqual(load_quote_reply().parse(out, {1, 2}), ([], [], False))

    def test_the_panel_sends_it_last_with_its_pictures_numbered_in_reading_order(self):
        p = self.panel()
        p.seen("s1", "m1", "First?\n\nSecond?", ar.time.mktime((2026, 11, 29, 9, 5, 0, 0, 0, -1)))
        tok = "\ue000%s\ue001"
        answers = [{"key": "m1#0", "passage": "First?", "text": "see " + tok % r"C:\x\a.png", "line": 0},
                   {"key": "m1#whole", "passage": "", "line": -1,
                    "text": "and " + tok % r"C:\x\b.png" + " with " + tok % r"C:\x\notes.txt"}]
        when = ar.when_of(p.reply_seen[("s1", "m1")][1])
        out = p.reply_text("s1", answers)
        self.assertIn('My answer to "First?": see [Image 1]\n[Image 1: C:\\x\\a.png]\n\n> Second?', out)
        self.assertIn("My answer to your whole reply of %s, as a whole: and [Image 2] with [File 1]\n"
                      "[Image 2: C:\\x\\b.png]\n[File 1: C:\\x\\notes.txt]\n\nC:\\x\\a.png\nC:\\x\\b.png" % when, out)
        self.assertTrue(out.endswith("C:\\x\\a.png\nC:\\x\\b.png"))  # the pictures' paths, for Claude Code to attach

    def test_several_replies_each_whole_answer_after_its_own_quoted_text(self):
        p = self.panel()
        p.seen("s1", "m1", "One.", None)
        p.seen("s1", "m2", "Two.\n\nMore.", None)
        out = p.reply_text("s1", [{"key": "m1#whole", "passage": "", "text": "w1", "line": -1},
                                  {"key": "m2#0", "passage": "Two.", "text": "a2", "line": 0},
                                  {"key": "m2#whole", "passage": "", "text": "w2", "line": -1}])
        own = 'Your reply, quoted with "> ":'
        self.assertEqual(out, ar.TOGETHER % "your 2 replies" + "\n\n" + own + "\n\n> One.\n\nMy answer to your whole reply, "
                         "as a whole: w1\n\n" + own + '\n\n> Two.\n\nMy answer to "Two.": a2\n\n> More.\n\n'
                         "My answer to your 2 replies, as a whole: w2")


def load_quote_reply():
    spec = importlib.util.spec_from_file_location("qr", os.path.join(ROOT, "quote-reply.py"))
    qr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qr)
    return qr


def layout():
    """band_layout(), Panel.strip_rect(), reply_box_at(), band_home() and reply_place() (as functions of a stub) and
    the constants they read, taken out of agent-panel.pyw by ast."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = {"SHOT_W", "SHOT_H", "SHOT_N", "SHOT_PAD", "SHOT_VPAD", "SHOT_X", "SHOT_GAP", "REPLY_W", "REPLY_MIN", "REPLY_MIN_W",
             "REPLY_MIN_H", "REPLY_BELOW", "BAND_MAX", "EDGES", "REPLY_MIN_MAIN", "HIST_LIST_W", "HIST_STRIP_W", "HIST_NARROW", "REPLY_MIN_BODY"}
    keep = [n for n in tree.body if isinstance(n, ast.Assign) and any(
        getattr(t, "id", "") in names or any(getattr(e, "id", "") in names for e in getattr(t, "elts", [])) for t in n.targets)]
    keep += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("band_layout", "band_fit", "reply_height",
                                                                                   "reply_min_w", "reply_low")]
    keep += [m for n in tree.body if isinstance(n, ast.ClassDef) for m in n.body
             if isinstance(m, ast.FunctionDef) and m.name in ("strip_rect", "reply_box_at", "band_home", "reply_place")]
    keep.insert(0, ast.parse("import math").body[0])
    ns = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns


WA = type("R", (), {"left": 0, "top": 0, "right": 1920, "bottom": 1040})()


WA2 = type("R", (), {"left": 0, "top": 0, "right": 2400, "bottom": 1300})()  # 1920 x 1040 logical at 125 %


class Layout(unittest.TestCase):
    """The first places: the reply window flush with the screen's left edge and the strip of screenshots left of the
    panel, a full row as wide as the reply window; room is from the strip's right end to the screen's left edge, no
    gap at the left (2026-11-25). From there each window stands and is sized on its own: neither's place or size
    changes the other's (2026-12-06)."""
    ns = layout()

    def check(self, room, n, head, want=None, swant=None):
        cols, rows, sw, rw = self.ns["band_layout"](room, n, head, want, swant)
        if head and n and rw:
            self.assertLessEqual(rw + self.ns["SHOT_GAP"] + sw, room)  # never overlapping, the gap kept
        return cols, rows, sw, rw

    def test_a_full_row_is_as_wide_as_the_reply_window(self):
        self.assertEqual(self.check(1632, 6, True), (5, 2, 812, 812))  # 1920 screen, panel docked right
        self.assertEqual(self.check(1632, 5, True), (5, 1, 812, 812))
        self.assertEqual(self.check(2400, 7, True), (5, 2, 820, 820))  # room to spare: both REPLY_W
        self.assertEqual(self.check(1000, 3, True), (2, 2, 496, 496))  # SHOT_X for the close button leaves room for two

    def test_fewer_than_a_row_keep_their_width_and_the_reply_window_its_own(self):
        self.assertEqual(self.check(1632, 3, True), (3, 1, 498, 812))  # 6 + 3 x 156 + SHOT_X 24

    def test_each_window_keeps_its_own_width(self):
        # the reply window sized: the strip keeps its own (asked 2026-12-06), the reply window the user's
        self.assertEqual(self.check(1632, 6, True, 600), (5, 2, 812, 600))
        self.assertEqual(self.check(1632, 3, True, 1100), (3, 1, 498, 1100))  # wider than half: room beside 3
        self.assertEqual(self.check(1632, 6, True, 1100), (5, 2, 812, 812))  # never past the room the strip leaves
        self.assertEqual(self.check(1632, 0, True, 1100), (0, 0, 0, 1100))  # no screenshot: the whole width
        self.assertEqual(self.check(1632, 0, True, 2000), (0, 0, 0, 1632))  # never past the room
        # the strip sized: as many columns as it holds, its width as dragged; the reply window its own
        self.assertEqual(self.check(1632, 3, True, None, 400), (2, 2, 400, 812))
        self.assertEqual(self.check(1632, 7, True, None, 1000), (6, 2, 1000, 624))
        self.assertEqual(self.check(1632, 2, True, None, 1000), (6, 1, 1000, 624))  # wider than its cards: kept
        self.assertEqual(self.check(1632, 3, True, None, 100), (1, 3, 186, 812))  # one column at least
        self.assertEqual(self.check(1632, 3, True, 900, 1400)[2:], (1632 - 8 - 480, 480))  # the reply keeps REPLY_MIN_W
        self.assertEqual(self.check(1632, 3, False, None, 1000), (6, 1, 1000, 0))  # no session: the strip alone

    def panel(self, n, scale=1.0, want=None, swant=None, strip_at=None, at=None, head_h=85, reply_h=300,
              folded=False, wa=WA, home=(1632, 0), rh=None):
        """strip_rect(), reply_box_at() and reply_place() on a work area (1920 x 1040 by default), the strip's corner
        at strip_at (else home: its first place by the panel), the reply window at `at` (else its first place)."""
        P = type("P", (), {"scale": lambda self, at=None: scale, "head_h": head_h, "reply_want": [want, rh],
                           "strip_want": list(swant or [None, None]), "strip_at": strip_at, "reply_at": at,
                           "reply_h": reply_h, "reply_open": not folded, "zooms": {}, "hist_open": None,
                           "strip_anchor": lambda self, home=False, _h=home: (_h if home or not self.strip_at
                                                                              else self.strip_at) + (wa,),
                           "work_area": lambda self, r=None: wa,
                           "band_home": self.ns["band_home"], "reply_box_at": self.ns["reply_box_at"],
                           "strip_rect": self.ns["strip_rect"], "reply_place": self.ns["reply_place"]})()
        rect, cols, zoom = P.strip_rect(n, True)
        return rect, P.reply_box, (P.reply_place(P.reply_box) if P.reply_box else None), zoom

    def test_the_first_places_are_as_before(self):
        rect, box, place, zoom = self.panel(3)
        self.assertEqual(rect, (1134, 0, 498, 72))  # left of the panel's column, one row
        self.assertEqual((box, place), ((0, 0, 812, 1.0), (0, 0, 812, 300)))  # flush left, level with the strip
        rect, box, _, _ = self.panel(6)
        self.assertEqual((rect, box[:3]), ((1632 - 812, 0, 812, 140), (0, 0, 812)))  # a full row as wide as it
        wa = type("R", (), {"left": -1920, "top": 0, "right": 0, "bottom": 1040})()  # a screen left of the main one
        for scale, n in ((1.0, 6), (1.25, 2), (1.5, 0)):
            rect, box, _, zoom = self.panel(n, scale, wa=wa, home=(-288, 0))
            self.assertEqual(zoom, 1.0)  # room enough: drawn at the display's own scale (smaller: test-dpi.py)
            self.assertEqual(box[:2], (wa.left, 0))  # no gap at the left
            if rect:
                self.assertGreaterEqual(rect[0] - (box[0] + box[2]), int(self.ns["SHOT_GAP"] * scale) - 1)

    def test_the_strip_is_as_tall_as_its_own_rows(self):
        pad, card = self.ns["SHOT_VPAD"], self.ns["SHOT_H"]
        for n, rows in ((1, 1), (3, 1), (5, 1), (6, 2), (7, 2), (11, 3)):
            rect, *_ = self.panel(n, strip_at=(1632, 100))
            self.assertEqual(rect[3], pad + rows * (card + pad), n)
        # the user's height, else its rows; taller than the work area: as tall as it, its rows scroll inside
        self.assertEqual(self.panel(3, strip_at=(1632, 100), swant=[None, 250])[0][3], 250)
        rect, *_ = self.panel(3, strip_at=(1500, 900), swant=[None, 2000])
        self.assertEqual((rect[1], rect[3]), (0, 1040))

    def test_the_reply_window_changes_nothing_of_the_strip(self):
        # its place, its width, its height, folded or open, its head's height: the strip keeps its place and size
        base = self.panel(3, strip_at=(1500, 600))[0]
        for kw in ({"at": (1000, 550)}, {"want": 1400}, {"reply_h": 900}, {"rh": 700}, {"folded": True},
                   {"head_h": 137}, {"head_h": 119, "at": (900, 600), "want": 600, "rh": 300}):
            self.assertEqual(self.panel(3, strip_at=(1500, 600), **kw)[0], base, kw)
        # nor of its first place
        self.assertEqual(self.panel(3, want=1500, rh=900, at=(40, 40))[0], (1134, 0, 498, 72))

    def test_the_strip_changes_nothing_of_the_reply_window(self):
        _, base, place, _ = self.panel(3, at=(200, 100), want=900, rh=500)
        for kw in ({"strip_at": (1200, 120)}, {"swant": [900, 600]}, {"strip_at": (700, 100), "swant": [None, 900]}):
            for n in (0, 1, 3, 7):
                _, box, pl, _ = self.panel(n, at=(200, 100), want=900, rh=500, **kw)
                self.assertEqual((box, pl), (base, place), (kw, n))
        # nor of its first place and first width
        _, box, _, _ = self.panel(7, strip_at=(900, 500), swant=[1200, 700])
        self.assertEqual(box, (0, 0, 812, 1.0))

    def test_each_stands_where_it_was_left_at_its_own_size(self):
        rect, box, place, _ = self.panel(3, strip_at=(1500, 600), at=(200, 100), reply_h=500, swant=[None, 250])
        self.assertEqual(rect, (1500 - 498, 600, 498, 250))
        self.assertEqual(box[:3], (200, 100, 812))
        self.assertEqual(place[3], 500)
        rect, box, _, _ = self.panel(3, strip_at=(1500, 600), at=(1700, 1030), want=900)  # off the work area
        self.assertEqual(box[:3], (1920 - 900, 1040 - 8 - 85, 900))  # pulled in, its head above REPLY_BELOW
        rect, _, _, _ = self.panel(3, strip_at=(5000, -300))
        self.assertEqual(rect[:2], (1920 - 498, 0))  # the strip wholly in the work area

    def test_a_drop_past_the_bottom_keeps_the_head_above_the_taskbar_and_the_strip_whole(self):
        below = self.ns["REPLY_BELOW"]
        for head_h in (85, 119, 0):
            for top in (1011, 1040, 1079, 5000):
                _, box, _, _ = self.panel(3, at=(0, top), head_h=head_h)
                self.assertEqual(box[1], 1040 - below - max(head_h, 40), (head_h, top))
        for n in (3, 7):
            for top in (1011, 1079, 5000):
                rect, *_ = self.panel(n, strip_at=(1632, top))
                self.assertEqual(rect[1] + rect[3], 1040, (n, top))  # its own rows, wholly in the work area

    def test_a_place_high_enough_is_left_as_it_is(self):
        rect, box, _, _ = self.panel(3, strip_at=(1632, 600), at=(0, 600))
        self.assertEqual((rect[1], box[1]), (600, 600))
        rect, box, _, _ = self.panel(3, strip_at=(1632, -50), at=(0, -50))  # above the work area: down to its top
        self.assertEqual((rect[1], box[1]), (0, 0))

    def test_a_row_of_the_strip_is_as_tall_as_its_cards_content(self):
        # 8 + top row 20 + 3 + title 13 + time 12 + 8, and SHOT_VPAD above and below
        self.assertEqual((self.ns["SHOT_H"], self.ns["SHOT_H"] + 2 * self.ns["SHOT_VPAD"]), (64, 72))

    def test_height_is_the_users_when_sized_else_the_contents(self):
        rh = self.ns["reply_height"]
        self.assertEqual(rh(300, None, 1024, False), 300)  # never sized: the content's
        self.assertEqual(rh(0, None, 1024, False), 120)  # not measured yet
        self.assertEqual(rh(2000, None, 1024, False), 1024)  # longer than the screen: scrolls inside
        self.assertEqual(rh(300, 700, 1024, False), 700)  # sized: the user's, the replies leave room below
        self.assertEqual(rh(3000, 700, 1024, False), 700)  # ... or scroll inside
        self.assertEqual(rh(300, 1500, 1024, False), 1024)  # never past the screen
        self.assertEqual(rh(85, 700, 1024, True), 85)  # folded: the head alone
        self.assertEqual(rh(10, None, 1024, True), 40)

    def test_no_screenshot_leaves_the_reply_window_alone(self):
        self.assertEqual(self.check(1600, 0, True), (0, 0, 0, 820))

    def test_no_session_is_the_strip_alone(self):
        self.assertEqual(self.check(1600, 3, False), (3, 1, 498, 0))

    def test_a_narrow_screen_narrows_the_reply_window(self):
        self.assertEqual(self.check(600, 2, True), (1, 2, 186, 406))

# The reply page's markdown (blocks(), cells(), inline(), blockHtml()), run in node when it is installed: the part of
# agent-reply.html between its markdown and drawing headings, with esc and the chevron it uses; that part also holds
# clickAction(), paraTip() and tabTarget(), the answer box's click rule, the paragraph's hint and Tab's next block.
JS = r"""
const out = {};
const tbl = blocks("Spend:\n\n| Job | Calls | Tokens |\n|---|--:|:-:|\n| News **scoring** | 63 | 1,55 m |\n| Trend `cut` | 23 | 485 k |\n\nAfter.");
out.kinds = tbl.map(b => b.kind);
out.table = tbl[1];
out.tableHtml = blockHtml(tbl[1], "k");
out.noSep = blocks("| a | b |\n| c | d |").map(b => b.kind);
out.loose = blocks("a | b\n--|--\n1 | 2").map(b => [b.kind, b.head, b.rows]);
out.pipe = cells("| x \\| y | z |");
out.inline = inline("**bold** `code` ~~gone~~ *it* [docs](https://ex.com/a?b=1&c=2) see https://ex.com/p. \"https://q.com\"");
out.lists = blocks("1. one\n2. two\n   more\n- dot\n  - nested").map(b => [b.kind, b.marker, b.indent, b.text]);
out.quote = blocks("> a\n> b")[0];
out.heads = blocks("# H1\n## H2\n### H3").map(b => blockHtml(b, "k"));
out.codes = blocks("```js\nconst a = 1;\n```\n\n~~~\n" + Array.from({length: 60}, (_, i) => "line " + i).join("\n") + "\n~~~").map(b => blockHtml(b, "k"));
out.indents = blockHtml(blocks("```py\ndef f():\n    a\n\tb\n  \tc\n\n```")[0], "k").match(/--i:\d+ch/g);
const C = (o) => clickAction(Object.assign({own: false, moved: false, detail: 1, box: false, text: false}, o));
out.click = {open: C({}), close: C({box: true}), keep: C({box: true, text: true}), drag: C({moved: true}),
  dragShut: C({moved: true, box: true}), dbl: C({detail: 2}), triple: C({detail: 3, box: true}), own: C({own: true}),
  ownOpen: C({own: true, box: true}), selected: C({selected: true}), selectedShut: C({selected: true, box: true})};
out.tips = [paraTip("p"), paraTip("li"), paraTip("table"), paraTip("code")];
// a code block is a block with its own source (the fence and every line) and last line, closed or not
out.codeSrc = [blocks("Intro.\n\n```py\nx = 1\n```\n\nAfter."), blocks("Run:\n```\na\nb")].map(bs => bs.map(b => [b.kind, b.src, b.last]));
out.tab = [tabTarget(5, 0, false), tabTarget(5, 3, false), tabTarget(5, 4, false), tabTarget(5, 4, true), tabTarget(5, 0, true),
  tabTarget(1, 0, false), tabTarget(5, -1, false)];
// what the panel sends is held only while a box has the keyboard of the window in front, or words are being dictated
out.hold = [[true, true, false], [true, false, false], [false, true, false], [false, false, true], [true, false, true],
  [false, false, false]].map(([box, focused, dictating]) => holdsUpdates({box, focused, dictating}));
const run = (evs) => { let s = null; const acts = []; for (const e of evs) { const r = spaceRule(s, e); s = r.s; acts.push(r.act); } return [s && s.st, acts]; };
const D = {type: "down", repeat: false}, R = {type: "down", repeat: true}, U = {type: "up"}, T = {type: "timer"},
  K = {type: "key"}, B = {type: "blur"}, F = {type: "fail"};
out.space = {consts: [WARM, START, HOLD_MS], tap: run([D, U]), tapRepeat: run([D, R, U]), hold: run([D, R, R, R, R, R, U]),
  noRepeat: run([D, T, U]), roll: run([D, K]), rollWarm: run([D, R, K]), lateTimer: run([D, U, T]), blurWarm: run([D, R, B]),
  blurRec: run([D, T, B]), fail: run([D, T, F, R, U]), recKey: run([D, T, K]), stray: run([R])};
// text while Space is held: the commit rule (agreement, the tail rewritten only), cuts at a pause, the last pass
const Z = n => new Array(n).fill(0), V = (ms, x) => new Array(Math.round(ms / 20)).fill(x);  // frames of quiet / speech
let pc = {done: [], prev: []};
const a1 = agreeStep(pc, "Yes, please merge"); pc = a1.piece;
const a2 = agreeStep(pc, "Yes, please merge the pull"); pc = a2.piece;
const a3 = agreeStep(pc, "yes please merge the pull request then"); pc = a3.piece;
const a4 = agreeStep(pc, "Yes, plead merge the pull request, then deploy"); const pc4 = a4.piece;
const c1 = closeStep(pc4, "Yes, please merge the pull request, then deploy it.");
const c2 = closeStep({done: ["Evet", "bunu"], prev: []}, "Evet, bunu yapalım.");
const c3 = closeStep({done: ["Evet", "bunu"], prev: []}, "Peki evet bunu yapalım.");
out.agree = {a1: [a1.commit, a1.interim], a2: [a2.commit, a2.interim], a3: [a3.commit, a3.interim],
  a4: [a4.commit, a4.interim, pc4.done], c1: [c1.commit, c1.interim, c1.piece], c2: c2.commit, c3: c3.commit,
  shrink: agreeStep({done: ["a", "b", "c"], prev: ["a", "b", "c", "d"]}, "a b").commit,
  keys: [wordKey("Request,"), wordKey("İstek."), wordKey("—")]};
const P = (lv, o) => planPass(Object.assign({lv, thr: 0.01, cut: 0, n: lv.length, lastTo: -1, since: 1e9}, o));
const talk4 = Z(10).concat(V(4000, 0.1));
out.plan = {
  quiet: P(Z(40)), silence: P(Z(60)), early: P(Z(10).concat(V(1000, 0.1))),
  part: P(talk4), tooSoon: P(talk4, {since: 500}), nothingNew: P(talk4, {lastTo: talk4.length - 1}),
  hush: P(talk4.concat(Z(12))), endQuiet: P(talk4.concat(Z(16)), {since: 500}), earlyPause: P(Z(10).concat(V(2000, 0.1), Z(30))),
  close: P(Z(10).concat(V(3500, 0.1), Z(30), V(500, 0.1))),
  closeLater: P(Z(10).concat(V(1000, 0.1), Z(30), V(2500, 0.1), Z(30))),
  fromCut: P(Z(200).concat(V(3500, 0.1), Z(30)), {cut: 190}),
  long: P(V(10000, 0.1).concat(V(400, 0.02), V(11000, 0.1))),
  quietest: quietest(V(10000, 0.1).concat(V(400, 0.02), V(11000, 0.1)), 500, 1030)};
out.final = [finalPlan({last: null, cut: 100, n: 300, lastSpeech: 90}), finalPlan({last: null, cut: 0, n: 300, lastSpeech: 250}),
  finalPlan({last: {from: 0, to: 270, text: "x"}, cut: 0, n: 300, lastSpeech: 250}),
  finalPlan({last: {from: 0, to: 255, text: "x"}, cut: 0, n: 300, lastSpeech: 250}),
  finalPlan({last: {from: 0, to: 260, text: "x"}, cut: 0, n: 260, lastSpeech: 259}),
  finalPlan({last: {from: 50, to: 290, text: "x"}, cut: 0, n: 300, lastSpeech: 250})];
const H = lvs => { const c = new Array(BINS).fill(0); lvs.forEach(v => c[levelBin(v)]++); return c; };
out.line = [quietLine(H([])), quietLine(H(Z(50).concat(V(3000, 0.1)))), quietLine(H(V(1000, 0.003).concat(V(3000, 0.1)))),
  quietLine(H(V(1000, 0.003).concat(V(3000, 0.1), [0.9, 0.9, 0.9]))), quietLine(H(V(3000, 0.05)))];
out.join = [joinDictation("", "", "merhaba"), joinDictation("abc", "", "x"), joinDictation("abc ", "def", "x"),
  joinDictation("abc", " def", "x"), joinDictation("abc\n", "", "x")];
// the answers Send to Session takes: paragraphs, list items, a table, two replies; one under another chip and an
// emptied one stay out; in the order the blocks stand, whatever order they were typed in
const ans = {"m2#0": {text: "six"}, "m1#9": {text: "table"}, "m1#0": {text: "intro"}, "pin#1": {text: "other chip"},
  "m1#6": {text: "item two"}, "m1#5": {text: "item one"}, "m1#7": {text: "  "}};
const src = {"m1#0": "Intro.", "m1#5": "1. one", "m1#6": "2. two", "m1#7": "3. three", "m1#9": "| a |\n|---|\n| 1 |", "m2#0": "Second."};
out.send = sendList(ans, src, ["m1#0", "m1#5", "m1#6", "m1#7", "m1#9", "m2#0"], {"m1#0": 0, "m1#5": 7, "m1#9": 12});
out.planEnds = blocks(PLAN).map(b => b.last);
out.sendUnordered = sendList(ans, src, []).length;
// links: a markdown link to a file shows its text, a bare file:/// address, a Windows path in text and in inline code
// (candidates until agent-panel.pyw says they exist), and what is not a path
out.links = inline("See [the shot](file:///C:/Users/x/a%20b/shot.png), file:///C:/Users/x/a%20b/shot.png. Also " +
  "C:\\Users\\x\\plain.txt and (C:/Users/x/notes.md). Code `C:\\Users\\x\\a b\\shot.png` and `npm run C:` and https://ex.com/q");
// a bare web address is a link wherever it stands (bold, italics, strikethrough, a markdown link's own text, brackets,
// quotation marks), its trailing punctuation left out; never inside inline code; a markdown link is never linked twice
out.bare = inline("Taslak: **http://127.0.0.1:5199/d6-screen.html**. Dil *https://ex.com/i*, ~~https://ex.com/s~~; " +
  "(**https://ex.com/p?a=1&b=2**), [https://ex.com/k] \u201chttps://ex.com/q\u201d http://localhost:3000/x!) " +
  "[**https://ex.com/t**](https://ex.com/t) `https://ex.com/code` **C:\\Users\\x\\b.txt**");
// the area: what a press starts, the rectangle after a drag, and what its Copy takes
const AP = (o) => areaPress(Object.assign({button: 0, ctl: false, scrollbar: false, code: false, detail: 1}, o));
out.areaPress = [AP({}), AP({detail: 0}), AP({ctl: true}), AP({scrollbar: true}), AP({button: 2}), AP({detail: 2}), AP({detail: 3}), AP({code: true})];
const CR = {top: 100, bottom: 200};  // a code block's rectangle: the pointer above, inside (edges too), below
out.codeLeft = [codeLeft(CR, 99), codeLeft(CR, 100), codeLeft(CR, 150), codeLeft(CR, 200), codeLeft(CR, 201)];
// a code line's columns: the indent, a space between words, the last character, the room past it, a blank line
out.codeInk = [codeInk("  ab cd  ", 0), codeInk("  ab cd  ", 2), codeInk("  ab cd  ", 4), codeInk("  ab cd  ", 6),
  codeInk("  ab cd  ", 7), codeInk("  ab cd  ", 20), codeInk("", 0), codeInk("   ", 1)];
const AB = {w: 800, h: 1000}, p0 = {x: 50, y: 60};
out.areaRect = {draw: areaRect(p0, {x: 170, y: 140}, AB), drawBack: areaRect(p0, {x: 20, y: 20}, AB),
  clamp: areaRect({x: 100, y: 100}, {x: 2000, y: 2000}, AB), out: areaRect({x: 100, y: 100}, {x: -40, y: -9}, AB)};
const T1 = "Intro.\n\n| a | b |\n|---|--:|\n| [x](https://ex.com) | 2 |\n\n1. one\n2. two\n   more\n\n```js\nconst a = 1;\n```\n\n---\n\nEnd.",
  T2 = "## Two\r\n\r\nSecond reply.\r\n\r\n> quoted\r\n> on",
  T3 = "```\nnever closed\nstill code";
out.areaSpans = blocks(T1).map(b => [b.kind, b.from, b.to]);
out.areaMd = {run: areaMarkdown([T1], [[0, [1, 2, 3, 4]]]), gap: areaMarkdown([T1], [[0, [0, 4]]]),
  two: areaMarkdown([T1, T2], [[0, [6, 5]], [1, [0, 1, 2]]]), unclosed: areaMarkdown([T3], [[0, [0]]]),
  none: areaMarkdown([T1], [[0, [99]]]), empty: areaMarkdown([], [])};
// an area answered as a whole: its key, and the merge rule (two areas never overlap: a new one takes in what it touches)
out.areaKeys = [areaKey("m1", 1, 4), areaRange("m1#1-4"), areaRange("a#b#12-30"), areaRange("m1#3"), areaRange("m1#"), areaRange("")];
out.areaMerge = {fresh: areaMerge([], "m1", 2, 3), over: areaMerge(["m1#1-4"], "m1", 3, 3),
  extend: areaMerge(["m1#1-4"], "m1", 4, 6), chain: areaMerge(["m1#5-6", "m1#1-2", "m1#8-9"], "m1", 2, 5),
  apart: areaMerge(["m1#1-2", "m2#3-4"], "m1", 3, 4), ownPara: areaMerge(["m1#3"], "m1", 3, 5)};
// a block or row pinned from its own box (asked 2026-12-06): its id, and a drag over it taking its pin in
out.partOf = [partOf("m1#3"), partOf("m1#2-5"), partOf("m1#4.2"), partOf("m1#4.2-3"), partOf("m1"), partOf("m1#whole")];
out.ownPart = ["m1#3", "m1#4.2", "m1#2-5", "m1#4.2-3", "m1", "m1#whole"].map(ownPart);
out.ownScope = [ownScope("m1#3", false), ownScope("m1#3", true), ownScope("m1#4.2", true), ownScope("m1#4.2", false), ownScope("m1#2-5", false)];
const OWN = new Set(["m1#3", "m1#4.2"]), OP = k => areaRange(k) || (OWN.has(k) ? ownScope(k, false) : null);
const OR = k => rowScope(k) || (OWN.has(k) ? ownScope(k, true) : null);
out.ownMerge = {block: areaMerge(["m1#3", "m1#5-6"], "m1", 2, 5, OP), alone: areaMerge(["m1#3"], "m1", 3, 3, OP),
  row: areaMerge(["m1#4.2"], "m1#4", 1, 3, OR, rowKey)};
// Send to Session's list: an area's answer stands after its blocks, after the last block's own answer
out.areaSend = sendList({"m1#1-4": {text: "Onaylıyorum"}, "m1#4": {text: "only this"}, "m1#0": {text: "intro"}},
  {"m1#0": "Intro.", "m1#4": "3. c", "m1#1-4": "## H\n\n1. a\n2. b\n3. c"}, ["m1#0", "m1#1", "m1#2", "m1#3", "m1#4", "m1#1-4", "m1#5"],
  {"m1#0": 0, "m1#4": 6, "m1#1-4": 6}).map(a => [a.key, a.line]);
// a quick answer put in the box: an empty box becomes the text; otherwise at the caret, over a selection
// Esc in an answer box: a take is cancelled whatever the box holds; text is cleared only by a second Esc in time
const E = (o) => escAction(Object.assign({take: false, text: false, armed: false}, o));
out.esc = [ESC_MS, E({take: true}), E({take: true, text: true, armed: true}), E({text: true}), E({text: true, armed: true}),
  E({}), E({armed: true})];
out.quick = [quickInsert("", 0, 0, "Onaylıyorum"), quickInsert("ab", 1, 1, "X"), quickInsert("abcd", 1, 3, "X"),
  quickInsert("ab", 9, 9, "X")];
// the panel's quick answers as buttons: a bare text its own label, no text left out, no tip a worded one
out.quickItems = quickItems(["Evet", {label: "Hayır", text: "Hayır.", tip: "Turns it down."}, {text: " Go on "}, {label: "x"}, {text: ""}, null, 5]);
out.quickItemsBad = [quickItems(undefined), quickItems("Evet")];
// beside the placeholder while that leaves the text QUICK_ROOM px, else under it
out.quickBelow = [QUICK_ROOM, quickBelow(760, 370, 0), quickBelow(400, 370, 0), quickBelow(632, 370, 0), quickBelow(631, 370, 0),
  quickBelow(650, 370, 60)];
// the history strip's tooltip: the row's time, then the prompt's first words (80 characters at most)
out.histTip = [histTip("Latest · 10:29", "third  prompt\nhere"), histTip("", "only words"), histTip("10:10", "w".repeat(100)).length,
  histTip("10:10", "w".repeat(100)).endsWith("…")];
// the area's copy: what its frame holds, with every answer inside it (the blocks' own first, the area's last), lines
// counted in the copied text's own lines; a paragraph's box alone; a key not in the reply
const RC = "Intro.\n\n## Plan\n\n1. one\n2. two\n   more\n\nAfter.";
out.areaClip = {area: areaClip("m1#1-3", RC, {"m1#1-3": {text: "Onaylıyorum"}, "m1#3": {text: "own"}, "m1#0": {text: "outside"}, "m1#1-2": {text: "x"}}),
  bare: areaClip("m1#1-3", RC, {"m1#1-3": {text: "  "}}), para: areaClip("m1#4", RC, {"m1#4": {text: "ok"}}),
  one: areaClip("m1#2-2", RC, {"m1#2-2": {text: "yes"}}), gone: areaClip("m1#7-9", RC, {}), none: areaClip("x", RC, {})};
// an area over a table whose rows hold answers (asked 2026-12-13: the copy brought only the area's answer): every
// row's answer and rows answered as a whole inside it, then the table's own, then the area's; a one-block box on the
// table too; two replies' blocks with the answers inside each; what a copy leaves out is named (lost)
const RT = "Pick one:\n\n| Option | Risk |\n|---|---|\n| First | a |\n| No gaps | b |\n| All | c |\n\nWhich?";
const AT = {"m1#1.1": {text: "r1"}, "m1#1.2": {text: "r2"}, "m1#1.2-3": {text: "r23"}, "m1#1": {text: "own"}, "m1#0-1": {text: "all"}, "m1#2": {text: "out"}};
out.areaRows = {area: areaClip("m1#0-1", RT, AT), table: areaClip("m1#1", RT, {"m1#1.3": {text: "r3"}, "m1#1": {text: "own"}}),
  picks: picksClip([{id: "m0", text: "Before.\n\nMore."}, {id: "m1", text: RT}], [[0, [1]], [1, [0, 1]]], {"m0#1": {text: "m"}, "m1#1.1": {text: "r1"}, "m1#0": {text: "p"}}),
  within: [within("m1#1.2", "m1#0-1"), within("m1#1.2-3", "m1#1"), within("m1#2", "m1#0-1"), within("m1#1.2", "m1#1.1-2"),
    within("m1#1.3", "m1#1.1-2"), within("m2#1.1", "m1#0-1"), within("m1#whole", "m1#0-1"), within("m1#0-0", "m1#0-1")],
  leftOut: leftOut(["m1#0-1"], [{key: "m1#0-1"}], AT)};
// the page's copy of the answers after the store expired some: kept when stored, or while its reply is shown
out.kept = Object.keys(keptAnswers({"pin#0": {}, "pin#1-3": {}, "cur#2": {}, "old#0": {}, "gone#0": {}},
  {"pin#0": {}, "pin#1-3": {}}, new Set(["cur"]))).sort();
// the whole reply's answer: after everything in its reply, before the next reply's; counted with the others
const wa = {"m2#whole": {text: "w2"}, "m1#whole": {text: "w1"}, "m1#0": {text: "a"}, "m2#0": {text: "b"}, "pin#whole": {text: "other chip"}};
const ws = {"m1#0": "A", "m2#0": "B", "m1#whole": "", "m2#whole": ""};
out.wholeSend = sendList(wa, ws, ["m1#0", "m1#whole", "m2#0", "m2#whole"], {"m1#0": 0, "m2#0": 0}).map(a => [a.key, a.passage, a.line]);
out.wholeCount = sendList(wa, ws, []).length;
out.wholeKept = Object.keys(keptAnswers({"m1#whole": {}, "old#whole": {}}, {}, new Set(["m1"])));
// Saved Answers (asked 2026-12-27): the store's answers not sent, holding something, on no reply shown; newest first
out.saved = savedOf({"gone#0": {text: "old", at: 1}, "gone#2": {text: "newer", at: 5}, "gone#1": {text: "sent", at: 9, sent: true},
  "cur#0": {text: "on Latest", at: 9}, "gone#3": {text: "  ", at: 9}, "pic#0": {text: "", files: ["C:\\a.png"], at: 2}},
  new Set(["cur"])).map(a => a.key);
out.savedText = [savedText({passage: "Line one\nLine two", text: "ok \ue000C:\\shots\\a.png\ue001 see"}),
  savedText({passage: "", text: "just this"}), savedText({passage: "Q?", text: "", files: ["C:\\b.png"]})];
// a reply's own Send to Session, and the older replies' whole answers marked for Send All to Session
const R3 = [{id: "m1"}, {id: "m2"}, {id: "m3"}], A1 = [{key: "m1#0", text: "a"}, {key: "m1#whole", text: "w"}, {key: "m3#whole", text: "n"}];
out.perReply = {own: oneReply(A1, "m1").map(a => a.key), bare: oneReply(A1, "m2"),
  older: markOlder(A1, R3).map(a => !!a.older), alone: markOlder(A1, [{id: "m1"}]).map(a => !!a.older)};
console.log(JSON.stringify(out));
"""


def node_markdown():
    node = shutil.which("node")
    if not node:
        return None
    with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
        page = f.read()
    keep = [l for l in page.splitlines() if l.startswith(("const esc =", "const CHEV ="))]
    a = page.index("// ---------- Claude's markdown")
    b = page.index("// ---------- drawing ----------")
    import subprocess
    keep.append("const PLAN = %s;" % json.dumps(PLAN))
    # from a file: the script outgrew Windows' command line (32,767 characters)
    d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
    try:
        path = os.path.join(d, "markdown.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(keep) + "\n" + page[a:b] + JS)
        r = subprocess.run([node, path], capture_output=True, text=True, encoding="utf-8", timeout=30)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Markdown(unittest.TestCase):
    md = None

    @classmethod
    def setUpClass(cls):
        cls.md = node_markdown()

    def test_a_table_is_one_block_with_its_source(self):
        self.assertEqual(self.md["kinds"], ["p", "table", "p"])
        t = self.md["table"]
        self.assertEqual(t["head"], ["Job", "Calls", "Tokens"])
        self.assertEqual(t["align"], ["", "right", "center"])
        self.assertEqual(t["rows"], [["News **scoring**", "63", "1,55 m"], ["Trend `cut`", "23", "485 k"]])
        self.assertTrue(t["src"].startswith("| Job |") and t["src"].endswith("| 485 k |"))

    def test_a_table_is_drawn_as_a_table(self):
        h = self.md["tableHtml"]
        self.assertIn("<table><thead><tr><th>Job</th>", h)
        self.assertIn('<td style="text-align:right">63</td>', h)
        self.assertIn("<td>News <b>scoring</b></td>", h)
        self.assertIn("<td>Trend <code>cut</code></td>", h)
        self.assertNotIn("|", h)

    def test_a_code_block_is_drawn_open_short_or_long(self):
        short, long = self.md["codes"]
        for h in (short, long):  # a block like any other: its key and its hint; the head keeps its own tooltip
            self.assertTrue(h.startswith('<div class="para code open" data-key="k" data-tip="Click to answer this item">'
                                         '<button type="button" data-tip="Hides the code">'), h[:140])
        self.assertIn("<span>1 line</span>", short)
        self.assertIn("<span>60 lines</span>", long)
        self.assertIn('<span class="ln" style="--i:0ch">line 58\n</span><span class="ln" style="--i:0ch">line 59</span></pre>', long)

    def test_a_code_lines_indent_is_counted_in_columns_a_tab_to_the_next_eighth(self):
        # each line a block of its own (.ln), so a wrapped line hangs from its own indent (asked 2026-12-18)
        self.assertEqual(self.md["indents"], ["--i:0ch", "--i:4ch", "--i:8ch", "--i:8ch", "--i:0ch"])

    def test_pipes_without_a_dash_row_stay_as_written(self):
        self.assertEqual(self.md["noSep"], ["pre"])

    def test_a_table_without_outer_pipes(self):
        self.assertEqual(self.md["loose"], [["table", ["a", "b"], [["1", "2"]]]])

    def test_an_escaped_pipe_stays_in_its_cell(self):
        self.assertEqual(self.md["pipe"], ["x | y", "z"])

    def test_inline(self):
        h = self.md["inline"]
        for part in ("<b>bold</b>", "<code>code</code>", "<s>gone</s>", "<i>it</i>",
                     '<a class="lnk" data-url="https://ex.com/a?b=1&amp;c=2" data-tip="https://ex.com/a?b=1&amp;c=2">docs</a>',
                     '<a class="lnk" data-url="https://ex.com/p" data-tip="https://ex.com/p">https://ex.com/p</a>.',
                     '&quot;<a class="lnk" data-url="https://q.com" data-tip="https://q.com">https://q.com</a>&quot;'):
            self.assertIn(part, h)

    def test_file_links_and_windows_paths(self):
        h = self.md["links"]
        u = "file:///C:/Users/x/a%20b/shot.png"
        for part in (f'<a class="lnk" data-url="{u}" data-tip="{u}">the shot</a>,',  # its text, not the address
                     f' <a class="lnk" data-url="{u}" data-tip="{u}">{u}</a>.',  # bare, the full stop left out
                     '<span class="cand" data-path="C:\\Users\\x\\plain.txt">C:\\Users\\x\\plain.txt</span> and',
                     '(<span class="cand" data-path="C:/Users/x/notes.md">C:/Users/x/notes.md</span>).',
                     '<span class="cand" data-path="C:\\Users\\x\\a b\\shot.png"><code>C:\\Users\\x\\a b\\shot.png</code></span>',
                     '<code>npm run C:</code>',  # not a path
                     '<a class="lnk" data-url="https://ex.com/q" data-tip="https://ex.com/q">https://ex.com/q</a>'):
            self.assertIn(part, h)
        self.assertEqual(h.count('class="cand"'), 3)  # nothing inside a link's address became a path

    def test_a_bare_web_address_is_a_link_wherever_it_stands(self):
        h = self.md["bare"]
        a = lambda u: f'<a class="lnk" data-url="{u}" data-tip="{u}">{u}</a>'
        for part in ("<b>" + a("http://127.0.0.1:5199/d6-screen.html") + "</b>.",  # bold, the full stop left out
                     "<i>" + a("https://ex.com/i") + "</i>,", "<s>" + a("https://ex.com/s") + "</s>;",
                     "(<b>" + a("https://ex.com/p?a=1&amp;b=2") + "</b>),", "[" + a("https://ex.com/k") + "]",
                     "“" + a("https://ex.com/q") + "”", " " + a("http://localhost:3000/x") + "!)",
                     '<a class="lnk" data-url="https://ex.com/t" data-tip="https://ex.com/t"><b>https://ex.com/t</b></a>',
                     # in inline code too, keeping the code look (class cl)
                     '<code><a class="lnk cl" data-url="https://ex.com/code" data-tip="https://ex.com/code">https://ex.com/code</a></code>',
                     '<b><span class="cand" data-path="C:\\Users\\x\\b.txt">C:\\Users\\x\\b.txt</span></b>'):
            self.assertIn(part, h)
        self.assertEqual(h.count("<a "), 9)  # the markdown link to t once, never a link inside a link
        self.assertNotIn(chr(0), h)  # every held link put back

    def test_lists_quotes_headings(self):
        self.assertEqual(self.md["lists"], [["li", "1.", 0, "one"], ["li", "2.", 0, "two more"], ["li", "•", 0, "dot"],
                                            ["li", "•", 2, "nested"]])
        self.assertEqual(self.md["quote"]["text"], "a\nb")
        tip = 'data-tip="Click to answer this item"'
        self.assertEqual(self.md["heads"], [f'<div class="para h h1" data-key="k" {tip}>H1</div>',
                                            f'<div class="para h h2" data-key="k" {tip}>H2</div>',
                                            f'<div class="para h" data-key="k" {tip}>H3</div>'])

    def test_a_click_opens_and_a_second_closes_only_an_empty_box(self):
        c = self.md["click"]
        self.assertEqual((c["open"], c["close"], c["keep"]), ("open", "close", "focus"))

    def test_drag_double_click_and_own_targets_never_toggle(self):
        c = self.md["click"]
        for k in ("drag", "dragShut", "dbl", "triple", "own", "ownOpen", "selected", "selectedShut"):
            self.assertEqual(c[k], "", k)  # selected: text selected in a code block opens and closes nothing

    def test_the_hint_says_what_a_click_does(self):
        self.assertEqual(self.md["tips"], ["Click to answer this item"] * 4)

    def test_a_code_blocks_source_is_its_fence_and_lines(self):
        self.assertEqual(self.md["codeSrc"], [[["p", "Intro.", 0], ["code", "```py\nx = 1\n```", 4], ["p", "After.", 6]],
                                              [["p", "Run:", 0], ["code", "```\na\nb", 3]]])  # unclosed: to the end

    def test_send_takes_every_answer_shown_in_block_order(self):
        self.assertEqual([(a["key"], a["text"], a["passage"]) for a in self.md["send"]],
                         [("m1#0", "intro", "Intro."), ("m1#5", "item one", "1. one"), ("m1#6", "item two", "2. two"),
                          ("m1#9", "table", "| a |\n|---|\n| 1 |"), ("m2#0", "six", "Second.")])
        self.assertEqual(self.md["sendUnordered"], 5)  # the bar's count: the same answers
        self.assertEqual([a["line"] for a in self.md["send"]], [0, 7, -1, 12, -1])  # -1: no line known

    def test_each_block_names_its_last_line_where_its_answer_goes(self):
        self.assertEqual(self.md["planEnds"], PLAN_ENDS)

    def test_the_whole_answer_goes_after_its_replys_blocks_and_is_counted(self):
        self.assertEqual(self.md["wholeSend"], [["m1#0", "A", 0], ["m1#whole", "", -1], ["m2#0", "B", 0], ["m2#whole", "", -1]])
        self.assertEqual(self.md["wholeCount"], 4)  # the one under another chip waits

    def test_one_replys_send_takes_it_alone_and_older_whole_answers_are_marked(self):
        w = self.md["perReply"]
        self.assertEqual(w["own"], ["m1#0", "m1#whole"])
        self.assertEqual(w["bare"], [{"key": "m2#", "passage": "", "text": "", "line": -1}])  # no answer: as it is
        self.assertEqual(w["older"], [False, True, False])
        self.assertEqual(w["alone"], [False, False, True])
        self.assertEqual(self.md["wholeKept"], ["m1#whole"])

    def test_updates_wait_for_a_box_only_while_its_window_has_the_keyboard(self):
        # a box in a window behind the terminal (it keeps the focus) holds nothing: the tab follows the terminal in
        # front; words still being transcribed hold the page in any case, so they land in their own session's box
        self.assertEqual(self.md["hold"], [True, False, False, True, True, False])

    def test_tab_goes_to_the_next_block_and_shift_tab_back_ending_at_either_end(self):
        self.assertEqual(self.md["tab"], [1, 4, -1, 3, -1, -1, -1])


    def test_space_tap_types_one_space_and_a_hold_listens_as_claude_code_does(self):
        sp = self.md["space"]
        self.assertEqual(sp["consts"], [2, 5, 700])  # Claude Code 2.1.330: warm-up at 2 rapid Spaces, listening at 5
        self.assertEqual(sp["tap"], [None, ["space", ""]])  # the space goes in at once and stays
        self.assertEqual(sp["tapRepeat"], [None, ["space", "warm", "cold"]])  # let go while warming: the space stays
        # held: the first Space types, the 2nd says keep holding, the 5th takes the space out and listens; up stops
        self.assertEqual(sp["hold"], [None, ["space", "warm", "", "", "start", "", "stop"]])
        self.assertEqual(sp["noRepeat"], [None, ["space", "start", "stop"]])  # a keyboard without repeat: HOLD_MS
        self.assertEqual(sp["stray"], [None, [""]])  # a repeat whose press was not seen types nothing

    def test_space_rolled_over_by_the_next_key_stays_a_space(self):
        self.assertEqual(self.md["space"]["roll"], [None, ["space", ""]])
        self.assertEqual(self.md["space"]["rollWarm"], [None, ["space", "warm", "cold"]])

    def test_space_timer_after_release_leaving_the_box_and_a_failed_start(self):
        sp = self.md["space"]
        self.assertEqual(sp["lateTimer"], [None, ["space", "", ""]])
        self.assertEqual(sp["blurWarm"], [None, ["space", "warm", "cold"]])
        self.assertEqual(sp["blurRec"], [None, ["space", "start", "stop"]])  # what was said is still sent
        self.assertEqual(sp["fail"], [None, ["space", "start", "", "", ""]])  # the note stays; repeats type nothing
        self.assertEqual(sp["recKey"], ["rec", ["space", "start", ""]])  # keys typed while listening go in as typed

    def test_dictated_text_gets_a_space_where_the_text_round_it_needs_one(self):
        self.assertEqual(self.md["join"], [{"s": "merhaba", "caret": 7}, {"s": " x", "caret": 2},
                                           {"s": "x ", "caret": 1}, {"s": " x", "caret": 2}, {"s": "x", "caret": 1}])


    def test_the_pages_answers_follow_the_store_but_keep_what_is_on_screen(self):
        self.assertEqual(self.md["kept"], ["cur#2", "pin#0", "pin#1-3"])
        self.assertEqual(self.md["saved"], ["gone#2", "pic#0", "gone#0"])
        self.assertEqual(self.md["savedText"], ["> Line one\n> Line two\n\nok C:\\shots\\a.png see", "just this",
                                                "> Q?\n\nC:\\b.png"])

    def test_esc_cancels_a_take_clears_on_a_second_press_and_leaves_an_empty_box(self):
        self.assertEqual(self.md["esc"], [2000, "cancel", "cancel", "arm", "clear", "leave", "leave"])

    def test_words_two_passes_agree_on_are_committed_and_only_the_tail_changes(self):
        ag = self.md["agree"]
        self.assertEqual(ag["a1"], [[], ["Yes,", "please", "merge"]])  # the first pass is all interim
        # "Yes, please merge" agreed (its last word too: this pass heard past it) go in; the rest stays dim
        self.assertEqual(ag["a2"], [["Yes,", "please", "merge"], ["the", "pull"]])
        # case and punctuation do not break agreement; the newest pass's last word stays dim (cut at the edge)
        self.assertEqual(ag["a3"], [["the", "pull"], ["request", "then"]])
        # a later pass that hears a committed word differently ("plead") rewrites nothing before the tail
        self.assertEqual(ag["a4"], [["request,", "then"], ["deploy"],
                                    ["Yes,", "please", "merge", "the", "pull", "request,", "then"]])
        self.assertEqual(ag["shrink"], [])  # a shorter pass commits nothing and takes nothing back
        self.assertEqual(ag["keys"], ["request", "istek", ""])  # marks dropped too: İ and I read alike

    def test_a_closing_pass_commits_the_rest_of_its_piece_after_the_committed_words(self):
        ag = self.md["agree"]
        self.assertEqual(ag["c1"], [["deploy", "it."], [], {"done": [], "prev": []}])
        self.assertEqual(ag["c2"], ["yapalım."])
        self.assertEqual(ag["c3"], ["yapalım."])  # an extra word in front: found again by the last committed word

    def test_a_pass_is_sent_while_speaking_and_a_piece_is_cut_at_a_pause(self):
        pl, n = self.md["plan"], lambda ms: int(ms / 20 + 0.5)  # as Math.round
        self.assertEqual(pl["quiet"], {"kind": "", "to": 0})  # under a second of quiet: wait
        self.assertEqual(pl["silence"], {"kind": "skip", "to": 60 - n(300)})  # quiet only: dropped, the last 300 ms kept
        self.assertEqual(pl["early"]["kind"], "")  # under FIRST_MS of speech
        self.assertEqual(pl["part"], {"kind": "part", "to": 10 + n(4000)})  # the open piece up to the newest sound
        self.assertEqual(pl["tooSoon"]["kind"], "")  # TICK_MS since the last pass not yet passed
        self.assertEqual(pl["nothingNew"]["kind"], "")  # no speech newer than the last pass
        self.assertEqual(pl["hush"]["kind"], "")  # HUSH_MS into a quiet spell: a pause may be coming
        # END_MS into a quiet spell: a part pass at once (TICK_MS or not), so letting go soon after needs none
        self.assertEqual(pl["endQuiet"], {"kind": "part", "to": 10 + n(4000) + 16})
        # a pause too early in the piece to close it: a part pass at once, over all of it
        self.assertEqual(pl["earlyPause"], {"kind": "part", "to": 10 + n(2000) + 30})
        # a pause MIN_CLOSE_MS into the piece closes it in its middle; the speech after it waits for the next piece
        self.assertEqual(pl["close"], {"kind": "close", "to": 10 + n(3500) + n(250)})
        self.assertEqual(pl["closeLater"], {"kind": "close", "to": 10 + n(1000) + 30 + n(2500) + n(250)})
        self.assertEqual(pl["fromCut"], {"kind": "close", "to": 200 + n(3500) + n(250)})  # counted from the cut
        # no pause in MAX_PIECE_MS: cut at the quietest QUIET_WIN after half of it
        self.assertEqual(pl["long"], {"kind": "close", "to": n(10000) + 7})  # the quiet 300 ms (15 frames) starts at 10 s
        self.assertEqual(pl["quietest"], n(10000) + 7)

    def test_letting_go_sends_one_pass_only_when_the_last_did_not_hear_it_all(self):
        self.assertEqual(self.md["final"], ["none", "send", "use", "send", "use", "send"])

    def test_the_quiet_line_follows_the_floor_and_the_speech_not_one_loud_frame(self):
        ln = self.md["line"]
        self.assertAlmostEqual(ln[0], 0.004)  # nothing heard yet: QUIET_MIN
        self.assertAlmostEqual(ln[1], 0.004, places=4)  # digital silence: QUIET_MIN
        self.assertTrue(0.008 < ln[2] < 0.013, ln[2])  # a 0.003 floor: about 10 dB over it
        self.assertAlmostEqual(ln[3], ln[2])  # a knock does not move it
        self.assertTrue(ln[4] < 0.05 * 0.35, ln[4])  # speech alone: at most QUIET_SPEECH_X of it, so speech stays speech


class Stub(http.server.BaseHTTPRequestHandler):
    """A stand-in for the speech-to-text server, with its contract: GET /api/health, POST /api/dictate."""
    answer = (200, {"text": "merhaba deploy", "language": "tr", "ms": 12})
    seen = []

    def do_GET(self):
        self.reply(200, {"app": "stub"}) if self.path == "/api/health" else self.reply(404, {"error": "not found"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Stub.seen.append((self.path, self.headers.get("Content-Type"), body))
        self.reply(*Stub.answer)

    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def serve(port=0):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def free_port():
    import socket
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


class Dictation(unittest.TestCase):
    """agent-reply.py Dictation against a stand-in server on 127.0.0.1; settings from a made-up dict."""

    def setUp(self):
        self.srv = serve()
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        # a local file set up as the maintainer's: a server address and the language
        self.conf = {"dictation_url": self.url, "dictation_language": "tr"}
        Stub.seen, Stub.answer = [], (200, {"text": "merhaba deploy", "language": "tr", "ms": 12})

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def client(self, **kw):
        self.conf.update(kw)
        return ar.Dictation(self.conf.get)

    def test_the_term_list_is_read_from_the_file_and_never_written(self):
        d = self.client()
        self.assertEqual(d.ready(), {"up": True})
        self.assertEqual(d.settings()[4], [])  # none set: none sent, and nothing written to the file
        self.conf["dictation_terms"] = ["Fable", "  ", "Opus"]
        self.assertEqual(d.settings()[4], ["Fable", "Opus"])
        self.assertFalse(hasattr(ar, "DICTATE_TERMS") or hasattr(ar, "DICTATE_URL") or hasattr(ar, "DICTATE_LANGUAGE"))

    def test_a_fresh_local_file_sets_no_server_and_calls_nothing(self):
        calls = []
        real_up = ar.Dictation.__dict__["up"]
        ar.Dictation.up = staticmethod(lambda *a, **k: calls.append(a) or True)
        self.addCleanup(setattr, ar.Dictation, "up", real_up)
        for conf in ({}, {"dictation_app": "C:\\made-up\\launcher.pyw"}, {"dictation_url": "not a url"}):
            self.assertFalse(ar.server_set(conf.get), conf)
            self.assertEqual(ar.dictation_settings(conf.get), (None, None, conf.get("dictation_app"), None, []))
            d = ar.Dictation(conf.get, start=lambda path: calls.append(path))
            self.assertEqual(d.ready(), {"note": ar.DICTATE_NO_URL})
            self.assertEqual(d.wait(), {"note": ar.DICTATE_NO_URL})
            self.assertEqual(d.transcribe(b"RIFF", "audio/wav", "whole"), {"note": ar.DICTATE_NO_URL})
        self.assertEqual(calls, [])  # no health check, no start, no request
        self.assertEqual(Stub.seen, [])
        # a start script alone counts as set (the take goes the server's way), but with no address it calls nothing
        conf = {"dictation_server": "C:\\made-up\\app.py"}
        self.assertTrue(ar.server_set(conf.get))
        self.assertEqual(ar.Dictation(conf.get, start=calls.append).ready(), {"note": ar.DICTATE_NO_URL})
        self.assertEqual(calls, [])

    def test_the_maintainers_file_keeps_the_old_values(self):
        conf = {"dictation_url": "http://127.0.0.1:8765/", "dictation_language": "tr",
                "dictation_server": "C:\\made-up\\app.py", "dictation_app": "C:\\made-up\\launcher.pyw",
                "dictation_terms": ["deploy", "commit"]}
        self.assertTrue(ar.server_set(conf.get))
        self.assertEqual(ar.dictation_settings(conf.get), ("http://127.0.0.1:8765", "C:\\made-up\\app.py",
                                                           "C:\\made-up\\launcher.pyw", "tr", ["deploy", "commit"]))
        from urllib.parse import parse_qs
        self.assertEqual(parse_qs(ar.dictate_query("tr", ["deploy", "commit"])),
                         {"language": ["tr"], "prompt": ["deploy, commit"]})
        self.assertEqual(ar.dictate_query(None, []), "")  # no language set: none sent, the server decides

    def test_the_recording_goes_with_its_type_the_language_and_the_terms(self):
        d = self.client(dictation_terms=["deploy", "memory.md"])
        self.assertEqual(d.transcribe(b"OggS-audio", "audio/webm;codecs=opus"), {"text": "merhaba deploy"})
        path, mime, body = Stub.seen[0]
        self.assertTrue(path.startswith("/api/dictate?"))
        from urllib.parse import parse_qs, urlparse
        self.assertEqual(parse_qs(urlparse(path).query), {"language": ["tr"], "prompt": ["deploy, memory.md"]})
        self.assertEqual((mime, body), ("audio/webm;codecs=opus", b"OggS-audio"))

    def test_an_empty_text_and_a_server_error_are_notes(self):
        d = self.client()
        Stub.answer = (200, {"text": "  ", "language": "tr", "ms": 3})
        self.assertEqual(d.transcribe(b"x", "audio/wav"), {"note": ar.DICTATE_EMPTY})
        Stub.answer = (500, {"error": "could not decode the audio"})
        self.assertEqual(d.transcribe(b"x", "audio/wav"),
                         {"note": "Voice to Text could not turn this into text: could not decode the audio"})

    def test_a_piece_while_speaking_goes_without_the_terms_and_with_the_words_so_far(self):
        from urllib.parse import parse_qs, urlparse
        d = self.client(dictation_terms=["deploy", "memory.md"])
        Stub.answer = (200, {"text": "", "language": "tr", "ms": 3})
        # a part pass (cut mid-speech): no term list, the hold's words as the prompt; empty is no note
        self.assertEqual(d.transcribe(b"RIFF", "audio/wav", "part", "Evet,  bunu\nyapalım"), {"text": ""})
        self.assertEqual(parse_qs(urlparse(Stub.seen[-1][0]).query), {"language": ["tr"], "prompt": ["Evet, bunu yapalım"]})
        self.assertEqual(d.transcribe(b"RIFF", "audio/wav", "part"), {"text": ""})
        self.assertNotIn("prompt=", Stub.seen[-1][0])
        # a closing pass: the terms, then the words so far; empty is no note either
        self.assertEqual(d.transcribe(b"RIFF", "audio/wav", "close", "Evet"), {"text": ""})
        self.assertEqual(parse_qs(urlparse(Stub.seen[-1][0]).query)["prompt"], ["deploy, memory.md. Evet"])
        # the words so far are cut to their last DICTATE_CONTEXT characters
        d.transcribe(b"RIFF", "audio/wav", "close", "x" * 50 + "y" * ar.DICTATE_CONTEXT)
        self.assertEqual(parse_qs(urlparse(Stub.seen[-1][0]).query)["prompt"],
                         ["deploy, memory.md. " + "y" * ar.DICTATE_CONTEXT])
        # all of a hold in one pass (nothing put in the box while speaking): empty is the note, as before
        self.assertEqual(d.transcribe(b"RIFF", "audio/wav", "whole"), {"note": ar.DICTATE_EMPTY})

    def test_a_server_that_is_down_and_not_set_up_to_start_is_a_note(self):
        self.tearDown()
        self.setUp()
        port = free_port()
        d = self.client(dictation_url="http://127.0.0.1:%d" % port)
        note = {"note": "Voice to Text is not running at http://127.0.0.1:%d. Start it, then hold Space again." % port}
        self.assertEqual(d.ready(), note)
        # found not running: the next holds get the same note without asking again, for DICTATE_RECHECK s
        calls, real_up = [], ar.Dictation.__dict__["up"]
        ar.Dictation.up = staticmethod(lambda *a, **k: calls.append(a) or False)
        self.addCleanup(setattr, ar.Dictation, "up", real_up)
        self.assertEqual((d.ready(), d.transcribe(b"x", "audio/wav")), (note, note))
        self.assertEqual(calls, [])
        d.down_until -= ar.DICTATE_RECHECK
        self.assertEqual(d.ready(), note)
        self.assertEqual(len(calls), 1)  # asked again once the time is up
        ar.Dictation.up = real_up
        d = self.client(dictation_app="C:\\made-up\\launcher.pyw")
        n = d.ready()
        self.assertEqual(n["link"], {"text": "Open Voice to Text", "uri": ar.APP_LINK})
        self.assertIn(n["link"]["text"], n["note"])  # the words drawn as the link stand in the note

    def test_a_server_that_is_down_is_started_once_and_waited_for(self):
        port, started, srv = free_port(), [], []
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.addCleanup(shutil.rmtree, d, True)
        script = os.path.join(d, "server.py")
        open(script, "w").close()

        def start(path):  # stands in for start_hidden: the stand-in server comes up a moment later
            started.append(path)
            threading.Timer(0.6, lambda: srv.append(serve(port))).start()
        d = ar.Dictation({"dictation_url": "http://127.0.0.1:%d" % port, "dictation_server": script,
                          "dictation_terms": []}.get, start)
        try:
            self.assertEqual(d.ready(), {"starting": True})
            self.assertEqual(d.ready(), {"starting": True})  # a second hold meanwhile starts nothing more
            self.assertEqual(started, [script])
            self.assertEqual(d.wait(), {"up": True})
            self.assertEqual(d.transcribe(b"x", "audio/wav"), {"text": "merhaba deploy"})
            self.assertNotIn("prompt=", Stub.seen[-1][0])  # an empty term list sends no prompt
        finally:
            for k in srv:
                k.shutdown()
                k.server_close()

    def test_a_server_that_never_comes_up_ends_in_a_note(self):
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.addCleanup(shutil.rmtree, d, True)
        script = os.path.join(d, "server.py")
        open(script, "w").close()
        d = ar.Dictation({"dictation_url": "http://127.0.0.1:%d" % free_port(), "dictation_server": script}.get,
                         lambda path: None)
        self.assertEqual(d.ready(), {"starting": True})
        d.started -= ar.DICTATE_START_WAIT - 0.5  # as if it had been starting for nearly the whole wait
        self.assertEqual(d.wait(), {"note": ar.DICTATE_NOT_STARTED})

    def test_open_settings_opens_no_other_address(self):
        for uri in ("ms-settings:windowsupdate", "https://example.com", "C:\\Windows\\notepad.exe", "", ar.APP_LINK):
            self.assertFalse(ar.open_settings(uri))  # the app link only with a "dictation_app" set


class Pins(unittest.TestCase):
    """The pinned replies: per session, in pin order, PIN_MAX at most, kept with their own text."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.file = os.path.join(self.dir, "sub", "reply-pins.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_add_in_pin_order_and_already(self):
        p = ar.Pins(self.file)
        self.assertEqual(p.add("A", "m1", 10, "First reply.", now=100), "added")
        self.assertEqual(p.add("A", "m2", 20, "Second reply.", now=200), "added")
        self.assertEqual(p.add("A", "m1", 10, "First reply.", now=300), "already")
        self.assertEqual(p.add("A", "m3", 30, "   ", now=300), "empty")
        self.assertEqual([x["id"] for x in p.get("A")], ["m1", "m2"])
        self.assertEqual(p.get("B"), [])

    def test_the_limit_refuses_then_swap_drops_the_oldest(self):
        p = ar.Pins(self.file)
        for k in range(ar.PIN_MAX):
            self.assertEqual(p.add("A", "m%d" % k, k, "Reply %d." % k, now=k), "added")
        self.assertEqual(p.add("A", "m9", 9, "The ninth.", now=50), "full")
        self.assertEqual(len(p.get("A")), ar.PIN_MAX)  # refused: nothing changed
        self.assertNotIn("m9", [x["id"] for x in ar.Pins(self.file).get("A")])
        self.assertEqual(p.swap("A", "m9", 9, "The ninth.", now=60), "added")
        ids = [x["id"] for x in ar.Pins(self.file).get("A")]
        self.assertEqual(len(ids), ar.PIN_MAX)
        self.assertEqual(ids[0], "m1")  # m0, pinned first, went
        self.assertEqual(ids[-1], "m9")
        self.assertEqual(p.add("B", "x", 1, "Another session's.", now=1), "added")  # the limit is per session

    def test_swap_of_a_pinned_reply_drops_nothing(self):
        p = ar.Pins(self.file)
        for k in range(ar.PIN_MAX):
            p.add("A", "m%d" % k, k, "Reply %d." % k, now=k)
        self.assertEqual(p.swap("A", "m3", 3, "Reply 3.", now=99), "already")
        self.assertEqual(len(p.get("A")), ar.PIN_MAX)

    def test_kept_across_restarts_and_removed(self):
        p = ar.Pins(self.file)
        p.add("A", "m1", 10, "Kept **reply**.", now=100)
        p.add("closed", "m5", 50, "A closed session's pin.", now=100)
        again = ar.Pins(self.file)
        self.assertEqual(again.get("A"), [{"id": "m1", "at": 10, "text": "Kept **reply**.", "pinned": 100}])
        self.assertEqual(len(again.get("closed")), 1)  # kept for when it opens again
        self.assertTrue(again.remove("A", "m1"))
        self.assertFalse(again.remove("A", "m1"))
        self.assertEqual(ar.Pins(self.file).get("A"), [])
        self.assertEqual(len(ar.Pins(self.file).get("closed")), 1)

    def test_a_broken_file_starts_empty(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write('{"A": [{"id": "m1"}, "x", {"id": "m2", "text": "ok"}], "B": "nope"')
        self.assertEqual(ar.Pins(self.file).data, {})
        with open(self.file, "w") as f:
            f.write('{"A": [{"id": "m1"}, "x", {"id": "m2", "text": "ok"}], "B": "nope"}')
        self.assertEqual([x["id"] for x in ar.Pins(self.file).get("A")], ["m2"])

    def test_survives_the_transcript_growing_and_shrinking(self):
        path = os.path.join(self.dir, "t.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for o in (user("one", 1), part("m1", text("## Plan\nShip on **Thursday**."), "end_turn", 2)):
                f.write(json.dumps(o) + "\n")
        t = ar.Transcript(path, typed)
        t.read()
        r = t.replies()[0]
        p = ar.Pins(self.file)
        p.add("A", r["id"], r["at"], r["text"])
        with open(path, "a", encoding="utf-8") as f:  # a newer prompt and reply: m1 is no longer a current reply
            for o in (user("two", 3), part("m2", text("Something else."), "end_turn", 4)):
                f.write(json.dumps(o) + "\n")
        t.read()
        self.assertEqual([x["id"] for x in t.replies()], ["m2"])
        with open(path, "w", encoding="utf-8") as f:  # compacted: the file is shorter and read again
            f.write(json.dumps(user("summary", 5)) + "\n")
        t.read()
        self.assertEqual(t.replies(), [])
        kept = ar.Pins(self.file).get("A")
        self.assertEqual([(x["id"], x["text"]) for x in kept], [("m1", "## Plan\nShip on **Thursday**.")])

    def test_a_pins_name_is_kept_with_it_and_an_empty_one_removes_it(self):
        p = ar.Pins(self.file)
        p.add("A", "m1", 10, "First reply.", now=100)
        p.add("A", "m1#1-2", 10, "First reply.", now=101, area="Part.")
        self.assertTrue(p.rename("A", "m1", "  Release   plan\n"))
        self.assertTrue(p.rename("A", "m1#1-2", "The part"))
        again = ar.Pins(self.file)  # after a restart
        self.assertEqual([x.get("name") for x in again.get("A")], ["Release plan", "The part"])
        self.assertTrue(again.rename("A", "m1", "   "))  # empty: the chip shows its time again
        self.assertNotIn("name", ar.Pins(self.file).get("A")[0])
        self.assertFalse(again.rename("A", "m9", "x"))  # no such pin
        self.assertFalse(again.rename("B", "m1", "x"))
        again.rename("A", "m1", "x" * 200)
        self.assertEqual(len(ar.Pins(self.file).get("A")[0]["name"]), ar.PIN_NAME_MAX)
        again.move("A", "m1#1-2", "m1#1-3", "Part grown.")  # a framed part grown by a drag keeps its name
        self.assertEqual(ar.Pins(self.file).get("A")[1]["name"], "The part")

    def test_a_bad_name_in_the_file_is_dropped(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write('{"A": [{"id": "m1", "text": "ok", "name": 5}, {"id": "m2", "text": "ok", "name": " Two "}]}')
        self.assertEqual([x.get("name") for x in ar.Pins(self.file).get("A")], [None, "Two"])

    def test_label(self):
        self.assertEqual(ar.pin_label("## Plan for the **yearly** plan release next week\nmore"), "Plan for the yearly plan…")
        self.assertEqual(ar.pin_label("\n\n- `cut` it"), "cut it")
        self.assertEqual(ar.pin_label("See [the docs](https://x.y) now."), "See the docs now.")
        self.assertEqual(ar.pin_label("Averyveryveryveryveryverylongwordthatgoesonandon"), "Averyveryveryveryveryverylongwor…")
        self.assertEqual(ar.pin_label("  "), "Reply")


def follow():
    """front_session() and what it reads (shown_name, tab_session, CLAUDE_TITLE), taken out of agent-panel.pyw by ast."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("shown_name", "tab_session", "front_session")]
    keep += [n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "CLAUDE_TITLE" for t in n.targets)]
    ns = {"re": re}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    return ns["front_session"]


class Follow(unittest.TestCase):
    """Which session's terminal came to the front, for the reply window to show. Windows are made-up numbers:
    10 holds session a alone, 20 holds b and c as two tabs, 30 is the panel's own (the reply window), 40 is any
    other program."""

    def setUp(self):
        self.f = follow()
        self.s = [{"id": "a", "status": "idle", "pid": 1, "name": "alpha"},
                  {"id": "b", "status": "busy", "pid": 2, "name": "beta"},
                  {"id": "c", "status": "idle", "pid": 3, "name": "gamma"},
                  {"id": "h", "status": "idle", "pid": 4, "name": "headless", "headless": True},
                  {"id": "z", "status": None, "pid": 5, "name": "closed"}]
        self.win = {1: 10, 2: 20, 3: 20, 4: 50, 5: 60}

    def go(self, front, before=None):
        s = self.f(front, before, self.s, lambda o: self.win.get(o.get("pid")), lambda h: h == 30)
        return s and s["id"]

    def test_a_lone_session_terminal(self):
        self.assertEqual(self.go((10, "✳ alpha")), "a")
        self.assertEqual(self.go((10, "⠂ some other title")), "a")  # its only session, whatever it is titled

    def test_a_shell_tab_in_its_window_is_not_followed(self):
        self.assertIsNone(self.go((10, "Windows PowerShell")))

    def test_a_shared_terminal_follows_the_tab_in_view(self):
        self.assertEqual(self.go((20, "✳ beta")), "b")
        self.assertEqual(self.go((20, "✳ gamma"), (20, "beta")), "c")  # another tab of the same window
        self.assertIsNone(self.go((20, "✳ delta")))  # no listed session shows there: never a guess

    def test_only_a_change_counts(self):
        self.assertIsNone(self.go((10, "⠐ alpha"), (10, "alpha")))  # the spinner glyph turned
        self.assertEqual(self.go((10, "✳ alpha"), (30, "Field Agents Reply")), "a")  # back from the reply window

    def test_own_windows_and_other_programs_leave_it(self):
        self.assertIsNone(self.go((30, "✳ alpha")))  # the panel, the strip, the reply window
        self.assertIsNone(self.go((40, "✳ alpha")))  # not a session's terminal
        self.assertIsNone(self.go((50, "✳ headless")))  # a headless run
        self.assertIsNone(self.go((60, "✳ closed")))  # a closed session
        self.assertIsNone(self.go(None))
        self.assertIsNone(self.go((0, "")))


class SendFront(unittest.TestCase):
    """front_state(): whether Send to Session may type into the session's terminal (10) and the user sees it come
    up: the window in front, nothing over it, a Claude Code tab, its own tab when the window holds several."""

    def setUp(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "front_state"]
        keep += [n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "CLAUDE_TITLE" for t in n.targets)]
        ns = {"re": re}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        self.f = ns["front_state"]

    def test_in_front_and_on_top(self):
        self.assertEqual(self.f(10, 10, 10, "✳ alpha", "alpha", False), "")
        self.assertEqual(self.f(10, 10, 10, "✳ alpha", "alpha", True), "")

    def test_the_foreground_covered_by_another_window_is_not_enough(self):
        self.assertEqual(self.f(10, 10, 40, "✳ alpha", "alpha", False), "another window covers it")

    def test_not_in_front(self):
        self.assertEqual(self.f(10, 30, 10, "✳ alpha", "alpha", False), "it is not the window in front")

    def test_tabs(self):
        self.assertEqual(self.f(10, 10, 10, "✳ beta", "alpha", True), "another tab is showing")
        self.assertEqual(self.f(10, 10, 10, "✳ beta", "alpha", False), "")  # its only session, whatever its title
        self.assertEqual(self.f(10, 10, 10, "Windows PowerShell", "alpha", False), "it shows no Claude Code tab")


class Links(unittest.TestCase):
    """open_link(), link_target(), link_path(), existing_paths(): what a click on a link in a reply opens. Nothing is
    opened: the open call and the foreground grant are stand-ins; the files are made up in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.sub = os.path.join(self.dir, "a b")
        os.makedirs(self.sub)
        self.shot = os.path.join(self.sub, "shot 1.png")
        self.tool = os.path.join(self.sub, "run.cmd")
        for p in (self.shot, self.tool):
            open(p, "w").close()
        self.opened, self.shown = [], []

    def tearDown(self):
        shutil.rmtree(self.dir)

    def url(self, path):
        return "file:///" + path.replace("\\", "/").replace(" ", "%20")

    def go(self, url, base=None):
        return ar.open_link(url, base, startfile=self.opened.append, front=lambda: None)

    def test_decoding(self):
        self.assertEqual(ar.link_path("file:///C:/Users/x/a%20b/shot%231.png"), "C:\\Users\\x\\a b\\shot#1.png")
        self.assertEqual(ar.link_path("file://localhost/D:/q"), "D:\\q")
        self.assertEqual(ar.link_path("file:////C:/x"), "C:\\x")
        self.assertEqual(ar.link_path("file://server/share/d%20x"), "\\\\server\\share\\d x")
        self.assertEqual(ar.link_path("C:/Users/x"), "C:\\Users\\x")
        self.assertEqual(ar.link_path("C:\\Users\\x"), "C:\\Users\\x")
        for no in ("https://ex.com", "./memory.md", "memory.md", "C:", "\\\\server", "", None, "file:///etc/passwd"):
            self.assertIsNone(ar.link_path(no), no)

    def test_a_web_address_goes_to_the_browser(self):
        self.assertEqual(self.go("https://ex.com/a?b=1"), {"ok": True})
        self.assertEqual(self.opened, ["https://ex.com/a?b=1"])

    def test_a_file_link_with_escapes_opens_the_file_and_a_folder_opens_too(self):
        self.assertEqual(self.go(self.url(self.shot)), {"ok": True})
        self.assertEqual(self.go(self.url(self.sub) + "/"), {"ok": True})
        self.assertEqual(self.go(self.shot), {"ok": True})  # a Windows path as written
        self.assertEqual([os.path.normcase(p.rstrip("\\")) for p in self.opened],
                         [os.path.normcase(self.shot), os.path.normcase(self.sub), os.path.normcase(self.shot)])
        self.assertEqual(self.shown, [])

    def test_a_missing_file_is_a_note_naming_it_and_opens_nothing(self):
        gone = os.path.join(self.sub, "gone.png")
        self.assertEqual(self.go(self.url(gone)), {"note": "File not found: " + gone, "missing": gone})
        nope = os.path.join(self.dir, "nope", "x.txt")
        self.assertEqual(self.go(nope)["note"], "File not found: " + nope)
        self.assertEqual(self.go("plan/m9.md#steps", self.dir)["note"], "File not found: " + os.path.join(self.dir, "plan", "m9.md"))
        self.assertEqual(self.opened, [])

    def test_the_heads_folder_as_shown_opens_in_explorer(self):
        # the head's line hands where_of() as written: spaces kept, a folder named like a script still opened
        odd = os.path.join(self.dir, "game club", "app.py")
        os.makedirs(odd)
        self.assertEqual(self.go(odd), {"ok": True})
        self.assertEqual(self.go(odd + "\\"), {"ok": True})
        self.assertEqual([os.path.normcase(p.rstrip("\\")) for p in self.opened], [os.path.normcase(odd)] * 2)
        self.assertEqual(self.shown, [])
        self.assertEqual(self.go(os.path.join(self.dir, "moved away"))["note"], "File not found: " + os.path.join(self.dir, "moved away"))
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(ar.link_path(r"\\wsl.localhost\Ubuntu\home\x"), r"\\wsl.localhost\Ubuntu\home\x")

    def test_a_program_or_script_is_a_note_and_never_opened(self):
        for name in ("run.cmd", "go.exe", "x.bat", "s.ps1", "app.js", "s.vbs", "a.lnk", "t.py"):
            open(os.path.join(self.sub, name), "w").close()
            self.assertEqual(self.go(self.url(os.path.join(self.sub, name))), {"note": ar.LINK_PROGRAM}, name)
            self.assertEqual(self.go("a b/" + name, self.dir), {"note": ar.LINK_PROGRAM}, name)
        self.assertEqual(self.opened, [])

    def test_anything_else_is_a_note(self):
        self.assertEqual(self.go("./memory.md"), {"note": ar.LINK_NO_FOLDER})  # no session folder known
        for other in ("javascript:alert(1)", "mailto:a@b.c", "vscode://file/x", "slack:open"):
            self.assertEqual(self.go(other, self.dir), {"note": ar.LINK_UNKNOWN}, other)
        self.assertEqual(self.go("#step-4", self.dir), {"note": ar.LINK_ANCHOR})
        self.assertEqual(self.opened, [])

    def test_a_relative_path_opens_in_the_sessions_folder(self):
        plan = os.path.join(self.dir, "plan")
        os.makedirs(plan)
        md = os.path.join(plan, "step 3 plan.md")
        open(md, "w").close()
        for link in ("plan/step%203%20plan.md", "./plan/step 3 plan.md", "plan\\step 3 plan.md",
                     "plan/step%203%20plan.md#step-4", "plan/step%203%20plan.md?x=1",
                     "plan/./sub/../step%203%20plan.md"):
            self.assertEqual(self.go(link, self.dir), {"ok": True}, link)
        self.assertEqual(self.go("plan", self.dir), {"ok": True})  # a folder opens the folder
        self.assertEqual(self.go("plan/", self.dir + "\\"), {"ok": True})
        self.assertEqual([os.path.normcase(p) for p in self.opened], [os.path.normcase(md)] * 6 + [os.path.normcase(plan)] * 2)

    def test_a_line_or_heading_after_a_path_still_opens_the_file(self):
        open(os.path.join(self.dir, "README.md"), "w").close()
        self.assertEqual(self.go("README.md:12", self.dir), {"ok": True})
        self.assertEqual(self.go(os.path.join(self.dir, "README.md") + "#usage"), {"ok": True})
        self.assertEqual(self.go(self.url(self.shot) + "#x"), {"ok": True})
        self.assertEqual(len(self.opened), 3)

    def test_a_path_leading_out_of_the_folder_is_refused(self):
        inner = os.path.join(self.dir, "proj")
        os.makedirs(inner)
        for link in ("../a b/shot%201.png", "plan/../../a b", "..\\a b", self.shot.replace("a b", "proj\\..\\..\\x\\..\\a b")):
            self.assertEqual(self.go(link, inner), {"note": ar.LINK_OUTSIDE}, link)
        self.assertEqual(self.go(os.path.join(inner, "..", "a b")), {"note": ar.LINK_OUTSIDE})  # no folder known
        # an absolute path written whole, without .., is the reply's own: it opens where it is
        self.assertEqual(self.go(self.shot, inner), {"ok": True})
        self.assertEqual(self.go(os.path.join(inner, "..", "proj"), inner), {"ok": True})  # .. that stays inside
        self.assertEqual(len(self.opened), 2)

    def test_a_linux_path_maps_into_the_sessions_wsl_distro(self):
        base = r"\\wsl.localhost\FakeDistro\home\user\project"
        t = ar.link_target
        self.assertEqual(t("plan/step-3.md", base), ("path", base + r"\plan\step-3.md"))
        self.assertEqual(t("/home/user/project/plan/step-4.md#approvals", base),
                         ("path", r"\\wsl.localhost\FakeDistro\home\user\project\plan\step-4.md"))
        self.assertEqual(t("file:///home/user/notes%20x.md", base), ("path", r"\\wsl.localhost\FakeDistro\home\user\notes x.md"))
        self.assertEqual(t("file://localhost/etc/hosts", base), ("path", r"\\wsl.localhost\FakeDistro\etc\hosts"))
        self.assertEqual(t("/mnt/c/Users/x.md", r"\\wsl$\Other\srv"), ("path", r"\\wsl$\Other\mnt\c\Users\x.md"))
        self.assertEqual(t("../../../../etc/passwd", base), ("note", ar.LINK_OUTSIDE))
        self.assertEqual(t("/home/user/project/../../../etc/passwd", base), ("note", ar.LINK_OUTSIDE))
        self.assertEqual(t("/home/user/x.md", r"C:\work"), ("note", ar.LINK_LINUX))  # a Windows session
        self.assertEqual(t("/home/user/x.md"), ("note", ar.LINK_LINUX))
        # the file looked for and not found is named, in the Windows form that was tried
        r = self.go("plan/gone.md", base)
        self.assertEqual(r["note"], "File not found: " + base + r"\plan\gone.md")

    def test_a_failed_open_is_a_note(self):
        def boom(_):
            raise OSError("no handler")
        self.assertEqual(ar.open_link(self.shot, startfile=boom, front=lambda: None), {"note": ar.LINK_FAILED})

    def test_only_paths_that_exist_are_named(self):
        fwd = self.shot.replace("\\", "/")
        got = ar.existing_paths([self.shot, fwd, os.path.join(self.dir, "gone.txt"), "C:", "https://ex.com", 5, None])
        self.assertEqual(got, [self.shot, fwd])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AreaRules(unittest.TestCase):
    """The area: a drag that starts anywhere (text too) draws a rectangle, a double or triple click selects text; the
    rectangle spans the press and the pointer; the copy takes the blocks touched as Claude wrote them."""
    md = None

    @classmethod
    def setUpClass(cls):
        cls.md = node_markdown()

    def test_a_press_anywhere_starts_the_area_but_controls_scroll_bars_and_code(self):
        # text or blank space alike (a pointerdown's detail is 0): a rectangle; a control, a scroll bar, another
        # button, a code block's text: their own; the second and third press of a double or triple click outside code
        # a rectangle too (pywebview's style selects nothing there; measured 2026-12-06: such a press right after
        # the click that opened a box copied nothing and left the older clipboard)
        self.assertEqual(self.md["areaPress"], ["area", "area", "", "", "", "area", "area", ""])

    def test_a_drag_from_code_text_draws_the_area_once_it_leaves_the_block(self):
        # asked 2026-12-13: the selection stays inside the code block; past its top or bottom the area takes over
        self.assertEqual(self.md["codeLeft"], [True, False, False, False, True])

    def test_only_a_code_lines_characters_are_its_text(self):
        # asked 2026-12-13: a press on the indent or the room right of a line draws the area; from the first to the
        # last character (spaces between words too) it selects
        self.assertEqual(self.md["codeInk"], [False, True, True, True, False, False, False, False])

    def test_the_rectangle_while_it_is_drawn(self):
        r = self.md["areaRect"]
        self.assertEqual(r["draw"], {"x": 50, "y": 60, "w": 120, "h": 80})
        self.assertEqual(r["drawBack"], {"x": 20, "y": 20, "w": 30, "h": 40})  # drawn up and left of the press
        self.assertEqual(r["clamp"], {"x": 100, "y": 100, "w": 700, "h": 900})  # never past the replies
        self.assertEqual(r["out"], {"x": 0, "y": 0, "w": 100, "h": 100})

    def test_every_block_knows_its_lines(self):
        self.assertEqual(self.md["areaSpans"], [["p", 0, 0], ["table", 2, 4], ["li", 6, 6], ["li", 7, 8], ["code", 10, 12],
                                                ["hr", 14, 14], ["p", 16, 16]])

    def test_an_area_answer_key_names_one_replys_blocks(self):
        self.assertEqual(self.md["areaKeys"], ["m1#1-4", {"rid": "m1", "a": 1, "b": 4}, {"rid": "a#b", "a": 12, "b": 30},
                                               None, None, None])

    def test_two_areas_never_overlap_a_new_one_takes_in_what_it_touches(self):
        m = self.md["areaMerge"]
        self.assertEqual(m["fresh"], {"key": "m1#2-3", "a": 2, "b": 3, "from": []})
        self.assertEqual(m["over"]["key"], "m1#1-4")  # inside an answered area: that area, its answer kept
        self.assertEqual((m["over"]["from"], m["extend"]["key"], m["extend"]["from"]), (["m1#1-4"], "m1#1-6", ["m1#1-4"]))
        # the grown range takes in what it then touches; one not touched stays apart
        self.assertEqual((m["chain"]["key"], m["chain"]["from"]), ("m1#1-6", ["m1#1-2", "m1#5-6"]))
        self.assertEqual(m["apart"]["key"], "m1#3-4")  # another reply's area is never taken in
        self.assertEqual(m["ownPara"]["from"], [])  # a paragraph's own answer is never taken into an area

    def test_a_block_or_row_pinned_from_its_own_box(self):
        self.assertEqual(self.md["partOf"], [{"rid": "m1", "a": 3, "b": 3, "one": True}, {"rid": "m1", "a": 2, "b": 5, "one": False},
                                             {"rid": "m1", "n": 4, "a": 2, "b": 2, "many": False},
                                             {"rid": "m1", "n": 4, "a": 2, "b": 3, "many": True}, None, None])
        self.assertEqual(self.md["ownPart"], [True, True, False, False, False, False])
        self.assertEqual(self.md["ownScope"], [{"rid": "m1", "a": 3, "b": 3}, None, {"rid": "m1#4", "a": 2, "b": 2}, None, None])
        m = self.md["ownMerge"]
        # a drag over a pinned block takes its pin into the grown area (and the areas the run then touches)
        self.assertEqual((m["block"]["key"], m["block"]["from"]), ("m1#2-6", ["m1#3", "m1#5-6"]))
        self.assertEqual((m["alone"]["key"], m["alone"]["from"]), ("m1#3-3", ["m1#3"]))  # areaSync() keeps it the block's own
        self.assertEqual((m["row"]["key"], m["row"]["from"]), ("m1#4.1-3", ["m1#4.2"]))

    def test_an_area_answer_goes_after_its_last_blocks_own_answer(self):
        self.assertEqual(self.md["areaSend"], [["m1#0", 0], ["m1#4", 6], ["m1#1-4", 6]])

    def test_copy_takes_the_blocks_as_claude_wrote_them(self):
        m = self.md["areaMd"]
        # blocks side by side: one stretch of the reply, so a table, a link, list items and a code fence stay intact
        self.assertEqual(m["run"], "| a | b |\n|---|--:|\n| [x](https://ex.com) | 2 |\n\n1. one\n2. two\n   more\n\n"
                                   "```js\nconst a = 1;\n```")
        self.assertEqual(m["gap"], "Intro.\n\n```js\nconst a = 1;\n```")  # pieces apart: a blank line between
        # two replies, each in its own order (picks given out of order), a blank line between them, CRLF as LF
        self.assertEqual(m["two"], "---\n\nEnd.\n\n## Two\n\nSecond reply.\n\n> quoted\n> on")
        self.assertEqual(m["unclosed"], "```\nnever closed\nstill code")
        self.assertEqual(m["none"], "")
        self.assertEqual(m["empty"], "")

    def test_the_areas_copy_takes_every_answer_inside_its_frame(self):
        c = self.md["areaClip"]
        md = "## Plan\n\n1. one\n2. two\n   more"
        # the blocks' own answer first, the area's last, a smaller area inside after its own last block, lines counted
        # in the copied text; outside ones left out
        self.assertEqual(c["area"], {"text": md, "answers": [
            {"key": "m1#1-2", "passage": "## Plan\n\n1. one", "text": "x", "files": [], "line": 2},
            {"key": "m1#3", "passage": "2. two\n   more", "text": "own", "files": [], "line": 4},
            {"key": "m1#1-3", "passage": md, "text": "Onaylıyorum", "files": [], "line": 4}], "lost": []})
        self.assertEqual(c["bare"], {"text": md, "answers": [], "lost": []})
        self.assertEqual(c["para"], {"text": "After.", "answers": [{"key": "m1#4", "passage": "After.", "text": "ok", "files": [], "line": 0}], "lost": []})
        self.assertEqual(c["one"], {"text": "1. one", "answers": [{"key": "m1#2-2", "passage": "1. one", "text": "yes", "files": [], "line": 0}], "lost": []})
        self.assertIsNone(c["gone"])
        self.assertIsNone(c["none"])

    def test_an_area_over_a_table_takes_its_rows_answers(self):
        # asked 2026-12-13: an area over a table with typed row answers copied only the area's own answer
        c = self.md["areaRows"]
        table = "| Option | Risk |\n|---|---|\n| First | a |\n| No gaps | b |\n| All | c |"
        self.assertEqual(c["area"]["text"], "Pick one:\n\n" + table)
        self.assertEqual([(a["key"], a["text"], a["line"]) for a in c["area"]["answers"]],
                         [("m1#1.1", "r1", 4), ("m1#1.2", "r2", 5), ("m1#1.2-3", "r23", 6), ("m1#1", "own", 6), ("m1#0-1", "all", 6)])
        self.assertEqual(c["area"]["lost"], [])
        self.assertEqual([(a["key"], a["line"]) for a in c["table"]["answers"]], [("m1#1.3", 4), ("m1#1", 4)])
        # two replies: each run with its answers, lines counted in the joined text
        self.assertEqual(c["picks"]["text"], "More.\n\nPick one:\n\n" + table)
        self.assertEqual([(a["key"], a["line"]) for a in c["picks"]["answers"]], [("m0#1", 0), ("m1#0", 2), ("m1#1.1", 6)])
        self.assertEqual(c["within"], [True, True, False, True, False, False, False, True])
        self.assertEqual(c["leftOut"], ["m1#1.1", "m1#1.2", "m1#1.2-3", "m1#1"])

    def test_the_area_copy_of_a_table_places_each_row_answer(self):
        # the page's list through agent-reply.py area_copy(): every answer present, the quoted table whole, row answers
        # after its last line in row order, then the table's own, then the area's
        c = self.md["areaRows"]["area"]
        rows = [(a["line"], a["passage"], a["text"], ar.span_of(a["key"].rpartition("#")[2])) for a in c["answers"]]
        out = ar.area_copy(c["text"], rows)
        for w in ("r1", "r2", "r23", "own", "all"):
            self.assertIn(w, out)
        self.assertIn("> | All | c |\n\nMy answer to row", out)
        self.assertLess(out.index(": r1"), out.index(": r2"))
        self.assertLess(out.index(": r23"), out.index(": own"))
        self.assertLess(out.index(": own"), out.index(": all"))


import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)

# The real page in headless Edge (no window): agent-reply.html with a stand-in for agent-panel.pyw's API before its
# script (paths() says which paths exist, link() records the address and answers "File not found" for one), and a
# test after it that shows a reply, waits for the paths, clicks links and a paragraph and writes what it saw.
PAGE_STUB = r"""<script>
window.T = {links: [], asked: [], tabs: [], folds: 0};
const T_API = {
  paths(ps) { T.asked.push(ps); return Promise.resolve(ps.filter(p => /shot|plain/.test(p))); },
  link(u, sid) { T.links.push(u); (T.linkSids = T.linkSids || []).push(sid); return Promise.resolve(/gone/.test(u) ? {note: "File not found"} : {ok: true}); },
  tab(sid) { T.tabs.push(sid); return Promise.resolve(null); },
  fold() { T.folds++; return Promise.resolve(null); },
  send(sid, list) { (T.sends = T.sends || []).push([sid, list]); return Promise.resolve({t: "Pasted", err: false}); },
  copy(sid, list, own) { (T.copies = T.copies || []).push(own ? [sid, list, own] : [sid, list]); return Promise.resolve(true); },
  copy_code(text) { (T.codes = T.codes || []).push(text); return Promise.resolve(T.codeOk !== false); },
  copy_area(text) { (T.area = T.area || []).push(text); return Promise.resolve(text); },
  draft(sid, key, passage, text) { (T.drafts = T.drafts || []).push([sid, key, passage, text]); return Promise.resolve(null); },
};
window.pywebview = {api: new Proxy(T_API, {get: (t, k) => k in t ? t[k] : () => Promise.resolve(null)})};
</script>
"""
PAGE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "See [the shot](file:///C:/x/a%20b/shot.png) or file:///C:/x/a%20b/shot.png.\n\n" +
    "Path `C:\\x\\a b\\shot.png`, C:\\x\\plain.txt and C:\\x\\missing.txt.\n\n- an item [gone](file:///C:/x/gone.png)\n- the plan [Step 4](plan/step-4.md#approvals)\n\n" +
    "| file |\n|---|\n| [cell](file:///C:/x/a%20b/shot.png) |";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "",
    pins: [{id: "p1", label: "pinned", when: "09:00", text: "Pinned [old](file:///C:/x/shot-old.png) and `C:\\x\\plain.txt`"}]});
  await later(50);
  const o = {};
  const links = () => [...document.querySelectorAll("#replies a.lnk")].map(a => [a.textContent, a.dataset.url, a.closest("td, .li") ? a.closest("td, .li").tagName + (a.closest(".li") ? ".li" : "") : ""]);
  o.links = links();
  o.cands = document.querySelectorAll("#replies span.cand").length;
  o.asked = T.asked;
  const boxes = () => document.querySelectorAll("#replies .ansrow").length;
  for (const a of document.querySelectorAll("#replies a.lnk")) a.click();
  await later(50);
  o.opened = T.links.slice();
  o.sids = T.linkSids.slice();
  o.boxesAfterLinks = boxes();
  o.note = [...document.querySelectorAll("#replies .lnote")].map(n => [n.textContent, n.previousElementSibling.textContent]);
  document.querySelector("#replies .lnote").click();
  await later(20);
  o.boxesAfterNote = boxes();
  document.querySelector("#replies .para").click();
  await later(20);
  o.boxesAfterPara = boxes();
  // no spell check in any answer box (a paragraph's here; an area's box is the same boxHtml())
  o.spell = [...document.querySelectorAll(".ans")].map(t => [t.spellcheck, t.getAttribute("autocorrect"), t.getAttribute("autocapitalize")]);
  o.spellArea = boxHtml("area").includes('spellcheck="false"');
  document.activeElement.blur();  // the box opened has the keyboard: nothing is redrawn until it is left
  showView("p1");
  await later(50);
  o.pinned = links();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# What pywebview's customize.js does once the page has loaded when a window is created with text_select=False (its
# default, and the reply window's): a <style> with this rule appended to <head>. Headless Edge alone never adds it,
# so a page that selects text there may select nothing in the real window (2026-12-02: a code block's text).
PYWEBVIEW_CSS = "body {-webkit-user-select: none; -khtml-user-select: none; -ms-user-select: none; user-select: none; cursor: default;}"
PYWEBVIEW_STYLE = ("<script>{const css = document.createElement('style'); css.innerHTML = %s; "
                   "document.head.appendChild(css);}</script>" % json.dumps(PYWEBVIEW_CSS))


def page_html(test=PAGE_TEST, pywebview=False):
    """The reply page with the stub panel before its script and the test after it; with pywebview, its style too."""
    with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
        page = f.read()
    at = page.index("<script>")
    page = page[:at] + PAGE_STUB + page[at:]
    at = page.rindex("</body>")
    return page[:at] + (PYWEBVIEW_STYLE if pywebview else "") + test + page[at:]


def contrast(x, y):
    """WCAG contrast of two computed colours (`rgb(r, g, b)`)."""
    def lum(c):
        v = [int(n) / 255 for n in re.findall(r"\d+", c)[:3]]
        v = [n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4 for n in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    a, b = sorted((lum(x), lum(y)))
    return (b + 0.05) / (a + 0.05)


def page_run(test=PAGE_TEST, size="800,600", budget=3000, flags=(), pywebview=False):
    page = page_html(test, pywebview)
    d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        import subprocess
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", *SAFE_FLAGS,
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=%d" % budget, "--dump-dom",
                            "--window-size=" + size, "--force-device-scale-factor=1", *flags,
                            "file:///" + path.replace("\\", "/")], capture_output=True, text=True, encoding="utf-8",
                           timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-2000:])
        import html
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Page(unittest.TestCase):
    """The links as the reply window draws them and what a click on one does, in the real page."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run()

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_links_show_their_text_and_only_paths_that_exist_become_links(self):
        u = "file:///C:/x/a%20b/shot.png"
        self.assertEqual(self.o["links"], [["the shot", u, ""], [u, u, ""], ["C:\\x\\a b\\shot.png", "C:\\x\\a b\\shot.png", ""],
                                           ["C:\\x\\plain.txt", "C:\\x\\plain.txt", ""],
                                           ["gone", "file:///C:/x/gone.png", "DIV.li"],
                                           ["Step 4", "plan/step-4.md#approvals", "DIV.li"], ["cell", u, "TD"]])
        self.assertEqual(self.o["cands"], 0)  # the missing path is plain text again
        self.assertEqual(sorted(self.o["asked"][0]), ["C:\\x\\a b\\shot.png", "C:\\x\\missing.txt", "C:\\x\\plain.txt"])

    def test_a_click_opens_through_the_panel_and_never_opens_an_answer_box(self):
        self.assertEqual(self.o["opened"], [l[1] for l in self.o["links"]])
        self.assertEqual(self.o["boxesAfterLinks"], 0)
        self.assertEqual(self.o["boxesAfterNote"], 0)
        self.assertEqual(self.o["boxesAfterPara"], 1)  # a click elsewhere in the paragraph still opens its box

    def test_a_click_hands_the_session_shown_so_a_relative_path_is_found_in_its_folder(self):
        self.assertEqual(self.o["sids"], ["s1"] * len(self.o["links"]))

    def test_answer_boxes_have_no_spell_check(self):
        self.assertEqual(self.o["spell"], [[False, "off", "off"]] * 2)  # the paragraph's box and the whole reply's
        self.assertTrue(self.o["spellArea"])

    def test_a_missing_file_shows_one_short_note_at_its_link(self):
        self.assertEqual(self.o["note"], [["File not found", "gone"]])

    def test_links_work_in_a_pinned_reply(self):
        self.assertEqual(self.o["pinned"], [["old", "file:///C:/x/shot-old.png", ""], ["C:\\x\\plain.txt", "C:\\x\\plain.txt", ""]])


# A bare web address in the real page (headless Edge): a link in bold, italics, a list item, a table cell, a heading,
# a quote and a pinned reply, its trailing punctuation left out, localhost with a port; none in inline code or a code
# block; a click on each goes through the panel's link() as every other link does, and opens no answer box.
AUTOLINK_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "Taslak: **http://127.0.0.1:5199/d6-screen.html**. Dil *https://ex.com/it*.\n\n" +
    "- item (https://ex.com/li),\n\n| site |\n|---|\n| **http://localhost:8080/t** |\n\n## See https://ex.com/h\n\n" +
    "> quoted https://ex.com/qt.\n\nCode `https://ex.com/code` here.\n\n```\nhttps://ex.com/block\n```";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "",
    pins: [{id: "p1", label: "pinned", when: "09:00", text: "Pinned **https://ex.com/pin**."}]});
  await later(50);
  const o = {};
  const all = () => [...document.querySelectorAll("a.lnk")].filter(a => !a.closest("#meta"));
  o.links = all().map(a => [a.textContent, a.dataset.url, a.parentElement.tagName]);
  o.inCode = document.querySelectorAll("code a, pre a").length;
  const boxes = () => document.querySelectorAll("#replies .ansrow").length;
  for (const a of all()) a.click();
  await later(50);
  o.opened = T.links.slice();
  o.boxes = boxes();
  o.cursor = [...new Set(all().map(a => getComputedStyle(a).cursor))];
  document.activeElement.blur();
  showView("p1");
  await later(50);
  o.pinned = all().map(a => [a.textContent, a.dataset.url, a.parentElement.tagName]);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class PageBareLinks(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AUTOLINK_TEST)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_every_bare_web_address_is_a_link_in_code_too(self):
        urls = [l[1] for l in self.o["links"]]
        self.assertEqual(sorted(urls), sorted(["http://127.0.0.1:5199/d6-screen.html", "https://ex.com/it", "https://ex.com/li",
                                               "http://localhost:8080/t", "https://ex.com/h", "https://ex.com/qt",
                                               "https://ex.com/code", "https://ex.com/block"]))
        self.assertTrue(all(l[0] == l[1] for l in self.o["links"]))  # the address shown whole, no punctuation in it
        self.assertIn(["http://127.0.0.1:5199/d6-screen.html", "http://127.0.0.1:5199/d6-screen.html", "B"], self.o["links"])
        self.assertEqual(self.o["inCode"], 2)  # the inline code's and the code block's
        self.assertEqual(self.o["pinned"], [["https://ex.com/pin", "https://ex.com/pin", "B"]])  # a pinned reply too

    def test_a_click_opens_through_the_panel_and_never_opens_an_answer_box(self):
        self.assertEqual(sorted(self.o["opened"]), sorted(l[1] for l in self.o["links"]))
        self.assertEqual(self.o["boxes"], 0)
        self.assertEqual(self.o["cursor"], ["pointer"])


# The area in the real page (headless Edge, events dispatched to the page, never to a window): a drag from the margin
# across two replies shows the rectangle and tints the blocks it touches while it lasts; let go, the rectangle and the
# tint go at once, the panel gets their markdown (once), and a quiet "Copied" shows at the blocks' corner for about a
# second (no Copy button, no corner handles); Esc while drawing drops the drag and copies nothing; one block alone
# opens its own box and no frame; a click on a paragraph still opens its box (the empty box the drag opened closes);
# a drag that starts on text draws the rectangle too (one paragraph: its own box, copied).
AREA_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R1 = "Intro line.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```js\nconst a = 1;\n```";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R1}, {id: "m2", when: "10:01", text: "Second reply.\n\nLast."}],
    answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const ev = (el, type, x, y, o) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    Object.assign({bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
      pointerType: "mouse", isPrimary: true, clientX: x, clientY: y}, o)));
  const drag = async (el, x0, y0, x1, y1, mid) => {
    ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    if (mid) mid();
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
    await later(30);
  };
  const box = s => document.querySelector(s).getBoundingClientRect();
  const tinted = () => [...document.querySelectorAll(".inarea")].map(e => e.closest(".reply").dataset.id + "#" + e.dataset.n);
  const o = {}, body = document.getElementById("body"), area = document.getElementById("area"), nt = document.getElementById("areaNote");
  o.button = !!document.getElementById("areaCopy");
  o.handles = area.children.length;
  const tbl = box("#replies .para.table"), second = [...document.querySelectorAll("#replies .reply")][1].querySelector(".para").getBoundingClientRect();
  await drag(body, box("#body").left + 4, tbl.top + 2, 300, second.top + 4, () => {
    o.during = {shown: !area.hidden, tinted: tinted(), copied: (T.area || []).length, note: !nt.hidden};
  });
  const els = ["m1#1", "m1#2", "m2#0"].map(k => document.querySelector(`.reply[data-id="${k.split("#")[0]}"] [data-n="${k.split("#")[1]}"]`).getBoundingClientRect());
  const top = Math.min(...els.map(q => q.top)), right = Math.max(...els.map(q => q.right)), nq = nt.getBoundingClientRect();
  o.released = {shown: !area.hidden, tinted: tinted(), boxes: document.querySelectorAll("#replies .ansrow").length, frames: document.querySelectorAll(".agroup").length,
    sel: getSelection().toString(), copied: (T.area || []).slice(),
    note: {shown: !nt.hidden, text: nt.textContent, button: nt.tagName === "BUTTON" || nt.classList.contains("b"),
      onEdge: Math.abs(nq.top + nq.height / 2 - (top - 4)) <= 1, atRight: nq.right <= right + 10 && nq.right >= right - 20}};
  await later(1200);
  o.noteGone = nt.hidden;
  // Esc while drawing: the drag is dropped, nothing copied
  const n1 = T.area.length;
  await drag(body, box("#body").left + 4, tbl.top + 2, 300, tbl.bottom, () =>
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true})));
  o.esc = [area.hidden, nt.hidden, tinted().length, T.area.length - n1, document.querySelectorAll("#replies .ansrow").length];
  // one block alone: its own box, no frame, still copied, no rectangle left
  await drag(body, box("#body").left + 4, tbl.top + 2, 300, tbl.bottom);
  o.lone = [document.activeElement.closest(".ansrow") && document.activeElement.closest(".ansrow").dataset.for, document.querySelectorAll(".agroup").length,
    area.hidden, tinted().length, T.area.slice(n1), !nt.hidden];
  // a click on the first paragraph: the empty box the drag opened closes, the paragraph's own box opens
  const p1 = document.querySelector("#replies .para"), q = p1.getBoundingClientRect();
  ev(p1, "pointerdown", q.left + 3, q.top + q.height / 2); document.activeElement.blur();  // what a real press does
  ev(p1, "pointerup", q.left + 3, q.top + q.height / 2); ev(p1, "click", q.left + 3, q.top + q.height / 2);
  await later(20);
  o.click = [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for);
  document.activeElement.blur();
  const t = document.querySelector("#replies .reply:nth-child(2) .para"), tq = t.getBoundingClientRect(), n0 = document.querySelectorAll("#replies .ansrow").length;
  const nCopies = T.area.length;
  await drag(t, tq.left + 2, tq.top + tq.height / 2, tq.left + 60, tq.top + tq.height / 2);
  o.textDrag = [area.hidden, [...document.querySelectorAll("#replies .ansrow")].length - n0, T.area.slice(nCopies),
    document.activeElement.closest(".ansrow") && document.activeElement.closest(".ansrow").dataset.for];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_TEST, budget=6000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_while_drawn_the_rectangle_shows_and_tints_what_it_touches(self):
        d = self.o["during"]
        self.assertTrue(d["shown"])
        self.assertEqual(d["tinted"], ["m1#1", "m1#2", "m2#0"])  # the table, the code block, the second reply's first
        self.assertEqual((d["copied"], d["note"]), (0, False))  # nothing copied before the release
        self.assertEqual(self.o["handles"], 0)  # no corner or edge handles

    def test_let_go_the_rectangle_and_the_tint_go_and_the_blocks_are_copied_once(self):
        d = self.o["released"]
        self.assertEqual((d["shown"], d["tinted"]), (False, []))
        self.assertEqual((d["boxes"], d["frames"], d["sel"]), (0, 0, ""))  # two replies: copied only, no box
        self.assertEqual(d["copied"], ["| a | b |\n|---|---|\n| 1 | 2 |\n\n```js\nconst a = 1;\n```\n\nSecond reply."])

    def test_a_quiet_copied_shows_at_the_corner_for_about_a_second(self):
        n = self.o["released"]["note"]
        self.assertEqual(n, {"shown": True, "text": "Copied", "button": False, "onEdge": True, "atRight": True})
        self.assertTrue(self.o["noteGone"])
        self.assertFalse(self.o["button"])

    def test_esc_while_drawing_drops_it_and_copies_nothing(self):
        self.assertEqual(self.o["esc"], [True, True, 0, 0, 0])

    def test_one_block_alone_opens_its_own_box_and_no_frame(self):
        self.assertEqual(self.o["lone"], ["m1#1", 0, True, 0, ["| a | b |\n|---|---|\n| 1 | 2 |"], True])

    def test_a_click_opens_its_box_and_a_drag_from_text_draws_the_area(self):
        self.assertEqual(self.o["click"], ["m1#0"])  # the empty box the drag opened closed; the clicked one opened
        # the rectangle gone on release, the paragraph's own box opened with the caret, its text copied
        self.assertEqual(self.o["textDrag"], [True, 1, ["Second reply."], "m2#0"])


# What a release copied stays tinted (headless Edge, events dispatched to the page): the blocks keep the drag's tint
# for AREA_TINT_MS 1.5 s, then fade over AREA_FADE_MS 300 ms; for one block (no frame), for several (the frame stays,
# the tint inside it fades) and across two replies (copied only). A new drag drops it at once. With reduced motion
# the tint goes after the same time, with no fade.
TINT_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "Intro.\n\n- one\n- two\n- three\n\n```js\nx\n```"},
    {id: "m2", when: "10:01", text: "Second reply."}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4;
  const B = (r, n) => document.querySelector(`.reply[data-id="${r}"] [data-n="${n}"]`).getBoundingClientRect();
  const drag = (y0, y1) => {
    ev(body, "pointerdown", left, y0); ev(body, "mousedown", left, y0);
    for (let k = 1; k <= 5; k++) ev(body, "pointermove", left + (400 - left) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(body, "pointerup", 400, y1); ev(body, "mouseup", 400, y1); ev(body, "click", 400, y1);
    return performance.now();
  };
  const ids = s => [...document.querySelectorAll(s)].map(e => e.closest(".reply").dataset.id + "#" + e.dataset.n);
  const st = () => ({copied: ids(".copied"), fading: ids(".fading"), inarea: document.querySelectorAll(".inarea").length,
    frames: document.querySelectorAll(".agroup").length});
  const el = (r, n) => document.querySelector(`.reply[data-id="${r}"] [data-n="${n}"]`);
  const bg = (r, n) => getComputedStyle(el(r, n)).backgroundColor;
  const o = {rest: bg("m1", 2)};
  const at = (t0, ms) => later(Math.max(0, ms - (performance.now() - t0)));
  // one block: its own box, no frame, tinted
  let t0 = drag(B("m1", 2).top + 4, B("m1", 2).top + 8);
  o.one = st(); o.oneBg = bg("m1", 2);
  await at(t0, 1000); o.one1 = st();
  await at(t0, 1600); o.one16 = st(); o.oneFade = getComputedStyle(el("m1", 2)).transitionDuration; o.one16Bg = bg("m1", 2);
  await at(t0, 2000); o.one20 = st(); o.oneAfter = bg("m1", 2);
  document.activeElement.blur();
  await later(30);
  // several blocks: one frame, every block in it tinted, the frame stays when the tint has gone
  t0 = drag(B("m1", 1).top + 4, B("m1", 4).top + 6);
  o.many = st();
  await at(t0, 1600); o.many16 = st();
  await at(t0, 2000); o.many20 = st();
  document.activeElement.blur();
  await later(30);
  // two replies: copied only, tinted all the same; a new drag drops the tint at once
  drag(B("m1", 4).top + 4, B("m2", 0).top + 6);
  o.two = st();
  ev(body, "pointerdown", left, B("m1", 0).top + 4); ev(body, "mousedown", left, B("m1", 0).top + 4);
  ev(body, "pointermove", 400, B("m1", 0).top + 12);
  o.redrag = st();
  ev(body, "pointerup", 400, B("m1", 0).top + 12);
  o.copies = (T.area || []).length;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TintPage(unittest.TestCase):
    """What a release copied keeps the drag's tint for a moment, so the user sees what went on the clipboard."""
    o = r = None
    TINT = "rgba(27, 77, 245, 0.09)"

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(TINT_TEST, budget=9000)
        cls.r = page_run(TINT_TEST, budget=9000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertNotIn("error", self.r)

    def test_one_block_stays_tinted_then_fades(self):
        o = self.o
        self.assertEqual(o["one"], {"copied": ["m1#2"], "fading": [], "inarea": 0, "frames": 0})
        self.assertEqual(o["oneBg"], self.TINT)  # the drag's own tint
        self.assertEqual(o["one1"]["copied"], ["m1#2"])  # still there after a second
        self.assertEqual((o["one16"]["copied"], o["one16"]["fading"], o["oneFade"]), ([], ["m1#2"], "0.3s, 0.3s"))  # background and border
        # gone after 1.8 s (the colour itself is checked under reduced motion: headless --dump-dom never runs a
        # transition, so here it would read the tint still; the fade itself was seen in a rendered browser)
        self.assertEqual((o["one20"]["copied"], o["one20"]["fading"]), ([], []))

    def test_several_blocks_in_a_frame_the_tint_fades_the_frame_stays(self):
        o = self.o
        self.assertEqual(o["many"], {"copied": ["m1#1", "m1#2", "m1#3", "m1#4"], "fading": [], "inarea": 0, "frames": 1})
        self.assertEqual((o["many16"]["copied"], o["many16"]["fading"]), ([], ["m1#1", "m1#2", "m1#3", "m1#4"]))
        self.assertEqual((o["many20"]["copied"], o["many20"]["fading"], o["many20"]["frames"]), ([], [], 1))

    def test_two_replies_are_tinted_and_a_new_drag_drops_it(self):
        self.assertEqual(self.o["two"]["copied"], ["m1#4", "m2#0"])
        self.assertEqual(self.o["redrag"]["copied"], [])
        self.assertEqual(self.o["copies"], 4)  # one per release, the last drag too

    def test_reduced_motion_the_tint_goes_after_the_same_time_without_a_fade(self):
        r = self.r
        self.assertEqual(r["one1"]["copied"], ["m1#2"])
        self.assertEqual((r["oneBg"], r["oneFade"]), (self.TINT, "0s"))
        self.assertEqual(r["one16Bg"], r["rest"])  # gone at 1.5 s, at once
        self.assertEqual(r["one20"]["copied"] + r["one20"]["fading"], [])


# An area answered as a whole, in the real page (headless Edge, events dispatched to the page): a drag across a
# heading and three items frames them and opens one box under the last, caret in it; the answer typed there is kept
# as a draft under the area's key, counted, survives a redraw, and goes to Send to Session after the last item's own
# answer; a drag over part of it reopens that area; one reaching past it extends it (the answer moves along); emptied
# and left, it goes with its frame.
AREA_ANSWER_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "Intro.\n\n## 1. İki bölümü kaldırmak\n\n1. Birinci madde\n2. İkinci madde\n3. Üçüncü madde\n\nAfter.";
  const st = (answers, extra) => ({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}].concat(extra || []), answers, selections: [], note: "", pins: []});
  reply.show(st({}));
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y}));
  const drag = async (x0, y0, x1, y1) => {
    const el = document.getElementById("body");
    ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
    await later(30);
  };
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect(), left = document.getElementById("body").getBoundingClientRect().left + 4;
  const frame = () => [...document.querySelectorAll(".agroup")].map(g => [...g.querySelectorAll("[data-n]")].map(e => +e.dataset.n));
  const typeIn = (t, v) => { t.value = v; t.dispatchEvent(new Event("input", {bubbles: true})); };
  const key = (t, k) => t.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true}));
  const o = {};
  await drag(left, B(1).top + 4, 400, B(4).top + 6);
  const t = document.activeElement, nt = document.getElementById("areaNote");
  o.opened = {focus: t.closest(".ansrow") && t.closest(".ansrow").dataset.for, isArea: t.closest(".ansrow").classList.contains("area"),
    frame: frame(), last: t.closest(".ansrow").previousElementSibling.dataset.n, ph: t.dataset.ph, note: !nt.hidden,
    noteAbove: Math.abs(nt.getBoundingClientRect().top + nt.offsetHeight / 2 - (document.querySelector(".agroup").getBoundingClientRect().top - 4)) <= 1, copied: (T.area || []).length,
    caret: [t.selectionStart, t.selectionEnd, t.value.length]};
  typeIn(t, "Onaylıyorum");
  await later(400);
  o.typed = {count: document.getElementById("count").textContent, draft: T.drafts.slice(-1)[0]};
  key(t, "Enter");
  await later(20);
  o.left = [document.activeElement === document.body, frame(), document.querySelectorAll(".ansrow.area").length];
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await later(20);
  const it3 = document.querySelector('#replies [data-n="4"]'), q = it3.getBoundingClientRect();
  ev(it3, "pointerdown", q.left + 40, q.top + q.height / 2); ev(it3, "pointerup", q.left + 40, q.top + q.height / 2); ev(it3, "click", q.left + 40, q.top + q.height / 2);
  await later(20);
  typeIn(document.activeElement, "Only this one needs a test.");
  document.activeElement.blur();
  await later(400);
  o.both = {count: document.getElementById("count").textContent, rows: [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for), frame: frame()};
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends[0][1];
  // a redraw (a reply more): the frame, its answer and the item's own come back from the drafts
  const kept = {};
  for (const [, k, passage, text] of T.drafts) { if (text) kept[k] = {text, passage}; else delete kept[k]; }
  reply.show(st(kept, [{id: "m2", when: "10:05", text: "Another reply."}]));
  await later(50);
  o.redrawn = {frame: frame(), area: document.querySelector('.ansrow.area .ans').value, own: document.querySelector('.ansrow[data-for="m1#4"] .ans').value,
    count: document.getElementById("count").textContent};
  // a drag over one item inside it: that area again, its answer in the box, no second frame
  await drag(left, B(3).top + 4, 400, B(3).top + 8);
  o.inside = [document.activeElement.closest(".ansrow").dataset.for, document.activeElement.value, frame()];
  document.activeElement.blur();
  // a drag from the last item down to "After.": the area grows to hold both, its answer stays where it was typed
  T.drafts = [];
  await drag(left, B(4).top + 4, 400, B(5).top + 6);
  o.extended = [document.activeElement.closest(".ansrow").dataset.for, document.activeElement.value, frame(), T.drafts.map(d => [d[1], d[3]])];
  // emptied and left: the area goes with its frame; the item's own answer stays
  document.activeElement.blur();
  await later(400);
  o.outerLeft = [frame(), document.querySelector('.ansrow.area .ans').value, document.getElementById("count").textContent];
  const inner = document.querySelector('.ansrow.area .ans');
  inner.focus();
  typeIn(inner, "");
  inner.blur();
  await later(400);
  o.emptied = [frame(), document.querySelectorAll(".ansrow.area").length, document.getElementById("count").textContent];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaAnswerPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_ANSWER_TEST, budget=6000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_drag_frames_the_blocks_copies_them_and_opens_one_box_under_the_last(self):
        o = self.o["opened"]
        self.assertEqual((o["focus"], o["isArea"], o["frame"], o["last"]), ("m1#1-4", True, [[1, 2, 3, 4]], "4"))
        self.assertEqual(o["ph"], "Type your answer, or hold Space to speak…")
        self.assertEqual(o["copied"], 1)  # copied at once; the box keeps the keyboard and the caret
        self.assertEqual(o["caret"], [0, 0, 0])
        self.assertTrue(o["note"] and o["noteAbove"])  # "Copied" on the frame's top edge, so it covers no answer

    def test_the_answer_is_a_draft_under_the_areas_key_and_counted(self):
        sid, key, passage, text = self.o["typed"]["draft"]
        self.assertEqual((sid, key, text), ("s1", "m1#1-4", "Onaylıyorum"))
        self.assertEqual(passage, "## 1. İki bölümü kaldırmak\n\n1. Birinci madde\n2. İkinci madde\n3. Üçüncü madde")
        self.assertEqual(self.o["typed"]["count"], "1 answer")
        self.assertEqual(self.o["left"], [True, [[1, 2, 3, 4]], 1])  # Enter leaves it; the frame stays

    def test_an_items_own_answer_inside_is_kept_beside_it(self):
        b = self.o["both"]
        self.assertEqual(b["rows"], ["m1#4", "m1#1-4"])
        self.assertEqual((b["count"], b["frame"]), ("2 answers", [[1, 2, 3, 4]]))
        self.assertEqual([(a["key"], a["line"], a["text"]) for a in self.o["sent"]],
                         [("m1#4", 6, "Only this one needs a test."), ("m1#1-4", 6, "Onaylıyorum")])

    def test_it_comes_back_after_a_redraw(self):
        r = self.o["redrawn"]
        self.assertEqual((r["frame"], r["area"], r["own"], r["count"]),
                         ([[1, 2, 3, 4]], "Onaylıyorum", "Only this one needs a test.", "2 answers · sent"))
        # still "sent": the unanswered reply that came under Latest is not part of what would be sent

    def test_a_drag_inside_reopens_it_and_one_past_it_extends_it(self):
        self.assertEqual(self.o["inside"], ["m1#1-4", "Onaylıyorum", [[1, 2, 3, 4]]])
        key, text, frame, drafts = self.o["extended"]
        self.assertEqual((key, text, frame), ("m1#1-5", "", [[1, 2, 3, 4, 5], [1, 2, 3, 4]]))
        self.assertEqual(drafts, [])  # the answer stays under its own key, where it was typed
        self.assertEqual(self.o["outerLeft"], [[[1, 2, 3, 4]], "Onaylıyorum", "2 answers · sent"])

    def test_emptied_and_left_it_goes_with_its_frame(self):
        self.assertEqual(self.o["emptied"], [[], 0, "1 answer"])

    def test_send_to_session_quotes_the_area_as_one_with_the_answer_under_it(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "Intro.\n\n## 1. İki bölümü kaldırmak\n\n1. Birinci madde\n2. İkinci madde\n3. Üçüncü madde\n\nAfter.", None)
        self.assertEqual(p.reply_text("s1", self.o["sent"]),
                         'I read your reply and wrote my answers inside it, each under the part it is about (your reply '
                         'is quoted with "> ", my answers start with "My answer"). Act on my answers; do not repeat your '
                         'reply. What I did not comment on stands as you wrote it; but any question or choice you put '
                         'to me that I did not answer is still open, so ask it again instead of deciding it yourself.\n\n'
                         "> Intro.\n>\n> ## 1. İki bölümü kaldırmak\n>\n> 1. Birinci madde\n> 2. İkinci madde\n> 3. Üçüncü madde\n\n"
                         'My answer to "3. Üçüncü madde": Only this one needs a test.\n\n'
                         'My answer to all 4 blocks from "## 1. İki bölümü kaldırmak" down to here, as a whole: Onaylıyorum\n\n'
                         "> After.")


# A framed part pinned (asked 2026-12-04): Pin in the area's box, beside the quick answer; its chip names the area's
# first line and the reply's time; the chip shows the area's blocks alone, framed, with its box and answer; it stays
# framed when its box is left empty; the 8 pins count it; a drag that takes it in moves the pin; it survives a newer
# prompt; unpinned from its chip it goes back to Latest. The panel is a stub keeping the pins as agent-panel.pyw does.
AREA_PIN_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "Intro.\n\n2. **Bunlara ne diyorduk?** Planda karar şöyle:\n\n- **Nesne:** Beşinin ortak adı.\n- **Blok:** Bir akıştaki her parça.\n- **Split:** Akıştaki ayrım noktası.\n\nAfter.\n\nLast.";
  const PINS = [];
  T.pinCalls = []; T.max = 8;
  const lab = a => (String(a).split("\n").find(l => l.trim()) || "").replace(/\*\*/g, "");
  T_API.pin = (sid, id, text, mode, area, old) => {
    T.pinCalls.push([sid, id, mode, area, old, text === R]);
    if (mode === "unpin") PINS.splice(PINS.findIndex(p => p.id === id), 1);
    else if (mode === "move") { const p = PINS.find(p => p.id === old); p.id = id; p.label = lab(area); }
    else if (PINS.length >= T.max) return Promise.resolve({full: PINS[0], pins: PINS.map(p => Object.assign({}, p))});
    else PINS.push({id, label: lab(area), when: "10:00", text, area: true});
    return Promise.resolve({pins: PINS.map(p => Object.assign({}, p))});
  };
  const st = (answers, replies) => ({sid: "s1", name: "x", replies: replies || [{id: "m1", when: "10:00", text: R}], answers,
    selections: [], note: "", pins: PINS.map(p => Object.assign({}, p)), quick: ["Uygundur"]});
  reply.show(st({}));
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y}));
  const drag = async (x0, y0, x1, y1) => {
    const el = document.getElementById("body");
    ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
    await later(30);
  };
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect(), left = document.getElementById("body").getBoundingClientRect().left + 4;
  const frame = () => [...document.querySelectorAll(".agroup")].map(g => [...g.querySelectorAll("[data-n]")].map(e => +e.dataset.n));
  const drawn = () => [...document.querySelectorAll("#replies [data-n]")].map(e => +e.dataset.n);
  const chips = () => [...document.querySelectorAll("#chips .chip")].map(c => [c.classList.contains("area"), c.querySelector(".w").textContent, (c.querySelector(".at") || {}).textContent || ""]);
  const typeIn = (t, v) => { t.value = v; t.dispatchEvent(new Event("input", {bubbles: true})); };
  const box = k => document.querySelector(`.ansrow.area[data-for="${k}"]`);
  const o = {};
  await drag(left, B(1).top + 4, 400, B(4).top + 6);
const pinOf = k => document.querySelector(`#replies .apin[data-for="${k}"]`);  // Pin sits on its frame's corner
  const t = document.activeElement, row = t.closest(".ansrow"), pin = pinOf(row.dataset.for), q = row.querySelector(".quick button");
  const pr = pin.getBoundingClientRect(), qr = q.getBoundingClientRect(), tr = t.getBoundingClientRect(), g = row.closest(".agroup").getBoundingClientRect();
  o.box = {key: row.dataset.for, pin: pin.textContent, on: pin.classList.contains("on"), tip: pin.dataset.tip,
    corner: [Math.round(pr.top - (g.top - 4)), Math.round(pr.right - (g.right + 10))], host: pin.parentElement.classList.contains("agroup"),
    offRow: !row.contains(pin) && pr.bottom <= tr.top, quickEnd: Math.round(tr.right - qr.right),
    clear: parseFloat(getComputedStyle(t).paddingRight) >= tr.right - qr.left,
    look: ["height", "fontSize", "fontWeight"].map(k => getComputedStyle(pin)[k]).join() === ["height", "fontSize", "fontWeight"].map(k => getComputedStyle(document.querySelector(".rtop .rpin"))[k]).join()};
  o.kept = !ev(pin, "mousedown", pr.left + 4, pr.top + 4);  // prevented: the box keeps the keyboard
  pin.click();
  await later(30);
  o.pinned = {call: T.pinCalls[0], chips: chips(), on: pinOf(row.dataset.for).classList.contains("on"), focus: document.activeElement === t,
    tip: document.querySelector("#chips .chip.area .go").dataset.tip};
  t.blur();  // left empty: a pinned part keeps its frame
  await later(30);
  o.leftEmpty = [frame(), !!box("m1#1-4")];
  box("m1#1-4").firstChild.focus();
  typeIn(box("m1#1-4").firstChild, "Konuşalım");
  await later(400);
  box("m1#1-4").firstChild.blur();
  await later(30);
  // a 9th pin: asked in place, the swap naming the part
  T.max = 1;
  await drag(left, B(5).top + 4, 400, B(6).top + 6);
  pinOf(document.activeElement.closest(".ansrow").dataset.for).click();
  await later(30);
  const ask = document.getElementById("ask");
  o.full = [!ask.hidden, ask.querySelector("[data-swap]").dataset.swap, ask.querySelector("[data-swap]").dataset.tip, PINS.length];
  ask.querySelector("[data-cancel]").click();
  document.activeElement.blur();
  await later(30);
  T.max = 8;
  // the chip: the part alone, framed, its box with the answer, no whole-reply box
  showView("m1#1-4");
  await later(50);
  o.view = {drawn: drawn(), frame: frame(), answer: box("m1#1-4").firstChild.value, whole: document.getElementById("whole").hidden,
    count: document.getElementById("count").textContent, on: pinOf("m1#1-4").classList.contains("on"),
    chipOn: document.querySelector("#chips .chip.area").classList.contains("on")};
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends.slice(-1)[0][1].map(a => [a.key, a.text, a.line]);
  // back to Latest: a drag over the part's last item and the next block grows the part, and the pin follows
  showView(null);
  await later(50);
  o.latestFrame = frame();
  T.drafts = [];
  await drag(left, B(4).top + 4, 400, B(5).top + 6);
  await later(30);
  o.moved = {call: T.pinCalls.slice(-1)[0], chips: chips(), frame: frame(), answer: document.activeElement.value,
    drafts: T.drafts.map(d => [d[1], d[3]])};
  document.activeElement.blur();
  await later(30);
  // a newer prompt: its new reply sends the chip's view back to Latest; the chip still shows the part with its answer
  showView("m1#1-5");
  await later(30);
  const kept = {"m1#1-4": {text: "Konuşalım", passage: ""}};
  reply.show(st(kept, [{id: "m2", when: "10:20", text: "A newer reply."}]));
  await later(50);
  o.latest = [drawn(), frame(), document.getElementById("whole").hidden];
  showView("m1#1-5");
  await later(30);
  o.afterPrompt = {drawn: drawn(), frame: frame(), answer: box("m1#1-4").firstChild.value};
  pinDo("unpin", document.querySelector('#chips .chip.area .x').dataset.unpin);  // the chip's x
  await later(50);
  o.unpinned = {view: shownReplies().map(r => r.id), chips: chips(), call: T.pinCalls.slice(-1)[0].slice(1, 3)};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaPinPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_PIN_TEST, budget=8000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_areas_pin_sits_on_its_frames_top_right_corner_in_its_look(self):
        b = self.o["box"]
        self.assertEqual((b["key"], b["pin"], b["on"]), ("m1#1-4", "Pin", False))
        self.assertEqual(b["tip"], "Keeps the framed part as a chip under the tabs, after newer prompts and restarts")
        # asked 2026-12-06: a tab flush with the frame's top-right corner, out of the answer row
        self.assertEqual(b["corner"], [0, 0], b)
        self.assertTrue(b["host"] and b["offRow"], b)
        self.assertEqual(b["quickEnd"], 6, b)  # the quick answers alone at the box's right end
        self.assertTrue(b["clear"])  # the placeholder runs under none of them
        self.assertTrue(b["look"])  # a reply's Pin: the same height and type

    def test_pin_makes_a_chip_named_by_the_areas_first_line_and_keeps_the_keyboard(self):
        p = self.o["pinned"]
        self.assertTrue(self.o["kept"])
        self.assertEqual(p["call"][:3], ["s1", "m1#1-4", "pin"])
        self.assertTrue(p["call"][3].startswith("2. **Bunlara ne diyorduk?** Planda karar şöyle:\n\n- **Nesne:**"))
        self.assertTrue(p["call"][5])  # the whole reply's text goes with it
        # the chip shows its pin and time alone (asked 2026-12-06); the words are in its tooltip, below
        self.assertEqual(p["chips"], [[False, "Latest", ""], [True, "10:00", ""]])
        self.assertTrue(p["on"] and p["focus"])
        self.assertEqual(p["tip"], "Shows this pinned part alone, in its frame: 2. Bunlara ne diyorduk? Planda karar şöyle:\nDouble-click or right-click to rename it.")

    def test_a_pinned_part_left_empty_keeps_its_frame(self):
        self.assertEqual(self.o["leftEmpty"], [[[1, 2, 3, 4]], True])

    def test_a_ninth_pin_asks_naming_the_part(self):
        shown, key, tip, n = self.o["full"]
        self.assertTrue(shown)
        self.assertEqual((key, n), ("m1#5-6", 1))
        self.assertTrue(tip.endswith("and pins this part in its place"))

    def test_its_chip_shows_the_part_alone_framed_with_its_answer(self):
        v = self.o["view"]
        self.assertEqual((v["drawn"], v["frame"], v["answer"]), ([1, 2, 3, 4], [[1, 2, 3, 4]], "Konuşalım"))
        self.assertTrue(v["whole"] and v["on"] and v["chipOn"])
        self.assertEqual(v["count"], "1 answer")
        self.assertEqual(self.o["sent"], [["m1#1-4", "Konuşalım", 6]])  # under the part's last line, as from Latest

    def test_a_drag_that_takes_it_in_moves_the_pin(self):
        self.assertEqual(self.o["latestFrame"], [[1, 2, 3, 4]])  # framed under Latest too
        m = self.o["moved"]
        self.assertEqual((m["call"][1], m["call"][2], m["call"][4]), ("m1#1-5", "move", "m1#1-4"))
        self.assertEqual((m["frame"], m["answer"]), ([[1, 2, 3, 4, 5], [1, 2, 3, 4]], ""))  # its answer stays inside
        self.assertEqual(m["drafts"], [])
        self.assertEqual(len(m["chips"]), 2)

    def test_a_newer_prompt_keeps_the_part_and_its_answer(self):
        self.assertEqual(self.o["latest"], [[0], [], False])  # its new reply: Latest at once, its whole box
        a = self.o["afterPrompt"]
        self.assertEqual((a["drawn"], a["frame"], a["answer"]), ([1, 2, 3, 4, 5], [[1, 2, 3, 4, 5], [1, 2, 3, 4]], "Konuşalım"))

    def test_unpinned_from_its_chip_latest_shows_again(self):
        u = self.o["unpinned"]
        self.assertEqual((u["view"], u["chips"], u["call"]), (["m2"], [], ["m1#1-5", "unpin"]))


# A pin's own name (asked 2026-12-06), in headless Edge: presses on the head as the real window gets them (pointerdown
# and pointerup on #head, which takes every press for its drag), a double click on a pin's chip, typing, Enter, Esc,
# leaving the field, an empty name, a slow second click, Latest, and a state pushed while the name is typed.
PIN_NAME_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const PINS = [{id: "m0", label: "Old words", when: "09:15", text: "Old words here."},
                {id: "m1", label: "Second", when: "09:30", text: "Second reply."}];
  T.names = []; T.views = [];
  T_API.pin_name = (sid, id, name) => {
    T.names.push([sid, id, name]);
    const p = PINS.find(p => p.id === id);
    if (name) p.name = name; else delete p.name;
    return Promise.resolve({pins: PINS.map(p => Object.assign({}, p))});
  };
  const sv = showView;
  showView = id => { T.views.push(id); return sv(id); };
  const st = () => ({sid: "s1", name: "x", replies: [{id: "m2", when: "10:00", text: "Newest."}], answers: {}, selections: [],
    note: "", pins: PINS.map(p => Object.assign({}, p))});
  reply.show(st());
  await later(50);
  const chip = id => document.querySelector(`#chips .go[data-view="${id}"]`);
  const ev = (el, type) => { const r = el.getBoundingClientRect(); el.dispatchEvent(new PointerEvent(type, {bubbles: true,
    cancelable: true, button: 0, buttons: type === "pointerdown" ? 1 : 0, pointerId: 1, pointerType: "mouse", isPrimary: true,
    clientX: r.left + 5, clientY: r.top + 5})); };
  // the release goes to the head when the press redrew the chip (the real window's head holds the pointer captured)
  const press = async el => { ev(el, "pointerdown"); ev(el.isConnected ? el : document.getElementById("head"), "pointerup"); await later(20); };
  const field = () => document.querySelector("#chips .ren input");
  const key = (el, k) => el.dispatchEvent(new KeyboardEvent("keydown", {key: k, bubbles: true, cancelable: true}));
  const type = (f, v) => { f.value = v; f.dispatchEvent(new Event("input", {bubbles: true})); };
  const words = id => chip(id).querySelector(".w").textContent;
  const o = {};
  await press(chip("m0"));  // a single click shows the pin, no field
  await later(700);
  o.single = {views: T.views.slice(), view, field: !!field()};
  T.views = [];
  await press(chip("m1")); await press(chip("m1"));  // a double click: shown once, then the field
  const f = field(), w0 = document.querySelector("#chips .chip .w");
  o.dbl = {views: T.views.slice(), view, value: f.value, ph: f.placeholder, focus: document.activeElement === f,
    unpinX: !!document.querySelector("#chips .editing .x"), clear: f.nextElementSibling.hidden,
    font: getComputedStyle(f).fontSize === getComputedStyle(w0).fontSize && getComputedStyle(f).fontFamily === getComputedStyle(w0).fontFamily,
    chipH: Math.round(document.querySelector("#chips .editing").getBoundingClientRect().height)};
  type(f, "Release plan");
  o.clearShown = !f.nextElementSibling.hidden;
  key(f, "Enter");
  await later(30);
  o.named = {words: words("m1"), named: chip("m1").closest(".chip").classList.contains("named"), names: T.names.slice(),
    tip: chip("m1").dataset.tip, aria: chip("m1").getAttribute("aria-label"), field: !!field(), on: chip("m1").closest(".chip").classList.contains("on")};
  await press(chip("m1")); await press(chip("m1"));
  o.prefill = field().value;
  const LONG = "A much longer name for this pinned reply than any chip can show";
  type(field(), LONG);
  field().blur();  // leaving the field keeps it
  await later(30);
  const w = chip("m1").querySelector(".w");
  o.long = {cut: w.scrollWidth > w.clientWidth, ellipsis: getComputedStyle(w).textOverflow,
    width: Math.round(chip("m1").closest(".chip").getBoundingClientRect().width), first: chip("m1").dataset.tip.split("\n")[0],
    name: T.names[T.names.length - 1]};
  await press(chip("m1")); await press(chip("m1"));
  type(field(), "Thrown away");
  key(field(), "Escape");  // Esc puts back the name it had
  await later(30);
  o.esc = [words("m1"), T.names.length, !!field()];
  await press(chip("m1")); await press(chip("m1"));
  type(field(), "  ");
  key(field(), "Enter");  // empty: the name goes, the chip shows its time again
  await later(30);
  o.empty = [words("m1"), T.names[T.names.length - 1], chip("m1").closest(".chip").classList.contains("named")];
  await press(chip("m0")); await later(700); await press(chip("m0"));  // a slow second click is a single click
  o.slow = !!field();
  await press(document.querySelector('#chips .go[data-view=""]')); await press(document.querySelector('#chips .go[data-view=""]'));
  o.latest = [!!field(), view];  // Latest is never renamed
  await press(chip("m0")); await press(chip("m0"));
  type(field(), "Half typed");
  reply.show(st());  // the panel's next pass while typing: the field stays as typed
  await later(30);
  o.kept = [!!field(), field() && field().value, document.activeElement === field()];
  await press(chip("m1"));  // a press elsewhere on the head leaves the field, keeping what it holds
  await later(30);
  o.left = [!!field(), T.names[T.names.length - 1], words("m0"), view];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class PinNamePage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(PIN_NAME_TEST, budget=8000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_single_click_still_shows_the_pin(self):
        self.assertEqual(self.o["single"], {"views": ["m0"], "view": "m0", "field": False})

    def test_a_double_click_shows_it_once_then_its_field(self):
        d = self.o["dbl"]
        self.assertEqual((d["views"], d["view"]), (["m1"], "m1"))  # the second click does not show it again
        self.assertEqual((d["value"], d["ph"], d["focus"]), ("", "09:30", True))  # no name yet: empty, its time as placeholder
        self.assertFalse(d["unpinX"])  # the unpin x is away while the name is typed
        self.assertTrue(d["clear"])  # nothing to clear yet
        self.assertTrue(d["font"])
        self.assertEqual(d["chipH"], 28)  # the chip keeps its height
        self.assertTrue(self.o["clearShown"])

    def test_enter_keeps_the_name_on_the_chip_and_in_its_tooltip(self):
        n = self.o["named"]
        self.assertEqual((n["words"], n["named"], n["field"], n["on"]), ("Release plan", True, False, True))
        self.assertEqual(n["names"], [["s1", "m1", "Release plan"]])
        self.assertEqual(n["tip"], "Release plan\nShows this pinned reply of 09:30: Second reply.\nDouble-click or right-click to rename it.")
        self.assertTrue(n["aria"].startswith("Release plan, Pinned reply of 09:30"))
        self.assertEqual(self.o["prefill"], "Release plan")  # renamed again: the field holds its name

    def test_a_long_name_is_cut_and_shown_whole_in_the_tooltip(self):
        g = self.o["long"]
        self.assertTrue(g["cut"])
        self.assertEqual(g["ellipsis"], "ellipsis")
        self.assertLess(g["width"], 200)  # the chip stays narrow
        self.assertEqual(g["first"], "A much longer name for this pinned reply than any chip can show")
        self.assertEqual(g["name"][2], g["first"])  # leaving the field kept it

    def test_esc_puts_back_the_name_it_had(self):
        self.assertEqual(self.o["esc"][0], "A much longer name for this pinned reply than any chip can show")
        self.assertEqual(self.o["esc"][1:], [2, False])  # nothing sent

    def test_an_empty_name_shows_the_time_again(self):
        self.assertEqual(self.o["empty"], ["09:30", ["s1", "m1", ""], False])

    def test_a_slow_second_click_and_latest_open_no_field(self):
        self.assertFalse(self.o["slow"])
        self.assertEqual(self.o["latest"], [False, None])

    def test_a_pass_while_typing_keeps_the_field_and_a_press_elsewhere_keeps_the_name(self):
        self.assertEqual(self.o["kept"], [True, "Half typed", True])
        self.assertEqual(self.o["left"], [False, ["s1", "m0", "Half typed"], "Half typed", "m1"])


class AreaPins(unittest.TestCase):
    """A framed part pinned: its pin in the store, its chip's words, how long the answers inside it live."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.file = os.path.join(self.dir, "sub", "reply-pins.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_an_area_is_a_pin_like_any_counted_against_the_limit(self):
        p = ar.Pins(self.file)
        self.assertEqual(p.add("A", "m1#1-4", 10, "Whole reply.", now=100, area="2. **Plan**\n\n- a"), "added")
        self.assertEqual(p.add("A", "m1#1-4", 10, "Whole reply.", now=101, area="x"), "already")
        self.assertEqual(p.add("A", "m1", 10, "Whole reply.", now=102), "added")  # the reply itself is another pin
        for k in range(ar.PIN_MAX - 2):
            p.add("A", "m%d" % (k + 2), k, "Reply.", now=200 + k)
        self.assertEqual(p.add("A", "m1#6-7", 10, "Whole reply.", now=300, area="y"), "full")
        self.assertEqual(p.swap("A", "m1#6-7", 10, "Whole reply.", now=300, area="y"), "added")  # the area went first
        ids = [x["id"] for x in ar.Pins(self.file).get("A")]
        self.assertEqual((len(ids), ids[0], ids[-1]), (ar.PIN_MAX, "m1", "m1#6-7"))
        self.assertEqual(ar.Pins(self.file).get("A")[-1]["area"], "y")

    def test_kept_across_restarts_moved_and_removed(self):
        p = ar.Pins(self.file)
        p.add("A", "m1#1-4", 10, "Whole reply.", now=100, area="Part.")
        p.add("A", "m9", 20, "Other.", now=110)
        self.assertEqual(ar.Pins(self.file).get("A")[0], {"id": "m1#1-4", "at": 10, "text": "Whole reply.", "pinned": 100, "area": "Part."})
        self.assertNotIn("area", ar.Pins(self.file).get("A")[1])
        self.assertTrue(p.move("A", "m1#1-4", "m1#1-5", "Part grown."))
        self.assertEqual([(x["id"], x.get("area")) for x in ar.Pins(self.file).get("A")], [("m1#1-5", "Part grown."), ("m9", None)])
        p.add("A", "m1#7-8", 10, "Whole reply.", now=120, area="Two.")
        self.assertTrue(p.move("A", "m1#7-8", "m1#1-5", "Both."))  # grown into a pinned one: the old pin goes
        self.assertEqual([x["id"] for x in p.get("A")], ["m1#1-5", "m9"])
        self.assertFalse(p.move("A", "gone#1-2", "m1#1-5", ""))
        self.assertTrue(ar.Pins(self.file).remove("A", "m1#1-5"))

    def test_its_chip_names_the_first_line_as_an_answer_does(self):
        self.assertEqual(ar.area_label("2. **Bunlara ne diyorduk?** Planda karar şöyle:\n\n- **Nesne:** x"),
                         "2. Bunlara ne diyorduk? Planda karar şöyle:")
        self.assertEqual(ar.area_label("## The " + "long " * 20), "The " + ("long " * 20)[:56].rstrip() + "…")
        self.assertEqual(ar.area_label('Say "yes" or [no](https://x.y).'), "Say 'yes' or no.")
        self.assertEqual(ar.area_label("```py\nprint(1)\n```\n\nAfter."), "print(1)")
        self.assertEqual(ar.area_label("  \n"), "Part of a reply")

    def test_answers_inside_a_pinned_area_live_as_long_as_the_pin(self):
        A = {"m1#1-4": {"at": 100, "sent": True}, "m1#2": {"at": 100, "sent": True}, "m1#0": {"at": 100, "sent": True}, "m1#6": {"at": 100, "sent": True},
             "m1#whole": {"at": 100, "sent": True}, "m1#2-3": {"at": 100, "sent": True}, "m1#3-5": {"at": 100, "sent": True}}
        shown = ar.shown_ids([{"id": "m2"}], [{"id": "m1#1-4"}])
        self.assertEqual(sorted(ar.stale(A, 200, shown)), ["m1#0", "m1#3-5", "m1#6", "m1#whole"])
        self.assertEqual(ar.stale(A, None, shown), [])  # no prompt: nothing goes
        # unpinned while the reply is still under Latest: all stay; not under Latest: what was inside goes at once
        self.assertEqual(ar.stale(A, None, {"m1"}, gone="m1#1-4"), [])
        self.assertEqual(sorted(ar.stale(A, None, {"m2"}, gone="m1#1-4")), ["m1#1-4", "m1#2", "m1#2-3"])
        self.assertEqual(ar.area_of("msg_01#2-5"), ("msg_01", 2, 5))
        self.assertIsNone(ar.area_of("msg_01"))
        # one block or row pinned from its own box (asked 2026-12-06): a part of itself, holding its own answer
        self.assertEqual(ar.area_of("msg_01#3"), ("msg_01", 3, 3))
        self.assertEqual(ar.area_of("msg_01#4.2"), ("msg_01", 4, 2, 2))
        self.assertIsNone(ar.area_of("msg_01#whole"))
        B = {"m1#3": {"at": 1, "sent": True}, "m1#4": {"at": 1, "sent": True}, "m1#2-3": {"at": 1, "sent": True}, "m1#3.1": {"at": 1, "sent": True}, "m1#whole": {"at": 1, "sent": True}}
        self.assertEqual(sorted(ar.stale(B, 5, ar.shown_ids([{"id": "m2"}], [{"id": "m1#3"}]))), ["m1#2-3", "m1#4", "m1#whole"])
        self.assertEqual(sorted(ar.stale(B, None, {"m2"}, gone="m1#3")), ["m1#3", "m1#3.1"])  # unpinned: its answer goes
        self.assertEqual(ar.stale({"m1#4.2": {"at": 1, "sent": True}, "m1#4.3": {"at": 1, "sent": True}}, 5, {"m1#4.2"}), ["m1#4.3"])

    def test_a_new_prompt_and_a_restart_keep_its_answer(self):
        pins_file = os.path.join(self.dir, "sub", "reply-pins.json")
        drafts = os.path.join(self.dir, "drafts.json")
        ar.Pins(pins_file).add("A", "m1#1-4", 50, "Whole reply.", now=60, area="Part.")
        d = ar.Drafts(drafts)
        d.put("A", "m1#1-4", "Part.", "Konuşalım", now=100)
        d.put("A", "m1#0", "Intro.", "outside it", now=100)
        d.mark_sent("A", [{"key": "m1#0", "text": "outside it"}])  # sent: the old rule (an unsent one never goes)
        self.assertTrue(ar.Drafts(drafts).expire("A", 500, ar.shown_ids([{"id": "m2"}], ar.Pins(pins_file).get("A"))))
        self.assertEqual(list(ar.Drafts(drafts).get("A")), ["m1#1-4"])

    def test_the_panel_pins_an_area_with_its_reply_and_names_its_chip(self):
        import queue
        P = panel_methods("pins_of", "reply_pin", "seen", "seen_at")
        P.pins_of.__globals__.update(time=time, err=lambda t: {"t": t, "err": True})
        p = P()
        p.reply_mod, p.reply_seen, p.events, p.reply_key = ar, {}, queue.Queue(), "x"
        p.pinned, p.drafts = ar.Pins(self.file), ar.Drafts(os.path.join(self.dir, "d.json"))
        p.latest_of = lambda s, t: {"reps": t.replies()}  # what Latest shows (Panel.latest_of(), taken by its own tests)

        class T:
            def replies(self):
                return [{"id": "m1", "at": time.time(), "text": "Intro.\n\n2. **Plan** now:\n\n- a\n- b"}]
        p.tabs = [{"s": {"id": "A"}, "t": T()}]
        res = p.reply_pin("A", "m1#1-3", "page copy", "pin", "2. **Plan** now:\n\n- a\n- b", "")
        pin = res["pins"][0]
        self.assertEqual((pin["id"], pin["label"], pin["area"], pin["text"]), ("m1#1-3", "2. Plan now:", True, T().replies()[0]["text"]))
        self.assertRegex(pin["when"], r"^\d\d:\d\d$")
        p.drafts.put("A", "m1#1-3", "x", "kept", now=1)
        res = p.reply_pin("A", "m1#1-4", "", "move", "2. **Plan** now:\n\n- a\n- b\n\nmore", "m1#1-3")
        self.assertEqual([x["id"] for x in res["pins"]], ["m1#1-4"])
        p.tabs = [{"s": {"id": "A"}, "t": type("E", (), {"replies": lambda self: []})()}]
        p.drafts.mark_sent("A", [{"key": "m1#1-3", "text": "kept"}])
        p.drafts.put("A", "m1#2", "x", "never sent", now=2)
        p.reply_pin("A", "m1#1-4", "", "unpin")
        # unpinned, not under Latest: the sent answer goes, the one never sent stays (asked 2026-12-27)
        self.assertEqual((p.pins_of("A"), list(p.drafts.get("A"))), ([], ["m1#2"]))

    def test_the_panel_renames_a_pin_and_sends_its_name(self):
        import queue
        P = panel_methods("pins_of", "reply_pin_name")
        P.pins_of.__globals__.update(time=time, err=lambda t: {"t": t, "err": True})
        p = P()
        p.reply_mod, p.events, p.reply_key = ar, queue.Queue(), "x"
        p.pinned = ar.Pins(self.file)
        p.pinned.add("A", "m1", time.time(), "A reply.")
        self.assertEqual(p.reply_pin_name("A", "m1", "Release plan")["pins"][0]["name"], "Release plan")
        self.assertEqual((p.reply_key, p.events.get_nowait()), (None, "reply-state"))
        self.assertNotIn("name", p.reply_pin_name("A", "m1", "")["pins"][0])
        self.assertTrue(p.reply_pin_name("A", "gone", "x")["err"])


# A second drag while the first area's empty box has the keyboard (headless Edge): the press on blank space leaves
# that box, so it goes with its frame without an error (Chromium fires focusout while a box is being removed), the new
# area gets its own box with the caret, frames never nest, and each release copies once.
AREA_REDRAG_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const R = "Intro.\n\n## Plan\n\n1. One\n2. Two\n3. Three\n\nAfter.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y}));
  const drag = async (el, x0, y0, x1, y1) => {
    ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
    await later(30);
  };
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect(), left = document.getElementById("body").getBoundingClientRect().left + 4;
  const frame = () => [...document.querySelectorAll(".agroup")].map(g => [...g.querySelectorAll("[data-n]")].map(e => +e.dataset.n));
  const body = document.getElementById("body"), o = {};
  await drag(body, left, B(1).top + 4, 400, B(3).top + 6);
  o.first = [document.activeElement.closest(".ansrow").dataset.for, frame(), document.getElementById("area").hidden];
  // the press leaves the empty box, which goes and lifts what stood under it: the end is measured after the press
  const y0 = B(1).top + 4;
  ev(body, "pointerdown", left, y0); ev(body, "mousedown", left, y0);
  await later(10);
  const y1 = B(4).top + 8;
  for (let k = 1; k <= 5; k++) ev(body, "pointermove", left + (400 - left) * k / 5, y0 + (y1 - y0) * k / 5);
  ev(body, "pointerup", 400, y1); ev(body, "mouseup", 400, y1); ev(body, "click", 400, y1);
  await later(30);
  const t = document.activeElement;
  o.second = [t.closest(".ansrow") && t.closest(".ansrow").dataset.for, frame(), document.querySelectorAll("#replies .ansrow").length, t.selectionStart,
    document.querySelectorAll(".agroup .agroup").length];
  o.copied = T.area;
  o.errs = errs;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaRedragPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_REDRAG_TEST)

    def test_a_new_drag_with_the_empty_box_focused_replaces_the_area_and_copies_again(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])
        self.assertEqual(self.o["first"], ["m1#1-3", [[1, 2, 3]], True])
        self.assertEqual(self.o["second"], ["m1#1-4", [[1, 2, 3, 4]], 1, 0, 0])
        self.assertEqual(self.o["copied"], ["## Plan\n\n1. One\n2. Two", "## Plan\n\n1. One\n2. Two\n3. Three"])


# The area starts anywhere (headless Edge, events dispatched to the page): a press on text takes no text selection
# (its mousedown is prevented) unless it is a double or triple click's second or third; a drag from the middle of a
# sentence across three blocks frames them; a click on a paragraph under that frame opens its box although leaving the
# empty area box moves the page under the pointer; a link opens on a click and a drag from it draws; a drag in an
# answer box or on a code block's own scroll bar draws nothing; the rubber band and the frame have rounded corners.
AREA_ANYWHERE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const R = "The spend per job this week came out higher than planned, mostly from the scoring run.\n\n1. Cut the trend job\n2. Move scoring\n3. Keep the report\n\n" +
    "```powershell\nGet-ChildItem -Recurse -Filter *.json | Where-Object { $_.Length -gt 100000 } | Sort-Object Length -Descending | Select-Object -First 20 FullName, Length\n```\n\nSee [the report](https://ex.com/r) now.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const mk = (type, x, y, o) => new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, Object.assign({bubbles: true,
    cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
    isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}, o));
  const ev = (el, type, x, y, o) => { const e = mk(type, x, y, o); el.dispatchEvent(e); return e; };
  const moves = (el, x0, y0, x1, y1) => { for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5); };
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect();
  const area = document.getElementById("area"), o = {};
  const frame = () => [...document.querySelectorAll(".agroup")].map(g => [...g.querySelectorAll("[data-n]")].map(e => +e.dataset.n));
  const rows = () => [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for);
  // a press on text: its mousedown is prevented (no text selection), the second press of a double click's too
  const p0 = document.querySelector('#replies [data-n="0"]'), q0 = B(0), x = q0.left + 200, y = q0.top + q0.height / 2;
  ev(p0, "pointerdown", x, y);
  o.single = ev(p0, "mousedown", x, y).defaultPrevented;
  ev(p0, "pointerup", x, y); ev(p0, "mouseup", x, y);
  ev(p0, "pointerdown", x, y);
  o.double = ev(p0, "mousedown", x, y, {detail: 2}).defaultPrevented;
  moves(p0, x, y, x + 60, y + 40);
  o.doubleDraws = !area.hidden;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));  // dropped: nothing copied
  ev(p0, "pointerup", x + 60, y + 40);
  // a drag from the middle of the sentence down to the second item: three blocks framed, the rubber band rounded
  ev(p0, "pointerdown", x, y); ev(p0, "mousedown", x, y);
  moves(p0, x, y, x + 120, B(2).top + 8);
  o.band = [!area.hidden, getComputedStyle(area).borderRadius, getSelection().toString()];
  ev(p0, "pointerup", x + 120, B(2).top + 8); ev(p0, "mouseup", x + 120, B(2).top + 8); ev(p0, "click", x + 120, B(2).top + 8);
  await later(30);
  const g = document.querySelector(".agroup");
  o.framed = [frame(), g && getComputedStyle(g, "::before").borderRadius, rows(), T.area.length];
  // a drag inside the area's open box draws nothing
  const t = document.activeElement, tq = t.getBoundingClientRect();
  ev(t, "pointerdown", tq.left + 10, tq.top + 10); ev(t, "mousedown", tq.left + 10, tq.top + 10);
  moves(t, tq.left + 10, tq.top + 10, tq.left + 200, tq.top + 60);
  o.boxDrag = [!area.hidden, document.activeElement === t];
  ev(t, "pointerup", tq.left + 200, tq.top + 60);
  // a click on the third item, under the frame: leaving the empty area box lifts it, the click lands on what holds
  // both, and still opens the item's own box
  const it = document.querySelector('#replies [data-n="3"]'), iq = B(3), ix = iq.left + 60, iy = iq.top + iq.height / 2;
  ev(it, "pointerdown", ix, iy); ev(it, "mousedown", ix, iy);
  await later(10);
  o.lifted = B(3).top < iy - iq.height / 2 - 1;
  const under = document.elementFromPoint(ix, iy), common = under && under.contains(it) ? under : document.getElementById("replies");
  ev(under || document.body, "pointerup", ix, iy); ev(common, "click", ix, iy);
  await later(20);
  o.shiftClick = [rows(), frame()];
  document.activeElement.blur();
  // a link: a click opens it; a drag from it draws the area and opens nothing more
  const a = document.querySelector("#replies a.lnk"), aq = a.getBoundingClientRect(), ax = aq.left + 5, ay = aq.top + aq.height / 2;
  ev(a, "pointerdown", ax, ay); ev(a, "mousedown", ax, ay); ev(a, "pointerup", ax, ay); ev(a, "mouseup", ax, ay); ev(a, "click", ax, ay);
  await later(20);
  o.linkClick = T.links.slice();
  ev(a, "pointerdown", ax, ay); ev(a, "mousedown", ax, ay);
  moves(a, ax, ay, ax + 80, ay - 60);
  o.linkDrag = [!area.hidden];
  ev(a, "pointerup", ax + 80, ay - 60); ev(a, "mouseup", ax + 80, ay - 60); ev(a, "click", ax + 80, ay - 60);
  await later(20);
  o.linkDrag.push(T.links.length);
  document.activeElement.blur();
  // the code block's long line wraps at its width (asked 2026-12-18): no sideways bar of its own
  const pre = document.querySelector("#replies .code pre"), pq = pre.getBoundingClientRect();
  o.bar = [pre.offsetHeight - pre.clientHeight, pre.scrollWidth - pre.clientWidth];
  // its code: the press is left to the browser (a native selection), a drag draws nothing, a click opens no box
  const rows0 = rows().length;
  ev(pre, "pointerdown", pq.left + 40, pq.top + 8);
  o.codeNative = !ev(pre, "mousedown", pq.left + 40, pq.top + 8).defaultPrevented;
  moves(pre, pq.left + 40, pq.top + 8, pq.left + 240, pq.top + 20);
  o.codeDraws = !area.hidden;
  ev(pre, "pointerup", pq.left + 240, pq.top + 20); ev(pre, "mouseup", pq.left + 240, pq.top + 20); ev(pre, "click", pq.left + 240, pq.top + 20);
  ev(pre, "pointerdown", pq.left + 40, pq.top + 8); ev(pre, "mousedown", pq.left + 40, pq.top + 8);
  ev(pre, "pointerup", pq.left + 40, pq.top + 8); ev(pre, "mouseup", pq.left + 40, pq.top + 8); ev(pre, "click", pq.left + 40, pq.top + 8);
  await later(20);
  o.codeClick = [rows().slice(rows0), area.hidden];
  // the pointer over its characters is the I-beam, over its indent the arrow (a press there draws the area)
  const hover = (x, y) => { pre.dispatchEvent(new PointerEvent("pointermove", {bubbles: true, clientX: x, clientY: y, buttons: 0})); return getComputedStyle(pre).cursor; };
  o.codeCursor = [hover(pq.left + 40, pq.top + 8), hover(pq.left + 10, pq.top + 8)];
  // part of the code selected, in the long line's wrapped part: Ctrl+C's copy is that text alone, as plain text
  const tn = pre.querySelector(".ln").firstChild, rg = document.createRange();
  rg.setStart(tn, 120); rg.setEnd(tn, 140);
  getSelection().removeAllRanges(); getSelection().addRange(rg);
  const dt = new DataTransfer(), ce = new ClipboardEvent("copy", {clipboardData: dt, bubbles: true, cancelable: true});
  pre.dispatchEvent(ce);
  o.codeCopy = [ce.defaultPrevented, dt.getData("text/plain"), dt.getData("text/html"), tn.data.slice(120, 140), rg.getClientRects()[0].top > pq.top + 18];
  getSelection().removeAllRanges();
  // a drag from outside, in the margin past the text, still takes the code block in
  const cb = pre.closest("[data-n]"), cn = +cb.dataset.n, rq = document.getElementById("replies").getBoundingClientRect();
  const mx = rq.right - 4, my = B(cn - 1).top + 4;
  ev(document.getElementById("replies"), "pointerdown", mx, my); ev(document.getElementById("replies"), "mousedown", mx, my);
  moves(document.getElementById("replies"), mx, my, mx - 30, B(cn).bottom - 4);
  o.outsideTakesCode = cb.classList.contains("inarea");
  ev(document.getElementById("replies"), "pointerup", mx - 30, B(cn).bottom - 4);
  o.errs = errs;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaAnywherePage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_ANYWHERE_TEST, budget=5000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def test_a_press_on_text_takes_no_selection_and_a_double_clicks_second_press_draws_too(self):
        # outside code a double click selects nothing (pywebview's style): its second press dragged draws the area
        self.assertEqual((self.o["single"], self.o["double"], self.o["doubleDraws"]), (True, True, True))

    def test_a_drag_from_the_middle_of_a_sentence_frames_three_blocks_with_round_corners(self):
        self.assertEqual(self.o["band"], [True, "10px", ""])  # the rubber band: --r-ctl, no text selected
        self.assertEqual(self.o["framed"], [[[0, 1, 2]], "10px", ["m1#0-2"], 1])

    def test_a_drag_in_an_answer_box_draws_nothing(self):
        self.assertEqual(self.o["boxDrag"], [False, True])

    def test_a_click_under_the_frame_opens_its_box_although_the_page_moved(self):
        self.assertTrue(self.o["lifted"])
        self.assertEqual(self.o["shiftClick"], [["m1#3"], []])

    def test_a_link_opens_on_a_click_and_a_drag_from_it_draws(self):
        self.assertEqual(self.o["linkClick"], ["https://ex.com/r"])
        self.assertEqual(self.o["linkDrag"], [True, 1])

    def test_a_code_blocks_long_line_wraps_and_its_code_selects_natively(self):
        self.assertEqual(self.o["bar"], [0, 0])  # the long line wraps: no sideways bar, nothing to scroll
        self.assertEqual((self.o["codeNative"], self.o["codeDraws"]), (True, False))
        self.assertEqual(self.o["codeClick"], [["m1#4"], True])  # a drag opens no box; a click in place opens its own
        self.assertEqual(self.o["codeCursor"], ["text", "default"])

    def test_ctrl_c_copies_the_selected_code_as_plain_text_in_a_wrapped_line(self):
        handled, plain, markup, want, wrapped = self.o["codeCopy"]
        self.assertEqual((handled, plain, markup), (True, want, ""))  # no line break where the line wraps
        self.assertTrue(wrapped)  # the selection lies on the line's second row

    def test_an_area_drawn_from_outside_takes_the_code_block_in(self):
        self.assertTrue(self.o["outsideTakesCode"])


# The real window's text_select=False (2026-12-02): with pywebview's body { user-select: none } in the page, a code
# block's text is still selectable, and only it: paragraphs, the head and the code block's own head stay unselectable,
# and so does the code while the area or a resize grip is dragged. The area and code block page tests run again under
# that style (AreaAnywherePywebviewPage, CodeAnswerPywebviewPage), so nothing they check changes in the real window.
PYWEBVIEW_SELECT_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "Run this first.\n\n```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```\n\nThen tell me.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const us = el => getComputedStyle(el).userSelect;
  const code = document.querySelector("#replies .para.code"), pre = code.querySelector("pre");
  const o = {styled: [...document.head.querySelectorAll("style")].pop().textContent.includes("user-select: none")};
  o.plain = [us(document.body), us(document.querySelector('#replies .para[data-key="m1#0"]')), us(code), us(code.querySelector("button")),
    us(pre), getComputedStyle(pre).cursor];
  document.body.classList.add("areaing"); o.areaing = us(pre); document.body.classList.remove("areaing");
  document.body.classList.add("sizing"); o.sizing = us(pre); document.body.classList.remove("sizing");
  o.after = us(pre);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class PywebviewSelectPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(PYWEBVIEW_SELECT_TEST, pywebview=True)

    def test_no_error_and_the_style_is_there(self):
        self.assertNotIn("error", self.o)
        self.assertTrue(self.o["styled"])

    def test_only_the_code_blocks_text_is_selectable(self):
        # the cursor: the arrow until the pointer is over the code's characters (codeOnText())
        self.assertEqual(self.o["plain"], ["none", "none", "none", "none", "text", "default"])

    def test_the_code_is_not_selectable_while_the_area_or_a_grip_is_dragged(self):
        self.assertEqual((self.o["areaing"], self.o["sizing"], self.o["after"]), ("none", "none", "text"))


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaAnywherePywebviewPage(AreaAnywherePage):
    @classmethod
    def setUpClass(cls):
        cls.o = page_run(AREA_ANYWHERE_TEST, budget=5000, pywebview=True)


try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


# A right click on a pin's chip renames it (asked 2026-12-29): real mouse and keyboard in headless Edge, the page
# with pywebview's style. Every case fails on the code before, where a right click did nothing.
@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class PinRightClickPage(unittest.TestCase):
    o = None
    SETUP = r"""() => {
      const PINS = [{id: "m0", label: "Old words", when: "09:15", text: "Old words here."},
                    {id: "m1", label: "Second", when: "09:30", text: "Second reply."},
                    {id: "m2#1-2", label: "Plan part", when: "09:40", text: "Intro.\n\nPlan.\n\nEnd.", area: "Plan."}];
      T.names = []; T.views = []; T.pins = []; T.menus = [];
      T_API.pin_name = (sid, id, name) => {
        T.names.push([sid, id, name]);
        const p = PINS.find(p => p.id === id);
        if (name) p.name = name; else delete p.name;
        return Promise.resolve({pins: PINS.map(p => Object.assign({}, p))});
      };
      T_API.pin = (...a) => { T.pins.push(a); return Promise.resolve(null); };
      const sv = showView;
      showView = id => { T.views.push(id); return sv(id); };
      // after the page's own handlers: whether the browser would show its menu
      addEventListener("contextmenu", e => T.menus.push([e.target.tagName, e.defaultPrevented]));
      reply.show({sid: "s1", name: "x", replies: [{id: "m3", when: "10:00", text: "Newest."}], answers: {}, selections: [],
        note: "", pins: PINS.map(p => Object.assign({}, p))});
    }"""
    SEEN = r"""() => {
      const f = document.querySelector("#chips .ren input"), ed = document.querySelector("#chips .editing");
      const ids = [...document.querySelectorAll("#chips .go")].map(b => b.dataset.view);
      return {field: ed ? ed.querySelector(".ren") && [...document.querySelectorAll("#chips .chip")].indexOf(ed) : null,
        value: f && f.value, focus: !!f && document.activeElement === f, view, views: T.views.splice(0),
        names: T.names.slice(), pins: T.pins.splice(0), menus: T.menus.splice(0), ids};
    }"""

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        try:
            path = os.path.join(d, "page.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(page_html("", pywebview=True))
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
                try:
                    cls.o = cls.drive(b.new_page(viewport={"width": 800, "height": 600}), "file:///" + path.replace("\\", "/"))
                finally:
                    b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @classmethod
    def drive(cls, pg, url):
        pg.goto(url)
        pg.evaluate(cls.SETUP)
        pg.wait_for_timeout(100)
        o = {"tip": pg.evaluate("""() => document.querySelector('#chips .go[data-view="m1"]').dataset.tip""")}

        def at(sel):
            r = pg.locator("#chips " + sel).bounding_box()
            return r["x"] + r["width"] / 2, r["y"] + r["height"] / 2

        def right(sel, name):
            if not pg.locator("#chips " + sel).count():  # no such field (the code before): this case fails alone
                o[name] = {"field": None, "value": None, "focus": False, "view": None, "views": [], "names": [],
                           "pins": [], "menus": [], "ids": []}
                return
            x, y = at(sel)
            pg.mouse.click(x, y, button="right")
            pg.wait_for_timeout(60)
            o[name] = pg.evaluate(cls.SEEN)

        def esc():
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(40)
            pg.evaluate(cls.SEEN)

        right('.go[data-view="m1"] .w', "words")  # on Latest: the field opens on m1 at once, Latest still shown
        esc()
        right('.go[data-view="m0"] svg', "glyph")
        esc()
        right('.x[data-unpin="m1"]', "x")  # the x renames too, never unpins
        esc()
        right('.go[data-view="m2#1-2"] .w', "part")  # a framed part's pin
        esc()
        x, y = at('.go[data-view="m0"]')
        pg.mouse.click(x, y)  # m0 shown, then a right click on m1: renamed without being shown
        pg.wait_for_timeout(700)
        pg.evaluate(cls.SEEN)
        right('.go[data-view="m1"] .w', "other")
        pg.keyboard.type("Kept name")
        right('.go[data-view="m0"] .w', "while")  # m1's field is left as typed, then m0's opens
        pg.keyboard.type("typed")
        right(".ren input", "inside")  # in the field: the usual text menu, the field not opened again
        o["inside"]["same"] = pg.evaluate("() => (document.querySelector('#chips .ren input') || {}).value")
        right(".ren .clr", "clear")  # its clear x: nothing
        esc()
        right('.go[data-view=""]', "latest")  # Latest: nothing, no menu
        x, y = at('.go[data-view="m1"]')
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x + 30, y, steps=6)
        o["dragOn"] = pg.evaluate("() => !!grab && grab.on")
        pg.mouse.down(button="right")
        pg.mouse.up(button="right")
        pg.wait_for_timeout(60)
        o["drag"] = pg.evaluate(cls.SEEN)  # during a drag: nothing
        pg.mouse.up()
        pg.wait_for_timeout(300)
        pg.evaluate(cls.SEEN)
        for k in ("Shift+F10", "ContextMenu"):  # on a focused chip, the keyboard's menu keys do the same
            pg.evaluate("""() => document.querySelector('#chips .go[data-view="m2#1-2"]').focus()""")
            pg.keyboard.press(k)
            pg.wait_for_timeout(60)
            o[k] = pg.evaluate(cls.SEEN)
            esc()
        return o

    def test_the_tooltip_names_both_ways(self):
        self.assertTrue(self.o["tip"].endswith("\nDouble-click or right-click to rename it."))

    def assertRenames(self, s, chip, view=None):
        self.assertEqual((s["field"], s["value"], s["focus"]), (chip, "", True))
        self.assertEqual((s["view"], s["views"], s["pins"]), (view, [], []))  # nothing shown, nothing unpinned
        self.assertTrue(s["menus"] and all(m[1] for m in s["menus"]), s["menus"])  # no browser menu

    def test_a_right_click_on_the_words_or_the_glyph_opens_the_field(self):
        self.assertRenames(self.o["words"], 2)  # chips: Latest, m0, m1, the part
        self.assertRenames(self.o["glyph"], 1)

    def test_a_right_click_on_the_x_renames_and_never_unpins(self):
        self.assertRenames(self.o["x"], 2)
        self.assertEqual(self.o["x"]["ids"], ["", "m0", "m2#1-2"])  # m1's chip is the field; the pin stays

    def test_a_framed_parts_pin_is_renamed_too(self):
        self.assertRenames(self.o["part"], 3)

    def test_another_pin_is_renamed_without_being_shown(self):
        self.assertRenames(self.o["other"], 2, view="m0")

    def test_while_another_is_renamed_that_one_is_kept_then_this_one_opens(self):
        w = self.o["while"]
        self.assertEqual(w["names"][-1], ["s1", "m1", "Kept name"])
        self.assertRenames(w, 1, view="m0")

    def test_inside_the_field_the_text_menu_stays_and_the_field_is_not_restarted(self):
        i = self.o["inside"]
        self.assertEqual((i["field"], i["value"], i["same"], i["focus"]), (1, "typed", "typed", True))
        self.assertEqual([m[1] for m in i["menus"]], [False])
        c = self.o["clear"]
        self.assertEqual((c["field"], c["value"]), (1, "typed"))
        self.assertTrue(all(m[1] for m in c["menus"]))

    def test_latest_does_nothing_and_shows_no_menu(self):
        s = self.o["latest"]
        self.assertEqual((s["field"], s["views"], s["pins"]), (None, [], []))
        self.assertTrue(s["menus"] and all(m[1] for m in s["menus"]))

    def test_during_a_drag_nothing_opens(self):
        self.assertTrue(self.o["dragOn"])  # the chip was being dragged
        s = self.o["drag"]
        self.assertEqual((s["field"], s["views"], s["pins"]), (None, [], []))
        self.assertTrue(s["menus"] and all(m[1] for m in s["menus"]), s["menus"])

    def test_the_menu_key_and_shift_f10_on_a_focused_chip(self):
        self.assertRenames(self.o["Shift+F10"], 3, view="m0")
        self.assertRenames(self.o["ContextMenu"], 3, view="m0")


# Real mouse and keyboard on the page with pywebview's style (Edge driven by playwright): a drag on the code selects
# part of it with no box and no area, a double click a word, a triple click a line; Ctrl+C puts that text alone on the
# clipboard; a click in place opens the code block's Answer box; its head only folds it.
@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class PywebviewMousePage(unittest.TestCase):
    o = None
    IGNORE = None  # Playwright's own launch flags to leave out
    R = "Run this first.\n\n```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```\n\nThen tell me."

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        try:
            path = os.path.join(d, "page.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write(page_html("", pywebview=True))
            with sync_playwright() as pw:
                b = pw.chromium.launch(executable_path=EDGE, headless=True, ignore_default_args=cls.IGNORE,
                                       args=SAFE_FLAGS)
                try:
                    cls.o = cls.drive(b.new_page(viewport={"width": 800, "height": 600}), "file:///" + path.replace("\\", "/"))
                finally:
                    b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    @classmethod
    def drive(cls, pg, url):
        pg.goto(url)
        pg.evaluate("""r => { reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: r}], answers: {},
          selections: [], note: "", pins: []});
          window.copied = []; addEventListener("copy", e => copied.push([e.defaultPrevented, e.clipboardData.getData("text/plain"),
          e.clipboardData.getData("text/html")])); }""", cls.R)
        pg.wait_for_timeout(100)
        seen = """() => ({sel: getSelection().toString(), rows: [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for),
          area: document.getElementById("area").hidden, framed: document.querySelectorAll(".agroup").length,
          open: document.querySelector("#replies .para.code").classList.contains("open")})"""
        q = pg.locator("#replies .para.code pre").bounding_box()
        x, y = q["x"] + 44, q["y"] + 8  # on "Get-ChildItem", the first line (its indent, x + 30, draws the area)
        o = {}
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x + 100, y, steps=10)
        pg.mouse.up()
        pg.wait_for_timeout(50)
        o["drag"] = pg.evaluate(seen)
        pg.keyboard.press("Control+c")
        pg.wait_for_timeout(50)
        o["copy"] = pg.evaluate("() => copied.slice()")
        pg.mouse.dblclick(x + 4, y)
        pg.wait_for_timeout(50)
        o["double"] = pg.evaluate(seen)
        pg.mouse.click(x, y, click_count=3)
        pg.wait_for_timeout(50)
        o["triple"] = pg.evaluate(seen)
        pg.evaluate("() => getSelection().removeAllRanges()")
        pg.wait_for_timeout(50)
        o["before"] = pg.evaluate(seen)
        pg.mouse.click(x, y + 18)  # in place, on the second line
        pg.wait_for_timeout(50)
        o["click"] = pg.evaluate(seen)
        o["focus"] = pg.evaluate("() => !!document.activeElement.closest('.ansrow[data-for=\"m1#1\"]')")
        h = pg.locator("#replies .para.code > button:not(.ccopy)").bounding_box()
        pg.mouse.click(h["x"] + 40, h["y"] + h["height"] / 2)
        pg.wait_for_timeout(50)
        o["fold"] = pg.evaluate(seen)
        # asked 2026-12-13: a press off the code's characters draws the area at once, also inside the block: the room
        # right of a line, its indent, the gap between two lines, the head row; the pointer says which
        pg.mouse.click(h["x"] + 40, h["y"] + h["height"] / 2)  # open again
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(50)
        q = pg.locator("#replies .para.code pre").bounding_box()
        mid = """() => ({drawing: document.body.classList.contains("drawing"), sel: getSelection().toString(),
          cursor: getComputedStyle(document.querySelector("#replies .para.code pre")).cursor})"""
        o["room"] = {}
        for name, (px, py), (qx, qy) in (("right", (q["x"] + q["width"] - 30, q["y"] + 8), (q["x"] + q["width"] - 160, q["y"] + 26)),
                                         ("indent", (q["x"] + 12, q["y"] + 26), (q["x"] + 12, q["y"] + 4)),
                                         ("gap", (q["x"] + 60, q["y"] + 18), (q["x"] + 200, q["y"] + 18)),
                                         ("head", (h["x"] + 200, h["y"] + h["height"] / 2), (h["x"] + 200, q["y"] + 26)),
                                         ("text", (x, y), (x + 100, y))):
            pg.mouse.move(px, py)
            pg.wait_for_timeout(30)
            hover = pg.evaluate(mid)["cursor"]
            pg.mouse.down()
            pg.mouse.move(qx, qy, steps=8)
            m = pg.evaluate(mid)
            pg.mouse.up()
            pg.wait_for_timeout(50)
            o["room"][name] = [hover, m["drawing"], bool(m["sel"].strip()), pg.evaluate(seen)["open"]]
            pg.keyboard.press("Escape")
            pg.evaluate("() => getSelection().removeAllRanges()")
            pg.wait_for_timeout(50)
        return o

    def test_a_press_off_the_codes_characters_draws_the_area_at_once_inside_the_block(self):
        r = self.o["room"]
        # [the pointer before the press, drawing mid-drag, text selected, the block still open]
        self.assertEqual(r["right"], ["default", True, False, True])
        self.assertEqual(r["indent"], ["default", True, False, True])
        self.assertEqual(r["gap"], ["default", True, False, True])
        self.assertEqual(r["head"][1:], [True, False, True])  # the head keeps the hand: a click there folds
        self.assertEqual(r["text"], ["text", False, True, True])

    def test_a_drag_on_the_code_selects_part_of_it_with_no_box_and_no_area(self):
        d = self.o["drag"]
        self.assertTrue(d["sel"] and d["sel"] in "Get-ChildItem -Recurse", d["sel"])
        self.assertEqual((d["rows"], d["area"], d["framed"]), ([], True, 0))

    def test_ctrl_c_copies_the_selected_code_as_plain_text(self):
        self.assertEqual(self.o["copy"], [[True, self.o["drag"]["sel"], ""]])

    def test_a_double_click_selects_a_word_and_a_triple_click_a_line(self):
        w = self.o["double"]["sel"]
        self.assertTrue(w and " " not in w.strip() and w.strip() in "Get-ChildItem", w)
        self.assertEqual(self.o["triple"]["sel"].strip(), "Get-ChildItem -Recurse")
        self.assertEqual((self.o["double"]["rows"], self.o["triple"]["rows"]), ([], []))

    def test_a_click_in_place_opens_the_code_blocks_answer_box(self):
        self.assertEqual(self.o["before"]["rows"], [])
        self.assertEqual(self.o["click"]["rows"], ["m1#1"])
        self.assertTrue(self.o["focus"])

    def test_the_head_only_folds(self):
        self.assertEqual((self.o["fold"]["open"], self.o["fold"]["rows"]), (False, ["m1#1"]))


# A code block answered (asked 2026-12-02), in the real page (headless Edge, events dispatched to the page): its hint
# says a click answers it; a press released in place on its code opens its box under it, caret in it, a second closes
# it while empty; a drag on its code, or a click while part of it is selected, opens nothing; its head folds it and
# opens no box; Tab and Shift+Tab reach it; its answer is a draft, comes back after a redraw, and Send to Session takes
# it between the blocks around it, with the fenced source as its passage and the closing fence as its line.
CODE_ANSWER_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const R = "Run this first.\n\n```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```\n\nThen tell me.";
  const st = answers => ({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers, selections: [], note: "", pins: []});
  reply.show(st({}));
  await later(50);
  const ev = (el, type, x, y, o) => { const e = new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, Object.assign({bubbles: true,
    cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
    isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}, o)); el.dispatchEvent(e); return e; };
  const click = (el, x, y, x1 = x, y1 = y) => {
    ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y);
    if (x1 !== x || y1 !== y) for (let k = 1; k <= 5; k++) ev(el, "pointermove", x + (x1 - x) * k / 5, y + (y1 - y) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
  };
  const rows = () => [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for);
  const typeIn = (t, v) => { t.value = v; t.dispatchEvent(new Event("input", {bubbles: true})); };
  const key = (t, k, shift) => t.dispatchEvent(new KeyboardEvent("keydown", {key: k, shiftKey: !!shift, bubbles: true, cancelable: true}));
  const code = document.querySelector("#replies .para.code"), pre = code.querySelector("pre");
  const o = {tip: code.dataset.tip, key: code.dataset.key};
  let q = pre.getBoundingClientRect();
  // a click in place on its code: its box under it, caret in it; a second click closes it while empty
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  const ae = document.activeElement;
  o.opened = [rows(), ae.closest(".ansrow") && ae.closest(".ansrow").previousElementSibling === code, code.dataset.tip === undefined];
  ae.blur();
  await later(20);
  o.leftEmpty = rows();
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  o.secondCloses = rows();
  document.activeElement.blur();
  // a real press moves the keyboard out of the box before the click: the press on its own block must not close the
  // box (the click would open it again), the click closes it; left by blur alone (a click outside) it goes at once
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  const open1 = rows();
  ev(pre, "pointerdown", q.left + 44, q.top + 8); ev(pre, "mousedown", q.left + 44, q.top + 8);
  document.activeElement.blur();
  await later(20);
  const duringPress = rows();
  ev(pre, "pointerup", q.left + 44, q.top + 8); ev(pre, "mouseup", q.left + 44, q.top + 8); ev(pre, "click", q.left + 44, q.top + 8);
  await later(30);
  o.realSecond = [open1, duringPress, rows()];
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  document.activeElement.blur();  // a click outside: the box has lost the keyboard
  await later(20);
  o.outside = rows();
  // another block: its press takes the keyboard from this empty box, which goes; the click opens the other's
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  const a0 = document.querySelector('#replies .para[data-key="m1#0"]'), a0q = a0.getBoundingClientRect();
  ev(a0, "pointerdown", a0q.left + 30, a0q.top + 8); ev(a0, "mousedown", a0q.left + 30, a0q.top + 8);
  document.activeElement.blur();
  await later(20);
  ev(a0, "pointerup", a0q.left + 30, a0q.top + 8); ev(a0, "mouseup", a0q.left + 30, a0q.top + 8); ev(a0, "click", a0q.left + 30, a0q.top + 8);
  await later(30);
  o.another = rows();
  document.activeElement.blur();
  await later(20);
  // an answer with text stays when left
  click(pre, q.left + 44, q.top + 8);
  await later(20);
  typeIn(document.activeElement, "keep");
  document.activeElement.blur();
  await later(20);
  o.withText = rows();
  typeIn(document.querySelector('.ansrow[data-for="m1#1"] .ans'), "");
  document.querySelector('.ansrow[data-for="m1#1"] .ans').focus();
  document.activeElement.blur();
  await later(20);
  o.emptied = rows();
  // a drag on its code: nothing opens, no area
  click(pre, q.left + 44, q.top + 8, q.left + 160, q.top + 26);
  await later(20);
  o.drag = [rows(), document.getElementById("area").hidden];
  // part of its code selected (as a native drag leaves it), then the click that ends it: nothing opens
  const tn = pre.querySelector(".ln").firstChild, rg = document.createRange(); rg.setStart(tn, 4); rg.setEnd(tn, 12);
  getSelection().removeAllRanges(); getSelection().addRange(rg);
  ev(pre, "click", q.left + 44, q.top + 8);
  await later(20);
  o.selected = rows();
  getSelection().removeAllRanges();
  // its head folds it and opens no box; a second press opens it again
  const head = code.querySelector("button"), hq = head.getBoundingClientRect();
  click(head, hq.left + 40, hq.top + 10);
  await later(20);
  o.fold = [code.classList.contains("open"), rows()];
  click(head, hq.left + 40, hq.top + 10);
  await later(20);
  o.unfold = [code.classList.contains("open"), rows()];
  // Tab from the first paragraph's box reaches the code block's, Tab again the next paragraph's, Shift+Tab back
  const p0 = document.querySelector('#replies .para[data-key="m1#0"]'), p0q = p0.getBoundingClientRect();
  click(p0, p0q.left + 30, p0q.top + p0q.height / 2);
  await later(20);
  typeIn(document.activeElement, "first");
  key(document.activeElement, "Tab");
  await later(20);
  o.tab1 = document.activeElement.closest(".ansrow").dataset.for;
  typeIn(document.activeElement, "Use -File too.");
  key(document.activeElement, "Tab");
  await later(20);
  o.tab2 = document.activeElement.closest(".ansrow").dataset.for;
  typeIn(document.activeElement, "last");
  key(document.activeElement, "Tab", true);
  await later(20);
  o.back = document.activeElement.closest(".ansrow").dataset.for;
  document.activeElement.blur();
  await later(400);
  o.draft = T.drafts.filter(d => d[1] === "m1#1").slice(-1)[0];
  o.count = document.getElementById("count").textContent;
  // a redraw brings its answer back in its box
  const kept = {};
  for (const [, k, passage, text] of T.drafts) { if (text) kept[k] = {text, passage}; else delete kept[k]; }
  reply.show(st(kept));
  await later(50);
  const cb = document.querySelector('.ansrow[data-for="m1#1"] .ans');
  o.redrawn = [rows(), cb && cb.value];
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends[0][1];
  o.errs = errs;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class CodeAnswerPage(unittest.TestCase):
    o = None
    R = "Run this first.\n\n```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```\n\nThen tell me."

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CODE_ANSWER_TEST, budget=6000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def test_its_hint_says_a_click_answers_it(self):
        self.assertEqual((self.o["tip"], self.o["key"]), ("Click to answer this item", "m1#1"))

    def test_a_click_on_its_code_opens_its_box_under_it_and_a_second_closes_it_empty(self):
        self.assertEqual(self.o["opened"], [["m1#1"], True, True])  # under it, caret in it; no hint while open
        self.assertEqual(self.o["leftEmpty"], [])  # left empty (a click outside) it goes at once, as an area's does
        self.assertEqual(self.o["secondCloses"], [])

    def test_a_press_on_its_own_block_closes_an_empty_box_once_and_another_block_replaces_it(self):
        self.assertEqual(self.o["realSecond"], [["m1#1"], ["m1#1"], []])  # the press keeps it, the click closes it
        self.assertEqual(self.o["outside"], [])
        self.assertEqual(self.o["another"], ["m1#0"])

    def test_a_box_with_text_stays_when_left_and_goes_when_emptied_and_left(self):
        self.assertEqual(self.o["withText"], ["m1#1"])
        self.assertEqual(self.o["emptied"], [])

    def test_a_drag_or_a_selection_on_its_code_opens_nothing(self):
        self.assertEqual(self.o["drag"], [[], True])
        self.assertEqual(self.o["selected"], [])

    def test_its_head_folds_it_and_opens_no_box(self):
        self.assertEqual(self.o["fold"], [False, []])
        self.assertEqual(self.o["unfold"], [True, []])

    def test_tab_and_shift_tab_reach_it(self):
        self.assertEqual((self.o["tab1"], self.o["tab2"], self.o["back"]), ("m1#1", "m1#2", "m1#1"))

    def test_its_answer_is_a_draft_counted_and_back_after_a_redraw(self):
        sid, key, passage, text = self.o["draft"]
        self.assertEqual((sid, key, passage, text), ("s1", "m1#1", "```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```", "Use -File too."))
        self.assertEqual(self.o["count"], "3 answers")
        self.assertEqual(self.o["redrawn"], [["m1#0", "m1#1", "m1#2"], "Use -File too."])

    def test_send_takes_it_between_its_neighbours(self):
        self.assertEqual([(a["key"], a["text"], a["line"]) for a in self.o["sent"]],
                         [("m1#0", "first", 0), ("m1#1", "Use -File too.", 5), ("m1#2", "last", 7)])

    def test_its_answer_goes_after_the_whole_quoted_code_block_named_by_its_first_line(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", self.R, None)
        self.assertEqual(p.reply_text("s1", self.o["sent"]).split("\n")[2:],
                         ["> Run this first.", "", 'My answer to "Run this first.": first', "",
                          "> ```powershell", "> Get-ChildItem -Recurse", "> Sort-Object Length", "> ```", "",
                          'My answer to "Get-ChildItem -Recurse": Use -File too.', "",
                          "> Then tell me.", "", 'My answer to "Then tell me.": last'])

    def test_its_pictures_are_numbered_in_reading_order(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", self.R, None)
        src = "```powershell\nGet-ChildItem -Recurse\nSort-Object Length\n```"
        answers = [{"key": "m1#0", "passage": "Run this first.", "text": "\ue000C:\\s\\a.png\ue001", "files": [r"C:\s\a.png"], "line": 0},
                   {"key": "m1#1", "passage": src, "text": "see \ue000C:\\s\\b.png\ue001", "files": [r"C:\s\b.png"], "line": 5},
                   {"key": "m1#2", "passage": "Then tell me.", "text": "\ue000C:\\s\\c.png\ue001", "files": [r"C:\s\c.png"], "line": 7}]
        lines = p.reply_text("s1", answers).split("\n")
        self.assertIn('My answer to "Get-ChildItem -Recurse": see [Image 2]', lines)
        self.assertEqual(lines.index("> ```") + 2, lines.index('My answer to "Get-ChildItem -Recurse": see [Image 2]'))
        self.assertIn('My answer to "Then tell me.": [Image 3]', lines)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class CodeAnswerPywebviewPage(CodeAnswerPage):
    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CODE_ANSWER_TEST, budget=6000, pywebview=True)


# A code block of one very long line (with spaces, and with none) beside a short two-line one, at the reply window's
# own width (REPLY_W 820): every head measured open and folded, then a click and a drag on the long block's code.
LONG_CODE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const words = "I read your reply of 22:57 and wrote my answers inside it, each under the part it is about (your reply " +
    "is quoted, my answers are not). Read every answer as said about the quoted text right above it; a part I did not " +
    "comment on stands as written, and a question I did not answer is still open, so ask it again if you need it.";
  const solid = "x".repeat(330);
  const R = "Before.\n\n```\n" + words + "\n```\n\n```\n" + solid + "\n```\n\n```powershell\nGet-ChildItem\nSort-Object\n```\n\n| " + words + "\n\nAfter.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(80);
  const r = el => el.getBoundingClientRect();
  const mid = q => (q.top + q.bottom) / 2;
  const codes = [...document.querySelectorAll("#replies .para.code")];
  const box = r(document.getElementById("replies"));
  const head = c => {
    const b = c.querySelector(":scope > button"), [k, n] = b.querySelectorAll("span:not(.first)"), f = b.querySelector(".first");
    const pre = c.querySelector("pre"), sv = b.querySelector("svg"), qb = r(b), qk = r(k), qn = r(n), qp = r(pre), qf = r(f);
    const open = c.classList.contains("open");
    return {label: k.textContent, count: n.textContent, kh: qk.height, nh: qn.height, kw: qk.width, nw: qn.width,
      bh: qb.height, inHead: [qk, qn, r(sv)].every(q => q.top >= qb.top - .5 && q.bottom <= qb.bottom + .5),
      overCode: open && (qk.bottom > qp.top + .5 || qn.bottom > qp.top + .5),
      centres: [r(sv), qk, qn, qf].map(q => Math.round(mid(q) * 2) / 2),
      firstShown: !open && qf.width > 0 && qf.right <= qb.right + .5, firstCut: f.scrollWidth > f.clientWidth,
      within: r(c).right <= box.right + .5, scrolls: open ? pre.scrollWidth > pre.clientWidth : null, ...open ? rowsOf(pre) : {}};
  };
  // the first line's rows as drawn: how many, and how far its second row starts right of its first, in characters
  const rowsOf = el => {
    const t = el.querySelector(".ln").firstChild, g = document.createRange();
    g.selectNodeContents(t);
    const qs = [...g.getClientRects()].filter((q, i, all) => q.width && all.findIndex(z => z.width && Math.abs(z.top - q.top) < 2) === i);  // one per row
    g.setStart(t, 0); g.setEnd(t, 1);
    const ch = g.getBoundingClientRect().width;
    return {ws: getComputedStyle(el).whiteSpace, rows: qs.length, hang: qs.length > 1 ? Math.round((qs[1].left - qs[0].left) / ch * 10) / 10 : null};
  };
  const pipe = document.querySelector("#replies .para.pre");
  const o = {errs, open: codes.map(head), pipe: Object.assign({scrolls: pipe.scrollWidth > pipe.clientWidth, within: r(pipe).right <= box.right + .5}, rowsOf(pipe))};
  // the long block's first line of code is its own, not under the head's text: what the pointer meets there is the pre
  const pre = codes[0].querySelector("pre"), q = r(pre);
  const at = document.elementFromPoint(q.left + 4, q.top + 9);
  o.hit = !!(at && at.closest("pre") === pre);
  o.select = getComputedStyle(pre).userSelect;
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, {bubbles: true,
    cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
    isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const press = (el, x, y, x1 = x, y1 = y) => {
    ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y);
    if (x1 !== x || y1 !== y) for (let k = 1; k <= 5; k++) ev(el, "pointermove", x + (x1 - x) * k / 5, y + (y1 - y) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
  };
  const rows = () => [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for);
  press(pre, q.left + 44, q.top + 9, q.left + 200, q.top + 9);
  await later(20);
  o.drag = [rows(), document.getElementById("area").hidden];
  press(pre, q.left + 44, q.top + 9);
  await later(20);
  o.click = rows();
  document.activeElement.blur();
  await later(20);
  for (const c of document.querySelectorAll("#replies .para.code")) c.querySelector(":scope > button").click();
  await later(250);
  o.folded = [...document.querySelectorAll("#replies .para.code")].map(head);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LongCodeHeadPage(unittest.TestCase):
    """A code block's head is drawn the same whatever its lines' length (2026-12-04: one long line squeezed "code"
    and "1 line" into one-letter columns, read top to bottom over the code): label and count one line each, never
    over the code, every head's pieces on one centre; the long line wraps inside its own block (2026-12-18)."""
    o = None
    PYWEBVIEW = False

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(LONG_CODE_TEST, size="820,900", budget=6000, pywebview=cls.PYWEBVIEW)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def heads(self):
        return [("open", i, h) for i, h in enumerate(self.o["open"])] + [("folded", i, h) for i, h in enumerate(self.o["folded"])]

    def test_label_and_count_one_line_each_as_a_short_blocks(self):
        short = self.o["open"][2]
        self.assertEqual([h["label"] for h in self.o["open"]], ["code", "code", "powershell"])
        self.assertEqual([h["count"] for h in self.o["open"]], ["1 line", "1 line", "2 lines"])
        for state, i, h in self.heads():
            with self.subTest(state=state, block=i):
                self.assertLess(h["kh"], 20)
                self.assertEqual((h["kh"], h["nh"]), (short["kh"], short["nh"]))
                self.assertGreater(h["kw"], 20)  # "code" whole, not a one-letter column
                self.assertGreater(h["nw"], 25)  # "1 line" whole
                self.assertEqual(h["bh"], 34)
                self.assertTrue(h["inHead"])
                self.assertFalse(h["overCode"])

    def test_every_heads_pieces_share_one_centre(self):
        for state, i, h in self.heads():
            with self.subTest(state=state, block=i):
                self.assertLessEqual(max(h["centres"]) - min(h["centres"]), 1, h["centres"])

    def test_a_long_line_wraps_inside_its_block_hanging_from_its_start(self):
        # asked 2026-12-18: prose in a code block needed long sideways scrolls; its lines wrap at the block's width (a
        # word too long for a row, 330 x's, anywhere), the rows after the first 2 characters in (fails on the old
        # white-space: pre, where the line is one row scrolling sideways)
        self.assertEqual([h["scrolls"] for h in self.o["open"]], [False, False, False])
        self.assertEqual([h["ws"] for h in self.o["open"]], ["pre-wrap"] * 3)
        self.assertEqual([h["rows"] > 1 for h in self.o["open"]], [True, True, False])
        self.assertEqual([h["hang"] for h in self.o["open"]], [2, 2, None])
        self.assertTrue(all(h["within"] for h in self.o["open"] + self.o["folded"]))

    def test_a_pipe_line_kept_as_written_wraps_the_same_way(self):
        p = self.o["pipe"]
        self.assertEqual((p["scrolls"], p["ws"], p["rows"] > 1, p["hang"], p["within"]), (False, "pre-wrap", True, 2, True))

    def test_folded_the_first_line_shows_cut_in_the_room_left(self):
        self.assertEqual([h["firstShown"] for h in self.o["folded"]], [True, True, True])
        self.assertEqual([h["firstCut"] for h in self.o["folded"]], [True, True, False])

    def test_its_code_is_a_click_target_and_a_drag_on_it_selects(self):
        self.assertTrue(self.o["hit"])
        self.assertEqual(self.o["drag"], [[], True])
        self.assertEqual(self.o["click"], ["m1#1"])
        if self.PYWEBVIEW:
            self.assertEqual(self.o["select"], "text")


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LongCodeHeadPywebviewPage(LongCodeHeadPage):
    PYWEBVIEW = True


# Copy in a code block's head (asked 2026-12-11): in the corner, outside the scrolling code, the code's own text only,
# and a press never opens a box, folds, draws the area or selects.
CODE_COPY_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const solid = "x".repeat(330), code = "if (a < b && c) {\n    run(\"q\");\n}\n\n  tail  ";
  const R = "Before.\n\n```js\n" + code + "\n```\n\n```\n" + solid + "\n```\n\nAfter.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(80);
  const r = el => el.getBoundingClientRect();
  const codes = () => [...document.querySelectorAll("#replies .para.code")];
  const btn = c => c.querySelector(".ccopy");
  const rows = () => [...document.querySelectorAll("#replies .ansrow")].length;
  const o = {errs, n: codes().length, labels: codes().map(c => btn(c) && btn(c).textContent)};
  const geo = c => { const b = r(btn(c)), cr = r(c), h = r(c.querySelector(":scope > button:not(.ccopy)")), pre = r(c.querySelector("pre")), f = r(c.querySelector(".first"));
    return {right: Math.round(cr.right - b.right), top: Math.round(b.top - cr.top), inHead: b.bottom <= h.bottom + .5 && b.top >= h.top - .5,
      overCode: b.bottom > pre.top + .5, left: b.left, firstRight: f.right, w: Math.round(b.width), h: Math.round(b.height), cursor: getComputedStyle(btn(c)).cursor}; };
  o.open = codes().map(geo);
  const pre = codes()[1].querySelector("pre");
  const g0 = r(btn(codes()[1]));
  pre.scrollLeft = 250; await later(30);  // the long line wraps (2026-12-18): nothing scrolls, Copy stays put
  const g1 = r(btn(codes()[1]));
  o.scrolled = [pre.scrollLeft, g0.left === g1.left && g0.top === g1.top];
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, {bubbles: true,
    cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
    isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const press = (el, x1, y1) => { const q = r(el), x = q.left + 8, y = q.top + 8; x1 = x1 ?? x; y1 = y1 ?? y; ev(el, "pointerdown", x, y);
    const md = ev(el, "mousedown", x, y); for (let k = 1; k <= 5; k++) ev(el, "pointermove", x + (x1 - x) * k / 5, y + (y1 - y) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x, y); ev(el, "click", x, y); return md; };
  const c0 = codes()[0];
  o.prevented = !press(btn(c0), r(btn(c0)).left + 30, r(btn(c0)).top + 30);  // a press with a drag: no area, nothing selected
  await later(300);
  o.codes = (T.codes || []).slice();
  o.face = [btn(codes()[0]).textContent, btn(codes()[0]).classList.contains("done"), btn(codes()[1]).textContent];
  o.after = {rows: rows(), open: codes().map(c => c.classList.contains("open")), area: document.getElementById("area").hidden,
    sel: String(getSelection()), box: document.activeElement.className, sends: (T.sends || []).length, copies: (T.copies || []).length};
  // a redraw keeps the word; later it goes
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(30);
  o.redraw = btn(codes()[0]).textContent;
  await later(2300);
  o.gone = btn(codes()[0]).textContent;
  // folded: still copies the whole code
  codes()[0].querySelector(":scope > button:not(.ccopy)").click(); await later(250);
  const f = r(codes()[0].querySelector(".first")), b = r(btn(codes()[0]));
  o.folded = {open: codes()[0].classList.contains("open"), clear: f.right <= b.left + .5, shown: f.width > 0};
  press(btn(codes()[0])); await later(300);
  o.codes2 = T.codes.length;
  o.stillFolded = !codes()[0].classList.contains("open"); o.rows2 = rows();
  // refused: the button says so and stays until the next press
  T.codeOk = false; press(btn(codes()[1])); await later(300);
  o.failed = [btn(codes()[1]).textContent, btn(codes()[1]).classList.contains("err"), btn(codes()[1]).dataset.tip];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class CodeCopyPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CODE_COPY_TEST, size="820,900", budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def test_every_code_block_has_it_at_the_heads_right_end_over_no_code(self):
        self.assertEqual((self.o["n"], self.o["labels"]), (2, ["Copy", "Copy"]))
        for g in self.o["open"]:
            self.assertEqual((g["right"], g["top"], g["inHead"], g["overCode"], g["w"], g["h"], g["cursor"]), (9, 8, True, False, 64, 20, "pointer"), g)

    def test_it_stays_in_the_corner_and_a_long_line_wraps_under_it(self):
        self.assertEqual(self.o["scrolled"], [0, True])

    def test_a_press_copies_exactly_the_code_and_touches_nothing_else(self):
        self.assertEqual(self.o["codes"], ["if (a < b && c) {\n    run(\"q\");\n}\n\n  tail  "])
        self.assertTrue(self.o["prevented"])
        self.assertEqual(self.o["face"], ["Copied", True, "Copy"])
        a = self.o["after"]
        self.assertEqual((a["rows"], a["open"], a["area"], a["sel"], a["sends"], a["copies"]), (0, [True, True], True, "", 0, 0))
        self.assertNotIn("ans", a["box"])

    def test_the_word_survives_a_redraw_and_goes_by_itself(self):
        self.assertEqual((self.o["redraw"], self.o["gone"]), ("Copied", "Copy"))

    def test_folded_it_is_there_the_first_line_clear_of_it_and_it_copies_the_whole_code(self):
        self.assertEqual(self.o["folded"], {"open": False, "clear": True, "shown": True})
        self.assertEqual((self.o["codes2"], self.o["stillFolded"], self.o["rows2"]), (2, True, 0))

    def test_a_refused_copy_says_not_copied_until_the_next_press(self):
        self.assertEqual(self.o["failed"], ["Not copied", True, "Not copied. Try again."])


CODE_LINKS_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const errs = [];
addEventListener("error", e => errs.push(e.message));
(async () => {
  const code = "cd C:\\x\\plain dir\ncurl https://example.com/api?q=1&r=2, then (https://example.org/x).\nsee C:\\x\\missing.txt and plain.txt";
  const R = "Open `https://partner.example.com/dev/` and `https://addons.example.org/developers/`.\n\n" +
    "Plain https://example.net/p. and `C:\\x\\plain.txt` and `\\\\srv\\share\\plain.txt` and `C:\\x\\missing.txt`.\n\n" +
    "```\n" + code + "\nfile:///C:/x/plain.png\n```\n\nAfter.";
  T.copiedCode = [];
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(120);
  const r = el => el.getBoundingClientRect();
  const o = {errs};
  const links = () => [...document.querySelectorAll("#replies a.lnk")].map(a => [a.textContent, a.dataset.url || "", a.classList.contains("cl"), !!a.closest("code"), !!a.closest("pre")]);
  o.links = links();
  o.asked = [].concat(...T.asked).sort();
  o.cands = document.querySelectorAll("#replies span.cand").length;
  const first = document.querySelector("#replies code a.lnk.cl");
  const cs = el => getComputedStyle(el);
  o.look = {cursor: cs(first).cursor, color: cs(first).color, line: cs(first).textDecorationLine, code: cs(first.closest("code")).fontFamily.includes("Cascadia"),
    bg: cs(first.closest("code")).backgroundColor !== "rgba(0, 0, 0, 0)", plainLine: cs(document.querySelector("#replies .para a.lnk:not(.cl)")).textDecorationLine};
  o.pre = document.querySelector("#replies .code pre").textContent;
  // a click: the address opens, no box, no area, no fold; any other place in the block still answers
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, {bubbles: true,
    cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
    isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const press = el => { const q = r(el), x = q.left + 6, y = q.top + q.height / 2; ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y); ev(el, "pointerup", x, y); ev(el, "mouseup", x, y); ev(el, "click", x, y); };
  const boxes = () => document.querySelectorAll("#replies .ansrow").length;
  const state = () => ({boxes: boxes(), area: document.getElementById("area").hidden, open: document.querySelector("#replies .para.code").classList.contains("open")});
  for (const a of document.querySelectorAll("#replies a.lnk")) { T.links.length = 0; press(a); await later(30); (o.clicks = o.clicks || []).push([a.textContent, T.links.slice(), state()]); }
  // elsewhere in the same paragraph / code block a click still answers
  const para = document.querySelector("#replies .para:not(.code)");
  press(para); await later(30);
  o.elsewhere = boxes();
  const pre = document.querySelector("#replies .code pre");
  press(pre); await later(30);
  o.elsewhereCode = [...document.querySelectorAll("#replies .ansrow")].map(b => b.dataset.for);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class CodeLinksPage(unittest.TestCase):
    """Web addresses and existing Windows paths are live links in inline code and code blocks too."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CODE_LINKS_TEST, size="900,900", budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def test_addresses_in_code_are_links_without_trailing_punctuation(self):
        urls = [l[1] for l in self.o["links"]]
        self.assertEqual(urls[:2], ["https://partner.example.com/dev/", "https://addons.example.org/developers/"])
        self.assertIn("https://example.net/p", urls)  # plain text, the full stop left out
        self.assertIn("https://example.com/api?q=1&r=2", urls)  # the comma left out
        self.assertIn("https://example.org/x", urls)  # the closing bracket left out
        for l in self.o["links"]:
            if l[3] or l[4]:
                self.assertTrue(l[2], l)  # in code: the code look

    def test_only_paths_that_exist_become_links(self):
        urls = [l[1] for l in self.o["links"]]
        self.assertIn("C:\\x\\plain.txt", urls)
        self.assertIn("\\\\srv\\share\\plain.txt", urls)
        self.assertIn("file:///C:/x/plain.png", urls)
        self.assertNotIn("C:\\x\\missing.txt", urls)
        self.assertEqual([l for l in self.o["links"] if l[4] and "missing" in l[1]], [])
        self.assertIn("C:\\x\\missing.txt", self.o["asked"])
        self.assertIn("C:\\x\\plain", " ".join(self.o["asked"]))  # the code block's path is asked about too

    def test_the_code_look_stays_with_the_link_colour_and_the_pointer(self):
        look = self.o["look"]
        self.assertEqual((look["cursor"], look["line"], look["code"], look["bg"], look["plainLine"]), ("pointer", "none", True, True, "underline"))
        self.assertEqual(look["color"], "rgb(27, 77, 245)")

    def test_the_code_text_is_unchanged_for_copy(self):
        self.assertTrue(self.o["pre"].startswith("cd C:\\x\\plain dir\ncurl https://example.com/api?q=1&r=2, then (https://example.org/x).\n"))

    def test_a_click_opens_it_and_nothing_else(self):
        for text, opened, st in self.o["clicks"]:
            self.assertEqual(len(opened), 1, text)
            self.assertEqual(st, {"boxes": 0, "area": True, "open": True}, text)

    def test_elsewhere_in_the_block_a_click_still_answers(self):
        self.assertEqual((self.o["elsewhere"], len(self.o["elsewhereCode"])), (1, 1))
        self.assertTrue(self.o["elsewhereCode"][0].startswith("m1#"))


class AreaAnswerText(unittest.TestCase):
    """How an area's answer reads inside the quoted reply (agent-reply.py lead(), answer_block())."""

    def test_the_size_comes_from_the_key(self):
        self.assertEqual([ar.area_size(b) for b in ("1-4", "3-3", "3", "", "4-1", "x-2")], [4, 1, 0, 0, 0, 0])

    def test_the_lead_names_the_blocks_and_the_first_line(self):
        self.assertEqual(ar.lead("x", 0), 'My answer to "x":')
        self.assertEqual(ar.lead("\n  \n", 0), "My answer:")  # nothing to name
        self.assertEqual(ar.lead("```js\nx\n```", 1), 'My answer to "x":')  # one block: as a block's own answer
        self.assertEqual(ar.lead("```js\n```", 0), 'My answer to "```js":')  # no code: the fence names it
        self.assertEqual(ar.lead("~~~\n\n  Get-Item x\n~~~", 0), 'My answer to "Get-Item x":')
        self.assertEqual(ar.lead("```\nx\n```\n\nAfter.", 2), 'My answer to all 2 blocks from "x" down to here, as a whole:')
        self.assertEqual(ar.lead("\n## Plan\n\n- a", 2), 'My answer to all 2 blocks from "## Plan" down to here, as a whole:')

    def test_a_blocks_own_lead_names_its_first_line(self):
        item = "- İkinci seçenek: **✨ Find its place**. Daha düz, ama yerini bulmak biraz zaman alır.\n  İkinci satır."
        self.assertEqual(ar.lead(item, 0), 'My answer to "- İkinci seçenek: **✨ Find its place**. Daha düz, ama yerini…":')
        self.assertEqual(len(ar.lead(item, 0)), len('My answer to "":') + ar.NAME_CUT + 1)  # cut at NAME_CUT, then "…"
        self.assertEqual(ar.lead('Name it "Plus" or "Max"?', 0), "My answer to \"Name it 'Plus' or 'Max'?\":")
        self.assertEqual(ar.lead("Reply with :3 to keep it.", 0), 'My answer to "Reply with `:3` to keep it.":')

    def test_the_hook_takes_no_marker_from_a_blocks_own_answer(self):
        text = ar.answer_block("Pick :3 here.\n\nNext.", "", [(0, "Pick :3 here.", "ok")])
        self.assertIn('> Pick :3 here.\n\nMy answer to "Pick `:3` here.": ok\n\n> Next.', text)
        self.assertEqual(load_quote_reply().parse(text, {1, 2, 3}), ([], [], False))
        long = ar.lead('Reply with :1 yes, "quoted" ' + "x" * 80, 3)
        self.assertIn("from \"Reply with `:1` yes, 'quoted' xxx", long)  # no marker for quote-reply.py, no stray quote
        self.assertIn('…" down to here', long)

    def test_an_area_not_found_in_the_reply_goes_last_quoted_whole(self):
        text = ar.answer_block("A\n\nB", "", [(9, "Gone one\n\nGone two", "yes", 2)])
        self.assertEqual(text.split("\n")[2:], ["> A", ">", "> B", "", "> Gone one", ">", "> Gone two", "",
                                                'My answer to all 2 blocks from "Gone one" down to here, as a whole: yes'])

    def test_the_hook_takes_no_marker_from_an_area_answer(self):
        text = ar.answer_block("Reply :1 or :2\n\nSecond.", "", [(2, "Reply :1 or :2\n\nSecond.", "fine :2", 2)])
        self.assertEqual(load_quote_reply().parse(text, {1, 2}), ([], [], False))


class AreaCopy(unittest.TestCase):
    """The area's Copy on the panel's side: the page's text alone on the clipboard (the clipboard is a stand-in)."""

    def api(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReplyApi")
        keep = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("__init__", "copy_area", "clip_seq", "clip_log")]
        self.logged = []  # reply-clip.log's lines (append_log() stand-in)
        ns = {"append_log": lambda path, *a: self.logged.append((path, " ".join(str(x) for x in a))), "CLIP_LOG": "reply-clip.log",
              "re": re, "ctypes": __import__("ctypes")}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        got = []
        mod = type("M", (), {"set_clipboard_text": staticmethod(lambda t, e=None, quick=False, since=None, last=None, why=None: got.append(t) or True),
                             "area_copy": staticmethod(ar.area_copy), "area_size": staticmethod(ar.area_size), "span_of": staticmethod(ar.span_of),
                             "with_files": staticmethod(ar.with_files), "image_tail": staticmethod(ar.image_tail),
                             "numbers": staticmethod(ar.numbers)})
        panel = type("P", (), {"reply_mod": mod})()
        return type("A", (), {k: ns[k] for k in ("__init__", "copy_area", "clip_seq", "clip_log")})(panel), got, mod

    def test_the_text_goes_on_the_clipboard_as_it_is(self):
        a, got, _ = self.api()
        self.assertTrue(a.copy_area("| a |\n|---|\n\n```js\nx\n```"))
        self.assertEqual(got, ["| a |\n|---|\n\n```js\nx\n```"])

    def test_nothing_to_copy_or_a_busy_clipboard_is_false(self):
        a, got, mod = self.api()
        self.assertFalse(a.copy_area(""))
        self.assertEqual(got, [])
        mod.set_clipboard_text = staticmethod(lambda t, e=None, quick=False, since=None, last=None, why=None: False)
        self.assertFalse(a.copy_area("x"))


# The folder in the head's line: a link drawn as the replies' links are; a press released in place opens it (the head
# takes the press for its drag, so the click itself opens nothing more), shows no tab, folds nothing, opens no answer
# box and leaves the keyboard in a box being typed in; a folder that is gone gets the short note at the link.
HEAD_LINK_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const head = where => ({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:01", on: true, full: "gameclub"},
    {sid: "s2", name: "other", dot: "open", when: "", on: false, full: "other"}],
    meta: {where, line: "last reply 10:01, after your prompt of 10:00"}, open: true});
  reply.show({sid: "s1", name: "gameclub", replies: [{id: "m1", when: "10:01", text: "A paragraph."}], answers: {},
    selections: [], note: "", pins: []});
  reply.head(head("C:\\Users\\x\\game club"));
  await later(50);
  const a = () => document.querySelector("#meta a.lnk");
  const press = async el => {
    const r = el.getBoundingClientRect(), at = {bubbles: true, cancelable: true, button: 0, pointerId: 1,
      clientX: r.left + 3, clientY: r.top + 3, screenX: r.left + 3, screenY: r.top + 3};
    el.dispatchEvent(new PointerEvent("pointerdown", at));
    el.dispatchEvent(new PointerEvent("pointerup", at));
    el.dispatchEvent(new MouseEvent("click", at));
    await later(50);
  };
  const o = {link: [a().textContent, a().dataset.url, a().dataset.tip, getComputedStyle(a()).color,
    getComputedStyle(a()).textDecorationLine, getComputedStyle(a()).cursor], meta: document.getElementById("meta").textContent,
    grounds: ["#head", "#hist", ".tab.on", ".tab:not(.on)"].map(q => getComputedStyle(document.querySelector(q)).backgroundColor),
    rules: [getComputedStyle(document.getElementById("head")).borderBottomColor, getComputedStyle(document.getElementById("main")).borderTopColor,
      document.getElementById("main").getBoundingClientRect().top - document.getElementById("head").getBoundingClientRect().bottom,
      document.getElementById("hist").getBoundingClientRect().top - document.getElementById("head").getBoundingClientRect().bottom]};
  reply.head({...head(""), meta: {where: "", line: "working on your prompt of 10:00"}});
  o.bare = document.getElementById("meta").textContent;
  reply.head(head("C:\\Users\\x\\game club"));
  document.querySelector("#replies .para").click();
  await later(20);
  const box = document.querySelector("#replies .ans");
  box.focus();
  await press(a());
  o.opened = T.links.slice();
  o.tabs = T.tabs.slice();
  o.folds = T.folds;
  o.boxes = document.querySelectorAll("#replies .ansrow").length;
  o.focusKept = document.activeElement === box;
  o.shown = document.querySelector(".tab.on").dataset.sid;
  box.blur();
  reply.head(head("C:\\Users\\x\\gone"));
  await later(20);
  await press(a());
  o.note = [...document.querySelectorAll(".lnote")].map(n => [n.textContent, n.previousElementSibling.textContent, n.parentElement.id]);
  o.opened2 = T.links.slice();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# Copy and Send to Session: never off; a send keeps the answers in their boxes, a second press pastes the same again;
# the bar says "sent" while the answers are what was pasted; with no answer the replies shown go as they are.
SEND_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  reply.show({sid: "s1", name: "gameclub", replies: [{id: "m1", when: "10:01", text: "First.\n\nSecond?"}], answers: {},
    selections: [], note: "", pins: []});
  await later(50);
  const st = () => ({count: document.getElementById("count").textContent, copy: document.getElementById("copy").disabled,
    send: document.getElementById("send").disabled, boxes: [...document.querySelectorAll("#replies .ans")].map(b => b.value)});
  const o = {empty: st()};
  document.getElementById("copy").click();
  await later(30);
  document.getElementById("send").click();
  await later(50);
  o.emptySent = st();
  o.none = [T.copies[0][1], (T.sends || []).length, document.getElementById("say").textContent,
    document.getElementById("say").classList.contains("err")];
  o.bareSent = T.sends[0][1];
  const type = (n, text) => {
    document.querySelectorAll("#replies .para")[n].click();
    const b = document.querySelectorAll("#replies .ans")[n] || document.querySelector(`#replies .ansrow[data-for="m1#${n}"] .ans`);
    b.value = text;
    b.dispatchEvent(new Event("input", {bubbles: true}));
    b.blur();
  };
  type(0, "yes");
  type(1, "no");
  await later(50);
  o.typed = st();
  document.getElementById("send").click();
  await later(50);
  o.sent1 = st();
  document.getElementById("send").click();
  await later(50);
  o.sent2 = st();
  o.sends = T.sends.slice(1).map(s => s[1].map(a => [a.key, a.text]));
  const b = document.querySelector("#replies .ans");
  b.value = "yes, and more";
  b.dispatchEvent(new Event("input", {bubbles: true}));
  b.blur();
  await later(50);
  o.edited = st();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class SendKeeps(unittest.TestCase):
    """Send to Session keeps the answers and can be pressed again, in the real page (the panel's send is a stub)."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(SEND_TEST)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_never_off_with_no_answer_copy_and_send_all_take_the_one_reply_as_it_is(self):
        self.assertEqual(self.o["empty"], {"count": "No answer yet", "copy": False, "send": False, "boxes": []})
        self.assertEqual(self.o["emptySent"]["count"], "No answer yet")
        plain = [{"key": "m1#", "passage": "", "text": "", "line": -1}]
        self.assertEqual(self.o["none"], [plain, 1, "Pasted", False])
        self.assertEqual(self.o["bareSent"], plain)

    def test_a_send_keeps_the_answers_and_a_second_press_pastes_them_again(self):
        self.assertEqual(self.o["typed"], {"count": "2 answers", "copy": False, "send": False, "boxes": ["yes", "no"]})
        self.assertEqual(self.o["sent1"], {"count": "2 answers · sent", "copy": False, "send": False, "boxes": ["yes", "no"]})
        self.assertEqual(self.o["sent2"], self.o["sent1"])
        self.assertEqual(self.o["sends"], [[["m1#0", "yes"], ["m1#1", "no"]]] * 2)

    def test_an_answer_changed_after_a_send_is_no_longer_sent(self):
        self.assertEqual(self.o["edited"]["count"], "2 answers")


# Send All to Session and each reply's own Send to Session (asked 2026-12-05): three replies under Latest, answers in
# some; a reply with none is left out of Send All; with none answered nothing is sent and the bar says so.
SENDALL_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const reps = [{id: "m1", when: "10:01", text: "Plan A.\n\nShall I build it?"}, {id: "m2", when: "10:05", text: "Done in the background."},
    {id: "m3", when: "10:09", text: "Two things left.\n\nWhich first?"}];
  reply.show({sid: "s1", name: "gameclub", replies: reps, answers: {}, selections: [], note: "",
    pins: [{id: "m1", label: "Plan A.", when: "10:01", text: reps[0].text}]});
  await later(50);
  const R = () => [...document.querySelectorAll("#replies .reply")];
  const marks = () => R().map(r => r.querySelector(".rsent").textContent);
  const keys = l => l.map(a => [a.key, a.text, a.passage, a.line]);
  const count = () => document.getElementById("count").textContent, said = () => document.getElementById("say").textContent;
  const press = i => R()[i].querySelector(".rsend").click();
  const type = async (r, n, text) => {
    R()[r].querySelectorAll(".para")[n].click();
    await later(20);
    document.activeElement.value = text;
    document.activeElement.dispatchEvent(new Event("input", {bubbles: true}));
    document.activeElement.blur();
    await later(50);
  };
  const h = R()[0].querySelector(".rtop"), pin = h.querySelector(".rpin").getBoundingClientRect();
  const w = h.querySelector(".when").getBoundingClientRect(), mid = r => Math.round(r.top + r.height / 2);
  // each reply's own Send to Session: after its last block, at its right, the primary blue in Pin's small size
  const foot = r => { const b = r.querySelector(".rfoot .rsend"), br = b.getBoundingClientRect(), cs = getComputedStyle(b);
    const blocks = [...r.querySelectorAll("[data-n]")], last = blocks[blocks.length - 1].getBoundingClientRect();
    return {last: r.lastElementChild.classList.contains("rfoot"), below: br.top >= last.bottom, right: Math.round(r.getBoundingClientRect().right - br.right),
      height: br.height, pad: [cs.paddingLeft, cs.paddingRight], font: [cs.fontSize, cs.fontWeight], bg: cs.backgroundColor, color: cs.color}; };
  const o = {head: {buttons: R().map(r => [...r.querySelectorAll(".rtop button")].map(b => b.textContent)),
    own: R().map(r => [...r.querySelectorAll(".rfoot button")].map(b => b.textContent)),
    foot: document.getElementById("send").textContent, heights: [pin.height], mids: [mid(w), mid(pin)],
    feet: R().map(foot), sendAllBg: getComputedStyle(document.getElementById("send")).backgroundColor}};
  document.getElementById("send").click();
  await later(30);
  o.nothing = {sends: (T.sends || []).length, said: said(), err: document.getElementById("say").classList.contains("err"),
    tip: document.getElementById("send").dataset.tip};
  press(1);  // a reply with no answer: its own button sends it as it is
  await later(30);
  o.bare = {sent: keys(T.sends[0][1]), marks: marks(), count: count()};
  await type(0, 1, "Yes, build it.");
  await type(2, 1, "The first.");
  { const r = R()[2], box = r.querySelector('.ansrow[data-for="m3#1"]'), b = r.querySelector(".rfoot");  // the last block's box: the button under it
    o.afterBox = {last: r.lastElementChild === b, below: !!box && b.getBoundingClientRect().top >= box.getBoundingClientRect().bottom}; }
  const whole = document.getElementById("whole").querySelector(".ans");
  whole.focus();
  document.execCommand("insertText", false, "Then ship it.");
  whole.blur();
  await later(400);
  o.typed = {count: count(), tip: document.getElementById("send").dataset.tip, own: R().map(r => r.querySelector(".rsend").dataset.tip), marks: marks()};
  press(0);  // one answered reply alone
  await later(30);
  o.one = {sent: keys(T.sends[1][1]), marks: marks(), count: count(), boxes: [...document.querySelectorAll("#replies .ans")].map(b => b.value),
    whole: document.getElementById("whole").querySelector(".ans").value};
  document.getElementById("send").click();
  await later(30);
  o.all = {sent: keys(T.sends[2][1]), marks: marks(), count: count()};
  document.getElementById("copy").click();
  await later(30);
  o.copied = keys(T.copies[0][1]);
  // Copy This Reply: that reply alone, its answers inside; the button says so; nothing sent, no box or mark touched
  const own = i => R()[i].querySelector(".rcopy");
  const before = JSON.stringify([T.sends.length, marks(), count()]), width = own(0).getBoundingClientRect().width;
  const left = own(0).getBoundingClientRect().right < R()[0].querySelector(".rpin").getBoundingClientRect().left;
  own(0).click();
  await later(30);
  const answered = keys(T.copies[1][1]), face = [own(0).textContent, own(1).textContent, own(0).getBoundingClientRect().width === width];
  own(1).click();
  await later(30);
  o.copyOne = {left, answered, face, bare: keys(T.copies[2][1]), own: T.copies.map(c => !!c[2]), same: JSON.stringify([T.sends.length, marks(), count()]) === before};
  const good = T_API.copy;
  T_API.copy = () => Promise.resolve(false);
  own(0).click();
  await later(2300);
  o.copyOne.failed = [own(0).textContent, own(1).textContent];
  document.body.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true}));
  o.copyOne.cleared = own(0).textContent;
  T_API.copy = good;
  await type(0, 1, "Yes, build it today.");  // the box is open with the answer: the click focuses it
  o.edited = {marks: marks(), count: count()};
  showView("m1");
  await later(50);
  o.pin = {marks: marks(), tip: document.getElementById("send").dataset.tip, own: document.querySelectorAll("#replies .rsend, #replies .rfoot").length};
  document.getElementById("send").click();
  await later(30);
  o.pin.sent = keys(T.sends[3][1]);
  o.pin.after = [marks(), count()];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# One reply shown (asked 2026-12-06): no Send to Session of its own, Send All to Session is its one send (with no
# answer the reply as it is, under Latest, a pin's chip and a History row alike), Pin stays on the top line; a second
# reply brings each its own button at its foot back, and two replies with no answer send nothing.
ONE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const one = [{id: "m1", when: "10:01", text: "Plan A.\n\nShall I build it?"}];
  const st = reps => ({sid: "s1", name: "gameclub", replies: reps, answers: {}, selections: [], note: "", pins: []});
  reply.show(st(one));
  await later(50);
  const R = () => [...document.querySelectorAll("#replies .reply")];
  const shape = () => R().map(r => [[...r.querySelectorAll(".rtop button")].map(b => b.textContent),
    [...r.querySelectorAll(".rfoot button")].map(b => b.textContent), !!r.querySelector(".rfoot")]);
  const rect = q => R()[0].querySelector(q).getBoundingClientRect(), mid = r => Math.round(r.top + r.height / 2);
  const said = () => document.getElementById("say").textContent;
  const o = {one: {shape: shape(), pinRight: Math.round(rect(".rpin").right), mids: [mid(rect(".when")), mid(rect(".rpin"))],
    foot: document.getElementById("send").textContent}};
  o.bareTip = document.getElementById("send").dataset.tip;
  document.getElementById("send").click();  // no answer: the reply as it is, as its own send did
  await later(30);
  o.bare = {sent: T.sends.slice(-1)[0][1], n: T.sends.length, said: said(), mark: R()[0].querySelector(".rsent").textContent,
    count: document.getElementById("count").textContent};
  R()[0].querySelectorAll(".para")[1].click();
  await later(20);
  document.activeElement.value = "Yes, build it.";
  document.activeElement.dispatchEvent(new Event("input", {bubbles: true}));
  document.activeElement.blur();
  await later(400);
  o.tip = document.getElementById("send").dataset.tip;
  document.getElementById("send").click();
  await later(30);
  o.sent = {sent: T.sends.slice(-1)[0][1].map(a => [a.key, a.text]), mark: R()[0].querySelector(".rsent").textContent,
    count: document.getElementById("count").textContent};
  reply.show(st([...one, {id: "m2", when: "10:05", text: "Done."}]));
  await later(50);
  o.two = {shape: shape(), pinRight: Math.round(rect(".rpin").right)};
  reply.show(st(one));
  await later(50);
  o.again = shape();
  // two replies, neither answered: Send All to Session sends nothing, as before
  reply.show(st([{id: "n1", when: "11:01", text: "One."}, {id: "n2", when: "11:02", text: "Two."}]));
  await later(50);
  const before = T.sends.length;
  document.getElementById("send").click();
  await later(30);
  o.several = {sends: T.sends.length - before, said: said(), tip: document.getElementById("send").dataset.tip};
  // a pin's chip with no answer: its reply as it is
  reply.show(Object.assign(st(one), {pins: [{id: "p1", label: "Pinned.", when: "09:00", text: "Pinned plan.\n\nOk?"}]}));
  await later(50);
  showView("p1");
  await later(50);
  document.getElementById("send").click();
  await later(30);
  o.pin = {sent: T.sends.slice(-1)[0][1].map(a => [a.key, a.text]), tip: document.getElementById("send").dataset.tip};
  showView("");
  await later(30);
  // a History row's one-reply exchange with no answer: its reply as it is
  T_API.exchange = (sid, id) => Promise.resolve(id ? {older: {id, replies: [{id: "h1", when: "08:00", text: "Old reply."}]}} : {older: null});
  reply.show(Object.assign(st(one), {history: {rows: [{id: "x2", when: "08:00", text: "now", latest: true, replies: ["m1"]},
    {id: "x1", when: "07:59", text: "old prompt", latest: false, replies: ["h1"]}], more: false}, older: null}));
  await later(50);
  document.querySelector('#hrows .hx[data-x="x1"]').click();
  await later(60);
  document.getElementById("send").click();
  await later(30);
  o.hist = {shown: R().map(r => r.dataset.id), sent: T.sends.slice(-1)[0][1].map(a => [a.key, a.text])};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# The history list in the real page (asked 2026-12-06): rows newest first, Latest on top; a row's click shows its
# exchange's replies with the same answer boxes, Send to Session and Send All to Session; an answer typed there stays
# when another row is shown and puts a dot on its row until it is sent; Show Older asks the panel and waits; the
# button folds the list and the choice goes to the panel; another session shows its own list; a pin's chip shows its
# time alone, its words in its tooltip.
HISTORY_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const OLD = {u2: [{id: "m2", when: "10:10", text: "Older reply.\n\nShall I keep it?"}],
               u1: [{id: "m1a", when: "25 Nov 09:01", text: "First of two."}, {id: "m1b", when: "25 Nov 09:02", text: "Second of two."}]};
  T.exchanges = []; T.olders = []; T.hist = [];
  T_API.exchange = (sid, id) => { T.exchanges.push([sid, id]); return Promise.resolve(id ? {older: {id, replies: OLD[id]}} : {older: null}); };
  T_API.older = sid => { T.olders.push(sid); return Promise.resolve(null); };
  T_API.history_open = on => { T.hist.push(on); return Promise.resolve(null); };
  const rows = [{id: "u3", when: "10:29", text: "third prompt", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second prompt with quite a few words in it to wrap over two lines of the narrow list", latest: false, replies: ["m2"]},
                {id: "u1", when: "25 Nov 09:00", text: "first", latest: false, replies: ["m1a", "m1b"]}];
  const state = (extra) => Object.assign({sid: "s1", name: "gameclub", replies: [{id: "m3", when: "10:30", text: "Latest reply.\n\nAnything else?"}],
    answers: {}, selections: [], note: "", pins: [], history: {rows, more: true}, older: null}, extra || {});
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"}], meta: {name: "gameclub", where: "C:\\x", line: ""}, open: true, hist: null});
  reply.show(state());
  await later(80);
  const $$ = q => [...document.querySelectorAll(q)];
  const R = () => $$("#replies .reply");
  const list = () => $$("#hrows .hx").map(b => [b.querySelector(".ht").textContent, b.querySelector(".hw").textContent, b.classList.contains("on"), b.classList.contains("unsent")]);
  const shown = () => R().map(r => r.dataset.id);
  const count = () => document.getElementById("count").textContent;
  const hr = document.getElementById("hist").getBoundingClientRect(), br = document.getElementById("replies").getBoundingClientRect();
  const head = document.querySelector("#tabs").getBoundingClientRect(), row0 = document.querySelector("#hrows .hw").getBoundingClientRect();
  const o = {start: {list: list(), shown: shown(), shut: document.body.classList.contains("histshut"), width: Math.round(hr.width),
    beside: br.left >= hr.right, edge: [Math.round(head.left), Math.round(row0.left)], older: document.querySelector("#older .ol").textContent,
    tip: document.querySelector("#hrows .hx:nth-child(2)").dataset.tip, label: document.querySelector("#hrows .hx:nth-child(2)").getAttribute("aria-label"),
    clamp: Math.round(document.querySelector("#hrows .hx:nth-child(2) .hw").getBoundingClientRect().height),
    scrollX: document.documentElement.scrollWidth === document.documentElement.clientWidth}};
  // a row: its exchange in place of Latest
  document.querySelector('#hrows .hx[data-x="u2"]').click();
  await later(60);
  o.row = {asked: T.exchanges.slice(), shown: shown(), list: list(), text: R()[0].textContent.includes("Shall I keep it?")};
  // an answer typed in it: kept, counted, its row marked unsent
  R()[0].querySelectorAll(".para")[1].click();
  await later(20);
  document.execCommand("insertText", false, "Yes, keep it.");
  document.activeElement.blur();
  await later(400);
  o.typed = {drafts: (T.drafts || []).slice(-1), list: list(), count: count(),
    still: (s => [s.animationName, s.backgroundColor])(getComputedStyle(document.querySelector('#hrows .hx[data-x="u2"]')))};
  // Latest again (its row): the answer stays, counted as in another exchange, the mark stays
  document.querySelector('#hrows .hx[data-x=""]').click();
  await later(60);
  o.latest = {shown: shown(), list: list(), count: count(), asked: T.exchanges.slice(-1)[0]};
  // the panel's next state: the store holds the answer typed there
  reply.show(state({answers: {"m2#1": {text: "Yes, keep it.", passage: "Shall I keep it?"}}}));
  await later(60);
  o.stored = {list: list(), count: count()};
  // back to it: the box is open with the answer; its own Send to Session sends it from there
  document.querySelector('#hrows .hx[data-x="u2"]').click();
  await later(60);
  o.back = {boxes: $$("#replies .ans").map(t => t.value), count: count(), own: $$("#replies .rsend, #replies .rfoot").length};
  document.getElementById("send").click();  // one reply: Send All to Session is its send
  await later(60);
  o.sent = {sends: T.sends.map(([sid, l]) => [sid, l.map(a => [a.key, a.text, a.passage, a.line])]), list: list(), marks: R().map(r => r.querySelector(".rsent").textContent), count: count()};
  // a row with two replies: Send All to Session takes the answered one
  document.querySelector('#hrows .hx[data-x="u1"]').click();
  await later(60);
  o.two = {shown: shown(), whole: document.getElementById("whole").dataset.for, own: R().map(r => !!r.querySelector(".rfoot .rsend"))};
  R()[1].querySelector(".para").click();
  await later(20);
  document.execCommand("insertText", false, "Fine.");
  document.activeElement.blur();
  await later(400);
  document.getElementById("send").click();
  await later(60);
  o.two.sent = T.sends.slice(-1)[0][1].map(a => [a.key, a.text]);
  o.two.list = list();
  // Show Older: asked once, the button waits, the new rows come with the state
  document.getElementById("older").click();
  document.getElementById("older").click();
  await later(30);
  o.older = {asked: T.olders.slice(), text: document.querySelector("#older .ol").textContent};
  reply.show(state({answers: {"m2#1": {text: "Yes, keep it.", passage: "Shall I keep it?"}, "m1b#0": {text: "Fine.", passage: "Second of two."}},
    history: {rows: rows.concat([{id: "u0", when: "24 Nov 18:00", text: "zero", latest: false, replies: ["m0"]}]), more: false}}));
  await later(60);
  o.older.after = [list().length, !!document.getElementById("older"), shown()];
  // fold and open the list: the choice goes to the panel
  const histw = document.getElementById("histw");
  histw.click();
  await later(250);
  o.fold = {shut: document.body.classList.contains("histshut"), width: Math.round(document.getElementById("hist").getBoundingClientRect().width),
    saved: T.hist.slice(), tip: histw.dataset.tip, rowsShown: getComputedStyle(document.getElementById("hrows")).display};
  // folded, the strip still lists the exchanges: a narrow button each with its number, 1 the Latest, the one shown
  // marked, the unsent mark kept, a tooltip with the row's time and first words; Show Older a narrow button too
  const rows4 = rows.concat([{id: "u0", when: "24 Nov 18:00", text: "zero", latest: false, replies: ["m0"]}]);
  const strip = () => $$("#hrows .hx").map(b => [b.querySelector(".hn").textContent, Math.round(b.getBoundingClientRect().width),
    b.classList.contains("on"), b.classList.contains("unsent"), b.dataset.tip]);
  reply.show(state({answers: {"m2#1": {text: "Yes, keep it.", passage: "Shall I keep it?"}, "m1b#0": {text: "Fine.", passage: "Second of two."}},
    history: {rows: rows4, more: true}}));
  await later(60);
  const hb = document.getElementById("hist").getBoundingClientRect(), ob = document.getElementById("older");
  o.strip = {buttons: strip(), inside: $$("#hrows .hx, #older").every(b => { const r = b.getBoundingClientRect(); return r.left >= hb.left && r.right <= hb.right - 1; }),
    words: getComputedStyle(document.querySelector("#hrows .hx .hw")).display, time: getComputedStyle(document.querySelector("#hrows .hx .ht")).display,
    older: [ob.querySelector(".os").textContent, getComputedStyle(ob.querySelector(".ol")).display, Math.round(ob.getBoundingClientRect().width), ob.getAttribute("aria-label"), ob.dataset.tip],
    shown: shown()};
  $$("#hrows .hx")[0].click();
  await later(60);
  o.strip.first = {shown: shown(), on: strip().map(b => b[2])};
  $$("#hrows .hx")[1].click();
  await later(60);
  o.strip.second = {shown: shown(), on: strip().map(b => b[2]), asked: T.exchanges.slice(-1)[0]};
  // its sent answer changed: its button marked, and in its tooltip
  const sbox = R()[0].querySelector(".ans");
  sbox.focus();
  document.execCommand("insertText", false, " Also tidy it.");
  sbox.blur();
  await later(400);
  o.strip.dots = strip().map(b => [b[3], b[4]]);
  document.getElementById("older").click();  // drawn again with each row pressed
  await later(30);
  o.strip.olderAsked = T.olders.length;
  histw.click();
  await later(250);
  o.fold.again = [document.body.classList.contains("histshut"), T.hist.slice()];
  // another session: its own list, Latest shown, the panel told to stop sending the exchange
  reply.head({tabs: [{sid: "s2", name: "other", dot: "open", when: "", on: true, full: "other"}], meta: {name: "other", where: "C:\\y", line: ""}, open: true, hist: true});
  reply.show({sid: "s2", name: "other", replies: [{id: "z1", when: "11:00", text: "Hello."}], answers: {}, selections: [], note: "", pins: [],
    history: {rows: [{id: "v1", when: "11:00", text: "hi", latest: true, replies: ["z1"]}], more: false}, older: null});
  await later(60);
  o.other = {list: list(), shown: shown(), asked: T.exchanges.slice(-1)[0]};
  // a pin's chip: its pin and its time; its words in its tooltip
  reply.show({sid: "s2", name: "other", replies: [{id: "z1", when: "11:00", text: "Hello."}], answers: {}, selections: [], note: "",
    pins: [{id: "z0", label: "Old words here", when: "25 Nov 15:33", text: "Old words here and more."}, {id: "z9", label: "Today", when: "09:15", text: "Today words."}],
    history: {rows: [{id: "v1", when: "11:00", text: "hi", latest: true, replies: ["z1"]}], more: false}, older: null});
  await later(60);
  o.chips = $$("#chips .chip").map(c => [c.querySelector(".go").textContent, c.querySelector(".go").dataset.tip, c.querySelector(".go").getAttribute("aria-label")]);
  o.chipW = Math.round(document.querySelectorAll("#chips .chip")[1].getBoundingClientRect().width);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""
BACK_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const OLD = {u2: [{id: "m2", when: "10:10", text: "Older reply.\n\nShall I keep it?"}]};
  T.exchanges = [];
  T_API.exchange = (sid, id) => { T.exchanges.push([sid, id]); return Promise.resolve(id ? {older: {id, replies: OLD[id]}} : {older: null}); };
  const rows = [{id: "u3", when: "10:29", text: "third prompt", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second prompt", latest: false, replies: ["m2"]}];
  const pins = [{id: "p1", label: "pinned", when: "09:00", text: "A pinned reply.\n\nWith a second paragraph."}];
  const latest = [{id: "m3", when: "10:30", text: "Latest reply."}];
  const state = (extra) => Object.assign({sid: "s1", name: "gameclub", replies: latest, answers: {}, selections: [],
    note: "", pins, history: {rows, more: false}, older: null}, extra || {});
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"}], meta: {name: "gameclub", where: "C:\\x", line: ""}, open: true, hist: true});
  reply.show(state());
  await later(80);
  const $$ = q => [...document.querySelectorAll(q)];
  const shown = () => $$("#replies .reply").map(r => r.dataset.id);
  const chipOn = () => $$("#chips .chip.on .go").map(b => b.dataset.view);
  const rowOn = () => $$("#hrows .hx.on").map(b => b.dataset.x);
  const o = {};
  const fresh = [{id: "m3", when: "10:30", text: "Latest reply."}, {id: "m4", when: "10:41", text: "A new reply."}];
  // 1. a pin's chip shown; the same state again, the history paged, another session's dots: it stays
  showView("p1");
  await later(40);
  reply.show(state({history: {rows, more: true}}));
  await later(40);
  // another session gets a new reply: only its tab changes in the head; the state of the session shown is the same
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"},
                     {sid: "s2", name: "invoices", dot: "unread", when: "10:45", on: false, full: "invoices"}],
              meta: {name: "gameclub", where: "C:\\x", line: ""}, open: true, hist: true});
  reply.show(state());
  await later(40);
  o.pinStays = {shown: shown(), chip: chipOn()};
  o.pure = [newReply({sid: "s1", replies: [{id: "a"}]}, {sid: "s2", replies: [{id: "a"}, {id: "b"}]}),
            newReply({sid: "s1", replies: [{id: "a"}]}, {sid: "s1", replies: [{id: "a"}]}),
            newReply(null, {sid: "s1", replies: [{id: "a"}]}),
            newReply({sid: "s1", replies: [{id: "a"}]}, {sid: "s1", replies: [{id: "a"}, {id: "b"}]})];
  // a new reply of the session shown: Latest at once
  reply.show(state({replies: fresh}));
  await later(60);
  o.pinBack = {shown: shown(), chip: chipOn()};
  // 2. a History row shown; a new reply: Latest, the exchange let go at the panel
  document.querySelector('#hrows .hx[data-x="u2"]').click();
  await later(60);
  o.rowShown = {shown: shown(), row: rowOn()};
  const fresher = fresh.concat([{id: "m5", when: "10:50", text: "Another one."}]);
  reply.show(state({replies: fresher, history: {rows, more: false}}));
  await later(60);
  o.rowBack = {shown: shown(), row: rowOn(), asked: T.exchanges.slice(-1)[0]};
  // 3. already Latest: a new reply only shows, nothing else asked
  const n = T.exchanges.length;
  reply.show(state({replies: fresher.concat([{id: "m6", when: "11:00", text: "Sixth."}])}));
  await later(60);
  o.latestStays = {shown: shown(), asked: T.exchanges.length - n};
  // 4. typing in an answer box of a pin's view when a new reply comes: Latest, the draft saved, nothing lost
  showView("p1");
  await later(40);
  $$("#replies .para")[1].click();
  await later(20);
  document.execCommand("insertText", false, "Keep this");
  const before = (T.drafts || []).length;
  reply.show(state({replies: fresher.concat([{id: "m6", when: "11:00", text: "Sixth."}, {id: "m7", when: "11:05", text: "Seventh."}])}));
  await later(60);
  o.typedBack = {shown: shown(), chip: chipOn(), drafts: (T.drafts || []).slice(before).map(d => d.slice(1)), focus: document.activeElement.className};
  // the draft is back when the pin is shown again (the panel's store has it now)
  const st = state({replies: fresher.concat([{id: "m6", when: "11:00", text: "Sixth."}, {id: "m7", when: "11:05", text: "Seventh."}]),
                    answers: {"p1#1": {text: "Keep this", passage: "With a second paragraph."}}});
  reply.show(st);
  await later(40);
  showView("p1");
  await later(60);
  o.draftBack = $$("#replies .ans").map(t => t.value);
  // 5. a rewind took the exchange shown: Latest
  showView(null);
  document.querySelector('#hrows .hx[data-x="u2"]').click();
  await later(60);
  reply.show(Object.assign(st, {history: {rows: [rows[0]], more: false}}));
  await later(60);
  o.rewound = {shown: shown(), asked: T.exchanges.slice(-1)[0]};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""
NARROW_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.hist = [];
  T_API.history_open = on => { T.hist.push(on); return Promise.resolve(null); };
  reply.head({tabs: [{sid: "s1", name: "x", dot: "open", when: "", on: true, full: "x"}], meta: null, open: true, hist: null});
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "Hi."}], answers: {}, selections: [], note: "", pins: [],
    history: {rows: [{id: "u1", when: "10:00", text: "hi", latest: true, replies: ["m1"]}], more: false}, older: null});
  await later(60);
  const o = {narrow: [document.body.classList.contains("histshut"), Math.round(document.getElementById("hist").getBoundingClientRect().width)]};
  // a choice kept wins over the width
  reply.head({tabs: [{sid: "s1", name: "x", dot: "open", when: "", on: true, full: "x"}], meta: null, open: true, hist: true});
  await later(250);
  o.kept = document.body.classList.contains("histshut");
  o.saved = T.hist.slice();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class BackToLatestPage(unittest.TestCase):
    """A new reply of the session shown sends a pin's or a History row's view back to Latest (asked 2026-12-06)."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(BACK_TEST, "820,700", budget=6000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_pin_view_stays_until_a_new_reply_then_latest(self):
        self.assertEqual(self.o["pinStays"], {"shown": ["p1"], "chip": ["p1"]})
        self.assertEqual(self.o["pinBack"], {"shown": ["m3", "m4"], "chip": [""]})

    def test_a_history_row_goes_back_to_latest(self):
        self.assertEqual(self.o["rowShown"]["shown"], ["m2"])
        b = self.o["rowBack"]
        self.assertEqual((b["shown"], b["row"], b["asked"]), (["m3", "m4", "m5"], [""], ["s1", ""]))

    def test_another_sessions_reply_changes_nothing(self):
        self.assertEqual(self.o["pinStays"], {"shown": ["p1"], "chip": ["p1"]})  # its tab changed; the chip stays
        self.assertEqual(self.o["pure"], [False, False, False, True])  # newReply(): only the same session's new id

    def test_latest_already_changes_nothing(self):
        self.assertEqual(self.o["latestStays"], {"shown": ["m3", "m4", "m5", "m6"], "asked": 0})

    def test_typing_meanwhile_keeps_every_keystroke(self):
        t = self.o["typedBack"]
        self.assertEqual((t["shown"], t["chip"]), (["m3", "m4", "m5", "m6", "m7"], [""]))
        self.assertIn(["p1#1", "With a second paragraph.", "Keep this"], t["drafts"])
        self.assertEqual(self.o["draftBack"], ["Keep this"])

    def test_an_exchange_a_rewind_took_falls_back_to_latest(self):
        r = self.o["rewound"]
        self.assertEqual((r["shown"], r["asked"]), (["m3", "m4", "m5", "m6", "m7"], ["s1", ""]))


# Each session keeps its own view (asked 2026-12-07): a pin's chip, a History row and the scroll are back when the
# session is drawn again, after any number of switches and passes; a new reply of that session (also one that came
# while it was away), an unpin of the shown pin or its exchange gone bring Latest.
KEPT_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const OLD = {u2: [{id: "m2", when: "10:10", text: "Older reply."}]};
  T.exchanges = [];
  T_API.exchange = (sid, id) => { T.exchanges.push([sid, id]); return Promise.resolve(id ? {older: {id, replies: OLD[id]}} : {older: null}); };
  const rows = [{id: "u3", when: "10:29", text: "third prompt", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second prompt", latest: false, replies: ["m2"]}];
  const long = Array.from({length: 80}, (_, i) => "Paragraph " + i).join(String.fromCharCode(10, 10));
  const pins = [{id: "p1", label: "pinned", name: "Evrak", when: "09:00", text: long}];
  const A = extra => Object.assign({sid: "s1", name: "loan", replies: [{id: "m3", when: "10:30", text: "Latest A."}], answers: {},
    selections: [], note: "", pins, history: {rows, more: false}, older: null}, extra || {});
  const B = extra => Object.assign({sid: "s2", name: "bills", replies: [{id: "n1", when: "10:00", text: "Latest B."}], answers: {},
    selections: [], note: "", pins: [], history: {rows: [], more: false}, older: null}, extra || {});
  const $$ = q => [...document.querySelectorAll(q)];
  const shown = () => $$("#replies .reply").map(r => r.dataset.id);
  const body = document.getElementById("body");
  const show = async s => { reply.show(s); await later(60); };
  const o = {};
  await show(A());
  showView("p1");
  await later(40);
  body.scrollTop = 120;
  await show(B());
  o.other = [shown(), body.scrollTop];
  await show(B({replies: [{id: "n1", when: "10:00", text: "Latest B."}, {id: "n2", when: "10:40", text: "B again."}]}));
  await show(A());
  o.pin = [shown(), $$("#chips .chip.on .go").map(b => b.dataset.view), body.scrollTop];
  await show(B()); await show(A()); await show(A());
  o.pinTwice = [shown(), body.scrollTop];
  pins.push({id: "p2", label: "second", when: "09:30", text: "Another pin."});
  await show(A());
  o.refresh = shown();
  // a History row
  document.querySelector('#hrows .hx[data-x="u2"]').click();
  await later(60);
  await show(B()); await show(A());
  o.row = [shown(), $$("#hrows .hx.on").map(b => b.dataset.x), T.exchanges.slice(-1)[0]];
  // a new reply of A while B is drawn: Latest
  await show(B());
  await show(A({replies: [{id: "m3", when: "10:30", text: "Latest A."}, {id: "m4", when: "10:50", text: "New A."}]}));
  o.fresh = [shown(), T.exchanges.slice(-1)[0]];
  // the pin unpinned while away: Latest, at its top; then the shown pin unpinned in place
  showView("p1"); await later(40);
  await show(B());
  await show(A({pins: [pins[1]]}));
  o.goneAway = [shown(), body.scrollTop];
  showView("p2"); await later(40);
  await show(A({pins: []}));
  o.goneHere = shown();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class KeptViewPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(KEPT_TEST, "820,500", budget=8000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_pin_and_its_scroll_stay_across_switches_and_passes(self):
        o = self.o
        self.assertEqual(o["other"], [["n1"], 0])
        self.assertEqual(o["pin"], [["p1"], ["p1"], 120])
        self.assertEqual(o["pinTwice"], [["p1"], 120])
        self.assertEqual(o["refresh"], ["p1"])

    def test_a_history_row_stays(self):
        self.assertEqual(self.o["row"], [["m2"], ["u2"], ["s1", "u2"]])

    def test_a_new_reply_that_came_while_away_brings_latest(self):
        self.assertEqual(self.o["fresh"], [["m3", "m4"], ["s1", ""]])

    def test_a_pin_gone_brings_latest(self):
        self.assertEqual(self.o["goneAway"], [["m3"], 0])
        self.assertEqual(self.o["goneHere"], ["m3"])


# Each view keeps its own scroll (asked 2026-12-07): History rows, a pin, Latest and the sessions come back where they
# were left; Latest left at its end follows it; a new reply that takes a view away brings Latest at its top.
SCROLL_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const para = (n, w) => Array.from({length: n}, (_, i) => w + " " + i).join(String.fromCharCode(10, 10));
  const OLD = {u1: [{id: "a", when: "09:00", text: para(80, "A")}], u2: [{id: "b", when: "10:00", text: para(80, "B")}]};
  T_API.exchange = (sid, id) => Promise.resolve(id ? {older: {id, replies: OLD[id]}} : {older: null});
  const rows = [{id: "u3", when: "10:29", text: "third", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second", latest: false, replies: ["b"]},
                {id: "u1", when: "09:10", text: "first", latest: false, replies: ["a"]}];
  const pins = [{id: "p1", label: "pinned", when: "09:00", text: para(80, "P")}];
  const m3 = {id: "m3", when: "10:30", text: para(60, "L")}, more = {id: "m4", when: "10:40", text: para(20, "More")};
  const A = (replies, extra) => Object.assign({sid: "s1", name: "loan", replies: replies || [m3], answers: {}, selections: [],
    note: "", pins, history: {rows, more: false}, older: null}, extra || {});
  const B = () => ({sid: "s2", name: "bills", replies: [{id: "n1", when: "10:00", text: para(60, "N")}], answers: {},
    selections: [], note: "", pins: [], history: {rows: [], more: false}, older: null});
  const body = document.getElementById("body");
  const shown = () => [...document.querySelectorAll("#replies .reply")].map(r => r.dataset.id).join();
  const at = () => [shown(), Math.round(body.scrollTop)];
  const end = () => Math.round(body.scrollHeight - body.clientHeight - body.scrollTop);
  const show = async s => { reply.show(s); await later(80); };
  const row = async id => { document.querySelector(`#hrows .hx[data-x="${id}"]`).click(); await later(80); };
  // the user's own scroll: his wheel first, then the place
  const scroll = async y => { dispatchEvent(new WheelEvent("wheel")); body.scrollTop = y; await later(40); };
  const o = {};
  await show(A());
  await scroll(300);
  await row("u1"); o.fresh = at(); await scroll(600);
  await row("u2"); await scroll(120);
  await row("u1"); o.rowA = at();
  await row("u2"); o.rowB = at();
  showView("p1"); await later(80); await scroll(250);
  showView(null); await later(80); o.latest = at();
  showView("p1"); await later(80); o.pin = at();
  await show(B()); await scroll(200);
  await show(A()); o.back = at();
  await show(B()); o.other = at();
  await show(A());
  // content above arrives late and the height changes: put again; after his wheel it is left alone
  showView(null); await later(80);
  await row("u1"); o.again = at();
  // Latest at its end follows a live reply, also one that came while another view was shown
  showView(null); await later(80);
  await scroll(99999);
  await show(A([m3, more])); o.follow = [shown(), end()];
  await row("u1"); await show(A([m3, more])); showView(null); await later(80); o.followBack = end();
  // not at the end: a live reply leaves it where it was
  await scroll(300);
  await show(A([m3, more, {id: "m5", when: "10:50", text: "And more."}])); o.stays = Math.round(body.scrollTop);
  // a new reply of the session shown, a History row open: Latest at its top
  await row("u1");
  await show(A([m3, more, {id: "m5", when: "10:50", text: "And more."}, {id: "m6", when: "10:55", text: "Newest."}]));
  o.newReply = at();
  // folded and opened again: the same place
  await scroll(210);
  const head = open => reply.head({tabs: [{sid: "s1", name: "loan", dot: "open", on: true, full: "loan"}], meta: {}, open});
  head(false); await later(60); head(true); await later(80);
  o.folded = Math.round(body.scrollTop);
  for (let i = 0; i < 260; i++) { drawnAt = "k" + i; keepScroll(); }
  o.cap = [scrolls.size, scrolls.has("k0"), scrolls.has("k259")];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class KeptScrollPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(SCROLL_TEST, "820,500", budget=12000, flags=("--force-prefers-reduced-motion",))

    def near(self, got, want):
        self.assertLessEqual(abs(got - want), 1, (got, want, self.o))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_each_view_comes_back_where_it_was(self):
        self.assertEqual(self.o["fresh"], ["a", 0])
        for key, ids, top in (("rowA", "a", 600), ("rowB", "b", 120), ("latest", "m3", 300), ("pin", "p1", 250),
                              ("back", "p1", 250), ("other", "n1", 200), ("again", "a", 600)):
            self.assertEqual(self.o[key][0], ids, key)
            self.near(self.o[key][1], top)

    def test_latest_at_its_end_follows_it(self):
        self.assertEqual(self.o["follow"][0], "m3,m4")
        self.near(self.o["follow"][1], 0)
        self.near(self.o["followBack"], 0)
        self.near(self.o["stays"], 300)

    def test_a_new_reply_brings_latest_at_its_top(self):
        self.assertEqual(self.o["newReply"], ["m3,m4,m5,m6", 0])

    def test_folding_keeps_the_place_and_the_memory_is_capped(self):
        self.near(self.o["folded"], 210)
        self.assertEqual(self.o["cap"], [200, False, True])


# The turn still runs (the state says live): the replies on Latest are text so far, answered as at rest (asked
# 2026-12-27; until then nothing opened, 2026-12-07): a click opens its box, the area draws, Tab goes on, the quick
# answers show, the hint shows, Pin pins, Send All to Session sends; "Still working…" and a ring sit left of the first
# reply's Copy This Reply as information only, out of the flow; when the turn ends the same replies (same ids) go on.
LIVE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.pins = []; T.sent = 0;
  T_API.pin = (...a) => { T.pins.push(a); return Promise.resolve(null); };
  T_API.send = () => { T.sent++; return Promise.resolve({t: "Pasted into gameclub", err: false}); };
  const reps = [{id: "m1", when: "10:30", text: "Let me look.\n\nSecond paragraph."}, {id: "m2", when: "10:31", text: "Which one?"}];
  const head = live => reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:31", on: true, full: "gameclub"}],
    meta: {name: "gameclub", where: "C:\\x", line: live ? "working on your prompt of 10:29" : "last reply 10:31"}, open: true, hist: false});
  const state = (live, extra) => Object.assign({sid: "s1", name: "gameclub", replies: reps, live, answers: {}, selections: [],
    note: "", pins: [], quick: [{text: "Agreed."}], history: {rows: [], more: false}, older: null}, extra || {});
  const $$ = q => [...document.querySelectorAll(q)];
  const o = {};
  head(true);
  reply.show(state(true, {answers: {"m1#0": {text: "An earlier draft", passage: "Let me look."}}}));
  await later(80);
  const hh0 = document.getElementById("head").offsetHeight;
  o.liveBody = document.body.classList.contains("live");
  const box = q => document.querySelector(q).getBoundingClientRect();
  const w = document.getElementById("working"), a = box("#working"), pin = box("#replies .rtop .rcopy"), ring = box("#working .spin");
  o.note = w.hidden ? "" : w.textContent;
  o.ring = document.querySelectorAll(".spin").length;
  o.place = [pin.left - ring.right, (a.top + a.bottom - pin.top - pin.bottom) / 2, ring.left > box("#working .wt").right];
  const rows = () => [box("#replies .rtop"), box("#replies .rtop .rpin"), box("#replies .para")].map(r => [r.left, r.top, r.height]);
  const liveRows = rows();
  o.draft = $$("#replies .ans").map(t => t.value);
  o.dimmed = $$("#replies .rpin, #replies .rsend, #send, #whole").filter(b => +getComputedStyle(b).opacity < 1 || b.getAttribute("aria-disabled")).length;
  o.wholeOn = getComputedStyle(document.getElementById("whole")).pointerEvents !== "none";
  $$("#replies .para")[1].click();
  await later(30);
  o.boxesAfterClick = $$("#replies .ansrow").length;  // the draft's box and the one the click opened
  o.quickShown = $$("#replies .quick").filter(q => q.offsetParent && getComputedStyle(q).visibility !== "hidden").length;
  tabMove(document.activeElement, false);  // Tab: on to the next block's box
  await later(30);
  o.tabTo = document.activeElement.parentElement.dataset.for;
  document.activeElement.blur();
  await later(30);
  tipShow($$("#replies .para").find(p => p.dataset.key === "m2#0"));
  o.hint = (document.querySelector(".tip.quiet") || {}).textContent || "";
  tipHide();
  o.area = areaPress({button: 0, ctl: false, scrollbar: false, code: false});
  $$("#replies .rpin")[0].click();
  await later(20);
  o.pinned = T.pins.length;
  document.getElementById("send").click();
  await later(40);
  o.sent = T.sent;
  o.say = document.getElementById("say").textContent;
  // the turn ends: the same ids, the note and ring go, the draft stays, nothing moved in the head
  head(false);
  reply.show(state(false, {answers: {"m1#0": {text: "An earlier draft", passage: "Let me look."}}}));
  await later(80);
  o.endBody = document.body.classList.contains("live");
  o.endNote = !document.getElementById("working").hidden || document.getElementById("meta").textContent.includes("Still working");
  o.endRing = [...document.querySelectorAll(".spin")].filter(s => s.offsetParent).length;
  o.still = JSON.stringify(rows()) === JSON.stringify(liveRows);
  o.endDraft = $$("#replies .ans").map(t => t.value).filter(Boolean);
  o.endIds = $$("#replies .reply").map(r => r.dataset.id);
  o.headSame = Math.abs(document.getElementById("head").offsetHeight - hh0) <= 1;
  // a pin's chip shown while text arrives is not live
  head(true);
  reply.show(state(true, {pins: [{id: "p1", label: "pinned", when: "09:00", text: "A pinned reply."}]}));
  await later(60);
  showView("p1");
  await later(60);
  o.pinView = document.body.classList.contains("live");
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# Answered while the text grows (asked 2026-12-27): the live text is redrawn every few seconds. A box with an answer
# stays under its own block, an empty open box stays open, a shut code block stays shut, the block under a resting
# pointer stays where it stands although text above it goes as the turn ends, a press down and a selection in a code
# block hold the redraw until they end, and the panel is told which replies have a box open.
LIVE_GROW_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.boxes = [];
  T_API.boxes = (sid, ids) => { T.boxes.push([sid, ids]); return Promise.resolve(null); };
  const long = n => Array.from({length: n}, (_, i) => "Narration line " + i + " while the tools run.").join("\n\n");
  const mA = {id: "mA", when: "10:30", text: long(8)}, tail = {id: "m3", when: "10:33", text: "All done.\n\n" + long(14)};
  const m1 = {id: "m1", when: "10:31", text: "First point.\n\nSecond point.\n\nThird point."};
  const m2 = {id: "m2", when: "10:32", text: "```js\nconst a = 1;\nconst b = 2;\n```\n\nAfter the code."};
  const state = (replies, live, extra) => Object.assign({sid: "s1", name: "gameclub", replies, live, selections: [], note: "",
    answers: {"m1#1": {text: "keep me", passage: "Second point."}}, pins: [], quick: [], history: {rows: [], more: false}, older: null}, extra || {});
  const $$ = q => [...document.querySelectorAll(q)];
  const para = k => document.querySelector(`#replies .para[data-key="${k}"]`);
  const o = {};
  reply.show(state([mA, m1, m2, {id: "m3", when: "10:33", text: long(14)}], true));
  await later(80);
  para("m2#0").querySelector("button").click();  // the code block shut by its head
  await later(30);
  const b = document.getElementById("body");
  window.dispatchEvent(new WheelEvent("wheel", {deltaY: 120}));  // the user scrolled: no kept place is sought any more
  b.scrollTop += para("m1#0").getBoundingClientRect().top - b.getBoundingClientRect().top - 10;  // the narration above out of sight: room to keep the place
  await later(30);
  // the pointer rests on the third point
  const p3 = para("m1#2").getBoundingClientRect(), x = p3.left + 20, y = p3.top + p3.height / 2;
  b.dispatchEvent(new PointerEvent("pointerenter", {pointerType: "mouse", clientX: x, clientY: y}));
  para("m1#2").dispatchEvent(new PointerEvent("pointermove", {pointerType: "mouse", clientX: x, clientY: y, bubbles: true}));
  const top0 = para("m1#2").getBoundingClientRect().top;
  // the turn ends: the narration above goes, a last reply comes
  reply.show(state([m1, m2, tail], false));
  await later(80);
  o.ids = $$("#replies .reply").map(r => r.dataset.id);
  o.moved = Math.round(para("m1#2").getBoundingClientRect().top - top0);
  const own = k => { const r = document.querySelector(`#replies .ansrow[data-for="${k}"]`); return r ? [r.firstChild.value, r.previousElementSibling && r.previousElementSibling.dataset.key] : null; };
  o.kept = own("m1#1");
  o.shut = !para("m2#0").classList.contains("open");
  // a press down holds the redraw until it is let go
  para("m1#2").dispatchEvent(new PointerEvent("pointerdown", {pointerType: "mouse", button: 0, buttons: 1, bubbles: true, clientX: x, clientY: y}));
  reply.show(state([m1, m2, tail, {id: "m4", when: "10:34", text: "One more."}], false));
  await later(40);
  o.heldPress = $$("#replies .reply").length;
  window.dispatchEvent(new PointerEvent("pointerup", {pointerType: "mouse", button: 0, bubbles: true}));
  await later(40);
  o.afterPress = $$("#replies .reply").length;
  // text selected in a code block holds it too, until the selection goes
  para("m2#0").querySelector("button").click();  // open again to select in it
  await later(20);
  const r = document.createRange();
  r.selectNodeContents(para("m2#0").querySelector("pre"));
  getSelection().removeAllRanges();
  getSelection().addRange(r);
  await later(20);
  reply.show(state([m1, m2, tail, {id: "m4", when: "10:34", text: "One more."},
    {id: "m5", when: "10:35", text: "And another."}], false));
  await later(40);
  o.focused = document.hasFocus();
  o.heldSel = $$("#replies .reply").length;
  getSelection().removeAllRanges();
  await later(60);
  o.afterSel = $$("#replies .reply").length;
  o.told = T.boxes.length ? T.boxes[T.boxes.length - 1] : null;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# The turn runs and has written nothing yet: no reply, so no top line for "Still working…" to sit on. It takes a line of
# its own at the right end, over the placeholder, never on its words (reported 2026-12-11: drawn across them).
LIVE_EMPTY_TEST = r"""<pre id="tout"></pre><script>
(async () => {
  reply.show({sid: "s1", name: "gameclub", replies: [], live: true, answers: {}, selections: [], pins: [], quick: [],
    note: "Claude is working on your prompt of 14:54. Its text shows here as it is written.", history: {rows: [], more: false}, older: null});
  await new Promise(r => setTimeout(r, 80));
  const box = q => document.querySelector(q).getBoundingClientRect();
  const words = document.createRange();
  words.selectNodeContents(document.getElementById("empty"));
  const w = box("#working"), t = words.getBoundingClientRect(), b = box("#body");
  document.getElementById("tout").textContent = JSON.stringify({shown: !document.getElementById("working").hidden,
    over: t.top - w.bottom, right: b.right - w.right, inside: w.left >= b.left});
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LiveEmptyPage(unittest.TestCase):
    def test_still_working_has_its_own_line_over_the_placeholder_at_every_width(self):
        for size in ("540,600", "820,700", "1400,700"):
            o = page_run(LIVE_EMPTY_TEST, size)
            self.assertNotIn("error", o)
            self.assertTrue(o["shown"] and o["inside"], (size, o))
            self.assertGreaterEqual(o["over"], 6, (size, o))
            self.assertAlmostEqual(o["right"], 22, delta=1, msg=(size, o))


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LivePage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(LIVE_TEST, "820,700", budget=6000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_live_text_answers_pins_and_sends_as_at_rest(self):
        o = self.o
        self.assertTrue(o["liveBody"])
        self.assertEqual((o["dimmed"], o["wholeOn"]), (0, True))  # nothing looks unavailable
        self.assertEqual(o["boxesAfterClick"], 2)  # the draft's box and the one the click opened
        self.assertGreaterEqual(o["quickShown"], 1)
        self.assertEqual(o["tabTo"], "m2#0")
        self.assertEqual(o["hint"], "Click to answer this item")
        self.assertEqual(o["area"], "area")
        self.assertEqual((o["pinned"], o["sent"]), (1, 1))
        self.assertNotIn("Still working", o["say"])

    def test_one_note_and_one_ring_left_of_copy_this_reply_and_a_draft_kept(self):
        self.assertEqual(self.o["note"], "Still working…")
        self.assertEqual(self.o["ring"], 1)
        gap, level, after = self.o["place"]
        self.assertEqual((round(gap), after), (6, True))
        self.assertLessEqual(abs(level), 1)
        self.assertTrue(self.o["still"])  # nothing moved when they went
        self.assertEqual(self.o["draft"], ["An earlier draft"])

    def test_when_the_turn_ends_the_same_replies_go_on(self):
        o = self.o
        self.assertFalse(o["endBody"])
        self.assertFalse(o["endNote"])
        self.assertEqual(o["endRing"], 0)
        self.assertEqual(o["endIds"], ["m1", "m2"])
        self.assertEqual(o["endDraft"], ["An earlier draft"])
        self.assertTrue(o["headSame"])  # the head's height is the same live and finished: nothing moved

    def test_a_pin_shown_meanwhile_is_not_live(self):
        self.assertFalse(self.o["pinView"])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LiveGrowPage(unittest.TestCase):
    """Each test but the first fails on the page before 2026-12-27."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(LIVE_GROW_TEST, "820,600", budget=6000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_answers_and_open_boxes_stay_under_their_own_blocks(self):
        self.assertEqual(self.o["ids"], ["m1", "m2", "m3"])
        self.assertEqual(self.o["kept"], ["keep me", "m1#1"])

    def test_the_block_under_the_pointer_does_not_move_when_text_above_goes(self):
        self.assertLessEqual(abs(self.o["moved"]), 1, self.o)

    def test_a_shut_code_block_stays_shut(self):
        self.assertTrue(self.o["shut"])

    def test_a_press_and_a_selection_hold_the_redraw_until_they_end(self):
        self.assertEqual((self.o["heldPress"], self.o["afterPress"]), (3, 4))
        self.assertTrue(self.o["focused"])
        self.assertEqual((self.o["heldSel"], self.o["afterSel"]), (4, 5))

    def test_the_panel_is_told_which_replies_have_a_box_open(self):
        self.assertEqual(self.o["told"], ["s1", ["m1"]])


# A newer prompt with no reply text yet (asked 2026-12-13): Latest still shows the last reply, with Still working over
# it; that reply answers as at rest; an answer typed there is saved and survives the switch to the new reply's first
# text; the placeholder's words follow every state (a cancelled prompt left "No reply since…" while the next one ran).
WORKING_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.pins = [];
  T_API.pin = (...a) => { T.pins.push(a); return Promise.resolve(null); };
  const $$ = q => [...document.querySelectorAll(q)];
  const head = line => reply.head({tabs: [{sid: "s1", name: "loan", dot: "open", on: true, full: "loan"}],
    meta: {where: "C:\\x", line}, open: true, hist: true});
  const old = [{id: "m1", when: "14:17", text: "Here is the plan.\n\nShall I go on?"}];
  const rows1 = [{id: "u1", when: "14:17", text: "plan it", latest: true, replies: ["m1"]}];
  const state = extra => Object.assign({sid: "s1", name: "loan", replies: old, live: false, working: true, answers: {},
    selections: [], note: "", pins: [], quick: [], history: {rows: rows1, more: false}, older: null,
    prompt: {when: "14:17", text: "plan it"}}, extra);
  const o = {};
  head("working on your prompt of 14:18");
  reply.show(state({}));
  await later(80);
  o.working = !document.getElementById("working").hidden;
  o.live = document.body.classList.contains("live");
  o.ids = $$("#replies .reply").map(r => r.dataset.id);
  o.pinAria = $$("#replies .rpin")[0].getAttribute("aria-disabled");
  $$("#replies .para")[1].click();
  await later(30);
  o.boxes = $$("#replies .ansrow").length;
  const t = $$("#replies .ans")[0];
  t.focus();
  document.execCommand("insertText", false, "Yes, go on");
  await later(400);
  o.saved = (T.drafts || []).map(d => [d[0], d[1], d[3]]);
  // the new reply's first text arrives while the box still has the keyboard: held, then drawn once it is left
  const answers = {"m1#1": {text: "Yes, go on", passage: "Shall I go on?"}};
  const rows2 = [{id: "u2", when: "14:18", text: "go", latest: true, replies: []}].concat([Object.assign({}, rows1[0], {latest: false})]);
  head("working on your prompt of 14:18");
  reply.show(state({replies: [{id: "n2", when: "14:19", text: "Looking at it."}], live: true, working: false, answers,
    history: {rows: rows2, more: false}, prompt: {when: "14:18", text: "go"}}));
  await later(40);
  o.heldIds = $$("#replies .reply").map(r => r.dataset.id);
  t.blur();
  await later(80);
  o.newIds = $$("#replies .reply").map(r => r.dataset.id);
  o.unsentRow = $$("#hrows .hx").map(b => b.classList.contains("unsent"));
  o.count = document.getElementById("count").textContent;
  o.newWorking = !document.getElementById("working").hidden;
  o.newLive = document.body.classList.contains("live");
  // no reply at all yet: the placeholder's words follow the state, also when no reply changed
  reply.show(state({sid: "s2", replies: [], working: false, note: "No reply since your prompt of 14:18 yet.", history: {rows: [], more: false}, prompt: null}));
  await later(40);
  reply.show(state({sid: "s2", replies: [], working: false, live: true, note: "Claude is working on your prompt of 14:18. Its text shows here as it is written.", history: {rows: [], more: false}, prompt: null}));
  await later(40);
  o.note = document.getElementById("empty").textContent;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class WorkingPage(unittest.TestCase):
    def test_the_last_reply_stays_answerable_under_still_working_and_its_answer_survives_the_switch(self):
        o = page_run(WORKING_TEST, "820,700", budget=6000, flags=("--force-prefers-reduced-motion",))
        self.assertNotIn("error", o)
        self.assertEqual((o["working"], o["live"], o["ids"], o["pinAria"]), (True, False, ["m1"], None))
        self.assertEqual(o["boxes"], 1)
        self.assertEqual(o["saved"], [["s1", "m1#1", "Yes, go on"]])
        self.assertEqual(o["heldIds"], ["m1"])  # nothing redrawn under the box being typed in
        self.assertEqual(o["newIds"], ["n2"])
        self.assertEqual(o["unsentRow"], [False, True])
        self.assertIn("1 more in another exchange", o["count"])
        self.assertEqual((o["newWorking"], o["newLive"]), (True, True))
        self.assertEqual(o["note"], "Claude is working on your prompt of 14:18. Its text shows here as it is written.")


# The History rows after a restart (sentAs empty): each row's breathing, from the drafts the panel hands the page.
UNSENT_TEST = r"""<pre id="tout"></pre><script>
(async () => {
  const rows = [{id: "u3", when: "10:29", text: "third", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second", latest: false, replies: ["m2"]},
                {id: "u1", when: "09:00", text: "first", latest: false, replies: ["m1a", "m1b"]}];
  reply.head({tabs: [{sid: "s1", name: "x", dot: "open", on: true, full: "x"}], meta: {where: "C:\\x", line: ""}, open: true, hist: null});
  reply.show({sid: "s1", name: "x", replies: [{id: "m3", when: "10:30", text: "Latest reply."}], answers: %s,
    selections: [], note: "", pins: [], history: {rows, more: false}, older: null});
  await new Promise(r => setTimeout(r, 80));
  document.getElementById("tout").textContent = JSON.stringify([...document.querySelectorAll("#hrows .hx")].map(b => b.classList.contains("unsent")));
})();
</script>
"""


class Unsent(unittest.TestCase):
    """A History row breathes only for an answer that has not gone to the session, also after a restart (2026-12-07:
    every row breathed, the sends being remembered by the page's run alone)."""
    prompt_text = staticmethod(pyw("prompt_text", "prompt_words", "PASTED", "PROMPT_FULL", "PASTE_OPEN",
                                   "PASTE_SHUT")["prompt_text"])

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        self.file = os.path.join(self.dir, "reply-drafts.json")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def panel(self, fail=False):
        import queue
        names = ("reply_send", "keep_answers", "card_say")
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        keep = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
        keep += [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("ok", "err")]
        ns = {"json": json, "paste_sign": lambda before, after, text: None}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        p = type("P", (), {n: ns[n] for n in names})()
        p.paste_seen = {}
        p.sessions, p.send_lock, p.send_to, p.events = [], threading.Lock(), None, queue.Queue()
        p.window = type("W", (), {"evaluate_js": lambda self, js: None})()
        p.paste_reply = lambda sid, answers, raw=None, what=None, pics=None: {"t": "x", "err": fail}
        p.prompt_id, p.paste_mark = lambda s: None, lambda *a: None
        p.drafts = ar.Drafts(self.file)
        return p

    def answer(self, p, key, words, passage="Shall I?"):
        p.drafts.put("s1", key, passage, words, now=100)
        return {"key": key, "passage": passage, "text": words, "files": []}

    def rows(self):
        """The rows that breathe, in a page started afresh on the store as a restarted panel reads it."""
        return page_run(UNSENT_TEST % json.dumps(ar.Drafts(self.file).get("s1")))

    @unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
    def test_no_row_breathes_after_any_send_path_and_one_does_for_a_real_draft(self):
        p = self.panel()
        p.reply_send("s1", [self.answer(p, "m3#0", "Uygundur")])  # a quick answer, Send All with one reply
        p.reply_send("s1", [self.answer(p, "m2#1", "Yes, keep it.")])  # an older row's own send
        both = [self.answer(p, "m1a#0", "Fine."), dict(self.answer(p, "m1a#whole", "All good."), older=True),
                self.answer(p, "m1b#0", "Also fine.")]
        p.reply_send("s1", both)  # Send All, two replies
        p.reply_send("s1", [{"key": "m3#", "passage": "", "text": ""}])  # a reply sent as it is: no draft made
        # typed less than 300 ms before the press: the store hears of it from the send itself
        p.reply_send("s1", [{"key": "m3#2", "passage": "And?", "text": "No. ", "files": []}])
        p.drafts.put("s1", "m3#2", "And?", "No.")  # its own late save changes nothing
        self.assertNotIn("m3#", ar.Drafts(self.file).get("s1"))
        self.assertEqual(self.rows(), [False, False, False])
        self.answer(p, "m2#0", "Not sent yet.")
        self.assertEqual(self.rows(), [False, True, False])
        p.drafts.put("s1", "m2#0", "Shall I?", "")
        p.drafts.put("s1", "m1b#0", "Shall I?", "Changed after the send.")
        self.assertEqual(self.rows(), [False, False, True])

    def test_a_failed_send_marks_nothing(self):
        p = self.panel(fail=True)
        p.reply_send("s1", [self.answer(p, "m3#0", "Yes.")])
        self.assertNotIn("sent", ar.Drafts(self.file).get("s1")["m3#0"])

    def test_old_drafts_a_later_prompt_carried_count_as_sent_the_rest_stay(self):
        d = ar.Drafts(self.file)
        reply = "Shall I?\n\n| a | b |\n|---|---|\n| row | x |\n\nSecond.\n\nThird."
        typed = {"m1#0": ("Shall I?", "Yes,\n\n> not now :2"), "m1#1.1": ("| row | x |", "this one"),
                 "m1#2-3": ("Second.\n\nThird.", "both"), "m1#whole": (reply, "overall")}
        for k, (passage, words) in typed.items():
            d.put("s1", k, passage, words, now=100)
        line = {"m1#0": 0, "m1#1.1": 4, "m1#2-3": 8, "m1#whole": -1}
        sent = ar.format_answered_replies([(reply, "10:00", [(line[k], p, w, ar.span_of(k.split("#")[1]))
                                                           for k, (p, w) in typed.items()])])
        prompt = self.prompt_text({"type": "user", "message": {"role": "user", "content":
                                   '<pasted_content id="p1">\n%s\n</pasted_content id="p1">\n\nand typed after' % sent}}, True)
        d.put("s1", "m1#4", "Third.", "never sent", now=100)
        d.put("s1", "m1#3", "Third.", "bot", now=100)  # only part of an answer that went
        d.put("s1", "m1#2", "Second.", "both", now=100)  # the same words under another block
        d.put("s1", "m2#0", "Shall I?", "Yes,\n\n> not now :2", now=100)  # a reply after that prompt
        exchanges = [(300, "go on", {"m2"}), (200, prompt, {"mX"}), (50, "first", {"m1"})]
        self.assertTrue(d.settle("s1", exchanges))
        got = ar.Drafts(self.file).get("s1")
        self.assertEqual(sorted(k for k, a in got.items() if a.get("sent")), sorted(typed))
        d.put("s1", "m1#0", "Shall I?", "Yes, typed again later", now=400)  # newer than every prompt
        self.assertFalse(d.settle("s1", exchanges))


class HistoryPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        # reduced motion: headless --dump-dom never runs a transition, so the list's width would read its start value
        cls.o = page_run(HISTORY_TEST, "820,700", budget=8000, flags=("--force-prefers-reduced-motion",))
        cls.n = page_run(NARROW_TEST, "600,600", budget=3000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertNotIn("error", self.n)

    def test_the_list_at_the_left_newest_first_latest_on_top(self):
        st = self.o["start"]
        self.assertEqual(st["list"], [["Latest · 10:29", "third prompt", True, False],
                                      ["10:10", "second prompt with quite a few words in it to wrap over two lines of the narrow list", False, False],
                                      ["25 Nov 09:00", "first", False, False]])
        self.assertEqual((st["shown"], st["shut"], st["width"], st["beside"]), (["m3"], False, 172, True))
        self.assertEqual(st["edge"][0], st["edge"][1])  # the rows' text on the head's left edge
        self.assertEqual(st["older"], "Show Older")
        self.assertEqual(st["clamp"], 32)  # two lines, cut
        self.assertTrue(st["tip"].startswith("second prompt with quite") and st["tip"].endswith("\nShows Claude's replies to your prompt of 10:10."))
        self.assertTrue(st["label"].startswith("10:10, second prompt"))
        self.assertTrue(st["scrollX"])

    def test_a_row_shows_its_exchange_in_place_of_latest(self):
        r = self.o["row"]
        self.assertEqual((r["asked"], r["shown"], r["text"]), ([["s1", "u2"]], ["m2"], True))
        self.assertEqual([x[2] for x in r["list"]], [False, True, False])

    def test_an_answer_typed_there_is_saved_and_marks_its_row_until_sent(self):
        t = self.o["typed"]
        self.assertEqual(t["drafts"], [["s1", "m2#1", "Shall I keep it?", "Yes, keep it."]])
        self.assertEqual([x[3] for x in t["list"]], [False, True, False])
        self.assertTrue(t["count"].startswith("1 answer"))
        self.assertEqual(t["still"], ["none", "rgb(219, 228, 255)"])  # reduced motion: no pulse, the tint held

    def test_it_stays_when_another_row_is_shown(self):
        l = self.o["latest"]
        self.assertEqual((l["shown"], l["asked"]), (["m3"], ["s1", ""]))
        self.assertEqual([x[2:] for x in l["list"]], [[True, False], [False, True], [False, False]])
        self.assertEqual(l["count"], "No answer yet · 1 more in another exchange")
        self.assertEqual([x[3] for x in self.o["stored"]["list"]], [False, True, False])
        self.assertEqual(self.o["back"]["boxes"][0], "Yes, keep it.")

    def test_sending_from_an_older_exchange(self):
        self.assertEqual(self.o["back"]["own"], 0)  # one reply: Send All to Session is its send
        self.assertEqual(self.o["two"]["own"], [True, True])
        s = self.o["sent"]
        self.assertEqual(s["sends"], [["s1", [["m2#1", "Yes, keep it.", "Shall I keep it?", 2]]]])
        self.assertEqual(s["marks"], ["sent"])
        self.assertEqual([x[3] for x in s["list"]], [False, False, False])  # sent: no mark
        two = self.o["two"]
        self.assertEqual((two["shown"], two["whole"]), (["m1a", "m1b"], "m1b#whole"))
        self.assertEqual(two["sent"], [["m1b#0", "Fine."]])
        self.assertEqual([x[3] for x in two["list"]], [False, False, False])

    def test_show_older_asks_once_and_waits_for_the_rows(self):
        o = self.o["older"]
        self.assertEqual((o["asked"], o["text"]), (["s1"], "Loading…"))
        self.assertEqual(o["after"], [4, False, ["m1a", "m1b"]])

    def test_the_list_folds_to_a_strip_and_back_and_the_choice_is_kept(self):
        f = self.o["fold"]
        self.assertEqual((f["shut"], f["width"], f["saved"], f["rowsShown"]), (True, 30, [False], "block"))
        self.assertTrue(f["tip"].startswith("Shows the history list"))
        self.assertEqual(f["again"], [False, [False, True]])

    def test_folded_the_strip_lists_the_exchanges_by_number(self):
        s = self.o["strip"]
        b = s["buttons"]
        self.assertEqual([x[0] for x in b], ["1", "2", "3", "4"])  # digits, 1 the Latest, the open list's order
        self.assertEqual({x[1] for x in b}, {22})  # narrow, one size
        self.assertTrue(s["inside"])  # inside the 30 px strip
        self.assertEqual((s["words"], s["time"]), ("none", "none"))  # the number alone
        self.assertEqual([x[3] for x in b], [False, False, False, False])  # every answer sent
        self.assertEqual(b[0][4], "Latest · 10:29\nthird prompt")  # the row's time and first words
        self.assertEqual(b[1][4], "10:10\nsecond prompt with quite a few words in it to wrap over two lines of the narrow…")  # cut at 80
        self.assertEqual(b[3][4], "24 Nov 18:00\nzero")
        d = s["dots"]  # an answer changed after it was sent: its button marked
        self.assertEqual([x[0] for x in d], [False, True, False, False])
        self.assertTrue(d[1][1].endswith("\nUnsent answer: press Send to Session when ready"), d[1][1])
        self.assertEqual(sum(x[2] for x in b), 1)  # the one shown is marked
        self.assertEqual(s["older"], ["…", "none", 22, "Show Older",
                                      "Adds the 10 exchanges before these, read from the session's transcript"])
        self.assertEqual(s["second"]["shown"], ["m2"])  # a click opens that exchange as a row does
        self.assertEqual(s["second"]["on"], [False, True, False, False])
        self.assertEqual(s["second"]["asked"], ["s1", "u2"])
        self.assertEqual(s["first"], {"shown": ["m3"], "on": [True, False, False, False]})
        self.assertEqual(s["olderAsked"], 2)  # Show Older from the strip asks as the list's does

    def test_a_narrow_window_starts_with_it_folded_unless_a_choice_was_kept(self):
        self.assertEqual(self.n["narrow"], [True, 30])
        self.assertEqual((self.n["kept"], self.n["saved"]), (False, []))

    def test_another_session_shows_its_own_list_and_latest(self):
        o = self.o["other"]
        self.assertEqual((o["list"], o["shown"], o["asked"]), ([["Latest · 11:00", "hi", True, False]], ["z1"], ["s1", "u2"]))  # s1 keeps its row

    def test_a_pins_chip_shows_its_time_alone_and_its_words_in_its_tooltip(self):
        c = self.o["chips"]
        self.assertEqual(c[0][0], "Latest")
        self.assertEqual(c[1], ["25 Nov 15:33", "Shows this pinned reply: Old words here and more.\nDouble-click or right-click to rename it.", "Pinned reply of 25 Nov 15:33: Old words here"])
        self.assertEqual(c[2][:2], ["09:15", "Shows this pinned reply: Today words.\nDouble-click or right-click to rename it."])
        self.assertLess(self.o["chipW"], 130)


# The shown exchange's own prompt (asked 2026-12-06): over an older exchange's replies, under Latest's at the page's
# end; a quiet box, its first three lines, a click opens it whole and another shuts it; a short one is no control;
# never an answer box, never in Copy or a send; not on a pin's chip, and none without a prompt or a reply.
PROMPT_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const LONG = "Line one of a long prompt.\nLine two.\nLine three.\nLine four, which the box cuts.\nLine five.\nLine six.";
  const OLD = {
    x2: {replies: [{id: "m2a", when: "10:11", text: "First reply.\n\nShall I go on?"}, {id: "m2b", when: "10:12", text: "Second reply."}],
         prompt: {when: "10:10", text: LONG}},
    x1: {replies: [{id: "m1", when: "09:01", text: "Old reply."}], prompt: {when: "09:00", text: "[Image #1] Is this the right button?"}},
    x0: {replies: [], prompt: {when: "08:00", text: LONG}}};
  T.exchanges = [];
  T_API.exchange = (sid, id) => { T.exchanges.push([sid, id]); return Promise.resolve(id ? {older: Object.assign({id}, OLD[id])} : {older: null}); };
  const rows = [{id: "x3", when: "10:29", text: "now", latest: true, replies: ["m3"]},
    {id: "x2", when: "10:10", text: "Line one of a long prompt. Line two.", latest: false, replies: ["m2a", "m2b"]},
    {id: "x1", when: "09:00", text: "[Image #1] Is this the right button?", latest: false, replies: ["m1"]},
    {id: "x0", when: "08:00", text: "Line one of a long prompt.", latest: false, replies: []}];
  const state = extra => Object.assign({sid: "s1", name: "gameclub", replies: [{id: "m3", when: "10:30", text: "Latest reply."}],
    answers: {}, selections: [], note: "", pins: [{id: "p1", label: "Pinned.", when: "09:30", text: "Pinned reply."}],
    history: {rows, more: false}, older: null}, extra || {});
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"}],
    meta: {name: "gameclub", where: "C:\\x", line: "last reply 10:30"}, open: true, hist: true});
  reply.show(state());
  await later(80);
  const P = document.getElementById("prompt"), $$ = q => [...document.querySelectorAll(q)];
  const look = () => {
    const t = P.querySelector(".pt"), r = P.getBoundingClientRect(), first = document.querySelector("#replies .reply, #empty:not([hidden])");
    return {hidden: P.hidden, label: P.querySelector(".pl span") ? P.querySelector(".pl span").textContent : null,
      text: t ? t.textContent : null, h: t ? Math.round(t.getBoundingClientRect().height) : 0,
      cut: P.classList.contains("cut"), open: P.classList.contains("open"), role: P.getAttribute("role"),
      expanded: P.getAttribute("aria-expanded"), tip: P.dataset.tip || null, cursor: getComputedStyle(P).cursor,
      chev: P.querySelector(".pl svg") ? getComputedStyle(P.querySelector(".pl svg")).display : null,
      above: first && !P.hidden ? r.bottom <= first.getBoundingClientRect().top : null,
      edge: [Math.round(r.left), Math.round(document.getElementById("replies").getBoundingClientRect().left)],
      boxes: $$("#replies .ansrow, #prompt .ans").length};
  };
  const B = document.getElementById("body"), R = document.getElementById("replies");
  const end = () => Object.assign(look(), {under: P.getBoundingClientRect().top >= R.getBoundingClientRect().bottom,
    top: B.scrollTop, seen: P.getBoundingClientRect().bottom <= B.getBoundingClientRect().bottom + 1});
  const o = {bare: look()};  // no prompt known
  const longReply = [{id: "m3", when: "10:30", text: Array.from({length: 40}, (_, i) => "Paragraph " + i + ".").join("\n\n")}];
  const latest = {replies: longReply, prompt: {when: "10:29", text: LONG}};
  reply.show(state(latest));
  await later(80);
  B.scrollTop = B.scrollHeight;
  o.latest = end();
  seek({top: B.scrollTop, end: true});  // following the end, as after a pass
  const stood = B.scrollTop;
  P.click();
  await later(300);
  o.latestOpen = Object.assign(end(), {stood});
  reply.show(state(latest));
  await later(80);
  o.latestKept = end();
  reply.show(state({replies: [], note: "Claude is working.", prompt: {when: "10:40", text: "newer"}}));
  await later(80);
  o.working = look();
  reply.show(state());
  await later(80);
  document.querySelector('#hrows .hx[data-x="x2"]').click();
  await later(80);
  o.long = look();
  const typedIn = () => {  // what an answer box gives typed text: a box with text, drawn by the page's own rules, then gone
    const r = document.createElement("div"); r.className = "ansrow"; r.innerHTML = '<div class="ans has">typed</div>';
    document.getElementById("replies").append(r); const v = (s => [s.fontSize, s.lineHeight, s.color])(getComputedStyle(r.firstChild)); r.remove(); return v; };
  const ty = el => el ? (s => [s.fontSize, s.lineHeight, s.color])(getComputedStyle(el)) : null;
  // the person's own words at the replies' size in the blue an answer box gives what they type; the label a
  // readable label beside them (asked 2026-12-28)
  o.type = {pt: ty(P.querySelector(".pt")), para: ty(document.querySelector("#replies .para:not(.code)")),
    ans: typedIn(), label: ty(P.querySelector(".pl")), bg: getComputedStyle(P).backgroundColor, cursor: getComputedStyle(P.querySelector(".pt")).cursor,
    select: getComputedStyle(P.querySelector(".pt")).userSelect};
  o.nat = natural();
  P.click();
  await later(300);
  o.opened = look();
  o.natOpen = natural();
  reply.show(state({older: Object.assign({id: "x2"}, OLD.x2)}));  // the panel's next pass: it stays open
  await later(80);
  o.kept = look();
  P.click();
  await later(300);
  o.shut = look();
  // an answer, Send All to Session and Copy: the prompt is in none of them
  document.querySelectorAll("#replies .para")[1].click();
  await later(20);
  document.execCommand("insertText", false, "Yes, go on.");
  document.activeElement.blur();
  await later(400);
  document.getElementById("send").click();
  await later(60);
  document.getElementById("copy").click();
  await later(60);
  const sent = JSON.stringify([T.sends, T.copies]);
  o.sends = {n: [T.sends.length, T.copies.length], keys: T.sends[0][1].map(a => a.key), prompt: /Line (one|four)/.test(sent)};
  // a short prompt with a picture's label: whole, no control
  document.querySelector('#hrows .hx[data-x="x1"]').click();
  await later(80);
  o.short = look();
  document.getElementById("send").click();  // one reply, no answer: the reply as it is, never the prompt
  await later(60);
  o.shortSent = T.sends.slice(-1)[0][1].map(a => [a.key, a.text, a.passage]);
  // an exchange with no reply: its prompt, then the note
  document.querySelector('#hrows .hx[data-x="x0"]').click();
  await later(80);
  o.none = Object.assign(look(), {empty: document.getElementById("empty").textContent});
  showView("p1");  // a pin's chip: no prompt
  await later(80);
  o.pin = look();
  document.querySelector('#hrows .hx[data-x="x2"]').click();
  await later(80);
  o.back = look();
  reply.show(state(latest));
  document.querySelector('#hrows .hx[data-x=""]').click();  // Latest: its own, at the end, shut
  await later(80);
  o.latestAgain = end();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# The shown History row kept in sight (asked 2026-12-27: dragged shorter, the window left the chosen 14:36 row cut at
# the list's bottom edge). A real resize in headless Edge (Playwright): the chosen row stays whole inside the list's
# visible box at every step of a shrinking window, the list moved the least; the head growing (pins) and the list
# folding keep it too; a row scrolled out by hand stays out on a resize; a row chosen out of sight is brought in.
HIST_KEEP_SETUP = r"""() => {
  T_API.exchange = (sid, id) => Promise.resolve(id ? {older: {id, replies: [{id: "r" + id, when: "10:00", text: "Older reply " + id}]}} : {older: null});
  const rows = Array.from({length: 16}, (_, i) => ({id: i ? "u" + i : "u0", when: i ? "14:" + String(36 - i).padStart(2, "0") : "14:40",
    text: (i ? "an older prompt, long enough for two lines of the list, number " : "the latest prompt, two lines of words here ") + i,
    latest: !i, replies: [i ? "r" + "u" + i : "m0"]}));
  window.KEEP = {state: extra => Object.assign({sid: "s1", name: "x", replies: [{id: "m0", when: "14:41", text: "Latest reply."}],
    answers: {}, selections: [], note: "", pins: [], history: {rows, more: true}, older: null}, extra || {})};
  reply.head({tabs: [{sid: "s1", name: "x", dot: "open", when: "14:41", on: true, full: "x"}], meta: {name: "x", where: "C:\\x", line: ""}, open: true, hist: true});
  reply.show(KEEP.state());
}"""
HIST_KEEP_SEEN = r"""() => {
  const l = document.getElementById("hrows"), el = l.querySelector(".hx.on"), b = l.getBoundingClientRect();
  if (!el) return null;
  const r = el.getBoundingClientRect(), top = b.top + l.clientTop, bot = top + l.clientHeight;
  return {inside: r.top >= top - .5 && r.bottom <= bot + .5, cut: r.top < bot && r.bottom > bot + .5, gapBelow: Math.round(bot - r.bottom),
    gapAbove: Math.round(r.top - top), scroll: Math.round(l.scrollTop), list: l.clientHeight, x: el.dataset.x, h: Math.round(r.height)};
}"""


SAVED_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.forgot = [];
  T_API.forget = (sid, key) => { T.forgot.push([sid, key]); return Promise.resolve(true); };
  const rows = [{id: "u3", when: "10:29", text: "third prompt", latest: true, replies: ["m3"]},
                {id: "u2", when: "10:10", text: "second prompt", latest: false, replies: ["m2"]}];
  // "gone": a reply in no row (its exchange left the list after a restart); two answers not sent, one sent
  const A1 = {text: "Call it Inbox", passage: "**2. Waiting for you**\nThe list of what you must do.", at: 1798373974};
  const A2 = {text: "Nerede görünür?", passage: "- If there is work: one line over the menu.", at: 1798373997};
  const rest = {"gone#3": {text: "Uygundur", passage: "Fine?", at: 1798373000, sent: true},
    "m2#0": {text: "on a listed row", passage: "Older reply.", at: 1798373000}};
  const answers = Object.assign({"gone#1": A1, "gone#2": A2}, rest);
  const state = extra => Object.assign({sid: "s1", name: "gameclub", replies: [{id: "m3", when: "10:30", text: "Latest reply."}],
    answers, selections: [], note: "", pins: [], history: {rows, more: true}, older: null}, extra || {});
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"}], meta: {name: "gameclub", where: "C:\\x", line: ""}, open: true, hist: null});
  reply.show(state());
  await later(80);
  const $ = q => document.querySelector(q), $$ = q => [...document.querySelectorAll(q)];
  const row = () => $("#savedRow"), sheet = () => $("#saved");
  const o = {start: {row: row() && [row().querySelector(".ht").textContent, row().querySelector(".hw").textContent, row().classList.contains("unsent"),
    row().getAttribute("aria-expanded")], count: $("#count").textContent, rows: $$("#hrows .hx").length, open: !sheet().hidden}};
  row().click();
  await later(60);
  const cards = () => $$("#saved .svitem").map(c => [c.dataset.key, (c.querySelector(".svq") || {}).textContent || "", c.querySelector(".svtext").textContent]);
  const typedIn = () => {  // what an answer box gives typed text: a box with text, drawn by the page's own rules, then gone
    const r = document.createElement("div"); r.className = "ansrow"; r.innerHTML = '<div class="ans has">typed</div>';
    document.getElementById("replies").append(r); const v = (s => [s.fontSize, s.lineHeight, s.color])(getComputedStyle(r.firstChild)); r.remove(); return v; };
  const ty = el => el ? (s => [s.fontSize, s.lineHeight, s.color])(getComputedStyle(el)) : null;
  o.type = {text: ty($("#saved .svtext")), para: ty($("#replies .para:not(.code)")), ans: typedIn(),
    bg: getComputedStyle($("#saved .svtext")).backgroundColor, q: ty($("#saved .svq"))};
  o.opened = {open: !sheet().hidden, focus: document.activeElement === sheet(), title: $("#svt").textContent, cards: cards(),
    expanded: row().getAttribute("aria-expanded"), when: $("#saved .svwhen").textContent.startsWith("Typed ")};
  $$("#saved .svcopy")[0].click();
  await later(60);
  o.copied = {codes: (T.codes || []).slice(), said: $("#saved .svsay").textContent};
  $$("#saved .svdel")[1].click();
  await later(30);
  o.ask = {q: $("#saved .svask").textContent, buttons: [...$("#saved .svask").parentElement.querySelectorAll("button")].map(b => b.textContent.trim()), focus: document.activeElement.textContent};
  $("#saved .svno").click();
  await later(30);
  o.kept = {cards: cards().length, ask: $$("#saved .svask").length, forgot: T.forgot.length};
  $$("#saved .svdel")[1].click();
  await later(30);
  $("#saved .svyes").click();
  await later(300);
  o.deleted = {forgot: T.forgot.slice(), cards: cards(), count: $("#count").textContent};
  sheet().dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await later(200);
  o.esc = {open: !sheet().hidden, expanded: row() && row().getAttribute("aria-expanded")};
  // the store without the two: the row goes
  reply.show(state({answers: Object.assign({}, rest)}));
  await later(80);
  o.none = {row: !!row(), count: $("#count").textContent};
  // typed in the last 300 ms: handed to the panel as it quits
  $$("#replies .para")[0].click();
  await later(20);
  document.execCommand("insertText", false, "half a thought");
  o.pending = reply.pendingDrafts().map(a => [a.sid, a.key, a.text]);
  await later(400);
  o.pendingAfter = reply.pendingDrafts().length;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class SavedPage(unittest.TestCase):
    """Saved Answers (asked 2026-12-27): an answer not sent whose reply the window no longer shows is reachable, named,
    copied and deleted only by the user; what was typed in the last 300 ms is handed over as the panel quits."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(SAVED_TEST, "820,700", budget=8000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_an_answers_words_are_the_blue_of_an_answer_box_at_the_replies_size(self):
        # asked 2026-12-28: the person's own words read-only in this window are the blue an answer box gives what is
        # typed (--text 13/19, then --text 14/22 before), at the replies' size; the passage (Claude's) stays muted
        t = self.o["type"]
        self.assertEqual(t["text"][:2], t["para"][:2])
        self.assertEqual(t["text"][2], t["ans"][2])
        self.assertEqual(t["text"][2], "rgb(27, 77, 245)")
        self.assertGreaterEqual(contrast(t["text"][2], t["bg"]), 4.5, t)
        self.assertNotEqual(t["q"][2], t["text"][2])

    def test_a_row_after_the_history_names_them(self):
        st = self.o["start"]
        self.assertEqual(st["row"], ["Saved Answers", "2 answers not sent", True, "false"])
        self.assertEqual(st["rows"], 3)
        self.assertFalse(st["open"])
        self.assertIn("2 in Saved Answers", st["count"])

    def test_the_sheet_lists_them_newest_first_with_their_passage(self):
        op = self.o["opened"]
        self.assertTrue(op["open"] and op["focus"] and op["when"])
        self.assertEqual((op["title"], op["expanded"]), ("Saved Answers", "true"))
        self.assertEqual([c[0] for c in op["cards"]], ["gone#2", "gone#1"])  # the sent one is not there
        self.assertEqual(op["cards"][1][2], "Call it Inbox")
        self.assertTrue(op["cards"][1][1].startswith("2. Waiting for you\n"))  # read as words: no ** marks

    def test_copy_takes_the_passage_quoted_and_the_answer(self):
        self.assertEqual(self.o["copied"]["codes"], ["> - If there is work: one line over the menu.\n\nNerede görünür?"])
        self.assertEqual(self.o["copied"]["said"], "Copied")

    def test_delete_asks_first_and_keep_keeps(self):
        a = self.o["ask"]
        self.assertEqual(a["q"], "Delete this answer for good?")
        self.assertEqual(a["buttons"], ["Keep", "Yes, Delete"])
        self.assertEqual(a["focus"], "Keep")
        self.assertEqual(self.o["kept"], {"cards": 2, "ask": 0, "forgot": 0})
        d = self.o["deleted"]
        self.assertEqual(d["forgot"], [["s1", "gone#1"]])
        self.assertEqual([c[0] for c in d["cards"]], ["gone#2"])
        self.assertIn("1 in Saved Answers", d["count"])

    def test_esc_closes_and_the_row_goes_with_the_last_one(self):
        self.assertEqual(self.o["esc"], {"open": False, "expanded": "false"})
        self.assertEqual(self.o["none"]["row"], False)
        self.assertNotIn("Saved Answers", self.o["none"]["count"])

    def test_typed_in_the_last_300_ms_is_handed_over(self):
        self.assertEqual(self.o["pending"], [["s1", "m3#0", "half a thought"]])
        self.assertEqual(self.o["pendingAfter"], 0)


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class HistKeepPage(unittest.TestCase):
    o = None
    IGNORE = None
    SHOT = os.environ.get("HIST_KEEP_SHOT")  # pictures to look at: <prefix>-<step>.png

    @classmethod
    def setUpClass(cls):
        PywebviewMousePage.setUpClass.__func__(cls)  # the same page and browser, this class's drive()

    @classmethod
    def drive(cls, pg, url):
        pg.set_viewport_size({"width": 820, "height": 900})
        pg.goto(url)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.evaluate(HIST_KEEP_SETUP)
        pg.wait_for_timeout(120)
        o = {"errors": errors}
        seen = lambda: pg.evaluate(HIST_KEEP_SEEN)
        pg.click('#hrows .hx[data-x="u8"]')  # a row low in the list, in sight in a tall window
        pg.wait_for_timeout(120)
        o["chosen"] = seen()
        o["steps"] = []
        for h in (820, 700, 600, 520, 470, 430):  # dragged shorter, a step at a time
            pg.set_viewport_size({"width": 820, "height": h})
            pg.wait_for_timeout(80)
            o["steps"].append([h, seen()])
        if cls.SHOT:
            pg.screenshot(path=cls.SHOT + "-short.png")
        pg.set_viewport_size({"width": 820, "height": 900})  # taller again: nothing to do, nothing moves back
        pg.wait_for_timeout(80)
        o["taller"] = seen()
        pg.set_viewport_size({"width": 820, "height": 470})
        pg.wait_for_timeout(80)
        # the head grows (eight pins' chips): the list shorter, the row kept whole
        pins = [{"id": "p%d" % i, "label": "", "when": "2%d Dec 1%d:0%d" % (i, i, i), "text": "Pinned %d" % i} for i in range(8)]
        pg.evaluate("ps => reply.show(KEEP.state({pins: ps}))", pins)
        pg.wait_for_timeout(120)
        o["pins"] = [pg.evaluate("() => document.getElementById('head').offsetHeight"), seen()]
        # a scroll by hand that takes the row out of sight: a resize then leaves the list where the user put it
        pg.evaluate("() => { const l = document.getElementById('hrows'); l.scrollTop = 0; }")
        pg.wait_for_timeout(80)
        o["byHand"] = seen()
        pg.set_viewport_size({"width": 820, "height": 440})
        pg.wait_for_timeout(80)
        o["byHandResized"] = seen()
        # another row chosen while out of sight (a tab switch, a press elsewhere): brought into sight
        pg.evaluate("() => showExchange('u14')")
        pg.wait_for_timeout(120)
        o["far"] = seen()
        # the list folded to its strip: the row's number button kept in sight
        pg.click("#histw")
        pg.wait_for_timeout(120)
        o["strip"] = seen()
        pg.set_viewport_size({"width": 820, "height": 400})
        pg.wait_for_timeout(80)
        o["stripShort"] = seen()
        pg.click("#histw")
        pg.wait_for_timeout(120)
        if cls.SHOT:
            pg.screenshot(path=cls.SHOT + "-open.png")
        # the window folded to its head, shortened, opened again: the row in sight
        pg.evaluate("() => reply.head({tabs: [{sid: 's1', name: 'x', dot: 'open', when: '14:41', on: true, full: 'x'}], meta: {name: 'x', where: 'C:\\\\x', line: ''}, open: false, hist: true})")
        pg.wait_for_timeout(80)
        pg.set_viewport_size({"width": 820, "height": 380})
        pg.evaluate("() => reply.head({tabs: [{sid: 's1', name: 'x', dot: 'open', when: '14:41', on: true, full: 'x'}], meta: {name: 'x', where: 'C:\\\\x', line: ''}, open: true, hist: true})")
        pg.wait_for_timeout(120)
        o["unfolded"] = seen()
        o["nearest"] = pg.evaluate("""() => typeof histNearest !== "function" ? null : [histNearest(0, 300, 100, 59), histNearest(0, 300, 280, 59), histNearest(200, 300, 100, 59),
          histNearest(0, 40, 100, 59), histNearest(50, 300, 40, 59)]""")
        o["smooth"] = pg.evaluate("() => getComputedStyle(document.getElementById('hrows')).scrollBehavior")
        return o

    def test_no_error(self):
        self.assertEqual(self.o["errors"], [])

    def test_the_chosen_row_stays_whole_while_the_window_shrinks(self):
        self.assertTrue(self.o["chosen"]["inside"])
        self.assertEqual(self.o["chosen"]["x"], "u8")
        moved = False
        for h, st in self.o["steps"]:
            self.assertTrue(st["inside"], (h, st))
            self.assertFalse(st["cut"], (h, st))
            if st["scroll"]:
                moved = True
                self.assertLessEqual(abs(st["gapBelow"]), 1, (h, st))  # the least move: its bottom on the list's bottom
        self.assertTrue(moved)  # the list really had to scroll (the old page left it cut)

    def test_taller_again_nothing_moves_back(self):
        self.assertTrue(self.o["taller"]["inside"])
        self.assertEqual(self.o["taller"]["scroll"], self.o["steps"][-1][1]["scroll"])

    def test_the_head_growing_keeps_it_whole(self):
        head, st = self.o["pins"]
        self.assertGreater(head, 100)
        self.assertTrue(st["inside"], st)

    def test_a_scroll_by_hand_is_never_undone_by_a_resize(self):
        self.assertFalse(self.o["byHand"]["inside"])
        self.assertEqual(self.o["byHandResized"]["scroll"], 0)
        self.assertFalse(self.o["byHandResized"]["inside"])

    def test_a_row_chosen_out_of_sight_is_brought_into_sight(self):
        self.assertEqual(self.o["far"]["x"], "u14")
        self.assertTrue(self.o["far"]["inside"], self.o["far"])
        self.assertLessEqual(abs(self.o["far"]["gapBelow"]), 1)

    def test_folded_to_its_strip_and_shorter_still_in_sight(self):
        self.assertEqual(self.o["strip"]["h"], 22)
        self.assertTrue(self.o["strip"]["inside"], self.o["strip"])
        self.assertTrue(self.o["stripShort"]["inside"], self.o["stripShort"])

    def test_the_window_opened_from_its_head_shows_it(self):
        self.assertTrue(self.o["unfolded"]["inside"], self.o["unfolded"])

    def test_the_least_move_and_no_animation(self):
        self.assertEqual(self.o["nearest"], [0, 39, 100, 100, 40])  # in sight; below; above; taller than the list; above
        self.assertEqual(self.o["smooth"], "auto")


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class PromptPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(PROMPT_TEST, "820,700", budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_none_on_a_pins_chip_without_a_prompt_or_without_a_reply(self):
        for k in ("bare", "pin", "working"):
            self.assertTrue(self.o[k]["hidden"], k)

    def test_latest_shows_it_after_the_replies_at_the_pages_end(self):
        for k in ("latest", "latestAgain"):
            l = self.o[k]
            self.assertEqual((l["hidden"], l["label"], l["h"], l["cut"], l["open"], l["under"]),
                             (False, "Your prompt of 10:29", 66, True, False, True), k)
            self.assertEqual(l["edge"][0], l["edge"][1], k)
        self.assertTrue(self.o["latest"]["seen"])

    def test_opened_under_latest_it_grows_downward_and_the_page_stays(self):
        o = self.o["latestOpen"]
        self.assertEqual((o["open"], o["h"], o["top"]), (True, 132, o["stood"]))
        self.assertEqual((self.o["latestKept"]["open"], self.o["latestKept"]["top"]), (True, o["stood"]))

    def test_a_long_prompt_shows_its_first_three_lines_over_the_replies(self):
        l = self.o["long"]
        self.assertEqual((l["hidden"], l["label"], l["h"], l["cut"], l["open"]), (False, "Your prompt of 10:10", 66, True, False))
        self.assertTrue(l["text"].startswith("Line one of a long prompt.\nLine two.") and l["text"].endswith("Line six."))
        self.assertEqual((l["role"], l["expanded"], l["tip"], l["cursor"], l["chev"]),
                         ("button", "false", "Shows your whole prompt", "pointer", "block"))
        self.assertTrue(l["above"])
        self.assertEqual(l["edge"][0], l["edge"][1])  # on the replies' left edge
        self.assertEqual(l["boxes"], 0)

    def test_a_click_opens_it_whole_and_another_shuts_it(self):
        op, k, sh = self.o["opened"], self.o["kept"], self.o["shut"]
        self.assertEqual((op["h"], op["open"], op["expanded"], op["tip"]),
                         (132, True, "true", "Shows only the first lines of your prompt"))
        self.assertEqual(self.o["natOpen"] - self.o["nat"], 66)  # the window grows with it
        self.assertEqual(op["boxes"], 0)  # never an answer box
        self.assertEqual((k["h"], k["open"]), (132, True))  # a redraw keeps it open
        self.assertEqual((sh["h"], sh["open"], sh["expanded"]), (66, False, "false"))

    def test_it_is_never_copied_or_sent(self):
        s = self.o["sends"]
        self.assertEqual((s["n"], s["keys"], s["prompt"]), ([1, 1], ["m2a#1"], False))
        self.assertEqual(self.o["shortSent"], [["m1#", "", ""]])

    def test_its_words_are_the_blue_of_an_answer_box_and_its_label_readable(self):
        # asked 2026-12-28: the prompt in muted 12/17 px did not catch the eye; the person's own words are 14/22 as the
        # replies, in the blue an answer box gives what is typed (--blue; --text before), not editable
        t = self.o["type"]
        self.assertEqual(t["pt"][:2], t["para"][:2])
        self.assertEqual(t["pt"][2], t["ans"][2])
        self.assertEqual(t["pt"], ["14px", "22px", "rgb(27, 77, 245)"])
        self.assertGreaterEqual(contrast(t["pt"][2], t["bg"]), 4.5, t)
        self.assertGreaterEqual(contrast(t["label"][2], t["bg"]), 4.5, t)
        self.assertNotEqual(t["label"][2], t["pt"][2])  # the label stays a label
        self.assertEqual((t["cursor"], t["select"]), ("pointer", "none"))  # cut, a control; never a text cursor: not editable

    def test_a_short_prompt_is_whole_and_no_control(self):
        s = self.o["short"]
        self.assertEqual((s["text"], s["h"], s["cut"], s["role"], s["tip"], s["cursor"], s["chev"]),
                         ("[Image #1] Is this the right button?", 22, False, None, None, "default", "none"))

    def test_an_exchange_with_no_reply_shows_its_prompt_then_the_note(self):
        n = self.o["none"]
        self.assertEqual((n["hidden"], n["cut"], n["above"], n["empty"]), (False, True, True, "Claude gave no reply to this prompt."))
        self.assertEqual((self.o["back"]["hidden"], self.o["back"]["open"]), (False, False))


SENT_PAGE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const SENT = %s;
  const OLD = {x2: {replies: [{id: "m2", when: "10:20", text: "Done.\n\nShall I go on?"}], prompt: {when: "10:12", text: SENT}},
    x1: {replies: [{id: "m1", when: "09:01", text: "Old reply."}], prompt: {when: "09:00", text: "Make the note shorter.\nKeep the dates."}}};
  T_API.exchange = (sid, id) => Promise.resolve(id ? {older: Object.assign({id}, OLD[id])} : {older: null});
  const rows = [{id: "x3", when: "10:29", text: "now", latest: true, replies: ["m3"]},
    {id: "x2", when: "10:12", text: "I read your reply", latest: false, replies: ["m2"]},
    {id: "x1", when: "09:00", text: "Make the note shorter.", latest: false, replies: ["m1"]}];
  const state = extra => Object.assign({sid: "s1", name: "gameclub", replies: [{id: "m3", when: "10:30", text: "Latest reply."}],
    answers: {}, selections: [], note: "", pins: [], history: {rows, more: false}, older: null}, extra || {});
  reply.head({tabs: [{sid: "s1", name: "gameclub", dot: "open", when: "10:30", on: true, full: "gameclub"}],
    meta: {name: "gameclub", where: "C:\\x", line: "last reply 10:30"}, open: true, hist: true});
  reply.show(state());
  await later(80);
  const P = document.getElementById("prompt"), $$ = q => [...document.querySelectorAll(q)];
  const vis = el => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
  const look = () => ({rich: P.classList.contains("rich"), cut: P.classList.contains("cut"), open: P.classList.contains("open"),
    tip: P.dataset.tip || null, pt: vis(P.querySelector(".pt")), pv: vis(P.querySelector(".pv")),
    ptText: P.querySelector(".pt") ? P.querySelector(".pt").textContent : null,
    ptH: P.querySelector(".pt") ? Math.round(P.querySelector(".pt").getBoundingClientRect().height) : 0,
    bg: getComputedStyle(P).backgroundColor});
  const o = {};
  document.querySelector('#hrows .hx[data-x="x2"]').click();
  await later(80);
  o.shut = look();
  o.nat = natural();
  P.click();
  await later(300);
  o.open = look();
  o.natOpen = natural();
  const pv = P.querySelector(".pv");
  const ty = el => el ? (s => [s.fontSize, s.lineHeight, s.color])(getComputedStyle(el)) : null;
  o.type = {ptx: ty(pv.querySelector(":scope > .ptx")), para: ty(document.querySelector("#replies .para:not(.code)")),
    ans: ty(pv.querySelector(".ans.has")), claude: [...pv.querySelectorAll(".sreply .para:not(.code)")].map(ty),
    label: ty(P.querySelector(".pl")), bg: getComputedStyle(P).backgroundColor};
  o.reply = {n: pv.querySelectorAll(".sreply").length, when: [...pv.querySelectorAll(".sreply .when")].map(e => e.textContent),
    paras: pv.querySelectorAll(".sreply .para").length, typed: [...pv.querySelectorAll(":scope > .ptx")].map(e => e.textContent)};
  // each answer in its box, right under what it answers
  o.boxes = [...pv.querySelectorAll(".ansrow")].map(r => {
    const tr = r.closest(".boxtr"), prev = tr ? tr.previousElementSibling : r.previousElementSibling;
    return {text: r.querySelector(".ans").textContent, area: r.classList.contains("area"), framed: !!r.closest(".agroup"),
      under: tr ? "row " + prev.cells[0].textContent : prev ? (prev.classList.contains("wl") ? "label " + prev.textContent : prev.className) : "",
      rule: getComputedStyle(r.querySelector(".ans")).borderLeftColor, bg: getComputedStyle(r.querySelector(".ans")).backgroundColor};
  });
  o.frames = [...pv.querySelectorAll(".agroup")].map(g => [...g.children].filter(c => c.classList.contains("para")).map(c => c.textContent.slice(0, 14)));
  o.rowFrame = [...pv.querySelectorAll("tr[data-rf]")].map(t => t.classList.contains("boxtr") ? "box" : t.cells[0].textContent);
  o.chips = [...pv.querySelectorAll(".ic")].map(c => [c.dataset.label, !!c.querySelector("img")]);
  // read-only: nothing to type in, no Pin, no send, no quick answers, no block as a target, no answer box in the replies
  o.ro = {edit: $$("#prompt [contenteditable]").length, pin: $$("#prompt .rpin, #prompt .apin").length,
    send: $$("#prompt .rsend").length, quick: $$("#prompt .quick").length, keys: $$("#prompt [data-key]").length,
    tips: $$("#prompt .pv [data-tip]").filter(e => !e.matches("a.lnk, .ic")).length, tabs: $$("#prompt .pv [tabindex]:not([tabindex='-1'])").length,
    replyBoxes: $$("#replies .ansrow").length};
  // a click on a paragraph inside shuts it (no box opens); a redraw keeps it open first
  reply.show(state({older: Object.assign({id: "x2"}, OLD.x2)}));
  await later(80);
  o.kept = look();
  pv.querySelector(".para").click();
  await later(300);
  o.shutAgain = Object.assign(look(), {replyBoxes: $$("#replies .ansrow, #prompt .ansrow.new").length, nat: natural()});
  // never in Copy or a send
  document.getElementById("send").click();
  await later(60);
  o.sent = T.sends.slice(-1)[0][1].map(a => a.key);
  // a prompt in no such format: plain as before
  document.querySelector('#hrows .hx[data-x="x1"]').click();
  await later(80);
  o.plain = look();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE and shutil.which("node"), "Microsoft Edge or node is not installed")
class SentPromptPage(unittest.TestCase):
    """An older exchange whose prompt was a Send to Session (asked 2026-12-06): shut, its first 3 lines as before;
    opened, the reply it answered drawn as the replies are, each answer in its blue box under what it answers;
    read-only; a click shuts it; never sent."""
    o = None

    @classmethod
    def setUpClass(cls):
        SentView.setUpClass()
        sv = SentView()
        sent = [a for a in SentView.keys if a["key"].startswith("mA#")]
        cls.text = sv.build(sent, "send", at=(ar.stamp("2026-12-06T10:00:00Z"), None))
        # reduced motion: --dump-dom runs no transition (the ground would stay at its first colour)
        cls.o = page_run(SENT_PAGE_TEST % json.dumps(cls.text), "820,900", budget=9000, flags=("--force-prefers-reduced-motion",))

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_shut_it_is_its_first_three_lines_as_before_and_a_control(self):
        s = self.o["shut"]
        self.assertEqual((s["rich"], s["cut"], s["open"], s["pt"], s["pv"], s["ptH"]), (True, True, False, True, False, 66))
        # one paste: Claude Code shows the picture it attached before the paste, raw as the prompt was
        self.assertTrue(s["ptText"].startswith("[Image #1]\n\nI read your reply of ") and "\ue004" not in s["ptText"], s["ptText"][:80])
        self.assertEqual(s["tip"], "Shows the reply you answered, each answer under the part it is about")

    def test_opened_it_is_the_reply_with_every_answer_in_its_box_in_place(self):
        op, r = self.o["open"], self.o["reply"]
        self.assertEqual((op["open"], op["pt"], op["pv"], op["tip"], op["bg"]),
                         (True, False, True, "Shows only the first lines of your prompt", "rgb(255, 255, 255)"))
        self.assertGreater(self.o["natOpen"], self.o["nat"] + 300)  # the window grows with it
        self.assertEqual((r["n"], r["when"], r["typed"]), (1, ["Claude's reply of " + ar.when_of(ar.stamp("2026-12-06T10:00:00Z"))], ["Typed after it."]))
        boxes = {b["text"]: b for b in self.o["boxes"]}
        self.assertEqual(len(self.o["boxes"]), len(SENT_A_ANSWERS))
        self.assertEqual(boxes["Monthly. :3 is fine> not a quote"]["under"], "para li")  # its line break is a <br>
        self.assertTrue(boxes["Monthly. :3 is fine> not a quote"]["framed"])  # inside the area's frame
        self.assertEqual((boxes["All three are fine."]["area"], boxes["All three are fine."]["framed"]), (True, True))
        self.assertEqual(boxes["Deniz is away that week."]["under"], "row Test :2 cases")
        self.assertEqual((boxes["Move both a day."]["area"], boxes["Move both a day."]["under"]), (True, "row Ship"))  # the last of the 2
        self.assertEqual(boxes["The table looks right."]["under"], "para table")
        self.assertEqual(boxes["Go."]["under"], "para")
        self.assertEqual(boxes["Thanks, see ."]["under"], "label Your answer to the whole reply")  # its file a chip
        for b in self.o["boxes"]:  # the answer's look: blue rule, light blue ground
            self.assertEqual((b["rule"], b["bg"]), ("rgb(27, 77, 245)", "rgb(245, 248, 255)"), b)
        self.assertEqual(self.o["frames"], [["1.Pricing: mon", "2.Ship it on T", "3.Keep the old"]])  # marker and text spans
        self.assertEqual(self.o["rowFrame"], ["Test :2 cases", "box", "Ship", "box"])
        # its path named, so a thumbnail (the glyph here, the test's picture not being on disk); before 2026-12-06,
        # pasted in pieces, Claude Code's own [Image #1] with the glyph alone
        self.assertEqual(self.o["chips"], [["Image 1", False], ["File 1", False]])

    def test_typed_words_are_the_blue_of_an_answer_box_and_claudes_stay_text(self):
        t = self.o["type"]  # opened: on the replies' white
        self.assertEqual(t["ptx"][:2], t["para"][:2])
        self.assertEqual(t["ptx"], ["14px", "22px", "rgb(27, 77, 245)"])
        self.assertEqual(t["ptx"][2], t["ans"][2])  # the blue the answer boxes beside them give what was typed
        self.assertGreaterEqual(contrast(t["ptx"][2], t["bg"]), 4.5, t)
        self.assertGreaterEqual(contrast(t["label"][2], t["bg"]), 4.5, t)
        # Claude's quoted words in the rich view never turn blue
        self.assertTrue(t["claude"] and all(c[2] != t["ptx"][2] for c in t["claude"]), t["claude"])

    def test_read_only(self):
        self.assertEqual(self.o["ro"], {"edit": 0, "pin": 0, "send": 0, "quick": 0, "keys": 0, "tips": 0, "tabs": 0, "replyBoxes": 0})

    def test_a_click_inside_shuts_it_and_a_redraw_keeps_it(self):
        self.assertEqual((self.o["kept"]["open"], self.o["kept"]["pv"]), (True, True))
        s = self.o["shutAgain"]
        self.assertEqual((s["open"], s["pt"], s["pv"], s["replyBoxes"], s["nat"]), (False, True, False, 0, self.o["nat"]))

    def test_never_sent(self):
        self.assertEqual(self.o["sent"], ["m2#"])

    def test_another_prompt_stays_plain(self):
        p = self.o["plain"]
        self.assertEqual((p["rich"], p["cut"], p["pt"], p["ptText"]), (False, False, True, "Make the note shorter.\nKeep the dates."))


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class SendAll(unittest.TestCase):
    """Send All to Session takes the answered replies; each reply's own Send to Session that reply alone."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(SENDALL_TEST, budget=6000)

    def panel(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "Plan A.\n\nShall I build it?", None)
        p.seen("s1", "m2", "Done in the background.", None)
        p.seen("s1", "m3", "Two things left.\n\nWhich first?", None)
        return p

    def text(self, sent, *own):
        return self.panel().reply_text("s1", [dict(zip(("key", "text", "passage", "line"), a)) for a in sent], *own)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_each_reply_ends_with_its_own_button_pin_stays_on_top(self):
        h = self.o["head"]
        self.assertEqual(h["buttons"], [["Copy This Reply", "Pin"]] * 3)
        self.assertEqual(h["own"], [["Send to Session"]] * 3)
        self.assertEqual(h["foot"], "Send All to Session")
        self.assertEqual(h["heights"], [20])
        self.assertLessEqual(max(h["mids"]) - min(h["mids"]), 1)

    def test_copy_this_reply_takes_that_reply_alone(self):
        c = self.o["copyOne"]
        self.assertEqual({a[0].rpartition("#")[0] for a in c["answered"]}, {"m1"})
        self.assertEqual(c["answered"], [a for a in self.o["copied"] if a[0].startswith("m1#")])
        self.assertEqual(c["own"], [False, True, True])  # the bottom bar's Copy is not Copy This Reply
        self.assertIn("My answer", self.text(c["answered"], True))
        self.assertEqual(self.text(c["answered"], True), self.text(c["answered"]))  # with answers: quoted, as Copy
        self.assertNotIn("Which first?", self.text(c["answered"]))
        self.assertEqual([a[:2] for a in c["bare"]], [["m2#", ""]])
        self.assertEqual(self.text(c["bare"], True), "Done in the background.")  # its own markdown, nothing quoted
        self.assertEqual(self.text(c["bare"]), 'Your reply, quoted with "> ":\n\n> Done in the background.')
        self.assertTrue(c["left"])
        self.assertEqual(c["face"], ["Copied", "Copy This Reply", True])
        self.assertTrue(c["same"])  # nothing sent, no mark or count changed
        self.assertEqual(c["failed"], ["Not copied", "Copy This Reply"])  # stays until the next press
        self.assertEqual(c["cleared"], "Copy This Reply")

    def test_its_button_after_the_last_block_primary_and_small(self):
        for f in self.o["head"]["feet"]:
            self.assertEqual((f["last"], f["below"], f["right"]), (True, True, 0), f)  # after the last block, at the right
            self.assertEqual((f["height"], f["pad"], f["font"]), (20, ["7px", "7px"], ["11px", "600"]), f)  # Pin's small size
            self.assertEqual((f["bg"], f["color"]), (self.o["head"]["sendAllBg"], "rgb(255, 255, 255)"), f)  # Send All's blue
        self.assertEqual(self.o["afterBox"], {"last": True, "below": True})  # the last block's answer box above it

    def test_with_nothing_answered_send_all_says_so_and_sends_nothing(self):
        self.assertEqual(self.o["nothing"], {"sends": 0, "said": "No reply has an answer yet. Nothing was sent.", "err": True,
                                             "tip": "No reply has an answer yet, so nothing is pasted."})

    def test_a_reply_with_no_answer_goes_alone_as_it_is_by_its_own_button(self):
        self.assertEqual(self.o["bare"], {"sent": [["m2#", "", "", -1]], "marks": ["", "sent", ""], "count": "No answer yet"})

    def test_one_replys_button_sends_it_alone_and_the_others_keep_their_answers(self):
        one = self.o["one"]
        self.assertEqual(one["sent"], [["m1#1", "Yes, build it.", "Shall I build it?", 2]])
        self.assertEqual((one["marks"], one["count"]), (["sent", "sent", ""], "3 answers"))
        self.assertEqual((one["boxes"], one["whole"]), (["Yes, build it.", "The first."], "Then ship it."))
        self.assertTrue(self.text(one["sent"]).startswith(ar.HEAD % "your reply"))
        self.assertNotIn("Which first?", self.text(one["sent"]))
        self.assertTrue(self.o["typed"]["own"][1].startswith("Pastes this reply alone, as it is, into the prompt of gameclub"))

    def test_send_all_leaves_out_the_reply_with_no_answer_and_marks_those_sent(self):
        both = [["m1#1", "Yes, build it.", "Shall I build it?", 2], ["m3#1", "The first.", "Which first?", 2],
                ["m3#whole", "Then ship it.", "", -1]]
        a = self.o["all"]
        self.assertEqual((a["sent"], self.o["copied"]), (both, both))
        self.assertEqual((a["marks"], a["count"]), (["sent", "sent", "sent"], "3 answers · sent"))
        self.assertTrue(self.o["typed"]["tip"].startswith("Pastes the 2 replies you answered, with your answers inside them,"))
        text = self.text(a["sent"])
        self.assertTrue(text.startswith(ar.TOGETHER % "your 2 replies"), text)
        self.assertNotIn("Done in the background.", text)
        self.assertTrue(text.endswith("My answer to your 2 replies, as a whole: Then ship it."), text)

    def test_an_edit_drops_sent_from_that_reply_alone(self):
        self.assertEqual(self.o["edited"], {"marks": ["", "sent", "sent"], "count": "3 answers"})

    def test_a_pins_send_all_takes_what_is_shown(self):
        p = self.o["pin"]
        self.assertEqual(p["own"], 0)  # one reply shown: no Send to Session of its own
        self.assertEqual(p["sent"], [["m1#1", "Yes, build it today.", "Shall I build it?", 2]])
        self.assertEqual(p["after"], [["sent"], "1 answer · sent · 2 more under another chip"])


# Send to Session while its paste runs (asked 2026-12-06): the panel's send() held open by the test, so the page shows
# the paste running, refuses a second press where it was pressed, then shows the outcome
SEND_BUSY_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.sends = [];
  T_API.send = (sid, list) => new Promise(r => { T.sends.push([sid, list]); T.release = r; });
  const st = t2 => ({sid: "s1", name: "gameclub", replies: [{id: "m1", when: "10:01", text: "Plan A."}, {id: "m2", when: "10:05", text: t2}],
    answers: {}, selections: [], note: "", pins: []});
  reply.show(st("Done."));
  await later(50);
  const $ = id => document.getElementById(id), own = i => document.querySelectorAll("#replies .rsend")[i];
  const rsay = i => document.querySelectorAll("#replies .rsay")[i];
  const look = b => ({text: b.textContent, ring: !!b.querySelector(".spin"), busy: b.classList.contains("busy"), off: b.classList.contains("off"),
    aria: b.getAttribute("aria-disabled"), disabled: b.disabled, w: Math.round(b.getBoundingClientRect().width)});
  const o = {w0: look(own(0)).w};
  own(0).click();
  await later(30);
  o.run = {mine: look(own(0)), other: look(own(1)), all: look($("send")), note: rsay(0).textContent, say: $("say").textContent, sends: T.sends.length,
    noteRun: rsay(0).classList.contains("run"),
    tip: $("send").dataset.tip};
  $("send").click();  // a second send while one runs: nothing pasted, said where it was pressed
  await later(30);
  o.refusedAll = {say: $("say").textContent, err: $("say").classList.contains("err"), sends: T.sends.length};
  own(1).click();
  await later(30);
  o.refusedOwn = {note: rsay(1).textContent, err: rsay(1).classList.contains("err"), sends: T.sends.length};
  reply.show(st("Done, again."));  // a redraw while it runs keeps the state
  await later(50);
  o.redrawn = {mine: look(own(0)), other: look(own(1)), note: rsay(0).textContent};
  T.release({t: "Pasted into gameclub: 0 answers inside the reply. Press Enter there to send it.", err: false});
  await later(30);
  o.done = {mine: look(own(0)), other: look(own(1)), all: look($("send")), note: rsay(0).textContent, say: $("say").textContent};
  await later(4100);
  o.after = {mine: look(own(0)), all: look($("send"))};
  own(1).click();
  await later(30);
  T.release({t: "Could not paste it: the terminal left the front. Use Copy.", err: true});
  await later(30);
  o.failed = {mine: look(own(1)), note: rsay(1).textContent, err: rsay(1).classList.contains("err"), say: $("say").textContent};
  reply.show(Object.assign(st("x"), {replies: [{id: "m1", when: "10:01", text: "Plan A."}]}));  // one reply: Send All sends it
  await later(50);
  $("send").click();
  await later(30);
  o.allRun = {all: look($("send")), say: $("say").textContent, run: $("say").classList.contains("run")};
  T.release({t: "Pasted into gameclub: 1 answer inside the reply. Press Enter there to send it.", err: false});
  await later(30);
  o.allDone = {all: look($("send")), say: $("say").textContent, run: $("say").classList.contains("run")};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class SendBusy(unittest.TestCase):
    """One paste at a time (asked 2026-12-06): the button pressed says "Pasting…" with a ring and keeps its width, every
    send button looks unavailable (aria-disabled, never disabled), a second press pastes nothing and says why where it
    was pressed, a redraw keeps all that; then "Pasted. Press Enter" for a few seconds, or the failure at the button."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(SEND_BUSY_TEST, budget=12000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_while_it_runs(self):
        r = self.o["run"]
        self.assertEqual({k: r["mine"][k] for k in ("text", "ring", "busy", "off", "aria", "disabled")},
                         {"text": "Pasting…", "ring": True, "busy": True, "off": False, "aria": "true", "disabled": False})
        self.assertEqual(r["mine"]["w"], self.o["w0"])  # the button keeps its width
        for b in (r["other"], r["all"]):
            self.assertEqual((b["off"], b["aria"], b["disabled"], b["ring"]), (True, "true", False, False))
        self.assertEqual((r["other"]["text"], r["all"]["text"]), ("Send to Session", "Send All to Session"))
        self.assertEqual((r["note"], r["noteRun"], r["say"], r["sends"]), ("Pasting into gameclub…", True, "", 1))  # muted: not yet a success
        self.assertEqual(r["tip"], "Pasting into gameclub now. Press again once it is done.")

    def test_a_second_press_is_refused_where_it_was_pressed(self):
        msg = "Still pasting into gameclub. Press again once it is done."
        self.assertEqual(self.o["refusedAll"], {"say": msg, "err": True, "sends": 1})
        self.assertEqual(self.o["refusedOwn"], {"note": msg, "err": True, "sends": 1})

    def test_a_redraw_keeps_it(self):
        r = self.o["redrawn"]
        self.assertEqual((r["mine"]["text"], r["mine"]["ring"], r["other"]["off"], r["note"]), ("Pasting…", True, True, "Pasting into gameclub…"))

    def test_then_pasted_press_enter_for_a_few_seconds(self):
        d = self.o["done"]
        self.assertEqual((d["mine"]["text"], d["mine"]["ring"], d["mine"]["aria"]), ("Pasted. Press Enter", False, None))
        self.assertEqual((d["other"]["off"], d["other"]["aria"], d["all"]["off"]), (False, None, False))
        self.assertEqual(d["note"], "Pasted into gameclub: 0 answers inside the reply. Press Enter there to send it.")
        self.assertEqual(d["say"], "")  # its outcome at its own button, not in the bottom bar
        a = self.o["after"]
        self.assertEqual((a["mine"]["text"], a["all"]["text"]), ("Send to Session", "Send All to Session"))

    def test_a_failure_says_so_at_the_button_pressed(self):
        f = self.o["failed"]
        self.assertEqual((f["mine"]["text"], f["mine"]["ring"], f["note"], f["err"], f["say"]),
                         ("Send to Session", False, "Could not paste it: the terminal left the front. Use Copy.", True, ""))

    def test_send_all_shows_it_on_itself_and_in_the_bottom_bar(self):
        self.assertEqual((self.o["allRun"]["all"]["text"], self.o["allRun"]["all"]["ring"], self.o["allRun"]["say"]),
                         ("Pasting…", True, "Pasting into gameclub…"))
        self.assertEqual((self.o["allRun"]["run"], self.o["allDone"]["run"]), (True, False))
        self.assertEqual((self.o["allDone"]["all"]["text"], self.o["allDone"]["say"]),
                         ("Pasted. Press Enter", "Pasted into gameclub: 1 answer inside the reply. Press Enter there to send it."))


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class OneReply(unittest.TestCase):
    """One reply shown has no Send to Session of its own: Send All to Session sends it; Pin stays on its top line."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(ONE_TEST, budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_one_reply_has_pin_alone_and_no_button_at_its_foot(self):
        one = self.o["one"]
        self.assertEqual((one["shape"], one["foot"]), ([[["Copy This Reply", "Pin"], [], False]], "Send All to Session"))
        self.assertEqual(one["pinRight"], self.o["two"]["pinRight"])
        self.assertLessEqual(abs(one["mids"][0] - one["mids"][1]), 1)

    def test_send_all_is_its_send(self):
        # no answer: the reply as it is (asked 2026-12-06), marked sent; the bar has no answer to count
        self.assertEqual(self.o["bareTip"], "Pastes the reply as it is into the prompt of gameclub, after what is there. Nothing is sent until you press Enter there.")
        self.assertEqual(self.o["bare"], {"sent": [{"key": "m1#", "passage": "", "text": "", "line": -1}], "n": 1, "said": "Pasted",
                                          "mark": "sent", "count": "No answer yet"})
        self.assertTrue(self.o["tip"].startswith("Pastes the reply you answered, with your answers inside it, into the prompt of gameclub"))
        self.assertEqual(self.o["sent"], {"sent": [["m1#1", "Yes, build it."]], "mark": "sent", "count": "1 answer · sent"})

    def test_several_replies_with_no_answer_send_nothing(self):
        self.assertEqual(self.o["several"], {"sends": 0, "said": "No reply has an answer yet. Nothing was sent.",
                                             "tip": "No reply has an answer yet, so nothing is pasted."})

    def test_a_pins_chip_and_a_history_row_send_their_one_reply_as_it_is(self):
        self.assertEqual(self.o["pin"]["sent"], [["p1#", ""]])
        self.assertTrue(self.o["pin"]["tip"].startswith("Pastes the reply as it is into the prompt of gameclub"))
        self.assertEqual(self.o["hist"], {"shown": ["h1"], "sent": [["h1#", ""]]})

    def test_a_second_reply_brings_each_its_own_button_at_its_foot(self):
        self.assertEqual(self.o["two"]["shape"], [[["Copy This Reply", "Pin"], ["Send to Session"], True]] * 2)
        self.assertEqual(self.o["again"], [[["Copy This Reply", "Pin"], [], False]])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class HeadLink(unittest.TestCase):
    """The session's folder in the head's line is a live link, in the real page."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(HEAD_LINK_TEST)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_drawn_as_a_link_with_its_path_whole(self):
        text, url, tip, color, line, cursor = self.o["link"]
        self.assertEqual((text, url), ("C:\\Users\\x\\game club",) * 2)
        self.assertEqual(tip, "Opens this folder in File Explorer")
        self.assertEqual((color, line, cursor), ("rgb(27, 77, 245)", "underline", "pointer"))
        self.assertEqual(self.o["meta"], "C:\\Users\\x\\game club · last reply 10:01, after your prompt of 10:00")
        self.assertEqual(self.o["bare"], "working on your prompt of 10:00")  # no folder: the line alone
        # the head on the History list's grey, the shown tab with it, the others white
        self.assertEqual(self.o["grounds"], ["rgb(249, 249, 249)"] * 3 + ["rgb(255, 255, 255)"])
        # no line over the History list; the replies' own line lies in the head's transparent border, nothing moved
        self.assertEqual(self.o["rules"], ["rgba(0, 0, 0, 0)", "rgb(232, 232, 232)", -1, 0])

    def test_a_click_opens_it_once_and_changes_nothing_else(self):
        self.assertEqual(self.o["opened"], ["C:\\Users\\x\\game club"])
        self.assertEqual((self.o["tabs"], self.o["folds"], self.o["shown"]), ([], 0, "s1"))
        self.assertEqual(self.o["boxes"], 1)  # the box opened before stays, no other opens
        self.assertTrue(self.o["focusKept"])

    def test_a_folder_that_is_gone_gets_the_note_at_the_link(self):
        self.assertEqual(self.o["opened2"], ["C:\\Users\\x\\game club", "C:\\Users\\x\\gone"])
        self.assertEqual(self.o["note"], [["File not found", "C:\\Users\\x\\gone", "meta"]])


# The head's tabs at the reply window's width on a 1920 px screen (812 px: headless Edge's window is 24 px wider than
# its page), fold and close buttons beside them: nine sessions, long names among them.
TABS_TEST = r"""<pre id="tout"></pre><script>
(async () => {
  const names = ["order_processing", "audio_capture", "claude-plus", "warehouse-portal", "mindmap", "photoframe",
    "game club", "falcon", "beta"];
  const head = (n, quiet) => ({tabs: names.concat(["sales-forecasts", "one two three four five six seven eight"]).slice(0, n).map((x, i) => ({sid: "s" + i, name: x,
    dot: !quiet && i === 2 ? "ask" : "open", on: i === 0, full: x})), meta: null, open: true});
  const lines = nm => { const g = document.createRange(); g.selectNodeContents(nm); return [...g.getClientRects()].filter(l => l.width); };
  const look = () => [...document.querySelectorAll(".tab")].map(t => {
    const nm = t.querySelector(".nm"), r = t.getBoundingClientRect();
    return {name: nm.textContent, cut: nm.classList.contains("cut") || nm.scrollWidth > nm.clientWidth,
      size: parseFloat(getComputedStyle(nm).fontSize), h: r.height, top: Math.round(r.top), text: t.textContent,
      down: (nm.getBoundingClientRect().top + nm.getBoundingClientRect().bottom - r.top - r.bottom) / 2,
      off: Math.max(...lines(nm).map(l => Math.abs((l.left - r.left) - (r.right - l.right)))),
      hit: [...t.querySelectorAll(".dot")].some(d => { const a = d.getBoundingClientRect();
        return lines(nm).some(l => l.left < a.right && l.right > a.left && nm.getBoundingClientRect().top + 3 < a.bottom - .5); }),
      box: [r.left, r.top, r.width, r.height, ...["left", "top", "width"].map(k => nm.getBoundingClientRect()[k])],
      dots: [...t.querySelectorAll(".dot")].map(d => d.className),
      under: getComputedStyle(t).borderBottomWidth,
      round: getComputedStyle(t).borderRadius};
  });
  // the base lines and the shown tab's feet as drawn (screen pixels), and the tabs' boxes in the same units
  const bases = () => { const svg = document.getElementById("bases"), d = devicePixelRatio, num = (e, k) => +e.getAttribute(k);
    const at = svg.getBoundingClientRect(), c = getComputedStyle(svg.querySelector("rect"));
    return {W: Math.round(document.documentElement.clientWidth * d), left: at.left, colour: c.fill,
      lines: [...svg.querySelectorAll("rect")].map(l => [num(l, "x"), num(l, "x") + num(l, "width"), num(l, "y") + num(l, "height"), num(l, "height")]),
      feet: [...svg.querySelectorAll("g")].map(g => ({i: +g.dataset.i,
        fill: getComputedStyle(g.querySelector(".f")).fill, stroke: getComputedStyle(g.querySelector(".s")).stroke,
        arcs: [...g.querySelectorAll(".s")].map(p => p.getAttribute("d").match(/-?[\d.]+/g).map(Number))})),
      tabs: [...document.querySelectorAll(".tab")].map(t => { const r = t.getBoundingClientRect();
        return [Math.round(r.left * d), Math.round(r.right * d), Math.round((r.bottom - at.top) * d)]; })};
  };
  reply.head(head(9));
  await new Promise(r => setTimeout(r, 50));
  const o = {nine: look(), fold: document.getElementById("fold").getBoundingClientRect().height};
  reply.head(head(9, true));
  await new Promise(r => setTimeout(r, 50));
  o.quiet = look();
  reply.head(head(11));
  await new Promise(r => setTimeout(r, 50));
  o.eleven = look();
  o.picked = [];
  for (const on of [0, 4, 8, 10]) {  // the first, a middle one, a row's end and the second row's last
    const h = head(11);
    h.tabs.forEach((t, i) => t.on = i === on);
    reply.head(h);
    await new Promise(r => setTimeout(r, 50));
    o.picked.push({on, boxes: look().map(t => t.box), ...bases()});
  }
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Tabs(unittest.TestCase):
    """The session tabs in the real page: whole names, one height, more rows rather than tabs out of sight."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(TABS_TEST, "836,300", flags=("--force-prefers-reduced-motion",))  # no glide while measured

    def test_nine_tabs_share_one_row_with_every_name_whole_and_readable(self):
        self.assertNotIn("error", self.o)
        tabs = self.o["nine"]
        self.assertEqual([t["name"] for t in tabs][:2], ["order_processing", "audio_capture"])
        self.assertEqual(len({t["top"] for t in tabs}), 1)
        self.assertFalse([t["name"] for t in tabs if t["cut"]])
        self.assertTrue(all(t["size"] >= 10 for t in tabs))
        self.assertEqual(tabs[0]["text"], "order_processing")  # the name alone, no time

    def test_tabs_and_the_fold_button_are_one_height(self):
        self.assertEqual({t["h"] for t in self.o["nine"] + self.o["eleven"]}, {self.o["fold"]})
        self.assertEqual(self.o["fold"], 42)

    def test_names_are_centred_across_and_down_by_their_ink_and_clear_the_dot(self):
        tabs = self.o["nine"] + self.o["eleven"]
        # the line boxes sit a little above the middle, by what the font leaves over a capital (tab-gaps-trial.py
        # measures the ink itself in the real window)
        self.assertFalse([(t["name"], t["down"]) for t in tabs if not -2.5 <= t["down"] <= 0.5])
        self.assertLessEqual(max(t["off"] for t in tabs if not t["cut"]), 1.5)
        self.assertFalse([t["name"] for t in tabs if t["hit"]])

    def test_only_an_asking_tab_has_a_dot_and_it_moves_nothing(self):
        self.assertEqual([t["dots"] for t in self.o["nine"]][:4], [[], [], ["dot ask"], []])
        self.assertFalse([t for t in self.o["quiet"] if t["dots"]])
        self.assertEqual([t["box"] for t in self.o["nine"]], [t["box"] for t in self.o["quiet"]])

    def test_every_row_sits_on_a_line_from_edge_to_edge_that_opens_at_the_shown_tab(self):
        for p in self.o["picked"]:
            self.assertEqual((p["left"], p["colour"]), (0, "rgb(189, 189, 189)"))
            mine = p["tabs"][p["on"]]
            for y in sorted({t[2] for t in p["tabs"]}):  # one line a row, on the tabs' bottom, one screen pixel
                parts = [l[:2] for l in p["lines"] if l[2] == y]
                want = [[0, mine[0] - 5], [mine[1] + 5, p["W"]]] if y == mine[2] else [[0, p["W"]]]
                self.assertEqual(parts, want, (p["on"], y))
            self.assertEqual({l[3] for l in p["lines"]}, {1})

    def test_only_the_shown_tab_flares_into_the_line_and_the_others_end_square_on_it(self):
        for p in self.o["picked"]:
            self.assertEqual([g["i"] for g in p["feet"]], [p["on"]])
            g = p["feet"][0]
            left, right, bottom = p["tabs"][p["on"]]
            # [x, y, rx, ry, turn, large, sweep, to x, to y]: from the side's own pixel out onto the line's row
            for arc, x, side, sweep in zip(g["arcs"], (left + .5, right - .5), (-1, 1), (1, 0)):
                self.assertEqual(arc, [x, bottom - .5 - 6, 6, 6, 0, 0, sweep, x + side * 6, bottom - .5])
            self.assertEqual((g["fill"], g["stroke"]), ("rgb(249, 249, 249)", "rgb(110, 110, 110)"))
            for i, (l, r, y) in enumerate(p["tabs"]):  # the line lies under both sides of every other tab, no gap
                if i != p["on"]:
                    for x in (l, r - 1):
                        self.assertTrue([1 for a, b, at, _ in p["lines"] if at == y and a <= x < b], (p["on"], i, x))
        first = self.o["picked"][0]
        for p in self.o["picked"][1:]:
            self.assertEqual(p["boxes"], first["boxes"])  # selecting moves nothing

    def test_a_tab_has_no_bottom_border_and_rounded_top_corners(self):
        self.assertEqual({(t["under"], t["round"]) for t in self.o["eleven"]}, {("0px", "10px 10px 0px 0px")})

    def test_more_tabs_wrap_into_a_second_row_and_only_a_name_too_long_for_two_lines_is_cut(self):
        tabs = self.o["eleven"]
        self.assertEqual(len({t["top"] for t in tabs}), 2)
        self.assertEqual([t["name"] for t in tabs if t["cut"]], ["one two three four five six seven eight"])


# Space held in an answer box through the hidden Claude Code (agent-voice-host.py): the page asks "hold" at "Keep
# holding…", reads the prompt line while the take lasts (dim words at the caret), says "release" on key-up and puts the
# final text in; "No speech detected." is a short note; an error or a "whisper" answer goes to Voice to Text (the
# dictation API). The stand-in voice() plays one script per take; headless Edge has no microphone, which the Claude
# path does not need.
VOICE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  let script = [], reads = 0;
  // a PC without a microphone (headless Edge never answers getUserMedia): the Claude path does not need the page's
  navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error("none"), {name: "NotFoundError"}));
  T.voice = [];
  T.dict = [];
  T_API.voice = (step, why) => {
    T.voice.push(why ? step + ":" + why : step);
    if (step === "hold") return Promise.resolve(script.hold || {ok: true});
    if (step === "read") { const r = script.reads[Math.min(reads, script.reads.length - 1)]; reads++;
      return Promise.resolve(script.released && r.phase !== "error" ? script.after.shift() || {phase: "done", text: ""} : r); }
    if (step === "release") { script.released = true; return Promise.resolve({ok: true}); }
    return Promise.resolve({ok: true});
  };
  T_API.dictation = step => { T.dict.push(step); return Promise.resolve({up: true}); };
  T_API.dictate = () => { T.dict.push("dictate"); return Promise.resolve({text: "whisper words"}); };
  T_API.draft = () => Promise.resolve(null);
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "First paragraph.\n\nSecond paragraph."}],
    answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const paras = document.querySelectorAll("#replies .para");
  const key = (t, type, repeat) => t.dispatchEvent(new KeyboardEvent(type, {code: "Space", key: " ", repeat, bubbles: true, cancelable: true}));
  const line = t => { const l = t.parentElement.querySelector(".vline"); return l ? l.textContent : ""; };
  const ghostText = t => { const g = t.parentElement.querySelector(".ghost .tail"); return g ? g.textContent : ""; };
  async function hold(t, steps) {  // a press, its repeats, a look while held, the release, a look after
    t.focus();
    key(t, "keydown", false);
    const o = {afterPress: t.value};
    await later(20);
    key(t, "keydown", true);
    await later(20);
    o.warm = line(t);
    for (let i = 0; i < 4; i++) { key(t, "keydown", true); await later(30); }
    await later(steps || 400);
    o.held = line(t);
    o.ghost = ghostText(t);
    o.valueHeld = t.value;
    key(t, "keyup", false);
    await later(30);
    o.released = line(t);
    await later(900);
    o.value = t.value;
    o.after = line(t);
    o.ghostAfter = ghostText(t);
    return o;
  }
  const out = {};
  paras[0].click();
  await later(20);
  let t = document.querySelector("#replies .ans");
  // 1. an ordinary take
  script = {reads: [{phase: "warm", text: ""}, {phase: "listening", text: "merhaba"}, {phase: "listening", text: "merhaba dünya"}],
    after: [{phase: "transcribing", text: "merhaba dünya"}, {phase: "done", text: "Merhaba dünya.", note: ""}]};
  reads = 0;
  out.ok = await hold(t);
  out.okVoice = T.voice.slice(); T.voice.length = 0;
  out.okDict = T.dict.slice(); T.dict.length = 0;
  // 2. no speech: a short note, nothing typed
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  script = {reads: [{phase: "listening", text: ""}], after: [{phase: "done", text: "", note: "No speech detected."}]};
  reads = 0;
  out.quiet = await hold(t);
  T.voice.length = 0;
  // 3. an error while held: the take goes to Voice to Text
  key(t, "keydown", false); key(t, "keyup", false);  // a key clears the note; then empty the box
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  script = {reads: [{phase: "listening", text: "yarım"}, {phase: "error", why: "Claude Code says: voice failed"}], after: []};
  reads = 0;
  out.err = await hold(t);
  out.errVoice = T.voice.slice(); T.voice.length = 0;
  out.errDict = T.dict.slice(); T.dict.length = 0;
  // 4. the panel answers whisper (not ready, or "dictation": "whisper")
  key(t, "keydown", false); key(t, "keyup", false);
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  script = {hold: {whisper: "the hidden Claude Code is starting"}, reads: [{phase: "idle"}], after: []};
  out.wh = await hold(t);
  out.whVoice = T.voice.slice(); T.voice.length = 0;
  out.whDict = T.dict.slice(); T.dict.length = 0;
  // 5. let go at "Keep holding…": one space stays, the take is dropped
  key(t, "keydown", false); key(t, "keyup", false);
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  script = {reads: [{phase: "warm", text: ""}], after: []};
  t.focus();
  key(t, "keydown", false);
  await later(20);
  key(t, "keydown", true);
  await later(30);
  key(t, "keyup", false);
  await later(100);
  out.cold = {value: t.value, line: line(t), voice: T.voice.slice()};
  // 6. an error after the release (Claude Code could not transcribe): Voice to Text gets the page's recording; with no
  // microphone there is none, so the microphone note
  key(t, "keydown", false); key(t, "keyup", false);
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  T.voice.length = 0;
  script = {reads: [{phase: "listening", text: "bir"}], after: [{phase: "transcribing", text: "bir"},
    {phase: "error", text: "bir", why: "no final text within 15 s of the release"}]};
  reads = 0;
  out.late = await hold(t);
  // with no Voice to Text server set (a fresh claude-plus.local.json) the panel answers a note, never whisper:
  // 7. at the hold (the hidden Claude Code still starting): the note, Voice to Text never asked
  const clear = () => { key(t, "keydown", false); key(t, "keyup", false); t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true})); T.voice.length = 0; T.dict.length = 0; };
  clear();
  script = {hold: {note: "Dictation is starting. Hold Space again in a few seconds."}, reads: [{phase: "idle"}], after: []};
  reads = 0;
  out.unsetHold = await hold(t);
  out.unsetHoldVoice = T.voice.slice(); out.unsetHoldDict = T.dict.slice();
  // 8. an error while held: the note, the half words gone, Voice to Text never asked
  clear();
  script = {reads: [{phase: "listening", text: "yarım"}, {phase: "error", why: "Claude Code says: voice failed", fallback: false,
    note: "Dictation stopped: Claude Code says: voice failed. Hold Space again."}], after: []};
  reads = 0;
  out.unsetErr = await hold(t);
  out.unsetErrDict = T.dict.slice();
  // 9. an error after the release: the same
  clear();
  script = {reads: [{phase: "listening", text: "bir"}], after: [{phase: "transcribing", text: "bir"},
    {phase: "error", text: "bir", why: "no final text within 15 s of the release", fallback: false,
     note: "Dictation stopped: no final text within 15 s of the release. Hold Space again."}]};
  reads = 0;
  out.unsetLate = await hold(t);
  out.unsetLateDict = T.dict.slice();
  document.getElementById("tout").textContent = JSON.stringify(out);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class VoiceTake(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(VOICE_TEST, budget=20000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_an_ordinary_take(self):
        o = self.o["ok"]
        self.assertEqual(o["afterPress"], " ")  # a first Space types a space, as before
        self.assertEqual(o["warm"], "Keep holding…")
        self.assertEqual(o["held"], "Listening… release Space to stop.")
        self.assertEqual(o["ghost"], "merhaba dünya")  # the words so far, dim at the caret
        self.assertEqual(o["valueHeld"], "")  # the typed space taken out; the dim words are not in the box
        self.assertEqual(o["released"], "Transcribing…")
        self.assertEqual(o["value"], "Merhaba dünya.")
        self.assertEqual(o["after"], "")
        self.assertEqual(o["ghostAfter"], "")

    def test_the_take_talks_to_the_panel_only(self):
        v = self.o["okVoice"]
        self.assertEqual(v[0], "hold")
        self.assertIn("release", v)
        self.assertGreater(v.count("read"), 3)
        self.assertEqual(self.o["okDict"], [])  # Voice to Text never asked

    def test_no_speech_is_a_short_note(self):
        o = self.o["quiet"]
        self.assertEqual(o["value"], "")
        self.assertEqual(o["after"], "No speech detected.")

    def test_an_error_goes_to_the_fallback(self):
        o = self.o["err"]
        self.assertIn("ready", self.o["errDict"])  # Voice to Text asked for, in the same hold
        self.assertEqual(o["ghost"], "")  # Claude Code's half words gone
        # no microphone here: the Voice to Text take ends on the microphone note, as it always did
        self.assertTrue(o["held"].startswith("No microphone found."), o["held"])

    def test_a_whisper_answer_is_a_fallback_take(self):
        self.assertEqual(self.o["whVoice"], ["hold"])
        self.assertIn("ready", self.o["whDict"])

    def test_an_error_after_the_release_goes_to_the_fallback(self):
        o = self.o["late"]
        self.assertEqual(o["released"], "Transcribing…")
        self.assertEqual(o["value"], "")  # Claude Code's half words are not put in
        self.assertTrue(o["after"].startswith("No microphone found."), o["after"])

    def test_let_go_at_keep_holding_keeps_the_space_and_drops_the_take(self):
        c = self.o["cold"]
        self.assertEqual(c["value"], " ")
        self.assertEqual(c["line"], "")
        self.assertEqual(c["voice"], ["hold", "drop:let go before listening"])

    def test_no_server_set_a_hold_the_panel_cannot_take_ends_with_its_note(self):
        o = self.o["unsetHold"]
        self.assertEqual(o["held"], "Dictation is starting. Hold Space again in a few seconds.")
        self.assertEqual(o["valueHeld"], "")  # the rest of the hold types nothing
        self.assertEqual(o["after"], "Dictation is starting. Hold Space again in a few seconds.")
        self.assertEqual(self.o["unsetHoldVoice"], ["hold"])
        self.assertEqual(self.o["unsetHoldDict"], [])  # no server asked

    def test_no_server_set_an_error_ends_with_its_note(self):
        o = self.o["unsetErr"]
        self.assertEqual(o["held"], "Dictation stopped: Claude Code says: voice failed. Hold Space again.")
        self.assertEqual((o["ghost"], o["value"]), ("", ""))
        self.assertEqual(self.o["unsetErrDict"], [])
        o = self.o["unsetLate"]
        self.assertEqual(o["released"], "Transcribing…")
        self.assertEqual(o["value"], "")
        self.assertEqual(o["after"], "Dictation stopped: no final text within 15 s of the release. Hold Space again.")
        self.assertEqual(self.o["unsetLateDict"], [])


class QuickAnswers(unittest.TestCase):
    """The quick answers the panel hands the page (asked 2026-12-06): the user's "quick_answers" from
    claude-plus.local.json, else Agreed, No, Explain in More Detail and Explain More Simply, each with its label, the
    text it puts in the box and its tooltip; quick_answers() taken out of agent-panel.pyw by ast."""

    DEFAULT = [
        {"label": "Agreed", "text": "Agreed.", "tip": "Approves what the reply proposed."},
        {"label": "No", "text": "No.", "tip": "Turns down what the reply proposed."},
        {"label": "Explain in More Detail", "text": "I did not follow. Explain it again in more detail, with an example.",
         "tip": "Asks Claude to explain again in more detail, with an example."},
        {"label": "Explain More Simply", "text": "I did not follow. Explain it again in the fewest, plainest words.",
         "tip": "Asks Claude to explain again in the fewest, plainest words."}]

    def run_with(self, content):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("local", "quick_answers")]
        keep += [n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "QUICK_ANSWERS" for t in n.targets)]
        d = tempfile.mkdtemp(prefix="claude-plus-test-reply-")
        try:
            path = os.path.join(d, "claude-plus.local.json")
            if content is not None:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            ns = {"json": json, "LOCAL": path, "os": os, "time": __import__("time"), "copy": __import__("copy"),
                  "_local_read": [None, None, 0.0], "LOCAL_CHECK": 0}  # local()'s kept read, looked at each call
            exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
            return ns["quick_answers"]()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_without_a_list_the_four_defaults_in_order(self):
        for content in (None, '{"reply_open": true}', "not json", '{"quick_answers": "Onaylıyorum"}'):
            self.assertEqual(self.run_with(content), self.DEFAULT, content)

    def test_the_default_is_a_copy(self):
        a = self.run_with(None)
        a[0]["label"] = "changed"
        self.assertEqual(self.run_with(None), self.DEFAULT)

    def test_the_users_own_list_in_order(self):
        own = [{"label": "Uygundur", "text": "Uygundur", "tip": "Approves what the reply proposed."},
               {"label": "Anlamadım, kısa anlat", "text": "Anlamadım, en az ve en sade kelimelerle yeniden anlat.",
                "tip": "Asks Claude to explain again in the fewest, plainest words."}]
        self.assertEqual(self.run_with(json.dumps({"quick_answers": own})), own)
        self.assertEqual(self.run_with('{"quick_answers": []}'), [])  # none: no button

    def test_entries_without_a_label_or_tip_and_bare_texts(self):
        got = self.run_with('{"quick_answers": [" Evet ", {"text": " Devam "}, {"label": "no text"}, {"text": ""}, 5, null, '
                            '{"label": " Hayır ", "text": "Hayır.", "tip": 3}]}')
        self.assertEqual(got, [{"label": "Evet", "text": "Evet"}, {"label": "Devam", "text": "Devam"},
                               {"label": "Hayır", "text": "Hayır."}])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QuickInsert(unittest.TestCase):
    def test_the_text_goes_in_at_the_caret(self):
        self.assertEqual(node_markdown()["quick"], [{"value": "Onaylıyorum", "caret": 11}, {"value": "aXb", "caret": 2},
                                                    {"value": "aXd", "caret": 2}, {"value": "abX", "caret": 3}])

    def test_the_panels_list_as_buttons(self):
        o = node_markdown()
        self.assertEqual(o["quickItems"], [{"label": "Evet", "text": "Evet", "tip": "Puts “Evet” in the box"},
                                           {"label": "Hayır", "text": "Hayır.", "tip": "Turns it down."},
                                           {"label": "Go on", "text": "Go on", "tip": "Puts “Go on” in the box"}])
        self.assertEqual(o["quickItemsBad"], [[], []])

    def test_beside_the_placeholder_or_under_it(self):
        self.assertEqual(node_markdown()["quickBelow"], [240, False, True, False, True, True])

    def test_the_strips_tooltip(self):
        self.assertEqual(node_markdown()["histTip"], ["Latest · 10:29\nthird prompt here", "only words", 86, True])


QUICK_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = "Intro paragraph.\n\n1. Birinci madde\n2. İkinci madde\n\nAfter.";
  const st = (quick, answers, sid) => ({sid: sid || "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: answers || {},
    selections: [], note: "", pins: [], quick});
  reply.show(st(["Onaylıyorum", "Later"]));
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const press = el => { const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    ev(el, "pointerdown", x, y); const md = new MouseEvent("mousedown", {bubbles: true, cancelable: true, button: 0, detail: 1, clientX: x, clientY: y});
    el.dispatchEvent(md); ev(el, "pointerup", x, y); ev(el, "mouseup", x, y); ev(el, "click", x, y); return md.defaultPrevented; };
  const shown = el => !!el && getComputedStyle(el).display !== "none" && el.offsetWidth > 0;
  const o = {};
  press(document.querySelector('#replies .para[data-key="m1#0"]'));
  await later(30);
  const t = document.activeElement, row = t.closest(".ansrow"), q = row.querySelector(".quick");
  const tr = t.getBoundingClientRect(), qr = q.getBoundingClientRect(), pr = parseFloat(getComputedStyle(t).paddingRight);
  o.open = {chips: [...q.querySelectorAll("button")].map(b => [b.textContent, b.tabIndex, b.dataset.tip]), shown: shown(q),
    inside: qr.right <= tr.right && qr.left > tr.left && qr.top >= tr.top && qr.bottom <= tr.bottom,
    room: pr >= qr.width + 6, same: [...q.querySelectorAll("button")].map(b => b.offsetHeight)};
  o.kept = press(q.querySelector("button"));
  await later(400);
  o.after = {value: t.value, focus: document.activeElement === t, caret: [t.selectionStart, t.selectionEnd],
    chips: shown(row.querySelector(".quick")), boxes: document.querySelectorAll("#replies .ansrow").length,
    draft: (T.drafts || []).slice(-1)[0], count: document.getElementById("count").textContent,
    pad: parseFloat(getComputedStyle(t).paddingRight), pin: !!t.parentElement.querySelector(".apin"),
    own: (() => {  // the block and its box in one frame, Pin on its top-right corner, above the box
      const w = t.closest(".bgroup"), b = w && w.querySelector(":scope > .apin.own");
      if (!b) return null;
      const g = w.getBoundingClientRect(), r = b.getBoundingClientRect();
      return [Math.round(r.top - (g.top - 4)), Math.round(r.right - (g.right + 10)), r.bottom <= t.getBoundingClientRect().top];
    })()};
  // emptied again: the chips come back
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  o.back = shown(row.querySelector(".quick"));
  // Tab from the box: the next block's box, never a chip
  t.dispatchEvent(new KeyboardEvent("keydown", {key: "Tab", bubbles: true, cancelable: true}));
  await later(30);
  o.tab = document.activeElement.closest(".ansrow") && document.activeElement.closest(".ansrow").dataset.for;
  // the panel's list changed (the same replies, no redraw): held while the box has the keyboard, then the open box
  // takes the new chips
  reply.show(st(["Yes"]));
  await later(30);
  o.held = [...document.querySelectorAll("#replies .ansrow .quick")].map(x => [...x.children].map(b => b.textContent));
  document.activeElement.value = "kept";  // an answer in it keeps it open (an empty box left goes)
  document.activeElement.dispatchEvent(new Event("input", {bubbles: true}));
  document.activeElement.blur();
  await later(30);
  o.synced = [...document.querySelectorAll("#replies .ansrow .quick")].map(x => [...x.children].map(b => b.textContent));
  // a box with a kept answer while the list changes (its chips hidden, so not measured), then emptied: room for the
  // new chips
  reply.show(st(["Yes"], {"m1#3": {text: "kept", passage: "After."}}, "s2"));  // another session: drawn afresh
  await later(30);
  reply.show(st(["Yes, go ahead with all of it"], {"m1#3": {text: "kept", passage: "After."}}, "s2"));
  await later(30);
  const kt = document.querySelector('.ansrow[data-for="m1#3"] .ans');
  kt.focus(); kt.value = ""; kt.dispatchEvent(new Event("input", {bubbles: true}));
  const kq = kt.parentElement.querySelector(".quick");
  o.emptiedRoom = parseFloat(getComputedStyle(kt).paddingRight) >= kq.getBoundingClientRect().width + 6;
  kt.blur();
  await later(30);
  // an area's box: a drag over the two items opens one box under them, with the chip
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect(), left = document.getElementById("body").getBoundingClientRect().left + 4;
  const el = document.getElementById("body"), x0 = left, y0 = B(1).top + 4, x1 = 400, y1 = B(2).top + 6;
  ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
  for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
  ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
  await later(30);
  const at = document.activeElement, arow = at.closest(".ansrow.area");
  o.area = {area: !!arow, chips: shown(arow && arow.querySelector(".quick"))};
  press(arow.querySelector(".quick button"));
  await later(400);
  o.areaAfter = {value: at.value, focus: document.activeElement === at, frame: document.querySelectorAll(".agroup").length,
    key: (T.drafts || []).slice(-1)[0]};
  // none in the list: no chip, the box's usual padding
  at.blur();
  reply.show(st([], {}));
  await later(30);
  press(document.querySelector('#replies .para[data-key="m1#0"]'));
  await later(30);
  o.none = [document.activeElement.closest(".ansrow").querySelectorAll(".quick button").length, parseFloat(getComputedStyle(document.activeElement).paddingRight)];
  document.activeElement.blur();
  // the four defaults: beside the placeholder in a wide box; on a row of their own under it, wrapping, in a narrow one
  const DEF = [{label: "Agreed", text: "Agreed.", tip: "Approves what the reply proposed."},
    {label: "No", text: "No.", tip: "Turns down what the reply proposed."},
    {label: "Explain in More Detail", text: "I did not follow. Explain it again in more detail, with an example.", tip: "Asks Claude to explain again in more detail, with an example."},
    {label: "Explain More Simply", text: "I did not follow. Explain it again in the fewest, plainest words.", tip: "Asks Claude to explain again in the fewest, plainest words."}];
  document.body.style.width = "1100px";
  reply.show(st(DEF, {}, "s3"));
  await later(30);
  press(document.querySelector('#replies .para[data-key="m1#0"]'));
  await later(30);
  const dt = document.activeElement, drow = dt.closest(".ansrow"), dq = drow.querySelector(".quick");
  const geo = () => {
    const tr = dt.getBoundingClientRect(), qr = dq.getBoundingClientRect(), cs = getComputedStyle(dt), bs = [...dq.children].map(b => b.getBoundingClientRect());
    const below = drow.classList.contains("qbelow");
    return {below, labels: [...dq.children].map(b => [b.textContent, b.dataset.quick, b.dataset.tip]), rows: new Set(bs.map(b => Math.round(b.top))).size,
      inside: bs.every(b => b.left >= tr.left && b.right <= tr.right + .5 && b.top >= tr.top && b.bottom <= tr.bottom + .5),
      heights: [...new Set(bs.map(b => Math.round(b.height)))], gap: Math.round(bs[1].left - bs[0].right),
      clear: below ? parseFloat(cs.paddingBottom) >= qr.height + 6 : parseFloat(cs.paddingRight) >= qr.width + 6};
  };
  o.wide = geo();
  document.body.style.width = "470px";
  dispatchEvent(new Event("resize"));  // the window resized: the boxes are fitted again
  await later(80);
  o.narrow = geo();
  press(dq.children[3]);
  await later(400);
  o.defPut = [dt.value, (T.drafts || []).slice(-1)[0][3]];
  document.body.style.width = "";
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class QuickPage(unittest.TestCase):
    """The quick answers in the real page: a chip in an empty box puts its text in, the box keeps the keyboard."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(QUICK_TEST, budget=6000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_an_empty_box_shows_the_chips_inside_its_right_end(self):
        o = self.o["open"]
        self.assertEqual(o["chips"], [["Onaylıyorum", -1, "Puts “Onaylıyorum” in the box"],
                                      ["Later", -1, "Puts “Later” in the box"]])  # in order, no Tab stop
        self.assertTrue(o["shown"] and o["inside"], o)
        self.assertTrue(o["room"], o)  # the placeholder and the caret keep clear of them
        self.assertEqual(len(set(o["same"])), 1)  # side by side, one height

    def test_a_click_puts_the_text_in_and_keeps_the_box(self):
        self.assertTrue(self.o["kept"])  # the press leaves the keyboard in the box (no focusout closing it)
        a = self.o["after"]
        self.assertEqual(a["value"], "Onaylıyorum")
        self.assertTrue(a["focus"])
        self.assertEqual(a["caret"], [11, 11])
        self.assertFalse(a["chips"])  # text in the box: the chips go
        self.assertEqual(a["boxes"], 1)  # no other box opened, this one not closed
        self.assertEqual(a["draft"], ["s1", "m1#0", "Intro paragraph.", "Onaylıyorum"])  # saved as typing is
        self.assertEqual(a["count"], "1 answer")
        self.assertEqual((a["pad"], a["pin"]), (10, False))  # Pin is on the frame's corner, not in the box: no room kept
        self.assertEqual(a["own"], [0, 0, True])  # asked 2026-12-06: the block's frame's top-right corner, out of the row
        self.assertTrue(self.o["back"])  # emptied: back

    def test_tab_never_lands_on_a_chip(self):
        self.assertEqual(self.o["tab"], "m1#1")

    def test_a_new_list_reaches_the_open_boxes(self):
        self.assertEqual(self.o["held"], [["Onaylıyorum", "Later"]])
        self.assertEqual(self.o["synced"], [["Yes"]])

    def test_a_box_emptied_after_a_redraw_makes_room_for_them(self):
        self.assertTrue(self.o["emptiedRoom"])

    def test_an_areas_box_has_them_too(self):
        self.assertEqual(self.o["area"], {"area": True, "chips": True})
        a = self.o["areaAfter"]
        long = "Yes, go ahead with all of it"
        self.assertEqual((a["value"], a["focus"], a["frame"]), (long, True, 1))
        self.assertEqual((a["key"][1], a["key"][3]), ("m1#1-2", long))

    def test_an_empty_list_shows_no_chip(self):
        self.assertEqual(self.o["none"], [0, 10])  # the box's usual padding (Pin is on the frame's corner)

    def test_the_four_defaults_on_one_row_beside_the_placeholder_when_wide(self):
        w = self.o["wide"]
        self.assertEqual([x[0] for x in w["labels"]], ["Agreed", "No", "Explain in More Detail", "Explain More Simply"])
        self.assertEqual(w["labels"][0][1:], ["Agreed.", "Approves what the reply proposed."])
        self.assertEqual((w["below"], w["rows"], w["inside"], w["clear"]), (False, 1, True, True), w)
        self.assertEqual((w["heights"], w["gap"]), ([20], 4))  # side by side: one height, Pin's gap

    def test_narrow_they_wrap_under_the_placeholder_inside_the_box(self):
        n = self.o["narrow"]
        self.assertTrue(n["below"] and n["rows"] > 1 and n["inside"] and n["clear"], n)
        self.assertEqual(n["heights"], [20])

    def test_a_default_puts_its_full_text_in(self):
        t = "I did not follow. Explain it again in the fewest, plainest words."
        self.assertEqual(self.o["defPut"], [t, t])

class AreaClipboard(unittest.TestCase):
    """The clipboard follows the area (asked 2026-11-25): its blocks, and once its box has an answer, the blocks quoted
    with the answer after them as Send to Session words it; written only while the clipboard still holds the copy
    this page made last. Windows' clipboard is never touched: user32 and kernel32 are stand-ins."""

    MD = "1. Birinci madde\n2. İkinci madde"

    def test_with_no_answer_the_blocks_go_as_they_are(self):
        self.assertEqual(ar.area_copy(self.MD, []), self.MD)
        self.assertEqual(ar.area_copy(self.MD, [(1, self.MD, "  \n", 2)]), self.MD)

    def test_an_areas_answer_follows_its_quoted_blocks(self):
        self.assertEqual(ar.area_copy(self.MD, [(1, self.MD, "Onaylıyorum", 2)]),
                         '> 1. Birinci madde\n> 2. İkinci madde\n\n'
                         'My answer to all 2 blocks from "1. Birinci madde" down to here, as a whole: Onaylıyorum')

    def test_one_block_and_a_paragraph_read_as_that_blocks_own_answer(self):
        self.assertEqual(ar.area_copy("After.", [(0, "After.", "ok", 1)]), '> After.\n\nMy answer to "After.": ok')
        self.assertEqual(ar.area_copy("After.", [(0, "After.", "ok", 0)]), '> After.\n\nMy answer to "After.": ok')

    def test_a_blocks_own_answer_inside_the_area_stays_at_its_block_before_the_areas(self):
        md = "Intro.\n\n1. one\n2. two"
        out = ar.area_copy(md, [(0, "Intro.", "first", 0), (3, "2. two", "own", 0), (3, md, "all", 3)])
        self.assertEqual(out, '> Intro.\n\nMy answer to "Intro.": first\n\n> 1. one\n> 2. two\n\n'
                              'My answer to "2. two": own\n\nMy answer to all 3 blocks from "Intro." down to here, as a whole: all')
        self.assertFalse(out.startswith("I read your reply"))  # no heading line

    def fake(self, seq):
        # a pretend clipboard: what SetClipboardData put is what GetClipboardData reads back; self.others, texts
        # another program puts over it as the clipboard is closed (one per close), self.busy_opens, opens refused
        import ctypes, types
        calls, store, bufs = [], {}, []

        def alloc(flags, n):
            b = ctypes.create_string_buffer(n)
            bufs.append(b)
            return ctypes.addressof(b)

        def put(fmt, h):
            store["text"], store["h"] = ctypes.wstring_at(h), h
            self.seq += 1
            return 1

        def close():
            calls.append("close")
            if self.others:
                t = (self.others.pop(0) + "\0").encode("utf-16-le")
                h = alloc(0, len(t))
                ctypes.memmove(h, t, len(t))
                put(13, h)
            return 1

        def open_(hwnd):
            if self.busy_after is not None and calls.count("open") >= self.busy_after:
                return 0
            calls.append("open")
            return 1

        self.beside = set()  # formats still offered beside the text
        self.seq, self.others, self.busy_after = seq, [], None  # busy_after: opens let through before it stays busy
        noop = lambda *a: 1
        u = types.SimpleNamespace(OpenClipboard=open_, CloseClipboard=close,
                                  EmptyClipboard=lambda: calls.append("empty") or 1, SetClipboardData=put,
                                  GetClipboardData=lambda f: store.get("h"), GetClipboardSequenceNumber=lambda: self.seq,
                                  RegisterClipboardFormatW=lambda n: 49999,
                                  IsClipboardFormatAvailable=lambda f: f in self.beside)
        k = types.SimpleNamespace(GlobalAlloc=alloc, GlobalLock=lambda h: h, GlobalUnlock=noop, GlobalFree=noop,
                                  GlobalSize=lambda h: 2 * (len(store["text"]) + 1))
        return u, k, calls, store, bufs

    def setUp(self):
        self._verify = ar.VERIFY_AFTER
        ar.VERIFY_AFTER = 0

    def tearDown(self):
        ar.VERIFY_AFTER = self._verify

    def test_copied_only_when_read_back_holds_it(self):
        # 2026-12-06: "Copied" while a paste brought an older item; a copy is now read back before it counts
        u, k, calls, store, bufs = self.fake(7)
        self.assertEqual(ar.set_clipboard_text("blocks", None, u, k), 8)
        self.assertEqual(calls, ["open", "empty", "close", "open", "close"])  # written, then opened again and read
        self.others = ["an older copy"]  # another program puts its own over it before the read back
        self.assertIsNone(ar.set_clipboard_text("blocks", None, u, k))
        self.assertEqual(store["text"], "an older copy")
        self.busy_after = calls.count("open") + 1  # written, then busy when read back: not known to hold it
        self.assertIs(ar.set_clipboard_text("blocks", None, u, k), False)
        self.busy_after = None
        self.assertEqual(ar.clipboard_text(u, k), ("blocks", self.seq))

    def test_not_copied_while_a_picture_is_beside_the_text_or_it_cannot_be_emptied(self):
        u, k, calls, store, bufs = self.fake(7)
        for fmt in (2, 8, 17, 49999):
            self.beside = {fmt}
            self.assertIsNone(ar.set_clipboard_text("blocks", None, u, k), fmt)
        self.beside, u.EmptyClipboard = set(), lambda: 0
        store.clear()
        self.assertIs(ar.set_clipboard_text("blocks", None, u, k), False)
        self.assertEqual(store, {})  # nothing written beside what was there

    def test_written_only_while_the_clipboard_holds_the_last_copy(self):
        u, k, calls, store, bufs = self.fake(7)
        self.assertEqual(ar.set_clipboard_text("blocks", None, u, k), 8)  # the release: written
        self.seq = 15  # the number moved, the text is still ours: followed
        self.assertEqual(ar.set_clipboard_text("blocks + answer", "blocks", u, k, quick=True), 16)
        self.assertEqual(store["text"], "blocks + answer")
        self.beside = {8}  # a picture beside it: foreign
        n = len(calls)
        self.assertIsNone(ar.set_clipboard_text("x", "blocks + answer", u, k))
        self.assertEqual(calls[n:], ["open", "close"])
        self.beside = set()
        n = len(calls)
        self.assertIsNone(ar.set_clipboard_text("blocks + answer!", "blocks", u, k))  # something else was copied
        self.assertEqual(calls[n:], ["open", "close"])  # opened, compared, closed: nothing emptied or written
        self.assertEqual(store["text"], "blocks + answer")

    def test_a_typed_boxs_first_write_only_while_nothing_was_copied_since_its_first_key(self):
        u, k, calls, store, bufs = self.fake(7)
        store["text"] = "old image text"
        self.seq = 9  # something else was copied after the first key (the number was 7)
        n = len(calls)
        self.assertIsNone(ar.set_clipboard_text("quote + answer", None, u, k, since=7))
        self.assertEqual(calls[n:], ["open", "close"])  # compared and left alone: nothing emptied or written
        self.assertEqual(store["text"], "old image text")
        self.assertEqual(ar.set_clipboard_text("quote + answer", None, u, k, since=9), 10)  # unchanged: written
        self.assertEqual(store["text"], "quote + answer")

    def test_a_busy_clipboard_is_given_up_quickly(self):
        import time
        u, k, calls, store, bufs = self.fake(7)
        self.busy_after = 0
        t = time.perf_counter()
        self.assertIs(ar.set_clipboard_text("x", "blocks", u, k, quick=True), False)
        self.assertLess(time.perf_counter() - t, 0.1)

    def test_the_panel_hands_the_answers_and_the_last_text_through(self):
        import types
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReplyApi")
        fn = next(n for n in api.body if isinstance(n, ast.FunctionDef) and n.name == "copy_area")
        ns = {"append_log": lambda *a: None, "CLIP_LOG": "", "re": re}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        got = []
        mod = types.SimpleNamespace(area_copy=ar.area_copy, area_size=ar.area_size, span_of=ar.span_of, with_files=ar.with_files, numbers=ar.numbers,
                                    image_tail=ar.image_tail,
                                    set_clipboard_text=lambda t, e=None, quick=False, since=None, last=None, why=None: got.append((t, e, quick)) or 5)
        me = types.SimpleNamespace(_p=types.SimpleNamespace(reply_mod=mod), clip_seq=lambda: 1)
        answered = ('> 1. Birinci madde\n> 2. İkinci madde\n\nMy answer to all 2 blocks from '
                    '"1. Birinci madde" down to here, as a whole: Onaylıyorum')
        self.assertEqual(ns["copy_area"](me, self.MD), self.MD)
        self.assertEqual(ns["copy_area"](me, self.MD, [{"key": "m1#1-2", "passage": self.MD, "text": "Onaylıyorum", "line": 1}],
                                         self.MD, True), answered)
        self.assertEqual(got, [(self.MD, None, False), (answered, self.MD, True)])
        self.assertFalse(ns["copy_area"](me, ""))


# The clipboard follows the area in the real page (headless Edge, the panel's copy_area a stand-in holding a pretend
# clipboard's sequence number): the release copies the blocks; typing in the area's box copies them again with the
# answer CLIP_MS after typing stops, each copy handed the number the last one left; once something else was copied,
# the next copy is refused and the area stops following; a quick answer and Enter copy at once; another box's typing
# never copies; no "Copied" note for these.
CLIP_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = ""; T.calls = [];
  const made = (text, answers) => [text, ...(answers || []).map(a => a.text)].join("|");  // what a copy writes
  T_API.copy_area = (text, answers, expect) => {
    T.calls.push({text, answers: (answers || []).map(a => [a.key, a.text, a.line]), expect});
    if (expect !== null && expect !== undefined && expect !== T.board) return Promise.resolve(null);
    T.board = made(text, answers);
    return Promise.resolve(T.board);
  };
  const R = "Intro paragraph.\n\n1. Birinci madde\n2. İkinci madde\n\nAfter.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: [],
    quick: ["Onaylıyorum"]});
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const press = el => { const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    ev(el, "pointerdown", x, y); el.dispatchEvent(new MouseEvent("mousedown", {bubbles: true, cancelable: true, button: 0, detail: 1, clientX: x, clientY: y}));
    ev(el, "pointerup", x, y); ev(el, "mouseup", x, y); ev(el, "click", x, y); };
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect();
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4, nt = document.getElementById("areaNote");
  const drag = async (a, b) => {
    const x0 = left, y0 = B(a).top + 4, x1 = 400, y1 = B(b).top + 6;
    ev(body, "pointerdown", x0, y0); ev(body, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(body, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(body, "pointerup", x1, y1); ev(body, "mouseup", x1, y1); ev(body, "click", x1, y1);
    await later(30);
  };
  const type = s => { if (!document.execCommand("insertText", false, s)) { const t = document.activeElement; t.value += s; t.dispatchEvent(new Event("input", {bubbles: true})); } };
  const o = {};
  await drag(1, 2);  // the two items: one frame, its box, the blocks copied
  o.release = T.calls.slice();
  const box = document.activeElement;
  await later(1100);  // the release's "Copied" is gone
  await later(800);  // and its tint
  o.tintGone = document.querySelectorAll(".copied, .fading").length;
  type("Onay");
  await later(100);
  o.early = T.calls.length;  // typing still going on: nothing yet
  type("lıyorum");
  await later(400);
  o.typed = T.calls.slice(1);
  o.note = nt.hidden;
  o.retint = document.querySelectorAll(".copied, .fading").length;
  T.board = "foreign";  // the user copied something else
  type("!");
  await later(400);
  const sy = document.getElementById("say");
  const cn = box.parentElement.querySelector(".cnote");
  o.stopped = [!!cn, cn && cn.textContent, sy.textContent, sy.classList.contains("err")];
  type("?");
  await later(400);
  o.moved = T.calls.slice(1 + o.typed.length);
  // a new area (the paragraph after): a quick answer copies at once
  box.blur();
  await later(30);
  await drag(3, 3);
  const n0 = T.calls.length, row = document.activeElement.closest(".ansrow");
  o.lone = [row && row.dataset.for, T.calls[n0 - 1]];
  press(row.querySelector(".quick button"));
  await later(20);
  o.quick = T.calls.slice(n0);
  // typed, then Enter at once: the copy goes as the box is left
  type(" now");
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  await later(20);
  o.enter = T.calls.slice(n0 + o.quick.length);
  await later(400);
  o.enterOnce = T.calls.length - n0 - o.quick.length;
  // another box (the intro's): typing there makes it the live box and copies its blocks with the answer
  const n1 = T.calls.length;
  press(document.querySelector('#replies .para[data-key="m1#0"]'));
  await later(30);
  type("other");
  await later(400);
  o.other = T.calls.slice(n1).map(c => [c.text, c.answers]);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


# The maintainer's flow (2026-12-06: "Copied", then a paste brought an older item): a click on a paragraph opens its
# box, and a press on the same spot right after (the second press of a double click, as Windows counts it) dragged
# along one sentence copies that paragraph and says "Copied"; when the panel answers that the clipboard does not hold
# the copy (null: another program put its own there; false: busy), no "Copied", the tint goes and the page says it failed.
CLICK_THEN_DRAG_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.calls = []; T.answer = "copied";
  T_API.copy_area = (text, answers, expect) => { T.calls.push(text); return Promise.resolve(T.answer); };
  const R = "The import ran once. It read 412 rows.\n\nThe totals now match the bank statement. The difference came from rounding.\n\nShall I go on?";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const ev = (el, type, x, y, d) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" || type === "mouseup" ? 0 : 1,
     pointerId: 1, pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : d}));
  const p = document.querySelector('#replies [data-n="1"]'), q = p.getBoundingClientRect(), x = q.left + 12, y = q.top + 8;
  const nt = document.getElementById("areaNote"), say = document.getElementById("say"), o = {};
  const run = async () => {
    ev(p, "pointerdown", x, y); ev(p, "mousedown", x, y, 1); ev(p, "pointerup", x, y); ev(p, "mouseup", x, y, 1); ev(p, "click", x, y, 1);
    await later(20);
    const opened = [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for);
    ev(p, "pointerdown", x, y); ev(p, "mousedown", x, y, 2);  // the same spot, within the double-click time
    for (let k = 1; k <= 6; k++) ev(p, "pointermove", x + 25 * k, y);
    const drawn = !document.getElementById("area").hidden;
    ev(p, "pointerup", x + 150, y); ev(p, "mouseup", x + 150, y, 2); ev(p, "click", x + 150, y, 2);
    await later(30);
    return {opened, drawn, copied: T.calls.slice(), note: !nt.hidden, say: say.textContent, err: say.classList.contains("err"),
      tint: document.querySelectorAll("#replies .copied").length, rows: [...document.querySelectorAll("#replies .ansrow")].map(r => r.dataset.for)};
  };
  o.ok = await run();
  document.activeElement.blur(); await later(1200);
  for (const a of [null, false]) {
    T.calls = []; T.answer = a;
    const r = document.querySelector("#replies .ansrow");  // close the box the last run left, as a click on its paragraph does
    if (r) { ev(p, "pointerdown", x, y); ev(p, "mousedown", x, y, 1); ev(p, "pointerup", x, y); ev(p, "mouseup", x, y, 1); ev(p, "click", x, y, 1); await later(20); }
    document.activeElement.blur(); await later(600);
    o[String(a)] = await run();
  }
  o.foot = [];
  for (const f of [() => Promise.resolve(false), () => Promise.resolve(null), () => Promise.reject(new Error("x")), () => Promise.resolve(9)]) {
    T_API.copy = f;
    document.getElementById("copy").click();
    await later(30);
    o.foot.push([say.textContent, say.classList.contains("err")]);
  }
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ClickThenDragPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CLICK_THEN_DRAG_TEST, budget=8000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_click_then_a_quick_drag_on_the_same_spot_copies_the_paragraph(self):
        r = self.o["ok"]
        self.assertEqual(r["opened"], ["m1#1"])  # the click opened its box
        self.assertTrue(r["drawn"])  # the second press draws the rectangle
        self.assertEqual(r["copied"], ["The totals now match the bank statement. The difference came from rounding."])
        self.assertEqual((r["note"], r["say"], r["tint"]), (True, "", 1))
        self.assertEqual(r["rows"], ["m1#1"])  # its box stays the one open

    def test_copied_is_said_only_when_the_clipboard_holds_it(self):
        for k in ("null", "false"):
            r = self.o[k]
            self.assertEqual(len(r["copied"]), 1, k)
            self.assertEqual((r["note"], r["tint"]), (False, 0), k)  # no floating note: the box says "Not copied"
            said = "Not copied: the clipboard still holds what you copied." if k == "null" else "Not copied. Try again."
            self.assertEqual((r["say"], r["err"]), (said, True), k)

    def test_the_copy_button_says_copied_only_when_it_was(self):
        self.assertEqual(self.o["foot"], [["Not copied. Try again.", True]] * 3 + [["Copied", False]])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class ClipPage(unittest.TestCase):
    o = None
    MD = "1. Birinci madde\n2. İkinci madde"

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CLIP_TEST, budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_release_copies_the_blocks_alone(self):
        self.assertEqual(self.o["release"], [{"text": self.MD, "answers": [], "expect": None}])

    def test_typing_copies_the_blocks_again_with_the_answer_once_it_stops(self):
        self.assertEqual(self.o["early"], 1)
        self.assertEqual(self.o["typed"], [{"text": self.MD, "answers": [["m1#1-2", "Onaylıyorum", 1]], "expect": self.MD}])
        self.assertTrue(self.o["note"])  # no "Copied" for it
        self.assertEqual((self.o["tintGone"], self.o["retint"]), (0, 0))  # and no tint again

    def test_an_answer_that_could_not_follow_says_it_is_not_copied(self):
        self.assertEqual(self.o["stopped"], [True, "Not copied", "Not copied: your answer is not on the clipboard "
                                             "(something else was copied). Use Copy.", True])

    def test_once_something_else_was_copied_the_area_stops_following(self):
        self.assertEqual(self.o["moved"], [{"text": self.MD, "answers": [["m1#1-2", "Onaylıyorum!", 1]],
                                            "expect": self.MD + "|Onaylıyorum"}])

    def test_a_quick_answer_copies_at_once(self):
        key, release = self.o["lone"]
        self.assertEqual((key, release["text"], release["answers"]), ("m1#3", "After.", []))
        self.assertEqual([c["answers"] for c in self.o["quick"]], [[["m1#3", "Onaylıyorum", 0]]])

    def test_enter_copies_at_once_and_only_once(self):
        self.assertEqual([c["answers"] for c in self.o["enter"]], [[["m1#3", "Onaylıyorum now", 0]]])
        self.assertEqual(self.o["enterOnce"], 1)

    def test_another_boxs_typing_makes_it_the_live_box(self):
        self.assertEqual(self.o["other"], [["Intro paragraph.", [["m1#0", "other", 0]]]])


# The window left for another one (asked 2026-12-08; the page's own "blur"): the live box's blocks and answer go to the
# clipboard (T.board, a pretend one) and its box says "Copied"; not over anything else, then it says "Not copied", also
# after a press and a redraw; no copy without a change, without a drag, or for another box.
LEAVE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = ""; T.calls = []; T.busy = false;
  T_API.copy_area = (text, answers, expect, quick) => {
    T.calls.push([expect === null, !!quick]);
    if (T.busy) return Promise.resolve(false);
    if (expect !== null && expect !== T.board) return Promise.resolve(null);
    T.board = [text, ...(answers || []).map(a => a.text)].join("|");
    return Promise.resolve(T.board);
  };
  const R = "Intro.\n\n1. one\n2. two\n\n| a | b |\n|---|---|\n| r1 | x |\n| r2 | y |\n\nAfter.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4;
  const ev = (type, x, y) => body.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse",
     isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const drag = async (a, b) => {
    const A = document.querySelector(a).getBoundingClientRect(), B = document.querySelector(b).getBoundingClientRect();
    ev("pointerdown", left, A.top + 4); ev("mousedown", left, A.top + 4);
    for (let k = 1; k <= 5; k++) ev("pointermove", left + 60 * k, A.top + 4 + (B.top + 6 - A.top - 4) * k / 5);
    ev("pointerup", left + 300, B.top + 6); ev("mouseup", left + 300, B.top + 6); ev("click", left + 300, B.top + 6);
    await later(30);
  };
  const type = s => document.execCommand("insertText", false, s);
  const leave = async () => { dispatchEvent(new Event("blur")); await later(30); };
  const notes = () => [...document.querySelectorAll(".cnote")].map(n => {
    const q = n.getBoundingClientRect(), b = n.parentElement.getBoundingClientRect();
    return [n.textContent, n.parentElement.dataset.for, q.width > 0 && q.top < b.top && q.bottom > b.top && q.right <= b.right];
  });
  const o = {};
  await drag('#replies [data-n="1"]', '#replies [data-n="2"]');
  await later(1100);
  await leave();
  o.unchanged = [T.calls.length, notes()];
  type("ok"); await leave();  // before CLIP_MS: this copy is the only one
  o.synced = [T.calls.slice(1), T.board, notes()];
  await later(500); await leave();
  o.again = T.calls.length;
  await later(1000);
  type("!"); await later(400); await leave();  // already copied while typing: said now
  o.typedFirst = [T.calls.slice(2), notes()];
  T.board = "foreign"; type("?"); await leave();
  document.body.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true}));
  draw();
  o.foreign = [T.board, notes()];
  // rows of a table: their own box, a busy clipboard, then free again
  document.activeElement.blur();
  await drag('#replies tr[data-key="m1#3.1"]', '#replies tr[data-key="m1#3.2"]');
  o.rowsStart = notes();
  const long = "a long answer ".repeat(40);
  T.busy = true; type(long); await leave();
  o.busy = notes();
  T.busy = false; await leave();
  o.free = [notes(), T.board.endsWith(long)];
  // another box's typing: never copied
  document.activeElement.blur(); await later(400);
  const n = T.calls.length, after = document.querySelector('#replies [data-n="4"]');
  openBox(after, "", false); await later(20);
  after.nextElementSibling.firstChild.focus(); type("other"); await later(400); await leave();
  o.other = T.calls.length - n;  // typing there makes it live: its follow and its leave (a box no drag copied: asked 2026-12-09)
  // a pinned framed part: the word is on its box too
  document.activeElement.blur();
  S.pins = [{id: "m1#1-2", area: {a: 1, b: 2}, when: "10:00", text: R}];
  draw(); await later(20);
  boxNote("m1#1-2", true);
  o.pinned = notes();
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class LeavePage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(LEAVE_TEST, budget=12000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_left_with_a_new_answer_it_is_copied_and_said(self):
        calls, board, notes = self.o["synced"]
        self.assertEqual(calls, [[False, True]])
        self.assertEqual(board, "1. one\n2. two|ok")
        self.assertEqual(notes, [["Copied", "m1#1-2", True]])
        self.assertEqual(self.o["typedFirst"][1], [["Copied", "m1#1-2", True]])
        self.assertEqual([q for _, q in self.o["typedFirst"][0]], [False, True])

    def test_nothing_changed_nothing_written(self):
        self.assertEqual(self.o["unchanged"], [1, []])
        self.assertEqual(self.o["again"], 2)

    def test_foreign_content_stays_and_the_box_keeps_saying_not_copied(self):
        self.assertEqual(self.o["foreign"], ["foreign", [["Not copied", "m1#1-2", True]]])

    def test_a_busy_clipboard_then_a_free_one(self):
        self.assertEqual(self.o["rowsStart"], [])
        self.assertEqual(self.o["busy"], [["Not copied", "m1#3.1-2", True]])
        self.assertEqual(self.o["free"], [[["Copied", "m1#3.1-2", True]], True])

    def test_a_box_typed_in_becomes_the_live_one_and_is_copied_too(self):
        self.assertEqual(self.o["other"], 2)

    def test_a_pinned_parts_box_says_it_too(self):
        self.assertEqual(self.o["pinned"], [["Not copied", "m1#1-2", True]])


# Typing in ANY answer box makes it the live box (asked 2026-12-09: a click opened a box, the answer was typed, the
# terminal's paste brought an older clipboard). The panel's clipboard is a pretend one: T.board with a sequence number
# T.seq. Left: quote + answer written and "Copied"; something else copied after the first key: nothing written, "Not
# copied" in red and the footer says so; copied before the first key: overwritten; a second box takes over; an empty
# answer writes nothing.
TYPED_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = "old image"; T.seq = 7; T.calls = [];
  T_API.clip_seq = () => Promise.resolve(T.seq);
  T_API.copy_area = (text, answers, expect, quick, since) => {
    T.calls.push([text, (answers || []).map(a => a.text), since === undefined ? null : since]);
    if (since !== null && since !== undefined && since !== T.seq) return Promise.resolve(null);
    if (expect !== null && expect !== undefined && expect !== T.board) return Promise.resolve(null);
    T.board = [text, ...(answers || []).map(a => a.text)].join("|"); T.seq++;
    return Promise.resolve(T.board);
  };
  const R = "One.\n\nTwo.\n\nThree.\n\nFour.\n\nFive.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" || type === "mouseup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const click = n => { const el = document.querySelector(`#replies [data-n="${n}"]`), r = el.getBoundingClientRect(), x = r.left + 12, y = r.top + 6;
    ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y); ev(el, "pointerup", x, y); ev(el, "mouseup", x, y); ev(el, "click", x, y); };
  const type = s => document.execCommand("insertText", false, s);
  const leave = async () => { dispatchEvent(new Event("blur")); await later(40); };
  const notes = () => [...document.querySelectorAll(".cnote")].map(n => [n.textContent, n.parentElement.dataset.for, n.classList.contains("err")]);
  const say = document.getElementById("say"), o = {};
  // A: one click, typed, the window left before the typing pause
  click(0); await later(20); o.drag = T.calls.length;
  type("yes"); await leave();
  o.a = [T.calls.slice(), T.board, notes()];
  await later(1100);
  // C: something was copied BEFORE the first key: it is overwritten
  T.board = "screenshot"; T.seq++;
  click(1); await later(20); type("no"); await leave();
  o.c = [T.board, notes()];
  await later(1100);
  // B: something else was copied after the first key: nothing written, red note, footer says so
  click(2); await later(20); type("x");
  T.board = "foreign"; T.seq++;
  const before = T.calls.length;
  type("y"); await later(400); await leave();
  o.b = [T.board, T.calls.length - before, notes(), say.textContent, say.classList.contains("err")];
  type("z"); await later(400); await leave();
  o.bStays = [T.board, notes()];  // still not copied: it stays until copied again
  // D: two boxes: the second takes over, the first stops following
  click(3); await later(20); type("four");
  click(4); await later(20); const n = T.calls.length; type("five"); await later(400); await leave();
  o.d = [T.calls.slice(n).map(c => c[0] + "|" + c[1].join(",")), T.board, notes()];
  // E: an empty answer writes nothing
  const keep = T.board, m = T.calls.length;
  click(0); await later(20); type("q"); document.execCommand("selectAll"); document.execCommand("delete"); await later(400); await leave();
  o.e = [T.board === keep, T.calls.length - m];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TypedPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(TYPED_TEST, budget=14000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_click_typing_and_leaving_writes_the_quote_and_the_answer(self):
        calls, board, notes = self.o["a"]
        self.assertEqual(self.o["drag"], 0)
        self.assertEqual(calls, [["One.", ["yes"], 7]])
        self.assertEqual((board, notes), ("One.|yes", [["Copied", "m1#0", False]]))

    def test_copied_before_the_first_key_is_overwritten(self):
        board, notes = self.o["c"]
        self.assertEqual((board, notes), ("Two.|no", [["Copied", "m1#1", False]]))

    def test_copied_after_the_first_key_is_left_alone_and_said(self):
        board, calls, notes, footer, err = self.o["b"]
        self.assertEqual((board, notes), ("foreign", [["Not copied", "m1#2", True]]))
        self.assertIn("something else was copied after you started typing", footer)
        self.assertTrue(err)
        self.assertEqual(self.o["bStays"], ["foreign", [["Not copied", "m1#2", True]]])

    def test_the_second_box_takes_over(self):
        calls, board, notes = self.o["d"]
        self.assertEqual(calls, ["Five.|five", "Five.|five"])
        self.assertEqual((board, notes), ("Five.|five", [["Copied", "m1#4", False]]))

    def test_an_empty_answer_writes_nothing(self):
        self.assertEqual(self.o["e"], [True, 0])


# A click, a focus or the window coming back never writes the clipboard (the maintainer, 2026-12-17: an area's box
# already held his answer; he copied a text in another window, came back, clicked into the box and pasted, and the box's
# blocks and answer replaced his copy). The old code took the box's "first key" number at that paste, so the guard
# passed. A box holding an answer from before (a draft drawn again, or a box typed in before another took over) now
# writes its first change only over an empty clipboard or the panel's own last copy (T.wrote), else "Not copied".
# Every kind of box: an area's, a block's own, a table row's, a pinned reply's, the whole reply's; and a restore after
# a restart. T.board is a pretend clipboard; the stand-in refuses as the panel's copy_area() does.
KEPT_CLIP_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = "mine"; T.seq = 5; T.wrote = ""; T.calls = 0;
  T_API.clip_seq = () => Promise.resolve(T.seq);
  T_API.copy_area = (text, answers, expect, quick, since, fresh) => {
    T.calls++;
    const none = v => v === null || v === undefined;
    if (!none(since) && since !== T.seq) return Promise.resolve(null);
    if (!none(expect) && expect !== T.board) return Promise.resolve(null);
    if (none(expect) && none(since) && !fresh && T.board && T.board !== T.wrote) return Promise.resolve(null);
    T.board = T.wrote = [text, ...(answers || []).map(a => a.text)].join("|"); T.seq++;
    return Promise.resolve(T.board);
  };
  const R = "One.\n\nTwo.\n\nThree.\n\n| a | b |\n|---|---|\n| r1 | x |\n| r2 | y |";
  const saved = {"m1#0-1": {text: "area", passage: "One.\n\nTwo."}, "m1#2": {text: "own", passage: "Three."},
    "m1#3.1": {text: "row", passage: "| r1 | x |"}, "m1#whole": {text: "whole", passage: ""}, "p1#0": {text: "pinned", passage: "Pinned."}};
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: saved, selections: [], note: "",
    pins: [{id: "p1", label: "pinned", when: "09:00", text: "Pinned.\n\nMore."}]});
  await later(80);
  const ev = (el, type) => { const r = el.getBoundingClientRect(), x = r.left + 8, y = r.top + 6;
    el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, {bubbles: true, cancelable: true,
      button: 0, buttons: /up$/.test(type) ? 0 : 1, pointerId: 1, pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1})); };
  const box = k => document.querySelector(`.ansrow[data-for="${k}"] > .ans, #whole[data-for="${k}"] > .ans`);
  const notes = () => [...document.querySelectorAll(".cnote")].map(n => [n.textContent, n.parentElement.dataset.for]);
  const say = document.getElementById("say");
  // into the box from another window: the window comes back, a click puts the caret at the end, then a paste
  const visit = async k => {
    const t = box(k);
    if (!t) return "no box " + k;
    dispatchEvent(new Event("blur")); await later(40);
    dispatchEvent(new Event("focus"));
    ev(t, "pointerdown"); ev(t, "mousedown"); t.focus(); ev(t, "pointerup"); ev(t, "mouseup"); ev(t, "click");
    t.setSelectionRange(t.value.length, t.value.length);
    await later(400);
    const quiet = [T.board, T.calls];  // nothing typed yet: nothing may be written
    dispatchEvent(new Event("blur")); await later(40); dispatchEvent(new Event("focus")); await later(400);
    const back = [T.board, T.calls];  // the window left and regained with nothing changed
    document.execCommand("insertText", false, " pasted"); await later(400);
    dispatchEvent(new Event("blur")); await later(40);
    return [quiet, back, T.board, notes()];
  };
  const o = {};
  for (const k of ["m1#0-1", "m1#2", "m1#3.1", "m1#whole"]) {
    o[k] = await visit(k);
    if (k === "m1#0-1") o.footer = say.textContent;  // the next press clears it
  }
  // the clipboard holds the panel's own last copy: the first change writes (the area's box, pressed "Not copied" first)
  T.board = T.wrote = "panel's"; T.seq++;
  o.own = await visit("m1#2");
  // in one sitting: a box typed in, another box typed in after it, then a copy elsewhere, back to the first box
  T.board = T.wrote = ""; T.seq++;
  const fresh = () => { const p = document.querySelector('#replies .para[data-key="m1#1"]');
    ev(p, "pointerdown"); ev(p, "mousedown"); ev(p, "pointerup"); ev(p, "mouseup"); ev(p, "click"); };
  document.activeElement.blur(); await later(20);
  fresh(); await later(20); document.execCommand("insertText", false, "b"); await later(400);
  box("m1#2").focus(); document.execCommand("insertText", false, " c"); await later(400);
  T.board = "copied elsewhere"; T.seq++;
  o.sitting = await visit("m1#1");
  // a pinned reply's box
  document.activeElement.blur(); await later(20);
  T.board = "mine again"; T.seq++;
  showView("p1"); await later(80);
  o.pin = await visit("p1#0");
  // put back after a restart: the restored text is no one's edit, so nothing is written
  document.activeElement.blur(); await later(20);
  showView(null); await later(80);
  T.board = "before restart"; T.seq++; const n = T.calls;
  reply.restore({sid: "s1", view: null, scroll: 0, boxes: [{key: "m1#2", value: "own restored", focus: false}]});
  await later(500);
  o.restore = [T.board, T.calls - n, box("m1#2") ? box("m1#2").value : null];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class KeptAnswerPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(KEPT_CLIP_TEST, budget=20000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_click_a_focus_and_the_window_back_write_nothing(self):
        for k in ("m1#0-1", "m1#2", "m1#3.1", "m1#whole", "own", "sitting", "pin"):
            quiet, back = self.o[k][0], self.o[k][1]
            self.assertEqual(quiet, back, k)
            self.assertNotEqual(quiet[0].split("|")[-1:], [" pasted"], k)

    def test_a_paste_into_a_kept_answer_leaves_the_copy_and_says_so(self):
        self.assertEqual(self.o["m1#0-1"][0], ["mine", 0])
        for k in ("m1#0-1", "m1#2", "m1#3.1"):
            self.assertEqual(self.o[k][2], "mine", k)
            self.assertIn(["Not copied", k], self.o[k][3], k)
        self.assertEqual(self.o["m1#whole"][2], "mine")  # the whole reply's box never goes live
        self.assertIn("still holds what you copied", self.o["footer"])

    def test_over_the_panels_own_copy_it_writes(self):
        self.assertTrue(self.o["own"][2].endswith("own pasted pasted"), self.o["own"][2])

    def test_back_to_a_box_typed_before_another_took_over(self):
        board, notes = self.o["sitting"][2], self.o["sitting"][3]
        self.assertEqual(board, "copied elsewhere")
        self.assertIn(["Not copied", "m1#1"], notes)

    def test_a_pinned_replys_box(self):
        self.assertEqual(self.o["pin"][2], "mine again")
        self.assertIn(["Not copied", "p1#0"], self.o["pin"][3])

    def test_a_restore_after_a_restart_writes_nothing(self):
        self.assertEqual(self.o["restore"][:2], ["before restart", 0])


# Back from another window with something copied there (the maintainer, 2026-12-29: an area's box held his answer; he
# copied a text elsewhere, came back, clicked into the box, Ctrl+V brought the box's quoted blocks and answer). Whatever
# the person copied stays until they ask for the box's copy: coming back, a click in the frame that moves a few pixels
# (counted as a drag: the old code wrote over anything when the area was not the one worked on, `fresh`), a click
# that opens a block's own box inside the frame, and a real paste (text or picture, into a new, a kept or the live box)
# never write. After a paste the box holds the pasted text and says "Not copied" (a button). A drag that opens a new
# area, and the main use (type, leave, the copy follows), still write. T.board is a pretend clipboard; the stand-in
# refuses as the panel's copy_area() does; T.how records how the page asked.
CAME_BACK_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = ""; T.seq = 5; T.wrote = ""; T.how = []; T.delay = 0;
  T_API.clip_seq = () => Promise.resolve(T.seq);
  T_API.clip_log = () => Promise.resolve(null);
  T_API.paste_clip = mode => Promise.resolve({files: ["C:\\x\\shot.png"]});
  T_API.copy_area = (text, answers, expect, quick, since, fresh, how) => {
    T.how.push([how || "", !!fresh]);
    const none = v => v === null || v === undefined;
    const go = () => {
      if (!none(since) && since !== T.seq) return null;
      if (!none(expect) && expect !== T.board) return null;
      if (none(expect) && none(since) && !fresh && T.board && T.board !== T.wrote) return null;
      T.board = T.wrote = [text, ...(answers || []).map(a => a.text)].join("|"); T.seq++;
      return T.board;
    };
    return T.delay ? later(T.delay).then(go) : Promise.resolve(go());
  };
  const R = "One.\n\nTwo.\n\nThree.\n\nFour.\n\nFive.\n\nSix.\n\nSeven.";
  const saved = {"m1#0-1": {text: "area", passage: "One.\n\nTwo."}};
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: saved, selections: [], note: "", pins: []});
  await later(80);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: /up$/.test(type) ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const B = n => document.querySelector(`#replies [data-n="${n}"]`);
  // a click: pressed, moved by dx px (a hand's few pixels), let go
  const click = async (el, dx, dy) => {
    const r = el.getBoundingClientRect(), x = r.left + 30, y = r.top + Math.min(6, r.height / 2);
    ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y);
    if (dx || dy) ev(el, "pointermove", x + dx, y + (dy || 0));
    const up = document.elementFromPoint(x + dx, y + (dy || 0)) || el;
    ev(up, "pointerup", x + dx, y + (dy || 0)); ev(up, "mouseup", x + dx, y + (dy || 0)); ev(up, "click", x + dx, y + (dy || 0));
    await later(40);
  };
  const box = k => { const r = document.querySelector(`.ansrow[data-for="${k}"]`); return r ? r.firstChild : null; };
  const notes = () => [...document.querySelectorAll(".cnote")].map(n => [n.textContent, n.tagName, n.parentElement.dataset.for]);
  const away = async copied => { dispatchEvent(new Event("blur")); await later(60); if (copied !== undefined) { T.board = copied; T.seq++; } };
  const back = () => dispatchEvent(new Event("focus"));
  const paste = async (t, s) => {
    t.focus();
    const dt = new DataTransfer();
    if (s) dt.setData("text/plain", s);
    t.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
    await later(500);
  };
  const type = async (t, s) => { t.focus(); t.setSelectionRange(t.value.length, t.value.length); document.execCommand("insertText", false, s); await later(400); };
  const say = document.getElementById("say");
  const o = {};
  // A: after a restart (no area worked on), back with a copy, a click on a block inside the frame that moves 5 px
  await away("mine A"); back();
  let n = T.how.length;
  await click(B(0), 5);
  o.jitter = [T.board, T.how.slice(n), document.activeElement === box("m1#0-1")];
  // ... and then the paste into the area's box: the pasted text in the box, the clipboard kept, "Not copied"
  T.board = "mine A"; T.seq++;
  n = T.how.length;
  await paste(box("m1#0-1"), "mine A");
  o.jitterPaste = [T.board, T.how.slice(n), box("m1#0-1").value, notes(), say.textContent];
  // A2: a press in the gap between the frame's last block and its box, moved 5 px down, after another block's box was
  // opened and left empty (so the area is not the one worked on)
  document.activeElement.blur(); await later(40);
  await click(B(6), 0); document.activeElement.blur(); await later(40);
  await away("mine A2"); back();
  n = T.how.length;
  const gap = B(1).getBoundingClientRect(), row = document.querySelector('.ansrow[data-for="m1#0-1"]').getBoundingClientRect();
  const gx = gap.left + 30, gy = (gap.bottom + row.top) / 2, gel = document.elementFromPoint(gx, gy) || B(1);
  ev(gel, "pointerdown", gx, gy); ev(gel, "mousedown", gx, gy); ev(gel, "pointermove", gx, gy + 5);
  ev(gel, "pointerup", gx, gy + 5); ev(gel, "mouseup", gx, gy + 5); ev(gel, "click", gx, gy + 5);
  await later(400);
  o.gap = [T.board, T.how.slice(n)];
  // B: a click (in place) on a block inside the frame opens its own box; a paste there
  document.activeElement.blur(); await later(40);
  await away("mine B"); back();
  n = T.how.length;
  await click(B(1), 0);
  const own = box("m1#1");
  o.ownOpened = !!own && document.activeElement === own;
  if (own) await paste(own, "mine B");
  o.ownPaste = [T.board, T.how.slice(n), own ? own.value : null, notes()];
  // C: the live box (typed, copy written), left, a copy elsewhere, back, a paste into it
  document.activeElement.blur(); await later(40);
  T.board = T.wrote = ""; T.seq++;
  await click(B(3), 0);
  await type(box("m1#3"), "four");
  o.liveTyped = T.board;
  await away("mine C"); back();
  n = T.how.length;
  await click(box("m1#3"), 0);
  await paste(box("m1#3"), "mine C");
  o.livePaste = [T.board, T.how.slice(n), box("m1#3").value, notes(), say.textContent];
  // D: a picture copied elsewhere, pasted into a new box (no text on the clipboard: the panel reads it)
  document.activeElement.blur(); await later(40);
  await away("<picture>"); back();
  n = T.how.length;
  await click(B(4), 0);
  await paste(box("m1#4"), "");
  o.picturePaste = [T.board, T.how.slice(n), box("m1#4") ? box("m1#4").value : null, notes()];
  // E: a new reply drawn while away, then back, a click in the live box and a paste
  document.activeElement.blur(); await later(40);
  T.board = T.wrote = ""; T.seq++;
  await click(B(2), 0);
  await type(box("m1#2"), "three");
  o.eTyped = T.board;
  await away();
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}, {id: "m2", when: "10:05", text: "Eight."}],
    answers: Object.assign({}, saved, {"m1#2": {text: "three", passage: "Three."}}), selections: [], note: "", pins: []});
  await later(80);
  T.board = "mine E"; T.seq++; back();
  n = T.how.length;
  await click(box("m1#2"), 0);
  await paste(box("m1#2"), "mine E");
  o.redraw = [T.board, T.how.slice(n)];
  // F: the copy made as the window is left reaches the clipboard late, after the person's copy
  document.activeElement.blur(); await later(40);
  T.board = T.wrote = ""; T.seq++;
  await click(document.querySelector('#replies .reply[data-id="m2"] [data-n="0"]'), 0);
  const six = document.activeElement;
  await type(six, "six");
  o.fTyped = T.board;
  six.focus(); document.execCommand("insertText", false, "!");
  T.delay = 150;
  dispatchEvent(new Event("blur")); await later(20);
  T.board = "mine F"; T.seq++;
  await later(500);
  T.delay = 0;
  o.lateLeave = T.board;
  // G: typed, and copied elsewhere before the follow's 300 ms ran out
  back(); six.focus(); document.execCommand("insertText", false, "?"); await later(50);
  T.board = "mine G"; T.seq++;
  await later(500);
  o.followWaiting = T.board;
  // the main use still works: a new drag over blocks copies; type, leave, the copy follows with the answer
  document.activeElement.blur(); await later(40);
  T.board = "mine H"; T.seq++;
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4;
  const y0 = B(5).getBoundingClientRect().top + 4, y1 = B(6).getBoundingClientRect().top + 6;
  ev(body, "pointerdown", left, y0); ev(body, "mousedown", left, y0);
  for (let k = 1; k <= 5; k++) ev(body, "pointermove", left + 60 * k, y0 + (y1 - y0) * k / 5);
  ev(body, "pointerup", left + 300, y1); ev(body, "mouseup", left + 300, y1); ev(body, "click", left + 300, y1);
  await later(60);
  o.newArea = T.board;
  document.execCommand("insertText", false, "both"); await later(400);
  await away(); back();
  o.mainUse = T.board;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class CameBackPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(CAME_BACK_TEST, size="800,1100", budget=30000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_a_click_that_moves_a_few_pixels_in_the_frame_writes_nothing(self):
        # the proven path: the old code wrote the box's copy here (fresh), and the paste then brought it
        self.assertEqual(self.o["jitter"][0], "mine A", self.o["jitter"])

    def test_a_press_in_the_gap_above_the_frames_box_that_moves_writes_nothing(self):
        self.assertEqual(self.o["gap"][0], "mine A2", self.o["gap"])

    def test_the_paste_after_it_brings_the_persons_text_and_says_not_copied(self):
        board, how, value, notes, footer = self.o["jitterPaste"]
        self.assertEqual(board, "mine A")
        self.assertIn("mine A", value)
        self.assertIn(["Not copied", "BUTTON", "m1#0-1"], notes)
        self.assertIn("still holds what you copied", footer)

    def test_a_paste_into_a_block_box_opened_by_a_click_writes_nothing(self):
        self.assertTrue(self.o["ownOpened"])
        board, how, value, notes = self.o["ownPaste"]
        self.assertEqual((board, value), ("mine B", "mine B"), self.o["ownPaste"])
        self.assertIn(["Not copied", "BUTTON", "m1#1"], notes)

    def test_a_paste_into_the_live_box_writes_nothing(self):
        self.assertEqual(self.o["liveTyped"], "Four.|four")
        board, how, value, notes, footer = self.o["livePaste"]
        self.assertEqual(board, "mine C")
        self.assertEqual(value, "fourmine C")
        self.assertIn(["Not copied", "BUTTON", "m1#3"], notes)
        self.assertIn("still holds what you copied", footer)

    def test_a_picture_paste_writes_nothing(self):
        board, how, value, notes = self.o["picturePaste"]
        self.assertEqual(board, "<picture>", self.o["picturePaste"])
        self.assertIn("C:\\x\\shot.png", value)
        self.assertIn(["Not copied", "BUTTON", "m1#4"], notes)

    def test_a_redraw_while_away_then_a_paste_writes_nothing(self):
        self.assertEqual(self.o["eTyped"], "Three.|three")
        self.assertEqual(self.o["redraw"][0], "mine E", self.o["redraw"])

    def test_a_late_leave_copy_or_a_waiting_follow_never_covers_the_persons_copy(self):
        self.assertEqual(self.o["fTyped"], "Eight.|six")
        self.assertEqual(self.o["lateLeave"], "mine F")
        self.assertEqual(self.o["followWaiting"], "mine G")

    def test_the_main_use_is_untouched(self):
        self.assertEqual(self.o["newArea"], "Six.\n\nSeven.")
        self.assertEqual(self.o["mainUse"], "Six.\n\nSeven.|both")


# The person's own copy wins while the same area is worked on (the maintainer: typed in a box, Ctrl+C there, dragged a
# bigger area, Ctrl+V brought the quoted blocks): that release writes nothing over it, nor does typing in the new box.
# A new area (a drag elsewhere, a click opening a box, after a box was dismissed) copies over anything. T.board is a
# pretend clipboard with a sequence number; the stand-in refuses as the panel does (OwnCopy runs the panel's own code).
OWN_COPY_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = ""; T.seq = 1; T.wrote = ""; T.writes = [];
  T_API.clip_seq = () => Promise.resolve(T.seq);
  T_API.copy_area = (text, answers, expect, quick, since, fresh) => {
    const e = expect === undefined ? null : expect, s = since === undefined ? null : since;
    if ((s !== null && s !== T.seq) || (e !== null && e !== T.board) || (e === null && s === null && !fresh && T.board && T.board !== T.wrote))
      return Promise.resolve(null);
    T.board = T.wrote = [text, ...(answers || []).map(a => a.text)].join("|"); T.seq++; T.writes.push(T.board);
    return Promise.resolve(T.board);
  };
  const R = "One.\n\nTwo.\n\nThree.\n\nFour.\n\nFive.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4;
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" || type === "mouseup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect();
  const click = n => { const el = document.querySelector(`#replies [data-n="${n}"]`), x = B(n).left + 12, y = B(n).top + 6;
    ev(el, "pointerdown", x, y); ev(el, "mousedown", x, y); ev(el, "pointerup", x, y); ev(el, "mouseup", x, y); ev(el, "click", x, y); };
  const drag = async (a, b) => {
    const y0 = B(a).top + 4, y1 = B(b).top + 6;
    ev(body, "pointerdown", left, y0); ev(body, "mousedown", left, y0);
    for (let k = 1; k <= 5; k++) ev(body, "pointermove", left + 60 * k, y0 + (y1 - y0) * k / 5);
    ev(body, "pointerup", left + 300, y1); ev(body, "mouseup", left + 300, y1); ev(body, "click", left + 300, y1);
    await later(40);
  };
  const type = s => document.execCommand("insertText", false, s);
  const leave = async () => { dispatchEvent(new Event("blur")); await later(40); };
  const state = () => [T.board, T.writes.length, [...document.querySelectorAll(".cnote")].map(n => [n.textContent, n.parentElement.dataset.for])];
  const say = document.getElementById("say"), o = {};
  click(0); await later(20); type("yes"); await later(400);
  o.typed = state();
  T.board = "yes"; T.seq++;  // Ctrl+C in that box
  await drag(0, 2);  // a bigger area
  o.extended = [...state(), say.textContent];
  type("more"); await later(400); await leave();
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  await later(40);
  o.newBox = state();
  await drag(1, 2);  // shrunk: still that area
  o.shrunk = state();
  const mine = t => { T.board = t; T.seq++; };
  const leaveBox = async () => { if (document.activeElement) document.activeElement.blur(); await later(40); };
  await leaveBox();
  await drag(3, 4);  // a fresh drag elsewhere, over the person's copy
  o.fresh = state();
  mine("mine 2");
  await drag(3, 4);  // exactly the same blocks again, its empty box closed by the press itself: copied again
  o.sameEmpty = state();
  await leaveBox();
  document.getElementById("replies").click(); await later(20);
  const esc = async () => { document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true})); await later(40); };
  reply.show({sid: "s2", name: "y", replies: [{id: "m2", when: "10:01", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  await drag(0, 1);
  o.first = state()[0];
  mine("mine 3");
  await leaveBox();
  await drag(3, 4);
  o.second = state()[0];
  await esc();  // its empty box closed
  mine("mine 4");
  await drag(3, 4);
  o.closed = state()[0];
  await leaveBox();
  mine("mine 5");
  click(2); await later(20);
  o.clicked = T.board;
  type("ok"); await later(400);
  o.clickTyped = state()[0];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class OwnCopyPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(OWN_COPY_TEST, budget=9000)

    def test_a_bigger_area_leaves_the_persons_copy_and_says_so(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["typed"][:2], ["One.|yes", 1])
        board, writes, notes, footer = self.o["extended"]
        self.assertEqual((board, writes, notes), ("yes", 1, [["Not copied", "m1#0-2"]]))
        self.assertEqual(footer, "Not copied: the clipboard still holds what you copied.")

    def test_typing_in_the_new_box_writes_nothing_either(self):
        self.assertEqual(self.o["newBox"], ["yes", 1, [["Not copied", "m1#0-2"]]])
        self.assertEqual(self.o["shrunk"][:2], ["yes", 1])

    def test_a_fresh_drag_copies_over_the_persons_copy(self):
        self.assertEqual(self.o["fresh"][:2], ["Four.\n\nFive.", 2])

    def test_exactly_the_same_blocks_again_are_copied_over_the_persons_copy(self):
        self.assertEqual(self.o["sameEmpty"], ["Four.\n\nFive.", 3, []])

    def test_two_areas_one_after_the_other_both_copy(self):
        self.assertEqual((self.o["first"], self.o["second"]), ("One.\n\nTwo.", "Four.\n\nFive."))

    def test_a_closed_area_dragged_again_is_a_new_one(self):
        self.assertEqual(self.o["closed"], "Four.\n\nFive.")

    def test_a_click_opened_box_writes_on_its_first_change(self):
        self.assertEqual((self.o["clicked"], self.o["clickTyped"]), ("mine 5", "Three.|ok"))


# "Not copied" is a button (the maintainer: a picture copied after the first key left the red label there for good):
# pressed, by pointer or keyboard, it writes the blocks and the answer over anything and says "Copied". The same blocks
# dragged again copy too; grown, shrunk or moved, the person's copy stays. T.board is a pretend clipboard.
NOT_COPIED_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  T.board = ""; T.seq = 1; T.wrote = ""; T.busy = false;
  T_API.clip_seq = () => Promise.resolve(T.seq);
  T_API.copy_area = (text, answers, expect, quick, since, fresh) => {
    const e = expect === undefined ? null : expect, s = since === undefined ? null : since;
    if (T.busy) return Promise.resolve(false);
    if ((s !== null && s !== T.seq) || (e !== null && e !== T.board) || (e === null && s === null && !fresh && T.board && T.board !== T.wrote))
      return Promise.resolve(null);
    T.board = T.wrote = [text, ...(answers || []).map(a => a.text)].join("|"); T.seq++;
    return Promise.resolve(T.board);
  };
  const R = "One.\n\nTwo.\n\nThree.\n\nFour.\n\nFive.";
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const body = document.getElementById("body"), left = body.getBoundingClientRect().left + 4;
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" || type === "mouseup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: type.startsWith("pointer") ? 0 : 1}));
  const B = n => document.querySelector(`#replies [data-n="${n}"]`).getBoundingClientRect();
  const drag = async (a, b) => {
    const y0 = B(a).top + 4, y1 = B(b).top + 6;
    ev(body, "pointerdown", left, y0); ev(body, "mousedown", left, y0);
    for (let k = 1; k <= 5; k++) ev(body, "pointermove", left + 60 * k, y0 + (y1 - y0) * k / 5);
    ev(body, "pointerup", left + 300, y1); ev(body, "mouseup", left + 300, y1); ev(body, "click", left + 300, y1);
    await later(40);
  };
  const type = s => document.execCommand("insertText", false, s);
  const picture = () => { T.board = "<picture>"; T.seq++; };
  const label = () => document.querySelector(".cnote");
  const notes = () => [...document.querySelectorAll(".cnote")].map(n => n.textContent);
  const press = async () => {  // as a pointer does it; answers whether the press left the keyboard alone
    const n = label(), q = n.getBoundingClientRect(), x = q.left + q.width / 2, y = q.top + q.height / 2;
    const hit = document.elementFromPoint(x, y) === n;
    ev(n, "pointerdown", x, y);
    const kept = !n.dispatchEvent(new MouseEvent("mousedown", {bubbles: true, cancelable: true}));
    ev(n, "pointerup", x, y); ev(n, "mouseup", x, y); ev(n, "click", x, y);
    await later(40);
    return [hit, kept];
  };
  const say = document.getElementById("say"), o = {};
  await drag(0, 1);
  const box = document.activeElement;
  type("yes"); await later(400);
  picture(); type("!"); await later(400);
  const n = label();
  o.refused = [T.board, notes(), n.tagName, n.type, n.dataset.tip, n.tabIndex, getComputedStyle(n).cursor, getComputedStyle(n).pointerEvents];
  o.press = await press();
  o.pressed = [T.board, notes(), label().tagName, say.textContent, document.activeElement === box];
  type("?"); await later(400);
  o.follows = T.board;
  picture(); type("."); await later(400);
  T.busy = true; await press();
  o.busy = [T.board, notes(), say.textContent];
  T.busy = false;
  // by keyboard: Tab from the box reaches it, a press (Enter and Space make a click) copies and goes back to the box
  box.dispatchEvent(new KeyboardEvent("keydown", {key: "Tab", code: "Tab", bubbles: true, cancelable: true}));
  o.tabbed = document.activeElement === label();
  label().click(); await later(40);
  o.keyed = [T.board, notes(), document.activeElement === box];
  // the same blocks again
  picture();
  await drag(0, 1);
  o.same = [T.board, notes()];
  picture(); await drag(0, 2); o.grown = [T.board, notes()];
  picture(); await drag(1, 2); o.shrunk = [T.board, notes()];
  document.activeElement.blur(); await later(40);
  await drag(3, 4);  // a new area
  picture(); await drag(3, 4); o.sameEmpty = T.board;
  picture(); await drag(2, 3); o.moved = [T.board, notes()];
  // an empty box left for its button by keyboard stays
  const t = document.activeElement;
  label().focus(); await later(40);
  o.emptyKept = [t.isConnected, !!label()];
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class NotCopiedPage(unittest.TestCase):
    o = None
    TIP = "Copy this answer now, replacing what is on the clipboard"

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(NOT_COPIED_TEST, budget=12000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_label_is_a_button_with_its_tooltip(self):
        self.assertEqual(self.o["refused"], ["<picture>", ["Not copied"], "BUTTON", "button", self.TIP, 0, "pointer", "auto"])

    def test_pressed_it_copies_over_the_picture_says_copied_and_keeps_the_keyboard(self):
        self.assertEqual(self.o["press"], [True, True])
        self.assertEqual(self.o["pressed"], ["One.\n\nTwo.|yes!", ["Copied"], "SPAN", "", True])
        self.assertEqual(self.o["follows"], "One.\n\nTwo.|yes!?")

    def test_a_write_that_fails_says_try_again(self):
        self.assertEqual(self.o["busy"], ["<picture>", ["Not copied"], "Not copied. Try again."])

    def test_the_keyboard_reaches_it(self):
        self.assertTrue(self.o["tabbed"])
        self.assertEqual(self.o["keyed"], ["One.\n\nTwo.|yes!?.", ["Copied"], True])
        self.assertEqual(self.o["emptyKept"], [True, True])

    def test_exactly_the_same_blocks_again_are_copied(self):
        self.assertEqual(self.o["same"], ["One.\n\nTwo.|yes!?.", []])
        self.assertEqual(self.o["sameEmpty"], "Four.\n\nFive.")

    def test_grown_shrunk_or_moved_the_persons_copy_stays(self):
        for k in ("grown", "shrunk", "moved"):
            self.assertEqual(self.o[k], ["<picture>", ["Not copied"]], k)


class OwnCopy(unittest.TestCase):
    """The panel's copy_area and the one clipboard writer against a stand-in clipboard with a sequence number."""

    def setUp(self):
        import ctypes, functools, types
        c = self.clip = {"text": None, "picture": False, "seq": 1, "writes": 0}
        mem = {}

        def alloc(flags, size):
            buf = ctypes.create_string_buffer(size)
            mem[ctypes.addressof(buf)] = buf
            return ctypes.addressof(buf)

        def empty():
            c.update(text=None, picture=False)
            return 1

        def put(fmt, h):
            c.update(text=ctypes.wstring_at(h), seq=c["seq"] + 1, writes=c["writes"] + 1)
            return h

        def get(fmt):
            if c["text"] is None:
                return None
            data = (c["text"] + "\0").encode("utf-16-le")
            h = alloc(0, len(data))
            ctypes.memmove(h, data, len(data))
            return h

        def fn(f):  # a function that takes argtypes and restype, as a DLL's does
            return lambda *a: f(*a)
        user = types.SimpleNamespace(
            OpenClipboard=fn(lambda h: 1), CloseClipboard=fn(lambda: 1), EmptyClipboard=fn(empty),
            SetClipboardData=fn(put), GetClipboardData=fn(get), GetClipboardSequenceNumber=fn(lambda: c["seq"]),
            CountClipboardFormats=fn(lambda: int(c["text"] is not None) + int(c["picture"])),
            IsClipboardFormatAvailable=fn(lambda f: int(c["picture"])), RegisterClipboardFormatW=fn(lambda n: 49000))
        kernel = types.SimpleNamespace(
            GlobalAlloc=fn(alloc), GlobalLock=fn(lambda h: h), GlobalUnlock=fn(lambda h: 1), GlobalFree=fn(lambda h: None),
            GlobalSize=fn(lambda h: len(mem[h])))
        ac = AreaCopy()
        a, _, mod = ac.api()
        mod.set_clipboard_text = staticmethod(functools.partial(ar.set_clipboard_text, user32=user, kernel32=kernel))
        a.clip_seq = lambda: c["seq"]  # the stand-in's number, never the PC's clipboard
        self.api, self.logged = a, ac.logged
        was, ar.VERIFY_AFTER = ar.VERIFY_AFTER, 0
        self.addCleanup(setattr, ar, "VERIFY_AFTER", was)

    def person(self, text, picture=False):
        self.clip.update(text=text, picture=picture, seq=self.clip["seq"] + 1)

    def test_each_copy_and_paste_writes_one_short_line_and_never_the_text(self):
        # reply-clip.log (asked 2026-12-29): the page's path, the outcome, the sequence numbers and the lengths
        self.person("mine secret")
        self.assertIsNone(self.api.copy_area("Block text", [], None, False, None, False, "release-same"))
        self.assertEqual(self.api.copy_area("Block text", [], None, False, None, True, "release-new"), "Block text")
        self.person("mine again")
        self.assertIsNone(self.api.copy_area("Block text 2", [], "Block text", True, None, False, "leave"))
        self.assertIsNone(self.api.copy_area("Block text 2", [], None, False, 3, False, "follow-first"))
        self.api.clip_log("paste-new")
        lines = [line for path, line in self.logged]
        self.assertEqual({path for path, _ in self.logged}, {"reply-clip.log"})
        self.assertEqual(lines, ["copy release-same last seq 2>2 len 10 expect - since -",
                                 "copy release-new wrote seq 2>3 len 10 expect - since -",
                                 "copy leave expect seq 4>4 len 12 expect 10 since -",
                                 "copy follow-first since seq 4>4 len 12 expect - since 3",
                                 "page paste-new seq 4"])
        self.assertFalse([line for line in lines if "mine" in line or "Block" in line])

    def test_a_new_areas_release_writes_over_anything(self):
        for text, picture in (("mine", False), (None, True)):
            self.person(text, picture)
            self.assertEqual(self.api.copy_area("C", [], None, False, None, True), "C")
            self.assertEqual((self.clip["text"], self.clip["picture"]), ("C", False))

    def test_the_same_areas_release_never_replaces_what_the_person_copied(self):
        self.assertEqual(self.api.copy_area("A"), "A")  # an empty clipboard: nothing to lose
        self.assertEqual(self.api.copy_area("B"), "B")  # over its own copy
        for text, picture in (("mine", False), (None, True), ("B", True)):
            self.person(text, picture)
            self.assertIsNone(self.api.copy_area("C"))
            self.assertEqual((self.clip["text"], self.clip["writes"]), (text, 2))

    def test_neither_does_the_follow_or_a_typed_box(self):
        self.assertEqual(self.api.copy_area("A"), "A")
        first_key = self.clip["seq"]
        self.person("mine")
        self.assertIsNone(self.api.copy_area("A more", [], "A"))  # typing, Enter, a chip
        self.assertIsNone(self.api.copy_area("A more", [], "A", True))  # the window left
        self.assertIsNone(self.api.copy_area("D", [], None, False, first_key))
        self.assertEqual((self.clip["text"], self.clip["writes"]), ("mine", 1))

    def test_a_box_first_typed_in_after_the_copy_still_writes(self):
        self.person("mine")
        self.assertEqual(self.api.copy_area("D", [], None, False, self.clip["seq"]), "D")
        self.assertEqual(self.api.copy_area("E"), "E")


# Live dictation in the real page (headless Edge, the panel's voice() a stand-in, keys dispatched to the page, never to
# a window): the dim words stand where the final text goes, the placeholder is not drawn under them, in an empty box, a
# box with text before the caret, a long take that wraps, an area's box; Esc cancels a take (held or transcribing), and
# outside a take asks once, clears on a second press within ESC_MS (Ctrl+Z brings it back), leaves an empty box.
ESC_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error("none"), {name: "NotFoundError"}));
  let script = null;
  T.voice = []; T.drafts = [];
  T_API.voice = (step, why) => {
    T.voice.push(why ? step + ":" + why : step);
    if (step === "hold") return Promise.resolve({ok: true});
    if (step === "read") return Promise.resolve(script.released ? {phase: "transcribing", text: script.text}
      : {phase: "listening", text: script.text});
    if (step === "release") { script.released = true; return Promise.resolve({ok: true}); }
    return Promise.resolve({ok: true});
  };
  T_API.dictation = () => Promise.resolve({up: true});
  T_API.draft = (sid, key, passage, text) => { T.drafts.push([key, text]); return Promise.resolve(null); };
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "First paragraph.\n\nSecond paragraph.\n\nThird."}],
    answers: {}, selections: [], note: "", pins: [], quick: ["I approve"]});
  await later(50);
  const sp = (t, type, repeat) => t.dispatchEvent(new KeyboardEvent(type, {code: "Space", key: " ", repeat, bubbles: true, cancelable: true}));
  const esc = t => t.dispatchEvent(new KeyboardEvent("keydown", {code: "Escape", key: "Escape", bubbles: true, cancelable: true}));
  const key = (t, k) => t.dispatchEvent(new KeyboardEvent("keydown", {code: "Key" + k.toUpperCase(), key: k, bubbles: true, cancelable: true}));
  const line = t => { const l = t.parentElement && t.parentElement.querySelector(".vline"); return l ? l.textContent : ""; };
  const look = t => {  // what the box draws: the placeholder's colour, the dim copy over it, both in one place
    const g = t.parentElement.querySelector(".ghost"), tr = t.getBoundingClientRect(), q = t.parentElement.querySelector(".quick");
    const gr = g && g.getBoundingClientRect(), px = (el, k) => parseFloat(getComputedStyle(el)[k]);
    return {ph: getComputedStyle(t, "::before").color, text: getComputedStyle(t).color,
      ghost: g ? g.textContent.replace("​", "") : null, tail: g ? g.querySelector(".tail").textContent : null,
      same: !!g && Math.abs(gr.left - tr.left) < 0.5 && Math.abs(gr.top - tr.top) < 0.5 && Math.abs(gr.width - tr.width) < 0.5
        && px(g, "paddingLeft") === px(t, "paddingLeft") && px(g, "paddingRight") === px(t, "paddingRight"),
      fits: !g || tr.height >= gr.height - 0.5, chips: !!q && getComputedStyle(q).display !== "none"};
  };
  async function hold(t, text) {  // Space pressed and held until listening; not let go
    script = {text, released: false};
    t.focus();
    sp(t, "keydown", false);
    await later(20);
    for (let i = 0; i < 5; i++) { sp(t, "keydown", true); await later(30); }
    await later(400);
  }
  const box = n => { document.querySelectorAll("#replies .para")[n].click(); return document.activeElement; };
  const voice = () => T.voice.filter(v => v !== "read");
  const o = {};
  // 1. an empty box: the placeholder goes, the words stand at its start
  let t = box(0);
  o.emptyBefore = look(t);
  await hold(t, "de göremedim hiçbir yerde");
  o.empty = Object.assign(look(t), {line: line(t), value: t.value});
  // Esc while listening: the take goes, the hidden prompt is dropped, nothing goes in
  T.voice.length = 0;
  esc(t);
  await later(300);
  o.cancel = {value: t.value, line: line(t), ghost: !!t.parentElement.querySelector(".ghost"), voice: voice(),
    focus: document.activeElement === t, ph: getComputedStyle(t, "::before").color, rec: !!rec, busy: busy.size};
  sp(t, "keyup", false);  // the Space let go after Esc: nothing happens
  await later(300);
  o.afterKeyup = {value: t.value, line: line(t), voice: voice()};
  // 2. a box with text before the caret
  t.value = "Önce yazı"; t.dispatchEvent(new Event("input", {bubbles: true}));
  t.setSelectionRange(t.value.length, t.value.length);
  await hold(t, "sonra dikte");
  o.text = look(t);
  // Esc while transcribing (Space let go): the take goes, the box keeps what was there
  sp(t, "keyup", false);
  await later(200);
  o.transcribing = line(t);
  T.voice.length = 0;
  esc(t);
  await later(300);
  o.cancelBusy = {value: t.value, line: line(t), voice: voice(), busy: busy.size};
  // 3. a long take wraps like the box's own text and grows the box
  t.value = ""; t.dispatchEvent(new Event("input", {bubbles: true}));
  const h0 = t.getBoundingClientRect().height;
  await hold(t, Array.from({length: 40}, (_, i) => "kelime" + i).join(" "));
  o.long = Object.assign(look(t), {grew: t.getBoundingClientRect().height > h0 * 2});
  // words committed meanwhile (Voice to Text commits while held) go too: the box is as the take found it
  rec.said = "committed words";
  putDictation(t, "committed words");
  o.committed = t.value;
  esc(t);
  await later(300);
  o.cancelCommitted = {value: t.value, h: Math.round(t.getBoundingClientRect().height), h0: Math.round(h0)};
  sp(t, "keyup", false);
  await later(100);
  // 4. Esc at "Keep holding…": the press's space goes, the hold is dropped
  t.value = "abc"; t.dispatchEvent(new Event("input", {bubbles: true}));
  t.setSelectionRange(3, 3);
  T.voice.length = 0;
  script = {text: ""};
  sp(t, "keydown", false);
  await later(20);
  sp(t, "keydown", true);
  await later(50);
  o.warmLine = line(t);
  esc(t);
  await later(100);
  sp(t, "keyup", false);
  await later(100);
  o.warm = {value: t.value, line: line(t), voice: T.voice.slice()};
  // 5. not dictating, text in the box: the first Esc asks, the second clears; the box keeps the keyboard
  T.drafts.length = 0;
  esc(t);
  await later(50);
  o.first = {value: t.value, line: line(t), focus: document.activeElement === t};
  esc(t);
  await later(400);
  o.second = {value: t.value, line: line(t), focus: document.activeElement === t, drafts: T.drafts.slice(),
    chips: getComputedStyle(t.parentElement.querySelector(".quick")).display !== "none"};
  document.execCommand("undo");
  await later(50);
  o.undo = t.value;
  // the hint goes after ESC_MS, and the Esc after it asks again
  esc(t);
  await later(ESC_MS + 200);
  o.expired = line(t);
  esc(t);
  await later(50);
  o.again = {value: t.value, line: line(t)};
  // another key between two Escs: the second asks again
  key(t, "x");
  esc(t);
  await later(50);
  o.between = {value: t.value, line: line(t)};
  // Enter still keeps the text and leaves the box
  t.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", code: "Enter", bubbles: true, cancelable: true}));
  await later(50);
  o.enter = {value: t.value, focus: document.activeElement === t, open: t.isConnected};
  // 6. an empty box: Esc leaves it and it closes
  const t2 = box(1);
  esc(t2);
  await later(50);
  o.leave = {open: t2.isConnected, focus: document.activeElement === document.body};
  // 7. an area's box: the same, the placeholder gone under the words
  const ta = openAreaBox(areaKey("m1", 1, 2), "", true);
  ta.focus();
  await hold(ta, "alanın cevabı");
  o.area = look(ta);
  esc(ta);
  await later(300);
  o.areaCancel = {value: ta.value, line: line(ta)};
  sp(ta, "keyup", false);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class EscAndLiveWords(unittest.TestCase):
    o = None
    CLEAR = "rgba(0, 0, 0, 0)"

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(ESC_TEST, budget=30000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_placeholder_shows_in_an_empty_box_and_goes_while_words_arrive(self):
        self.assertNotEqual(self.o["emptyBefore"]["ph"], self.CLEAR)
        e = self.o["empty"]
        self.assertEqual(e["ph"], self.CLEAR)
        self.assertEqual(e["text"], self.CLEAR)  # the box's own text is clear; the copy draws it
        self.assertEqual((e["ghost"], e["tail"]), ("de göremedim hiçbir yerde", "de göremedim hiçbir yerde"))
        self.assertTrue(e["same"])
        self.assertFalse(e["chips"])  # the quick answer hides while dictating
        self.assertEqual(e["value"], "")
        self.assertEqual(e["line"], "Listening… release Space to stop.")

    def test_words_follow_the_text_before_the_caret(self):
        t = self.o["text"]
        self.assertEqual((t["ghost"], t["tail"]), ("Önce yazı sonra dikte", " sonra dikte"))
        self.assertTrue(t["same"])

    def test_a_long_take_wraps_and_grows_the_box(self):
        l = self.o["long"]
        self.assertTrue(l["same"])
        self.assertTrue(l["fits"])
        self.assertTrue(l["grew"])

    def test_an_area_box_draws_the_words_the_same_way(self):
        a = self.o["area"]
        self.assertEqual(a["ph"], self.CLEAR)
        self.assertEqual(a["tail"], "alanın cevabı")
        self.assertTrue(a["same"])
        self.assertEqual(self.o["areaCancel"], {"value": "", "line": ""})

    def test_esc_while_listening_cancels_the_take(self):
        c = self.o["cancel"]
        self.assertEqual((c["value"], c["line"], c["ghost"], c["rec"], c["busy"]), ("", "", False, False, 0))
        self.assertEqual(c["voice"], ["drop:cancelled with Esc"])
        self.assertTrue(c["focus"])
        self.assertNotEqual(c["ph"], self.CLEAR)  # the placeholder is back
        self.assertEqual(self.o["afterKeyup"], {"value": "", "line": "", "voice": ["drop:cancelled with Esc"]})

    def test_esc_while_transcribing_cancels_and_keeps_the_text_before(self):
        self.assertEqual(self.o["transcribing"], "Transcribing…")
        c = self.o["cancelBusy"]
        self.assertEqual((c["value"], c["line"], c["busy"]), ("Önce yazı", "", 0))
        self.assertEqual(c["voice"], ["drop:cancelled with Esc"])

    def test_esc_takes_committed_words_out_again(self):
        self.assertEqual(self.o["committed"], "committed words")
        c = self.o["cancelCommitted"]
        self.assertEqual(c["value"], "")
        self.assertEqual(c["h"], c["h0"])

    def test_esc_at_keep_holding_takes_the_space_out_and_drops_the_hold(self):
        self.assertEqual(self.o["warmLine"], "Keep holding…")
        w = self.o["warm"]
        self.assertEqual((w["value"], w["line"]), ("abc", ""))
        self.assertEqual(w["voice"], ["hold", "drop:let go before listening"])

    def test_first_esc_asks_second_clears_and_ctrl_z_brings_it_back(self):
        self.assertEqual(self.o["first"], {"value": "abc", "line": "Press Esc again to clear", "focus": True})
        s = self.o["second"]
        self.assertEqual((s["value"], s["line"], s["focus"], s["chips"]), ("", "", True, True))
        self.assertEqual(s["drafts"], [["m1#0", ""]])  # the draft goes, as an emptied answer's
        self.assertEqual(self.o["undo"], "abc")

    def test_the_hint_lasts_esc_ms_and_another_key_starts_over(self):
        self.assertEqual(self.o["expired"], "")
        self.assertEqual(self.o["again"], {"value": "abc", "line": "Press Esc again to clear"})
        self.assertEqual(self.o["between"], {"value": "abc", "line": "Press Esc again to clear"})

    def test_enter_keeps_the_text_and_leaves(self):
        self.assertEqual(self.o["enter"], {"value": "abc", "focus": False, "open": True})

    def test_esc_in_an_empty_box_leaves_and_closes_it(self):
        self.assertEqual(self.o["leave"], {"open": False, "focus": True})


# ---------- pictures and files in an answer box (asked 2026-11-26) ----------
class FilesRules(unittest.TestCase):
    """What an answer's pictures and files become in the text sent, the drafts that keep them, what a paste takes from
    the clipboard, and the sweep of the pictures saved for it. Everything in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="claude-plus-test-reply-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def png(self, name, colour=(200, 30, 30)):
        from PIL import Image
        path = os.path.join(self.dir, name)
        Image.new("RGB", (8, 6), colour).save(path)
        return path

    def test_files_of_keeps_strings_in_order_each_once(self):
        self.assertEqual(ar.files_of([r"C:\a.png", {"path": r"C:\b.txt"}, r"C:\a.png", "", None, 3]),
                         [r"C:\a.png", r"C:\b.txt", "3"])
        self.assertEqual(ar.files_of("C:\\a.png"), [])
        self.assertEqual(len(ar.files_of(["C:\\%d.png" % k for k in range(30)])), ar.FILES_MAX)

    def test_kind_follows_what_claude_code_attaches(self):
        self.assertEqual([ar.file_kind(p) for p in ("a.PNG", "b.jpeg", "c.jpg", "d.gif", "e.webp", "f.bmp", "g.txt", "C:\\dir")],
                         ["image", "image", "image", "image", "image", "file", "file", "file"])

    def test_each_picture_and_file_stands_as_its_number_where_it_was_pasted(self):
        num = ar.numbers()
        a = ar.with_files("Looks like \ue000C:\\s\\one.png\ue001 and \ue000C:\\s\\notes.txt\ue001 here", None, num)
        b = ar.with_files("\ue000C:\\s\\two shot.jpg\ue001 then \ue000C:\\s\\one.png\ue001", None, num)
        self.assertEqual(a, "Looks like [Image 1] and [File 1] here\n[Image 1: C:\\s\\one.png]\n[File 1: C:\\s\\notes.txt]")
        # numbered per kind through everything sent at once; the same picture keeps its number
        self.assertEqual(b, "[Image 2] then [Image 1]\n[Image 2: C:\\s\\two shot.jpg]\n[Image 1: C:\\s\\one.png]")
        self.assertEqual(ar.image_tail("TEXT", num), 'TEXT\n\nC:\\s\\one.png\n"C:\\s\\two shot.jpg"')
        self.assertEqual(ar.image_tail("TEXT", ar.numbers()), "TEXT")
        self.assertEqual(ar.image_tail("", num), "")
        self.assertEqual(ar.with_files("only text", [], ar.numbers()), "only text")
        self.assertEqual(ar.with_files("twice \ue000C:\\a.png\ue001 and \ue000C:\\a.png\ue001", None, ar.numbers()),
                         "twice [Image 1] and [Image 1]\n[Image 1: C:\\a.png]")

    def test_an_older_drafts_list_goes_to_the_end_of_its_text(self):
        self.assertEqual(ar.with_legacy("old text ", [r"C:\s\one.png", r"C:\s\b.txt"]), "old text \ue000C:\\s\\one.png\ue001 \ue000C:\\s\\b.txt\ue001")
        self.assertEqual(ar.with_legacy("", [r"C:\s\one.png"]), "\ue000C:\\s\\one.png\ue001")
        self.assertEqual(ar.with_legacy("x \ue000C:\\a.png\ue001", [r"C:\a.png"]), "x \ue000C:\\a.png\ue001")  # already in it
        self.assertEqual(ar.with_files("old text", [r"C:\s\one.png"], ar.numbers()), "old text [Image 1]\n[Image 1: C:\\s\\one.png]")
        self.assertEqual(ar.tokens("a \ue000C:\\x.png\ue001 b \ue000C:\\y.txt\ue001"), ["C:\\x.png", "C:\\y.txt"])

    def test_a_picture_alone_is_an_answer_and_goes_inside_the_reply(self):
        num = ar.numbers()
        rows = [(2, "Second paragraph.", ar.with_files("\ue000C:\\s\\one.png\ue001", None, num))]
        text = ar.image_tail(ar.format_answered_replies([("First.\n\nSecond paragraph.", "09:05", rows)]), num)
        self.assertEqual(text.split("\n")[2:], ["> First.", ">", "> Second paragraph.", "",
                                                'My answer to "Second paragraph.": [Image 1]', "[Image 1: C:\\s\\one.png]", "",
                                                "C:\\s\\one.png"])

    def test_drafts_keep_the_files_and_an_answer_of_files_alone(self):
        f = os.path.join(self.dir, "d", "reply-drafts.json")
        d = ar.Drafts(f)
        self.assertTrue(d.put("A", "m1#0", "P", "", [r"C:\s\one.png"], now=5))
        self.assertFalse(d.put("A", "m1#0", "P", "", [r"C:\s\one.png"], now=6))  # unchanged
        self.assertTrue(d.put("A", "m1#0", "P", "", [r"C:\s\one.png", r"C:\s\b.txt"], now=7))
        self.assertEqual(ar.Drafts(f).get("A"), {"m1#0": {"text": "", "passage": "P", "at": 7, "files": [r"C:\s\one.png", r"C:\s\b.txt"]}})
        self.assertTrue(d.put("A", "m1#0", "P", "text", [], now=8))  # the files taken out: the key goes from the answer
        self.assertNotIn("files", ar.Drafts(f).get("A")["m1#0"])
        self.assertTrue(d.put("A", "m1#0", "P", "", None, now=9))  # nothing left: gone
        self.assertEqual(ar.Drafts(f).data, {})

    def test_a_paste_takes_copied_files_or_saves_the_picture(self):
        shot, txt = self.png("shot.png"), os.path.join(self.dir, "notes.txt")
        open(txt, "w").close()
        gone = os.path.join(self.dir, "gone.png")
        self.assertEqual(ar.clip_files("any", grab=lambda: [shot, txt, gone], folder=self.dir), {"files": [shot, txt]})
        self.assertEqual(ar.clip_files("image", grab=lambda: [shot, txt], folder=self.dir), {"files": [shot]})
        self.assertIn("note", ar.clip_files("image", grab=lambda: [txt], folder=self.dir))
        from PIL import Image
        out = ar.clip_files("image", grab=lambda: Image.new("RGB", (5, 4), (0, 0, 255)), folder=os.path.join(self.dir, "saved"))
        self.assertEqual(len(out["files"]), 1)
        saved = out["files"][0]
        self.assertTrue(saved.endswith(".png") and os.path.dirname(saved) == os.path.join(self.dir, "saved"))
        with Image.open(saved) as im:
            self.assertEqual((im.size, im.getpixel((0, 0))[:3]), ((5, 4), (0, 0, 255)))
        self.assertEqual(ar.clip_files("any", grab=lambda: None, folder=self.dir),
                         {"note": "Nothing to paste: no text, picture or file on the clipboard."})
        self.assertEqual(ar.clip_files("image", grab=lambda: 1 / 0, folder=self.dir), {"note": "No picture on the clipboard."})

    def test_two_pictures_saved_in_one_millisecond_never_share_a_file(self):
        from PIL import Image
        a = ar.save_picture(Image.new("RGB", (2, 2)), self.dir, now=100.5)
        b = ar.save_picture(Image.new("RGB", (2, 2)), self.dir, now=100.5)
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.exists(a) and os.path.exists(b))

    def test_a_dropped_picture_with_no_file_is_saved_from_its_data(self):
        import base64
        with open(self.png("x.png"), "rb") as f:
            url = "data:image/png;base64," + base64.b64encode(f.read()).decode()
        out = ar.picture_from_data(url, os.path.join(self.dir, "saved"))
        self.assertTrue(os.path.exists(out["files"][0]))
        self.assertIn("note", ar.picture_from_data("data:text/plain;base64,aGk=", self.dir))
        self.assertIn("note", ar.picture_from_data("data:image/png;base64,bm90IGEgcGljdHVyZQ==", self.dir))

    def test_the_sweep_takes_only_old_pictures_no_answer_holds(self):
        folder = os.path.join(self.dir, "files")
        os.makedirs(folder)
        held, old, new = (os.path.join(folder, n) for n in ("held.png", "old.png", "new.png"))
        for q in (held, old, new):
            open(q, "w").close()
        now = time.time()
        for q in (held, old):
            os.utime(q, (now - 2 * ar.FILE_KEEP, now - 2 * ar.FILE_KEEP))
        inline = os.path.join(folder, "inline.png")
        open(inline, "w").close()
        os.utime(inline, (now - 2 * ar.FILE_KEEP, now - 2 * ar.FILE_KEEP))
        data = {"A": {"m1#0": {"text": "", "passage": "", "files": [held]},
                      "m1#1": {"text": "see \ue000%s\ue001" % inline, "passage": ""}}, "B": {"x#1": "not a dict"}}
        self.assertEqual(ar.sweep_files(data, folder, now), 1)
        self.assertEqual(sorted(os.listdir(folder)), ["held.png", "inline.png", "new.png"])
        # a held picture's time is renewed, so once taken out of its box it is kept FILE_KEEP more (undo, the session)
        self.assertAlmostEqual(os.path.getmtime(inline), now, delta=2)
        self.assertEqual(ar.sweep_files({}, folder, now + ar.FILE_KEEP - 60), 0)
        self.assertEqual(ar.sweep_files({}, folder, now + ar.FILE_KEEP + 60), 3)
        self.assertEqual(ar.sweep_files({}, os.path.join(self.dir, "none"), now), 0)  # no folder yet

    def test_the_panel_sends_the_files_and_attaches_the_pictures(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", "Intro.\n\nSecond?", None)
        answers = [{"key": "m1#0", "passage": "Intro.", "text": "like \ue000C:\\s\\a.png\ue001 this", "files": [r"C:\s\a.png"], "line": 0},
                   {"key": "m1#2", "passage": "Second?", "text": "\ue000C:\\s\\b.txt\ue001", "files": [r"C:\s\b.txt"], "line": 2}]
        text = p.reply_text("s1", answers)
        self.assertEqual(text.split("\n")[2:], ["> Intro.", "", 'My answer to "Intro.": like [Image 1] this', "[Image 1: C:\\s\\a.png]", "",
                                                "> Second?", "", 'My answer to "Second?": [File 1]', "[File 1: C:\\s\\b.txt]", "",
                                                "C:\\s\\a.png"])

    def test_the_areas_copy_carries_the_files_too(self):
        import types
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReplyApi")
        fn = next(n for n in api.body if isinstance(n, ast.FunctionDef) and n.name == "copy_area")
        ns = {"append_log": lambda *a: None, "CLIP_LOG": "", "re": re}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        got = []
        mod = types.SimpleNamespace(area_copy=ar.area_copy, area_size=ar.area_size, span_of=ar.span_of, with_files=ar.with_files, numbers=ar.numbers,
                                    image_tail=ar.image_tail, set_clipboard_text=lambda t, e=None, quick=False, since=None, last=None, why=None: got.append(t) or 3)
        me = types.SimpleNamespace(_p=types.SimpleNamespace(reply_mod=mod), clip_seq=lambda: 1)
        self.assertEqual(ns["copy_area"](me, "1. a\n2. b", [{"key": "m1#1-2", "passage": "1. a\n2. b", "text": "this \ue000C:\\s\\a.png\ue001", "files": [r"C:\s\a.png"], "line": 1}]), got[0])
        self.assertEqual(got[0], '> 1. a\n> 2. b\n\nMy answer to all 2 blocks from "1. a" down to here, as a whole: '
                                 'this [Image 1]\n[Image 1: C:\\s\\a.png]\n\nC:\\s\\a.png')

    def test_a_drop_hands_back_the_paths_webview2_gave_by_name(self):
        import sys, types
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "drop_state"]
        api = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReplyApi")
        keep += [n for n in api.body if isinstance(n, ast.FunctionDef) and n.name == "dropped"]
        ns = {"time": time, "DROP_WAIT": 0.2}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
        state = {"num_listeners": 0, "paths": [("a.png", r"C:\d\a.png"), ("old.txt", r"C:\x\old.txt"), ("b.txt", r"C:\d\b.txt")]}
        fake = types.ModuleType("webview.dom")
        fake._dnd_state = state
        was = {k: sys.modules.get(k) for k in ("webview", "webview.dom")}
        sys.modules["webview"], sys.modules["webview.dom"] = types.ModuleType("webview"), fake
        try:
            self.assertIs(ns["drop_state"](), state)
            self.assertEqual(state["num_listeners"], 1)  # counted, so pywebview records the paths of a drop
            t0 = time.time()
            self.assertEqual(ns["dropped"](None, ["b.txt", "a.png", "missing.png"]), {"files": [r"C:\d\b.txt", r"C:\d\a.png"]})
            self.assertLess(time.time() - t0, 1.0)
            self.assertEqual(state["paths"], [("old.txt", r"C:\x\old.txt")])  # taken once
        finally:
            for k, v in was.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v


FILES_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const o = {};
  T.clip = []; T.drop = []; T.saved = []; T.drafts = [];
  T_API.draft = (sid, key, passage, text, files) => { T.drafts.push([sid, key, text, files || null]); return Promise.resolve(null); };
  T_API.paste_clip = mode => { T.clip.push(mode); return Promise.resolve(T.next.shift()); };
  T_API.dropped = names => { T.drop.push(names); return Promise.resolve({files: names.filter(n => n.endsWith(".txt")).map(n => "C:\\d\\" + n)}); };
  T_API.save_image = url => { T.saved.push(url.slice(0, 22)); return Promise.resolve({files: ["C:\\saved\\answer-1.png"]}); };
  const st = (answers, sid) => ({sid: sid || "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "Intro paragraph.\n\nSecond paragraph."}],
    answers: answers || {}, selections: [], note: "", pins: [], quick: ["Onaylıyorum"]});
  reply.show(st());
  await later(30);
  const shown = v => String(v).replace(/\ue000([^\ue001]*)\ue001/g, (_, p) => "[" + p + "]");  // a value made readable
  // each chip: [its path, a picture's chip, its label, a thumbnail or glyph shown]; the made-up files do not exist, so a
  // picture's thumbnail falls back to the file glyph (as for a file deleted since)
  const chips = row => [...row.querySelectorAll(".ans .ic")].map(c => [c.dataset.path, c.classList.contains("img"), c.dataset.label, !!c.querySelector("img, .fi")]);
  const press = el => { el.dispatchEvent(new MouseEvent("mousedown", {bubbles: true, cancelable: true})); el.click(); };
  const type = s => document.execCommand("insertText", false, s);
  const p0 = document.querySelector('#replies .para[data-key="m1#0"]');
  press(p0);
  await later(30);
  const t = document.activeElement, row = t.closest(".ansrow");
  o.box = {editable: t.isContentEditable, tag: t.tagName, blank: t.classList.contains("blank"), quick: getComputedStyle(row.querySelector(".quick")).display !== "none"};
  const paste = dt => t.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
  // 1. text, a picture pasted at the caret, text: the chip stands inside the sentence
  type("this ");
  T.next = [{files: ["C:\\shots\\one shot.png"]}, {files: ["C:\\shots\\two.webp"]}, {files: ["C:\\docs\\notes.txt"]}, {note: "No picture on the clipboard."}];
  o.taken = !paste(new DataTransfer());  // no text on the clipboard: the panel reads it (a screenshot here)
  await later(30);
  type(" and the most important");
  const ic = row.querySelector(".ic"), tr = t.getBoundingClientRect(), cr = ic.getBoundingClientRect();
  o.one = {value: shown(t.value), chips: chips(row), src: fileUrl(ic.dataset.path), glyph: !!row.querySelector(".ic.img .fi"),
    focus: document.activeElement === t, inLine: cr.top >= tr.top && cr.bottom <= tr.bottom && cr.left > tr.left + 20,
    blank: t.classList.contains("blank"), has: t.classList.contains("has"), count: document.getElementById("count").textContent,
    tip: ic.dataset.tip, label: getComputedStyle(ic, "::after").content};
  // 2. a second picture in the same sentence, after "this " (Alt+V), and a copied file at the end
  t.setSelectionRange(5, 5);
  t.dispatchEvent(new KeyboardEvent("keydown", {key: "v", code: "KeyV", altKey: true, bubbles: true, cancelable: true}));
  await later(30);
  t.setSelectionRange(t.value.length, t.value.length);
  paste(new DataTransfer());  // files copied in File Explorer
  await later(30);
  o.two = {value: shown(t.value), chips: chips(row), modes: T.clip.slice()};
  paste(new DataTransfer());  // nothing there: a note under the box
  await later(30);
  o.note = (row.querySelector(".vline") || {}).textContent || "";
  await later(350);
  o.draft = T.drafts.slice(-1)[0].map(shown);
  // 3. Backspace right after the first chip takes it out like one letter; the later picture renumbers; undo brings it back
  const after = t.value.indexOf("\ue001") + 1;
  t.setSelectionRange(after, after);
  document.execCommand("delete");
  await later(30);
  o.back = {value: shown(t.value), chips: chips(row)};
  document.execCommand("undo");
  await later(30);
  o.undo = {value: shown(t.value), chips: chips(row).map(c => c[2])};
  // 4. pasted text goes in plain (its markup dropped), Ctrl+B / I / U do nothing
  t.setSelectionRange(t.value.length, t.value.length);
  const rich = new DataTransfer(); rich.setData("text/html", "<b>bold</b>"); rich.setData("text/plain", " bold");
  paste(rich);
  const kb = new KeyboardEvent("keydown", {key: "b", code: "KeyB", ctrlKey: true, bubbles: true, cancelable: true});
  t.dispatchEvent(kb);
  o.plain = {tags: [...t.querySelectorAll("b, strong, i, u, div, span:not(.ic):not(.fi)")].length, end: t.value.endsWith(" bold"), ctrlB: kb.defaultPrevented};
  // 5. a copy inside the box keeps its chips for a paste back
  const r = document.createRange(), first = row.querySelector(".ic");
  r.setStartBefore(first); r.setEndAfter(first);
  getSelection().removeAllRanges(); getSelection().addRange(r);
  const cdt = new DataTransfer();
  t.dispatchEvent(new ClipboardEvent("copy", {clipboardData: cdt, bubbles: true, cancelable: true}));
  t.setSelectionRange(0, 0);
  paste(cdt);
  await later(30);
  o.copied = {plain: cdt.getData("text/plain"), chips: chips(row).map(c => c[2])};
  document.execCommand("undo");
  await later(350);
  // 6. left with no text but pictures: an answer, so the box stays open; Send to Session takes it whole
  t.blur();
  await later(30);
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends.slice(-1)[0][1].map(a => [a.key, shown(a.text), a.files]);
  // 7. a drop on the second paragraph opens its box and goes to the end of its text; a picture with no file is saved
  const p1 = document.querySelector('#replies .para[data-key="m1#1"]');
  const dt = new DataTransfer();
  dt.items.add(new File([new Uint8Array([137, 80, 78, 71])], "drop.png", {type: "image/png"}));
  dt.items.add(new File(["x"], "b.txt", {type: "text/plain"}));
  const over = new DragEvent("dragover", {dataTransfer: dt, bubbles: true, cancelable: true});
  p1.dispatchEvent(over);
  o.over = {prevented: over.defaultPrevented, marked: p1.classList.contains("dropping")};
  p1.dispatchEvent(new DragEvent("drop", {dataTransfer: dt, bubbles: true, cancelable: true}));
  // the dropped picture is read by a FileReader, in real time, while the page's own clock is virtual: spin a little
  for (let k = 0; k < 400 && document.querySelectorAll('.ansrow[data-for="m1#1"] .ic').length < 2; k++) {
    let x = 0; for (let i = 0; i < 3e5; i++) x += Math.sqrt(i);
    await later(1);
  }
  const row2 = document.querySelector('.ansrow[data-for="m1#1"]');
  o.dropped = {asked: T.drop.slice(), saved: T.saved.slice(), chips: row2 ? chips(row2) : null, marked: p1.classList.contains("dropping")};
  // 8. a drop on an open box goes where it is dropped: on its first word
  const t2 = row2.firstChild;
  t2.focus(); t2.setSelectionRange(0, 0); type("hello world "); t2.blur();
  const tn = [...t2.childNodes].find(n => n.nodeType === 3 && n.nodeValue.includes("world")), rr = document.createRange();
  rr.setStart(tn, tn.nodeValue.indexOf("world")); rr.setEnd(tn, tn.nodeValue.indexOf("world") + 1);
  const at = rr.getBoundingClientRect();
  const dt2 = new DataTransfer(); dt2.items.add(new File(["y"], "c.txt", {type: "text/plain"}));
  t2.dispatchEvent(new DragEvent("drop", {dataTransfer: dt2, bubbles: true, cancelable: true, clientX: at.left + 1, clientY: at.top + at.height / 2}));
  await later(400);
  o.droppedAt = shown(t2.value);
  // a drop outside the replies does nothing, but never lets the window open the file
  const out = new DragEvent("drop", {dataTransfer: dt, bubbles: true, cancelable: true});
  document.getElementById("foot").dispatchEvent(out);
  o.outside = {prevented: out.defaultPrevented, asked: T.drop.length};
  // 9. another session drawn, then back with an older draft (its files in a list): they stand at the end of its text
  document.activeElement.blur();
  reply.show(st({}, "s2"));
  await later(30);
  reply.show(st({"m1#0": {text: "old answer", passage: "Intro paragraph.", files: ["C:\\shots\\two.webp", "C:\\docs\\notes.txt"]}}));
  await later(30);
  const r3 = document.querySelector('.ansrow[data-for="m1#0"]');
  o.legacy = {value: r3 ? shown(r3.firstChild.value) : null, chips: r3 ? chips(r3).map(c => c[2]) : null, count: document.getElementById("count").textContent};
  o.pure = {filled: [filled({text: " "}), filled({text: "\ue000C:\\a.png\ue001"}), filled({text: "x"}), filled(null)],
    paths: pathsIn("a \ue000C:\\a.png\ue001 b \ue000C:\\b.txt\ue001 \ue000C:\\a.png\ue001"),
    legacy: [shown(withLegacy("text ", ["C:\\a.png", "C:\\b.txt"])), shown(withLegacy("", ["C:\\a.png"])), withLegacy("x", [])],
    add: addPaths(["a", "b"], ["b", "c", "", "a"]), url: [fileUrl("C:\\a b\\#1.png"), fileUrl("\\\\host\\share\\x.png")],
    name: [baseName("C:\\a\\b.png"), baseName("C:/a/b/")]};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class FilesPage(unittest.TestCase):
    """Pictures and files in an answer box, in the real page: in at the caret as chips inside the sentence."""
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(FILES_TEST, budget=9000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_box_is_an_editable_line(self):
        self.assertEqual(self.o["box"], {"editable": True, "tag": "DIV", "blank": True, "quick": True})

    def test_a_picture_goes_in_at_the_caret_inside_the_sentence(self):
        self.assertTrue(self.o["taken"])
        o = self.o["one"]
        self.assertEqual(o["value"], "this [C:\\shots\\one shot.png] and the most important")
        self.assertEqual(o["chips"], [["C:\\shots\\one shot.png", True, "Image 1", True]])
        self.assertEqual(o["src"], "file:///C:/shots/one%20shot.png")
        self.assertTrue(o["glyph"])  # no such file: the glyph in the thumbnail's place
        self.assertEqual(o["tip"], "C:\\shots\\one shot.png")
        self.assertEqual(o["label"], '"Image 1"')
        self.assertTrue(o["focus"] and o["inLine"] and o["has"] and not o["blank"], o)
        self.assertTrue(o["count"].startswith("1 answer"), o["count"])

    def test_two_pictures_in_one_sentence_and_a_file_numbered_in_reading_order(self):
        o = self.o["two"]
        self.assertEqual(o["value"], "this [C:\\shots\\two.webp][C:\\shots\\one shot.png] and the most important[C:\\docs\\notes.txt]")
        self.assertEqual([c[2] for c in o["chips"]], ["Image 1", "Image 2", "File 1"])
        self.assertEqual(o["modes"], ["any", "image", "any"])
        self.assertEqual(self.o["note"], "No picture on the clipboard.")
        self.assertEqual(self.o["draft"], ["s1", "m1#0", "this [C:\\shots\\two.webp][C:\\shots\\one shot.png] and the most important[C:\\docs\\notes.txt]",
                                           "C:\\shots\\two.webp,C:\\shots\\one shot.png,C:\\docs\\notes.txt"])

    def test_backspace_takes_a_chip_out_like_one_letter_and_undo_brings_it_back(self):
        self.assertEqual(self.o["back"]["value"], "this [C:\\shots\\one shot.png] and the most important[C:\\docs\\notes.txt]")
        self.assertEqual([c[2] for c in self.o["back"]["chips"]], ["Image 1", "File 1"])  # the later one renumbered
        self.assertEqual(self.o["undo"]["value"], self.o["two"]["value"])
        self.assertEqual(self.o["undo"]["chips"], ["Image 1", "Image 2", "File 1"])

    def test_pasted_text_is_plain_and_formatting_keys_do_nothing(self):
        self.assertEqual(self.o["plain"], {"tags": 0, "end": True, "ctrlB": True})

    def test_a_copy_inside_the_box_keeps_its_chips(self):
        self.assertEqual(self.o["copied"]["plain"], "C:\\shots\\two.webp")
        self.assertEqual(self.o["copied"]["chips"], ["Image 1", "Image 1", "Image 2", "File 1"])  # the same picture, its number

    def test_send_takes_the_answer_with_its_chips_where_they_stand(self):
        key, text, files = self.o["sent"][0]
        self.assertEqual(key, "m1#0")
        self.assertTrue(text.startswith("this [C:\\shots\\two.webp][C:\\shots\\one shot.png] and the most important"), text)
        self.assertEqual(files, ["C:\\shots\\two.webp", "C:\\shots\\one shot.png", "C:\\docs\\notes.txt"])

    def test_a_drop_on_a_paragraph_opens_its_box_with_them_at_the_end(self):
        self.assertEqual(self.o["over"], {"prevented": True, "marked": True})
        d = self.o["dropped"]
        self.assertEqual(d["asked"][0], ["drop.png", "b.txt"])
        self.assertEqual(d["saved"], ["data:image/png;base64,"])  # no path from WebView2: saved from its data
        self.assertEqual([[c[0], c[2]] for c in d["chips"]], [["C:\\d\\b.txt", "File 2"], ["C:\\saved\\answer-1.png", "Image 3"]])
        self.assertFalse(d["marked"])

    def test_a_drop_on_a_box_goes_where_it_is_dropped(self):
        self.assertEqual(self.o["droppedAt"], "hello [C:\\d\\c.txt]world [C:\\d\\b.txt][C:\\saved\\answer-1.png]")
        self.assertEqual(self.o["outside"], {"prevented": True, "asked": 2})

    def test_an_older_drafts_files_stand_at_the_end_of_its_text(self):
        self.assertEqual(self.o["legacy"]["value"], "old answer [C:\\shots\\two.webp] [C:\\docs\\notes.txt]")
        self.assertEqual(self.o["legacy"]["chips"], ["Image 1", "File 1"])
        self.assertTrue(self.o["legacy"]["count"].startswith("1 answer"))

    def test_the_pure_rules(self):
        p = self.o["pure"]
        self.assertEqual(p["filled"], [False, True, True, False])
        self.assertEqual(p["paths"], ["C:\\a.png", "C:\\b.txt"])
        self.assertEqual(p["legacy"], ["text [C:\\a.png] [C:\\b.txt]", "[C:\\a.png]", "x"])
        self.assertEqual(p["add"], ["a", "b", "c"])
        self.assertEqual(p["url"], ["file:///C:/a%20b/%231.png", "file://host/share/x.png"])
        self.assertEqual(p["name"], ["b.png", "b"])

# The whole reply's answer box in the bottom bar ("Answer the whole reply", asked 2026-11-29), in the real page: the
# same box as every other, beside Copy and Send to Session, as tall as they are at one line and growing with its text
# without scrolling; it answers the reply shown (the newest under Latest, a pin's when its chip is chosen) and hides
# with none; its answer is saved as typed, counted, kept across a redraw from the store (a restart), sent last of all
# for its reply; Tab from the last block's box reaches it; Esc in it never closes it; its pictures are numbered last.
WHOLE_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const st = (o) => Object.assign({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: "First?\n\nSecond?"}],
    answers: {}, selections: [], note: "", pins: [{id: "p1", label: "old", when: "09:00", text: "Pinned reply."}], quick: ["I approve"]}, o);
  reply.show(st({}));
  await later(50);
  const o = {}, row = document.getElementById("whole"), t = () => row.querySelector(".ans");
  const h = el => Math.round(el.getBoundingClientRect().height), top = el => Math.round(el.getBoundingClientRect().top);
  o.rest = {inFoot: !!row.closest("#foot"), beside: row.parentElement === document.getElementById("copy").parentElement,
    ph: t().dataset.ph, key: row.dataset.for, hidden: row.hidden, chips: [...row.querySelectorAll(".quick button")].map(b => b.textContent),
    heights: [h(t()), h(document.getElementById("copy")), h(document.getElementById("send"))],
    tops: [top(t()), top(document.getElementById("copy")), top(document.getElementById("send"))],
    count: document.getElementById("count").textContent, spell: t().spellcheck};
  // typed: saved as typed, counted, sent last of all for its reply
  t().focus();
  document.execCommand("insertText", false, "Fine by me.");
  await later(400);
  o.typed = {drafts: (T.drafts || []).slice(), count: document.getElementById("count").textContent, value: t().value};
  for (let k = 0; k < 4; k++) { document.execCommand("insertLineBreak"); document.execCommand("insertText", false, "line " + k); }
  await later(50);
  o.grown = {h: h(t()), scrolls: t().scrollHeight > t().clientHeight + 1, buttons: [h(document.getElementById("copy")), h(document.getElementById("send"))],
    buttonTop: top(document.getElementById("copy")) === top(t())};
  t().select(); document.execCommand("insertText", false, "Fine by me.");
  t().blur();
  const p1 = document.querySelector("#replies .para");
  p1.click();
  await later(20);
  document.activeElement.value = "first"; document.activeElement.dispatchEvent(new Event("input", {bubbles: true}));
  document.activeElement.blur();
  await later(20);
  document.getElementById("send").click();
  await later(50);
  o.sent = T.sends[0][1].map(a => [a.key, a.text, a.passage, a.line]);
  // Esc in the empty whole box leaves it and the box stays; Tab from the last block's box goes to it, Shift+Tab back
  const key = (el, k, shift) => el.dispatchEvent(new KeyboardEvent("keydown", {key: k, shiftKey: !!shift, bubbles: true, cancelable: true}));
  const last = [...document.querySelectorAll("#replies .para")].pop();
  last.click();
  await later(20);
  key(document.activeElement, "Tab");
  o.tab = document.activeElement.closest("#whole") === row;
  key(document.activeElement, "Tab", true);
  o.backTab = document.activeElement.closest(".ansrow") && document.activeElement.closest(".ansrow").dataset.for;
  document.activeElement.blur();
  // a restart: the page drawn afresh from the store (another session first, then this one again with its drafts)
  reply.show(st({sid: "s2", replies: [{id: "z1", when: "08:00", text: "Other."}], pins: []}));
  await later(20);
  o.other = [row.dataset.for, t().value];
  t().focus();
  key(t(), "Escape");
  o.esc = [!!row.querySelector(".ans"), row.hidden, document.activeElement === t()];
  reply.show(st({answers: {"m1#whole": {text: "Kept", passage: ""}}}));
  await later(20);
  o.restart = [row.dataset.for, t().value, document.getElementById("count").textContent];
  // two replies: the newest; a pin's chip: the pin's; no reply: hidden
  reply.show(st({replies: [{id: "m1", when: "10:00", text: "First?\n\nSecond?"}, {id: "m2", when: "10:05", text: "Third."}],
    answers: {"m1#whole": {text: "Kept", passage: ""}}}));
  await later(20);
  o.two = [row.dataset.for, t().value, document.getElementById("count").textContent];
  showView("p1");
  await later(20);
  o.pin = [row.dataset.for, t().value];
  showView(null);
  reply.show(st({replies: [], note: "Claude is working on your prompt of 10:06.", pins: []}));
  await later(20);
  o.none = [row.hidden, getComputedStyle(row).display];
  // pictures: numbered in reading order, the whole reply's last
  reply.show(st({sid: "s3", replies: [{id: "m1", when: "10:00", text: "First?"}], pins: [],
    answers: {"m1#0": {text: "a " + TOK("C:\\x\\a.png"), passage: "First?"}, "m1#whole": {text: "b " + TOK("C:\\x\\b.png") + " " + TOK("C:\\x\\n.txt"), passage: ""}}}));
  await later(30);
  o.labels = [...document.querySelectorAll(".ans .ic")].map(c => [c.closest("#whole") ? "whole" : "para", c.dataset.label]);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class WholePage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(WHOLE_TEST, "820,700", budget=5000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_beside_copy_and_send_as_tall_as_they_are(self):
        r = self.o["rest"]
        self.assertEqual((r["inFoot"], r["beside"], r["ph"], r["key"], r["hidden"]), (True, True, "Answer the whole reply", "m1#whole", False))
        self.assertEqual(r["chips"], ["I approve"])  # the same box: its quick answers too
        self.assertEqual(r["heights"], [34, 34, 34])
        self.assertEqual(len(set(r["tops"])), 1)
        self.assertEqual((r["count"], r["spell"]), ("No answer yet", False))

    def test_typed_it_is_saved_and_counted(self):
        t = self.o["typed"]
        self.assertEqual(t["drafts"][-1], ["s1", "m1#whole", "", "Fine by me."])
        self.assertTrue(t["count"].startswith("1 answer"), t["count"])

    def test_it_grows_with_its_text_never_scrolls_and_the_buttons_keep_their_height(self):
        g = self.o["grown"]
        self.assertGreater(g["h"], 100)
        self.assertFalse(g["scrolls"])
        self.assertEqual(g["buttons"], [34, 34])
        self.assertTrue(g["buttonTop"])

    def test_sent_last_of_all_for_its_reply(self):
        self.assertEqual(self.o["sent"], [["m1#0", "first", "First?", 0], ["m1#whole", "Fine by me.", "", -1]])

    def test_tab_reaches_it_from_the_last_block_and_esc_never_closes_it(self):
        self.assertTrue(self.o["tab"])
        self.assertEqual(self.o["backTab"], "m1#1")
        self.assertEqual(self.o["esc"], [True, False, False])  # an empty whole box is left, never closed

    def test_kept_across_a_restart_and_per_session(self):
        self.assertEqual(self.o["other"], ["z1#whole", ""])
        self.assertEqual(self.o["restart"][:2], ["m1#whole", "Kept"])
        self.assertTrue(self.o["restart"][2].startswith("1 answer"))

    def test_it_answers_the_reply_shown_and_hides_with_none(self):
        self.assertEqual(self.o["two"][:2], ["m2#whole", ""])  # the newest; the older one's answer still counts
        self.assertTrue(self.o["two"][2].startswith("1 answer"), self.o["two"][2])
        self.assertEqual(self.o["pin"], ["p1#whole", ""])
        self.assertEqual(self.o["none"], [True, "none"])

    def test_its_pictures_are_numbered_after_the_replys(self):
        self.assertEqual(self.o["labels"], [["para", "Image 1"], ["whole", "Image 2"], ["whole", "File 1"]])


# A table's every body row is a block of its own (asked 2026-12-05, answer-in-place.md): a click on a row opens its box
# under that row, as wide as the table; a click on the header row answers the table as a whole; a drag over several
# rows answers them as an area (framed inside the table, one box under the last); what is sent quotes the table whole
# and puts the rows' answers after its last line, in row order, each naming its row by its first cell. An answer kept
# under the whole table's key (from before) is the header row's. The table is made up, shaped like the maintainer's.
ROW_REPLY = ("Open points.\n\n| # | Topic | Decision | Effect |\n|---|---|---|---|\n"
             "| 8 | Today's `invalid` answer | R13 (\"a value is unknown\") and Refer | None |\n"
             "| 9 | Age and income stop at S1.1 | Recorded as a decline with the **RC** code | None |\n"
             "| 10 | Change in D5 (`incomeGap`) | One call reads the calculation | Looks different |\n\nAfter.")
ROW_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = %s;
  const o = {};
  // an answer kept under the whole table's key: the header row's box, under the table
  reply.show({sid: "s0", name: "x", replies: [{id: "m0", when: "10:00", text: R}], selections: [], note: "", pins: [],
    answers: {"m0#1": {text: "Old note on the table", passage: ""}}});
  await later(50);
  const old = document.querySelector('#replies .ansrow[data-for="m0#1"]');
  o.old = {there: !!old, under: !!old && old.previousElementSibling === document.querySelector("#replies .para.table"),
    text: old ? old.firstChild.value : null, count: document.getElementById("count").textContent};
  document.getElementById("copy").click();
  await later(30);
  o.oldSent = T.copies.slice(-1)[0][1].map(a => [a.key, a.line, a.text]);
  reply.show({sid: "s1", name: "x", replies: [{id: "m1", when: "10:00", text: R}], answers: {}, selections: [], note: "", pins: []});
  await later(50);
  const table = document.querySelector("#replies .para.table"), rows = [...table.querySelectorAll("tr.row")];
  o.tips = [table.dataset.tip, ...rows.map(r => r.dataset.tip)];
  o.keys = rows.map(r => r.dataset.key);
  const typeIn = (t, v) => { t.value = v; t.dispatchEvent(new Event("input", {bubbles: true})); };
  // a click on row 2's middle cell: its box under it, as wide as the table, the caret in it
  rows[1].cells[2].click();
  await later(30);
  let t = document.activeElement, tr = t.closest(".boxtr");
  const tw = table.querySelector("table").getBoundingClientRect(), bw = t.getBoundingClientRect();
  o.row2 = {key: t.closest(".ansrow").dataset.for, under: !!tr && tr.previousElementSibling === rows[1], cells: tr ? tr.cells.length : 0,
    span: tr ? tr.cells[0].colSpan : 0, wide: Math.abs(tr.getBoundingClientRect().width - tw.width) <= 1 && bw.width > tw.width - 20,
    tableKept: Math.round(tw.width), dims: [tr.getBoundingClientRect().width, tw.width, bw.width], tipGone: rows[1].dataset.tip === undefined, label: t.getAttribute("aria-label")};
  typeIn(t, "Keep it as it is.");
  t.blur();
  await later(20);
  o.tableWidthAfter = Math.round(table.querySelector("table").getBoundingClientRect().width);
  rows[0].cells[0].click();
  await later(30);
  typeIn(document.activeElement, "Change to Refer only.");
  document.activeElement.blur();
  await later(20);
  // the header row: the table as a whole, its box under the table
  table.querySelector("th").click();
  await later(30);
  t = document.activeElement;
  o.head = {key: t.closest(".ansrow").dataset.for, under: t.closest(".ansrow").previousElementSibling === table};
  typeIn(t, "Fine overall.");
  t.blur();
  await later(20);
  o.count = document.getElementById("count").textContent;
  // Tab from row 1's box: row 2's (it has text), then row 3's, then the table's
  rows[0].cells[1].click(); await later(20);
  const tabs = [];
  for (let k = 0; k < 3; k++) {
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Tab", bubbles: true, cancelable: true}));
    await later(20);
    tabs.push(document.activeElement.closest(".ansrow").dataset.for);
  }
  o.tab = tabs;
  document.activeElement.blur();
  await later(20);
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends.slice(-1)[0][1].map(a => [a.key, a.line, a.passage, a.text]);
  // a drag over rows 2 and 3: one frame on them, one box under the last, copied as a table of those rows
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const body = document.getElementById("body");
  const drag = async (x0, y0, x1, y1, mid) => {
    ev(body, "pointerdown", x0, y0); ev(body, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(body, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    if (mid) mid();
    ev(body, "pointerup", x1, y1); ev(body, "mouseup", x1, y1); ev(body, "click", x1, y1);
    await later(30);
  };
  const R2 = () => rows[1].getBoundingClientRect(), R3 = () => rows[2].getBoundingClientRect();
  const n0 = (T.area || []).length;
  await drag(R2().left + 30, R2().top + 4, R3().left + 200, R3().bottom - 4, () => {
    o.during = [...document.querySelectorAll(".inarea")].map(e => e.dataset.key || "table");
  });
  t = document.activeElement;
  const arow = t.closest(".ansrow");
  o.rows = {key: arow.dataset.for, isArea: arow.classList.contains("area"), pin: !!document.querySelector(`#replies .apin[data-for="${arow.dataset.for}"]`),
    framed: [...table.querySelectorAll("tr[data-rf]")].map(e => e.dataset.key || (e.querySelector(".area") ? "box" : "own")),
    last: arow.closest(".boxtr").previousElementSibling === rows[2], copied: T.area.slice(n0), agroup: document.querySelectorAll(".agroup").length};
  typeIn(t, "Both need a test.");
  await later(400);
  o.rowsDraft = T.drafts.filter(d => d[1] === "m1#1.2-3").map(d => [d[2], d[3]]).slice(-1)[0];
  t.blur();
  await later(20);
  document.getElementById("send").click();
  await later(30);
  o.sent2 = T.sends.slice(-1)[0][1].map(a => [a.key, a.line]);
  // emptied and left, the frame goes; a drag over row 3 alone opens its own box
  t = document.querySelector('.ansrow[data-for="m1#1.2-3"]').firstChild;
  t.focus(); typeIn(t, ""); t.blur();
  await later(20);
  o.unframed = [table.querySelectorAll("tr[data-rf]").length, !!document.querySelector('.ansrow[data-for="m1#1.2-3"]')];
  const n1 = T.area.length;
  await drag(R3().left + 30, R3().top + 4, R3().left + 200, R3().top + 12);
  o.lone = [document.activeElement.closest(".ansrow").dataset.for, T.area.slice(n1)];
  document.activeElement.blur();
  await later(20);
  // a drag that touches the header row too: the table, as before
  await drag(table.getBoundingClientRect().left + 30, table.querySelector("th").getBoundingClientRect().top + 4, R2().left + 200, R2().top + 8);
  o.withHead = document.activeElement.closest(".ansrow").dataset.for;
  document.activeElement.blur();
  await later(20);
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
""" % json.dumps(ROW_REPLY)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class TableRowsPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(ROW_TEST, size="900,800", budget=8000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_every_body_row_is_a_block_with_its_own_hint(self):
        self.assertEqual(self.o["keys"], ["m1#1.1", "m1#1.2", "m1#1.3"])
        self.assertEqual(self.o["tips"], ["Click to answer this item"] * 4)

    def test_a_row_click_opens_its_box_under_it_as_wide_as_the_table(self):
        r = self.o["row2"]
        self.assertEqual((r["key"], r["under"], r["cells"], r["span"], r["tipGone"]), ("m1#1.2", True, 1, 4, True))
        self.assertTrue(r["wide"], r)
        self.assertEqual(r["label"], "Your answer to this item. Hold Space to speak it.")
        self.assertEqual(self.o["tableWidthAfter"], r["tableKept"])  # the box adds no width to the table

    def test_the_header_row_answers_the_table_as_a_whole(self):
        self.assertEqual(self.o["head"], {"key": "m1#1", "under": True})
        self.assertTrue(self.o["count"].startswith("3 answers"), self.o["count"])

    def test_tab_goes_row_by_row_then_to_the_table(self):
        self.assertEqual(self.o["tab"], ["m1#1.2", "m1#1.3", "m1#1"])

    def test_sent_in_row_order_then_the_table(self):
        self.assertEqual([a[:2] for a in self.o["sent"]], [["m1#1.1", 4], ["m1#1.2", 5], ["m1#1", 6]])
        self.assertEqual(self.o["sent"][1][2], "| 9 | Age and income stop at S1.1 | Recorded as a decline with the **RC** code | None |")

    def test_the_whole_text_rows_answers_after_the_table_in_row_order_table_intact(self):
        P = panel_methods("seen", "reply_text")
        p = P()
        p.reply_mod, p.reply_seen = ar, {}
        p.seen("s1", "m1", ROW_REPLY, None)
        sent = [{"key": k, "line": l, "passage": ps, "text": t} for k, l, ps, t in self.o["sent"]]
        text = p.reply_text("s1", sent)
        body = text.split("\n\n", 1)[1]
        self.assertEqual(body, "> Open points.\n>\n> | # | Topic | Decision | Effect |\n> |---|---|---|---|\n"
                               "> | 8 | Today's `invalid` answer | R13 (\"a value is unknown\") and Refer | None |\n"
                               "> | 9 | Age and income stop at S1.1 | Recorded as a decline with the **RC** code | None |\n"
                               "> | 10 | Change in D5 (`incomeGap`) | One call reads the calculation | Looks different |\n\n"
                               'My answer to row "8" of the table: Change to Refer only.\n\n'
                               'My answer to row "9" of the table: Keep it as it is.\n\n'
                               'My answer to "| # | Topic | Decision | Effect |": Fine overall.\n\n'
                               "> After.")
        self.assertEqual(p.reply_text("s1", sent[::-1][1:]), p.reply_text("s1", sent[::-1][1:]))  # stable

    def test_a_drag_over_rows_frames_them_and_answers_them_as_a_whole(self):
        r = self.o["rows"]
        self.assertEqual(self.o["during"], ["m1#1.2", "m1#1.3"])  # the rows tinted, not the table
        self.assertEqual((r["key"], r["isArea"], r["pin"], r["agroup"]), ("m1#1.2-3", True, True, 0))  # Pin as any area
        self.assertEqual(r["framed"], ["m1#1.2", "own", "m1#1.3", "box"])  # row 2's own box inside the frame
        self.assertTrue(r["last"])
        self.assertEqual(r["copied"], ["| # | Topic | Decision | Effect |\n|---|---|---|---|\n"
                                       "| 9 | Age and income stop at S1.1 | Recorded as a decline with the **RC** code | None |\n"
                                       "| 10 | Change in D5 (`incomeGap`) | One call reads the calculation | Looks different |"])
        self.assertEqual(self.o["rowsDraft"][1], "Both need a test.")
        self.assertEqual(self.o["sent2"], [["m1#1.1", 4], ["m1#1.2", 5], ["m1#1.2-3", 6], ["m1#1", 6]])

    def test_emptied_its_frame_goes_and_one_row_dragged_opens_its_own_box(self):
        self.assertEqual(self.o["unframed"], [0, False])
        self.assertEqual(self.o["lone"][0], "m1#1.3")
        self.assertEqual(self.o["lone"][1], ["| # | Topic | Decision | Effect |\n|---|---|---|---|\n"
                                             "| 10 | Change in D5 (`incomeGap`) | One call reads the calculation | Looks different |"])
        self.assertEqual(self.o["withHead"], "m1#1")  # touching the header row: the table, as before

    def test_an_answer_kept_under_the_whole_tables_key_is_the_header_rows(self):
        self.assertEqual(self.o["old"], {"there": True, "under": True, "text": "Old note on the table",
                                         "count": self.o["old"]["count"]})
        self.assertTrue(self.o["old"]["count"].startswith("1 answer"))
        self.assertEqual(self.o["oldSent"], [["m0#1", 6, "Old note on the table"]])


# Rows of a table framed as a whole and pinned (asked 2026-12-06: every framed area has a Pin, tables too): Pin in the
# rows' box; the pin keeps the table's header and separator lines and those rows; its chip shows that table alone,
# framed, with the rows' answer and a row's own; left empty it stays framed; a drag over the next row grows it and the
# pin follows; unpinned from its chip it goes back to Latest. The panel is a stub keeping the pins as agent-panel.pyw does.
ROWS_PIN_REPLY = ("Open points.\n\n| # | Topic | Decision |\n|---|---|---|\n| 8 | Invalid answer | Refer |\n"
                  "| 9 | Age stop | Decline RC |\n| 10 | Income gap | One call |\n| 11 | Collateral | Kept |\n\nAfter.")
ROWS_PIN_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const R = %s;
  const PINS = [];
  T.pinCalls = [];
  T_API.pin = (sid, id, text, mode, area, old) => {
    T.pinCalls.push([sid, id, mode, area, old, text === R]);
    if (mode === "unpin") PINS.splice(PINS.findIndex(p => p.id === id), 1);
    else if (mode === "move") { const p = PINS.find(p => p.id === old); p.id = id; }
    else PINS.push({id, label: "Rows", when: "10:00", text, area: true});
    return Promise.resolve({pins: PINS.map(p => Object.assign({}, p))});
  };
  const st = (answers, replies) => ({sid: "s1", name: "x", replies: replies || [{id: "m1", when: "10:00", text: R}], answers,
    selections: [], note: "", pins: PINS.map(p => Object.assign({}, p)), quick: ["Uygundur"]});
  reply.show(st({}));
  await later(50);
  const ev = (el, type, x, y) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type,
    {bubbles: true, cancelable: true, composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1,
     pointerType: "mouse", isPrimary: true, clientX: x, clientY: y, detail: 1}));
  const drag = async (x0, y0, x1, y1) => {
    const el = document.getElementById("body");
    ev(el, "pointerdown", x0, y0); ev(el, "mousedown", x0, y0);
    for (let k = 1; k <= 5; k++) ev(el, "pointermove", x0 + (x1 - x0) * k / 5, y0 + (y1 - y0) * k / 5);
    ev(el, "pointerup", x1, y1); ev(el, "mouseup", x1, y1); ev(el, "click", x1, y1);
    await later(30);
  };
  const tr = r => document.querySelector(`#replies tr.row[data-key="m1#1.${r}"]`), Q = r => tr(r).getBoundingClientRect();
  const framed = () => [...document.querySelectorAll("#replies tr[data-rf]")].map(e => e.dataset.key || (e.querySelector(".area") ? "box" : "own"));
  const chips = () => [...document.querySelectorAll("#chips .chip")].map(c => [c.classList.contains("area"), c.querySelector(".w").textContent]);
  const typeIn = (t, v) => { t.value = v; t.dispatchEvent(new Event("input", {bubbles: true})); };
  const box = k => document.querySelector(`.ansrow.area[data-for="${k}"]`);
  const o = {};
  // row 9's own answer first, so the pinned rows hold one
  tr(2).cells[1].click(); await later(20);
  typeIn(document.activeElement, "Keep this one."); await later(400);
  document.activeElement.blur(); await later(20);
  await drag(Q(2).left + 30, Q(2).top + 4, Q(3).left + 200, Q(3).bottom - 4);
const pinOf = k => document.querySelector(`#replies .apin[data-for="${k}"]`);  // Pin sits on its frame's corner
  const t = document.activeElement, row = t.closest(".ansrow"), pin = pinOf(row.dataset.for), q = row.querySelector(".quick button");
  const pr = pin.getBoundingClientRect(), qr = q.getBoundingClientRect(), tb = t.getBoundingClientRect(), td = pin.parentElement;
  const c = td.getBoundingClientRect(), cs = getComputedStyle(td);
  o.box = {key: row.dataset.for, pin: pin.textContent, on: pin.classList.contains("on"), tip: pin.dataset.tip,
    host: td.tagName === "TD" && td === td.parentElement.lastElementChild && td.parentElement.classList.contains("rf1"),
    corner: [Math.round(pr.top - c.top - parseFloat(cs.borderTopWidth)), Math.round(c.right - parseFloat(cs.borderRightWidth) - pr.right)],
    offRow: !row.contains(pin) && pr.bottom <= tb.top, height: Math.round(pr.height) === Math.round(qr.height),
    below: row.classList.contains("qbelow"), quickEnd: Math.round(tb.right - qr.right),
    clear: parseFloat(getComputedStyle(t).paddingRight) >= tb.right - qr.left};
  o.kept = !ev(pin, "mousedown", pr.left + 4, pr.top + 4);
  pin.click();
  await later(30);
  o.pinned = {call: T.pinCalls[0], chips: chips(), on: pinOf(row.dataset.for).classList.contains("on"), focus: document.activeElement === t,
    tip: pin.dataset.tip};
  t.blur();  // left empty: pinned rows keep their frame
  await later(30);
  o.leftEmpty = [framed(), !!box("m1#1.2-3")];
  box("m1#1.2-3").firstChild.focus();
  typeIn(box("m1#1.2-3").firstChild, "Both need a test.");
  await later(400);
  box("m1#1.2-3").firstChild.blur();
  await later(30);
  // the chip: the table alone, its header row and the pinned rows, framed, the answers in place, no whole-reply box
  showView("m1#1.2-3");
  await later(50);
  const table = document.querySelector("#replies div.table");
  o.view = {rows: [...document.querySelectorAll("#replies tr.row")].map(e => e.dataset.key), head: [...table.querySelectorAll("th")].map(e => e.textContent),
    blocks: document.querySelectorAll("#replies [data-n]").length, framed: framed(), answer: box("m1#1.2-3").firstChild.value,
    own: (document.querySelector('.ansrow[data-for="m1#1.2"]') || {firstChild: {}}).firstChild.value,
    whole: document.getElementById("whole").hidden, count: document.getElementById("count").textContent,
    on: pinOf("m1#1.2-3").classList.contains("on"), chipOn: document.querySelector("#chips .chip.area").classList.contains("on"),
    tableTip: table.dataset.tip || "", styled: getComputedStyle(table.querySelector("th")).fontWeight};
  table.querySelector("th").click();  // the header row: no box (the pin keeps the rows, not the table)
  await later(30);
  o.headClick = [!!document.querySelector('.ansrow[data-for="m1#1"]'), document.querySelectorAll("#replies .ansrow").length];
  document.getElementById("send").click();
  await later(30);
  o.sent = T.sends.slice(-1)[0][1].map(a => [a.key, a.text]);
  // back to Latest: a drag over rows 10 and 11 touches the pinned rows: they grow to 9-11, the pin follows
  showView(null);
  await later(50);
  o.latest = framed();
  await drag(Q(3).left + 30, Q(3).top + 4, Q(4).left + 200, Q(4).bottom - 4);
  await later(30);
  o.moved = {call: T.pinCalls.slice(-1)[0], key: document.activeElement.closest(".ansrow").dataset.for, framed: framed(),
    answer: document.activeElement.value, pins: PINS.map(p => p.id)};
  document.activeElement.blur();
  await later(30);
  showView("m1#1.2-4");
  await later(30);
  o.grown = [...document.querySelectorAll("#replies tr.row")].map(e => e.dataset.key);
  pinDo("unpin", document.querySelector("#chips .chip.area .x").dataset.unpin);
  await later(50);
  o.unpinned = {view: shownReplies().map(r => r.id + (r.area ? "+" : "")), chips: chips(), call: T.pinCalls.slice(-1)[0].slice(1, 3)};
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
""" % json.dumps(ROWS_PIN_REPLY)


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class RowsPinPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        cls.o = page_run(ROWS_PIN_TEST, size="900,800", budget=8000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)

    def test_the_rows_box_carries_pin_as_an_areas_box_does(self):
        b = self.o["box"]
        self.assertEqual((b["key"], b["pin"], b["on"]), ("m1#1.2-3", "Pin", False))
        self.assertEqual(b["tip"], "Keeps the framed part as a chip under the tabs, after newer prompts and restarts")
        # as an area's: Pin a tab on the frame's top-right corner (the first framed row's last cell), out of the
        # answer row, the quick answers alone at the box's right end while they fit beside the placeholder
        self.assertTrue(b["host"] and b["offRow"] and b["height"], b)
        self.assertEqual(b["corner"], [0, 0], b)
        if not b["below"]:
            self.assertTrue(b["clear"] and b["quickEnd"] == 6, b)

    def test_pin_keeps_the_header_and_those_rows_and_the_keyboard(self):
        p = self.o["pinned"]
        self.assertTrue(self.o["kept"])
        self.assertEqual(p["call"][:3], ["s1", "m1#1.2-3", "pin"])
        self.assertEqual(p["call"][3], "| # | Topic | Decision |\n|---|---|---|\n| 9 | Age stop | Decline RC |\n| 10 | Income gap | One call |")
        self.assertTrue(p["call"][5])  # the whole reply's text goes with it
        self.assertEqual(p["chips"], [[False, "Latest"], [True, "10:00"]])
        self.assertTrue(p["on"] and p["focus"])
        self.assertEqual(p["tip"], "Unpins the framed part: its chip under the tabs goes")

    def test_pinned_rows_left_empty_keep_their_frame(self):
        self.assertEqual(self.o["leftEmpty"], [["m1#1.2", "own", "m1#1.3", "box"], True])

    def test_the_chip_shows_the_table_with_those_rows_framed_and_answered(self):
        v = self.o["view"]
        self.assertEqual(v["rows"], ["m1#1.2", "m1#1.3"])
        self.assertEqual(v["head"], ["#", "Topic", "Decision"])
        self.assertEqual(v["blocks"], 1)
        self.assertEqual(v["framed"], ["m1#1.2", "own", "m1#1.3", "box"])
        self.assertEqual((v["answer"], v["own"]), ("Both need a test.", "Keep this one."))
        self.assertTrue(v["whole"] and v["on"] and v["chipOn"])
        self.assertTrue(v["count"].startswith("2 answers"), v["count"])
        self.assertEqual((v["tableTip"], v["styled"]), ("", "600"))  # no hint on the table; still drawn as a table
        self.assertEqual(self.o["headClick"], [False, 2])

    def test_send_from_the_chip_takes_the_answers_inside(self):
        self.assertEqual(self.o["sent"], [["m1#1.2", "Keep this one."], ["m1#1.2-3", "Both need a test."]])

    def test_a_drag_touching_pinned_rows_grows_them_and_the_pin_follows(self):
        m = self.o["moved"]
        self.assertEqual(self.o["latest"], ["m1#1.2", "own", "m1#1.3", "box"])
        self.assertEqual(m["key"], "m1#1.2-4")
        self.assertEqual(m["call"][1:3], ["m1#1.2-4", "move"])
        self.assertEqual(m["call"][4], "m1#1.2-3")
        self.assertTrue(m["call"][3].endswith("| 11 | Collateral | Kept |"), m["call"][3])
        self.assertEqual(m["framed"], ["m1#1.2", "own", "m1#1.3", "box", "m1#1.4", "box"])  # the rows' answer stays
        self.assertEqual((m["answer"], m["pins"]), ("", ["m1#1.2-4"]))
        self.assertEqual(self.o["grown"], ["m1#1.2", "m1#1.3", "m1#1.4"])

    def test_unpinned_from_its_chip_back_to_latest(self):
        u = self.o["unpinned"]
        self.assertEqual((u["view"], u["chips"], u["call"]), (["m1"], [], ["m1#1.2-4", "unpin"]))


# An answer stays where it was typed (the maintainer, 2026-12-08: "it moves my answer under another question"): every
# block's own box and every smaller answered area keep their text and place after any later drag, the grown area adds
# one box at its end, and what Copy and Send take stands in the order the page shows; the same for a table's rows and
# for such a send read back in the History list.
AREA_KEPT_REPLY = ("1. First question?\n2. Second question?\n3. Third question?\n\nClosing paragraph.\n\n"
                   "| # | Item |\n|---|---|\n| 1 | One |\n| 2 | Two |\n| 3 | Three |\n| 4 | Four |")
AREA_KEPT_TEST = r"""<pre id="tout"></pre><script>
const later = ms => new Promise(r => setTimeout(r, ms));
const o = {}, errs = [];
addEventListener("error", e => errs.push(e.message));
const mk = (type, x, y) => new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, {bubbles: true, cancelable: true,
  composed: true, button: 0, buttons: type === "pointerup" ? 0 : 1, pointerId: 1, pointerType: "mouse", isPrimary: true,
  clientX: x, clientY: y, detail: 1});
const E = s => document.querySelector("#replies " + s);
const item = n => E(`[data-n="${n}"]`), tr = r => E(`tr.row[data-key="m1#4.${r}"]`);
async function tDrag(a, b) {
  a.scrollIntoView({block: "nearest"});
  const p = a.getBoundingClientRect(), x = p.left + 40, y = p.top + 5;
  a.dispatchEvent(mk("pointerdown", x, y)); a.dispatchEvent(mk("mousedown", x, y));
  await later(20);
  const y1 = b.getBoundingClientRect().top + 8;
  for (let k = 1; k <= 5; k++) a.dispatchEvent(mk("pointermove", x + 12 * k, y + (y1 - y) * k / 5));
  a.dispatchEvent(mk("pointerup", x + 60, y1)); a.dispatchEvent(mk("mouseup", x + 60, y1));
  await later(60);
}
async function tClick(el) {
  const q = el.getBoundingClientRect(), x = q.left + 60, y = q.top + q.height / 2;
  for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) el.dispatchEvent(mk(t, x, y));
  await later(40);
}
const tType = async s => { document.execCommand("insertText", false, s); await later(400); };
const tLeave = async () => { document.activeElement.blur(); await later(60); };
const seen = () => [...document.querySelectorAll("#replies .para, #replies .ansrow")].filter(e => !e.matches(".table")).map(e =>
  e.classList.contains("ansrow") ? e.dataset.for.slice(3) + "=" + e.firstChild.value : e.matches("tr") ? "r" + e.dataset.key.split(".")[1] : e.dataset.n);
const goes = () => ordered().map(a => [a.key.slice(3), a.text]);
let sid = 0;
const state = (answers, more) => ({sid: "s" + sid, name: "x", replies: [{id: "m1", when: "10:00", text: %s}].concat(more || []),
  answers, selections: [], note: "", pins: []});
async function fresh() {
  if (document.activeElement) document.activeElement.blur();
  sid++;
  T.drafts = []; T.area = [];
  reply.show(state({}));
  await later(80);
}
async function redraw() {  // the page drawn again from the stored drafts alone
  await tLeave();
  const kept = {};
  for (const [, k, passage, text] of T.drafts) { if (text) kept[k] = {text, passage}; else delete kept[k]; }
  for (const k of Object.keys(answers)) delete answers[k];
  reply.show(state(kept, [{id: "m2", when: "10:05", text: "Another reply."}]));
  await later(80);
}
(async () => {
  T_API.copy_area = (text, list) => { T.area.push((list || []).map(a => [a.key.slice(3), a.text])); return Promise.resolve(text); };
  await fresh();
  await tClick(item(0)); await tType("A"); await tClick(item(2)); await tType("B");
  await tDrag(item(0), item(3));
  o.own = {seen: seen(), goes: goes()};
  await tType("W");
  await tDrag(item(0), item(3));
  o.area = {seen: seen(), goes: goes(), copied: T.area.slice(-1)[0]};
  await redraw();
  o.areaAgain = seen();
  await fresh();
  await tDrag(item(0), item(1)); await tType("X"); await tLeave();
  await tClick(item(2)); await tType("B"); await tLeave();
  await tDrag(item(0), item(2));
  o.nested = {seen: seen(), goes: goes(), copied: T.area.slice(-1)[0], frames: [...document.querySelectorAll(".agroup")].map(g => getComputedStyle(g, "::before").display)};
  await tType("Y");
  await tDrag(item(1), item(3));
  o.larger = {seen: seen(), goes: goes()};
  await redraw();
  o.largerAgain = seen();
  await fresh();
  await tDrag(tr(1), tr(2)); await tType("X"); await tLeave();
  await tDrag(tr(1), tr(4)); await tType("Y");
  o.rows = {seen: seen(), goes: goes(), copied: T.area.slice(-1)[0],
    framed: [...document.querySelectorAll("#replies tr[data-rf]")].map(e => e.dataset.rf.slice(3)).filter((v, i, a) => a.indexOf(v) === i),
    bottoms: document.querySelectorAll("#replies tr.rfz").length,
    pins: [...document.querySelectorAll("#replies .apin:not(.own)")].filter(p => getComputedStyle(p).display !== "none").map(p => p.dataset.for.slice(3))};
  await redraw();
  o.rowsAgain = seen();
  const pv = document.createElement("div");
  document.getElementById("prompt").append(pv);
  sentDraw(pv, sentView(SENT_KEPT));
  o.sentView = [...pv.querySelectorAll(".para, .ansrow")].filter(e => !e.matches(".table")).map(e =>
    e.classList.contains("ansrow") ? "=" + e.textContent.trim() : e.matches("tr") ? "r" : e.textContent.slice(0, 2));
  o.sentFrames = [pv.querySelectorAll(".agroup").length, pv.querySelectorAll("tr.rfz").length];
  o.errs = errs;
  document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>
""" % json.dumps(AREA_KEPT_REPLY)


def area_kept_sent():
    """What a send pastes with a smaller area inside a larger one, in blocks and in rows."""
    L = AREA_KEPT_REPLY.splitlines()
    rows = lambda a, b: chr(10).join(L[a:b])
    return ar.answer_block(AREA_KEPT_REPLY, "10:00", [
        (1, rows(0, 2), "X", 2), (2, L[2], "B", 0), (2, rows(0, 3), "Y", 3),
        (9, rows(8, 10), "P", ar.ROWS), (11, rows(8, 12), "Q", ar.ROWS)])


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class AreaKeptPage(unittest.TestCase):
    o = None

    @classmethod
    def setUpClass(cls):
        test = AREA_KEPT_TEST.replace("<script>", "<script>const SENT_KEPT = %s;" % json.dumps(area_kept_sent()), 1)
        cls.o = page_run(test, size="900,900", budget=30000)

    def test_no_error(self):
        self.assertNotIn("error", self.o)
        self.assertEqual(self.o["errs"], [])

    def test_blocks_own_answers_stay_and_the_areas_box_is_the_one_more_at_the_end(self):
        o = self.o["own"]
        self.assertEqual(o["seen"][:7], ["0", "0=A", "1", "2", "2=B", "3", "0-3="])
        self.assertEqual(o["goes"], [["0", "A"], ["2", "B"]])
        a = self.o["area"]
        self.assertEqual(a["seen"][:7], ["0", "0=A", "1", "2", "2=B", "3", "0-3=W"])
        self.assertEqual(a["goes"], [["0", "A"], ["2", "B"], ["0-3", "W"]])
        self.assertEqual(a["copied"], a["goes"])
        self.assertEqual(self.o["areaAgain"][:7], a["seen"][:7])

    def test_a_smaller_answered_area_keeps_its_answer_where_it_was_typed(self):
        n = self.o["nested"]
        self.assertEqual(n["seen"][:7], ["0", "1", "0-1=X", "2", "2=B", "0-2=", "3"])
        self.assertEqual(n["goes"], [["0-1", "X"], ["2", "B"]])
        self.assertEqual(n["copied"], n["goes"])
        self.assertEqual(n["frames"], ["block", "none"])  # no frame inside a frame
        g = self.o["larger"]
        self.assertEqual(g["seen"][:8], ["0", "1", "0-1=X", "2", "2=B", "0-2=Y", "3", "0-3="])
        self.assertEqual(g["goes"], [["0-1", "X"], ["2", "B"], ["0-2", "Y"]])
        self.assertEqual(self.o["largerAgain"][:7], ["0", "1", "0-1=X", "2", "2=B", "0-2=Y", "3"])

    def test_rows_answered_as_a_whole_keep_theirs_too(self):
        r = self.o["rows"]
        want = ["r1", "r2", "4.1-2=X", "r3", "r4", "4.1-4=Y"]
        self.assertEqual(r["seen"][-6:], want)
        self.assertEqual(r["goes"], [["4.1-2", "X"], ["4.1-4", "Y"]])
        self.assertEqual(r["copied"], r["goes"])
        self.assertEqual((r["framed"], r["bottoms"], r["pins"]), (["4.1-4"], 1, ["4.1-4"]))
        self.assertEqual([x for x in self.o["rowsAgain"] if x.startswith(("r", "4."))], want)

    def test_a_send_read_back_shows_each_answer_where_it_was(self):
        self.assertEqual(self.o["sentView"], ["1.", "2.", "=X", "3.", "=B", "=Y", "Cl", "r", "r", "=P", "r", "r", "=Q"])
        self.assertEqual(self.o["sentFrames"], [2, 1])

    def test_the_paste_puts_each_answer_after_its_own_block(self):
        goes = [(1, "0-1", "X"), (2, "2", "B"), (2, "0-2", "Y")]
        lines = AREA_KEPT_REPLY.split("\n")
        text = ar.answer_block(AREA_KEPT_REPLY, "", [(n, "\n".join(lines[:n + 1]) if "-" in k else lines[n], t, ar.span_of(k))
                                                     for n, k, t in goes], head=False)
        self.assertLess(text.index("as a whole: X"), text.index("> 3. Third question?"))
        self.assertLess(text.index('"3. Third question?": B'), text.index("as a whole: Y"))
        self.assertLess(text.index("as a whole: Y"), text.index("> Closing paragraph."))


# A table's columns sized by hand (asked 2026-12-11), with a real mouse and pywebview's style: the line right of a
# column dragged widens it into the free room, then takes from the columns on its right, never past the replies' edge;
# nothing goes under COL_MIN; a double click fits the column; a press or drag there opens no box, draws no area,
# selects nothing; the widths come back after another session was shown and follow a narrower window.
COLS_REPLY = ("Books.\n\n| # | Author | Title | Note |\n|---|---|---|---|\n"
              "| 1 | Gabriel Garcia Marquez de la Concordia y Santander | One Hundred Years of Solitude, the long annotated edition | "
              "Read it twice, then once more with the family tree beside it on the table |\n"
              "| 2 | Sabahattin Ali | Madonna in a Fur Coat | A short one for the weekend, lent to a friend and never returned |\n\nAfter.")
COLS_SMALL = "| a | b |\n|---|---|\n| Alexander Hamilton | 2 |"


@unittest.skipUnless(EDGE and sync_playwright, "Microsoft Edge or playwright is not installed")
class ColumnsPage(PywebviewMousePage):
    o = None
    SHOT = os.environ.get("COLS_SHOT")  # a picture of the sized table, to look at

    @classmethod
    def drive(cls, pg, url):
        pg.goto(url)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        show = """([sid, id, r]) => reply.show({sid, name: "x", replies: [{id, when: "10:00", text: r}], answers: {},
          selections: [], note: "", pins: []})"""
        seen = """() => { const t = document.querySelector("#replies table"), d = t.parentElement;
          return {w: [...t.tHead.rows[0].cells].map(c => Math.round(c.getBoundingClientRect().width)),
            table: t.getBoundingClientRect().width, room: d.clientWidth, over: d.scrollWidth - d.clientWidth,
            boxes: document.querySelectorAll("#replies .ansrow").length, area: document.getElementById("area").hidden,
            tinted: document.querySelectorAll(".inarea, .copied").length, sel: getSelection().toString()}; }"""

        def line(i, row=0):  # the middle of the line right of column i, in the header (row 0) or a body row
            q = pg.locator("#replies table tr:not(.boxtr)").nth(row).locator("th, td").nth(i).bounding_box()
            return q["x"] + q["width"], q["y"] + q["height"] / 2

        def drag(i, d, row=0):
            x, y = line(i, row)
            pg.mouse.move(x - 1, y)
            pg.mouse.down()
            pg.mouse.move(x - 1 + d, y, steps=8)
            pg.mouse.up()
            pg.wait_for_timeout(50)
            return pg.evaluate(seen)

        o = {"errors": errors}
        pg.evaluate(show, ["s2", "m9", COLS_SMALL])
        pg.wait_for_timeout(80)
        o["small"] = pg.evaluate(seen)
        o["grow"] = drag(0, 90)
        pg.evaluate(show, ["s1", "m1", COLS_REPLY])
        pg.wait_for_timeout(80)
        o["start"] = pg.evaluate(seen)
        x, y = line(1, 1)
        pg.mouse.move(x + 2, y)
        pg.wait_for_timeout(500)
        o["cursor"] = pg.evaluate("([x, y]) => getComputedStyle(document.elementFromPoint(x, y)).cursor", [x + 2, y])
        o["tip"] = pg.evaluate("() => [...document.querySelectorAll('.tip')].map(t => t.textContent)")
        o["wide"] = drag(1, 120, row=1)  # from a body row
        if cls.SHOT:
            pg.mouse.move(line(1, 1)[0] - 1, line(1, 1)[1])
            pg.screenshot(path=cls.SHOT)
        pg.mouse.click(*line(1, 2))
        pg.wait_for_timeout(50)
        o["click"] = pg.evaluate(seen)
        o["min"] = drag(1, -900)
        o["max"] = drag(0, 2000)
        pg.mouse.dblclick(line(0)[0] - 1, line(0)[1])
        pg.wait_for_timeout(50)
        o["fit0"] = pg.evaluate(seen)
        pg.mouse.dblclick(line(1)[0] - 1, line(1)[1])
        pg.wait_for_timeout(50)
        o["fit"] = pg.evaluate(seen)
        o["lines"] = pg.evaluate("""() => { const c = document.querySelector("#replies tbody td:nth-child(2)"), r = document.createRange();
          r.setStart(c.firstChild, 0); r.setEnd(c.firstChild, c.firstChild.length); return r.getClientRects().length; }""")
        pg.locator("#replies thead .colgrip").nth(1).focus()
        pg.keyboard.press("ArrowLeft")
        o["key"] = pg.evaluate(seen)
        pg.evaluate(show, ["s2", "m9", COLS_SMALL])
        pg.wait_for_timeout(80)
        o["smallBack"] = pg.evaluate(seen)
        pg.evaluate(show, ["s1", "m1", COLS_REPLY])
        pg.wait_for_timeout(80)
        o["back"] = pg.evaluate(seen)
        pg.set_viewport_size({"width": 480, "height": 600})
        pg.wait_for_timeout(150)
        o["narrow"] = pg.evaluate(seen)
        pg.set_viewport_size({"width": 800, "height": 600})
        pg.wait_for_timeout(150)
        o["again"] = pg.evaluate(seen)
        pg.locator("#replies tbody tr.row td").nth(2).click()
        pg.wait_for_timeout(50)
        o["row"] = pg.evaluate(seen)
        return o

    def quiet(self, k):
        s = self.o[k]
        self.assertEqual((s["boxes"], s["area"], s["tinted"], s["sel"]), (0, True, 0, ""), k)

    def fits(self, k):
        s = self.o[k]
        self.assertLessEqual(s["table"], s["room"] + .5, (k, s))
        self.assertLessEqual(s["over"], 0, (k, s))

    def test_no_error(self):
        self.assertEqual(self.o["errors"], [])

    def test_the_line_shows_the_resize_cursor_and_says_what_it_does(self):
        self.assertEqual(self.o["cursor"], "col-resize")
        self.assertEqual(self.o["tip"], ["Drag to resize the column, double-click to fit it"])

    def test_a_narrow_table_grows_into_the_free_room(self):
        a, b = self.o["small"], self.o["grow"]
        self.assertAlmostEqual(b["w"][0] - a["w"][0], 90, delta=2)
        self.assertAlmostEqual(b["w"][1], a["w"][1], delta=1)
        self.assertAlmostEqual(b["table"] - a["table"], 90, delta=2)

    def test_a_full_table_takes_from_the_neighbour_on_the_right(self):
        a, b = self.o["start"], self.o["wide"]
        grew = b["w"][1] - a["w"][1]
        self.assertGreater(grew, 100)
        self.assertAlmostEqual(b["table"], max(a["table"], b["table"]), delta=1)
        self.assertAlmostEqual(b["w"][0], a["w"][0], delta=1)
        self.assertLess(b["w"][2], a["w"][2])
        for k in ("start", "wide", "min", "max", "fit0", "fit", "key", "back", "narrow", "again"):
            self.fits(k)

    def test_no_column_goes_under_the_minimum(self):
        self.assertAlmostEqual(self.o["min"]["w"][1], 40, delta=1)
        self.assertEqual([w >= 39 for w in self.o["max"]["w"][1:]], [True] * 3, self.o["max"]["w"])

    def test_a_press_or_drag_on_the_line_is_nothing_else(self):
        for k in ("grow", "wide", "click", "min", "max", "fit0", "fit"):
            self.quiet(k)

    def test_a_double_click_fits_the_column_to_its_longest_cell(self):
        self.assertEqual(self.o["lines"], 1)
        self.assertLess(self.o["fit0"]["w"][0], self.o["max"]["w"][0])

    def test_the_arrow_keys_resize(self):
        self.assertAlmostEqual(self.o["fit"]["w"][1] - self.o["key"]["w"][1], 16, delta=1)

    def test_kept_across_sessions_and_fitted_to_a_narrower_window(self):
        self.assertEqual(self.o["back"]["w"], self.o["key"]["w"])
        self.assertEqual(self.o["smallBack"]["w"], self.o["grow"]["w"])
        self.assertLess(self.o["narrow"]["table"], self.o["back"]["table"])
        self.assertEqual(self.o["again"]["w"], self.o["key"]["w"])

    def test_a_row_click_still_opens_its_box(self):
        self.assertEqual(self.o["row"]["boxes"], 1)

    # the code block tests it takes its setup from
    test_a_drag_on_the_code_selects_part_of_it_with_no_box_and_no_area = None
    test_ctrl_c_copies_the_selected_code_as_plain_text = None
    test_a_double_click_selects_a_word_and_a_triple_click_a_line = None
    test_a_click_in_place_opens_the_code_blocks_answer_box = None
    test_the_head_only_folds = None
    test_a_press_off_the_codes_characters_draws_the_area_at_once_inside_the_block = None


class TableRowsText(unittest.TestCase):
    """The text a table row's answer is sent as (agent-reply.py)."""

    def test_keys(self):
        self.assertEqual([ar.span_of(b) for b in ("3", "3-5", "3.2", "3.2-4", "whole", "")], [0, 3, ar.ROW, ar.ROWS, ar.WHOLE, 0])

    def test_a_rows_lead_names_its_first_cell_without_markdown(self):
        self.assertEqual(ar.row_lead("| **8** | x |", ar.ROW), 'My answer to row "8" of the table:')
        self.assertEqual(ar.row_lead('| `a "b"` :2 | x |', ar.ROW), "My answer to row \"a 'b' `:2`\" of the table:")
        self.assertEqual(ar.row_lead("|  | x |", ar.ROW), 'My answer to row "x" of the table:')  # first cell with text
        self.assertEqual(ar.row_lead("| a\\|b | x |", ar.ROW), 'My answer to row "a|b" of the table:')
        self.assertEqual(ar.row_lead("| " + "y" * 70 + " |", ar.ROW), 'My answer to row "%s…" of the table:' % ("y" * 60))
        self.assertEqual(ar.row_lead("| 9 | a |\n| 10 | b |", ar.ROWS), 'My answer to the 2 rows from "9" to "10" of the table, as a whole:')
        self.assertEqual(ar.row_lead("| | |", ar.ROW), "My answer:")

    def test_rows_answers_go_after_the_tables_last_line_in_the_order_handed(self):
        text = "| a | b |\n|---|---|\n| 1 | x |\n| 2 | y |\n| 3 | z |\nAfter."  # a line with no "|" ends the table
        out = ar.answer_block(text, "", [(3, "| 2 | y |", "two", ar.ROW), (2, "| 1 | x |", "one", ar.ROW),
                                         (4, "| 2 | y |\n| 3 | z |", "both", ar.ROWS)], head=False)
        self.assertEqual(out, "> | a | b |\n> |---|---|\n> | 1 | x |\n> | 2 | y |\n> | 3 | z |\n\n"
                              'My answer to row "2" of the table: two\n\nMy answer to row "1" of the table: one\n\n'
                              'My answer to the 2 rows from "2" to "3" of the table, as a whole: both\n\n> After.')

    def test_a_row_answer_inside_a_pinned_area_stays_with_it(self):
        area = ar.area_of("m1#1-3")
        self.assertTrue(ar.inside("m1#2.3", area))
        self.assertTrue(ar.inside("m1#2.1-2", area))
        self.assertFalse(ar.inside("m1#4.1", area))
        self.assertEqual(ar.stale({"m1#2.3": {"at": 1, "sent": True}, "m1#5.1": {"at": 1, "sent": True}}, 5, {"m1#1-3"}), ["m1#5.1"])

    def test_framed_rows_are_a_pinned_part_holding_their_rows_answers(self):
        rows = ar.area_of("m1#2.2-4")
        self.assertEqual(rows, ("m1", 2, 2, 4))
        self.assertEqual(ar.reply_of("m1#2.2-4"), "m1")
        self.assertTrue(ar.inside("m1#2.2", rows) and ar.inside("m1#2.4", rows) and ar.inside("m1#2.3-4", rows))
        self.assertFalse(ar.inside("m1#2.1", rows) or ar.inside("m1#2.5", rows) or ar.inside("m1#2.1-3", rows))
        self.assertFalse(ar.inside("m1#2", rows) or ar.inside("m1#3.2", rows) or ar.inside("m1#2-2", rows) or ar.inside("m1#whole", rows))
        gone = {"m1#2.3": {"at": 1, "sent": True}, "m1#2.2-4": {"at": 1, "sent": True}, "m1#2": {"at": 1, "sent": True}, "m1#2.5": {"at": 1, "sent": True}}
        self.assertEqual(sorted(ar.stale(gone, 5, {"m1#2.2-4"})), ["m1#2", "m1#2.5"])  # the table's own goes
        self.assertEqual(sorted(ar.stale(gone, None, {"m2"}, "m1#2.2-4")), ["m1#2.2-4", "m1#2.3"])  # unpinned

    def test_framed_rows_chip_words_name_the_first_and_last_rows(self):
        clip = "| # | Topic |\n|---|---|\n| **9** | a |\n| 10 \"x\" | b |"
        self.assertEqual(ar.area_label(clip), "Rows \"9\" to \"10 'x'\" of the table")
        self.assertEqual(ar.area_label("| a | b |\nplain"), "a b")  # no dash row: a line as before
        one = "| # | Topic |\n|---|---|\n| **9** | a |"
        self.assertEqual(ar.area_label(one, "m1#2.3"), 'Row "9" of the table')  # one row pinned from its box
        self.assertEqual(ar.area_label(clip, "m1#2.1-2"), "Rows \"9\" to \"10 'x'\" of the table")
        self.assertEqual(ar.area_label(clip, "m1#2"), "# Topic")  # a table pinned whole: its words, not rows

    def test_a_pinned_rows_part_keeps_its_markdown_across_a_restart(self):
        with tempfile.TemporaryDirectory(prefix="claude-plus-test-") as d:
            path = os.path.join(d, "pins.json")
            pins = ar.Pins(path)
            self.assertEqual(pins.add("s1", "m1#2.2-4", 100, "reply", 1, "| h |\n|---|\n| a |\n| b |"), "added")
            again = ar.Pins(path).get("s1")
            self.assertEqual(again[0]["id"], "m1#2.2-4")
            self.assertEqual(again[0]["area"], "| h |\n|---|\n| a |\n| b |")
            self.assertTrue(pins.move("s1", "m1#2.2-4", "m1#2.1-4", "| h |\n|---|\n| z |\n| a |\n| b |"))
            self.assertEqual([(p["id"], p["area"].count("\n")) for p in ar.Pins(path).get("s1")], [("m1#2.1-4", 4)])

    def test_the_area_copy_of_rows(self):
        P = panel_methods("seen", "reply_text")
        text = "| a | b |\n|---|---|\n| 2 | y |\n| 3 | z |"
        out = ar.area_copy(text, [(2, "| 2 | y |", "own", ar.span_of("1.2")), (3, "| 2 | y |\n| 3 | z |", "all", ar.span_of("1.2-3"))])
        self.assertEqual(out, "> | a | b |\n> |---|---|\n> | 2 | y |\n> | 3 | z |\n\n"
                              'My answer to row "2" of the table: own\n\n'
                              'My answer to the 2 rows from "2" to "3" of the table, as a whole: all')


# The sideways bar kept in sight (asked 2026-12-13), with a real mouse (Playwright, headless Edge, pywebview's style):
# a table wider than the replies whose bottom is below the visible area gets its sideways bar at the visible area's
# bottom edge, as wide as the block, driving it and driven by it; it goes once the block's own bar is in sight, for lines
# that fit, when the window is folded and over an answer box; a vertical wheel on it scrolls the replies. A code block
# wraps its lines since 2026-12-18, so it never gets one.
STICKY_CODE = "\n".join("line %02d " % i + "x" * 260 + " end" for i in range(60))
STICKY_TABLE = ("| " + " | ".join("column %d" % c for c in range(40)) + " |\n|" + "---|" * 40 + "\n" +
                "\n".join("| " + " | ".join("r%02d c%d" % (i, c) for c in range(40)) + " |" for i in range(30)))
STICKY_REPLY = "Run this.\n\n```text\n" + STICKY_CODE + "\n```\n\nThen this table.\n\n" + STICKY_TABLE + "\n\nDone."


class StickyBarPage(unittest.TestCase):
    o = None
    IGNORE = ["--hide-scrollbars"]  # headless hides them; the real window has them

    @classmethod
    def setUpClass(cls):
        PywebviewMousePage.setUpClass.__func__(cls)  # the same page and browser, this class's drive()
    SHOT = os.environ.get("STICKY_SHOT")  # pictures to look at: <name>-code.png, -table.png, -end.png

    @classmethod
    def drive(cls, pg, url):
        pg.goto(url)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        show = """([sid, id, r]) => reply.show({sid, name: "x", replies: [{id, when: "10:00", text: r}], answers: {},
          selections: [], note: "", pins: []})"""
        seen = """sel => { const h = document.getElementById("hbar"), b = document.getElementById("body"), t = document.querySelector(sel);
          const r = b.getBoundingClientRect(), q = h.getBoundingClientRect(), e = t && t.getBoundingClientRect();
          return {shown: !h.hidden, bot: Math.round(q.bottom), view: Math.round(r.top + b.clientTop + b.clientHeight),
            left: Math.round(q.left), width: Math.round(q.width), tleft: t ? Math.round(e.left + t.clientLeft) : null,
            twidth: t ? t.clientWidth : null, hx: h.scrollLeft, tx: t ? t.scrollLeft : null, top: b.scrollTop,
            boxes: document.querySelectorAll("#replies .ansrow").length, area: document.getElementById("area").hidden,
            sel: getSelection().toString(), wrap: t ? getComputedStyle(t).whiteSpace : null}; }"""
        o = {"errors": errors}

        def shot(name):
            if cls.SHOT:
                pg.screenshot(path="%s-%s.png" % (cls.SHOT, name))

        def thumb():  # the middle of #hbar's thumb, near its left end
            q = pg.locator("#hbar").bounding_box()
            return q["x"] + 20, q["y"] + q["height"] / 2

        pg.evaluate(show, ["s1", "m1", STICKY_REPLY])
        pg.wait_for_timeout(120)
        # the long code block wraps its lines (2026-12-18): nothing to scroll sideways, so no bar of any kind
        o["code"] = pg.evaluate(seen, "#replies .code pre")
        o["code"]["over"] = pg.evaluate("() => { const p = document.querySelector('#replies .code pre'); return [p.scrollWidth - p.clientWidth, p.offsetHeight - p.clientHeight]; }")
        shot("code")
        pg.evaluate("""() => { const b = document.getElementById("body"), t = document.querySelector("#replies div.table");
          b.scrollTop += t.getBoundingClientRect().top - b.getBoundingClientRect().top - 40; }""")
        pg.wait_for_timeout(120)
        o["table"] = pg.evaluate(seen, "#replies div.table")
        shot("table")
        x, y = thumb()
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x + 120, y, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(80)
        o["tdragged"] = pg.evaluate(seen, "#replies div.table")
        q = pg.locator("#replies div.table").bounding_box()
        pg.mouse.move(q["x"] + 200, q["y"] + 100)
        pg.mouse.wheel(120, 0)  # a touchpad's sideways swipe on the table itself
        pg.wait_for_timeout(120)
        o["swiped"] = pg.evaluate(seen, "#replies div.table")
        top = pg.evaluate("() => document.getElementById('body').scrollTop")
        pg.mouse.move(*thumb())
        pg.mouse.wheel(0, 100)  # an up-and-down wheel on the bar scrolls the replies
        pg.wait_for_timeout(120)
        o["wheeled"] = pg.evaluate(seen, "#replies div.table")
        o["wheeled"]["before"] = top
        pg.set_viewport_size({"width": 640, "height": 600})
        pg.wait_for_timeout(150)
        o["narrow"] = pg.evaluate(seen, "#replies div.table")
        pg.set_viewport_size({"width": 800, "height": 600})
        pg.wait_for_timeout(150)
        # a row's answer box under the bar: the bar stays away while it is there
        at = pg.evaluate("""() => { const b = document.getElementById("body"), v = b.getBoundingClientRect().top + b.clientHeight;
          const t = b.getBoundingClientRect().top;
          const rows = [...document.querySelectorAll("#replies tbody tr.row")].filter(r => { const q = r.getBoundingClientRect(); return q.top > t && q.bottom < v - 40; });
          const d = document.querySelector("#replies div.table").getBoundingClientRect();
          const c = [...rows[0].cells].map(c => c.getBoundingClientRect()).find(c => c.left >= d.left && c.right <= d.right);
          return [c.left + c.width / 2, c.top + c.height / 2]; }""")  # the table is scrolled sideways: the middle of a cell in sight, off the column grips
        pg.mouse.click(*at)
        pg.wait_for_timeout(120)
        pg.evaluate("""() => { const b = document.getElementById("body"), a = document.querySelector("#replies .ans");
          b.scrollTop += a.getBoundingClientRect().bottom - (b.getBoundingClientRect().top + b.clientHeight) + 3; }""")
        pg.wait_for_timeout(120)
        o["overbox"] = pg.evaluate(seen, "#replies div.table")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(120)
        pg.evaluate("""() => { const b = document.getElementById("body"), t = document.querySelector("#replies div.table");
          b.scrollTop += t.getBoundingClientRect().top - b.getBoundingClientRect().top - 40; }""")
        pg.evaluate(show, ["s1", "m1", STICKY_REPLY + "\n\nMore text came."])  # a live update of the same reply
        pg.wait_for_timeout(120)
        o["redrawn"] = pg.evaluate(seen, "#replies div.table")
        pg.evaluate("""() => { const b = document.getElementById("body"), t = document.querySelector("#replies div.table");
          b.scrollTop += t.getBoundingClientRect().bottom - (b.getBoundingClientRect().top + b.clientHeight) + 30; }""")
        pg.wait_for_timeout(120)
        o["end"] = pg.evaluate(seen, "#replies div.table")  # the table's own bar in sight: #hbar gone
        shot("end")
        pg.evaluate("() => { document.body.classList.add('folded'); dispatchEvent(new Event('resize')); }")
        pg.wait_for_timeout(120)
        o["folded"] = pg.evaluate(seen, "#replies div.table")
        pg.evaluate("() => { document.body.classList.remove('folded'); dispatchEvent(new Event('resize')); }")
        pg.evaluate(show, ["s2", "m2", "Short.\n\n```text\n" + "\n".join("ok %d" % i for i in range(60)) + "\n```"])
        pg.wait_for_timeout(120)
        o["fits"] = pg.evaluate(seen, "#replies .code pre")
        return o

    def at_bottom(self, k):
        s = self.o[k]
        self.assertTrue(s["shown"], (k, s))
        self.assertLessEqual(abs(s["bot"] - s["view"]), 1, (k, s))  # on the visible area's bottom edge
        self.assertLessEqual(abs(s["left"] - s["tleft"]), 1, (k, s))  # as wide as the block, over it
        self.assertLessEqual(abs(s["width"] - s["twidth"]), 1, (k, s))

    def test_no_error(self):
        self.assertEqual(self.o["errors"], [])

    def test_a_long_code_block_wraps_and_shows_no_sideways_bar(self):
        c = self.o["code"]  # 60 lines of 260 characters, below the visible bottom: no #hbar, no bar of its own
        self.assertEqual((c["shown"], c["wrap"], c["over"]), (False, "pre-wrap", [0, 0]), c)

    def test_a_wide_table_has_its_bar_at_the_bottom_of_the_visible_area(self):
        self.at_bottom("table")

    def test_dragging_the_bar_scrolls_the_table_and_nothing_else(self):
        s = self.o["tdragged"]
        self.assertGreater(s["tx"], 80, s)
        self.assertEqual(s["hx"], s["tx"])
        self.assertEqual((s["boxes"], s["area"], s["sel"]), (0, True, ""))

    def test_a_sideways_swipe_on_the_table_moves_the_bar_too(self):
        a, b = self.o["tdragged"], self.o["swiped"]
        self.assertGreater(b["tx"], a["tx"], b)
        self.assertEqual(b["hx"], b["tx"])

    def test_an_up_and_down_wheel_on_the_bar_scrolls_the_replies(self):
        self.assertGreater(self.o["wheeled"]["top"], self.o["wheeled"]["before"])
        self.at_bottom("wheeled")

    def test_the_bar_goes_once_the_blocks_own_bar_is_in_sight(self):
        self.assertFalse(self.o["end"]["shown"], self.o["end"])

    def test_a_narrower_window_narrows_the_bar(self):
        self.at_bottom("narrow")
        self.assertLess(self.o["narrow"]["width"], self.o["table"]["width"])

    def test_the_bar_never_covers_an_answer_box(self):
        self.assertEqual(self.o["overbox"]["boxes"], 1)
        self.assertFalse(self.o["overbox"]["shown"], self.o["overbox"])

    def test_a_redraw_keeps_it(self):
        self.at_bottom("redrawn")

    def test_folded_or_fitting_shows_none(self):
        self.assertFalse(self.o["folded"]["shown"])
        self.assertFalse(self.o["fits"]["shown"], self.o["fits"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
