"""The local servers Field Agents lists (agent-panel.pyw loads this file): every TCP port listening where localhost
reaches it (127.x, ::1, and 0.0.0.0 or :: which include them) owned by a process of the user who runs the panel,
with how long each has gone without a connection or any work, and Close for one of them. Windows services, system
processes, other users' processes, Claude Code's open sessions and the panel's own processes are left out.

Read from GetExtendedTcpTable (no PowerShell, about a millisecond) and the process's own records: its user (token),
start (GetProcessTimes), CPU time, image, command line and working folder (its PEB). A port a WSL distro serves shows
on Windows as wslrelay.exe; what runs behind it is read inside the distro (ss, /proc), only while such a port exists.

Nothing here closes anything by itself, and nothing is ever closed by name: close() ends one process, found again by
its port, its process id and its start time, and the processes it started. memory/servers.md has the rules."""
import ctypes, ctypes.wintypes as wt, os, re, socket, subprocess, threading, time

kernel32, advapi32, ntdll, iphlpapi = ctypes.windll.kernel32, ctypes.windll.advapi32, ctypes.windll.ntdll, ctypes.windll.iphlpapi
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.GetCurrentProcess.restype = wt.HANDLE
advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]

IDLE_AFTER = 15 * 60       # no connection and (almost) no CPU for this long: Idle (the default of Settings ->
                           # Mark a Server Idle After, "servers_idle_minutes"; the panel passes the one in force)
IDLE_MIN, IDLE_MAX = 5, 240  # the minutes that setting accepts: one sample a minute makes less than 5 unreliable
CPU_SHARE = 0.005          # "almost nothing": CPU time under 0.5 % of the time between two samples
CPU_FLOOR = 0.05           # ... and never under 50 ms, whatever the gap
MAX_GAP = 150              # samples further apart than this break the evidence (the sampler takes one a minute)
WSL_EVERY = 15             # what runs inside WSL is read at most this often (seconds)
CREATE_NO_WINDOW = 0x08000000
LISTEN, ESTABLISHED = 2, 5


class Refused(Exception):
    """The list of listening ports could not be read; the words say why."""


# ----- the TCP table -----
def _table(family):
    size = wt.DWORD(0)
    iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, family, 5, 0)  # TCP_TABLE_OWNER_PID_ALL
    for _ in range(4):
        buf = ctypes.create_string_buffer(size.value + 4096)
        size = wt.DWORD(len(buf))
        rc = iphlpapi.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, 5, 0)
        if rc == 0:
            return buf
        if rc != 122:  # ERROR_INSUFFICIENT_BUFFER: the table grew, ask again
            raise Refused("Windows refused the list of listening ports (error %d)." % rc)
    raise Refused("The list of listening ports kept changing while it was read.")


def tcp_rows():
    """[(state, local address, local port, remote address, remote port, pid)] for IPv4 and IPv6."""
    out = []
    buf = _table(socket.AF_INET)
    n = ctypes.c_uint32.from_buffer(buf).value
    for i in range(n):
        st, la, lp, ra, rp, pid = (ctypes.c_uint32 * 6).from_buffer(buf, 4 + i * 24)
        out.append((st, socket.inet_ntoa(la.to_bytes(4, "little")), socket.ntohs(lp & 0xFFFF),
                    socket.inet_ntoa(ra.to_bytes(4, "little")), socket.ntohs(rp & 0xFFFF), pid))
    buf = _table(socket.AF_INET6)
    n = ctypes.c_uint32.from_buffer(buf).value
    for i in range(n):
        o = 4 + i * 56  # local addr 16, scope 4, port 4, remote addr 16, scope 4, port 4, state 4, pid 4
        raw = buf.raw[o:o + 56]
        la, lp, ra, rp = raw[0:16], int.from_bytes(raw[20:24], "little"), raw[24:40], int.from_bytes(raw[44:48], "little")
        st, pid = int.from_bytes(raw[48:52], "little"), int.from_bytes(raw[52:56], "little")
        out.append((st, socket.inet_ntop(socket.AF_INET6, la), socket.ntohs(lp & 0xFFFF),
                    socket.inet_ntop(socket.AF_INET6, ra), socket.ntohs(rp & 0xFFFF), pid))
    return out


