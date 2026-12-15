@echo off
chcp 65001 >nul
title LBG Studios - Install Inkling 2 Mini 26B-A3.4B GPU (Win .10)
echo =====================================================================
echo   Installation Inkling 2 Mini Abliterated (MoE 26.4B / 3.4B actifs)
echo   RTX 3060 12 Go + offload experts RAM + auto-upgrade llama b13267
echo =====================================================================
echo   1) UD-Q3_K_XL (13.63 Go) - Recommande (equilibre vitesse/qualite)
echo   2) UD-IQ3_XXS (11.66 Go) - Plus rapide / compact
echo   3) UD-IQ4_XS  (15.73 Go) - Qualite code/vision superieure
echo   4) UD-Q4_K_M  (16.61 Go) - Qualite max (plus d'offload RAM)
echo.
set /p CHOICE="Choix quant [1-4, defaut 1] : "
set QUANT=UD-Q3_K_XL
if "%CHOICE%"=="2" set QUANT=UD-IQ3_XXS
if "%CHOICE%"=="3" set QUANT=UD-IQ4_XS
if "%CHOICE%"=="4" set QUANT=UD-Q4_K_M

echo.
set /p PORTCHOICE="Port cible [8085=prod, 8086=bench cote a cote, defaut 8085] : "
set PORT=8085
if "%PORTCHOICE%"=="8086" set PORT=8086

set /p RUNNOW="Demarrer Inkling 2 Mini sur :%PORT% juste apres le telechargement ? [O/n] : "
if /i "%RUNNOW%"=="n" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_inkling2_win10.ps1" -Quant %QUANT% -Port %PORT%
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_inkling2_win10.ps1" -Quant %QUANT% -Port %PORT% -LaunchNow
)
echo.
pause
