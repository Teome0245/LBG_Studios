<#
.SYNOPSIS
  Installe Inkling 2 Mini (26.4B MoE / 3.4B actifs, texte + vision) abliterated sur Windows .10 (RTX 3060 12 Go + offload RAM).
  Met a jour llama-server.exe vers b13267 CUDA (>= b13129 requis pour inkling2-loop) et genere C:\llama_cpp\start_inkling2_win10.ps1.
#>
param(
    [ValidateSet("UD-IQ3_XXS", "UD-Q3_K_XL", "UD-IQ4_XS", "UD-Q4_K_M")]
    [string]$Quant = "UD-Q3_K_XL",
    [switch]$SkipVision,
    [switch]$WithDraft,
    [string]$ModelDir = "E:\LLM_Models\inkling2-mini-abliterated",
    [string]$LlamaDir = "C:\llama_cpp",
    [int]$Port = 8085,
    [int]$CtxSize = 32768,
    [switch]$LaunchNow,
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
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & curl.exe -L -C - --retry 5 --retry-delay 3 --fail --progress-bar -o $DestPath $Url
        $curlCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($curlCode -ne 0) {
        throw "Echec curl.exe ($curlCode) pour $Label"
    }
    $finalSize = (Get-Item $DestPath).Length
    if ($ExpectedBytes -gt 0 -and $finalSize -ne $ExpectedBytes) {
        throw "Taille inattendue pour $Label : recu $finalSize, attendu $ExpectedBytes"
    }
    Write-Host "[OK] Valide : $Label ($([math]::Round($finalSize / 1GB, 2)) Go)" -ForegroundColor Green
}

Write-Host "=== 1. Verification disque E: ===" -ForegroundColor Cyan
$eDrive = Get-PSDrive -Name E -ErrorAction SilentlyContinue
if ($eDrive) {
    $freeGB = [math]::Round($eDrive.Free / 1GB, 2)
    Write-Host "  Disque E: -> $freeGB Go libres"
    if ($freeGB -lt 20) { throw "Moins de 20 Go libres sur E: ($freeGB Go)." }
}

New-Item -ItemType Directory -Force -Path $ModelDir | Out-Null
New-Item -ItemType Directory -Force -Path $LlamaDir | Out-Null

# 2. Verifier / mettre a jour llama-server.exe (>= b13129 requis pour inkling2-loop -> b13267)
Write-Host "`n=== 2. Verification llama-server.exe (>= b13129 requis) ===" -ForegroundColor Cyan
$serverExe = Get-ChildItem -Path $LlamaDir -Filter "llama-server.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $serverExe) {
    $serverExe = Join-Path $LlamaDir "llama-server.exe"
}
$serverDir = Split-Path -Parent $serverExe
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
        Write-Host "  llama-server.exe actuel : build $buildNum"
        if ($buildNum -lt 13129) {
            Write-Host "  Build < 13129 (Inkling 2 requiert >= b13129) -> mise a jour b13267..." -ForegroundColor Yellow
            $needsUpdate = $true
        }
    } else {
        $needsUpdate = $true
    }
}

if ($needsUpdate) {
    Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    if (Test-Path $serverExe) {
        Copy-Item -Force $serverExe "$serverExe.bak"
        Write-Host "  Sauvegarde creee : $serverExe.bak" -ForegroundColor Yellow
    }
    $dlDir = Join-Path $LlamaDir "downloads"
    New-Item -ItemType Directory -Force -Path $dlDir | Out-Null
    $assets = @(
        @{
            Name = "cudart-llama-bin-win-cuda-12.4-x64.zip"
            Url  = "https://github.com/ggml-org/llama.cpp/releases/download/b13267/cudart-llama-bin-win-cuda-12.4-x64.zip"
        },
        @{
            Name = "llama-b13267-bin-win-cuda-12.4-x64.zip"
            Url  = "https://github.com/ggml-org/llama.cpp/releases/download/b13267/llama-b13267-bin-win-cuda-12.4-x64.zip"
        }
    )
    foreach ($a in $assets) {
        $zp = Join-Path $dlDir $a.Name
        Write-Host "  [..] Telechargement $($a.Name)..." -ForegroundColor Cyan
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & curl.exe -L -C - --retry 3 --fail -o $zp $a.Url
            $curlCode = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevEap
        }
        if ($curlCode -ne 0) { throw "Echec telechargement $($a.Name) ($curlCode)" }
        Expand-Archive -Path $zp -DestinationPath $LlamaDir -Force
    }
    $rootServer = Join-Path $LlamaDir "llama-server.exe"
    if (-not (Test-Path $rootServer)) {
        $nested = Get-ChildItem -Path $LlamaDir -Filter "llama-server.exe" -Recurse -File | Select-Object -First 1
        if ($nested) {
            Copy-Item -Force (Join-Path $nested.DirectoryName "*") $LlamaDir -Recurse
        }
    }
    $serverExe = $rootServer
    if (-not (Test-Path $serverExe)) { throw "llama-server.exe introuvable apres extraction b13267" }
    Write-Host "[OK] llama-server.exe b13267 CUDA pret : $serverExe" -ForegroundColor Green
}

