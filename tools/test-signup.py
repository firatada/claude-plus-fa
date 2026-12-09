# Unit tests for the first-run sign-up, its Settings > Account section and the anonymous counter's ping
# (agent-panel-signup.py, agent-signup.html, their parts of agent-panel.pyw and agent-panel.html), against a local
# stand-in for the server (claude-plus-api, server/README.md): nothing here reaches the real one.
#   - THE SWITCH: "signup_screen" is false when absent or anything but true; with it false there is no network call
#     (urlopen is a tripwire), no screen is started, no Account row, no ping, no module loaded, from every entry point
#     the panel has; the installer, the updater's list and the repo never set it;
#   - the region rule: the EU, the EEA, the UK and Switzerland are "eu", elsewhere "other", a region that cannot be
#     read is "eu";
#   - the install id: a random uuid made once and kept beside the user's other keys; a file that is not JSON is left alone;
#   - the sign-up body: exactly the server's fields, the counter box's tick sent in the EU and null elsewhere, the
#     marketing box a bool of its own, a refusal of the marketing box or the counter still signs up; no call for an
#     empty or wrong e-mail or an unticked Terms; a server that is down, slow to answer, too busy or wrong leaves nothing kept;
#   - consent changes: a Settings switch is a call to /consent and is kept only once the server took it; the EU's
#     counter is off until a yes, elsewhere on until a no;
#   - Delete My Data: /delete with the token, then the account and the install id are gone here and the screen is due
#     again; a refusal clears nothing; a server that no longer knows the token clears here too;
#   - the ping: nothing without the switch, an account, or the region's consent; the body is the four fields only;
#     a failure is silent;
#   - the panel's side: Settings rows (none with the switch off, four with an account), the changes through
#     set_setting(), send_ping(), signup_start();
#   - the page in headless Edge: nothing pre-ticked, the EU variant (a box) and the other (a notice line), the
#     Privacy Notice link has no box, Continue looks unavailable until the e-mail looks right and the Terms are ticked
#     and a press then marks the fields and calls nothing, a wrong e-mail is marked with its reason, an optional box
#     never gates it, a failure says so at the button and keeps what was typed, a second press does nothing;
#   - the texts: English and Turkish hold the same keys, and the page carries none of the words.
# Run: python -I tools/test-signup.py   (the page tests need Microsoft Edge)
import ast, html, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
TOKEN = "T" * 43


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = load("agent_panel_signup", os.path.join(ROOT, "agent-panel-signup.py"))
TS = load("test_settings", os.path.join(HERE, "test-settings.py"))


class Stub(http.server.BaseHTTPRequestHandler):
    """The server: records every call, answers by `mode` (status for a failure, mail for /signup's answer)."""
    calls, mode = [], {}

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        Stub.calls.append((self.path, dict(self.headers), body))
        status = Stub.mode.get("status", 200)
        out = {"account_token": TOKEN, "mail": Stub.mode.get("mail", "disabled")} if self.path == "/signup" else {"ok": True}
        if status != 200:
            out = {"error": "x"}
        if Stub.mode.get("garbage") and self.path == "/signup":
            out = {"account_token": "short", "mail": "disabled"}
        raw = json.dumps(out).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="claude-plus-test-signup-")
        os.makedirs(os.path.join(self.tmp, ".claude"))
        S.HOME, S.SERVER = self.tmp, self.url
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        Stub.calls.clear()
        Stub.mode.clear()
        self.real_region = S.region
        self.addCleanup(lambda: setattr(S, "region", self.real_region))

    def local(self, **kw):
        with open(S.local_path(), "w", encoding="utf-8") as f:
            json.dump(kw, f)

    def on(self, **kw):
        self.local(signup_screen=True, **kw)

    def read_local(self):
        with open(S.local_path(), encoding="utf-8") as f:
            return json.load(f)

    def region_is(self, r):
        S.region = lambda: r

    def signed_up(self, region="other", marketing=False, counter=None, mail="disabled"):
        """An account kept on this PC, as a sign-up leaves it."""
        S.save_account({"email": "a@example.invalid", "token": TOKEN, "mail": mail, "region": region,
                        "marketing": marketing, "counter": counter, "at": 1})
        self.read_id = S.install_id()

    # the panel's functions taken out of agent-panel.pyw by ast, as the other tests do
    fake_self = object()

    def panel_ns(self, real=False):
        """The panel's settings functions (test-settings.py's way of taking them out of agent-panel.pyw by ast), on
        this test's temp home. signup_py() is the real loader only while the switch is off (it must load nothing then);
        otherwise it hands back the module under test, so its home and server are the stand-ins."""
        ns = TS.panel(self.tmp, TS.Proc())
        procs, logged = [], []

        class Sub:
            DEVNULL, SubprocessError = subprocess.DEVNULL, subprocess.SubprocessError

            @staticmethod
            def Popen(args, **kw):
                procs.append(args)

            run = staticmethod(lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))

        ns.update({"LOCAL": S.local_path(), "SIGNUP_PY": os.path.join(ROOT, "agent-panel-signup.py"), "subprocess": Sub,
                   "procs": procs, "logged": logged, "CREATE_NO_WINDOW": 0, "clean_env": lambda: {},
                   "upd_log": lambda *a: logged.append(a), "append_log": lambda *a: logged.append(a), "PANEL_LOG": "x"})
        if not real:
            ns["signup_py"] = lambda: S if S.enabled() else None
        return ns

    def methods(self, ns):
        with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("send_ping", "signup_start")]
        space = {}
        exec(compile(ast.Module(body=fns, type_ignores=[]), "agent-panel.pyw", "exec"), ns, space)
        return type("P", (), space)


