class_name GroundedIKAnimator
extends RefCounted
## Solveur IK 2-bones analytique en espace squelette/monde pour Godot 4.6 :
##  - Verrouille les pointes de pieds au sol (zéro flottement, zéro glissement)
##  - Levée de talons alternée en pivot avant-pied synchronisée sur le tempo exact (95.0 BPM, t0 = 0.316s)
##  - Flexion élastique des genoux + transfert latéral des hanches + bras droit micro + bras gauche naturel.

const AEYSA_BPM := 95.0
const AEYSA_T0 := 0.316

var active_pose: String = "aeysaSinging"
var speed_scale: float = 1.0
var custom_poses: Dictionary = {} # pose_id -> normalized Dictionary (CustomPoseLoader)

func apply(h: VrmRuntimeLoader.AvatarHandle, t: float, audio_rms: float = 0.35, exp_preset: String = "diva") -> void:
	if h == null or h.skeleton == null:
		return
	var skel := h.skeleton
	skel.reset_bone_poses()

	match active_pose:
		"aeysaSinging":
			_apply_aeysa_viking_ik(h, t * speed_scale)
			h.set_mic_visible(true)
		"cyberGroove":
			_apply_cyber_groove_ik(h, t * speed_scale)
			h.set_mic_visible(true)
		"idolPose":
			_apply_idol_pose(h, t * speed_scale)
			h.set_mic_visible(false)
		"walk":
			_apply_walk_cycle(h, t * speed_scale)
			h.set_mic_visible(false)
		"sit":
			_apply_sit_pose(h, t * speed_scale)
			h.set_mic_visible(false)
		_:
			if custom_poses.has(active_pose):
				_apply_custom_pose(h, custom_poses[active_pose], t * speed_scale)
			else:
				_apply_idle(h, t * speed_scale)
				h.set_mic_visible(false)

	_apply_facial_lipsync(h, t, audio_rms, exp_preset)

func _set_bone_euler(h: VrmRuntimeLoader.AvatarHandle, key: String, deg: Vector3) -> void:
	if not h.bones.has(key):
		return
	var idx: int = h.bones[key]
	var rest_q: Quaternion = h.rest_rotations.get(idx, Quaternion.IDENTITY)
	# En VRM 0.x (modèle retourné 180° en Y car regardant -Z), X et Z locaux sont inversés par rapport à VRM 1.0 (+Z).
	var adj := Vector3(-deg.x, deg.y, -deg.z) if h.is_vrm0_flipped else deg
	var delta_q := Quaternion.from_euler(Vector3(deg_to_rad(adj.x), deg_to_rad(adj.y), deg_to_rad(adj.z)))
	h.skeleton.set_bone_pose_rotation(idx, rest_q * delta_q)

