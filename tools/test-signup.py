# Unit tests for the first-run sign-up, its Settings > Account section and the anonymous counter's ping
# (agent-panel-signup.py, agent-signup.html, their parts of agent-panel.pyw and agent-panel.html), against a local
# stand-in for the server (claude-plus-api, server/README.md): nothing here reaches the real one.
#   - THE SWITCH: "signup_screen" is false when absent or anything but true; with it false there is no network call
#     (urlopen is a tripwire), no form in the panel's page, no Account row, no ping, no module loaded, from every entry
#     point the panel has; the installer, the updater's list and the repo never set it;
#   - the region rule: the EU, the EEA, the UK and Switzerland are "eu", elsewhere "other", a region that cannot be
#     read is "eu";
#   - the install id: a random uuid made once and kept beside the user's other keys; a file that is not JSON is left alone;
#   - the sign-up body: exactly the server's fields, the counter box's tick sent in the EU and null elsewhere, the
#     marketing box a bool of its own, a refusal of the marketing box or the counter still signs up; no call for an
#     empty or wrong e-mail or an unticked Terms; a server that is down, slow to answer, too busy or wrong leaves nothing kept;
#   - consent changes: a Settings switch is a call to /consent and is kept only once the server took it; the EU's
#     counter is off until a yes, elsewhere on until a no;
#   - Delete My Data: /delete with the token, then the account and the install id are gone here and the form is due
#     again, handed to the page at once; a refusal clears nothing; a server that no longer knows the token clears here too;
#   - the ping: nothing without the switch, an account, or the region's consent; the body is the four fields only;
#     a failure is silent;
#   - the panel's side: Settings rows (none with the switch off, four with an account), the changes through
#     set_setting(), send_ping(), signup_page(), the page's signup_submit, and show_at_start() (a form that is due shows
#     the panel and brings it forward, even one that was hidden before an update);
#   - the panel's real page in headless Edge at its 280 px: the form in the cards' place and centred in it, no card,
#     search, foot or window button beside it, no sideways scroll, the panel's hero big over the title (smaller at a small height, gone with the form), Continue in sight at the usual height, at a small
#     height the form's own area scrolls and not the window; after Continue the cards are there; after Delete My Data
#     the form is back at once; on the top dock the form drops under the strip;
#   - the form: the EU variant (an unticked box) and the other (a switch, on), the Privacy Notice and the Terms open
#     and close in place under their links, the notice link has no box, Continue looks unavailable until the e-mail looks right and the Terms are ticked
#     and a press then marks the fields and calls nothing, a wrong e-mail is marked with its reason, an optional box
#     never gates it, a failure says so at the button and keeps what was typed, a second press does nothing;
#   - the texts: English and Turkish hold the same keys, and the page carries none of the words;
#   - VERIFICATION BEFORE USE: a sign-up is kept as pending with no attestation and the gate stays shut; /status
#     verified brings the attestation and opens it; polling every 4 s, every 15 s after 2 minutes, none once the link
#     expired; queued, disabled, failed and expired states; Resend and Change E-mail, their refusals and the limit's
#     wait; a sign-up the server removed brings the form back; all of it kept across a restart; in the page the
#     "Check your e-mail" screen in each state, and Esc never skips it;
#   - THE GATE: only a server-signed, unexpired attestation for this account's token opens it (a hand-written account,
#     an edited payload, another key, another token and an expired one do not); offline it holds until it expires;
#     renewal, the form's own retry for an expired account, Delete My Data; the panel's check_gate() and the Reply
#     window staying away; the Worker's own signature read by the app (needs Node).
# Run: python -I tools/test-signup.py   (the page tests need Microsoft Edge)
import ast, base64, hashlib, html, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading
import time, unittest, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
TOKEN = "T" * 43
with open(os.path.join(ROOT, "agent-panel.html"), encoding="utf-8") as _f:
    PANEL_HTML = _f.read()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = load("agent_panel_signup", os.path.join(ROOT, "agent-panel-signup.py"))
TS = load("test_settings", os.path.join(HERE, "test-settings.py"))


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def compress(p):
    z = pow(p[2], S._P - 2, S._P)
    x, y = p[0] * z % S._P, p[1] * z % S._P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def keypair(seed):
    """(public key bytes, sign function) of a test Ed25519 key, after RFC 8032."""
    h = hashlib.sha512(seed).digest()
    a = (int.from_bytes(h[:32], "little") & ((1 << 254) - 8)) | (1 << 254)
    public = compress(S._mul(a, S._G))

    def sign(msg):
        num = lambda raw: int.from_bytes(hashlib.sha512(raw).digest(), "little") % S._L
        r = num(h[32:] + msg)
        big_r = compress(S._mul(r, S._G))
        return big_r + ((r + num(big_r + public + msg) * a) % S._L).to_bytes(32, "little")
    return public, sign


PUBLIC, SIGN = keypair(b"k" * 32)
REAL_PUBLIC_KEY = S.PUBLIC_KEY
S.PUBLIC_KEY = b64(PUBLIC)  # the tests' own key in place of the server's


