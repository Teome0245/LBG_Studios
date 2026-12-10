extends SceneTree
## Selftest Headless : Pistes & Routes procédurales, érosion tempête et persistance SQLite.

const HubTrailsScript = preload("res://scripts/hub_trails.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")


func _init() -> void:
	var tmp_db_path := "/tmp/prime_hub_trails_selftest_%d.sqlite3" % Time.get_ticks_msec()
	var db = HubDbScript.new()
	assert(db.setup_at(tmp_db_path), "SQLite setup_at failed")

	var tr = HubTrailsScript.new()
	assert(tr.setup(1, db), "HubTrails setup failed")

	# 1. Transition unmarked -> footpath -> caravan_track -> packed_road
	var c1: Dictionary = tr.record_traversal(100.0, 200.0, 10, 5.0)
	assert(str(c1["trail_type"]) == "unmarked", "Wear 5 must be unmarked")
	var c2: Dictionary = tr.record_traversal(105.0, 205.0, 10, 15.0)
	assert(str(c2["trail_type"]) == "footpath", "Wear 20 must be footpath")
	var c3: Dictionary = tr.record_traversal(105.0, 205.0, 10, 50.0)
	assert(str(c3["trail_type"]) == "caravan_track", "Wear 70 must be caravan_track")
	var c4: Dictionary = tr.record_traversal(105.0, 205.0, 10, 150.0)
	assert(str(c4["trail_type"]) == "packed_road", "Wear 220 must be packed_road")

	# 2. Érosion tempête de sable
	var before_w: float = float(c4["wear"])
	var affected := tr.apply_sandstorm_decay(11, 0.20, db)
	assert(affected >= 1, "Sandstorm must erode existing trails")
	assert(float(tr.cells[c4["cell_key"]]["wear"]) < before_w, "Wear must decrease after sandstorm")

	# 3. Amorçage axes inter-colonies à J164 + persistance SQLite
	var seeded := tr.seed_colony_axes(164, db)
	assert(seeded > 50, "Colony axes must seed > 50 segments")
	db.wait_idle(5000)

	var tr2 = HubTrailsScript.new()
	tr2.setup(164, db)
	var snap: Dictionary = tr2.snapshot(300)
	assert(bool(snap["ok"]) and int(snap["summary"]["total_cells"]) >= 50, "SQLite reload must preserve trails")
	assert(int(snap["summary"]["by_type"]["packed_road"]) > 0, "J164 axes must contain packed_road segments")

	db.shutdown()
	DirAccess.remove_absolute(tmp_db_path)
	DirAccess.remove_absolute(tmp_db_path + "-wal")
	DirAccess.remove_absolute(tmp_db_path + "-shm")
	print("[PASS] trails_selftest: transitions, sandstorm decay, %d cells reloaded from SQLite" % int(snap["summary"]["total_cells"]))
	quit(0)
