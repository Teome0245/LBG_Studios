# Restaure Qt5Sql.dll (et sqldrivers) depuis C:\Agent_IA\app_deps\vghd si manquants.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\Agent_IA\repair_vghd_deps.ps1

$ErrorActionPreference = "Stop"

function Resolve-VghdBinDir {
    $envFile = "C:\Agent_IA\desktop.env"
    if (Test-Path $envFile) {
        $line = Get-Content -LiteralPath $envFile -Encoding UTF8 -ErrorAction SilentlyContinue |
            Where-Object { $_ -match '^\s*LBG_DESKTOP_APP_MAP_JSON\s*=' } |
            Select-Object -First 1
        if ($line) {
            try {
                $rawJson = ($line -split '=', 2)[1].Trim()
                $map = $rawJson | ConvertFrom-Json
                $entry = $map.vghd
                $exe = if ($entry -is [System.Array]) { $entry[0] } else { $entry }
                if ($exe -and (Test-Path $exe)) {
                    return (Split-Path -Parent $exe)
                }
            } catch {
                # repli ci-dessous
            }
        }
    }
    foreach ($candidate in @("E:\vghd\bin", "C:\Users\sdesh\AppData\Local\vghd\bin")) {
        if (Test-Path $candidate) { return $candidate }
    }
    return "E:\vghd\bin"
}

$bin = Resolve-VghdBinDir
$srcRoot = "C:\Agent_IA\app_deps\vghd"
$sqlSrc = Join-Path $srcRoot "Qt5Sql.dll"
$sqlDst = Join-Path $bin "Qt5Sql.dll"

if (-not (Test-Path $bin)) {
    throw "Dossier VGHD introuvable: $bin"
}

if (Test-Path $sqlDst) {
    Write-Host "OK Qt5Sql.dll deja present"
} elseif (Test-Path $sqlSrc) {
    Copy-Item -Force $sqlSrc $sqlDst
    Write-Host "OK restore Qt5Sql.dll depuis backup"
} else {
    throw "Pas de backup ($sqlSrc). Reinstalle VGHD puis lance backup_vghd_deps.ps1"
}

$pluginsSrc = Join-Path $srcRoot "sqldrivers"
$pluginsDst = Join-Path $bin "sqldrivers"
if ((Test-Path $pluginsSrc) -and -not (Test-Path $pluginsDst)) {
    Copy-Item -Recurse -Force $pluginsSrc $pluginsDst
    Write-Host "OK restore sqldrivers\"
}

$updater = Join-Path $bin "updater.exe"
$disabled = Join-Path $bin "updater.exe.disabled_by_lbg"
if (Test-Path $updater) {
    if (Test-Path $disabled) {
        Remove-Item -LiteralPath $updater -Force -ErrorAction SilentlyContinue
        Write-Host "OK updater.exe recree supprime (disabled_by_lbg deja present)"
    } else {
        Rename-Item -LiteralPath $updater -NewName "updater.exe.disabled_by_lbg" -Force
        Write-Host "OK updater.exe desactive"
    }
}

Write-Host "Done."
