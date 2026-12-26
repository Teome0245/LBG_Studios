extends RefCounted
class_name HubDemographics
## Démographie planétaire de Scrapaltaï (croissance hebdomadaire, plafond 600),
## Tick LOD (> 250 m d'un joueur humain) et cycle de vie/dynasties dès J189.

const _HubPaths = preload("res://scripts/hub_paths.gd")
const HubDbScript = preload("res://scripts/hub_db.gd")

const COHORTS_PATH := "life/generative_cohorts.json"
const NPC_REGISTRY_PATH := "npc_registry.json"

const DEFAULT_TARGET_MAX := 600
const DEFAULT_BASE_POPULATION := 300
const MIN_LIFECYCLE_DAY := 189
const LOD_ACTIVE_RADIUS_M := 250.0
const SHUTTLE_INTERVAL_GAME_DAYS := 112
const NATURAL_OLD_AGE_DAYS := 1200
const ANCHOR_LIFE_EXPECTANCY_DAYS := 11520
const ANCHOR_SUCCESSION_START_DAY := 8640

# Ancres alignées au mètre près sur packages/prime-client/assets/maps/scrapaltai_planet_map.json
const SETTLEMENT_ANCHORS: Dictionary = {
	"lost_heaven": Vector3(4749.0, 0.15, -737.0),
	"mos_eisley": Vector3(-14000.0, 0.15, -4000.0),
	"outpost_zalem": Vector3(-7000.0, 0.15, -1000.0),
	"outpost_ksar": Vector3(6000.0, 0.15, -18000.0),
	"anchor_ridge": Vector3(7000.0, 0.15, 16000.0),
	"moisture_farm": Vector3(4500.0, 0.15, -8000.0),
	"canyon_camp": Vector3(11000.0, 0.15, -15000.0),
	"nomad_red_wind": Vector3(18000.0, 0.15, -10000.0),
}

# Quartiers internes de Lost Heaven pour répartir naturellement les habitants (zéro grappe empilée)
const LOST_HEAVEN_DISTRICTS: Array[Vector3] = [
	Vector3(4749.0, 0.15, -737.0), # Plaza centrale
	Vector3(4749.0, 0.15, -625.0), # Grand Marché
	Vector3(4749.0, 0.15, -845.0), # Auberge Nord
	Vector3(4910.0, 0.15, -737.0), # Cantina La Perle
	Vector3(4600.0, 0.15, -737.0), # Banque de Scrapaltaï
	Vector3(4495.0, 0.15, -737.0), # Port Spatial
	Vector3(4615.0, 0.15, -830.0), # Centre Médical
	Vector3(4895.0, 0.15, -830.0), # Hall d'Entraînement
	Vector3(5015.0, 0.15, -737.0), # Atelier Méca
]

const SETTLEMENT_PREFIXES: Dictionary = {
	"lost_heaven": "lh",
	"mos_eisley": "me",
	"outpost_zalem": "oz",
	"outpost_ksar": "ok",
	"anchor_ridge": "ar",
	"moisture_farm": "mf",
	"canyon_camp": "cc",
	"nomad_red_wind": "nrw",
}

const COLONIST_ROLES: Array[String] = [
	"artisan",
	"fermier",
	"prospecteur",
	"garde",
	"nomade",
	"marchand",
]

const DEFAULT_ANCHORS: Array[String] = [
	"npc:core3_barman_jax",
	"npc:capitaine_vael",
	"npc:mecanicien_soren",
	"npc:ancien_nadir",
]

var config: Dictionary = {}
var settlements: Array[String] = []
var anchor_npcs: Dictionary = {}
var registry_npcs: Array = []
var colonists_by_id: Dictionary = {}
var last_sync_day: int = 0
var last_shuttle_day: int = 0
var lifecycle_active: bool = false
var _next_oid: int = 50000
var growth_start_game_day: int = 0
var growth_start_population: int = 0
var anchor_offices: Dictionary = {}
const ANCHOR_OFFICES: Dictionary = {
	"npc:core3_barman_jax": {
		"office_id": "office:barman",
		"title": "Le Barman",
		"settlement": "lost_heaven",
		"preferred_role": "vendor",
	},
	"npc:capitaine_vael": {
		"office_id": "office:militia_commander",
		"title": "Commandant de la Milice",
		"settlement": "outpost_zalem",
		"preferred_role": "officier_milice",
	},
	"npc:mecanicien_soren": {
		"office_id": "office:chief_mechanic",
		"title": "Maître Mécanicien",
		"settlement": "outpost_zalem",
		"preferred_role": "mecanicien",
	},
	"npc:ancien_nadir": {
		"office_id": "office:ancient",
		"title": "Ancien",
		"settlement": "nomad_red_wind",
		"preferred_role": "chef_nomade",
	},
}


