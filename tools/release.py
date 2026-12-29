# Makes a release of claude-plus-fa locally: python tools/release.py patch|minor|major
#
# Checks that the working tree is clean (untracked files aside) and that main is where origin/main is, bumps VERSION,
# commits "Release v<x>" with VERSION alone, tags v<x> (annotated), and writes the release notes from the commit
# subjects since the last tag into .git/release-notes-v<x>.md. It pushes nothing and publishes nothing: it prints the
# two commands that do, which the maintainer's assistant runs after its own privacy scan of what is about to go out.
# A release is a GitHub release with that tag; Field Agents offers it to everyone (agent-panel-update.py). A push alone
# is not an update.
#
# Every release also carries one zip, claude-plus-fa-v<x>.zip: what the install needs (every source MANIFEST lists,
# the installers, VERSION, README, LICENSE), cut from the tag's committed files, so nothing untracked or private can
# be in it. GitHub counts the downloads of that file; a fresh install and Field Agents' update take it
# (agent-panel-update.py download()). `python tools/release.py zip v<x>` cuts it for a tag that exists.
#
# And one signature beside it, claude-plus-fa-v<x>.zip.sig (tools/signing.py): made with the release key (or the
# spare: add --spare), then checked by the shipped verifier (agent-panel-update.py read_package()) against the
# PUBLIC_KEYS in this tree and in the last release, as every installed copy will check it. Without a key that opens
# and that both trust, it stops before anything is committed: a release is never made unsigned.
#
# GitHub holds no development history (since v1.15.0). Local `main` keeps it all; GitHub's main is the local branch
# `public`: one commit per release, its tree main's tree at the release, authored under the clone's noreply address,
# its parent the previous release's commit; the first (`--first-clean`, once) has no parent and replaces GitHub's old
# history by a force-push. The tag v<x> sits on that public commit; refs/release-source/v<x> (local only) marks the
# main commit it was made from, so the next notes start there. `python tools/release.py publish v<x> [--notes-file F]`
# pushes `public` and the tag and creates the GitHub release with the zip and its signature, after checking that
# nothing it pushes reaches the old history (old_roots()), that the tree holds no private name or key, and that the
# signature passes. A pre-push hook (install_hook()) refuses any push that reaches the old history, whoever pushes.
import ast, base64, importlib.util, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = os.path.join(ROOT, "VERSION")
PLAIN = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PUBLIC = "public"                         # the local branch that is GitHub's main
SOURCE = "refs/release-source/"           # + v<x>: the main commit a release was made from (never pushed)
NOREPLY = re.compile(r"@users\.noreply\.github\.com$")
KEY_TEXT = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-ant-[a-z]+[0-9]{2}-[A-Za-z0-9_-]{80}|gh[pousr]_[A-Za-z0-9]{30}|"
                      r"github_pat_[A-Za-z0-9_]{30}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{20}|re_[A-Za-z0-9]{24}")
HOOK = """#!/bin/sh
# claude-plus-fa: refuses any push that reaches the development history GitHub no longer holds (tools/release.py).
exec python "$(git rev-parse --show-toplevel)/tools/release.py" guard-push "$@"
"""


