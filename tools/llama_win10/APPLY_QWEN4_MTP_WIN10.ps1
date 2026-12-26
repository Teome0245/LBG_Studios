<#
.SYNOPSIS
    Applique immediatement la meilleure config Qwen4 mesuree (moe7000_mtp_on : 39.25 tok/s moy., 41.13 code, 46.38 JSON)
    dans C:\llama_cpp\start_qwen4_win10.ps1 (:8085) SANS retelchargement ni modification du boot Windows (Option 3 : 0 Go VRAM au boot).
#>
param(
    [string]$ModelsDir = "E:\llama_models\qwen4",
    [string]$InstallDir = "C:\llama_cpp",
    [int]$Port = 8085,
    [int]$MoeCacheMiB = 7000,
    [int]$CtxSize = 49152,
    [int]$BatchSize = 512,
    [int]$UBatchSize = 512,
    [switch]$WithVision,
    [switch]$StartNow,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$serverExe = Join-Path $InstallDir "llama-server.exe"
if (-not $DryRun -and -not (Test-Path -LiteralPath $serverExe)) {
    throw "llama-server.exe introuvable : $serverExe"
}

$firstShard = ""
if (Test-Path -LiteralPath $ModelsDir) {
    foreach ($pattern in @("*IQ3_XXS*00001*.gguf", "*IQ3_XXS*.gguf", "*00001*.gguf", "*.gguf")) {
        $match = Get-ChildItem -LiteralPath $ModelsDir -Filter $pattern -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match) {
            $firstShard = $match.FullName
            break
        }
    }
}
if (-not $firstShard) {
    if ($DryRun) {
        $firstShard = Join-Path $ModelsDir "Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf"
    } else {
        throw "Aucun GGUF Qwen4 trouve dans $ModelsDir"
    }
}

$effectiveCacheMiB = if ($WithVision -and $MoeCacheMiB -eq 7000) { 5800 } else { $MoeCacheMiB }
$threads = [Math]::Max(4, [Environment]::ProcessorCount - 2)
$prodLauncher = Join-Path $InstallDir "start_qwen4_win10.ps1"
$logFile = Join-Path $InstallDir "llama-server.log"
$errLogFile = Join-Path $InstallDir "llama-server.err.log"

$extraLines = ""
if ($WithVision) {
    $mmprojPath = Join-Path $ModelsDir "mmproj-F16.gguf"
    if (-not $DryRun -and -not (Test-Path -LiteralPath $mmprojPath)) {
        throw "mmproj introuvable : $mmprojPath"
    }
    $extraLines += "  `"--mmproj`", `"$mmprojPath`",`n"
    $extraLines += "  `"--image-min-tokens`", `"1024`",`n"
}

$prodBody = @"
# Lanceur switchable /llama/switch (profil qwen4 moe7000_mtp_on - bench 2026-12-26) sur :$Port
# Option 3 respectee : NON lance au boot Windows (demarrage a la demande via /llama/switch ou manuel).
`$ErrorActionPreference = "Stop"
Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
`$argsList = @(
  "-m", "$firstShard",
$extraLines  "--load-mode", "none",
  "--spec-type", "draft-mtp", "--spec-draft-n-max", "2",
  "--reasoning-budget", "0", "--no-reasoning-preserve",
  "-a", "qwen4-35b-a3b,qwen4-35b-a3b-ud-iq3_xxs,unsloth/Qwen4-35B-A3B-GGUF",
  "--host", "0.0.0.0",
  "--port", "$Port",
  "-ngl", "99",
  "--cpu-moe",
  "--moe-cache-mib", "$effectiveCacheMiB",
  "--moe-cache-cpu-share", "0.9",
  "-c", "$CtxSize",
  "-b", "$BatchSize", "-ub", "$UBatchSize",
  "-fit", "off",
  "-ctk", "q8_0", "-ctv", "q8_0",
  "-t", "$threads",
  "--flash-attn", "on",
  "--jinja",
  "-np", "1",
  "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0.0",
  "--sleep-idle-seconds", "300"
)
Start-Process -FilePath "$serverExe" -ArgumentList `$argsList -WindowStyle Hidden -RedirectStandardOutput "$logFile" -RedirectStandardError "$errLogFile"
Start-Sleep -Seconds 4
Write-Host "[OK] llama-server qwen4 moe7000_mtp_on demarre sur :$Port (logs: $logFile / $errLogFile)." -ForegroundColor Green
"@

if ($DryRun) {
    Write-Host "[DRY-RUN] Ecrirait : $prodLauncher (model=$firstShard, cache=$effectiveCacheMiB MiB, ctx=$CtxSize, b=$BatchSize, ub=$UBatchSize, t=$threads, mtp=on, fa=on, port=$Port)"
    exit 0
}

if (Test-Path -LiteralPath $prodLauncher) {
    Copy-Item -Force -LiteralPath $prodLauncher -Destination "$prodLauncher.bak"
    Write-Host "[OK] Backup : $prodLauncher.bak"
}
Set-Content -LiteralPath $prodLauncher -Value $prodBody -Encoding ASCII
Write-Host "[OK] Lanceur mis a jour : $prodLauncher (moe7000_mtp_on, cache=$effectiveCacheMiB MiB, ctx=$CtxSize, t=$threads, mtp=on, fa=on)" -ForegroundColor Green

$ruleName = "Llama-Server Qwen4 LAN $Port"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
    Write-Host "[OK] Regle pare-feu '$ruleName' creee"
} else {
    Write-Host "[OK] Regle pare-feu '$ruleName' deja presente"
}

if ($StartNow) {
    Write-Host "[..] Demarrage immediat Qwen4 moe7000_mtp_on sur :$Port..." -ForegroundColor Cyan
    & $prodLauncher
} else {
    Write-Host "[INFO] Boot 0 Go VRAM conserve. Demarrage a la demande : POST http://192.168.0.10:5005/llama/switch {`"profile`":`"qwen4`"}" -ForegroundColor Yellow
}
