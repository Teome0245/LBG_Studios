class_name VrmaBvhImporter
extends RefCounted
## Importateur runtime d'animations .bvh et .vrma pour Avatar Studio 3D v2 (Godot 4.6).
## Convertit les pistes vers les noms d'os canoniques de VrmRuntimeLoader.

const BVH_TO_CANONICAL: Dictionary = {
	"hips": "hips",
	"j_bip_c_hips": "hips",
	"mixamorig:hips": "hips",
	"mixamorig_hips": "hips",
	"spine": "spine",
	"j_bip_c_spine": "spine",
	"mixamorig:spine": "spine",
	"mixamorig_spine": "spine",
	"spine1": "chest",
	"chest": "chest",
	"j_bip_c_chest": "chest",
	"mixamorig:spine1": "chest",
	"mixamorig_spine1": "chest",
	"spine2": "upperChest",
	"upperchest": "upperChest",
	"j_bip_c_upperchest": "upperChest",
	"mixamorig:spine2": "upperChest",
	"mixamorig_spine2": "upperChest",
	"neck": "neck",
	"j_bip_c_neck": "neck",
	"mixamorig:neck": "neck",
	"mixamorig_neck": "neck",
	"head": "head",
	"j_bip_c_head": "head",
	"mixamorig:head": "head",
	"mixamorig_head": "head",
	"leftshoulder": "leftShoulder",
	"j_bip_l_shoulder": "leftShoulder",
	"mixamorig:leftshoulder": "leftShoulder",
	"leftarm": "leftUpperArm",
	"leftupperarm": "leftUpperArm",
	"j_bip_l_upperarm": "leftUpperArm",
	"mixamorig:leftarm": "leftUpperArm",
	"leftforearm": "leftLowerArm",
	"leftlowerarm": "leftLowerArm",
	"j_bip_l_lowerarm": "leftLowerArm",
	"mixamorig:leftforearm": "leftLowerArm",
	"lefthand": "leftHand",
	"j_bip_l_hand": "leftHand",
	"mixamorig:lefthand": "leftHand",
	"rightshoulder": "rightShoulder",
	"j_bip_r_shoulder": "rightShoulder",
	"mixamorig:rightshoulder": "rightShoulder",
	"rightarm": "rightUpperArm",
	"rightupperarm": "rightUpperArm",
	"j_bip_r_upperarm": "rightUpperArm",
	"mixamorig:rightarm": "rightUpperArm",
	"rightforearm": "rightLowerArm",
	"rightlowerarm": "rightLowerArm",
	"j_bip_r_lowerarm": "rightLowerArm",
	"mixamorig:rightforearm": "rightLowerArm",
	"righthand": "rightHand",
	"j_bip_r_hand": "rightHand",
	"mixamorig:righthand": "rightHand",
	"leftupleg": "leftUpperLeg",
	"leftupperleg": "leftUpperLeg",
	"j_bip_l_upperleg": "leftUpperLeg",
	"mixamorig:leftupleg": "leftUpperLeg",
	"leftleg": "leftLowerLeg",
	"leftlowerleg": "leftLowerLeg",
	"j_bip_l_lowerleg": "leftLowerLeg",
	"mixamorig:leftleg": "leftLowerLeg",
	"leftfoot": "leftFoot",
	"j_bip_l_foot": "leftFoot",
	"mixamorig:leftfoot": "leftFoot",
	"lefttoebase": "leftToes",
	"lefttoes": "leftToes",
	"j_bip_l_toebase": "leftToes",
	"rightupleg": "rightUpperLeg",
	"rightupperleg": "rightUpperLeg",
	"j_bip_r_upperleg": "rightUpperLeg",
	"mixamorig:rightupleg": "rightUpperLeg",
	"rightleg": "rightLowerLeg",
	"rightlowerleg": "rightLowerLeg",
	"j_bip_r_lowerleg": "rightLowerLeg",
	"mixamorig:rightleg": "rightLowerLeg",
	"rightfoot": "rightFoot",
	"j_bip_r_foot": "rightFoot",
	"mixamorig:rightfoot": "rightFoot",
	"righttoebase": "rightToes",
	"righttoes": "rightToes",
	"j_bip_r_toebase": "rightToes",
}


static func _map_bone_name(raw_name: String) -> String:
	var key: String = raw_name.strip_edges().to_lower()
	if BVH_TO_CANONICAL.has(key):
		return String(BVH_TO_CANONICAL[key])
	return ""


