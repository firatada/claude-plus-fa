# claude-plus-fa's in-app update: Field Agents' "Update available" line and what its Update button does.
#
# Loaded by agent-panel.pyw (load_updates()) for the version, the check, the download and the checks on it. Copied
# into the update's work folder and run there on its own, it is the updater, the one process that outlives the panel:
#     pythonw run-update.py run <job.json>
# It copies the installed files aside, runs the new release's install.py the way install.cmd does (which stops the
# panel and starts the new one), waits for the new panel to say it has started, and puts the copied files back and
# starts the old panel again when the install or that start fails. install.py also reads MANIFEST from this file, so
# the list of what is installed where lives here once.
#
#   on Update (the panel):
#       while a dictation take is in progress: wait, and say so
#       download the tag's archive from github.com/firatada/claude-plus-fa (every redirect checked)
#       verify it: a zip, one top folder, no path outside it, the expected files, VERSION = the release's version
#       save what the user has open (restore.json), start the updater, keep showing its progress
#   the updater:
#       copy aside every installed file the old or the new MANIFEST names, and settings.json
#       run the new install.py (it stops the panel; the panel saves its state again as it quits)
#       if it failed: stop any panel, put the copies back, start the old panel; record the failure
#       wait for the new panel to record "started"; if it never does: the same as a failure
#       else delete the copies; record "done"
#   the new panel, at start: records "started", restores restore.json, shows "Updated to v<x>."
import ast, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, zipfile

REPO = "firatada/claude-plus-fa"
LATEST_URL = "https://api.github.com/repos/%s/releases/latest" % REPO
ARCHIVE_URL = "https://github.com/%s/archive/refs/tags/v%%s.zip" % REPO  # the tag's source archive (the fallback)
# the zip tools/release.py attaches to each release: the download GitHub counts
ASSET_URL = "https://github.com/%s/releases/download/v%%s/claude-plus-fa-v%%s.zip" % REPO
# where a download may go: GitHub's archive URL redirects to codeload, a release file's to GitHub's asset hosts;
# nothing else is followed
HOSTS = {"github.com": "/%s/" % REPO, "codeload.github.com": "/%s/" % REPO,
         "release-assets.githubusercontent.com": "/github-production-release-asset",
         "objects.githubusercontent.com": "/github-production-release-asset"}
AGENT = "claude-plus-fa"           # the User-Agent GitHub asks for: the app's name, nothing about the user
CHECK_EVERY = 3600                 # a check once an hour (1 of GitHub's 60 unauthenticated asks an hour per address)...
CHECK_MIN = 3600                   # ...and never more often, the check at start included
LATER = 24 * 3600                  # Later hides the release it was pressed on for a day; a newer one shows at once
NET_WAIT = 20                      # seconds a request to GitHub may take
ZIP_MAX = 100 * 1024 * 1024        # a download larger than this is not a release of this repo
UNZIP_MAX = 400 * 1024 * 1024      # nor is one that unpacks larger
INSTALL_WAIT = 600                 # seconds install.py may run (it installs Python packages)
START_WAIT = 90                    # seconds the new panel gets to record that it has started
DONE_SHOWN = 10                    # seconds "Updated to v<x>." stays in the line
CURRENT_SHOWN = 5                  # seconds "Already on v<x>." stays in the line (show_own_releases)
CHECKING_SHOWN = 0.8               # seconds "Checking for updates…" stays at least, so a quick answer is seen as one
KEEP_OLD = 24 * 3600               # leftovers of an update (download, copies) older than this are deleted at start
# the files a release's tree must hold, besides VERSION
EXPECTED = ("install.py", "install.cmd", "uninstall.py", "agent-panel.pyw", "agent-panel.html",
            "agent-panel-update.py", "VERSION")
VERSION_FILE = "claude-plus-fa.version"  # the installed copy of the repo's VERSION, beside agent-panel.pyw

