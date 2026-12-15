class_name CustomPoseLoader
extends RefCounted
## Charge dynamiquement des packs de poses/animations externes JSON depuis
## `res://custom_poses/*.json` et `user://custom_poses/*.json`.
## Format minimal (~25 lignes) conçu pour rester léger et modulaire (édition facile sans toucher studio_main.gd).

const RES_POSES_DIR := "res://custom_poses"
const USER_POSES_DIR := "user://custom_poses"

static func load_all_poses() -> Dictionary:
	var result: Dictionary = {}
	_scan_dir(RES_POSES_DIR, result)
	_scan_dir(USER_POSES_DIR, result)
	return result

static func _scan_dir(dir_path: String, out_map: Dictionary) -> void:
	var d := DirAccess.open(dir_path)
	if d == null:
		return
	d.list_dir_begin()
	var fn := d.get_next()
	while fn != "":
		if not d.current_is_dir() and fn.to_lower().ends_with(".json"):
			var full := dir_path.path_join(fn)
			var parsed = JSON.parse_string(FileAccess.get_file_as_string(full))
			if parsed is Dictionary:
				_register_payload(parsed, fn.get_basename(), out_map)
		fn = d.get_next()
	d.list_dir_end()

static func _register_payload(payload: Dictionary, fallback_id: String, out_map: Dictionary) -> void:
	# Supporte soit un objet pose unique, soit un pack {"poses": [{...}, {...}]}
	if payload.has("poses") and payload["poses"] is Array:
		for item in payload["poses"]:
			if item is Dictionary:
				var norm := _normalize_pose(item, fallback_id)
				if not norm.is_empty():
					out_map[norm["id"]] = norm
		return
	var single := _normalize_pose(payload, fallback_id)
	if not single.is_empty():
		out_map[single["id"]] = single

static func _normalize_pose(raw: Dictionary, fallback_id: String) -> Dictionary:
	var pid := String(raw.get("id", fallback_id)).strip_edges()
	if pid == "":
		return {}
	var bones_raw = raw.get("bones", {})
	if not (bones_raw is Dictionary):
		bones_raw = {}
	var osc_raw = raw.get("oscillation", {})
	if not (osc_raw is Dictionary):
		osc_raw = {}
	var ro = raw.get("root_offset", [0.0, 0.0, 0.0])
	var root_vec := Vector3.ZERO
	if ro is Array and ro.size() == 3:
		root_vec = Vector3(float(ro[0]), float(ro[1]), float(ro[2]))
	return {
		"id": pid,
		"label": String(raw.get("label", "🎭 " + pid)),
		"mic_visible": bool(raw.get("mic_visible", false)),
		"use_grounded_legs_ik": bool(raw.get("use_grounded_legs_ik", false)),
		"half_stance": float(raw.get("half_stance", 0.16)),
		"root_offset": root_vec,
		"bones": bones_raw,
		"osc_freq": float(osc_raw.get("freq", 0.0)),
		"osc_bones": osc_raw.get("bones", {}) if osc_raw.get("bones") is Dictionary else {},
	}


static func load_all_coupled_poses() -> Dictionary:
	var result: Dictionary = {}
	_scan_coupled_dir(RES_POSES_DIR, result)
	_scan_coupled_dir(USER_POSES_DIR, result)
	return result


static func _scan_coupled_dir(dir_path: String, out_map: Dictionary) -> void:
	var d := DirAccess.open(dir_path)
	if d == null:
		return
	d.list_dir_begin()
	var fn := d.get_next()
	while fn != "":
		if not d.current_is_dir() and fn.to_lower().ends_with(".json"):
			var full := dir_path.path_join(fn)
			var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(full))
			if parsed is Dictionary:
				var payload: Dictionary = parsed
				if payload.has("coupled_poses") and payload["coupled_poses"] is Dictionary:
					var cp: Dictionary = payload["coupled_poses"]
					for k in cp.keys():
						if cp[k] is Dictionary:
							out_map[String(k)] = (cp[k] as Dictionary).duplicate(true)
		fn = d.get_next()
	d.list_dir_end()
