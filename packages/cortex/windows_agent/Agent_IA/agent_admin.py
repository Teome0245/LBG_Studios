"""Agent_IA Admin (:5006) — Instance Windows privilégiée (allowlist stricte + token + audit).

Complète l'instance utilisateur `:5005` (Session 1 interactive) :
- `:5005` = bureau, UI, navigateur, ComfyUI, fichiers utilisateur (droits limités)
- `:5006` = diagnostics et maintenance système (SMART, journal d'événements, TRIM,
  gestion AHCI, extension de partition non destructive, services), protégée par :
  1. Fail-closed sur `LBG_ADMIN_TOKEN` (`X-Admin-Token`, comparaison temps constant)
  2. Allowlist d'IP clientes (`LBG_ADMIN_ALLOWED_IPS`)
  3. Liste blanche stricte d'actions paramétrées (aucun shell arbitraire)
  4. Journal d'audit JSONL (`C:\\Agent_IA\\logs\\admin_audit.jsonl`)
  5. Exécution hors boucle asyncio (`asyncio.to_thread`) avec timeouts durs.
"""

from __future__ import annotations

import asyncio
import ctypes
import hmac
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_ENV_PATH = BASE_DIR / "admin.env"
DEFAULT_AUDIT_LOG = BASE_DIR / "logs" / "admin_audit.jsonl"

DEFAULT_ALLOWED_IPS = "127.0.0.1,::1,192.168.0.10,192.168.0.100,192.168.0.143"

SMART_ATTR_NAMES: dict[int, str] = {
    5: "Reallocated_Sector_Count",
    9: "Power_On_Hours",
    177: "Wear_Leveling_Count",
    179: "Used_Reserved_Block_Count_Total",
    181: "Program_Fail_Count_Total",
    182: "Erase_Fail_Count_Total",
    183: "Runtime_Bad_Block",
    187: "Uncorrectable_Error_Count",
    190: "Airflow_Temperature_C",
    195: "ECC_Error_Rate",
    199: "UDMA_CRC_Error_Count",
    235: "POR_Recovery_Count",
    241: "Total_LBAs_Written",
}

ALLOWED_MACHINE_ENV_KEYS = frozenset(
    {"OLLAMA_MODELS", "OLLAMA_HOST", "HF_HOME", "TORCH_HOME"}
)
SAFE_SERVICE_RE = re.compile(r"^[A-Za-z0-9_.\-]{2,64}$")
SAFE_DRIVE_RE = re.compile(r"^[A-Z]$")

app = FastAPI(title="LBG Agent_IA Admin", version="0.1.0")


class AdminActionRequest(BaseModel):
    action: str = Field(..., min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)


def _load_env_file(path: Path | None = None) -> dict[str, str]:
    target = path or Path(os.environ.get("LBG_ADMIN_ENV_FILE", str(DEFAULT_ENV_PATH)))
    values: dict[str, str] = {}
    if target.is_file():
        for raw_line in target.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val
    return values


def _get_setting(key: str, default: str = "") -> str:
    env_val = os.environ.get(key)
    if env_val is not None and env_val.strip() != "":
        return env_val.strip()
    file_vals = _load_env_file()
    return file_vals.get(key, default).strip()


def _get_allowed_ips() -> set[str]:
    raw = _get_setting("LBG_ADMIN_ALLOWED_IPS", DEFAULT_ALLOWED_IPS)
    return {ip.strip() for ip in raw.split(",") if ip.strip()}


def _is_windows_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _audit_log(client_ip: str, action: str, parameters: dict[str, Any], status: str, detail: str = "") -> None:
    log_path = Path(_get_setting("LBG_ADMIN_AUDIT_LOG", str(DEFAULT_AUDIT_LOG)))
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "client_ip": client_ip,
            "action": action,
            "parameters": parameters,
            "status": status,
            "detail": detail[:300],
        }
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
    except OSError:
        pass


