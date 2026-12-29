@echo off
rem Work on API credit: runs a Claude Code worker on the API credit in this folder (cp-worker.py). Part of claude-plus.
rem PowerShell and cmd run cp-worker.exe beside it when install wrote one (it keeps a \\wsl.localhost folder, which cmd.exe cannot).
python "%USERPROFILE%\.claude\hooks\cp-worker.py" %*
