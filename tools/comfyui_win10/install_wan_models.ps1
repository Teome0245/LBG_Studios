# Installateur 1-clic des poids Wan 2.2 TI2V 5B + Wan 2.1 VACE 1.3B pour ComfyUI (.10 RTX 3060 12 Go)
# Usage depuis Windows (.10) :
#   Double-clic sur A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN_MODELS.cmd
#   ou : powershell -ExecutionPolicy Bypass -File A:\LBG_Studios\tools\comfyui_win10\install_wan_models.ps1
# Options :
#   -ModelsDir "E:\ComfyUI_models"   (dossier cible des poids ; auto-detecte E:\ComfyUI_models)
#   -ComfyDir  "C:\Users\sdesh\ComfyUI"
#   -SkipVace                        (installe uniquement Wan 2.2 TI2V 5B : ~18.1 Go au lieu de ~22.7 Go)
#   -InstallCustomNodes              (optionnel : clone ComfyUI-GGUF + ComfyUI-VideoHelperSuite)

param(
    [string]$ModelsDir = "",
    [string]$ComfyDir = "",
    [switch]$SkipVace,
    [switch]$InstallCustomNodes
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
    param(
        [string]$Requested,
        [string]$ComfyRoot
    )
    $candidates = @()
    if ($Requested) { $candidates += $Requested }
    if ($env:COMFYUI_MODELS_DIR) { $candidates += $env:COMFYUI_MODELS_DIR }

    # 1. Priorite au dossier dedie E:\ComfyUI_models (configuration .10)
    $candidates += @(
        "E:\ComfyUI_models",
        "E:\ComfyUI\models"
    )
    if ($ComfyRoot) {
        $candidates += (Join-Path $ComfyRoot "models")
    }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path $c)) {
            return $c
        }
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
    param(
        [string]$Url,
        [string]$DestPath,
        [long]$ExpectedBytes,
        [string]$Label
    )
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
        if ($LASTEXITCODE -ne 0) {
            throw "Echec curl.exe ($LASTEXITCODE) sur $Label"
        }
    } else {
        Write-Host "    (curl.exe absent -> fallback Invoke-WebRequest)" -ForegroundColor DarkYellow
        Invoke-WebRequest -Uri $Url -OutFile $DestPath -UseBasicParsing
    }

    $finalSize = (Get-Item $DestPath).Length
    if ($ExpectedBytes -gt 0 -and $finalSize -ne $ExpectedBytes) {
        throw "Taille inattendue pour $Label : recu $finalSize octets, attendu $ExpectedBytes octets. Relance le script pour reprendre."
    }
    Write-Host "[OK] Valide : $Label ($([math]::Round($finalSize / 1GB, 2)) Go)" -ForegroundColor Green
}

$ComfyRoot = Resolve-ComfyDir -Requested $ComfyDir
$ModelsRoot = Resolve-ModelsDir -Requested $ModelsDir -ComfyRoot $ComfyRoot

