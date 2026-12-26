# test_giant_sphere.gd — Selftest Godot headless pour Scrapaltaï Sphère Géante 3D (Option B)
extends SceneTree

const PlanetMathRef := preload("res://scripts/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_terrain_sampler.gd")
const CubeSphereTerrainRef := preload("res://scripts/cube_sphere_terrain.gd")


func _fail(msg: String) -> void:
	printerr("FAIL: " + msg)
	quit(1)


func _init() -> void:
	# 1. Constantes physiques exactes
	if not is_equal_approx(PlanetMathRef.PLANET_CIRCUMFERENCE_M, 128000.0):
		_fail("Circonférence invalide : %f" % PlanetMathRef.PLANET_CIRCUMFERENCE_M)
		return
	if absf(PlanetMathRef.PLANET_RADIUS_M - 20371.8327) >= 0.01:
		_fail("Rayon invalide : %f" % PlanetMathRef.PLANET_RADIUS_M)
		return
	if absf(PlanetMathRef.PLANET_DIAMETER_M - 40743.6654) >= 0.02:
		_fail("Diamètre invalide : %f" % PlanetMathRef.PLANET_DIAMETER_M)
		return

	# 2. Aller-retour projection 360° + basis_from_up main droite
	var test_coords := [
		["Lost Heaven", Vector2(4749.0, -737.0)],
		["Zalem", Vector2(-18000.0, 3000.0)],
		["Anchor-Ridge", Vector2(7000.0, 16000.0)],
	]
	for item in test_coords:
		var name_s: String = item[0]
		var xz: Vector2 = item[1]
		var dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(xz.x, xz.y)
		var back: Vector2 = PlanetMathRef.sphere_dir_to_world_xz(dir)
		var err: float = back.distance_to(xz)
		if err >= 1.0:
			_fail("Erreur projection 360° %s = %f m" % [name_s, err])
			return
		var b: Basis = PlanetMathRef.basis_from_up(dir)
		if b.determinant() <= 0.99:
			_fail("basis_from_up det invalide sur %s : %f" % [name_s, b.determinant()])
			return
		if b.y.dot(dir) <= 0.999:
			_fail("basis_from_up Y non aligné sur %s" % name_s)
			return

	# Vérification pôle Nord
	var b_pole: Basis = PlanetMathRef.basis_from_up(Vector3.UP)
	if b_pole.determinant() <= 0.99:
		_fail("basis_from_up det invalide au pôle Nord : %f" % b_pole.determinant())
		return

	# 3. Floating Origin 64-bit
	var origin: SphereOrigin64Ref = SphereOrigin64Ref.new()
	var lh_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(4749.0, -737.0)
	origin.set_origin_from_dir(lh_dir, PlanetMathRef.PLANET_RADIUS_M)
	var test_local := Vector3(600.0, 0.0, 0.0)
	var before_f64: PackedFloat64Array = origin.local_to_planet_f64(test_local)
	var shift: Vector3 = origin.maybe_recenter(test_local)
	if shift.length() < 599.0:
		_fail("SphereOrigin64 aurait dû recentrer pour 600 m (shift=%s)" % str(shift))
		return
	var after_local: Vector3 = origin.planet_to_local(before_f64[0], before_f64[1], before_f64[2])
	if after_local.length() >= 0.001:
		_fail("Erreur précision SphereOrigin64 après recenter : %f m" % after_local.length())
		return

	# 4. PlanetTerrainSampler
	var sampler: TerrainSamplerRef = TerrainSamplerRef.new()
	var settlements: Array[Dictionary] = sampler.get_settlements()
	if settlements.size() != 13:
		_fail("Attendu 13 colonies, obtenu %d" % settlements.size())
		return
	var h1: float = sampler.sample_height(lh_dir)
	var h2: float = sampler.sample_height(lh_dir)
	if not is_equal_approx(h1, h2):
		_fail("Hauteur terrain non déterministe")
		return
	# Vérifier aplatissement Lost Heaven (écart < 0.01 m à 100 m du centre)
	var lh_basis: Basis = PlanetMathRef.basis_from_up(lh_dir)
	var offset_dir: Vector3 = (lh_dir + lh_basis.x * (100.0 / PlanetMathRef.PLANET_RADIUS_M)).normalized()
	if absf(sampler.sample_height(offset_dir) - h1) >= 0.01:
		_fail("Plateau Lost Heaven non aplati : delta=%f" % absf(sampler.sample_height(offset_dir) - h1))
		return

	# 5. CubeSphereTerrain CDLOD
	var terrain: CubeSphereTerrainRef = CubeSphereTerrainRef.new()
	root.add_child(terrain)
	origin.set_origin_from_dir(lh_dir, PlanetMathRef.PLANET_RADIUS_M + h1 + 2.0)
	terrain.setup(sampler, origin)
	terrain.update_lod(Vector3.ZERO, true)
	var st_lh: Dictionary = terrain.get_stats()
	var lh_leaves: int = int(st_lh["leaf_count"])
	var lh_cols: int = int(st_lh["collider_count"])
	var lh_depth: int = int(st_lh["max_depth_active"])
	if lh_leaves <= 6 or lh_leaves >= 400:
		_fail("Surface Lost Heaven leaf_count hors plage : %d" % lh_leaves)
		return
	if lh_depth < 8:
		_fail("Surface Lost Heaven max_depth_active < 8 : %d" % lh_depth)
		return
	if lh_cols <= 0 or lh_cols >= 40:
		_fail("Surface Lost Heaven collider_count hors plage : %d" % lh_cols)
		return
	if not terrain.verify_outward_winding():
		_fail("Winding ou normales inversées sur CubeSphereTerrain")
		return

	# Téléportation Zalem
	var zalem_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(-18000.0, 3000.0)
	var zalem_h: float = sampler.sample_height(zalem_dir)
	origin.set_origin_from_dir(zalem_dir, PlanetMathRef.PLANET_RADIUS_M + zalem_h + 2.0)
	terrain.update_lod(Vector3.ZERO, true)
	var st_za: Dictionary = terrain.get_stats()
	if int(st_za["leaf_count"]) <= 6 or int(st_za["collider_count"]) <= 0:
		_fail("Zalem LOD/colliders invalides : %s" % str(st_za))
		return

	# Orbite 35 km
	origin.set_origin_from_dir(lh_dir, PlanetMathRef.PLANET_RADIUS_M + 35000.0)
	terrain.update_lod(Vector3.ZERO, true)
	var st_orb: Dictionary = terrain.get_stats()
	if int(st_orb["leaf_count"]) >= 96 or int(st_orb["collider_count"]) != 0:
		_fail("Orbite 35 km invalide : %s" % str(st_orb))
		return

	terrain.queue_free()
	print(
		"SCRAPALTAI_GIANT_SPHERE_SELFTEST_PASS (lh=%d/%d d=%d, zalem=%d/%d, orbit=%d/%d, settlements=%d)"
		% [lh_leaves, lh_cols, lh_depth, int(st_za["leaf_count"]), int(st_za["collider_count"]), int(st_orb["leaf_count"]), int(st_orb["collider_count"]), settlements.size()]
	)
	quit(0)
