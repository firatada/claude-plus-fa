# Trial: the clean publishing path (tools/release.py) and the update path, end to end, on throwaway copies only.
#   python tools/release-clean-trial.py [--notes-file F]
# Nothing reaches GitHub and nothing is installed for the account:
#   - "GitHub" is a bare repository in a claude-plus-test- folder, holding what GitHub holds now (origin/main and the
#     tags v1.0.0 to v1.14.0, fetched from this repo), and gh is a stand-in (a gh.bat first on PATH) that records each
#     call, keeps a release's files in a folder that serves as GitHub's release downloads, and deletes a release with
#     its tag in the bare repository;
#   - the releases are made in a clone of this repo (its full history, the same user.name and noreply user.email, a
#     copy of .git/info/private-names.txt), signed with the real release key, which stays where it is;
#   - a v1.14.0 copy's updater (its own agent-panel-update.py, from the tag) downloads v1.15.0 from a local HTTP
#     server standing in for GitHub, checks and unpacks it, and its updater runs in a claude-plus-test- home; the
#     release's install.py is replaced after the check by a stand-in that copies the MANIFEST into that home and says
#     the new panel started (the real one writes the Run key, the desktop icon and pip packages for the account);
#   - the v1.15.0 copy that update installed then takes a signed v1.15.1 and refuses it unsigned and altered.
# Checks, in order: the first clean release (one commit, no parent, the main tree, the noreply identity, the tag on it,
# the old roots recorded, the pre-push guard), pushes of the old history refused, publish (force-push over the old
# main only), the old releases deleted, a later release as a fast-forward on the clean line, a forged public line
# refused, the update from v1.14.0 to v1.15.0, the v1.15.0 copy's signature checks. The folder is deleted at the end.
import functools, http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NOTES = sys.argv[sys.argv.index("--notes-file") + 1] if "--notes-file" in sys.argv else None
T = tempfile.mkdtemp(prefix="claude-plus-test-release-")
ORIGIN, WORK, BIN, SERVER = (os.path.join(T, n) for n in ("origin.git", "work", "bin", "server"))
FAILS = []


def run(args, cwd=None, ok=True, env=None, stdin=None):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, input=stdin)
    if ok and r.returncode:
        raise SystemExit("%s failed (%d):\n%s%s" % (" ".join(args), r.returncode, r.stdout[-3000:], r.stderr[-3000:]))
    return r


def git(*args, cwd=WORK, ok=True, env=None):
    return run(["git", *args], cwd=cwd, ok=ok, env=env)


def out(*args, cwd=WORK):
    return git(*args, cwd=cwd).stdout.strip()


def check(what, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + what + ("" if cond else "  " + str(detail)[:600]))
    if not cond:
        FAILS.append(what)


GH_STUB = r'''import json, os, shutil, subprocess, sys
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[1:]
with open(os.path.join(T, "gh-calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\n")
origin = os.path.join(T, "origin.git")
if args[:2] == ["release", "create"]:
    tag = args[2]
    if subprocess.run(["git", "--git-dir", origin, "rev-parse", "--verify", "--quiet", "refs/tags/" + tag]).returncode:
        sys.exit("tag %s is not on the remote (--verify-tag)" % tag)
    files = [a for a in args[3:] if os.path.isfile(a) and not a.endswith(".md")]
    dest = os.path.join(T, "server", tag)
    os.makedirs(dest, exist_ok=True)
    for a in files:
        shutil.copy2(a, dest)
    print("https://github.com/firatada/claude-plus-fa/releases/tag/" + tag)
elif args[:2] == ["release", "delete"]:
    tag = args[2]
    shutil.rmtree(os.path.join(T, "server", tag), ignore_errors=True)
    if "--cleanup-tag" in args:
        subprocess.run(["git", "--git-dir", origin, "tag", "-d", tag], capture_output=True)
else:
    sys.exit("stand-in gh: not handled: %r" % args)
'''


