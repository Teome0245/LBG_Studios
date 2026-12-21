# Configure l'AutoLogon Windows 11 securise (LSA Secret chiffre via Microsoft Sysinternals Autologon64.exe).
# - Desactive DevicePasswordLessBuildVersion (Windows Hello only) qui fait sauter l'AutoLogon
# - Zero mot de passe en clair dans Git ou dans le registre
#
# Usage (PowerShell Administrateur) :
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\setup_autologon_win10.ps1

$ErrorActionPreference = "Stop"

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Ce script doit etre execute en PowerShell Administrateur."
}

# 1. Debloquer AutoLogon sous Windows 11 / Windows Hello
$plKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\PasswordLess\Device"
if (-not (Test-Path $plKey)) {
    New-Item -Path $plKey -Force | Out-Null
}
Set-ItemProperty -Path $plKey -Name "DevicePasswordLessBuildVersion" -Type DWord -Value 0
Write-Host "[OK] DevicePasswordLessBuildVersion = 0" -ForegroundColor Green

# 2. Recuperer Sysinternals Autologon64.exe si absent
$toolsDir = "C:\Agent_IA\tools"
$autologonExe = Join-Path $toolsDir "Autologon64.exe"
if (-not (Test-Path $autologonExe)) {
    New-Item -ItemType Directory -Force -Path $toolsDir | Out-Null
    Write-Host "[..] Telechargement de Sysinternals Autologon64.exe..." -ForegroundColor Cyan
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $url = "https://live.sysinternals.com/Autologon64.exe"
    Invoke-WebRequest -Uri $url -OutFile $autologonExe -UseBasicParsing -TimeoutSec 60
    Write-Host "[OK] Telecharge : $autologonExe" -ForegroundColor Green
} else {
    Write-Host "[OK] Deja present : $autologonExe" -ForegroundColor Green
}

# 3. Lancer l'interface officielle (mot de passe stocke chiffre en LSA Secret)
Write-Host ""
Write-Host "Ouverture d'Autologon64.exe :" -ForegroundColor Yellow
Write-Host "  - Verifie Username ($env:USERNAME) et Domain ($env:USERDOMAIN)"
Write-Host "  - Saisis ton mot de passe Windows local (PAS le code PIN Hello)"
Write-Host "  - Clique sur 'Enable'"
Write-Host ""
Start-Process -FilePath $autologonExe -Wait

# 4. Recapitulatif non-sensible (NE JAMAIS lire DefaultPassword)
$wlKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
$wl = Get-ItemProperty -Path $wlKey -ErrorAction SilentlyContinue
Write-Host "=== Etat AutoLogon (non sensible) ===" -ForegroundColor Cyan
Write-Host ("AutoAdminLogon    : " + $wl.AutoAdminLogon)
Write-Host ("DefaultUserName   : " + $wl.DefaultUserName)
Write-Host ("DefaultDomainName : " + $wl.DefaultDomainName)
Write-Host ("DevicePasswordLess: " + (Get-ItemProperty -Path $plKey -Name "DevicePasswordLessBuildVersion" -ErrorAction SilentlyContinue).DevicePasswordLessBuildVersion)
