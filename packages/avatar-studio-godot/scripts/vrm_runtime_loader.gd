class_name VrmRuntimeLoader
extends RefCounted
## Charge dynamiquement un avatar .vrm / .glb via GLTFDocument (fichier local ou buffer HTTP),
## mappe automatiquement les os VRM 0.x (J_Bip_*) et VRM 1.0 / Mixamo, attache le micro 3D
## et expose les expressions faciales (lip-sync) et les paramètres CAS (morpho & teintes).

class AvatarHandle:
	var root: Node3D
	var model_node: Node3D
	var skeleton: Skeleton3D
	var bones: Dictionary = {} # canonical_name -> bone_idx
	var rest_rotations: Dictionary = {} # bone_idx -> Quaternion
	var rest_hips_pos: Vector3 = Vector3.ZERO
	var rest_ankle_y_l: float = 0.078
	var rest_ankle_y_r: float = 0.078
	var rest_foot_basis_l: Basis = Basis.IDENTITY
	var rest_foot_basis_r: Basis = Basis.IDENTITY
	var face_meshes: Array[MeshInstance3D] = []
	var morph_meshes: Array[MeshInstance3D] = []
	var hair_materials: Array[StandardMaterial3D] = []
	var body_materials: Array[StandardMaterial3D] = []
	var skin_materials: Array[StandardMaterial3D] = []
	var skin_surface_targets: Array[Dictionary] = []
	var mic_node: Node3D = null
	var filename: String = ""
	var is_vrm0_flipped: bool = false

	func set_mic_visible(vis: bool) -> void:
		if mic_node != null:
			mic_node.visible = vis

	func set_height_scale(s: float) -> void:
		if model_node != null:
			var sc := clampf(s, 0.80, 1.25)
			model_node.scale = Vector3(sc, sc, sc)

	func set_head_scale(s: float) -> void:
		if skeleton == null or not bones.has("head"):
			return
		var sc := clampf(s, 0.72, 1.25)
		skeleton.set_bone_pose_scale(bones["head"], Vector3(sc, sc, sc))

	func set_hair_tint(col: Color, brightness: float = 1.0) -> void:
		var b := clampf(brightness, 0.25, 1.80)
		var out := Color(clampf(col.r * b, 0.0, 2.0), clampf(col.g * b, 0.0, 2.0), clampf(col.b * b, 0.0, 2.0), col.a)
		for mat in hair_materials:
			mat.albedo_color = out

	func set_outfit_tint(col: Color, brightness: float = 1.0) -> void:
		var b := clampf(brightness, 0.25, 1.80)
		var out := Color(clampf(col.r * b, 0.0, 2.0), clampf(col.g * b, 0.0, 2.0), clampf(col.b * b, 0.0, 2.0), col.a)
		for mat in body_materials:
			mat.albedo_color = out

	func set_expression(aa: float, oh: float, ih: float, blink: float, happy: float, relaxed: float) -> void:
		for mi in face_meshes:
			if not (mi.mesh is ArrayMesh):
				continue
			_set_bs(mi, ["Fcl_MTH_A", "aa", "A", "vrc.v_aa"], aa)
			_set_bs(mi, ["Fcl_MTH_O", "oh", "O", "vrc.v_oh"], oh)
			_set_bs(mi, ["Fcl_MTH_I", "ih", "I", "vrc.v_ih"], ih)
			_set_bs(mi, ["Fcl_EYE_Close", "blink", "Blink"], blink)
			_set_bs(mi, ["Fcl_ALL_Joy", "happy", "Joy"], happy)
			_set_bs(mi, ["Fcl_ALL_Fun", "relaxed", "Fun"], relaxed)

	func _set_bs(mi: MeshInstance3D, candidates: Array[String], value: float) -> void:
		var clamped := clampf(value, 0.0, 1.0)
		for cand in candidates:
			var idx := mi.find_blend_shape_by_name(cand)
			if idx >= 0:
				mi.set_blend_shape_value(idx, clamped)
				return

