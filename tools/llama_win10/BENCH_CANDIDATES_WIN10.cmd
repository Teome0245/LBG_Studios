@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bench_candidates_win10.ps1" %*
pause
