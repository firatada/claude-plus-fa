# Trial: the poll loop's guard and the watchdog in the real panel, in instance-shots-trial.py's hidden test instance
# (its own mutex and event names, a throwaway profile in %TEMP%, every window cloaked: never seen, never in front;
# nothing of the maintainer's ~/.claude is read or written). Two faults are put in before the panel starts:
#   - Panel.update_live() raises the 2026-12-22 TypeError ('tuple' object is not callable) at its third call, inside
#     one turn of the poll loop: the loop must go on (more live passes after it) and panel.log must hold the traceback;
#   - Panel.watch_pastes() raises at once each time it runs: the watchdog must say "thread pastes died" with the
#     traceback, start it once more, and leave it down when it dies again within a minute.
#   python tools/loop-guard-trial.py OUT [--pyw PATH]
# OUT gets loop-guard.json (what was seen) and panel.log (the throwaway profile's). Run without -I: pywebview is a
# user-site package. The profile is deleted at the end.
import argparse, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--pyw", default=os.path.join(HERE, "..", "agent-panel.pyw"))
    args = a.parse_args()
    args.dsf, args.dock, args.wait = None, "right", 0
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-loop-guard-")
    seen = {"lives": []}

    def setup(ns):
        P = ns["Panel"]
        live = P.update_live

        def update_live(self):
            seen["lives"].append(time.time())
            if len(seen["lives"]) == 3:
                raise TypeError("'tuple' object is not callable")
            return live(self)

        def watch_pastes(self):
            raise RuntimeError("a fault put in by the trial")
        P.update_live, P.watch_pastes = update_live, watch_pastes

    def act(panel, ns):
        log, until = ns["PANEL_LOG"], time.time() + 40
        text = ""
        while time.time() < until:
            time.sleep(1)
            text = open(log, encoding="utf-8").read() if os.path.exists(log) else ""
            if len(seen["lives"]) >= 6 and "thread pastes died again" in text:
                break
        fault = seen["lives"][2] if len(seen["lives"]) > 2 else None
        main = panel.dog.named.get("main", {}).get("thread")
        got = {
            "live passes": len(seen["lives"]),
            "live passes after the fault": sum(1 for t in seen["lives"] if fault and t > fault),
            "poll loop alive": bool(main and main.is_alive()),
            "loop main failed in panel.log": "loop main failed: TypeError: 'tuple' object is not callable" in text,
            "traceback through poll": ", in poll\n" in text and "Traceback (most recent call last)" in text,
            "pastes died, started again": "thread pastes died; started again" in text,
            "pastes stays down": "thread pastes died again within 60 s of its restart; it stays down" in text,
        }
        got["passed"] = all(v for k, v in got.items() if k != "live passes") and got["live passes after the fault"] >= 2
        with open(os.path.join(out, "loop-guard.json"), "w") as f:
            json.dump(got, f, indent=1)
        with open(os.path.join(out, "panel.log"), "w", encoding="utf-8") as f:
            f.write(text)
        print(json.dumps(got, indent=1))

    try:
        shots.run(args, out, base, act=act, setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
