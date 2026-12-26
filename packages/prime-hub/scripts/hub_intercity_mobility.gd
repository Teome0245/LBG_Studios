extends RefCounted
class_name HubIntercityMobility
## Palier 1 — Mobilité & trafic inter-villes déterministe entre les 8 colonies de Scrapaltaï.
## Recrute jusqu'à MAX_ACTIVE_TRAVELERS PNJ actifs (hors ancres/triplons/caravane),
## suit les axes de HubTrails, laisse des traces, colporte des rumeurs (HubWiki)
## et exécute des migrations saisonnières persistées (HubDemographics.relocate_colonist).

const HubDemographicsScript = preload("res://scripts/hub_demographics.gd")
const HubTrailsScript = preload("res://scripts/hub_trails.gd")
const HubWikiScript = preload("res://scripts/hub_wiki.gd")

const MAX_ACTIVE_TRAVELERS := 16
const TRIP_TYPES: Array[String] = ["trade_run", "courier", "seasonal_migration", "patrol"]
const CARGO_LIST: Array[String] = [
	"ferraille",
	"eau purifiée",
	"épices du désert",
	"pièces méca",
	"dépêches",
]
const TRAIL_STEP_DIST_M := 25.0
const ARRIVAL_DIST_M := 18.0
const COOLDOWN_S := 180.0

var _adj: Dictionary = {} # settlement_id -> Array[String]
var _settlements: Array[String] = []
var _active: Dictionary = {} # eid -> trip_dict
var _cooldowns: Dictionary = {} # eid -> unix_ts
var _trip_seq: int = 0
var _origin_cursor: int = 0
var _rng := RandomNumberGenerator.new()

var completed_trips: int = 0
var migrations: int = 0
var rumors_delivered: int = 0


func setup(_sim = null) -> void:
	_rng.randomize()
	_active.clear()
	_cooldowns.clear()
	_adj.clear()
	_settlements.clear()
	completed_trips = 0
	migrations = 0
	rumors_delivered = 0
	_trip_seq = 0
	_origin_cursor = 0

	for sid_v in HubDemographicsScript.SETTLEMENT_ANCHORS.keys():
		var sid: String = str(sid_v)
		_settlements.append(sid)
		_adj[sid] = []
	_settlements.sort()

	for link in HubTrailsScript.COLONY_LINKS:
		var a: String = str(link[0])
		var b: String = str(link[1])
		if _adj.has(a) and _adj.has(b):
			if not (_adj[a] as Array).has(b):
				(_adj[a] as Array).append(b)
			if not (_adj[b] as Array).has(a):
				(_adj[b] as Array).append(a)


func _find_route(origin: String, dest: String) -> Array[String]:
	var result: Array[String] = []
	if origin == dest or not _adj.has(origin) or not _adj.has(dest):
		return result
	var queue: Array[String] = [origin]
	var prev: Dictionary = {origin: ""}
	var found := false
	while not queue.is_empty():
		var cur: String = queue.pop_front()
		if cur == dest:
			found = true
			break
		for nxt_v in _adj[cur]:
			var nxt: String = str(nxt_v)
			if not prev.has(nxt):
				prev[nxt] = cur
				queue.append(nxt)
	if not found:
		return result
	var step_s: String = dest
	while step_s != "":
		result.push_front(step_s)
		step_s = str(prev.get(step_s, ""))
	return result


func _route_to_waypoints(route: Array[String], start_pos: Vector3) -> Array[Vector3]:
	var wps: Array[Vector3] = []
	var anchors: Dictionary = HubDemographicsScript.SETTLEMENT_ANCHORS
	if route.size() < 2:
		return wps
	for i in range(1, route.size()):
		var a_pos: Vector3 = start_pos if i == 1 else anchors.get(route[i - 1], start_pos)
		var b_pos: Vector3 = anchors.get(route[i], a_pos)
		# Petit offset déterministe d'arrivée autour du centre de la colonie
		if i == route.size() - 1:
			var ang: float = float(_trip_seq * 53) * PI / 180.0
			b_pos = Vector3(b_pos.x + cos(ang) * 18.0, 0.15, b_pos.z + sin(ang) * 18.0)
		wps.append(b_pos)
	return wps


func _total_distance(start_pos: Vector3, wps: Array[Vector3]) -> float:
	var dist := 0.0
	var cur := start_pos
	for wp in wps:
		dist += cur.distance_to(wp)
		cur = wp
	return maxf(dist, 1.0)


func _settlement_label(sid: String) -> String:
	match sid:
		"lost_heaven":
			return "Lost Heaven"
		"mos_eisley":
			return "Mos Eisley"
		"outpost_zalem":
			return "Avant-poste Zalem"
		"outpost_ksar":
			return "Ksar de l'Oasis"
		"anchor_ridge":
			return "Anchor Ridge"
		"moisture_farm":
			return "Ferme d'Humidité"
		"canyon_camp":
			return "Canyon des Épaves"
		"nomad_red_wind":
			return "Camp Vent-Rouge"
		_:
			return sid


