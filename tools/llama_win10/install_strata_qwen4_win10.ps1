<#
.SYNOPSIS
    Kit de test Strata + Qwen4-35B-A3B (regle MTP OFF quand experts en RAM) sur Windows .10.
    Preserve : ne touche ni a :8085 prod (llama-server), ni a :8086 bench, ni a Ollama.
    Port isole par defaut : 8087.
#>
param(
    [ValidateSet("balanced", "compact", "ultra")]
    [string]$Pack = "balanced",
    [bool]$MtpOff = $true,
    [int]$Port = 8087,
    [string]$InstallDir = "C:\strata_test",
    [switch]$CheckOnly,
    [switch]$DryRun,
    [switch]$LaunchNow
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

Write-Host "=== Diagnostic Materiel Win10 (.10) - Pre-requis MoE / Strata ===" -ForegroundColor Cyan

# 1. Diagnostic GPU / VRAM
$gpuLines = @()
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $gpuLines = & nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>$null
}
if ($gpuLines -and $gpuLines.Count -gt 0) {
    foreach ($g in $gpuLines) {
        Write-Host "[GPU] $g" -ForegroundColor Green
    }
} else {
    Write-Host "[WARN] nvidia-smi indisponible ou aucun GPU NVIDIA detecte." -ForegroundColor Yellow
}

# 2. Diagnostic RAM (detection single-channel vs dual-channel)
$dimms = @()
try {
    $dimms = @(Get-CimInstance -ClassName Win32_PhysicalMemory -ErrorAction Stop)
} catch {
    $dimms = @()
}
if ($dimms.Count -gt 0) {
    $totalRamGb = [math]::Round((($dimms | Measure-Object -Property Capacity -Sum).Sum) / 1GB, 1)
    Write-Host "[RAM] Barrettes detectees : $($dimms.Count) | Total : ${totalRamGb} Go" -ForegroundColor Cyan
    foreach ($d in $dimms) {
        $capGb = [math]::Round(([double]$d.Capacity) / 1GB, 1)
        $spd = $d.ConfiguredClockSpeed
        if (-not $spd) { $spd = $d.Speed }
        Write-Host "      - $($d.DeviceLocator) : ${capGb} Go @ ${spd} MHz ($($d.Manufacturer))"
    }
    if ($dimms.Count -eq 1) {
        Write-Host "[ALERTE] 1 seule barrette RAM detectee (single-channel) !" -ForegroundColor Red
        Write-Host "         La bande passante RAM est divisee par ~2 sur l'offload experts MoE." -ForegroundColor Red
    } else {
        Write-Host "[OK] Configuration multi-barrettes ($($dimms.Count) DIMM) favorable a l'offload MoE." -ForegroundColor Green
    }
} else {
    Write-Host "[INFO] Lecture Win32_PhysicalMemory indisponible sur cet hote." -ForegroundColor Yellow
}

# 3. Parametrage pack Strata & regle MTP OFF
$packNotes = @{
    "balanced" = "Pack recommande RTX 3060 12 Go (~22.5 Go, qualite code intacte, ~43-45 tok/s avec MTP OFF)."
    "compact"  = "Pack rapide (~11.5 Go, ~70 tok/s) - ATTENTION: casse souvent les tests de code complexes."
    "ultra"    = "Pack haute precision (~28 Go, recommande GPU 24-32 Go VRAM)."
}
Write-Host "[STRATA] Pack selectionne : $Pack - $($packNotes[$Pack])" -ForegroundColor Cyan
if ($Pack -eq "compact") {
    Write-Host "[WARN] Le pack 'compact' degrade la precision code par rapport a 'balanced'." -ForegroundColor Yellow
}

if ($MtpOff) {
    Write-Host "[MTP] -MtpOff ACTIVE (recommande sur 12 Go VRAM quand les experts debordent en RAM : +14 tok/s)." -ForegroundColor Green
} else {
    Write-Host "[MTP] MTP actif - a n'utiliser que si le pack tient entierement en VRAM (>= 24 Go)." -ForegroundColor Yellow
}

$mtpFlag = if ($MtpOff) { "--mtp off" } else { "--mtp on" }
$localModelDir = "E:\llama_models\qwen4"
$existingGguf = $null
if (Test-Path $localModelDir) {
    $existingGguf = Get-ChildItem -Path $localModelDir -Filter "*Qwen4*.gguf" -File -ErrorAction SilentlyContinue | Select-Object -First 1
}
$modelArgs = if ($existingGguf) {
    "--model-path `"$($existingGguf.FullName)`""
} else {
    "--family qwen4 --model $Pack"
}

$strataCmd = Get-Command strata -ErrorAction SilentlyContinue
$strataExePath = if ($strataCmd) { $strataCmd.Source } else { "strata" }

if ($CheckOnly -or $DryRun) {
    Write-Host ""
    Write-Host "[DRY-RUN / CHECK-ONLY] Aucun telechargement ni arret de service effectue." -ForegroundColor Yellow
    Write-Host "  Port cible isole : $Port (n'affecte pas :8085 prod ni :8086 bench)"
    Write-Host "  Commande cible   : $strataExePath launch $modelArgs --context 32k --kv q4_0 --vision off $mtpFlag --access lan --port $Port --no-api-key --no-tui"
    Write-Host "  Smoke attendu    : curl -s http://192.168.0.10:$Port/v1/models"
    Write-Host "  Bench depuis .143: python3 tools/bench_qwen4_vs_local.py --url http://192.168.0.10:$Port/v1"
    exit 0
}

# 4. Preparation repertoire & installation Strata (si absent)
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
if (-not $strataCmd) {
    Write-Host "[INFO] Strata CLI introuvable dans PATH." -ForegroundColor Yellow
    Write-Host "       Installe-le en 1 ligne dans PowerShell puis ouvre un nouveau terminal :" -ForegroundColor Yellow
    Write-Host "       irm -TimeoutSec 120 https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex" -ForegroundColor Cyan
}

$startScript = Join-Path $InstallDir "start_strata_qwen4.ps1"
$startContent = @"
# Genere par install_strata_qwen4_win10.ps1 - port isole :$Port (prod :8085 intacte)
`$ErrorActionPreference = "Stop"
if (-not (Get-Command strata -ErrorAction SilentlyContinue)) {
    throw "Strata CLI absent. Lance d'abord: irm -TimeoutSec 120 https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex"
}
Write-Host "[Strata] Demarrage Qwen4 ($modelArgs) sur LAN :$Port ($mtpFlag)..." -ForegroundColor Cyan
strata launch $modelArgs --context 32k --kv q4_0 --vision off $mtpFlag --access lan --port $Port --no-api-key --no-tui
"@
Set-Content -Path $startScript -Value $startContent -Encoding ASCII
Write-Host "[OK] Lanceur genere : $startScript" -ForegroundColor Green
Write-Host "     Smoke API : curl -s http://192.168.0.10:$Port/v1/models"
Write-Host "     Bench .143: python3 tools/bench_qwen4_vs_local.py --url http://192.168.0.10:$Port/v1"

if ($LaunchNow) {
    Start-Process -FilePath "powershell" -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $startScript) -WindowStyle Hidden
    Write-Host "[OK] Strata lance en arriere-plan sur :$Port." -ForegroundColor Green
}
