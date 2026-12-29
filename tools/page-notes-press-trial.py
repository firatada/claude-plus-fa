"""Page Notes: does pressing the person's own bookmark through UI Automation hold? (memory/page-notes.md § Opened from
Field Agents). Runs agent-panel-notes.py's press() against throwaway Chrome and Edge profiles on a hidden desktop of
their own, never the person's browser, profile or screen:

    python tools/page-notes-press-trial.py OUT [--only chrome|edge] [--case NAME ...]

No -I: the UI Automation client comes through pythonnet in the user's site-packages. Every profile is made under
%TEMP%\\claude-plus-test-pnpress-<n>\\ and deleted after. The browsers run with sync off and every address outside
this computer sent to a dead proxy: Edge signs a fresh profile in to the Windows account by itself and would sync its
bookmarks (seen 2026-12-28); a run stops before anything else when a profile's sync is found on.

Each case prints one line: the case, what press() said, how long it took, and what the page shows (the toolbar, the
sentence, nothing), read through the browser's DevTools port (only to check; the press never uses it).
Writes OUT/press-trial.json with every result.
"""
import ctypes, json, os, runpy, shutil, socket, subprocess, sys, threading, time, http.server
from ctypes import wintypes as W

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXES = {"chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"}
SAFE = runpy.run_path(os.path.join(REPO, "tools", "browser_flags.py"))["SAFE"]  # one string, for on_desk()


def notes_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent_panel_notes", os.path.join(REPO, "agent-panel-notes.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --- the helper, run on the hidden desktop (UI Automation must run on the desktop it reads) -------------------------
def helper(argv):
    out = argv[argv.index("--out") + 1]
    a = json.loads(argv[argv.index("--args") + 1])
    try:
        m = notes_module()
        if a.get("port_override"):
            m.PORT = a["port_override"]

        def open_url(url):
            subprocess.Popen([a["exe"], "--user-data-dir=" + a["profile"]] + SAFE.split() + [url],
                             creationflags=0x08000000)
        r = m.press(a["port"], open_url=open_url if a.get("open") else None, pids=set(a["pids"]),
                    dirs=[(os.path.basename(a["exe"]).lower(), a["profile"])], title=a.get("title"))
        # what the trial wants to know besides: which tab is in front now in each window, and its address
        r["marks"] = m.marks(a["port"] if False else m.PORT, [(os.path.basename(a["exe"]).lower(), a["profile"])])
        r["windows"] = []
        if a.get("shot"):
            for i, (h, pid, exe) in enumerate(m._windows(set(a["pids"]))):
                window_shot(h, a["shot"] + "-%d.png" % i)
        for h, pid, exe in m._windows(set(a["pids"])):
            w = m.Window(h, pid, exe)
            r["windows"].append({"address": w.address(), "tabs": len(w.tabs), "bar": w.bar is not None,
                                 "walk_ms": w.walk_ms, "bar_rect": str(w.bar.Current.BoundingRectangle) if w.bar
                                 else None, "bar_offscreen": w.bar.Current.IsOffscreen if w.bar else None})
    except Exception as e:
        import traceback
        r = {"ok": False, "why": "helper failed: " + traceback.format_exc()[-1500:]}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(r, f)