def local(addr):
    """localhost reaches a socket bound here."""
    return addr in ("0.0.0.0", "::", "::1") or addr.startswith("127.")


# ----- processes -----
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def procs():
    """{pid: (parent pid, exe name)} from one Toolhelp snapshot."""
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)
    out = {}
    if not snap or snap == wt.HANDLE(-1).value:
        return out
    e = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    more = kernel32.Process32FirstW(snap, ctypes.byref(e))
    while more:
        out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
        more = kernel32.Process32NextW(snap, ctypes.byref(e))
    kernel32.CloseHandle(snap)
    return out


def _times(pid):
    """(creation FILETIME as an int, CPU seconds) or (None, None)."""
    h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None, None
    t = [wt.FILETIME() for _ in range(4)]
    ok = kernel32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    kernel32.CloseHandle(h)
    if not ok:
        return None, None
    v = [x.dwHighDateTime << 32 | x.dwLowDateTime for x in t]
    return v[0], (v[2] + v[3]) / 1e7


def born(pid):
    return _times(pid)[0]


def epoch(ft):
    return ft / 1e7 - 11644473600 if ft else None


class _TOKEN_USER(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wt.DWORD)]


def _sid_of(h_token):
    n = wt.DWORD(0)
    advapi32.GetTokenInformation(h_token, 1, None, 0, ctypes.byref(n))  # TokenUser
    if not n.value:
        return None
    buf = ctypes.create_string_buffer(n.value)
    if not advapi32.GetTokenInformation(h_token, 1, buf, n, ctypes.byref(n)):
        return None
    s = ctypes.c_wchar_p()
    if not advapi32.ConvertSidToStringSidW(ctypes.c_void_p(_TOKEN_USER.from_buffer(buf).Sid), ctypes.byref(s)):
        return None
    out = s.value
    kernel32.LocalFree(s)
    return out


def user_of(pid):
    """The process's user as a SID string, None when it cannot be read (a service, a system or another user's
    process: those are left out)."""
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return None
    tok = wt.HANDLE()
    try:
        if not advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):  # TOKEN_QUERY
            return None
        try:
            return _sid_of(tok)
        finally:
            kernel32.CloseHandle(tok)
    finally:
        kernel32.CloseHandle(h)


def me():
    tok = wt.HANDLE()
    advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(tok))
    try:
        return _sid_of(tok)
    finally:
        kernel32.CloseHandle(tok)


def image_of(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        kernel32.CloseHandle(h)


class _US(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_void_p)]


def command_line(pid):
    h = kernel32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ""
    try:
        n = wt.ULONG(0)
        ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, None, 0, ctypes.byref(n))
        if not n.value or n.value > 1 << 20:
            return ""
        buf = ctypes.create_string_buffer(n.value)
        if ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, buf, n, ctypes.byref(n)) != 0:
            return ""
        us = _US.from_buffer(buf)
        return ctypes.wstring_at(us.Buffer, us.Length // 2) if us.Buffer else ""
    finally:
        kernel32.CloseHandle(h)


def _read(h, addr, size):
    buf, got = ctypes.create_string_buffer(size), ctypes.c_size_t(0)
    if not kernel32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)) or got.value != size:
        return None
    return buf.raw


