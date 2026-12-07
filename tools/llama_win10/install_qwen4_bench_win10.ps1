<#
.SYNOPSIS
    Kit 1-clic de benchmark Qwen4-35B-A3B (llama.cpp b13043+ CUDA + offload hybride GPU/RAM) sur Windows .10.
    Preservé : ne touche ni a C:\llama_cpp\start_llama_server.ps1 (:8085 gemma4-e4b-96k) ni a Ollama.
#>
param(
    [ValidateSet("UD-IQ3_XXS", "UD-Q3_K_XL", "UD-IQ2_XXS")]
    [string]$Quant = "UD-IQ3_XXS",
    [switch]$WithVision,
    [string]$ModelsDir = "E:\llama_models\qwen4",
    [string]$InstallDir = "C:\llama_cpp",
    [int]$Port = 8086,
    [switch]$UpdateLlamaServer
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Download-Resumable {
    param([string]$Url, [string]$DestPath, [long]$ExpectedBytes, [string]$Label)
    $parent = Split-Path -Parent $DestPath
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    if (Test-Path $DestPath) {
        $existingSize = (Get-Item $DestPath).Length
        if ($ExpectedBytes -gt 0 -and $existingSize -eq $ExpectedBytes) {
            Write-Host "[OK] Deja present et complet : $Label ($([math]::Round($existingSize / 1GB, 2)) Go)" -ForegroundColor Green
            return
        }
        Write-Host "[..] Reprise : $Label ($([math]::Round($existingSize / 1MB, 1)) Mo)" -ForegroundColor Yellow
    } else {
        Write-Host "[..] Telechargement : $Label ($([math]::Round($ExpectedBytes / 1GB, 2)) Go)..." -ForegroundColor Cyan
    }
    & curl.exe -L -C - --retry 5 --retry-delay 3 --fail --progress-bar -o $DestPath $Url
    if ($LASTEXITCODE -ne 0) {
        throw "Echec curl.exe ($LASTEXITCODE) pour $Label"
    }
    $finalSize = (Get-Item $DestPath).Length
    if ($ExpectedBytes -gt 0 -and $finalSize -ne $ExpectedBytes) {
        throw "Taille inattendue pour $Label : recu $finalSize, attendu $ExpectedBytes"
    }
    Write-Host "[OK] Valide : $Label ($([math]::Round($finalSize / 1GB, 2)) Go)" -ForegroundColor Green
}

New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

# 1. Verifier/Mettre a jour llama-server.exe (>= b13043 / v1.1.1 requis pour Qwen4)
$serverExe = Join-Path $InstallDir "llama-server.exe"
$needsUpdate = $UpdateLlamaServer -or (-not (Test-Path $serverExe))
if ((Test-Path $serverExe) -and (-not $needsUpdate)) {
    $verOut = (& $serverExe --version 2>&1) -join " "
    if ($verOut -match 'build\s+(\d+)') {
        $buildNum = [int]$Matches[1]
        Write-Host "[INFO] llama-server.exe actuel : build $buildNum"
        if ($buildNum -lt 13000) {
            Write-Host "[INFO] Build < 13000 (Qwen4 requiert >= 1.1.1 / b13000+) -> mise a jour b13043..." -ForegroundColor Yellow
            $needsUpdate = $true
        }
    } else {
        $needsUpdate = $true
    }
}

if ($needsUpdate) {
    $dlDir = Join-Path $InstallDir "downloads"
    New-Item -ItemType Directory -Force -Path $dlDir | Out-Null
    $assets = @(
        @{
            Name = "cudart-llama-bin-win-cuda-12.4-x64.zip"
            Url  = "https://github.com/ggml-org/llama.cpp/releases/download/b13043/cudart-llama-bin-win-cuda-12.4-x64.zip"
        },
        @{
            Name = "llama-b13043-bin-win-cuda-12.4-x64.zip"
            Url  = "https://github.com/ggml-org/llama.cpp/releases/download/b13043/llama-b13043-bin-win-cuda-12.4-x64.zip"
        }
    )
    foreach ($a in $assets) {
        $zp = Join-Path $dlDir $a.Name
        Write-Host "[..] Telechargement $($a.Name)..." -ForegroundColor Cyan
        & curl.exe -L -C - --retry 3 --fail -o $zp $a.Url
        if ($LASTEXITCODE -ne 0) { throw "Echec telechargement $($a.Name)" }
        Expand-Archive -Path $zp -DestinationPath $InstallDir -Force
    }
    if (-not (Test-Path $serverExe)) {
        $nested = Get-ChildItem -Path $InstallDir -Filter "llama-server.exe" -Recurse -File | Select-Object -First 1
        if ($nested) {
            Copy-Item -Force (Join-Path $nested.DirectoryName "*") $InstallDir -Recurse
        }
    }
    if (-not (Test-Path $serverExe)) { throw "llama-server.exe introuvable apres extraction" }
    Write-Host "[OK] llama-server.exe b13043 CUDA pret dans $InstallDir" -ForegroundColor Green
}

# 2. Catalogue exact (tailles HTTP HEAD verifiees sur unsloth/Qwen4-35B-A3B-GGUF)
$shardsByQuant = @{
    "UD-IQ3_XXS" = @(
        @{ File = "Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf"; Sub = "UD-IQ3_XXS"; Bytes = 17214963808 },
        @{ File = "Qwen4-35B-A3B-UD-IQ3_XXS-00002-of-00002.gguf"; Sub = "UD-IQ3_XXS"; Bytes = 11520258240 }
    )
    "UD-Q3_K_XL" = @(
        @{ File = "Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf"; Sub = "UD-Q3_K_XL"; Bytes = 19360743520 },
        @{ File = "Qwen4-35B-A3B-UD-Q3_K_XL-00002-of-00002.gguf"; Sub = "UD-Q3_K_XL"; Bytes = 11520258240 }
    )
    "UD-IQ2_XXS" = @(
        @{ File = "Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"; Sub = "UD-IQ2_XXS"; Bytes = 11876524128 },
        @{ File = "Qwen4-35B-A3B-UD-IQ2_XXS-00002-of-00002.gguf"; Sub = "UD-IQ2_XXS"; Bytes = 11520258240 }
    )
}

$selectedShards = $shardsByQuant[$Quant]
foreach ($s in $selectedShards) {
    $url = "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/$($s.Sub)/$($s.File)"
    $dest = Join-Path $ModelsDir $s.File
    Download-Resumable -Url $url -DestPath $dest -ExpectedBytes $s.Bytes -Label $s.File
}

$mmprojArg = ""
if ($WithVision) {
    $mmDest = Join-Path $ModelsDir "mmproj-F16.gguf"
    Download-Resumable -Url "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/mmproj-F16.gguf" -DestPath $mmDest -ExpectedBytes 899283200 -Label "mmproj-F16.gguf"
    $mmprojArg = " --mmproj `"$mmDest`""
}

# 3. Pare-feu LAN TCP $Port
$ruleName = "Llama-Server Qwen4 Bench LAN $Port"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
    Write-Host "[OK] Regle pare-feu '$ruleName' creee"
}

# 4. Generer C:\llama_cpp\start_qwen4_bench.ps1 (ne touche pas a :8085 gemma4)
$firstShard = Join-Path $ModelsDir $selectedShards[0].File
$startScript = Join-Path $InstallDir "start_qwen4_bench.ps1"
$scriptBody = @"
# Lanceur benchmark Qwen4-35B-A3B ($Quant) sur :$Port (offload hybride RTX 3060 12 Go + RAM)
`$ErrorActionPreference = "Stop"
& "$serverExe" ``
  -m "$firstShard"$mmprojArg ``
  -a "qwen4-35b-a3b,unsloth/Qwen4-35B-A3B-GGUF" ``
  --host 0.0.0.0 ``
  --port $Port ``
  -ngl 99 ``
  --override-tensor ".ffn_.*_exps.=CPU" ``
  -c 32768 ``
  -ctk q8_0 -ctv q8_0 ``
  --flash-attn on ``
  --jinja ``
  -np 1 ``
  --sleep-idle-seconds 300
"@
Set-Content -Path $startScript -Value $scriptBody -Encoding UTF8

Write-Host ""
Write-Host "=== Pret pour le benchmark Qwen4 ($Quant) ===" -ForegroundColor Green
Write-Host "1) Lance sur .10 : powershell -ExecutionPolicy Bypass -File `"$startScript`""
Write-Host "2) Depuis .143   : python3 tools/bench_qwen4_vs_local.py --targets 110,10,qwen4_10"