class Switch(Base):
    def test_default_is_false_in_the_code(self):
        self.assertFalse(S.enabled())  # no file at all
        for v in ("{}", '{"signup_screen": false}', '{"signup_screen": "true"}', '{"signup_screen": 1}',
                  '{"signup_screen": null}', "[]", "not json"):
            with open(S.local_path(), "w") as f:
                f.write(v)
            self.assertFalse(S.enabled(), v)
        self.on()
        self.assertTrue(S.enabled())

    def test_nothing_in_the_repo_turns_it_on(self):
        for name in ("install.py", "uninstall.py", "agent-panel-update.py", "agent-panel-signup.py", "agent-panel.pyw",
                     "agent-signup.html", "agent-panel-signup-texts.json", "agent-panel.html"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                text = "".join(l for l in f if not l.lstrip().startswith("#"))  # a comment may say what the key does
            self.assertIsNone(re.search(r"signup_screen[\"']?\s*[:=]\s*[\"']?true", text, re.I), name)
            self.assertIsNone(re.search(r"(save_local|write_local)\(\s*[\"']signup_screen", text), name)
        u = load("u", os.path.join(ROOT, "agent-panel-update.py"))
        listed = [m[0] for m in u.MANIFEST]
        for need in ("agent-panel-signup.py", "agent-signup.html", "agent-panel-signup-texts.json"):
            self.assertIn(need, listed)  # the screen's code ships ...
        self.assertFalse([m for m in listed if m.startswith("server")])  # ... the server does not
        with open(os.path.join(ROOT, "uninstall.py"), encoding="utf-8") as f:
            text = f.read()
        for need in ("agent-panel-signup.py", "agent-signup.html", "agent-panel-signup-texts.json"):
            self.assertIn(need, text)

    def test_false_means_no_call_and_no_screen(self):
        def tripwire(*a, **k):
            raise AssertionError("the network was touched with the switch off")

        real = urllib.request.urlopen
        urllib.request.urlopen = tripwire
        self.addCleanup(lambda: setattr(urllib.request, "urlopen", real))
        for setup in (lambda: None, lambda: self.local(signup_screen=False),
                      lambda: self.local(signup_screen=False, install_id="x")):
            setup()
            self.assertEqual(S.signup("a@example.invalid", True, False, False), {"err": "disabled"})
            self.assertEqual(S.set_consent("counter", True), {"err": "disabled"})
            self.assertEqual(S.delete_account(), {"err": "disabled"})
            self.assertEqual(S.ping(), "off")
            self.assertEqual(S.account_rows(), [])
            self.assertFalse(S.screen_due())
            self.assertEqual(S.screen(), 0)  # returns before any window or mutex
        # even with an account file left over, the switch off keeps every entry point quiet
        S.save_account({"email": "a@example.invalid", "token": TOKEN, "region": "eu", "counter": True})
        self.assertEqual(S.ping(), "off")
        self.assertEqual(S.account_rows(), [])
        self.assertEqual(Stub.calls, [])
        # the panel's side
        ns = self.panel_ns(real=True)
        self.assertFalse(ns["signup_on"]())
        self.assertIsNone(ns["signup_py"]())
        self.assertEqual(ns["account_rows"](), [])
        Panel = self.methods(ns)
        Panel.send_ping(self.fake_self)
        Panel.signup_start(self.fake_self)
        self.assertEqual(ns["procs"], [])  # no screen
        self.assertEqual(ns["logged"], [])  # nothing even logged
        out = ns["set_setting"]("account_delete", True)
        self.assertTrue(out["err"])
        keys = [r["key"] for r in ns["settings_rows"]()]
        self.assertFalse([k for k in keys if k.startswith("account")])


class Region(Base):
    def test_the_rule(self):
        for iso in ("DE", "FR", "IE", "GR", "SE", "PL", "NO", "IS", "LI", "GB", "CH", "de", "gb"):
            self.assertEqual(S.region_of(iso), "eu", iso)
        for iso in ("TR", "US", "JP", "BR", "IN", "AE", "XK", "AU"):
            self.assertEqual(S.region_of(iso), "other", iso)
        for unreadable in (None, "", "D", "DEU"):
            self.assertEqual(S.region_of(unreadable), "eu", unreadable)  # when in doubt, ask

    def test_every_member_state_is_there(self):
        eu27 = "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
        self.assertEqual(len(eu27), 27)
        for iso in eu27 + ["IS", "LI", "NO", "GB", "CH"]:
            self.assertIn(iso, S.EU_REGION)
        self.assertEqual(len(S.EU_REGION), 32)

    def test_a_failed_read_is_eu(self):
        real = ctypes_windll_break()
        try:
            self.assertIsNone(S.region_iso2())
            self.assertEqual(S.region(), "eu")
        finally:
            real()

    def test_this_pc_reads(self):
        iso = S.region_iso2()
        self.assertTrue(iso is None or len(iso) == 2)
        self.assertIn(S.region(), ("eu", "other"))


def ctypes_windll_break():
    """GetUserGeoID made to fail, as on a PC with no region set; the call to undo it."""
    real = S.ctypes
    S.ctypes = type("C", (), {"windll": property(lambda self: (_ for _ in ()).throw(OSError("no region")))})()
    return lambda: setattr(S, "ctypes", real)


class InstallId(Base):
    def test_made_once_and_kept_beside_other_keys(self):
        self.local(keepalive=True)
        a = S.install_id()
        self.assertRegex(a, r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        self.assertEqual(S.install_id(), a)
        self.assertEqual(self.read_local(), {"keepalive": True, "install_id": a})

    def test_not_derived_from_the_machine(self):
        self.local()
        a = S.install_id()
        os.remove(S.local_path())
        self.local()
        self.assertNotEqual(S.install_id(), a)

    def test_a_file_that_is_not_json_is_left_alone(self):
        with open(S.local_path(), "w") as f:
            f.write("{oops")
        self.assertIsNone(S.install_id())
        with open(S.local_path()) as f:
            self.assertEqual(f.read(), "{oops")


class Signup(Base):
    def go(self, email="Me@Example.invalid", terms=True, marketing=False, counter=False):
        return S.signup(email, terms, marketing, counter)

    def test_the_body_is_the_servers_fields_and_nothing_else(self):
        self.on(keepalive=True)
        self.region_is("eu")
        self.assertEqual(self.go(marketing=True, counter=True), {"ok": True})
        path, headers, body = Stub.calls[0]
        self.assertEqual(path, "/signup")
        self.assertEqual(headers.get("Content-Type"), "application/json")
        self.assertNotIn("Origin", headers)
        self.assertEqual(set(body), {"email", "install_id", "terms_version", "notice_version", "marketing_consent",
                                     "counter_consent", "counter_region", "app_version", "locale"})
        self.assertEqual((body["email"], body["marketing_consent"], body["counter_consent"], body["counter_region"]),
                         ("Me@Example.invalid", True, True, "eu"))
        self.assertEqual(body["install_id"], self.read_local()["install_id"])
        self.assertEqual(body["terms_version"], S.text_version())
        self.assertRegex(body["app_version"], r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$")
        self.assertRegex(body["locale"], r"^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8}){0,2}$")

    def test_eu_counter_is_the_boxes_tick_and_elsewhere_it_is_null(self):
        self.on()
        self.region_is("eu")
        self.go(counter=False)
        self.assertIs(Stub.calls[-1][2]["counter_consent"], False)  # a refusal is recorded, and Continue still works
        self.region_is("other")
        self.go(counter=True)  # no box there: whatever the page sent is ignored, the notice line says it is on
        self.assertIsNone(Stub.calls[-1][2]["counter_consent"])
        self.assertEqual(Stub.calls[-1][2]["counter_region"], "other")

    def test_account_is_kept_and_never_the_marketing_box_gate(self):
        self.on()
        self.region_is("other")
        self.assertEqual(self.go(marketing=False), {"ok": True})
        a = S.account()
        self.assertEqual((a["email"], a["token"], a["marketing"], a["counter"], a["region"]),
                         ("me@example.invalid", TOKEN, False, None, "other"))
        self.assertFalse(S.screen_due())

    def test_nothing_is_sent_for_a_missing_or_wrong_input(self):
        self.on()
        self.assertEqual(self.go(email="  "), {"err": "no_email"})
        for bad in ("abc", "a@b", "a b@example.com", "a@@example.com", "a@example..com", "@example.com", "a@exa_mple.com"):
            self.assertEqual(self.go(email=bad), {"err": "bad_email"}, bad)
        self.assertEqual(self.go(terms=False), {"err": "no_terms"})
        self.assertEqual(self.go(terms=None), {"err": "no_terms"})
        self.assertEqual(Stub.calls, [])
        self.assertIsNone(S.account())

    def test_failures_keep_nothing_and_say_why(self):
        self.on()
        for status, kind in ((500, "server"), (429, "too_many"), (400, "server"), (403, "server"), (401, "server")):
            Stub.mode["status"] = status
            self.assertEqual(self.go(), {"err": kind}, status)
            self.assertIsNone(S.account())
        Stub.mode.clear()
        Stub.mode["garbage"] = 1
        self.assertEqual(self.go(), {"err": "server"})
        self.assertIsNone(S.account())
        S.SERVER = "http://127.0.0.1:1"  # nothing listens
        self.assertEqual(self.go(), {"err": "offline"})
        self.assertIsNone(S.account())

    def test_the_server_not_sending_mail_leaves_no_pending_line(self):
        self.on()
        self.go()
        self.assertEqual(S.account()["mail"], "disabled")
        rows = {r["key"]: r for r in S.account_rows()}
        self.assertNotIn("pending", rows["account_email"]["hint"].lower())
        self.assertEqual(rows["account_email"]["hint"], "me@example.invalid")

    def test_a_mail_the_server_sent_is_a_quiet_line(self):
        self.on()
        Stub.mode["mail"] = "sent"
        self.go()
        rows = {r["key"]: r for r in S.account_rows()}
        self.assertEqual(rows["account_email"]["hint"], "me@example.invalid · Verification e-mail pending")


class Consent(Base):
    def test_a_change_is_a_call_and_kept_once_the_server_took_it(self):
        self.on()
        self.signed_up()
        self.assertEqual(S.set_consent("marketing", True), {"ok": True})
        self.assertEqual(Stub.calls[-1][0:1] + (Stub.calls[-1][2],), ("/consent", {"account_token": TOKEN, "marketing_consent": True}))
        self.assertIs(S.account()["marketing"], True)
        self.assertEqual(S.set_consent("counter", False), {"ok": True})
        self.assertEqual(Stub.calls[-1][2], {"account_token": TOKEN, "counter_consent": False})
        self.assertIs(S.account()["counter"], False)

    def test_a_refusal_changes_nothing_here(self):
        self.on()
        self.signed_up()
        for status, kind in ((500, "server"), (429, "too_many"), (401, "unknown")):
            Stub.mode["status"] = status
            self.assertEqual(S.set_consent("marketing", True), {"err": kind})
        self.assertIs(S.account()["marketing"], False)
        S.SERVER = "http://127.0.0.1:1"
        self.assertEqual(S.set_consent("marketing", True), {"err": "offline"})
        self.assertIs(S.account()["marketing"], False)

    def test_only_two_purposes_and_a_bool(self):
        self.on()
        self.signed_up()
        self.assertEqual(S.set_consent("terms", True), {"err": "disabled"})
        self.assertEqual(S.set_consent("counter", "yes"), {"err": "disabled"})
        self.assertEqual(Stub.calls, [])

    def test_eu_counter_is_off_until_a_yes_elsewhere_on_until_a_no(self):
        a = {"region": "eu", "counter": None}
        self.assertFalse(S.counter_on(a, "eu"))
        self.assertTrue(S.counter_on(dict(a, counter=True), "eu"))
        self.assertFalse(S.counter_on(dict(a, counter=False), "eu"))
        o = {"region": "other", "counter": None}
        self.assertTrue(S.counter_on(o, "other"))
        self.assertFalse(S.counter_on(dict(o, counter=False), "other"))
        self.assertTrue(S.counter_on(dict(o, counter=True), "other"))
        # a PC that moved: the server counts it as EU once either says so, so does the app
        self.assertFalse(S.counter_on(o | {"region": "eu"}, "other"))
        self.assertFalse(S.counter_on(o, "eu"))

    def test_rows_show_the_state_and_the_eu_line(self):
        self.on()
        self.region_is("eu")
        self.signed_up(region="eu", counter=None)
        rows = {r["key"]: r for r in S.account_rows()}
        self.assertEqual(list(rows), ["account_email", "account_counter", "account_marketing", "account_delete"])
        self.assertIs(rows["account_counter"]["value"], False)
        self.assertIn("Off until you agree.", rows["account_counter"]["hint"])
        self.assertIs(rows["account_marketing"]["value"], False)
        self.assertEqual({r["section"] for r in rows.values()}, {"account"})
        self.assertEqual([r["kind"] for r in rows.values()], ["note", "switch", "switch", "button"])
        self.assertEqual(rows["account_delete"]["label"], "Delete My Data")


class Delete(Base):
    def test_a_delete_clears_the_account_and_the_install_id(self):
        self.on(keepalive=True)
        self.signed_up()
        self.assertEqual(S.delete_account(), {"ok": True, "gone": False})
        self.assertEqual(Stub.calls[-1][0], "/delete")
        self.assertEqual(Stub.calls[-1][2], {"account_token": TOKEN})
        self.assertIsNone(S.account())
        self.assertEqual(self.read_local(), {"signup_screen": True, "keepalive": True})  # the other keys stay
        self.assertTrue(S.screen_due())  # the screen comes back at the next start
        new = S.install_id()
        self.assertNotEqual(new, self.read_id)  # and the next account has a new id

    def test_a_refusal_clears_nothing(self):
        self.on()
        self.signed_up()
        for status in (500, 429):
            Stub.mode["status"] = status
            self.assertIn("err", S.delete_account())
        S.SERVER = "http://127.0.0.1:1"
        self.assertEqual(S.delete_account(), {"err": "offline"})
        self.assertIsNotNone(S.account())
        self.assertEqual(self.read_local()["install_id"], self.read_id)

    def test_a_server_that_no_longer_knows_the_token_clears_here_too(self):
        self.on()
        self.signed_up()
        Stub.mode["status"] = 401
        self.assertEqual(S.delete_account(), {"ok": True, "gone": True})
        self.assertIsNone(S.account())

    def test_through_the_panels_settings_change(self):
        self.on()
        self.signed_up()
        ns = self.panel_ns()
        out = ns["set_setting"]("account_delete", True)
        self.assertFalse(out["err"])
        self.assertIn("comes back the next time", out["t"])
        self.assertFalse([r for r in out["rows"] if r["key"].startswith("account")])
        Stub.mode["status"] = 500
        self.signed_up()
        out = ns["set_setting"]("account_delete", True)
        self.assertTrue(out["err"])
        self.assertIn("Not changed", out["t"])
        self.assertTrue([r for r in out["rows"] if r["key"] == "account_delete"])  # the button stays


class Ping(Base):
    def test_nothing_without_an_account(self):
        self.on()
        self.assertEqual(S.ping(), "no account")
        self.assertEqual(Stub.calls, [])

    def test_the_eu_needs_a_yes(self):
        self.on()
        self.region_is("eu")
        self.signed_up(region="eu", counter=None)
        self.assertEqual(S.ping(), "no consent")
        self.signed_up(region="eu", counter=False)
        self.assertEqual(S.ping(), "no consent")
        self.assertEqual(Stub.calls, [])
        self.signed_up(region="eu", counter=True)
        self.assertEqual(S.ping(), "sent")
        path, headers, body = Stub.calls[-1]
        self.assertEqual(path, "/ping")
        self.assertEqual(set(body), {"install_id", "app_version", "os", "region"})  # nothing about the user
        self.assertEqual(body["install_id"], self.read_id)
        self.assertEqual(body["region"], "eu")
        self.assertRegex(body["os"], r"^Windows( \d+)?$")

    def test_elsewhere_it_runs_unless_declined(self):
        self.on()
        self.region_is("other")
        self.signed_up(region="other", counter=None)
        self.assertEqual(S.ping(), "sent")
        self.signed_up(region="other", counter=True)
        self.assertEqual(S.ping(), "sent")
        n = len(Stub.calls)
        self.signed_up(region="other", counter=False)
        self.assertEqual(S.ping(), "no consent")
        self.assertEqual(len(Stub.calls), n)

    def test_a_failure_is_silent(self):
        self.on()
        self.region_is("other")
        self.signed_up()
        Stub.mode["status"] = 500
        self.assertEqual(S.ping(), "failed")
        S.SERVER = "http://127.0.0.1:1"
        self.assertEqual(S.ping(), "failed")

    def test_the_panel_pings_on_the_daily_check_and_logs_no_id(self):
        self.on()
        self.region_is("other")
        self.signed_up()
        ns = self.panel_ns()
        P = self.methods(ns)
        P.send_ping(self.fake_self)
        self.assertEqual(ns["logged"], [("counter:", "sent")])
        self.assertEqual(len(Stub.calls), 1)
        self.assertNotIn(TOKEN, repr(ns["logged"]))
        self.assertNotIn(self.read_id, repr(ns["logged"]))


class Screen(Base):
    def test_started_only_with_the_switch_on_and_no_account(self):
        ns = self.panel_ns()
        P = self.methods(ns)
        self.local()
        P.signup_start(self.fake_self)
        self.assertEqual(ns["procs"], [])
        self.on()
        P.signup_start(self.fake_self)
        self.assertEqual(len(ns["procs"]), 1)
        self.assertEqual(ns["procs"][0][1:], [os.path.join(ROOT, "agent-panel-signup.py"), "screen"])
        self.signed_up()
        P.signup_start(self.fake_self)
        self.assertEqual(len(ns["procs"]), 1)  # answered: it does not come back

    def test_the_page_api(self):
        self.on()
        self.region_is("eu")
        api = S.ScreenApi()
        i = api.init()
        self.assertTrue(i["eu"])
        self.assertEqual(i["words"]["button"], S.words(i["lang"])["button"])
        self.region_is("other")
        self.assertFalse(api.init()["eu"])
        self.assertEqual(api.submit("a@example.invalid", False, False, False), {"err": "no_terms"})


class Texts(Base):
    def test_both_languages_hold_the_same_keys(self):
        t = S.texts()

        def keys(d, p=""):
            return {p + k + ("." + s if isinstance(d[k], dict) else "") for k in d for s in (d[k] if isinstance(d[k], dict) else [""])}
        self.assertEqual(keys(t["en"]), keys(t["tr"]))
        self.assertTrue(t["version"])
        for lang in ("en", "tr"):
            self.assertIn("{link}", t[lang]["notice"])
            self.assertIn("{link}", t[lang]["terms"])
            for k in ("counter_eu_label", "counter_notice", "marketing_text", "button"):
                self.assertTrue(t[lang][k].strip(), (lang, k))
        # no word of the sign-up text may sit in the page: it comes from the file
        with open(os.path.join(ROOT, "agent-signup.html"), encoding="utf-8") as f:
            page = f.read()
        for lang in ("en", "tr"):
            for k in ("heading", "lead", "optional", "marketing_label", "counter_notice", "button"):
                self.assertNotIn(t[lang][k], page, (lang, k))

    def test_a_missing_turkish_key_falls_back_to_english(self):
        w = S.words("tr")
        self.assertEqual(w["heading"], "Hesabınızı oluşturun")
        self.assertEqual(S.words("zz")["heading"], "Create your account")

    def test_the_links_are_held_as_constants(self):
        self.assertEqual(S.TERMS_URL, "https://firatada.com/claude-plus-fa/terms")
        self.assertEqual(S.PRIVACY_URL, "https://firatada.com/claude-plus-fa/privacy")


# ---------- the page, in headless Edge ----------
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const q = id => document.getElementById(id), calls = window.__calls, o = {};
  const type = v => { const e = q("email"); e.focus(); e.value = v; e.dispatchEvent(new Event("input", {bubbles: true})); };
  const leave = () => q("email").dispatchEvent(new Event("blur"));
  const tick = (id, v) => { const c = q(id); if (c.checked !== v) c.click(); };
  const mark = () => ({email: q("email-f").className, emailWhy: q("email-w").hidden ? "" : q("email-w").textContent,
                       terms: q("terms-row").className, termsWhy: q("terms-w").hidden ? "" : q("terms-w").textContent,
                       go: q("go").getAttribute("aria-disabled"), err: q("err").textContent, calls: calls.length,
                       goText: q("go").textContent.trim(), value: q("email").value,
                       shaking: [...document.querySelectorAll(".shake")].length});
  await wait(100);
  o.start = {heading: q("heading").textContent, lang: document.documentElement.lang, ticked: [...document.querySelectorAll("input[type=checkbox]")].map(c => c.checked),
             counterBox: !q("counter-row").hidden, counterInfo: q("counter-info").hidden ? "" : q("counter-info").textContent,
             noticeText: q("notice").textContent, noticeLink: q("notice").querySelector(".link").textContent,
             noticeBoxes: q("notice").querySelectorAll("input").length, go: q("go").getAttribute("aria-disabled"),
             buttons: [...document.querySelectorAll("button")].filter(b => !b.hidden && !b.classList.contains("clr") && !b.classList.contains("link")).map(b => b.textContent.trim()),
             termsText: q("terms-b").textContent, focus: document.activeElement.id,
             order: [...document.querySelectorAll("#form > *")].map(e => e.id || e.tagName)};
  // a press with nothing filled marks the fields and calls nothing
  q("go").click(); await wait(30);
  o.empty = mark();
  type("abc"); leave(); await wait(30);
  o.bad = mark();
  type("me@example.invalid"); await wait(30);
  o.good = mark();
  // an optional box never gates it, the Terms do
  tick("marketing", true); tick("marketing", false); tick("counter", false);
  await wait(10);
  o.optionalAlone = mark();
  q("go").click(); await wait(30);
  o.pressNoTerms = mark();
  tick("terms", true); await wait(30);
  o.ready = mark();
  // a server failure: said at the button, nothing typed is lost
  window.__next = {err: "offline"};
  q("go").click(); await wait(60);
  o.failed = mark();
  o.failedArgs = calls[0];
  // success: the spinner stays; a second press does nothing
  window.__next = "hang";
  tick("marketing", true); tick("counter", true);
  q("go").click(); await wait(30);
  q("go").click(); q("go").click(); await wait(30);
  o.busy = Object.assign(mark(), {cls: q("go").className, spin: !!q("go").querySelector(".spin")});
  o.busyArgs = calls[1];
  parent.document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e)}); });