def cwd_of(pid):
    """The process's working folder from its PEB (64-bit only), "" when it cannot be read."""
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return ""
    h = kernel32.OpenProcess(0x0400 | 0x0010, False, int(pid))  # QUERY_INFORMATION | VM_READ
    if not h:
        return ""
    try:
        pbi = (ctypes.c_void_p * 6)()
        if ntdll.NtQueryInformationProcess(wt.HANDLE(h), 0, pbi, ctypes.sizeof(pbi), None) != 0 or not pbi[1]:
            return ""
        p = _read(h, pbi[1] + 0x20, 8)  # PEB.ProcessParameters
        if not p:
            return ""
        us = _read(h, int.from_bytes(p, "little") + 0x38, 16)  # CurrentDirectory.DosPath
        if not us:
            return ""
        n, at = int.from_bytes(us[0:2], "little"), int.from_bytes(us[8:16], "little")
        if not n or n > 4096 or not at:
            return ""
        raw = _read(h, at, n)
        return raw.decode("utf-16-le", "replace").rstrip("\\/") if raw else ""
    finally:
        kernel32.CloseHandle(h)


def _norm(p):
    return os.path.normcase(os.path.normpath(p)) if p else ""


def _skip_dirs():
    """Folders that name no project: the home itself, Windows, and where programs are installed."""
    env = os.environ
    return [d for d in (env.get("WINDIR"), env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("ProgramData"),
                        os.path.join(env.get("LOCALAPPDATA", ""), "Programs") if env.get("LOCALAPPDATA") else "",
                        os.path.join(env.get("APPDATA", ""), "npm") if env.get("APPDATA") else "") if d]


def project_of(cwd, cmd, exe=""):
    """(name, folder) of the project a server serves: its working folder, else the folder of the first file its
    command line names (the part before node_modules when it runs a package's script); (None, None) when neither
    names one (a drive root, the home, Windows, an installed program's folder)."""
    home, skip = _norm(os.path.expanduser("~")), [_norm(d) for d in _skip_dirs()]
    if exe:
        skip.append(_norm(os.path.dirname(exe)))
    cands = [cwd] if cwd else []
    for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd or "")[1:]:
        arg = (a or b).strip()
        if re.match(r"^[A-Za-z]:[\\/]", arg) and os.path.isfile(arg):
            cands.append(os.path.dirname(arg))
            break
    for c in cands:
        c = os.path.normpath(c)
        m = re.search(r"[\\/]node_modules([\\/]|$)", c, re.I)
        if m:
            c = c[:m.start()]
        n = _norm(c)
        if not n or n == home or len(n.rstrip("\\")) <= 2 or any(n == s or n.startswith(s + "\\") for s in skip):
            continue
        return os.path.basename(c.rstrip("\\/")) or None, c
    return None, None


# ----- inside WSL -----
WSL_SCRIPT = (r"""t=$(getconf CLK_TCK 2>/dev/null || echo 100); echo "tck $t"; echo "btime $(awk '/^btime/{print $2}' /proc/stat)"; """
              r"""ss -tnH state established 2>/dev/null | awk '{print "est " $3}'; """
              r"""ss -ltnpH 2>/dev/null | while read -r st rq sq loc peer rest; do """
              r"""p=$(printf '%s' "$rest" | sed -n 's/.*pid=\([0-9]*\).*/\1/p'); [ -n "$p" ] || continue; """
              r"""printf 'lis\t%s\t%s\t%s\t%s\t%s\n' "${loc##*:}" "$p" "$(cat /proc/$p/comm 2>/dev/null)" """
              r""""$(readlink /proc/$p/cwd 2>/dev/null)" "$(sed 's/.*) //' /proc/$p/stat 2>/dev/null | cut -d' ' -f12,13,20)"; """
              r"""done""")


