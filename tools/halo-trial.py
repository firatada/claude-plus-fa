# Trial: the rounded corners and the soft shadow (Halo) of the panel, the screenshot strip and the Reply window, in a
# hidden test instance (tools/instance-shots-trial.py: its own mutex, a throwaway claude-plus-test- profile, every
# window cloaked by DWM, so nothing shows on screen, nothing is focused or raised). The halo windows are cloaked too.
# For each window it reads what Windows really holds: the page's picture (PrintWindow), its region (GetWindowRgn),
# its halo window's place and styles; then lays them over a light, a white and a dark ground the way DWM would
# (the halo premultiplied over the ground, each window inside its region) and checks:
#   - each window's region: corners cut as HALO_CORNERS says (the panel's bottom ones square), the rest whole;
#   - each halo: shown, at its window less halo_margin(), layered and click-through, never over the other windows;
#   - a move of the strip and Reply window as a pair is followed by their halos; a new size through put() has its
#     region before the window shows it.
#   python tools/halo-trial.py OUT [--dsf X] [--dock right|top]
# OUT gets band-<ground>.png and checks.json. Run without -I (pywebview is a user-site package).
import argparse, ctypes, ctypes.wintypes as wt, importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_trial", os.path.join(HERE, "instance-shots-trial.py"))
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
gdi32.CreateRectRgn.restype = ctypes.c_void_p
gdi32.GetRegionData.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_void_p]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
user32.GetWindowRgn.argtypes = [wt.HWND, ctypes.c_void_p]
GROUNDS = {"light": (243, 243, 243), "white": (255, 255, 255), "dark": (32, 33, 36)}


def rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return [r.left, r.top, r.right - r.left, r.bottom - r.top]


def region_mask(hwnd, w, h):
    """The window's region as an L mask (255 inside), or None when it has none."""
    from PIL import Image
    rgn = gdi32.CreateRectRgn(0, 0, 0, 0)
    try:
        if user32.GetWindowRgn(hwnd, rgn) in (0, 1):  # ERROR, NULLREGION
            return None
        n = gdi32.GetRegionData(rgn, 0, None)
        buf = ctypes.create_string_buffer(n)
        gdi32.GetRegionData(rgn, n, buf)
        count = int.from_bytes(buf.raw[8:12], "little")
        mask = Image.new("L", (w, h), 0)
        for i in range(count):
            at = 32 + 16 * i
            l, t, r, b = (int.from_bytes(buf.raw[at + 4 * k:at + 4 * k + 4], "little", signed=True) for k in range(4))
            mask.paste(255, (l, t, r, b))
        return mask
    finally:
        gdi32.DeleteObject(rgn)