def decode_ata_smart_bytes(vendor_bytes: list[int] | bytes) -> list[dict[str, Any]]:
    """Décode le bloc VendorSpecific (362+ octets) de MSStorageDriver_ATAPISmartData."""
    attrs: list[dict[str, Any]] = []
    if not vendor_bytes or len(vendor_bytes) < 362:
        return attrs
    for offset in range(2, 362, 12):
        attr_id = int(vendor_bytes[offset])
        if attr_id == 0:
            continue
        current_val = int(vendor_bytes[offset + 3])
        worst_val = int(vendor_bytes[offset + 4])
        raw_val = (
            int(vendor_bytes[offset + 5])
            + (int(vendor_bytes[offset + 6]) << 8)
            + (int(vendor_bytes[offset + 7]) << 16)
            + (int(vendor_bytes[offset + 8]) << 24)
            + (int(vendor_bytes[offset + 9]) << 32)
            + (int(vendor_bytes[offset + 10]) << 40)
        )
        attrs.append(
            {
                "id": attr_id,
                "name": SMART_ATTR_NAMES.get(attr_id, f"Attr_{attr_id}"),
                "value": current_val,
                "worst": worst_val,
                "raw": raw_val,
            }
        )
    return attrs


def _run_ps(ps_code: str, timeout: int = 25) -> dict[str, Any]:
    if os.name != "nt":
        return {"rc": -1, "out": "", "err": "Agent_IA Admin requires Windows."}
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "rc": proc.returncode,
            "out": proc.stdout.strip(),
            "err": proc.stderr.strip(),
            "elapsed_s": round(time.monotonic() - t0, 2),
        }
    except subprocess.TimeoutExpired:
        return {"rc": -2, "out": "", "err": f"PowerShell timeout after {timeout}s"}


def _parse_ps_json(res: dict[str, Any]) -> Any:
    if res.get("rc") != 0:
        raise RuntimeError(res.get("err") or f"PowerShell failed rc={res.get('rc')}")
    raw = res.get("out") or ""
    if not raw:
        return None
    return json.loads(raw)


def _validate_drive_letter(raw: Any) -> str:
    letter = str(raw or "").strip().upper().rstrip(":\\")
    if not SAFE_DRIVE_RE.match(letter):
        raise ValueError(f"Lettre de lecteur invalide : {raw!r} (attendu A-Z)")
    return letter


# ---------------------------------------------------------------------------
# Actions Admin en liste blanche
# ---------------------------------------------------------------------------


