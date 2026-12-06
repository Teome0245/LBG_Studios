# Stop + relance Agent_IA Admin (:5006) en arriere-plan (elevated / SYSTEM).
# Usage :
#   powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\restart_admin_agent.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\restart_admin_agent.ps1 -DelaySeconds 1

param(
    [int]$DelaySeconds = 0
)

$ErrorActionPreference = "Stop"

if ($DelaySeconds -gt 0) {
    Start-Sleep -Seconds $DelaySeconds
}

$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "restart_admin_agent.log"

function Write-RestartLog([string]$msg) {
    Add-Content -Path $log -Value ("[{0}] {1}" -f (Get-Date -Format "s"), $msg) -ErrorAction SilentlyContinue
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-RestartLog "ABORT not admin/SYSTEM"
    Write-Error "Refus : restart_admin_agent.ps1 doit etre execute avec les droits Administrateur ou SYSTEM."
    exit 3
}

$port = 5006
$startPs1 = Join-Path $agentDir "start_admin_agent.ps1"
if (-not (Test-Path $startPs1)) {
    Write-RestartLog "ABORT missing $startPs1"
    throw "Script introuvable : $startPs1"
}

Write-RestartLog "restart begin port=$port"

$conns = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
$pids = @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -and $_ -ne $PID })
foreach ($targetPid in $pids) {
    try {
        Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
        Write-RestartLog "stopped pid=$targetPid"
    } catch {
        Write-RestartLog "stop pid=$targetPid err=$_"
    }
}

$freed = $false
for ($i = 0; $i -lt 20; $i++) {
    $still = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    if ($still.Count -eq 0) {
        $freed = $true
        break
    }
    Start-Sleep -Milliseconds 250
}
if (-not $freed) {
    Write-RestartLog "ABORT port $port still busy"
    Write-Error "Impossible de liberer le port $port dans les 5s."
    exit 2
}

& $startPs1
$rc = $LASTEXITCODE
if ($rc -ne 0) {
    Write-RestartLog "start_admin_agent failed rc=$rc"
    exit $rc
}

Write-RestartLog "ok listening on $port"
exit 0