# 3. Catalogue verifie huihui-ai/Huihui-Inkling-2-Mini-abliterated-GGUF (unsloth)
Write-Host "`n=== 3. Telechargement Inkling 2 Mini ($Quant) ===" -ForegroundColor Cyan
$hfBase = "https://huggingface.co/huihui-ai/Huihui-Inkling-2-Mini-abliterated-GGUF/resolve/main/unsloth"
$catalog = @{
    "UD-IQ3_XXS" = @{ File = "Inkling-2-Mini-UD-IQ3_XXS.gguf"; Bytes = 11663310912 }
    "UD-Q3_K_XL" = @{ File = "Inkling-2-Mini-UD-Q3_K_XL.gguf"; Bytes = 13631779424 }
    "UD-IQ4_XS"  = @{ File = "Inkling-2-Mini-UD-IQ4_XS.gguf";  Bytes = 15733756640 }
    "UD-Q4_K_M"  = @{ File = "Inkling-2-Mini-UD-Q4_K_M.gguf";  Bytes = 16610544736 }
}
$selected = $catalog[$Quant]
$modelDest = Join-Path $ModelDir $selected.File
Download-Resumable -Url "$hfBase/$($selected.File)" -DestPath $modelDest -ExpectedBytes $selected.Bytes -Label $selected.File

$mmprojDest = ""
if (-not $SkipVision) {
    $mmprojDest = Join-Path $ModelDir "mmproj-BF16.gguf"
    Download-Resumable -Url "$hfBase/mmproj-BF16.gguf" -DestPath $mmprojDest -ExpectedBytes 641805760 -Label "mmproj-BF16.gguf"
}

$draftDest = ""
if ($WithDraft) {
    $draftDest = Join-Path $ModelDir "dspark-Inkling-2-Mini-Q8_0.gguf"
    Download-Resumable -Url "$hfBase/dspark-Inkling-2-Mini-Q8_0.gguf" -DestPath $draftDest -ExpectedBytes 503889952 -Label "dspark-Inkling-2-Mini-Q8_0.gguf"
}

# 4. Pare-feu LAN si port != 8085
if ($Port -ne 8085) {
    $ruleName = "Llama-Server Inkling2 LAN $Port"
    if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/24 -Action Allow | Out-Null
        Write-Host "[OK] Regle pare-feu '$ruleName' creee" -ForegroundColor Green
    }
}

# 5. Generer C:\llama_cpp\start_inkling2_win10.ps1
$launcherPath = Join-Path $LlamaDir "start_inkling2_win10.ps1"
$stopBlock = ""
if ($Port -eq 8085) {
    $stopBlock = @"
Get-Process -Name "llama-server" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
"@
} else {
    $stopBlock = @"
# Port $Port dedie bench : arrete uniquement le listener de ce port (conserve :8085)
`$oldProcs = Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue | Where-Object { `$_.CommandLine -match '--port[\s"]+$Port\b' }
foreach (`$p in `$oldProcs) {
    Write-Host "  Arret ancien llama-server :$Port (PID `$(`$p.ProcessId))..." -ForegroundColor Yellow
    Stop-Process -Id `$p.ProcessId -Force -ErrorAction SilentlyContinue
}
if (`$oldProcs) { Start-Sleep -Seconds 2 }
"@
}

$optionalArgsLines = @()
if ($mmprojDest) {
    $optionalArgsLines += '    "--mmproj", "' + $mmprojDest + '",'
}
if ($draftDest) {
    $optionalArgsLines += '    "-md", "' + $draftDest + '",'
}
$optionalArgsBlock = ""
if ($optionalArgsLines.Count -gt 0) {
    $optionalArgsBlock = ($optionalArgsLines -join "`n") + "`n"
}

$logSuffix = if ($Port -eq 8085) { "" } else { "-$Port" }
$launcherContent = @"
# Lanceur Inkling 2 Mini 26.4B-A3.4B Abliterated ($Quant, offload experts RAM + RTX 3060 12 Go) sur :$Port
param([int]`$Ctx = $CtxSize)

$stopBlock

`$exe = "$serverExe"
`$model = "$modelDest"

`$argsList = @(
    "-m", `$model,
$optionalArgsBlock    "-a", "inkling2-mini:latest,huihui_ai/inkling-2-mini-abliterated",
    "--host", "0.0.0.0",
    "--port", "$Port",
    "-c", "`$Ctx",
    "-np", "1",
    "-ngl", "99",
    "--override-tensor", "blk\.([0-5]|1[89]|2[0-3])\.ffn_.*_exps.=CPU",
    "-ub", "256",
    "--flash-attn", "on",
    "-ctk", "q4_0",
    "-ctv", "q4_0",
    "--cache-reuse", "256",
    "--sleep-idle-seconds", "300",
    "--reasoning-budget", "0",
    "--jinja"
)

Write-Host "Demarrage llama-server (Inkling 2 Mini $Quant, ctx=`$Ctx, port $Port, arriere-plan)..." -ForegroundColor Cyan
Start-Process -FilePath `$exe -ArgumentList `$argsList -WindowStyle Hidden -RedirectStandardOutput "$LlamaDir\llama-server$logSuffix.log" -RedirectStandardError "$LlamaDir\llama-server$logSuffix.err.log"
Start-Sleep -Seconds 4
Write-Host "[OK] llama-server inkling2-mini demarre en arriere-plan sur :$Port (logs: $LlamaDir\llama-server$logSuffix.log)." -ForegroundColor Green
"@

Set-Content -Path $launcherPath -Value $launcherContent -Encoding ASCII
Write-Host "[OK] Lanceur cree : $launcherPath" -ForegroundColor Green

if ($LaunchNow) {
    Write-Host "`n=== 4. Demarrage immediat sur :$Port ===" -ForegroundColor Cyan
    & $launcherPath -Ctx $CtxSize
}

Write-Host "`nTermine ! Pour bencher depuis .143 :" -ForegroundColor Green
if ($Port -eq 8086) {
    Write-Host "  python3 tools/bench_qwen4_vs_local.py --targets 110,10,inkling2_10" -ForegroundColor Yellow
} else {
    Write-Host "  python3 tools/bench_qwen4_vs_local.py --targets 110,10" -ForegroundColor Yellow
}