def action_smart_health(params: dict[str, Any]) -> dict[str, Any]:
    filter_text = str(params.get("filter") or "").strip().lower()
    ps_code = r"""
$ErrorActionPreference = 'SilentlyContinue'
$status = @(Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_FailurePredictStatus |
    Select-Object InstanceName, PredictFailure, Reason)
$raw = @(Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_ATAPISmartData | ForEach-Object {
    [PSCustomObject]@{
        InstanceName = $_.InstanceName
        Bytes = @($_.VendorSpecific)
    }
})
$phys = @(Get-PhysicalDisk | ForEach-Object {
    $rel = $_ | Get-StorageReliabilityCounter
    [PSCustomObject]@{
        DeviceId = "$($_.DeviceId)"
        Name = "$($_.FriendlyName)"
        Firmware = "$($_.FirmwareVersion)"
        Bus = "$($_.BusType)"
        Health = "$($_.HealthStatus)"
        OpStatus = ($_.OperationalStatus -join ',')
        Size_GB = [math]::Round($_.Size / 1GB, 1)
        Wear = if ($rel) { $rel.Wear } else { $null }
        Temperature = if ($rel) { $rel.Temperature } else { $null }
        ReadErrorsTotal = if ($rel) { $rel.ReadErrorsTotal } else { $null }
        ReadErrorsUncorrected = if ($rel) { $rel.ReadErrorsUncorrected } else { $null }
        WriteErrorsTotal = if ($rel) { $rel.WriteErrorsTotal } else { $null }
        PowerOnHours = if ($rel) { $rel.PowerOnHours } else { $null }
    }
})
[PSCustomObject]@{
    predict_status = $status
    smart_raw = $raw
    physical_disks = $phys
} | ConvertTo-Json -Depth 4 -Compress
"""
    data = _parse_ps_json(_run_ps(ps_code, timeout=25)) or {}
    decoded_disks: list[dict[str, Any]] = []
    for item in data.get("smart_raw") or []:
        inst = str(item.get("InstanceName") or "")
        if filter_text and filter_text not in inst.lower():
            continue
        attrs = decode_ata_smart_bytes(item.get("Bytes") or [])
        key_attrs = [a for a in attrs if a["id"] in SMART_ATTR_NAMES]
        warnings: list[str] = []
        for a in key_attrs:
            if a["id"] in (5, 183, 187) and a["raw"] > 0:
                warnings.append(f"CRITICAL:{a['name']}={a['raw']}")
            elif a["id"] == 199 and a["raw"] > 0:
                warnings.append(f"SATA_CABLE_CRC:{a['raw']}")
        decoded_disks.append(
            {
                "instance": inst,
                "warnings": warnings,
                "attributes": key_attrs,
            }
        )
    return {
        "is_admin": _is_windows_admin(),
        "predict_status": data.get("predict_status") or [],
        "smart_disks": decoded_disks,
        "physical_disks": data.get("physical_disks") or [],
    }


def action_disk_layout(params: dict[str, Any]) -> dict[str, Any]:
    drive = _validate_drive_letter(params.get("drive", "C"))
    ps_code = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$vols = @(Get-Volume | Where-Object {{ $_.Size -gt 0 }} | ForEach-Object {{
    [PSCustomObject]@{{
        DriveLetter = "$($_.DriveLetter)"
        Label = "$($_.FileSystemLabel)"
        FS = "$($_.FileSystem)"
        Health = "$($_.HealthStatus)"
        Total_GB = [math]::Round($_.Size / 1GB, 2)
        Free_GB = [math]::Round($_.SizeRemaining / 1GB, 2)
        Free_Pct = [math]::Round(100 * $_.SizeRemaining / $_.Size, 1)
    }}
}})
$parts = @(Get-Partition | Sort-Object DiskNumber, Offset | ForEach-Object {{
    [PSCustomObject]@{{
        DiskNumber = $_.DiskNumber
        PartNum = $_.PartitionNumber
        DriveLetter = "$($_.DriveLetter)"
        Type = "$($_.Type)"
        Start_GB = [math]::Round($_.Offset / 1GB, 2)
        Size_GB = [math]::Round($_.Size / 1GB, 2)
        End_GB = [math]::Round(($_.Offset + $_.Size) / 1GB, 2)
    }}
}})
$sz = Get-PartitionSupportedSize -DriveLetter '{drive}'
$cur = Get-Partition -DriveLetter '{drive}'
[PSCustomObject]@{{
    volumes = $vols
    partitions = $parts
    target_drive = '{drive}'
    target_current_gb = if ($cur) {{ [math]::Round($cur.Size / 1GB, 2) }} else {{ $null }}
    target_min_gb = if ($sz) {{ [math]::Round($sz.SizeMin / 1GB, 2) }} else {{ $null }}
    target_max_gb = if ($sz) {{ [math]::Round($sz.SizeMax / 1GB, 2) }} else {{ $null }}
}} | ConvertTo-Json -Depth 4 -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=25)) or {}


