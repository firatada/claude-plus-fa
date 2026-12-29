# Tests of agent-panel-servers.py, the local servers Field Agents lists: the project name from a working folder or a
# command line, a throwaway listener of this test's own found by its port (and this process's own socket left out),
# the idle evidence over made-up sample times, a connection making it "In use", Keep, the order, and Close: refused
# without ending anything when the port, the process id or its start no longer match (the guard), then a real close of
# the throwaway listener. Only processes this test starts are ever ended; every folder carries claude-plus-test-.
#   python -I tools/test-servers.py
import importlib.util, os, shutil, socket, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("servers", os.path.join(HERE, "..", "agent-panel-servers.py"))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
fails = []


def check(what, ok, got=None):
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        fails.append(what)


def test_names():
    home = os.path.expanduser("~")
    base = tempfile.mkdtemp(prefix="claude-plus-test-names-")
    proj = os.path.join(base, "shop")
    script = os.path.join(proj, "web", "node_modules", "vite", "bin", "vite.js")
    os.makedirs(os.path.dirname(script))
    open(script, "w").close()
    app = os.path.join(proj, "app.py")
    open(app, "w").close()
    try:
        check("names: the working folder", S.project_of(proj, "", "")[0] == "shop", S.project_of(proj, "", ""))
        check("names: the home is no project, the script's folder is",
              S.project_of(home, '"python.exe" "%s"' % app, "")[0] == "shop", S.project_of(home, '"python.exe" "%s"' % app, ""))
        got = S.project_of(r"C:\Windows\system32", 'node "%s"' % script, "")
        check("names: a package's script names the folder before node_modules", got[0] == "web", got)
        got = S.project_of(os.path.join(proj, "web", "node_modules"), "", "")
        check("names: a working folder inside node_modules", got[0] == "web", got)
        exe_dir = os.path.join(base, "tool")
        got = S.project_of(exe_dir, "", os.path.join(exe_dir, "tool.exe"))
        check("names: the program's own folder names nothing", got == (None, None), got)
        check("names: a drive root names nothing", S.project_of("C:\\", "", "") == (None, None))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def start_listener(folder):
    code = ("import socket,time; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(8); "
            "print(s.getsockname()[1], flush=True); time.sleep(300)")
    p = subprocess.Popen([sys.executable, "-I", "-c", code], cwd=folder, stdout=subprocess.PIPE,
                         creationflags=0x08000000)
    return p, int(p.stdout.readline())


