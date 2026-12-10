extends RefCounted
class_name HubUrbanism
## Urbanisme émergent déterministe des PNJ résidents (règle zéro hallucination).
## Persistance SQLite dans `world_structures` + exposition `/v1/world/urbanism`.

const _HubPaths = preload("res://scripts/hub_paths.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")

const COHORTS_PATH := "life/generative_cohorts.json"
const DEFAULT_DECAY_HOURS := 72.0
const MIN_SPACING_M := 12.0

const CONSTRUCTION_COSTS: Dictionary = {
	"trail_marker": {"credits": 10, "materials": {"stone": 3}, "ephemeral": true},
	"camp_fire": {"credits": 15, "materials": {"wood": 5}, "ephemeral": true},
	"nomad_tent": {"credits": 25, "materials": {"fabric": 8, "rope": 4}, "ephemeral": true},
	"merchant_stall": {"credits": 80, "materials": {"fabric": 10, "wood": 10, "metal": 4}, "ephemeral": false},
	"adobe_house": {"credits": 140, "materials": {"clay": 16, "wood": 12}, "ephemeral": false},
	"craft_workshop": {"credits": 220, "materials": {"metal": 20, "wood": 20, "tools": 6}, "ephemeral": false},
	"harvester_outpost": {"credits": 360, "materials": {"metal": 25, "tools": 12}, "ephemeral": false},
}

var rules: Dictionary = {}
var ephemeral_types: Array[String] = []
var permanent_types: Array[String] = []
var decay_hours: float = DEFAULT_DECAY_HOURS
var structures_by_id: Dictionary = {}
var _seq: int = 0


func setup(custom_db = null) -> bool:
	var loaded: Variant = _HubPaths.read_json(_HubPaths.data_file(COHORTS_PATH))
	if typeof(loaded) == TYPE_DICTIONARY:
		rules = loaded.get("urbanism_and_construction_rules", {})
	else:
		rules = {}

	decay_hours = float(rules.get("maintenance_decay_hours_in_game", DEFAULT_DECAY_HOURS))
	ephemeral_types.clear()
	permanent_types.clear()
	var sdict: Dictionary = rules.get("structures", {})
	for t in sdict.get("ephemeral", ["camp_fire", "nomad_tent", "trail_marker"]):
		ephemeral_types.append(str(t))
	for t in sdict.get("permanent", ["adobe_house", "craft_workshop", "merchant_stall", "harvester_outpost"]):
		permanent_types.append(str(t))

	_load_from_db(custom_db)
	return true


func is_valid_type(struct_type: String) -> bool:
	return struct_type in ephemeral_types or struct_type in permanent_types


func is_ephemeral(struct_type: String) -> bool:
	return struct_type in ephemeral_types


func get_cost(struct_type: String) -> Dictionary:
	return CONSTRUCTION_COSTS.get(struct_type, {})


func has_resources(npc: Dictionary, struct_type: String) -> bool:
	var cost: Dictionary = get_cost(struct_type)
	if cost.is_empty():
		return false
	if int(npc.get("credits", 0)) < int(cost.get("credits", 0)):
		return false
	var mats: Dictionary = npc.get("materials", {})
	var req_mats: Dictionary = cost.get("materials", {})
	for k in req_mats.keys():
		if int(mats.get(k, 0)) < int(req_mats[k]):
			return false
	return true


func _find_non_overlapping_pos(base_pos: Vector3, settlement: String) -> Vector3:
	for attempt in range(24):
		var angle: float = float((attempt * 53) % 360) * PI / 180.0
		var r: float = 14.0 + float(attempt) * 4.5
		var cand := Vector3(
			snappedf(base_pos.x + cos(angle) * r, 0.1),
			base_pos.y,
			snappedf(base_pos.z + sin(angle) * r, 0.1)
		)
		var blocked := false
		for sid in structures_by_id.keys():
			var st: Dictionary = structures_by_id[sid]
			if not bool(st.get("active", true)) or str(st.get("settlement", "")) != settlement:
				continue
			var sp := Vector3(float(st.get("pos_x", 0.0)), float(st.get("pos_y", 0.15)), float(st.get("pos_z", 0.0)))
			if cand.distance_to(sp) < MIN_SPACING_M:
				blocked = true
				break
		if not blocked:
			return cand
	return Vector3(base_pos.x + 30.0, base_pos.y, base_pos.z + 30.0)


