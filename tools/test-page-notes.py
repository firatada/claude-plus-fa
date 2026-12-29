# Page Notes (trial, memory/page-notes.md): the server that serves page-notes.js, the bookmark, and the toolbar on real
# pages in headless Edge. Nothing here touches the maintainer's browser, clipboard or the panel; every server is a
# throwaway on a free port of 127.0.0.1, and the clipboard is a stub inside the test page.
#   - the server: bound to 127.0.0.1 only; served to a localhost Origin (its Access-Control-Allow-Origin naming it),
#     refused to any other Origin, to "null", to a Host that is not its own (DNS rebinding), to a request with neither
#     Origin nor a local Referer; one path only; a taken port says so;
#   - the toolbar on a plain page: the bookmark starts it in a shadow root; Add Note outlines and takes a click that the
#     page never hears; the note box saves on Enter, refuses an empty note, cancels on Esc; markers are numbered; Copy
#     gives one text with the page, each selector (unique, pointing at the clicked element), tag, text, size and
#     position and the note; a second start adds no second toolbar; a reload keeps the notes; Clear asks first; X
#     removes it;
#   - a page that already holds the toolbar's element, and one that mounts Agentation: no toolbar, one sentence;
#   - a page that is not on this computer (a host routed by the test): one sentence, no toolbar, no request to the
#     server, and the browser's own request with that Origin refused (the guards: they fail if the localhost-only rule
#     is removed from the bookmark, the script or the server);
#   - a page with a strict CSP: what happens is recorded (the bookmark's script blocked, its sentence), then the
#     console's way (the whole script evaluated as the DevTools console would) works there.
#   - the panel's Settings row (agent-panel.html, a stub bridge): the link carries the bookmark, a click on it runs
#     nothing in the panel, Copy and Copy for the Console call the panel and show its line.
#   - opened from Field Agents (memory/page-notes.md § Opened from Field Agents): the Hub (a token handed out once, to
#     the origin it was set aside for; kept across a restart; Send refused without it, to another origin, to a session
#     it does not name, empty, too long; control characters stripped), its paths over HTTP (other origins and hosts
#     refused, the event stream counted open and closed by the panel), the address bar's check, the bookmarks read
#     from both files, press() refusing before any window is touched, and the panel's half (which sessions a server's
#     page may send to, the button's states, the line for each refusal, Send taken only from the page in front and
#     through the reply's own paste without Enter). The browser half runs in tools/test-page-notes-e2e.py.
# Run: python -I tools/test-page-notes.py   (PAGE_NOTES_SHOTS=<folder> keeps a picture of each state)
import ast, http.client, http.server, importlib.util, json, os, re, shutil, socket, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"))
             if os.path.exists(p)), None)
SHOTS = os.environ.get("PAGE_NOTES_SHOTS")


