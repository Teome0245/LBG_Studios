class_name SpringBoneSolver
extends RefCounted
## Solveur de physique secondaire CPU léger (ressort amorti 2D) pour Avatar Studio 3D v2.
## Anime mèches de cheveux, rubans et pans de vêtements sans dépendance shader (compatible gl_compatibility & headless).

const SECONDARY_KEYWORDS: Array[String] = [
	"hair", "ponytail", "bang", "ribbon", "skirt", "coat",
	"cape", "tail", "ear", "tie", "scarf", "sleeve", "cloth",
	"breast", "bust", "glute", "butt",
	"genital", "pelvic", "pelvis_soft", "soft", "scrotum", "labia", "phallus",
]
const EXCLUDED_KEYWORDS: Array[String] = [
	"head", "neck", "spine", "chest", "hips", "pelvis", "shoulder",
	"arm", "hand", "finger", "thumb", "leg", "foot", "toe", "eye", "jaw",
	"pelvic_floor", "anal_sphincter", "stomach_viscera", "throat_bolus",
]

var _configs: Dictionary = {} # actor_id -> {enabled, stiffness, damping, wind, gravity_y, max_angle_deg}
var _actor_bones: Dictionary = {} # actor_id -> Array[int]
var _actor_skeleton_ids: Dictionary = {} # actor_id -> int (Skeleton3D instance_id)
var _bone_states: Dictionary = {} # actor_id -> Dictionary(bone_idx -> {ang_x, ang_z, vel_x, vel_z, rest_q})
var _last_root_pos: Dictionary = {} # actor_id -> Vector3
var _last_stats: Dictionary = {"bones_updated": 0, "max_deflection_rad": 0.0, "stable": true}


