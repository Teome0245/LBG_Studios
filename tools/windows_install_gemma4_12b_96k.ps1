<#
.SYNOPSIS
  Telecharge Huihui-gemma-4-12B-it-qat-q4_0-unquantized-abliterated-Q4_K.gguf (7.38 Go)
  + mmproj-model-bf16.gguf (0.18 Go) sur E:\LLM_Models\gemma4-12b-abliterated
  et cree le lanceur C:\llama_cpp\start_gemma4_12b_96k.ps1 (alias gemma4-12b-96k, 96k KV q4_0).
#>
param(
    [string]$ModelDir = "E:\LLM_Models\gemma4-12b-abliterated",
    [string]$LlamaDir = "C:\llama_cpp",
    [int]$CtxSize = 98304,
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

$baseUrl = "https://huggingface.co/huihui-ai/Huihui-gemma-4-12B-it-qat-q4_0-unquantized-abliterated-GGUF/resolve/main"
$modelFile = "Huihui-gemma-4-12B-it-qat-q4_0-unquantized-abliterated-Q4_K.gguf"
$mmprojFile = "mmproj-model-bf16.gguf"

$modelDest = Join-Path $ModelDir $modelFile
$mmprojDest = Join-Path $ModelDir $mmprojFile

Write-Host "`n=== 2. Telechargement Gemma 4 12B QAT Abliterated Q4_K (7.38 Go) ===" -ForegroundColor Cyan
if ((Test-Path $modelDest) -and ((Get-Item $modelDest).Length -gt 7000000000)) {
    Write-Host "  Deja present : $modelDest" -ForegroundColor Green
} else {
    curl.exe -L --fail --continue-at - -o $modelDest "$baseUrl/$modelFile"
}

Write-Host "`n=== 3. Telechargement mmproj vision (0.18 Go) ===" -ForegroundColor Cyan
if ((Test-Path $mmprojDest) -and ((Get-Item $mmprojDest).Length -gt 100000000)) {
    Write-Host "  Deja present : $mmprojDest" -ForegroundColor Green
} else {
    curl.exe -L --fail --continue-at - -o $mmprojDest "$baseUrl/$mmprojFile"
}

Write-Host "`n=== 4. Recherche de llama-server.exe dans $LlamaDir ===" -ForegroundColor Cyan
$llamaExe = Get-ChildItem -Path $LlamaDir -Filter "llama-server.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $llamaExe) {
    Write-Warning "llama-server.exe introuvable dans $LlamaDir - chemin par defaut utilise."
    $llamaExe = Join-Path $LlamaDir "llama-server.exe"
} else {
    Write-Host "  Detecte : $llamaExe" -ForegroundColor Green
}

$launcherPath = Join-Path $LlamaDir "start_gemma4_12b_96k.ps1"
$launcherContent = @"
# Lanceur Gemma 4 12B QAT Abliterated (96k KV q4_0 + Flash Attention) sur RTX 3060 12 Go
param([int]`$Ctx = $CtxSize)

Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

`$exe = "$llamaExe"
`$model = "$modelDest"
`$mmproj = "$mmprojDest"

`$argsList = @(
    "-m", `$model,
    "--mmproj", `$mmproj,
    "-a", "gemma4-12b-96k:latest,gemma4-e12b-96k:latest,huihui_ai/gemma-4-abliterated:12b-qat",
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
    "--jinja"
)

Write-Host "Demarrage llama-server (Gemma 4 12B Abliterated, ctx=`$Ctx, port 8085, arriere-plan)..." -ForegroundColor Cyan
Start-Process -FilePath `$exe -ArgumentList `$argsList -WindowStyle Hidden -RedirectStandardOutput "$LlamaDir\llama-server.log" -RedirectStandardError "$LlamaDir\llama-server.err.log"
Start-Sleep -Seconds 4
Write-Host "[OK] llama-server gemma4-12b-96k demarre en arriere-plan sur :8085 (logs: $LlamaDir\llama-server.log)." -ForegroundColor Green
"@

Set-Content -Path $launcherPath -Value $launcherContent -Encoding ASCII
Write-Host "  Lanceur cree : $launcherPath" -ForegroundColor Green
Write-Host "  (Votre ancien C:\llama_cpp\start_llama_server.ps1 pour e4b reste intact.)"

if ($LaunchNow) {
    Write-Host "`n=== 5. Demarrage immediat sur :8085 ===" -ForegroundColor Cyan
    & $launcherPath -Ctx $CtxSize
}

Write-Host "`nTermine !" -ForegroundColor Green
