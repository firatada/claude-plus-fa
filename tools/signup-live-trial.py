# Trial: the sign-up round trip against the REAL server (claude-plus-api) from a hidden test instance, and the
# Settings > Account section captured. Nothing of the maintainer's is touched: the instance runs on a throwaway
# profile (see instance-shots-trial.py) whose claude-plus.local.json holds "signup_screen": true; the account is a
# made-up @example.invalid address (no mail can reach it) and it is deleted again through Delete My Data's own path.
#   python tools/signup-live-trial.py OUT
# OUT gets account.png (Settings > Account) and confirm.png (the delete confirmation); result.json says what each
# step answered. Run without -I (pywebview is a user-site package). The profile is deleted at the end.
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
        ns["Panel"].signup_start = lambda self: None  # no real sign-up window in a trial

    def act(panel, ns):
        time.sleep(args.wait)
        js = lambda s: panel.window.evaluate_js(s)
        mod = ns["signup_py"]()
        result["module_loaded"] = bool(mod)
        result["screen_due_before"] = mod.screen_due()
        email = "claudeplus-test-%s@example.invalid" % uuid.uuid4().hex[:10]
        r = mod.ScreenApi().submit(email, True, False, False)  # the Continue press, as the page would make it
        result["signup"] = {k: v for k, v in r.items() if k != "token"}
        result["account_kept"] = bool(mod.account())
        result["screen_due_after"] = mod.screen_due()
        try:
            time.sleep(1)
            result["marketing_on"] = trial_set(ns, "account_marketing", True)
            result["ping_1"] = mod.ping()
            js("document.getElementById('gear').click()")
            time.sleep(1.5)
            js("document.getElementById('pacct').scrollIntoView({block:'center'})")
            time.sleep(0.8)
            h = ns["own_window"](ns["TITLE"])
            result["account_png"] = trial.capture(h, os.path.join(out, "account.png"))
            js("document.querySelector('#pacctrows .pbtn').click()")
            time.sleep(1)
            result["confirm_png"] = trial.capture(h, os.path.join(out, "confirm.png"))
            js("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            result["counter_off"] = trial_set(ns, "account_counter", False)
            result["ping_2"] = mod.ping()
        finally:
            d = trial_set(ns, "account_delete", True)  # the same call the confirmed button makes
            result["delete"] = d
            result["account_after_delete"] = mod.account()
            result["screen_due_end"] = mod.screen_due()
            result["install_id_after_delete"] = mod.read_local().get("install_id")
            with open(os.path.join(out, "result.json"), "w") as f:
                json.dump(result, f, indent=1, default=str)

    try:
        trial.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def trial_set(ns, key, value):
    r = ns["set_setting"](key, value)
    return {k: v for k, v in r.items() if k != "rows"} if isinstance(r, dict) else r


if __name__ == "__main__":
    main()