def action_event_logs(params: dict[str, Any]) -> dict[str, Any]:
    hours = max(1, min(int(params.get("hours", 24)), 168))
    max_events = max(5, min(int(params.get("max_events", 30)), 100))
    ps_code = rf"""
$ErrorActionPreference = 'SilentlyContinue'
$since = (Get-Date).AddHours(-{hours})
$ev = @(Get-WinEvent -FilterHashtable @{{
    LogName='System';
    ProviderName='disk','storahci','stornvme','ntfs','vhdmp','PartMgr','volmgr';
    Level=1,2,3;
    StartTime=$since
}} -MaxEvents 2000)
$summary = @($ev | Group-Object ProviderName, Id | ForEach-Object {{
    [PSCustomObject]@{{
        Key = $_.Name
        Count = $_.Count
        First = ($_.Group | Sort-Object TimeCreated | Select-Object -First 1).TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        Last = ($_.Group | Sort-Object TimeCreated -Descending | Select-Object -First 1).TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
    }}
}})
$recent = @($ev | Select-Object -First {max_events} | ForEach-Object {{
    $m = ($_.Message -replace '\s+',' ')
    if ($m.Length -gt 200) {{ $m = $m.Substring(0, 200) }}
    [PSCustomObject]@{{
        Time = $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
        Provider = "$($_.ProviderName)"
        Id = $_.Id
        Level = "$($_.LevelDisplayName)"
        Msg = $m
    }}
}})
[PSCustomObject]@{{ hours = {hours}; summary = $summary; recent = $recent }} | ConvertTo-Json -Depth 4 -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=25)) or {}


def action_ahci_power_status(_params: dict[str, Any]) -> dict[str, Any]:
    ps_code = r"""
$scheme = (powercfg /getactivescheme) -join ' '
$q = (powercfg /q SCHEME_CURRENT 0012ee47-9041-4b5d-9b77-535fba8b1442 0b2d69d7-a2a1-449c-9680-f91c70521c60 2>&1) -join "`n"
[PSCustomObject]@{ active_scheme = $scheme; ahci_lpm_query = $q } | ConvertTo-Json -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=15)) or {}


def action_disable_ahci_lpm(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    ps_code = r"""
$sub = '0012ee47-9041-4b5d-9b77-535fba8b1442'
$lpm = '0b2d69d7-a2a1-449c-9680-f91c70521c60'
powercfg /setacvalueindex SCHEME_CURRENT $sub $lpm 0
powercfg /setdcvalueindex SCHEME_CURRENT $sub $lpm 0
powercfg /setactive SCHEME_CURRENT
$q = (powercfg /q SCHEME_CURRENT $sub $lpm 2>&1) -join "`n"
[PSCustomObject]@{ status = 'applied'; mode = 'Active (0)'; verify = $q } | ConvertTo-Json -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=15)) or {}


def action_optimize_volume(params: dict[str, Any]) -> dict[str, Any]:
    drive = _validate_drive_letter(params.get("drive", "C"))
    res = _run_ps(f"Optimize-Volume -DriveLetter '{drive}' -ReTrim -Verbose 4>&1 | Out-String", timeout=45)
    if res["rc"] != 0:
        raise RuntimeError(res["err"] or res["out"])
    return {"drive": drive, "output": res["out"], "elapsed_s": res["elapsed_s"]}


def action_resize_partition_extend(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    drive = _validate_drive_letter(params.get("drive", "C"))
    to_max = bool(params.get("to_max", False))
    add_gb = params.get("add_gb")
    if not to_max:
        if add_gb is None:
            raise ValueError("Spécifier add_gb (ex: 100) ou to_max: true")
        add_gb_float = float(add_gb)
        if add_gb_float <= 0 or add_gb_float > 4096:
            raise ValueError(f"add_gb hors bornes (0 < add_gb <= 4096) : {add_gb_float}")
        size_expr = f"[uint64]($cur.Size + [math]::Floor({add_gb_float} * 1GB))"
    else:
        size_expr = "$sz.SizeMax"

    ps_code = rf"""
$ErrorActionPreference = 'Stop'
$cur = Get-Partition -DriveLetter '{drive}'
$sz = Get-PartitionSupportedSize -DriveLetter '{drive}'
$target = {size_expr}
if ($target -le $cur.Size) {{ throw "Target ($target) <= taille actuelle ($($cur.Size)). Seule l'extension est autorisee." }}
if ($target -gt $sz.SizeMax) {{ throw "Target ($([math]::Round($target/1GB,2)) Go) > max extensible ($([math]::Round($sz.SizeMax/1GB,2)) Go)." }}
$before_gb = [math]::Round($cur.Size / 1GB, 2)
Resize-Partition -DriveLetter '{drive}' -Size $target
$after = Get-Partition -DriveLetter '{drive}'
$vol = Get-Volume -DriveLetter '{drive}'
[PSCustomObject]@{{
    drive = '{drive}'
    before_gb = $before_gb
    after_gb = [math]::Round($after.Size / 1GB, 2)
    free_gb = [math]::Round($vol.SizeRemaining / 1GB, 2)
}} | ConvertTo-Json -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=45)) or {}


