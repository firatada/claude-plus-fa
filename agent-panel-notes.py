"""Page Notes' server (trial, memory/page-notes.md): serves page-notes.js to pages on this computer only.

Field Agents starts it at its own start (start()). It listens on 127.0.0.1:PORT, never on another address, and
answers one path, /page-notes.js. A request is served only when:
  - its Host is 127.0.0.1:PORT or localhost:PORT (a DNS name pointed at 127.0.0.1 by someone else is refused), and
  - its Origin, else its Referer, is a page on this computer (localhost, 127.0.0.1 or [::1], any port, http or https).
The bookmark loads the script with crossorigin="anonymous", so the browser always sends Origin, and the answer names
that origin in Access-Control-Allow-Origin; a page elsewhere gets 403 and the script never runs there.
Nothing is written to disk but the tokens' store (below), no request is logged (a request that fails is: its
traceback, through on_error).

Opened from Field Agents (memory/page-notes.md § Opened from Field Agents), the toolbar keeps a quiet connection here,
so the panel's Page Notes buttons show truthfully whether it is open, and can close it; Send to Session goes through
here too. Four more paths, under the same Host and Origin rules, each answering only that origin:
  POST /hello  the toolbar's first call: the token the panel set aside for this very origin (once, within HELLO_FOR
               seconds of the press), the sessions it may send to; none for a toolbar started by hand.
  GET  /live   its connection (an event stream): "close" when a Page Notes button closes it; its end tells the panel
               the toolbar is gone (x, a reload, the tab closed).
  POST /bye    the toolbar's x: gone at once.
  POST /send   Send to Session: the token, the session, the text (capped, control characters taken out); the panel
               checks the rest (the page in front) and pastes through its own Send path, never pressing Enter.
A token is bound to one origin (scheme, host and port) and the sessions named when it was set aside; a page of
another origin gets nothing. What cannot be prevented: a script of that page itself runs beside the toolbar and can
read the token and call Send as the toolbar does (memory/page-notes.md § Security).
"""
import http.server, json, os, queue, re, secrets, sys, threading, time, urllib.parse

PORT = 47615  # fixed: the bookmark names it; checked free and outside Windows' excluded ranges on 2026-12-24
HOST = "127.0.0.1"
PATH = "/page-notes.js"
HELLO, LIVE, BYE, SEND = "/hello", "/live", "/bye", "/send"
BODY_MAX = 200_000   # bytes of a request's body
SEND_MAX = 20_000    # characters of a text Send to Session pastes (more: refused with the count, never cut)
HELLO_FOR = 30.0     # seconds a token set aside at a press waits for its toolbar's /hello
LIVE_BEAT = 5.0      # seconds between the connection's comments (a dropped one fails the next write)
TOKEN_DAYS = 7       # a token not seen for this long is forgotten
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page-notes.js")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def local_origin(value):
    """True when value (an Origin or a Referer) is a page on this computer: http(s) on localhost, 127.0.0.1 or [::1].
    "null", other schemes and every other host are refused."""
    if not isinstance(value, str) or not value:
        return False
    try:
        u = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    if u.scheme not in ("http", "https"):
        return False
    host = (u.netloc.rsplit("@", 1)[-1])  # no user info is expected; a "user@host" form is judged by its host
    host = re.sub(r":\d+$", "", host).lower() if not host.startswith("[") else host.split("]")[0].lower() + "]"
    return host in LOCAL_HOSTS


def own_host(value, port=PORT):
    """True when the Host header names this server as the bookmark does (127.0.0.1:PORT or localhost:PORT)."""
    return isinstance(value, str) and value.lower() in ("127.0.0.1:%d" % port, "localhost:%d" % port)


