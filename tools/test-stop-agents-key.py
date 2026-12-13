# Tests install.py kill_key() and kill_key_restore(): Claude Code's stop-all-agents shortcut (Ctrl+X Ctrl+K,
# chat:killAgents) unbound once per machine, and given back by uninstall. Made-up keybindings files in throwaway
# folders only; the real ~/.claude/keybindings.json is read before and after and must not change.
# Run: python -I tools/test-stop-agents-key.py
import importlib.util, json, os, shutil, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("install", os.path.join(REPO, "install.py"))
inst = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inst)

REAL = os.path.join(os.path.expanduser("~"), ".claude", "keybindings.json")
REAL_RECORD = os.path.join(os.path.expanduser("~"), ".claude", "state", "stop-agents-key.json")
OUR = {"context": "Chat", "bindings": {"ctrl+x ctrl+k": None}}
passed = failed = 0


def check(name, ok):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL", name)


def raw(path):
    with open(path, "rb") as f:
        return f.read()


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def put(path, data, text=None):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text if text is not None else json.dumps(data, indent=2))


def place():
    d = tempfile.mkdtemp(prefix="claude-plus-test-stopkey-")
    return d, os.path.join(d, "keybindings.json"), os.path.join(d, "state", "stop-agents-key.json")


real_before = raw(REAL) if os.path.exists(REAL) else None
real_record_before = os.path.exists(REAL_RECORD)
dirs = []
try:
    # 1. no file: made with the skeleton and our block; a rerun leaves it; uninstall deletes it
    d, kb, rec = place(); dirs.append(d)
    line = inst.kill_key(kb, rec)
    check("1 line says turned off", "turned off" in line)
    data = load(kb)
    check("1 skeleton", data.get("$schema") and data.get("$docs") and data["bindings"] == [OUR])
    check("1 record", load(rec) .get("added") is True and load(rec).get("created") is True)
    before = raw(kb)
    check("1 rerun once only", "set up once already" in inst.kill_key(kb, rec) and raw(kb) == before)
    lines = inst.kill_key_restore(kb, rec)
    check("1 uninstall deletes the file it made", not os.path.exists(kb) and not os.path.exists(rec)
          and lines and lines[0].startswith("deleted"))
    check("1 reinstall after uninstall adds again", "turned off" in inst.kill_key(kb, rec) and load(kb)["bindings"] == [OUR])

    # 2. a file with other bindings and a Chat block: the key joins that block, every other thing kept; uninstall
    #    gives back the same data
    d, kb, rec = place(); dirs.append(d)
    orig = {"$schema": "x", "custom": {"keep": [1, 2]},
            "bindings": [{"context": "Global", "bindings": {"ctrl+t": "app:toggleTodos"}},
                         {"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor", "ctrl+s": None}}]}
    put(kb, orig)
    inst.kill_key(kb, rec)
    data = load(kb)
    want = json.loads(json.dumps(orig)); want["bindings"][1]["bindings"]["ctrl+x ctrl+k"] = None
    check("2 added to the existing Chat block, rest kept", data == want)
    check("2 one entry only", json.dumps(data).count("ctrl+x ctrl+k") == 1)
    check("2 backup made", os.path.exists(kb + ".before-claude-plus") and load(kb + ".before-claude-plus") == orig)
    inst.kill_key_restore(kb, rec)
    check("2 uninstall gives back the data", load(kb) == orig and not os.path.exists(rec))

    # 3. no Chat block: a new block; uninstall removes that block
    d, kb, rec = place(); dirs.append(d)
    orig = {"bindings": [{"context": "Global", "bindings": {"ctrl+t": "app:toggleTodos"}}]}
    put(kb, orig)
    inst.kill_key(kb, rec)
    check("3 new block appended", load(kb)["bindings"] == orig["bindings"] + [OUR])
    inst.kill_key_restore(kb, rec)
    check("3 uninstall removes the block", load(kb) == orig)

    # 4. the user already has the key null in Chat (any spelling): nothing written, no duplicate, uninstall leaves it
    for spelling in ("ctrl+x ctrl+k", "Ctrl+X  Ctrl+K", "control+x control+k"):
        d, kb, rec = place(); dirs.append(d)
        put(kb, {"bindings": [{"context": "Chat", "bindings": {spelling: None}}]})
        before = raw(kb)
        line = inst.kill_key(kb, rec)
        check("4 %s: untouched" % spelling, raw(kb) == before and "already set by you" in line)
        check("4 %s: recorded as not ours" % spelling, load(rec).get("added") is False)
        check("4 %s: no backup" % spelling, not os.path.exists(kb + ".before-claude-plus"))
        inst.kill_key_restore(kb, rec)
        check("4 %s: uninstall leaves it" % spelling, raw(kb) == before and os.path.exists(rec))

    # 5. the key bound by the user to another action in Chat; 6. the action on another key anywhere: theirs wins
    for name, orig in (("5 key bound to another action", {"bindings": [{"context": "Chat", "bindings": {"ctrl+x ctrl+k": "chat:externalEditor"}}]}),
                       ("6 action on another key", {"bindings": [{"context": "Global", "bindings": {"ctrl+shift+k": "chat:killAgents"}}]})):
        d, kb, rec = place(); dirs.append(d)
        put(kb, orig)
        before = raw(kb)
        line = inst.kill_key(kb, rec)
        check(name + ": untouched", raw(kb) == before and "already set by you" in line)

    # 5b. the key bound in another context only: still added to Chat
    d, kb, rec = place(); dirs.append(d)
    put(kb, {"bindings": [{"context": "Global", "bindings": {"ctrl+x ctrl+k": "app:toggleTodos"}}]})
    inst.kill_key(kb, rec)
    check("5b key in another context: Chat block added", OUR in load(kb)["bindings"])

    # 7. a file that is not JSON: left as it is, said so, not recorded; once fixed, the next install adds
    for bad in ('{"bindings": [ // comment\n]}', "[1, 2]", '{"bindings": {}}', ""):
        d, kb, rec = place(); dirs.append(d)
        put(kb, None, bad)
        before = raw(kb)
        line = inst.kill_key(kb, rec)
        check("7 %r: skipped" % bad[:12], line.startswith("SKIPPED") and raw(kb) == before and not os.path.exists(rec))
    put(kb, {"bindings": []})
    inst.kill_key(kb, rec)
    check("7 fixed then added", load(kb)["bindings"] == [OUR])

    # 8. a BOM is read
    d, kb, rec = place(); dirs.append(d)
    put(kb, None, "﻿" + json.dumps({"bindings": []}))
    check("8 BOM read", "turned off" in inst.kill_key(kb, rec) and load(kb)["bindings"] == [OUR])

    # 9. the user binds it again after the install: a reinstall does not undo it; uninstall leaves it, keeps the record
    d, kb, rec = place(); dirs.append(d)
    put(kb, {"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}}]})
    inst.kill_key(kb, rec)
    put(kb, {"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor", "ctrl+x ctrl+k": "chat:killAgents"}}]})
    before = raw(kb)
    check("9 reinstall keeps the user's choice", "set up once already" in inst.kill_key(kb, rec) and raw(kb) == before)
    lines = inst.kill_key_restore(kb, rec)
    check("9 uninstall keeps it", raw(kb) == before and os.path.exists(rec) and lines and lines[0].startswith("kept"))
    put(kb, {"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}}]})
    before = raw(kb)
    inst.kill_key_restore(kb, rec)
    check("9 removed by the user: uninstall writes nothing", raw(kb) == before and os.path.exists(rec))

    # 10. the file made by claude-plus and then given more by the user: uninstall takes only our entry
    d, kb, rec = place(); dirs.append(d)
    inst.kill_key(kb, rec)
    data = load(kb); data["bindings"][0]["bindings"]["ctrl+e"] = "chat:externalEditor"; put(kb, data)
    inst.kill_key_restore(kb, rec)
    check("10 only our entry goes", os.path.exists(kb) and load(kb)["bindings"] == [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}}])

    # 11. the file deleted after install: uninstall says nothing and drops the record
    d, kb, rec = place(); dirs.append(d)
    inst.kill_key(kb, rec); os.remove(kb)
    check("11 file gone", inst.kill_key_restore(kb, rec) == [] and not os.path.exists(rec))

    # the defaults point at the real files, and nothing here touched them
    check("defaults", inst.KEYBINDINGS == REAL and inst.KILL_RECORD == REAL_RECORD)
finally:
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
check("real keybindings.json unchanged", (raw(REAL) if os.path.exists(REAL) else None) == real_before)
check("real record unchanged", os.path.exists(REAL_RECORD) == real_record_before)
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