function Test-SamePhysicalDir {
    param([string]$DirA, [string]$DirB)
    if (-not $DirA -or -not $DirB) { return $false }
    if (-not (Test-Path $DirA) -or -not (Test-Path $DirB)) { return $false }
    $normA = [System.IO.Path]::GetFullPath($DirA).TrimEnd('\')
    $normB = [System.IO.Path]::GetFullPath($DirB).TrimEnd('\')
    if ($normA -ieq $normB) { return $true }
    try {
        $itemA = Get-Item -LiteralPath $DirA -Force
        if ($itemA.LinkType -and $itemA.Target) {
            foreach ($t in @($itemA.Target)) {
                if ([System.IO.Path]::GetFullPath($t).TrimEnd('\') -ieq $normB) { return $true }
            }
        }
    } catch {}
    return $false
}

$OldComfyModels = if ($ComfyRoot) { Join-Path $ComfyRoot "models" } else { "" }
$IsSameAsComfyModels = Test-SamePhysicalDir -DirA $OldComfyModels -DirB $ModelsRoot

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  LBG Studios / Gladys — Installateur Wan 2.2 TI2V + Wan VACE" -ForegroundColor Cyan
Write-Host "  ComfyUI : $(if ($ComfyRoot) { $ComfyRoot } else { '(non detecte, non bloquant)' })" -ForegroundColor Cyan
Write-Host "  Modeles : $ModelsRoot$(if ($IsSameAsComfyModels) { ' (jonction active depuis ComfyUI\models)' })" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Cyan

# Verifier l'espace disque libre sur le lecteur des modeles (E:)
$driveLetter = (Split-Path -Qualifier $ModelsRoot).TrimEnd(":")
$drive = Get-PSDrive -Name $driveLetter -ErrorAction SilentlyContinue
if ($drive) {
    $freeGB = [math]::Round($drive.Free / 1GB, 2)
    $neededGB = if ($SkipVace) { 20 } else { 25 }
    Write-Host "[INFO] Espace libre sur ${driveLetter}: = $freeGB Go (recommande >= $neededGB Go)"
    if ($freeGB -lt $neededGB) {
        Write-Warning "Espace disque faible ($freeGB Go libres). Libere de la place ou relance avec -SkipVace."
    }
}

$models = @(
    @{
        Label = "Wan 2.2 TI2V 5B (Vitrine 10s 24fps 9:16 — charge en FP8 sur RTX 3060)"
        RelPath = "diffusion_models\wan2.2_ti2v_5B_fp16.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors"
        Bytes = 9999658848
    },
    @{
        Label = "Wan 2.2 VAE (Video 24fps)"
        RelPath = "vae\wan2.2_vae.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors"
        Bytes = 1409400960
    },
    @{
        Label = "UMT5-XXL Text Encoder FP8 (partage Wan 2.2 & Wan 2.1)"
        RelPath = "text_encoders\umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        Bytes = 6735906897
    }
)

if (-not $SkipVace) {
    $models += @(
        @{
            Label = "Wan 2.1 VACE 1.3B (Multi-ref avatars 4 vues & micro-sketches 25s)"
            RelPath = "diffusion_models\wan2.1_vace_1.3B_fp16.safetensors"
            Url = "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/diffusion_models/wan2.1_vace_1.3B_fp16.safetensors"
            Bytes = 4309519800
        },
        @{
            Label = "Wan 2.1 VAE"
            RelPath = "vae\wan_2.1_vae.safetensors"
            Url = "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors"
            Bytes = 253815318
        }
    )
}

foreach ($m in $models) {
    $dest = Join-Path $ModelsRoot $m.RelPath
    # Si un run precedent a deja telecharge le fichier dans C:\...\ComfyUI\models\, on le deplace vers E:\ComfyUI_models sans re-telecharger
    if (-not $IsSameAsComfyModels -and $OldComfyModels -and -not (Test-Path $dest)) {
        $oldFile = Join-Path $OldComfyModels $m.RelPath
        if (Test-Path $oldFile) {
            $oldSize = (Get-Item $oldFile).Length
            if ($oldSize -eq $m.Bytes) {
                $parent = Split-Path -Parent $dest
                New-Item -ItemType Directory -Force -Path $parent | Out-Null
                Write-Host "[->] Deplacement vers $ModelsRoot : $($m.Label) ($([math]::Round($oldSize / 1GB, 2)) Go)..." -ForegroundColor Yellow
                Move-Item -LiteralPath $oldFile -Destination $dest
                Write-Host "[OK] Deplace sans re-telechargement : $dest" -ForegroundColor Green
                continue
            }
        }
    }
    Download-Resumable -Url $m.Url -DestPath $dest -ExpectedBytes $m.Bytes -Label $m.Label
}

if ($InstallCustomNodes -and $ComfyRoot) {
    $cnDir = Join-Path $ComfyRoot "custom_nodes"
    New-Item -ItemType Directory -Force -Path $cnDir | Out-Null
    $pyExe = Join-Path $ComfyRoot "venv\Scripts\python.exe"
    $repos = @(
        @{ Name = "ComfyUI-VideoHelperSuite"; Url = "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git" },
        @{ Name = "ComfyUI-GGUF"; Url = "https://github.com/city96/ComfyUI-GGUF.git" }
    )
    foreach ($r in $repos) {
        $target = Join-Path $cnDir $r.Name
        if (-not (Test-Path $target)) {
            Write-Host "[..] Clone $($r.Name)..." -ForegroundColor Cyan
            git clone --depth 1 $r.Url $target
            $req = Join-Path $target "requirements.txt"
            if ((Test-Path $req) -and (Test-Path $pyExe)) {
                & $pyExe -m pip install -q -r $req
            }
        } else {
            Write-Host "[OK] Custom node deja present : $($r.Name)" -ForegroundColor Green
        }
    }
}

Write-Host ""
Write-Host "[..] Verification live ComfyUI http://127.0.0.1:8188 ..." -ForegroundColor Cyan
try {
    $unet = Invoke-RestMethod "http://127.0.0.1:8188/object_info/UNETLoader" -TimeoutSec 5
    $clip = Invoke-RestMethod "http://127.0.0.1:8188/object_info/CLIPLoader" -TimeoutSec 5
    $vae = Invoke-RestMethod "http://127.0.0.1:8188/object_info/VAELoader" -TimeoutSec 5
    Write-Host "[OK] UNETLoader : $($unet.UNETLoader.input.required.unet_name[0] -join ', ')" -ForegroundColor Green
    Write-Host "[OK] CLIPLoader : $($clip.CLIPLoader.input.required.clip_name[0] -join ', ')" -ForegroundColor Green
    Write-Host "[OK] VAELoader  : $($vae.VAELoader.input.required.vae_name[0] -join ', ')" -ForegroundColor Green
} catch {
    Write-Warning "ComfyUI non joignable sur 127.0.0.1:8188 (demarre ou redemarre ComfyUI puis verifie 'capabilities')."
}

Write-Host ""
Write-Host "Termine ! Modeles installes dans $ModelsRoot." -ForegroundColor Green
