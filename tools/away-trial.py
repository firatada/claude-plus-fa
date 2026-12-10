"""Trial: closed sessions whose folder is away, in the hidden test instance (tools/instance-shots-trial.py).

Made-up sessions are added to the instance's made-up profile, each with a folder that is not there:
  - on a drive letter this PC does not have, under "My Drive" (Google Drive for desktop not running);
  - on the same absent letter without Drive's folders (a drive not connected);
  - under a OneDrive folder named by the OneDrive variable, set in this process only to a made-up missing path;
  - on C:, the folder simply gone (deleted);
  - in a real throwaway folder under a "Dropbox" folder of the made-up profile, present and not pinned (a hidden
    .git in it), for Keep on This Device.
Then the panel is read (which cards are in the main list, their flags) and captured; the Google Drive card gets a
click and a double click through the page's own events (never the real pointer or keyboard) and its message is read
and captured again. The Dropbox card's menu is opened, Keep on This Device pressed, the folder's attributes read,
and Show in Explorer pressed with the panel's show_folder() replaced by a recorder (no Explorer opens). Pictures go
to OUT: look at them, then delete them. The made-up profile is removed.

  python tools/away-trial.py OUT   (not -I: pywebview is a user package)
"""
import importlib.util
import json
import os
import shutil
import string
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("instance_shots", os.path.join(HERE, "instance-shots-trial.py"))
ist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ist)

LETTER = next(c for c in reversed(string.ascii_uppercase[3:]) if not os.path.isdir(c + ":\\"))
SESSIONS = [(str(uuid.UUID(int=11)), LETTER + r":\My Drive\Clients\Example", "contract notes"),
            (str(uuid.UUID(int=12)), LETTER + r":\Work\site", "site build"),
            (str(uuid.UUID(int=13)), r"C:\claude-plus-made-up\Cloud Home\deck", "quarter deck"),
            (str(uuid.UUID(int=14)), r"C:\claude-plus-made-up-gone\old", "old draft")]
GDRIVE_ID = SESSIONS[0][0]
KEEP_ID = str(uuid.UUID(int=15))  # its folder is made in setup(), in the made-up profile
MENU = """JSON.stringify([...document.querySelectorAll('.pop .item')].map(b => b.textContent))"""
BUBBLE = """(() => { const b = document.querySelector('.say'); return JSON.stringify(b && {text: b.firstChild.textContent,
  err: b.classList.contains('err'), links: [...b.querySelectorAll('.ub')].map(a => [a.textContent, a.dataset.full])}); })()"""


def context_menu(panel, sid):
    panel.window.evaluate_js("""(() => { const c = document.querySelector('.card[data-id="%s"]'), r = c.getBoundingClientRect();
      c.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: r.left + 40,
                                                     clientY: r.top + 30})); })()""" % sid)
    time.sleep(0.5)

PROBE = """JSON.stringify({main: [...document.querySelectorAll('#list > .card[data-id]')].map(c => ({
  title: c.querySelector('.name').textContent, here: c.classList.contains('here'),
  flags: c.querySelector('.flags').textContent})), link: $('footer').textContent})"""
SAY = "JSON.stringify([...document.querySelectorAll('.say')].map(e => e.textContent))"
# the refusal's guide: open or not, the link's state, the blocks' order, its height, and whether its top is in view
GUIDE = """(() => { const b = document.querySelector('.say'), a = b && b.querySelector('.ub'), l = $('list');
  if (!a) return JSON.stringify({bubble: !!b});
  const r = b.getBoundingClientRect(), lr = l.getBoundingClientRect();
  return JSON.stringify({open: b.classList.contains('open'), expanded: a.getAttribute('aria-expanded'),
    blocks: [...b.querySelectorAll('.avoid b')].map(e => e.textContent), guide: b.querySelector('.notes').offsetHeight,
    topInView: r.top >= lr.top && r.top < lr.bottom, reachable: l.scrollHeight >= b.offsetTop + b.offsetHeight, text: b.firstChild.textContent}); })()"""


