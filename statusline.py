# Claude Code status line: model, context used, 5-hour session and weekly usage, and
# below it the last prompt of this session in full, up to PROMPT_LINES lines (written by prompt-recall.py).
# Claude Code pipes a JSON object on stdin and shows every non-empty line printed.
# rate_limits only exists for a claude.ai subscription, so a GLM session shows
# the context bar alone.
#
# Part of claude-plus. Edit the copy in the claude-plus-fa folder and rerun install.cmd.
#
# It also records the context figure per session for context-guard.py.
import json, os, shutil, sys, textwrap, time

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

GREEN, YELLOW, RED, DIM, RESET = "\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[0m"
WIDTH = 10  # cells per bar


def bar(label, pct, note=""):
    if pct is None:
        return "%s %s--%s" % (label, DIM, RESET)
    pct = max(0, min(100, int(pct + 0.5)))  # halves round up, as in the Agent Panel
    color = GREEN if pct < 50 else YELLOW if pct < 80 else RED
    filled = round(pct * WIDTH / 100)
    text = "%s %s%s%s%s %d%%" % (label, color, "█" * filled, DIM + "░" * (WIDTH - filled), RESET, pct)
    return text + (" %s%s%s" % (DIM, note, RESET) if note else "")


def resets(ts, fmt):
    try:
        return time.strftime(fmt, time.localtime(float(ts)))
    except (TypeError, ValueError):
        return ""


def record(sid, pct):
    if not sid:
        return
    state = os.path.join(os.path.expanduser("~"), ".claude", "state", "context")
    try:
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, sid + ".json"), "w") as f:
            json.dump({"used_percentage": pct}, f)
    except OSError:
        pass  # the bar matters more than the record


SAME_WINDOW = 3600  # two resets_at closer than this are one window (a new 5-hour window starts 5 h later at least)


def newer(a, b):
    """Whether window figure a ({used_percentage, resets_at}) is newer than b: a later window, or in the same window a
    higher figure (usage only grows within a window). Anything unreadable counts as not newer."""
    try:
        ra, rb = float(a["resets_at"]), float(b["resets_at"])
        if abs(ra - rb) >= SAME_WINDOW:
            return ra > rb
        return float(a["used_percentage"]) > float(b["used_percentage"])
    except (TypeError, KeyError, ValueError):
        return False


def merged_limits(limits, old):
    """What rate_limits.json should hold after this session's figures: every session's status line writes it, and a
    session idle for days still refreshes with the figures of its last reply (seen 2026-12-14: the tray showed a
    week at 82 % while it was at 96 %). So a window this session has older than the file keeps the file's figure, and
    a session older in every window it shares with the file writes nothing (None), not even its window list."""
    if not isinstance(old, dict):
        return dict(limits)
    shared = [k for k, v in limits.items() if isinstance(v, dict) and isinstance(old.get(k), dict)]
    stale = [k for k in shared if newer(old[k], limits[k])]
    if shared and len(stale) == len(shared):
        return None
    return dict(limits, **{k: old[k] for k in stale})


def record_limits(limits, sid=None):
    """The latest 5-hour and weekly figures, for the Agent Panel; the newest figure wins over a stale one from an idle
    session (merged_limits()). `sid` says which session wrote it. Written whole, then swapped in, so a reader never
    sees half a file."""
    if not limits:
        return
    state = os.path.join(os.path.expanduser("~"), ".claude", "state", "context")
    path = os.path.join(state, "rate_limits.json")
    try:
        with open(path) as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    new = merged_limits(limits, old)
    if new is None:
        return
    try:
        os.makedirs(state, exist_ok=True)
        with open(path + ".tmp", "w") as f:
            json.dump(dict(new, at=time.time(), sid=sid), f)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


CREDITS_LEDGER = os.path.join(os.path.expanduser("~"), ".claude", "state", "cp-worker", "usage-credits.jsonl")
LEDGER_KEEP, LEDGER_TRIM = 40 * 86400, 256 * 1024  # old lines go once the file passes LEDGER_TRIM bytes


def extra_of(rec):
    """What a session's credit record says it spent on extra usage since its mode began: carried + cost - cost0."""
    try:
        return float(rec.get("carried") or 0) + float(rec["cost"]) - float(rec["cost0"])
    except (AttributeError, TypeError, KeyError, ValueError):
        return None


