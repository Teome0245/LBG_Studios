# test_scrapaltai_64km.gd — Selftest Godot headless pour le sandbox Scrapaltaï 64x64km
extends SceneTree

const FloatingOriginScript := preload("res://scripts/floating_origin.gd")
const TerrainChunkManagerScript := preload("res://scripts/terrain_chunk_manager.gd")
const OrbitalTransitionScript := preload("res://scripts/orbital_transition.gd")


func _fail(msg: String) -> void:
	printerr("FAIL: " + msg)
	quit(1)


func _init() -> void:
	# 1. Portée 64 000 m & Floating Origin
	var origin: RefCounted = FloatingOriginScript.new()
	if not is_equal_approx(FloatingOriginScript.WORLD_MIN, -32000.0) or not is_equal_approx(FloatingOriginScript.WORLD_MAX, 32000.0):
		_fail("Bornes WORLD_MIN/MAX invalides")
		return

	var extreme := Vector3(31500.0, 120.0, -31000.0)
	var local_ext: Vector3 = origin.world_to_local(extreme)
	var shift: Vector3 = origin.maybe_recenter(local_ext)
	if shift == Vector3.ZERO:
		_fail("FloatingOrigin aurait dû recentrer pour (31500, -31000)")
		return
	var roundtrip: Vector3 = origin.local_to_world(origin.world_to_local(extreme))
	if roundtrip.distance_to(extreme) >= 0.01:
		_fail("Erreur aller-retour FloatingOrigin >= 0.01 m : %f" % roundtrip.distance_to(extreme))
		return

	# 2. Streaming chunks sur Lost Heaven puis autre colonie
	var chunks: Node3D = TerrainChunkManagerScript.new()
	root.add_child(chunks)
	chunks.update_focus(Vector3(4749.0, 0.0, -737.0), origin)
	var lh_active: int = chunks.get_active_chunk_count()
	var lh_total: int = chunks.get_total_chunk_count()
	if lh_active <= 0 or lh_total < lh_active:
		_fail("Chunks invalides sur Lost Heaven (%d/%d)" % [lh_active, lh_total])
		return

	chunks.update_focus(Vector3(-16000.0, 0.0, 12000.0), origin)
	var far_active: int = chunks.get_active_chunk_count()
	if far_active <= 0:
		_fail("Chunks invalides sur (-16000, 12000)")
		return
	if chunks.get_total_chunk_count() > (TerrainChunkManagerScript.LOD_RADIUS * 2 + 1) * (TerrainChunkManagerScript.LOD_RADIUS * 2 + 1):
		_fail("Les anciens chunks n'ont pas été libérés")
		return

	# 3. Transition orbitale
	var orbit: Node3D = OrbitalTransitionScript.new()
	root.add_child(orbit)
	if orbit.evaluate(100.0)["mode"] != "surface":
		_fail("Altitude 100 m devrait être en mode surface")
		return
	if orbit.evaluate(4000.0)["mode"] != "transition":
		_fail("Altitude 4000 m devrait être en mode transition")
		return
	if orbit.evaluate(8000.0)["mode"] != "orbit":
		_fail("Altitude 8000 m devrait être en mode orbit")
		return

	# 4. Chargement scrapaltai_planet_map.json >= 2 colonies
	var raw := FileAccess.get_file_as_string("res://assets/scrapaltai_planet_map.json")
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		_fail("scrapaltai_planet_map.json illisible")
		return
	var settlements: Array = (parsed as Dictionary).get("settlements", [])
	if settlements.size() < 2:
		_fail("Attendu >= 2 colonies, obtenu %d" % settlements.size())
		return

	chunks.queue_free()
	orbit.queue_free()
	print("SCRAPALTAI_64KM_SELFTEST_PASS (lh=%d/%d, settlements=%d)" % [lh_active, lh_total, settlements.size()])
	quit(0)