func setup(custom_db = null) -> bool:
	var loaded: Variant = _HubPaths.read_json(_HubPaths.data_file(COHORTS_PATH))
	config = loaded if typeof(loaded) == TYPE_DICTIONARY else {}

	settlements.clear()
	var phases: Dictionary = config.get("phases", {})
	var p4: Dictionary = phases.get("4", {})
	var cfg_s: Array = p4.get("settlements", [])
	for s in cfg_s:
		settlements.append(str(s))
	if settlements.is_empty():
		for k in SETTLEMENT_ANCHORS.keys():
			settlements.append(str(k))

	anchor_npcs.clear()
	var lcm: Dictionary = config.get("life_cycle_milestone", {})
	var le: Dictionary = lcm.get("life_expectancy", {})
	var cfg_anchors: Array = le.get("anchor_npcs_exempt_from_random_death", DEFAULT_ANCHORS)
	for a in cfg_anchors:
		anchor_npcs[str(a)] = true

	anchor_offices.clear()
	for anchor_id in ANCHOR_OFFICES.keys():
		var office: Dictionary = ANCHOR_OFFICES[anchor_id]
		anchor_offices[str(office["office_id"])] = {
			"office_id": str(office["office_id"]),
			"title": str(office["title"]),
			"anchor_npc_id": str(anchor_id),
			"settlement": str(office["settlement"]),
			"preferred_role": str(office["preferred_role"]),
			"holder_npc_id": str(anchor_id),
			"mentor_npc_id": "",
			"successor_npc_id": "",
			"succession_stage": "incumbent",
			"incumbent_birth_game_day": 1,
			"last_transition_game_day": 1,
		}

	var reg_raw: Variant = _HubPaths.read_json(_HubPaths.data_file(NPC_REGISTRY_PATH))
	if typeof(reg_raw) == TYPE_DICTIONARY and typeof(reg_raw.get("npcs", null)) == TYPE_ARRAY:
		registry_npcs = reg_raw["npcs"]
	else:
		registry_npcs = []

	_load_colonists_from_db(custom_db)
	_load_anchor_offices(custom_db)
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db != null and db.available:
		growth_start_game_day = int(db.meta_get("demographics.growth_start_game_day", "0"))
		growth_start_population = int(db.meta_get("demographics.growth_start_population", "0"))
	return true


func calculate_target_population(game_day: int) -> int:
	var max_cap: int = int(config.get("demographic_target", DEFAULT_TARGET_MAX))
	var configured_base: int = int(config.get("demographic_base_population", DEFAULT_BASE_POPULATION))
	var base_population: int = clampi(max(configured_base, growth_start_population), 0, max_cap)
	if game_day <= 14:
		return min(max_cap, 10)
	if game_day <= 21:
		return min(max_cap, 20)
	if game_day <= 28:
		return min(max_cap, 30)
	if game_day < MIN_LIFECYCLE_DAY:
		var initial_step_days: int = max(1, int(config.get("initial_growth_rate_game_days", 7)))
		var initial_step_npcs: int = max(1, int(config.get("initial_growth_rate_npcs_per_period", 10)))
		var initial_periods: int = int(floor(float(game_day - 28) / float(initial_step_days)))
		return mini(base_population, 30 + initial_periods * initial_step_npcs)
	if growth_start_game_day <= 0 or game_day <= growth_start_game_day:
		return base_population
	var step_days: int = max(1, int(config.get("growth_rate_game_days", 112)))
	var step_npcs: int = max(1, int(config.get("growth_rate_npcs_per_period", 50)))
	var elapsed_periods: int = int(floor(float(game_day - growth_start_game_day) / float(step_days)))
	return mini(max_cap, base_population + elapsed_periods * step_npcs)


func _ensure_growth_schedule(game_day: int, active_population: int, db) -> void:
	if growth_start_game_day > 0 and growth_start_population > 0:
		return
	var persisted_start := int(db.meta_get("demographics.growth_start_game_day", "0")) if db != null and db.available else 0
	var persisted_population := int(db.meta_get("demographics.growth_start_population", "0")) if db != null and db.available else 0
	growth_start_game_day = persisted_start if persisted_start > 0 else maxi(MIN_LIFECYCLE_DAY, game_day)
	var configured_base: int = int(config.get("demographic_base_population", DEFAULT_BASE_POPULATION))
	growth_start_population = persisted_population if persisted_population > 0 else maxi(configured_base, active_population)
	growth_start_population = mini(growth_start_population, int(config.get("demographic_target", DEFAULT_TARGET_MAX)))
	if db != null and db.available:
		if persisted_start <= 0:
			db.meta_set("demographics.growth_start_game_day", str(growth_start_game_day))
		if persisted_population <= 0:
			db.meta_set("demographics.growth_start_population", str(growth_start_population))


func active_phase_for_day(game_day: int) -> int:
	if game_day >= 29:
		return 4
	if game_day >= 22:
		return 3
	if game_day >= 15:
		return 2
	return 1


func is_anchor_npc(npc_id: String) -> bool:
	if anchor_npcs.has(npc_id):
		return true
	for office in anchor_offices.values():
		if str(office.get("holder_npc_id", "")) == npc_id or str(office.get("successor_npc_id", "")) == npc_id:
			return true
	return false


func is_npc_lod_remote(npc_pos: Vector3, human_positions: Array) -> bool:
	if human_positions.is_empty():
		return true
	for p in human_positions:
		if p is Vector3 and npc_pos.distance_to(p) <= LOD_ACTIVE_RADIUS_M:
			return false
	return true


func mark_resident_departed(
	entities: Dictionary,
	npc_id: String,
	status: String = "departed",
	custom_db = null,
	queue_write: bool = true
) -> bool:
	if status not in ["deceased", "departed"] or not entities.has(npc_id):
		return false
	var entity: Dictionary = entities[npc_id].duplicate(true)
	if str(entity.get("kind", "")) != "npc":
		return false
	entity["population_status"] = status
	entities[npc_id] = entity
	if colonists_by_id.has(npc_id):
		var resident: Dictionary = colonists_by_id[npc_id]
		resident["active"] = false
		var db = custom_db if custom_db != null else HubDbScript.get_shared()
		if queue_write and db != null and db.available:
			db.enqueue([_upsert_colonist_sql(resident)])
	return true