def spent_on_credits(sid, usd, now):
    """One line in the usage credits ledger: this session spent `usd` more on extra usage (about, Claude Code's own
    cost at API prices). cp-worker.py spend_view() takes what came after a balance was read from that balance."""
    try:
        os.makedirs(os.path.dirname(CREDITS_LEDGER), exist_ok=True)
        with open(CREDITS_LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": round(now, 3), "session": sid, "usd": round(usd, 6)}) + "\n")
        if os.path.getsize(CREDITS_LEDGER) > LEDGER_TRIM:
            with open(CREDITS_LEDGER, encoding="utf-8") as f:
                keep = [l for l in f if json.loads(l).get("at", 0) >= now - LEDGER_KEEP]
            with open(CREDITS_LEDGER + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(keep)
            os.replace(CREDITS_LEDGER + ".tmp", CREDITS_LEDGER)
    except (OSError, ValueError, AttributeError):
        pass


def record_credit(sid, limits, cost=None):
    """Work on API credit (cp-worker.py): while this session's own status line shows its 5-hour or weekly limit at
    100 % (Claude Code caps the figure there) with a reset still ahead, the session still gets replies, so it is on
    extra usage: <session>.credit.json says which limit and when it resets. Removed once the figure is below 100.
    cp-worker.py's mode() decides from it, and ends the mode by itself when a new window starts.

    It also keeps what the session has cost since the mode began, for Field Agents' spending section: `since` (the
    first refresh at 100 % for this window), `cost0` (Claude Code's cost.total_cost_usd then), `cost` (now) and
    `carried` (what a counter that started again from nothing had reached: a new process that did not restore it).
    Spent on extra usage, about: carried + cost - cost0. `spend` keeps rate_limits.spend_limit when Claude Code sends
    it (a gateway sign-in only). Each rise of that figure also goes to the usage credits ledger (spent_on_credits()),
    so the section can take from a balance read on claude.ai only what was spent after it was read."""
    if not sid or not isinstance(limits, dict):
        return
    path = os.path.join(os.path.expanduser("~"), ".claude", "state", "context", sid + ".credit.json")
    now, hit = time.time(), None
    for name in ("five_hour", "seven_day"):
        v = limits.get(name)
        try:
            if float(v.get("used_percentage") or 0) >= 100 and float(v["resets_at"]) > now and                     (hit is None or float(v["resets_at"]) > hit[1]):
                hit = (name, float(v["resets_at"]))  # both used up: the later reset holds the session longer
        except (AttributeError, TypeError, KeyError, ValueError):
            continue
    try:
        if hit:
            rec = {"limit": hit[0], "resets_at": hit[1], "at": now}
            try:
                cost = float(cost)
            except (TypeError, ValueError):
                cost = None
            try:
                with open(path) as f:
                    old = json.load(f)
                same = old["limit"] == hit[0] and abs(float(old["resets_at"]) - hit[1]) <= 60                     and float(old["resets_at"]) > now
            except (OSError, ValueError, TypeError, KeyError):
                old, same = {}, False
            before = extra_of(old) if same else None
            if same and "since" in old:
                rec.update(since=old["since"], cost0=old.get("cost0"), cost=old.get("cost"),
                           carried=old.get("carried") or 0)
                if cost is not None:
                    if rec["cost"] is not None and cost < rec["cost"]:
                        # the counter started again (a new process that did not restore it): keep what it had reached
                        rec["carried"] = rec["carried"] + rec["cost"] - (rec["cost0"] or 0)
                        rec["cost0"] = 0
                    if rec["cost0"] is None:
                        rec["cost0"] = cost
                    rec["cost"] = cost
            else:
                rec.update(since=now, cost0=cost, cost=cost, carried=0)
            spend = limits.get("spend_limit")
            if isinstance(spend, dict):
                rec["spend"] = {k: spend[k] for k in ("used_usd", "limit_usd", "used_percentage", "resets_at", "period")
                                if k in spend}
            with open(path, "w") as f:
                json.dump(rec, f)
            after = extra_of(rec)
            if before is not None and after is not None and after - before > 1e-9:
                spent_on_credits(sid, after - before, now)
        elif os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def columns():
    """Terminal width: Claude Code does not pass it and stdout is a pipe, so ask the console."""
    try:
        fd = os.open("CONOUT$", os.O_RDWR)
        try:
            return os.get_terminal_size(fd).columns
        finally:
            os.close(fd)
    except OSError:
        return shutil.get_terminal_size((120, 20)).columns


PROMPT_LINES = 12  # a pasted wall of text must not push the prompt off the screen


def last_prompt(sid):
    """'> 14:32  what you last asked', wrapped to the terminal width and shown in full up to
    PROMPT_LINES lines, as a list of lines, or []."""
    try:
        with open(os.path.join(os.path.expanduser("~"), ".claude", "state", "context",
                               sid + ".prompt.json"), encoding="utf-8") as f:
            saved = json.load(f)
        text = " ".join(saved["prompt"].split())
        stamp = time.strftime("%H:%M", time.localtime(float(saved["at"])))
    except (OSError, ValueError, KeyError, TypeError):
        return []
    lead = "› %s  " % stamp
    lines = textwrap.wrap(text, max(20, columns() - len(lead) - 4), break_long_words=True) or [""]
    if len(lines) > PROMPT_LINES:
        lines = lines[:PROMPT_LINES]
        lines[-1] = lines[-1][:-1].rstrip() + "…"
    # Claude Code trims every line, so the continuation indent hides behind a colour code
    indent = DIM + " " * len(lead) + RESET
    return [DIM + lead + RESET + lines[0]] + [indent + l for l in lines[1:]]


data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
ctx = (data.get("context_window") or {}).get("used_percentage")
record(data.get("session_id"), ctx)
parts = [(data.get("model") or {}).get("display_name") or "Claude"]
parts.append(bar("ctx", ctx))

limits = data.get("rate_limits") or {}
record_limits(limits, data.get("session_id"))
record_credit(data.get("session_id"), limits, (data.get("cost") or {}).get("total_cost_usd"))
if "five_hour" in limits:
    h = limits["five_hour"]
    parts.append(bar("5h", h.get("used_percentage"), resets(h.get("resets_at"), "%H:%M")))
if "seven_day" in limits:
    w = limits["seven_day"]
    parts.append(bar("week", w.get("used_percentage"), resets(w.get("resets_at"), "%a %H:%M")))

print("  ·  ".join(parts))
for line in last_prompt(data.get("session_id") or ""):
    print(line)