def attest(token=TOKEN, age=0, days=90, sign=SIGN):
    iat = int(time.time()) - age
    body = b64(json.dumps({"v": 1, "sub": hashlib.sha256(token.encode()).hexdigest(), "iat": iat,
                           "exp": iat + days * 86400}).encode())
    return body + "." + b64(sign(body.encode()))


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
        if self.path == "/signup":
            out = {"account_token": TOKEN, "pending": True, "mail": Stub.mode.get("mail", "sent")}
        elif self.path == "/attest":
            status = Stub.mode.get("attest_status", status)
            out = {"attestation": attest()}
        elif self.path == "/status":
            status = Stub.mode.get("status_status", status)
            out = Stub.mode.get("state", {"verified": False, "queued": False, "expired": False})
        elif self.path in ("/resend", "/change-email"):
            status = Stub.mode.get("link_status", status)
            out = {"ok": True, "mail": Stub.mode.get("mail", "sent")}
        else:
            out = {"ok": True}
        if status != 200:
            out = Stub.mode.get("error", {"error": "x"})
        if Stub.mode.get("garbage") and self.path == "/signup":
            out = {"account_token": "short", "pending": True, "mail": "disabled"}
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

    def signed_up(self, region="other", marketing=False, counter=None, mail="sent"):
        """An account kept on this PC, verified."""
        S.save_account({"email": "a@example.invalid", "token": TOKEN, "attestation": attest(), "mail": mail, "region": region,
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
        fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("send_ping", "show_at_start", "check_gate", "renew_signup", "poll_signup", "update_strip")]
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
            self.assertEqual(S.resend(), {"err": "disabled"})
            self.assertEqual(S.change_email("b@example.invalid"), {"err": "disabled"})
            self.assertEqual(S.check_status(), "off")
            self.assertFalse(S.poll_due(0))
            self.assertIsNone(S.wait_state())
            self.assertEqual(S.ping(), "off")
            self.assertEqual(S.account_rows(), [])
            self.assertFalse(S.screen_due())
            self.assertEqual(S.page(PANEL_HTML), PANEL_HTML)  # the panel's page as it was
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
        self.assertEqual(ns["signup_page"](PANEL_HTML), (PANEL_HTML, False))  # no form
        self.assertEqual(api_of(ns).signup_submit("a@example.invalid", True, False, False), {"err": "disabled"})
        self.assertEqual(api_of(ns).signup_resend(), {"err": "disabled"})
        self.assertEqual(api_of(ns).signup_change("a@example.invalid"), {"err": "disabled"})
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
    def go(self, email="Me@Example.invalid", terms=True, marketing=False, counter=True):
        return S.signup(email, terms, marketing, counter)

    def test_the_body_is_the_servers_fields_and_nothing_else(self):
        self.on(keepalive=True)
        self.region_is("eu")
        self.assertEqual(self.go(marketing=True, counter=True), {"ok": True, "pending": True})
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

    def test_eu_counter_is_the_boxes_tick_and_elsewhere_null_unless_switched_off(self):
        self.on()
        self.region_is("eu")
        self.go(counter=False)
        self.assertIs(Stub.calls[-1][2]["counter_consent"], False)  # a refusal is recorded, and Continue still works
        self.region_is("other")
        self.go(counter=True)  # the switch left on: no consent is asked there
        self.assertIsNone(Stub.calls[-1][2]["counter_consent"])
        self.assertEqual(Stub.calls[-1][2]["counter_region"], "other")
        self.go(counter=False)  # switched off: recorded, and the counter does not run
        self.assertIs(Stub.calls[-1][2]["counter_consent"], False)
        self.assertFalse(S.counter_on(S.account(), "other"))

    def test_account_is_kept_and_never_the_marketing_box_gate(self):
        self.on()
        self.region_is("other")
        self.assertEqual(self.go(marketing=False), {"ok": True, "pending": True})
        a = S.account()
        self.assertEqual((a["email"], a["token"], a["marketing"], a["counter"], a["region"]),
                         ("me@example.invalid", TOKEN, False, None, "other"))
        self.assertTrue(S.screen_due())  # the gate stays shut while it waits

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

    def test_settings_say_waiting_until_verified(self):
        self.on()
        self.go()
        rows = {r["key"]: r for r in S.account_rows()}
        self.assertEqual(rows["account_email"]["hint"], "me@example.invalid · Waiting for your e-mail")
        Stub.mode["state"] = {"verified": True, "attestation": attest()}
        self.assertEqual(S.check_status(), "verified")
        rows = {r["key"]: r for r in S.account_rows()}
        self.assertEqual(rows["account_email"]["hint"], "me@example.invalid · Verified")
        self.assertEqual([r["kind"] for r in rows.values()], ["note", "switch", "switch", "button"])  # no resend button


class Waiting(Base):
    def setUp(self):
        super().setUp()
        self.on()
        self.region_is("other")

    def sign(self, **mode):
        Stub.mode.update(mode)
        self.assertEqual(S.signup("a@example.invalid", True, False, True), {"ok": True, "pending": True})
        Stub.mode.clear()
        Stub.calls.clear()

    def age(self, seconds):
        S.save_account(dict(S.account(), sent_at=int(time.time()) - seconds))

    def state(self):
        return (S.wait_state() or {}).get("state")

    def test_the_gate_blocks_while_pending_and_survives_a_restart(self):
        self.sign()
        a = S.account()
        self.assertEqual((a["email"], a["token"], a["pending"], a["attestation"]), ("a@example.invalid", TOKEN, True, None))
        self.assertTrue(S.screen_due())
        again = load("agent_panel_signup_again", os.path.join(ROOT, "agent-panel-signup.py"))  # the panel restarted
        again.HOME, again.PUBLIC_KEY = self.tmp, S.PUBLIC_KEY
        self.assertEqual(again.wait_state(), {"email": "a@example.invalid", "state": "waiting"})
        self.assertTrue(again.screen_due())
        self.assertEqual(S.ping(), "no account")  # nothing is counted before it is verified
        self.assertFalse(S.renew_due())

    def test_status_before_and_after(self):
        self.sign()
        self.assertEqual(S.check_status(), "waiting")
        self.assertEqual(Stub.calls[-1][0], "/status")
        self.assertEqual(Stub.calls[-1][2], {"account_token": TOKEN})
        self.assertTrue(S.screen_due())
        Stub.mode["state"] = {"verified": True, "attestation": attest()}
        self.assertEqual(S.check_status(), "verified")
        self.assertFalse(S.screen_due())
        self.assertIsNone(S.wait_state())
        self.assertFalse(S.poll_due(0))

    def test_verified_without_a_good_attestation_opens_nothing(self):
        self.sign()
        for bad in (None, "x.y", attest(token="U" * 43), attest(sign=keypair(b"x" * 32)[1])):
            Stub.mode["state"] = {"verified": True, "attestation": bad}
            self.assertEqual(S.check_status(), "server")
            self.assertTrue(S.screen_due())

    def test_polling_every_4_s_then_every_15_and_never_after_the_link_expired(self):
        self.sign()
        now = time.time()
        self.assertTrue(S.poll_due(0, now))
        self.assertFalse(S.poll_due(now - 3, now))
        self.assertTrue(S.poll_due(now - 4, now))
        self.age(121)
        self.assertFalse(S.poll_due(time.time() - 14, time.time()))
        self.assertTrue(S.poll_due(time.time() - 15, time.time()))
        self.age(24 * 3600 + 1)
        self.assertEqual(self.state(), "expired")
        self.assertFalse(S.poll_due(time.time() - 3600))
        self.assertTrue(S.poll_due(0))  # once after a restart: it may have been pressed meanwhile

    def test_the_states_the_server_reports(self):
        self.sign()
        self.assertEqual(self.state(), "waiting")
        Stub.mode["state"] = {"verified": False, "queued": False, "expired": True}
        S.check_status()
        self.assertEqual(self.state(), "expired")
        self.assertFalse(S.poll_due(time.time() - 3600))

    def test_queued_then_sent_by_the_daily_run(self):
        self.sign(mail="queued")
        self.assertEqual(self.state(), "queued")
        self.age(2 * 86400)  # waiting for room is not an expired link
        self.assertEqual(self.state(), "queued")
        self.assertTrue(S.poll_due(time.time() - 15))
        Stub.mode["state"] = {"verified": False, "queued": False, "expired": False}
        S.check_status()
        self.assertEqual(self.state(), "waiting")
        self.assertLess(time.time() - S.account()["sent_at"], 5)

    def test_mail_not_switched_on_is_said_never_waited_for_in_silence(self):
        self.sign(mail="disabled")
        self.assertEqual(self.state(), "disabled")
        Stub.mode["state"] = {"verified": False, "queued": False, "expired": False, "mail": "disabled"}
        S.check_status()
        self.assertEqual(self.state(), "disabled")
        Stub.mode.clear()
        self.assertEqual(S.resend(), {"ok": True})  # the key is set by now
        self.assertEqual(self.state(), "waiting")

    def test_a_mail_that_failed(self):
        self.sign(mail="failed")
        self.assertEqual(self.state(), "failed")

    def test_resend_starts_the_wait_again(self):
        self.sign()
        self.age(24 * 3600 + 1)
        self.assertEqual(S.resend(), {"ok": True})
        self.assertEqual(Stub.calls[-1][0], "/resend")
        self.assertEqual(self.state(), "waiting")

    def test_resend_refused_says_how_long(self):
        self.sign()
        Stub.mode.update(link_status=429, error={"error": "resend_limit", "scope": "hour", "retry_after": 2461})
        self.assertEqual(S.resend(), {"err": "resend_hour", "n": 42})
        Stub.mode["error"] = {"error": "resend_limit", "scope": "day", "retry_after": 3601}
        self.assertEqual(S.resend(), {"err": "resend_day", "n": 2})
        Stub.mode["error"] = {"error": "rate_limited"}
        self.assertEqual(S.resend(), {"err": "too_many"})
        for lang in ("en", "tr"):
            for key in ("resend_hour", "resend_day"):
                self.assertIn("{n}", S.words(lang)["errors"][key])
        S.SERVER = "http://127.0.0.1:1"
        self.assertEqual(S.resend(), {"err": "offline"})
        self.assertEqual(self.state(), "waiting")  # nothing lost

    def test_change_email(self):
        self.sign()
        self.assertEqual(S.change_email(""), {"err": "no_email"})
        self.assertEqual(S.change_email("abc"), {"err": "bad_email"})
        self.assertEqual(S.change_email("A@Example.invalid"), {"ok": True, "same": True})
        self.assertEqual(Stub.calls, [])
        self.assertEqual(S.change_email("New@Example.invalid"), {"ok": True})
        self.assertEqual(Stub.calls[-1][0], "/change-email")
        self.assertEqual(Stub.calls[-1][2], {"account_token": TOKEN, "email": "New@Example.invalid"})
        self.assertEqual(S.wait_state(), {"email": "new@example.invalid", "state": "waiting"})
        Stub.mode.update(link_status=429, error={"error": "resend_limit", "scope": "hour", "retry_after": 60})
        self.assertEqual(S.change_email("c@example.invalid"), {"err": "resend_hour", "n": 1})
        self.assertEqual(S.account()["email"], "new@example.invalid")  # a refusal keeps the old one

    def test_verified_meanwhile(self):
        self.sign()
        Stub.mode.update(link_status=409, error={"error": "already_verified"}, state={"verified": True, "attestation": attest()})
        self.assertEqual(S.resend(), {"ok": True})
        self.assertFalse(S.screen_due())

    def test_a_signup_the_server_removed_brings_the_form_back(self):
        self.sign()
        Stub.mode["status_status"] = 401
        self.assertEqual(S.check_status(), "gone")
        self.assertIsNone(S.account())
        self.assertTrue(S.screen_due())
        self.assertIsNone(S.view()["wait"])

    def test_a_failed_ask_changes_nothing(self):
        self.sign()
        for status, kind in ((500, "server"), (429, "too_many")):
            Stub.mode["status_status"] = status
            self.assertEqual(S.check_status(), kind)
        S.SERVER = "http://127.0.0.1:1"
        self.assertEqual(S.check_status(), "offline")
        self.assertEqual(self.state(), "waiting")

    def test_the_panel_polls_and_opens_the_gate_and_logs_no_address(self):
        self.sign()
        ns = self.panel_ns()
        started = []

        class Now:  # a thread run where it is started
            def __init__(self, target, args=(), daemon=None):
                self.run = lambda: target(*args)

            def start(self):
                started.append(1)
                self.run()

        ns.update({"threading": type("T", (), {"Thread": Now}), "json": json, "RENEW_EVERY": 3600})
        P = self.methods(ns)
        p, js, drawn = P(), [], []
        p.gated, p.renew_tried, p.polled, p.polling, p.gate_looked = True, 0.0, 0.0, False, 5.0
        p.wait_seen = S.wait_state()
        p.window = type("W", (), {"evaluate_js": staticmethod(js.append)})
        p.update_strip = lambda: drawn.append(p.gated)
        now = time.time()
        p.check_gate(now)
        self.assertEqual([c[0] for c in Stub.calls], ["/status"])
        p.check_gate(now + 2)  # not due yet
        self.assertEqual(len(Stub.calls), 1)
        Stub.mode["state"] = {"verified": False, "queued": False, "expired": True}
        p.check_gate(now + 4)
        p.check_gate(now + 6)
        self.assertTrue(js[-1].startswith("signupView.update("), js)
        self.assertIn('"expired"', js[-1])
        n = len(Stub.calls)
        p.check_gate(now + 600)  # expired: no more asking
        self.assertEqual(len(Stub.calls), n)
        Stub.mode["state"] = {"verified": True, "attestation": attest()}
        p.polled = 0.0
        p.check_gate(now + 700)
        self.assertEqual(p.gate_looked, 0.0)  # looked at again at once
        p.check_gate(now + 701)
        self.assertEqual((p.gated, js[-1], drawn[-1]), (False, "signupView.close()", False))
        self.assertNotIn(TOKEN, repr(ns["logged"]))
        self.assertNotIn("example.invalid", repr(ns["logged"]))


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
        self.assertTrue(S.screen_due())  # the form is due again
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
        self.assertEqual(out["signup"]["words"]["button"], S.view()["words"]["button"])  # the form, at once
        self.assertFalse([r for r in out["rows"] if r["key"].startswith("account")])
        Stub.mode["status"] = 500
        self.signed_up()
        out = ns["set_setting"]("account_delete", True)
        self.assertTrue(out["err"])
        self.assertNotIn("signup", out)  # a refusal keeps the settings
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


class InPanel(Base):
    def test_the_form_goes_into_the_panels_page_before_the_first_draw(self):
        ns = self.panel_ns()
        self.local()
        self.assertEqual(ns["signup_page"](PANEL_HTML), (PANEL_HTML, False))
        self.on()
        page, due = ns["signup_page"](PANEL_HTML)
        self.assertTrue(due)
        self.assertIn('<body class="signup">', page)
        self.assertIn('id="signup"', page)
        self.assertLess(page.index('id="signup"'), page.index('<div id="bottom">'))
        self.signed_up()  # answered: the form is there for Delete My Data, not shown
        page, due = ns["signup_page"](PANEL_HTML)
        self.assertFalse(due)
        self.assertNotIn('<body class="signup">', page)
        self.assertIn('id="signup"', page)

    def test_a_due_form_shows_the_panel_whatever_hid_it(self):
        ns = self.panel_ns()
        shown = []
        ns["user32"] = type("U", (), {"ShowWindow": staticmethod(lambda h, n: shown.append(n))})
        P = self.methods(ns)

        def start(restoring, due):
            p = P()
            p.restoring, p.signup_due, p.visible, p.hwnd, p.raised = restoring, due, True, 1, 0
            p.raise_panel = lambda: setattr(p, "raised", p.raised + 1)
            del shown[:]
            p.show_at_start()
            return p.visible, list(shown), p.raised

        self.assertEqual(start(None, False), (True, [4], 0))  # as always: shown, no keyboard taken
        self.assertEqual(start({"visible": False}, False), (False, [], 0))  # hidden stays hidden
        self.assertEqual(start(None, True), (True, [4], 1))  # the form: shown and brought forward
        self.assertEqual(start({"visible": False}, True), (True, [4], 1))

    def test_the_pages_calls(self):
        self.on()
        self.region_is("eu")
        self.assertTrue(S.view()["eu"])
        self.assertEqual(S.view()["words"]["button"], S.words(S.view()["lang"])["button"])
        self.region_is("other")
        self.assertFalse(S.view()["eu"])
        api = api_of(self.panel_ns())
        self.assertEqual(api.signup_submit("a@example.invalid", False, False, False), {"err": "no_terms"})
        want = {"email": "a@example.invalid", "state": "waiting"}
        self.assertEqual(api.signup_submit("a@example.invalid", True, False, False), {"ok": True, "pending": True, "wait": want})
        self.assertTrue(S.screen_due())
        self.assertEqual(S.view()["wait"], want)
        self.assertEqual(api.signup_resend(), {"ok": True, "wait": want})
        self.assertEqual(api.signup_change("b@example.invalid"), {"ok": True, "wait": dict(want, email="b@example.invalid")})
        Stub.mode.update(link_status=401)
        r = api.signup_resend()
        self.assertEqual((r["err"], r["view"]["wait"]), ("gone", None))


def api_of(ns):
    """The panel's page calls for the sign-up form, taken out of agent-panel.pyw's Api."""
    with open(os.path.join(ROOT, "agent-panel.pyw"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Api")
    fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("signup_submit", "signup_resend", "signup_change")]
    space = {}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "agent-panel.pyw", "exec"), ns, space)
    return type("A", (), space)()