static func parse_bvh_text(bvh_text: String, motion_id: String = "bvh_clip") -> Dictionary:
	var text: String = bvh_text.replace("\r\n", "\n")
	if text.strip_edges() == "":
		return {"ok": false, "error": "Contenu BVH vide"}

	var lines: PackedStringArray = text.split("\n")
	var joint_stack: Array[String] = []
	var channels_meta: Array[Dictionary] = [] # {canonical: String, ch: String, is_root: bool}
	var current_joint: String = ""
	var in_motion: bool = false
	var frame_time: float = 1.0 / 30.0
	var declared_frames: int = 0
	var frame_lines: Array[PackedStringArray] = []

	for raw_line in lines:
		var line: String = raw_line.strip_edges()
		if line == "":
			continue
		var upper: String = line.to_upper()
		if upper == "MOTION":
			in_motion = true
			continue
		if not in_motion:
			var parts: PackedStringArray = line.split(" ", false)
			if parts.is_empty():
				continue
			var kw: String = parts[0].to_upper()
			if kw == "ROOT" or kw == "JOINT":
				current_joint = parts[1] if parts.size() >= 2 else ""
				joint_stack.append(current_joint)
			elif kw == "END":
				joint_stack.append("")
			elif kw == "}":
				if not joint_stack.is_empty():
					joint_stack.pop_back()
				current_joint = joint_stack[joint_stack.size() - 1] if not joint_stack.is_empty() else ""
			elif kw == "CHANNELS" and parts.size() >= 2:
				var count: int = int(parts[1])
				var mapped: String = _map_bone_name(current_joint)
				for idx in range(2, mini(parts.size(), 2 + count)):
					channels_meta.append({
						"canonical": mapped,
						"ch": parts[idx].to_lower(),
						"is_root": (mapped == "hips"),
					})
		else:
			if upper.begins_with("FRAMES:"):
				declared_frames = int(line.substr(7).strip_edges())
			elif upper.begins_with("FRAME TIME:"):
				frame_time = maxf(0.001, float(line.substr(11).strip_edges()))
			else:
				var nums: PackedStringArray = line.split(" ", false)
				if not nums.is_empty():
					frame_lines.append(nums)

	if frame_lines.is_empty():
		return {"ok": false, "error": "Aucune frame MOTION trouvée dans le BVH"}

	var tracks: Dictionary = {}
	var root_positions: Array[Vector3] = []
	for f_idx in range(frame_lines.size()):
		var vals: PackedStringArray = frame_lines[f_idx]
		var per_bone_q: Dictionary = {}
		var root_pos: Vector3 = Vector3.ZERO
		var limit: int = mini(vals.size(), channels_meta.size())
		for c_idx in range(limit):
			var meta: Dictionary = channels_meta[c_idx]
			var v: float = float(vals[c_idx])
			var ch: String = String(meta["ch"])
			var canonical: String = String(meta["canonical"])
			if bool(meta["is_root"]):
				if ch == "xposition":
					root_pos.x = v * 0.01
				elif ch == "yposition":
					root_pos.y = v * 0.01
				elif ch == "zposition":
					root_pos.z = v * 0.01
			if canonical == "":
				continue
			var axis_q: Quaternion = Quaternion.IDENTITY
			if ch == "xrotation":
				axis_q = Quaternion(Vector3.RIGHT, deg_to_rad(v))
			elif ch == "yrotation":
				axis_q = Quaternion(Vector3.UP, deg_to_rad(v))
			elif ch == "zrotation":
				axis_q = Quaternion(Vector3.BACK, deg_to_rad(v))
			else:
				continue
			var prev_q: Quaternion = per_bone_q.get(canonical, Quaternion.IDENTITY)
			per_bone_q[canonical] = (prev_q * axis_q).normalized()

		root_positions.append(root_pos)
		for b_key in per_bone_q.keys():
			var bname: String = String(b_key)
			if not tracks.has(bname):
				var empty_arr: Array[Quaternion] = []
				tracks[bname] = empty_arr
			var arr: Array[Quaternion] = tracks[bname]
			arr.append(per_bone_q[bname])

	var frame_count: int = frame_lines.size()
	var duration_s: float = maxf(frame_time, float(maxi(0, frame_count - 1)) * frame_time)
	return {
		"ok": true,
		"id": motion_id if motion_id != "" else "bvh_clip",
		"format": "bvh",
		"declared_frames": declared_frames,
		"frame_time": frame_time,
		"frame_count": frame_count,
		"duration_s": duration_s,
		"tracks": tracks,
		"root_positions": root_positions,
	}


static func load_bvh_file(path: String, motion_id: String = "") -> Dictionary:
	if not FileAccess.file_exists(path):
		return {"ok": false, "error": "Fichier BVH introuvable: " + path}
	var txt: String = FileAccess.get_file_as_string(path)
	var mid: String = motion_id.strip_edges()
	if mid == "":
		mid = path.get_file().get_basename()
	return parse_bvh_text(txt, mid)


