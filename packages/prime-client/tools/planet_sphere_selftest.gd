# planet_sphere_selftest.gd — Selftest headless Vue 3D unifiée (5 mondes, astres, désert filtré, VRM 0.x/1.0)
extends SceneTree

const PlanetCatalogRef := preload("res://scripts/planet_sphere/planet_catalog.gd")
const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/planet_sphere/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")
const CubeSphereTerrainRef := preload("res://scripts/planet_sphere/cube_sphere_terrain.gd")
const WorldGround3DRef := preload("res://scripts/world_ground_3d.gd")


func _fail(msg: String) -> void:
	printerr("[FAIL] planet_sphere_selftest: %s" % msg)
	quit(1)


func _write_synthetic_vrm(abs_path: String, is_vrm1: bool) -> bool:
	var ext_json := "{\"extensions\":{\"VRMC_vrm\":{}}}" if is_vrm1 else "{\"extensions\":{\"VRM\":{}}}"
	var json_bytes: PackedByteArray = ext_json.to_utf8_buffer()
	while json_bytes.size() % 4 != 0:
		json_bytes.append(0x20)
	var total_len: int = 12 + 8 + json_bytes.size()
	var f := FileAccess.open(abs_path, FileAccess.WRITE)
	if f == null:
		return false
	f.store_32(0x46546C67) # "glTF"
	f.store_32(2)
	f.store_32(total_len)
	f.store_32(json_bytes.size())
	f.store_32(0x4E4F534A) # "JSON"
	f.store_buffer(json_bytes)
	f.close()
	return true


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
		if absf(float(pdef["radius_m"]) * TAU - float(pdef["circumference_m"])) >= 0.05:
			_fail("Rayon/circonférence incohérents sur %s" % pid)
			return
		if (pdef.get("suns", []) as Array).is_empty():
			_fail("Aucun soleil sur %s" % pid)
			return

	# 2. Couleur désert Scrapaltaï filtrée (plus de vert fluo autour de Lost Heaven)
	var sampler: TerrainSamplerRef = TerrainSamplerRef.new()
	var lh_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(4749.0, -737.0)
	var lh_basis: Basis = PlanetMathRef.basis_from_up(lh_dir)
	for off in [Vector2.ZERO, Vector2(0.01, 0.0), Vector2(-0.01, 0.0), Vector2(0.0, 0.01), Vector2(0.0, -0.01)]:
		var d: Vector3 = (lh_dir + lh_basis.x * off.x + lh_basis.z * off.y).normalized()
		var h: float = sampler.sample_height(d)
		var col: Color = sampler.sample_color(d, h, 0.05)
		if col.r <= col.g or col.g >= 0.72:
			_fail("Couleur Scrapaltaï non désertique détectée : %s (off=%s)" % [str(col), str(off)])
			return

	# 3. Validation CDLOD 2 surfaces + jupes CULL_DISABLED + multi-rayons
	var origin: SphereOrigin64Ref = SphereOrigin64Ref.new()
	var terrain: CubeSphereTerrainRef = CubeSphereTerrainRef.new()
	root.add_child(terrain)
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
	terrain.queue_free()

	# 4. Vue 3D unifiée WorldGround3D + Fix orientation VRM 0.x / 1.0
	var wg: SubViewportContainer = WorldGround3DRef.new()
	root.add_child(wg)

	if int(wg._sphere_terrain.get_stats()["collider_count"]) != 0:
		_fail("WorldGround3D doit désactiver les colliders BVH terrain (%s)" % str(wg._sphere_terrain.get_stats()))
		return

	# Test synthétique GLB/VRM (indépendant des .vrm gitignorés sur GitHub Actions)
	var ticks: int = Time.get_ticks_msec()
	var tmp_v1 := "/tmp/lbg_selftest_vrm1_%d.vrm" % ticks
	var tmp_v0 := "/tmp/lbg_selftest_vrm0_%d.vrm" % ticks
	if not _write_synthetic_vrm(tmp_v1, true) or not _write_synthetic_vrm(tmp_v0, false):
		_fail("Impossible de créer les fichiers VRM synthétiques de test")
		return
	var syn_v1_ok: bool = wg._vrm_is_vrm1(tmp_v1)
	var syn_v0_ok: bool = not wg._vrm_is_vrm1(tmp_v0)
	DirAccess.remove_absolute(tmp_v1)
	DirAccess.remove_absolute(tmp_v0)
	if not syn_v1_ok:
		_fail("VRM synthétique 1.0 doit être détecté VRM 1.0")
		return
	if not syn_v0_ok:
		_fail("VRM synthétique 0.x doit être détecté VRM 0.x")
		return

	# Vérifications optionnelles sur les vrais .vrm locaux (absents / gitignorés en CI)
	for vcheck in [
		{"path": "res://assets/avatars/Compagnon.vrm", "expect_v1": true},
		{"path": "res://assets/avatars/NeonNeko.vrm", "expect_v1": true},
		{"path": "res://assets/avatars/Greeny.vrm", "expect_v1": false},
		{"path": "res://assets/avatars/Mia.vrm", "expect_v1": false},
		{"path": "res://assets/avatars/Child_Girl_Scrapaltai.vrm", "expect_v1": true},
		{"path": "res://assets/avatars/Child_Boy_Scrapaltai.vrm", "expect_v1": true},
		{"path": "res://assets/avatars/Elder_Woman_Scrapaltai.vrm", "expect_v1": true},
		{"path": "res://assets/avatars/Elder_Man_Scrapaltai.vrm", "expect_v1": true},
	]:
		var vp: String = str(vcheck["path"])
		if not FileAccess.file_exists(ProjectSettings.globalize_path(vp)):
			continue
		var expect_v1: bool = bool(vcheck["expect_v1"])
		if wg._vrm_is_vrm1(vp) != expect_v1:
			_fail("%s doit être détecté VRM %s" % [vp, "1.0" if expect_v1 else "0.x"])
			return

	# Sélection logique par lifecycle_stage : pools vérifiés inconditionnellement,
	# résultat de _pick_vrm_path_for_entity vérifié selon la présence disque des .vrm
	if wg.NPC_CHILD_VRM_POOL.is_empty():
		_fail("NPC_CHILD_VRM_POOL vide")
		return
	var has_child_vrm := false
	for p in wg.NPC_CHILD_VRM_POOL:
		if not str(p).contains("Child_"):
			_fail("Entrée NPC_CHILD_VRM_POOL invalide : %s" % str(p))
			return
		if FileAccess.file_exists(p):
			has_child_vrm = true
	if wg.NPC_ELDER_VRM_POOL.is_empty():
		_fail("NPC_ELDER_VRM_POOL vide")
		return
	var has_elder_vrm := false
	for p in wg.NPC_ELDER_VRM_POOL:
		if not str(p).contains("Elder_"):
			_fail("Entrée NPC_ELDER_VRM_POOL invalide : %s" % str(p))
			return
		if FileAccess.file_exists(p):
			has_elder_vrm = true

	var child_pick: String = wg._pick_vrm_path_for_entity(42, "npc", "child")
	if has_child_vrm:
		if not child_pick.contains("Child_"):
			_fail("Sélection child invalide : %s" % child_pick)
			return
		var child_tmpl: Node3D = wg._get_or_load_vrm_template(child_pick)
		if child_tmpl == null:
			_fail("Impossible de charger le VRM enfant %s" % child_pick)
			return
		var child_skel: Skeleton3D = child_tmpl.find_child("*Skeleton3D*", true, false) as Skeleton3D
		var child_bones: Dictionary = wg._extract_vrm_bones(child_skel)
		if int(child_bones.get("l_arm", -1)) < 0 or int(child_bones.get("r_arm", -1)) < 0 or int(child_bones.get("l_leg", -1)) < 0 or int(child_bones.get("r_leg", -1)) < 0:
			_fail("Mapping os MPFB2 incomplet sur %s : %s" % [child_pick, str(child_bones)])
			return
	var elder_pick: String = wg._pick_vrm_path_for_entity(42, "npc", "elder")
	if has_elder_vrm and not elder_pick.contains("Elder_"):
		_fail("Sélection elder invalide : %s" % elder_pick)
		return

	if wg.get_current_planet_id() != "scrapaltai" or not wg._city_root.visible:
		_fail("WorldGround3D doit démarrer sur Scrapaltaï avec LostHeavenCity3D visible")
		return

	# Collage exact sur la courbure sphérique (zéro bâtiment/PNJ/trace à Y=0 à 500 m)
	var y0: float = wg.sample_ground_y_local(0.0, 0.0)
	if absf(y0 + 0.04) >= 0.05:
		_fail("sample_ground_y_local(0, 0) attendu ≈ -0.04, obtenu %f" % y0)
		return
	var y500: float = wg.sample_ground_y_local(500.0, 0.0)
	if y500 >= -5.5 or y500 <= -7.0:
		_fail("sample_ground_y_local(500, 0) hors plage courbure (-7.0..-5.5) : %f" % y500)
		return
	var far_bldg_checked: int = 0
	for ch in wg._city_root.get_children():
		if ch.name.begins_with("Building_") and ch is Node3D:
			var bp: Vector3 = (ch as Node3D).position
			if Vector2(bp.x, bp.z).length() > 250.0:
				far_bldg_checked += 1
				if absf(bp.y) < 0.5:
					_fail("Bâtiment lointain %s encore collé à Y=0 (%s)" % [ch.name, str(bp)])
					return
	if far_bldg_checked == 0:
		_fail("Aucun bâtiment lointain (>250 m) trouvé dans LostHeavenCity3D")
		return

	wg.configure_planet_3d("khar_zuun")
	if wg.get_current_planet_id() != "khar_zuun" or wg._city_root.visible or not wg._arrival_pad.visible:
		_fail("Switch vers Khar'Zuun doit masquer Lost Heaven et afficher la plateforme d'arrivée")
		return
	if not bool(wg.get_celestial_summary()["has_gas_giant"]):
		_fail("Géante gazeuse Tana-Prime absente sur Khar'Zuun")
		return

	wg.configure_planet_3d("terre_one")
	if not bool(wg.get_celestial_summary()["has_orbital_ring"]):
		_fail("Anneau orbital absent sur Terre-One")
		return

	wg.configure_planet_3d("scrapaltai")
	if not wg._city_root.visible or wg._arrival_pad.visible:
		_fail("Retour Scrapaltaï doit réafficher LostHeavenCity3D")
		return

	# Téléportation vers une colonie hors Lost Heaven (re-ancrage tangent + retour au sol)
	var other_site: Dictionary = {}
	var lh_site: Dictionary = {}
	for s in wg._sphere_sampler.get_settlements():
		var sid: String = str(s.get("id", ""))
		if sid == "city:lost_heaven":
			lh_site = s
		elif sid == "city:ksar_nomade" or other_site.is_empty():
			other_site = s
	if other_site.is_empty() or lh_site.is_empty():
		_fail("Colonies Lost Heaven / autre site introuvables pour test téléportation")
		return
	wg.teleport_to_site_3d(other_site)
	if wg._player_node.position.length() >= 2.0 or wg.is_flight_mode:
		_fail("Téléportation site doit re-ancrer au sol : pos=%s flight=%s" % [str(wg._player_node.position), str(wg.is_flight_mode)])
		return
	if wg._city_root.visible or not wg._arrival_pad.visible:
		_fail("Téléportation hors Lost Heaven doit masquer LostHeavenCity3D et afficher _arrival_pad")
		return
	if absf(wg.sample_ground_y_local(0.0, 0.0) + 0.04) >= 0.05:
		_fail("Sol re-ancré hors Lost Heaven invalide : %f" % wg.sample_ground_y_local(0.0, 0.0))
		return
	wg.teleport_to_site_3d(lh_site)
	if not wg._city_root.visible or wg._arrival_pad.visible:
		_fail("Retour téléportation Lost Heaven doit réafficher LostHeavenCity3D")
		return
	wg.queue_free()

	print(
		"PLANET_SPHERE_SELFTEST_PASS (unified WorldGround3D, planets=5, sc=%d/%d, desert_ok, vrm_0x_1x_ok)"
		% [int(st_sc["leaf_count"]), int(st_sc["collider_count"])]
	)
	quit(0)
