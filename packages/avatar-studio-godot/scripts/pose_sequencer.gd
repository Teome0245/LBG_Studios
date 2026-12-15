class_name PoseSequencer
extends RefCounted
## Séquenceur de poses multi-acteurs pour Avatar Studio 3D v2 (Godot 4.6).
## Gère séquences synchronisées, interpolation slerp, transforms couplés (coupled_poses),
## contrôle du regard (neck 35% + head 65% bornés) et lecture de clips importés.

const _MotionImporter := preload("res://scripts/vrma_bvh_importer.gd")

var _sequence: Dictionary = {}
var _playing: bool = false
var _loop: bool = true
var _speed: float = 1.0
var _seq_time: float = 0.0
var _seq_duration: float = 1.0

var _blends: Dictionary = {} # actor_id -> {from: Dictionary, to: Dictionary, elapsed: float, duration: float}
var _look_ats: Dictionary = {} # actor_id -> {type: String, target: Variant, weight: float}
var _motions: Dictionary = {} # actor_id -> {motion: Dictionary, elapsed: float, loop: bool}


static func _to_vec3(raw: Variant) -> Vector3:
	if raw is Vector3:
		return raw
	if raw is Array:
		var arr: Array = raw
		if arr.size() >= 3:
			return Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
	return Vector3.ZERO


static func _to_quat(raw: Variant) -> Quaternion:
	if raw is Quaternion:
		return (raw as Quaternion).normalized()
	var deg: Vector3 = _to_vec3(raw)
	return Quaternion.from_euler(
		Vector3(deg_to_rad(deg.x), deg_to_rad(deg.y), deg_to_rad(deg.z))
	).normalized()


func load_sequence(seq: Dictionary) -> Dictionary:
	_sequence = seq.duplicate(true)
	_seq_time = 0.0
	var dur: float = float(_sequence.get("duration_s", 0.0))
	if dur <= 0.0:
		var steps_raw: Variant = _sequence.get("steps", [])
		if steps_raw is Array:
			var max_t: float = 0.0
			for item in (steps_raw as Array):
				if item is Dictionary:
					var st: Dictionary = item
					var end_t: float = float(st.get("t", 0.0)) + float(st.get("duration_s", 0.5))
					if end_t > max_t:
						max_t = end_t
			dur = max_t
	_seq_duration = maxf(0.1, dur if dur > 0.0 else 1.0)
	return get_state()


func play_sequence(playing: bool, loop: bool = true, speed: float = 1.0, t_start: float = -1.0) -> Dictionary:
	_playing = playing
	_loop = loop
	_speed = clampf(speed, 0.05, 5.0)
	if t_start >= 0.0:
		_seq_time = clampf(t_start, 0.0, _seq_duration)
	return get_state()


func blend_pose(actor_id: String, from_bones: Dictionary, to_bones: Dictionary, duration_s: float = 0.35) -> void:
	var from_q: Dictionary = {}
	for k in from_bones.keys():
		from_q[String(k)] = _to_quat(from_bones[k])
	var to_q: Dictionary = {}
	for k in to_bones.keys():
		to_q[String(k)] = _to_quat(to_bones[k])
	_blends[actor_id] = {
		"from": from_q,
		"to": to_q,
		"elapsed": 0.0,
		"duration": maxf(0.01, duration_s),
	}


func sample_blend(actor_id: String, t_norm: float) -> Dictionary:
	if not _blends.has(actor_id):
		return {}
	var st: Dictionary = _blends[actor_id]
	var from_q: Dictionary = st["from"]
	var to_q: Dictionary = st["to"]
	var u: float = clampf(t_norm, 0.0, 1.0)
	var eased: float = u * u * (3.0 - 2.0 * u)

	var out: Dictionary = {}
	for k in from_q.keys():
		var bname: String = String(k)
		var q0: Quaternion = from_q[bname]
		var q1: Quaternion = to_q[bname] if to_q.has(bname) else q0
		out[bname] = q0.slerp(q1, eased).normalized()
	for k in to_q.keys():
		var bname: String = String(k)
		if not out.has(bname):
			var q_rest: Quaternion = Quaternion.IDENTITY
			var q1: Quaternion = to_q[bname]
			out[bname] = q_rest.slerp(q1, eased).normalized()
	return out


