# Trial: what Field Agents costs in CPU in a hidden test instance with sessions like a heavy user's, phase by phase,
# and who burns it (memory/cpu.md). The instance is tools/instance-shots-trial.py's (its own mutex, a throwaway profile
# in %TEMP%, every window cloaked: never seen, never in front), started as a child process, with WebView2's own
# occlusion tracking off (cloaked windows would otherwise count as hidden and draw nothing). Nothing of the
# maintainer's is read or touched: no session, terminal, clipboard or window.
#
#   python tools/cpu-instance-trial.py OUT [--pyw PATH] [--seconds 30] [--phases a,b,...]
#
# The profile: OPEN (25) sessions open (session files naming throwaway windowless `ping` consoles), BUSY (5) of them
# working (status busy, a line added to each transcript every 2 s), CLOSED (300) closed ones, three 60 MB transcripts
# and one sparse 1.2 GB one, a long reply in the shown session, three screenshots, a 5 KB claude-plus.local.json.
# Phases: rest (the panel alone, all idle), hidden (hide_all()), working (the panel alone, BUSY working), reply (the
# panel and the Reply window on the long reply), strip (the panel and the screenshot strip), all (the three windows,
# BUSY working: the maintainer's own state). Each: 6 s to settle (the first 36 s, past the first full scan), then
# `--seconds` measured with tools/panel-cpu-trial.py (the process tree's CPU as a share of the PC, each thread), and
# from inside the instance: each page's DOM writes per second (a MutationObserver), long tasks and the animations
# running (with the properties they animate), evaluate_js calls and bytes per window and which fields of a state
# changed from one push to the next, each LoopGuard loop's turns and CPU, the thread CPU of the panel's main
# functions. OUT/result.json holds it all; a line per phase is printed. --pyw runs another copy (the code before:
# `git archive <rev>` into a scratch folder). WebView2 159's DevTools port never opened here (no DevToolsActivePort,
# with the flag or the setting), so the page side is measured from inside the pages. A Reply window just made answers
# evaluate_js only after 20 to 40 s while cloaked (the code before as well): stats() waits up to 60 s for it.
# Run without -I: pywebview is a user-site package.
import argparse, collections, json, os, runpy, shutil, subprocess, sys, tempfile, threading, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
OPEN, BUSY, CLOSED = 25, 5, 300
PHASES = ("rest", "hidden", "working", "reply", "strip", "all")


