# Arret propre Strata prod (:8080) pour liberer les 12 Go VRAM RTX 3060.
# Utilise d'abord `strata launch --stop`, puis fallback sur le PID en ecoute sur le port cible uniquement.
#
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\Agent_IA\stop_strata.ps1

$ErrorActionPreference = "Continue"
$agentDir = "C:\Agent_IA"
$logDir = Join-Path $agentDir "logs"
$envFile = Join-Path $agentDir "desktop.env"
$agentLog = Join-Path $logDir "strata_agent.log"
$outLog = Join-Path $logDir "strata_stop.out.log"
$errLog = Join-Path $logDir "strata_stop.err.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-StrataLog {
    param([string]$Message)
    $ts = Get-Date -Format "s"
    Add-Content -Path $agentLog -Value "[$ts] $Message" -Encoding ASCII
}

function Read-DesktopEnvMap {
    param([string]$Path)
    $map = @{}
    if (-not (Test-Path $Path)) { return $map }
    Get-Content -LiteralPath $Path -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) { return }
        $k = $line.Substring(0, $idx).Trim()
        $v = $line.Substring($idx + 1).Trim()
        $map[$k] = $v
    }
    return $map
}

function Resolve-StrataExe {
    param([hashtable]$Cfg)
    if ($Cfg["LBG_STRATA_EXE"] -and (Test-Path $Cfg["LBG_STRATA_EXE"])) {
        return $Cfg["LBG_STRATA_EXE"]
    }
    $cmd = Get-Command strata -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) {
        return $cmd.Source
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Strata\terminal\current\bin\strata.cmd"),
        (Join-Path $env:LOCALAPPDATA "Strata\strata.exe"),
        (Join-Path $env:USERPROFILE ".local\bin\strata.exe"),
        (Join-Path $env:USERPROFILE ".cargo\bin\strata.exe")
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) {
            return $c
        }
    }
    return $null
}

$cfg = Read-DesktopEnvMap -Path $envFile

$port = 8080
if ($cfg["LBG_STRATA_PORT"] -match "^\d+$") {
    $port = [int]$cfg["LBG_STRATA_PORT"]
}

$preset = "UD-IQ3_XXS 128K"
if ($cfg["LBG_STRATA_PRESET"]) {
    $preset = $cfg["LBG_STRATA_PRESET"].Trim()
}

$strataExe = Resolve-StrataExe -Cfg $cfg
if ($strataExe) {
    Write-StrataLog ("Stopping via {0} launch --stop --preset '{1}' (port={2})" -f $strataExe, $preset, $port)
    & $strataExe launch --stop --preset $preset 1> $outLog 2> $errLog
    Start-Sleep -Seconds 2

    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        Write-StrataLog ("Port {0} still listening, retry --stop" -f $port)
        & $strataExe launch --stop 1>> $outLog 2>> $errLog
        Start-Sleep -Seconds 2
    }
} else {
    Write-StrataLog "WARN: strata executable not found, checking port listener directly"
}

$conns = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
if ($conns.Count -gt 0) {
    $pids = @($conns | ForEach-Object { [int]$_.OwningProcess } | Where-Object { $_ -gt 0 } | Sort-Object -Unique)
    foreach ($p in $pids) {
        Write-StrataLog ("Fallback stop pid={0} listening on port {1}" -f $p, $port)
        Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
        & taskkill.exe /F /PID $p /T 2>$null | Out-Null
    }
}

Write-StrataLog ("Stop complete port={0} still_listening={1}" -f $port, ([bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)))
exit 0
