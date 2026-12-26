extends RefCounted
class_name HubSimViews
## Formatage et sérialisation des états d'entités, filtres WS et payloads réseau — Ticket 2.2.

const ZONE := "scrapaltai"
const HubActivityScript := preload("res://scripts/hub_activity.gd")


const AOI_RADIUS_M := 220.0
const AOI_HUMAN_RADIUS_M := 800.0
const AOI_MAX_NPCS := 42
const AOI_MAX_BOTS := 12
const AOI_MAX_BEASTS := 18


static func _entity_to_slim_row(e: Dictionary, economy = null) -> Dictionary:
	var p: Vector3 = e["pos"]
	var slim_row := {
		"id": int(e["oid"]),
		"entity_key": str(e["eid"]),
		"kind": str(e["kind"]),
		"name": str(e["name"]),
		"pos": [snappedf(p.x, 0.01), snappedf(p.y, 0.01), snappedf(p.z, 0.01)],
		"is_bot": bool(e.get("is_bot", false)),
	}
	var kind := str(e.get("kind", ""))
	if kind == "player":
		# C2 — activité lisible (humain = IA), pas de tag espèce
		var act: Dictionary = HubActivityScript.describe_with_economy(e, economy)
		var status := str(act.get("status", "idle"))
		var activity := str(act.get("activity", "")).strip_edges()
		slim_row["status"] = status
		if activity != "":
			slim_row["activity"] = activity
		var g := str(act.get("goal", "")).strip_edges()
		if g != "" and status != "idle":
			slim_row["goal"] = g
	elif kind == "npc":
		var act_npc := str(e.get("activity", "")).strip_edges()
		if act_npc == "":
			act_npc = str(e.get("goal", "")).strip_edges()
		if act_npc != "":
			slim_row["activity"] = act_npc
		var lp := str(e.get("life_phase", "")).strip_edges()
		if lp != "":
			slim_row["life_phase"] = lp
		var stg := str(e.get("lifecycle_stage", "")).strip_edges()
		if stg != "":
			slim_row["lifecycle_stage"] = stg
		if stg == "elder" and str(e.get("understudy_npc_id", "")) != "":
			slim_row["has_understudy"] = true
	elif kind == "beast":
		var bg := str(e.get("goal", "")).strip_edges()
		if not bg.is_empty() and bg != "wander":
			slim_row["goal"] = bg
		if bool(e.get("is_boss", false)):
			slim_row["is_boss"] = true
	return slim_row


static func entity_list_aoi(
	entities: Dictionary,
	center_pos: Vector3,
	your_oid: int,
	economy = null,
	radius_m: float = AOI_RADIUS_M,
	max_npcs: int = AOI_MAX_NPCS,
	max_bots: int = AOI_MAX_BOTS,
	max_beasts: int = AOI_MAX_BEASTS,
) -> Array:
	"""Filtre AOI par proximité autour du joueur : évite d'envoyer 310+ PNJ planétaires à 20 Hz."""
	var r2 := radius_m * radius_m
	var human_r2 := AOI_HUMAN_RADIUS_M * AOI_HUMAN_RADIUS_M
	var out: Array = []
	var near_npcs: Array = []
	var near_bots: Array = []
	var near_beasts: Array = []

	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		var kind := str(e.get("kind", ""))
		if kind in ["npc", "beast"] and not bool(e.get("active", true)):
			continue
		var oid := int(e.get("oid", 0))
		if oid == your_oid:
			out.append(_entity_to_slim_row(e, economy))
			continue
		var p: Vector3 = e["pos"]
		var dx := p.x - center_pos.x
		var dz := p.z - center_pos.z
		var d2 := dx * dx + dz * dz
		if kind == "player" and not bool(e.get("is_bot", false)):
			if d2 <= human_r2:
				out.append(_entity_to_slim_row(e, economy))
		elif bool(e.get("is_bot", false)):
			if d2 <= r2 * 2.25:
				near_bots.append({"d2": d2, "e": e})
		elif kind == "npc":
			if d2 <= r2:
				near_npcs.append({"d2": d2, "e": e})
		elif kind == "beast":
			if d2 <= r2:
				near_beasts.append({"d2": d2, "e": e})
		elif d2 <= r2:
			out.append(_entity_to_slim_row(e, economy))

	var cmp := func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["d2"]) < float(b["d2"])

	if near_bots.size() > max_bots:
		near_bots.sort_custom(cmp)
	for i in range(mini(near_bots.size(), max_bots)):
		out.append(_entity_to_slim_row(near_bots[i]["e"], economy))

	if near_npcs.size() > max_npcs:
		near_npcs.sort_custom(cmp)
	for i in range(mini(near_npcs.size(), max_npcs)):
		out.append(_entity_to_slim_row(near_npcs[i]["e"], economy))

	if near_beasts.size() > max_beasts:
		near_beasts.sort_custom(cmp)
	for i in range(mini(near_beasts.size(), max_beasts)):
		out.append(_entity_to_slim_row(near_beasts[i]["e"], economy))

	return out


