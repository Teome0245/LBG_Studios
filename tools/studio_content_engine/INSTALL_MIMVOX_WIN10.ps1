<#
.SYNOPSIS
    Installation 1-clic de Mimvox v0.13.3 sur Windows .10 (RTX 3060) — Option 3 respectee (0 Go VRAM au boot).
    N'ajoute JAMAIS Mimvox au demarrage Windows. Lancer `mimvox-server.exe` manuellement ou a la demande.
#>
param(
    [string]$Version = "v0.13.3",
    [string]$AssetName = "Mimvox_0.13.3_x64-setup.exe",
    [string]$DownloadDir = "$env:TEMP\lbg_mimvox",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Url = "https://github.com/tarpetos/mimvox/releases/download/$Version/$AssetName"
$Installer = Join-Path $DownloadDir $AssetName

if ($DryRun) {
    Write-Host "[DRY-RUN] Telechargerait : $Url -> $Installer"
    Write-Host "[DRY-RUN] Lancerait l'installeur sans auto-start Windows (0 Go VRAM au boot)."
    exit 0
}

New-Item -ItemType Directory -Force -Path $DownloadDir | Out-Null
Write-Host "[1/2] Telechargement de Mimvox $Version..."
Invoke-WebRequest -Uri $Url -OutFile $Installer -UseBasicParsing

Write-Host "[2/2] Lancement de l'installeur : $Installer"
Start-Process -FilePath $Installer -Wait

Write-Host ""
Write-Host "[OK] Installation terminee (pas de lancement au boot Windows)."
Write-Host "Pour activer l'API locale (:8765) a la demande :"
Write-Host '  1. Ouvrir Mimvox -> Settings -> API -> Turn on API (activer Local network + copier le token)'
Write-Host '  2. OU sans interface : "C:\Users\$env:USERNAME\AppData\Local\Programs\Mimvox\mimvox-server.exe"'
Write-Host '  3. Puis configurer sur CT .100 : LBG_TTS_PROVIDER=mimvox, LBG_MIMVOX_URL=http://192.168.0.10:8765, LBG_TTS_FALLBACK=piper'
