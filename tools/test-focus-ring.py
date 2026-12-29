# Test: no control wears the keyboard's focus ring when the focus comes into a page by the window alone (the panel
# started or shown again, a window of ours shown by itself), until the person uses the keyboard in it; the first Tab
# then rings the first control (asked 2026-12-29: the Reply window's button in the panel's head wore the blue ring at
# start). On a desktop of its own (CreateDesktop), never the maintainer's: the repo's agent-panel.pyw as the hidden
# test instance (tools/instance-shots-trial.py: cloaked windows, a made-up profile), input through WebView2's DevTools
# only. The focus is given by the window as Windows and WinForms give it: each window shown on that desktop (Windows
# activates it), then the panel hidden and shown again (the tray, Ctrl+Alt+C), the WebView2 control focused afresh
# (Alt+Tab back) and the page's own focus() of the control it held. Checks, per page that shows (panel, strip, Reply
# window, preview, column, alert): no element matches :focus-visible with no key pressed; on the panel the first Tab
# rings the head's first button, a second Tab the next one; an element the person focused keeps its focus when the
# window takes the focus back.
#   python tools/test-focus-ring.py OUT [--pyw PATH] [--shot]   (not -I: pywebview is a user-site package)
# --pyw a copy of the code before the fix fails the first check. --shot keeps OUT/panel.png (the panel after the
# first Tab). Writes OUT/result.json; prints one line per check and the count. No clipboard, no OS input.
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ist)
u, k32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)

STATE = """(() => { const a = document.activeElement, on = a && a !== document.body && a !== document.documentElement;
  const say = e => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (typeof e.className == "string" && e.className
    ? "." + e.className.trim().split(/\\s+/).join(".") : "");
  const ring = [...document.querySelectorAll(":focus-visible")].filter(e => e.offsetParent || e === a);
  return JSON.stringify({el: on ? say(a) : null, ring: ring.map(say), has: document.hasFocus(),
    first: (() => { const f = [...document.querySelectorAll("button, [tabindex], input, textarea, a[href]")]
      .find(e => e.tabIndex >= 0 && e.offsetParent && !e.disabled); return f ? say(f) : null; })()}); })()"""


class SI(ctypes.Structure):
    _fields_ = ([("cb", wt.DWORD), ("r", wt.LPWSTR), ("desk", wt.LPWSTR), ("title", wt.LPWSTR)]
                + [(n, wt.DWORD) for n in "x y xs ys xc yc fill flags".split()]
                + [("show", wt.WORD), ("cb2", wt.WORD), ("r2", wt.LPVOID), ("i", wt.HANDLE), ("o", wt.HANDLE),
                   ("e", wt.HANDLE)])


class PI(ctypes.Structure):
    _fields_ = [("p", wt.HANDLE), ("t", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


def outer(args):
    u.CreateDesktopW.restype = wt.HANDLE
    u.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPVOID]
    u.CloseDesktop.argtypes = [wt.HANDLE]
    k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    name = "claude-plus-test-focusring-%d" % os.getpid()
    desk = u.CreateDesktopW(name, None, None, 0, 0x10000000, None)  # GENERIC_ALL
    if not desk:
        sys.exit("CreateDesktop failed: %d" % ctypes.get_last_error())
    log = os.path.join(out, "inner.txt")
    cmd = [sys.executable, os.path.abspath(__file__), out, "--inner", "--pyw", args.pyw] + (["--shot"] if args.shot else [])
    si, pi = SI(cb=ctypes.sizeof(SI), desk="WinSta0\\" + name), PI()
    if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd)), None, None, False,
                              0x00000008, None, HERE, ctypes.byref(si), ctypes.byref(pi)):  # DETACHED_PROCESS
        sys.exit("CreateProcess failed: %d" % ctypes.get_last_error())
    if k32.WaitForSingleObject(pi.p, 150000):
        k32.TerminateProcess(wt.HANDLE(pi.p), 1)
        print("the instance did not end in 150 s")
    u.CloseDesktop(desk)
    try:
        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        with open(log, encoding="utf-8", errors="replace") as f:
            sys.exit("no result\n" + f.read()[-3000:])
    for c in r["checks"]:
        print(("ok   " if c["ok"] else "FAIL ") + c["name"] + ("" if c["ok"] else "  " + json.dumps(c["got"])))
    bad = sum(not c["ok"] for c in r["checks"])
    print("%d checks, %d failed" % (len(r["checks"]), bad))
    sys.exit(1 if bad else 0)


