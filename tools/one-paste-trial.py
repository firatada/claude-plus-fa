"""Measures whether Send to Session can paste a whole answer with pictures in ONE paste (asked 2026-12-06: the pieces
pasted one after another let an Enter pressed meanwhile send half of it). A throwaway interactive Claude Code session
runs hidden in a pseudo-console (tools/paste-place-trial.py's set-up: a folder under %TEMP% named claude-plus-test-*,
never listed by the panel), and the text is built with the real send code (agent-reply.py: with_files(),
format_answered_replies(), image_tail()) from a made-up reply of 24 lines with two answers, each
holding one picture inside its sentence. Each case is one prompt; the question is typed after the paste:

  copy      one paste: each picture as its number ("[Image 1]") where it stands, the "[Image N: <path>]" lines, and
            the pictures' paths alone at the end (Copy's text, image_tail()): attached as images, or kept as text?
  pathtext  one paste: the numbers and the "[Image N: <path>]" lines only, no path alone; tools allowed, so Claude
            may Read the paths: does it, and what reaches it?
  pieces    Send to Session before 2026-12-06: the text up to a picture, the picture's path alone, the text after it, ...
            each a paste of its own GAP apart (Send to Session before 2026-12-06, old_pieces())

For each: what the screen's prompt box showed, what the transcript stored (text, or <image image/png> blocks), the
tools Claude ran, its reply (it is asked to describe each picture and name the word before it), and the seconds the
pastes took.

  python tools/one-paste-trial.py [case ...]

Not -I: it needs pywinpty and pyte from the user packages. Results: <trial folder>/results.json, also printed.
The throwaway transcript stays under ~/.claude/projects.
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pt = load("paste_place_trial", os.path.join(HERE, "paste-place-trial.py"))
kt = pt.kt
ar = load("agent_reply", os.path.join(os.path.dirname(HERE), "agent-reply.py"))

ASK = ("Describe each picture in this prompt in a few words (its shapes and colours), and name the word written "
       "right before the place it stands in my answers, one line each as '<description>: <word>'.")
NO_TOOLS = " Do not use tools."
TOOLS = " You may use tools."

REPLY = "\n\n".join(["## Plan"] + ["Step %d of the plan, written out as a sentence of its own." % i for i in range(1, 12)]
                    + ["That is the whole plan."])


def pictures(d):
    """Two pictures a description tells apart: a white circle on red, a yellow triangle on blue (one in a folder with a
    space, as Windows Terminal quotes such a path)."""
    from PIL import Image, ImageDraw
    red = os.path.join(d, "red.png")
    im = Image.new("RGB", (160, 160), (220, 30, 30))
    ImageDraw.Draw(im).ellipse((40, 40, 120, 120), fill=(255, 255, 255))
    im.save(red)
    os.makedirs(os.path.join(d, "pic s"))
    blue = os.path.join(d, "pic s", "blue.png")
    im = Image.new("RGB", (160, 160), (30, 60, 220))
    ImageDraw.Draw(im).polygon([(80, 30), (130, 130), (30, 130)], fill=(250, 220, 0))
    im.save(blue)
    return red, blue


def built(red, blue):
    """The text the panel pastes for this reply with two answers (reply_text() without the panel)."""
    tok = lambda p: "%s" % p
    num = ar.numbers()
    blocks = REPLY.split("\n\n")
    lines = REPLY.split("\n")
    answers = []
    for k, words in ((3, "My first point is the word kilo %s which I drew." % tok(red)),
                     (8, "My second point is the word lima %s which I drew too." % tok(blue))):
        passage = blocks[k]
        answers.append((lines.index(passage), passage, ar.with_files(words, None, num), ar.span_of(str(k))))
    return ar.image_tail(ar.format_answered_replies([(REPLY, "10:00", answers)]), num)


def old_pieces(text, paths):
    """Send to Session's pastes before 2026-12-06 from that text: the text up to a picture, the picture's path alone
    (quoted when it holds a space), the text after it, ...; no naming line, no paths at the end."""
    body = text.rsplit("\n\n", 1)[0]
    body = "\n".join(l for l in body.split("\n") if not l.startswith("[Image "))
    out = []
    for k, piece in enumerate(re.split(r"\[Image (\d+)\]", body)):
        out.append(ar.quote_path(paths[int(piece) - 1]) if k % 2 else piece)
    return [x for x in out if x]


def ended(path, after):
    """Tools run and the turn's last text since after, once a message ended the turn (stop_reason end_turn)."""
    tools, text, done = [], None, False
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                o = json.loads(line)
                if (o.get("timestamp") or "") <= after or o.get("type") != "assistant":
                    continue
                m = o.get("message") or {}
                for b in m.get("content") or []:
                    if b.get("type") == "tool_use":
                        tools.append("%s %s" % (b.get("name"), json.dumps(b.get("input"))[:160]))
                    elif b.get("type") == "text" and b.get("text"):
                        text = b["text"]
                if m.get("stop_reason") == "end_turn":
                    done = True
    except OSError:
        pass
    return done, tools, text