func _pick_candidate(sim, origin: String, now: float) -> String:
	var best_eid := ""
	var candidates: Array[String] = []
	for eid_v in sim.entities.keys():
		var eid: String = str(eid_v)
		if _active.has(eid) or eid.begins_with("npc:caravan_"):
			continue
		if float(_cooldowns.get(eid, 0.0)) > now:
			continue
		var e: Dictionary = sim.entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("population_status", "alive")) in ["deceased", "departed"]:
			continue
		if str(e.get("settlement_id", "")) != origin:
			continue
		if sim.demographics != null and sim.demographics.is_anchor_npc(eid):
			continue
		if str(e.get("triplon_id", "")) != "":
			continue
		var stg: String = str(e.get("lifecycle_stage", "maturity"))
		if stg != "apprentice" and stg != "maturity":
			continue
		var g: String = str(e.get("goal", ""))
		if g == "intercity_travel" or g.begins_with("escort_") or g.begins_with("show_") or g.begins_with("caravan_"):
			continue
		candidates.append(eid)
	if candidates.is_empty():
		return best_eid
	candidates.sort()
	best_eid = candidates[posmod(_trip_seq, candidates.size())]
	return best_eid


func _dispatch_one(sim, now: float) -> bool:
	if _settlements.size() < 2:
		return false
	for attempt in range(_settlements.size()):
		var origin: String = _settlements[(_origin_cursor + attempt) % _settlements.size()]
		var eid: String = _pick_candidate(sim, origin, now)
		if eid.is_empty():
			continue
		var dest_idx: int = posmod(_trip_seq * 3 + attempt + 1, _settlements.size())
		var dest: String = _settlements[dest_idx]
		if dest == origin:
			dest = _settlements[(dest_idx + 1) % _settlements.size()]
		var route: Array[String] = _find_route(origin, dest)
		if route.size() < 2:
			continue
		var ent: Dictionary = sim.entities[eid]
		var start_pos: Vector3 = ent.get("pos", HubDemographicsScript.SETTLEMENT_ANCHORS.get(origin, Vector3.ZERO))
		var wps: Array[Vector3] = _route_to_waypoints(route, start_pos)
		if wps.is_empty():
			continue

		_trip_seq += 1
		_origin_cursor = (_origin_cursor + 1) % _settlements.size()
		var trip_kind: String = TRIP_TYPES[posmod(_trip_seq - 1, TRIP_TYPES.size())]
		var cargo: String = CARGO_LIST[posmod(_trip_seq - 1, CARGO_LIST.size())]
		var speed_mps: float = 12.0 + float(posmod(_trip_seq * 7, 7)) # 12..18 m/s
		var total_dist: float = _total_distance(start_pos, wps)

		ent["active"] = true
		ent["goal"] = "intercity_travel"
		ent["activity"] = "Voyage vers %s" % _settlement_label(dest)
		ent["target"] = wps[0]
		ent["speed"] = speed_mps
		ent["travel_origin"] = origin
		ent["travel_dest"] = dest
		ent["travel_kind"] = trip_kind
		ent["travel_cargo"] = cargo
		sim.entities[eid] = ent

		_active[eid] = {
			"eid": eid,
			"name": str(ent.get("name", eid)),
			"role": str(ent.get("role", "colonist")),
			"origin": origin,
			"dest": dest,
			"trip_kind": trip_kind,
			"cargo": cargo,
			"route": route,
			"waypoints": wps,
			"wp_idx": 0,
			"speed_mps": speed_mps,
			"total_dist": total_dist,
			"traveled_dist": 0.0,
			"trail_accum": 0.0,
			"started_at": now,
		}
		return true
	return false


