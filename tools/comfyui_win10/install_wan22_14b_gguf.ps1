# Installateur 1-clic Wan 2.2 I2V A14B GGUF + LightX2V 4-step LoRAs + 4x-UltraSharp
# pour ComfyUI (.10 RTX 3060 12 Go)
# Usage depuis Windows (.10) :
#   Double-clic sur A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN22_14B_GGUF.cmd
#   ou : powershell -ExecutionPolicy Bypass -File A:\LBG_Studios\tools\comfyui_win10\install_wan22_14b_gguf.ps1
# Options :
#   -ModelsDir "E:\ComfyUI_models"   (dossier cible des poids ; auto-detecte E:\ComfyUI_models)
#   -ComfyDir  "C:\Users\sdesh\ComfyUI"
#   -Quant     "Q4_K_M"              (Q4_K_M par defaut ; ou Q4_K_S pour economiser ~1.7 Go)
#   -SkipUpscaler                    (ne telecharge pas 4x-UltraSharp.pth)

param(
    [string]$ModelsDir = "",
    [string]$ComfyDir = "",
    [ValidateSet("Q4_K_M", "Q4_K_S")]
    [string]$Quant = "Q4_K_M",
    [switch]$SkipUpscaler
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
        if ($ExpectedBytes -eq 0 -and $existingSize -gt 1024) {
            Write-Host "[OK] Deja present : $Label ($([math]::Round($existingSize / 1GB, 2)) Go)" -ForegroundColor Green
            return
        }
        Write-Host "[..] Reprise telechargement : $Label ($([math]::Round($existingSize / 1MB, 1)) Mo deja telecharges)" -ForegroundColor Yellow
    } else {
        $szTxt = if ($ExpectedBytes -gt 0) { "$([math]::Round($ExpectedBytes / 1GB, 2)) Go" } else { "taille auto" }
        Write-Host "[..] Telechargement : $Label ($szTxt)..." -ForegroundColor Cyan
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

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  LBG Studios — Installateur Wan 2.2 I2V A14B GGUF ($Quant)" -ForegroundColor Cyan
Write-Host "  + LightX2V 4-step LoRAs + 4x-UltraSharp" -ForegroundColor Cyan
Write-Host "  ComfyUI : $(if ($ComfyRoot) { $ComfyRoot } else { '(non detecte, non bloquant)' })" -ForegroundColor Cyan
Write-Host "  Modeles : $ModelsRoot" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Cyan

# Verifier l'espace disque libre (>= 22 Go recommandes pour Q4_K_M)
$driveLetter = (Split-Path -Qualifier $ModelsRoot).TrimEnd(":")
$drive = Get-PSDrive -Name $driveLetter -ErrorAction SilentlyContinue
if ($drive) {
    $freeGB = [math]::Round($drive.Free / 1GB, 2)
    $neededGB = if ($Quant -eq "Q4_K_S") { 20 } else { 22 }
    Write-Host "[INFO] Espace libre sur ${driveLetter}: = $freeGB Go (recommande >= $neededGB Go)"
    if ($freeGB -lt $neededGB) {
        Write-Warning "Espace disque faible ($freeGB Go libres). Libere de la place ou relance avec -Quant Q4_K_S."
    }
}

$highBytes = if ($Quant -eq "Q4_K_M") { 9651728896 } else { 0 }
$lowBytes = if ($Quant -eq "Q4_K_M") { 9651728896 } else { 0 }

$models = @(
    @{
        Label = "Wan 2.2 I2V A14B High-Noise ($Quant GGUF)"
        RelPath = "unet\wan2.2_i2v_high_noise_14B_${Quant}.gguf"
        Url = "https://huggingface.co/bullerwins/Wan2.2-I2V-A14B-GGUF/resolve/main/wan2.2_i2v_high_noise_14B_${Quant}.gguf"
        Bytes = $highBytes
    },
    @{
        Label = "Wan 2.2 I2V A14B Low-Noise ($Quant GGUF)"
        RelPath = "unet\wan2.2_i2v_low_noise_14B_${Quant}.gguf"
        Url = "https://huggingface.co/bullerwins/Wan2.2-I2V-A14B-GGUF/resolve/main/wan2.2_i2v_low_noise_14B_${Quant}.gguf"
        Bytes = $lowBytes
    },
    @{
        Label = "LightX2V 4-step LoRA High-Noise (Wan 2.2 I2V)"
        RelPath = "loras\wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"
        Bytes = 1226977424
    },
    @{
        Label = "LightX2V 4-step LoRA Low-Noise (Wan 2.2 I2V)"
        RelPath = "loras\wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
        Url = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
        Bytes = 1226977424
    }
)

if (-not $SkipUpscaler) {
    $models += @{
        Label = "Upscaler 4x-UltraSharp"
        RelPath = "upscale_models\4x-UltraSharp.pth"
        Url = "https://huggingface.co/Kim2091/UltraSharp/resolve/main/4x-UltraSharp.pth"
        Bytes = 66961958
    }
}

foreach ($m in $models) {
    $dest = Join-Path $ModelsRoot $m.RelPath
    Download-Resumable -Url $m.Url -DestPath $dest -ExpectedBytes $m.Bytes -Label $m.Label
}

# Verification live ComfyUI
Write-Host ""
Write-Host "[..] Verification live ComfyUI http://127.0.0.1:8188 ..." -ForegroundColor Cyan
$expectedFiles = @(
    "wan2.2_i2v_high_noise_14B_${Quant}.gguf",
    "wan2.2_i2v_low_noise_14B_${Quant}.gguf",
    "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
    "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"
)
if (-not $SkipUpscaler) { $expectedFiles += "4x-UltraSharp.pth" }

$seen = @()
try {
    $gguf = Invoke-RestMethod "http://127.0.0.1:8188/object_info/UnetLoaderGGUF" -TimeoutSec 5
    $lora = Invoke-RestMethod "http://127.0.0.1:8188/object_info/LoraLoaderModelOnly" -TimeoutSec 5
    $upsc = Invoke-RestMethod "http://127.0.0.1:8188/object_info/UpscaleModelLoader" -TimeoutSec 5

    $ggufList = @($gguf.UnetLoaderGGUF.input.required.unet_name[0])
    $loraList = @($lora.LoraLoaderModelOnly.input.required.lora_name[0])
    $upscRaw = $upsc.UpscaleModelLoader.input.required.model_name
    $upscList = if ($upscRaw.Count -gt 1 -and $upscRaw[0] -eq "COMBO") { @($upscRaw[1].options) } else { @($upscRaw[0]) }

    $allLive = $ggufList + $loraList + $upscList
    Write-Host "[OK] UnetLoaderGGUF     : $($ggufList -join ', ')" -ForegroundColor Green
    Write-Host "[OK] LoraLoaderModelOnly: $($loraList -join ', ')" -ForegroundColor Green
    Write-Host "[OK] UpscaleModelLoader : $($upscList -join ', ')" -ForegroundColor Green

    foreach ($ef in $expectedFiles) {
        if ($allLive -contains $ef) {
            $seen += $ef
        }
    }
    if ($seen.Count -eq $expectedFiles.Count) {
        Write-Host "[OK] Tous les $($expectedFiles.Count) fichiers sont deja visibles en live dans ComfyUI !" -ForegroundColor Green
    } else {
        $missingLive = $expectedFiles | Where-Object { $seen -notcontains $_ }
        Write-Warning "Fichiers non encore vus par ComfyUI : $($missingLive -join ', ')"
        Write-Host "    Redemarre ComfyUI pour recharger les modeles : C:\Agent_IA\restart_comfyui.cmd" -ForegroundColor Yellow
    }
} catch {
    Write-Warning "ComfyUI non joignable sur 127.0.0.1:8188 (demarre/redemarre avec C:\Agent_IA\restart_comfyui.cmd)."
}

Write-Host ""
Write-Host "Termine ! Modeles installes dans $ModelsRoot." -ForegroundColor Green