func compute_coupled_transforms(anchor_pos: Vector3, anchor_yaw_deg: float, coupled_def: Dictionary) -> Dictionary:
	var out: Dictionary = {}
	var rot_y: Quaternion = Quaternion(Vector3.UP, deg_to_rad(anchor_yaw_deg))
	for k in coupled_def.keys():
		var actor_id: String = String(k)
		var raw_entry: Variant = coupled_def[actor_id]
		if not (raw_entry is Dictionary):
			continue
		var entry: Dictionary = raw_entry
		var local_off: Vector3 = _to_vec3(entry.get("offset", Vector3.ZERO))
		var world_pos: Vector3 = anchor_pos + (rot_y * local_off)
		var yaw_off: float = float(entry.get("yaw_offset_deg", entry.get("yaw_offset", 0.0)))
		out[actor_id] = {
			"position": world_pos,
			"yaw_deg": wrapf(anchor_yaw_deg + yaw_off, -180.0, 180.0),
		}
	return out


func set_actor_look_at(actor_id: String, target_type: String, target: Variant, weight: float = 0.65) -> Dictionary:
	var kind: String = target_type.strip_edges().to_lower()
	if kind == "" or kind == "none":
		_look_ats.erase(actor_id)
		return {"actor_id": actor_id, "type": "none", "active": false}
	if kind != "camera" and kind != "actor" and kind != "point":
		return {"ok": false, "error": "target_type invalide: " + target_type}
	var entry: Dictionary = {
		"type": kind,
		"target": target,
		"weight": clampf(weight, 0.0, 1.0),
	}
	_look_ats[actor_id] = entry
	return {"ok": true, "actor_id": actor_id, "type": kind, "weight": entry["weight"]}


func apply_look_at(h: VrmRuntimeLoader.AvatarHandle, world_target: Vector3, weight: float = 0.65) -> void:
	if h == null or h.skeleton == null or h.root == null:
		return
	var head_idx: int = int(h.bones.get("head", -1))
	if head_idx < 0:
		return
	var neck_idx: int = int(h.bones.get("neck", -1))
	var w: float = clampf(weight, 0.0, 1.0)
	if w <= 0.001:
		return

	var head_world: Vector3 = h.root.global_position + Vector3(0.0, 1.45, 0.0)
	if h.skeleton.is_inside_tree():
		head_world = h.skeleton.global_transform * h.skeleton.get_bone_global_pose(head_idx).origin
	var to_target: Vector3 = world_target - head_world
	if to_target.length() < 0.05:
		return

	var local_dir: Vector3 = (h.root.global_transform.basis.inverse() * to_target).normalized()
	# En repère VRM : +Z avant (VRM 1.0) ou -Z (VRM 0.x retourné)
	var fwd_z: float = -local_dir.z if h.is_vrm0_flipped else local_dir.z
	var yaw_rad: float = clampf(atan2(local_dir.x, maxf(0.05, fwd_z)), deg_to_rad(-45.0), deg_to_rad(45.0))
	var horiz: float = maxf(0.05, sqrt(local_dir.x * local_dir.x + fwd_z * fwd_z))
	var pitch_rad: float = clampf(-atan2(local_dir.y, horiz), deg_to_rad(-25.0), deg_to_rad(25.0))
	if h.is_vrm0_flipped:
		pitch_rad = -pitch_rad

	if neck_idx >= 0:
		var q_neck_cur: Quaternion = h.skeleton.get_bone_pose_rotation(neck_idx)
		var q_neck_delta: Quaternion = Quaternion.from_euler(Vector3(pitch_rad * 0.35 * w, yaw_rad * 0.35 * w, 0.0))
		h.skeleton.set_bone_pose_rotation(neck_idx, (q_neck_cur * q_neck_delta).normalized())

	var q_head_cur: Quaternion = h.skeleton.get_bone_pose_rotation(head_idx)
	var q_head_delta: Quaternion = Quaternion.from_euler(Vector3(pitch_rad * 0.65 * w, yaw_rad * 0.65 * w, 0.0))
	h.skeleton.set_bone_pose_rotation(head_idx, (q_head_cur * q_head_delta).normalized())