def load():
    spec = importlib.util.spec_from_file_location("agent_panel_notes", os.path.join(ROOT, "agent-panel-notes.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


notes = load()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def get(port, path="/page-notes.js", host=None, origin=None, referer=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.putrequest("GET", path, skip_host=True)
    c.putheader("Host", host if host is not None else "127.0.0.1:%d" % port)
    if origin is not None:
        c.putheader("Origin", origin)
    if referer is not None:
        c.putheader("Referer", referer)
    c.endheaders()
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, r.getheader("Access-Control-Allow-Origin"), body


class Rules(unittest.TestCase):
    def test_local_origins(self):
        for o in ("http://localhost:5173", "https://localhost", "http://127.0.0.1:3000", "http://[::1]:8080",
                  "http://LOCALHOST:1", "http://localhost:3000/some/page?x=1"):
            self.assertTrue(notes.local_origin(o), o)
        for o in ("null", "", None, "https://example.com", "http://localhost.example.com", "http://127.0.0.2",
                  "file:///C:/x.html", "http://evil.com#localhost", "chrome-extension://abc", "http://[::2]:80",
                  "http://localhost@evil.com"):
            self.assertFalse(notes.local_origin(o), o)

    def test_judge(self):
        p = notes.PORT
        self.assertEqual(notes.judge("/page-notes.js?v=1", "127.0.0.1:%d" % p, "http://localhost:5173", None),
                         (200, "http://localhost:5173"))
        self.assertEqual(notes.judge("/page-notes.js", "localhost:%d" % p, None, "http://127.0.0.1:8000/a"), (200, None))
        self.assertEqual(notes.judge("/page-notes.js", "127.0.0.1:%d" % p, "https://example.com", None)[0], 403)
        self.assertEqual(notes.judge("/page-notes.js", "127.0.0.1:%d" % p, "null", "http://localhost/")[0], 403)
        self.assertEqual(notes.judge("/page-notes.js", "evil.test:%d" % p, "http://localhost:5173", None)[0], 403)
        self.assertEqual(notes.judge("/page-notes.js", "127.0.0.1:%d" % p, None, None)[0], 403)
        self.assertEqual(notes.judge("/other", "127.0.0.1:%d" % p, "http://localhost", None)[0], 404)

    def test_bookmark_line(self):
        line = notes.bookmark()
        self.assertTrue(line.startswith("javascript:"))
        self.assertIn("http://127.0.0.1:%d/page-notes.js" % notes.PORT, line)
        self.assertIn(r"^(localhost|127\.0\.0\.1|\[::1\])$", line)  # the guard: the bookmark checks the host first
        self.assertIn("crossOrigin='anonymous'", line)  # so the browser always sends Origin
        self.assertNotIn("\n", line)
        with open(os.path.join(ROOT, "page-notes.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn(r"/^(localhost|127\.0\.0\.1|\[::1\])$/", js)  # the guard in the script itself
        self.assertNotRegex(js, r"\.innerHTML\s*=|\.outerHTML\s*=|insertAdjacentHTML|document\.write")
        self.assertEqual(notes.console_text(), js)

    def test_wired_into_install_and_settings(self):
        with open(os.path.join(ROOT, "agent-panel-update.py"), encoding="utf-8") as f:
            up = f.read()
        self.assertIn('("agent-panel-notes.py", ".claude/agent-panel-notes.py", "panel")', up)
        self.assertIn('("page-notes.js", ".claude/page-notes.js", "panel")', up)
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            un = f.read()
        self.assertIn('"agent-panel-notes.py"', un)
        self.assertIn('"page-notes.js"', un)
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            pyw = f.read()
        self.assertIn("start_notes(self)  #", pyw)
        self.assertIn("notes_row(),", pyw)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.srv, why = notes.start(cls.port)
        assert cls.srv, why

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_bound_to_loopback_only(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_served_to_a_local_origin(self):
        status, allow, body = get(self.port, origin="http://localhost:5173")
        self.assertEqual(status, 200)
        self.assertEqual(allow, "http://localhost:5173")
        with open(os.path.join(ROOT, "page-notes.js"), "rb") as f:
            self.assertEqual(body, f.read())

    def test_refused_to_any_other_origin_or_host(self):
        for kw in ({"origin": "https://example.com"}, {"origin": "null"}, {},
                   {"referer": "https://example.com/page"},
                   {"origin": "http://localhost:5173", "host": "evil.test:%d" % self.port},
                   {"origin": "http://localhost:5173", "host": "127.0.0.1"}):
            status, allow, body = get(self.port, **kw)
            self.assertEqual(status, 403, kw)
            self.assertIsNone(allow, kw)
            self.assertNotIn(b"__claudePageNotes", body, kw)

    def test_one_path_only(self):
        self.assertEqual(get(self.port, path="/", origin="http://localhost")[0], 404)
        self.assertEqual(get(self.port, path="/agent-panel-notes.py", origin="http://localhost")[0], 404)

    def test_a_taken_port_says_so(self):
        srv, why = notes.start(self.port)
        self.assertIsNone(srv)
        self.assertIn("port %d" % self.port, why)


def post(port, path, body, origin="http://localhost:5173", host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    c.putrequest("POST", path, skip_host=True)
    c.putheader("Host", host if host is not None else "127.0.0.1:%d" % port)
    if origin is not None:
        c.putheader("Origin", origin)
    c.putheader("Content-Type", "text/plain")
    c.putheader("Content-Length", str(len(data)))
    c.endheaders()
    c.send(data)
    r = c.getresponse()
    out = r.read()
    c.close()
    try:
        return r.status, json.loads(out or b"null")
    except ValueError:
        return r.status, out


SESS = [{"sid": "s1", "name": "shop"}, {"sid": "s2", "name": "shop (2)"}]


class Hub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-notes-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = os.path.join(self.tmp, "page-notes.json")
        self.sent = []
        self.hub = notes.Hub(store=self.store, on_send=lambda sid, text, origin: (
            self.sent.append((sid, text, origin)), {"t": "Pasted.", "err": False})[1])

    def test_token_once_and_only_to_its_origin(self):
        tok = self.hub.expect(5173, SESS)
        self.assertEqual(self.hub.hello("http://localhost:8000", "a"), {"token": None, "sessions": []})
        got = self.hub.hello("http://localhost:5173", "a")
        self.assertEqual((got["token"], got["sessions"]), (tok, SESS))
        self.assertIsNone(self.hub.hello("http://localhost:5173", "b")["token"])  # handed out once
        self.assertTrue(self.hub.bound(tok, "http://localhost:5173"))
        self.assertFalse(self.hub.bound(tok, "http://127.0.0.1:5173"))  # bound to the very origin that took it

    def test_a_press_too_long_ago_hands_out_nothing(self):
        old = notes.HELLO_FOR
        notes.HELLO_FOR = 0.05
        self.addCleanup(setattr, notes, "HELLO_FOR", old)
        self.hub.expect(5173, SESS)
        time.sleep(0.1)
        self.assertIsNone(self.hub.hello("http://localhost:5173", "a")["token"])

    def test_a_restarted_panel_knows_the_token(self):
        tok = self.hub.expect(5173, SESS)
        self.hub.hello("http://localhost:5173", "a")
        again = notes.Hub(store=self.store)
        self.assertTrue(again.bound(tok, "http://localhost:5173"))
        with open(self.store, encoding="utf-8") as f:  # one not seen for TOKEN_DAYS, or not local, is forgotten
            d = json.load(f)
        d["old"] = {"origin": "http://localhost:1", "sessions": [], "seen": time.time() - 8 * 86400}
        d["far"] = {"origin": "https://example.com", "sessions": [], "seen": time.time()}
        with open(self.store, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertEqual(set(notes.Hub(store=self.store).tokens), {tok})

    def test_send_checks(self):
        tok = self.hub.expect(5173, SESS)
        self.hub.hello("http://localhost:5173", "a")
        o = "http://localhost:5173"
        for body, origin, words in (({"t": "", "sid": "s1", "text": "x"}, o, "opened from Field Agents"),
                                    ({"t": tok, "sid": "s1", "text": "x"}, "http://localhost:8000", "opened from"),
                                    ({"t": tok, "sid": "s9", "text": "x"}, o, "not one this page may send to"),
                                    ({"t": tok, "sid": "s1", "text": "  "}, o, "No notes yet"),
                                    ({"t": tok, "sid": "s1", "text": 5}, o, "No notes yet"),
                                    ({"t": tok, "sid": "s1", "text": "x" * (notes.SEND_MAX + 1)}, o, "Too long")):
            r = self.hub.send(origin, body)
            self.assertTrue(r["err"], body)
            self.assertIn(words, r["t"], body)
        self.assertEqual(self.sent, [])
        r = self.hub.send(o, {"t": tok, "sid": "s2", "text": "a\r\nb\x1b[31m\u202eevil\u200b\tc"})
        self.assertFalse(r["err"])
        self.assertEqual(self.sent, [("s2", "a\nb[31mevil\tc", o)])

    def test_clean_text(self):
        self.assertEqual(notes.clean_text("a\r\nb\rc\x00d\x7f\u2066e\u200ff\tg"), "a\nb\ncdef\tg")
        self.assertIsNone(notes.clean_text(None))

    def test_paths_over_http(self):
        port = free_port()
        srv, why = notes.start(port, hub=self.hub)
        self.assertTrue(srv, why)
        self.addCleanup(lambda: (self.hub.stop(), srv.shutdown(), srv.server_close()))
        tok = self.hub.expect(5173, SESS)
        self.assertEqual(post(port, "/hello", {"id": "x"}, origin="https://example.com")[0], 403)
        self.assertEqual(post(port, "/hello", {"id": "x"}, origin=None)[0], 403)
        self.assertEqual(post(port, "/hello", {"id": "x"}, host="evil.test:%d" % port)[0], 403)
        self.assertEqual(post(port, "/nothing", {}, )[0], 404)
        self.assertEqual(post(port, "/send", b"not json")[0], 400)
        try:  # refused unread: the answer, or the connection reset under the body still being sent
            self.assertEqual(post(port, "/send", b"x" * (notes.BODY_MAX + 1))[0], 413)
        except ConnectionError:
            pass
        st, r = post(port, "/hello", {"id": "x"})
        self.assertEqual((st, r["token"]), (200, tok))
        # the event stream: counted open while it lasts, ended by the panel's close
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.putrequest("GET", "/live?id=x&t=" + tok, skip_host=True)
        c.putheader("Host", "127.0.0.1:%d" % port)
        c.putheader("Origin", "http://localhost:5173")
        c.endheaders()
        resp = c.getresponse()
        self.assertEqual(resp.getheader("Content-Type"), "text/event-stream")
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), "http://localhost:5173")
        end = time.time() + 2
        while not self.hub.open_ports() and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(self.hub.open_ports(), {5173: 1})
        self.assertEqual(self.hub.close(5173), 1)
        self.assertIn(b"event: close", resp.read())
        c.close()
        end = time.time() + 2
        while self.hub.open_ports() and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(self.hub.open_ports(), {})
        st, r = post(port, "/send", {"t": tok, "sid": "s1", "text": "note"})
        self.assertEqual((st, r["err"]), (200, False))
        st, r = post(port, "/send", {"t": tok, "sid": "s1", "text": "note"}, origin="http://localhost:9999")
        self.assertTrue(r["err"])


class Press(unittest.TestCase):
    def test_on_server(self):
        for a in ("localhost:5199", "localhost:5199/checkout?x=1", "127.0.0.1:5199", "http://[::1]:5199/",
                  "https://localhost:5199"):
            self.assertTrue(notes.on_server(a, 5199), a)
        for a in ("localhost:51990", "localhost:519", "evil.com/localhost:5199", "localhost.evil.com:5199",
                  "pay now localhost:5199", "", None, "file:///C:/localhost:5199", "localhost:5199@evil.com"):
            self.assertFalse(notes.on_server(a, 5199), a)
        self.assertTrue(notes.on_server("https://localhost", 443))

    def profile(self, name, roots):
        tmp = tempfile.mkdtemp(prefix="claude-plus-test-notes-")
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "Default"))
        with open(os.path.join(tmp, "Default", name), "w", encoding="utf-8") as f:
            json.dump({"roots": roots}, f)
        return [("chrome.exe", tmp)]

    def test_marks_from_both_files(self):
        line = notes.bookmark(4242)
        u = lambda n, url=line: {"type": "url", "name": n, "url": url}
        f = lambda n, ch: {"type": "folder", "name": n, "children": ch}
        dirs = self.profile("AccountBookmarks", {  # a synced Chrome profile keeps its bar here alone
            "bookmark_bar": f("Bar", [u("Page Notes", "javascript:other"), u("Page Notes"),
                                      f("Tools", [f("Dev", [u("Notes")])])]),
            "other": f("Other", [u("Elsewhere")])})
        got = sorted((m["name"], tuple(m["folders"]) if m["folders"] is not None else None, m["rank"])
                     for m in notes.marks(4242, dirs))
        self.assertEqual(got, [("Elsewhere", None, 0), ("Notes", ("Tools", "Dev"), 0), ("Page Notes", (), 1)])
        self.assertEqual(notes.marks(4243, dirs), [])  # another port's bookmark is not this server's

    def test_refused_before_any_window(self):
        line = notes.bookmark(4242)
        f = lambda n, ch: {"type": "folder", "name": n, "children": ch}
        none = self.profile("Bookmarks", {"bookmark_bar": f("Bar", [])})
        self.assertEqual(notes.press(5199, dirs=none, port=4242, pids={0})["why"], "no bookmark")
        other = self.profile("Bookmarks", {"bookmark_bar": f("Bar", []), "other": f("Other", [
            {"type": "url", "name": "Page Notes", "url": line}])})
        self.assertEqual(notes.press(5199, dirs=other, port=4242, pids={0})["why"], "not on the bar")
        bar = self.profile("Bookmarks", {"bookmark_bar": f("Bar", [{"type": "url", "name": "Page Notes", "url": line}])})
        opened = []
        r = notes.press(5199, dirs=bar, port=4242, pids={0}, title="x")  # no window of these processes: nothing pressed
        self.assertEqual((r["ok"], r["why"], opened), (False, "no tab", []))

    def test_the_window_in_front_must_be_a_browser_showing_the_page(self):
        self.assertFalse(notes.front_shows(0, 5199))

    def test_page_title(self):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(s, *a):
                pass

            def do_GET(s):
                b = b"<html><head><title>  Shop\n checkout </title></head></html>"
                s.send_response(200)
                s.send_header("Content-Length", str(len(b)))
                s.end_headers()
                s.wfile.write(b)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        self.assertEqual(notes.page_title(srv.server_address[1]), "Shop checkout")
        self.assertIsNone(notes.page_title(free_port()))


PANEL_NAMES = ("in_folder", "wait_for", "notes_refusal", "ok", "err", "where_of", "NOTES_OPEN_WAIT",
               "NOTES_CLOSE_WAIT")
PANEL_METHODS = ("notes_sessions", "notes_state", "notes_head", "notes_changed", "notes_toggle", "notes_send")


def panel_half():
    """The panel's Page Notes code out of agent-panel.pyw by ast (the .pyw is never imported: its one-instance mutex
    would raise the running panel), its methods on a class of their own."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in PANEL_NAMES or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in PANEL_NAMES for t in n.targets)]
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
    meths = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in PANEL_METHODS]
    keep.append(ast.ClassDef(name="Half", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[]))
    ns = {"os": os, "json": json, "time": time, "append_log": lambda *a: None, "PANEL_LOG": None,
          "bring_front": lambda h: None, "NOTES": {"mod": None, "srv": None, "why": None, "hub": None}}
    exec(compile(ast.fix_missing_locations(ast.Module(body=keep, type_ignores=[])), "agent-panel.pyw", "exec"), ns)
    return ns


class FakeServers:
    def __init__(self, rows):
        self.rows = rows

    def view(self, *a):
        return {"rows": self.rows}


class PanelHalf(unittest.TestCase):
    def setUp(self):
        self.ns = ns = panel_half()
        ns["NOTES_OPEN_WAIT"], ns["NOTES_CLOSE_WAIT"] = 0.6, 0.6
        self.hub = notes.Hub()
        self.presses = []
        fake = type("M", (), {})()
        fake.press = lambda port, **kw: (self.presses.append((port, kw)), self.answer)[1]
        fake.front_shows = lambda hwnd, port: self.front
        fake.port_of = notes.port_of
        ns["NOTES"].update(mod=fake, srv=object(), hub=self.hub)
        self.answer, self.front = {"ok": True}, True
        p = self.p = ns["Half"]()
        p.notes_busy, p.notes_unknown, p.pushes = {}, {}, []
        p.push = lambda: p.pushes.append(1)
        p.events = type("Q", (), {"put": lambda s, e: None})()
        p.sessions = [
            {"id": "a", "name": "shop", "cwd": "C:\\work\\shop", "distro": None, "status": "idle", "pid": 1},
            {"id": "b", "title": "shop web", "cwd": "C:\\work\\shop\\web", "distro": None, "status": "busy", "pid": 2},
            {"id": "c", "name": "other", "cwd": "C:\\work\\other", "distro": None, "status": "idle", "pid": 3},
            {"id": "d", "name": "run", "cwd": "C:\\work\\shop", "distro": None, "status": "busy", "pid": 4,
             "headless": True},
            {"id": "e", "name": "closed", "cwd": "C:\\work\\shop", "distro": None, "status": None, "pid": None}]
        p.find = lambda sid: next((s for s in p.sessions if s["id"] == sid), None)
        p.servers = FakeServers([{"port": 5173, "name": "shop-web", "folder": "C:\\work\\shop\\web"},
                                 {"port": 8000, "name": "api", "folder": "Ubuntu: /home/x/api", "wsl": True}])
        self.sends = []
        p.reply_send = lambda sid, answers, raw=None: (self.sends.append((sid, answers, raw)),
                                                        {"t": "Pasted.", "err": False})[1]
        ns["user32"] = type("U", (), {"GetForegroundWindow": staticmethod(lambda: 77)})()

    def test_which_sessions_a_servers_page_may_send_to(self):
        got = self.p.notes_sessions("C:\\work\\shop\\web")
        self.assertEqual(got, [{"sid": "a", "name": "shop"}, {"sid": "b", "name": "shop web"}])
        self.assertEqual(self.p.notes_sessions("C:\\WORK\\SHOP\\WEB\\src"), got)  # inside it, any case
        self.assertEqual(self.p.notes_sessions("C:\\work\\shopping"), [])
        self.assertEqual(self.p.notes_sessions("Ubuntu: /home/x/api"), [])  # a WSL folder: Copy only
        self.assertTrue(self.ns["in_folder"]("C:\\a\\b", "C:\\a"))
        self.assertFalse(self.ns["in_folder"]("C:\\ab", "C:\\a"))

    def test_open_then_close(self):
        def connect():
            time.sleep(0.2)
            self.box = self.hub.connect("x", "http://localhost:5173", None)
        self.answer = {"ok": True, "how": "shown"}
        threading.Thread(target=connect).start()
        self.assertEqual(self.p.notes_state(5173), "closed")
        r = self.p.notes_toggle(5173)
        self.assertEqual((r["err"], r["t"]), (False, "Page Notes is open on localhost:5173."))
        self.assertEqual(self.presses[0][0], 5173)
        self.assertEqual(self.hub.pending[-1]["sessions"], [{"sid": "a", "name": "shop"}, {"sid": "b", "name": "shop web"}])
        self.assertEqual(self.p.notes_state(5173), "open")
        threading.Thread(target=lambda: (self.box.get(), self.hub.disconnect("x", self.box))).start()
        r = self.p.notes_toggle(5173)
        self.assertEqual(r["t"], "Closed Page Notes on localhost:5173. Your notes stay in the page.")
        self.assertEqual(len(self.presses), 1)  # closing presses nothing
        self.assertEqual(self.p.notes_state(5173), "closed")

    def test_the_reply_window_names_its_session_alone(self):
        self.answer = {"ok": False, "why": "no tab"}
        self.p.notes_toggle(5173, sid="b")
        self.assertEqual(self.hub.pending[-1]["sessions"], [{"sid": "b", "name": "shop web"}])
        head = self.p.notes_head(self.p.sessions[0])
        self.assertEqual(head, {"ports": [{"port": 5173, "name": "shop-web", "state": "closed"}]})
        self.assertEqual(self.p.notes_head(self.p.sessions[2]), {"ports": []})

    def test_pressed_but_never_answered_is_unknown(self):
        self.answer = {"ok": True}
        r = self.p.notes_toggle(5173)
        self.assertTrue(r["err"])
        self.assertIn("did not answer", r["t"])
        self.assertEqual(self.p.notes_state(5173), "unknown")  # never shown closed or open

    def test_each_refusal_has_its_line(self):
        for why, words in (("no bookmark", "Copy the Bookmark"), ("not on the bar", "onto the bar"),
                           ("hidden", "behind »"), ("bar hidden", "Ctrl+Shift+B"), ("menu item not found", "folder"),
                           ("not the server", "nothing was pressed"), ("no tab", "Chrome or Edge"),
                           ("failed: X", "could not be pressed")):
            self.answer = {"ok": False, "why": why}
            r = self.p.notes_toggle(5173)
            self.assertTrue(r["err"], why)
            self.assertIn(words, r["t"], why)
            self.assertEqual(bool(r.get("copy")), why == "no bookmark")
            self.assertEqual(self.p.notes_state(5173), "closed", why)
        self.assertIn("Nothing is running on localhost:9", self.p.notes_toggle(9)["t"])

    def test_send_only_from_the_page_in_front_and_never_enter(self):
        self.front = False
        r = self.p.notes_send("a", "note", "http://localhost:5173")
        self.assertTrue(r["err"])
        self.assertIn("page in front", r["t"])
        self.assertEqual(self.sends, [])
        self.front = True
        r = self.p.notes_send("a", "note", "http://localhost:5173")
        self.assertEqual(self.sends, [("a", [], "note")])  # the reply's own paste, the text as it is

    def test_paste_path_takes_the_text_as_it_is(self):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            pyw = f.read()
        self.assertIn("def paste_reply(self, sid, answers, raw=None, what=None, pics=None):", pyw)
        self.assertIn("text = raw if raw is not None else self.reply_text(sid, answers)", pyw)
        self.assertIn('return ok("Pasted %s into %s. Press Enter there to send it." % (what or "the page notes", name))', pyw)
        body = pyw[pyw.index("    def reply_send(self, sid, answers, raw=None, what=None, pics=None):"):pyw.index("    def keep_answers(")]
        self.assertIn("if raw is None:\n                self.keep_answers(sid, answers)", body.replace("\r\n", "\n"))
        self.assertIn("r = self.paste_reply(sid, answers, raw, what, pics)", body)


PLAIN = """<!doctype html><html><head><meta charset="utf-8"><title>Plain</title>
<style>body{font:16px sans-serif;margin:40px} .card{padding:20px;border:1px solid #ccc;margin:20px 0}
button{all:unset;background:red}</style></head><body>
<h1 id="title">Checkout</h1>
<div class="card"><button data-testid="pay">Pay now</button> <button class="ghost">Later</button></div>
<ul><li>First</li><li>Second item</li><li>Third</li></ul>
<p>Some paragraph text that is long enough to be cut when it is read back for Claude, and then some more words.</p>
<script>window.__pageClicks = 0; document.addEventListener("click", () => window.__pageClicks++);</script>
</body></html>"""
CSP = PLAIN.replace("<title>Plain", "<title>CSP").replace("<script>window.__pageClicks = 0; document.addEventListener(\"click\", () => window.__pageClicks++);</script>", "")
MOUNTED = PLAIN.replace("<h1", "<claude-page-notes data-claude-page-notes></claude-page-notes><h1")
AGENTATION = PLAIN.replace("<h1", "<agentation-toolbar></agentation-toolbar><h1")
POLICY = "default-src 'self'; script-src 'self'; style-src 'self'"


class Pages(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        page = {"/plain.html": PLAIN, "/csp.html": CSP, "/mounted.html": MOUNTED, "/agentation.html": AGENTATION}
        body = page.get(self.path.split("?")[0])
        if body is None:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path.startswith("/csp.html"):
            self.send_header("Content-Security-Policy", POLICY)
        self.end_headers()
        self.wfile.write(body.encode())


STUB_CLIPBOARD = """Object.defineProperty(navigator, "clipboard", {configurable: true, value: {
  writeText: t => { window.__copied = t; return Promise.resolve(); }}});"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.hits = []
        cls.nport = free_port()
        cls.nsrv, why = notes.start(cls.nport)
        assert cls.nsrv, why
        answer = notes.Handler._answer
        hits = cls.hits

        def counted(self, head_only):  # every request the notes server hears, with its Origin
            hits.append((self.path, self.headers.get("Origin")))
            return answer(self, head_only)
        notes.Handler._answer = counted
        cls.answer = answer
        cls.pport = free_port()
        cls.psrv = http.server.ThreadingHTTPServer(("127.0.0.1", cls.pport), Pages)
        threading.Thread(target=cls.psrv.serve_forever, daemon=True).start()
        cls.line = notes.bookmark(cls.nport)[len("javascript:"):]
        cls.pw = sync_playwright().start()
        cls.b = cls.pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
        cls.ctx = cls.b.new_context(viewport={"width": 1100, "height": 700})
        cls.ctx.add_init_script(STUB_CLIPBOARD)
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.b.close()
        cls.pw.stop()
        notes.Handler._answer = cls.answer
        for s in (cls.nsrv, cls.psrv):
            s.shutdown(); s.server_close()

    def shot(self, page, name):
        if SHOTS:
            page.wait_for_timeout(450)  # past every opening animation
            page.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def page(self, path, host="127.0.0.1"):
        p = self.ctx.new_page()
        self.addCleanup(p.close)
        p.goto("http://%s:%d%s" % (host, self.pport, path))
        return p

    def start(self, p):
        p.evaluate(self.line)  # what pressing the bookmark runs

    def bars(self, p):
        return p.evaluate("""() => [...document.querySelectorAll('claude-page-notes')]
            .filter(h => h.shadowRoot && h.shadowRoot.querySelector('.bar')).length""")

    def notice(self, p):
        p.wait_for_selector("[data-claude-page-notes-notice]", timeout=5000)
        return p.eval_on_selector("[data-claude-page-notes-notice]", "e => e.textContent")

    def add(self, p, css, words):
        box = p.locator(css).first.bounding_box()
        p.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        p.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        ta = p.get_by_role("textbox", name=re.compile(r"Note \d+"))
        ta.wait_for()
        ta.type(words)
        ta.press("Enter")

    def test_plain_page(self):
        p = self.page("/plain.html", host="localhost")
        self.start(p)
        p.wait_for_function("() => window.__claudePageNotes")
        self.assertEqual(self.bars(p), 1)
        self.assertTrue(any(o == "http://localhost:%d" % self.pport for _, o in self.hits))  # loaded with its Origin
        self.shot(p, "1-bar")
        p.get_by_role("button", name="Add Note").click()
        self.assertEqual(p.get_by_role("button", name="Add Note").get_attribute("aria-pressed"), "true")
        clicks = p.evaluate("window.__pageClicks")
        # hover outlines and names the element
        b = p.locator("[data-testid=pay]").bounding_box()
        p.mouse.move(b["x"] + 5, b["y"] + 5)
        p.wait_for_function("() => !document.querySelector('claude-page-notes').shadowRoot.querySelector('.outline').hidden")
        self.assertEqual(p.evaluate("document.querySelector('claude-page-notes').shadowRoot.querySelector('.tag').textContent"),
                         '[data-testid="pay"]')
        self.shot(p, "2-hover")
        # an empty note is refused on the field; Esc cancels and keeps nothing
        p.mouse.click(b["x"] + 5, b["y"] + 5)
        ta = p.get_by_role("textbox", name="Note 1")
        ta.wait_for()
        ta.press("Enter")
        self.assertTrue(p.evaluate("document.querySelector('claude-page-notes').shadowRoot.querySelector('.field').classList.contains('bad')"))
        ta.type("thought better of it")
        self.shot(p, "3-box")
        ta.press("Escape")
        self.assertEqual(p.locator("claude-page-notes .mk").count(), 0)
        # two notes: one on a test id, one on an element with nothing unique of its own
        self.add(p, "[data-testid=pay]", "Make it green")
        self.add(p, "li:nth-child(2)", "Bold this one")
        self.assertEqual(p.evaluate("window.__pageClicks"), clicks)  # the page never heard those clicks
        self.assertEqual(p.locator("claude-page-notes .mk").all_text_contents(), ["1", "2"])
        p.keyboard.press("Escape")  # leaves Add Note
        self.assertEqual(p.get_by_role("button", name="Add Note").get_attribute("aria-pressed"), "false")
        self.shot(p, "4-markers")
        p.get_by_role("button", name=re.compile("^Copy")).click()
        p.wait_for_function("() => window.__copied")
        out = p.evaluate("window.__copied")
        self.assertTrue(out.startswith("Page notes for Claude (2)\nPage: http://localhost:%d/plain.html\n" % self.pport), out)
        self.assertIn('1. Selector: [data-testid="pay"]\n   Element: <button> "Pay now"\n   Size and position: ', out)
        self.assertIn("   Note: Make it green", out)
        self.assertIn("   Note: Bold this one", out)
        sel = re.search(r"2\. Selector: (.+)", out).group(1)
        self.assertEqual(p.evaluate("s => [...document.querySelectorAll(s)].map(e => e.textContent)", sel), ["Second item"])
        self.assertRegex(out, r"Size and position: \d+ × \d+ px at x \d+, y \d+ \(page\)")
        self.assertIn("Copied 2 notes", p.locator("claude-page-notes .say").text_content())
        # a second start: still one toolbar
        self.start(p)
        self.assertEqual(self.bars(p), 1)
        self.assertEqual(p.locator("claude-page-notes").count(), 1)
        # a reload keeps the notes for this address
        p.reload()
        self.start(p)
        p.wait_for_function("() => window.__claudePageNotes")
        self.assertEqual(p.locator("claude-page-notes .mk").count(), 2)
        # Clear asks first
        p.get_by_role("button", name="Clear", exact=True).click()
        self.assertTrue(p.get_by_text("Clear 2 notes?").is_visible())
        self.shot(p, "5-clear")
        p.get_by_role("button", name="Cancel").click()
        self.assertEqual(p.locator("claude-page-notes .mk").count(), 2)
        p.get_by_role("button", name="Clear", exact=True).click()
        p.get_by_role("button", name="Yes, Clear").click()
        self.assertEqual(p.locator("claude-page-notes .mk").count(), 0)
        self.assertIsNone(p.evaluate("sessionStorage.getItem('claude-page-notes:' + location.href.split('#')[0])"))
        # X removes it
        p.get_by_role("button", name="Close Page Notes").click()
        self.assertEqual(p.locator("claude-page-notes").count(), 0)
        self.assertFalse(p.evaluate("!!window.__claudePageNotes"))

    def test_page_already_holding_the_toolbar(self):
        p = self.page("/mounted.html")
        self.start(p)
        self.assertEqual(self.notice(p), "Page Notes is already on this page.")
        self.assertEqual(self.bars(p), 0)
        self.assertEqual(p.locator("claude-page-notes").count(), 1)

    def test_page_with_agentation(self):
        p = self.page("/agentation.html")
        self.start(p)
        self.assertEqual(self.notice(p), "This page already has the Agentation toolbar, so Page Notes does not start here.")
        self.assertEqual(p.locator("claude-page-notes").count(), 0)

    def test_page_not_on_this_computer(self):
        p = self.ctx.new_page()
        self.addCleanup(p.close)
        p.route("http://notes-test.invalid/**", lambda r: r.fulfill(status=200, content_type="text/html", body=PLAIN))
        p.goto("http://notes-test.invalid/page.html")
        before = len(self.hits)
        self.start(p)
        self.assertEqual(self.notice(p), "Page Notes works only on pages served from this computer (localhost).")
        self.assertEqual(len(self.hits), before)  # the bookmark asked the server nothing
        self.shot(p, "6-not-local")
        p.evaluate("document.querySelector('[data-claude-page-notes-notice]').remove()")
        p.evaluate(notes.console_text())  # the script itself, as pasted into the console
        self.assertTrue(self.notice(p).startswith("Page Notes works only"))
        self.assertEqual(p.locator("claude-page-notes").count(), 0)
        # the browser's own request with this page's Origin: refused by the server, so the script cannot be read
        ok = p.evaluate("""u => fetch(u, {mode: 'cors'}).then(r => 'read ' + r.status, e => 'refused')""",
                        "http://127.0.0.1:%d/page-notes.js" % self.nport)
        self.assertEqual(ok, "refused")

    def test_strict_csp_page(self):
        p = self.page("/csp.html")
        self.start(p)
        said = self.notice(p)
        self.assertTrue(said.startswith("This page blocks outside scripts"), said)  # the bookmark's script was blocked
        self.assertEqual(self.bars(p), 0)
        self.assertEqual(p.eval_on_selector("[data-claude-page-notes-notice]", "e => getComputedStyle(e).position"), "fixed")
        self.shot(p, "7-csp-blocked")
        p.evaluate("document.querySelector('[data-claude-page-notes-notice]').remove()")
        # the console's way: the whole script, as Copy for the Console gives it
        p.evaluate(notes.console_text())
        self.assertEqual(self.bars(p), 1)
        look = p.evaluate("""() => { const b = document.querySelector('claude-page-notes').shadowRoot.querySelector('.bar');
            const s = getComputedStyle(b); return [s.position, s.backgroundColor, s.borderRadius]; }""")
        self.assertEqual(look, ["fixed", "rgb(255, 255, 255)", "12px"])  # its styles applied under style-src 'self'
        p.get_by_role("button", name="Add Note").click()
        self.add(p, "#title", "Shorter heading")
        p.keyboard.press("Escape")
        p.get_by_role("button", name=re.compile("^Copy")).click()
        p.wait_for_function("() => window.__copied")
        self.assertIn("1. Selector: #title\n   Element: <h1> \"Checkout\"", p.evaluate("window.__copied"))
        self.shot(p, "8-csp-console")


PANEL_STUB = r"""<script>
window.__calls = [];
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  window.__calls.push([k, ...a]);
  if (k === "settings") return Promise.resolve(window.__rows);
  if (k === "notes_copy") return Promise.resolve({t: "Copied " + a[0], err: false});
  return Promise.resolve(null);
}})};
</script>"""


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class SettingsRow(unittest.TestCase):
    def test_row(self):
        from playwright.sync_api import sync_playwright
        tmp = tempfile.mkdtemp(prefix="claude-plus-test-notes-")
        self.addCleanup(shutil.rmtree, tmp, True)
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            page = f.read().replace("<head>", "<head>" + PANEL_STUB, 1)
        with open(os.path.join(tmp, "panel.html"), "w", encoding="utf-8") as f:
            f.write(page)
        row = {"key": "page_notes", "kind": "bookmark", "label": "Page Notes", "hint": "hint words",
               "line": notes.bookmark(), "blocked": None, "why": None, "tip": "copy tip", "ctip": "console tip"}
        port = free_port()

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            p = b.new_page(viewport={"width": 280, "height": 900})
            p.goto("http://127.0.0.1:%d/panel.html" % port)
            p.evaluate("rows => { window.__rows = rows; bridged = true; app.update({scanned: true, sessions: []}); }", [row])
            p.click("#gear")
            link = p.locator(".prow[data-key=page_notes] .pbml")
            link.wait_for()
            self.assertEqual(link.get_attribute("href"), notes.bookmark())
            self.assertEqual(link.text_content(), "Page Notes")
            self.assertEqual(link.get_attribute("draggable"), "true")
            link.click()  # runs nothing in the panel: no notice, no script, still the panel
            self.assertEqual(p.locator("[data-claude-page-notes-notice], script[src*='page-notes']").count(), 0)
            self.assertIn("Drag Page Notes", p.locator("#pmsg").text_content())
            p.locator(".prow[data-key=page_notes] .pbc[data-w=bookmark]").click()
            p.wait_for_function("() => document.getElementById('pmsg').textContent === 'Copied bookmark'")
            p.locator(".prow[data-key=page_notes] .pbc[data-w=console]").click()
            p.wait_for_function("() => document.getElementById('pmsg').textContent === 'Copied console'")
            calls = [c for c in p.evaluate("window.__calls") if c[0] == "notes_copy"]
            self.assertEqual(calls, [["notes_copy", "bookmark"], ["notes_copy", "console"]])
            # every control in the row inside the 280 px column, none cut
            over = p.evaluate("""() => [...document.querySelectorAll('.prow[data-key=page_notes] .pbml, .prow[data-key=page_notes] .pbc')]
                .filter(e => e.getBoundingClientRect().right > innerWidth || e.scrollWidth > e.clientWidth + 1).length""")
            self.assertEqual(over, 0)
            if SHOTS:
                p.locator(".prow[data-key=page_notes]").screenshot(path=os.path.join(SHOTS, "9-settings-row.png"))
            b.close()


BUTTON_STUB = r"""<script>
window.__calls = []; window.__answer = {t: "Page Notes is open on localhost:5173.", err: false}; window.__hold = 0;
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => {
  window.__calls.push([k, ...a]);
  if (k === "notes_toggle" || k === "notes") return new Promise(r => setTimeout(() => r(window.__answer), window.__hold));
  if (k === "notes_copy") return Promise.resolve({t: "Copied bookmark", err: false});
  if (k === "settings") return Promise.resolve([]);
  return Promise.resolve(null);
}})};
</script>"""


def srv_row(port, notes_state, wsl=False):
    return {"key": "k%d" % port, "port": port, "name": "shop-web" if port == 5173 else "api",
            "folder": "C:\\work\\shop\\web", "program": "node", "since": "since 09:10", "state": "use", "said": "In use",
            "conns": 1, "keep": "%d node" % port, "kept": False, "wsl": wsl, "pid": 4000, "close": True, "also": [],
            "notes": notes_state}


@unittest.skipUnless(EDGE, "Microsoft Edge is not installed")
class Buttons(unittest.TestCase):
    """The Page Notes buttons as Field Agents draws them (a stub bridge): a server's row and the Reply window's head,
    each state, each line, a press while one runs refused, and Copy the Bookmark under a press without one."""

    def serve(self, name, html):
        tmp = tempfile.mkdtemp(prefix="claude-plus-test-notes-")
        self.addCleanup(shutil.rmtree, tmp, True)
        with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
            f.write(html)

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=tmp, **k)

            def log_message(s, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        return "http://127.0.0.1:%d/%s" % (srv.server_address[1], name)

    def shot(self, el, name):
        if SHOTS:
            el.screenshot(path=os.path.join(SHOTS, name + ".png"))

    def test_servers_row(self):
        from playwright.sync_api import sync_playwright
        with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as f:
            url = self.serve("panel.html", f.read().replace("<head>", "<head>" + BUTTON_STUB, 1))
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            p = b.new_page(viewport={"width": 300, "height": 700})
            p.goto(url)
            upd = lambda a, b2=None: p.evaluate(
                "rows => { bridged = true; app.update({scanned: true, sessions: [], servers: {n: rows.length, err: null,"
                " ready: true, rows, idle_min: 15, open: true}}); }", [srv_row(5173, a), srv_row(8000, b2)])
            upd("closed")
            p.click("#srvlink")
            pn = p.locator('#srv .svr[data-k="k5173"] .pn')
            pn.wait_for()
            sect = p.locator("#srv")
            self.assertEqual(pn.get_attribute("aria-pressed"), "false")
            self.assertIn("presses your Page Notes bookmark", pn.get_attribute("data-full"))
            self.assertTrue(p.locator('#srv .svr[data-k="k8000"] .pn').is_hidden())  # no Hub for it: no button
            over = p.evaluate("() => [...document.querySelectorAll('#srv .svr .sb')].filter(e => "
                              "e.getBoundingClientRect().right > innerWidth || e.scrollWidth > e.clientWidth + 1).length")
            self.assertEqual(over, 0)
            self.shot(sect, "b1-servers-rest")
            p.evaluate("() => { window.__hold = 1200; }")
            pn.click()
            msg = p.locator('#srv .svr[data-k="k5173"] .smsg')
            self.assertEqual(msg.text_content(), "Opening Page Notes…")
            self.assertEqual(msg.locator(".ring").count(), 1)
            self.assertEqual(pn.get_attribute("aria-disabled"), "true")
            self.shot(sect, "b2-servers-opening")
            pn.click(force=True)  # while one runs: refused at the button, nothing called
            self.assertEqual([c for c in p.evaluate("window.__calls") if c[0] == "notes_toggle"], [["notes_toggle", 5173]])
            p.wait_for_function("() => document.querySelector('#srv .svr[data-k=\"k5173\"] .smsg').textContent"
                                ".startsWith('Page Notes is open')")
            upd("open")
            p.wait_for_timeout(600)  # the list's redraw settles
            self.assertEqual(pn.get_attribute("aria-pressed"), "true")
            self.assertIn("Press to close it", pn.get_attribute("data-full"))
            self.shot(sect, "b3-servers-open")
            p.evaluate("""() => { window.__hold = 0; window.__answer = {t: "No Page Notes bookmark in Chrome or Edge yet. Copy the Bookmark, add a bookmark on your bookmarks bar and paste it as its URL.", err: true, copy: true}; }""")
            upd("closed")
            pn.click()
            cb = msg.locator(".ncopy")
            cb.wait_for()
            self.assertEqual(cb.text_content(), "Copy the Bookmark")
            self.assertTrue(p.evaluate("() => document.querySelector('#srv .svr[data-k=\"k5173\"] .smsg').classList.contains('err')"))
            self.shot(sect, "b4-servers-no-bookmark")
            cb.click()
            p.wait_for_function("() => document.querySelector('#srv .svr[data-k=\"k5173\"] .smsg').textContent === 'Copied bookmark'")
            self.assertIn(["notes_copy", "bookmark"], p.evaluate("window.__calls"))
            upd("unknown")
            p.wait_for_timeout(600)
            self.assertEqual(pn.get_attribute("aria-pressed"), "mixed")
            self.assertIn("may or may not be open", pn.get_attribute("data-full"))
            self.shot(sect, "b5-servers-unknown")
            b.close()

    def test_reply_head(self):
        from playwright.sync_api import sync_playwright
        with open(os.path.join(ROOT, "agent-reply.html"), encoding="utf-8") as f:
            page = f.read()
        at = page.index("<script>")
        url = self.serve("reply.html", page[:at] + BUTTON_STUB + page[at:])
        head = lambda ports: {"tabs": [{"sid": "s1", "name": "shop", "dot": "open", "on": True, "full": "shop"}],
                              "meta": {"where": "C:\\work\\shop", "line": "last reply 10:30", "notes": {"ports": ports}},
                              "open": True, "hist": None}
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            p = b.new_page(viewport={"width": 520, "height": 360})
            p.goto(url)
            p.evaluate("h => { reply.show({sid: 's1', name: 'shop', replies: [{id: 'm1', when: '10:30', text: 'Done.'}],"
                       " answers: {}, selections: [], note: '', pins: []}); reply.head(h); }", head([]))
            pn, say, hd = p.locator("#pn"), p.locator("#pnsay"), p.locator("#head")
            pn.wait_for()
            self.assertEqual(pn.text_content(), "Page Notes")
            self.shot(hd, "b6-reply-rest")
            pn.click()
            self.assertEqual(say.text_content(), "No server of this project is running.")
            self.assertEqual(say.get_attribute("class"), "err")
            self.assertEqual([c for c in p.evaluate("window.__calls") if c[0] == "notes"], [])
            self.shot(hd, "b7-reply-no-server")
            p.evaluate("h => { window.__hold = 1000; reply.head(h); }", head([{"port": 5173, "name": "shop-web", "state": "closed"}]))
            p.locator("#replies").click()  # the red line leaves at the next press
            p.locator("#pn").click()
            self.assertEqual(say.text_content(), "Opening Page Notes…")
            self.assertEqual(p.locator("#pn").get_attribute("aria-disabled"), "true")
            self.shot(hd, "b8-reply-opening")
            p.wait_for_function("() => document.getElementById('pnsay').textContent.startsWith('Page Notes is open')")
            p.evaluate("h => reply.head(h)", head([{"port": 5173, "name": "shop-web", "state": "open"}]))
            self.assertEqual(p.locator("#pn").get_attribute("aria-pressed"), "true")
            self.shot(hd, "b9-reply-open")
            self.assertIn(["notes", 5173], p.evaluate("window.__calls"))
            # two servers in the project: a small choice under the button
            p.evaluate("h => { window.__hold = 0; reply.head(h); }", head([{"port": 5173, "name": "shop-web", "state": "open"},
                                                                       {"port": 8000, "name": "api", "state": "closed"}]))
            p.locator("#pn").click()
            menu = p.locator(".pnmenu")
            menu.wait_for()
            texts = menu.locator("button").all_text_contents()
            self.assertEqual(texts, ["localhost:5173 · shop-webOpen", "localhost:8000 · api"])
            if SHOTS:
                p.screenshot(path=os.path.join(SHOTS, "b10-reply-menu.png"))
            p.evaluate("""() => { window.__answer = {t: "Page Notes is behind » on your bookmarks bar. Drag it further left on the bar, then press again.", err: true}; }""")
            menu.locator("button").nth(1).click()
            p.wait_for_function("() => document.getElementById('pnsay').textContent.includes('behind »')")
            self.assertIn(["notes", 8000], p.evaluate("window.__calls"))
            self.assertEqual(p.locator(".pnmenu").count(), 0)
            self.shot(hd, "b11-reply-refused")
            p.evaluate("""() => { window.__answer = {t: "No Page Notes bookmark in Chrome or Edge yet. Copy the Bookmark, add a bookmark on your bookmarks bar and paste it as its URL.", err: true, copy: true}; }""")
            p.locator("#pn").click()
            p.locator(".pnmenu button").nth(1).click()
            p.locator("#pncopy").wait_for()
            p.locator("#pncopy").click()
            p.wait_for_function("() => document.getElementById('pnsay').textContent === 'Copied bookmark'")
            self.assertIn(["notes_copy"], p.evaluate("window.__calls"))
            b.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