def action_set_hibernation(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    enabled = bool(params.get("enabled", False))
    mode = "on" if enabled else "off"
    res = _run_ps(f"powercfg /h {mode}", timeout=15)
    if res["rc"] != 0:
        raise RuntimeError(res["err"] or res["out"])
    return {"hibernation": mode, "output": res["out"]}


def action_set_machine_env(params: dict[str, Any]) -> dict[str, Any]:
    key = str(params.get("key") or "").strip()
    value = str(params.get("value") or "").strip()
    if key not in ALLOWED_MACHINE_ENV_KEYS:
        raise ValueError(f"Clé non autorisée : {key!r} (autorisées: {sorted(ALLOWED_MACHINE_ENV_KEYS)})")
    if not value or len(value) > 260 or any(c in value for c in ('"', "'", "`", ";", "|", "\n", "\r")):
        raise ValueError("Valeur de variable d'environnement invalide")
    ps_code = (
        f"[Environment]::SetEnvironmentVariable('{key}', '{value}', 'Machine'); "
        f"[PSCustomObject]@{{ key='{key}'; value=[Environment]::GetEnvironmentVariable('{key}','Machine') }} | ConvertTo-Json -Compress"
    )
    return _parse_ps_json(_run_ps(ps_code, timeout=15)) or {}


def action_service_status(params: dict[str, Any]) -> dict[str, Any]:
    name = str(params.get("name") or "").strip()
    if name and not SAFE_SERVICE_RE.match(name.replace("*", "")):
        raise ValueError(f"Nom de service invalide : {name!r}")
    flt = f"-Name '{name}'" if name else ""
    ps_code = (
        f"@(Get-Service {flt} | Select-Object -First 40 Name, DisplayName, Status, StartType) "
        f"| ConvertTo-Json -Compress"
    )
    return {"services": _parse_ps_json(_run_ps(ps_code, timeout=15)) or []}


def action_restart_service(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    name = str(params.get("name") or "").strip()
    if not SAFE_SERVICE_RE.match(name):
        raise ValueError(f"Nom de service invalide : {name!r}")
    ps_code = (
        f"Restart-Service -Name '{name}' -Force -ErrorAction Stop; "
        f"Get-Service -Name '{name}' | Select-Object Name, Status | ConvertTo-Json -Compress"
    )
    return _parse_ps_json(_run_ps(ps_code, timeout=30)) or {}


CONTROLLED_SERVICES_ALLOWLIST: frozenset[str] = frozenset({
    "OVRService",
    "MSI_Center_Service",
    "MSI_Case_Service",
    "WSLService",
})


def action_service_control(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    name = str(params.get("name") or "").strip()
    if name not in CONTROLLED_SERVICES_ALLOWLIST:
        raise ValueError(
            f"Service non autorisé : {name!r}. Allowlist : {', '.join(sorted(CONTROLLED_SERVICES_ALLOWLIST))}"
        )
    op = str(params.get("op") or "").strip().lower()
    cmd_map = {
        "start": f"Start-Service -Name '{name}' -ErrorAction Stop",
        "stop": f"Stop-Service -Name '{name}' -Force -ErrorAction Stop",
        "set_manual": f"Set-Service -Name '{name}' -StartupType Manual -ErrorAction Stop",
        "set_auto": f"Set-Service -Name '{name}' -StartupType Automatic -ErrorAction Stop",
    }
    if op not in cmd_map:
        raise ValueError(f"Opération invalide : {op!r}. Attendu : start, stop, set_manual, set_auto.")
    ps_code = (
        f"{cmd_map[op]}; "
        f"Get-Service -Name '{name}' | Select-Object Name, Status, StartType | ConvertTo-Json -Compress"
    )
    return _parse_ps_json(_run_ps(ps_code, timeout=30)) or {}


def action_agent_user_health(params: dict[str, Any]) -> dict[str, Any]:
    raw_port = params.get("port", 5005)
    try:
        port = int(raw_port)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Port invalide : {raw_port!r}") from exc
    if port < 1024 or port > 65535:
        raise ValueError(f"Port hors bornes (1024..65535) : {port}")
    url = f"http://127.0.0.1:{port}/healthz"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            data = json.loads(body) if body else {}
            return {"reachable": True, "url": url, "healthz": data}
    except Exception as exc:
        return {"reachable": False, "url": url, "error": f"{type(exc).__name__}: {exc}"}


def action_restart_agent_user(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    force_kill = bool(params.get("force_kill", True))
    kill_flag = "$true" if force_kill else "$false"
    ps_code = rf"""
$ErrorActionPreference = 'Stop'
$forceKill = {kill_flag}
$killed = @()
if ($forceKill) {{
    $conns = @(Get-NetTCPConnection -LocalPort 5005 -State Listen -ErrorAction SilentlyContinue)
    $pids = @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object {{ $_ }})
    foreach ($p in $pids) {{
        try {{
            Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
            $killed += $p
        }} catch {{}}
    }}
    for ($i = 0; $i -lt 20; $i++) {{
        $still = @(Get-NetTCPConnection -LocalPort 5005 -State Listen -ErrorAction SilentlyContinue)
        if ($still.Count -eq 0) {{ break }}
        Start-Sleep -Milliseconds 250
    }}
}}

$candidates = @('LBG-AgentIA-restart-morning', 'LBG-AgentIA-restart-evening', 'LBG-AgentIA-logon')
$chosen = $null
foreach ($t in $candidates) {{
    $found = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    if ($found) {{
        $chosen = $t
        break
    }}
}}
if (-not $chosen) {{
    throw "Aucune tache interactive LBG-AgentIA-* trouvee ($($candidates -join ', '))"
}}

Start-ScheduledTask -TaskName $chosen

$ok = $false
$sessId = $null
$sess0Risk = $null
for ($i = 0; $i -lt 20; $i++) {{
    Start-Sleep -Seconds 1
    try {{
        $h = Invoke-RestMethod 'http://127.0.0.1:5005/healthz' -TimeoutSec 2
        if ($h.status -eq 'ok') {{
            $ok = $true
            if ($h.session) {{
                $sessId = $h.session.self_session_id
                $sess0Risk = $h.session.session0_risk
            }}
            break
        }}
    }} catch {{}}
}}

[PSCustomObject]@{{
    killed_pids = @($killed)
    task_triggered = $chosen
    healthz_ok = $ok
    session_id = $sessId
    session0_risk = $sess0Risk
}} | ConvertTo-Json -Depth 4 -Compress
"""
    return _parse_ps_json(_run_ps(ps_code, timeout=35)) or {}


def _resolve_restart_admin_script() -> Path:
    candidates = [BASE_DIR / "restart_admin_agent.ps1", Path(r"C:\Agent_IA\restart_admin_agent.ps1")]
    for p in candidates:
        if p.is_file():
            return p
    raise RuntimeError(f"Script restart_admin_agent.ps1 introuvable ({candidates[0]})")


def action_restart_self(params: dict[str, Any]) -> dict[str, Any]:
    if not params.get("confirm"):
        raise ValueError("Confirmation requise : passer parameters.confirm = true")
    script = _resolve_restart_admin_script()
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(script),
        "-DelaySeconds",
        "1",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )
    return {"status": "restarting", "pid": os.getpid(), "script": str(script)}


ADMIN_ACTIONS: dict[str, Any] = {
    "smart_health": action_smart_health,
    "disk_layout": action_disk_layout,
    "event_logs": action_event_logs,
    "ahci_power_status": action_ahci_power_status,
    "disable_ahci_lpm": action_disable_ahci_lpm,
    "optimize_volume": action_optimize_volume,
    "resize_partition_extend": action_resize_partition_extend,
    "set_hibernation": action_set_hibernation,
    "set_machine_env": action_set_machine_env,
    "service_status": action_service_status,
    "restart_service": action_restart_service,
    "service_control": action_service_control,
    "agent_user_health": action_agent_user_health,
    "restart_agent_user": action_restart_agent_user,
    "restart_self": action_restart_self,
}


def _check_access(request: Request, x_admin_token: str | None) -> str:
    client_ip = request.client.host if request.client else "unknown"
    allowed_ips = _get_allowed_ips()
    if allowed_ips and client_ip not in allowed_ips:
        _audit_log(client_ip, "_auth", {}, "denied_ip")
        raise HTTPException(status_code=403, detail=f"IP non autorisée : {client_ip}")

    expected_token = _get_setting("LBG_ADMIN_TOKEN", "")
    if not expected_token:
        _audit_log(client_ip, "_auth", {}, "misconfigured_no_token")
        raise HTTPException(
            status_code=503,
            detail="Agent_IA Admin non configuré (LBG_ADMIN_TOKEN absent — fail-closed).",
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected_token):
        _audit_log(client_ip, "_auth", {}, "invalid_token")
        raise HTTPException(status_code=401, detail="X-Admin-Token invalide ou manquant.")
    return client_ip


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    token_configured = bool(_get_setting("LBG_ADMIN_TOKEN", ""))
    return {
        "status": "ok",
        "service": "agent_ia_windows_admin",
        "version": "0.1.0",
        "port": int(_get_setting("LBG_ADMIN_PORT", "5006") or "5006"),
        "is_admin": _is_windows_admin(),
        "token_configured": token_configured,
        "actions_count": len(ADMIN_ACTIONS),
    }


@app.get("/admin/capabilities")
async def capabilities(
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> dict[str, Any]:
    _check_access(request, x_admin_token)
    return {
        "service": "agent_ia_windows_admin",
        "is_admin": _is_windows_admin(),
        "actions": sorted(ADMIN_ACTIONS.keys()),
    }


@app.post("/admin/action")
async def run_admin_action(
    payload: AdminActionRequest,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> dict[str, Any]:
    client_ip = _check_access(request, x_admin_token)
    handler = ADMIN_ACTIONS.get(payload.action)
    if handler is None:
        _audit_log(client_ip, payload.action, payload.parameters, "unknown_action")
        raise HTTPException(
            status_code=400,
            detail=f"Action admin inconnue : {payload.action!r}. Autorisées : {sorted(ADMIN_ACTIONS.keys())}",
        )
    try:
        result = await asyncio.to_thread(handler, payload.parameters)
        _audit_log(client_ip, payload.action, payload.parameters, "ok")
        return {"status": "success", "action": payload.action, "result": result}
    except ValueError as exc:
        _audit_log(client_ip, payload.action, payload.parameters, "validation_error", str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _audit_log(client_ip, payload.action, payload.parameters, "error", str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    port = int(_get_setting("LBG_ADMIN_PORT", "5006") or "5006")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