func _infer_settlement_from_zone(zone_label: String, fallback_idx: int) -> String:
	var z := zone_label.to_lower()
	if z.find("zalem") >= 0:
		return "outpost_zalem"
	if z.find("ksar") >= 0:
		return "outpost_ksar"
	if z.find("anchor") >= 0 or z.find("mine") >= 0:
		return "anchor_ridge"
	if z.find("ferme") >= 0 or z.find("humidit") >= 0:
		return "moisture_farm"
	if z.find("canyon") >= 0 or z.find("maraudeur") >= 0:
		return "canyon_camp"
	if z.find("vent rouge") >= 0 or z.find("nomad") >= 0:
		return "nomad_red_wind"
	if z.find("mos e") >= 0 or z.find("mos espa") >= 0:
		return "mos_eisley"
	if z.find("lost heaven") >= 0:
		return "lost_heaven"
	if settlements.is_empty():
		return "lost_heaven"
	return settlements[fallback_idx % settlements.size()]


func _deterministic_pos(settlement: String, idx: int) -> Vector3:
	var angle: float = float(idx) * 2.399963229728653
	if settlement == "lost_heaven":
		var hub: Vector3 = LOST_HEAVEN_DISTRICTS[idx % LOST_HEAVEN_DISTRICTS.size()]
		var lh_r: float = 14.0 + float((idx * 17) % 36)
		return Vector3(
			snappedf(hub.x + cos(angle) * lh_r, 0.1),
			hub.y,
			snappedf(hub.z + sin(angle) * lh_r, 0.1)
		)
	var base: Vector3 = SETTLEMENT_ANCHORS.get(settlement, SETTLEMENT_ANCHORS["lost_heaven"])
	var radius: float = 24.0 + float((idx * 29) % 136)
	return Vector3(
		snappedf(base.x + cos(angle) * radius, 0.1),
		base.y,
		snappedf(base.z + sin(angle) * radius, 0.1)
	)


func _make_npc_entity(
	eid: String,
	display_name: String,
	role: String,
	settlement: String,
	pos: Vector3,
	birth_day: int,
	credits: int = 40
) -> Dictionary:
	_next_oid += 1
	var office_title: String = ""
	var office_status: String = ""
	for office_id in anchor_offices.keys():
		var office: Dictionary = anchor_offices[office_id]
		if str(office["holder_npc_id"]) == eid:
			office_title = str(office["title"])
			office_status = "titulaire"
			if str(office["succession_stage"]) == "mentoring":
				office_status = "titulaire — mentorat"
			break
	return {
		"eid": eid,
		"oid": _next_oid,
		"kind": "npc",
		"population_status": "alive",
		"name": display_name,
		"role": role,
		"settlement_id": settlement,
		"office_title": office_title,
		"office_status": office_status,
		"pos": pos,
		"target": Vector3.ZERO,
		"speed": 3.5,
		"is_bot": false,
		"goal": "resident_work",
		"play_mode": "",
		"quest_id": "",
		"linger_until": 0.0,
		"stuck_ticks": 0,
		"home_x": pos.x,
		"home_z": pos.z,
		"wander_r": 55.0 if settlement == "lost_heaven" else 70.0,
		"ambient": "",
		"active": true,
		"lod_remote": settlement != "lost_heaven",
		"birth_game_day": birth_day,
		"lifecycle_stage": _stage_for_age(max(0, last_sync_day - birth_day)),
		"credits": credits,
		"materials": {"wood": 6, "stone": 4, "clay": 6, "fabric": 5, "rope": 4, "metal": 4, "tools": 2},
	}


func _stage_for_age(age_days: int) -> String:
	if age_days < 90:
		return "child"
	if age_days < 240:
		return "apprentice"
	if age_days < 960:
		return "maturity"
	return "elder"


func _initial_age_for_colonist(col_idx: int) -> int:
	# Pyramide des âges réaliste (≤ 1090 < NATURAL_OLD_AGE_DAYS = 1200)
	var bucket: int = posmod(col_idx * 7, 100)
	if bucket < 10:
		return 10 + posmod(col_idx * 13, 71) # child (10..80 j)
	if bucket < 30:
		return 100 + posmod(col_idx * 17, 131) # apprentice (100..230 j)
	if bucket < 88:
		return 260 + posmod(col_idx * 29, 641) # maturity (260..900 j)
	return 965 + posmod(col_idx * 19, 126) # elder (965..1090 j)


func relocate_colonist(
	entities: Dictionary,
	eid: String,
	new_settlement: String,
	new_pos: Vector3,
	custom_db = null
) -> bool:
	if not entities.has(eid):
		return false
	if not SETTLEMENT_ANCHORS.has(new_settlement):
		return false
	var ent: Dictionary = entities[eid]
	if str(ent.get("population_status", "alive")) in ["deceased", "departed"]:
		return false
	ent["settlement_id"] = new_settlement
	ent["pos"] = new_pos
	ent["target"] = Vector3.ZERO
	ent["home_x"] = new_pos.x
	ent["home_z"] = new_pos.z
	ent["wander_r"] = 55.0 if new_settlement == "lost_heaven" else 70.0
	entities[eid] = ent

	if colonists_by_id.has(eid):
		var c: Dictionary = colonists_by_id[eid]
		c["settlement"] = new_settlement
		c["pos_x"] = new_pos.x
		c["pos_y"] = new_pos.y
		c["pos_z"] = new_pos.z
		colonists_by_id[eid] = c
		var db = custom_db if custom_db != null else HubDbScript.get_shared()
		if db != null and db.available:
			db.enqueue([_upsert_colonist_sql(c)])
	return true