def judge(path, host, origin, referer, port=PORT):
    """(status, allow_origin): 200 with the origin to allow, 404 for any other path, 403 for anyone else."""
    if urllib.parse.urlsplit(path).path != PATH:
        return 404, None
    if not own_host(host, port):
        return 403, None
    if origin is not None:  # sent: it alone decides ("null" included)
        return (200, origin) if local_origin(origin) else (403, None)
    if referer and local_origin(referer):  # a plain <script> without crossorigin sends only the Referer
        return 200, None
    return 403, None


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "claude-plus-page-notes"
    sys_version = ""

    def log_message(self, *args):  # no request is logged
        pass

    def _answer(self, head_only):
        status, allow = judge(self.path, self.headers.get("Host"), self.headers.get("Origin"),
                              self.headers.get("Referer"), self.server.server_address[1])
        body = b""
        if status == 200:
            try:
                with open(SCRIPT, "rb") as f:
                    body = f.read()
            except OSError:
                status = 500
        if status != 200:
            body = {403: b"Page Notes answers only pages on this computer (localhost).",
                    404: b"Not found.", 500: b"page-notes.js is missing. Run install.cmd again."}[status]
        self.send_response(status)
        self.send_header("Content-Type", "text/javascript; charset=utf-8" if status == 200 else "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Vary", "Origin")
        if allow:
            self.send_header("Access-Control-Allow-Origin", allow)
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def do_GET(self):
        if urllib.parse.urlsplit(self.path).path == LIVE and self.server.hub:
            return self._live()
        self._answer(False)

    def do_HEAD(self):
        self._answer(True)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        origin = self.headers.get("Origin")
        hub = self.server.hub
        try:
            n = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            n = 0
        if n > BODY_MAX:
            self.close_connection = True
            return self._json(413, {"t": "Too long to send. Use Copy."}, origin if local_origin(origin) else None)
        raw = self.rfile.read(n)  # read before any answer: a socket closed with bytes unread is reset on Windows
        if path not in (HELLO, BYE, SEND) or not hub:
            return self._json(404, {"t": "Not found."}, None)
        if not own_host(self.headers.get("Host"), self.server.server_address[1]) or not local_origin(origin):
            return self._json(403, {"t": "Page Notes answers only pages on this computer (localhost)."}, None)
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"t": "Page Notes could not read the request."}, origin)
        if path == HELLO:
            return self._json(200, hub.hello(origin, str(body.get("id") or "")), origin)
        if path == BYE:
            hub.bye(str(body.get("id") or ""))
            return self._json(200, {}, origin)
        return self._json(200, hub.send(origin, body), origin)

    def _json(self, status, obj, origin):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Vary", "Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(b)

    def _live(self):
        """The toolbar's quiet connection (an event stream): open while the toolbar is on the page; "close" is sent
        when a Page Notes button closes it; a comment every LIVE_BEAT seconds finds a connection the browser dropped."""
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        origin = self.headers.get("Origin")
        iid = (q.get("id") or [""])[0][:64]
        if not own_host(self.headers.get("Host"), self.server.server_address[1]) or not local_origin(origin) or not iid:
            return self._json(403, {"t": "Page Notes answers only pages on this computer (localhost)."}, None)
        hub = self.server.hub
        box = hub.connect(iid, origin, (q.get("t") or [""])[0][:64])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while not hub.stopped:
                try:
                    ev = box.get(timeout=LIVE_BEAT)
                except queue.Empty:
                    ev = None
                self.wfile.write(("event: %s\ndata: {}\n\n" % ev).encode() if ev else b": beat\n\n")
                self.wfile.flush()
                if ev == "close":
                    break
        except OSError:  # the browser dropped it: the toolbar is gone (x, a reload, the tab closed)
            pass
        finally:
            hub.disconnect(iid, box)
            self.close_connection = True


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # never share the port with another listener
    on_error = None  # called while a request's exception is handled (the panel's LoopGuard: panel.log)
    hub = None       # the toolbars Field Agents knows of (Hub), None when only the script is served

    def handle_error(self, request, client_address):
        """A request that failed: said through on_error (the server goes on either way); a browser that hung up is
        no failure. Without on_error, socketserver's own print (nowhere under pythonw)."""
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        if self.on_error:
            self.on_error()
        else:
            super().handle_error(request, client_address)


CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def clean_text(text):
    """Text only: line ends as \n, every control character but \n and \t taken out (the bidirectional and zero-width
    ones too, which could hide words in the terminal), None when it is not a string."""
    if not isinstance(text, str):
        return None
    return CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def port_of(origin):
    try:
        u = urllib.parse.urlsplit(origin)
        return u.port or (443 if u.scheme == "https" else 80)
    except (ValueError, AttributeError):
        return None


def origins_of(port):
    """The addresses a page of the local server on `port` can have (what the browser sends as Origin)."""
    return ["%s://%s:%d" % (sc, h, port) for sc in ("http", "https") for h in ("localhost", "127.0.0.1", "[::1]")]


class Hub:
    """The toolbars Field Agents knows of: the tokens set aside at a press of a Page Notes button, the tokens handed out
    (each bound to one origin and the sessions it may send to; kept in `store`, so a restarted panel knows them again
    when the toolbar connects back), and every toolbar connected now (by its instance id, whether opened from the panel
    or by the bookmark by hand). on_change(): a toolbar came or went; on_send(sid, text, origin): pastes the text into
    the session, returns {"t", "err"}."""

    def __init__(self, store=None, on_change=None, on_send=None):
        self.lock = threading.Lock()
        self.store, self.on_change, self.on_send = store, on_change, on_send
        self.pending = []   # [{"token", "origins", "sessions", "until"}], newest last
        self.tokens = self._load()
        self.live = {}      # instance id -> {"origin", "token", "box", "since"}
        self.stopped = False

    def _load(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                d = json.load(f)
            old = time.time() - TOKEN_DAYS * 86400
            return {str(k): v for k, v in d.items() if isinstance(v, dict) and local_origin(v.get("origin"))
                    and isinstance(v.get("sessions"), list) and float(v.get("seen") or 0) > old}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _save(self):
        if not self.store:
            return
        try:
            tmp = "%s.%d.tmp" % (self.store, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.tokens, f)
            os.replace(tmp, self.store)
        except OSError:
            pass

    def _changed(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def expect(self, port, sessions):
        """Sets a token aside for the toolbar about to open on the local server on `port` (any of its addresses),
        allowed to send to `sessions` ([{"sid", "name"}]). Returns it."""
        tok = secrets.token_urlsafe(24)
        with self.lock:
            now = time.time()
            self.pending = [p for p in self.pending if p["until"] > now] + [
                {"token": tok, "origins": origins_of(port), "sessions": list(sessions), "until": now + HELLO_FOR}]
        return tok

    def hello(self, origin, iid):
        """The toolbar's first call: the token set aside for this origin, handed out once; none when the panel set none
        aside (a toolbar started by hand, or a press too long ago)."""
        with self.lock:
            now = time.time()
            self.pending = [p for p in self.pending if p["until"] > now]
            p = next((p for p in reversed(self.pending) if origin in p["origins"]), None)
            if not p:
                return {"token": None, "sessions": []}
            self.pending.remove(p)
            self.tokens[p["token"]] = {"origin": origin, "sessions": p["sessions"], "seen": now}
            self._save()
            return {"token": p["token"], "sessions": p["sessions"]}

    def bound(self, token, origin):
        t = self.tokens.get(token) if token else None
        return t if t and t["origin"] == origin else None

    def connect(self, iid, origin, token):
        box = queue.Queue()
        with self.lock:
            t = self.bound(token, origin)
            if t:
                t["seen"] = time.time()
            self.live[iid] = {"origin": origin, "token": token if t else None, "box": box, "since": time.time()}
        self._changed()
        return box

    def disconnect(self, iid, box):
        with self.lock:
            gone = iid in self.live and self.live[iid]["box"] is box
            if gone:
                del self.live[iid]
        if gone:
            self._changed()

    def bye(self, iid):
        with self.lock:
            x = self.live.pop(iid, None)
        if x:
            x["box"].put("close")  # ends its stream at once
            self._changed()

    def open_ports(self):
        """{port: number of toolbars connected on a page of that local server}."""
        with self.lock:
            out = {}
            for x in self.live.values():
                p = port_of(x["origin"])
                out[p] = out.get(p, 0) + 1
            return out

    def close(self, port):
        """Asks every toolbar on a page of the local server on `port` to close (its notes stay in the page). Returns
        how many were asked."""
        with self.lock:
            xs = [x for x in self.live.values() if port_of(x["origin"]) == port]
        for x in xs:
            x["box"].put("close")
        return len(xs)

    def send(self, origin, body):
        """Send to Session from a toolbar: {"t", "err"}. Only a toolbar given a token for this very origin, only to a
        session that token names, text only and at most SEND_MAX characters; the panel (on_send) does the rest."""
        tok, sid = str(body.get("t") or ""), str(body.get("sid") or "")
        with self.lock:
            t = self.bound(tok, origin)
            if t:
                t["seen"] = time.time()
        if not t:
            return {"err": True, "t": "Send works on a page opened from Field Agents (its Page Notes buttons). "
                                      "Use Copy."}
        if sid not in [str(x.get("sid")) for x in t["sessions"]]:
            return {"err": True, "t": "That session is not one this page may send to. Use Copy."}
        text = clean_text(body.get("text"))
        if not text or not text.strip():
            return {"err": True, "t": "No notes yet. Press Add Note, then click an element."}
        if len(text) > SEND_MAX:
            return {"err": True, "t": "Too long to send: %d characters, at most %s. Use Copy." % (
                len(text), format(SEND_MAX, ","))}
        if not self.on_send:
            return {"err": True, "t": "Field Agents cannot send now. Use Copy."}
        return self.on_send(sid, text, origin)

    def stop(self):
        self.stopped = True


def start(port=PORT, on_error=None, hub=None):
    """Starts the server on its own thread: (server, None), or (None, why) when the port cannot be taken. on_error:
    called for a request that failed (Server.handle_error()); hub: the toolbars' Hub (the paths beyond the script)."""
    try:
        srv = Server((HOST, port), Handler)
        srv.on_error = on_error
        srv.hub = hub
    except OSError as e:
        return None, ("Page Notes could not start: port %d on this computer is taken by another program (%s)."
                      % (port, getattr(e, "winerror", None) or e.errno))
    threading.Thread(target=srv.serve_forever, name="page-notes", daemon=True).start()
    return srv, None


def bookmark(port=PORT):
    """The bookmark's one line (a javascript: URL): checks the page is on this computer, starts the toolbar already on
    the page again instead of loading it twice, else loads the script from this server; a failure to load says why in
    one sentence (this page's security rules block outside scripts, or Field Agents is not running)."""
    url = "http://127.0.0.1:%d%s" % (port, PATH)
    js = (
        "(function(){var d=document,w=window;"
        "function n(t){var e=d.createElement('div');e.textContent=t;"
        "e.style.cssText='position:fixed;right:16px;bottom:16px;z-index:2147483647;max-width:360px;padding:10px 14px;"
        "border-radius:10px;background:rgba(17,24,39,.9);color:#fff;font:13px/1.4 Segoe UI,system-ui,sans-serif;"
        "box-shadow:0 6px 24px rgba(0,0,0,.25);cursor:pointer';"
        "e.setAttribute('data-claude-page-notes-notice','');e.onclick=function(){e.remove()};"
        "(d.body||d.documentElement).appendChild(e);setTimeout(function(){e.remove()},9000)}"
        "if(!/^(localhost|127\\.0\\.0\\.1|\\[::1\\])$/.test(location.hostname)){"
        "n('Page Notes works only on pages served from this computer (localhost).');return}"
        "if(w.__claudePageNotes){w.__claudePageNotes.show();return}"
        "var u='%s',c=0,s=d.createElement('script');"
        "function v(e){if((e.blockedURI||'').indexOf(u.slice(0,-14))===0)c=1}"
        "d.addEventListener('securitypolicyviolation',v);"
        "s.crossOrigin='anonymous';s.src=u+'?v='+Date.now();"
        "s.onload=function(){d.removeEventListener('securitypolicyviolation',v)};"
        "s.onerror=function(){d.removeEventListener('securitypolicyviolation',v);s.remove();"
        "n(c?'This page blocks outside scripts, so Page Notes cannot load here. In Field Agents, open Settings, "
        "press Copy for the Console under Page Notes, and paste it into this page\\'s DevTools console.'"
        ":'Page Notes could not load. Is Field Agents running?')};"
        "(d.head||d.documentElement).appendChild(s)})()"
    ) % url
    return "javascript:" + js


def console_text():
    """The whole script, for a page whose security rules (CSP) block the bookmark's script: pasted into that page's
    DevTools console it runs there, since the console is not held to the page's rules. None when the file is missing."""
    try:
        with open(SCRIPT, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


# ---------------------------------------------------------------------------------------------------------------------
# Pressing the person's own Page Notes bookmark (memory/page-notes.md § Opened from Field Agents). Field Agents never
# opens a browser window of its own and never types into the address bar: it finds the tab whose address bar shows the
# server, brings it up (or opens the address in the default browser), reads that address bar once more right before,
# and presses the bookmark through Windows UI Automation (InvokePattern), as a click would. Chrome and Edge only (the
# Chromium views tree: the class names below are the same in every UI language).

BROWSERS = (("chrome.exe", ("Google", "Chrome")), ("msedge.exe", ("Microsoft", "Edge")))
WINDOW_CLASS = "Chrome_WidgetWin_1"
OMNIBOX, TABS, BAR = "OmniboxViewViews", ("Tab", "EdgeTab"), "BookmarkBarView"  # Edge names its tabs EdgeTab
MARK, FOLDER, OVERFLOW, MENU_ITEM = "BookmarkButton", "BookmarkFolderButton", "BookmarkMenuButtonBase", "MenuItemView"
# never walked into: the page itself (walking it would turn on the browser's accessibility for web pages, which costs)
PRUNE = ("MultiContentsView", "SidePanel", "Chrome_RenderWidgetHostHWND", "WebView", "ContentsWebView",
         "SidebarContentsSplitView", "AppLayerView", "MultiContentsBackgroundView")
# the local bookmarks, and those kept with a signed-in account (Chrome 159 keeps a synced profile's bar there alone)
BOOKMARK_FILES = ("Bookmarks", "AccountBookmarks")
OPEN_WAIT = 15.0   # seconds for a just-opened address to show in an address bar
TAB_WAIT = 1.0     # seconds for the address bar to follow a tab brought up (measured: within 0.1 s of the answer)
TAB_TRIES = 6      # background tabs named like the page tried at most, before the page is opened anew
TITLE_WAIT = 1.5   # seconds for the server's first page, to read its title


def needle(port=PORT):
    return "127.0.0.1:%d%s" % (port, PATH)


def user_data_dirs():
    """[(exe, user data folder)] of the browsers whose bookmarks are read."""
    base = os.environ.get("LOCALAPPDATA") or ""
    return [(exe, os.path.join(base, *parts, "User Data")) for exe, parts in BROWSERS]


def marks(port=PORT, dirs=None):
    """Every bookmark in every profile that loads this server's script: dicts {exe, profile, name, folders, rank}.
    folders: the folder names from the bookmarks bar down ([] on the bar itself), None for a bookmark outside the bar
    (Other or Mobile bookmarks, which no bar button reaches); rank: how many bookmarks of the same name come before it
    in the same folder (two named alike are told apart by their order)."""
    found, want = [], needle(port)
    for exe, d in (dirs or user_data_dirs()):
        try:
            profiles = sorted(os.listdir(d))
        except OSError:
            continue
        for prof, fname in [(p, n) for p in profiles for n in BOOKMARK_FILES]:
            try:
                with open(os.path.join(d, prof, fname), encoding="utf-8") as f:
                    roots = json.load(f).get("roots") or {}
            except (OSError, ValueError, AttributeError):
                continue

            def walk(node, folders):
                seen = {}
                for c in node.get("children") or []:
                    name = c.get("name") or ""
                    k = seen[name] = seen.get(name, -1) + 1
                    if c.get("type") == "folder":
                        walk(c, None if folders is None else folders + [name])
                    elif want in (c.get("url") or ""):
                        found.append({"exe": exe, "profile": prof, "name": name, "folders": folders, "rank": k})
            for key, root in roots.items():
                if isinstance(root, dict):
                    walk(root, [] if key == "bookmark_bar" else None)
    return found


def on_server(address, port):
    """True when an address bar's text is a page of the server on this computer's port (the scheme may be hidden)."""
    a = (address or "").strip()
    if not a or " " in a:
        return False
    if "://" not in a:
        a = "http://" + a
    try:
        u = urllib.parse.urlsplit(a)
        return (u.scheme in ("http", "https") and (u.hostname or "").lower() in ("localhost", "127.0.0.1", "::1")
                and (u.port or (443 if u.scheme == "https" else 80)) == port)
    except ValueError:
        return False


_UIA = {}


def _uia():
    """The .NET UI Automation client through pythonnet (which pywebview already loads in Field Agents)."""
    if not _UIA:
        import clr
        for name in ("UIAutomationClient", "UIAutomationTypes"):
            clr.AddReference(name + ", Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
        import System.Windows.Automation as A
        from System import IntPtr
        _UIA.update(A=A, IntPtr=IntPtr)
    return _UIA["A"], _UIA["IntPtr"]


def _windows(pids=None):
    """Top-level browser windows, front first: [(hwnd, pid, exe)]. pids: only these processes (the tests)."""
    import ctypes
    from ctypes import wintypes as W
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    out = []

    def exe_of(pid):
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return ""
        try:
            b, n = ctypes.create_unicode_buffer(520), W.DWORD(520)
            return os.path.basename(b.value).lower() if k.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)) else ""
        finally:
            k.CloseHandle(h)

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        c = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, c, 64)
        if c.value == WINDOW_CLASS and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) and not u.GetWindow(h, 4):
            p = W.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if pids is None or p.value in pids:
                e = exe_of(p.value)
                if e in dict(BROWSERS):
                    out.append((h, p.value, e))
        return True
    u.EnumWindows(cb, 0)
    return out


