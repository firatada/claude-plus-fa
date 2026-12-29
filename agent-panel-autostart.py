# The entry that starts Field Agents at Windows sign-in: one value in the current user's Run key. install.py writes it
# (unless the user turned it off) and the switch in the panel's Settings reads, writes and deletes it; uninstall.py
# removes it. The choice is "autostart" in claude-plus.local.json: on unless it is false.
import json, os, winreg

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"  # under HKEY_CURRENT_USER
NAME = "ClaudePlusFA agent panel"


def command(python, panel):
    """pythonw (no console) beside `python`, running the panel's file."""
    return '"%s" "%s"' % (os.path.join(os.path.dirname(python), "pythonw.exe"), panel)


def is_on(panel):
    """The value is there now and starts that panel file."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            value = winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return False
    return os.path.normcase(panel) in os.path.normcase(str(value))


def write(python, panel):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command(python, panel))


def remove():
    """A value that is not there is fine; any other refusal is raised."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NAME)
    except FileNotFoundError:
        pass


def at_install(python, panel, local):
    """The installer's step (`local`: claude-plus.local.json, only read): the value written unless the user turned it
    off in Settings. Returns the line to print."""
    try:
        with open(local, encoding="utf-8-sig") as f:
            off = json.load(f).get("autostart") is False
    except (OSError, ValueError, AttributeError):
        off = False
    if off:
        return "skip    Field Agents sign-in entry (turned off in Settings)"
    write(python, panel)
    return "ok      Field Agents starts at sign-in (HKCU\\%s\\%s)" % (KEY, NAME)
