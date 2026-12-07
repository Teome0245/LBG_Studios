<#
.SYNOPSIS
  Installation sécurisée sur Windows .10 (RTX 3060 12 Go) :
    1) Soup CLI (MakazhanAlpamys/Soup) dans E:\Soup\.venv
    2) ComfyUI-GGUF (city96/ComfyUI-GGUF) dans C:\Users\sdesh\ComfyUI\custom_nodes
    3) Optionnel (-DownloadModel) : Z-Image-Turbo Q4_K_M GGUF (~5 Go, Alibaba/Qwen)
#>
param(
    [string]$SoupRoot = "E:\Soup",
    [string]$ComfyRoot = "C:\Users\sdesh\ComfyUI",
    [switch]$DownloadModel
)

$ErrorActionPreference = "Stop"

Write-Host "=== 1. Verification espace disque (C: et E:) ===" -ForegroundColor Cyan
foreach ($drive in @("C", "E")) {
    $d = Get-PSDrive -Name $drive -ErrorAction SilentlyContinue
    if ($d) {
        $freeGB = [math]::Round($d.Free / 1GB, 2)
        Write-Host ("  Disque {0}: -> {1} Go libres" -f $drive, $freeGB)
    } else {
        Write-Warning ("Disque {0}: introuvable." -f $drive)
    }
}

Write-Host "`n=== 2. Installation Soup (fine-tuning 8B low-VRAM) dans $SoupRoot ===" -ForegroundColor Cyan
$pyExe = @(
    "C:\Python\Python311\python.exe",
    "C:\Python\Python312\python.exe",
    "C:\Users\sdesh\AppData\Local\Programs\Python\Python311\python.exe",
    "C:\Users\sdesh\AppData\Local\Programs\Python\Python312\python.exe",
    "C:\Users\sdesh\ComfyUI\venv\Scripts\python.exe",
    "C:\Users\sdesh\ComfyUI\.venv\Scripts\python.exe",
    "C:\Python\Python314\python.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $pyExe) {
    foreach ($cmdName in @("python", "python3")) {
        $found = Get-Command $cmdName -ErrorAction SilentlyContinue
        if ($found) { $pyExe = $found.Source; break }
    }
}
if (-not $pyExe) { throw "Aucun interpreteur Python trouve sur .10 (verifiez C:\Python\ ou ComfyUI\venv)." }
$ver = & $pyExe --version 2>&1
Write-Host "  Python detecte ($pyExe) : $ver"

New-Item -ItemType Directory -Force -Path $SoupRoot | Out-Null
$soupVenv = Join-Path $SoupRoot ".venv"
$soupPy = Join-Path $soupVenv "Scripts\python.exe"
$soupBin = Join-Path $soupVenv "Scripts\soup.exe"

if (-not (Test-Path $soupPy)) {
    Write-Host "  Creation du venv $soupVenv ..."
    & $pyExe -m venv $soupVenv
}
Write-Host "  Mise a jour pip + installation soup-cli[train] ..."
& $soupPy -m pip install --upgrade pip
& $soupPy -m pip install "soup-cli[train]"
Write-Host "  Verification soup --help :"
& $soupBin --help | Select-Object -First 15

Write-Host "`n=== 3. Installation ComfyUI-GGUF dans $ComfyRoot ===" -ForegroundColor Cyan
if (-not (Test-Path $ComfyRoot)) {
    Write-Warning "ComfyUI introuvable dans $ComfyRoot - etape ComfyUI ignoree."
} else {
    $customNodes = Join-Path $ComfyRoot "custom_nodes"
    $ggufDir = Join-Path $customNodes "ComfyUI-GGUF"
    if (-not (Test-Path $ggufDir)) {
        Write-Host "  Clone de city96/ComfyUI-GGUF ..."
        git clone https://github.com/city96/ComfyUI-GGUF.git $ggufDir
    } else {
        Write-Host "  ComfyUI-GGUF deja present -> git pull"
        git -C $ggufDir pull --ff-only
    }

    # Trouve le Python utilisé par ComfyUI (venv local ou Python 3.11)
    $comfyPy = @(
        (Join-Path $ComfyRoot "venv\Scripts\python.exe"),
        (Join-Path $ComfyRoot ".venv\Scripts\python.exe"),
        "C:\Python\Python311\python.exe",
        "C:\Users\sdesh\AppData\Local\Programs\Python\Python311\python.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1

    $reqFile = Join-Path $ggufDir "requirements.txt"
    if ($comfyPy -and (Test-Path $reqFile)) {
        Write-Host "  Installation requirements ComfyUI-GGUF avec $comfyPy ..."
        & $comfyPy -m pip install -r $reqFile
    } else {
        Write-Warning "Python ComfyUI non detecte automatiquement : lancez pip install -r $reqFile dans l env ComfyUI."
    }

    Write-Host "`n=== 4. Modele Z-Image-Turbo Q4_K_M GGUF (~5 Go, Alibaba/Qwen) ===" -ForegroundColor Cyan
    $unetDir = Join-Path $ComfyRoot "models\unet"
    New-Item -ItemType Directory -Force -Path $unetDir | Out-Null
    $modelDest = Join-Path $unetDir "z_image_turbo-Q4_K_M.gguf"
    $modelUrl = "https://huggingface.co/jayn7/Z-Image-Turbo-GGUF/resolve/main/z_image_turbo-Q4_K_M.gguf"

    if (Test-Path $modelDest) {
        Write-Host "  Deja telecharge : $modelDest" -ForegroundColor Green
    } elseif ($DownloadModel) {
        Write-Host "  Telechargement (~5 Go) vers $modelDest ..."
        curl.exe -L --fail --continue-at - -o $modelDest $modelUrl
        Write-Host "  Telechargement termine ! Redemarrez ComfyUI pour activer UnetLoaderGGUF." -ForegroundColor Green
    } else {
        Write-Host "  Pret a telecharger (~5 Go). Relancez avec -DownloadModel ou executez :"
        Write-Host "  curl.exe -L -o `"$modelDest`" `"$modelUrl`"" -ForegroundColor Yellow
    }
}

Write-Host "`nTermine." -ForegroundColor Green
