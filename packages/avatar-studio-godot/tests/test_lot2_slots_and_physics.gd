extends SceneTree
## Test headless Lot 2 — Interactions Décors, Mobilier & Physique Légère (InteractionSlotManager + SpringBoneSolver)

const VRM_PATH := "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm"

const _SlotManager := preload("res://scripts/interaction_slot_manager.gd")
const _SpringSolver := preload("res://scripts/spring_bone_solver.gd")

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
	print("=== Test Headless Lot 2 — InteractionSlots & SpringBoneSolver ===")
	var host := Node3D.new()
	get_root().add_child(host)

	# 1. StageSetBuilder + PropRuntimeLoader slots metadata
	var stage_names: Array[String] = [
		"villa_terrace", "lounge_suite", "library_candle", "classroom_studio",
		"cyber_viking", "tech_stage", "cyber_concert", "mmo_bridge",
	]
	for st in stage_names:
		var st_slots: Array[Dictionary] = StageSetBuilder.get_stage_slots(st)
		if st_slots.is_empty():
			_fail("Aucun slot déclaré pour le décor: " + st)
			return
	var chair_slots: Array[Dictionary] = PropRuntimeLoader.get_default_slots_for_prop(
		"builtin:armchair", "prop_1", Vector3(1.5, 0.0, -0.5), 45.0, 1.0
	)
	if chair_slots.size() != 1 or String(chair_slots[0].get("kind", "")) != "sit":
		_fail("Slot armchair invalide: %s" % str(chair_slots))
		return
	print("[+] Slots décors (8/8) & props validés")

	# 2. InteractionSlotManager : exclusion mutuelle, libération, transition walk_to_slot
	var mgr := _SlotManager.new()
	var n_reg: int = mgr.register_slots_bulk(chair_slots, "prop_1")
	if n_reg != 1:
		_fail("register_slots_bulk attendu=1, reçu=%d" % n_reg)
		return
	var listed: Array[Dictionary] = mgr.list_slots("sit")
	if listed.size() != 1:
		_fail("list_slots('sit') attendu=1, reçu=%d" % listed.size())
		return

	var a1: Dictionary = mgr.assign_actor_slot("1", "prop_1_sit", false, Vector3.ZERO)
	if not bool(a1.get("ok", false)):
		_fail("assign_actor_slot(1) échoué: %s" % str(a1))
		return
	var a2_blocked: Dictionary = mgr.assign_actor_slot("2", "prop_1_sit", false, Vector3.ZERO)
	if bool(a2_blocked.get("ok", true)) or String(a2_blocked.get("error", "")) != "slot_occupied":
		_fail("Exclusion mutuelle attendue pour acteur 2: %s" % str(a2_blocked))
		return

	var rel: Dictionary = mgr.release_actor_slot("1")
	if not bool(rel.get("released", false)):
		_fail("release_actor_slot(1) échoué")
		return

	var a2_walk: Dictionary = mgr.assign_actor_slot("2", "prop_1_sit", true, Vector3(-1.0, 0.0, -0.5), 1.5)
	if not bool(a2_walk.get("ok", false)) or not bool(a2_walk.get("walking", false)):
		_fail("assign_actor_slot(2, walk=true) attendu walking=true: %s" % str(a2_walk))
		return

	var arrived: bool = false
	for _tick in range(60):
		var updates: Array[Dictionary] = mgr.step_transitions(0.05)
		for u in updates:
			if String(u.get("actor_id", "")) == "2" and bool(u.get("done", false)):
				arrived = true
	if not arrived:
		_fail("Transition walk_to_slot n'a pas convergé en 60 ticks")
		return
	print("[+] InteractionSlotManager (exclusion mutuelle, release, walk_to_slot) validé")

	# 3. SpringBoneSolver : découverte + stabilité 60 ticks sur squelette synthétique
	var skel := Skeleton3D.new()
	var root_n := Node3D.new()
	root_n.add_child(skel)
	host.add_child(root_n)
	var b_head: int = skel.add_bone("Head")
	var b_hair: int = skel.add_bone("Hair_Tail_L")
	var b_skirt: int = skel.add_bone("Skirt_Front")
	skel.set_bone_parent(b_hair, b_head)

	var h_syn := VrmRuntimeLoader.AvatarHandle.new()
	h_syn.root = root_n
	h_syn.skeleton = skel
	h_syn.bones = {"head": b_head}
	h_syn.rest_rotations = {b_head: Quaternion.IDENTITY, b_hair: Quaternion.IDENTITY, b_skirt: Quaternion.IDENTITY}

	var solver := _SpringSolver.new()
	var disc: Array[int] = solver.discover_secondary_bones(skel, [b_head])
	if disc.size() != 2 or disc.has(b_head):
		_fail("discover_secondary_bones attendu=[Hair_Tail_L, Skirt_Front], reçu=%s" % str(disc))
		return
	solver.configure_actor("syn", true, 22.0, 6.0, Vector3(2.5, 0.0, 1.0), -9.81, 35.0)
	var max_seen: float = 0.0
	for tick in range(60):
		root_n.position.x = sin(float(tick) * 0.12) * 0.25
		var stats: Dictionary = solver.step_actor("syn", h_syn, 1.0 / 60.0, float(tick) / 60.0)
		if not bool(stats.get("stable", false)) or int(stats.get("bones_updated", 0)) != 2:
			_fail("SpringBoneSolver instable au tick %d: %s" % [tick, str(stats)])
			return
		max_seen = maxf(max_seen, float(stats.get("max_deflection_rad", 0.0)))
	if max_seen <= 0.0001 or max_seen > deg_to_rad(35.5):
		_fail("Déflexion SpringBoneSolver hors bornes: %.4f rad" % max_seen)
		return
	print("[+] SpringBoneSolver 60 ticks stable (max_defl=%.3f rad)" % max_seen)

	# 4. Vérification rapide sur Compagnon.vrm
	var h_vrm: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(VRM_PATH)
	if h_vrm == null:
		_fail("Impossible de charger Compagnon.vrm")
		return
	host.add_child(h_vrm.root)
	solver.step_actor("vrm1", h_vrm, 1.0 / 60.0, 0.1)
	print("[+] SpringBoneSolver sur Compagnon.vrm OK")

	print("PASS: Lot 2 InteractionSlots & SpringBoneSolver OK")
	quit(0)
