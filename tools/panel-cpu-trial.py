# What a running Field Agents costs in CPU, read from outside and read-only: the panel's process tree (by parent id:
# the WebView2 browser, its renderers and GPU process, the paste key, the watchdog, the OCR worker, the hidden Claude
# Code that dictates), each one's CPU over a window as a share of the whole PC and of one core, and the panel's own
# threads one by one. Nothing is sent to the panel; no window is touched.
#
#   python -I tools/panel-cpu-trial.py [PID] [--seconds 30] [--json OUT]
#
# PID: the panel's pythonw (default: the one running ~/.claude/agent-panel.pyw). A WebView2 process is named by its
# --type (renderer, gpu-process, utility, crashpad-handler; none: the browser process).
import ctypes, ctypes.wintypes as wt, json, os, subprocess, sys, time

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.OpenThread.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
CORES = os.cpu_count() or 1


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD),
                ("th32OwnerProcessID", wt.DWORD), ("tpBasePri", ctypes.c_long), ("tpDeltaPri", ctypes.c_long),
                ("dwFlags", wt.DWORD)]


def processes():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    e = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    out = {}
    ok = k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def threads_of(pid):
    snap = k32.CreateToolhelp32Snapshot(0x4, 0)
    e = THREADENTRY32(dwSize=ctypes.sizeof(THREADENTRY32))
    out = []
    ok = k32.Thread32First(snap, ctypes.byref(e))
    while ok:
        if e.th32OwnerProcessID == pid:
            out.append(e.th32ThreadID)
        ok = k32.Thread32Next(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def ft(f):
    return (f.dwHighDateTime << 32 | f.dwLowDateTime) / 1e7


def proc_cpu(pid):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    t = [wt.FILETIME() for _ in range(4)]
    ok = k32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    k32.CloseHandle(h)
    return ft(t[2]) + ft(t[3]) if ok else None


def thread_cpu(tid):
    h = k32.OpenThread(0x0800, False, tid)  # THREAD_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    t = [wt.FILETIME() for _ in range(4)]
    ok = k32.GetThreadTimes(h, *[ctypes.byref(x) for x in t])
    k32.CloseHandle(h)
    return ft(t[2]) + ft(t[3]) if ok else None


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes",
                                                   "OtherBytes")]


def proc_io(pid):
    """Bytes read and written so far (files, pipes, network all count)."""
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    c = IO_COUNTERS()
    ok = k32.GetProcessIoCounters(h, ctypes.byref(c))
    k32.CloseHandle(h)
    return (c.ReadBytes, c.WriteBytes) if ok else None


def tree(root, table):
    kids, todo = [root], [root]
    while todo:
        p = todo.pop()
        for c, (par, _) in table.items():
            if par == p and c not in kids:
                kids.append(c)
                todo.append(c)
    return kids


def command_lines(pids):
    ps = ("Get-CimInstance Win32_Process | Where-Object { @(%s) -contains $_.ProcessId } | "
          "ForEach-Object { '{0}|{1}' -f $_.ProcessId, $_.CommandLine }" % ",".join(map(str, pids)))
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, creationflags=0x08000000, timeout=60)
    out = {}
    for line in r.stdout.splitlines():
        pid, _, cmd = line.partition("|")
        if pid.strip().isdigit():
            out[int(pid)] = cmd
    return out


def kind(exe, cmd):
    if "msedgewebview2" in exe.lower():
        for part in (cmd or "").split():
            if part.startswith("--type="):
                t = part[7:]
                if t == "utility":
                    sub = next((p.split("=", 1)[1] for p in cmd.split() if p.startswith("--utility-sub-type=")), "")
                    return "webview " + (sub.rsplit(".", 1)[-1] or t)
                return "webview " + t
        return "webview browser"
    if exe.lower().startswith("python"):
        name = os.path.basename((cmd or "").replace('"', "").split()[-1]) if cmd else exe
        return "python " + name
    return exe


def panel_pid(table):
    for pid, (par, exe) in table.items():
        if exe.lower() == "pythonw.exe":
            cl = command_lines([pid]).get(pid, "")
            if cl.lower().rstrip().endswith("agent-panel.pyw"):
                return pid
    return None


def measure(root, seconds):
    table = processes()
    pids = tree(root, table)
    cmds = command_lines(pids)
    tids = threads_of(root)
    p0 = {p: proc_cpu(p) for p in pids}
    io0 = {p: proc_io(p) for p in pids}
    t0 = {t: thread_cpu(t) for t in tids}
    w0 = time.time()
    time.sleep(seconds)
    span = time.time() - w0
    p1 = {p: proc_cpu(p) for p in pids}
    io1 = {p: proc_io(p) for p in pids}
    t1 = {t: thread_cpu(t) for t in threads_of(root)}
    rows = []
    for p in pids:
        if p0.get(p) is None or p1.get(p) is None:
            continue
        d = p1[p] - p0[p]
        rows.append({"pid": p, "kind": kind(table[p][1], cmds.get(p)), "cpu_s": round(d, 3),
                     "pc_pct": round(100 * d / span / CORES, 2), "core_pct": round(100 * d / span, 1),
                     "read_mb_s": round((io1[p][0] - io0[p][0]) / span / 1e6, 2) if io0.get(p) and io1.get(p) else None})
    th = sorted(({"tid": t, "cpu_s": round(t1[t] - t0[t], 3), "core_pct": round(100 * (t1[t] - t0[t]) / span, 2)}
                 for t in t1 if t1.get(t) is not None and t0.get(t) is not None), key=lambda r: -r["cpu_s"])
    total = sum(r["cpu_s"] for r in rows)
    return {"root": root, "seconds": round(span, 1), "cores": CORES, "total_pc_pct": round(100 * total / span / CORES, 2),
            "processes": sorted(rows, key=lambda r: -r["cpu_s"]), "threads": th}


def main():
    args = sys.argv[1:]
    seconds, out = 30.0, None
    if "--seconds" in args:
        i = args.index("--seconds"); seconds = float(args[i + 1]); del args[i:i + 2]
    if "--json" in args:
        i = args.index("--json"); out = args[i + 1]; del args[i:i + 2]
    root = int(args[0]) if args else panel_pid(processes())
    if not root:
        sys.exit("no panel running")
    res = measure(root, seconds)
    print("panel %d, %.1f s, %d cores: %.2f %% of the PC in all" % (root, res["seconds"], CORES, res["total_pc_pct"]))
    for r in res["processes"]:
        print("  %6d  %-34s %6.2f %% of the PC  %6.1f %% of a core  %s MB/s read" % (
            r["pid"], r["kind"], r["pc_pct"], r["core_pct"], r["read_mb_s"]))
    print("  the panel's threads (busiest first):")
    for r in res["threads"][:12]:
        print("    %6d  %6.2f %% of a core" % (r["tid"], r["core_pct"]))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
