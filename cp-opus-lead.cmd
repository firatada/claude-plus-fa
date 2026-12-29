@echo off
rem Opus lead: marks or unmarks the Claude Code session it is run from (cp-opus-lead on or off; cp-worker.py). Part of claude-plus.
python "%USERPROFILE%\.claude\hooks\cp-worker.py" --opus-lead %*
