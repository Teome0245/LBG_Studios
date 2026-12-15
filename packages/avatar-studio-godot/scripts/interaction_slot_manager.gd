class_name InteractionSlotManager
extends RefCounted
## Gestionnaire de slots interactifs multi-acteurs (sit, lean, stand, recline) pour Avatar Studio 3D v2.
## Garantit l'exclusion mutuelle atomique (anti-collision) et les transitions walk_to_slot.

const VALID_KINDS: Array[String] = ["sit", "lean", "stand", "recline"]
const KIND_DEFAULT_POSE: Dictionary = {
	"sit": "sit",
	"lean": "idolPose",
	"stand": "idle",
	"recline": "sit",
}

var _slots: Dictionary = {} # slot_id -> Dictionary
var _actor_slots: Dictionary = {} # actor_id -> slot_id
var _transitions: Dictionary = {} # actor_id -> {slot_id, from_pos, to_pos, target_yaw, elapsed, duration, pose}


func register_slot(
	slot_id: String,
	kind: String,
	world_pos: Vector3,
	yaw_deg: float = 0.0,
	source: String = "stage",
	pose: String = "",
	hand_ik: Dictionary = {},
	foot_ik: Dictionary = {}
) -> Dictionary:
	var sid: String = slot_id.strip_edges()
	if sid == "":
		return {"ok": false, "error": "slot_id requis"}
	var k_norm: String = kind.strip_edges().to_lower()
	if not VALID_KINDS.has(k_norm):
		k_norm = "stand"
	var p_final: String = pose.strip_edges()
	if p_final == "":
		p_final = String(KIND_DEFAULT_POSE.get(k_norm, "idle"))

	var prev_occ: String = ""
	if _slots.has(sid):
		var prev: Dictionary = _slots[sid]
		prev_occ = String(prev.get("occupied_by", ""))

	var entry: Dictionary = {
		"slot_id": sid,
		"kind": k_norm,
		"world_pos": world_pos,
		"yaw_deg": wrapf(yaw_deg, -180.0, 180.0),
		"source": source,
		"pose": p_final,
		"hand_ik_targets": hand_ik.duplicate(true),
		"foot_ik_targets": foot_ik.duplicate(true),
		"occupied_by": prev_occ,
	}
	_slots[sid] = entry
	return {"ok": true, "slot": _serialize_slot(entry)}


func register_slots_bulk(slots: Array, source: String = "stage") -> int:
	var count: int = 0
	for raw in slots:
		if not (raw is Dictionary):
			continue
		var d: Dictionary = raw
		var sid: String = String(d.get("slot_id", "")).strip_edges()
		if sid == "":
			continue
		var wp_raw: Variant = d.get("world_pos", Vector3.ZERO)
		var wp: Vector3 = wp_raw if wp_raw is Vector3 else Vector3.ZERO
		if wp_raw is Array and (wp_raw as Array).size() >= 3:
			var arr: Array = wp_raw
			wp = Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
		var hand_d: Dictionary = d.get("hand_ik_targets", {}) if d.get("hand_ik_targets") is Dictionary else {}
		var foot_d: Dictionary = d.get("foot_ik_targets", {}) if d.get("foot_ik_targets") is Dictionary else {}
		var res: Dictionary = register_slot(
			sid,
			String(d.get("kind", "stand")),
			wp,
			float(d.get("yaw_deg", 0.0)),
			String(d.get("source", source)),
			String(d.get("pose", "")),
			hand_d,
			foot_d
		)
		if bool(res.get("ok", false)):
			count += 1
	return count


func unregister_by_source(source: String) -> int:
	var to_remove: Array[String] = []
	for k in _slots.keys():
		var sid: String = String(k)
		var entry: Dictionary = _slots[sid]
		if String(entry.get("source", "")) == source:
			to_remove.append(sid)
	for sid in to_remove:
		var entry: Dictionary = _slots[sid]
		var occ: String = String(entry.get("occupied_by", ""))
		if occ != "" and String(_actor_slots.get(occ, "")) == sid:
			_actor_slots.erase(occ)
			_transitions.erase(occ)
		_slots.erase(sid)
	return to_remove.size()


func clear_all() -> void:
	_slots.clear()
	_actor_slots.clear()
	_transitions.clear()


func list_slots(kind_filter: String = "") -> Array[Dictionary]:
	var kf: String = kind_filter.strip_edges().to_lower()
	var keys: Array = _slots.keys()
	keys.sort()
	var out: Array[Dictionary] = []
	for k in keys:
		var entry: Dictionary = _slots[String(k)]
		if kf != "" and String(entry.get("kind", "")) != kf:
			continue
		out.append(_serialize_slot(entry))
	return out


func get_slot(slot_id: String) -> Dictionary:
	if not _slots.has(slot_id):
		return {}
	return _serialize_slot(_slots[slot_id])


