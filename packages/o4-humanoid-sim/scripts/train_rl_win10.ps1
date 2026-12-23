param(
    [ValidateSet("full_c", "mini_b")]
    [string]$Profile = "full_c",
    [ValidateSet("ppo-torch", "ars")]
    [string]$Algo = "ppo-torch",
    [int]$Iterations = 120,
    [double]$HorizonS = 6.0,
    [double]$TargetVx = 0.40
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path "$PSScriptRoot\..\..\.."
$PkgRoot = Join-Path $RepoRoot "packages\o4-humanoid-sim"
$OutFile = Join-Path $PkgRoot "policies\${Profile}_walk_policy.npz"

Write-Host "[O4 RL Win10] Profil=$Profile Algo=$Algo Iter=$Iterations Horizon=${HorizonS}s" -ForegroundColor Cyan

# Utilise le venv GPU local s'il existe, sinon python
$VenvPy = Join-Path $PkgRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    $VenvPy = "python"
}

$env:PYTHONPATH = Join-Path $PkgRoot "src"
& $VenvPy -m o4_sim.train_walk_rl `
    --profile $Profile `
    --algo $Algo `
    --iterations $Iterations `
    --horizon-s $HorizonS `
    --target-vx $TargetVx `
    --out $OutFile

Write-Host "[O4 RL Win10] Termine : $OutFile" -ForegroundColor Green