def inner(args):
    out = os.path.abspath(args.out)
    sys.stdout = sys.stderr = open(os.path.join(out, "inner.txt"), "w", encoding="utf-8", buffering=1)
    base = tempfile.mkdtemp(prefix="claude-plus-test-focusring-")
    stacks = []

    def setup(ns):
        """Each window's WebView2 control logs who gives it the focus (the managed stack), before quiet_forms(). The
        clipboard stubbed: the window station's clipboard is the maintainer's even on a desktop of its own."""
        ctypes.windll.user32.OpenClipboard = lambda *a: 0
        from webview.platforms import winforms
        from System import Environment
        base_form = winforms.BrowserView.BrowserForm

        class Form(base_form):
            def __init__(self, window, cache_dir):
                super().__init__(window, cache_dir)
                title = window.title

                def got(*_):
                    frames = [l.strip() for l in Environment.StackTrace.splitlines()
                              if "System.Windows.Forms" in l or "WebView2" in l]
                    stacks.append({"window": title, "at": round(time.time(), 2), "stack": frames[:14]})
                try:
                    self.browser.webview.GotFocus += got
                except Exception as e:
                    stacks.append({"window": title, "error": repr(e)})
        winforms.BrowserView.BrowserForm = Form

    def act(panel, ns):
        time.sleep(9)
        wins = {"panel": panel.window, "strip": panel.strip, "reply": panel.reply, "alert": panel.alert,
                "column": panel.col, "preview": panel.view}
        titles = {"panel": ns["TITLE"], "strip": ns["SHOTS_TITLE"], "reply": ns["REPLY_TITLE"],
                  "alert": ns["ALERT_TITLE"], "column": ns["COL_TITLE"], "preview": ns["VIEW_TITLE"]}
        checks, seen = [], {}

        def check(name, ok, got):
            checks.append({"name": name, "ok": bool(ok), "got": got})

        def state(key):
            try:
                return json.loads(wins[key].evaluate_js(STATE))
            except Exception as e:
                return {"error": repr(e)}

        def showing():
            return [k for k, t in titles.items() if ns["own_window"](t)]

        def cdp(win, method, params):
            wv = win.native.browser.webview
            from System import Func, Object
            task = wv.Invoke(Func[Object](lambda: wv.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params))))
            for _ in range(200):
                if task.IsCompleted:
                    return
                time.sleep(0.01)

        def key(win, name, code, vk, shift=False):
            for kind in ("rawKeyDown", "keyUp"):
                cdp(win, "Input.dispatchKeyEvent", {"type": kind, "key": name, "code": code,
                                                    "windowsVirtualKeyCode": vk, "modifiers": 8 if shift else 0})
            time.sleep(0.3)

        def on_ui(win, fn):
            form = win.native
            from System import Func, Object
            return form.Invoke(Func[Object](fn))

        def no_ring(when):
            for k in showing():
                s = seen.setdefault(when, {})[k] = state(k)
                check("%s: no ring on the %s" % (when, k), not s.get("ring"), s)

        # 1. start: every window shown on this desktop, Windows activating each as it shows
        no_ring("start")
        # 2. hidden and shown again, as the tray and Ctrl+Alt+C do
        panel.hide_all()
        time.sleep(1)
        panel.show_all(terminal=True)
        time.sleep(2)
        no_ring("shown again")
        for k in ("alert", "column", "preview"):  # the windows that show only on an event, shown as they are
            try:
                wins[k].show()
            except Exception as e:
                seen.setdefault("show errors", {})[k] = repr(e)
        time.sleep(1.5)
        # 3. each window activated afresh with no active control (WinForms then calls Select(directed, forward), as
        # on the first activation after a start), checked at once, before the next one takes the focus
        for k in showing():
            def refocus(w=wins[k]):
                w.native.ActiveControl = None
                return w.native.browser.webview.Focus()
            try:
                on_ui(wins[k], refocus)
            except Exception as e:
                seen.setdefault("refocus errors", {})[k] = repr(e)
            time.sleep(0.8)
            s = seen.setdefault("activated afresh", {})[k] = state(k)
            check("activated afresh: no ring on the %s" % k, s.get("has") and not s.get("ring"), s)
        # 4. the first Tab rings the panel's first control, the second the next one
        p = wins["panel"]
        key(p, "Tab", "Tab", 9)
        s1 = state("panel")
        check("first Tab: the panel's first control rings", s1.get("ring") == [s1.get("first")] and s1.get("el") == s1.get("first"), s1)
        if args.shot:
            ist.capture(ns["own_window"](titles["panel"]), os.path.join(out, "panel.png"))
        key(p, "Tab", "Tab", 9)
        s2 = state("panel")
        check("second Tab: the next control rings", s2.get("ring") == [s2.get("el")] and s2.get("el") not in (None, s1.get("el")), s2)
        # 5. what the person focused keeps its focus (and its ring) when the window comes back (Alt+Tab): another
        # window of ours takes the keyboard, then the panel's form is activated again with its active control kept
        on_ui(wins["reply"], lambda: wins["reply"].native.browser.webview.Focus())
        time.sleep(0.8)
        on_ui(p, lambda: p.native.browser.webview.Focus())
        time.sleep(0.8)
        s3 = state("panel")
        check("the person's focus kept when the window comes back", s3.get("has") and s3.get("el") == s2.get("el")
              and s3.get("ring") == [s2.get("el")], s3)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"checks": checks, "seen": seen, "stacks": stacks}, f, indent=1)

    class A:
        dsf = None
        dock = "right"
        pyw = args.pyw
        wait = 8
    try:
        ist.run(A, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    a.add_argument("--shot", action="store_true")
    a.add_argument("--inner", action="store_true")
    args = a.parse_args()
    args.pyw = os.path.abspath(args.pyw)
    (inner if args.inner else outer)(args)


if __name__ == "__main__":
    main()