def setup():
    os.makedirs(BIN)
    os.makedirs(SERVER)
    with open(os.path.join(BIN, "gh_stub.py"), "w", encoding="utf-8") as f:
        f.write(GH_STUB)
    with open(os.path.join(BIN, "gh.bat"), "w", encoding="utf-8") as f:
        f.write('@"%s" "%%~dp0gh_stub.py" %%*\r\n' % sys.executable)
    git("init", "-q", "--bare", ORIGIN, cwd=T)
    # what GitHub holds now: main as it was last pushed, and every release tag
    git("--git-dir", ORIGIN, "fetch", "-q", ROOT, "refs/remotes/origin/main:refs/heads/main",
        "refs/tags/v*:refs/tags/v*", cwd=T)
    git("clone", "-q", "--no-local", ROOT, WORK, cwd=T)
    git("remote", "set-url", "origin", ORIGIN)
    git("fetch", "-q", "--prune", "origin")
    for key in ("user.name", "user.email", "core.autocrlf"):
        git("config", key, out("config", key, cwd=ROOT))
    shutil.copy2(os.path.join(ROOT, ".git", "info", "private-names.txt"), os.path.join(WORK, ".git", "info"))
    for rel in ("tools/release.py", "tools/release-clean-trial.py"):  # the code under test, when not committed yet
        with open(os.path.join(ROOT, rel), "rb") as f:
            new = f.read()
        dst = os.path.join(WORK, rel)
        old = open(dst, "rb").read() if os.path.exists(dst) else b""
        if new.replace(b"\r\n", b"\n") != old.replace(b"\r\n", b"\n"):
            with open(dst, "wb") as f:
                f.write(new)
            git("add", rel)
    if out("diff", "--cached", "--name-only"):
        git("commit", "-q", "-m", "Trial: the release tools under test")
    check("the stand-in GitHub holds the old main and the tags up to v1.14.0",
          out("--git-dir", ORIGIN, "rev-parse", "main", cwd=T) == out("rev-parse", "origin/main", cwd=ROOT)
          and "v1.14.0" in out("--git-dir", ORIGIN, "tag", cwd=T).split())


ENV = None


def release(*args):
    return run([sys.executable, os.path.join(WORK, "tools", "release.py"), *args], cwd=WORK, ok=False, env=ENV)


def first_clean():
    old_root = out("rev-list", "--max-parents=0", "main")
    r = release("minor", "--first-clean")
    check("release.py minor --first-clean runs", r.returncode == 0, r.stdout + r.stderr)
    print(r.stdout[-1500:])
    head = out("rev-parse", "public")
    check("public is one commit with no parent", out("rev-list", "--count", "public") == "1"
          and out("rev-list", "--parents", "-n1", "public") == head)
    check("its tree is main's tree", out("rev-parse", "public^{tree}") == out("rev-parse", "main^{tree}"))
    ident = out("log", "-1", "--format=%an <%ae>|%cn <%ce>|%s", "public")
    me = "%s <%s>" % (out("config", "user.name"), out("config", "user.email"))
    check("author and committer are the noreply identity, the message plain",
          ident == "%s|%s|claude-plus-fa v1.15.0" % (me, me) and "noreply.github.com" in me, ident)
    check("VERSION is 1.15.0 on main and in the public tree",
          out("show", "main:VERSION") == "1.15.0" and out("show", "public:VERSION") == "1.15.0")
    check("the tag v1.15.0 is on the public commit", out("rev-parse", "v1.15.0^{commit}") == head)
    check("refs/release-source/v1.15.0 marks main's release commit",
          out("rev-parse", "refs/release-source/v1.15.0") == out("rev-parse", "main"))
    with open(os.path.join(WORK, ".git", "info", "old-roots"), encoding="utf-8") as f:
        check("the old root is recorded", old_root in f.read().split())
    check("the pre-push guard is installed", os.path.exists(os.path.join(WORK, ".git", "hooks", "pre-push")))
    z = os.path.join(WORK, ".git", "claude-plus-fa-v1.15.0.zip")
    names = run([sys.executable, "-c", "import sys,zipfile;print('\\n'.join(zipfile.ZipFile(sys.argv[1]).namelist()))",
                 z]).stdout.split("\n")
    check("the zip carries LICENSE and no server/, tools/, memory/ or knowledge-tree/",
          "claude-plus-fa-v1.15.0/LICENSE" in names and not any(
              n.split("/")[1] in ("server", "tools", "memory", "knowledge-tree", "trials.md") for n in names if "/" in n))
    check("the public tree holds no knowledge-tree/", "knowledge-tree" not in out("ls-tree", "--name-only", "public"))