def window_shot(hwnd, path):
    """A picture of a window on the hidden desktop (PrintWindow with PW_RENDERFULLCONTENT)."""
    from PIL import Image
    g = ctypes.windll.gdi32
    r = W.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    dc = ctypes.windll.user32.GetWindowDC(hwnd)
    mdc = g.CreateCompatibleDC(dc)
    bmp = g.CreateCompatibleBitmap(dc, w, h)
    g.SelectObject(mdc, bmp)
    ctypes.windll.user32.PrintWindow(hwnd, mdc, 2)
    buf = ctypes.create_string_buffer(w * h * 4)
    bi = (ctypes.c_uint32 * 10)(40, w, (-h) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
    g.GetDIBits(mdc, bmp, 0, h, buf, bi, 0)
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    ctypes.windll.user32.ReleaseDC(hwnd, dc)


# --- the hidden desktop ---------------------------------------------------------------------------------------------
u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
u.CreateDesktopW.restype = W.HANDLE
u.CreateDesktopW.argtypes = [W.LPCWSTR, W.LPCWSTR, W.LPVOID, W.DWORD, W.DWORD, W.LPVOID]
k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
DESK = "cp_pn_press"


class SI(ctypes.Structure):
    _fields_ = ([("cb", W.DWORD), ("r", W.LPWSTR), ("desk", W.LPWSTR), ("title", W.LPWSTR)]
                + [(n, W.DWORD) for n in "x y xs ys xc yc fill flags".split()]
                + [("show", W.WORD), ("cb2", W.WORD), ("r2", W.LPVOID), ("i", W.HANDLE), ("o", W.HANDLE),
                   ("e", W.HANDLE)])


class PI(ctypes.Structure):
    _fields_ = [("p", W.HANDLE), ("t", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


def on_desk(cmd, cwd, show=None):
    si = SI()
    si.cb = ctypes.sizeof(si)
    si.desk = "WinSta0\\" + DESK
    if show is not None:
        si.flags, si.show = 1, show  # STARTF_USESHOWWINDOW
    pi = PI()
    if not k.CreateProcessW(None, ctypes.create_unicode_buffer(cmd), None, None, False, 0x08000000, None, cwd,
                            ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error())
    return pi


def run_helper(args, work, timeout=90):
    out = os.path.join(work, "helper-%d.json" % time.time_ns())
    err = out + ".err"
    cmd = 'cmd /c ""%s" "%s" --helper --args "%s" --out "%s" 2>"%s""' % (
        sys.executable, os.path.abspath(__file__), json.dumps(args).replace('"', '\\"'), out, err)
    p = on_desk(cmd, work)
    if k.WaitForSingleObject(p.p, int(timeout * 1000)) != 0:
        k.TerminateProcess(p.p, 1)
        return {"ok": False, "why": "helper timed out"}
    try:
        with open(out, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        try:
            return {"ok": False, "why": "helper: " + open(err, encoding="utf-8", errors="replace").read()[-1500:]}
        except OSError:
            return {"ok": False, "why": "helper wrote nothing"}


# --- throwaway pages and profiles -----------------------------------------------------------------------------------
PAGES = {
    "plain": ("<title>Shop checkout</title><h1>Checkout</h1><button id=pay onclick='window.hit=1'>Pay now</button>", {}),
    "csp": ("<title>Strict page</title><h1>Strict</h1>",
            {"Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'"}),
    "other": ("<title>Other app</title><h1>Other</h1>", {}),
}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def serve(kind):
    body, hdr = PAGES[kind]

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = ("<!doctype html><meta charset=utf-8>" + body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            for kk, v in hdr.items():
                self.send_header(kk, v)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), H)
    s.handle_error = lambda *a: None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


_id = [10]


def node(name, url=None, children=None):
    _id[0] += 1
    n = {"id": str(_id[0]), "name": name, "date_added": "13300000000000000"}
    if children is None:
        n.update(type="url", url=url)
    else:
        n.update(type="folder", children=children, date_modified="0")
    return n


def make_profile(path, bar, other=(), show_bar=True, lang=None):
    shutil.rmtree(path, ignore_errors=True)
    d = os.path.join(path, "Default")
    os.makedirs(d)
    root = lambda n, i, ch: {"children": list(ch), "date_added": "0", "date_modified": "0", "id": i, "name": n,
                             "type": "folder"}
    with open(os.path.join(d, "Bookmarks"), "w", encoding="utf-8") as f:
        json.dump({"roots": {"bookmark_bar": root("Bookmarks bar", "1", bar), "other": root("Other", "2", other),
                             "synced": root("Mobile", "3", [])}, "version": 1}, f)
    # shown on every page: show_on_all_tabs alone (measured by the page's height; visibility_state 1 or 2 hid it)
    pref = {"bookmark_bar": {"show_on_all_tabs": bool(show_bar)},
            "browser": {"has_seen_welcome_page": True}}
    with open(os.path.join(d, "Preferences"), "w", encoding="utf-8") as f:
        json.dump(pref, f)


# --- one case -------------------------------------------------------------------------------------------------------
def case_list(line, ports):
    pn = lambda name="Page Notes": node(name, line)
    many = [node("Site %d" % i, "http://127.0.0.1:9/%d" % i) for i in range(40)]
    P, C, O = ports["plain"], ports["csp"], ports["other"]
    plain, csp, other = ["http://localhost:%d/" % p for p in (P, C, O)]
    # name: (bar, other, flags, start urls (a list per window), port pressed, open?, extra)
    return {
        "flag": ([pn()], [], "--force-renderer-accessibility", [[plain]], P, False, {}),
        "no-flag": ([pn()], [], "", [[plain]], P, False, {"amode": True}),
        "overflow": (many + [pn()], [], "", [[plain]], P, False, {}),
        "folder": ([node("Tools", children=[node("x", "http://127.0.0.1:9/x"), pn()])], [], "", [[plain]], P, False,
                   {}),
        "nested": ([node("Tools", children=[node("Dev", children=[pn()])])], [], "", [[plain]], P, False, {}),
        "folder-in-overflow": (many + [node("Tools", children=[pn()])], [], "", [[plain]], P, False, {}),
        "renamed": ([pn("Notlar ✎")], [], "", [[plain]], P, False, {}),
        "two-named-alike": ([node("Page Notes", "http://127.0.0.1:9/decoy"), pn()], [], "", [[plain]], P, False, {}),
        "other-bookmarks": ([], [pn()], "", [[plain]], P, False, {}),
        "bar-hidden": ([pn()], [], "", [[plain]], P, False, {"show_bar": False}),
        "bar-hidden-overflow": (many + [pn()], [], "", [[plain]], P, False, {"show_bar": False}),
        "minimised": ([pn()], [], "", [[plain]], P, False, {"show": 6}),
        "behind-others": ([pn()], [], "", [[plain], [other]], P, False, {}),
        "several-windows-background-tab": ([pn()], [], "", [[other], [other, plain, other]], P, False,
                                          {"background": True}),
        "turkish-ui": ([pn()], [], "--lang=tr", [[plain]], P, False, {}),
        "tab-not-active": ([pn()], [], "", [[plain, other]], P, False, {"background": True}),
        "not-open": ([pn()], [], "", [[other]], P, True, {}),
        "csp": ([pn()], [], "", [[csp]], C, False, {}),
        "other-server-only": ([pn()], [], "", [[other]], P, False, {}),
    }


def run_case(name, spec, browser, work, cdp_port, out_dir):
    from playwright.sync_api import sync_playwright
    bar, other, flags, windows, port, do_open, extra = spec
    exe = EXES[browser]
    prof = os.path.join(work, "prof-%s-%s" % (browser, name))
    make_profile(prof, bar, other, show_bar=extra.get("show_bar", True))
    base = '"%s" --user-data-dir="%s" --remote-debugging-port=%d %s %s --window-size=1100,760' % (
        exe, prof, cdp_port, SAFE, flags)
    main = on_desk(base + " " + " ".join(windows[0]), work, show=extra.get("show"))
    res = {"case": name, "browser": browser}
    try:
        with sync_playwright() as pw:
            b = None
            for _ in range(60):
                try:
                    b = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % cdp_port)
                    break
                except Exception:
                    time.sleep(0.5)
            if b is None:
                res.update(ok=False, why="browser did not start")
                return res
            ctx = b.contexts[0]
            sync = sync_state(ctx, browser)
            res["sync"] = sync
            if sync != "off":
                raise SystemExit("STOP: sync is not off in a throwaway %s profile (%s)" % (browser, sync))
            for extra_win in windows[1:]:
                on_desk('"%s" --user-data-dir="%s" %s --new-window %s' % (exe, prof, SAFE, " ".join(extra_win)), work)
            time.sleep(4)
            if extra.get("background"):  # the server's tab open but not in front: bring another tab up
                for pg in ctx.pages:
                    if "localhost:%d" % port not in pg.url:
                        pg.bring_to_front()
                time.sleep(0.5)
            if extra.get("show") == 6:
                time.sleep(1)
            r = run_helper({"exe": exe, "profile": prof, "port": port, "pids": [main.pid], "open": do_open,
                            "shot": os.path.join(out_dir, "%s-%s" % (browser, name)) if out_dir else None}, work)
            res.update(r)
            time.sleep(2)
            pages = []
            b2 = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % cdp_port)
            for pg in [p for c in b2.contexts for p in c.pages]:
                try:
                    st = pg.evaluate("() => ({bar: !!document.querySelector('claude-page-notes'), "
                                     "notice: (document.querySelector('[data-claude-page-notes-notice]')||{})"
                                     ".textContent || null, inner: innerHeight})")
                except Exception as e:
                    st = {"error": str(e)[:80]}
                pages.append(dict(url=pg.url, **st))
            res["pages"] = pages
            if extra.get("amode"):
                res["amode"] = amode(ctx, browser)
                time.sleep(60)
                res["amode_60s"] = amode(ctx, browser)
            if name in ("flag", "no-flag") and out_dir:
                for pg in ctx.pages:
                    if "localhost:%d" % port in pg.url:
                        pg.screenshot(path=os.path.join(out_dir, "%s-%s.png" % (browser, name)))
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(main.pid)], capture_output=True)
        time.sleep(1)
        if sync_set_up(prof):
            raise SystemExit("STOP: the throwaway %s profile set sync up (%s)" % (browser, prof))
        shutil.rmtree(prof, ignore_errors=True)
    return res


