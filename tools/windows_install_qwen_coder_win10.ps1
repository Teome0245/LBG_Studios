<#
.SYNOPSIS
  Installe un modele Qwen Coder 14B optimise pour Claude Code GPU sur Windows .10 (RTX 3060 12 Go)
  et cree le lanceur C:\llama_cpp\start_qwen_coder_win10.ps1 (:8085, 64k KV q4_0, --sleep-idle-seconds 300).
  Variantes supportees :
    - qwen3-14b        : unsloth/Qwen3-14B-GGUF (IQ4_XS, 8.14 Go) - recommande (tool-calling + code)
    - qwen25-coder-14b : bartowski/Qwen2.5-Coder-14B-Instruct-GGUF (IQ4_XS, 8.12 Go)
#>
param(
    [ValidateSet("qwen3-14b", "qwen25-coder-14b")]
    [string]$Variant = "qwen3-14b",
    [string]$ModelDir = "E:\LLM_Models\qwen-coder-win10",
    [string]$LlamaDir = "C:\llama_cpp",
    [int]$CtxSize = 65536,
    [switch]$LaunchNow
)

$ErrorActionPreference = "Stop"

Write-Host "=== 1. Verification disque E: ===" -ForegroundColor Cyan
$eDrive = Get-PSDrive -Name E -ErrorAction SilentlyContinue
if ($eDrive) {
    $freeGB = [math]::Round($eDrive.Free / 1GB, 2)
    Write-Host "  Disque E: -> $freeGB Go libres"
    if ($freeGB -lt 12) { throw "Moins de 12 Go libres sur E: ($freeGB Go)." }
}

New-Item -ItemType Directory -Force -Path $ModelDir | Out-Null

if ($Variant -eq "qwen25-coder-14b") {
    $modelFile = "Qwen2.5-Coder-14B-Instruct-IQ4_XS.gguf"
    $modelUrl = "https://huggingface.co/bartowski/Qwen2.5-Coder-14B-Instruct-GGUF/resolve/main/$modelFile"
    $aliases = "qwen-coder-win10:latest,qwen2.5-coder:14b"
    $dedicatedLauncherName = "start_qwen25_coder_win10.ps1"
} else {
    $modelFile = "Qwen3-14B-IQ4_XS.gguf"
    $modelUrl = "https://huggingface.co/unsloth/Qwen3-14B-GGUF/resolve/main/$modelFile"
    $aliases = "qwen-coder-win10:latest,qwen3-14b:latest"
    $dedicatedLauncherName = "start_qwen3_win10.ps1"
}

$modelDest = Join-Path $ModelDir $modelFile

Write-Host "`n=== 2. Telechargement $modelFile (~8.1 Go) ===" -ForegroundColor Cyan
if ((Test-Path $modelDest) -and ((Get-Item $modelDest).Length -gt 7500000000)) {
    Write-Host "  Deja present : $modelDest" -ForegroundColor Green
} else {
    curl.exe -L --fail --continue-at - -o $modelDest $modelUrl
}

Write-Host "`n=== 3. Recherche de llama-server.exe dans $LlamaDir ===" -ForegroundColor Cyan
$llamaExe = Get-ChildItem -Path $LlamaDir -Filter "llama-server.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $llamaExe) {
    Write-Warning "llama-server.exe introuvable dans $LlamaDir - chemin par defaut utilise."
    $llamaExe = Join-Path $LlamaDir "llama-server.exe"
} else {
    Write-Host "  Detecte : $llamaExe" -ForegroundColor Green
}

$launcherPath = Join-Path $LlamaDir "start_qwen_coder_win10.ps1"
$dedicatedLauncherPath = Join-Path $LlamaDir $dedicatedLauncherName
$launcherContent = @"
# Lanceur Qwen Coder 14B GPU (RTX 3060 12 Go) sur :8085 avec liberation VRAM auto (300s)
param([int]`$Ctx = $CtxSize)

Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

`$exe = "$llamaExe"
`$model = "$modelDest"

`$argsList = @(
    "-m", `$model,
    "-a", "$aliases",
    "--host", "0.0.0.0",
    "--port", "8085",
    "-c", "`$Ctx",
    "-np", "1",
    "-ngl", "99",
    "--flash-attn", "on",
    "-ctk", "q4_0",
    "-ctv", "q4_0",
    "--cache-reuse", "256",
    "--sleep-idle-seconds", "300",
    "--reasoning-budget", "0",
    "--jinja"
)

Write-Host "Demarrage llama-server ($Variant, ctx=`$Ctx, port 8085, arriere-plan)..." -ForegroundColor Cyan
Start-Process -FilePath `$exe -ArgumentList `$argsList -WindowStyle Hidden -RedirectStandardOutput "$LlamaDir\llama-server.log" -RedirectStandardError "$LlamaDir\llama-server.err.log"
Start-Sleep -Seconds 4
Write-Host "[OK] llama-server $Variant demarre en arriere-plan sur :8085 (logs: $LlamaDir\llama-server.log)." -ForegroundColor Green
"@

Set-Content -Path $launcherPath -Value $launcherContent -Encoding ASCII
Set-Content -Path $dedicatedLauncherPath -Value $launcherContent -Encoding ASCII
Write-Host "  Lanceurs crees : $dedicatedLauncherPath + $launcherPath" -ForegroundColor Green

if ($LaunchNow) {
    Write-Host "`n=== 4. Demarrage immediat sur :8085 ===" -ForegroundColor Cyan
    & $launcherPath -Ctx $CtxSize
}

Write-Host "`nTermine ! Pour lancer Claude Code sur ce GPU depuis .143 :" -ForegroundColor Green
Write-Host "  python3 tools/claude_queue_runner.py run --backend win10 --all" -ForegroundColor Yellow