class Window:
    """One browser window's parts that matter here, found in one walk that never enters the page."""

    def __init__(self, hwnd, pid, exe):
        A, IntPtr = _uia()
        self.hwnd, self.pid, self.exe, self.A = hwnd, pid, exe, A
        self.omni, self.tabs, self.bar = None, [], None
        t = time.monotonic()
        self.root = A.AutomationElement.FromHandle(IntPtr(hwnd))
        self._walk(self.root, 0)
        self.walk_ms = int((time.monotonic() - t) * 1000)

    def _walk(self, e, depth):
        A = self.A
        w = A.TreeWalker.RawViewWalker
        c = w.GetFirstChild(e)
        while c is not None:
            try:
                cls = c.Current.ClassName
                if cls == OMNIBOX and self.omni is None:
                    self.omni = c
                elif cls in TABS and c.Current.ControlType == A.ControlType.TabItem:
                    self.tabs.append(c)
                elif cls == BAR and self.bar is None:
                    self.bar = c
                elif cls not in PRUNE and c.Current.ControlType != A.ControlType.Document and depth < 14:
                    self._walk(c, depth + 1)
            except Exception:  # an element gone while walked
                pass
            c = w.GetNextSibling(c)

    def address(self):
        try:
            return self.omni.GetCurrentPattern(self.A.ValuePattern.Pattern).Current.Value if self.omni else ""
        except Exception:
            return ""

    def selected(self):
        for t in self.tabs:
            try:
                if t.GetCurrentPattern(self.A.SelectionItemPattern.Pattern).Current.IsSelected:
                    return t
            except Exception:
                pass
        return None

    def select(self, tab):
        p = tab.GetCurrentPattern(self.A.SelectionItemPattern.Pattern)
        _act(p.Select)

    def bar_buttons(self):
        """The bookmarks bar's buttons in order: [(class, name, element)]; empty when the bar is not shown."""
        out = []
        if self.bar is None:
            return out
        w = self.A.TreeWalker.RawViewWalker
        c = w.GetFirstChild(self.bar)
        while c is not None:
            try:
                out.append((c.Current.ClassName, c.Current.Name, c))
            except Exception:
                pass
            c = w.GetNextSibling(c)
        return out