def setup(ns):
    os.environ["OneDrive"] = r"C:\claude-plus-made-up\Cloud Home"  # this process only; the folder does not exist
    claude = os.path.join(os.environ["USERPROFILE"], ".claude")
    keep = os.path.join(os.environ["USERPROFILE"], "Dropbox", "site")
    os.makedirs(os.path.join(keep, ".git"))
    open(os.path.join(keep, "index.html"), "w").close()
    os.system('attrib +H "%s"' % os.path.join(keep, ".git"))
    now = time.time()
    for i, (sid, cwd, title) in enumerate(SESSIONS + [(KEEP_ID, keep, "site in Dropbox")]):
        folder = os.path.join(claude, "projects", "".join(c if c.isalnum() else "-" for c in cwd))
        os.makedirs(folder, exist_ok=True)
        at = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - 1800 - i * 600))
        lines = [{"type": "custom-title", "customTitle": title, "sessionId": sid},
                 {"type": "user", "uuid": "u1", "cwd": cwd, "sessionId": sid, "timestamp": at,
                  "message": {"role": "user", "content": "Go on."}}]
        with open(os.path.join(folder, sid + ".jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(o) + "\n" for o in lines))


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    base = tempfile.mkdtemp(prefix="claude-plus-test-away-")

    class Args:
        dsf, dock, pyw, wait = None, "right", os.path.join(HERE, "..", "agent-panel.pyw"), 0

    def act(panel, ns):
        time.sleep(6)
        pushed = {s["id"]: {"here": s["here"], "away": s["away"]} for s in panel.state()["sessions"]}
        print("pushed", json.dumps({k: v for k, v in pushed.items() if k in dict((s[0], 1) for s in SESSIONS)},
                                   indent=1), flush=True)
        print("cards", json.dumps(json.loads(panel.window.evaluate_js(PROBE)), indent=1), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "1-list.png"))
        # a single click, then a double click, as the page's own handlers get them
        panel.window.evaluate_js("""(() => { const c = document.querySelector('.card[data-id="%s"]');
          ['pointerdown', 'pointerup'].forEach(t => c.dispatchEvent(new PointerEvent(t, {bubbles: true, button: 0})));
          c.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 1}));
          c.dispatchEvent(new MouseEvent('click', {bubbles: true, detail: 2}));
          c.dispatchEvent(new MouseEvent('dblclick', {bubbles: true, detail: 2})); })()""" % GDRIVE_ID)
        time.sleep(1.5)
        print("messages", panel.window.evaluate_js(SAY), flush=True)
        print("launched", dict(getattr(panel, "launched", {})), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "2-double-click.png"))
        # "How to avoid this" opens the guide in place under the refusal, the case at hand first, and closes it again
        print("link", panel.window.evaluate_js("document.querySelector('.say .ub').click(); 1"), flush=True)
        time.sleep(0.8)
        print("open", panel.window.evaluate_js(GUIDE), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "3-guide-open.png"))
        panel.window.evaluate_js("document.querySelector('.say .ub').click(); 1")
        time.sleep(0.8)
        print("closed", panel.window.evaluate_js(GUIDE), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "4-guide-closed.png"))
        # a drive that is not connected: the network block comes first
        panel.window.evaluate_js("""(() => { const c = document.querySelector('.card[data-id="%s"]');
          c.dispatchEvent(new MouseEvent('dblclick', {bubbles: true, detail: 2})); })()""" % SESSIONS[1][0])
        time.sleep(1.5)
        panel.window.evaluate_js("document.querySelector('.say .ub').click(); 1")
        time.sleep(0.8)
        print("drive", panel.window.evaluate_js(GUIDE), flush=True)
        # Keep on This Device, only in the menu of the card whose folder is in Dropbox
        panel.window.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); 1")
        time.sleep(0.4)
        keep = next(s for s in panel.sessions if s["id"] == KEEP_ID)["cwd"]
        attrs = ns["file_attrs"]
        print("keep offered", {s["id"][-2:]: s["keep"] for s in panel.state()["sessions"]
                               if s["id"] in (KEEP_ID, SESSIONS[0][0], SESSIONS[3][0])}, flush=True)
        context_menu(panel, SESSIONS[1][0])
        print("menu (drive card)", panel.window.evaluate_js(MENU), flush=True)
        context_menu(panel, KEEP_ID)
        print("menu (Dropbox card)", panel.window.evaluate_js(MENU), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "5-menu.png"))
        shown = []
        panel.show_folder = lambda sid: shown.append(sid)
        print("before", hex(attrs(keep)), hex(attrs(os.path.join(keep, ".git"))), flush=True)
        panel.window.evaluate_js("[...document.querySelectorAll('.pop .item')].find(b => b.textContent === "
                                 "'Keep on This Device').click(); 1")
        time.sleep(1.5)
        print("bubble", panel.window.evaluate_js(BUBBLE), flush=True)
        print("after", hex(attrs(keep)), hex(attrs(os.path.join(keep, ".git"))),
              hex(attrs(os.path.join(keep, "index.html"))), flush=True)
        ist.capture(ns["own_window"](ns["TITLE"]), os.path.join(out, "6-kept.png"))
        time.sleep(5.5)  # it stays: a success with a link is not taken away after 5 s
        print("still there", panel.window.evaluate_js(BUBBLE) != "null", flush=True)
        panel.window.evaluate_js("[...document.querySelectorAll('.say .ub')].find(a => a.textContent === "
                                 "'Show in Explorer').click(); 1")
        time.sleep(0.8)
        print("show_folder asked for", shown, flush=True)
        panel.push()
        time.sleep(2.5)
        context_menu(panel, KEEP_ID)
        print("menu after", panel.window.evaluate_js(MENU), flush=True)

    try:
        ist.run(Args, out, base, act=act, setup=setup)
    finally:
        time.sleep(0.5)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