func build_structure(
	npc: Dictionary,
	struct_type: String,
	settlement: String,
	game_day: int,
	housing_cities = null,
	custom_db = null
) -> Dictionary:
	if not is_valid_type(struct_type):
		return {"ok": false, "error": "invalid_structure_type"}
	if not has_resources(npc, struct_type):
		return {"ok": false, "error": "insufficient_resources"}

	# Déduction déterministe stricte (zéro hallucination)
	var cost: Dictionary = get_cost(struct_type)
	npc["credits"] = int(npc.get("credits", 0)) - int(cost.get("credits", 0))
	var mats: Dictionary = npc.get("materials", {})
	var req_mats: Dictionary = cost.get("materials", {})
	for k in req_mats.keys():
		mats[k] = max(0, int(mats.get(k, 0)) - int(req_mats[k]))
	npc["materials"] = mats

	_seq += 1
	var sid := "urb_%s_%d_%d" % [struct_type, game_day, _seq]
	var base_pos: Vector3 = npc.get("pos", Vector3(5150.0, 0.15, -850.0))
	var pos: Vector3 = _find_non_overlapping_pos(base_pos, settlement)
	var eph := is_ephemeral(struct_type)

	var entry := {
		"struct_id": sid,
		"struct_type": struct_type,
		"settlement": settlement,
		"owner_npc_id": str(npc.get("eid", npc.get("id", ""))),
		"pos_x": pos.x,
		"pos_y": pos.y,
		"pos_z": pos.z,
		"is_ephemeral": eph,
		"created_game_day": game_day,
		"maintenance_hours": decay_hours,
		"active": true,
	}
	structures_by_id[sid] = entry

	if housing_cities != null and housing_cities.has_method("deploy_structure"):
		housing_cities.deploy_structure(str(entry["owner_npc_id"]), struct_type, pos.x, pos.z)

	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db != null and db.available:
		db.enqueue([_upsert_sql(entry)])

	return {"ok": true, "structure": entry}


func apply_maintenance_decay(hours_elapsed: float, custom_db = null) -> Dictionary:
	var decayed := 0
	var expired := 0
	var sql_batch: Array = []
	for sid in structures_by_id.keys():
		var st: Dictionary = structures_by_id[sid]
		if not bool(st.get("active", true)):
			continue
		if not bool(st.get("is_ephemeral", false)):
			continue
		st["maintenance_hours"] = float(st.get("maintenance_hours", decay_hours)) - hours_elapsed
		decayed += 1
		if float(st["maintenance_hours"]) <= 0.0:
			st["active"] = false
			st["maintenance_hours"] = 0.0
			expired += 1
		sql_batch.append(_upsert_sql(st))
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db != null and db.available and not sql_batch.is_empty():
		db.enqueue(sql_batch)
	return {"decayed": decayed, "expired": expired}


func tick_day(entities: Dictionary, game_day: int, housing_cities = null, custom_db = null) -> Dictionary:
	var decay_res := apply_maintenance_decay(24.0, custom_db)
	var built := 0
	var built_settlements: Dictionary = {}

	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc" or not bool(e.get("active", true)):
			continue
		# Revenu et récolte déterministes quotidiens du travail
		e["credits"] = int(e.get("credits", 40)) + 25
		var mats: Dictionary = e.get("materials", {})
		for m in ["wood", "stone", "clay", "fabric", "rope", "metal", "tools"]:
			mats[m] = int(mats.get(m, 0)) + 3
		e["materials"] = mats

		var set_id: String = str(e.get("settlement_id", "lost_heaven"))
		if built_settlements.has(set_id):
			continue
		# Plafond raisonnable par colonie pour éviter la prolifération infinie
		if _count_settlement_structures(set_id) >= 12:
			continue

		var candidate_type := _pick_structure_for_role(str(e.get("role", "colonist")))
		if has_resources(e, candidate_type):
			var res := build_structure(e, candidate_type, set_id, game_day, housing_cities, custom_db)
			if bool(res.get("ok", false)):
				built_settlements[set_id] = true
				built += 1

	return {
		"built": built,
		"decayed": decay_res["decayed"],
		"expired": decay_res["expired"],
	}