def guards():
    for target in ("main", "main:refs/heads/other"):
        r = git("push", "origin", target, ok=False)
        check("git push origin %s is refused by the guard" % target,
              r.returncode != 0 and "Refused" in r.stderr, r.stderr[-400:])
    check("the stand-in GitHub's main is unchanged",
          out("--git-dir", ORIGIN, "rev-parse", "main", cwd=T) == out("rev-parse", "origin/main", cwd=ROOT))


def publish(tag, first):
    before = out("--git-dir", ORIGIN, "rev-parse", "main", cwd=T)
    args = ["publish", tag] + (["--notes-file", NOTES] if NOTES and tag == "v1.15.0" else [])
    r = release(*args)
    check("release.py publish %s runs" % tag, r.returncode == 0, r.stdout + r.stderr)
    head = out("rev-parse", "public")
    check("%s: GitHub's main is the public head" % tag, out("--git-dir", ORIGIN, "rev-parse", "main", cwd=T) == head)
    check("%s: the tag on GitHub is that commit" % tag,
          out("--git-dir", ORIGIN, "rev-parse", tag + "^{commit}", cwd=T) == head)
    check("%s: GitHub's main holds %s" % (tag, "one commit" if first else "the clean line"),
          out("--git-dir", ORIGIN, "rev-list", "--count", "main", cwd=T) == ("1" if first else "2"))
    check("%s: was %s" % (tag, "a force-push" if first else "a fast-forward"),
          (subprocess.run(["git", "--git-dir", ORIGIN, "merge-base", "--is-ancestor", before, "main"]).returncode == 0)
          != first)
    files = sorted(os.listdir(os.path.join(SERVER, tag)))
    check("%s: the release has the zip and its signature" % tag,
          files == ["claude-plus-fa-%s.zip" % tag, "claude-plus-fa-%s.zip.sig" % tag], files)
    with open(os.path.join(T, "gh-calls.jsonl"), encoding="utf-8") as f:
        call = [json.loads(l) for l in f][-1]
    check("%s: gh release create with --verify-tag, the title and the notes" % tag,
          call[:3] == ["release", "create", tag] and "--verify-tag" in call and "--notes-file" in call, call)
    if first:
        check("main has no upstream now, public follows origin/main",
              git("rev-parse", "--abbrev-ref", "main@{upstream}", ok=False).returncode != 0
              and out("rev-parse", "--abbrev-ref", "public@{upstream}") == "origin/main")


def delete_old():
    old = [t for t in out("--git-dir", ORIGIN, "tag", cwd=T).split() if t != "v1.15.0" and t.startswith("v1.")]
    check("22 old tags on the stand-in GitHub", len(old) == 22, old)
    for t in old:
        run([os.path.join(BIN, "gh.bat"), "release", "delete", t, "--cleanup-tag", "--yes"], env=ENV, cwd=WORK)
    reach = set(out("--git-dir", ORIGIN, "rev-list", "--all", cwd=T).split())
    with open(os.path.join(WORK, ".git", "info", "old-roots"), encoding="utf-8") as f:
        roots = set(f.read().split())
    check("after the deletions nothing on GitHub reaches the old history", not (reach & roots) and len(reach) == 1,
          len(reach))
    for target in (["v1.14.0"], ["--tags"]):  # the old tags, once GitHub no longer has them
        r = git("push", "origin", *target, ok=False)
        check("git push origin %s is refused by the guard" % " ".join(target),
              r.returncode != 0 and "Refused" in r.stderr, r.stderr[-400:])
    check("still nothing on GitHub reaches the old history",
          not (set(out("--git-dir", ORIGIN, "rev-list", "--all", cwd=T).split()) & roots))