static func entity_list(entities: Dictionary, slim: bool = false, economy = null) -> Array:
	var out: Array = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) in ["npc", "beast"] and not bool(e.get("active", true)):
			continue
		var p: Vector3 = e["pos"]
		if slim:
			out.append(_entity_to_slim_row(e, economy))
		else:
			var row := {
				"id": int(e["oid"]),
				"entity_key": str(e["eid"]),
				"kind": str(e["kind"]),
				"name": str(e["name"]),
				"pos": [p.x, p.y, p.z],
				"source": "prime_hub",
				"goal": str(e.get("goal", "")),
				"play_mode": str(e.get("play_mode", "")),
				"quest_id": str(e.get("quest_id", "")),
				"is_bot": bool(e.get("is_bot", false)),
				"life_phase": str(e.get("life_phase", "")),
			}
			if str(e.get("kind", "")) == "player":
				var act2: Dictionary = HubActivityScript.describe_with_economy(e, economy)
				row["status"] = str(act2.get("status", "idle"))
				row["activity"] = str(act2.get("activity", ""))
			elif str(e.get("kind", "")) == "npc":
				var stg2 := str(e.get("lifecycle_stage", "")).strip_edges()
				if stg2 != "":
					row["lifecycle_stage"] = stg2
				if stg2 == "elder" and str(e.get("understudy_npc_id", "")) != "":
					row["has_understudy"] = true
			var amb := str(e.get("ambient", "")).strip_edges()
			if not amb.is_empty():
				row["ambient"] = amb
			if bool(e.get("is_boss", false)):
				row["is_boss"] = true
			out.append(row)
	return out


static func bots_payload(entities: Dictionary) -> Array:
	var out: Array = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if not bool(e.get("is_bot", false)):
			continue
		var p: Vector3 = e["pos"]
		var t: Vector3 = e["target"]
		out.append({
			"id": int(e["oid"]),
			"entity_key": str(e["eid"]),
			"name": str(e["name"]),
			"pos": [p.x, p.y, p.z],
			"target": [t.x, t.y, t.z],
			"goal": str(e.get("goal", "")),
			"play_mode": str(e.get("play_mode", "")),
			"quest_id": str(e.get("quest_id", "")),
			"admin_level": int(e.get("admin_level", 0)),
			"account_login": str(e.get("account_login", "")),
			"agent_id": str(e.get("agent_id", "")),
			"linked_studio_agent_id": str(e.get("linked_studio_agent_id", "")),
			"linked_studio_display": str(e.get("linked_studio_display", "")),
		})
	return out


static func online_players(entities: Dictionary) -> Array:
	var out: Array = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "player" or bool(e.get("is_bot", false)):
			continue
		out.append({"id": int(e["oid"]), "name": str(e["name"])})
	return out


static func bot_count(entities: Dictionary) -> int:
	var n := 0
	for eid in entities.keys():
		if bool(entities[eid].get("is_bot", false)):
			n += 1
	return n


static func npc_count(entities: Dictionary) -> int:
	var n := 0
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) == "npc" and bool(e.get("active", true)):
			n += 1
	return n


static func zone_state_payload(sim, your_oid: int, prev_aoi_oids: Dictionary = {}) -> Dictionary:
	var online := online_players(sim.entities)
	var collision_blocks: int = sim.collision.blocks.size() if (sim != null and sim.collision != null) else 0
	var eco = sim.economy if (sim != null and "economy" in sim) else null
	var eid := "player:%d" % your_oid
	var center_pos := Vector3(5174.0, 0.15, -860.0)
	if sim != null and sim.entities.has(eid):
		center_pos = sim.entities[eid]["pos"]
	var streamed_entities := entity_list_aoi(sim.entities, center_pos, your_oid, eco) if sim != null else []
	var new_aoi_oids: Dictionary = {}
	for row_v in streamed_entities:
		var row_oid := int((row_v as Dictionary).get("id", 0))
		if row_oid != 0:
			new_aoi_oids[row_oid] = true
	var removed_ids: Array = []
	for old_oid_v in prev_aoi_oids.keys():
		var old_oid := int(old_oid_v)
		if old_oid != your_oid and not new_aoi_oids.has(old_oid):
			removed_ids.append(old_oid)
	var payload := {
		"type": "zone_state",
		"proto": "lbg-ws/2",
		"zone": ZONE,
		"tick": sim.tick if sim != null else 0,
		"server_time_ms": int(Time.get_unix_time_from_system() * 1000.0),
		"entities": streamed_entities,
		"removed_entity_ids": removed_ids,
		"your_character_id": your_oid,
		"session_policy": "prime_hub_g4u",
		"collision_blocks": collision_blocks,
		"online_players": online,
		"online_count": online.size(),
		"bot_count": bot_count(sim.entities),
		"npc_count": npc_count(sim.entities),
		"aoi_entity_count": streamed_entities.size(),
		"beast_count": sim.beast_count() if (sim != null and sim.has_method("beast_count")) else 0,
	}
	if sim != null and "events" in sim and sim.events != null and sim.events.has_method("get_weather_state"):
		payload["weather"] = sim.events.get_weather_state()
	if sim != null and "world_clock" in sim and sim.world_clock != null and sim.world_clock.has_method("get_time_state"):
		payload["world_clock"] = sim.world_clock.get_time_state()
	if sim != null and sim.entities.has(eid):
		var p: Vector3 = sim.entities[eid]["pos"]
		payload["position"] = [p.x, p.y, p.z]
	return payload


static func enter_world_payload(sim, your_oid: int) -> Dictionary:
	if sim != null:
		sim.ensure_human(your_oid, "Voyageur")
	var base := zone_state_payload(sim, your_oid, {})
	base["type"] = "enter_world"
	var eid := "player:%d" % your_oid
	if sim != null and sim.entities.has(eid):
		var p: Vector3 = sim.entities[eid]["pos"]
		base["position"] = [p.x, p.y, p.z]
	return base
