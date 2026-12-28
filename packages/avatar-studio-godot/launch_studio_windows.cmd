@echo off
chcp 65001 > nul
title LBG Avatar & Choreo Studio 3D (Lia + Villa Studio)
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"

set "GODOT_BIN="
for %%P in (
  "C:\Godot\Godot_v4.6.3-stable_win64.exe"
  "C:\Godot\Godot_v4.6-stable_win64.exe"
  "C:\Program Files\Godot\Godot.exe"
  "E:\CraftAnything\CraftAnythingData\engines\godot\Godot_v4.4.1-stable_win64.exe"
) do (
  if exist %%~P if not defined GODOT_BIN set "GODOT_BIN=%%~P"
)

if not defined GODOT_BIN (
  for /f "delims=" %%G in ('where godot 2^>nul') do if not defined GODOT_BIN set "GODOT_BIN=%%G"
)

if not defined GODOT_BIN (
  echo [ERREUR] Aucun binaire Godot trouve. Installez Godot 4.4+ ou definissez GODOT_BIN.
  pause
  exit /b 1
)

echo [LBG Studio 3D] Lancement avec : "%GODOT_BIN%"
echo [LBG Studio 3D] Projet         : "%PROJECT_DIR%"
echo [LBG Studio 3D] Serveur VRM    : http://192.168.0.143:8090
start "" "%GODOT_BIN%" --path "%PROJECT_DIR%" -- --mode cas --stage villa_terrace --avatar Lia_NeonEcho.vrm %*
