extends RefCounted
class_name HubTrails
## Pistes et routes procédurales tracées par le passage des PNJ, caravanes et bots.
## Grille spatiale 25 m x 25 m, érosion lors des tempêtes de sable, persistance SQLite.

const HubDbScript = preload("res://scripts/hub_db.gd")
const HubDemographicsScript = preload("res://scripts/hub_demographics.gd")

const CELL_SIZE_M := 25.0
const MAX_WEAR := 1000.0

const TYPE_UNMARKED := "unmarked"
const TYPE_FOOTPATH := "footpath"
const TYPE_CARAVAN_TRACK := "caravan_track"
const TYPE_PACKED_ROAD := "packed_road"

const COLONY_LINKS: Array = [
	["lost_heaven", "moisture_farm"],
	["lost_heaven", "nomad_red_wind"],
	["lost_heaven", "outpost_zalem"],
	["lost_heaven", "anchor_ridge"],
	["outpost_zalem", "mos_eisley"],
	["moisture_farm", "outpost_ksar"],
	["nomad_red_wind", "canyon_camp"],
]

var cells: Dictionary = {} # "gx:gz" -> Dictionary
var _dirty_keys: Dictionary = {}


func setup(game_day: int = 1, custom_db = null) -> bool:
	_load_from_db(custom_db)
	if cells.is_empty() and game_day >= 10:
		seed_colony_axes(game_day, custom_db)
	return true


func classify_wear(wear: float) -> String:
	if wear < 10.0:
		return TYPE_UNMARKED
	if wear < 50.0:
		return TYPE_FOOTPATH
	if wear < 200.0:
		return TYPE_CARAVAN_TRACK
	return TYPE_PACKED_ROAD


func record_traversal(pos_x: float, pos_z: float, game_day: int = 1, weight: float = 1.0) -> Dictionary:
	var gx: int = int(floor(pos_x / CELL_SIZE_M))
	var gz: int = int(floor(pos_z / CELL_SIZE_M))
	var key := "%d:%d" % [gx, gz]
	var cell: Dictionary
	if cells.has(key):
		cell = cells[key]
	else:
		cell = {
			"cell_key": key,
			"grid_x": gx,
			"grid_z": gz,
			"x": (float(gx) + 0.5) * CELL_SIZE_M,
			"z": (float(gz) + 0.5) * CELL_SIZE_M,
			"wear": 0.0,
			"trail_type": TYPE_UNMARKED,
			"last_game_day": game_day,
		}
		cells[key] = cell
	cell["wear"] = clampf(float(cell["wear"]) + weight, 0.0, MAX_WEAR)
	cell["trail_type"] = classify_wear(float(cell["wear"]))
	cell["last_game_day"] = game_day
	_dirty_keys[key] = true
	return cell


func seed_colony_axes(game_day: int, custom_db = null) -> int:
	var anchors: Dictionary = HubDemographicsScript.SETTLEMENT_ANCHORS
	var base_wear: float = clampf(float(game_day) * 1.4, 12.0, 260.0)
	var seeded := 0
	for link in COLONY_LINKS:
		var a: Vector3 = anchors.get(str(link[0]), Vector3.ZERO)
		var b: Vector3 = anchors.get(str(link[1]), Vector3.ZERO)
		var dist: float = a.distance_to(b)
		# Échantillonnage borné (max 40 segments par axe pour rester léger en RAM/SQLite)
		var steps: int = clampi(int(ceil(dist / (CELL_SIZE_M * 4.0))), 6, 40)
		for i in range(steps + 1):
			var t := float(i) / float(steps)
			var px := lerpf(a.x, b.x, t)
			var pz := lerpf(a.z, b.z, t)
			record_traversal(px, pz, game_day, base_wear)
			seeded += 1
	flush_to_db(custom_db)
	return seeded


func apply_sandstorm_decay(game_day: int, decay_ratio: float = 0.15, custom_db = null) -> int:
	var affected := 0
	for key in cells.keys():
		var c: Dictionary = cells[key]
		var w: float = float(c.get("wear", 0.0))
		if w <= 0.0:
			continue
		var new_w: float = maxf(0.0, w - maxf(1.0, w * decay_ratio))
		c["wear"] = new_w
		c["trail_type"] = classify_wear(new_w)
		c["last_game_day"] = game_day
		_dirty_keys[key] = true
		affected += 1
	flush_to_db(custom_db)
	return affected


func flush_to_db(custom_db = null) -> int:
	if _dirty_keys.is_empty():
		return 0
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db == null or not db.available:
		return 0
	var batch: Array = []
	for key in _dirty_keys.keys():
		if not cells.has(key):
			continue
		batch.append(_upsert_sql(cells[key]))
	_dirty_keys.clear()
	if not batch.is_empty():
		db.enqueue(batch)
	return batch.size()


func summary() -> Dictionary:
	var dist := {
		TYPE_UNMARKED: 0,
		TYPE_FOOTPATH: 0,
		TYPE_CARAVAN_TRACK: 0,
		TYPE_PACKED_ROAD: 0,
	}
	for key in cells.keys():
		var t: String = str(cells[key].get("trail_type", TYPE_UNMARKED))
		dist[t] = int(dist.get(t, 0)) + 1
	return {
		"total_cells": cells.size(),
		"by_type": dist,
	}


func snapshot(limit: int = 250) -> Dictionary:
	var out: Array = []
	for key in cells.keys():
		var c: Dictionary = cells[key]
		if str(c.get("trail_type", TYPE_UNMARKED)) == TYPE_UNMARKED:
			continue
		out.append(c)
		if out.size() >= limit:
			break
	return {
		"ok": true,
		"cell_size_m": CELL_SIZE_M,
		"summary": summary(),
		"trails": out,
	}


func _upsert_sql(c: Dictionary) -> String:
	return (
		"INSERT OR REPLACE INTO world_trails(cell_key, grid_x, grid_z, wear, trail_type, last_game_day) "
		+ "VALUES ('%s',%d,%d,%f,'%s',%d);"
	) % [
		HubDbScript.escape_sql(str(c.get("cell_key", ""))),
		int(c.get("grid_x", 0)),
		int(c.get("grid_z", 0)),
		float(c.get("wear", 0.0)),
		HubDbScript.escape_sql(str(c.get("trail_type", TYPE_UNMARKED))),
		int(c.get("last_game_day", 1)),
	]


func _load_from_db(custom_db = null) -> void:
	cells.clear()
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db == null or not db.available:
		return
	var rows: Array = db.query_rows(
		"SELECT cell_key, grid_x, grid_z, wear, trail_type, last_game_day FROM world_trails;"
	)
	for r in rows:
		if typeof(r) != TYPE_DICTIONARY:
			continue
		var key: String = str(r.get("cell_key", ""))
		if key.is_empty():
			continue
		var gx: int = int(r.get("grid_x", 0))
		var gz: int = int(r.get("grid_z", 0))
		cells[key] = {
			"cell_key": key,
			"grid_x": gx,
			"grid_z": gz,
			"x": (float(gx) + 0.5) * CELL_SIZE_M,
			"z": (float(gz) + 0.5) * CELL_SIZE_M,
			"wear": float(r.get("wear", 0.0)),
			"trail_type": str(r.get("trail_type", TYPE_UNMARKED)),
			"last_game_day": int(r.get("last_game_day", 1)),
		}
