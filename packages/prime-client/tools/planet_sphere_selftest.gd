# planet_sphere_selftest.gd — Selftest headless du système multi-planètes 3D (5 mondes + astres)
extends SceneTree

const PlanetCatalogRef := preload("res://scripts/planet_sphere/planet_catalog.gd")
const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/planet_sphere/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")
const CubeSphereTerrainRef := preload("res://scripts/planet_sphere/cube_sphere_terrain.gd")
const ExplorerRef := preload("res://scripts/planet_sphere/planet_sphere_explorer_3d.gd")


func _fail(msg: String) -> void:
	printerr("[FAIL] planet_sphere_selftest: %s" % msg)
	quit(1)


func _init() -> void:
	# 1. Catalogue 5 planètes canon + soleils/lunes/géante/anneau
	var ids: Array[String] = PlanetCatalogRef.get_planet_ids()
	if ids.size() != 5:
		_fail("Attendu 5 planètes, obtenu %d" % ids.size())
		return
	for pid in ["scrapaltai", "arvandor", "khar_zuun", "mor_valoth", "terre_one"]:
		if not PlanetCatalogRef.PLANETS.has(pid):
			_fail("Planète manquante : %s" % pid)
			return
		var pdef: Dictionary = PlanetCatalogRef.get_planet(pid)
		var r_m: float = float(pdef["radius_m"])
		var c_m: float = float(pdef["circumference_m"])
		if absf(r_m * TAU - c_m) >= 0.05:
			_fail("Rayon/circonférence incohérents sur %s" % pid)
			return
		if (pdef.get("suns", []) as Array).is_empty():
			_fail("Aucun soleil sur %s" % pid)
			return
	if (PlanetCatalogRef.get_planet("scrapaltai")["suns"] as Array).size() != 2:
		_fail("Scrapaltaï doit avoir un soleil binaire")
		return
	if not PlanetCatalogRef.get_planet("khar_zuun").has("gas_giant"):
		_fail("Khar'Zuun doit avoir une géante gazeuse mère")
		return
	if not bool(PlanetCatalogRef.get_planet("terre_one").get("orbital_ring", false)):
		_fail("Terre-One doit avoir un anneau orbital")
		return

	# 2. Validation CDLOD multi-rayons + 2 surfaces (terrain + jupes CULL_DISABLED)
	var origin: SphereOrigin64Ref = SphereOrigin64Ref.new()
	var sampler: TerrainSamplerRef = TerrainSamplerRef.new()
	var terrain: CubeSphereTerrainRef = CubeSphereTerrainRef.new()
	root.add_child(terrain)

	var lh_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(4749.0, -737.0)
	origin.set_default_radius(sampler.get_planet_radius())
	origin.set_origin_from_dir(lh_dir, sampler.get_planet_radius() + sampler.sample_height(lh_dir) + 2.0)
	terrain.setup(sampler, origin)
	terrain.update_lod(Vector3.ZERO, true)
	var st_sc: Dictionary = terrain.get_stats()
	if int(st_sc["surface_count"]) != 2 or not bool(st_sc["skirt_cull_disabled"]):
		_fail("Terrain CDLOD doit avoir 2 surfaces et jupes CULL_DISABLED (%s)" % str(st_sc))
		return
	if int(st_sc["leaf_count"]) <= 6 or int(st_sc["leaf_count"]) >= 450 or int(st_sc["collider_count"]) <= 0:
		_fail("Scrapaltaï LOD hors plage : %s" % str(st_sc))
		return
	if not terrain.verify_outward_winding():
		_fail("Winding inversé sur Scrapaltaï")
		return

	# Switch dynamique Khar'Zuun (R = 12.73 km)
	var kz: Dictionary = PlanetCatalogRef.get_planet("khar_zuun")
	sampler.configure_planet(kz)
	origin.set_default_radius(sampler.get_planet_radius())
	var kz_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(0.0, 0.0)
	origin.set_origin_from_dir(kz_dir, sampler.get_planet_radius() + sampler.sample_height(kz_dir) + 2.0)
	terrain.setup(sampler, origin)
	terrain.update_lod(Vector3.ZERO, true)
	if not terrain.verify_outward_winding() or int(terrain.get_stats()["collider_count"]) <= 0:
		_fail("Khar'Zuun terrain invalide")
		return

	# Switch dynamique Terre-One (R = 22.92 km) + test orbite 35 km
	var to: Dictionary = PlanetCatalogRef.get_planet("terre_one")
	sampler.configure_planet(to)
	origin.set_default_radius(sampler.get_planet_radius())
	var to_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(1500.0, -2500.0)
	origin.set_origin_from_dir(to_dir, sampler.get_planet_radius() + 35000.0)
	terrain.setup(sampler, origin)
	terrain.update_lod(Vector3.ZERO, true)
	var st_orb: Dictionary = terrain.get_stats()
	if int(st_orb["leaf_count"]) >= 96 or int(st_orb["collider_count"]) != 0:
		_fail("Terre-One orbite 35 km invalide : %s" % str(st_orb))
		return
	terrain.queue_free()

	# 3. Explorateur complet (activation, switch mondes, astres, fermeture)
	var explorer: SubViewportContainer = ExplorerRef.new()
	root.add_child(explorer)
	explorer.set_active(true, "scrapaltai")
	if not explorer.stretch:
		_fail("Explorer stretch doit être true")
		return
	if explorer._viewport == null or explorer._viewport.size.x < 640 or explorer._viewport.size.y < 360:
		_fail("SubViewport explorer trop petit : %s" % str(explorer._viewport.size if explorer._viewport else Vector2i.ZERO))
		return
	if explorer._player == null or explorer._player.get_camera() == null or not explorer._player.get_camera().current:
		_fail("Caméra joueur explorer non active")
		return
	var sum_sc: Dictionary = explorer.get_celestial_summary()
	if int(sum_sc["suns_count"]) != 2 or int(sum_sc["moons_count"]) != 2 or int(sum_sc["sister_planets_count"]) != 4:
		_fail("Astres Scrapaltaï invalides : %s" % str(sum_sc))
		return
	explorer.switch_planet("arvandor")
	if explorer.get_current_planet_id() != "arvandor":
		_fail("Switch vers Arvandor échoué")
		return
	explorer.switch_planet("khar_zuun")
	if not bool(explorer.get_celestial_summary()["has_gas_giant"]):
		_fail("Géante Tana-Prime absente sur Khar'Zuun")
		return
	explorer.switch_planet("mor_valoth")
	if int(explorer.get_celestial_summary()["moons_count"]) != 2:
		_fail("Mor-Valoth doit avoir 2 lunes")
		return
	explorer.switch_planet("terre_one")
	if not bool(explorer.get_celestial_summary()["has_orbital_ring"]):
		_fail("Anneau orbital absent sur Terre-One")
		return
	explorer.set_active(false)
	if explorer.is_active():
		_fail("Explorer devrait être inactif après set_active(false)")
		return
	explorer.queue_free()

	print(
		"PLANET_SPHERE_SELFTEST_PASS (planets=5, sc=%d/%d, orb=%d/%d, 2surf+skirts=OK)"
		% [int(st_sc["leaf_count"]), int(st_sc["collider_count"]), int(st_orb["leaf_count"]), int(st_orb["collider_count"])]
	)
	quit(0)
