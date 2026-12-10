# The first-run sign-up and the anonymous counter, the app's side of server/ (claude-plus-api).
#
# EVERYTHING here is behind one switch: "signup_screen": true in ~/.claude/claude-plus.local.json. It is false when
# absent, anything but true counts as false, and nothing in the repo, the installer or the release sets it. With it
# false no function here opens a connection, shows anything or writes a file (enabled() is the first line of each).
#
# agent-panel.pyw loads it as a module: the sign-up form drawn inside the panel where the cards are (page() puts
# agent-signup.html into the panel's page, view() is what it draws), the Settings > Account rows, their changes and the
# daily ping; the unit tests import it. The words are in agent-panel-signup-texts.json, nowhere else.
#
# The gate: with the switch on, the panel shows the form instead of its cards, and no Reply window, unless the
# account holds a valid attestation: the server's Ed25519 signature over this account's token hash and an expiry,
# checked here with the public key below (signed_in()). A hand-written or edited account.json does not pass. It is
# renewed once a day (renew()); offline it keeps working until it expires. Nothing else is gated.
#
# Verification before use: a sign-up gets no attestation. The account is kept as pending and the form's place says
# "Check your e-mail" (wait_state()) while the panel asks /status (poll_due(), check_status()) until the e-mail's
# button was pressed, which brings the attestation.
#
# Local state: install_id (a random uuid, made once, never derived from the machine) in claude-plus.local.json; the
# account (e-mail, account_token, the choices as last sent) in ~/.claude/state/agent-panel/account.json. The token is
# never logged, never printed, never in the repo. The server's calls: server/README.md.
import base64, ctypes, hashlib, json, os, re, sys, time, urllib.error, urllib.request, uuid

SERVER = "https://claude-plus-api.firatada-com.workers.dev"
NET_WAIT = 15          # seconds a call to the server may take
PUBLIC_KEY = "sTxrbXR4g0Jyx0WDkG2UoadItxJjhWRag8YX86dpsz4"  # of the Worker's ATTEST_KEY secret (Ed25519, base64url)
RENEW_AFTER = 86400    # seconds after which an attestation is asked for again
POLL_FAST = 4          # seconds between two /status asks while waiting for the e-mail's button ...
POLL_SLOW = 15         # ... and once the link is older than POLL_BACKOFF
POLL_BACKOFF = 120
LINK_TTL = 24 * 3600   # a link's life (the server's VERIFY_TTL_HOURS): after it nothing is asked any more
HERE = os.path.dirname(os.path.abspath(__file__))
TEXTS = os.path.join(HERE, "agent-panel-signup-texts.json")
PAGE = os.path.join(HERE, "agent-signup.html")
HOME = None            # tests put a temp folder here; None: the user's home

# the EU, the EEA, the UK and Switzerland (ISO 3166 alpha-2)
EU_REGION = frozenset("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
                      "IS LI NO GB CH".split())
# the server's own check of an address (server/src/worker.js is.email), so a slip is caught before the call
EMAIL = re.compile(r"^[^\s@<>\"',;:\\()]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+$", re.I)


def home():
    return HOME or os.path.expanduser("~")


def local_path():
    return os.path.join(home(), ".claude", "claude-plus.local.json")


def account_path():
    return os.path.join(home(), ".claude", "state", "agent-panel", "account.json")


# ----- the switch and the local json -----
def read_local():
    """claude-plus.local.json as a dict; {} when there is none; None when it is not valid JSON (left alone)."""
    try:
        with open(local_path(), encoding="utf-8") as f:
            v = json.load(f)
    except OSError:
        return {}
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def enabled():
    """The safety switch: on only when claude-plus.local.json holds "signup_screen" as the value true."""
    v = read_local()
    return bool(v) and v.get("signup_screen") is True


