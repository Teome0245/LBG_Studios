<#
.SYNOPSIS
    Applique la config gagnante Cascade-3-30B-A3B Q4_0 (53.28 tok/s moy., 55.78 code, 15.71 Go RAM)
    dans C:\llama_cpp\start_cascade3_win10.ps1 (:8085) SANS retelchargement ni modification du boot Windows (Option 3 : 0 Go VRAM au boot).
    ASCII pur pour compatibilite Windows PowerShell 5.1.
#>
param(
    [string]$ModelsDir = "E:\llama_models\cascade3",
    [string]$InstallDir = "C:\llama_cpp",
    [int]$Port = 8085,
    [int]$MoeCacheMiB = 7000,
    [int]$CtxSize = 32768,
    [int]$BatchSize = 512,
    [int]$UBatchSize = 512,
    [switch]$StartNow,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$serverExe = Join-Path $InstallDir "llama-server.exe"
if (-not $DryRun -and -not (Test-Path -LiteralPath $serverExe)) {
    throw "llama-server.exe introuvable : $serverExe"
}

$modelPath = ""
if (Test-Path -LiteralPath $ModelsDir) {
    foreach ($pattern in @("*Cascade-3*Q4_0*.gguf", "*Cascade-3*.gguf", "*.gguf")) {
        $match = Get-ChildItem -LiteralPath $ModelsDir -Filter $pattern -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match) {
            $modelPath = $match.FullName
            break
        }
    }
}
if (-not $modelPath) {
    if ($DryRun) {
        $modelPath = Join-Path $ModelsDir "Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf"
    } else {
        throw "Aucun GGUF Cascade-3 trouve dans $ModelsDir"
    }
}

$threads = [Math]::Max(4, [Environment]::ProcessorCount - 2)
$prodLauncher = Join-Path $InstallDir "start_cascade3_win10.ps1"
$logFile = Join-Path $InstallDir "llama-server.log"
$errLogFile = Join-Path $InstallDir "llama-server.err.log"

$prodBody = @"
# Lanceur switchable /llama/switch (profil cascade3 Q4_0 - bench 2026-12-28 : 53.28 tok/s moy.) sur :$Port
# Option 3 respectee : NON lance au boot Windows (demarrage a la demande via /llama/switch ou manuel).
`$ErrorActionPreference = "Stop"
Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
`$argsList = @(
  "-m", "$modelPath",
  "-a", "cascade3,cascade-3-30b-a3b,Nemotron-Labs-Cascade-3-30B-A3B",
  "--host", "0.0.0.0",
  "--port", "$Port",
  "-ngl", "99",
  "--cpu-moe",
  "--moe-cache-mib", "$MoeCacheMiB",
  "--moe-cache-cpu-share", "0.9",
  "--load-mode", "none",
  "-fit", "off",
  "-c", "$CtxSize",
  "-b", "$BatchSize",
  "-ub", "$UBatchSize",
  "-t", "$threads",
  "--flash-attn", "on",
  "--jinja",
  "-np", "1",
  "--temp", "1.0",
  "--top-p", "0.95",
  "--sleep-idle-seconds", "300"
)
Start-Process -FilePath "$serverExe" -ArgumentList `$argsList -WindowStyle Hidden -RedirectStandardOutput "$logFile" -RedirectStandardError "$errLogFile"
Start-Sleep -Seconds 4
Write-Host "[OK] llama-server cascade3 Q4_0 demarre sur :$Port (logs: $logFile / $errLogFile)." -ForegroundColor Green
"@

if ($DryRun) {
    Write-Host "[DRY-RUN] Ecrirait : $prodLauncher (model=$modelPath, cache=$MoeCacheMiB MiB, ctx=$CtxSize, b=$BatchSize, ub=$UBatchSize, t=$threads, fa=on, port=$Port)"
    exit 0
}

if (Test-Path -LiteralPath $prodLauncher) {
    Copy-Item -Force -LiteralPath $prodLauncher -Destination "$prodLauncher.bak"
    Write-Host "[OK] Backup : $prodLauncher.bak"
}
Set-Content -LiteralPath $prodLauncher -Value $prodBody -Encoding ASCII
Write-Host "[OK] Lanceur mis a jour : $prodLauncher (cascade3 Q4_0, cache=$MoeCacheMiB MiB, ctx=$CtxSize, t=$threads, fa=on)" -ForegroundColor Green

$ruleName = "Llama-Server Cascade3 LAN $Port"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
    Write-Host "[OK] Regle pare-feu '$ruleName' creee"
} else {
    Write-Host "[OK] Regle pare-feu '$ruleName' deja presente"
}

if ($StartNow) {
    Write-Host "[..] Demarrage immediat Cascade-3 Q4_0 sur :$Port (~185 s chargement)..." -ForegroundColor Cyan
    & $prodLauncher
} else {
    Write-Host "[INFO] Boot 0 Go VRAM conserve. Demarrage a la demande : POST http://192.168.0.10:5005/llama/switch {`"profile`":`"cascade3`"}" -ForegroundColor Yellow
}