func sync_elder_mentorships(entities: Dictionary) -> Dictionary:
	# 1. Nettoyer les liens invalides
	var assigned_mentors: Dictionary = {} # candidate_eid -> elder_eid
	var elders: Array[String] = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		var alive: bool = str(e.get("population_status", "alive")) not in ["deceased", "departed"]
		if not alive:
			e["understudy_npc_id"] = ""
			e["mentor_npc_id"] = ""
			continue
		var stg: String = str(e.get("lifecycle_stage", _stage_for_age(max(0, last_sync_day - int(e.get("birth_game_day", 1))))))
		e["lifecycle_stage"] = stg
		if stg == "elder":
			elders.append(str(eid))
			var cur_u: String = str(e.get("understudy_npc_id", ""))
			var valid_u := false
			if cur_u != "" and cur_u != str(eid) and entities.has(cur_u):
				var ue: Dictionary = entities[cur_u]
				var u_alive: bool = str(ue.get("population_status", "alive")) not in ["deceased", "departed"]
				var u_stg: String = str(ue.get("lifecycle_stage", ""))
				if u_alive and (u_stg == "apprentice" or u_stg == "maturity") and not assigned_mentors.has(cur_u):
					valid_u = true
					assigned_mentors[cur_u] = str(eid)
					ue["mentor_npc_id"] = str(eid)
			if not valid_u:
				e["understudy_npc_id"] = ""
		else:
			e["understudy_npc_id"] = ""
			var cur_m: String = str(e.get("mentor_npc_id", ""))
			if cur_m != "" and (not entities.has(cur_m) or str(entities[cur_m].get("population_status", "alive")) in ["deceased", "departed"] or str(entities[cur_m].get("lifecycle_stage", "")) != "elder"):
				e["mentor_npc_id"] = ""

	# 2. Apparier chaque aîné sans binôme à un actif de la même colonie (priorité même rôle, non-ancre)
	elders.sort()
	var newly_paired := 0
	var mentored_count := 0
	var all_eids: Array = entities.keys()
	all_eids.sort()
	for elder_eid in elders:
		var elder: Dictionary = entities[elder_eid]
		if str(elder.get("understudy_npc_id", "")) != "":
			mentored_count += 1
			continue
		var e_set: String = str(elder.get("settlement_id", "lost_heaven"))
		var e_role: String = str(elder.get("role", ""))
		var best_cand := ""
		var best_score := -1
		for cand_v in all_eids:
			var cid: String = str(cand_v)
			if cid == elder_eid or assigned_mentors.has(cid):
				continue
			var c: Dictionary = entities[cid]
			if str(c.get("kind", "")) != "npc":
				continue
			if str(c.get("population_status", "alive")) in ["deceased", "departed"]:
				continue
			var c_stg: String = str(c.get("lifecycle_stage", ""))
			if c_stg != "apprentice" and c_stg != "maturity":
				continue
			var score := 0
			if str(c.get("settlement_id", "")) == e_set:
				score += 100
			if str(c.get("role", "")) == e_role and e_role != "":
				score += 20
			if not is_anchor_npc(cid):
				score += 10
			if c_stg == "apprentice":
				score += 5
			if score > best_score:
				best_score = score
				best_cand = cid
		if best_cand != "":
			elder["understudy_npc_id"] = best_cand
			entities[elder_eid] = elder
			var cand_ent: Dictionary = entities[best_cand]
			cand_ent["mentor_npc_id"] = elder_eid
			entities[best_cand] = cand_ent
			assigned_mentors[best_cand] = elder_eid
			newly_paired += 1
			mentored_count += 1
	return {
		"elder_count": elders.size(),
		"elder_mentored_count": mentored_count,
		"newly_paired": newly_paired,
	}


func _count_resident_npcs(entities: Dictionary) -> int:
	var n := 0
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("population_status", "alive")) in ["deceased", "departed"]:
			continue
		n += 1
	return n