const BONE_ALIASES := {
	"hips": ["J_Bip_C_Hips", "Hips", "hips", "mixamorig:Hips", "mixamorig_Hips"],
	"spine": ["J_Bip_C_Spine", "Spine", "spine", "mixamorig:Spine", "mixamorig_Spine"],
	"chest": ["J_Bip_C_Chest", "Chest", "chest", "Spine1", "mixamorig:Spine1", "mixamorig_Spine1"],
	"upperChest": ["J_Bip_C_UpperChest", "UpperChest", "upperChest", "Spine2", "mixamorig:Spine2", "mixamorig_Spine2"],
	"neck": ["J_Bip_C_Neck", "Neck", "neck", "mixamorig:Neck", "mixamorig_Neck"],
	"head": ["J_Bip_C_Head", "Head", "head", "mixamorig:Head", "mixamorig_Head"],
	"leftShoulder": ["J_Bip_L_Shoulder", "LeftShoulder", "leftShoulder", "mixamorig:LeftShoulder", "mixamorig_LeftShoulder"],
	"leftUpperArm": ["J_Bip_L_UpperArm", "LeftUpperArm", "leftUpperArm", "LeftArm", "mixamorig:LeftArm", "mixamorig_LeftArm"],
	"leftLowerArm": ["J_Bip_L_LowerArm", "LeftLowerArm", "leftLowerArm", "LeftForeArm", "mixamorig:LeftForeArm", "mixamorig_LeftForeArm"],
	"leftHand": ["J_Bip_L_Hand", "LeftHand", "leftHand", "mixamorig:LeftHand", "mixamorig_LeftHand"],
	"rightShoulder": ["J_Bip_R_Shoulder", "RightShoulder", "rightShoulder", "mixamorig:RightShoulder", "mixamorig_RightShoulder"],
	"rightUpperArm": ["J_Bip_R_UpperArm", "RightUpperArm", "rightUpperArm", "RightArm", "mixamorig:RightArm", "mixamorig_RightArm"],
	"rightLowerArm": ["J_Bip_R_LowerArm", "RightLowerArm", "rightLowerArm", "RightForeArm", "mixamorig:RightForeArm", "mixamorig_RightForeArm"],
	"rightHand": ["J_Bip_R_Hand", "RightHand", "rightHand", "mixamorig:RightHand", "mixamorig_RightHand"],
	"leftUpperLeg": ["J_Bip_L_UpperLeg", "LeftUpperLeg", "leftUpperLeg", "LeftUpLeg", "mixamorig:LeftUpLeg", "mixamorig_LeftUpLeg"],
	"leftLowerLeg": ["J_Bip_L_LowerLeg", "LeftLowerLeg", "leftLowerLeg", "LeftLeg", "mixamorig:LeftLeg", "mixamorig_LeftLeg"],
	"leftFoot": ["J_Bip_L_Foot", "LeftFoot", "leftFoot", "mixamorig:LeftFoot", "mixamorig_LeftFoot"],
	"leftToes": ["J_Bip_L_ToeBase", "LeftToes", "leftToes", "LeftToeBase", "mixamorig:LeftToeBase", "mixamorig_LeftToeBase"],
	"rightUpperLeg": ["J_Bip_R_UpperLeg", "RightUpperLeg", "rightUpperLeg", "RightUpLeg", "mixamorig:RightUpLeg", "mixamorig_RightUpLeg"],
	"rightLowerLeg": ["J_Bip_R_LowerLeg", "RightLowerLeg", "rightLowerLeg", "RightLeg", "mixamorig:RightLeg", "mixamorig_RightLeg"],
	"rightFoot": ["J_Bip_R_Foot", "RightFoot", "rightFoot", "mixamorig:RightFoot", "mixamorig_RightFoot"],
	"rightToes": ["J_Bip_R_ToeBase", "RightToes", "rightToes", "RightToeBase", "mixamorig:RightToeBase", "mixamorig_RightToeBase"],
}

static func load_from_file(path: String) -> AvatarHandle:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_file(path, state)
	if err != OK:
		push_error("[VrmRuntimeLoader] Échec chargement fichier %s (err=%d)" % [path, err])
		return null
	return _build_handle(doc.generate_scene(state), path.get_file())

static func load_from_bytes(bytes: PackedByteArray, filename: String) -> AvatarHandle:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_buffer(bytes, "", state)
	if err != OK:
		push_error("[VrmRuntimeLoader] Échec chargement buffer %s (err=%d)" % [filename, err])
		return null
	return _build_handle(doc.generate_scene(state), filename)