class Texts(Base):
    def test_both_languages_hold_the_same_keys(self):
        t = S.texts()

        def keys(d, p=""):
            return {p + k + ("." + s if isinstance(d[k], dict) else "") for k in d for s in (d[k] if isinstance(d[k], dict) else [""])}
        self.assertEqual(keys(t["en"]), keys(t["tr"]))
        self.assertTrue(t["version"])
        for lang in ("en", "tr"):
            self.assertIn("{link}", t[lang]["email_note"])
            self.assertIn("{link}", t[lang]["terms"])
            for k in ("counter_label", "counter_consent", "counter_off", "marketing_text", "button", "hide", "text_foot"):
                self.assertTrue(t[lang][k].strip(), (lang, k))
        # no word of the sign-up text may sit in the page: it comes from the file
        with open(os.path.join(ROOT, "agent-signup.html"), encoding="utf-8") as f:
            page = f.read()
        for lang in ("en", "tr"):
            for k in ("heading", "email_note", "optional", "marketing_label", "counter_off", "button"):
                self.assertNotIn(t[lang][k], page, (lang, k))

    def test_a_missing_turkish_key_falls_back_to_english(self):
        w = S.words("tr")
        self.assertEqual(w["heading"], "Hesabınızı oluşturun")
        self.assertEqual(S.words("zz")["heading"], "Create your account")

    def test_the_legal_texts_are_data_with_their_headings(self):
        t = S.texts()
        for lang in ("en", "tr"):
            for k in ("privacy_text", "terms_text"):
                self.assertTrue(t[lang][k][0].startswith("## "), (lang, k))
                self.assertTrue(any(l.startswith("### ") for l in t[lang][k]), (lang, k))
        self.assertIn("[contact e-mail]", "".join(t["en"]["privacy_text"]))  # the draft's open facts stay visible


