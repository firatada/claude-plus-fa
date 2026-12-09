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
import ast, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = os.path.join(ROOT, "VERSION")
PLAIN = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        sys.exit("git %s failed: %s" % (" ".join(args), (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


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


def main(argv):
    if len(argv) == 3 and argv[1] == "zip":
        print(build_zip(argv[2]))
        return
    if len(argv) != 2 or argv[1] not in ("patch", "minor", "major"):
        sys.exit("usage: python tools/release.py patch|minor|major | zip v<x>")
    if git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("The working tree has uncommitted changes; commit or stash them first.")
    if git("rev-parse", "--abbrev-ref", "HEAD") != "main":
        sys.exit("Releases are made from main.")
    git("fetch", "origin")
    if git("rev-parse", "main") != git("rev-parse", "origin/main"):
        sys.exit("main is not where origin/main is: push main first (after its privacy scan), or pull.")
    with open(VERSION, encoding="utf-8") as f:
        old = f.read().strip()
    new = bump(old, argv[1])
    tag = "v" + new
    if git("tag", "--list", tag):
        sys.exit("The tag %s exists already." % tag)
    last = git("describe", "--tags", "--abbrev=0", "--match", "v*", check=False)
    # the first release lists no history (every commit since the start would be hundreds of lines)
    subjects = git("log", "%s..HEAD" % last, "--no-merges", "--format=%s").splitlines() if last else []
    text = notes(subjects, new, not last)
    with open(VERSION, "w", encoding="utf-8", newline="\n") as f:
        f.write(new + "\n")
    git("add", "VERSION")
    git("commit", "-m", "Release %s" % tag)
    git("tag", "-a", tag, "-m", "Release %s" % tag)
    path = os.path.join(ROOT, ".git", "release-notes-%s.md" % tag)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    zipped = build_zip(tag)
    print("Committed and tagged %s (was v%s). Notes: %s\nZip: %s\n" % (tag, old, path, zipped))
    print(text)
    print("To publish, after the privacy scan of what goes out:")
    print("  git push origin main %s" % tag)
    print('  gh release create %s --title %s --notes-file "%s" "%s"' % (tag, tag, path, zipped))


if __name__ == "__main__":
    main(sys.argv)
