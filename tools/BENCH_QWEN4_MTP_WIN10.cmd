@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0llama_win10\bench_qwen4_mtp_win10.ps1" %*
pause