def git(*args, check=True, env=None):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, **env) if env else None)
    if check and r.returncode != 0:
        sys.exit("git %s failed: %s" % (" ".join(args), (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def last_tag():
    """The newest release tag v<x.y.z> by version, wherever it sits (GitHub's releases are not on main's line)."""
    tags = [t for t in git("tag", "--list", "v*").split() if PLAIN.match(t[1:])]
    return max(tags, key=lambda t: tuple(int(x) for x in t[1:].split(".")), default="")


def ref(name):
    return git("rev-parse", "--verify", "--quiet", name + "^{commit}", check=False)


def roots(rev):
    return set(git("rev-list", "--max-parents=0", rev).split()) if ref(rev) else set()


def old_roots():
    """The first commits of the development history: main's roots that the public line does not share, plus any
    recorded in .git/info/old-roots at the first clean release."""
    found = roots("main") - roots(PUBLIC)
    try:
        with open(os.path.join(ROOT, ".git", "info", "old-roots"), encoding="utf-8") as f:
            found |= {line.strip() for line in f if line.strip()}
    except OSError:
        pass
    return found


def reaches_old(rev, old=None):
    """Whether `rev`'s ancestry holds a first commit of the development history."""
    return bool(set(git("rev-list", "--max-parents=0", rev).split()) & (old_roots() if old is None else old))


def install_hook():
    """The pre-push guard in .git/hooks, written once (a different hook already there is left and said)."""
    path = os.path.join(ROOT, ".git", "hooks", "pre-push")
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == HOOK:
                return
            print("Note: .git/hooks/pre-push is not claude-plus-fa's guard; left as it is.")
            return
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HOOK)


def guard_push(lines):
    """The pre-push hook's check: each pushed object (lines '<local ref> <sha> <remote ref> <sha>') must not reach
    the development history. Returns the refused refs."""
    old, bad = old_roots(), []
    for line in lines:
        parts = line.split()
        if len(parts) == 4 and set(parts[1]) != {"0"} and reaches_old(parts[1], old):
            bad.append(parts[0])
    return bad


def identity():
    """The clone's name and noreply address, as every published commit carries them; exits on any other address."""
    name, email = git("config", "user.name", check=False), git("config", "user.email", check=False)
    if not name or not NOREPLY.search(email):
        sys.exit("user.email must be the GitHub noreply address (…@users.noreply.github.com), not %r." % email)
    return name, email


def public_commit(tree, parent, version):
    """The release's commit on the public line: `tree`, one parent or none, the noreply identity, no trailers."""
    name, email = identity()
    env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}
    args = ["commit-tree", tree, "-m", "claude-plus-fa v%s" % version] + (["-p", parent] if parent else [])
    return git(*args, env=env)


def scan_tree(rev):
    """Files of `rev` holding a private name (.git/info/private-names.txt) or something shaped like a key: [(file,
    what)]. Exits when the private-name list is missing, since then nothing could be checked."""
    names = os.path.join(ROOT, ".git", "info", "private-names.txt")
    if not os.path.exists(names):
        sys.exit("No .git/info/private-names.txt: the private-name scan cannot run.")
    hits = []
    for args, what in ((["-i", "-f", names], "a private name"), (["-e", KEY_TEXT.pattern], "something shaped like a key")):
        r = subprocess.run(["git", "grep", "-I", "-l", "-E", *args, rev], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8")
        if r.returncode not in (0, 1):
            sys.exit("git grep failed: %s" % r.stderr.strip())
        hits += [(f.split(":", 1)[-1], what) for f in r.stdout.splitlines()]
    with open(names, encoding="utf-8") as f:
        pats = [re.compile(line.strip(), re.I) for line in f if line.strip()]
    meta = git("log", "--format=%an %ae %cn %ce%n%B", rev)
    if any(p.search(meta) for p in pats) or KEY_TEXT.search(meta):
        hits.append(("(commit messages)", "a private name or key"))
    return hits


def bump(version, part):
    """"1.2.3" bumped by "patch", "minor" or "major" (the parts after it back to 0)."""
    m = PLAIN.match(version.strip())
    if not m:
        raise ValueError("VERSION is not x.y.z: %r" % version)
    a, b, c = (int(x) for x in m.groups())
    if part == "major":
        return "%d.0.0" % (a + 1)
    if part == "minor":
        return "%d.%d.0" % (a, b + 1)
    if part == "patch":
        return "%d.%d.%d" % (a, b, c + 1)
    raise ValueError("patch, minor or major, not %r" % part)


def notes(subjects, version, first):
    """The release notes: one line per commit subject since the last release (the release commits themselves left
    out); the first release says only that it is the first."""
    lines = [s for s in subjects if s and not re.match(r"^Release v\d", s)]
    head = "First release with in-app updates." if first else "Changes since the last release:"
    return "%s\n\n%s\n" % (head, "\n".join("- " + s for s in lines)) if lines else head + "\n"


ALWAYS = ("install.py", "install.cmd", "uninstall.py", "uninstall.cmd", "VERSION", "README.md", "LICENSE")


def manifest_sources(text):
    """The repo-side names of MANIFEST in agent-panel-update.py's text, read as data (never run)."""
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "MANIFEST" for t in node.targets):
            return [row[0] for row in ast.literal_eval(node.value)]
    raise ValueError("MANIFEST not found")


def zip_name(version):
    return "claude-plus-fa-v%s.zip" % version


def build_zip(tag, out=None):
    """claude-plus-fa-v<x>.zip for `tag` (what the install needs, from the committed files, in one top folder
    claude-plus-fa-v<x>/) into `out` (default .git/); returns its path."""
    version = tag.lstrip("v")
    sources = manifest_sources(git("show", "%s:agent-panel-update.py" % tag))
    paths = list(dict.fromkeys(list(ALWAYS) + sources))
    path = out or os.path.join(ROOT, ".git", zip_name(version))
    git("archive", "--format=zip", "--prefix=claude-plus-fa-v%s/" % version, "-o", path, tag, "--", *paths)
    return path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def last_keys():
    """PUBLIC_KEYS as the last release's agent-panel-update.py states them (what installed copies trust), read as
    data; None when there is no release yet or it predates signing."""
    last = last_tag()
    if not last:
        return None
    text = git("show", "%s:agent-panel-update.py" % last, check=False)
    for node in ast.parse(text).body if text else ():
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PUBLIC_KEYS" for t in node.targets):
            return ast.literal_eval(node.value)
    return None


def signer(role, signing=None, mod=None, previous=None):
    """The private key for `role` ("release" or "spare"), opened, and trusted by this tree's PUBLIC_KEYS and by the
    last release's (`previous`, when it has any). Exits with what is missing; never prints the key."""
    signing = signing or load("signing", os.path.join(ROOT, "tools", "signing.py"))
    mod = mod or signing.updater()
    path = signing.KEYS[role]
    if not os.path.exists(path):
        sys.exit("No %s key at %s. A release is never made unsigned: restore the key (tools/signing.py restore) "
                 "first." % (role, path))
    try:
        private = signing.load_key(path)
    except (OSError, ValueError) as e:
        sys.exit("The %s key at %s does not open for this Windows user (%s)." % (role, path, e))
    b64 = base64.b64encode(private[:64]).decode()
    if b64 not in [pub for _, pub in mod.PUBLIC_KEYS]:
        sys.exit("The %s key (id %s) is not in agent-panel-update.py's PUBLIC_KEYS." % (role, mod.key_id(private[:64])))
    if previous and b64 not in [pub for _, pub in previous]:
        sys.exit("The %s key (id %s) is not trusted by the last release, so installed copies would refuse this one."
                 % (role, mod.key_id(private[:64])))
    return private


def sign_zip(zipped, version, private, signing=None, mod=None, previous=None):
    """<zip>.sig written beside the zip, then checked by the shipped verifier with this tree's keys and the last
    release's, as installed copies will check it. Returns its path; exits when the check fails."""
    signing = signing or load("signing", os.path.join(ROOT, "tools", "signing.py"))
    mod = mod or signing.updater()
    with open(zipped, "rb") as f:
        data = f.read()
    path = zipped + ".sig"
    with open(path, "wb") as f:
        f.write(signing.sign(private, version, data, mod))
    for keys in (mod.PUBLIC_KEYS, previous):
        if keys:
            try:
                mod.read_package(zipped, path, version, None, keys)
            except mod.Failed as e:
                os.remove(path)
                sys.exit("The signature made does not pass the shipped check: %s (%s)." % (e, e.detail))
    return path


def notes_since(last):
    """The commit subjects on main since the last release: from the main commit it was made from (refs/release-
    source/<last>), or the tag itself when it is on main's line (releases before v1.15.0); none for the first."""
    start = ref(SOURCE + last) if last else ""
    if not start and last and subprocess.run(["git", "merge-base", "--is-ancestor", last, "HEAD"], cwd=ROOT).returncode == 0:
        start = last
    return git("log", "%s..HEAD" % start, "--no-merges", "--format=%s").splitlines() if start else []


def publish(tag, notes_file=None):
    """Pushes `public` to GitHub's main and the tag, then creates the release with the zip and its signature. Before
    anything goes out: the tag is the public line's head, made from refs/release-source/<tag> (the same tree), its zip
    and signature pass the shipped check, nothing pushed reaches the old history, and the tree holds no private name
    or key. The first clean release force-pushes (only over the main GitHub had when it was fetched); every later one
    is a plain fast-forward."""
    version = tag.lstrip("v")
    head, tagged = ref(PUBLIC), ref(tag)
    if not head or head != tagged:
        sys.exit("%s is not the head of the local branch %s; nothing pushed." % (tag, PUBLIC))
    if git("rev-parse", tag + "^{tree}") != git("rev-parse", (SOURCE + tag) + "^{tree}", check=False):
        sys.exit("%s's tree is not the tree of the main commit it was made from; nothing pushed." % tag)
    if reaches_old(head):
        sys.exit("%s reaches the development history GitHub must not get again; nothing pushed." % PUBLIC)
    hits = scan_tree(head)
    if hits:
        sys.exit("Private names or keys in what would go out; nothing pushed:\n" +
                 "\n".join("  %s: %s" % h for h in hits))
    zipped = os.path.join(ROOT, ".git", zip_name(version))
    sig = zipped + ".sig"
    signing = load("signing", os.path.join(ROOT, "tools", "signing.py"))
    mod = signing.updater()
    for keys in (mod.PUBLIC_KEYS, last_keys_before(tag)):
        if keys:
            try:
                mod.read_package(zipped, sig, version, None, keys)
            except (mod.Failed, OSError) as e:
                sys.exit("The zip or its signature does not pass the shipped check (%s); nothing pushed." % e)
    notes_file = notes_file or os.path.join(ROOT, ".git", "release-notes-%s.md" % tag)
    if not os.path.isfile(notes_file):
        sys.exit("No release notes at %s; nothing pushed." % notes_file)
    gh = shutil.which("gh")
    if not gh:
        sys.exit("gh (GitHub's command line) is not on PATH; nothing pushed.")
    git("fetch", "origin")
    remote = ref("origin/main")
    first = not remote or subprocess.run(["git", "merge-base", "--is-ancestor", remote, head], cwd=ROOT).returncode
    if first and git("rev-list", "--count", head) != "1":
        sys.exit("GitHub's main is not on the public line, and %s is not one clean commit; nothing pushed." % PUBLIC)
    lease = ["--force-with-lease=refs/heads/main:%s" % remote] if first and remote else []
    git("push", *lease, "origin", "%s:refs/heads/main" % head)
    git("push", "origin", "refs/tags/%s" % tag)
    if first:
        git("branch", "--set-upstream-to=origin/main", PUBLIC, check=False)
        git("branch", "--unset-upstream", "main", check=False)
    r = subprocess.run([gh, "release", "create", tag, "--verify-tag", "--title", tag, "--notes-file", notes_file,
                        zipped, sig], cwd=ROOT)
    if r.returncode:
        sys.exit("The push went through but the release was not created: run the gh line again.")
    print("Published %s: GitHub's main is %s (%s)." % (tag, head[:12], "one clean commit" if first else "a fast-forward"))


def last_keys_before(tag):
    """PUBLIC_KEYS of the newest release older than `tag` (what copies trust before it); None when none has keys."""
    want = tuple(int(x) for x in tag[1:].split("."))
    older = [t for t in git("tag", "--list", "v*").split() if PLAIN.match(t[1:])
             and tuple(int(x) for x in t[1:].split(".")) < want]
    if not older:
        return None
    last = max(older, key=lambda t: tuple(int(x) for x in t[1:].split(".")))
    text = git("show", "%s:agent-panel-update.py" % last, check=False)
    for node in ast.parse(text).body if text else ():
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PUBLIC_KEYS" for t in node.targets):
            return ast.literal_eval(node.value)
    return None


def main(argv):
    if len(argv) >= 2 and argv[1] == "guard-push":  # the pre-push hook (remote, URL): refs on standard input
        bad = guard_push(sys.stdin.read().splitlines())
        if bad:
            sys.exit("Refused: %s reaches the development history GitHub no longer holds (tools/release.py). "
                     "Releases go out with: python tools/release.py publish v<x>" % ", ".join(bad))
        return
    if len(argv) >= 3 and argv[1] == "publish":
        rest = argv[3:]
        notes_file = rest[1] if len(rest) == 2 and rest[0] == "--notes-file" else None
        if rest and not notes_file:
            sys.exit("usage: python tools/release.py publish v<x> [--notes-file <file>]")
        install_hook()
        return publish(argv[2], notes_file)
    role = "spare" if "--spare" in argv else "release"
    first_clean = "--first-clean" in argv
    argv = [a for a in argv if a not in ("--spare", "--first-clean")]
    if len(argv) == 3 and argv[1] == "zip":
        private = signer(role, previous=last_keys())
        zipped = build_zip(argv[2])
        sig = sign_zip(zipped, argv[2].lstrip("v"), private, previous=last_keys())
        print("%s\n%s\nTo attach both: gh release upload %s \"%s\" \"%s\"" % (zipped, sig, argv[2], zipped, sig))
        return
    if len(argv) != 2 or argv[1] not in ("patch", "minor", "major"):
        sys.exit("usage: python tools/release.py patch|minor|major [--spare] [--first-clean] | zip v<x> [--spare] | "
                 "publish v<x> [--notes-file <file>]")
    previous = last_keys()
    private = signer(role, previous=previous)  # before anything changes: no key, no release
    if git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("The working tree has uncommitted changes; commit or stash them first.")
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main":
        sys.exit("Releases are made from main.")
    identity()
    install_hook()
    git("fetch", "origin")
    if first_clean:
        if ref(PUBLIC):
            sys.exit("--first-clean is for the first clean release only: the branch %s exists already." % PUBLIC)
    elif not ref(PUBLIC):
        sys.exit("No local branch %s (GitHub's main). The first clean release is made with --first-clean." % PUBLIC)
    elif ref(PUBLIC) != ref("origin/main"):
        sys.exit("%s is not where GitHub's main is (origin/main): publish or fetch first." % PUBLIC)
    with open(VERSION, encoding="utf-8") as f:
        old = f.read().strip()
    new = bump(old, argv[1])
    tag = "v" + new
    if git("tag", "--list", tag):
        sys.exit("The tag %s exists already." % tag)
    last = last_tag()
    # the first release lists no history (every commit since the start would be hundreds of lines)
    subjects = notes_since(last)
    text = notes(subjects, new, not last)
    if first_clean:  # the history GitHub drops: its first commits recorded, so the guard knows them for good
        with open(os.path.join(ROOT, ".git", "info", "old-roots"), "a", encoding="utf-8", newline="\n") as f:
            f.write("".join(r + "\n" for r in sorted(roots("main") | roots("origin/main"))))
    with open(VERSION, "w", encoding="utf-8", newline="\n") as f:
        f.write(new + "\n")
    git("add", "VERSION")
    git("commit", "-m", "Release %s" % tag)
    made = public_commit(git("rev-parse", "HEAD^{tree}"), None if first_clean else ref(PUBLIC), new)
    if reaches_old(made):
        sys.exit("The public commit would reach the old history; stopped (main has the release commit, no tag).")
    git("update-ref", "refs/heads/" + PUBLIC, made)
    git("update-ref", SOURCE + tag, "HEAD")
    git("tag", "-a", tag, "-m", "Release %s" % tag, made)
    path = os.path.join(ROOT, ".git", "release-notes-%s.md" % tag)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    zipped = build_zip(tag)
    sig = sign_zip(zipped, new, private, previous=previous)
    print("Committed and tagged %s (was v%s). Notes: %s\nZip: %s\nSignature (%s key): %s\n" % (
        tag, old, path, zipped, role, sig))
    print(text)
    print("To publish (it checks the old history, private names, keys and the signature first):")
    print("  python tools/release.py publish %s [--notes-file <file>]" % tag)


if __name__ == "__main__":
    main(sys.argv)
