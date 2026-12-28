extends SceneTree
## Selftest Headless — Palier 1 : planning universel par phase de vie + mobilité inter-villes Scrapaltaï.

const HubDemographicsScript = preload("res://scripts/hub_demographics.gd")
const HubLifeScript = preload("res://scripts/hub_life.gd")
const HubIntercityMobilityScript = preload("res://scripts/hub_intercity_mobility.gd")
const HubTrailsScript = preload("res://scripts/hub_trails.gd")
const HubWikiScript = preload("res://scripts/hub_wiki.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")


class FakeClock:
	var game_day: int = 440
	var game_hour: float = 12.0


class FakeSim:
	var entities: Dictionary = {}
	var demographics = null
	var trails = null
	var world_clock = null


var _active_db = null
var _active_db_path := ""


func _cleanup_db() -> void:
	if _active_db != null:
		_active_db.shutdown()
		_active_db = null
	HubDbScript.shutdown_shared()
	if _active_db_path != "":
		DirAccess.remove_absolute(_active_db_path)
		DirAccess.remove_absolute(_active_db_path + "-wal")
		DirAccess.remove_absolute(_active_db_path + "-shm")
		_active_db_path = ""


func _fail(msg: String) -> void:
	printerr("[FAIL] life_mobility_selftest: %s" % msg)
	_cleanup_db()
	quit(1)


