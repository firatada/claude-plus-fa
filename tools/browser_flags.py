"""The flags every throwaway Chrome or Edge started from tools/ carries, the one place they are written
(memory/gotchas.md, the Edge entry): a fresh Edge profile, headless or not, signs itself in to the Windows Microsoft
account within seconds and, without --disable-sync, sets sync up for every data type (measured 2026-12-28).

    --no-first-run --no-default-browser-check   no first-run pages or default-browser question
    --disable-sync                              the profile may be signed in, it syncs nothing
    --proxy-server=127.0.0.1:9                  every address outside this computer goes to a dead proxy; localhost
                                                and 127.0.0.1 are left out by the browser itself (never add
                                                --proxy-bypass-list=<-loopback>: it sends them to the proxy too)

Loaded by path, so it works under python -I (the script's folder is not on sys.path there):

    SAFE_FLAGS = runpy.run_path(os.path.join(HERE, "browser_flags.py"))["SAFE_FLAGS"]

subprocess: [EDGE, "--headless=new", *SAFE_FLAGS, "--user-data-dir=" + d, ...]; Playwright:
chromium.launch(..., args=SAFE_FLAGS). tools/test-browser-flags.py fails when a file in tools/ starts a browser
without them.
"""
SAFE_FLAGS = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--proxy-server=127.0.0.1:9")
SAFE = " ".join(SAFE_FLAGS)  # the same, for a command line written as one string