func sync_population(entities: Dictionary, game_day: int, gen_mem = null, custom_db = null) -> Dictionary:
	last_sync_day = max(1, game_day)
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	var max_cap: int = max(0, int(config.get("demographic_target", DEFAULT_TARGET_MAX)))
	var spawned_now := 0
	var sql_batch: Array = []

	# Persist explicit departures so vacated resident slots can be refilled.
	for cid in colonists_by_id.keys():
		if not entities.has(cid):
			continue
		var current_entity: Dictionary = entities[cid]
		if str(current_entity.get("population_status", "alive")) not in ["deceased", "departed"]:
			continue
		var departed: Dictionary = colonists_by_id[cid]
		if bool(departed.get("active", true)):
			departed["active"] = false
			sql_batch.append(_upsert_colonist_sql(departed))

	# 1. Restaurer les colons déjà persistés en SQLite
	var current := _count_resident_npcs(entities)
	for cid in colonists_by_id.keys():
		if current >= max_cap:
			break
		var c: Dictionary = colonists_by_id[cid]
		if not bool(c.get("active", true)):
			continue
		if not entities.has(cid):
			var pos := Vector3(float(c.get("pos_x", 5150.0)), float(c.get("pos_y", 0.15)), float(c.get("pos_z", -850.0)))
			var ent := _make_npc_entity(
				cid,
				str(c.get("name", cid)),
				str(c.get("role", "colonist")),
				str(c.get("settlement", "lost_heaven")),
				pos,
				int(c.get("birth_game_day", 1)),
				int(c.get("credits", 40))
			)
			if typeof(c.get("materials", null)) == TYPE_DICTIONARY and not (c["materials"] as Dictionary).is_empty():
				ent["materials"] = (c["materials"] as Dictionary).duplicate(true)
			entities[cid] = ent
			spawned_now += 1
			current += 1

	current = _count_resident_npcs(entities)
	_ensure_growth_schedule(last_sync_day, current, db)
	var target: int = calculate_target_population(last_sync_day)

	# 2. Spawner d'abord les PNJ nommés de npc_registry.json manquants
	var reg_idx := 0
	for item in registry_npcs:
		if current >= target or current >= max_cap:
			break
		reg_idx += 1
		if typeof(item) != TYPE_DICTIONARY:
			continue
		var rid: String = str(item.get("id", "")).strip_edges()
		if rid.is_empty() or entities.has(rid):
			continue
		var rname: String = str(item.get("name", rid))
		var rrole: String = str(item.get("role", "colonist"))
		var rset: String = _infer_settlement_from_zone(str(item.get("zone", "")), reg_idx)
		var rpos: Vector3 = _deterministic_pos(rset, reg_idx)
		entities[rid] = _make_npc_entity(rid, rname, rrole, rset, rpos, 1, 80)
		colonists_by_id[rid] = _serialize_colonist(entities[rid])
		sql_batch.append(_upsert_colonist_sql(colonists_by_id[rid]))
		if gen_mem != null and gen_mem.has_method("register_npc_lifecycle"):
			gen_mem.register_npc_lifecycle(rid, "maturity", 1, "", "reg_" + rset)
		current += 1
		spawned_now += 1

	# 3. Compléter jusqu'à la cible démographique, sans dépasser le plafond
	var col_idx := 1
	var max_attempts := target + entities.size() + 64
	while current < target and current < max_cap and col_idx <= max_attempts:
		var settlement: String = settlements[(col_idx - 1) % settlements.size()]
		var prefix: String = str(SETTLEMENT_PREFIXES.get(settlement, "sc"))
		var cid := "npc:colonist_%s_%03d" % [prefix, col_idx]
		col_idx += 1
		if entities.has(cid):
			continue
		var role: String = COLONIST_ROLES[(col_idx - 1) % COLONIST_ROLES.size()]
		var cname := "Colon %s #%03d" % [prefix.to_upper(), col_idx - 1]
		var cpos: Vector3 = _deterministic_pos(settlement, col_idx)
		var birth_d: int = last_sync_day - _initial_age_for_colonist(col_idx)
		entities[cid] = _make_npc_entity(cid, cname, role, settlement, cpos, birth_d, 50)
		colonists_by_id[cid] = _serialize_colonist(entities[cid])
		sql_batch.append(_upsert_colonist_sql(colonists_by_id[cid]))
		if gen_mem != null and gen_mem.has_method("register_npc_lifecycle"):
			var stg := _stage_for_age(max(0, last_sync_day - birth_d))
			gen_mem.register_npc_lifecycle(cid, stg, birth_d, "", "dyn_" + settlement)
		current += 1
		spawned_now += 1

	# Migration douce pour les bases SQLite existantes (ex. .246 J440 sans aînés non-ancres)
	if last_sync_day >= 300:
		var has_non_anchor_elder := false
		for eid in entities.keys():
			var e_chk: Dictionary = entities[eid]
			if str(e_chk.get("kind", "")) != "npc" or is_anchor_npc(str(eid)):
				continue
			if str(e_chk.get("population_status", "alive")) in ["deceased", "departed"]:
				continue
			if str(e_chk.get("lifecycle_stage", "")) == "elder":
				has_non_anchor_elder = true
				break
		if not has_non_anchor_elder:
			for eid in entities.keys():
				if not colonists_by_id.has(eid) or is_anchor_npc(str(eid)):
					continue
				var e_mig: Dictionary = entities[eid]
				if str(e_mig.get("population_status", "alive")) in ["deceased", "departed"]:
					continue
				if int(e_mig.get("birth_game_day", 1)) <= last_sync_day - 100 and (abs(hash(str(eid))) % 10 == 0):
					var new_bd: int = last_sync_day - 980
					e_mig["birth_game_day"] = new_bd
					e_mig["lifecycle_stage"] = "elder"
					entities[eid] = e_mig
					var c_mig: Dictionary = colonists_by_id[eid]
					c_mig["birth_game_day"] = new_bd
					colonists_by_id[eid] = c_mig
					sql_batch.append(_upsert_colonist_sql(c_mig))

	if db != null and db.available and not sql_batch.is_empty():
		db.enqueue(sql_batch)

	_apply_anchor_offices(entities)
	sync_elder_mentorships(entities)
	if last_sync_day >= MIN_LIFECYCLE_DAY or current >= int(config.get("demographic_target", DEFAULT_TARGET_MAX)):
		lifecycle_active = true

	return {
		"ok": true,
		"game_day": last_sync_day,
		"target_npcs": target,
		"population_cap": max_cap,
		"growth_start_game_day": growth_start_game_day,
		"growth_start_population": growth_start_population,
		"active_npcs": current,
		"spawned_now": spawned_now,
		"lifecycle_active": lifecycle_active,
	}


func refresh_lod_flags(entities: Dictionary) -> int:
	var humans: Array = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		var k_str := str(e.get("kind", ""))
		if k_str == "human" or (k_str == "player" and not bool(e.get("is_bot", false))):
			humans.append(e.get("pos", Vector3.ZERO))
	var remote_count := 0
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		var remote := is_npc_lod_remote(e.get("pos", Vector3.ZERO), humans)
		e["lod_remote"] = remote
		if remote:
			remote_count += 1
	return remote_count