def ts(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % int(t % 1 * 1000)


def line_user(sid, cwd, text, at, n):
    return {"type": "user", "uuid": "u%d" % n, "parentUuid": "a%d" % (n - 1) if n else None, "cwd": cwd,
            "sessionId": sid, "timestamp": ts(at), "message": {"role": "user", "content": text}}


def line_reply(sid, cwd, text, at, n, tool=False):
    content = ([{"type": "tool_use", "id": "t%d" % n, "name": "Bash", "input": {"command": "echo %d" % n}}] if tool
               else [{"type": "text", "text": text}])
    return {"type": "assistant", "uuid": "a%d" % n, "parentUuid": "u%d" % n, "cwd": cwd, "sessionId": sid,
            "timestamp": ts(at), "message": {"id": "m%d" % n, "role": "assistant", "model": "claude-opus-5-5",
                                             "stop_reason": "tool_use" if tool else "end_turn", "content": content,
                                             "usage": {"input_tokens": 3, "cache_creation_input_tokens": 1200,
                                                       "cache_read_input_tokens": 150000, "output_tokens": 400,
                                                       "cache_creation": {"ephemeral_1h_input_tokens": 1200}}}}


LONG = "\n\n".join(["## Part %d\n\n" % i + "This paragraph explains one more step of the change in plain words, " * 6 +
                    "\n\n| Item | Before | After |\n|---|---|---|\n" +
                    "".join("| row %d | %d | %d |\n" % (j, j * 3, j * 2) for j in range(8)) +
                    "\n```python\n" + "".join("value_%d = compute(%d)  # a line of code\n" % (j, j) for j in range(12)) +
                    "```\n\n1. First point of this part.\n2. Second point.\n3. Third point." for i in range(14)])


def profile(base, pings):
    """The made-up sessions, written into the instance's profile before it starts; the windowless consoles of the
    open ones go into `pings` as they start, so they are ended whatever fails after."""
    home = os.path.join(base, "home")
    claude = os.path.join(home, ".claude")
    now = time.time()
    work = os.path.join(base, "work")
    sessions = []
    for i in range(OPEN + CLOSED):
        cwd = os.path.join(work, "project-%03d" % i)
        os.makedirs(cwd, exist_ok=True)
        sid = str(uuid.UUID(int=1000 + i))
        folder = os.path.join(claude, "projects", "".join(c if c.isalnum() else "-" for c in cwd))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, sid + ".jsonl")
        at = now - (60 * i if i < OPEN else 3600 * (i - OPEN + 1))
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "custom-title", "customTitle": "made-up task %d" % i, "sessionId": sid}) + "\n")
            n_turns = 40 if i < OPEN else 4
            pad = "x" * (2000 if i < OPEN else 200)
            for n in range(n_turns):
                t = at - (n_turns - n) * 30
                f.write(json.dumps(line_user(sid, cwd, "Step %d of the made-up task. %s" % (n, pad[:200]), t, n)) + "\n")
                f.write(json.dumps(line_reply(sid, cwd, LONG if (i == 0 and n == n_turns - 1) else
                                              "Done with step %d. %s" % (n, pad), t + 20, n)) + "\n")
        if i in (1, 2, 3):  # 60 MB transcripts
            with open(path, "a", encoding="utf-8") as f:
                blob = json.dumps({"type": "progress", "data": "y" * 4000, "sessionId": sid}) + "\n"
                f.write(blob * (60_000_000 // len(blob)))
                f.write(json.dumps(line_reply(sid, cwd, "The end of a long session.", at, 9999)) + "\n")
        if i == 4:  # a sparse 1.2 GB one, its last turn at the end
            with open(path, "r+b") as f:
                f.seek(1_200_000_000)
                f.write(b"\n" + json.dumps(line_reply(sid, cwd, "After a long run.", at, 9999)).encode() + b"\n")
        sessions.append({"sid": sid, "cwd": cwd, "path": path, "open": i < OPEN, "busy": 5 <= i < 5 + BUSY})
    os.makedirs(os.path.join(claude, "sessions"), exist_ok=True)
    ctx = os.path.join(claude, "state", "context")
    os.makedirs(ctx, exist_ok=True)
    for s in sessions:
        if s["open"]:
            p = subprocess.Popen(["ping", "-n", "100000", "127.0.0.1"], creationflags=0x08000000,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pings.append(p)
            s["pid"] = p.pid
            with open(os.path.join(ctx, s["sid"] + ".json"), "w") as f:
                json.dump({"used_percentage": 40 + len(pings)}, f)
    write_status(claude, sessions, busy=False)
    os.makedirs(os.path.join(claude, "state", "agent-panel"), exist_ok=True)
    with open(os.path.join(claude, "state", "agent-panel", "reply-shown.txt"), "w") as f:
        f.write(sessions[0]["sid"])
    local = {"minimize_other_terminals": False, "terminals_off_taskbar": False, "keepalive": True, "signup_screen": False,
             "drive_pause": False, "reply_window": False, "shot_strip": False, "reply_open": True,
             "quick_answers": ["Agreed.", "No.", "Explain in more detail.", "Explain more simply."] * 8,
             "dictation_terms": ["term%d" % i for i in range(60)],
             "reply_tab_order": [str(uuid.UUID(int=50000 + i)) for i in range(48)],
             "balances": {"usage_credits": {"amount": 12.5, "at": "2026-12-28T10:00:00Z"}},
             "rule": "C:/made/up/rule.md"}
    return sessions, local


def write_status(claude, sessions, busy):
    for s in sessions:
        if s.get("pid"):
            st = "busy" if busy and s["busy"] else "idle"
            with open(os.path.join(claude, "sessions", "%d.json" % s["pid"]), "w") as f:
                json.dump({"pid": s["pid"], "sessionId": s["sid"], "cwd": s["cwd"], "status": st, "kind": "interactive",
                           "startedAt": int((time.time() - 3600) * 1000), "statusUpdatedAt": int(time.time() * 1000)}, f)


# ---------------------------------------------------------------- the child: the hidden instance itself
def child(conf_path):
    with open(conf_path) as f:
        conf = json.load(f)
    base, cmd_file, stat_file = conf["base"], conf["cmd"], conf["stats"]
    ist = runpy.run_path(os.path.join(HERE, "instance-shots-trial.py"))
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        "--disable-features=CalculateNativeWinOcclusion,ElasticOverscroll")
    calls = collections.defaultdict(lambda: [0, 0])  # window title -> [evaluate_js calls, bytes]
    loops = collections.defaultdict(lambda: [0, 0.0])  # LoopGuard name -> [turns, thread CPU s]
    costs = collections.defaultdict(lambda: [0, 0.0])  # function -> [calls, thread CPU s]
    changed = collections.Counter()  # what differed between one app.update(...) and the one before it
    last = {}

    def paths(a, b, at, out):
        if type(a) is not type(b):
            out.add(at)
        elif isinstance(a, dict):
            for k in set(a) | set(b):
                paths(a.get(k), b.get(k), at + "." + str(k), out)
        elif isinstance(a, list):
            if len(a) != len(b):
                out.add(at + "[len]")
            for x, y in zip(a, b):
                paths(x, y, at + "[]", out)
        elif a != b:
            out.add(at)

    def setup(ns):
        import webview
        orig = webview.Window.evaluate_js

        def counted(self, script, *a, **k):
            if not script.startswith("/*cpu-probe*/"):
                c = calls[getattr(self, "title", "?")]
                c[0] += 1
                c[1] += len(script)
                head = script.split("(", 1)[0]
                if script.endswith(")") and head in ("app.update", "reply.head", "reply.show", "col.fill", "shotView.update", "signupView.update"):
                    try:
                        now = json.loads(script[len(head) + 1:-1])
                    except ValueError:
                        now = None
                    key = getattr(self, "title", "?") + ":" + head
                    if key in last and now is not None:
                        out = set()
                        paths(last[key], now, head, out)
                        changed.update(out or {head + " (same)"})
                    last[key] = now
            return orig(self, script, *a, **k)
        webview.Window.evaluate_js = counted
        G = ns["LoopGuard"]
        enter, exit_ = G.__enter__, G.__exit__

        def e(self):
            self._t = time.thread_time()
            return enter(self)

        def x(self, *a):
            r = loops[self.name]
            r[0] += 1
            r[1] += time.thread_time() - getattr(self, "_t", time.thread_time())
            return exit_(self, *a)
        G.__enter__, G.__exit__ = e, x

        def timed(name, f):  # thread CPU spent inside f (inclusive: a timed call inside another counts in both)
            def g(*a, **k):
                t = time.thread_time()
                try:
                    return f(*a, **k)
                finally:
                    c = costs[name]
                    c[0] += 1
                    c[1] += time.thread_time() - t
            return g
        P = ns["Panel"]
        for m in ("update_live", "find_windows", "background", "feed_shots", "push", "state", "check_alerts",
                  "check_cache", "check_keepalive", "watch_return", "keep_voice", "update_reply", "update_strip",
                  "push_reply", "reply_tabs", "tray_update", "merge_fresh", "fresh_view", "turn_start", "bg_start"):
            if hasattr(P, m):
                setattr(P, m, timed("Panel." + m, getattr(P, m)))
        for fn in ("scan", "procs", "running", "read_ctx", "find_window", "credit_view", "child_runs", "outside_agents",
                   "subagents", "cache_view", "keep_offer", "away_of", "lead_of", "read_limits", "last_at", "cache_of",
                   "ago", "where_of", "folder_exists", "headless_hours", "continued", "spend_of", "paste_view"):
            if fn in ns:
                ns[fn] = timed(fn, ns[fn])
        ns["wsl_roots"] = lambda: []
        # instance-shots-trial's profile wrote its own settings just before: ours over them
        with open(os.path.join(base, "home", ".claude", "claude-plus.local.json"), "w") as f:
            json.dump(conf["local"], f, indent=2)

    PROBE = """/*cpu-probe*/(() => {
      const c = window.__cpu || (window.__cpu = (() => {
        const o = {mut: 0, nodes: 0, attrs: 0, text: 0, long: 0, longMs: 0, frames: 0};
        new MutationObserver(l => { for (const r of l) { o.mut++; if (r.type === 'attributes') o.attrs++;
          else if (r.type === 'characterData') o.text++; else o.nodes += r.addedNodes.length + r.removedNodes.length; } })
          .observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
        try { new PerformanceObserver(l => { for (const e of l.getEntries()) { o.long++; o.longMs += e.duration; } })
          .observe({entryTypes: ['longtask']}); } catch (e) {}
        return o; })());
      const anims = document.getAnimations().filter(a => a.playState === 'running').map(a => {
        const t = a.effect && a.effect.target, k = (a.effect && a.effect.getKeyframes && a.effect.getKeyframes()) || [];
        const props = new Set(); k.forEach(f => Object.keys(f).forEach(p => { if (!['offset', 'easing', 'composite',
          'computedOffset'].includes(p)) props.add(p); }));
        return {name: a.animationName || a.transitionProperty || a.constructor.name,
                on: t ? (t.id ? '#' + t.id : '') + (typeof t.className === 'string' ? '.' + t.className.split(' ').slice(0, 2).join('.') : '') : '',
                iter: a.effect ? a.effect.getTiming().iterations : null, props: [...props].join(',')}; });
      return JSON.stringify({c, anims, hidden: document.hidden, vis: document.visibilityState});
    })()"""

    def cdp(w, method, params=None):
        """A DevTools call on a window's WebView2 (CallDevToolsProtocolMethodAsync, as the other trials drive it): its
        result as a dict, or None."""
        from System import Func, Object
        wv = w.native.browser.webview
        task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method,
                                                                                                json.dumps(params or {}))))
        end = time.time() + 30
        while not task.IsCompleted and time.time() < end:
            time.sleep(0.01)
        try:
            return json.loads(str(task.Result)) if task.IsCompleted else None
        except Exception:
            return None

    def windows(panel):
        return {k: getattr(panel, k, None) for k in ("window", "reply", "strip") if getattr(panel, k, None)}

    def metrics(panel):
        """Each page's layouts, style passes and script time so far (Performance.getMetrics)."""
        out = {}
        for k, w in windows(panel).items():
            try:
                cdp(w, "Performance.enable")
                m = cdp(w, "Performance.getMetrics") or {}
                out[k] = {x["name"]: x["value"] for x in m.get("metrics", []) if x["name"] in (
                    "LayoutCount", "RecalcStyleCount", "LayoutDuration", "RecalcStyleDuration", "ScriptDuration",
                    "TaskDuration")}
            except Exception as e:
                out[k] = repr(e)[:200]
        return out

    def js_profile(panel, start):
        """Profiler.start on each page, or Profiler.stop and the functions that took the most time, by self time."""
        out = {}
        for k, w in windows(panel).items():
            try:
                if start:
                    cdp(w, "Profiler.enable")
                    cdp(w, "Profiler.setSamplingInterval", {"interval": 1000})
                    cdp(w, "Profiler.start")
                    continue
                prof = (cdp(w, "Profiler.stop") or {}).get("profile") or {}
                nodes = {n["id"]: n["callFrame"] for n in prof.get("nodes", [])}
                ms = collections.Counter()
                for sid, dt in zip(prof.get("samples", []), prof.get("timeDeltas", [])):
                    f = nodes.get(sid, {})
                    ms["%s %s:%s" % (f.get("functionName") or "(anonymous)", os.path.basename(f.get("url", "")),
                                     f.get("lineNumber", 0) + 1)] += dt / 1000.0
                busy = sum(v for n, v in ms.items() if not n.startswith(("(idle)", "(program)")))
                out[k] = {"busy_ms": round(busy, 1), "top": [[n, round(v, 1)] for n, v in ms.most_common(14)]}
            except Exception as e:
                out[k] = repr(e)[:200]
        return out

    def probe(panel):
        out = {}
        for key in ("window", "reply", "strip"):
            w = getattr(panel, key, None)
            if not w:
                continue
            try:
                out[key] = json.loads(w.evaluate_js(PROBE))
            except Exception as e:
                out[key] = repr(e)[:200]
        return out

    def act(panel, ns):
        with open(conf["ready"], "w") as f:
            f.write(str(os.getpid()))
        done = set()
        while True:
            time.sleep(0.1)
            try:
                with open(cmd_file) as f:
                    cmds = f.read().split()
            except OSError:
                continue
            for c in cmds:
                if c in done:
                    continue
                done.add(c)
                verb = c.split(":")[1]
                if verb == "quit":
                    return
                if verb in ("stats", "stats-prof"):
                    out = {"calls": dict(calls), "loops": dict(loops), "costs": dict(costs), "changed": changed.most_common(40), "pages": probe(panel),
                           "threads": {t.native_id: t.name for t in threading.enumerate()}, "metrics": metrics(panel),
                           "profile": js_profile(panel, False) if verb == "stats-prof" else None}
                    with open(stat_file + ".tmp", "w") as f:
                        json.dump(out, f)
                    os.replace(stat_file + ".tmp", stat_file)
                elif verb == "prof-start":
                    js_profile(panel, True)
                else:
                    panel.events.put(verb)  # hide, toggle, reply-window, reply-close, strip, strip-close

    a = argparse.Namespace(out=base, dsf=None, dock="right", pyw=conf["pyw"], wait=0)
    ist["run"](a, base, conf["inst"], act=act, keep=("watch_clicks", "check_keepalive", "keep_under",
                                                      "hide_off_taskbar", "check_alerts"), setup=setup)


