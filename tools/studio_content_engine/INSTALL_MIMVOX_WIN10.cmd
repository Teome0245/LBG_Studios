@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALL_MIMVOX_WIN10.ps1" %*
endlocal
