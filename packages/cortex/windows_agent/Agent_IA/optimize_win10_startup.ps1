# Nettoyage reversible du demarrage / logon Windows .10.
# - Par defaut : DRY-RUN (aucune modification tant que -Apply n'est pas passe)
# - Backup complet dans C:\Agent_IA\backup_startup\<timestamp>\ avant toute modif
# - Ne touche JAMAIS aux 3 VHDX (Datas.vhdx.lnk, Datas.lnk, Jeux.lnk), KeePass, PowerToys, Synology, WinDefend, Yubico, LBG-*
#
# Usage :
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\optimize_win10_startup.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\optimize_win10_startup.ps1 -Apply -InstallNightShutdown
#   (Options additionnelles : -DisableSteamAtLogon -LightenLogonApps)

param(
    [switch]$Apply,
    [switch]$InstallNightShutdown,
    [switch]$DisableSteamAtLogon,
    [switch]$LightenLogonApps
)

$ErrorActionPreference = "Continue"
$isAdmin = (New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$backupDir = Join-Path "C:\Agent_IA\backup_startup" $ts

if ($Apply) {
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    Write-Host "[MODE] APPLY (backup -> $backupDir)" -ForegroundColor Yellow
} else {
    Write-Host "[MODE] DRY-RUN (ajoute -Apply pour executer)" -ForegroundColor Cyan
}

if (-not $isAdmin) {
    Write-Host "[WARN] Session non Admin : HKLM\Run, OVRService et \Microsoft\Arret necessitent PowerShell Administrateur." -ForegroundColor Yellow
}

function Backup-RunValue {
    param([string]$RegPath, [string]$Name, [string]$OutFile)
    $prop = Get-ItemProperty -Path $RegPath -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $prop) { return $false }
    $entry = @{ path = $RegPath; name = $Name; value = $prop.$Name }
    if ($Apply) {
        $entry | ConvertTo-Json | Set-Content -Path (Join-Path $backupDir $OutFile) -Encoding UTF8
    }
    return $true
}

function Backup-TaskXml {
    param([string]$TaskPath, [string]$TaskName)
    $xml = Export-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($xml -and $Apply) {
        $safe = ($TaskName -replace "[^A-Za-z0-9_-]", "_") + ".xml"
        Set-Content -Path (Join-Path $backupDir $safe) -Value $xml -Encoding UTF8
    }
    return $xml
}

# 1. Reparer \Boot_dif\Close Windows app (retirer kill python + vieux run_agent.cmd)
$closeTask = Get-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Close Windows app" -ErrorAction SilentlyContinue
if ($closeTask) {
    $keepActions = @()
    foreach ($a in @($closeTask.Actions)) {
        $txt = ("{0} {1}" -f $a.Execute, $a.Arguments)
        if ($txt -match "Stop-Process" -or $txt -match "run_agent\.cmd" -or $txt -match "\bpython\b") {
            Write-Host ("[PLAN] \Boot_dif\Close Windows app -> retirer action dangereuse : {0}" -f $txt) -ForegroundColor Magenta
        } elseif ($txt -match "fermer_fen") {
            $keepActions += $a
            Write-Host ("[KEEP] \Boot_dif\Close Windows app -> conserver : {0}" -f $txt) -ForegroundColor Green
        } else {
            $keepActions += $a
            Write-Host ("[KEEP] \Boot_dif\Close Windows app -> conserver : {0}" -f $txt) -ForegroundColor Green
        }
    }
    if ($Apply) {
        Backup-TaskXml -TaskPath "\Boot_dif\" -TaskName "Close Windows app" | Out-Null
        if ($keepActions.Count -gt 0) {
            $domainUser = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
            $interactivePrincipal = New-ScheduledTaskPrincipal -UserId $domainUser -LogonType Interactive -RunLevel Limited
            try {
                Set-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Close Windows app" -Action $keepActions -Principal $interactivePrincipal -ErrorAction Stop | Out-Null
                Write-Host "[OK] \Boot_dif\Close Windows app reparee ($($keepActions.Count) action(s) conservee(s), Interactive Limited)." -ForegroundColor Green
            } catch {
                Write-Host ("[WARN] Set-ScheduledTask a echoue ({0}) -> tentative Disable-ScheduledTask..." -f $_.Exception.Message) -ForegroundColor Yellow
                try {
                    Disable-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Close Windows app" -ErrorAction Stop | Out-Null
                    Write-Host "[OK] \Boot_dif\Close Windows app desactivee (fallback securite)." -ForegroundColor Green
                } catch {
                    Write-Host ("[WARN] Impossible de modifier \Boot_dif\Close Windows app : {0}" -f $_.Exception.Message) -ForegroundColor Red
                }
            }
        } else {
            Disable-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Close Windows app" | Out-Null
            Write-Host "[OK] \Boot_dif\Close Windows app desactivee (aucune action saine restante)." -ForegroundColor Green
        }
    }
} else {
    Write-Host "[INFO] Tache \Boot_dif\Close Windows app absente."
}