def sync_state(ctx, browser):
    """"off" when the browser has no sync service (--disable-sync: its sync-internals page stays empty, measured on
    Chrome and Edge 159) or says it is disabled; else what its Transport State says."""
    pg = ctx.new_page()
    try:
        pg.goto(("edge" if browser == "edge" else "chrome") + "://sync-internals/")
        time.sleep(3)
        t = pg.evaluate("() => document.body.innerText")
        import re
        m = re.search(r"Transport State\s+([^\n]*)", t)
        if not m:
            return "off"
        return "off" if m.group(1).strip().lower().startswith("disabled") else m.group(1).strip()
    finally:
        pg.close()


def sync_set_up(prof):
    try:
        with open(os.path.join(prof, "Default", "Preferences"), encoding="utf-8") as f:
            return bool((json.load(f).get("sync") or {}).get("has_setup_completed"))
    except (OSError, ValueError):
        return False


def amode(ctx, browser):
    """The browser's accessibility modes as its own page shows them (chrome://accessibility)."""
    pg = ctx.new_page()
    try:
        pg.goto(("edge" if browser == "edge" else "chrome") + "://accessibility/")
        time.sleep(1.5)
        return pg.evaluate("""() => { const o = {}; for (const id of ['native', 'web', 'text', 'screenreader', 'html',
            'pdf_printing', 'label_images']) { const e = document.getElementById(id); if (e) o[id] = e.checked ??
            e.getAttribute('aria-checked') ?? e.textContent; } o.text = document.body.innerText.slice(0, 600);
            return o; }""")
    finally:
        pg.close()


