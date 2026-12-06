# Installateur 1-clic des modeles 3D Props (Hunyuan3D-2.1 natif + notice Direct3D-V3 isole) sur .10
# Usage depuis Windows (.10) :
#   Double-clic sur A:\LBG_Studios\tools\comfyui_win10\INSTALL_3D_PROPS_MODELS.cmd
#   ou : powershell -ExecutionPolicy Bypass -File A:\LBG_Studios\tools\comfyui_win10\install_3d_props_models.ps1
# Options :
#   -ModelsDir "E:\ComfyUI_models"
#   -ComfyDir  "C:\Users\sdesh\ComfyUI"
#   -LiteV20               (telecharge hunyuan3d-dit-v2_fp16.safetensors 4.59 Go en complement)
#   -InstallDirect3DV3     (verifie Python/CUDA et affiche la procedure isolee sans casser Wan 2.2)

param(
    [string]$ModelsDir = "",
    [string]$ComfyDir = "",
    [switch]$LiteV20,
    [switch]$InstallDirect3DV3
)

$ErrorActionPreference = "Stop"

function Resolve-ComfyDir {
    param([string]$Requested)
    $candidates = @()
    if ($Requested) { $candidates += $Requested }
    if ($env:COMFYUI_DIR) { $candidates += $env:COMFYUI_DIR }

    $envFile = "C:\Agent_IA\desktop.env"
    if (Test-Path $envFile) {
        Get-Content -LiteralPath $envFile -Encoding UTF8 | ForEach-Object {
            if ($_ -match '^\s*LBG_COMFYUI_ROOT\s*=\s*(.+)$') {
                $candidates += $Matches[1].Trim()
            }
        }
    }

    $candidates += @(
        (Join-Path $env:USERPROFILE "ComfyUI"),
        "C:\Users\sdesh\ComfyUI",
        "E:\ComfyUI",
        "E:\ComfyUI_windows_portable\ComfyUI",
        "C:\ComfyUI",
        "D:\ComfyUI"
    )

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path (Join-Path $c "main.py"))) {
            return $c
        }
    }
    return ""
}

function Resolve-ModelsDir {
    param([string]$Requested, [string]$ComfyRoot)
    $candidates = @()
    if ($Requested) { $candidates += $Requested }
    if ($env:COMFYUI_MODELS_DIR) { $candidates += $env:COMFYUI_MODELS_DIR }
    $candidates += @("E:\ComfyUI_models", "E:\ComfyUI\models")
    if ($ComfyRoot) { $candidates += (Join-Path $ComfyRoot "models") }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    $manual = Read-Host "Dossier models ComfyUI introuvable. Colle le chemin (ex: E:\ComfyUI_models)"
    $cleaned = if ($manual) { $manual.Trim().Trim('"') } else { "" }
    if ($cleaned) {
        New-Item -ItemType Directory -Force -Path $cleaned | Out-Null
        return $cleaned
    }
    throw "Dossier models introuvable. Relance avec -ModelsDir 'E:\ComfyUI_models'."
}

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
        Write-Host "[..] Reprise telechargement : $Label ($([math]::Round($existingSize / 1MB, 1)) Mo deja telecharges)" -ForegroundColor Yellow
    } else {
        Write-Host "[..] Telechargement : $Label ($([math]::Round($ExpectedBytes / 1GB, 2)) Go)..." -ForegroundColor Cyan
    }

    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        & curl.exe -L -C - --retry 5 --retry-delay 3 --fail --progress-bar -o $DestPath $Url
        if ($LASTEXITCODE -ne 0) { throw "Echec curl.exe ($LASTEXITCODE) sur $Label" }
    } else {
        Invoke-WebRequest -Uri $Url -OutFile $DestPath -UseBasicParsing
    }

    $finalSize = (Get-Item $DestPath).Length
    if ($ExpectedBytes -gt 0 -and $finalSize -ne $ExpectedBytes) {
        throw "Taille inattendue pour $Label : recu $finalSize octets, attendu $ExpectedBytes octets."
    }
    Write-Host "[OK] Valide : $Label ($([math]::Round($finalSize / 1GB, 2)) Go)" -ForegroundColor Green
}

