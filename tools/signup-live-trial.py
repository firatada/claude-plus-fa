# Trial: a sign-up against the REAL server (claude-plus-api) from a hidden test instance, up to the "Check your
# e-mail" screen, and removed again. Nothing of the maintainer's is touched: the instance runs on a throwaway profile
# (see instance-shots-trial.py) whose claude-plus.local.json holds "signup_screen": true; the address is a made-up
# @example.invalid one. Once the Worker can send mail, such a sign-up spends one of the day's mails on an address
# that cannot receive it.
#   python tools/signup-live-trial.py OUT
# OUT gets wait.png (the screen); result.json says what each step answered. Run without -I (pywebview is a user-site
# package). The profile is deleted at the end.
import argparse, json, os, shutil, sys, tempfile, time, uuid, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots_trial", os.path.join(HERE, "instance-shots-trial.py"))
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--wait", type=float, default=6)
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    a.add_argument("--pyw", default=os.path.join(trial.ROOT, "agent-panel.pyw"))
    args = a.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-instance-")
    result = {}

    def setup(ns):  # the made-up profile exists; the switch goes on in ITS local json only
        p = os.path.join(os.environ["USERPROFILE"], ".claude", "claude-plus.local.json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["signup_screen"] = True
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        assert os.environ["USERPROFILE"].startswith(base), "not the throwaway profile"
        ns["Panel"].raise_panel = lambda self: None  # the form is due: never take the foreground in a trial

    def act(panel, ns):
        time.sleep(args.wait)
        js = lambda s: panel.window.evaluate_js(s)
        mod = ns["signup_py"]()
        result["module_loaded"] = bool(mod)
        result["screen_due_before"] = mod.screen_due()
        email = "claudeplus-test-%s@example.invalid" % uuid.uuid4().hex[:10]
        result["signup"] = mod.signup(email, True, False, True)  # what the form's Continue calls
        try:
            result["wait"] = (mod.wait_state() or {}).get("state")
            result["screen_due_after"] = mod.screen_due()
            result["status"] = mod.check_status()
            js("signupView.show(%s, false, false)" % json.dumps(mod.view()))
            time.sleep(1.5)
            result["wait_png"] = trial.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "wait.png"))
        finally:
            result["delete"] = mod.delete_account()
            result["account_after_delete"] = mod.account()
            result["screen_due_end"] = mod.screen_due()
            with open(os.path.join(out, "result.json"), "w") as f:
                json.dump(result, f, indent=1, default=str)

    try:
        trial.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)



if __name__ == "__main__":
    main()