def _menu_items(pid, before):
    """Menu items in the browser's popup windows opened since `before` (a set of hwnds): [(name, element)]."""
    A, IntPtr = _uia()
    import ctypes
    from ctypes import wintypes as W
    u, hws = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h) and h not in before:
            hws.append(h)
        return True
    u.EnumWindows(cb, 0)
    items = []
    cond = A.PropertyCondition(A.AutomationElement.ClassNameProperty, MENU_ITEM)
    for h in hws:
        try:
            for e in A.AutomationElement.FromHandle(IntPtr(h)).FindAll(A.TreeScope.Descendants, cond):
                items.append((e.Current.Name, e))
        except Exception:
            pass
    return items


def _popups(pid):
    import ctypes
    from ctypes import wintypes as W
    u, hws = ctypes.windll.user32, set()

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            hws.add(h)
        return True
    u.EnumWindows(cb, 0)
    return hws


def _act(fn):
    """One UI Automation action (Invoke, Select, Expand, Collapse). Chrome carries it out and answers about 2 s after
    the call on a hidden desktop (measured 2026-12-28; the person's own desktop not measured), so the call returns
    once it has happened."""
    fn()


def _wait(test, seconds, step=0.05):
    end = time.monotonic() + seconds
    while True:
        r = test()
        if r or time.monotonic() >= end:
            return r
        time.sleep(step)