func _choose_anchor_successor(entities: Dictionary, office: Dictionary) -> String:
	var preferred_role: String = str(office.get("preferred_role", "colonist"))
	var settlement: String = str(office.get("settlement", "lost_heaven"))
	var candidates_preferred: Array[String] = []
	var candidates_settlement: Array[String] = []
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		var npc_id: String = str(eid)
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("population_status", "alive")) in ["deceased", "departed"]:
			continue
		if is_anchor_npc(npc_id) or str(e.get("office_title", "")) != "":
			continue
		var role: String = str(e.get("role", "colonist"))
		var npc_settlement: String = str(e.get("settlement_id", "lost_heaven"))
		if npc_settlement == settlement:
			candidates_settlement.append(npc_id)
			if role == preferred_role:
				candidates_preferred.append(npc_id)

	candidates_preferred.sort()
	candidates_settlement.sort()
	if not candidates_preferred.is_empty():
		return candidates_preferred[0]
	if not candidates_settlement.is_empty():
		return candidates_settlement[0]
	return ""


func _office_sql(office: Dictionary) -> String:
	var db_office_id := HubDbScript.escape_sql(str(office["office_id"]))
	var db_title := HubDbScript.escape_sql(str(office["title"]))
	var db_anchor := HubDbScript.escape_sql(str(office["anchor_npc_id"]))
	var db_settlement := HubDbScript.escape_sql(str(office["settlement"]))
	var db_holder := HubDbScript.escape_sql(str(office["holder_npc_id"]))
	var db_mentor := HubDbScript.escape_sql(str(office["mentor_npc_id"]))
	var db_successor := HubDbScript.escape_sql(str(office["successor_npc_id"]))
	var db_stage := HubDbScript.escape_sql(str(office["succession_stage"]))
	return (
		"INSERT OR REPLACE INTO anchor_offices"
		+ "(office_id,title,anchor_npc_id,settlement,holder_npc_id,mentor_npc_id,successor_npc_id,"
		+ "succession_stage,incumbent_birth_game_day,last_transition_game_day,meta_json) "
		+ "VALUES ('%s','%s','%s','%s','%s','%s','%s','%s',%d,%d,'{}');"
	) % [
		db_office_id,
		db_title,
		db_anchor,
		db_settlement,
		db_holder,
		db_mentor,
		db_successor,
		db_stage,
		int(office["incumbent_birth_game_day"]),
		int(office["last_transition_game_day"]),
	]


func _tick_anchor_offices(entities: Dictionary, game_day: int, gen_mem = null, custom_db = null) -> Dictionary:
	var mentoring := 0
	var transitioned := 0
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	var sql_batch: Array = []

	for office_id in anchor_offices.keys():
		var office: Dictionary = anchor_offices[office_id]
		var incumbent_id: String = str(office["holder_npc_id"])
		var incumbent: Dictionary = entities.get(incumbent_id, {})
		if not incumbent.is_empty():
			var birth_day: int = int(incumbent.get("birth_game_day", 1))
			var age: int = max(0, game_day - birth_day)
			office["incumbent_birth_game_day"] = birth_day

			if str(office["succession_stage"]) == "incumbent" and age >= ANCHOR_SUCCESSION_START_DAY:
				var successor_id: String = _choose_anchor_successor(entities, office)
				if successor_id != "":
					office["mentor_npc_id"] = incumbent_id
					office["successor_npc_id"] = successor_id
					office["holder_npc_id"] = incumbent_id
					office["succession_stage"] = "mentoring"
					office["last_transition_game_day"] = game_day
					var successor_candidate: Dictionary = entities[successor_id].duplicate(true)
					successor_candidate["mentor_npc_id"] = incumbent_id
					successor_candidate["successor_office_id"] = office_id
					successor_candidate["office_title"] = office["title"]
					successor_candidate["office_status"] = "élue — mentorat"
					entities[successor_id] = successor_candidate
					mentoring += 1
					if gen_mem != null and gen_mem.has_method("register_npc_lifecycle"):
						gen_mem.register_npc_lifecycle(successor_id, "maturity", int(entities[successor_id].get("birth_game_day", game_day)), incumbent_id, "office_" + office_id)

			if str(office["succession_stage"]) == "mentoring" and age >= ANCHOR_LIFE_EXPECTANCY_DAYS:
				var successor_holder_id: String = str(office.get("successor_npc_id", ""))
				if successor_holder_id != "" and entities.has(successor_holder_id):
					office["anchor_npc_id"] = successor_holder_id
					office["holder_npc_id"] = successor_holder_id
					office["mentor_npc_id"] = incumbent_id
					office["successor_npc_id"] = ""
					office["succession_stage"] = "incumbent"
					office["incumbent_birth_game_day"] = game_day
					office["last_transition_game_day"] = game_day
					var successor_holder: Dictionary = entities[successor_holder_id].duplicate(true)
					successor_holder["birth_game_day"] = game_day
					successor_holder["lifecycle_stage"] = "apprentice"
					successor_holder["office_title"] = office["title"]
					successor_holder["office_status"] = "titulaire"
					entities[successor_holder_id] = successor_holder
					var incumbent_previous: Dictionary = entities[incumbent_id].duplicate(true)
					incumbent_previous["office_status"] = "ancien titulaire"
					if office["title"] != "Ancien":
						incumbent_previous["office_title"] = "Ancien " + str(office["title"])
					else:
						incumbent_previous["office_title"] = "Ancien"
					entities[incumbent_id] = incumbent_previous
					transitioned += 1

		anchor_offices[office_id] = office
		sql_batch.append(_office_sql(office))

	if db != null and db.available and not sql_batch.is_empty():
		db.enqueue(sql_batch)
	return {"mentoring": mentoring, "transitioned": transitioned}


