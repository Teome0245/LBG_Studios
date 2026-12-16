@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0llama_win10\install_strata_qwen4_win10.ps1" -Pack balanced %*
pause