class Gate(Base):
    def keep(self, attestation, **kw):
        S.save_account(dict({"email": "a@example.invalid", "token": TOKEN, "region": "other", "marketing": False,
                             "counter": None, "attestation": attestation}, **kw))

    def test_only_a_signed_attestation_opens_it(self):
        self.on()
        good = attest()
        self.keep(good)
        self.assertFalse(S.screen_due())
        body, sig = good.split(".")
        edited = json.loads(base64.urlsafe_b64decode(body + "=="))
        edited["exp"] += 10 ** 8
        for bad in (None, "", "yes", 5, body, body + ".", b64(json.dumps(edited).encode()) + "." + sig,
                    body + "." + b64(bytes(64)), attest(sign=keypair(b"x" * 32)[1]), attest(token="U" * 43)):
            self.keep(bad)
            self.assertTrue(S.screen_due(), bad)
        # an account file written by hand, as one would to skip the form
        with open(S.account_path(), "w") as f:
            json.dump({"email": "a@b.co", "token": "x", "signed_up": True}, f)
        self.assertTrue(S.screen_due())

    def test_the_switch_off_means_no_gate(self):
        self.local()
        self.keep("forged")
        self.assertFalse(S.screen_due())
        self.assertFalse(S.renew_due())
        self.assertEqual(S.renew(), "off")
        self.assertEqual(Stub.calls, [])

    def test_expiry_and_offline(self):
        self.on()
        S.SERVER = "http://127.0.0.1:1"  # offline
        self.keep(attest(age=89 * 86400))
        self.assertFalse(S.screen_due())  # not expired: keeps working
        self.assertEqual(S.renew(), "offline")
        self.assertFalse(S.screen_due())
        old = attest(age=91 * 86400)
        self.keep(old)
        self.assertTrue(S.screen_due())
        self.assertEqual(S.signup("a@example.invalid", True, False, False), {"err": "offline"})  # the retry line
        self.assertEqual(S.account()["attestation"], old)  # nothing lost

    def test_renewal_once_a_day(self):
        self.on()
        self.keep(attest())
        self.assertFalse(S.renew_due())
        old = attest(age=2 * 86400)
        self.keep(old)
        self.assertTrue(S.renew_due())
        self.assertEqual(S.renew(), "renewed")
        self.assertEqual(Stub.calls[-1][0], "/attest")
        self.assertEqual(Stub.calls[-1][2], {"account_token": TOKEN})
        self.assertNotEqual(S.account()["attestation"], old)
        self.assertFalse(S.renew_due())
        Stub.mode["attest_status"] = 401
        self.keep(old)
        self.assertEqual(S.renew(), "unknown")  # the server removed the account: the form comes back
        self.assertIsNone(S.account())
        self.assertTrue(S.screen_due())
        self.assertIsNone(S.view()["wait"])
        Stub.mode.update(attest_status=403, error={"error": "unverified"})
        self.keep(old)
        self.assertEqual(S.renew(), "unverified")  # kept, and waiting for its e-mail from now on
        self.assertTrue(S.screen_due())
        self.assertEqual(S.view()["wait"], {"email": "a@example.invalid", "state": "expired"})
        self.assertFalse(S.renew_due())

    def test_the_form_renews_this_pcs_own_account_instead_of_signing_up_again(self):
        self.on()
        self.region_is("other")
        self.keep(attest(age=91 * 86400))
        self.assertEqual(S.signup("A@example.invalid", True, False, True), {"ok": True})
        self.assertEqual([c[0] for c in Stub.calls], ["/attest"])
        self.assertFalse(S.screen_due())
        # an account the server dropped: a new sign-up
        Stub.calls.clear()
        Stub.mode["attest_status"] = 401
        self.keep(attest(age=91 * 86400))
        self.assertEqual(S.signup("a@example.invalid", True, False, True), {"ok": True, "pending": True})
        self.assertEqual([c[0] for c in Stub.calls], ["/attest", "/signup"])

    def test_delete_my_data_removes_the_attestation(self):
        self.on()
        self.signed_up()
        self.assertFalse(S.screen_due())
        S.delete_account()
        self.assertFalse(os.path.exists(S.account_path()))
        self.assertTrue(S.screen_due())

    def panel(self):
        ns = self.panel_ns()
        ns.update({"threading": threading, "json": json, "RENEW_EVERY": 3600, "SHOT_N": 3, "SHOT_H": 70,
                   "user32": type("U", (), {"ShowWindow": staticmethod(lambda *a: None)})})
        return ns, self.methods(ns)

    def test_the_panel_closes_and_opens_the_gate_while_running(self):
        self.on()
        self.signed_up()
        ns, P = self.panel()
        p, js, drawn = P(), [], []
        p.gated, p.renew_tried, p.polled, p.polling, p.wait_seen = False, 0.0, 0.0, False, None
        p.window = type("W", (), {"evaluate_js": staticmethod(js.append)})
        p.update_strip = lambda: drawn.append(p.gated)
        p.check_gate(time.time())
        self.assertEqual((p.gated, js, drawn), (False, [], []))
        self.keep("forged")
        p.renew_tried = time.time()  # no renewal in this step
        p.check_gate(time.time())
        self.assertTrue(p.gated)
        self.assertTrue(js[-1].startswith("signupView.show(") and js[-1].endswith(", false, true)"))
        self.assertEqual(drawn, [True])
        self.keep(attest())
        p.check_gate(time.time())
        self.assertEqual((p.gated, js[-1], drawn), (False, "signupView.close()", [True, False]))
        self.local()  # the switch off opens it too
        p.gated = True
        p.check_gate(time.time())
        self.assertFalse(p.gated)

    def test_the_reply_window_stays_away_while_gated(self):
        ns, P = self.panel()
        heads = []
        p = P()
        p.__dict__.update(strip_ready=True, hwnd=1, strip_drag=None, strip_shown=True, view_ready=False, pins=[],
                          visible=True, strip_on=False, reply_on=True, strip_key=None, strip_hwnd=1, view_at=None,
                          keeping=lambda: True, head_state=lambda: "HEAD", strip_rect=lambda n, head: (None, 0, 1.0),
                          push_head=heads.append, place_reply=lambda: None, view_close=lambda: None,
                          strip=type("W", (), {"evaluate_js": staticmethod(lambda s: None)}))
        for gated in (True, False):
            p.gated, p.strip_key = gated, None
            p.update_strip()
        self.assertEqual(heads, [None, "HEAD"])


