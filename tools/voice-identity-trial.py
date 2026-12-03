"""What Claude Code records about a hidden Claude Code like the voice host, measured without a window.

For each way of naming one throwaway folder (as made, its 8.3 short form, a junction to it), starts
`claude --session-id <uuid> --tools "" --strict-mcp-config --model haiku --settings <no hooks>` in a pseudo console
(agent-voice-host.py's VoiceHost screen, so the terminal's queries are answered), waits for its ~/.claude/sessions/<pid>.json, prints the cwd and session id it
wrote, whether that file's pid is the pseudo console's child pid, whether the panel's folder test (is_voice_dir's
normcase(normpath()) equality) matches the folder the host was started in, and whether a transcript was written;
then ends it with Ctrl+C twice. Nothing is typed, the microphone is never opened. The folder starts with
claude-plus-test- and is removed at the end; nothing under ~/.claude/projects is touched.

    python tools/voice-identity-trial.py [a Claude Code version file, e.g. ~/.local/share/claude/versions/2.1.334]   (not -I: pywinpty is a user package)
"""
import atexit
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_host_load  # noqa: E402

VH = voice_host_load._mod

CLAUDE = os.path.expanduser(r"~\.claude")


def short(p):
    buf = ctypes.create_unicode_buffer(1024)
    return buf.value if ctypes.windll.kernel32.GetShortPathNameW(p, buf, 1024) else p


def same(a, b):
    return os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b or ""))


def slug(p):
    return "".join(c if c.isalnum() else "-" for c in p)


def session_file(sid, wait=30):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        for n in os.listdir(os.path.join(CLAUDE, "sessions")):
            try:
                o = json.load(open(os.path.join(CLAUDE, "sessions", n), encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if o.get("sessionId") == sid:
                return o
        time.sleep(0.2)
    return None


def main():
    root = tempfile.mkdtemp(prefix="claude-plus-test-voiceid-")
    exe = shutil.which("claude") or os.path.expanduser(r"~\.local\bin\claude.exe")
    if len(sys.argv) > 1:  # a version file has no .exe, which a pseudo console needs: a hard link named .exe
        exe = os.path.join(root, "claude-under-test.exe")
        os.link(sys.argv[1], exe)
    made = os.path.join(root, "voice host folder")  # a space, so Windows gives it an 8.3 name when it makes them
    os.makedirs(made)
    link = os.path.join(root, "linked")
    subprocess.run(["cmd", "/c", "mklink", "/J", link, made], capture_output=True)
    settings = os.path.join(made, "settings.json")
    json.dump({"disableAllHooks": True}, open(settings, "w"))
    touched = set()

    def tidy():  # nothing under ~/.claude/projects is ever deleted; these sessions write no transcript there
        if os.path.isdir(link):
            os.rmdir(link)  # the junction alone, never what it points to
        shutil.rmtree(root, ignore_errors=True)
    atexit.register(tidy)

    print("claude:", exe, subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip())
    for label, cwd in (("as made", made), ("8.3 short form", short(made)), ("junction", link)):
        sid = str(uuid.uuid4())
        h = VH.VoiceHost()  # its screen answers the terminal's queries, as the voice host's does
        h.proc = p = VH.PtyProcess.spawn([exe, "--session-id", sid, "--tools", "", "--strict-mcp-config", "--model",
                                          "haiku", "--settings", settings], cwd=cwd, dimensions=(40, 120),
                                         env=VH.clean_env())  # as the host: no inherited CLAUDE_* markers
        VH.threading.Thread(target=h._pump, daemon=True).start()
        t0 = time.monotonic()
        o = session_file(sid)
        took = time.monotonic() - t0
        if o:
            touched.update({slug(o.get("cwd") or ""), slug(cwd), slug(made)})
        print("\n[%s] started in %s" % (label, cwd))
        if not o:
            print("  no session file named %s within 30 s" % sid)
        else:
            print("  session file after %.1f s: sessionId %s (asked %s), pid %s, pty pid %s, cwd %r, name %r"
                  % (took, o.get("sessionId"), "same" if o.get("sessionId") == sid else "OTHER", o.get("pid"),
                     p.pid, o.get("cwd"), o.get("name")))
            print("  folder test against the folder as made: %s; against the folder it was started in: %s"
                  % (same(o.get("cwd"), made), same(o.get("cwd"), cwd)))
        h.wait_for(lambda: h.prompt_cells() is not None, 20)
        time.sleep(1.5)
        for _ in range(2):
            p.write("\x03")
            time.sleep(0.4)
        end = time.monotonic() + 5
        while time.monotonic() < end and p.isalive():
            time.sleep(0.1)
        if p.isalive():
            p.terminate(force=True)
        projects = os.path.join(CLAUDE, "projects")
        written = [os.path.join(d, f) for d in os.listdir(projects) if d in touched
                   for f in os.listdir(os.path.join(projects, d)) if f.startswith(sid)]
        print("  transcript written: %s" % (written or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