def main():
    if "--helper" in sys.argv:
        return helper(sys.argv)
    out_dir = os.path.abspath(sys.argv[1])
    os.makedirs(out_dir, exist_ok=True)
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    cases = [a for i, a in enumerate(sys.argv) if i > 0 and sys.argv[i - 1] == "--case"]
    work = os.path.join(os.environ["TEMP"], "claude-plus-test-pnpress-%d" % os.getpid())
    os.makedirs(work, exist_ok=True)
    if not u.CreateDesktopW(DESK, None, None, 0, 0x10000000, None):
        raise OSError(ctypes.get_last_error())
    ports = {kk: serve(kk) for kk in PAGES}
    m = notes_module()
    results = []
    try:
        for browser in ("chrome", "edge"):
            if only and browser != only:
                continue
            for name, spec in case_list(m.bookmark(), ports).items():
                if cases and name not in cases:
                    continue
                r = run_case(name, spec, browser, work, free_port(), out_dir)
                results.append(r)
                shown = [("bar" if p.get("bar") else ("sentence" if p.get("notice") else "-")) + "@" +
                         p["url"].replace("http://localhost:", ":")[:24] for p in r.get("pages", [])]
                print("%-7s %-32s ok=%-5s why=%-18s how=%-7s %5s ms | %s" % (
                    browser, name, r.get("ok"), r.get("why"), r.get("how"), r.get("ms"), " ".join(shown)), flush=True)
                print("        steps:", r.get("steps"), "windows:", r.get("windows"), flush=True)
                if r.get("amode"):
                    print("        accessibility now:", {kk: v for kk, v in r["amode"].items() if kk != "text"},
                          "| after 60 s:", {kk: v for kk, v in r["amode_60s"].items() if kk != "text"}, flush=True)
    finally:
        with open(os.path.join(out_dir, "press-trial.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