def test_live():
    base = tempfile.mkdtemp(prefix="claude-plus-test-servers-")
    folder = os.path.join(base, "claude-plus-test-shop")
    os.makedirs(folder)
    mine = socket.socket()
    mine.bind(("127.0.0.1", 0))
    mine.listen(1)
    p, port = start_listener(folder)
    calls = []
    try:
        srv = S.Servers(999999999)  # no process of its own here: this test's child is listed like any server
        t0 = time.time()
        srv.sample(now=t0)
        v = srv.view(t0)
        rows = [r for r in v["rows"] if r["port"] == port]
        check("live: the throwaway listener is listed", len(rows) == 1, v)
        r = rows[0] if rows else {}
        check("live: named by its working folder", r.get("name") == "claude-plus-test-shop", r.get("name"))
        check("live: its program", r.get("program", "").lower() == os.path.splitext(os.path.basename(sys.executable))[0].lower(), r.get("program"))
        check("live: seen, not idle, at first", r.get("state") == "seen" and r.get("said") == "Seen just now", r)
        own = S.Servers(os.getpid())
        own.sample()
        ports = [x["port"] for x in own.view()["rows"]]
        check("live: the panel's own sockets and its children's are left out",
              mine.getsockname()[1] not in ports and port not in ports, ports)
        for m in range(1, 17):
            srv.sample(now=t0 + 60 * m)
        r = next(x for x in srv.view(t0 + 960)["rows"] if x["port"] == port)
        check("idle: 16 minutes without a connection or work", r["state"] == "idle" and r["said"] == "Idle 16 min", r)
        sts = [x["state"] for x in srv.view(t0 + 960)["rows"]]
        check("idle: idle rows come first", sts == sorted(sts, key=lambda x: x != "idle"), sts)
        # the idle time is the setting in force, judged on the samples already kept (memory/servers.md)
        v5 = srv.view(t0 + 360, idle_after=5 * 60)
        r5 = next(x for x in v5["rows"] if x["port"] == port)
        check("idle time: 5 min marks it idle from the samples already kept", r5["state"] == "idle" and r5["said"] == "Idle 6 min" and v5["idle_min"] == 5, r5)
        r240 = next(x for x in srv.view(t0 + 960, idle_after=240 * 60)["rows"] if x["port"] == port)
        check("idle time: 240 min, 16 min is only seen", r240["state"] == "seen" and r240["said"] == "Seen 16 min", r240)
        check("idle time: 15 min by default", srv.view(t0 + 960)["idle_min"] == 15)
        srv2 = S.Servers(999999999)
        srv2.sample(now=t0)
        srv2.sample(now=t0 + 400)  # a gap over MAX_GAP: the evidence starts again
        srv2.sample(now=t0 + 1000)
        r2 = next(x for x in srv2.view(t0 + 1000)["rows"] if x["port"] == port)
        check("idle: a gap in the samples is no evidence", r2["state"] == "seen", r2)
        kept = srv.view(t0 + 960, kept=[r["keep"]])
        rk = next(x for x in kept["rows"] if x["port"] == port)
        check("keep: never idle, listed last", rk["state"] == "kept" and kept["rows"][-1]["port"] == port, kept["rows"])
        c = socket.create_connection(("127.0.0.1", port))
        time.sleep(0.3)
        srv.sample(now=t0 + 1020)
        r = next(x for x in srv.view(t0 + 1020)["rows"] if x["port"] == port)
        check("use: an open connection is In use", r["state"] == "use" and r["conns"] >= 1, r)
        c.close()
        time.sleep(0.3)
        srv.sample(now=t0 + 1080)
        r = next(x for x in srv.view(t0 + 1080)["rows"] if x["port"] == port)
        check("use: just after, Used n min ago", r["state"] == "used", r)

        # the guard: nothing is ended when the row no longer matches
        def stub(pid, b):
            calls.append(pid)
        key = r["key"]
        check("guard: an unknown key", S.Servers.close(srv, "nope", terminate=stub)["err"] and not calls)
        with srv.lock:
            row = next(x for x in srv.rows if x["key"] == key)
            real_born = row["born"]
            row["born"] = real_born + 1
        got = srv.close(key, terminate=stub)
        check("guard: another start time, nothing ended", got["err"] and "another process" in got["t"] and not calls, got)
        with srv.lock:
            row["born"] = real_born
            real_port, row["port"] = row["port"], 1
        got = srv.close(key, terminate=stub)
        check("guard: the port no longer served by it, nothing ended", got["err"] and not calls, got)
        with srv.lock:
            row["port"] = real_port
        got = srv.close(key, exclude={p.pid}, terminate=stub)
        check("guard: an excluded process (a Claude Code session), nothing ended", got["err"] and not calls, got)
        check("guard: the throwaway still runs", p.poll() is None)
        got = srv.close(key)
        check("close: ended and the port free", not got["err"] and got.get("gone"), got)
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            pass
        check("close: the process is gone", p.poll() is not None)
        srv.sample()
        check("close: no longer listed", not any(x["port"] == port for x in srv.view()["rows"]))
    finally:
        mine.close()
        if p.poll() is None:
            p.kill()
        shutil.rmtree(base, ignore_errors=True)


def test_refused():
    srv = S.Servers(999999999)
    real = S.tcp_rows

    def no():
        raise S.Refused("Windows refused the list of listening ports (error 5).")
    S.tcp_rows = no
    try:
        srv.sample()
        v = srv.view()
        check("refused: said, no rows", v["err"] and "error 5" in v["err"] and v["rows"] == [] and v["n"] == 0, v)
    finally:
        S.tcp_rows = real


def test_words():
    check("words: minutes", S.minutes(18 * 60) == "18 min" and S.minutes(125 * 60) == "2 h 5 min" and S.minutes(7200) == "2 h")
    now = time.mktime((2026, 12, 17, 18, 0, 0, 0, 0, -1))
    check("words: since today", S.since_text(now - 3600, now) == "since 17:00", S.since_text(now - 3600, now))


