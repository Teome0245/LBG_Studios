@echo off
chcp 65001 >nul
title LBG Studios - Install Gemma 4 12B QAT Abliterated 96k (Win .10)
echo =====================================================================
echo   Gemma 4 12B QAT Abliterated (7.38 Go) -> E:\LLM_Models + :8085
echo =====================================================================
echo.
set /p RUNNOW="Demarrer gemma4-12b-96k sur :8085 juste apres le telechargement ? [O/n] : "
if /i "%RUNNOW%"=="n" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_gemma4_12b_96k.ps1"
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_gemma4_12b_96k.ps1" -LaunchNow
)
echo.
pause
