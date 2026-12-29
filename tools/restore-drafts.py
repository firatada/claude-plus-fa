# Puts back into the Reply window's drafts the answers a copy of reply-drafts.json held that were never sent and are
# no longer there (asked 2026-12-27: a panel restart had dropped unsent answers). Sent answers are never put back, nor
# one whose text the session's drafts already hold. Written through agent-reply.py's own Drafts (its save: merged,
# backed up, swapped in whole), each with the time it was typed. Safe to run again: what is there is skipped.
#   python -I tools/restore-drafts.py <copy of reply-drafts.json> [--live <reply-drafts.json>] [--dry]
import importlib.util, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("agent_reply", os.path.join(ROOT, "agent-reply.py"))
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)


def lost_unsent(backup, live):
    """[(sid, key, answer)] of backup not sent, holding something, whose key the live store lacks and whose text the
    live store's same session holds under no key."""
    out = []
    for sid, d in (backup or {}).items():
        have = {str(a.get("text") or "").strip() for a in (live.get(sid) or {}).values() if isinstance(a, dict)}
        for k, a in (d or {}).items():
            if not isinstance(a, dict) or a.get("sent") or not (str(a.get("text") or "").strip() or a.get("files")):
                continue
            if k in (live.get(sid) or {}) or str(a.get("text") or "").strip() in have:
                continue
            out.append((sid, k, a))
    return out


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    live_path = argv[argv.index("--live") + 1] if "--live" in argv else ar.DRAFTS
    if "--live" in argv:
        args.remove(live_path)
    with open(args[0], encoding="utf-8") as f:
        backup = json.load(f)
    store = ar.Drafts(live_path)
    todo = lost_unsent(backup, store.data)
    for sid, k, a in todo:
        if "--dry" not in argv:
            store.put(sid, k, str(a.get("passage") or ""), str(a.get("text") or ""), a.get("files"), now=a.get("at"))
        print("%s %s %s" % ("would put back" if "--dry" in argv else "put back", sid, json.dumps(a.get("text", "")[:60], ensure_ascii=False)))
    print("%d answer(s)" % len(todo))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