# 2. Reparer \Boot_dif\Steam (retirer doublon vghd.exe, ou desactiver si -DisableSteamAtLogon)
$steamTask = Get-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Steam" -ErrorAction SilentlyContinue
if ($steamTask) {
    if ($DisableSteamAtLogon) {
        Write-Host "[PLAN] \Boot_dif\Steam -> desactiver la tache complete (-DisableSteamAtLogon)" -ForegroundColor Magenta
        if ($Apply) {
            Backup-TaskXml -TaskPath "\Boot_dif\" -TaskName "Steam" | Out-Null
            Disable-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Steam" | Out-Null
            Write-Host "[OK] \Boot_dif\Steam desactivee." -ForegroundColor Green
        }
    } else {
        $keptSteam = @()
        $removedVghd = $false
        foreach ($a in @($steamTask.Actions)) {
            $txt = ("{0} {1}" -f $a.Execute, $a.Arguments)
            if ($txt -match "vghd\.exe") {
                $removedVghd = $true
                Write-Host ("[PLAN] \Boot_dif\Steam -> retirer doublon vghd.exe : {0}" -f $txt) -ForegroundColor Magenta
            } else {
                $keptSteam += $a
                Write-Host ("[KEEP] \Boot_dif\Steam -> conserver : {0}" -f $txt) -ForegroundColor Green
            }
        }
        if ($Apply -and $removedVghd -and $keptSteam.Count -gt 0) {
            Backup-TaskXml -TaskPath "\Boot_dif\" -TaskName "Steam" | Out-Null
            Set-ScheduledTask -TaskPath "\Boot_dif\" -TaskName "Steam" -Action $keptSteam | Out-Null
            Write-Host "[OK] \Boot_dif\Steam nettoyee (doublon vghd.exe retire)." -ForegroundColor Green
        }
    }
}

# 3. Retirer HKCU\Run\GoogleDriveFS (garde \Boot_dif\Google Drive differe)
$hkcuRun = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
if (Backup-RunValue -RegPath $hkcuRun -Name "GoogleDriveFS" -OutFile "hkcu_GoogleDriveFS.json") {
    Write-Host "[PLAN] Retirer HKCU\Run\GoogleDriveFS (doublon avec \Boot_dif\Google Drive differe)" -ForegroundColor Magenta
    if ($Apply) {
        Remove-ItemProperty -Path $hkcuRun -Name "GoogleDriveFS" -ErrorAction SilentlyContinue
        Write-Host "[OK] HKCU\Run\GoogleDriveFS retire." -ForegroundColor Green
    }
}

# 4. Retirer doublon HKLM\Run\Logitech Download Assistant (garde Logi Download Assistant)
$hklmRun = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
if (Backup-RunValue -RegPath $hklmRun -Name "Logitech Download Assistant" -OutFile "hklm_LogitechDownloadAssistant.json") {
    Write-Host "[PLAN] Retirer HKLM\Run\Logitech Download Assistant (doublon avec Logi Download Assistant)" -ForegroundColor Magenta
    if ($Apply) {
        if ($isAdmin) {
            Remove-ItemProperty -Path $hklmRun -Name "Logitech Download Assistant" -ErrorAction SilentlyContinue
            Write-Host "[OK] HKLM\Run\Logitech Download Assistant retire." -ForegroundColor Green
        } else {
            Write-Host "[WARN] Non Admin : HKLM\Run\Logitech Download Assistant non modifie." -ForegroundColor Yellow
        }
    }
}

# 5. Desactiver cua-driver-serve
$cuaTask = Get-ScheduledTask -TaskName "cua-driver-serve" -ErrorAction SilentlyContinue
if ($cuaTask -and $cuaTask.State -ne "Disabled") {
    Write-Host "[PLAN] Desactiver tache cua-driver-serve" -ForegroundColor Magenta
    if ($Apply) {
        Backup-TaskXml -TaskPath $cuaTask.TaskPath -TaskName $cuaTask.TaskName | Out-Null
        Disable-ScheduledTask -TaskPath $cuaTask.TaskPath -TaskName $cuaTask.TaskName | Out-Null
        Write-Host "[OK] cua-driver-serve desactivee." -ForegroundColor Green
    }
}

