@echo off
rem Work on API credit: runs a Claude Code worker on the API credit in this folder (cp-worker.py). Part of claude-plus.
python "%USERPROFILE%\.claude\hooks\cp-worker.py" %*