def press_mark(win, mark):
    """Presses one bookmark in one window: on the bar, or through its folders' menus from a folder on the bar.
    Returns None when pressed, else why not: "bar hidden", "hidden" (behind the bar's »), "not on the bar",
    "menu item not found"."""
    A = win.A
    folders, name, rank = mark["folders"], mark["name"], mark["rank"]
    buttons = win.bar_buttons()
    if not buttons:
        return "bar hidden"
    path = folders + [name]
    first = path[0]
    cls_first = FOLDER if folders else MARK
    same = [e for c, n, e in buttons if c == cls_first and n == first]
    k = rank if not folders else 0
    opened = []
    try:
        if len(same) > k:  # on the bar
            el = same[k]
            if not folders:
                _act(el.GetCurrentPattern(A.InvokePattern.Pattern).Invoke)
                return None
            before = _popups(win.pid)
            _act(el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern).Expand)
            opened.append(el)
            level = path[1:]
        else:  # behind the bar's », whose menu Chrome will not open through UI Automation (E_FAIL, 2026-12-28)
            return "hidden" if any(c == OVERFLOW for c, n, e in buttons) else "not on the bar"
        for i, part in enumerate(level):
            last = i == len(level) - 1
            want_rank = rank if last else 0
            items = _wait(lambda: [e for n, e in _menu_items(win.pid, before) if n == part], 2.0)
            if not items or len(items) <= max(want_rank, 0):
                return "menu item not found"
            el = items[max(want_rank, 0)]
            if last:
                _act(el.GetCurrentPattern(A.InvokePattern.Pattern).Invoke)
                opened = []
                return None
            before = _popups(win.pid)
            _act(el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern).Expand)
        return "menu item not found"
    finally:
        for el in reversed(opened):  # a menu left open is closed again
            try:
                _act(el.GetCurrentPattern(A.ExpandCollapsePattern.Pattern).Collapse)
            except Exception:
                pass


