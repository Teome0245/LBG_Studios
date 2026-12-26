"""Briefing matinal parlé de Lia (O1 Produit).

Agrège en lecture seule (< 3 s, tolérant aux pannes) :
1. Infra `.156` Uptime Kuma (dispo `:3001` + webhooks `uptime_kuma` récents).
2. MMO `.246:8787` — Évolution de la « vie » et des comportements :
   `/healthz`, `/v1/world/demographics`, `/v1/world/urbanism`,
   `/v1/world/trails?limit=1`, `/v1/world/stream?limit=40`
   + calcul de delta par rapport au snapshot précédent persisté.
3. Crons de nuit (spool webhooks 0-LLM `.100` des N dernières heures +
   rapports locaux optionnels sur `.143` : `bg_job_status.json`, etc.).
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_KUMA_URL = os.getenv("LBG_UPTIME_KUMA_URL", "http://192.168.0.156:3001").rstrip("/")
DEFAULT_PRIME_HUB_URL = os.getenv("LBG_PRIME_HUB_URL", "http://192.168.0.246:8787").rstrip("/")
DEFAULT_COMPAGNON_URL = os.getenv("LBG_COMPAGNON_URL", "http://192.168.0.100:5174").rstrip("/")
DEFAULT_STATE_PATH = Path(
    os.getenv("LBG_MORNING_BRIEFING_STATE", str(Path(__file__).resolve().parent / "data" / "morning_briefing_state.json"))
)

_KIND_LABELS: dict[str, str] = {
    "show.start": "spectacles",
    "show.encore": "rappels scène",
    "show.end": "fins de set",
    "trade.buy": "achats",
    "trade.sell": "ventes",
    "trade.complete": "échanges",
    "quest.accept": "quêtes acceptées",
    "quest.complete": "quêtes terminées",
    "urbanism.build": "constructions",
    "demographics.birth": "arrivées PNJ",
    "demographics.succession": "successions",
    "npc.chat": "discussions PNJ",
    "weather.change": "météo",
    "event.start": "événements",
}


def _import_webhook_spool():
    try:
        from src.services import webhook_spool as ws  # type: ignore
    except ImportError:
        import webhook_spool as ws  # type: ignore
    return ws


def _import_tts():
    try:
        from src.services import tts as tts_mod  # type: ignore
    except ImportError:
        import tts as tts_mod  # type: ignore
    return tts_mod


def _load_snapshot(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_snapshot(path: Path, snapshot: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _extract_anchor_holders(demo: dict[str, Any]) -> dict[str, str]:
    offices = demo.get("anchor_offices") if isinstance(demo.get("anchor_offices"), dict) else {}
    out: dict[str, str] = {}
    for oid, info in offices.items():
        if isinstance(info, dict):
            out[str(oid)] = str(info.get("holder_npc_id") or "")
    return out


def compute_mmo_life_delta(current: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """Calcule l'évolution de la vie et des comportements Scrapaltaï entre deux snapshots."""
    prev = previous if isinstance(previous, dict) else {}
    cur_day = int(current.get("game_day") or 0)
    cur_npcs = int(current.get("active_npcs") or 0)
    cur_buildings = int(current.get("buildings_count") or 0)
    cur_trails = int(current.get("trails_cells") or 0)
    cur_event = str(current.get("active_event_title") or "")
    cur_weather = str(current.get("weather_label") or "")
    cur_holders = current.get("anchor_holders") if isinstance(current.get("anchor_holders"), dict) else {}

    has_prev = bool(prev)
    day_delta = cur_day - int(prev.get("game_day") or 0) if has_prev and cur_day else 0
    npcs_delta = cur_npcs - int(prev.get("active_npcs") or 0) if has_prev else 0
    buildings_delta = cur_buildings - int(prev.get("buildings_count") or 0) if has_prev else 0
    trails_delta = cur_trails - int(prev.get("trails_cells") or 0) if has_prev else 0
    event_changed = bool(has_prev and cur_event and cur_event != str(prev.get("active_event_title") or ""))
    weather_changed = bool(has_prev and cur_weather and cur_weather != str(prev.get("weather_label") or ""))

    prev_holders = prev.get("anchor_holders") if isinstance(prev.get("anchor_holders"), dict) else {}
    successions: list[str] = []
    if has_prev:
        for oid, holder in cur_holders.items():
            old_holder = str(prev_holders.get(oid) or "")
            if old_holder and holder and old_holder != holder:
                successions.append(f"{oid}: {old_holder} -> {holder}")

    return {
        "has_previous": has_prev,
        "day_delta": day_delta,
        "npcs_delta": npcs_delta,
        "buildings_delta": buildings_delta,
        "trails_delta": trails_delta,
        "event_changed": event_changed,
        "weather_changed": weather_changed,
        "successions": successions,
    }


