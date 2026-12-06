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
		_:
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
	var cyc := t * 6.2
	var s := sin(cyc)
	var c := cos(cyc)
	h.root.position = Vector3(0.0, absf(c) * 0.032 - 0.015, 0.0)
	_set_bone_euler(h, "hips", Vector3(-3.0, s * 6.0, -s * 3.5))
	_set_bone_euler(h, "spine", Vector3(3.0, -s * 5.0, s * 2.5))
	_set_bone_euler(h, "chest", Vector3(2.0, -s * 4.0, 0.0))
	_set_bone_euler(h, "head", Vector3(-2.0, s * 2.0, 0.0))
	# Bras en contre-balancement naturel (baissés le long du corps)
	_set_bone_euler(h, "leftUpperArm", Vector3(-s * 24.0, -4.0, -68.0))
	_set_bone_euler(h, "leftLowerArm", Vector3(maxf(0.0, -s) * 20.0 + 8.0, -10.0, 4.0))
	_set_bone_euler(h, "rightUpperArm", Vector3(s * 24.0, 4.0, 68.0))
	_set_bone_euler(h, "rightLowerArm", Vector3(maxf(0.0, s) * 20.0 + 8.0, 10.0, -4.0))
	# Jambes en cycle de marche naturel
	_set_bone_euler(h, "leftUpperLeg", Vector3(-s * 28.0, 0.0, 2.0))
	_set_bone_euler(h, "leftLowerLeg", Vector3(maxf(0.0, s) * 42.0 + 4.0, 0.0, 0.0))
	_set_bone_euler(h, "leftFoot", Vector3(-maxf(0.0, s) * 14.0, 0.0, 0.0))
	_set_bone_euler(h, "rightUpperLeg", Vector3(s * 28.0, 0.0, -2.0))
	_set_bone_euler(h, "rightLowerLeg", Vector3(maxf(0.0, -s) * 42.0 + 4.0, 0.0, 0.0))
	_set_bone_euler(h, "rightFoot", Vector3(-maxf(0.0, -s) * 14.0, 0.0, 0.0))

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
