<#
.SYNOPSIS
    Briefing matinal parlé de Lia au démarrage Windows .10 (non-bloquant, 1x/jour).
    Agrège via CT .100 : infra .156 Uptime Kuma + vie/comportements MMO .246 + crons de nuit.
    Ne jette JAMAIS d'erreur bloquante : log dans C:\Agent_IA\logs\morning_briefing.log et exit 0.
#>
param(
    [string]$CompagnonUrl = "http://192.168.0.100:5174",
    [int]$MinHour = 6,
    [int]$MaxHour = 13,
    [int]$HoursWindow = 14,
    [switch]$Force,
    [switch]$NoAudio,
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"
$logDir = "C:\Agent_IA\logs"
$logPath = Join-Path $logDir "morning_briefing.log"
$dateMarker = Join-Path $logDir "last_morning_briefing_date.txt"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-BriefLog([string]$Msg) {
    $ts = Get-Date -Format "s"
    Add-Content -Path $logPath -Value "[$ts] $Msg" -Encoding UTF8
}

$now = Get-Date
$today = $now.ToString("yyyy-MM-dd")
$hour = $now.Hour

if (-not $Force) {
    if ($hour -lt $MinHour -or $hour -gt $MaxHour) {
        Write-BriefLog "SKIP: heure $hour hors fenetre [$MinHour..$MaxHour]."
        exit 0
    }
    if (Test-Path $dateMarker) {
        $lastDate = (Get-Content -Path $dateMarker -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
        if ($lastDate -eq $today) {
            Write-BriefLog "SKIP: briefing deja joue le $today."
            exit 0
        }
    }
}

$base = $CompagnonUrl.TrimEnd("/")
if ($DryRun) {
    Write-BriefLog "DRY-RUN: GET $base/api/briefing/morning?hours=$HoursWindow&save_snapshot=0"
    Write-BriefLog "DRY-RUN: POST $base/api/briefing/morning/speak?hours=$HoursWindow&save_snapshot=1"
    Write-Host "[DRY-RUN] Morning briefing OK ($base)"
    exit 0
}

try {
    # Attendre que le reseau LAN soit pret au demarrage
    Start-Sleep -Seconds 8
    $jsonUrl = "$base/api/briefing/morning?hours=$HoursWindow&save_snapshot=0"
    $brief = Invoke-RestMethod -Uri $jsonUrl -TimeoutSec 15 -ErrorAction Stop
    Write-BriefLog ("OK JSON severity={0} text={1}" -f $brief.severity, $brief.spoken_text)

    if (-not $NoAudio) {
        $speakUrl = "$base/api/briefing/morning/speak?hours=$HoursWindow&save_snapshot=1"
        $tmpFile = Join-Path $logDir "morning_briefing_latest.bin"
        $resp = Invoke-WebRequest -Uri $speakUrl -Method Post -OutFile $tmpFile -PassThru -TimeoutSec 45 -ErrorAction Stop
        $ct = [string]($resp.Headers["Content-Type"])
        $ext = if ($ct -match "wav") { ".wav" } else { ".mp3" }
        $audioFile = Join-Path $logDir ("morning_briefing_latest" + $ext)
        Move-Item -Force -LiteralPath $tmpFile -Destination $audioFile
        Write-BriefLog ("OK AUDIO file={0} ct={1} provider={2}" -f $audioFile, $ct, $resp.Headers["X-LBG-TTS-Provider"])

        try {
            Add-Type -AssemblyName PresentationCore -ErrorAction Stop
            $player = New-Object System.Windows.Media.MediaPlayer
            $player.Open([Uri]$audioFile)
            $player.Volume = 0.85
            $player.Play()
            # Attente de la duree reelle (bornee a 90 s max)
            $waited = 0
            while (-not $player.NaturalDuration.HasTimeSpan -and $waited -lt 10) {
                Start-Sleep -Milliseconds 300
                $waited += 0.3
            }
            if ($player.NaturalDuration.HasTimeSpan) {
                $durSec = [Math]::Min(90, [Math]::Ceiling($player.NaturalDuration.TimeSpan.TotalSeconds) + 1)
                Start-Sleep -Seconds $durSec
            } else {
                Start-Sleep -Seconds 20
            }
            $player.Stop()
            $player.Close()
        } catch {
            Write-BriefLog ("WARN MediaPlayer: " + $_.Exception.Message)
            if ($ext -eq ".wav") {
                try {
                    (New-Object System.Media.SoundPlayer $audioFile).PlaySync()
                } catch {
                    Write-BriefLog ("WARN SoundPlayer: " + $_.Exception.Message)
                }
            }
        }
    }

    Set-Content -Path $dateMarker -Value $today -Encoding ASCII
    Write-BriefLog "DONE: marqueur $today enregistre."
} catch {
    Write-BriefLog ("WARN briefing failed: " + $_.Exception.Message)
}

exit 0