func _apply_walk_cycle(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	# Cycle de marche biomécanique piloté par le solveur IK 2-bones :
	# - Genoux toujours fléchis vers l'avant (+Z slot), compatible VRM 0.x & 1.0
	# - Phase d'appui au sol (stance 55%) + phase oscillante en arc (swing 45%)
	# - Bobbing bassin, transfert de poids latéral, contre-rotation épaules/hanches et balancement doux des bras
	var freq := 1.05 # ~1.05 cycle complet / s (foulée ~1.55 m/s)
	var phase_l := fmod(t * freq, 1.0)
	if phase_l < 0.0:
		phase_l += 1.0
	var phase_r := fmod(phase_l + 0.5, 1.0)

	var tau_p := phase_l * TAU
	var s := sin(tau_p)
	var c := cos(tau_p)
	var double_bob := -absf(cos(tau_p)) * 0.036

	# Transfert de poids latéral + léger abaissement du bassin pour permettre la foulée IK sans tendre à bloc
	var sway_x := -s * 0.032
	h.root.position = Vector3(sway_x, -0.032 + double_bob, 0.0)

	# Bassin & colonne en contre-rotation naturelle (hanches vs épaules)
	_set_bone_euler(h, "hips", Vector3(-3.0, -s * 6.5, s * 3.5))
	_set_bone_euler(h, "spine", Vector3(3.5, s * 5.0, -s * 2.8))
	_set_bone_euler(h, "chest", Vector3(2.0, s * 4.5, -s * 1.5))
	_set_bone_euler(h, "neck", Vector3(-1.5, -s * 1.5, 0.0))
	_set_bone_euler(h, "head", Vector3(-1.5 + c * 1.2, -s * 2.0, 0.0))

	# Bras en contre-balancement souple (bras gauche avance quand jambe droite avance)
	var arm_sw := s * 22.0
	_set_bone_euler(h, "leftShoulder", Vector3(0.0, 0.0, -1.5))
	_set_bone_euler(h, "leftUpperArm", Vector3(-arm_sw + 4.0, -5.0, -68.0))
	_set_bone_euler(h, "leftLowerArm", Vector3(4.0, -16.0 - maxf(0.0, -s) * 14.0, 4.0))
	_set_bone_euler(h, "leftHand", Vector3(2.0, -4.0, 2.0))

	_set_bone_euler(h, "rightShoulder", Vector3(0.0, 0.0, 1.5))
	_set_bone_euler(h, "rightUpperArm", Vector3(arm_sw + 4.0, 5.0, 68.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(4.0, 16.0 + maxf(0.0, s) * 14.0, -4.0))
	_set_bone_euler(h, "rightHand", Vector3(2.0, 4.0, -2.0))

	# Calcul des cibles pieds IK dans le repère du slot (stance au sol + swing en arc)
	var half_stance := 0.105
	var stride := 0.56
	var swing_h := 0.115
	var foot_l := _walk_foot_sample(phase_l, stride, swing_h)
	var foot_r := _walk_foot_sample(phase_r, stride, swing_h)

	var skel := h.skeleton
	if not (h.bones.has("leftUpperLeg") and h.bones.has("leftLowerLeg") and h.bones.has("leftFoot")):
		return
	if not (h.bones.has("rightUpperLeg") and h.bones.has("rightLowerLeg") and h.bones.has("rightFoot")):
		return

	var slot_node := h.root.get_parent() as Node3D
	var slot_xform := slot_node.global_transform if slot_node != null else Transform3D.IDENTITY
	var target_world_l := slot_xform * Vector3(half_stance, h.rest_ankle_y_l + foot_l.y, foot_l.x)
	var target_world_r := slot_xform * Vector3(-half_stance, h.rest_ankle_y_r + foot_r.y, foot_r.x)

	var skel_inv := skel.global_transform.affine_inverse()
	var target_skel_l := skel_inv * target_world_l
	var target_skel_r := skel_inv * target_world_r

	var pole_skel_l := (skel_inv.basis * (slot_xform.basis * Vector3(0.12, 0.0, 1.0).normalized())).normalized()
	var pole_skel_r := (skel_inv.basis * (slot_xform.basis * Vector3(-0.12, 0.0, 1.0).normalized())).normalized()

	var heel_sign := -1.0 if h.is_vrm0_flipped else 1.0
	_solve_two_bone_leg(
		skel,
		h.bones["leftUpperLeg"], h.bones["leftLowerLeg"], h.bones["leftFoot"], h.bones.get("leftToes", -1),
		target_skel_l, pole_skel_l, h.rest_foot_basis_l, 0.06, foot_l.z * heel_sign
	)
	_solve_two_bone_leg(
		skel,
		h.bones["rightUpperLeg"], h.bones["rightLowerLeg"], h.bones["rightFoot"], h.bones.get("rightToes", -1),
		target_skel_r, pole_skel_r, h.rest_foot_basis_r, -0.06, foot_r.z * heel_sign
	)

func _walk_foot_sample(phase: float, stride: float, swing_h: float) -> Vector3:
	# Retourne Vector3(z_fwd, lift_y, pitch_rad)
	# 0.00 -> 0.55 : appui au sol (du talon devant +stride/2 vers poussée arrière -stride/2)
	# 0.55 -> 1.00 : balancier aérien en arc lisse vers l'avant
	if phase < 0.55:
		var u := phase / 0.55
		var z_fwd := lerpf(stride * 0.5, -stride * 0.5, u)
		# Attaque talon (pitch négatif léger), plat au milieu, poussée orteils (pitch positif) à la fin
		var pitch := 0.0
		if u < 0.18:
			pitch = lerpf(-0.22, 0.0, u / 0.18)
		elif u > 0.72:
			pitch = lerpf(0.0, 0.34, (u - 0.72) / 0.28)
		var lift := maxf(0.0, (u - 0.78) / 0.22) * 0.025
		return Vector3(z_fwd, lift, pitch)
	else:
		var u := (phase - 0.55) / 0.45
		var smooth := u * u * (3.0 - 2.0 * u)
		var z_fwd := lerpf(-stride * 0.5, stride * 0.5, smooth)
		var lift := sin(u * PI) * swing_h
		var pitch := lerpf(0.30, -0.18, u)
		return Vector3(z_fwd, lift, pitch)

func _apply_custom_pose(h: VrmRuntimeLoader.AvatarHandle, pdef: Dictionary, t: float) -> void:
	var ro: Vector3 = pdef.get("root_offset", Vector3.ZERO)
	h.root.position = ro
	h.set_mic_visible(bool(pdef.get("mic_visible", false)))
	var bones_map: Dictionary = pdef.get("bones", {})
	var osc_freq: float = float(pdef.get("osc_freq", 0.0))
	var osc_bones: Dictionary = pdef.get("osc_bones", {})
	var osc_val: float = sin(t * osc_freq) if osc_freq > 0.001 else 0.0

	var all_keys: Dictionary = {}
	for k in bones_map.keys():
		all_keys[k] = true
	for k in osc_bones.keys():
		all_keys[k] = true

	for bone_key in all_keys.keys():
		var deg := Vector3.ZERO
		if bones_map.has(bone_key):
			var v = bones_map[bone_key]
			if v is Array and v.size() == 3:
				deg += Vector3(float(v[0]), float(v[1]), float(v[2]))
		if osc_freq > 0.001 and osc_bones.has(bone_key):
			var ov = osc_bones[bone_key]
			if ov is Array and ov.size() == 3:
				deg += Vector3(float(ov[0]), float(ov[1]), float(ov[2])) * osc_val
		_set_bone_euler(h, String(bone_key), deg)

	if bool(pdef.get("use_grounded_legs_ik", false)):
		_solve_grounded_legs_ik(h, 0.0, 0.0, float(pdef.get("half_stance", 0.16)))

func _apply_sit_pose(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	# Pose assise naturelle (compatible fauteuil/banc/prop) pilotée par IK 2-bones :
	# bassin abaissé (~0.42m), pieds posés devant à plat, genoux fléchis vers l'avant (+Z),
	# buste légèrement incliné et mains reposées sur les cuisses/accoudoirs.
	var br := sin(t * 1.5)
	h.root.position = Vector3(0.0, -0.40, 0.04)
	_set_bone_euler(h, "hips", Vector3(-6.0, 0.0, 0.0))
	_set_bone_euler(h, "spine", Vector3(4.0 + br * 1.0, 0.0, 0.0))
	_set_bone_euler(h, "chest", Vector3(3.0 + br * 1.2, 0.0, 0.0))
	_set_bone_euler(h, "neck", Vector3(-2.0, 0.0, 0.0))
	_set_bone_euler(h, "head", Vector3(-2.0 + br * 0.8, sin(t * 0.55) * 5.0, sin(t * 0.8) * 2.0))
	_set_bone_euler(h, "leftShoulder", Vector3(2.0, 0.0, -2.0))
	_set_bone_euler(h, "leftUpperArm", Vector3(22.0, -10.0, -60.0))
	_set_bone_euler(h, "leftLowerArm", Vector3(14.0, -34.0, 8.0))
	_set_bone_euler(h, "rightShoulder", Vector3(2.0, 0.0, 2.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(22.0, 10.0, 60.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(14.0, 34.0, -8.0))

	var skel := h.skeleton
	if not (h.bones.has("leftUpperLeg") and h.bones.has("leftLowerLeg") and h.bones.has("leftFoot")):
		return
	if not (h.bones.has("rightUpperLeg") and h.bones.has("rightLowerLeg") and h.bones.has("rightFoot")):
		return
	var slot_node := h.root.get_parent() as Node3D
	var slot_xform := slot_node.global_transform if slot_node != null else Transform3D.IDENTITY
	var target_world_l := slot_xform * Vector3(0.135, h.rest_ankle_y_l, 0.36)
	var target_world_r := slot_xform * Vector3(-0.135, h.rest_ankle_y_r, 0.36)
	var skel_inv := skel.global_transform.affine_inverse()
	var target_skel_l := skel_inv * target_world_l
	var target_skel_r := skel_inv * target_world_r
	var pole_skel_l := (skel_inv.basis * (slot_xform.basis * Vector3(0.18, 0.25, 1.0).normalized())).normalized()
	var pole_skel_r := (skel_inv.basis * (slot_xform.basis * Vector3(-0.18, 0.25, 1.0).normalized())).normalized()
	_solve_two_bone_leg(
		skel,
		h.bones["leftUpperLeg"], h.bones["leftLowerLeg"], h.bones["leftFoot"], h.bones.get("leftToes", -1),
		target_skel_l, pole_skel_l, h.rest_foot_basis_l, 0.12, 0.0
	)
	_solve_two_bone_leg(
		skel,
		h.bones["rightUpperLeg"], h.bones["rightLowerLeg"], h.bones["rightFoot"], h.bones.get("rightToes", -1),
		target_skel_r, pole_skel_r, h.rest_foot_basis_r, -0.12, 0.0
	)

func _apply_idle(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	var br := sin(t * 1.7)
	h.root.position = Vector3(0.0, 0.0, 0.0)
	_set_bone_euler(h, "spine", Vector3(br * 1.2, 0.0, 0.0))
	_set_bone_euler(h, "chest", Vector3(br * 1.5, 0.0, 0.0))
	_set_bone_euler(h, "head", Vector3(-2.0 + br * 1.0, sin(t * 0.6) * 4.0, sin(t * 0.9) * 2.0))
	_set_bone_euler(h, "leftUpperArm", Vector3(3.0, -5.0, -70.0 + br * 1.5))
	_set_bone_euler(h, "leftLowerArm", Vector3(2.0, -14.0, 4.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(3.0, 5.0, 70.0 - br * 1.5))
	_set_bone_euler(h, "rightLowerArm", Vector3(2.0, 14.0, -4.0))

func _apply_idol_pose(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	var sway := sin(t * 2.2)
	h.root.position = Vector3(sway * 0.025, -0.02, 0.0)
	_set_bone_euler(h, "hips", Vector3(-3.0, sway * 5.0, sway * 5.0))
	_set_bone_euler(h, "spine", Vector3(2.0, -sway * 3.0, -sway * 4.0))
	_set_bone_euler(h, "head", Vector3(-4.0, sway * 6.0, -sway * 4.0))
	_set_bone_euler(h, "leftUpperArm", Vector3(8.0, -12.0, -64.0))
	_set_bone_euler(h, "leftLowerArm", Vector3(5.0, -28.0, 8.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(24.0, 22.0, 45.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(-12.0, 35.0, 85.0))
	_solve_grounded_legs_ik(h, 0.0, 0.0, 0.16)

func _apply_aeysa_viking_ik(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	# Phase musicale exacte : 95.0 BPM, beat 1 à t0 = 0.316s
	var beat_period := 60.0 / AEYSA_BPM
	var phi := PI * (t - AEYSA_T0) / beat_period
	var s := cos(phi)              # +1 (appui gauche, talon droit levé) ↔ -1 (appui droite, talon gauche levé)
	var beat_impact := s * s       # 1.0 sur chaque kick, 0.0 au passage milieu
	var breathe := sin(t * 1.8)

	# 1. Déplacement du bassin au-dessus des deux pieds verrouillés (aucun glissement de pieds !)
	var hips_x := s * 0.090
	var hips_y := -(0.044 + beat_impact * 0.060)
	h.root.position = Vector3(hips_x, hips_y, 0.0)

	# 2. Colonne vertébrale en S + tête calée sur le beat
	var hip_roll_deg := s * 9.0
	var hip_yaw_deg := sin(phi) * 5.8
	_set_bone_euler(h, "hips", Vector3(-5.0 - beat_impact * 3.5, hip_yaw_deg, hip_roll_deg))
	_set_bone_euler(h, "spine", Vector3(4.0 + beat_impact * 1.8 + breathe * 0.8, -hip_yaw_deg * 0.65, -hip_roll_deg * 0.82))
	_set_bone_euler(h, "chest", Vector3(3.5 + beat_impact * 1.2, -hip_yaw_deg * 0.35, -hip_roll_deg * 0.38))
	_set_bone_euler(h, "neck", Vector3(-2.0, 0.5, 0.0))
	_set_bone_euler(h, "head", Vector3(-4.5 + (beat_impact - 0.5) * 4.0, hip_yaw_deg * 0.25, s * 2.4 - hip_roll_deg * 0.15))

	# 3. Bras droit : micro tenu naturellement devant les lèvres
	var mic_bob := (beat_impact - 0.5) * 1.8
	_set_bone_euler(h, "rightShoulder", Vector3(2.0, 1.5, -2.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(20.0 + mic_bob * 0.3, 24.0, 50.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(-14.0, -10.0, -118.0 + mic_bob))
	_set_bone_euler(h, "rightHand", Vector3(10.0, -8.0, 18.0))

	# 4. Bras gauche : relâché naturellement le long du flanc (légèrement vers l'avant +Z, jamais dans le dos)
	_set_bone_euler(h, "leftShoulder", Vector3(0.0, 0.0, -1.5))
	_set_bone_euler(h, "leftUpperArm", Vector3(2.5, -6.0 - s * 2.5, -70.0 + s * 2.2))
	_set_bone_euler(h, "leftLowerArm", Vector3(3.0, -22.0 - (beat_impact - 0.5) * 8.0, 5.0))
	_set_bone_euler(h, "leftHand", Vector3(2.0, -5.0, 3.0))

	# 5. Solveur IK 2-bones pieds ancrés + levée de talons alternée en pivot avant-pied (31° max)
	var heel_l := pow(maxf(0.0, -s), 1.30) * 0.54
	var heel_r := pow(maxf(0.0, s), 1.30) * 0.54
	_solve_grounded_legs_ik(h, heel_l, heel_r, 0.185)

func _apply_cyber_groove_ik(h: VrmRuntimeLoader.AvatarHandle, t: float) -> void:
	var beat_period := 60.0 / 128.0
	var phi := PI * t / beat_period
	var s := cos(phi)
	var beat_impact := s * s
	h.root.position = Vector3(s * 0.105, -(0.055 + beat_impact * 0.075), 0.0)
	_set_bone_euler(h, "hips", Vector3(-6.0 - beat_impact * 4.0, sin(phi) * 8.0, s * 11.0))
	_set_bone_euler(h, "spine", Vector3(4.5, -sin(phi) * 5.0, -s * 9.0))
	_set_bone_euler(h, "chest", Vector3(4.0, -sin(phi) * 3.0, -s * 4.0))
	_set_bone_euler(h, "head", Vector3(-5.0 + (beat_impact - 0.5) * 5.0, s * 4.0, -s * 3.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(20.0, 24.0, 50.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(-14.0, -10.0, -118.0))
	_set_bone_euler(h, "leftUpperArm", Vector3(12.0, -14.0 - s * 6.0, -56.0 + beat_impact * 12.0))
	_set_bone_euler(h, "leftLowerArm", Vector3(6.0, -35.0, 12.0))
	_solve_grounded_legs_ik(h, pow(maxf(0.0, -s), 1.25) * 0.56, pow(maxf(0.0, s), 1.25) * 0.56, 0.20)

func _solve_grounded_legs_ik(h: VrmRuntimeLoader.AvatarHandle, heel_pitch_l: float, heel_pitch_r: float, half_stance: float) -> void:
	var skel := h.skeleton
	if not (h.bones.has("leftUpperLeg") and h.bones.has("leftLowerLeg") and h.bones.has("leftFoot")):
		return
	if not (h.bones.has("rightUpperLeg") and h.bones.has("rightLowerLeg") and h.bones.has("rightFoot")):
		return

	var foot_len := 0.135
	var lift_y_l := foot_len * sin(heel_pitch_l)
	var fwd_z_l := foot_len * (1.0 - cos(heel_pitch_l))
	var lift_y_r := foot_len * sin(heel_pitch_r)
	var fwd_z_r := foot_len * (1.0 - cos(heel_pitch_r))

	# Cibles au sol dans le repère du slot avatar (permet de déplacer/orienter l'avatar sur tout le plateau !)
	var slot_node := h.root.get_parent() as Node3D
	var slot_xform := slot_node.global_transform if slot_node != null else Transform3D.IDENTITY
	var local_l := Vector3(half_stance + fwd_z_l * 0.20, h.rest_ankle_y_l + lift_y_l, 0.015 + fwd_z_l * 0.97)
	var local_r := Vector3(-half_stance - fwd_z_r * 0.20, h.rest_ankle_y_r + lift_y_r, -0.015 + fwd_z_r * 0.97)
	var target_world_l := slot_xform * local_l
	var target_world_r := slot_xform * local_r

	# Convertir en espace local du Skeleton3D (compense le déplacement h.root.position, slot plateau et rotation 180° éventuelle)
	var skel_inv := skel.global_transform.affine_inverse()
	var target_skel_l := skel_inv * target_world_l
	var target_skel_r := skel_inv * target_world_r

	var pole_world_l := (slot_xform.basis * Vector3(0.32 - heel_pitch_l * 0.28, 0.0, 1.0)).normalized()
	var pole_world_r := (slot_xform.basis * Vector3(-0.32 + heel_pitch_r * 0.28, 0.0, 1.0)).normalized()
	var pole_skel_l := (skel_inv.basis * pole_world_l).normalized()
	var pole_skel_r := (skel_inv.basis * pole_world_r).normalized()

	var heel_sign := -1.0 if h.is_vrm0_flipped else 1.0
	_solve_two_bone_leg(
		skel,
		h.bones["leftUpperLeg"], h.bones["leftLowerLeg"], h.bones["leftFoot"], h.bones.get("leftToes", -1),
		target_skel_l, pole_skel_l, h.rest_foot_basis_l, 0.20, heel_pitch_l * heel_sign
	)
	_solve_two_bone_leg(
		skel,
		h.bones["rightUpperLeg"], h.bones["rightLowerLeg"], h.bones["rightFoot"], h.bones.get("rightToes", -1),
		target_skel_r, pole_skel_r, h.rest_foot_basis_r, -0.20, heel_pitch_r * heel_sign
	)

func _solve_two_bone_leg(
	skel: Skeleton3D,
	up_idx: int, lo_idx: int, ft_idx: int, toe_idx: int,
	target_pos: Vector3, pole_dir: Vector3,
	rest_foot_basis: Basis, yaw_out_rad: float, heel_pitch_rad: float
) -> void:
	var g_up := skel.get_bone_global_pose(up_idx)
	var g_lo := skel.get_bone_global_pose(lo_idx)
	var g_ft := skel.get_bone_global_pose(ft_idx)

	var a := g_up.origin
	var b := g_lo.origin
	var c := g_ft.origin
	var l1 := a.distance_to(b)
	var l2 := b.distance_to(c)
	if l1 < 0.05 or l2 < 0.05:
		return

	var at := target_pos - a
	var raw_d := at.length()
	if raw_d < 0.0001:
		return
	var d := clampf(raw_d, absf(l1 - l2) + 0.03, (l1 + l2) - 0.014)
	var u := at / raw_d

	var p := pole_dir - u * pole_dir.dot(u)
	if p.length_squared() < 1e-6:
		p = Vector3(0.0, 0.0, 1.0)
	else:
		p = p.normalized()

	var cos_alpha := clampf((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d), -1.0, 1.0)
	var alpha := acos(cos_alpha)
	var k := a + u * (l1 * cos(alpha)) + p * (l1 * sin(alpha))

	# 1. Rotation cuisse : (b - a) -> (k - a)
	var cur_thigh := (b - a).normalized()
	var dst_thigh := (k - a).normalized()
	var q1 := Quaternion(cur_thigh, dst_thigh)
	var new_up_basis := Basis(q1) * g_up.basis
	skel.set_bone_global_pose(up_idx, Transform3D(new_up_basis, a))

	# 2. Rotation tibia : nouvelle cheville -> target_pos
	var g_lo2 := skel.get_bone_global_pose(lo_idx)
	var g_ft2 := skel.get_bone_global_pose(ft_idx)
	var cur_shin := (g_ft2.origin - g_lo2.origin).normalized()
	var dst_shin := (target_pos - g_lo2.origin).normalized()
	var q2 := Quaternion(cur_shin, dst_shin)
	var new_lo_basis := Basis(q2) * g_lo2.basis
	skel.set_bone_global_pose(lo_idx, Transform3D(new_lo_basis, g_lo2.origin))

	# 3. Verrouillage pied en pivot avant-pied (+X = talon levé, orteils au sol)
	var g_ft3 := skel.get_bone_global_pose(ft_idx)
	var foot_rot := Basis(Vector3.UP, yaw_out_rad) * Basis(Vector3.RIGHT, heel_pitch_rad) * rest_foot_basis
	skel.set_bone_global_pose(ft_idx, Transform3D(foot_rot, g_ft3.origin))

	# 4. Maintenir les orteils à plat sur la scène lorsque le talon monte
	if toe_idx >= 0 and heel_pitch_rad > 0.01:
		var g_toe := skel.get_bone_global_pose(toe_idx)
		var flat_toe := Basis(Vector3.UP, yaw_out_rad) * rest_foot_basis
		skel.set_bone_global_pose(toe_idx, Transform3D(flat_toe, g_toe.origin))

func _apply_facial_lipsync(h: VrmRuntimeLoader.AvatarHandle, t: float, rms: float, exp_preset: String) -> void:
	var blink := 0.0
	var bc := fmod(t + 1.1, 3.5)
	if bc < 0.13:
		blink = sin((bc / 0.13) * PI) * 0.95

	if exp_preset == "neutral" or active_pose == "idle":
		h.set_expression(0.0, 0.0, 0.0, blink, 0.08, 0.15)
		return

	var energy := clampf((rms - 0.04) * 1.7, 0.0, 1.0)
	var aa := clampf(energy * (0.76 + maxf(0.0, sin(t * 14.0)) * 0.28), 0.0, 1.0)
	var oh := energy * (0.44 if exp_preset == "climax" else 0.28)
	var ih := energy * (0.36 if exp_preset == "idol" else 0.22)
	var happy := 0.28 if exp_preset == "idol" else 0.08
	var relaxed := 0.35 if exp_preset == "climax" else 0.22
	if exp_preset == "climax" and energy > 0.65:
		blink = maxf(blink, 0.22)
	h.set_expression(aa, oh, ih, blink, happy, relaxed)