def replace(tmp, path):
    """os.replace, tried again for a moment: Windows refuses it while another process has the file open."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8, None):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def write_local(key, value=None, drop=False):
    """One key of claude-plus.local.json set (or removed), the others kept; False when the file is not valid JSON."""
    v = read_local()
    if v is None:
        return False
    if drop:
        v.pop(key, None)
    else:
        v[key] = value
    os.makedirs(os.path.dirname(local_path()), exist_ok=True)
    tmp = local_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(v, f, indent=2, ensure_ascii=False)
        f.write("\n")
    replace(tmp, local_path())
    return True


def install_id():
    """The random install id: made once and kept in claude-plus.local.json; None when that file cannot be written."""
    v = read_local()
    if v is None:
        return None
    cur = v.get("install_id")
    if isinstance(cur, str) and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", cur):
        return cur
    new = str(uuid.uuid4())
    return new if write_local("install_id", new) else None


# ----- the account on this PC -----
def account():
    """{email, token, attestation, mail, region, marketing, counter} as kept after sign-up, or None (no account,
    unreadable). While it waits for the e-mail's button: "pending": true, no attestation, "sent_at" (when the last
    link was asked for), "queued", "expired"."""
    try:
        with open(account_path(), encoding="utf-8") as f:
            a = json.load(f)
    except (OSError, ValueError):
        return None
    return a if isinstance(a, dict) and isinstance(a.get("token"), str) and a["token"] and a.get("email") else None


def save_account(a):
    os.makedirs(os.path.dirname(account_path()), exist_ok=True)
    tmp = account_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(a, f, indent=2, ensure_ascii=False)
        f.write("\n")
    replace(tmp, account_path())


def forget_account():
    """The account file removed; True when it is gone."""
    try:
        os.remove(account_path())
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def screen_due():
    """The sign-up form takes the cards' place: the switch is on and no valid attestation is kept."""
    return enabled() and not signed_in()


# ----- the attestation -----
# Ed25519 verification after RFC 8032 section 6, in plain Python (no package to install). Public data only.
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P


def _add(a, b):
    e = (a[1] - a[0]) * (b[1] - b[0])
    f = (a[1] + a[0]) * (b[1] + b[0])
    g = 2 * a[3] * b[3] * _D
    h = 2 * a[2] * b[2]
    x, y, z, w = f - e, h - g, h + g, f + e
    return (x * y % _P, z * w % _P, y * z % _P, x * w % _P)


def _mul(n, p):
    q = (0, 1, 1, 0)
    while n:
        if n & 1:
            q = _add(q, p)
        p = _add(p, p)
        n >>= 1
    return q