# Every file the installer puts in place: (source in the repo, destination under the user's home, when). "early" is
# copied first (hooks, status line, glm.cmd); "panel" once the panel has been stopped; a folder is replaced whole;
# "skill" is a skill folder whose files are written one by one, a copy the user changed kept (install.py put_skills()).
# install.py reads this list; the updater reads it from both the installed and the new release's copy (as data).
MANIFEST = (
    ("glm.cmd", ".local/bin/glm.cmd", "early"),
    ("cp-worker.cmd", ".local/bin/cp-worker.cmd", "early"),  # the worker command, for cmd and PowerShell
    ("cp-worker", ".local/bin/cp-worker", "early"),          # the same for Git Bash
    ("cp-opus-lead.cmd", ".local/bin/cp-opus-lead.cmd", "early"),  # Opus lead's mark (cp-worker.py --opus-lead)
    ("cp-opus-lead", ".local/bin/cp-opus-lead", "early"),          # the same for Git Bash
    ("cp-worker.py", ".claude/hooks/cp-worker.py", "early"),
    ("glm-fallback.py", ".claude/hooks/glm-fallback.py", "early"),
    ("context-guard.py", ".claude/hooks/context-guard.py", "early"),
    ("prompt-recall.py", ".claude/hooks/prompt-recall.py", "early"),
    ("quote-reply.py", ".claude/hooks/quote-reply.py", "early"),
    ("drive-pause.py", ".claude/hooks/drive-pause.py", "early"),
    ("memory-budget.py", ".claude/hooks/memory-budget.py", "early"),
    ("md-children.py", ".claude/hooks/md-children.py", "early"),
    ("hidden-windows.py", ".claude/hooks/hidden-windows.py", "early"),
    ("statusline.py", ".claude/statusline.py", "early"),
    ("agent-panel.pyw", ".claude/agent-panel.pyw", "panel"),
    ("agent-panel.html", ".claude/agent-panel.html", "panel"),
    ("agent-alert.html", ".claude/agent-alert.html", "panel"),
    ("agent-shots.html", ".claude/agent-shots.html", "panel"),
    ("agent-column.html", ".claude/agent-column.html", "panel"),
    ("agent-panel-shots.py", ".claude/agent-panel-shots.py", "panel"),
    ("agent-reply.html", ".claude/agent-reply.html", "panel"),
    ("agent-reply.py", ".claude/agent-reply.py", "panel"),
    ("agent-panel-paste.py", ".claude/agent-panel-paste.py", "panel"),
    ("agent-panel-terminals.py", ".claude/agent-panel-terminals.py", "panel"),
    ("agent-panel-trust.py", ".claude/agent-panel-trust.py", "panel"),
    ("agent-panel-autostart.py", ".claude/agent-panel-autostart.py", "panel"),  # the sign-in entry
    ("agent-voice-host.py", ".claude/agent-voice-host.py", "panel"),
    ("agent-panel-update.py", ".claude/agent-panel-update.py", "panel"),
    ("agent-panel-limits.py", ".claude/agent-panel-limits.py", "panel"),  # Claude Code's size limits, watched
    # the first-run sign-up: all of it behind "signup_screen" in claude-plus.local.json, false
    # unless set; shipped because the code must be there for whoever turns it on, never turned on by a release
    ("agent-panel-signup.py", ".claude/agent-panel-signup.py", "panel"),
    ("agent-panel-signup-texts.json", ".claude/agent-panel-signup-texts.json", "panel"),
    ("agent-signup.html", ".claude/agent-signup.html", "panel"),
    # Report a Bug: the form, the report and the page script every claude-plus window carries; the bug inbox (the
    # maintainer's side) is shipped too but loads only where "bug_inbox" is in claude-plus.local.json
    ("agent-panel-report.py", ".claude/agent-panel-report.py", "panel"),
    ("agent-report.html", ".claude/agent-report.html", "panel"),
    ("agent-acts.js", ".claude/agent-acts.js", "panel"),
    ("agent-panel-bugs.py", ".claude/agent-panel-bugs.py", "panel"),
    ("paste_warning.py", ".claude/paste_warning.py", "panel"),
    ("copy_on_select.py", ".claude/copy_on_select.py", "panel"),  # paste_warning.py's reader of the settings file
    ("VERSION", ".claude/claude-plus-fa.version", "panel"),  # VERSION_FILE: written out, the list is read as data
    ("mascot", ".claude/agent-panel-mascot", "panel"),
    # the skills behind the commands that come with claude-plus: install.py put_skills() writes each file unless the
    # user changed the installed copy (then it is kept)
    ("skills/save-context-fa", ".claude/skills/save-context-fa", "skill"),
    ("skills/opus-lead-fa", ".claude/skills/opus-lead-fa", "skill"),
)


class Failed(Exception):
    """A step of the update that did not work; str() is what the line says failed, in the user's words."""


# ----- versions -----
SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")


def parse_version(s):
    """"1.2.3", "v1.2.3" or "1.2.3-rc.1" as a key that sorts as semantic versioning does (a pre-release before its
    release; its dot parts numerically when numbers, numbers before words); None when it is not such a version."""
    m = SEMVER.match(str(s or "").strip())
    if not m:
        return None
    pre = m.group(4)
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")) if pre else ()
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, parts)