static func load_vrma_file(path: String, motion_id: String = "") -> Dictionary:
	if not FileAccess.file_exists(path):
		return {"ok": false, "error": "Fichier VRMA introuvable: " + path}
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err: int = doc.append_from_file(path, state)
	if err != OK:
		return {"ok": false, "error": "Échec chargement GLTF/VRMA (err=%d)" % err}
	var root: Node = doc.generate_scene(state)
	if root == null:
		return {"ok": false, "error": "Scène VRMA nulle"}

	var anim_players: Array[Node] = root.find_children("*", "AnimationPlayer", true, false)
	var anim: Animation = null
	for node in anim_players:
		var ap: AnimationPlayer = node as AnimationPlayer
		if ap != null:
			var anim_list: PackedStringArray = ap.get_animation_list()
			if not anim_list.is_empty():
				anim = ap.get_animation(anim_list[0])
				break

	if anim == null:
		root.queue_free()
		return {"ok": false, "error": "Aucune piste d'animation trouvée dans le fichier VRMA"}

	var frame_time: float = 1.0 / 30.0
	var duration_s: float = maxf(frame_time, anim.length)
	var frame_count: int = maxi(2, int(ceil(duration_s / frame_time)) + 1)
	var tracks: Dictionary = {}
	for t_idx in range(anim.get_track_count()):
		if anim.track_get_type(t_idx) != Animation.TYPE_ROTATION_3D:
			continue
		var node_path: String = String(anim.track_get_path(t_idx))
		var bone_raw: String = node_path.get_slice(":", 1) if node_path.contains(":") else node_path.get_file()
		var canonical: String = _map_bone_name(bone_raw)
		if canonical == "":
			continue
		var samples: Array[Quaternion] = []
		for f_idx in range(frame_count):
			var ts: float = minf(duration_s, float(f_idx) * frame_time)
			samples.append(anim.rotation_track_interpolate(t_idx, ts).normalized())
		tracks[canonical] = samples

	root.queue_free()
	var mid: String = motion_id.strip_edges()
	if mid == "":
		mid = path.get_file().get_basename()
	return {
		"ok": true,
		"id": mid,
		"format": "vrma",
		"frame_time": frame_time,
		"frame_count": frame_count,
		"duration_s": duration_s,
		"tracks": tracks,
		"root_positions": [],
	}


static func sample_motion(motion: Dictionary, t: float, loop: bool = true) -> Dictionary:
	if not bool(motion.get("ok", false)):
		return {}
	var frame_count: int = int(motion.get("frame_count", 0))
	if frame_count <= 0:
		return {}
	var frame_time: float = maxf(0.001, float(motion.get("frame_time", 1.0 / 30.0)))
	var duration_s: float = maxf(frame_time, float(motion.get("duration_s", frame_time)))
	var t_eval: float = fmod(maxf(0.0, t), duration_s) if loop else clampf(t, 0.0, duration_s)
	var f_float: float = t_eval / frame_time
	var f0: int = clampi(int(floor(f_float)), 0, frame_count - 1)
	var f1: int = (f0 + 1) % frame_count if loop else mini(f0 + 1, frame_count - 1)
	var frac: float = clampf(f_float - float(f0), 0.0, 1.0)

	var out: Dictionary = {}
	var tracks_raw: Variant = motion.get("tracks", {})
	if not (tracks_raw is Dictionary):
		return out
	var tracks: Dictionary = tracks_raw
	for k in tracks.keys():
		var canonical: String = String(k)
		var arr_raw: Variant = tracks[canonical]
		if not (arr_raw is Array):
			continue
		var arr: Array = arr_raw
		if arr.is_empty():
			continue
		var q0: Quaternion = arr[mini(f0, arr.size() - 1)]
		var q1: Quaternion = arr[mini(f1, arr.size() - 1)]
		out[canonical] = q0.slerp(q1, frac).normalized()
	return out


static func apply_motion_to_handle(h: VrmRuntimeLoader.AvatarHandle, motion: Dictionary, t: float, loop: bool = true) -> void:
	if h == null or h.skeleton == null:
		return
	var sampled: Dictionary = sample_motion(motion, t, loop)
	for k in sampled.keys():
		var canonical: String = String(k)
		if not h.bones.has(canonical):
			continue
		var idx: int = int(h.bones[canonical])
		var rest_q: Quaternion = h.rest_rotations.get(idx, Quaternion.IDENTITY)
		var delta_q: Quaternion = sampled[canonical]
		h.skeleton.set_bone_pose_rotation(idx, (rest_q * delta_q).normalized())
