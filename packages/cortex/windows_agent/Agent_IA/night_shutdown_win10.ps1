# Extinction nocturne propre Windows .10 (remplace \Microsoft\Arret brutal).
# - Garde-fou presence humaine (GetLastInputInfo) : si actif depuis < IdleThresholdMin,
#   n'eteint PAS et envoie un rappel sympa "va te coucher :)" + webhook 0-LLM vers CT .100.
# - Sinon : stop Strata (:8080) + llama-server, attend fin queue ComfyUI (:8188),
#   puis shutdown /s /t 60 (annulable via shutdown /a).
#
# Usage :
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\night_shutdown_win10.ps1 -DryRun
#   powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\night_shutdown_win10.ps1

param(
    [int]$IdleThresholdMin = 10,
    [int]$MaxComfyWaitMin = 15,
    [int]$ShutdownDelaySec = 60,
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"
$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
$logPath = Join-Path $logDir "night_shutdown.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-NightLog {
    param([string]$Message)
    $ts = Get-Date -Format "s"
    Add-Content -Path $logPath -Value "[$ts] $Message" -Encoding ASCII
}

function Get-IdleMinutes {
    if (-not ("LbgIdleHelper" -as [type])) {
        $src = @"
using System;
using System.Runtime.InteropServices;
public static class LbgIdleHelper {
    [StructLayout(LayoutKind.Sequential)]
    struct LASTINPUTINFO {
        public uint cbSize;
        public uint dwTime;
    }
    [DllImport("user32.dll")]
    static extern bool GetLastInputInfo(ref LASTINPUTINFO plii);
    public static uint GetIdleMilliseconds() {
        LASTINPUTINFO lii = new LASTINPUTINFO();
        lii.cbSize = (uint)Marshal.SizeOf(typeof(LASTINPUTINFO));
        if (!GetLastInputInfo(ref lii)) return 0;
        uint now = unchecked((uint)Environment.TickCount);
        return unchecked(now - lii.dwTime);
    }
}
"@
        Add-Type -TypeDefinition $src -Language CSharp | Out-Null
    }
    $ms = [LbgIdleHelper]::GetIdleMilliseconds()
    return [math]::Round(($ms / 60000.0), 2)
}

function Show-BedtimeNotification {
    param([string]$Message)
    $shown = $false
    try {
        Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
        Add-Type -AssemblyName System.Drawing -ErrorAction Stop
        $icon = New-Object System.Windows.Forms.NotifyIcon
        $icon.Icon = [System.Drawing.SystemIcons]::Information
        $icon.BalloonTipTitle = "Gladys - Bonne nuit"
        $icon.BalloonTipText = $Message
        $icon.Visible = $true
        $icon.ShowBalloonTip(10000)
        Start-Sleep -Seconds 3
        $icon.Dispose()
        $shown = $true
    } catch {
        Write-NightLog ("NotifyIcon WARN: " + $_.Exception.Message)
    }
    if (-not $shown -and $env:USERNAME) {
        try {
            & msg.exe $env:USERNAME /TIME:30 $Message 2>$null | Out-Null
        } catch {}
    }
}

function Send-BedtimeWebhook {
    param([double]$IdleMin)
    try {
        $body = (@{
            event = "bedtime_reminder"
            host = "win10"
            idle_min = $IdleMin
            dry_run = [bool]$DryRun
            message = "Utilisateur encore actif a l'heure d'extinction nocturne."
        } | ConvertTo-Json -Compress)
        Invoke-RestMethod -Uri "http://192.168.0.100:5174/api/webhooks/win10_bedtime" `
            -Method Post `
            -ContentType "application/json" `
            -Body $body `
            -TimeoutSec 3 | Out-Null
    } catch {
        Write-NightLog ("Webhook best-effort skipped: " + $_.Exception.Message)
    }
}

function Test-ComfyQueueBusy {
    try {
        $q = Invoke-RestMethod -Uri "http://127.0.0.1:8188/queue" -TimeoutSec 3
        $runCount = 0
        $pendCount = 0
        if ($null -ne $q.queue_running) { $runCount = @($q.queue_running).Count }
        if ($null -ne $q.queue_pending) { $pendCount = @($q.queue_pending).Count }
        return (($runCount -gt 0) -or ($pendCount -gt 0))
    } catch {
        return $false
    }
}

Write-NightLog ("=== NightShutdown start (idle_thresh={0}m max_comfy={1}m delay={2}s dry_run={3}) ===" -f $IdleThresholdMin, $MaxComfyWaitMin, $ShutdownDelaySec, [bool]$DryRun)

# 1. Garde-fou presence humaine
$idleMin = Get-IdleMinutes
Write-NightLog ("Idle minutes={0}" -f $idleMin)
if ($idleMin -lt $IdleThresholdMin) {
    $msg = "Gladys : Il est tard, pense a aller te coucher :) Extinction nocturne reportee car tu es encore actif."
    Write-NightLog ("User active (idle={0}m < {1}m) -> skip shutdown" -f $idleMin, $IdleThresholdMin)
    Show-BedtimeNotification -Message $msg
    Send-BedtimeWebhook -IdleMin $idleMin
    Write-Output ("SKIP: user active (idle={0}m < {1}m) - notification envoyee." -f $idleMin, $IdleThresholdMin)
    exit 0
}

# 2. Arret propre Strata (:8080)
$stopStrata = Join-Path $agentDir "stop_strata.ps1"
if (Test-Path $stopStrata) {
    Write-NightLog "Step 2: stop_strata.ps1"
    if (-not $DryRun) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $stopStrata | Out-Null
    } else {
        Write-NightLog "DRY-RUN: would run stop_strata.ps1"
    }
}

# 3. Arret llama-server.exe residuel
Write-NightLog "Step 3: stop llama-server.exe"
if (-not $DryRun) {
    & taskkill.exe /F /IM llama-server.exe /T 2>$null | Out-Null
}

# 4. Attente fin de queue ComfyUI (:8188) jusqu'a MaxComfyWaitMin
$deadline = (Get-Date).AddMinutes([math]::Max(1, $MaxComfyWaitMin))
while ((Test-ComfyQueueBusy) -and ((Get-Date) -lt $deadline)) {
    Write-NightLog "ComfyUI busy -> waiting 30s..."
    if ($DryRun) { break }
    Start-Sleep -Seconds 30
}

# 5. Arret propre ComfyUI
$comfyProc = Join-Path $agentDir "comfyui_process.ps1"
if (Test-Path $comfyProc) {
    Write-NightLog "Step 5: Stop-ComfyuiProcess"
    if (-not $DryRun) {
        . $comfyProc
        Stop-ComfyuiProcess | Out-Null
    } else {
        Write-NightLog "DRY-RUN: would call Stop-ComfyuiProcess"
    }
}

# 6. Extinction Windows (annulable pendant ShutdownDelaySec)
if ($DryRun) {
    Write-NightLog ("DRY-RUN: would execute shutdown.exe /s /t {0}" -f $ShutdownDelaySec)
    Write-Output ("DRY-RUN: would execute shutdown.exe /s /t {0}" -f $ShutdownDelaySec)
    exit 0
}

Write-NightLog ("Executing shutdown.exe /s /t {0}" -f $ShutdownDelaySec)
& shutdown.exe /s /t $ShutdownDelaySec /c "LBG Studios - Extinction nocturne propre (shutdown /a pour annuler)"
exit 0
