<#
.SYNOPSIS
    Kit 1-clic de benchmark Qwen4-35B-A3B (llama.cpp b13043+ CUDA + offload hybride GPU/RAM) sur Windows .10.
    Preserve : ne touche ni a C:\llama_cpp\start_llama_server.ps1 (:8085 gemma4-e4b-96k) ni a Ollama.
#>
param(
    [ValidateSet("UD-IQ3_XXS", "UD-Q3_K_XL", "UD-IQ2_XXS")]
    [string]$Quant = "UD-IQ3_XXS",
    [switch]$WithVision,
    [int]$MoeCacheMiB = 0,
    [int]$CtxSize = 49152,
    [int]$BatchSize = 512,
    [int]$UBatchSize = 512,
    [int]$ImageMinTokens = 1024,
    [switch]$EnableThinking,
    [switch]$NoMtp,
    [switch]$UseMmap,
    [string]$CustomModelPath = "",
    [string]$ModelsDir = "E:\llama_models\qwen4",
    [string]$InstallDir = "C:\llama_cpp",
    [int]$Port = 8086,
    [switch]$UpdateLlamaServer,
    [switch]$LaunchNow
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
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & curl.exe -L -C - --retry 5 --retry-delay 3 --fail --progress-bar -o $DestPath $Url
        $curlRc = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($curlRc -ne 0) {
        throw "Echec curl.exe ($curlRc) pour $Label"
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
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $verOut = (& $serverExe --version 2>&1) -join " "
    } finally {
        $ErrorActionPreference = $prevEap
    }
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
    Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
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
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & curl.exe -L -C - --retry 3 --fail -o $zp $a.Url
            $curlRc = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevEap
        }
        if ($curlRc -ne 0) { throw "Echec telechargement $($a.Name) (rc=$curlRc)" }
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
if ($CustomModelPath -and (Test-Path $CustomModelPath)) {
    Write-Host "[OK] Modele Qwen4 local personnalise detecte : $CustomModelPath" -ForegroundColor Green
    $firstShard = $CustomModelPath
} else {
    foreach ($s in $selectedShards) {
        $url = "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/$($s.Sub)/$($s.File)"
        $dest = Join-Path $ModelsDir $s.File
        Download-Resumable -Url $url -DestPath $dest -ExpectedBytes $s.Bytes -Label $s.File
    }
    $firstShard = Join-Path $ModelsDir $selectedShards[0].File
}