def _point(raw):
    """The curve point 32 bytes stand for, or None."""
    y = int.from_bytes(raw, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * pow(2, (_P - 1) // 4, _P) % _P
    if (x * x - x2) % _P or (not x and sign):
        return None
    if x & 1 != sign:
        x = _P - x
    return (x, y, 1, x * y % _P)


_G = _point((4 * pow(5, _P - 2, _P) % _P).to_bytes(32, "little"))


def _verify(public, message, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    a, r, s = _point(public), _point(signature[:32]), int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little") % _L
    p, q = _mul(s, _G), _add(r, _mul(k, a))
    return not (p[0] * q[2] - q[0] * p[2]) % _P and not (p[1] * q[2] - q[1] * p[2]) % _P


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def verified(attestation, token, now=None):
    """The attestation's payload when the server signed it, for this account token, and it has not expired; else
    None."""
    try:
        body, sig = attestation.split(".")
        if not _verify(_unb64(PUBLIC_KEY), body.encode("ascii"), _unb64(sig)):
            return None
        p = json.loads(_unb64(body))
        if p["v"] != 1 or p["sub"] != hashlib.sha256(token.encode("ascii")).hexdigest():
            return None
        return p if p["exp"] > (time.time() if now is None else now) else None
    except Exception:
        return None


def signed_in(now=None):
    """An account with a valid attestation is kept on this PC."""
    a = account()
    return bool(a and verified(a.get("attestation"), a["token"], now))


def renew_due(now=None):
    """An account is kept whose attestation is a day old, expired or missing (a waiting one has /status instead)."""
    a = account() if enabled() else None
    if not a or a.get("pending"):
        return False
    now = time.time() if now is None else now
    p = verified(a.get("attestation"), a["token"], now)
    return not p or now - p.get("iat", 0) >= RENEW_AFTER


def renew():
    """A fresh attestation for the kept account from /attest. "renewed", or why not: off, unknown (the server has no
    such account: it is forgotten here too, so the form comes back), unverified (it waits for its e-mail from now
    on), offline, server, too_many, local. Any other failure changes nothing here."""
    a = account() if enabled() else None
    if not a:
        return "off"
    try:
        att = call("/attest", {"account_token": a["token"]}).get("attestation")
    except Failed as e:
        now = account()
        if now and now["token"] == a["token"]:
            if e.kind == "unknown":
                return "unknown" if forget_account() else "local"
            if e.kind == "unverified":
                try:
                    save_account(dict(now, pending=True, attestation=None, sent_at=0, mail="", expired=True))
                except OSError:
                    return "local"
        return e.kind
    if not verified(att, a["token"]):
        return "server"
    now = account()
    if not now or now["token"] != a["token"]:
        return "off"  # deleted or replaced while the server answered: nothing is brought back
    try:
        save_account(dict(now, attestation=att))
    except OSError:
        return "local"
    return "renewed"


# ----- the words -----
def ui_language():
    """"tr" when Windows shows its own screens in Turkish, else "en"."""
    try:
        return "tr" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x1F else "en"
    except Exception:
        return "en"


def texts():
    """The texts file as a dict (empty sections when it is missing or unreadable)."""
    try:
        with open(TEXTS, encoding="utf-8") as f:
            t = json.load(f)
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def words(lang=None):
    """The sign-up screen's words in `lang`, English where a key is missing."""
    t = texts()
    en, own = t.get("en") or {}, t.get(lang or ui_language()) or {}
    out = dict(en, **own)
    out["errors"] = dict(en.get("errors") or {}, **(own.get("errors") or {}))
    return out


def text_version():
    return str(texts().get("version") or "unknown")


# ----- what this PC says about itself -----
def region_iso2():
    """The Windows region (Settings > Region > Country or region) as an ISO code, or None when it cannot be read."""
    try:
        k = ctypes.windll.kernel32
        geo = k.GetUserGeoID(16)  # GEOCLASS_NATION
        if geo in (0, -1, 0xFFFFFFFF):
            return None
        buf = ctypes.create_unicode_buffer(8)
        return buf.value.upper() if k.GetGeoInfoW(geo, 4, buf, 8, 0) and len(buf.value) == 2 else None  # GEO_ISO2
    except Exception:
        return None


def region_of(iso2):
    """"eu" for the EU, the EEA, the UK and Switzerland, and when the region could not be read (None); else "other"."""
    return "other" if iso2 and iso2.upper() not in EU_REGION and len(iso2) == 2 else "eu"


def region():
    return region_of(region_iso2())


def os_name():
    try:
        v = sys.getwindowsversion()
        return "Windows 11" if v.major == 10 and v.build >= 22000 else "Windows %d" % v.major
    except Exception:
        return "Windows"


def locale_name():
    try:
        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85) and re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2}", buf.value):
            return buf.value
    except Exception:
        pass
    return "en"


def app_version():
    for p in (os.path.join(HERE, "VERSION"), os.path.join(home(), ".claude", "claude-plus-fa.version")):
        try:
            with open(p, encoding="utf-8") as f:
                v = f.read().strip()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,31}", v):
                return v
        except OSError:
            pass
    return "0.0.0"


# ----- the server -----
class Failed(Exception):
    """A call that did not work; .kind is offline, server, too_many, unknown, unverified, verified (it is already) or
    resend_limit; .data is what the server said with it."""

    def __init__(self, kind, data=None):
        super().__init__(kind)
        self.kind = kind
        self.data = data or {}


def call(path, body):
    """POST `body` as JSON to the server; the answer as a dict. Failed(kind) for anything else. Never logs a body."""
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "claude-plus-fa"})
    try:
        with urllib.request.urlopen(req, timeout=NET_WAIT) as r:
            raw = r.read(65536)
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read(4096))
            error = said.get("error")
        except Exception:
            said, error = {}, None
        kind = {"unverified": "unverified", "already_verified": "verified", "resend_limit": "resend_limit"}.get(error)
        raise Failed(kind or {401: "unknown", 429: "too_many"}.get(e.code, "server"), said)
    except (urllib.error.URLError, OSError, ValueError):
        raise Failed("offline")
    try:
        out = json.loads(raw or b"{}")
    except ValueError:
        raise Failed("server")
    if not isinstance(out, dict):
        raise Failed("server")
    return out