static func _build_handle(scene_root: Node, filename: String) -> AvatarHandle:
	if scene_root == null:
		return null
	var h := AvatarHandle.new()
	h.filename = filename
	h.root = Node3D.new()
	h.root.name = "AvatarRoot_" + filename.get_basename()
	h.model_node = scene_root as Node3D
	if h.model_node == null:
		h.model_node = Node3D.new()
		h.model_node.add_child(scene_root)
	h.root.add_child(h.model_node)

	# Trouver le Skeleton3D
	for c in h.model_node.find_children("*", "Skeleton3D", true, false):
		h.skeleton = c as Skeleton3D
		break

	if h.skeleton != null:
		for key in BONE_ALIASES.keys():
			for alias in BONE_ALIASES[key]:
				var idx := h.skeleton.find_bone(alias)
				if idx >= 0:
					h.bones[key] = idx
					break
		# Fallback insensible à la casse & séparateurs (:, _, .)
		for key in BONE_ALIASES.keys():
			if h.bones.has(key):
				continue
			var key_low := String(key).to_lower()
			for i in range(h.skeleton.get_bone_count()):
				var bn_low := h.skeleton.get_bone_name(i).to_lower().replace(":", "").replace("_", "").replace(".", "")
				if bn_low.ends_with(key_low):
					h.bones[key] = i
					break

		# Orientation auto VRM 0.x (-Z) vs VRM 1.0 (+Z) :
		# 1) Si les orteils pointent vers -Z -> flip 180°
		# 2) Sinon si le bras gauche est à X < bras droit (convention VRM 0.x regardant -Z) -> flip 180°
		var needs_flip := false
		if h.bones.has("leftFoot") and h.bones.has("leftToes"):
			var f_pos := h.skeleton.get_bone_global_rest(h.bones["leftFoot"]).origin
			var t_pos := h.skeleton.get_bone_global_rest(h.bones["leftToes"]).origin
			if t_pos.z < f_pos.z:
				needs_flip = true
		elif h.bones.has("leftUpperArm") and h.bones.has("rightUpperArm"):
			var la_x := h.skeleton.get_bone_global_rest(h.bones["leftUpperArm"]).origin.x
			var ra_x := h.skeleton.get_bone_global_rest(h.bones["rightUpperArm"]).origin.x
			if la_x < ra_x:
				needs_flip = true
		if needs_flip:
			h.model_node.rotation_degrees.y = 180.0
			h.is_vrm0_flipped = true

		# Capturer les rotations/positions rest pour les poses et l'IK 2-bones
		for i in range(h.skeleton.get_bone_count()):
			h.rest_rotations[i] = h.skeleton.get_bone_rest(i).basis.get_rotation_quaternion()
		if h.bones.has("hips"):
			h.rest_hips_pos = h.skeleton.get_bone_rest(h.bones["hips"]).origin
		if h.bones.has("leftFoot"):
			var lf := h.skeleton.get_bone_global_rest(h.bones["leftFoot"])
			h.rest_ankle_y_l = maxf(0.04, lf.origin.y)
			h.rest_foot_basis_l = lf.basis.orthonormalized()
		if h.bones.has("rightFoot"):
			var rf := h.skeleton.get_bone_global_rest(h.bones["rightFoot"])
			h.rest_ankle_y_r = maxf(0.04, rf.origin.y)
			h.rest_foot_basis_r = rf.basis.orthonormalized()

		# Attacher le micro 3D cyber sur la main droite
		if h.bones.has("rightHand"):
			h.mic_node = _attach_cyber_mic(h.skeleton, h.skeleton.get_bone_name(h.bones["rightHand"]))

	# Collecter les meshes blendshapes + matériaux éditables CAS + activer les ombres PBR
	for m in h.model_node.find_children("*", "MeshInstance3D", true, false):
		var mi := m as MeshInstance3D
		if mi.get_parent() != null and mi.get_parent().name == "CyberMic3D":
			continue
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		if mi.mesh is ArrayMesh and (mi.mesh as ArrayMesh).get_blend_shape_count() > 0:
			h.face_meshes.append(mi)
			h.morph_meshes.append(mi)
		var m_low := mi.name.to_lower()
		if mi.mesh != null:
			for surf in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(surf)
				if mat is StandardMaterial3D:
					var dup := mat.duplicate() as StandardMaterial3D
					var mat_low := dup.resource_name.to_lower()
					if mat_low.contains("eyewhite"):
						dup.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
						dup.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
						dup.render_priority = 0
					elif mat_low.contains("eyeiris") or mat_low.contains("eyehighlight") or mat_low.contains("eyeextra"):
						dup.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
						dup.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
						dup.cull_mode = BaseMaterial3D.CULL_DISABLED
						dup.render_priority = 3 if mat_low.contains("highlight") else 2
					elif mat_low.contains("eyelash") or mat_low.contains("eyeline") or mat_low.contains("brow"):
						dup.cull_mode = BaseMaterial3D.CULL_DISABLED
						dup.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
						dup.render_priority = 4
					elif m_low.contains("hair") or mat_low.contains("hair"):
						dup.cull_mode = BaseMaterial3D.CULL_DISABLED
						if dup.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA:
							dup.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
							dup.alpha_scissor_threshold = 0.35
					mi.set_surface_override_material(surf, dup)
					var is_skin_surf: bool = (
						mat_low.contains("skin")
						or mat_low.contains("body_00")
						or mat_low.contains("m_body")
						or mat_low.contains("femalepbr")
						or mat_low.contains("sukkub")
						or mat_low.contains("anatomy_skin")
						or (
							m_low.contains("body")
							and not mat_low.contains("cloth")
							and not mat_low.contains("suit")
							and not mat_low.contains("hair")
							and not mat_low.contains("eye")
							and not mat_low.contains("shoe")
							and not mat_low.contains("boot")
						)
						or (
							mat_low.contains("face")
							and not mat_low.contains("eye")
							and not mat_low.contains("mouth")
							and not mat_low.contains("brow")
							and not mat_low.contains("lash")
							and not mat_low.contains("line")
						)
					)
					if is_skin_surf:
						h.skin_materials.append(dup)
						h.skin_surface_targets.append({
							"mesh": mi,
							"surface": surf,
							"material": dup,
							"name": dup.resource_name,
						})
					if m_low.contains("hair") or mat_low.contains("hair"):
						h.hair_materials.append(dup)
					elif not m_low.contains("face") and not mat_low.contains("face") and not mat_low.contains("eye"):
						h.body_materials.append(dup)

	return h

