@echo off
chcp 65001 >nul
title LBG Studios - Install Soup + ComfyUI-GGUF + Z-Image-Turbo (Win .10)
echo ===============================================================
echo   Installation Soup (E:\Soup\.venv) + ComfyUI-GGUF (Win .10)
echo ===============================================================
echo.
set /p DL="Telecharger aussi Z-Image-Turbo Q4_K_M GGUF (~5 Go) maintenant ? [o/N] : "
if /i "%DL%"=="o" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_soup_and_qwen_image.ps1" -DownloadModel
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows_install_soup_and_qwen_image.ps1"
)
echo.
pause
