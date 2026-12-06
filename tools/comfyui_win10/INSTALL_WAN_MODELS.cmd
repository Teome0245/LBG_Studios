@echo off
title LBG Studios - Installation Wan 2.2 TI2V 5B + Wan 2.1 VACE (ComfyUI .10)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_wan_models.ps1" %*
echo.
pause
