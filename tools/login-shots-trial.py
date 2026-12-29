# Trial: the sign-in line in Field Agents (agent-panel-claude-login.py), each state seen once in a hidden test instance
# (tools/instance-shots-trial.py: its own mutex and event names, a throwaway claude-plus-test- profile, every window
# cloaked). Claude Code is never run: Sign In runs a stand-in `claude` (this file's STAND_IN, a Python script) that
# waits, fails like Claude Code does, or "signs in" by writing the throwaway profile's made-up credentials file (one
# field, no token). Captures the panel in these states:
#   soon.png      the sign-in ends in 2 days: the quiet line, Sign In
#   ended.png     a session's turn stopped on "Login reached its time limit": the red line, the card's "Sign-in ended"
#   waiting.png   after Sign In: "Signing In…" busy, Cancel
#   cancelled.png after Cancel: the red line again
#   failed.png    the stand-in failed ("Couldn't log in: connect ECONNREFUSED"): why, Try Again
#   done.png      the stand-in signed in: the tick, the card's reason gone
#   gone.png      8 s later: the line gone
# and writes the texts, buttons and the card's flag into login.json.
#   python tools/login-shots-trial.py OUT [--dock right|top]
# Run without -I: pywebview is a user-site package. The profile is deleted at the end; delete OUT after looking.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

STAND_IN = r'''
import json, os, sys, time
d = os.path.dirname(os.path.abspath(__file__))
mode = open(os.path.join(d, "mode")).read().strip()
if mode == "hang":
    time.sleep(120)
elif mode == "fail":
    time.sleep(1); sys.stderr.write("Couldn't log in: connect ECONNREFUSED 127.0.0.1:9\n"); sys.exit(1)
else:
    time.sleep(1)
    cred = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
    with open(cred, "w") as f:
        json.dump({"claudeAiOauth": {"refreshTokenExpiresAt": int((time.time() + 30 * 86400) * 1000)}}, f)
    print("Login successful."); sys.exit(0)
'''
LOOK = ("JSON.stringify({line: (e => e && !e.hidden ? e.innerText : null)(document.getElementById('login')),"
        " cls: document.getElementById('login').className,"
        " buttons: [...document.querySelectorAll('#login button')].map(b => [b.textContent, b.dataset.full, b.className]),"
        " flag: [...document.querySelectorAll('.card[data-id] .flags')].map(f => [f.textContent, f.className, f.dataset.full || ''])})")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dock", default="right")
    a.add_argument("--wait", type=float, default=8)
    args = a.parse_args()
    args.dsf, args.pyw = None, os.path.join(HERE, "..", "agent-panel.pyw")
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-login-")
    stand = os.path.join(base, "stand-in")
    os.makedirs(stand)
    with open(os.path.join(stand, "claude.py"), "w", encoding="utf-8") as f:
        f.write(STAND_IN)
    result = {}

    def mode(m):
        with open(os.path.join(stand, "mode"), "w") as f:
            f.write(m)

    def setup(ns):
        mod = ns["login_mod"]()
        for k in mod.OTHER_WAY:  # this shell's own way of signing in is not the profile's
            os.environ.pop(k, None)

        def runner(self):  # never the real Claude Code: the stand-in
            if not self.login_run:
                self.login_run = mod.Login([sys.executable, os.path.join(stand, "claude.py")],
                                           log=lambda t: ns["append_log"](ns["PANEL_LOG"], t))
            return self.login_run
        ns["Panel"].login_runner = runner

    def act(panel, ns):
        time.sleep(args.wait)
        home = os.path.expanduser("~")
        cred = os.path.join(home, ".claude", ".credentials.json")
        now = time.time()

        def write_end(end, mtime):
            with open(cred, "w") as f:
                json.dump({"claudeAiOauth": {"refreshTokenExpiresAt": int(end * 1000)}}, f)
            os.utime(cred, (mtime, mtime))

        def shot(name, settle=0.9):
            panel.last_scan = 0
            panel.push(force=True)
            time.sleep(settle)
            inst.capture(panel.hwnd, os.path.join(out, name + ".png"))
            result[name] = json.loads(panel.window.evaluate_js(LOOK))

        def click(a):
            panel.window.evaluate_js("document.querySelector('#login [data-a=%s]').click()" % a)

        write_end(now + 2 * 86400, now - 86400)
        time.sleep(2.5)  # the live pass
        shot("soon")
        # the open session's turn stops on Claude Code's line for an ended sign-in
        write_end(now + 20 * 86400, now - 86400)
        folder = os.path.join(home, ".claude", "projects", "C--Windows")
        sid = "00000000-0000-0000-0000-000000000001"
        with open(os.path.join(folder, sid + ".jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "uuid": "u2", "cwd": "C:\\Windows", "sessionId": sid,
                                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 40)),
                                "message": {"role": "user", "content": "go on"}}, separators=(",", ":")) + "\n")
            f.write(json.dumps({"type": "assistant", "uuid": "a2", "cwd": "C:\\Windows", "sessionId": sid,
                                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 30)),
                                "isApiErrorMessage": True, "error": "authentication_failed",
                                "message": {"model": "<synthetic>", "role": "assistant", "content": [
                                    {"type": "text", "text": "Login reached its time limit · Please run /login"}]}},
                               separators=(",", ":"), ensure_ascii=False) + "\n")
        time.sleep(2.5)
        shot("ended")
        mode("hang")
        click("signin")
        time.sleep(1.5)
        shot("waiting")
        click("cancel")
        time.sleep(1.2)
        shot("cancelled")
        mode("fail")
        click("signin")
        time.sleep(3.0)
        shot("failed")
        mode("ok")
        click("signin")
        time.sleep(3.0)
        shot("done", 1.2)
        time.sleep(8.5)
        shot("gone")
        result["log"] = [l for l in open(ns["PANEL_LOG"], encoding="utf-8").read().splitlines() if "sign-in" in l]

    try:
        inst.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    with open(os.path.join(out, "login.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
