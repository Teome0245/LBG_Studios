extends SceneTree
## Selftest Headless : Démographie planétaire 71->300 PNJ, Tick LOD, Cycle de vie & Persistance SQLite.

const HubDemographicsScript = preload("res://scripts/hub_demographics.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")


func _init() -> void:
	# Existing SQLite stores must gain the elected-successor column in place.
	var legacy_db_path := "/tmp/prime_hub_demo_legacy_%d.sqlite3" % Time.get_ticks_msec()
	var legacy_schema := "CREATE TABLE anchor_offices(office_id TEXT PRIMARY KEY,title TEXT NOT NULL,anchor_npc_id TEXT NOT NULL,settlement TEXT NOT NULL,holder_npc_id TEXT NOT NULL,mentor_npc_id TEXT NOT NULL DEFAULT '',succession_stage TEXT NOT NULL DEFAULT 'incumbent',incumbent_birth_game_day INTEGER NOT NULL DEFAULT 1,last_transition_game_day INTEGER NOT NULL DEFAULT 1,meta_json TEXT NOT NULL DEFAULT '{}');"
	var migration_output: Array = []
	assert(OS.execute("sqlite3", [legacy_db_path, legacy_schema], migration_output, true) == 0, "Legacy office database setup failed")
	var legacy_db = HubDbScript.new()
	assert(legacy_db.setup_at(legacy_db_path), "Legacy office database migration failed")
	var legacy_columns: Array = legacy_db.query_rows("PRAGMA table_info(anchor_offices);")
	var has_successor_column := false
	for column in legacy_columns:
		if str(column.get("name", "")) == "successor_npc_id":
			has_successor_column = true
			break
	assert(has_successor_column, "Existing office tables must migrate the elected-successor column")
	legacy_db.shutdown()
	DirAccess.remove_absolute(legacy_db_path)
	DirAccess.remove_absolute(legacy_db_path + "-wal")
	DirAccess.remove_absolute(legacy_db_path + "-shm")

	var tmp_db_path := "/tmp/prime_hub_demo_selftest_%d.sqlite3" % Time.get_ticks_msec()
	var db = HubDbScript.new()
	assert(db.setup_at(tmp_db_path), "SQLite setup_at failed")

	var demo = HubDemographicsScript.new()
	assert(demo.setup(db), "HubDemographics setup failed")

	# 1. Cibles démographiques par jour in-game
	assert(demo.calculate_target_population(1) == 10, "Day 1 target must be 10")
	assert(demo.calculate_target_population(18) == 20, "Day 18 target must be 20")
	assert(demo.calculate_target_population(25) == 30, "Day 25 target must be 30")
	assert(demo.calculate_target_population(164) >= 220, "Day 164 target must be >= 220")
	assert(demo.calculate_target_population(189) == 300, "Day 189 target must be 300")

	# 2. Spawn 300 PNJ répartis sur les 8 colonies
	var entities: Dictionary = {}
	var res: Dictionary = demo.sync_population(entities, 189, null, db)
	assert(int(res["active_npcs"]) == 300, "Must reach 300 active NPCs at J189")
	assert(bool(res["lifecycle_active"]), "Lifecycle must activate at J189/300")

	var snap: Dictionary = demo.snapshot(entities, 189)
	var by_set: Dictionary = snap["by_settlement"]
	assert(by_set.size() == 8, "Must cover 8 settlements")
	for s in by_set.keys():
		assert(int(by_set[s]) > 0, "Settlement %s must have residents" % s)

	# 3. Tick LOD (> 250 m d'un joueur)
	entities["human:test"] = {"kind": "human", "pos": Vector3(5150.0, 0.15, -850.0)}
	var remote := demo.refresh_lod_flags(entities)
	assert(remote > 100 and remote < 300, "LOD must keep Lost Heaven local and remote colonies LOD")

	# 4. Ancres protégées + vieillissement
	assert(demo.is_anchor_npc("npc:core3_barman_jax"), "Jax must be protected anchor")
	assert(demo.is_anchor_npc("npc:capitaine_vael"), "Vael must be protected anchor")
	assert(not demo.is_anchor_npc("npc:colonist_lh_001"), "Colonist must not be anchor")
	entities["npc:core3_barman_jax"]["birth_game_day"] = 1
	var lc: Dictionary = demo.tick_lifecycle_day(entities, 1500, null, db)
	assert(bool(lc["lifecycle_active"]), "Lifecycle tick active")
	assert(int(entities["npc:core3_barman_jax"]["birth_game_day"]) == 1, "Anchor Jax must not retire")
	assert(int(lc["retired"]) > 0, "Non-anchor old colonists must renew")

	# 4b. Jax tient une fonction 8x plus longtemps, élit un apprenti au dernier quart
	entities["npc:core3_barman_jax"]["birth_game_day"] = 100
	entities["npc:core3_barman_jax"]["office_title"] = "Le Barman"
	entities["npc:test_barman_successor"] = {
		"eid": "npc:test_barman_successor",
		"kind": "npc",
		"role": "vendor",
		"settlement_id": "lost_heaven",
		"pos": Vector3(5150.0, 0.15, -850.0),
		"birth_game_day": 100,
		"lifecycle_stage": "maturity",
		"active": true,
	}
	var mentoring_lc: Dictionary = demo.tick_lifecycle_day(entities, 8740, null, db)
	assert(int(mentoring_lc["mentorings"]) >= 1, "A successor must enter mentoring in the last quarter")
	var office_after: Dictionary = demo.anchor_offices["office:barman"]
	assert(str(office_after["succession_stage"]) == "mentoring", "Jax office must enter mentoring")
	var barman_successor_id := ""
	for eid in entities.keys():
		var candidate: Dictionary = entities[eid]
		if str(candidate.get("successor_office_id", "")) == "office:barman":
			barman_successor_id = str(eid)
			break
	assert(barman_successor_id != "", "A barman successor must be designated")
	assert(str(entities[barman_successor_id].get("office_title", "")) == "Le Barman", "The successor must bear the office title")
	assert(demo.is_anchor_npc(barman_successor_id), "An elected successor must receive extended-life protection")
	db.wait_idle(5000)
	var resumed_demo = HubDemographicsScript.new()
	assert(resumed_demo.setup(db), "Reloading anchor offices must succeed")
	assert(str(resumed_demo.anchor_offices["office:barman"]["successor_npc_id"]) == barman_successor_id, "The elected successor must persist in SQLite")
	resumed_demo.sync_population(entities, 8740, null, db)
	assert(str(entities[barman_successor_id].get("office_status", "")) == "élu — mentorat", "Mentoring status must restore after setup")
	var transition_lc: Dictionary = demo.tick_lifecycle_day(entities, 11621, null, db)
	assert(int(transition_lc["office_transitions"]) >= 1, "The successor must replace Jax after 11520 game days")
	assert(str(demo.anchor_offices["office:barman"]["holder_npc_id"]) == barman_successor_id, "Successor must hold the office")
	assert(str(demo.anchor_offices["office:barman"]["title"]) == "Le Barman", "Jax title must remain canonical")
	var successor_birth_day: int = int(entities[barman_successor_id]["birth_game_day"])
	demo.tick_lifecycle_day(entities, 12822, null, db)
	assert(int(entities[barman_successor_id]["birth_game_day"]) == successor_birth_day, "The new title holder must not retire at the ordinary old-age threshold")

	# 5. Persistance SQLite
	db.wait_idle(5000)
	var count := db.count_rows("world_colonists")
	assert(count == 300, "SQLite world_colonists must persist 300 rows, got %d" % count)

	db.shutdown()
	DirAccess.remove_absolute(tmp_db_path)
	DirAccess.remove_absolute(tmp_db_path + "-wal")
	DirAccess.remove_absolute(tmp_db_path + "-shm")
	print("[PASS] demographics_selftest: 300 NPCs, 8 settlements, LOD=%d, SQLite=%d" % [remote, count])
	quit(0)
