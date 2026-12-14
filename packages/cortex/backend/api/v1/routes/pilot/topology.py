"""Endpoint FastAPI pour la topologie Second Brain et le graphe de connaissances en direct (LBG Studios).

Combine :
1. Le graphe de l'Organisme Gladys (Infra, Machines .10/.143/.140/.110/.111/.246/.54, Services, Agents & Connaissances)
2. Le graphe de lore MMO (docs/lore/, Planètes, Villes, PNJ, Factions, Mécaniques)
3. La flotte en direct des Joueurs IA connectés sur Godot Hub (.246:8787)
4. Les sondes de disponibilité live des machines et services Gladys.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Query

from config import get_settings

router = APIRouter(tags=["pilot-topology"])


async def _probe_tcp_port(host: str, port: int, timeout: float = 0.25) -> bool:
    """Sonde rapide non-bloquante pour vérifier si un port TCP est ouvert."""
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
        writer.close()
        await writer.wait_closed()
        return True
    except Exception:
        return False


@router.get("/topology")
async def get_pilot_topology(domain: str | None = Query(None, description="Filtre de domaine : 'all', 'gladys' ou 'mmo'")):
    """Renvoie la topologie de graphe (nœuds et arêtes) complète ou filtrée par domaine,

    enrichie en temps réel par les Joueurs IA actifs (:8787) et le statut des organes Gladys.
    """
    cortex_root = Path(__file__).resolve().parents[5]
    assets_mmo = cortex_root / "pilot_web" / "assets" / "topology_data.json"
    assets_gladys = cortex_root / "pilot_web" / "assets" / "gladys_topology_data.json"

    all_nodes: dict[str, Any] = {}
    all_edges: list[dict[str, Any]] = []

    # 1. Chargement des données statiques MMO
    if assets_mmo.exists():
        try:
            with open(assets_mmo, encoding="utf-8") as f:
                data_mmo = json.load(f)
                for nid, n in data_mmo.get("nodes", {}).items():
                    n_copy = dict(n)
                    n_copy.setdefault("domain", "mmo")
                    all_nodes[nid] = n_copy
                for e in data_mmo.get("edges", []):
                    all_edges.append(dict(e))
        except Exception:
            pass

    # 2. Chargement des données statiques Organisme Gladys
    if assets_gladys.exists():
        try:
            with open(assets_gladys, encoding="utf-8") as f:
                data_gladys = json.load(f)
                for nid, n in data_gladys.get("nodes", {}).items():
                    n_copy = dict(n)
                    n_copy.setdefault("domain", "gladys")
                    all_nodes[nid] = n_copy
                for e in data_gladys.get("edges", []):
                    all_edges.append(dict(e))
        except Exception:
            pass

    # 3. Sondes temps réel des organes & machines Gladys
    probe_targets: list[tuple[str, str, int]] = []
    for nid, node in all_nodes.items():
        if node.get("domain") == "gladys" and "probe_port" in node:
            host = node.get("host") or "127.0.0.1"
            # Si le host est local et qu'on est sur la machine .140
            if host in ("127.0.0.1", "localhost") and node.get("id") == "cortex_140":
                host = "127.0.0.1"
            probe_targets.append((nid, host, int(node["probe_port"])))

    live_gladys_count = 0
    if probe_targets:
        probe_coros = [_probe_tcp_port(host, port) for _, host, port in probe_targets]
        results = await asyncio.gather(*probe_coros, return_exceptions=True)
        for (nid, _, _), res in zip(probe_targets, results, strict=False):
            is_up = bool(res is True)
            if is_up:
                live_gladys_count += 1
            all_nodes[nid]["is_live"] = is_up
            all_nodes[nid]["status"] = "online" if is_up else "offline"

    # Marquer les connaissances, l'organisme, les domaines et les skills comme statut nominal
    for nid, node in all_nodes.items():
        if node.get("domain") == "gladys":
            if node.get("type") in ("organism", "knowledge", "incarnation", "skill", "domain"):
                node["is_live"] = True
                node["status"] = "online"
            elif "is_live" not in node:
                node["is_live"] = False
                node["status"] = "standby"

    # 4. Interrogation temps réel du Hub Godot .246:8787 (MMO Bots + Démographie/Urbanisme/Pistes)
    settings = get_settings()
    hub_url = settings.prime_hub_base()
    live_bots_count = 0
    live_npcs_count = 0
    population_cap = 0
    live_buildings_count = 0
    live_trails_count = 0
    world_game_day = 0
    live_settlements_count = 0

    settlement_to_node = {
        "lost_heaven": ("lost_heaven", "Lost Heaven (Cité Hub & Spatioport)"),
        "anchor_ridge": ("anchor_ridge", "Bourgade Minière d'Anchor-Ridge"),
        "moisture_farm": ("ferme_humidite", "Ferme d'Humidité Lars-Val"),
        "canyon_camp": ("camp_ferrailleurs", "Camp des Maraudeurs Ferrailleurs"),
        "nomad_red_wind": ("camp_vent_rouge", "Camp Fortifié du Vent Rouge"),
        "mos_eisley": ("mos_espa_bazar", "Bazar de Mos Espa / Fort Al-Khali"),
        "outpost_ksar": ("ksar_nomade", "Ksar Nomade (Oasis du Sud)"),
        "outpost_zalem": ("avant_poste_zalem", "Avant-poste Zalem"),
    }
    colony_trail_pairs = [
        ("lost_heaven", "anchor_ridge"),
        ("lost_heaven", "avant_poste_zalem"),
        ("lost_heaven", "ferme_humidite"),
        ("ferme_humidite", "camp_vent_rouge"),
        ("avant_poste_zalem", "mos_espa_bazar"),
        ("mos_espa_bazar", "ksar_nomade"),
        ("ksar_nomade", "camp_ferrailleurs"),
    ]

    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            bots_res, demo_res = await asyncio.gather(
                client.get(f"{hub_url}/v1/bots"),
                client.get(f"{hub_url}/v1/world/demographics"),
                return_exceptions=True,
            )

            if isinstance(bots_res, httpx.Response) and bots_res.status_code == 200:
                payload = bots_res.json()
                bots = payload.get("bots", [])
                for b in bots:
                    name = str(b.get("name") or b.get("entity_key") or "?").strip()
                    if not name:
                        continue
                    live_bots_count += 1
                    bot_id = f"bot_{name.lower()}"
                    play_mode = str(b.get("play_mode") or "hub")
                    goal = str(b.get("goal") or "")
                    quest_id = str(b.get("quest_id") or "")
                    pos = b.get("pos") or []
                    linked_agent = str(b.get("linked_studio_display") or "")

                    # Nœud dynamique pour le joueur IA
                    all_nodes[bot_id] = {
                        "id": bot_id,
                        "title": f"🤖 {name}",
                        "type": "bot",
                        "domain": "mmo",
                        "path": f"hub://246:8787/bots/{name}",
                        "play_mode": play_mode,
                        "goal": goal,
                        "quest_id": quest_id,
                        "pos": pos,
                        "linked_studio": linked_agent,
                        "is_live": True,
                        "status": "online",
                        "links_to": ["scrapaltai"],
                    }

                    # Arête de présence sur Scrapaltai (Lost Heaven)
                    all_edges.append({
                        "source": bot_id,
                        "target": "scrapaltai",
                        "relation": "in_world",
                    })

                    # Arêtes dynamiques selon l'activité
                    if "survey" in quest_id or goal == "hunt" or "sample" in goal:
                        all_nodes[bot_id]["links_to"].append("bio_ingenierie")
                        all_edges.append({"source": bot_id, "target": "bio_ingenierie", "relation": "engaged_in"})
                    elif goal == "market" or "craft" in play_mode:
                        all_nodes[bot_id]["links_to"].append("craft_artisanat")
                        all_edges.append({"source": bot_id, "target": "craft_artisanat", "relation": "engaged_in"})
                    elif goal == "train" or goal == "quest_accept":
                        all_nodes[bot_id]["links_to"].append("villes_politique")
                        all_edges.append({"source": bot_id, "target": "villes_politique", "relation": "engaged_in"})

            if isinstance(demo_res, httpx.Response) and demo_res.status_code == 200:
                demo = demo_res.json()
                if isinstance(demo, dict):
                    live_npcs_count = int(demo.get("active_npcs") or 0)
                    population_cap = int(demo.get("population_cap") or 0)
                    world_game_day = int(demo.get("game_day") or 0)

                    by_settlement = demo.get("by_settlement") or {}
                    urbanism = demo.get("urbanism") or {}
                    urb_by_settlement = urbanism.get("by_settlement") or {}
                    urb_structures = urbanism.get("structures") or []
                    live_buildings_count = int(urbanism.get("total_active") or sum(int(v or 0) for v in urb_by_settlement.values()))
                    trails = demo.get("trails") or {}
                    live_trails_count = int(trails.get("total_cells") or 0)

                    # Détail des types de bâtiments, liste des structures & propriétaires par colonie
                    types_per_settlement: dict[str, dict[str, int]] = {}
                    buildings_per_settlement: dict[str, list[dict[str, Any]]] = {}
                    owners_per_settlement: dict[str, list[str]] = {}
                    for st in urb_structures:
                        if not isinstance(st, dict) or st.get("active") is False:
                            continue
                        s_key = str(st.get("settlement") or "").strip()
                        s_type = str(st.get("struct_type") or "structure").strip()
                        owner_raw = str(st.get("owner_npc_id") or "").strip()
                        owner_clean = owner_raw.removeprefix("npc:")
                        if s_key:
                            bucket = types_per_settlement.setdefault(s_key, {})
                            bucket[s_type] = bucket.get(s_type, 0) + 1
                            b_list = buildings_per_settlement.setdefault(s_key, [])
                            if len(b_list) < 20:
                                b_list.append({
                                    "type": s_type,
                                    "owner": owner_clean,
                                    "day": int(st.get("created_game_day") or 0),
                                })
                            if owner_clean:
                                o_list = owners_per_settlement.setdefault(s_key, [])
                                if owner_clean not in o_list:
                                    o_list.append(owner_clean)

                    # Ancres & offices de succession par colonie
                    anchors_per_settlement: dict[str, list[dict[str, str]]] = {}
                    all_anchors: list[dict[str, str]] = []
                    anchor_offices = demo.get("anchor_offices") or {}
                    if isinstance(anchor_offices, dict):
                        for office in anchor_offices.values():
                            if not isinstance(office, dict):
                                continue
                            s_key = str(office.get("settlement") or "").strip()
                            holder = str(office.get("holder_npc_id") or office.get("anchor_npc_id") or "").removeprefix("npc:")
                            entry = {
                                "title": str(office.get("title") or office.get("office_id") or "Ancre"),
                                "holder": holder,
                                "role": str(office.get("preferred_role") or ""),
                                "stage": str(office.get("succession_stage") or "incumbent"),
                                "settlement": s_key,
                            }
                            all_anchors.append(entry)
                            if s_key:
                                anchors_per_settlement.setdefault(s_key, []).append(entry)

                    # PNJ lore déjà reliés à chaque ville dans le graphe statique
                    lore_npcs_by_city: dict[str, list[str]] = {}
                    for e in all_edges:
                        src_n = all_nodes.get(str(e.get("source")))
                        dst_n = all_nodes.get(str(e.get("target")))
                        if src_n and dst_n:
                            if src_n.get("type") == "npc" and dst_n.get("type") == "city":
                                lore_npcs_by_city.setdefault(str(dst_n.get("id")), []).append(str(src_n.get("title") or src_n.get("id")))
                            elif dst_n.get("type") == "npc" and src_n.get("type") == "city":
                                lore_npcs_by_city.setdefault(str(src_n.get("id")), []).append(str(dst_n.get("title") or dst_n.get("id")))

                    existing_edges = {
                        (str(e.get("source")), str(e.get("target"))) for e in all_edges
                    }

                    for slug, npc_cnt_raw in by_settlement.items():
                        npc_cnt = int(npc_cnt_raw or 0)
                        bldg_cnt = int(urb_by_settlement.get(slug, 0) or 0)
                        live_settlements_count += 1
                        node_id, default_title = settlement_to_node.get(
                            slug, (f"settlement_{slug}", slug.replace("_", " ").title())
                        )
                        node = all_nodes.get(node_id)
                        if node is None:
                            node = {
                                "id": node_id,
                                "title": default_title,
                                "type": "city",
                                "domain": "mmo",
                                "path": f"hub://246:8787/settlements/{slug}",
                                "desc": f"Colonie vivante de Scrapaltaï ({slug}).",
                                "links_to": ["scrapaltai"],
                            }
                            all_nodes[node_id] = node

                        city_anchors = anchors_per_settlement.get(slug, [])
                        city_owners = owners_per_settlement.get(slug, [])
                        city_lore_npcs = list(dict.fromkeys(lore_npcs_by_city.get(node_id, [])))
                        residents_sample = list(
                            dict.fromkeys(
                                [a["holder"] for a in city_anchors if a.get("holder")]
                                + city_owners
                                + city_lore_npcs
                            )
                        )[:30]

                        node["settlement_slug"] = slug
                        node["npc_count"] = npc_cnt
                        node["building_count"] = bldg_cnt
                        node["buildings_by_type"] = types_per_settlement.get(slug, {})
                        node["buildings_list"] = buildings_per_settlement.get(slug, [])
                        node["anchors"] = city_anchors
                        node["residents_sample"] = residents_sample
                        node["live_badge"] = f"{npc_cnt} PNJ · {bldg_cnt} bât."
                        node["is_live"] = True
                        node["status"] = "online"

                        if "scrapaltai" in all_nodes and (node_id, "scrapaltai") not in existing_edges and ("scrapaltai", node_id) not in existing_edges:
                            all_edges.append({"source": node_id, "target": "scrapaltai", "relation": "located_on"})
                            existing_edges.add((node_id, "scrapaltai"))

                    # Enrichir le nœud planète Scrapaltaï avec le résumé live monde
                    if "scrapaltai" in all_nodes:
                        all_nodes["scrapaltai"]["npc_count"] = live_npcs_count
                        all_nodes["scrapaltai"]["population_cap"] = population_cap
                        all_nodes["scrapaltai"]["building_count"] = live_buildings_count
                        all_nodes["scrapaltai"]["trails_count"] = live_trails_count
                        all_nodes["scrapaltai"]["trails_by_type"] = trails.get("by_type") or {}
                        all_nodes["scrapaltai"]["buildings_by_type"] = urbanism.get("by_type") or {}
                        all_nodes["scrapaltai"]["anchors"] = all_anchors
                        all_nodes["scrapaltai"]["world_game_day"] = world_game_day
                        all_nodes["scrapaltai"]["live_badge"] = f"{live_npcs_count}/{population_cap} PNJ · J{world_game_day}"
                        all_nodes["scrapaltai"]["is_live"] = True
                        all_nodes["scrapaltai"]["status"] = "online"

                    # Routes/pistes inter-colonies issues de la simulation
                    if live_trails_count > 0:
                        for src_id, dst_id in colony_trail_pairs:
                            if (
                                src_id in all_nodes
                                and dst_id in all_nodes
                                and (src_id, dst_id) not in existing_edges
                                and (dst_id, src_id) not in existing_edges
                            ):
                                all_edges.append({
                                    "source": src_id,
                                    "target": dst_id,
                                    "relation": "trail_route",
                                })
                                existing_edges.add((src_id, dst_id))
    except Exception:
        # Dégradation propre si le hub est temporairement inaccessible
        pass

    # 5. Filtrage selon le domaine demandé
    requested_domain = (domain or "all").lower().strip()
    if requested_domain in ("gladys", "mmo"):
        filtered_nodes = {nid: n for nid, n in all_nodes.items() if n.get("domain") == requested_domain}
        filtered_edges = [
            e for e in all_edges
            if e.get("source") in filtered_nodes and e.get("target") in filtered_nodes
        ]
        out_nodes = filtered_nodes
        out_edges = filtered_edges
    else:
        out_nodes = all_nodes
        out_edges = all_edges

    return {
        "nodes": out_nodes,
        "edges": out_edges,
        "broken_links": [],
        "domain": requested_domain,
        "live_bots_count": live_bots_count,
        "live_npcs_count": live_npcs_count,
        "population_cap": population_cap,
        "live_buildings_count": live_buildings_count,
        "live_trails_count": live_trails_count,
        "live_settlements_count": live_settlements_count,
        "world_game_day": world_game_day,
        "live_gladys_count": live_gladys_count,
        "total_gladys_services": len(probe_targets),
    }
