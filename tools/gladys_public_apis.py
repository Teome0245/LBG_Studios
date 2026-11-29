#!/usr/bin/env python3
"""Gladys Public APIs Connector — Données Mondiales Gratuites (0€ API Cloud).

Fournit à Gladys et à l'incarnation Lia un flux de données réelles sans aucune
clé d'API ni abonnement :
1. Météo réelle & Météo désertique projetée pour Scrapaltai (Open-Meteo).
2. Actualités tech & moteur (Godot Engine RSS / Top News).
3. Télémétrie spatiale (ISS live tracker pour immersion spatiale JTL).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

# Villes de référence pour la projection météo MMO (Tataouine = Scrapaltai)
KNOWN_LOCATIONS = {
    "paris": (48.8566, 2.3522, "Paris, France"),
    "lyon": (45.7640, 4.8357, "Lyon, France"),
    "scrapaltai": (32.9297, 10.4518, "Scrapaltai (Désert de Tataouine)"),
    "lost_heaven": (28.0339, 1.6596, "Lost Heaven (Grand Erg Occidental)"),
}


def _http_get_json(url: str, timeout: float = 6.0) -> dict[str, Any] | list[Any] | None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Gladys-Data-Agent/1.0 (LBG Studios)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status == 200:
                return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        sys.stderr.write(f"[Gladys PublicAPIs] Erreur GET {url}: {e}\n")
    return None


def get_weather(location_key: str = "scrapaltai") -> dict[str, Any]:
    """Récupère la météo en direct via Open-Meteo (0€ sans clé)."""
    loc = KNOWN_LOCATIONS.get(location_key.lower())
    if not loc:
        lat, lon, label = KNOWN_LOCATIONS["scrapaltai"]
    else:
        lat, lon, label = loc

    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m,wind_direction_10m",
        "timezone": "auto",
    }
    url = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(params)}"
    data = _http_get_json(url)

    if not data or not isinstance(data, dict) or "current" not in data:
        return {
            "ok": False,
            "error": "open_meteo_unavailable",
            "location": label,
        }

    cur = data["current"]
    w_code = cur.get("weather_code", 0)

    # Décodage simple des codes WMO
    condition = "Ciel dégagé"
    if w_code in (1, 2, 3):
        condition = "Partiellement nuageux"
    elif w_code in (45, 48):
        condition = "Brume / Tempête de poussière"
    elif w_code in (51, 53, 55, 61, 63, 65):
        condition = "Pluie"
    elif w_code >= 95:
        condition = "Orage violent / Tempête"

    return {
        "ok": True,
        "location": label,
        "temperature_celsius": cur.get("temperature_2m"),
        "apparent_temperature": cur.get("apparent_temperature"),
        "humidity_percent": cur.get("relative_humidity_2m"),
        "wind_speed_kmh": cur.get("wind_speed_10m"),
        "wind_direction_deg": cur.get("wind_direction_10m"),
        "is_day": bool(cur.get("is_day", 1)),
        "condition": condition,
        "weather_code": w_code,
    }


def get_godot_news(limit: int = 3) -> list[dict[str, str]]:
    """Récupère les dernières actualités officielles du moteur Godot via son flux RSS."""
    url = "https://godotengine.org/rss.xml"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Gladys-RSS-Reader/1.0"},
    )
    items = []
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            root = ET.fromstring(resp.read())
            channel = root.find("channel")
            if channel is not None:
                for item in channel.findall("item")[:limit]:
                    title = item.findtext("title", "")
                    link = item.findtext("link", "")
                    pub_date = item.findtext("pubDate", "")
                    items.append({
                        "title": title.strip(),
                        "link": link.strip(),
                        "pub_date": pub_date.strip(),
                    })
    except Exception as e:
        sys.stderr.write(f"[Gladys PublicAPIs] Erreur RSS Godot: {e}\n")
    return items


def get_space_iss_telemetry() -> dict[str, Any]:
    """Télémétrie en temps réel de la station spatiale (inspiration JTL)."""
    data = _http_get_json("http://api.open-notify.org/iss-now.json")
    if data and isinstance(data, dict) and data.get("message") == "success":
        pos = data.get("iss_position", {})
        return {
            "ok": True,
            "target": "International Space Station",
            "latitude": float(pos.get("latitude", 0.0)),
            "longitude": float(pos.get("longitude", 0.0)),
            "timestamp": data.get("timestamp"),
        }
    return {"ok": False, "error": "iss_tracker_offline"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Public APIs Connector (0€)")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # Subcommand: weather
    p_w = subparsers.add_parser("weather", help="Météo en direct Open-Meteo")
    p_w.add_argument("--city", choices=list(KNOWN_LOCATIONS.keys()), default="scrapaltai")
    p_w.add_argument("--json", action="store_true")

    # Subcommand: godot
    p_g = subparsers.add_parser("godot", help="Dernières actualités Godot RSS")
    p_g.add_argument("--limit", type=int, default=3)
    p_g.add_argument("--json", action="store_true")

    # Subcommand: space
    p_s = subparsers.add_parser("space", help="Télémétrie spatiale ISS en direct")
    p_s.add_argument("--json", action="store_true")

    args = parser.parse_args()

    if args.cmd == "weather":
        res = get_weather(args.city)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"=== [Météo Gladys] {res['location']} ===")
            if res.get("ok"):
                print(f"🌡️  Température : {res['temperature_celsius']} °C (ressenti {res['apparent_temperature']} °C)")
                print(f"💨 Vent        : {res['wind_speed_kmh']} km/h (dir: {res['wind_direction_deg']}°)")
                print(f"☀️  Condition   : {res['condition']}")
            else:
                print(f"Erreur : {res.get('error')}")

    elif args.cmd == "godot":
        news = get_godot_news(args.limit)
        if args.json:
            print(json.dumps(news, indent=2, ensure_ascii=False))
        else:
            print("=== [Actualités Godot Engine] ===")
            for idx, n in enumerate(news, 1):
                print(f"{idx}. {n['title']} ({n['pub_date']})")
                print(f"   -> {n['link']}")

    elif args.cmd == "space":
        iss = get_space_iss_telemetry()
        if args.json:
            print(json.dumps(iss, indent=2, ensure_ascii=False))
        else:
            print("=== [Télémétrie Spatiale ISS] ===")
            if iss.get("ok"):
                print(f"🛰️  Position : Lat {iss['latitude']}, Lon {iss['longitude']}")
            else:
                print(f"Erreur : {iss.get('error')}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
