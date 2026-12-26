@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0APPLY_QWEN4_MTP_WIN10.ps1" %*
echo.
pause
endlocal
