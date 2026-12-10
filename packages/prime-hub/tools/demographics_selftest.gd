extends SceneTree
## Selftest Headless : croissance hebdomadaire jusqu'à 600 PNJ, cycle de vie et persistance SQLite.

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
	assert(int(res["target_npcs"]) == 300, "Initial growth target must be 300")
	assert(bool(res["lifecycle_active"]), "Lifecycle must activate at J189/300")
	assert(demo.growth_start_game_day == 189, "Growth schedule must anchor on first full-population day")

	var snap: Dictionary = demo.snapshot(entities, 189)
	var by_set: Dictionary = snap["by_settlement"]
	assert(by_set.size() == 8, "Must cover 8 settlements")
	for s in by_set.keys():
		assert(int(by_set[s]) > 0, "Settlement %s must have residents" % s)

	# 3. Tick LOD (> 250 m d'un joueur)
	entities["human:test"] = {"kind": "human", "pos": Vector3(5150.0, 0.15, -850.0)}
	var remote := demo.refresh_lod_flags(entities)
	assert(remote > 100 and remote < 300, "LOD must keep Lost Heaven local and remote colonies LOD")

	# 3b. Weekly growth uses 112 game days per week and never exceeds 600
	assert(demo.calculate_target_population(300) == 300, "No growth before the first full week")
	assert(demo.calculate_target_population(301) == 350, "Week 1 target must grow by 50")
	assert(demo.calculate_target_population(413) == 400, "Week 2 target must grow by 50")
	var weekly_targets := [350, 400, 450, 500, 550, 600]
	for week in range(1, 7):
		var growth_day := 189 + week * 112
		var growth: Dictionary = demo.sync_population(entities, growth_day, null, db)
		assert(int(growth["target_npcs"]) == int(weekly_targets[week - 1]), "Weekly target mismatch at week %d" % week)
		assert(int(growth["active_npcs"]) == int(weekly_targets[week - 1]), "Population must fill the weekly target")
	assert(demo.calculate_target_population(189 + 7 * 112) == 600, "Target must remain capped at 600")
	var full: Dictionary = demo.sync_population(entities, 189 + 7 * 112, null, db)
	assert(int(full["spawned_now"]) == 0, "A full population must not generate extra NPCs")
	assert(int(full["active_npcs"]) == 600, "Population must not exceed the hard cap")

	var vacancy_id := ""
	for eid in entities.keys():
		if str(eid).begins_with("npc:colonist_"):
			vacancy_id = str(eid)
			break
	assert(vacancy_id != "", "A generated colonist must exist to test vacancy refill")
	var resting: Dictionary = entities[vacancy_id].duplicate(true)
	resting["active"] = false
	entities[vacancy_id] = resting
	var still_full: Dictionary = demo.sync_population(entities, 189 + 7 * 112, null, db)
	assert(int(still_full["spawned_now"]) == 0, "A resting resident must still occupy its population slot")
	assert(int(still_full["active_npcs"]) == 600, "Resting residents must remain in the census")
	assert(demo.mark_resident_departed(entities, vacancy_id, "deceased", db), "Explicit departure must create a vacancy")
	var refill: Dictionary = demo.sync_population(entities, 189 + 7 * 112, null, db)
	assert(int(refill["spawned_now"]) == 1, "One vacant slot must permit one replacement")
	assert(int(refill["active_npcs"]) == 600, "Refilling a vacancy must respect the cap")

	# 4. Ancres protégées + vieillissement
	assert(demo.is_anchor_npc("npc:core3_barman_jax"), "Jax must be protected anchor")
	assert(demo.is_anchor_npc("npc:capitaine_vael"), "Vael must be protected anchor")
	assert(not demo.is_anchor_npc("npc:colonist_lh_001"), "Colonist must not be anchor")
	entities["npc:core3_barman_jax"]["birth_game_day"] = 1
	var lc: Dictionary = demo.tick_lifecycle_day(entities, 1500, null, db)
	assert(bool(lc["lifecycle_active"]), "Lifecycle tick active")
	assert(int(entities["npc:core3_barman_jax"]["birth_game_day"]) == 1, "Anchor Jax must not retire")
	assert(int(lc["deceased"]) > 0, "Non-anchor residents beyond old-age threshold must free population slots")
	var post_mortality: Dictionary = demo.sync_population(entities, 1500, null, db)
	assert(int(post_mortality["active_npcs"]) == 600, "Vacancies from old-age deaths must refill only to the current target")

	# 4b. Jax tient une fonction 8x plus longtemps, élit un apprenti au dernier quart
	entities["npc:core3_barman_jax"]["birth_game_day"] = 100
	entities["npc:core3_barman_jax"]["office_title"] = "Le Barman"
	var barman_candidate_id := ""
	for eid in entities.keys():
		if str(eid).begins_with("npc:colonist_") and str(entities[eid].get("population_status", "alive")) == "alive":
			barman_candidate_id = str(eid)
			break
	assert(barman_candidate_id != "", "An existing resident must be available as a barman candidate")
	entities[barman_candidate_id]["role"] = "vendor"
	entities[barman_candidate_id]["settlement_id"] = "lost_heaven"
	entities[barman_candidate_id]["birth_game_day"] = 8740
	var mentoring_lc: Dictionary = demo.tick_lifecycle_day(entities, 8740, null, db)
	assert(int(mentoring_lc["mentorings"]) >= 1, "A successor must enter mentoring in the last quarter")
	var office_after: Dictionary = demo.anchor_offices["office:barman"]
	assert(str(office_after["succession_stage"]) == "mentoring", "Jax office must enter mentoring")
	var barman_successor_id := barman_candidate_id if str(entities[barman_candidate_id].get("successor_office_id", "")) == "office:barman" else ""
	assert(barman_successor_id != "", "A barman successor must be designated")
	assert(str(entities[barman_successor_id].get("office_title", "")) == "Le Barman", "The successor must bear the office title")
	assert(demo.is_anchor_npc(barman_successor_id), "An elected successor must receive extended-life protection")
	db.wait_idle(5000)
	var resumed_demo = HubDemographicsScript.new()
	assert(resumed_demo.setup(db), "Reloading anchor offices must succeed")
	assert(resumed_demo.growth_start_game_day == 189, "Growth schedule must persist across setup")
	assert(resumed_demo.calculate_target_population(301) == 350, "The weekly target must survive setup")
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
	demo.sync_population(entities, 12822, null, db)

	# 5. Persistance SQLite
	db.wait_idle(5000)
	var active_rows: Array = db.query_rows("SELECT COUNT(*) AS n FROM world_colonists WHERE active = 1;")
	var active_rows_count: int = int(active_rows[0].get("n", 0)) if not active_rows.is_empty() else 0
	assert(active_rows_count == 600, "SQLite must persist 600 active residents, got %d" % active_rows_count)

	db.shutdown()
	DirAccess.remove_absolute(tmp_db_path)
	DirAccess.remove_absolute(tmp_db_path + "-wal")
	DirAccess.remove_absolute(tmp_db_path + "-shm")

	# Live rollout anchors weekly growth to the actual census when it exceeds the configured base.
	var baseline_db_path := "/tmp/prime_hub_demo_baseline_%d.sqlite3" % Time.get_ticks_msec()
	var baseline_db = HubDbScript.new()
	assert(baseline_db.setup_at(baseline_db_path), "Baseline SQLite setup failed")
	var baseline_demo = HubDemographicsScript.new()
	assert(baseline_demo.setup(baseline_db), "Baseline demographics setup failed")
	var baseline_entities: Dictionary = {}
	for i in range(307):
		var baseline_id := "npc:baseline_%03d" % i
		baseline_entities[baseline_id] = {
			"eid": baseline_id,
			"kind": "npc",
			"active": i >= 300,
			"settlement_id": "lost_heaven",
		}
	var baseline_sync: Dictionary = baseline_demo.sync_population(baseline_entities, 211, null, baseline_db)
	assert(int(baseline_sync["active_npcs"]) == 307, "Resting residents must be included in rollout baseline")
	assert(int(baseline_sync["target_npcs"]) == 307, "Weekly growth must start from the actual live census")
	var baseline_week: Dictionary = baseline_demo.sync_population(baseline_entities, 323, null, baseline_db)
	assert(int(baseline_week["active_npcs"]) == 357, "First weekly increase must add 50 over a 307-resident baseline")
	baseline_db.wait_idle(5000)
	var reloaded_baseline_demo = HubDemographicsScript.new()
	assert(reloaded_baseline_demo.setup(baseline_db), "Reloading baseline schedule must succeed")
	assert(reloaded_baseline_demo.growth_start_population == 307, "Actual starting population must persist")
	assert(reloaded_baseline_demo.calculate_target_population(323) == 357, "Weekly target must persist from the live baseline")
	baseline_db.shutdown()
	DirAccess.remove_absolute(baseline_db_path)
	DirAccess.remove_absolute(baseline_db_path + "-wal")
	DirAccess.remove_absolute(baseline_db_path + "-shm")
	print("[PASS] demographics_selftest: weekly growth to 600, 8 settlements, LOD=%d, SQLite active=%d" % [remote, active_rows_count])
	quit(0)
