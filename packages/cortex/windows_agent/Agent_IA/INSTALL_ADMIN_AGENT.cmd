@echo off
title Installation Agent_IA Admin (:5006)
echo === Installation de l'instance Agent_IA Admin (:5006) ===
echo (Necessite un clic droit -> Executer en tant qu'administrateur)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_agent_admin_task.ps1"
echo.
pause