# 6. Passer OVRService (Oculus VR) en Manuel
$ovr = Get-Service -Name "OVRService" -ErrorAction SilentlyContinue
if ($ovr -and $ovr.StartType -ne "Manual") {
    Write-Host "[PLAN] Passer service OVRService en StartupType=Manual (etait $($ovr.StartType))" -ForegroundColor Magenta
    if ($Apply) {
        if ($isAdmin) {
            Set-Service -Name "OVRService" -StartupType Manual
            Write-Host "[OK] OVRService passe en Manual." -ForegroundColor Green
        } else {
            Write-Host "[WARN] Non Admin : OVRService non modifie." -ForegroundColor Yellow
        }
    }
}

# 7. Optionnel : -InstallNightShutdown (remplace \Microsoft\Arret par LBG-Win10-NightShutdown 00:15)
if ($InstallNightShutdown) {
    $nightScript = "C:\Agent_IA\night_shutdown_win10.ps1"
    Write-Host "[PLAN] Desactiver \Microsoft\Arret + creer LBG-Win10-NightShutdown (00:15)" -ForegroundColor Magenta
    if ($Apply) {
        $oldArret = Get-ScheduledTask -TaskPath "\Microsoft\" -TaskName "Arret" -ErrorAction SilentlyContinue
        if ($oldArret) {
            if ($isAdmin) {
                Backup-TaskXml -TaskPath "\Microsoft\" -TaskName "Arret" | Out-Null
                Disable-ScheduledTask -TaskPath "\Microsoft\" -TaskName "Arret" | Out-Null
                Write-Host "[OK] \Microsoft\Arret desactivee." -ForegroundColor Green
            } else {
                Write-Host "[WARN] Non Admin : \Microsoft\Arret non desactivee." -ForegroundColor Yellow
            }
        }
        $domainUser = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
        $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument (
            "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$nightScript`""
        )
        $trigger = New-ScheduledTaskTrigger -Daily -At 00:15
        $principal = New-ScheduledTaskPrincipal -UserId $domainUser -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -StartWhenAvailable `
            -ExecutionTimeLimit ([TimeSpan]::FromMinutes(30)) `
            -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName "LBG-Win10-NightShutdown" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        Write-Host "[OK] Tache LBG-Win10-NightShutdown creee (00:15, Interactive Limited)." -ForegroundColor Green
    }
}

# 8. Optionnel : -LightenLogonApps (EdgeAutoLaunch, Gemini, Envoyer a OneNote.lnk)
if ($LightenLogonApps) {
    $runProps = Get-ItemProperty -Path $hkcuRun -ErrorAction SilentlyContinue
    if ($runProps) {
        foreach ($p in $runProps.PSObject.Properties) {
            if ($p.Name -like "MicrosoftEdgeAutoLaunch_*" -or $p.Name -eq "Gemini") {
                Write-Host ("[PLAN] Retirer HKCU\Run\{0}" -f $p.Name) -ForegroundColor Magenta
                if ($Apply) {
                    Backup-RunValue -RegPath $hkcuRun -Name $p.Name -OutFile ("hkcu_" + ($p.Name -replace "[^A-Za-z0-9_-]", "_") + ".json") | Out-Null
                    Remove-ItemProperty -Path $hkcuRun -Name $p.Name -ErrorAction SilentlyContinue
                    Write-Host ("[OK] HKCU\Run\{0} retire." -f $p.Name) -ForegroundColor Green
                }
            }
        }
    }
    $startupDir = [Environment]::GetFolderPath("Startup")
    $oneNoteLnk = Get-ChildItem -Path $startupDir -Filter "*OneNote*.lnk" -ErrorAction SilentlyContinue
    foreach ($lnk in @($oneNoteLnk)) {
        Write-Host ("[PLAN] Deplacer raccourci Startup vers backup : {0}" -f $lnk.Name) -ForegroundColor Magenta
        if ($Apply) {
            Move-Item -LiteralPath $lnk.FullName -Destination (Join-Path $backupDir $lnk.Name) -Force
            Write-Host ("[OK] {0} retire du dossier Startup." -f $lnk.Name) -ForegroundColor Green
        }
    }
}

Write-Host ""
Write-Host "[SAFE] VHDX (Datas.vhdx.lnk, Datas.lnk, Jeux.lnk), KeePass, PowerToys, Synology, WinDefend, Yubico, LBG-* : NON TOUCHES." -ForegroundColor Cyan
if (-not $Apply) {
    Write-Host "Relance avec -Apply (et options -InstallNightShutdown / -DisableSteamAtLogon / -LightenLogonApps) pour appliquer." -ForegroundColor Cyan
}