func _apply_anchor_offices(entities: Dictionary) -> void:
	for office_id in anchor_offices.keys():
		var office: Dictionary = anchor_offices[office_id]
		var holder_id: String = str(office.get("holder_npc_id", ""))
		if entities.has(holder_id):
			var holder: Dictionary = entities[holder_id].duplicate(true)
			holder["birth_game_day"] = int(office.get("incumbent_birth_game_day", holder.get("birth_game_day", 1)))
			holder["office_title"] = str(office.get("title", ""))
			holder["office_status"] = "titulaire"
			if str(office.get("succession_stage", "")) == "mentoring":
				holder["office_status"] = "titulaire — mentorat"
			entities[holder_id] = holder

		var successor_id: String = str(office.get("successor_npc_id", ""))
		if not successor_id.is_empty() and entities.has(successor_id):
			var successor: Dictionary = entities[successor_id].duplicate(true)
			successor["mentor_npc_id"] = holder_id
			successor["successor_office_id"] = office_id
			successor["office_title"] = str(office.get("title", ""))
			successor["office_status"] = "élu — mentorat"
			entities[successor_id] = successor


func tick_lifecycle_day(entities: Dictionary, game_day: int, gen_mem = null, custom_db = null) -> Dictionary:
	last_sync_day = max(1, game_day)
	var current := _count_resident_npcs(entities)
	if last_sync_day >= MIN_LIFECYCLE_DAY or current >= int(config.get("demographic_target", DEFAULT_TARGET_MAX)):
		lifecycle_active = true
	if not lifecycle_active:
		return {"lifecycle_active": false, "aged": 0, "retired": 0, "shuttle_arrivals": 0}

	var aged := 0
	var retired := 0
	var deceased := 0
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	var sql_batch: Array = []

	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("population_status", "alive")) in ["deceased", "departed"]:
			continue
		var birth_d: int = int(e.get("birth_game_day", 1))
		var age: int = max(0, last_sync_day - birth_d)
		var new_stage := _stage_for_age(age)
		if str(e.get("lifecycle_stage", "")) != new_stage:
			e["lifecycle_stage"] = new_stage
			aged += 1
		if age > NATURAL_OLD_AGE_DAYS and not is_anchor_npc(str(eid)):
			if colonists_by_id.has(eid):
				mark_resident_departed(entities, str(eid), "deceased", db, false)
				sql_batch.append(_upsert_colonist_sql(colonists_by_id[eid]))
				deceased += 1
				if gen_mem != null and gen_mem.has_method("record_death"):
					gen_mem.record_death(str(eid), last_sync_day, "natural_old_age")
			else:
				var renewed: Dictionary = e.duplicate(true)
				renewed["birth_game_day"] = last_sync_day
				renewed["lifecycle_stage"] = "apprentice"
				entities[eid] = renewed
				retired += 1
				if gen_mem != null and gen_mem.has_method("register_npc_lifecycle"):
					gen_mem.register_npc_lifecycle(str(eid), "apprentice", last_sync_day, "", "heir_" + str(eid))

	var shuttle_arrivals := 0
	if last_sync_day - last_shuttle_day >= SHUTTLE_INTERVAL_GAME_DAYS:
		last_shuttle_day = last_sync_day
		shuttle_arrivals = 1

	var anchor_office_changes: Dictionary = _tick_anchor_offices(entities, last_sync_day, gen_mem, db)
	var mentorships: Dictionary = sync_elder_mentorships(entities)

	if db != null and db.available and not sql_batch.is_empty():
		db.enqueue(sql_batch)

	return {
		"lifecycle_active": true,
		"aged": aged,
		"retired": retired,
		"deceased": deceased,
		"shuttle_arrivals": shuttle_arrivals,
		"mentorings": int(anchor_office_changes["mentoring"]),
		"office_transitions": int(anchor_office_changes["transitioned"]),
		"elder_mentored": int(mentorships["elder_mentored_count"]),
	}


func snapshot(entities: Dictionary, game_day: int) -> Dictionary:
	var by_settlement: Dictionary = {}
	for s in settlements:
		by_settlement[s] = 0
	var by_stage: Dictionary = {"child": 0, "apprentice": 0, "maturity": 0, "elder": 0}
	var active_npcs := 0
	var lod_remote_count := 0
	var elder_mentored_count := 0
	for eid in entities.keys():
		var e: Dictionary = entities[eid]
		if str(e.get("kind", "")) != "npc":
			continue
		if str(e.get("population_status", "alive")) in ["deceased", "departed"]:
			continue
		active_npcs += 1
		if bool(e.get("lod_remote", false)):
			lod_remote_count += 1
		var sid: String = str(e.get("settlement_id", "lost_heaven"))
		by_settlement[sid] = int(by_settlement.get(sid, 0)) + 1
		var stg: String = str(e.get("lifecycle_stage", _stage_for_age(max(0, game_day - int(e.get("birth_game_day", 1))))))
		by_stage[stg] = int(by_stage.get(stg, 0)) + 1
		if stg == "elder" and str(e.get("understudy_npc_id", "")) != "":
			elder_mentored_count += 1
	return {
		"ok": true,
		"game_day": game_day,
		"phase": active_phase_for_day(game_day),
		"target_npcs": calculate_target_population(game_day),
		"active_npcs": active_npcs,
		"population_cap": max(0, int(config.get("demographic_target", DEFAULT_TARGET_MAX))),
		"growth_start_game_day": growth_start_game_day,
		"growth_start_population": growth_start_population,
		"growth_rate_game_days": max(1, int(config.get("growth_rate_game_days", 112))),
		"growth_rate_npcs_per_period": max(1, int(config.get("growth_rate_npcs_per_period", 50))),
		"lod_remote_npcs": lod_remote_count,
		"lifecycle_active": lifecycle_active,
		"anchor_count": anchor_npcs.size(),
		"anchor_life_expectancy_game_days": ANCHOR_LIFE_EXPECTANCY_DAYS,
		"anchor_succession_start_game_days": ANCHOR_SUCCESSION_START_DAY,
		"anchor_offices": anchor_offices,
		"elder_count": int(by_stage["elder"]),
		"elder_mentored_count": elder_mentored_count,
		"by_stage": by_stage,
		"by_settlement": by_settlement,
	}


