"""Page Notes opened from Field Agents, end to end, on a hidden desktop of its own (memory/page-notes.md § Opened from
Field Agents): a throwaway Chrome or Edge profile whose bookmarks bar holds the real bookmark (pointed at a test
server's port), a page that re-renders as a React app does, and agent-panel-notes.py's Hub and press() as the panel
runs them. Never the person's browser, profile, screen or sessions; nothing is pasted anywhere (the Hub's on_send is a
stand-in that records what Field Agents would paste, after the same check of the window in front).

    python tools/test-page-notes-e2e.py [OUT] [--only chrome|edge]

No -I: the UI Automation client comes through pythonnet in the user's site-packages. OUT keeps a picture of each
state (taken through the browser's DevTools port, which only checks: every press of the bookmark is press()).
Steps, each a check: the press opens the toolbar and the Hub sees it; a note on the re-rendering page; Send to Session
pressed by a script is refused (isTrusted); pressed for real, the picker names both sessions and the one chosen gets
the text; with another window in front it is refused; Field Agents closes it (the notes stay); × tells the Hub at
once; a reload drops it; a restarted panel knows the token again; a page whose rules block the connection is never
shown open. Exit code 1 on any failed check.
"""
import ctypes, http.server, importlib.util, json, os, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("press_trial", os.path.join(HERE, "page-notes-press-trial.py"))
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)

SESS = [{"sid": "t1", "name": "Throwaway A"}, {"sid": "t2", "name": "Throwaway B"}]
REACT = """<title>Shop app</title><div id=root></div><script>
let n = 0;
function render() {  // a new tree every 400 ms, as a React app re-rendering replaces its elements
  const app = document.createElement('div');
  app.innerHTML = '<h1>Shop</h1><p>Renders: ' + (n++) + '</p><button data-testid="pay">Pay now</button>';
  document.getElementById('root').replaceChildren(app);
}
render(); setInterval(render, 400);
</script>"""