func _pick_structure_for_role(role: String) -> String:
	match role:
		"artisan":
			return "craft_workshop"
		"marchand":
			return "merchant_stall"
		"fermier":
			return "adobe_house"
		"prospecteur":
			return "harvester_outpost"
		"nomade":
			return "nomad_tent"
		_:
			return "adobe_house"


func _count_settlement_structures(settlement: String) -> int:
	var n := 0
	for sid in structures_by_id.keys():
		var st: Dictionary = structures_by_id[sid]
		if bool(st.get("active", true)) and str(st.get("settlement", "")) == settlement:
			n += 1
	return n


func snapshot() -> Dictionary:
	var by_settlement: Dictionary = {}
	var by_type: Dictionary = {}
	var active_list: Array = []
	for sid in structures_by_id.keys():
		var st: Dictionary = structures_by_id[sid]
		if not bool(st.get("active", true)):
			continue
		active_list.append(st)
		var set_id: String = str(st.get("settlement", "lost_heaven"))
		by_settlement[set_id] = int(by_settlement.get(set_id, 0)) + 1
		var stype: String = str(st.get("struct_type", ""))
		by_type[stype] = int(by_type.get(stype, 0)) + 1
	return {
		"ok": true,
		"total_active": active_list.size(),
		"by_settlement": by_settlement,
		"by_type": by_type,
		"structures": active_list,
	}


func _upsert_sql(st: Dictionary) -> String:
	return (
		"INSERT OR REPLACE INTO world_structures"
		+ "(struct_id, struct_type, settlement, owner_npc_id, pos_x, pos_y, pos_z, is_ephemeral, created_game_day, maintenance_hours, active) "
		+ "VALUES ('%s','%s','%s','%s',%f,%f,%f,%d,%d,%f,%d);"
	) % [
		HubDbScript.escape_sql(str(st.get("struct_id", ""))),
		HubDbScript.escape_sql(str(st.get("struct_type", ""))),
		HubDbScript.escape_sql(str(st.get("settlement", "lost_heaven"))),
		HubDbScript.escape_sql(str(st.get("owner_npc_id", ""))),
		float(st.get("pos_x", 0.0)),
		float(st.get("pos_y", 0.15)),
		float(st.get("pos_z", 0.0)),
		1 if bool(st.get("is_ephemeral", false)) else 0,
		int(st.get("created_game_day", 1)),
		float(st.get("maintenance_hours", decay_hours)),
		1 if bool(st.get("active", true)) else 0,
	]


func _load_from_db(custom_db = null) -> void:
	structures_by_id.clear()
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db == null or not db.available:
		return
	var rows: Array = db.query_rows(
		"SELECT struct_id, struct_type, settlement, owner_npc_id, pos_x, pos_y, pos_z, is_ephemeral, created_game_day, maintenance_hours, active FROM world_structures WHERE active = 1;"
	)
	for r in rows:
		if typeof(r) != TYPE_DICTIONARY:
			continue
		var sid: String = str(r.get("struct_id", ""))
		if sid.is_empty():
			continue
		structures_by_id[sid] = {
			"struct_id": sid,
			"struct_type": str(r.get("struct_type", "")),
			"settlement": str(r.get("settlement", "lost_heaven")),
			"owner_npc_id": str(r.get("owner_npc_id", "")),
			"pos_x": float(r.get("pos_x", 0.0)),
			"pos_y": float(r.get("pos_y", 0.15)),
			"pos_z": float(r.get("pos_z", 0.0)),
			"is_ephemeral": int(r.get("is_ephemeral", 0)) == 1,
			"created_game_day": int(r.get("created_game_day", 1)),
			"maintenance_hours": float(r.get("maintenance_hours", decay_hours)),
			"active": int(r.get("active", 1)) == 1,
		}