func _init() -> void:
	HubWikiScript.clear_rumors()
	var tmp_db_path := "/tmp/prime_hub_life_mob_%d.sqlite3" % Time.get_ticks_msec()
	var db = HubDbScript.new()
	if not db.setup_at(tmp_db_path):
		_fail("SQLite setup_at failed")
		return
	_active_db = db
	_active_db_path = tmp_db_path

	var demo = HubDemographicsScript.new()
	if not demo.setup(db):
		_fail("HubDemographics setup failed")
		return

	var sim := FakeSim.new()
	sim.world_clock = FakeClock.new()
	sim.demographics = demo
	sim.trails = HubTrailsScript.new()
	sim.trails.setup(440, db)

	# 1. Population complète à J440 (~410 PNJ)
	var sync_res: Dictionary = demo.sync_population(sim.entities, 440, null, db)
	var pop_count: int = int(sync_res.get("active_npcs", 0))
	if pop_count < 300:
		_fail("Population trop faible : %d" % pop_count)
		return

	var demo_snap: Dictionary = demo.snapshot(sim.entities, 440)
	var by_stage: Dictionary = demo_snap.get("by_stage", {})
	if int(by_stage.get("child", 0)) <= 0 or int(by_stage.get("elder", 0)) <= 0:
		_fail("Pyramide des âges incomplète : %s" % str(by_stage))
		return

	# Tous les aînés doivent avoir un binôme actif (understudy_npc_id)
	var elder_total := 0
	var elder_paired := 0
	for eid in sim.entities.keys():
		var e: Dictionary = sim.entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("lifecycle_stage", "")) == "elder":
			elder_total += 1
			if str(e.get("understudy_npc_id", "")) != "":
				elder_paired += 1
	if elder_total == 0 or elder_paired != elder_total:
		_fail("Aînés sans binôme : %d/%d" % [elder_paired, elder_total])
		return

	# 2. Planning universel via HubLife
	var life = HubLifeScript.new()
	life.setup({
		"plaza": Vector3(4749.0, 0.15, -737.0),
		"market": Vector3(4749.0, 0.15, -625.0),
		"cantina": Vector3(4910.0, 0.15, -737.0),
		"inn": Vector3(4749.0, 0.15, -845.0),
		"artisan": Vector3(5015.0, 0.15, -737.0),
		"warehouse": Vector3(5000.0, 0.15, -780.0),
		"dock": Vector3(4495.0, 0.15, -737.0),
		"lodge_w": Vector3(4650.0, 0.15, -760.0),
		"lodge_n": Vector3(4749.0, 0.15, -880.0),
		"lodge_e": Vector3(4850.0, 0.15, -760.0),
		"lodge_s": Vector3(4749.0, 0.15, -620.0),
	})
	var now: float = Time.get_unix_time_from_system()
	var added: int = life.sync_population_schedules(sim.entities, now, 12.0)
	var lstats: Dictionary = life.stats()
	if int(lstats.get("npc_scheduled", 0)) < pop_count or added <= 0:
		_fail("Planning universel insuffisant : added=%d stats=%s pop=%d" % [added, str(lstats), pop_count])
		return
	if int(lstats.get("elder_mentored", 0)) != elder_total:
		_fail("elder_mentored mismatch : %d != %d" % [int(lstats.get("elder_mentored", 0)), elder_total])
		return

	# Aucun child en work ; proportion leisure > work pour les elders
	var elder_work := 0
	var elder_leisure := 0
	var child_work := 0
	for eid in life._sched.keys():
		var sch: Dictionary = life._sched[eid]
		if str(sch.get("kind", "")) != "resident":
			continue
		var stg: String = str(sch.get("lifecycle_stage", ""))
		var ph: String = str(sch.get("phase", ""))
		if stg == "child" and ph == "work":
			child_work += 1
		elif stg == "elder":
			if ph == "work":
				elder_work += 1
			elif ph == "leisure":
				elder_leisure += 1
	if child_work > 0:
		_fail("Enfant affecté à work : %d" % child_work)
		return
	if elder_leisure <= elder_work:
		_fail("Aînés doivent avoir plus de loisir que de travail (leisure=%d work=%d)" % [elder_leisure, elder_work])
		return

	# Vérifier que tick_life n'écrase pas un PNJ en voyage inter-villes
	var traveler_test_eid := ""
	for eid in life._sched.keys():
		var sch: Dictionary = life._sched[eid]
		if str(sch.get("kind", "")) == "resident" and str(sch.get("lifecycle_stage", "")) == "maturity":
			traveler_test_eid = str(eid)
			break
	if traveler_test_eid == "":
		_fail("Aucun adulte trouvé pour test non-écrasement")
		return
	sim.entities[traveler_test_eid]["goal"] = "intercity_travel"
	life._sched[traveler_test_eid]["phase_until"] = now - 5.0
	life.tick_life(sim.entities, now + 10.0, 12.0)
	if str(sim.entities[traveler_test_eid].get("goal", "")) != "intercity_travel":
		_fail("tick_life a écrasé un voyageur inter-villes !")
		return
	sim.entities[traveler_test_eid]["goal"] = "resident_work"

	# 3. Mobilité inter-villes (HubIntercityMobility)
	var mob = HubIntercityMobilityScript.new()
	mob.setup(sim)
	var trails_before: int = sim.trails.cells.size()
	mob.tick(sim, 0.5)
	var msnap0: Dictionary = mob.snapshot(true)
	if int(msnap0.get("active_travelers", 0)) != mob.MAX_ACTIVE_TRAVELERS:
		_fail("Attendu %d voyageurs actifs, obtenu %d" % [mob.MAX_ACTIVE_TRAVELERS, int(msnap0.get("active_travelers", 0))])
		return

	# Avancer suffisamment pour terminer plusieurs trajets (incluant au moins 1 migration)
	for _i in range(400):
		mob.tick(sim, 10.0)
	var msnap1: Dictionary = mob.snapshot(true)
	if int(msnap1.get("completed_trips", 0)) <= 0:
		_fail("Aucun trajet terminé : %s" % str(msnap1))
		return
	if int(msnap1.get("migrations", 0)) <= 0:
		_fail("Aucune migration exécutée : %s" % str(msnap1))
		return
	if int(msnap1.get("rumors_delivered", 0)) <= 0 or HubWikiScript.get_rumors(5).is_empty():
		_fail("Aucune rumeur inter-villes déposée dans HubWiki")
		return
	if sim.trails.cells.size() <= trails_before:
		_fail("Les voyageurs n'ont laissé aucune trace dans HubTrails (%d -> %d)" % [trails_before, sim.trails.cells.size()])
		return

	_cleanup_db()

	print(
		"LIFE_MOBILITY_SELFTEST_PASS (pop=%d, scheduled=%d, child_work=0, elders=%d/%d leis=%d>work=%d, trips=%d, migrations=%d, rumors=%d, trails=%d->%d)"
		% [
			pop_count,
			int(lstats["npc_scheduled"]),
			elder_paired,
			elder_total,
			elder_leisure,
			elder_work,
			int(msnap1["completed_trips"]),
			int(msnap1["migrations"]),
			int(msnap1["rumors_delivered"]),
			trails_before,
			sim.trails.cells.size(),
		]
	)
	quit(0)