func tick(sim, dt: float) -> void:
	if sim == null:
		return
	var now: float = Time.get_unix_time_from_system()
	var game_day: int = int(sim.world_clock.game_day) if sim.world_clock != null else 1
	var step_dt: float = maxf(0.0, dt)

	# 1. Nettoyer / avancer les voyageurs actifs
	var finished: Array[String] = []
	for eid_v in _active.keys():
		var eid: String = str(eid_v)
		if not sim.entities.has(eid):
			finished.append(eid)
			continue
		var ent: Dictionary = sim.entities[eid]
		if str(ent.get("population_status", "alive")) in ["deceased", "departed"]:
			finished.append(eid)
			continue
		var trip: Dictionary = _active[eid]
		var wps: Array = trip["waypoints"]
		var wp_idx: int = int(trip["wp_idx"])
		if wp_idx >= wps.size():
			_complete_trip(sim, eid, ent, trip, now)
			finished.append(eid)
			continue

		var cur_pos: Vector3 = ent.get("pos", Vector3.ZERO)
		var tgt: Vector3 = wps[wp_idx]
		var to_tgt: Vector3 = tgt - cur_pos
		to_tgt.y = 0.0
		var dist_wp: float = to_tgt.length()
		var move_dist: float = float(trip["speed_mps"]) * step_dt
		if dist_wp <= ARRIVAL_DIST_M or move_dist >= dist_wp:
			cur_pos = Vector3(tgt.x, 0.15, tgt.z)
			trip["traveled_dist"] = float(trip["traveled_dist"]) + dist_wp
			trip["trail_accum"] = float(trip["trail_accum"]) + dist_wp
			wp_idx += 1
			trip["wp_idx"] = wp_idx
			if wp_idx < wps.size():
				ent["target"] = wps[wp_idx]
		else:
			var dir: Vector3 = to_tgt / maxf(dist_wp, 0.001)
			cur_pos = Vector3(cur_pos.x + dir.x * move_dist, 0.15, cur_pos.z + dir.z * move_dist)
			trip["traveled_dist"] = float(trip["traveled_dist"]) + move_dist
			trip["trail_accum"] = float(trip["trail_accum"]) + move_dist

		ent["pos"] = cur_pos
		ent["home_x"] = cur_pos.x
		ent["home_z"] = cur_pos.z
		ent["goal"] = "intercity_travel"
		sim.entities[eid] = ent

		if sim.trails != null and float(trip["trail_accum"]) >= TRAIL_STEP_DIST_M:
			sim.trails.record_traversal(cur_pos.x, cur_pos.z, game_day, 0.8)
			trip["trail_accum"] = 0.0

		if wp_idx >= wps.size():
			_complete_trip(sim, eid, ent, trip, now)
			finished.append(eid)
		else:
			_active[eid] = trip

	for eid in finished:
		_active.erase(eid)

	# 2. Recruter jusqu'à MAX_ACTIVE_TRAVELERS
	while _active.size() < MAX_ACTIVE_TRAVELERS:
		if not _dispatch_one(sim, now):
			break


func _complete_trip(sim, eid: String, ent: Dictionary, trip: Dictionary, now: float) -> void:
	var origin: String = str(trip["origin"])
	var dest: String = str(trip["dest"])
	var trip_kind: String = str(trip["trip_kind"])
	var cargo: String = str(trip["cargo"])
	var dest_pos: Vector3 = ent.get("pos", HubDemographicsScript.SETTLEMENT_ANCHORS.get(dest, Vector3.ZERO))

	completed_trips += 1
	_cooldowns[eid] = now + COOLDOWN_S

	if trip_kind == "seasonal_migration" and sim.demographics != null and sim.demographics.has_method("relocate_colonist"):
		if sim.demographics.relocate_colonist(sim.entities, eid, dest, dest_pos):
			migrations += 1

	var rumor_text: String
	match trip_kind:
		"seasonal_migration":
			rumor_text = "%s s'est installé à %s (venant de %s)." % [str(ent.get("name", eid)), _settlement_label(dest), _settlement_label(origin)]
		"courier":
			rumor_text = "%s a livré des %s de %s à %s." % [str(ent.get("name", eid)), cargo, _settlement_label(origin), _settlement_label(dest)]
		"patrol":
			rumor_text = "Patrouille menée par %s arrivée à %s depuis %s." % [str(ent.get("name", eid)), _settlement_label(dest), _settlement_label(origin)]
		_:
			rumor_text = "%s a convoyé %s entre %s et %s." % [str(ent.get("name", eid)), cargo, _settlement_label(origin), _settlement_label(dest)]

	HubWikiScript.add_rumor({
		"origin": origin,
		"destination": dest,
		"source_npc": str(ent.get("name", eid)),
		"text": rumor_text,
		"cargo": cargo,
		"trip_kind": trip_kind,
	})
	rumors_delivered += 1

	var updated: Dictionary = sim.entities[eid]
	updated["goal"] = "resident_work"
	updated["activity"] = "En service"
	updated["target"] = Vector3.ZERO
	updated["speed"] = 4.2
	updated.erase("travel_origin")
	updated.erase("travel_dest")
	updated.erase("travel_kind")
	updated.erase("travel_cargo")
	sim.entities[eid] = updated


func snapshot(include_routes: bool = true) -> Dictionary:
	var routes: Array = []
	if include_routes:
		for eid_v in _active.keys():
			var trip: Dictionary = _active[eid_v]
			var total_d: float = maxf(float(trip.get("total_dist", 1.0)), 1.0)
			var pct: float = clampf((float(trip.get("traveled_dist", 0.0)) / total_d) * 100.0, 0.0, 100.0)
			routes.append({
				"eid": str(trip["eid"]),
				"name": str(trip["name"]),
				"role": str(trip["role"]),
				"origin": str(trip["origin"]),
				"dest": str(trip["dest"]),
				"trip_kind": str(trip["trip_kind"]),
				"cargo": str(trip["cargo"]),
				"progress_pct": snappedf(pct, 0.1),
			})
	return {
		"ok": true,
		"active_travelers": _active.size(),
		"max_travelers": MAX_ACTIVE_TRAVELERS,
		"completed_trips": completed_trips,
		"migrations": migrations,
		"rumors_delivered": rumors_delivered,
		"active_routes": routes,
	}
