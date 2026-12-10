extends SceneTree
## Selftest Headless : Urbanisme émergent déterministe (zéro hallucination), decay 72h et SQLite.

const HubUrbanismScript = preload("res://scripts/hub_urbanism.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")


func _init() -> void:
	var tmp_db_path := "/tmp/prime_hub_urb_selftest_%d.sqlite3" % Time.get_ticks_msec()
	var db = HubDbScript.new()
	assert(db.setup_at(tmp_db_path), "SQLite setup_at failed")

	var urb = HubUrbanismScript.new()
	assert(urb.setup(db), "HubUrbanism setup failed")

	# 1. Refus si ressources insuffisantes (zéro hallucination)
	var poor_npc := {
		"eid": "npc:poor",
		"pos": Vector3(5150.0, 0.15, -850.0),
		"credits": 5,
		"materials": {"wood": 1},
	}
	var fail_res: Dictionary = urb.build_structure(poor_npc, "adobe_house", "lost_heaven", 100, null, db)
	assert(not bool(fail_res["ok"]), "Poor NPC must not build adobe_house")

	# 2. Construction déterministe d'une tente (éphémère) + maison adobe (pérenne)
	var rich_npc := {
		"eid": "npc:builder_1",
		"pos": Vector3(5160.0, 0.15, -860.0),
		"credits": 300,
		"materials": {"fabric": 10, "rope": 10, "clay": 20, "wood": 20},
	}
	var tent_res: Dictionary = urb.build_structure(rich_npc, "nomad_tent", "outpost_ksar", 100, null, db)
	assert(bool(tent_res["ok"]), "Builder must deploy nomad_tent")
	var house_res: Dictionary = urb.build_structure(rich_npc, "adobe_house", "lost_heaven", 100, null, db)
	assert(bool(house_res["ok"]), "Builder must deploy adobe_house")
	assert(int(rich_npc["credits"]) == 300 - 25 - 140, "Credits must be strictly deducted")

	# 3. Decay 72h des éphémères uniquement (la maison adobe reste active)
	var dec: Dictionary = urb.apply_maintenance_decay(72.0, db)
	assert(int(dec["expired"]) == 1, "Ephemeral tent must expire at 72h")
	var snap: Dictionary = urb.snapshot()
	assert(int(snap["total_active"]) == 1, "Permanent adobe_house must remain active")

	# 4. Persistance SQLite rechargée
	db.wait_idle(5000)
	var urb2 = HubUrbanismScript.new()
	urb2.setup(db)
	assert(int(urb2.snapshot()["total_active"]) == 1, "Reloaded urbanism must restore 1 permanent structure")

	db.shutdown()
	DirAccess.remove_absolute(tmp_db_path)
	DirAccess.remove_absolute(tmp_db_path + "-wal")
	DirAccess.remove_absolute(tmp_db_path + "-shm")
	print("[PASS] urbanism_selftest: strict cost deduction, 72h decay, SQLite reload OK")
	quit(0)