def newer(a, b):
    """True when version a is later than version b; False when either is not a version."""
    ka, kb = parse_version(a), parse_version(b)
    return bool(ka and kb and ka > kb)


def plain(s):
    """A version as the line shows it: "1.2.3" (no leading v)."""
    m = SEMVER.match(str(s or "").strip())
    return str(s).strip().lstrip("v") if m else None


def installed_version(folder):
    """The version of the copy that runs from `folder`: its VERSION (a repo) or the installed copy of it; None."""
    for name in ("VERSION", VERSION_FILE):
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                v = f.read().strip()
        except OSError:
            continue
        return plain(v)
    return None


# ----- the check -----
def release_of(data):
    """GitHub's latest-release answer as {version, notes, url}; None for anything else (not an object, a draft or
    pre-release, a tag that is not a version)."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    v = plain(tag) if isinstance(tag, str) else None
    if not v or parse_version(v)[3] == 0:
        return None
    notes = data.get("body") if isinstance(data.get("body"), str) else ""
    url = data.get("html_url") if isinstance(data.get("html_url"), str) else ""
    if not url.startswith("https://github.com/%s/" % REPO):
        url = "https://github.com/%s/releases/tag/v%s" % (REPO, v)
    return {"version": v, "notes": notes.strip()[:20000], "url": url}


def check_due(now, checked, started):
    """Whether to ask GitHub now: never within CHECK_MIN of the last ask (a failed one counts); the first look since
    the panel started asks once that has passed; after that once every CHECK_EVERY (an hour)."""
    if checked and now - checked < CHECK_MIN:
        return False
    if not started:
        return True
    return not checked or now - checked >= CHECK_EVERY


def fetch_latest(opener=None):
    """GitHub's latest release of this repo (release_of()), or None when it has none (404). Sends no token and nothing
    about the user: a GET with the app's name as User-Agent. Raises on any other failure."""
    req = urllib.request.Request(LATEST_URL, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=NET_WAIT) as r:
            return release_of(json.loads(r.read(2 * 1024 * 1024).decode("utf-8")))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def check_failure(e):
    """What a failed ask (fetch_latest()) says in the About line, after "Could not check: "."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return "GitHub refused, too many checks from this network. Try again in an hour"
        return "GitHub answered with error %s" % e.code
    if isinstance(e, TimeoutError) or "timed out" in str(e):
        return "GitHub did not answer within %d seconds" % NET_WAIT
    if isinstance(e, OSError):
        return "GitHub could not be reached. Check the internet connection"
    return "GitHub's answer could not be read"


def offered(latest, installed, state, own=False):
    """Whether the line offers release `latest`: it is newer than the installed copy; with own (the maintainer's
    "show_own_releases") also when it is newer than the release last dismissed (updates.json "seen"), or none was,
    even when the installed copy already is that version or newer."""
    if newer(latest, installed):
        return True
    seen = state.get("seen") if isinstance(state, dict) else None
    return bool(own and plain(latest) and (not plain(seen) or newer(latest, seen)))


def later_on(state, now, version):
    """Whether Later still hides the line offering `version`: pressed on that release (updates.json "later_version")
    within LATER. A newer release, or a "later" an older copy wrote without its version, hides nothing."""
    try:
        return bool(plain(version)) and plain(state.get("later_version")) == plain(version) \
            and now < float(state.get("later") or 0)
    except (TypeError, ValueError):
        return False


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else (default if default is not None else {})
    except (OSError, ValueError):
        return default if default is not None else {}


def save_json(path, value):
    """Written whole and swapped in: another process (the updater, the new panel) may read it at any moment."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=1)
    for i in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 39:
                raise
            time.sleep(0.005)


