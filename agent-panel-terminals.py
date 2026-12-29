# The session terminals Field Agents took off the taskbar, and the one way they all come back.
#
# With Windows Terminal's "minimizeToNotificationArea" off (and always for a classic console window), a minimised
# terminal keeps a taskbar button. The panel takes a minimised session terminal off the taskbar by hiding it
# (hide_off_taskbar() in agent-panel.pyw), as Windows Terminal itself does with that setting on; its card brings it
# back. Every window it hides is written here first (FILE), and restore() shows each one again, minimised, with its
# taskbar button. restore() runs when the panel quits, when it starts (after a crash), from the tray's "Show All
# Terminals", from uninstall.py, and from this file run as a watchdog:
#     pythonw agent-panel-terminals.py <panel pid>
# waits for the panel's process to end, however it ends (quit, crash, killed), then restores them. The panel starts it
# the first time it hides a window.
import ctypes, ctypes.wintypes as wt, json, os, sys

FILE = os.path.join(os.path.expanduser("~"), ".claude", "state", "agent-panel", "hidden-terminals.json")

user32 = ctypes.WinDLL("user32")  # an instance of its own: argtypes set here never clash with the panel's
kernel32 = ctypes.WinDLL("kernel32")
user32.IsWindow.argtypes = user32.IsWindowVisible.argtypes = [wt.HWND]
user32.ShowWindowAsync.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]


def load(path=FILE):
    """[(window, pid)] the panel has hidden and not yet shown again; [] when none or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return [(int(h), int(p)) for h, p in json.load(f).get("windows", [])]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


def save(entries, path=FILE, handover=False):
    """Written whole and swapped in (a watchdog may read it at any moment); no file when nothing is hidden.
    handover: the panel quits for an update and the next panel takes them on (watch(), handed_over())."""
    if not entries:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict({"windows": [[h, p] for h, p in entries]}, **({"handover": True} if handover else {})), f)
    os.replace(tmp, path)


def handed_over(path=FILE):
    """The windows when the record is a hand-over (the panel quit for an update), else None."""
    try:
        with open(path, encoding="utf-8") as f:
            if not json.load(f).get("handover"):
                return None
    except (OSError, ValueError, AttributeError):
        return None
    return load(path)


def owner(hwnd, u=user32):
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def restore(path=FILE, u=user32):
    """Shows every window still hidden that the panel hid, minimised with its taskbar button (SW_SHOWMINNOACTIVE: the
    foreground stays where it is). A window gone, or one whose number now belongs to another process's window, is
    left alone. Returns how many came back; the record is removed either way."""
    back = 0
    for h, pid in load(path):
        if u.IsWindow(h) and owner(h, u) == pid and not u.IsWindowVisible(h):
            u.ShowWindowAsync(h, 7)  # SW_SHOWMINNOACTIVE
            back += 1
    save([], path)
    return back


MUTEX = "Local\\claude-plus-fa-agent-panel"  # the panel's single-instance mutex
HANDOVER_WAIT = 180  # seconds a hand-over waits for the next panel before the windows are shown after all


def panel_up(mutex=MUTEX):
    h = kernel32.OpenMutexW(0x00100000, False, mutex)  # SYNCHRONIZE
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def watch(panel_pid, path=FILE, mutex=MUTEX, wait=HANDOVER_WAIT, up=panel_up, sleep=None):
    """Waits until the panel's process ends, then restore(). A panel already gone: restore() at once. When the record
    is a hand-over (the panel quit for an update), the windows stay hidden while the next panel comes up (it takes
    them on); none within `wait` seconds: restore() after all."""
    h = kernel32.OpenProcess(0x00100000, False, int(panel_pid))  # SYNCHRONIZE
    if h:
        kernel32.WaitForSingleObject(h, 0xFFFFFFFF)  # INFINITE
        kernel32.CloseHandle(h)
    if handed_over(path) is not None:
        import time
        until = time.time() + wait
        while time.time() < until:
            if up(mutex):
                return 0
            (sleep or time.sleep)(0.5)
    return restore(path)


kernel32.OpenMutexW.restype = wt.HANDLE

if __name__ == "__main__":
    watch(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else FILE, sys.argv[3] if len(sys.argv) > 3 else MUTEX)
