# Windows Terminal's warning before a long paste: turned off once by claude-plus, then the person's own choice.
#
# Send to Session (the reply window) pastes long answers into a session's terminal, and Windows Terminal stops every
# paste over 5 KiB with "You are about to paste text that is longer than 5 KiB" until a button is pressed. The setting
# behind it is the root member "warning.largePaste" of Windows Terminal's settings.json ("largePasteWarning" before
# Windows Terminal renamed it, still read); absent, the warning is on.
#
#   install.py, and the panel at every start:
#       for each Windows Terminal settings file not in the record:
#           the warning already off -> recorded, not written
#           else -> backup beside it (once), the warning set off, recorded
#   the panel's Settings row:
#       shows the warning on when any settings file has it on (read from the files each time the view opens)
#       a switch writes the value to every settings file, and records each one, so no later start sets it again
#   uninstall: nothing; the person's choice stays as it is, and so does the record
#
# A file in the record is never set by claude-plus again: a warning the person turns back on, in this panel or in
# Windows Terminal's own Settings, stays on. The file is JSON with comments: only the one member is edited, as text,
# by copy_on_select.py's reader (loaded from this file's own folder), so comments, order and layout stay.
import importlib.util, json, os, shutil, time

KEYS = ("warning.largePaste", "largePasteWarning")  # the name now first; the older name, still read, second
STATE = os.path.join(os.path.expanduser("~"), ".claude", "state", "large-paste.json")
BACKUP = ".before-claude-plus-paste"  # the file as it was before claude-plus first changed this setting, next to it


def _cos():
    """copy_on_select.py from this file's own folder (the repo, or ~/.claude where both are installed)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "copy_on_select.py")
    spec = importlib.util.spec_from_file_location("copy_on_select_for_paste", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _cos()


def files():
    """Every Windows Terminal settings file on this machine (copy_on_select.files())."""
    return C.files()


def warns(text):
    """True when Windows Terminal warns before a long paste with this settings text: the current name wins over the
    older one, and the warning is on unless the value is false."""
    for key in KEYS:
        v = C.value(text, key)
        if v is not None:
            return v != "false"
    return True


def set_warn(text, on):
    """The text with the warning on or off: every name the file already has is set, or the current name is added."""
    lit = "true" if on else "false"
    present = [k for k in KEYS if C.value(text, k) is not None]
    for key in present or KEYS[:1]:
        text = C.set_member(text, key, lit)
    return text


def load(state=STATE):
    return C.load(state)


def _note(record, path, before, changed, by, state):
    record[os.path.normcase(os.path.abspath(path))] = {"path": path, "before": before, "changed": changed, "by": by,
                                                      "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    C.save(record, state)


def _write(path, text, new):
    if new == text:
        return
    if not os.path.exists(path + BACKUP):
        shutil.copy2(path, path + BACKUP)
    C.write(path, new)


def apply_default(paths=None, state=STATE):
    """The one-time default: the warning off in every settings file not in the record. Returns the lines to print
    (install.py) or log (the panel)."""
    record, lines = load(state), []
    for path in files() if paths is None else paths:
        if os.path.normcase(os.path.abspath(path)) in record:
            continue  # set up once already, or changed by the person since: left as they have it
        try:
            text = C.read(path)
            before = warns(text)
            if not before:
                _note(record, path, False, False, "default", state)
                lines.append("ok      long-paste warning: already off in %s" % path)
                continue
            new = set_warn(text, False)
            if warns(new):
                raise ValueError("the edit did not take")
            _write(path, text, new)
        except (OSError, ValueError, UnicodeError) as e:
            lines.append("SKIPPED long-paste warning in %s: %s" % (path, e))
            continue
        _note(record, path, True, True, "default", state)
        lines.append("ok      long-paste warning turned off in %s (once; turn it on in Field Agents' Settings or in "
                     "Windows Terminal and it stays on)" % path)
    return lines


def status(paths=None):
    """What the Settings row shows: {"files": settings files found, "on": the warning on in any file read (None when
    none could be read), "bad": [(path, reason)] for the files that could not be read}."""
    found = files() if paths is None else paths
    read, bad = [], []
    for path in found:
        try:
            read.append(warns(C.read(path)))
        except (OSError, ValueError, UnicodeError) as e:
            bad.append((path, str(e)))
    return {"files": len(found), "on": any(read) if read else None, "bad": bad}


def choose(on, paths=None, state=STATE):
    """The person's choice from the Settings row, written to every settings file and recorded, so the one-time default
    never sets it again. Returns [(path, reason)] for the files that could not be written."""
    record, failed = load(state), []
    for path in files() if paths is None else paths:
        try:
            text = C.read(path)
            before = warns(text)
            new = text if before == on else set_warn(text, on)  # already so: the file is not touched
            if warns(new) != on:
                raise ValueError("the edit did not take")
            _write(path, text, new)
        except (OSError, ValueError, UnicodeError) as e:
            failed.append((path, str(e)))
            continue
        _note(record, path, before, before != on, "you", state)
    return failed


if __name__ == "__main__":  # python paste_warning.py: what the files hold now, nothing written
    print(json.dumps(status(), indent=2))