def tool_results(path, after):
    """What each tool result handed Claude: its text, or <image ...> for an image block."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                o = json.loads(line)
                if (o.get("timestamp") or "") <= after or o.get("type") != "user":
                    continue
                for b in (o.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        c = b.get("content")
                        out.append(c[:120] if isinstance(c, str) else [
                            (x.get("text") or "")[:120] if x.get("type") == "text"
                            else "<%s %s>" % (x.get("type"), (x.get("source") or {}).get("media_type"))
                            for x in c or []])
    except OSError:
        pass
    return out


def main():
    cases = sys.argv[1:] or ["copy", "pathtext", "pieces"]
    root = tempfile.mkdtemp(prefix="claude-plus-test-onepaste-")
    work = os.path.join(root, "work")
    os.makedirs(os.path.join(work, ".claude"))
    red, blue = pictures(root)
    h = kt.Host(work, str(uuid.uuid4()))
    h.start()
    results = {"root": root, "sid": h.sid, "version": None, "cases": {}}
    try:
        if not h.ready():
            print("prompt never drawn:", h.text()[-1500:])
            return
        path = kt.transcript(work, h.sid)
        for case in cases:
            time.sleep(2)
            before = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 1))
            t0 = time.time()
            if case == "copy":
                pt.paste(h, built(red, blue))
                ask = ASK + NO_TOOLS
            elif case == "pathtext":
                pt.paste(h, built(red, blue).rsplit("\n\n", 1)[0])  # without image_tail()'s paths alone
                ask = ASK + TOOLS
            elif case == "pieces":
                for piece in old_pieces(built(red, blue), [red, blue]):
                    pt.paste(h, piece)
                ask = ASK + NO_TOOLS
            pasted = time.time() - t0
            pt.typing(h, " " + ask)
            shown = pt.screen_prompt(h)
            h.proc.write("\r")
            end = time.monotonic() + 300
            while time.monotonic() < end:
                done, tools, text = ended(path, before)
                if done:
                    break
                time.sleep(1)
            time.sleep(2)
            done, tools, text = ended(path, before)
            results["cases"][case] = {"pasted seconds (with GAP %.1f after each)" % pt.GAP: round(pasted, 2),
                                      "screen": shown, "stored": pt.user_lines(path, before), "tools": tools,
                                      "tool results": tool_results(path, before), "reply": text, "ended": done}
            print(json.dumps({case: results["cases"][case]}, ensure_ascii=False, indent=1), flush=True)
        try:
            with open(path, encoding="utf-8") as f:
                results["version"] = next((json.loads(l).get("version") for l in f if '"version"' in l), None)
        except OSError:
            pass
    finally:
        h.stop()
        with open(os.path.join(root, "results.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
        print("results", os.path.join(root, "results.json"), "version", results["version"])


if __name__ == "__main__":
    main()