func assign_actor_slot(
	actor_id: String,
	slot_id: String,
	walk: bool = false,
	current_pos: Vector3 = Vector3.ZERO,
	walk_speed: float = 1.4
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var sid: String = slot_id.strip_edges()
	if aid == "" or sid == "":
		return {"ok": false, "error": "actor_id et slot_id requis"}
	if not _slots.has(sid):
		return {"ok": false, "error": "slot inconnu: " + sid}

	var target_slot: Dictionary = _slots[sid]
	var occ: String = String(target_slot.get("occupied_by", ""))
	if occ != "" and occ != aid:
		return {
			"ok": false,
			"error": "slot_occupied",
			"slot_id": sid,
			"occupied_by": occ,
		}

	# Libérer l'ancien slot éventuellement occupé par cet acteur
	if _actor_slots.has(aid):
		var old_sid: String = String(_actor_slots[aid])
		if old_sid != sid and _slots.has(old_sid):
			var old_slot: Dictionary = _slots[old_sid]
			if String(old_slot.get("occupied_by", "")) == aid:
				old_slot["occupied_by"] = ""
				_slots[old_sid] = old_slot

	target_slot["occupied_by"] = aid
	_slots[sid] = target_slot
	_actor_slots[aid] = sid

	var target_pos: Vector3 = target_slot["world_pos"]
	var target_yaw: float = float(target_slot["yaw_deg"])
	var pose: String = String(target_slot["pose"])
	var dist: float = current_pos.distance_to(target_pos)
	if walk and dist > 0.08:
		var dur: float = maxf(0.15, dist / maxf(0.3, walk_speed))
		_transitions[aid] = {
			"slot_id": sid,
			"from_pos": current_pos,
			"to_pos": target_pos,
			"target_yaw": target_yaw,
			"elapsed": 0.0,
			"duration": dur,
			"pose": pose,
		}
		return {
			"ok": true,
			"actor_id": aid,
			"slot_id": sid,
			"walking": true,
			"duration_s": dur,
			"pose": pose,
			"slot": _serialize_slot(target_slot),
		}

	_transitions.erase(aid)
	return {
		"ok": true,
		"actor_id": aid,
		"slot_id": sid,
		"walking": false,
		"position": [target_pos.x, target_pos.y, target_pos.z],
		"yaw_deg": target_yaw,
		"pose": pose,
		"slot": _serialize_slot(target_slot),
	}


func release_actor_slot(actor_id: String = "", slot_id: String = "") -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var sid: String = slot_id.strip_edges()
	if aid != "" and _actor_slots.has(aid):
		sid = String(_actor_slots[aid])
	elif sid != "" and _slots.has(sid):
		var sl: Dictionary = _slots[sid]
		aid = String(sl.get("occupied_by", ""))

	if sid == "" or not _slots.has(sid):
		if aid != "":
			_actor_slots.erase(aid)
			_transitions.erase(aid)
		return {"ok": true, "released": false}

	var entry: Dictionary = _slots[sid]
	entry["occupied_by"] = ""
	_slots[sid] = entry
	if aid != "":
		_actor_slots.erase(aid)
		_transitions.erase(aid)
	return {"ok": true, "released": true, "actor_id": aid, "slot_id": sid}


func step_transitions(delta: float) -> Array[Dictionary]:
	var dt: float = clampf(delta, 0.0, 0.1)
	var updates: Array[Dictionary] = []
	var done_ids: Array[String] = []
	for k in _transitions.keys():
		var aid: String = String(k)
		var tr: Dictionary = _transitions[aid]
		var elapsed: float = float(tr["elapsed"]) + dt
		var dur: float = maxf(0.01, float(tr["duration"]))
		tr["elapsed"] = elapsed
		var u: float = clampf(elapsed / dur, 0.0, 1.0)
		var eased: float = u * u * (3.0 - 2.0 * u)
		var p0: Vector3 = tr["from_pos"]
		var p1: Vector3 = tr["to_pos"]
		var cur_pos: Vector3 = p0.lerp(p1, eased)
		var done: bool = u >= 1.0
		var dir: Vector3 = p1 - p0
		var move_yaw: float = rad_to_deg(atan2(dir.x, dir.z)) if dir.length() > 0.05 else float(tr["target_yaw"])
		updates.append({
			"actor_id": aid,
			"slot_id": String(tr["slot_id"]),
			"position": cur_pos,
			"yaw_deg": float(tr["target_yaw"]) if done else move_yaw,
			"pose": String(tr["pose"]) if done else "walk",
			"done": done,
		})
		if done:
			done_ids.append(aid)
	for aid in done_ids:
		_transitions.erase(aid)
	return updates


func _serialize_slot(entry: Dictionary) -> Dictionary:
	var wp: Vector3 = entry["world_pos"]
	return {
		"slot_id": String(entry["slot_id"]),
		"kind": String(entry["kind"]),
		"world_pos": [snappedf(wp.x, 0.001), snappedf(wp.y, 0.001), snappedf(wp.z, 0.001)],
		"yaw_deg": snappedf(float(entry["yaw_deg"]), 0.1),
		"source": String(entry["source"]),
		"pose": String(entry["pose"]),
		"occupied_by": String(entry["occupied_by"]),
	}


func get_actor_slot(actor_id: String) -> String:
	var aid: String = actor_id.strip_edges()
	if aid == "" or not _actor_slots.has(aid):
		return ""
	return str(_actor_slots[aid])


func get_state() -> Dictionary:
	var occupied: int = 0
	for k in _slots.keys():
		var entry: Dictionary = _slots[String(k)]
		if String(entry.get("occupied_by", "")) != "":
			occupied += 1
	return {
		"total_slots": _slots.size(),
		"occupied_slots": occupied,
		"active_transitions": _transitions.keys(),
	}