# ---------------------------------------------------------------- the parent: drives and measures
class Driver:
    def __init__(self, conf):
        self.conf, self.n = conf, 0

    def send(self, verb):
        self.n += 1
        with open(self.conf["cmd"], "a") as f:
            f.write("%d:%s\n" % (self.n, verb))

    def stats(self, verb="stats"):
        try:
            os.remove(self.conf["stats"])
        except OSError:
            pass
        self.send(verb)
        # 60 s: a Reply window just made, cloaked, answers evaluate_js only after 20 to 40 s (the code before as well)
        end = time.time() + 60
        while time.time() < end:
            try:
                with open(self.conf["stats"]) as f:
                    return json.load(f)
            except (OSError, ValueError):
                time.sleep(0.1)
        return {}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(ROOT, "agent-panel.pyw"))
    a.add_argument("--seconds", type=float, default=30)
    a.add_argument("--phases", default=",".join(PHASES))
    a.add_argument("--child")
    args = a.parse_args()
    if args.child:
        return child(args.child)
    cpu = runpy.run_path(os.path.join(HERE, "panel-cpu-trial.py"))
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-cpu-")
    pings, proc, result = [], None, {"pyw": args.pyw, "phases": {}}
    try:
        inst = os.path.join(base, "inst")
        os.makedirs(inst)
        conf = {"base": inst, "inst": inst, "pyw": os.path.abspath(args.pyw),
                "cmd": os.path.join(base, "cmd.txt"), "stats": os.path.join(base, "stats.json"),
                "ready": os.path.join(base, "ready.txt")}
        # written before the child starts; instance-shots-trial's run() adds its own two sessions and screenshots to
        # the same home, and the child's setup puts our settings back over the ones it writes
        sessions, conf["local"] = profile(inst, pings)
        conf_path = os.path.join(base, "conf.json")
        with open(conf_path, "w") as f:
            json.dump(conf, f)
        open(conf["cmd"], "w").close()
        proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "x", "--child", conf_path],
                                stdin=subprocess.DEVNULL, stdout=open(os.path.join(out, "child.log"), "w"),
                                stderr=subprocess.STDOUT, creationflags=0x08000000)
        end = time.time() + 120
        while time.time() < end and not os.path.exists(conf["ready"]):
            time.sleep(0.5)
        if not os.path.exists(conf["ready"]):
            sys.exit("the instance did not start; see child.log")
        time.sleep(15)  # first scans, pages loaded
        if os.environ.get("CPU_TRIAL_PAUSE"):
            print("instance pid", proc.pid, flush=True)
            time.sleep(float(os.environ["CPU_TRIAL_PAUSE"]))
        d = Driver(conf)
        claude = os.path.join(inst, "home", ".claude")
        stop_writer = threading.Event()
        writing = threading.Event()

        def writer():
            n = 10000
            while not stop_writer.is_set():
                if writing.is_set():
                    n += 1
                    for s in sessions:
                        if s["busy"]:
                            with open(s["path"], "a", encoding="utf-8") as f:
                                f.write(json.dumps(line_reply(s["sid"], s["cwd"], "Working on step %d: reading the "
                                                              "files and changing what the step needs." % n, time.time(),
                                                              n, tool=n % 2 == 0)) + "\n")
                stop_writer.wait(2)
        threading.Thread(target=writer, daemon=True).start()
        state = {"reply": False, "strip": False, "hidden": False}

        def want(reply, strip, hidden, busy):
            if hidden != state["hidden"]:
                d.send("hide" if hidden else "toggle")
                state["hidden"] = hidden
                time.sleep(1)
            if reply != state["reply"]:
                d.send("reply-window" if reply else "reply-close")
                state["reply"] = reply
            if strip != state["strip"]:
                d.send("strip" if strip else "strip-close")
                state["strip"] = strip
            write_status(claude, sessions, busy)
            (writing.set if busy else writing.clear)()

        layout = {"rest": (False, False, False, False), "hidden": (False, False, True, False),
                  "working": (False, False, False, True), "reply": (True, False, False, False),
                  "strip": (False, True, False, False), "all": (True, True, False, True)}
        for i, phase in enumerate(args.phases.split(",")):
            want(*layout[phase])
            time.sleep(36 if i == 0 else 6)  # the first: the instance's first full scan of 330 transcripts ends first
            st0 = d.stats()
            if not st0:
                print("%-8s the instance did not answer its probe within 60 s" % phase, flush=True)
            d.send("prof-start")
            res = cpu["measure"](proc.pid, args.seconds)
            st1 = d.stats("stats-prof")
            span = res["seconds"]
            names = st1.get("threads", {})
            for t in res["threads"]:
                t["name"] = names.get(str(t["tid"]), "?")
            pages = {}
            for k, p1 in (st1.get("pages") or {}).items():
                p0 = (st0.get("pages") or {}).get(k)
                if isinstance(p1, dict) and isinstance(p0, dict):
                    c0, c1 = p0["c"], p1["c"]
                    pages[k] = {n + "_s": round((c1[n] - c0[n]) / span, 2) for n in ("mut", "nodes", "attrs", "text", "long")}
                    pages[k]["long_ms_s"] = round((c1["longMs"] - c0["longMs"]) / span, 1)
                    pages[k]["running_animations"] = p1["anims"]
                    pages[k]["visibility"] = p1["vis"]
                else:
                    pages[k] = p1
            calls = {w: [round((v[0] - st0.get("calls", {}).get(w, [0, 0])[0]) / span, 2),
                         round((v[1] - st0.get("calls", {}).get(w, [0, 0])[1]) / span)]
                     for w, v in st1.get("calls", {}).items()}
            loops = {n: [round((v[0] - st0.get("loops", {}).get(n, [0, 0])[0]) / span, 2),
                         round(100 * (v[1] - st0.get("loops", {}).get(n, [0, 0.0])[1]) / span, 2)]
                     for n, v in st1.get("loops", {}).items()}
            costs = {n: [round((v[0] - st0.get("costs", {}).get(n, [0, 0])[0]) / span, 2),
                         round(100 * (v[1] - st0.get("costs", {}).get(n, [0, 0.0])[1]) / span, 2)]
                     for n, v in st1.get("costs", {}).items()}
            per_s = {}
            for k, m1 in (st1.get("metrics") or {}).items():
                m0 = (st0.get("metrics") or {}).get(k)
                if isinstance(m1, dict) and isinstance(m0, dict):
                    per_s[k] = {n: round((m1[n] - m0.get(n, 0)) / span, 3) for n in m1}
            result["phases"][phase] = {"cpu": res, "costs_calls_s_and_core_pct": costs, "page_metrics_per_s": per_s,
                                       "js_profile": st1.get("profile"), "pages": pages, "evaluate_js_per_s_and_bytes": calls,
                                       "loops_turns_s_and_core_pct": loops, "changed": st1.get("changed"),
                                       "stats_answered": bool(st0) and bool(st1)}
            print("%-8s %5.2f %% of the PC  (%s)" % (phase, res["total_pc_pct"], ", ".join(
                "%s %.2f" % (r["kind"].replace("webview ", ""), r["pc_pct"]) for r in res["processes"][:5])), flush=True)
            with open(os.path.join(out, "result.json"), "w") as f:
                json.dump(result, f, indent=1)
        stop_writer.set()
        d.send("quit")
        proc.wait(60)
    finally:
        if proc and proc.poll() is None:
            proc.kill()
        for p in pings:
            p.kill()
        time.sleep(1)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