def page_title(port):
    """The <title> the local server on `port` gives for its first page, or None (at most TITLE_WAIT seconds)."""
    try:
        import urllib.request
        with urllib.request.urlopen("http://localhost:%d/" % port, timeout=TITLE_WAIT) as r:
            m = re.search(rb"<title[^>]*>([^<]{1,200})</title>", r.read(65536), re.I)
        return re.sub(r"\s+", " ", m.group(1).decode("utf-8", "replace")).strip() or None if m else None
    except Exception:
        return None


def find_tab(port, pids=None, title=None):
    """The browser window whose current tab shows the server, bringing up the server's tab where one is open in the
    background: (Window, how) or (None, None). Only tabs named like the server's page are tried (its title, or
    `localhost:port` for a page without one), at most TAB_TRIES, so a press never flips through someone's tabs;
    without one the page is opened anew."""
    wins = []
    for h, pid, exe in _windows(pids):
        try:
            wins.append(Window(h, pid, exe))
        except Exception:
            pass
    for w in wins:  # a window already showing it
        if on_server(w.address(), port):
            return w, "shown"
    named = lambda n: (title and n.startswith(title)) or ("localhost:%d" % port) in n or ("127.0.0.1:%d" % port) in n
    tries = 0
    for w in wins:  # a tab in the background
        was = w.selected()
        for t in [t for t in w.tabs if t is not was and named(t.Current.Name or "")]:
            if tries >= TAB_TRIES:
                break
            tries += 1
            try:
                w.select(t)
                # the address bar follows the tab a moment after it is selected
                if _wait(lambda: on_server(w.address(), port), TAB_WAIT):
                    return w, "tab"
            except Exception:
                continue
        if was is not None and w.selected() is not was:
            try:
                w.select(was)
            except Exception:
                pass
    return None, None