# ----- sign-up -----
def signup(email, terms, marketing, counter):
    """The Continue press. `counter` is the counter's control: in the EU a box (its tick is the consent), elsewhere a
    switch that starts on (left on: null is sent; turned off: false). {"ok": True, "pending": True} once the account is
    kept and waits for its e-mail ({"ok": True} alone: this PC's own account was only renewed), else {"err": key} with
    key one of no_email, bad_email, no_terms, local, offline, server, too_many; nothing is kept on a failure, so the
    screen stays as it was."""
    if not enabled():
        return {"err": "disabled"}
    email = (email or "").strip()
    if not email:
        return {"err": "no_email"}
    if not EMAIL.match(email) or len(email) > 254:
        return {"err": "bad_email"}
    if terms is not True:
        return {"err": "no_terms"}
    iid = install_id()
    if not iid:
        return {"err": "local"}
    reg, version = region(), text_version()
    marketing = marketing is True
    kept = account()
    if kept and kept["email"] == email.lower() and not kept.get("pending") and not signed_in():
        # this PC's own account, its attestation run out: renewed, since a second sign-up of a known address gets a
        # token the server does not know, and the real one would be lost
        r = renew()
        if r == "renewed":
            if marketing and kept.get("marketing") is not True:
                set_consent("marketing", True)
            if counter is False and counter_on(kept, reg):
                set_consent("counter", False)
            return {"ok": True}
        if r == "unverified":
            return {"ok": True, "pending": True}
        if r != "unknown":  # unknown: the server dropped that account, so this is a new sign-up
            return {"err": r if r in ("offline", "too_many", "local") else "server"}
    body = {"email": email, "install_id": iid, "terms_version": version, "notice_version": version,
            "marketing_consent": marketing, "counter_consent": (counter is True) if reg == "eu" else (False if counter is False else None),
            "counter_region": reg, "app_version": app_version(), "locale": locale_name()}
    try:
        got = call("/signup", body)
    except Failed as e:
        return {"err": e.kind if e.kind != "unknown" else "server"}
    token = got.get("account_token")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token) or got.get("pending") is not True:
        return {"err": "server"}
    mail, now = str(got.get("mail") or ""), int(time.time())
    try:
        save_account({"email": email.lower(), "token": token, "attestation": None, "pending": True, "mail": mail,
                      "queued": mail == "queued", "expired": False, "sent_at": now, "region": reg,
                      "marketing": marketing, "counter": body["counter_consent"], "at": now})
    except OSError:
        return {"err": "local"}
    return {"ok": True, "pending": True}


# ----- waiting for the e-mail's button -----
def wait_state(now=None):
    """None unless the kept account waits for its e-mail; else {"email", "state"}: waiting (a link is out), queued
    (the server sends it with its next daily run), expired, disabled (the server cannot send e-mail yet) or failed."""
    a = account() if enabled() else None
    if not a or not a.get("pending") or signed_in(now):
        return None
    now = time.time() if now is None else now
    if a.get("mail") == "disabled":
        state = "disabled"
    elif a.get("queued"):
        state = "queued"
    elif a.get("expired") or now - a.get("sent_at", 0) >= LINK_TTL:
        state = "expired"
    elif a.get("mail") == "failed":
        state = "failed"
    else:
        state = "waiting"
    return {"email": a["email"], "state": state}


def poll_due(last, now=None):
    """Whether /status is to be asked again, `last` being when it was asked (0: not since the panel started, so once
    even for an old link: its button may have been pressed while the panel was closed). Every POLL_FAST seconds, every
    POLL_SLOW once the link is POLL_BACKOFF old, not at all once it has expired."""
    now = time.time() if now is None else now
    w = wait_state(now)
    if not w:
        return False
    if not last:
        return True
    if w["state"] == "expired":
        return False
    age = now - account().get("sent_at", 0)
    return now - last >= (POLL_FAST if w["state"] == "waiting" and age < POLL_BACKOFF else POLL_SLOW)


def _still(token, **change):
    """The waiting account changed, unless it was replaced or deleted while the server answered. False then."""
    a = account()
    if not a or a["token"] != token:
        return False
    save_account(dict(a, **change))
    return True