$ComfyRoot = Resolve-ComfyDir -Requested $ComfyDir
$ModelsRoot = Resolve-ModelsDir -Requested $ModelsDir -ComfyRoot $ComfyRoot

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  LBG Studios / Gladys — Installateur Props 3D (Hunyuan3D 2.1)" -ForegroundColor Cyan
Write-Host "  ComfyUI : $(if ($ComfyRoot) { $ComfyRoot } else { '(non detecte)' })" -ForegroundColor Cyan
Write-Host "  Modeles : $ModelsRoot" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Cyan

$models = @(
    @{
        Label = "Hunyuan3D 2.1 Tout-en-Un Comfy-Org (ImageOnlyCheckpointLoader -> SaveGLB)"
        RelPath = "checkpoints\hunyuan_3d_v2.1.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Hunyuan-3D-2.1/resolve/main/hunyuan_3d_v2.1.safetensors"
        Bytes = 7365943290
    }
)

if ($LiteV20) {
    $models += @{
        Label = "Hunyuan3D 2.0 FP16 (variante legere)"
        RelPath = "checkpoints\hunyuan3d-dit-v2_fp16.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Hunyuan-3D-2.0/resolve/main/split_files/hunyuan3d-dit-v2_fp16.safetensors"
        Bytes = 4928151562
    }
}

foreach ($m in $models) {
    $dest = Join-Path $ModelsRoot $m.RelPath
    Download-Resumable -Url $m.Url -DestPath $dest -ExpectedBytes $m.Bytes -Label $m.Label
}

if ($InstallDirect3DV3) {
    Write-Host ""
    Write-Host "[INFO] Verification environnement pour VecShape + Direct3D-V3 :" -ForegroundColor Yellow
    $pyInfo = ""
    try {
        $stats = Invoke-RestMethod "http://127.0.0.1:8188/system_stats" -TimeoutSec 4
        $pyInfo = "$($stats.system.python_version) / PyTorch $($stats.system.pytorch_version)"
    } catch {}
    if ($pyInfo -match "3\.11" -or $pyInfo -match "cu118") {
        Write-Warning "ComfyUI actif tourne sur $pyInfo (requis par Wan 2.2 en prod). NE PAS ecraser ce venv !"
        Write-Host "Pour tester Direct3D-V3 + VecShape, utilise un dossier isole E:\ComfyUI_3D_py312 (Python 3.12 + CUDA 12.x) :" -ForegroundColor Cyan
        Write-Host "  1. git clone https://github.com/visualbruno/ComfyUI-Direct3D-V3 (et ComfyUI-VecShape)"
        Write-Host "  2. Telecharger les poids INT8 (MostAadTech/Direct3D-V3-INT8) + approuver Meta DINOv3 sur HuggingFace"
        Write-Host "  3. Rappel licence : DINOv3 est non-commercial (usage MMO/R&D interne uniquement, interdit shop_cc0)."
    }
}

Write-Host ""
Write-Host "[..] Verification live ComfyUI http://127.0.0.1:8188 ..." -ForegroundColor Cyan
try {
    $ckpt = Invoke-RestMethod "http://127.0.0.1:8188/object_info/ImageOnlyCheckpointLoader" -TimeoutSec 5
    Write-Host "[OK] ImageOnlyCheckpointLoader : $($ckpt.ImageOnlyCheckpointLoader.input.required.ckpt_name[0] -join ', ')" -ForegroundColor Green
} catch {
    Write-Warning "ComfyUI non joignable sur 127.0.0.1:8188 (demarre ComfyUI puis verifie 'gladys_3d_prop_pipeline.py capabilities')."
}

Write-Host ""
Write-Host "Termine ! Poids 3D installes dans $ModelsRoot\checkpoints." -ForegroundColor Green
