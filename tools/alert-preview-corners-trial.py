# Trial: the alert and the screenshot preview take the panel's corner radius (HALO_RADIUS, the cards' --r-card),
# in a hidden test instance (tools/instance-shots-trial.py: its own mutex, a throwaway claude-plus-test- profile,
# every window cloaked by DWM, so nothing shows on screen, nothing is focused or raised; the alert and the preview
# cloaked here as well before they are shown). For each of the two it reads what Windows really holds: the page's
# picture (PrintWindow) and its region (GetWindowRgn), lays the picture inside its region over a light and a dark
# ground, and checks the region's corner insets against round_insets(corner_radius()) at the window's scale.
#   python tools/alert-preview-corners-trial.py OUT [--dsf X]
# OUT gets alert-<ground>.png, preview-<ground>.png and checks.json. Run without -I (pywebview is a user-site
# package). The profile is deleted at the end.
import argparse, ctypes, importlib.util, json, os, shutil, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


trial = load("instance_trial", "instance-shots-trial.py")
halo = load("halo_trial", "halo-trial.py")
GROUNDS = {"light": (243, 243, 243), "dark": (32, 33, 36)}


def cloak(hwnd):
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 13, ctypes.byref(ctypes.c_int(1)), 4)


def look(key, hwnd, scale, out, ns, checks):
    from PIL import Image
    x, y, w, h = halo.rect(hwnd)
    pic = os.path.join(out, key + "-page.png")
    trial.capture(hwnd, pic)
    mask = halo.region_mask(hwnd, w, h)
    r = ns["corner_radius"](w, h, scale)
    want = ns["round_insets"](r)
    got = []  # each top row's inset at the left, as the region holds it
    for j in range(r):
        n = 0
        while n < w and mask.getpixel((n, j)) == 0:
            n += 1
        got.append(n)
    corners = [mask.getpixel(p) == 0 for p in ((0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1))]
    checks[key] = {"rect": [x, y, w, h], "scale": round(scale, 4), "radius_px": r,
                   "insets_match": got == want, "four_corners_cut": all(corners),
                   "middle_in": mask.getpixel((w // 2, h // 2)) == 255}
    for name, ground in GROUNDS.items():
        canvas = Image.new("RGB", (w + 40, h + 40), ground)
        canvas.paste(Image.open(pic).convert("RGB"), (20, 20), mask)
        canvas.save(os.path.join(out, "%s-%s.png" % (key, name)))
    os.remove(pic)


def act(out, checks):
    def go(panel, ns):
        until = time.time() + 30
        while time.time() < until and not (panel.alert_ready and panel.view_ready and panel.strip_now
                                           and panel.strip_items):
            time.sleep(0.2)
        time.sleep(1.0)
        # the alert, for one session, without its knock
        cloak(panel.alert_hwnd)
        sid = panel.sessions[0]["id"]  # any listed session: show_alert() only reads its title and folder
        panel.alert_ids = [sid]
        panel.show_alert(knock=False)
        time.sleep(1.0)
        s = panel.zooms.get("alert", 1.0) * ns["monitor_scale"](ns["MonitorFromWindow"](panel.alert_hwnd, 2))
        look("alert", panel.alert_hwnd, s, out, ns, checks)
        # the preview of the newest screenshot
        cloak(panel.view_hwnd)
        panel.view_show(panel.strip_items[0]["at"])
        time.sleep(1.5)
        s = panel.scale(panel.strip_now) * panel.zooms.get("view", 1.0)
        look("preview", panel.view_hwnd, s, out, ns, checks)
    return go


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    args = a.parse_args()
    args.pyw, args.wait, args.dock = os.path.join(HERE, "..", "agent-panel.pyw"), 0, "right"
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-corners-")
    checks = {}
    try:
        trial.run(args, out, base, act=act(out, checks))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    with open(os.path.join(out, "checks.json"), "w") as f:
        json.dump(checks, f, indent=1, default=str)
    print(json.dumps(checks, indent=1, default=str))


if __name__ == "__main__":
    main()