def check_status():
    """One /status ask for a waiting account: "verified" (the attestation is kept, the gate opens), "waiting", "gone"
    (the server deleted it: forgotten here, the form comes back), "off", or why the ask failed."""
    a = account() if enabled() else None
    if not a or not a.get("pending"):
        return "off"
    try:
        got = call("/status", {"account_token": a["token"]})
    except Failed as e:
        if e.kind == "unknown":
            now = account()
            return "off" if not now or now["token"] != a["token"] else "gone" if forget_account() else "local"
        return e.kind
    try:
        if got.get("verified") is True:
            att = got.get("attestation")
            if not verified(att, a["token"]):
                return "server"
            return "verified" if _still(a["token"], attestation=att, pending=False, queued=False, expired=False) else "off"
        change = {"queued": got.get("queued") is True, "expired": got.get("expired") is True}
        if got.get("mail") == "disabled":
            change["mail"] = "disabled"
        elif a.get("queued") and not change["queued"] and not change["expired"]:
            change.update(mail="sent", sent_at=int(time.time()))  # the daily run just sent it: its 24 hours start
        now = account()
        if now and any(now.get(k) != v for k, v in change.items()):
            _still(a["token"], **change)
    except OSError:
        return "local"
    return "waiting"


def _new_link(path, body, **change):
    """/resend or /change-email: {"ok": True} once the server took it (and the wait starts again here), or {"err":
    key}; resend_hour and resend_day carry "n", the minutes or hours left."""
    a = account()
    try:
        got = call(path, dict(body, account_token=a["token"]))
    except Failed as e:
        if e.kind == "resend_limit":
            day, left = e.data.get("scope") == "day", max(1, int(e.data.get("retry_after") or 0))
            unit = 3600 if day else 60
            return {"err": "resend_day" if day else "resend_hour", "n": -(-left // unit)}
        if e.kind == "verified":
            check_status()
            return {"ok": True}
        if e.kind == "unknown":
            forget_account()
            return {"err": "gone"}
        return {"err": e.kind}
    mail = str(got.get("mail") or "")
    try:
        _still(a["token"], mail=mail, queued=mail == "queued", expired=False, sent_at=int(time.time()), **change)
    except OSError:
        return {"err": "local"}
    return {"ok": True}


def resend():
    """The Resend E-mail press."""
    if not wait_state():
        return {"err": "disabled"}
    return _new_link("/resend", {})


def change_email(email):
    """Change E-mail's Send Link: another address for the waiting account. The same address changes nothing."""
    w = wait_state()
    if not w:
        return {"err": "disabled"}
    email = (email or "").strip()
    if not email:
        return {"err": "no_email"}
    if not EMAIL.match(email) or len(email) > 254:
        return {"err": "bad_email"}
    if email.lower() == w["email"]:
        return {"ok": True, "same": True}
    return _new_link("/change-email", {"email": email}, email=email.lower())



def counter_on(a, reg=None):
    """Whether the counter may run for this account: in the EU only after a yes, elsewhere unless it was declined."""
    eu = "eu" in (reg or region(), a.get("region"))
    return a.get("counter") is True if eu else a.get("counter") is not False


def set_consent(which, value):
    """A Settings switch: "marketing" or "counter" to `value`, sent to /consent (the server writes a new record) and
    kept here only once the server took it. {"ok": True} or {"err": key}."""
    a = account()
    if not enabled() or not a or which not in ("marketing", "counter") or not isinstance(value, bool):
        return {"err": "disabled"}
    try:
        call("/consent", {"account_token": a["token"], which + "_consent": value})
    except Failed as e:
        return {"err": e.kind}
    a[which] = value
    try:
        save_account(a)
    except OSError:
        return {"err": "local"}
    return {"ok": True}


def delete_account():
    """Delete My Data: /delete with the token, then the account and the install id are cleared here, so the screen
    is due again. {"ok": True, "gone": bool} (gone: the server no longer knew the account) or
    {"err": key}; nothing is cleared here unless the server answered."""
    a = account()
    if not enabled() or not a:
        return {"err": "disabled"}
    gone = False
    try:
        call("/delete", {"account_token": a["token"]})
    except Failed as e:
        if e.kind != "unknown":
            return {"err": e.kind}
        gone = True  # nothing on the server answers to this token: nothing is left there to delete
    if not forget_account():
        return {"err": "local"}
    if not write_local("install_id", drop=True):
        return {"err": "local"}
    return {"ok": True, "gone": gone}


def ping():
    """The daily counter call: only with the switch on, an account (so the screen was answered) and the counter's
    consent as the region requires. Failures are silent and the next daily check tries again. A string for a log or a
    test: what happened."""
    if not enabled():
        return "off"
    a = account()
    iid = install_id() if a else None
    if not a or a.get("pending") or not iid:
        return "no account"
    reg = region()
    if not counter_on(a, reg):
        return "no consent"
    try:
        call("/ping", {"install_id": iid, "app_version": app_version(), "os": os_name(), "region": reg})
    except Failed:
        return "failed"
    return "sent"


# ----- Settings > Account -----
def account_rows():
    """The settings view's Account rows (kind "note" and "switch" as the page draws them, "button" for Delete My
    Data), or [] with the switch off or no account kept: then Settings is as it always was."""
    a = account() if enabled() else None
    if not a:
        return []
    s = texts().get("settings") or {}
    eu = "eu" in (region(), a.get("region"))
    counter, marketing = counter_on(a), a.get("marketing") is True
    state = s.get("pending" if a.get("pending") or not signed_in() else "verified", "")
    return [
        {"key": "account_email", "section": "account", "kind": "note", "label": s.get("email_label", "E-mail"),
         "hint": a["email"] + " · " + state, "value": None, "blocked": None, "why": None},
        {"key": "account_counter", "section": "account", "kind": "switch", "label": s.get("counter_label", ""),
         "hint": s.get("counter_hint", "") + ((" " + s.get("counter_eu_off", "")) if eu and not counter else ""),
         "value": counter, "blocked": None, "why": None,
         "tip": s.get("counter_tip_on" if counter else "counter_tip_off", "")},
        {"key": "account_marketing", "section": "account", "kind": "switch", "label": s.get("marketing_label", ""),
         "hint": s.get("marketing_hint", ""), "value": marketing, "blocked": None, "why": None,
         "tip": s.get("marketing_tip_on" if marketing else "marketing_tip_off", "")},
        {"key": "account_delete", "section": "account", "kind": "button", "label": s.get("delete_label", ""),
         "hint": s.get("delete_hint", ""), "value": None, "blocked": None, "why": None, "tip": s.get("delete_tip", ""),
         "button": s.get("delete_label", ""), "busy": s.get("delete_busy", ""), "title": s.get("delete_title", ""),
         "text": s.get("delete_text", ""), "ok": s.get("delete_ok", ""), "outcome": s.get("delete_done", "")},
    ]


def account_change(key, value):
    """A change from the Settings > Account rows: (text, failed) for the line under them. `key` is one of the rows'."""
    s = texts().get("settings") or {}
    errors = s.get("errors") or {}
    if key == "account_delete":
        r = delete_account()
        if r.get("ok"):
            return s.get("delete_gone" if r.get("gone") else "delete_done", ""), False
    elif key in ("account_counter", "account_marketing") and isinstance(value, bool):
        which = key.split("_", 1)[1]
        r = set_consent(which, value)
        if r.get("ok"):
            return s.get("%s_msg_%s" % (which, "on" if value else "off"), ""), False
    else:
        return "Not saved: there is no such setting.", True
    return errors.get(r.get("err"), errors.get("server", "Not changed.")), True


# ----- the form inside the panel -----
def view():
    """What the form draws: its words, their language, the region's variant, and the "Check your e-mail" screen's
    state in the form's place when the account waits for its e-mail (else None)."""
    lang = ui_language()
    return {"words": words(lang), "lang": lang, "eu": region() == "eu", "wait": wait_state()}


def page(html):
    """The panel's page with the sign-up form in it, at its <!--signup--> mark. With the form due, <body> already
    says so, so the first draw is the form and never the cards. With the switch off, the page as it was."""
    if not enabled():
        return html
    with open(PAGE, encoding="utf-8") as f:
        part = f.read()
    due = screen_due()
    data = json.dumps({"view": view(), "due": due}).replace("</", "<\\/")
    html = html.replace("<!--signup-->", "<script>window.SIGNUP = %s;</script>\n%s" % (data, part), 1)
    return html.replace("\n<body>\n", '\n<body class="signup">\n', 1) if due else html
