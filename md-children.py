# PostToolUse hook on Read: when Claude reads a .md file, tells it which .md files name that file on their first
# line, the Parent line (`Parent: [`plan.md`](../plan.md) — one-line teaser`), so a parent doc that became an index
# is followed to the child its topic needs. The children are looked for in the read file's folder and in each of its
# subfolders, one level down (memory/ beside memory.md, plan/ beside plan.md), from the files on disk at that moment;
# only each file's first line is read, never its body.
#
# Once per file per session: the text added for a file is remembered as a fingerprint in
# ~/.claude/state/context/<session_id>.children.json; a later read of the same file whose list comes out the same says
# nothing, a changed one (a child added, removed or renamed) adds the new list. context-guard.py deletes that file
# after a compaction and a /clear, so the first read afterwards adds the list again.
#
# A file in the scanned folders whose Parent line links to a file that does not exist gets one line saying so.
# Off with "child_files": false in ~/.claude/claude-plus.local.json (the panel's settings view). Never blocks.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
import hashlib, json, os, re, sys, urllib.parse

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".claude", "state", "context")
CONFIG = os.path.join(HOME, ".claude", "claude-plus.local.json")
CAP = 40            # children listed at most; the rest counted
TEASER = 120        # characters of a teaser shown at most
FIRST = 4096        # bytes read from the top of each .md file
MAX_DIRS = 100      # subfolders scanned at most, by name
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "dist", "build", "target", "site-packages"}
HEAD = ("This file has child files. Open only the ones that bear on your topic, and read each one whole; "
        "do not open them all.")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def norm(p):
    return os.path.normcase(os.path.abspath(p))


def is_on():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        return not (isinstance(data, dict) and data.get("child_files") is False)
    except (OSError, ValueError):
        return True


def out_of_bounds(folder):
    """True for a folder never scanned: a drive or share root, the home folder itself, Claude Code's transcripts and
    claude-plus's state, AppData and Windows' own folders. Elsewhere (projects, docs trees, ~/.claude's own docs) it
    scans."""
    f = norm(folder)
    drive, rest = os.path.splitdrive(f)
    if rest.strip("\\/") == "":
        return True
    if f == norm(HOME):
        return True
    skip = [os.path.join(HOME, ".claude", "projects"), os.path.join(HOME, ".claude", "state"),
            os.path.join(HOME, "AppData")]
    skip += [os.environ[k] for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
             if os.environ.get(k)]
    return any(f == norm(s) or f.startswith(norm(s) + os.sep) for s in skip)


def first_line(path):
    try:
        with open(path, "rb") as f:
            head = f.read(FIRST)
    except OSError:
        return ""
    return head.split(b"\n", 1)[0].decode("utf-8", "replace").lstrip("﻿").strip()


def parse(line):
    """(parent link, teaser) from a Parent line, or None. The parent is the last link before " — " (a lineage
    `[a](a.md) › [b](b.md)` names b); the teaser is what follows " — "."""
    if not line.startswith("Parent:"):
        return None
    body = line[len("Parent:"):].strip()
    left, sep, teaser = body.partition(" — ")
    links = LINK.findall(left)
    if not links:
        return None
    return links[-1], teaser.strip()


def target(child, link):
    """The file a Parent link in `child` names, as an absolute path."""
    link = urllib.parse.unquote(link.split("#", 1)[0])
    if re.match(r"^[a-z][a-z0-9+.-]*://", link, re.I) and not link.lower().startswith("file:"):
        return None  # a web link names no file here
    if link.lower().startswith("file:"):
        link = re.sub(r"^file:/*", "", link, flags=re.I)
        return os.path.abspath(link)
    return os.path.abspath(os.path.join(os.path.dirname(child), link))


def md_files(folder):
    """The .md files directly in `folder` and in each of its subfolders (one level), sorted by relative path."""
    found = []
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    except OSError:
        return found
    dirs = []
    for e in entries:
        try:
            if e.is_file() and e.name.lower().endswith(".md"):
                found.append(e.path)
            elif e.is_dir() and not e.name.startswith(".") and e.name.lower() not in SKIP_DIRS:
                dirs.append(e.path)
        except OSError:
            pass
    for d in dirs[:MAX_DIRS]:
        try:
            for e in sorted(os.scandir(d), key=lambda e: e.name.lower()):
                if e.name.lower().endswith(".md") and e.is_file():
                    found.append(e.path)
        except OSError:
            pass
    return found


def cut(text, n=TEASER):
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def report(path):
    """The text to add for a read of `path`, or "" when there is nothing to say."""
    folder = os.path.dirname(os.path.abspath(path))
    me = norm(path)
    children, dangling = [], []
    for child in md_files(folder):
        if norm(child) == me:
            continue
        got = parse(first_line(child))
        if not got:
            continue
        link, teaser = got
        rel = os.path.relpath(child, folder).replace(os.sep, "/")
        t = target(child, link)
        if t is None:
            continue
        if norm(t) == me:
            children.append("- %s%s" % (rel, " — " + cut(teaser) if teaser else ""))
        elif not os.path.exists(t):
            dangling.append("%s names a parent that does not exist: %s" % (rel, link))
    lines = []
    if children:
        lines.append(HEAD)
        lines += children[:CAP]
        if len(children) > CAP:
            lines.append("- and %d more, not listed" % (len(children) - CAP))
    lines += dangling
    return "\n".join(lines)


def seen_file(sid):
    return os.path.join(STATE, re.sub(r"[^\w.-]", "_", sid) + ".children.json")


def remember(sid, key, text):
    """True when `text` is new for `key` in this session (and records it); False when it was added already."""
    if not sid:
        return True
    p = seen_file(sid)
    try:
        with open(p, encoding="utf-8") as f:
            seen = json.load(f)
        if not isinstance(seen, dict):
            seen = {}
    except (OSError, ValueError):
        seen = {}
    mark = hashlib.sha1(text.encode("utf-8")).hexdigest()
    if seen.get(key) == mark:
        return False
    seen[key] = mark
    try:
        os.makedirs(STATE, exist_ok=True)
        tmp = "%s.%d.tmp" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(seen, f)
        os.replace(tmp, p)
    except OSError:
        pass
    return True


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    if not isinstance(data, dict) or data.get("tool_name") != "Read":
        return
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path.lower().endswith(".md"):
        return
    if not os.path.isabs(path):
        path = os.path.join(data.get("cwd") or os.getcwd(), path)
    if not os.path.isfile(path) or out_of_bounds(os.path.dirname(os.path.abspath(path))) or not is_on():
        return
    text = report(path)
    # an empty text is remembered too, so children that come back later are named again
    if not remember(data.get("session_id") or "", norm(path), text) or not text:
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder, never a blocker
    sys.exit(0)