def wsl_distros():
    try:
        r = subprocess.run(["wsl.exe", "-l", "--running", "-q"], capture_output=True, timeout=5,
                           creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return []
    return [x.strip() for x in r.stdout.decode("utf-16-le", "ignore").replace("\x00", "").splitlines() if x.strip()]


def wsl_inside():
    """{port: {distro, pid, comm, cwd, cpu seconds, start ticks, conns}} for what listens inside the running distros
    (the first that names a port wins); {} when WSL cannot be asked."""
    out = {}
    for d in wsl_distros():
        try:
            r = subprocess.run(["wsl.exe", "-d", d, "--exec", "sh", "-c", WSL_SCRIPT], capture_output=True, timeout=6,
                               creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            continue
        tck, bt, est = 100, None, {}
        lines = r.stdout.decode("utf-8", "replace").splitlines()
        for ln in lines:
            if ln.startswith("tck "):
                tck = int(ln[4:]) if ln[4:].strip().isdigit() else 100
            elif ln.startswith("btime "):
                bt = int(ln[6:]) if ln[6:].strip().isdigit() else None
            elif ln.startswith("est "):
                p = ln[4:].rsplit(":", 1)[-1]
                if p.isdigit():
                    est[int(p)] = est.get(int(p), 0) + 1
        for ln in lines:
            f = ln.split("\t")
            if f[0] != "lis" or len(f) < 6 or not f[1].isdigit() or not f[2].isdigit() or int(f[1]) in out:
                continue
            st = f[5].split()
            cpu = (int(st[0]) + int(st[1])) / tck if len(st) == 3 and all(x.isdigit() for x in st) else None
            out[int(f[1])] = {"distro": d, "pid": int(f[2]), "comm": f[3], "cwd": f[4], "cpu": cpu,
                              "start": st[2] if len(st) == 3 else None, "conns": est.get(int(f[1]), 0),
                              "began": bt + int(st[2]) / tck if bt and len(st) == 3 and st[2].isdigit() else None}
    return out


# ----- what the panel shows -----
def since_text(t, now):
    lt, ln = time.localtime(t), time.localtime(now)
    if lt[:3] == ln[:3]:
        return time.strftime("since %H:%M", lt)
    if now - t < 6 * 86400:
        return time.strftime("since %a %H:%M", lt)
    return "since %d %s" % (lt.tm_mday, time.strftime("%b", lt))


def minutes(s):
    m = int(s // 60)
    if m < 60:
        return "%d min" % m
    return "%d h %d min" % (m // 60, m % 60) if m % 60 else "%d h" % (m // 60)


class Servers:
    """The sampler and its history. sample() reads the table now; view() says what the panel shows; close() ends one
    server. Thread-safe: the panel's sampler thread and the page's calls share it."""

    def __init__(self, own_pid=None):
        self.own = own_pid or os.getpid()
        self.me = me()
        self.lock = threading.Lock()
        self.seen = {}       # key -> the evidence: first, last, busy, cpu, cpu_at, cpu_first, conns
        self.rows = []       # the last sample's servers
        self.err = None      # the last sample's refusal, words
        self.users = {}      # (pid, born) -> whether the process is the user's own
        self.info = {}       # (pid, born) -> (name, folder, program, image)
        self.inside, self.inside_at = {}, 0.0
        self.sampled = False

    def mine(self, pid, b):
        k = (pid, b)
        if k not in self.users:
            if len(self.users) > 2000:
                self.users.clear()
            self.users[k] = bool(self.me) and user_of(pid) == self.me
        return self.users[k]

    def about(self, pid, b, exe):
        k = (pid, b)
        if k not in self.info:
            if len(self.info) > 2000:
                self.info.clear()
            image = image_of(pid)
            name, folder = project_of(cwd_of(pid), command_line(pid), image)
            self.info[k] = (name, folder, re.sub(r"\.exe$", "", exe, flags=re.I), image)
        return self.info[k]

    def sample(self, exclude=(), now=None, fresh_wsl=False):
        """One look at the table. exclude: process ids never listed (Claude Code's open sessions)."""
        now = now or time.time()
        try:
            table = tcp_rows()
        except Refused as e:
            with self.lock:
                self.err, self.rows, self.sampled = str(e), [], True
            return
        except Exception as e:
            with self.lock:
                self.err, self.rows, self.sampled = "Could not read the listening ports (%s)." % type(e).__name__, [], True
            return
        ps = procs()
        own = {self.own}
        grew = True
        while grew:  # the panel and everything it started (WebView2, its helpers)
            grew = False
            for pid, (par, _) in ps.items():
                if par in own and pid not in own:
                    own.add(pid)
                    grew = True
        skip = own | set(exclude or ())
        owner = {(la, lp): pid for st, la, lp, ra, rp, pid in table if st == ESTABLISHED}
        conns = {}
        for st, la, lp, ra, rp, pid in table:
            if st == ESTABLISHED and owner.get((ra, rp)) != pid:  # a connection to itself is not a use
                conns[(pid, lp)] = conns.get((pid, lp), 0) + 1
        found = {}
        for st, la, lp, ra, rp, pid in table:
            if st != LISTEN or not local(la) or pid in skip or pid <= 4 or (pid, lp) in found:
                continue
            b, cpu = _times(pid)
            if b is None or not self.mine(pid, b):
                continue
            exe = ps.get(pid, (0, ""))[1]
            name, folder, program, image = self.about(pid, b, exe)
            found[(pid, lp)] = {"key": "%d:%d:%d" % (pid, b, lp), "pid": pid, "born": b, "port": lp,
                                "name": name or program, "folder": folder, "program": program, "image": image,
                                "start": epoch(b), "cpu": cpu, "conns": conns.get((pid, lp), 0), "wsl": None}
        relays = [r for r in found.values() if r["program"].lower() == "wslrelay"]
        if relays and (fresh_wsl or now - self.inside_at >= WSL_EVERY):
            self.inside, self.inside_at = wsl_inside(), now
        for r in relays:
            w = self.inside.get(r["port"]) if now - self.inside_at < WSL_EVERY * 5 else None
            r["cpu"] = None  # the relay's own CPU says nothing about the server behind it
            if w:
                folder = w["cwd"] or None
                base = folder.rstrip("/").rsplit("/", 1)[-1] if folder and folder.rstrip("/") not in ("", "/root") \
                    and not re.fullmatch(r"/home/[^/]+", folder.rstrip("/")) else None
                r.update(name=base or w["comm"] or "WSL", folder=("%s: %s" % (w["distro"], folder)) if folder else None,
                         program=w["comm"] or "WSL", wsl=w, conns=r["conns"] + w["conns"], start=w.get("began"),
                         cpu=w["cpu"] if self.inside_at == now else None)
            else:
                r.update(name="WSL", program="WSL", wsl={})
        with self.lock:
            self.err, self.sampled = None, True
            keep = {}
            for r in found.values():
                k = r["key"] + (":%s:%s" % (r["wsl"].get("pid"), r["wsl"].get("start")) if r["wsl"] else "")
                r["key"] = k
                e = self.seen.get(k)
                if not e or now - e["last"] > MAX_GAP:
                    e = {"first": now, "last": now, "busy": None, "cpu": r["cpu"],
                         "cpu_at": now if r["cpu"] is not None else None,
                         "cpu_first": now if r["cpu"] is not None else None}
                else:
                    if r["conns"]:
                        e["busy"] = now
                    if r["cpu"] is not None:
                        if e["cpu"] is not None and e["cpu_at"] is not None:
                            gap = now - e["cpu_at"]
                            if r["cpu"] - e["cpu"] > max(CPU_FLOOR, CPU_SHARE * gap):
                                e["busy"] = now
                        if e["cpu_first"] is None:
                            e["cpu_first"] = now
                        e["cpu"], e["cpu_at"] = r["cpu"], now
                    e["last"] = now
                if r["conns"]:
                    e["busy"] = now
                e["conns"] = r["conns"]
                keep[k] = e
            self.seen = keep
            self.rows = list(found.values())

    def view(self, now=None, kept=(), idle_after=IDLE_AFTER):
        """{"n", "err", "ready", "rows", "idle_min"}: rows idle first (longest first), then by port, kept ones last.
        idle_after (seconds) is judged on the samples already kept, so a shorter one may mark a server idle at once."""
        now = now or time.time()
        kept = set(kept or ())
        with self.lock:
            rows, err, ready = list(self.rows), self.err, self.sampled
            seen = dict(self.seen)
        by_pid = {}
        for r in rows:
            by_pid.setdefault(r["pid"], []).append(r["port"])
        out = []
        for r in rows:
            e = seen.get(r["key"]) or {"first": now, "busy": None, "conns": 0, "cpu_first": None}
            keep_id = "%d %s" % (r["port"], r["program"].lower())
            since_ev = max(e["first"], e["cpu_first"]) if e.get("cpu_first") else None
            if keep_id in kept:
                st, words, mins = "kept", "Kept", None
            elif e.get("conns"):
                st, words, mins = "use", "In use", None
            elif e["busy"] and now - e["busy"] < idle_after:
                st, mins = "used", (now - e["busy"]) / 60
                words = "Used just now" if mins < 1 else "Used %s ago" % minutes(now - e["busy"])
            elif since_ev is not None and now - since_ev >= idle_after:
                idle = now - max(e["busy"] or 0, e["first"])
                st, words, mins = "idle", "Idle " + minutes(idle), idle / 60
            else:
                st, mins = "seen", (now - e["first"]) / 60
                words = "Seen just now" if mins < 1 else "Seen " + minutes(now - e["first"])
            w = r["wsl"]
            closable = w is None or bool(w and w.get("pid"))
            out.append({"key": r["key"], "port": r["port"], "name": r["name"], "folder": r["folder"],
                        "program": r["program"], "since": since_text(r["start"], now) if r["start"] else "",
                        "state": st, "said": words, "mins": int(mins) if mins is not None else None,
                        "conns": e.get("conns", 0), "keep": keep_id, "kept": st == "kept",
                        "wsl": w is not None, "pid": (w or {}).get("pid") if w is not None else r["pid"],
                        "close": closable,
                        "also": sorted(p for p in by_pid.get(r["pid"], []) if p != r["port"]) if w is None else []})
        # two servers whose folders end in the same name ("web") are told apart by the folder above it
        names = {}
        for x in out:
            names.setdefault(x["name"].lower(), []).append(x)
        for same in names.values():
            if len(same) > 1:
                for x in same:
                    up = re.split(r"[\\/]", (x["folder"] or "").split(": ", 1)[-1].rstrip("\\/"))
                    if len(up) > 1 and up[-1].lower() == x["name"].lower() and up[-2]:
                        x["name"] = up[-2] + "/" + up[-1]
        rank = {"idle": 0, "use": 1, "used": 1, "seen": 1, "kept": 2}
        out.sort(key=lambda x: (rank[x["state"]], -(x["mins"] or 0) if x["state"] == "idle" else 0, x["port"]))
        return {"n": len(out), "err": err, "ready": ready, "rows": out, "idle_min": int(idle_after // 60)}

    # ----- Close -----
    def close(self, key, exclude=(), terminate=None, wait=3.0):
        """Ends the server the key names, after finding it again: the same port, process id and start time (and
        inside WSL the same process and start). Returns {"t", "err"}."""
        with self.lock:
            r = next((x for x in self.rows if x["key"] == key), None)
        if not r:
            return {"t": "It is no longer in the list; nothing was closed.", "err": True}
        try:
            table = tcp_rows()
        except Refused as e:
            return {"t": str(e) + " Nothing was closed.", "err": True}
        holders = {pid for st, la, lp, ra, rp, pid in table if st == LISTEN and lp == r["port"] and local(la)}
        if r["pid"] not in holders:
            return {"t": "Port %d is no longer served by it; nothing was closed." % r["port"], "err": True}
        if born(r["pid"]) != r["born"]:
            return {"t": "Port %d now belongs to another process; nothing was closed." % r["port"], "err": True}
        if r["pid"] in set(exclude or ()) or r["pid"] == self.own:
            return {"t": "That process is not a server this panel closes; nothing was closed.", "err": True}
        if r["wsl"] is not None:
            return self.close_wsl(r, wait)
        kill = terminate or _terminate
        ps = procs()
        tree, grew = [r["pid"]], True
        while grew:  # the processes it started (each no older than its parent), never its parents
            grew = False
            for pid, (par, _) in ps.items():
                if par in tree and pid not in tree and pid not in set(exclude or ()) and pid != self.own:
                    pb, cb = born(par), born(pid)
                    if pb is not None and cb is not None and cb >= pb:
                        tree.append(pid)
                        grew = True
        borns = {p: born(p) for p in tree}
        why = kill(r["pid"], r["born"])
        if why:
            return {"t": "Windows refused to end it: %s" % why, "err": True}
        for p in tree[1:]:
            if borns.get(p) is not None:
                kill(p, borns[p])
        end = time.time() + wait
        while time.time() < end:
            try:
                if not any(st == LISTEN and lp == r["port"] and pid == r["pid"] for st, la, lp, ra, rp, pid in tcp_rows()):
                    return {"t": "Closed: port %d is free." % r["port"], "err": False, "gone": True}
            except Refused:
                break
            time.sleep(0.2)
        return {"t": "It was told to end, but port %d still listens." % r["port"], "err": True}

    def close_wsl(self, r, wait):
        w = r["wsl"] or {}
        if not w.get("pid") or not w.get("start") or not w.get("distro"):
            return {"t": "It runs inside WSL and what serves it could not be seen; close it there.", "err": True}
        script = ('p=%d; s=$(sed "s/.*) //" /proc/$p/stat 2>/dev/null | cut -d" " -f20); [ "$s" = "%s" ] || '
                  '{ echo changed; exit; }; ss -ltnpH 2>/dev/null | grep -q ":%d .*pid=$p," || { echo gone; exit; }; '
                  'kill -TERM $p && echo sent' % (w["pid"], w["start"], r["port"]))
        try:
            out = subprocess.run(["wsl.exe", "-d", w["distro"], "--exec", "sh", "-c", script], capture_output=True,
                                 timeout=8, creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
            said = out.stdout.decode("utf-8", "replace").strip()
        except (OSError, subprocess.SubprocessError) as e:
            return {"t": "WSL did not answer (%s); nothing was closed." % type(e).__name__, "err": True}
        if said == "changed":
            return {"t": "Inside WSL that process has changed; nothing was closed.", "err": True}
        if said == "gone":
            return {"t": "Inside WSL it no longer serves port %d; nothing was closed." % r["port"], "err": True}
        if said != "sent":
            return {"t": "WSL refused to end it: %s" % (out.stderr.decode("utf-8", "replace").strip()[:120] or "no answer"),
                    "err": True}
        end = time.time() + wait
        check = 'ss -ltnpH 2>/dev/null | grep -q ":%d .*pid=%d," && echo up || echo down' % (r["port"], w["pid"])
        while time.time() < end:
            time.sleep(0.5)
            try:
                o = subprocess.run(["wsl.exe", "-d", w["distro"], "--exec", "sh", "-c", check], capture_output=True,
                                   timeout=5, creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                break
            if o.stdout.decode("utf-8", "replace").strip() == "down":
                self.inside_at = 0.0
                return {"t": "Closed: port %d is free." % r["port"], "err": False, "gone": True}
        return {"t": "It was told to end inside WSL, but port %d still listens." % r["port"], "err": True}


def _terminate(pid, b):
    """Ends one process, only if it is still the one that started at b; None, or why not."""
    h = kernel32.OpenProcess(0x0001 | 0x1000, False, int(pid))  # TERMINATE | QUERY_LIMITED_INFORMATION
    if not h:
        e = ctypes.GetLastError()
        return "access is denied (it may run as administrator)." if e == 5 else "it could not be opened (error %d)." % e
    try:
        t = [wt.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(h, *[ctypes.byref(x) for x in t]) or \
                (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) != b:
            return "it is no longer the same process."
        if not kernel32.TerminateProcess(h, 1):
            e = ctypes.GetLastError()
            return "access is denied (it may run as administrator)." if e == 5 else "error %d." % e
        return None
    finally:
        kernel32.CloseHandle(h)