func configure_actor(
	actor_id: String,
	enabled: bool = true,
	stiffness: float = 18.0,
	damping: float = 6.5,
	wind: Vector3 = Vector3.ZERO,
	gravity_y: float = -9.81,
	max_angle_deg: float = 35.0
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var cfg: Dictionary = {
		"enabled": enabled,
		"stiffness": clampf(stiffness, 2.0, 80.0),
		"damping": clampf(damping, 0.5, 30.0),
		"wind": wind,
		"gravity_y": clampf(gravity_y, -25.0, 5.0),
		"max_angle_deg": clampf(max_angle_deg, 5.0, 60.0),
	}
	_configs[aid] = cfg
	return {
		"ok": true,
		"actor_id": aid,
		"enabled": enabled,
		"stiffness": cfg["stiffness"],
		"damping": cfg["damping"],
		"max_angle_deg": cfg["max_angle_deg"],
	}


func _get_config(actor_id: String) -> Dictionary:
	if _configs.has(actor_id):
		return _configs[actor_id]
	return {
		"enabled": true,
		"stiffness": 18.0,
		"damping": 6.5,
		"wind": Vector3(0.4, 0.0, 0.15),
		"gravity_y": -9.81,
		"max_angle_deg": 35.0,
	}


func discover_secondary_bones(skeleton: Skeleton3D, exclude_indices: Array[int] = []) -> Array[int]:
	var found: Array[int] = []
	if skeleton == null:
		return found
	var count: int = skeleton.get_bone_count()
	for i in range(count):
		if exclude_indices.has(i):
			continue
		var low: String = skeleton.get_bone_name(i).to_lower()
		var blocked: bool = false
		for ex_kw in EXCLUDED_KEYWORDS:
			if low.contains(ex_kw):
				blocked = true
				break
		if blocked:
			continue
		for kw in SECONDARY_KEYWORDS:
			if low.contains(kw):
				found.append(i)
				break
	return found


func reset_actor(actor_id: String) -> void:
	var aid: String = actor_id.strip_edges()
	_actor_bones.erase(aid)
	_bone_states.erase(aid)
	_actor_skeleton_ids.erase(aid)
	_last_root_pos.erase(aid)


func register_actor_bones(actor_id: String, skeleton: Skeleton3D, bone_indices: Array[int]) -> int:
	_actor_bones[actor_id] = bone_indices.duplicate()
	var bstates: Dictionary = {}
	for idx in bone_indices:
		var rq: Quaternion = skeleton.get_bone_rest(idx).basis.get_rotation_quaternion() if skeleton != null else Quaternion.IDENTITY
		bstates[idx] = {
			"ang_x": 0.0,
			"ang_z": 0.0,
			"vel_x": 0.0,
			"vel_z": 0.0,
			"rest_q": rq,
		}
	_bone_states[actor_id] = bstates
	return bone_indices.size()


func step_actor(actor_id: String, h: VrmRuntimeLoader.AvatarHandle, delta: float, time_s: float = 0.0) -> Dictionary:
	if h == null or h.skeleton == null:
		return {"bones_updated": 0, "max_deflection_rad": 0.0, "stable": true}
	var cfg: Dictionary = _get_config(actor_id)
	if not bool(cfg.get("enabled", true)):
		return {"bones_updated": 0, "max_deflection_rad": 0.0, "stable": true}

	var skel_id: int = h.skeleton.get_instance_id()
	if int(_actor_skeleton_ids.get(actor_id, 0)) != skel_id:
		reset_actor(actor_id)
		_actor_skeleton_ids[actor_id] = skel_id

	if not _actor_bones.has(actor_id):
		var excl: Array[int] = []
		for k in h.bones.keys():
			excl.append(int(h.bones[k]))
		var auto_bones: Array[int] = discover_secondary_bones(h.skeleton, excl)
		register_actor_bones(actor_id, h.skeleton, auto_bones)

	var bone_indices: Array = _actor_bones[actor_id]
	if bone_indices.is_empty():
		return {"bones_updated": 0, "max_deflection_rad": 0.0, "stable": true}

	var dt: float = clampf(delta, 0.0, 0.05)
	if dt <= 0.0001:
		return {"bones_updated": 0, "max_deflection_rad": 0.0, "stable": true}

	var root_pos: Vector3 = h.root.global_position if h.root != null else Vector3.ZERO
	var prev_pos: Vector3 = _last_root_pos.get(actor_id, root_pos)
	var root_vel: Vector3 = (root_pos - prev_pos) / dt
	_last_root_pos[actor_id] = root_pos

	var stiff: float = float(cfg["stiffness"])
	var damp: float = float(cfg["damping"])
	var wind: Vector3 = cfg["wind"]
	var grav_bias: float = clampf((-float(cfg["gravity_y"]) - 9.81) * 0.02, -0.25, 0.25)
	var max_rad: float = deg_to_rad(float(cfg["max_angle_deg"]))

	var bstates: Dictionary = _bone_states[actor_id]
	var max_defl: float = 0.0
	var stable: bool = true
	var updated: int = 0

	for raw_idx in bone_indices:
		var idx: int = int(raw_idx)
		var st: Dictionary = bstates.get(idx, {
			"ang_x": 0.0, "ang_z": 0.0, "vel_x": 0.0, "vel_z": 0.0,
			"rest_q": h.rest_rotations.get(idx, Quaternion.IDENTITY),
		})
		var ax: float = float(st["ang_x"])
		var az: float = float(st["ang_z"])
		var vx: float = float(st["vel_x"])
		var vz: float = float(st["vel_z"])

		var gust: float = 0.65 + 0.35 * sin(time_s * 2.4 + float(idx) * 0.7)
		var ext_x: float = clampf((wind.z * gust - root_vel.z * 0.8) * 0.14 + grav_bias, -1.5, 1.5)
		var ext_z: float = clampf((-wind.x * gust + root_vel.x * 0.8) * 0.14, -1.5, 1.5)

		# Sous-pas semi-implicite d'Euler (2 sous-pas pour stabilité stricte)
		var sub_dt: float = dt * 0.5
		for _s in range(2):
			var acc_x: float = -stiff * ax - damp * vx + ext_x * stiff * 0.25
			var acc_z: float = -stiff * az - damp * vz + ext_z * stiff * 0.25
			vx = clampf(vx + acc_x * sub_dt, -20.0, 20.0)
			vz = clampf(vz + acc_z * sub_dt, -20.0, 20.0)
			ax = clampf(ax + vx * sub_dt, -max_rad, max_rad)
			az = clampf(az + vz * sub_dt, -max_rad, max_rad)

		if is_nan(ax) or is_nan(az) or is_inf(ax) or is_inf(az):
			ax = 0.0
			az = 0.0
			vx = 0.0
			vz = 0.0
			stable = false

		st["ang_x"] = ax
		st["ang_z"] = az
		st["vel_x"] = vx
		st["vel_z"] = vz
		bstates[idx] = st

		var rest_q: Quaternion = st["rest_q"]
		var delta_q: Quaternion = Quaternion.from_euler(Vector3(ax, 0.0, az))
		h.skeleton.set_bone_pose_rotation(idx, (rest_q * delta_q).normalized())
		max_defl = maxf(max_defl, maxf(absf(ax), absf(az)))
		updated += 1

	_bone_states[actor_id] = bstates
	_last_stats = {"bones_updated": updated, "max_deflection_rad": max_defl, "stable": stable}
	return _last_stats


func step_all(actors_map: Dictionary, delta: float, time_s: float = 0.0) -> void:
	var total_updated: int = 0
	var max_defl: float = 0.0
	var all_stable: bool = true
	for k in actors_map.keys():
		var aid: String = String(k)
		var h_var: Variant = actors_map[aid]
		if h_var is VrmRuntimeLoader.AvatarHandle:
			var r: Dictionary = step_actor(aid, h_var as VrmRuntimeLoader.AvatarHandle, delta, time_s)
			total_updated += int(r.get("bones_updated", 0))
			max_defl = maxf(max_defl, float(r.get("max_deflection_rad", 0.0)))
			if not bool(r.get("stable", true)):
				all_stable = false
	_last_stats = {
		"bones_updated": total_updated,
		"max_deflection_rad": snappedf(max_defl, 0.0001),
		"stable": all_stable,
	}


func get_state() -> Dictionary:
	return {
		"actors_configured": _configs.keys(),
		"actors_tracked": _actor_bones.keys(),
		"last_stats": _last_stats,
	}