def front_shows(hwnd, port):
    """True when the window `hwnd` (the one in front) is a Chrome or Edge window whose address bar shows a page of the
    local server on `port`: Send to Session is taken only from the page the person is looking at."""
    for h, pid, exe in _windows():
        if h == hwnd:
            try:
                return on_server(Window(h, pid, exe).address(), port)
            except Exception:
                return False
    return False


def press(site, open_url=None, pids=None, dirs=None, title=None, front=None, port=PORT):
    """Brings up the tab of the local server on port `site` (opening it through open_url when none is open) and presses the Page
    Notes bookmark there. Returns {ok, why, how, ms}: why is a short reason when nothing was pressed ("no bookmark",
    "bar hidden", "no tab", "not the server", "not pressed"); how says where the tab came from (shown, tab, opened).
    front: called with the window's hwnd before the press (restores and raises it in Field Agents); port: the port
    the bookmark names (this server's; another in the tests)."""
    t0 = time.monotonic()
    steps = {}
    lap = lambda name: steps.__setitem__(name, int((time.monotonic() - t0) * 1000))
    out = lambda ok, why, how=None: {"ok": ok, "why": why, "how": how, "ms": int((time.monotonic() - t0) * 1000),
                                     "steps": steps}
    found = marks(port, dirs)
    title = title or page_title(site)
    on_bar = [m for m in found if m["folders"] is not None]
    if not found:
        return out(False, "no bookmark")
    if not on_bar:
        return out(False, "not on the bar")
    lap("marks")
    win, how = find_tab(site, pids, title)
    lap("tab")
    if win is None and open_url:
        open_url("http://localhost:%d/" % site)
        how = "opened"
        win = _wait(lambda: find_tab(site, pids)[0], OPEN_WAIT, 0.3)
    if win is None:
        return out(False, "no tab", how)
    if front:
        front(win.hwnd)
    lap("front")
    marks_here = [m for m in on_bar if m["exe"] == win.exe] or on_bar
    if not on_server(win.address(), site):  # read once more right before the press
        return out(False, "not the server", how)
    why = "not pressed"
    for m in marks_here:
        why = press_mark(win, m)
        if why is None:
            return out(True, None, how)
    return out(False, why, how)
