@echo off
chcp 65001 >nul
title LBG Studios - Install Qwen Coder 14B GPU (Win .10 :8085)
echo =====================================================================
echo   Installation Qwen Coder 14B GPU (RTX 3060 12 Go -> :8085, 64k)
echo =====================================================================
echo   1) Qwen3-14B IQ4_XS (8.14 Go) - Recommande (code + tool-calling)
echo   2) Qwen2.5-Coder-14B IQ4_XS (8.12 Go) - Specialiste code pur
echo.
set /p CHOICE="Choix [1/2, defaut 1] : "
set VARIANT=qwen3-14b
if "%CHOICE%"=="2" set VARIANT=qwen25-coder-14b

set /p RUNNOW="Demarrer %VARIANT% sur :8085 juste apres le telechargement ? [O/n] : "
if /i "%RUNNOW%"=="n" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_qwen_coder_win10.ps1" -Variant %VARIANT%
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_qwen_coder_win10.ps1" -Variant %VARIANT% -LaunchNow
)
echo.
pause