# ----- the download -----
class OnlyGitHub(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to this repo on github.com or codeload.github.com, over https."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise Failed("GitHub sent the download somewhere else (%s)" % urllib.parse.urlsplit(newurl).netloc)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def allowed(url):
    u = urllib.parse.urlsplit(url)
    want = HOSTS.get((u.hostname or "").lower())
    return u.scheme == "https" and want is not None and u.path.startswith(want) and u.port in (None, 443)


def archive_url(version):
    v = plain(version)
    if not v:
        raise Failed("%r is not a version" % version)
    return ARCHIVE_URL % v


def asset_url(version):
    v = plain(version)
    if not v:
        raise Failed("%r is not a version" % version)
    return ASSET_URL % (v, v)


def download(version, dest, progress=None, opener=None, source=None):
    """The release into `dest`: its attached zip (counted by GitHub as a download), and when that is missing or does
    not come, the tag's source archive; `source` "asset" or "archive" tries that one alone. Returns which one it was.
    Only from this repo on GitHub. Raises Failed with what went wrong (the archive's, when both were tried)."""
    if source != "archive":
        try:
            fetch(asset_url(version), dest, progress, opener)
            return "asset"
        except Failed:
            if source == "asset":
                raise
    fetch(archive_url(version), dest, progress, opener)
    return "archive"


def fetch(url, dest, progress=None, opener=None):
    """One download of `url` into `dest`, read in pieces (progress(bytes) after each). Raises Failed."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    open_ = opener or urllib.request.build_opener(OnlyGitHub()).open
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    got = 0
    try:
        with open_(req, timeout=NET_WAIT) as r, open(dest + ".part", "wb") as f:
            final = r.geturl() if hasattr(r, "geturl") else url
            if not allowed(final):
                raise Failed("GitHub sent the download somewhere else (%s)" % urllib.parse.urlsplit(final).netloc)
            while True:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                if got > ZIP_MAX:
                    raise Failed("the download is larger than %d MB" % (ZIP_MAX // (1024 * 1024)))
                f.write(chunk)
                if progress:
                    progress(got)
    except Failed:
        _drop(dest + ".part")
        raise
    except urllib.error.HTTPError as e:
        _drop(dest + ".part")
        raise Failed("GitHub answered %d" % e.code)
    except (urllib.error.URLError, OSError) as e:
        _drop(dest + ".part")
        raise Failed("no connection to GitHub (%s)" % getattr(e, "reason", e))
    os.replace(dest + ".part", dest)
    return dest


def _drop(path):
    try:
        os.remove(path)
    except OSError:
        pass


def verify(path, version, into):
    """The download checked and unpacked into `into` (made empty first): a zip whose every entry lies inside one top
    folder (no absolute path, drive or ".."), no larger than UNZIP_MAX unpacked, holding EXPECTED, whose VERSION says
    `version`. Returns the unpacked tree's folder. Raises Failed with what was wrong."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise Failed("the download is not a zip file")
    with z:
        names = [i.filename for i in z.infolist()]
        for n in names:
            p = n.replace("\\", "/")
            if p.startswith("/") or ":" in p or ".." in p.split("/"):
                raise Failed("the download holds a path outside its folder (%s)" % n)
        tops = {n.replace("\\", "/").split("/", 1)[0] for n in names}
        if len(tops) != 1 or not names:
            raise Failed("the download does not hold one release folder")
        top = tops.pop()
        if sum(i.file_size for i in z.infolist()) > UNZIP_MAX:
            raise Failed("the download unpacks larger than %d MB" % (UNZIP_MAX // (1024 * 1024)))
        have = {n.replace("\\", "/") for n in names}
        missing = [e for e in EXPECTED if "%s/%s" % (top, e) not in have]
        if missing:
            raise Failed("the download lacks %s" % ", ".join(missing))
        said = plain(z.read("%s/VERSION" % top).decode("utf-8", "replace").strip())
        if said != plain(version):
            raise Failed("the download says it is v%s, not v%s" % (said, plain(version)))
        if os.path.exists(into):
            rmtree(into)
        os.makedirs(into)
        z.extractall(into)
    tree = os.path.join(into, top)
    if not os.path.isfile(os.path.join(tree, "install.py")):
        raise Failed("the unpacked release has no install.py")
    return tree


def _writable(func, p, _):
    try:
        os.chmod(p, 0o666)
        func(p)
    except OSError:
        pass


def rmtree(path):
    """A folder deleted whole, read-only parts too (as install.py's remove_tree())."""
    shutil.rmtree(path, **({"onexc": _writable} if sys.version_info >= (3, 12) else {"onerror": _writable}))


# ----- the updater: copies aside, install, rollback -----
def manifest_of(tree):
    """MANIFEST as a release's own agent-panel-update.py states it, read as data (never run); None when not found."""
    try:
        with open(os.path.join(tree, "agent-panel-update.py"), encoding="utf-8") as f:
            mod = ast.parse(f.read())
        for node in mod.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "MANIFEST" for t in node.targets):
                v = ast.literal_eval(node.value)
                return [tuple(e) for e in v if isinstance(e, (tuple, list)) and len(e) >= 2]
    except (OSError, SyntaxError, ValueError):
        pass
    return None


def destinations(*manifests):
    """Every destination (relative to home) the manifests name, each once, in order."""
    out = []
    for m in manifests:
        for e in m or ():
            d = str(e[1]).replace("\\", "/")
            if d and not d.startswith("/") and ".." not in d.split("/") and ":" not in d and d not in out:
                out.append(d)
    return out


def backup(home, rels, dest):
    """Copies each installed file or folder named in rels (relative to home) into dest, plus settings.json; returns
    the record of what existed, so a rollback also deletes what the install added."""
    if os.path.exists(dest):
        rmtree(dest)
    os.makedirs(dest)
    had = []
    for rel in list(rels) + [".claude/settings.json"]:
        src = os.path.join(home, *rel.split("/"))
        to = os.path.join(dest, *rel.split("/"))
        if os.path.isdir(src):
            shutil.copytree(src, to)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(src, to)
        else:
            continue
        had.append(rel)
    rec = {"rels": list(rels) + [".claude/settings.json"], "had": had}
    save_json(os.path.join(dest, "backup.json"), rec)
    return rec


def rollback(home, dest, rec=None):
    """Puts the copies back: each file or folder that existed is restored as it was, each the install added is
    deleted. Returns the paths it could not put back."""
    rec = rec or load_json(os.path.join(dest, "backup.json"))
    left = []
    for rel in rec.get("rels", []):
        live = os.path.join(home, *rel.split("/"))
        saved = os.path.join(dest, *rel.split("/"))
        try:
            if os.path.isdir(live) and not os.path.islink(live):
                rmtree(live)
            elif os.path.exists(live):
                os.remove(live)
            if rel in rec.get("had", []):
                if os.path.isdir(saved):
                    shutil.copytree(saved, live)
                else:
                    os.makedirs(os.path.dirname(live), exist_ok=True)
                    shutil.copy2(saved, live)
        except OSError:
            left.append(rel)
    return left


def clean_env():
    """The environment without the markers of a Claude session (as install.py starts the panel)."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}


def run_install(tree, python, log, wait=INSTALL_WAIT):
    """`python install.py` in the release's folder, as install.cmd runs it (no window, no input); its output to log.
    (True, "") or (False, what failed)."""
    try:
        with open(log, "w", encoding="utf-8", errors="replace") as out:
            r = subprocess.run([python, os.path.join(tree, "install.py")], cwd=tree, stdin=subprocess.DEVNULL,
                               stdout=out, stderr=subprocess.STDOUT, env=clean_env(), timeout=wait,
                               creationflags=0x08000000)  # CREATE_NO_WINDOW
    except subprocess.TimeoutExpired:
        return False, "its installer did not finish within %d minutes" % (wait // 60)
    except OSError as e:
        return False, "its installer could not start (%s)" % e
    if r.returncode == 0:
        return True, ""
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            last = [l.strip() for l in f if l.strip()][-1:]
    except OSError:
        last = []
    return False, "its installer stopped with an error" + (" (%s)" % last[0][-160:] if last else "")


class Progress:
    """progress.json in the update's folder: {phase, version, from, error, step, at, pid}. Phases: backup, install,
    starting (written here), started (by the new panel), done, failed."""

    def __init__(self, path, job):
        self.path, self.job = path, job

    def set(self, phase, **more):
        v = {"phase": phase, "version": self.job["version"], "from": self.job.get("from"), "at": time.time(),
             "pid": os.getpid()}
        v.update(more)
        save_json(self.path, v)

    def read(self):
        return load_json(self.path)


def mutex_alive(name):
    """Whether a process holds the named mutex (the panel's single-instance mutex)."""
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
    if h:
        k.CloseHandle(h)
        return True
    return False


def mark_handover(home):
    """The session terminals the panel took off the taskbar stay hidden while one panel hands over to the next: the
    record says so, and the watchdog then waits for the next panel instead of showing them (agent-panel-terminals.py)."""
    path = os.path.join(home, ".claude", "state", "agent-panel", "hidden-terminals.json")
    rec = load_json(path, None)
    if rec and rec.get("windows"):
        rec["handover"] = True
        try:
            save_json(path, rec)
        except OSError:
            pass


def stop_panel(job):
    """The running panel asked to quit (its quit event), then any copy left forced to end, as install.py does."""
    import ctypes
    k = ctypes.windll.kernel32
    mark_handover(job["home"])
    h = k.OpenEventW(0x0002, False, job.get("quit_event") or "Local\\claude-plus-fa-agent-panel-quit")
    if h:
        k.SetEvent(h)
        k.CloseHandle(h)
        for _ in range(60):
            if not mutex_alive(job.get("mutex") or "Local\\claude-plus-fa-agent-panel"):
                break
            time.sleep(0.1)
    panel = os.path.join(job["home"], ".claude", "agent-panel.pyw")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
                    "Where-Object { $_.CommandLine -like ('*' + $env:CPFA_PANEL + '*') } | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                   env=dict(os.environ, CPFA_PANEL=panel), capture_output=True, creationflags=0x08000000)


def start_panel(job):
    """The installed panel started as install.py starts it: pythonw, detached, without a Claude session's markers."""
    pythonw = os.path.join(os.path.dirname(job["python"]), "pythonw.exe")
    panel = os.path.join(job["home"], ".claude", "agent-panel.pyw")
    subprocess.Popen([pythonw if os.path.exists(pythonw) else job["python"], panel], creationflags=0x00000008,
                     env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


def run(job, install=run_install, stop=stop_panel, start=start_panel, wait=START_WAIT, sleep=time.sleep,
        clock=time.time):
    """The updater's whole run (see the top of this file); True when the new version runs. job: {home, tree, version,
    from, python, work, mutex, quit_event}. The other arguments stand in for the real steps in tests."""
    work = job["work"]
    prog = Progress(os.path.join(work, "progress.json"), job)
    copies = os.path.join(work, "previous-v%s" % job.get("from"))
    restore = os.path.join(job["home"], ".claude", "state", "agent-panel", "restore.json")
    kept_restore = os.path.join(work, "restore.json")
    log = os.path.join(work, "install.log")

    def back(step, what):
        """The install or the start failed: the old version back as it was, the user's restore state with it (a panel
        stopped now writes it afresh as it quits; one the new panel already used is put back from the copy)."""
        try:
            stop(job)
        except Exception:
            pass
        left = rollback(job["home"], copies)
        if os.path.exists(kept_restore) and not os.path.exists(restore):
            try:
                shutil.copy2(kept_restore, restore)
            except OSError:
                pass
        if left:
            what += "; %d installed files could not be put back (copies in %s)" % (len(left), copies)
        prog.set("failed", step=step, error=what)
        try:
            start(job)
        except Exception:
            pass
        return False

    try:
        prog.set("backup")
        _drop(os.path.join(work, "started.json"))
        if os.path.exists(restore):
            shutil.copy2(restore, kept_restore)
        backup(job["home"], destinations(MANIFEST, manifest_of(job["tree"])), copies)
    except Exception as e:
        prog.set("failed", step="backup", error="could not copy the installed files aside (%s)" % e)
        return False
    prog.set("install")
    ok, what = install(job["tree"], job["python"], log)
    if not ok:
        return back("install", what)
    prog.set("starting")
    until = clock() + wait
    while not started(work, job["version"]):
        if clock() > until:
            return back("start", "the new version did not start within %d s" % wait)
        sleep(0.5)
    rmtree(copies)
    for p in (job.get("unpacked"), job.get("zip"), kept_restore):
        try:
            if p and os.path.isdir(p):
                rmtree(p)
            elif p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
    prog.set("done")
    return True


def started(work, version):
    """Whether the new panel has said it runs (started.json, written by the panel as it comes up after an update)."""
    return plain(load_json(os.path.join(work, "started.json")).get("version")) == plain(version)


def say_started(work, version):
    """The new panel, coming up while an update to its own version is being installed: says it runs (started()).
    True when it did, so it shows "Updated to v<x>."."""
    p = load_json(os.path.join(work, "progress.json"))
    if p.get("phase") not in ("install", "starting") or plain(p.get("version")) != plain(version):
        return False
    save_json(os.path.join(work, "started.json"), {"version": plain(version), "pid": os.getpid(), "at": time.time()})
    return True


def sweep(work, now=None, keep=KEEP_OLD):
    """Leftovers of an earlier update (downloads, unpacked trees, copies) older than `keep` are deleted; the record
    (progress.json) and anything newer stay."""
    now = now or time.time()
    try:
        names = os.listdir(work)
    except OSError:
        return
    for n in names:
        p = os.path.join(work, n)
        if n == "progress.json":
            continue
        try:
            if now - os.path.getmtime(p) < keep:
                continue
            rmtree(p) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "run":
    with open(sys.argv[2], encoding="utf-8") as f:
        run(json.load(f))
