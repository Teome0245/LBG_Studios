# Demarre Agent_IA Admin (:5006) en arriere-plan (elevated / SYSTEM), separe de l'instance User :5005.
# Usage (Admin / Tache planifiee Highest) :
#   powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\start_admin_agent.ps1

$ErrorActionPreference = "Stop"
$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Error "Refus : start_admin_agent.ps1 doit etre execute avec les droits Administrateur ou SYSTEM."
    exit 3
}

$port = 5006
$existing = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($existing) {
    Write-Output "Agent_IA Admin deja actif sur :$port (pid=$($existing.OwningProcess))"
    exit 0
}

$py = "C:\Python\Python314\python.exe"
if (-not (Test-Path $py)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "Python introuvable." }
    $py = $cmd.Source
}

$script = Join-Path $agentDir "agent_admin.py"
if (-not (Test-Path $script)) {
    throw "Script introuvable : $script"
}

$stdoutLog = Join-Path $logDir "agent_admin.log"
$stderrLog = Join-Path $logDir "agent_admin.err.log"

$p = Start-Process -FilePath $py -ArgumentList @("-m", "uvicorn", "agent_admin:app", "--host", "0.0.0.0", "--port", "$port") `
    -WorkingDirectory $agentDir -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog

$ok = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $h = Invoke-RestMethod "http://127.0.0.1:$port/healthz" -TimeoutSec 2
        if ($h.status -eq "ok") {
            $ok = $true
            break
        }
    } catch {}
}

if (-not $ok) {
    Write-Error "Agent_IA Admin lance (pid=$($p.Id)) mais :$port ne repond pas - voir $stderrLog"
    exit 1
}

Write-Output "Agent_IA Admin demarre sur :$port (pid=$($p.Id))"
exit 0