func _serialize_colonist(ent: Dictionary) -> Dictionary:
	var pos: Vector3 = ent.get("pos", Vector3(5150.0, 0.15, -850.0))
	return {
		"npc_id": str(ent.get("eid", "")),
		"name": str(ent.get("name", "")),
		"role": str(ent.get("role", "colonist")),
		"settlement": str(ent.get("settlement_id", "lost_heaven")),
		"pos_x": pos.x,
		"pos_y": pos.y,
		"pos_z": pos.z,
		"birth_game_day": int(ent.get("birth_game_day", 1)),
		"active": str(ent.get("population_status", "alive")) not in ["deceased", "departed"],
		"credits": int(ent.get("credits", 40)),
		"materials": ent.get("materials", {}),
	}


func _upsert_colonist_sql(c: Dictionary) -> String:
	var nid := HubDbScript.escape_sql(str(c.get("npc_id", "")))
	var nm := HubDbScript.escape_sql(str(c.get("name", "")))
	var role := HubDbScript.escape_sql(str(c.get("role", "colonist")))
	var set_id := HubDbScript.escape_sql(str(c.get("settlement", "lost_heaven")))
	var mats := HubDbScript.escape_sql(JSON.stringify(c.get("materials", {})))
	return (
		"INSERT OR REPLACE INTO world_colonists"
		+ "(npc_id, name, role, settlement, pos_x, pos_y, pos_z, birth_game_day, active, credits, materials_json) "
		+ "VALUES ('%s','%s','%s','%s',%f,%f,%f,%d,%d,%d,'%s');"
	) % [
		nid,
		nm,
		role,
		set_id,
		float(c.get("pos_x", 5150.0)),
		float(c.get("pos_y", 0.15)),
		float(c.get("pos_z", -850.0)),
		int(c.get("birth_game_day", 1)),
		1 if bool(c.get("active", true)) else 0,
		int(c.get("credits", 40)),
		mats,
	]


func _load_colonists_from_db(custom_db = null) -> void:
	colonists_by_id.clear()
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db == null or not db.available:
		return
	var rows: Array = db.query_rows(
		"SELECT npc_id, name, role, settlement, pos_x, pos_y, pos_z, birth_game_day, active, credits, materials_json FROM world_colonists WHERE active = 1;"
	)
	for r in rows:
		if typeof(r) != TYPE_DICTIONARY:
			continue
		var nid: String = str(r.get("npc_id", ""))
		if nid.is_empty():
			continue
		var mats: Variant = JSON.parse_string(str(r.get("materials_json", "{}")))
		colonists_by_id[nid] = {
			"npc_id": nid,
			"name": str(r.get("name", nid)),
			"role": str(r.get("role", "colonist")),
			"settlement": str(r.get("settlement", "lost_heaven")),
			"pos_x": float(r.get("pos_x", 5150.0)),
			"pos_y": float(r.get("pos_y", 0.15)),
			"pos_z": float(r.get("pos_z", -850.0)),
			"birth_game_day": int(r.get("birth_game_day", 1)),
			"active": int(r.get("active", 1)) == 1,
			"credits": int(r.get("credits", 40)),
			"materials": mats if typeof(mats) == TYPE_DICTIONARY else {},
		}


func _load_anchor_offices(custom_db = null) -> void:
	var db = custom_db if custom_db != null else HubDbScript.get_shared()
	if db == null or not db.available:
		return
	var rows: Array = db.query_rows(
		"SELECT office_id,title,anchor_npc_id,settlement,holder_npc_id,mentor_npc_id,successor_npc_id,succession_stage,incumbent_birth_game_day,last_transition_game_day FROM anchor_offices;"
	)
	for r in rows:
		if typeof(r) != TYPE_DICTIONARY:
			continue
		var office_id: String = str(r.get("office_id", "")).strip_edges()
		if office_id.is_empty():
			continue
		var persisted: Dictionary = {
			"office_id": office_id,
			"title": str(r.get("title", "")),
			"anchor_npc_id": str(r.get("anchor_npc_id", "")),
			"settlement": str(r.get("settlement", "lost_heaven")),
			"holder_npc_id": str(r.get("holder_npc_id", "")),
			"mentor_npc_id": str(r.get("mentor_npc_id", "")),
			"successor_npc_id": str(r.get("successor_npc_id", "")),
			"succession_stage": str(r.get("succession_stage", "incumbent")),
			"incumbent_birth_game_day": int(r.get("incumbent_birth_game_day", 1)),
			"last_transition_game_day": int(r.get("last_transition_game_day", 1)),
		}
		if anchor_offices.has(office_id):
			persisted["preferred_role"] = str(anchor_offices[office_id].get("preferred_role", "colonist"))
			anchor_offices[office_id] = persisted