class Worker(unittest.TestCase):
    def test_the_app_reads_what_the_server_signs(self):
        if not shutil.which("node"):
            raise unittest.SkipTest("Node is not installed")
        js = """
        import { generateKeyPairSync } from "node:crypto";
        import { handle } from "./src/worker.js";
        import { makeDb } from "./test/d1.js";
        const k = generateKeyPairSync("ed25519");
        const env = { DB: makeDb(), ATTEST_KEY: k.privateKey.export({ type: "pkcs8", format: "der" }).toString("base64") };
        const post = async (path, body) => (await handle(new Request("https://api.test" + path, { method: "POST",
          headers: { "content-type": "application/json" }, body: JSON.stringify(body) }), env)).json();
        const r = await post("/signup", { email: "a@example.invalid", install_id: "11111111-1111-4111-8111-111111111111", terms_version: "1",
          notice_version: "1", marketing_consent: false, counter_consent: null, counter_region: "other", app_version: "1", locale: "en" });
        const before = await post("/status", { account_token: r.account_token });
        env.DB.raw.exec("UPDATE app_tokens SET verified_at = 1");  // the e-mail's button, pressed
        const after = await post("/status", { account_token: r.account_token });
        console.log(JSON.stringify({ ...r, before, attestation: after.attestation, key: k.publicKey.export({ format: "jwk" }).x }));
        """
        r = subprocess.run(["node", "--input-type=module", "-e", js], cwd=os.path.join(ROOT, "server"),
                           capture_output=True, text=True, timeout=60)
        got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIs(got["pending"], True)
        self.assertEqual(got["before"]["verified"], False)
        self.assertNotIn("attestation", got["before"])
        real = S.PUBLIC_KEY
        try:
            S.PUBLIC_KEY = got["key"]
            self.assertTrue(S.verified(got["attestation"], got["account_token"]))
            self.assertIsNone(S.verified(got["attestation"], "U" * 43))
        finally:
            S.PUBLIC_KEY = real

    def test_the_embedded_key_is_a_curve_point(self):
        self.assertIsNotNone(S._point(S._unb64(REAL_PUBLIC_KEY)))


# ---------- the panel's page with the form in it, in headless Edge ----------
MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const el = id => document.getElementById(id), q = id => el("su-" + id), calls = window.__calls, o = {};
  const type = v => { const e = q("email"); e.focus(); e.value = v; e.dispatchEvent(new Event("input", {bubbles: true})); };
  const leave = () => q("email").dispatchEvent(new Event("blur"));
  const tick = (id, v) => { const c = q(id); if (c.checked !== v) c.click(); };
  const mark = () => ({email: q("email-f").className, emailWhy: q("email-w").hidden ? "" : q("email-w").textContent,
                       terms: q("terms-row").className, termsWhy: q("terms-w").hidden ? "" : q("terms-w").textContent,
                       go: q("go").getAttribute("aria-disabled"), err: q("err").textContent, calls: calls.length,
                       goText: q("go").textContent.trim(), value: q("email").value,
                       shaking: document.querySelectorAll(".su-shake").length});
  const seen = id => !!el(id) && el(id).getClientRects().length > 0 && getComputedStyle(el(id)).visibility !== "hidden";
  const AROUND = ["find", "q", "new", "list", "bottom", "footer", "status", "gear", "usage", "count", "replyw", "shots", "prefs"];
  const heroBox = () => {
    const e = q("hero"), r = e.getBoundingClientRect(), t = q("heading").getBoundingClientRect(),
          a = el("signup").getBoundingClientRect();
    return {seen: seen("su-hero"), w: r.width, h: r.height, gap: t.top - r.bottom, off: (r.left + r.right - a.left - a.right) / 2,
            strip: e.style.backgroundImage.slice(0, 20)};
  };
  const layout = () => {
    const a = el("signup"), b = a.getBoundingClientRect(), i = a.querySelector(".su-in").getBoundingClientRect(),
          g = q("go").getBoundingClientRect(), h = document.querySelector("header").getBoundingClientRect();
    return {shown: seen("signup"), cards: document.querySelectorAll("#list .card[data-id]").length,
            visible: AROUND.filter(seen), header: seen("hide") && h.height > 0, area: [b.left, b.top, b.right, b.bottom],
            above: i.top - b.top, below: b.bottom - i.bottom, leftGap: i.left - b.left, rightGap: b.right - i.right,
            wide: [document.documentElement.scrollWidth, innerWidth, a.scrollWidth, a.clientWidth],
            tall: [document.documentElement.scrollHeight, innerHeight, a.scrollHeight, a.clientHeight],
            go: [g.top, g.bottom], headerTop: h.top, hero: heroBox(),
            hideRight: innerWidth - el("hide").getBoundingClientRect().right,
            past: [...a.querySelectorAll("*")].filter(e => e.getClientRects().length && e.getBoundingClientRect().right > innerWidth + .5 && e.type !== "checkbox").length};
  };
  const card = id => ({id, title: "invoice check " + id, folder: "demo", path: "C:\\demo", status: null, waiting: false,
    ctx: 12, hidden: false, turn: null, bgSince: null, here: true, away: null, keep: null, distro: null, age: "2 h",
    headless: false, cache: null, via: null, viaOpen: false, credit: null, lead: false, bg: [], agents: []});
  app.update({sessions: [card("a"), card("b")], limits: {}, scanned: true, error: null, dbl: 500, claude: null,
              strip: true, reply: true, update: null, about: null, sizes: null, spend: null, paste: null, models: null});
  await wait(100);
  o.layout = layout();
  if (window.__only === "layout") { parent.document.getElementById("tout").textContent = JSON.stringify(o); return; }
  o.start = {heading: q("heading").textContent, lang: el("signup").lang, pageLang: document.documentElement.lang,
             ticked: [...el("signup").querySelectorAll("input[type=checkbox]")].map(c => c.checked),
             counterSwitch: q("counter-row").classList.contains("switch"), counterRole: q("counter").getAttribute("role"),
             counterText: [...q("counter-row").querySelectorAll(".su-t > *")].filter(e => !e.hidden).map(e => e.textContent),
             emailNote: q("email-note").textContent, noticeLink: q("email-note").querySelector(".su-link").textContent,
             noticeBoxes: q("email-note").querySelectorAll("input").length, go: q("go").getAttribute("aria-disabled"),
             buttons: [...q("form").querySelectorAll("button")].filter(b => !b.hidden && !b.classList.contains("su-clr") && !b.classList.contains("su-link")).map(b => b.textContent.trim()),
             termsText: q("terms-b").textContent, focus: document.activeElement.id,
             order: [...q("form").children].map(e => e.id.replace("su-", "") || e.tagName)};
  // each legal link opens its text in place, under it; Hide or the link again closes it
  // headless virtual time draws no frames, so a transition would stay at its start
  document.head.insertAdjacentHTML("beforeend", "<style>#signup .su-read { transition: none !important; }</style>");
  const reading = async (read, link) => {
    const box = q(read), l = q(link).querySelector(".su-link"), text = q(read + "-text");
    const state = () => ({expanded: l.getAttribute("aria-expanded"), seen: getComputedStyle(box).visibility === "visible",
                          height: Math.round(box.getBoundingClientRect().height)});
    const r = {shut: state(), top: l.getBoundingClientRect().top};
    l.click(); await wait(400);
    r.open = state(); r.moved = l.getBoundingClientRect().top - r.top;
    r.scrolls = text.scrollHeight > text.clientHeight; r.title = text.querySelector("h3").textContent;
    r.headings = text.querySelectorAll("h4").length; r.foot = q(read + "-v").textContent;
    r.wide = text.scrollWidth - text.clientWidth; r.ticked = q("terms").checked;
    q(read + "-hide").click(); await wait(400);
    r.hidden = state(); r.focusBack = document.activeElement === l;
    l.click(); await wait(400); l.click(); await wait(400);
    r.again = state();
    return r;
  };
  o.privacy = await reading("privacy", "email-note");
  o.terms = await reading("terms-read", "terms-b");
  // ticking the Terms closes any open text; unticking opens nothing; a text opens again afterwards
  const links = [q("email-note"), q("terms-b")].map(e => e.querySelector(".su-link"));
  const open = () => ["privacy", "terms-read"].map((r, i) => [q(r).classList.contains("open"), links[i].getAttribute("aria-expanded")]);
  links.forEach(l => l.click()); await wait(400);
  o.accept = {before: open()};
  tick("terms", true); await wait(400); o.accept.ticked = open();
  tick("terms", false); await wait(400); o.accept.unticked = open();
  links[0].click(); await wait(400); o.accept.again = open();
  links[0].click(); await wait(400);
  // a press with nothing filled marks the fields and calls nothing
  q("go").click(); await wait(30);
  o.empty = mark();
  type("abc"); leave(); await wait(30);
  o.bad = mark();
  type("me@example.invalid"); await wait(30);
  o.good = mark();
  // an optional box never gates it, the Terms do
  const was = q("counter").checked;
  tick("marketing", true); tick("marketing", false); tick("counter", !was); tick("counter", was);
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
  // the call under way: the button spins; a second press does nothing
  let answer;
  window.__next = new Promise(r => { answer = r; });
  tick("marketing", true); tick("counter", true);
  q("go").click(); await wait(30);
  q("go").click(); q("go").click(); await wait(30);
  o.busy = Object.assign(mark(), {cls: q("go").className, spin: !!q("go").querySelector(".su-spin")});
  o.busyArgs = calls[1];
  // success: the cards where the form was
  answer({ok: true}); await wait(400);
  o.after = {hero: seen("su-hero"), form: seen("signup"), cards: [...document.querySelectorAll("#list .card[data-id]")].filter(c => c.getClientRects().length).length,
             visible: AROUND.filter(seen)};
  // Delete My Data in Settings: the form again, at once, empty
  window.__setting = {rows: [], t: "Deleted.", err: false, signup: window.SIGNUP.view};
  el("gear").click(); await wait(30);
  saveSetting("account_delete", true); await wait(60);
  o.deleted = {form: seen("signup"), visible: AROUND.filter(seen), done: q("done").hidden ? "" : q("done").textContent,
               value: q("email").value, ticked: q("terms").checked, goText: q("go").textContent.trim()};
  // the gate while the panel runs: close() brings the cards, show(..., later) takes them away again, Settings with them
  signupView.close(); await wait(400);
  el("gear").click(); await wait(30);
  signupView.show(window.SIGNUP.view, false, true); await wait(60);
  o.gate = {form: seen("signup"), visible: AROUND.filter(seen)};
  type("half@typ"); await wait(10);
  for (const t of [q("email"), q("email"), document.body, document.body])  // Esc clears the field, never the form
    t.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await wait(30);
  o.gate.afterEsc = {form: seen("signup"), visible: AROUND.filter(seen)};
  type("half@typ");
  signupView.show(window.SIGNUP.view, false, true);
  o.gate.kept = q("email").value;
  parent.document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e) + " / " + window.__err}); });