func set_actor_motion(actor_id: String, motion: Dictionary, loop: bool = true) -> void:
	_motions[actor_id] = {
		"motion": motion,
		"elapsed": 0.0,
		"loop": loop,
	}


func clear_actor_motion(actor_id: String) -> void:
	_motions.erase(actor_id)


func _apply_bone_quats(h: VrmRuntimeLoader.AvatarHandle, bone_quats: Dictionary) -> void:
	if h == null or h.skeleton == null:
		return
	for k in bone_quats.keys():
		var canonical: String = String(k)
		if not h.bones.has(canonical):
			continue
		var idx: int = int(h.bones[canonical])
		var rest_q: Quaternion = h.rest_rotations.get(idx, Quaternion.IDENTITY)
		var delta_q: Quaternion = bone_quats[canonical]
		h.skeleton.set_bone_pose_rotation(idx, (rest_q * delta_q).normalized())


func step(delta: float, actors_map: Dictionary, camera_world_pos: Vector3 = Vector3(0.0, 1.4, 3.0)) -> void:
	var dt: float = clampf(delta, 0.0, 0.1)
	if _playing:
		_seq_time += dt * _speed
		if _seq_time >= _seq_duration:
			if _loop:
				_seq_time = fmod(_seq_time, _seq_duration)
			else:
				_seq_time = _seq_duration
				_playing = false

	# 1. Motions importés (.vrma / .bvh)
	for k in _motions.keys():
		var aid: String = String(k)
		var mstate: Dictionary = _motions[aid]
		mstate["elapsed"] = float(mstate["elapsed"]) + dt * _speed
		var h_var: Variant = actors_map.get(aid, null)
		if h_var is VrmRuntimeLoader.AvatarHandle:
			var h: VrmRuntimeLoader.AvatarHandle = h_var
			var motion: Dictionary = mstate["motion"]
			_MotionImporter.apply_motion_to_handle(h, motion, float(mstate["elapsed"]), bool(mstate["loop"]))

	# 2. Blends slerp entre poses
	var done_blends: Array[String] = []
	for k in _blends.keys():
		var aid: String = String(k)
		var bst: Dictionary = _blends[aid]
		var elapsed: float = float(bst["elapsed"]) + dt
		var dur: float = maxf(0.01, float(bst["duration"]))
		bst["elapsed"] = elapsed
		var t_norm: float = clampf(elapsed / dur, 0.0, 1.0)
		var sampled: Dictionary = sample_blend(aid, t_norm)
		var h_var: Variant = actors_map.get(aid, null)
		if h_var is VrmRuntimeLoader.AvatarHandle:
			_apply_bone_quats(h_var as VrmRuntimeLoader.AvatarHandle, sampled)
		if t_norm >= 1.0:
			done_blends.append(aid)
	for aid in done_blends:
		_blends.erase(aid)

	# 3. Look-At par acteur
	for k in _look_ats.keys():
		var aid: String = String(k)
		var h_var: Variant = actors_map.get(aid, null)
		if not (h_var is VrmRuntimeLoader.AvatarHandle):
			continue
		var h: VrmRuntimeLoader.AvatarHandle = h_var
		var lk: Dictionary = _look_ats[aid]
		var kind: String = String(lk.get("type", "none"))
		var w: float = float(lk.get("weight", 0.65))
		if kind == "camera":
			apply_look_at(h, camera_world_pos, w)
		elif kind == "point":
			apply_look_at(h, _to_vec3(lk.get("target", Vector3.ZERO)), w)
		elif kind == "actor":
			var target_id: String = String(lk.get("target", ""))
			var th_var: Variant = actors_map.get(target_id, null)
			if th_var is VrmRuntimeLoader.AvatarHandle:
				var th: VrmRuntimeLoader.AvatarHandle = th_var
				if th.root != null:
					apply_look_at(h, th.root.global_position + Vector3(0.0, 1.45, 0.0), w)


func get_state() -> Dictionary:
	return {
		"sequence_id": String(_sequence.get("id", "")),
		"playing": _playing,
		"loop": _loop,
		"speed": _speed,
		"time": _seq_time,
		"duration_s": _seq_duration,
		"active_blends": _blends.keys(),
		"look_ats": _look_ats.keys(),
		"active_motions": _motions.keys(),
	}