</script>"""


def edge_page(eu, lang="en", reduced=False):
    if not EDGE:
        raise unittest.SkipTest("Microsoft Edge is not installed")
    with open(os.path.join(ROOT, "agent-signup.html"), encoding="utf-8") as f:
        page = f.read()
    stub = ("<script>window.__calls = []; window.__next = null; window.pywebview = {api: {"
            "init: () => Promise.resolve(%s), link: () => {}, "
            "submit: (...a) => { window.__calls.push(a); const n = window.__next; "
            "return n === 'hang' ? new Promise(() => {}) : Promise.resolve(n || {err: 'server'}); }}};"
            "addEventListener('DOMContentLoaded', () => dispatchEvent(new Event('pywebviewready')));</script>"
            % json.dumps({"words": S.words(lang), "lang": lang, "eu": eu}))
    page = page.replace("<script>\nconst $", stub + "<script>\nconst $", 1)
    at = page.rindex("</body>")
    page = page[:at] + MEASURE + page[at:]
    page = ('<pre id="tout"></pre><iframe id="f" width="440" height="900" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % json.dumps(page).replace("</", r"<\/"))
    d = tempfile.mkdtemp(prefix="claude-plus-test-signup-page-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=4000", "--dump-dom",
                            "--window-size=500,1000", "--force-device-scale-factor=1"] +
                           (["--force-prefers-reduced-motion"] if reduced else []) + ["file:///" + path.replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", timeout=90)
        m = re.search(r'<pre id="tout">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1):
            raise AssertionError("the page wrote nothing: " + r.stderr[-1500:])
        o = json.loads(html.unescape(m.group(1)))
        if "error" in o:
            raise AssertionError(o["error"])
        return o
    finally:
        shutil.rmtree(d, ignore_errors=True)


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eu, cls.other = edge_page(True), edge_page(False)

    def test_the_first_look_has_nothing_ticked_and_the_right_variant(self):
        for o in (self.eu, self.other):
            self.assertEqual(o["start"]["ticked"], [False, False, False])
            self.assertEqual(o["start"]["go"], "true")
            self.assertEqual(o["start"]["buttons"], ["Continue"])  # one button, no Skip
            self.assertEqual(o["start"]["noticeLink"], "Privacy Notice")
            self.assertEqual(o["start"]["noticeBoxes"], 0)  # a link, never a box
            self.assertEqual(o["start"]["noticeText"], "How we handle your data is explained in the Privacy Notice.")
            self.assertEqual(o["start"]["termsText"], "I accept the Terms of Use.")
            self.assertEqual(o["start"]["focus"], "email")
        self.assertTrue(self.eu["start"]["counterBox"])
        self.assertEqual(self.eu["start"]["counterInfo"], "")
        self.assertFalse(self.other["start"]["counterBox"])
        self.assertTrue(self.other["start"]["counterInfo"].startswith("Usage counter is on."))

    def test_notice_comes_before_the_optional_boxes_and_terms_last(self):
        order = self.eu["start"]["order"]
        self.assertLess(order.index("notice"), order.index("optional"))
        self.assertLess(order.index("optional"), order.index("marketing-row"))
        self.assertLess(order.index("counter-row"), order.index("terms-row"))
        self.assertLess(order.index("terms-row"), order.index("go"))

    def test_a_press_that_is_not_ready_marks_the_fields_and_calls_nothing(self):
        o = self.eu["empty"]
        self.assertIn("bad", o["email"])
        self.assertEqual(o["emailWhy"], "Enter your e-mail.")
        self.assertIn("bad", o["terms"])
        self.assertEqual(o["termsWhy"], "Tick the Terms of Use to continue.")
        self.assertEqual(o["calls"], 0)
        self.assertEqual(o["shaking"], 2)

    def test_a_wrong_address_is_marked_with_its_reason_and_clears_when_right(self):
        self.assertIn("bad", self.eu["bad"]["email"])
        self.assertEqual(self.eu["bad"]["emailWhy"], "Check your e-mail. It should look like name@example.com.")
        self.assertNotIn("bad", self.eu["good"]["email"])
        self.assertEqual(self.eu["good"]["emailWhy"], "")

    def test_only_the_terms_gate_continue(self):
        self.assertEqual(self.eu["good"]["go"], "true")  # the e-mail alone is not enough
        self.assertEqual(self.eu["optionalAlone"]["go"], "true")  # optional boxes ticked and unticked change nothing
        self.assertEqual(self.eu["pressNoTerms"]["calls"], 0)
        self.assertEqual(self.eu["ready"]["go"], "false")
        self.assertEqual(self.eu["ready"]["calls"], 0)

    def test_a_failure_is_said_at_the_button_and_nothing_typed_is_lost(self):
        o = self.eu["failed"]
        self.assertEqual(o["err"], "We could not reach the server. Check your connection and try again.")
        self.assertEqual(o["value"], "me@example.invalid")
        self.assertEqual(o["goText"], "Continue")
        self.assertEqual(o["go"], "false")  # it can be pressed again
        self.assertEqual(self.eu["failedArgs"], ["me@example.invalid", True, False, False])

    def test_the_second_press_does_nothing_and_the_button_spins(self):
        o = self.eu["busy"]
        self.assertEqual(o["calls"], 2)  # the failed one and this one: three presses, one call
        self.assertTrue(o["spin"])
        self.assertEqual(o["goText"], "Continuing")
        self.assertEqual(self.eu["busyArgs"], ["me@example.invalid", True, True, True])
        self.assertEqual(self.other["busyArgs"], ["me@example.invalid", True, True, True])  # the server ignores a tick there

    def test_turkish_and_reduced_motion(self):
        tr = edge_page(True, "tr")
        self.assertEqual(tr["start"]["lang"], "tr")
        self.assertEqual(tr["start"]["heading"], "Hesabınızı oluşturun")
        self.assertEqual(tr["start"]["noticeText"], "Verilerinizi nasıl işlediğimiz Aydınlatma Metni'nde anlatılır.")
        self.assertEqual(tr["start"]["buttons"], ["Devam"])
        rm = edge_page(True, reduced=True)
        self.assertEqual(rm["empty"]["calls"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