</script>"""


def panel_with_form(eu, lang):
    """agent-panel.html as the panel serves it with the switch on and no account."""
    d = tempfile.mkdtemp(prefix="claude-plus-test-signup-")
    real = S.HOME, S.region, S.ui_language
    try:
        os.makedirs(os.path.join(d, ".claude"))
        S.HOME, S.region, S.ui_language = d, lambda: "eu" if eu else "other", lambda: lang
        with open(S.local_path(), "w") as f:
            json.dump({"signup_screen": True}, f)
        return S.page(PANEL_HTML)
    finally:
        S.HOME, S.region, S.ui_language = real
        shutil.rmtree(d, ignore_errors=True)


def edge_page(eu, lang="en", reduced=False, width=280, height=900, top=False, only="", script=None):
    if not EDGE:
        raise unittest.SkipTest("Microsoft Edge is not installed")
    page = panel_with_form(eu, lang)
    stub = ("<script>onerror = (m, f, l, c) => { window.__err = m + ' @' + l + ':' + c; }; window.__calls = []; window.__next = null; window.__setting = null; window.__only = %s; %s"
            "const stubApi = {"
            "set_setting: () => Promise.resolve(window.__setting), settings: () => Promise.resolve([]), "
            "signup_submit: (...a) => { window.__calls.push(a); return Promise.resolve(window.__next || {err: 'server'}); },"
            "signup_resend: () => { window.__calls.push(['resend']); return Promise.resolve(window.__next); },"
            "signup_change: e => { window.__calls.push(['change', e]); return Promise.resolve(window.__next); }};"
            "window.pywebview = {api: new Proxy(stubApi, {get: (t, k) => t[k] || (() => Promise.resolve(null))})};"
            "addEventListener('DOMContentLoaded', () => dispatchEvent(new Event('pywebviewready')));</script>"
            % (json.dumps(only), "window.DOCK = 'top';" if top else ""))
    page = page.replace("<head>", "<head>" + stub, 1)
    # the hero's idle strips, as the panel inlines them
    strips = {}
    for name in ("hero-idle", "hero-idle@2x"):
        with open(os.path.join(ROOT, "mascot", name + ".webp"), "rb") as f:
            strips[name] = "data:image/webp;base64," + base64.b64encode(f.read()).decode("ascii")
    page = page.replace("/*MASCOT*/", "window.MASCOT = %s;" % json.dumps(strips), 1)
    at = page.rindex("</body>")
    page = page[:at] + (script or MEASURE) + page[at:]
    page = ('<meta charset="utf-8"><pre id="tout"></pre><iframe id="f" width="%d" height="%d" style="border:0"></iframe><script>'
            'document.getElementById("f").srcdoc = %s;</script>' % (width, height, json.dumps(page).replace("</", r"<\/")))
    d = tempfile.mkdtemp(prefix="claude-plus-test-signup-page-")
    try:
        path = os.path.join(d, "page.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                            "--user-data-dir=" + os.path.join(d, "profile"), "--virtual-time-budget=15000", "--dump-dom",
                            "--window-size=%d,%d" % (max(width, 500) + 40, height + 200), "--force-device-scale-factor=1"] +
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

    def test_the_form_stands_where_the_cards_are_and_nothing_else(self):
        for o in (self.eu, self.other):
            v = o["layout"]
            self.assertTrue(v["shown"])
            self.assertEqual(v["visible"], [])  # no search, list, foot, count or window button
            self.assertTrue(v["header"])
            self.assertEqual(v["hideRight"], 16)  # the hide button stays at the header's edge
            self.assertEqual(v["area"][1], 52)  # right under the header ...
            self.assertEqual(v["area"][3], 900)  # ... to the panel's bottom

    def test_it_is_centred_in_that_area(self):
        for o in (self.eu, self.other):
            v = o["layout"]
            self.assertAlmostEqual(v["leftGap"], v["rightGap"], delta=1)
            self.assertAlmostEqual(v["above"] - 8, v["below"] - 16, delta=1)  # the area's own padding aside
            self.assertGreater(v["above"], 20)

    def test_it_fits_the_narrow_panel(self):
        for o in (self.eu, self.other, edge_page(True, "tr", only="layout")):
            v = o["layout"]
            self.assertEqual(v["wide"], [280, 280, 280, 280])
            self.assertEqual(v["past"], 0)
        # Continue in sight without scrolling, on a 1080 and on a 768 high screen's panel, either language
        for height in (1040, 728):
            for lang in ("en", "tr"):
                v = edge_page(True, lang, height=height, only="layout")["layout"]
                self.assertLessEqual(v["go"][1], height, (height, lang, v))

    def test_the_hero_stands_big_over_the_title(self):
        for o in (self.eu, self.other):
            h = o["layout"]["hero"]
            self.assertTrue(h["seen"])
            self.assertEqual((h["w"], h["h"]), (112, 112))  # 40 % of the panel's width
            self.assertEqual(h["gap"], 8)  # above the title, never over it
            self.assertAlmostEqual(h["off"], 0, delta=1)
            self.assertTrue(h["strip"].startswith('url("data:image'))
            self.assertFalse(o["after"]["hero"])  # gone with the form
        low = edge_page(True, height=420, only="layout")["layout"]["hero"]
        self.assertEqual((low["w"], low["gap"]), (32, 8))  # smaller where there is no room

    def test_a_low_panel_scrolls_the_form_not_the_window(self):
        v = edge_page(True, height=420, only="layout")["layout"]
        page, window, content, area = v["tall"]
        self.assertEqual(page, window)
        self.assertGreater(content, area)
        self.assertGreaterEqual(v["above"], 0)  # its top is not cut off
        self.assertEqual(v["headerTop"], 0)

    def test_on_the_top_dock_it_drops_under_the_strip(self):
        v = edge_page(True, width=1280, height=486, top=True, only="layout")["layout"]
        self.assertTrue(v["shown"])
        self.assertEqual(v["visible"], [])
        left, top, right, bottom = v["area"]
        self.assertEqual((top, right - left), (52, 320))
        self.assertAlmostEqual(left, 1280 - right, delta=1)
        self.assertLessEqual(bottom, 486)

    def test_after_continue_the_cards_are_there(self):
        for o in (self.eu, self.other):
            self.assertFalse(o["after"]["form"])
            self.assertEqual(o["after"]["cards"], 2)
            for need in ("find", "list", "bottom", "gear", "count"):
                self.assertIn(need, o["after"]["visible"])

    def test_after_delete_my_data_the_form_is_back_at_once(self):
        d = self.eu["deleted"]
        self.assertTrue(d["form"])
        self.assertEqual(d["visible"], [])
        self.assertEqual(d["done"], "Your data is deleted.")
        self.assertEqual((d["value"], d["ticked"], d["goText"]), ("", False, "Continue"))

    def test_the_gate_closing_while_running_and_esc_does_not_open_it(self):
        g = self.eu["gate"]
        self.assertEqual((g["form"], g["visible"]), (True, []))
        self.assertEqual(g["afterEsc"], {"form": True, "visible": []})
        self.assertEqual(g["kept"], "half@typ")  # a form already there is left as typed

    def test_the_first_look_has_nothing_ticked_and_the_right_variant(self):
        for o in (self.eu, self.other):
            self.assertEqual(o["start"]["go"], "true")
            self.assertEqual(o["start"]["buttons"], ["Continue"])  # one button, no Skip
            self.assertEqual(o["start"]["emailNote"], S.words("en")["email_note"].replace("{link}", "Privacy Notice"))
            self.assertEqual(o["start"]["noticeLink"], "Privacy Notice")
            self.assertEqual(o["start"]["noticeBoxes"], 0)  # a link, never a box
            self.assertEqual(o["start"]["termsText"], "I accept the Terms of Use.")
            self.assertEqual(o["start"]["focus"], "su-email")
        # the EU: an unticked consent box; elsewhere a switch, on
        eu, other = self.eu["start"], self.other["start"]
        self.assertEqual(eu["ticked"], [False, False, False])
        self.assertEqual(other["ticked"], [False, True, False])
        self.assertEqual((eu["counterSwitch"], eu["counterRole"]), (False, "checkbox"))
        self.assertEqual((other["counterSwitch"], other["counterRole"]), (True, "switch"))
        self.assertEqual(eu["counterText"], ["Usage counter", "Count my install.", "Tells us roughly how many people use Field Agents and which versions, so we know what to fix. Turn it off any time in Settings."])
        self.assertEqual(other["counterText"], ["Usage counter", "Tells us roughly how many people use Field Agents and which versions, so we know what to fix. Turn it off any time in Settings."])

    def test_the_legal_texts_open_in_place(self):
        for key, title in (("privacy", "Privacy Notice for claude-plus-fa"), ("terms", "Terms of Use for claude-plus-fa")):
            r = self.eu[key]
            self.assertEqual(r["shut"], {"expanded": "false", "seen": False, "height": 0})
            self.assertEqual((r["open"]["expanded"], r["open"]["seen"]), ("true", True))
            self.assertTrue(100 < r["open"]["height"] <= 330, r["open"])  # its own box: Continue stays near
            self.assertTrue(r["scrolls"])
            self.assertEqual(r["wide"], 0)
            self.assertTrue(r["title"].startswith(title), r["title"])
            self.assertGreater(r["headings"], 5)
            self.assertEqual(r["foot"], "Version v1")
            self.assertEqual((r["hidden"], r["again"]), (r["shut"], r["shut"]))
            self.assertTrue(r["focusBack"])
            self.assertFalse(r["ticked"])  # opening the Terms does not tick them
        self.assertAlmostEqual(self.eu["privacy"]["moved"], 0, delta=1)  # the pressed link stays where it was

    def test_ticking_the_terms_closes_an_open_text(self):
        a, shown, shut = self.eu["accept"], [True, "true"], [False, "false"]
        self.assertEqual(a["before"], [shown, shown])
        self.assertEqual(a["ticked"], [shut, shut])
        self.assertEqual(a["unticked"], [shut, shut])
        self.assertEqual(a["again"], [shown, shut])

    def test_notice_comes_before_the_optional_boxes_and_terms_last(self):
        order = self.eu["start"]["order"]
        self.assertEqual(order.index("email-note") + 1, order.index("privacy"))
        self.assertLess(order.index("privacy"), order.index("optional"))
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
        self.assertEqual(self.other["failedArgs"], ["me@example.invalid", True, False, True])  # the switch left on

    def test_the_second_press_does_nothing_and_the_button_spins(self):
        o = self.eu["busy"]
        self.assertEqual(o["calls"], 2)  # the failed one and this one: three presses, one call
        self.assertTrue(o["spin"])
        self.assertEqual(o["goText"], "Continuing")
        self.assertEqual(self.eu["busyArgs"], ["me@example.invalid", True, True, True])
        self.assertEqual(self.other["busyArgs"], ["me@example.invalid", True, True, True])

    def test_turkish_and_reduced_motion(self):
        tr = edge_page(True, "tr")
        self.assertEqual((tr["start"]["lang"], tr["start"]["pageLang"]), ("tr", "en"))
        self.assertEqual(tr["start"]["heading"], "Hesabınızı oluşturun")
        self.assertEqual(tr["start"]["noticeLink"], "Gizlilik Bildirimi")
        self.assertEqual(tr["privacy"]["foot"], "Sürüm v1")
        self.assertEqual(tr["start"]["buttons"], ["Devam"])
        rm = edge_page(True, reduced=True)
        self.assertEqual(rm["empty"]["calls"], 0)


# the "Check your e-mail" screen: after Continue, its states, Resend, Change E-mail, Esc, verified
WAIT_MEASURE = r"""<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const el = id => document.getElementById(id), q = id => el("su-" + id), calls = window.__calls, o = {};
  const seen = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
  const AROUND = ["find", "list", "bottom", "gear", "count", "replyw", "shots", "prefs"];
  const screen = () => ({
    wait: seen(q("wait")), form: seen(q("form")), around: AROUND.filter(i => seen(el(i))), hero: seen(q("hero")),
    heading: q("heading").textContent, sent: seen(q("sent")) ? q("sent").textContent : "",
    state: seen(q("state")) ? q("state").textContent.trim() : "", spin: [...q("wait").querySelectorAll(".su-spin")].filter(seen).length,
    buttons: [...q("wait").querySelectorAll("button:not(.su-clr)")].filter(seen).map(b => b.textContent.trim()),
    tips: [...q("wait").querySelectorAll("button:not(.su-clr)")].filter(seen).every(b => b.dataset.full),
    resendSaid: seen(q("resend-w")) ? q("resend-w").textContent : "", resendColor: getComputedStyle(q("resend-w")).color,
    resendUnder: Math.round(q("resend-w").getBoundingClientRect().top - q("resend").getBoundingClientRect().bottom),
    sendSaid: seen(q("send-w")) ? q("send-w").textContent : "", why: seen(q("other-w")) ? q("other-w").textContent : "",
    field: seen(q("other")) ? q("other").value : null, calls: calls.length,
    wide: [document.documentElement.scrollWidth, el("signup").scrollWidth, el("signup").clientWidth]});
  const W = (state, email = "me@example.invalid") => ({email, state});
  const press = async id => { q(id).click(); await wait(60); };
  app.update({sessions: [], limits: {}, scanned: true, error: null, dbl: 500, claude: null, strip: true, reply: true,
              update: null, about: null, sizes: null, spend: null, paste: null, models: null});
  const type = (id, v) => { q(id).value = v; q(id).dispatchEvent(new Event("input", {bubbles: true})); };
  type("email", "me@example.invalid"); q("terms").click();
  window.__next = {ok: true, pending: true, wait: W("waiting")};
  await press("go");
  o.waiting = screen();
  if (window.__only === "waiting") { parent.document.getElementById("tout").textContent = JSON.stringify(o); return; }
  for (const t of [document.body, q("resend")]) t.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await wait(60);
  o.esc = screen();
  window.__next = {err: "resend_hour", n: 42};
  await press("resend");
  o.refused = screen();
  let answer;
  window.__next = new Promise(r => { answer = r; });
  const before = calls.length;
  q("resend").click(); q("resend").click(); await wait(60);
  o.sending = Object.assign(screen(), {text: q("resend").textContent.trim(), more: calls.length - before});
  answer({ok: true, wait: W("waiting")}); await wait(60);
  o.resent = screen();
  await press("change");
  o.editing = screen();
  signupView.update(Object.assign({}, window.SIGNUP.view, {wait: W("expired")}));
  o.updateWhileTyping = screen();
  q("other").dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await wait(60);
  o.cancelled = screen();
  await press("change");
  type("other", "nope");
  await press("send");
  o.badAddress = screen();
  type("other", "new@example.invalid");
  window.__next = {err: "offline"};
  await press("send");
  o.changeFailed = screen();
  window.__next = {ok: true, wait: W("waiting", "new@example.invalid")};
  await press("send");
  o.changed = Object.assign(screen(), {args: calls[calls.length - 1]});
  for (const s of ["expired", "disabled", "failed", "queued"]) {
    signupView.update(Object.assign({}, window.SIGNUP.view, {wait: W(s)}));
    await wait(30);
    o[s] = Object.assign(screen(), {main: q("resend").classList.contains("main")});
  }
  signupView.close(); await wait(400);
  o.verified = {form: seen(el("signup")), around: AROUND.filter(i => seen(el(i)))};
  // the panel restarted while waiting, or the gate shut while running: the screen, not the form
  signupView.show(Object.assign({}, window.SIGNUP.view, {wait: W("waiting")}), false, true); await wait(60);
  o.back = screen();
  signupView.gone(Object.assign({}, window.SIGNUP.view, {wait: null})); await wait(60);
  o.gone = Object.assign(screen(), {said: seen(q("done")) ? q("done").textContent : ""});
  parent.document.getElementById("tout").textContent = JSON.stringify(o);
})().catch(e => { parent.document.getElementById("tout").textContent = JSON.stringify({error: String(e && e.stack || e) + " / " + window.__err}); });
</script>"""


class WaitPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = edge_page(True, script=WAIT_MEASURE)

    def test_continue_leads_to_check_your_email(self):
        v = self.o["waiting"]
        self.assertEqual((v["wait"], v["form"], v["around"], v["hero"]), (True, False, [], True))
        self.assertEqual(v["heading"], "Check your e-mail")
        self.assertEqual(v["sent"], "We sent a link to me@example.invalid. Press the button in it to start.")
        self.assertEqual((v["state"], v["spin"]), ("Waiting…", 1))
        self.assertEqual(v["buttons"], ["Resend E-mail", "Change E-mail"])
        self.assertTrue(v["tips"])
        self.assertEqual(v["wide"], [280, 280, 280])

    def test_esc_never_skips_it(self):
        self.assertEqual((self.o["esc"]["wait"], self.o["esc"]["around"]), (True, []))

    def test_a_refused_resend_says_why_in_red_at_the_button(self):
        v = self.o["refused"]
        self.assertEqual(v["resendSaid"], "You can ask for 3 e-mails an hour. Try again in 42 min.")
        self.assertEqual(v["resendColor"], "rgb(225, 29, 72)")
        self.assertTrue(0 <= v["resendUnder"] <= 4, v["resendUnder"])  # 4 px under it, fading in from 4 above

    def test_resend_spins_once_and_says_it_was_sent(self):
        s = self.o["sending"]
        self.assertEqual((s["text"], s["more"], s["resendSaid"]), ("Sending", 1, ""))
        self.assertEqual(self.o["resent"]["resendSaid"], "Sent. Only the newest link works.")

    def test_change_email_turns_the_line_into_the_field(self):
        v = self.o["editing"]
        self.assertEqual((v["field"], v["sent"], v["buttons"]), ("me@example.invalid", "", ["Send Link", "Cancel"]))
        self.assertEqual(self.o["updateWhileTyping"]["field"], "me@example.invalid")
        c = self.o["cancelled"]  # Esc: back to the screen, never past it
        self.assertEqual((c["wait"], c["field"], c["around"]), (True, None, []))
        self.assertEqual(self.o["badAddress"]["why"], "Check your e-mail. It should look like name@example.com.")
        self.assertEqual(self.o["badAddress"]["calls"], self.o["cancelled"]["calls"])
        f = self.o["changeFailed"]
        self.assertEqual((f["sendSaid"], f["field"]), ("We could not reach the server. Check your connection and try again.", "new@example.invalid"))
        done = self.o["changed"]
        self.assertEqual(done["args"], ["change", "new@example.invalid"])
        self.assertIn("new@example.invalid", done["sent"])
        self.assertIsNone(done["field"])

    def test_no_spinner_where_nothing_is_on_its_way(self):
        for state, heading in (("expired", "Your link has expired"), ("disabled", "We cannot send e-mail yet"),
                               ("failed", "The e-mail did not go out")):
            v = self.o[state]
            self.assertEqual((v["heading"], v["spin"], v["state"], v["main"]), (heading, 0, "", True), state)
            self.assertNotIn("We sent a link", v["sent"])
        q = self.o["queued"]
        self.assertEqual((q["heading"], q["spin"], q["main"]), ("Your e-mail is on its way", 1, False))

    def test_verified_the_cards_open_at_once(self):
        self.assertFalse(self.o["verified"]["form"])
        for need in ("find", "list", "bottom", "gear"):
            self.assertIn(need, self.o["verified"]["around"])

    def test_it_comes_back_and_a_removed_signup_brings_the_form(self):
        self.assertEqual((self.o["back"]["wait"], self.o["back"]["form"]), (True, False))
        g = self.o["gone"]
        self.assertEqual((g["wait"], g["form"], g["said"]), (False, True, S.words("en")["gone"]))

    def test_turkish(self):
        v = edge_page(True, "tr", script=WAIT_MEASURE, only="waiting")["waiting"]
        self.assertEqual(v["heading"], "E-postanızı kontrol edin")
        self.assertEqual(v["buttons"], ["E-postayı Yeniden Gönder", "E-postayı Değiştir"])
        self.assertEqual(v["wide"], [280, 280, 280])


if __name__ == "__main__":
    unittest.main(verbosity=1)
