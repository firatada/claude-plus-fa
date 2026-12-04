# The trust screen for the folders Field Agents opens a session in. Claude Code asks "Do you trust the files in this
# folder?" once per folder and keeps the answer in the user-level config, ~/.claude.json, under
# projects[<folder>].hasTrustDialogAccepted. record() sets that one flag to true for the folder the panel is about to
# start a session in, before its console starts (agent-panel.pyw trust_folder()). Nothing else in the file changes:
# other flags, other projects, their order and the file's formatting stay as they are; a backup is kept beside the file
# the first time; the flag is never set back to false. Why this is recorded, and what is not: memory/settings.md.
import json, os, re, shutil, time

CLAUDE_JSON = os.path.join(os.path.expanduser("~"), ".claude.json")
TRIES = 10  # while Claude Code holds the file (or writes it), this many tries ...
WAIT = 0.2  # ... this many seconds apart
# The fields Claude Code writes into a folder's entry the first time it is used (measured on this PC, 2026-12-04).
NEW_ENTRY = {"allowedTools": [], "disabledMcpjsonServers": [], "enabledMcpjsonServers": [],
             "hasClaudeMdExternalIncludesApproved": False, "hasClaudeMdExternalIncludesWarningShown": False,
             "hasTrustDialogAccepted": True, "mcpContextUris": [], "mcpServers": {}}


def key_of(folder):
    """The key Claude Code files a folder under, as measured in ~/.claude.json: forward slashes, the drive letter upper
    case ("C:/Users/example/apps/alpha"), a UNC folder as "//host/share/..." ("//wsl.localhost/Ubuntu/home/example/x"), no
    trailing slash except a drive root ("C:/"). None when the folder is not an absolute Windows or UNC path."""
    p = str(folder).replace("\\", "/")
    if not (re.match(r"^[A-Za-z]:/", p) or p.startswith("//")):
        return None
    if re.match(r"^[a-z]:", p):
        p = p[0].upper() + p[1:]
    stripped = p.rstrip("/")
    if re.match(r"^[A-Z]:$", stripped):  # a drive root keeps its slash
        return stripped + "/"
    return stripped or None  # "//" alone names no folder


def same(key, folder):
    """Whether an existing config key names the same folder as `folder` (the case of a folder name is ignored, as Windows
    does; a key that names no absolute folder names none)."""
    k = key_of(key)
    return k is not None and k.lower() == folder.lower()


def record(folder, path=None):
    """Sets projects[<folder>].hasTrustDialogAccepted to true in the config file `path` (default ~/.claude.json), unless a
    key naming that folder already says so. Returns "recorded", "already", "skipped" (no absolute Windows or UNC folder),
    "absent" (no config file yet: Claude Code creates it, nothing is written) or "failed: <why>". Never raises."""
    path = path or CLAUDE_JSON
    key = key_of(folder)
    if key is None:
        return "skipped"
    why = "locked"
    tmp = path + ".claude-plus-tmp"
    for _ in range(TRIES):
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            return "absent"
        except OSError as e:
            why = str(e)
            time.sleep(WAIT)
            continue
        try:
            text = raw.decode("utf-8")
            data = json.loads(text)
        except ValueError:  # Claude Code is writing it at this moment
            why = "not valid JSON yet"
            time.sleep(WAIT)
            continue
        projects = data.get("projects") if isinstance(data, dict) else None
        if not isinstance(projects, dict):
            return "failed: no projects object"
        if any(isinstance(v, dict) and v.get("hasTrustDialogAccepted") is True and same(k, key)
               for k, v in projects.items()):
            return "already"
        out = json.dumps(data, indent=2, ensure_ascii=False)
        if out.encode("utf-8") != raw:  # the file is not in the form this writer reproduces: never reformat it
            return "failed: the file's formatting is not Claude Code's"
        entry = projects.get(key)
        if isinstance(entry, dict):
            entry["hasTrustDialogAccepted"] = True
        else:
            projects[key] = dict(NEW_ENTRY)
        out = json.dumps(data, indent=2, ensure_ascii=False)
        try:
            backup = path + ".before-claude-plus-trust"
            if not os.path.exists(backup):
                shutil.copy2(path, backup)
            with open(tmp, "wb") as f:
                f.write(out.encode("utf-8"))
            with open(path, "rb") as f:  # still what was read: Claude Code may have written meanwhile
                if f.read() != raw:
                    why = "changed while writing"
                    time.sleep(WAIT)
                    continue
            os.replace(tmp, path)
            return "recorded"
        except PermissionError as e:  # held by Claude Code: try again
            why = str(e)
            time.sleep(WAIT)
        except OSError as e:
            _drop(tmp)
            return "failed: %s" % e
    _drop(tmp)
    return "failed: %s" % why


def _drop(path):
    try:
        os.remove(path)
    except OSError:
        pass
