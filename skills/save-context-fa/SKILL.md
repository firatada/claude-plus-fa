---
name: save-context-fa
description: Save everything this session knows to the project's documents before a manual /compact or a new session - commit verified work, write memory.md, trials.md, decisions and handoff.md - then say it is safe to type /compact. Use when the user types /save-context-fa.
---

# save-context-fa

`/compact` only shortens the conversation; it writes nothing. Run this first, so nothing that lives only in the conversation is lost.

1. Follow the context-warning steps of the user's own setup when it has them (the doc their CLAUDE.md names for a context warning) exactly. Otherwise these:
   - commit the work that is verified; never commit half-done work;
   - `memory.md` (or its `memory/<topic>.md`): current state, new files, commands, ports, open questions, each fact rewritten in place;
   - attempts not yet written, with their results, to `trials.md` in that attempt's folder;
   - decisions and why to the project's own decisions doc if it has one, else the decision timeline in `handoff.md`;
   - a decision that is also a standing rule: listed in `handoff.md` under "Rules to propose", not written;
   - `handoff.md`: goal, current focus, decision timeline, abandoned approaches, work in flight, the exact next step; link memory.md, never copy it;
   - commit the documents.
2. Then say, in the chat's language, in two lines: what was written where (files and commit ids), and "Saved. It is safe to type `/compact` now, or to start a new session from handoff.md."
3. Do not run `/compact` yourself (a session cannot) and do not start other work.