$mmprojArg = ""
$visionMinTokensArg = ""
if ($WithVision) {
    $mmDest = Join-Path $ModelsDir "mmproj-F16.gguf"
    Download-Resumable -Url "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/mmproj-F16.gguf" -DestPath $mmDest -ExpectedBytes 899283200 -Label "mmproj-F16.gguf"
    $mmprojArg = " --mmproj `"$mmDest`""
    if ($ImageMinTokens -gt 0) {
        $visionMinTokensArg = " --image-min-tokens $ImageMinTokens"
    }
}

# 3. Pare-feu LAN TCP $Port
$ruleName = "Llama-Server Qwen4 Bench LAN $Port"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
    Write-Host "[OK] Regle pare-feu '$ruleName' creee"
}

# 4. Generer C:\llama_cpp\start_qwen4_bench.ps1 (:$Port) et start_qwen4_win10.ps1 (:8085 switchable)
# Reglage retenu RTX 3060 12 Go (bench 2026-12-26 moe7000_mtp_on : 39.25 tok/s moy., 41.13 code, 46.38 JSON) :
# --cpu-moe --moe-cache-mib 7000 (5800 avec mmproj), --moe-cache-cpu-share 0.9, KV q8_0, ctx 49152, b/ub 512, FA on, draft-mtp n-max 2
$effectiveCacheMiB = if ($MoeCacheMiB -gt 0) { $MoeCacheMiB } elseif ($WithVision) { 5800 } else { 7000 }
$threads = [Math]::Max(4, [Environment]::ProcessorCount - 2)
$loadModeArg = if ($UseMmap) { "" } else { " --load-mode none" }
$reasoningArgs = if ($EnableThinking) { "" } else { " --reasoning-budget 0 --no-reasoning-preserve" }
$mtpArgsBench = if ($NoMtp) { "" } else { " --spec-type draft-mtp --spec-draft-n-max 2" }
$startScript = Join-Path $InstallDir "start_qwen4_bench.ps1"
$scriptBody = @"
# Lanceur benchmark Qwen4-35B-A3B ($Quant) sur :$Port (moe7000_mtp_on: --cpu-moe --moe-cache-mib $effectiveCacheMiB)
`$ErrorActionPreference = "Stop"
Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
& "$serverExe" ``
  -m "$firstShard"$mmprojArg$visionMinTokensArg ``
  -a "qwen4-35b-a3b,qwen4-35b-a3b-ud-iq3_xxs,unsloth/Qwen4-35B-A3B-GGUF" ``
  --host 0.0.0.0 ``
  --port $Port ``
  -ngl 99 ``
  --cpu-moe ``
  --moe-cache-mib $effectiveCacheMiB ``
  --moe-cache-cpu-share 0.9$loadModeArg ``
  -c $CtxSize ``
  -b $BatchSize -ub $UBatchSize ``
  -fit off ``
  -ctk q8_0 -ctv q8_0 ``
  -t $threads ``
  --flash-attn on ``
  --jinja ``
  -np 1$mtpArgsBench$reasoningArgs ``
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 ``
  --sleep-idle-seconds 300
"@
Set-Content -Path $startScript -Value $scriptBody -Encoding ASCII

$prodLauncher = Join-Path $InstallDir "start_qwen4_win10.ps1"
$logFile = Join-Path $InstallDir "llama-server.log"
$errLogFile = Join-Path $InstallDir "llama-server.err.log"
$extraProdLines = ""
if ($WithVision) {
    $mmprojPath = Join-Path $ModelsDir "mmproj-F16.gguf"
    $extraProdLines += "  `"--mmproj`", `"$mmprojPath`",`n"
    if ($ImageMinTokens -gt 0) {
        $extraProdLines += "  `"--image-min-tokens`", `"$ImageMinTokens`",`n"
    }
}
if (-not $UseMmap) {
    $extraProdLines += "  `"--load-mode`", `"none`",`n"
}
if (-not $NoMtp) {
    $extraProdLines += "  `"--spec-type`", `"draft-mtp`", `"--spec-draft-n-max`", `"2`",`n"
}
if (-not $EnableThinking) {
    $extraProdLines += "  `"--reasoning-budget`", `"0`", `"--no-reasoning-preserve`",`n"
}
$prodBody = @"
# Lanceur switchable /llama/switch (profil qwen4 moe7000_mtp_on) sur :8085 (fenetre cachee)
`$ErrorActionPreference = "Stop"
Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
`$argsList = @(
  "-m", "$firstShard",
$extraProdLines  "-a", "qwen4-35b-a3b,qwen4-35b-a3b-ud-iq3_xxs,unsloth/Qwen4-35B-A3B-GGUF",
  "--host", "0.0.0.0",
  "--port", "8085",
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
Write-Host "[OK] llama-server qwen4 moe7000_mtp_on demarre en arriere-plan sur :8085 (logs: $logFile / $errLogFile)." -ForegroundColor Green
"@
Set-Content -Path $prodLauncher -Value $prodBody -Encoding ASCII

if ($LaunchNow) {
    Write-Host "`n=== Demarrage immediat Qwen4 sur :8085 ===" -ForegroundColor Cyan
    & $prodLauncher
}

Write-Host ""
Write-Host "=== Pret pour Qwen4 ($Quant, moe-cache=$effectiveCacheMiB MiB, ctx=$CtxSize) ===" -ForegroundColor Green
Write-Host "1) Bench sur .10 : powershell -ExecutionPolicy Bypass -File `"$startScript`""
Write-Host "2) Switch :8085 : $prodLauncher"
Write-Host "3) Depuis .143   : python3 tools/bench_qwen4_vs_local.py --targets 110,10,qwen4_10"