static func _attach_cyber_mic(skel: Skeleton3D, hand_bone_name: String) -> Node3D:
	var attach := BoneAttachment3D.new()
	attach.name = "RightHandMicAttachment"
	attach.bone_name = hand_bone_name
	skel.add_child(attach)

	var mic := Node3D.new()
	mic.name = "CyberMic3D"
	mic.position = Vector3(-0.045, 0.025, 0.03)
	mic.rotation_degrees = Vector3(18.0, 15.0, 68.0)
	attach.add_child(mic)

	# Manche graphite métallique
	var handle := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.017
	cyl.bottom_radius = 0.013
	cyl.height = 0.21
	handle.mesh = cyl
	var hmat := StandardMaterial3D.new()
	hmat.albedo_color = Color(0.08, 0.10, 0.14)
	hmat.metallic = 0.85
	hmat.roughness = 0.28
	handle.material_override = hmat
	mic.add_child(handle)

	# Grille sphérique chrome
	var head := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.030
	sph.height = 0.070
	head.mesh = sph
	head.position.y = 0.115
	var gmat := StandardMaterial3D.new()
	gmat.albedo_color = Color(0.28, 0.34, 0.42)
	gmat.metallic = 0.95
	gmat.roughness = 0.16
	head.material_override = gmat
	mic.add_child(head)

	# Anneaux néon cyan & magenta émissifs
	for ring_cfg in [[0.092, Color(0.0, 0.96, 1.0)], [-0.075, Color(1.0, 0.16, 0.55)]]:
		var ring := MeshInstance3D.new()
		var torus := TorusMesh.new()
		torus.inner_radius = 0.015
		torus.outer_radius = 0.022
		ring.mesh = torus
		ring.position.y = ring_cfg[0]
		var rmat := StandardMaterial3D.new()
		rmat.albedo_color = ring_cfg[1]
		rmat.emission_enabled = true
		rmat.emission = ring_cfg[1]
		rmat.emission_energy_multiplier = 2.6
		ring.material_override = rmat
		mic.add_child(ring)

	return mic