def later_release():
    with open(os.path.join(WORK, "trials.md"), "a", encoding="utf-8", newline="") as f:
        f.write("\r\n")
    git("commit", "-q", "-am", "A later change")
    r = release("patch", "--first-clean")
    check("--first-clean is refused once the public line exists", r.returncode != 0 and "exists already" in r.stderr)
    r = release("patch")
    check("release.py patch runs on the clean line", r.returncode == 0, r.stdout + r.stderr)
    check("its notes hold only what came after v1.15.0",
          "- A later change" in r.stdout and "Release v" not in r.stdout.split("Changes since the last release:")[-1]
          and r.stdout.count("\n- ") == 1, r.stdout[-800:])
    check("v1.15.1's parent is the v1.15.0 commit",
          out("rev-parse", "public^") == out("rev-parse", "v1.15.0^{commit}"))
    check("the public line still starts at the clean commit",
          out("rev-list", "--max-parents=0", "public") == out("rev-parse", "v1.15.0^{commit}"))


def forged():
    keep = out("rev-parse", "public")
    git("update-ref", "refs/heads/public", "main")
    git("tag", "v9.9.9", "main")
    git("update-ref", "refs/release-source/v9.9.9", "main")
    r = release("publish", "v9.9.9")
    check("publish refuses a public line that reaches the old history",
          r.returncode != 0 and "development history" in r.stderr, r.stderr[-400:])
    git("update-ref", "refs/heads/public", keep)
    git("tag", "-d", "v9.9.9")
    git("update-ref", "-d", "refs/release-source/v9.9.9")


