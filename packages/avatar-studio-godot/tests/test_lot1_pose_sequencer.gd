extends SceneTree
## Test headless Lot 1 — Poses & Animations Multi-Acteurs (PoseSequencer + VrmaBvhImporter + CustomPoseLoader)

const VRM_PATH := "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm"

const _PoseSequencer := preload("res://scripts/pose_sequencer.gd")
const _VrmaBvhImporter := preload("res://scripts/vrma_bvh_importer.gd")
const _CustomPoseLoader := preload("res://scripts/custom_pose_loader.gd")

var _ran: bool = false


func _fail(msg: String) -> void:
	push_error("[FAIL] " + msg)
	printerr("[FAIL] " + msg)
	quit(1)


func _process(_delta: float) -> bool:
	if _ran:
		return false
	_ran = true
	_run_all()
	return false


func _run_all() -> void:
	print("=== Test Headless Lot 1 — PoseSequencer & VRMA/BVH ===")
	var host := Node3D.new()
	get_root().add_child(host)

	var h: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(VRM_PATH)
	if h == null:
		_fail("Impossible de charger Compagnon.vrm")
		return
	host.add_child(h.root)

	# 1. PoseSequencer.blend_pose + sample_blend (slerp t=0, 0.5, 1.0)
	var seq := _PoseSequencer.new()
	seq.blend_pose("1", {"head": Vector3(0.0, 0.0, 0.0)}, {"head": Vector3(0.0, 90.0, 0.0)}, 0.5)
	var b0: Dictionary = seq.sample_blend("1", 0.0)
	var b5: Dictionary = seq.sample_blend("1", 0.5)
	var b1: Dictionary = seq.sample_blend("1", 1.0)
	var q0: Quaternion = b0["head"]
	var q5: Quaternion = b5["head"]
	var q1: Quaternion = b1["head"]
	if q0.angle_to(Quaternion.IDENTITY) > 0.01:
		_fail("sample_blend(0.0) attendu proche d'identité")
		return
	var expected_mid: Quaternion = Quaternion(Vector3.UP, deg_to_rad(45.0))
	if q5.angle_to(expected_mid) > 0.02:
		_fail("sample_blend(0.5) attendu ~45°, angle_err=%.4f" % q5.angle_to(expected_mid))
		return
	var expected_end: Quaternion = Quaternion(Vector3.UP, deg_to_rad(90.0))
	if q1.angle_to(expected_end) > 0.01:
		_fail("sample_blend(1.0) attendu ~90°, angle_err=%.4f" % q1.angle_to(expected_end))
		return
	print("[+] Blend slerp validé (t=0, t=0.5=45°, t=1.0=90°)")

	# 2. compute_coupled_transforms (ancre tournée 90° autour de Y)
	var coupled: Dictionary = seq.compute_coupled_transforms(
		Vector3(1.0, 0.0, 2.0),
		90.0,
		{
			"actor_a": {"offset": [0.0, 0.0, 1.0], "yaw_offset_deg": 0.0},
			"actor_b": {"offset": [0.0, 0.0, -1.0], "yaw_offset_deg": 180.0},
		}
	)
	var ta: Dictionary = coupled["actor_a"]
	var tb: Dictionary = coupled["actor_b"]
	var pa: Vector3 = ta["position"]
	var pb: Vector3 = tb["position"]
	if pa.distance_to(Vector3(2.0, 0.0, 2.0)) > 0.02:
		_fail("compute_coupled_transforms actor_a pos=%s" % str(pa))
		return
	if pb.distance_to(Vector3(0.0, 0.0, 2.0)) > 0.02:
		_fail("compute_coupled_transforms actor_b pos=%s" % str(pb))
		return
	if absf(float(ta["yaw_deg"]) - 90.0) > 0.1 or absf(absf(float(tb["yaw_deg"])) - 90.0) > 0.1:
		_fail("compute_coupled_transforms yaw invalide: a=%s b=%s" % [ta["yaw_deg"], tb["yaw_deg"]])
		return
	print("[+] compute_coupled_transforms validé (ancre +90°)")

	# 3. set_actor_look_at + apply_look_at + step
	var lk_res: Dictionary = seq.set_actor_look_at("1", "point", [1.5, 1.5, 2.0], 0.8)
	if not bool(lk_res.get("ok", false)):
		_fail("set_actor_look_at a échoué")
		return
	var head_idx: int = int(h.bones["head"])
	var q_before: Quaternion = h.skeleton.get_bone_pose_rotation(head_idx)
	seq.apply_look_at(h, Vector3(1.5, 1.5, 2.0), 0.8)
	var q_after: Quaternion = h.skeleton.get_bone_pose_rotation(head_idx)
	if q_before.angle_to(q_after) < 0.02:
		_fail("apply_look_at n'a pas orienté la tête")
		return
	var seq_st: Dictionary = seq.load_sequence({"id": "demo_seq", "duration_s": 2.0, "steps": []})
	if String(seq_st.get("sequence_id", "")) != "demo_seq":
		_fail("load_sequence id mismatch")
		return
	seq.play_sequence(true, true, 1.5, 0.0)
	seq.step(0.25, {"1": h}, Vector3(0.0, 1.4, 3.0))
	var st_after: Dictionary = seq.get_state()
	if not bool(st_after.get("playing", false)) or float(st_after.get("time", 0.0)) <= 0.0:
		_fail("step() n'a pas avancé la séquence")
		return
	print("[+] Look-At + Sequence step() validés (t=%.3fs)" % float(st_after.get("time", 0.0)))

	# 4. VrmaBvhImporter.parse_bvh_text + sample_motion + apply_motion_to_handle
	var sample_bvh := """HIERARCHY
ROOT Hips
{
	OFFSET 0.0 90.0 0.0
	CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
	JOINT Spine
	{
		OFFSET 0.0 10.0 0.0
		CHANNELS 3 Zrotation Xrotation Yrotation
		JOINT Head
		{
			OFFSET 0.0 20.0 0.0
			CHANNELS 3 Zrotation Xrotation Yrotation
			End Site
			{
				OFFSET 0.0 10.0 0.0
			}
		}
	}
}
MOTION
Frames: 2
Frame Time: 0.5
0.0 90.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0
0.0 90.0 0.0 0.0 0.0 0.0 0.0 10.0 0.0 0.0 0.0 40.0
"""
	var motion: Dictionary = _VrmaBvhImporter.parse_bvh_text(sample_bvh, "unit_bvh")
	if not bool(motion.get("ok", false)) or int(motion.get("frame_count", 0)) != 2:
		_fail("parse_bvh_text échoué: %s" % str(motion))
		return
	var sampled_mid: Dictionary = _VrmaBvhImporter.sample_motion(motion, 0.25, false)
	if not sampled_mid.has("head") or not sampled_mid.has("spine"):
		_fail("sample_motion pistes manquantes: %s" % str(sampled_mid.keys()))
		return
	var q_bvh_head: Quaternion = sampled_mid["head"]
	var exp_bvh_head: Quaternion = Quaternion(Vector3.UP, deg_to_rad(20.0))
	if q_bvh_head.angle_to(exp_bvh_head) > 0.02:
		_fail("sample_motion BVH head err=%.4f" % q_bvh_head.angle_to(exp_bvh_head))
		return
	_VrmaBvhImporter.apply_motion_to_handle(h, motion, 0.25, false)
	print("[+] VrmaBvhImporter BVH parse + sample + apply validés")

	# 5. CustomPoseLoader (poses + coupled_poses)
	var poses: Dictionary = _CustomPoseLoader.load_all_poses()
	var coupled_poses: Dictionary = _CustomPoseLoader.load_all_coupled_poses()
	if not (poses is Dictionary) or not (coupled_poses is Dictionary):
		_fail("CustomPoseLoader retour invalide")
		return
	print("[+] CustomPoseLoader OK (poses=%d, coupled_poses=%d)" % [poses.size(), coupled_poses.size()])

	print("PASS: Lot 1 PoseSequencer & VRMA/BVH OK")
	quit(0)
