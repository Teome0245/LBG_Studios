# Orchestrateur unique de demarrage Windows .10 (session interactive) - Option 3 (0 Go VRAM au boot)
# - Demarre / verifie Agent_IA (:5005) en session interactive
# - Demarre / verifie ComfyUI (:8188) en arriere-plan (idle, 0 Go VRAM)
# - Ne lance NI Strata (:8080), NI llama-server (:8085), NI WSL (:2222)
# - Utilise Start-Process -Wait avec logs separes pour que la tache planifiee repasse en Ready.
#
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\boot_win10_stack.ps1

$ErrorActionPreference = "Continue"
$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
$logPath = Join-Path $logDir "boot_stack.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-BootLog {
    param([string]$Message)
    $ts = Get-Date -Format "s"
    Add-Content -Path $logPath -Value "[$ts] $Message" -Encoding ASCII
}

Write-BootLog "=== BootStack start (Option 3: 0 Go VRAM) ==="

$sid = 0
try {
    $sid = [int]([System.Diagnostics.Process]::GetCurrentProcess().SessionId)
} catch {
    $sid = -1
}
Write-BootLog "SessionId=$sid User=$env:USERNAME"
if ($sid -le 0) {
    Write-BootLog "ERROR: refuse boot depuis Session 0 / service. Session interactive requise."
    exit 3
}

# 1. Agent_IA (:5005) via Start-Process -Wait (logs separes pour ne pas bloquer la tache Running)
$startAgent = Join-Path $agentDir "start_agent.ps1"
$agentOut = Join-Path $logDir "boot_agent.out.log"
$agentErr = Join-Path $logDir "boot_agent.err.log"
$agentRc = -1
if (Test-Path $startAgent) {
    Write-BootLog "Step 1: start_agent.ps1"
    $pAgent = Start-Process -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", $startAgent) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $agentOut `
        -RedirectStandardError $agentErr `
        -Wait -PassThru
    $agentRc = $pAgent.ExitCode
    Write-BootLog "Step 1 exit=$agentRc"
} else {
    Write-BootLog "WARN: fichier manquant $startAgent"
}

# 2. ComfyUI (:8188 idle, 0 Go VRAM)
$startComfy = Join-Path $agentDir "start_comfyui.ps1"
$comfyOut = Join-Path $logDir "boot_comfy.out.log"
$comfyErr = Join-Path $logDir "boot_comfy.err.log"
$comfyRc = -1
if (Test-Path $startComfy) {
    Write-BootLog "Step 2: start_comfyui.ps1"
    $pComfy = Start-Process -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", $startComfy) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $comfyOut `
        -RedirectStandardError $comfyErr `
        -Wait -PassThru
    $comfyRc = $pComfy.ExitCode
    Write-BootLog "Step 2 exit=$comfyRc"
} else {
    Write-BootLog "WARN: fichier manquant $startComfy"
}

# 3. Verification finale best-effort (:5005/healthz et ecoute :8188)
$agentOk = $false
try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:5005/healthz" -TimeoutSec 5
    $agentOk = ($h.status -eq "ok")
    Write-BootLog ("Check :5005/healthz status={0} session={1}" -f $h.status, $h.session.session_id)
} catch {
    Write-BootLog ("Check :5005/healthz WARN: " + $_.Exception.Message)
}

$comfyPort = 8188
$comfyListening = [bool](Get-NetTCPConnection -LocalPort $comfyPort -State Listen -ErrorAction SilentlyContinue)
Write-BootLog "Check :$comfyPort listening=$comfyListening"

# 4. Briefing matinal parle de Lia (non-bloquant, 1x/jour entre 06h et 13h)
$briefScript = Join-Path $agentDir "morning_briefing_win10.ps1"
if (Test-Path $briefScript) {
    Write-BootLog "Step 3: launch morning_briefing_win10.ps1 (async)"
    Start-Process -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", $briefScript) `
        -WindowStyle Hidden | Out-Null
}

Write-BootLog "=== BootStack done (agent_ok=$agentOk comfy_listening=$comfyListening agent_rc=$agentRc comfy_rc=$comfyRc) ==="

exit 0
