@echo off
title LBG Studios - Synchronisation & Installation Agent_IA (:5005)
echo ========================================================
echo   LBG STUDIOS - REPARATION ET SYNCHRONISATION AGENT IA
echo ========================================================
echo.

set "SOURCE_DIR=%~dp0"
set "TARGET_DIR=C:\Agent_IA"

echo [1/3] Remplacement force des fichiers vers %TARGET_DIR%...
if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

:: Copie forcee SANS /XO pour ecraser les fichiers corrompus/obsoletes de C:\Agent_IA
robocopy "%SOURCE_DIR%." "%TARGET_DIR%" /E /IS /IT /R:1 /W:1 /NDL /NFL /NJH /NJS
copy /y "%SOURCE_DIR%*.py" "%TARGET_DIR%\" >nul
copy /y "%SOURCE_DIR%*.ps1" "%TARGET_DIR%\" >nul
copy /y "%SOURCE_DIR%*.cmd" "%TARGET_DIR%\" >nul
echo     - Synchronisation forcee terminee. Fichiers propres sur C:\Agent_IA.
echo.

echo [2/3] Configuration du demarrage permanent Windows...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%TARGET_DIR%\install_agent_ia_scheduled_tasks.ps1"
echo.

echo [3/3] Demarrage immediat du BootStack Win10 (Agent_IA :5005 + ComfyUI :8188 idle)...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%TARGET_DIR%\boot_win10_stack.ps1"
echo.

echo ========================================================
echo   VERIFICATION DU SERVICE (:5005)
echo ========================================================
timeout /t 3 /nobreak >nul
powershell.exe -NoProfile -Command ^
  "try { " ^
  "  $r = Invoke-RestMethod -Uri 'http://127.0.0.1:5005/healthz' -TimeoutSec 3; " ^
  "  Write-Host '[SUCCES] Agent IA operationnel sur le port 5005 !' -ForegroundColor Green; " ^
  "  Write-Host ('Statut : ' + ($r | ConvertTo-Json -Compress)); " ^
  "} catch { " ^
  "  Write-Host '[ATTENTION] Le port 5005 n a pas encore repondu.' -ForegroundColor Yellow; " ^
  "}"

echo.
echo ========================================================
echo Termine !
echo ========================================================
pause