# ----- the update path -----
class Server(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def standin_opener(port):
    """GitHub's release downloads answered by the local server; the answer says it came from GitHub (geturl), as the
    redirect-free asset URL would."""
    prefix = "https://github.com/firatada/claude-plus-fa/releases/download/"

    def open_(req, timeout=None):
        url = req.full_url
        if not url.startswith(prefix):
            raise AssertionError("not a release download: " + url)
        r = urllib.request.urlopen("http://127.0.0.1:%d/%s" % (port, url[len(prefix):]), timeout=timeout)
        r.geturl = lambda: url
        return r
    return open_


STAND_IN_INSTALL = r'''# release-clean-trial.py's stand-in installer: the test home only, never the account.
import importlib.util, json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
job = json.load(open(os.path.join(HERE, "standin.json"), encoding="utf-8"))
if "claude-plus-test-" not in job["home"]:
    sys.exit("not a test home")
spec = importlib.util.spec_from_file_location("u", os.path.join(HERE, "agent-panel-update.py"))
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)
for src, dest, kind in u.MANIFEST:
    s, d = os.path.join(HERE, src), os.path.join(job["home"], dest)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    if os.path.isdir(s):
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(s, d)
    else:
        shutil.copy2(s, d)
print("installed", len(u.MANIFEST))
sys.exit(0 if u.say_started(job["work"], open(os.path.join(HERE, "VERSION")).read().strip()) else 3)
'''


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def update_path():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server, directory=SERVER))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = standin_opener(srv.server_address[1])
    try:
        home = os.path.join(T, "claude-plus-test-home")
        old = os.path.join(T, "v1.14.0")
        os.makedirs(old)
        git("archive", "--format=tar", "-o", os.path.join(T, "v114.tar"), "v1.14.0", cwd=ROOT)
        run(["tar", "-xf", os.path.join(T, "v114.tar"), "-C", old])
        U14 = load("u114", os.path.join(old, "agent-panel-update.py"))
        for src, dest, kind in U14.MANIFEST:  # v1.14.0 as installed
            s, d = os.path.join(old, src), os.path.join(home, dest)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copytree(s, d) if os.path.isdir(s) else shutil.copy2(s, d)
        with open(os.path.join(home, ".claude", "agent-panel.pyw"), "w") as f:  # a rollback starts nothing real
            f.write("open(__file__ + '.started', 'w').close()\n")
        work = os.path.join(home, ".claude", "state", "agent-panel", "updates")
        os.makedirs(work)
        zp = os.path.join(work, "v1.15.0.zip")
        check("v1.14.0's download takes the release zip from the stand-in server",
              U14.download("1.15.0", zp, opener=opener) == "asset")
        tree = U14.verify(zp, "1.15.0", os.path.join(work, "v1.15.0"))
        check("v1.14.0's check accepts it", os.path.isfile(os.path.join(tree, "install.py")))
        with open(os.path.join(tree, "install.py"), "w", encoding="utf-8") as f:
            f.write(STAND_IN_INSTALL)
        job = {"home": home, "tree": tree, "version": "1.15.0", "from": "1.14.0", "python": sys.executable,
               "work": work, "mutex": "Local\\claude-plus-test-release-trial", "unpacked": os.path.dirname(tree),
               "quit_event": "Local\\claude-plus-test-release-trial-quit", "zip": zp}
        with open(os.path.join(tree, "standin.json"), "w", encoding="utf-8") as f:
            json.dump(job, f)
        with open(os.path.join(work, "job.json"), "w", encoding="utf-8") as f:
            json.dump(job, f)
        shutil.copy2(os.path.join(old, "agent-panel-update.py"), os.path.join(work, "run-update.py"))
        run([sys.executable, os.path.join(work, "run-update.py"), "run", os.path.join(work, "job.json")], ok=False)
        prog = json.load(open(os.path.join(work, "progress.json"), encoding="utf-8"))
        with open(os.path.join(home, ".claude", "claude-plus-fa.version"), encoding="utf-8") as f:
            ver = f.read().strip()
        check("the v1.14.0 updater ends with v1.15.0 installed",
              prog.get("phase") == "done" and ver == "1.15.0", (prog, ver))
        check("no rollback started the old panel",
              not os.path.exists(os.path.join(home, ".claude", "agent-panel.pyw.started")))
        U15 = load("u150", os.path.join(home, ".claude", "agent-panel-update.py"))
        check("the installed copy is v1.15.0's updater, with the signing keys", len(U15.PUBLIC_KEYS) == 2)

        z = os.path.join(T, "dl", "v1.15.1.zip")
        U15.download("1.15.1", z, opener=opener)
        data, info = U15.read_package(z, z + ".sig", "1.15.1", "1.15.0")
        t2 = U15.verify(data, "1.15.1", os.path.join(T, "dl", "x"))
        check("the v1.15.0 copy accepts the signed v1.15.1 (%s)" % info["key"], os.path.isfile(os.path.join(t2, "VERSION")))

        sig = os.path.join(SERVER, "v1.15.1", "claude-plus-fa-v1.15.1.zip.sig")
        os.rename(sig, sig + ".away")
        try:
            U15.download("1.15.1", os.path.join(T, "dl2", "v1.15.1.zip"), opener=opener)
            check("the v1.15.0 copy refuses v1.15.1 unsigned", False, "downloaded")
        except U15.Failed as e:
            check("the v1.15.0 copy refuses v1.15.1 unsigned (%s), the zip not fetched" % e,
                  str(e) == U15.NOT_SIGNED and not os.path.exists(os.path.join(T, "dl2", "v1.15.1.zip")))
        os.rename(sig + ".away", sig)
        with open(z, "ab") as f:
            f.write(b"x")
        try:
            U15.read_package(z, z + ".sig", "1.15.1", "1.15.0")
            check("the v1.15.0 copy refuses an altered v1.15.1", False, "accepted")
        except U15.Failed as e:
            check("the v1.15.0 copy refuses an altered v1.15.1 (%s)" % e, str(e) == U15.NOT_MATCHING)
    finally:
        srv.shutdown()


def main():
    global ENV
    # the stand-in gh first on PATH; were the real gh ever reached, it would find no GitHub and no sign-in
    ENV = dict(os.environ, PATH=BIN + os.pathsep + os.environ["PATH"], GH_HOST="claude-plus-test.invalid",
               GH_TOKEN="invalid", GH_CONFIG_DIR=os.path.join(T, "gh-config"))
    try:
        setup()
        first_clean()
        guards()
        publish("v1.15.0", True)
        delete_old()
        later_release()
        forged()
        publish("v1.15.1", False)
        update_path()
    finally:
        def writable(func, p, _):
            os.chmod(p, 0o700)
            func(p)
        shutil.rmtree(T, onerror=writable)
    print("\n%d failed: %s" % (len(FAILS), FAILS) if FAILS else "\nall passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