def serve_page(body, headers=None):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = ("<!doctype html><meta charset=utf-8>" + body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", T.free_port()), H)
    s.handle_error = lambda *a: None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def wait(test, seconds, step=0.1):
    end = time.monotonic() + seconds
    while True:
        r = test()
        if r or time.monotonic() >= end:
            return r
        time.sleep(step)


# --- run on the hidden desktop ---------------------------------------------------------------------------------------
def inner(browser, out_dir, result_file):
    from playwright.sync_api import sync_playwright
    m = T.notes_module()
    work = os.path.join(os.environ["TEMP"], "claude-plus-test-pne2e-%s-%d" % (browser, os.getpid()))
    os.makedirs(work, exist_ok=True)
    checks, sent, fronts = [], [], []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
        print("%-5s %s %s" % ("ok" if ok else "FAIL", name, detail if not ok else ""), flush=True)

    names = {x["sid"]: x["name"] for x in SESS}

    def front_window():
        """The window in front. A hidden desktop has no foreground window (GetForegroundWindow() is 0 there), so
        the top browser window in its z-order stands in for it."""
        return ctypes.windll.user32.GetForegroundWindow() or next((h for h, _, _ in m._windows()), 0)

    def on_send(sid, text, origin):  # the panel's notes_send(), without the paste
        fg = front_window()
        front = m.front_shows(fg, m.port_of(origin))
        fronts.append({"fg": fg, "front": front})
        if not front:
            return {"err": True, "t": "Send works from the page in front. Click the page, then press Send to Session "
                                      "again."}
        sent.append({"sid": sid, "text": text, "origin": origin})
        return {"err": False, "t": "Pasted the page notes into %s. Press Enter there to send it." % names[sid]}

    store = os.path.join(work, "page-notes.json")
    P = T.free_port()
    hub = m.Hub(store=store, on_change=lambda: None, on_send=on_send)
    srv, why = m.start(port=P, hub=hub)
    assert srv, why
    S = serve_page(REACT)
    O = serve_page("<title>Other app</title><h1>Other</h1>")
    C = serve_page("<title>Strict app</title><h1>Strict</h1><button id=go>Go</button>", {
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline' http://127.0.0.1:%d; "
                                   "style-src 'self' 'unsafe-inline'; connect-src 'self'" % P})
    exe = T.EXES[browser]
    prof = os.path.join(work, "prof")
    T.make_profile(prof, [T.node("Page Notes", m.bookmark(P))])
    cdp = T.free_port()
    main = subprocess.Popen([exe, "--user-data-dir=" + prof, "--remote-debugging-port=%d" % cdp] + T.SAFE.split() +
                            ["--window-size=1100,760", "http://localhost:%d/" % S], creationflags=0x08000000)
    dirs = [(os.path.basename(exe).lower(), prof)]
    shot_n = [0]

    def press(site):
        return m.press(site, pids=None, dirs=dirs, port=P)

    try:
        with sync_playwright() as pw:
            b = None
            for _ in range(60):
                try:
                    b = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % cdp)
                    break
                except Exception:
                    time.sleep(0.5)
            ctx = b.contexts[0]
            sync = T.sync_state(ctx, browser)
            if sync != "off":
                raise SystemExit("STOP: sync is not off in the throwaway %s profile (%s)" % (browser, sync))
            time.sleep(2)
            page = next(p for p in ctx.pages if ":%d" % S in p.url)

            def shot(name):
                if out_dir:
                    shot_n[0] += 1
                    page.screenshot(path=os.path.join(out_dir, "%s-%02d-%s.png" % (browser, shot_n[0], name)))

            def ui(js):  # inside the toolbar's shadow root
                return page.evaluate("() => { const host = document.querySelector('claude-page-notes'); "
                                     "if (!host) return null; const s = host.shadowRoot; " + js + " }")
            bar_on = lambda: page.evaluate("() => !!document.querySelector('claude-page-notes')")
            say = lambda: ui("return s.querySelector('.say').textContent;")

            def click_ui(sel, text=None):
                box = ui("const e = [...s.querySelectorAll(%s)].find(e => %s); if (!e) return null; "
                         "const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2];"
                         % (json.dumps(sel), "e.textContent.includes(%s)" % json.dumps(text) if text else "true"))
                if not box:
                    raise RuntimeError("no %s %s in the toolbar" % (sel, text or ""))
                page.mouse.click(*box)  # a real press (the DevTools input, isTrusted)

            # 1. the press opens it
            hub.expect(S, SESS)
            r = press(S)
            check("press on the re-rendering page", r.get("ok"), r)
            check("the toolbar connects (the button would show open)", wait(lambda: hub.open_ports().get(S), 8),
                  hub.open_ports())
            check("the token went to the toolbar for this origin only",
                  any(t["origin"] == "http://localhost:%d" % S for t in hub.tokens.values()), hub.tokens)
            shot("open")
            # 2. a note on an element that is replaced every 400 ms
            click_ui("button", "Add Note")
            xy = page.evaluate("() => { const r = document.querySelector('[data-testid=pay]').getBoundingClientRect(); "
                               "return [r.x + r.width / 2, r.y + r.height / 2]; }")
            page.mouse.click(*xy)
            time.sleep(0.4)
            page.keyboard.type("Make it green")
            page.keyboard.press("Enter")
            time.sleep(1.5)  # several re-renders
            marks = ui("return s.querySelectorAll('.mk').length;")
            check("the note's marker survives the re-renders", marks == 1, marks)
            hit = page.evaluate("() => window.hit || 0")
            check("the page never heard the click", not hit, hit)
            shot("note")
            # 3. Send pressed by a script of the page: refused, nothing goes
            ui("s.querySelector('.send').click(); return 1;")
            time.sleep(1.2)
            check("a script's press of Send sends nothing", not sent and not fronts, (sent, fronts))
            check("a script's press opens no picker", not ui("return !!s.querySelector('.pick');"))
            # 4. a real press: the picker names both sessions, the one chosen gets the text
            click_ui(".send")
            time.sleep(0.4)
            items = ui("return [...s.querySelectorAll('.pick button')].map(b => b.textContent);")
            check("several sessions: the picker names them as on the cards", items == ["Throwaway A", "Throwaway B"],
                  items)
            shot("picker")
            click_ui(".pick button", "Throwaway B")
            wait(lambda: sent or fronts, 6)
            fg = front_window()
            check("the window in front is the page's (the check before a paste)", fronts and fronts[-1]["front"],
                  {"fronts": fronts, "fg": fg})
            got = sent[-1] if sent else {}
            check("Send went to the session chosen", got.get("sid") == "t2", got)
            check("with the note, the page and its selector", "Make it green" in got.get("text", "") and
                  '[data-testid="pay"]' in got.get("text", "") and "localhost:%d" % S in got.get("text", ""),
                  got.get("text", "")[:200])
            time.sleep(0.4)
            check("the toolbar says where it went, and that Enter is the person's",
                  "Pasted the page notes into Throwaway B" in (say() or ""), say())
            shot("sent")
            # 5. another window in front: refused
            n_sent = len(sent)
            other = ctx.new_page()
            other.goto("http://localhost:%d/" % O)
            other.bring_to_front()
            time.sleep(1.5)
            fg2 = front_window()
            front_now = m.front_shows(fg2, S)
            click_ui(".send")
            time.sleep(0.3)
            if ui("return !!s.querySelector('.pick');"):
                click_ui(".pick button", "Throwaway A")
            wait(lambda: len(fronts) > n_sent + 0 and len(fronts) >= 2, 6)
            check("another tab in front: Send refused, nothing pasted", len(sent) == n_sent and not front_now,
                  {"front_now": front_now, "fronts": fronts[-1:]})
            time.sleep(0.3)
            check("the refusal is said in the toolbar", "page in front" in (say() or ""), say())
            shot("refused")
            other.close()
            page.bring_to_front()
            time.sleep(1.5)
            # 6. Field Agents closes it; the notes stay
            asked = hub.close(S)
            check("a Page Notes button closes it", asked == 1 and wait(lambda: not bar_on(), 4) and
                  wait(lambda: not hub.open_ports().get(S), 4), (asked, hub.open_ports()))
            kept = page.evaluate("() => Object.keys(sessionStorage).filter(k => k.startsWith('claude-page-notes:'))"
                                 ".map(k => JSON.parse(sessionStorage[k]).length)")
            check("closing never deletes notes", kept == [1], kept)
            shot("closed")
            # 7. opened again: its note is back; x tells the Hub at once
            hub.expect(S, SESS)
            r = press(S)
            check("pressed again, open again", r.get("ok") and wait(lambda: hub.open_ports().get(S), 8), r)
            check("its note is back", wait(lambda: ui("return s.querySelectorAll('.mk').length;") == 1, 3))
            click_ui(".x")
            check("x: the Hub knows at once", wait(lambda: not hub.open_ports().get(S), 1.5), hub.open_ports())
            # 8. a reload drops it
            hub.expect(S, SESS)
            r = press(S)
            wait(lambda: hub.open_ports().get(S), 8)
            page.reload()
            check("a reload: the Hub knows at once", wait(lambda: not hub.open_ports().get(S), 2),
                  hub.open_ports())
            time.sleep(1)
            # 9. the panel restarts while the toolbar stays: it connects back and Send still works
            hub.expect(S, SESS)
            r = press(S)
            wait(lambda: hub.open_ports().get(S), 8)
            hub.stop()
            srv.shutdown()
            srv.server_close()
            hub2 = m.Hub(store=store, on_change=lambda: None, on_send=on_send)
            srv2, why = m.start(port=P, hub=hub2)
            check("a restarted panel: the toolbar connects back", srv2 and wait(lambda: hub2.open_ports().get(S),
                                                                                m.LIVE_BEAT + 6), hub2.open_ports())
            n_sent = len(sent)
            click_ui(".send")
            time.sleep(0.3)
            if ui("return !!s.querySelector('.pick');"):
                click_ui(".pick button", "Throwaway A")
            wait(lambda: len(sent) > n_sent, 6)
            check("a restarted panel knows its token: Send works", len(sent) > n_sent and sent[-1]["sid"] == "t1",
                  sent[-1:])
            hub2.close(S)
            wait(lambda: not hub2.open_ports().get(S), 4)
            # 10. a page whose rules block the connection: never shown open, Copy still works
            strict = ctx.new_page()
            strict.goto("http://localhost:%d/" % C)
            strict.bring_to_front()
            time.sleep(1.5)
            page = strict
            hub2.expect(C, SESS)
            r = press(C)
            check("the strict page: pressed", r.get("ok"), r)
            check("the strict page: the toolbar loads", wait(bar_on, 6))
            time.sleep(4)
            check("the strict page: never counted open", not hub2.open_ports().get(C), hub2.open_ports())
            tip = ui("return s.querySelector('.send').getAttribute('data-tip');")
            check("the strict page: Send says the page's rules block it", "security rules" in (tip or ""), tip)
            click_ui(".send")
            time.sleep(0.4)
            shot("strict")
            hub2.stop()
            srv2.shutdown()
    except SystemExit:
        raise
    except Exception:
        import traceback
        check("ran to the end", False, traceback.format_exc()[-800:])
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(main.pid)], capture_output=True)
        time.sleep(1)
        set_up = T.sync_set_up(prof)
        shutil.rmtree(work, ignore_errors=True)
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump({"checks": checks, "sync_set_up": set_up}, f, indent=1)