def summarize_stream_behaviors(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Regroupe les événements récents de `/v1/world/stream` par type de comportement."""
    counts: Counter[str] = Counter()
    highlights: list[str] = []
    seen_texts: set[str] = set()
    for ev in events:
        if not isinstance(ev, dict):
            continue
        kind = str(ev.get("kind") or "other").strip() or "other"
        counts[kind] += 1
        txt = str(ev.get("text") or "").strip()
        if txt and txt not in seen_texts and len(highlights) < 2:
            seen_texts.add(txt)
            highlights.append(txt[:120])

    top_behaviors = [
        {"kind": k, "label": _KIND_LABELS.get(k, k.replace(".", " ")), "count": c}
        for k, c in counts.most_common(4)
    ]
    return {
        "total_events": sum(counts.values()),
        "by_kind": dict(counts),
        "top_behaviors": top_behaviors,
        "highlights": highlights,
    }


def _collect_local_nightly_crons(*, hours: int) -> dict[str, Any]:
    """Lit le spool webhooks local des N dernières heures (+ tri images optionnel)."""
    cutoff = time.time() - max(1, int(hours)) * 3600.0
    by_source: Counter[str] = Counter()
    critical_count = 0
    warning_count = 0
    recent_items: list[dict[str, Any]] = []

    try:
        ws = _import_webhook_spool()
        events = ws.list_recent_events(limit=200)
    except Exception:
        events = []

    for ev in events:
        if not isinstance(ev, dict):
            continue
        ts_ep = float(ev.get("ts_epoch") or 0.0)
        if ts_ep and ts_ep < cutoff:
            continue
        src = str(ev.get("source") or "unknown")
        sev = str(ev.get("severity") or "info").lower()
        by_source[src] += 1
        if sev == "critical":
            critical_count += 1
        elif sev == "warning":
            warning_count += 1
        if len(recent_items) < 6 and sev in ("critical", "warning"):
            recent_items.append(
                {
                    "source": src,
                    "severity": sev,
                    "summary": str(ev.get("summary") or "")[:140],
                }
            )

    kuma_alerts = [
        it for it in recent_items if it.get("source") == "uptime_kuma" and it.get("severity") == "critical"
    ]
    return {
        "window_hours": int(hours),
        "events_count": sum(by_source.values()),
        "critical_count": critical_count,
        "warning_count": warning_count,
        "by_source": dict(by_source),
        "kuma_critical_alerts": kuma_alerts,
        "notable_alerts": recent_items,
    }


async def _fetch_json(client: Any, url: str) -> tuple[bool, int, Any]:
    try:
        resp = await client.get(url)
        if 200 <= resp.status_code < 300:
            ct = resp.headers.get("content-type") or ""
            if "json" in ct.lower() or resp.text.lstrip().startswith(("{", "[")):
                return True, int(resp.status_code), resp.json()
            return True, int(resp.status_code), {}
        return False, int(resp.status_code), {}
    except Exception as exc:  # noqa: BLE001
        return False, 0, {"error": f"{type(exc).__name__}: {exc}"}


def compose_spoken_briefing(data: dict[str, Any], *, max_chars: int = 480) -> str:
    """Rédige un briefing matinal naturel, concis et parlé par Lia (<= max_chars)."""
    infra = data.get("infra") or {}
    mmo = data.get("mmo_life") or {}
    crons = data.get("nightly_crons") or {}
    delta = mmo.get("delta") or {}

    parts: list[str] = ["Bonjour Teome."]

    kuma_up = bool(infra.get("kuma_reachable"))
    kuma_alerts = len(crons.get("kuma_critical_alerts") or [])
    if kuma_up and kuma_alerts == 0:
        parts.append("L'infra 156 est au vert.")
    elif kuma_up:
        parts.append(f"Attention, {kuma_alerts} alerte Uptime Kuma cette nuit.")
    else:
        parts.append("Uptime Kuma 156 n'a pas répondu.")

    if mmo.get("reachable"):
        day = int(mmo.get("game_day") or 0)
        npcs = int(mmo.get("active_npcs") or 0)
        buildings = int(mmo.get("buildings_count") or 0)
        trails = int(mmo.get("trails_cells") or 0)
        npcs_d = int(delta.get("npcs_delta") or 0)
        bldg_d = int(delta.get("buildings_delta") or 0)
        trails_d = int(delta.get("trails_delta") or 0)

        mmo_txt = f"Sur Scrapaltaï, jour {day}, {npcs} PNJ actifs"
        if npcs_d:
            mmo_txt += f" ({npcs_d:+d})"
        mmo_txt += f", {buildings} bâtiments"
        if bldg_d:
            mmo_txt += f" ({bldg_d:+d})"
        mmo_txt += f" et {trails} cases de pistes"
        if trails_d:
            mmo_txt += f" ({trails_d:+d})"
        mmo_txt += "."
        parts.append(mmo_txt)

        ev_title = str(mmo.get("active_event_title") or "").strip()
        behaviors = (mmo.get("behaviors") or {}).get("top_behaviors") or []
        if ev_title:
            parts.append(f"Événement : {ev_title}.")
        if behaviors:
            top = ", ".join(f"{b['count']} {b['label']}" for b in behaviors[:2])
            parts.append(f"Activité récente : {top}.")
        if delta.get("successions"):
            parts.append(f"{len(delta['successions'])} succession d'office enregistrée.")
    else:
        parts.append("Scrapaltaï 246 est injoignable ce matin.")

    crit = int(crons.get("critical_count") or 0)
    warn = int(crons.get("warning_count") or 0)
    ev_cnt = int(crons.get("events_count") or 0)
    if crit or warn:
        parts.append(f"Côté tâches de nuit : {crit} critique et {warn} avertissement sur {ev_cnt} événements.")
    elif ev_cnt:
        parts.append(f"Les {ev_cnt} événements de nuit sont calmes.")
    else:
        parts.append("Aucune anomalie signalée cette nuit.")

    text = " ".join(parts)
    if len(text) > max_chars:
        cut = text[: max_chars - 1]
        dot = cut.rfind(". ")
        text = (cut[: dot + 1] if dot >= 80 else cut.rstrip()) + "…"
    return text


def compose_markdown_briefing(data: dict[str, Any]) -> str:
    infra = data.get("infra") or {}
    mmo = data.get("mmo_life") or {}
    delta = mmo.get("delta") or {}
    crons = data.get("nightly_crons") or {}
    sev = str(data.get("severity") or "ok").upper()
    lines = [
        f"# Briefing Matinal de Lia (`{sev}`)",
        "",
        f"- **Infra `.156` (Uptime Kuma)** : `{'OK' if infra.get('kuma_reachable') else 'OFFLINE'}` "
        f"(HTTP `{infra.get('kuma_status')}`, alertes critiques nuit : `{len(crons.get('kuma_critical_alerts') or [])}`)",
    ]
    if mmo.get("reachable"):
        lines.append(
            f"- **Scrapaltaï `.246`** : Jour `{mmo.get('game_day')}` · "
            f"`{mmo.get('active_npcs')}` PNJ (`{int(delta.get('npcs_delta') or 0):+d}`) · "
            f"`{mmo.get('buildings_count')}` bât. (`{int(delta.get('buildings_delta') or 0):+d}`) · "
            f"`{mmo.get('trails_cells')}` pistes (`{int(delta.get('trails_delta') or 0):+d}`)"
        )
        if mmo.get("active_event_title"):
            lines.append(f"- **Événement / Météo** : {mmo.get('active_event_title')} ({mmo.get('weather_label') or 'n/a'})")
        top = (mmo.get("behaviors") or {}).get("top_behaviors") or []
        if top:
            lines.append("- **Vie & comportements récents** : " + ", ".join(f"{b['count']}× {b['label']}" for b in top))
    else:
        lines.append("- **Scrapaltaï `.246`** : `INJOIGNABLE`")

    lines.append(
        f"- **Crons de nuit ({crons.get('window_hours')} h)** : "
        f"`{crons.get('events_count')}` événements · `{crons.get('critical_count')}` critiques · `{crons.get('warning_count')}` warnings"
    )
    lines.extend(["", f"> {data.get('spoken_text', '')}"])
    return "\n".join(lines)


async def build_morning_briefing(
    *,
    hours: int = 14,
    save_snapshot: bool = True,
    state_path: Path | None = None,
    kuma_url: str = DEFAULT_KUMA_URL,
    prime_hub_url: str = DEFAULT_PRIME_HUB_URL,
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Construit le briefing matinal complet (infra .156 + vie MMO .246 + crons nuit)."""
    import httpx

    snap_file = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
    previous = _load_snapshot(snap_file)
    kuma_base = kuma_url.rstrip("/")
    hub_base = prime_hub_url.rstrip("/")

    kuma_ok = False
    kuma_status = 0
    hub_health: dict[str, Any] = {}
    hub_demo: dict[str, Any] = {}
    hub_urb: dict[str, Any] = {}
    hub_trails: dict[str, Any] = {}
    hub_stream: dict[str, Any] = {}
    hub_ok = False

    timeout = httpx.Timeout(connect=2.0, read=timeout_s, write=2.0, pool=2.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        # Uptime Kuma renvoie 302 -> /dashboard quand sain
        try:
            rk = await client.get(f"{kuma_base}/")
            kuma_status = int(rk.status_code)
            kuma_ok = 200 <= kuma_status < 400
        except Exception:
            kuma_ok = False
            kuma_status = 0

        ok_h, _, d_h = await _fetch_json(client, f"{hub_base}/healthz")
        ok_d, _, d_d = await _fetch_json(client, f"{hub_base}/v1/world/demographics")
        ok_u, _, d_u = await _fetch_json(client, f"{hub_base}/v1/world/urbanism")
        ok_t, _, d_t = await _fetch_json(client, f"{hub_base}/v1/world/trails?limit=1")
        ok_s, _, d_s = await _fetch_json(client, f"{hub_base}/v1/world/stream?limit=40")

        hub_ok = any((ok_h, ok_d, ok_u, ok_t, ok_s))
        hub_health = d_h if isinstance(d_h, dict) else {}
        hub_demo = d_d if isinstance(d_d, dict) else {}
        hub_urb = d_u if isinstance(d_u, dict) else {}
        hub_trails = d_t if isinstance(d_t, dict) else {}
        hub_stream = d_s if isinstance(d_s, dict) else {}

    active_ev = hub_health.get("active_event") if isinstance(hub_health.get("active_event"), dict) else {}
    wclock = active_ev.get("world_clock") if isinstance(active_ev.get("world_clock"), dict) else {}
    weather = active_ev.get("weather") if isinstance(active_ev.get("weather"), dict) else {}
    trails_summary = hub_trails.get("summary") if isinstance(hub_trails.get("summary"), dict) else {}
    stream_events = hub_stream.get("events") if isinstance(hub_stream.get("events"), list) else []

    current_mmo = {
        "reachable": hub_ok,
        "game_day": int(hub_demo.get("game_day") or wclock.get("game_day") or 0),
        "active_npcs": int(hub_demo.get("active_npcs") or 0),
        "target_npcs": int(hub_demo.get("target_npcs") or 0),
        "buildings_count": int(hub_urb.get("total_active") or len(hub_urb.get("structures") or [])),
        "trails_cells": int(trails_summary.get("total_cells") or 0),
        "active_event_title": str(active_ev.get("title") or ""),
        "weather_label": str(weather.get("label") or ""),
        "bot_count": int(hub_health.get("bot_count") or 0),
        "beast_count": int(hub_health.get("beast_count") or 0),
        "anchor_holders": _extract_anchor_holders(hub_demo),
    }
    delta = compute_mmo_life_delta(current_mmo, previous.get("mmo")) if hub_ok else compute_mmo_life_delta({}, {})
    behaviors = summarize_stream_behaviors(stream_events)
    nightly_crons = _collect_local_nightly_crons(hours=hours)

    severity = "ok"
    if (not kuma_ok) or (not hub_ok) or int(nightly_crons.get("critical_count") or 0) > 0:
        severity = "critical" if ((not kuma_ok and not hub_ok) or int(nightly_crons.get("critical_count") or 0) > 0) else "warning"
    elif int(nightly_crons.get("warning_count") or 0) > 0:
        severity = "warning"

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload: dict[str, Any] = {
        "ok": True,
        "generated_at": generated_at,
        "severity": severity,
        "infra": {
            "kuma_url": kuma_base,
            "kuma_reachable": kuma_ok,
            "kuma_status": kuma_status,
        },
        "mmo_life": {
            **current_mmo,
            "delta": delta,
            "behaviors": behaviors,
        },
        "nightly_crons": nightly_crons,
    }
    payload["spoken_text"] = compose_spoken_briefing(payload)
    payload["markdown_summary"] = compose_markdown_briefing(payload)

    if save_snapshot and hub_ok:
        _save_snapshot(snap_file, {"saved_at": generated_at, "mmo": current_mmo})
    return payload


async def synthesize_morning_briefing(
    *,
    hours: int = 14,
    save_snapshot: bool = True,
    voice: str | None = None,
    state_path: Path | None = None,
) -> tuple[bytes, dict[str, str], dict[str, Any]]:
    """Construit le briefing et synthétise la voix via le provider TTS actif."""
    briefing = await build_morning_briefing(hours=hours, save_snapshot=save_snapshot, state_path=state_path)
    tts_mod = _import_tts()
    audio, meta = await tts_mod.synthesize(briefing["spoken_text"], voice=voice)
    return audio, meta, briefing