def act(out, checks):
    def go(panel, ns):
        from PIL import Image, ImageChops
        want = None
        until = time.time() + 20
        while time.time() < until:  # the dock is settled once the page has been measured
            want = ["panel", "strip", "reply"] if panel.opts.get("dock") != "top" else ["strip", "reply"]
            if all(k in panel.halos and panel.halos[k].shown and panel.halos[k].drawn for k in want):
                break
            time.sleep(0.2)
        time.sleep(1.5)  # the pages settle (head height, strip rows)
        try:
            with open(ns["PANEL_LOG"], encoding="utf-8") as f:
                checks["halo_log"] = [l.strip() for l in f if "halo" in l]
        except OSError:
            checks["halo_log"] = []
        checks["shape"], checks["dock"] = panel.shape, panel.opts.get("dock")
        checks["halos_drawn"] = {k: bool(h.drawn) for k, h in panel.halos.items()}
        checks["visible"] = {k: bool(user32.IsWindowVisible(v)) for k, v in
                             (("panel", panel.hwnd), ("strip", panel.strip_hwnd), ("reply", panel.reply_hwnd)) if v}
        wins = {"panel": panel.hwnd, "strip": panel.strip_hwnd, "reply": panel.reply_hwnd}
        got = {}
        for k in want:
            hwnd, halo = wins[k], panel.halos[k]
            x, y, w, h = rect(hwnd)
            pic = os.path.join(out, k + "-page.png")
            trial.capture(hwnd, pic)
            mask = region_mask(hwnd, w, h)
            hx, hy, hw, hh = rect(halo.hwnd)
            m = halo.at[2]
            ex = user32.GetWindowLongW(halo.hwnd, -20)
            dw, dh, ds, corners, rgb, holes = halo.drawn
            got[k] = {"rect": [x, y, w, h], "halo": [hx, hy, hw, hh], "margin": m, "scale": ds,
                      "halo_at_margin": [hx, hy, hw, hh] == [x - m, y - m, w + 2 * m, h + 2 * m],
                      "layered_clickthrough": bool(ex & 0x80000) and bool(ex & 0x20) and bool(ex & 0x08000000),
                      "radius": ns["corner_radius"](w, h, ds), "holes": holes,
                      "corner_pixels_out": None if mask is None else
                      [mask.getpixel(p) == 0 for p in ((0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1))],
                      "middle_in": None if mask is None else mask.getpixel((w // 2, h // 2)) == 255}
            got[k]["_paint"] = (w, h, ds, corners, rgb, holes, pic, mask)
        # the halos never darken another of the three windows: each halo's pixels over another window are clear
        for k in want:
            w, h, ds, corners, rgb, holes, _, _ = got[k]["_paint"]
            m, W, H, bits = ns["halo_paint"](w, h, ds, corners, rgb, holes)
            alpha = Image.frombytes("RGBA", (W, H), bits, "raw", "BGRA").split()[3]
            x0, y0 = got[k]["rect"][0] - m, got[k]["rect"][1] - m
            over = 0
            for o in want:
                if o == k:
                    continue
                ox, oy, ow, oh = got[o]["rect"]
                box = (max(ox - x0, 0), max(oy - y0, 0), min(ox - x0 + ow, W), min(oy - y0 + oh, H))
                if box[0] < box[2] and box[1] < box[3]:
                    over = max(over, alpha.crop(box).getextrema()[1])
            got[k]["alpha_over_others"] = over
            got[k]["_halo"] = (x0, y0, Image.frombytes("RGBA", (W, H), bits, "raw", "BGRA"))
        # the band laid over each ground
        xs = [got[k]["_halo"][0] for k in want] + [got[k]["rect"][0] for k in want]
        ys = [got[k]["_halo"][1] for k in want]
        x1 = max(got[k]["_halo"][0] + got[k]["_halo"][2].width for k in want)
        y1 = max(got[k]["_halo"][1] + got[k]["_halo"][2].height for k in want)
        bx, by = min(xs) - 20, min(ys) - 20
        top = None
        if "panel" not in want:  # docked on top: the strip as its region shows it (its own Shade not drawn here)
            px, py, pw, ph = rect(panel.hwnd)
            pic = os.path.join(out, "panel-page.png")
            trial.capture(panel.hwnd, pic)
            top = (px, py, pic, region_mask(panel.hwnd, pw, ph))
            bx, by = min(bx, px), min(by, py)
        for name, ground in GROUNDS.items():
            canvas = Image.new("RGB", (x1 - bx + 20, y1 - by + 20), ground)
            if top:
                canvas.paste(Image.open(top[2]).convert("RGB"), (top[0] - bx, top[1] - by), top[3])
            for k in want:
                x0, y0, halo = got[k]["_halo"]
                r, g, b, a = halo.split()  # premultiplied
                base = canvas.crop((x0 - bx, y0 - by, x0 - bx + halo.width, y0 - by + halo.height))
                inv = a.point(lambda v: 255 - v)
                chans = [ImageChops.add(c, ImageChops.multiply(bc, inv)) for c, bc in zip((r, g, b), base.split())]
                canvas.paste(Image.merge("RGB", chans), (x0 - bx, y0 - by))
            for k in want:
                x, y = got[k]["rect"][:2]
                *_, pic, mask = got[k]["_paint"]
                canvas.paste(Image.open(pic).convert("RGB"), (x - bx, y - by), mask)
            canvas.save(os.path.join(out, "band-%s.png" % name))
        # a pair move: both halos follow within a few looks
        sx, sy, sw, sh = got["strip"]["rect"]
        rx, ry, rw, rh = got["reply"]["rect"]
        user32.SetWindowPos(panel.strip_hwnd, 0, sx, sy + 40, 0, 0, 0x0001 | 0x0004 | 0x0010)
        user32.SetWindowPos(panel.reply_hwnd, 0, rx, ry + 40, 0, 0, 0x0001 | 0x0004 | 0x0010)
        time.sleep(0.1)
        checks["pair_move_followed"] = all(rect(panel.halos[k].hwnd)[1] == got[k]["halo"][1] + 40 for k in ("strip", "reply"))
        # a new size through put(): its region is there before the size
        seen = []
        shaper = ns["SHAPERS"][panel.reply_hwnd]

        def spy(x, y, w, h):
            shaper(x, y, w, h)
            m2 = region_mask(panel.reply_hwnd, w, h)
            seen.append(m2 is not None and m2.getpixel((w - 1, h - 1)) == 0 and m2.getpixel((w - 1, h - 30)) == 255)
        ns["SHAPERS"][panel.reply_hwnd] = spy
        panel.strip_drag = {"thread": type("T", (), {"is_alive": lambda self: True})()}  # the poll loop leaves it
        ns["put"](panel.reply_hwnd, 0, rx, ry + 40, rw, rh + 60, 0x0004 | 0x0010)
        ns["SHAPERS"][panel.reply_hwnd] = shaper
        checks["resize_region_first"] = seen == [True]
        mask = region_mask(panel.reply_hwnd, rw, rh + 60)
        checks["resized_region_bottom"] = mask is not None and mask.getpixel((rw - 1, rh + 59)) == 0
        time.sleep(0.1)
        checks["resized_halo"] = rect(panel.halos["reply"].hwnd)[3] == rh + 60 + 2 * got["reply"]["margin"]
        panel.strip_drag = None
        for k in got:
            for p in ("_paint", "_halo"):
                got[k].pop(p, None)
        checks["windows"] = got
        checks["scale_extra"] = ns["PAGE_EXTRA"]
    return go


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out")
    a.add_argument("--dsf", type=float)
    a.add_argument("--dock", default="right")
    args = a.parse_args()
    args.pyw, args.wait = os.path.join(HERE, "..", "agent-panel.pyw"), 0
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-halo-")
    checks = {}

    def setup(ns):  # the halo windows (and the top dock's shadow) cloaked too: drawn, never seen
        make = ns["CreateWindowEx"]

        def cloaked(*a):
            hwnd = make(*a)
            if hwnd:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 13, ctypes.byref(ctypes.c_int(1)), 4)
            return hwnd
        ns["CreateWindowEx"] = cloaked
    try:
        trial.run(args, out, base, act=act(out, checks), setup=setup)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    with open(os.path.join(out, "checks.json"), "w") as f:
        json.dump(checks, f, indent=1, default=str)
    print(json.dumps(checks, indent=1, default=str))


if __name__ == "__main__":
    main()