def main():
    if "--inner" in sys.argv:
        i = sys.argv.index("--inner")
        return inner(sys.argv[i + 1], sys.argv[i + 2] or None, sys.argv[i + 3])
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_dir = os.path.abspath(args[0]) if args else ""
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    if not T.u.CreateDesktopW(T.DESK, None, None, 0, 0x10000000, None):
        raise OSError(ctypes.get_last_error())
    failed = 0
    for browser in ("chrome", "edge"):
        if only and browser != only:
            continue
        res = os.path.join(os.environ["TEMP"], "claude-plus-test-pne2e-%s-%d.json" % (browser, os.getpid()))
        log = res + ".log"
        cmd = 'cmd /c ""%s" "%s" --inner %s "%s" "%s" >"%s" 2>&1"' % (sys.executable, os.path.abspath(__file__),
                                                                      browser, out_dir, res, log)
        p = T.on_desk(cmd, HERE)
        T.k.WaitForSingleObject(p.p, 400000)
        try:
            with open(res, encoding="utf-8") as f:
                r = json.load(f)
        except OSError:
            print(browser, "wrote nothing:", open(log, encoding="utf-8", errors="replace").read()[-2000:])
            failed += 1
            continue
        finally:
            for x in (res,):
                try:
                    os.remove(x)
                except OSError:
                    pass
        print("== %s" % browser)
        print(open(log, encoding="utf-8", errors="replace").read())
        os.remove(log)
        bad = [c for c in r["checks"] if not c["ok"]]
        if r.get("sync_set_up"):
            print("STOP: the throwaway %s profile set sync up" % browser)
            bad.append(1)
        print("%s: %d checks, %d failed" % (browser, len(r["checks"]), len(bad)))
        failed += len(bad)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