def test_wiring():
    root = os.path.join(HERE, "..")
    spec = importlib.util.spec_from_file_location("upd", os.path.join(root, "agent-panel-update.py"))
    upd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upd)
    check("wiring: install's MANIFEST names the module",
          ("agent-panel-servers.py", ".claude/agent-panel-servers.py", "panel") in upd.MANIFEST)
    check("wiring: uninstall removes it", "agent-panel-servers.py" in open(os.path.join(root, "uninstall.py"), encoding="utf-8").read())
    page = open(os.path.join(root, "agent-panel.html"), encoding="utf-8").read()
    check("wiring: the open section is in the top strip's window region", "#srv.open," in page)
    check("wiring: nothing is closed without the confirm",
          page.count("api().server_close(") == 1 and "confirmIn(m, row" in page)


def test_idle_setting_and_depth():
    """The Settings row and this module agree on the idle time's range, the page refuses a value outside it in the
    field, and the open section's depth: --shadow-pop on the right, drawn by the Shade on top (lift_paint())."""
    import ast, math, re
    root = os.path.join(HERE, "..")
    src = open(os.path.join(root, "agent-panel.pyw"), encoding="utf-8").read()
    tree = ast.parse(src)
    want = {"SRV_IDLE", "LIFT_Y", "LIFT_BLUR", "LIFT_PEAK", "SHADE", "SHADE_PEAK", "STRIP", "lift_paint"}
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want or
            isinstance(n, ast.Assign) and any(getattr(t, "id", None) in want for t in getattr(n.targets[0], "elts", n.targets))]
    ns = {"math": math}
    exec(compile(ast.Module(body=body, type_ignores=[]), "agent-panel.pyw", "exec"), ns)
    check("setting: the row's range is the module's", ns["SRV_IDLE"] == (S.IDLE_AFTER // 60, S.IDLE_MIN, S.IDLE_MAX), ns["SRV_IDLE"])
    check("setting: the panel passes the minutes in force", "srv_idle_minutes() * 60)" in src)
    page = open(os.path.join(root, "agent-panel.html"), encoding="utf-8").read()
    check("setting: out of range is refused in the field, never clamped",
          "function outOfRange(" in page and "refuse(el, bad);\n      if (bad) return;" in page)
    check("setting: no tooltip says a fixed 15 minutes", "after 15 minutes" not in page and "last 15 minutes" not in page)
    tok = re.search(r"--shadow-pop: 0 (\d+)px (\d+)px rgba\(10, 26, 64, (\.\d+)\)", page)
    check("depth: the Shade's lift is --shadow-pop", tok and (int(tok[1]), int(tok[2]), float(tok[3])) == (ns["LIFT_Y"], ns["LIFT_BLUR"], ns["LIFT_PEAK"]), tok and tok.groups())
    check("depth: on the right the open sheet casts it all round, upward too",
          "body:not(.top) #srv.open { position: relative; margin-top: 14px; box-shadow: var(--shadow-rise), var(--shadow-pop); }" in page
          and "--shadow-rise: 0 -10px 30px rgba(10, 26, 64, .16);" in page)
    check("apart: a darker edge than the cards' and a header band",
          "#srv.open { background: var(--panel); border: 1px solid var(--thumb-hover);" in page
          and "#srv .sect { margin: 0; padding: 7px 12px 6px; background: var(--line);" in page)
    check("depth: on top the open section is lifted in the region", 'e.id === "srv" ? 1 : 0' in page)
    try:
        import PIL  # noqa: F401
    except ImportError:
        check("depth: Pillow for the Shade's lift", False)
        return
    s, w = 1.5, 1200
    box = [400, 52, 340, 300, 14]
    h, bits = ns["lift_paint"](w, s, [box], [box])
    a = lambda x, y: bits[(y * w + x) * 4 + 3]
    top = ns["STRIP"] * s
    below = int((box[1] + box[3]) * s - top) + 12
    mid = int((box[0] + box[2] / 2) * s)
    check("depth: the picture reaches past the section", h > (box[1] + box[3]) * s - top, h)
    check("depth: shadow under the section", a(mid, below) > 0, a(mid, below))
    check("depth: clear over the section itself", a(mid, int((box[1] + 100) * s - top)) == 0)
    check("depth: the strip's band stays", a(10, 0) > 0 and a(10, int(10 * s)) == 0, (a(10, 0), a(10, int(10 * s))))
    check("depth: black, only darkening", all(bits[i] == 0 for i in range(0, len(bits), 4 * 997)))


import runpy  # noqa: E402
SAFE_FLAGS = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "browser_flags.py"))["SAFE_FLAGS"]
EDGE = next((p for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                         os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")) if os.path.exists(p)), None)
STUB = """<script>window.DOCK = "%s"; window.calls = []; window.fgOwn = true;
window.pywebview = {api: new Proxy({}, {get: (t, k) => (...a) => { calls.push([k, a]);
  return Promise.resolve(k === "front_own" ? fgOwn : k === "server_close" ? {t: "Closed: port 8765 is free.", err: false} : null); }})};
</script>"""
STATE = """k => {
  const now = Date.now();
  const S = i => ({id: "s" + i, title: "session " + i, status: i < 3 ? "idle" : null, here: true, bg: [], agents: [],
     path: "C:\\\\work\\\\p" + i, where: "C:\\\\work\\\\p" + i, age: "2h", ctx: 40, at: now - i * 60000});
  const row = (port, said, state) => ({key: "k" + port, port, name: "app" + port, folder: "C:\\\\work\\\\app", program: "node",
     since: "since 09:05", state, said, mins: 1, conns: 0, keep: port + " node", kept: false, wsl: false, pid: 4000 + port % 1000,
     close: true, also: []});
  // the rows move at every refresh: the minutes change and, every other time, the order
  const rows = [row(3000, "Seen " + k + " min", "seen"), row(5173, "Seen " + k + " min", "seen"), row(8765, "Used just now", "used")];
  if (k % 2) rows.reverse();
  app.update({sessions: Array.from({length: 14}, (_, i) => S(i)), limits: {five_hour: null, seven_day: null}, scanned: true,
    error: null, dbl: 500, claude: null, strip: true, reply: true,
    servers: {n: 3, err: null, ready: true, open: true, idle_min: 15, rows}});
}"""
NEXT = """() => { const m = document.querySelector(".pop"), row = document.querySelector('#srv .svr[data-k="k8765"]');
  if (!m) return null;
  const a = m.getBoundingClientRect(), r = row.getBoundingClientRect();
  return {beside: Math.min(Math.abs(a.bottom + 6 - r.top), Math.abs(a.top - 6 - r.bottom)) < 2,
          inside: a.left >= 0 && a.top >= 0 && a.right <= innerWidth && a.bottom <= innerHeight,
          q: m.querySelector("h2").textContent}; }"""


def confirm_page(dock):
    """Close on a server row in the real page (headless Edge, real mouse events): what the confirm does through the
    list's refreshes and each event a card menu closes on."""
    from playwright.sync_api import sync_playwright
    root = os.path.join(HERE, "..")
    page = open(os.path.join(root, "agent-panel.html"), encoding="utf-8").read()
    at = page.index("<script>")
    page = page[:at] + STUB % dock + page[at:]
    d = tempfile.mkdtemp(prefix="claude-plus-test-servers-page-")
    o = {}
    try:
        path = os.path.join(d, "page.html")
        open(path, "w", encoding="utf-8").write(page)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=EDGE, headless=True, args=SAFE_FLAGS)
            try:
                pg = b.new_page(viewport={"width": 280, "height": 900} if dock == "right" else {"width": 1600, "height": 486})
                errors = []
                pg.on("pageerror", lambda e: errors.append(str(e)))
                pg.goto("file:///" + path.replace("\\", "/"))
                pg.wait_for_timeout(200)
                try:
                    pg.evaluate(STATE, 1)
                    pg.locator("#srvlink").click()
                    pg.wait_for_timeout(300)

                    def press_close():
                        pg.locator('#srv .svr[data-k="k8765"] .close').click(timeout=3000)
                        pg.wait_for_timeout(250)

                    def esc():
                        pg.keyboard.press("Escape")
                        pg.wait_for_timeout(200)

                    press_close()
                    o["shown"] = pg.evaluate(NEXT)
                    for k in range(2, 6):  # refreshes, the rows moving
                        pg.evaluate(STATE, k)
                        pg.wait_for_timeout(120)
                    o["refreshed"] = pg.evaluate(NEXT)
                    o["closed_before_yes"] = pg.evaluate("() => calls.filter(c => c[0] === 'server_close').length")
                    events = {
                        "blur to an own window": "() => { fgOwn = true; document.hasFocus = () => false; dispatchEvent(new Event('blur')); }",
                        "resize": "() => dispatchEvent(new Event('resize'))",
                        "list scroll": "() => document.getElementById('list').dispatchEvent(new Event('scroll'))",
                        "rows scroll": "() => document.querySelector('#srv .sl').dispatchEvent(new Event('scroll'))"}
                    for name, fire in events.items():
                        pg.evaluate(fire)
                        pg.wait_for_timeout(150)
                        o[name] = pg.evaluate(NEXT)
                        pg.evaluate("() => { delete document.hasFocus; }")
                    esc()
                    o["esc"] = pg.evaluate(NEXT)
                    press_close()
                    pg.mouse.click(140, 30)  # a press elsewhere
                    pg.wait_for_timeout(200)
                    o["press elsewhere"] = pg.evaluate(NEXT)
                    press_close()
                    pg.evaluate("() => { fgOwn = false; document.hasFocus = () => false; dispatchEvent(new Event('blur')); }")
                    pg.wait_for_timeout(200)
                    o["blur to another program"] = pg.evaluate(NEXT)
                    pg.evaluate("() => { delete document.hasFocus; }")
                    if dock == "top" and not pg.evaluate("() => document.getElementById('srv').classList.contains('open')"):
                        pg.locator("#srvlink").click()
                        pg.wait_for_timeout(300)
                    press_close()
                    pg.locator('.pop [data-a="yes"]').click()
                    pg.wait_for_timeout(300)
                    o["yes"] = pg.evaluate("() => calls.filter(c => c[0] === 'server_close').map(c => c[1][0])")
                except Exception as e:  # a step the page could not take: the steps after it count as failed
                    o["stopped"] = str(e).splitlines()[0]
                o["errors"] = errors
            finally:
                b.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return o


def test_confirm():
    """Guard (2026-12-17, the maintainer: Close did not ask): the confirm on a server row shows beside its row, wholly
    on screen, and stays through refreshes, a blur to one of the panel's own windows, a resize and either list
    scrolling (each of which closed it before) until Esc, a press elsewhere, the keyboard going to another program,
    or Yes; nothing is closed before Yes."""
    try:
        import playwright  # noqa: F401
    except ImportError:
        check("confirm: playwright for the page test", False)
        return
    if not EDGE:
        check("confirm: Microsoft Edge for the page test", False)
        return
    for dock in ("right", "top"):
        o = confirm_page(dock)
        ok = lambda v: bool(v) and v["beside"] and v["inside"] and v["q"] == "Close app8765 on port 8765?"
        gone = "not reached"
        check("confirm %s: Close asks, beside its row, wholly on screen" % dock, ok(o.get("shown")), o.get("shown"))
        check("confirm %s: it stays through the list's refreshes, by its row" % dock, ok(o.get("refreshed")), o.get("refreshed"))
        check("confirm %s: nothing closed before Yes" % dock, o.get("closed_before_yes") == 0, o.get("closed_before_yes"))
        for name in ("blur to an own window", "resize", "list scroll", "rows scroll"):
            check("confirm %s: it stays through a %s" % (dock, name), ok(o.get(name)), o.get(name, gone))
        for name in ("esc", "press elsewhere", "blur to another program"):
            check("confirm %s: %s closes it" % (dock, name), name in o and o[name] is None, o.get(name, gone))
        check("confirm %s: Yes, Close closes that server, once" % dock, o.get("yes") == ["k8765"], o.get("yes", o.get("stopped")))
        check("confirm %s: no page error" % dock, not o.get("errors"), o.get("errors"))


test_wiring()
test_confirm()
test_idle_setting_and_depth()
test_names()
test_words()
test_refused()
test_live()
print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
