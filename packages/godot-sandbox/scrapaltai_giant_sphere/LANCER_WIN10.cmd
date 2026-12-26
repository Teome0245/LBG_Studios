@echo off
setlocal
set "GODOT_EXE=J:\mmmorpg\Godot_v4.6.3-stable_win64\Godot_v4.6.3-stable_win64.exe"
if not exist "%GODOT_EXE%" (
    set "GODOT_EXE=J:\mmmorpg\Godot_v4.6.1-stable_win64\Godot_v4.6.1-stable_win64.exe"
)
if not exist "%GODOT_EXE%" (
    echo [ERREUR] Godot introuvable : "%GODOT_EXE%"
    pause
    exit /b 1
)
set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
echo Lancement Scrapaltai Giant Sphere 3D...
start "" "%GODOT_EXE%" --path "%PROJECT_DIR%"
if errorlevel 1 (
    echo [ERREUR] Echec du lancement de Godot.
    pause
    exit /b 1
)
