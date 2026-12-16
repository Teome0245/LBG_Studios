extends SceneTree
## Selftest headless O2 Feeling & Assets (surfaces, traces sable, audio procédural, bâtiments 3D, GLB).

const _WorldGround3D = preload("res://scripts/world_ground_3d.gd")
const _SwgAudio = preload("res://scripts/swg_audio_synthesizer.gd")


func _fail(msg: String) -> void:
	printerr("[FAIL] prime_o2_feeling_selftest: %s" % msg)
	quit(1)


func _init() -> void:
	var wg: SubViewportContainer = _WorldGround3D.new()
	var aud: Node = _SwgAudio.new()
	root.add_child(wg)
	root.add_child(aud)

	# 1. Surfaces & indexation pistes
	if wg.get_surface_at(Vector3(0.0, 0.0, 0.0)) != "plaza":
		_fail("plaza non détectée à l'origine")
	if wg.get_surface_at(Vector3(220.0, 0.0, 220.0)) != "sand":
		_fail("sand non détecté hors zone")
	if wg.get_surface_at(Vector3(-750.0, 0.0, -950.0)) != "rock":
		_fail("rock non détecté près mesa")

	wg.set_world_trails_3d([
		{"world_x": 4749.0 + 300.0, "world_z": -737.0 - 300.0, "trail_type": "packed_road"},
		{"world_x": 4749.0 + 450.0, "world_z": -737.0 - 450.0, "trail_type": "caravan_track"},
	])
	if wg.get_surface_at(Vector3(300.0, 0.0, 300.0)) != "packed_road":
		_fail("packed_road non détectée après set_world_trails_3d")
	if wg.get_surface_at(Vector3(450.0, 0.0, 450.0)) != "caravan_track":
		_fail("caravan_track non détectée après set_world_trails_3d")

	# 2. Ring buffer traces sable
	wg._stamp_sand_track(Vector3(220.0, 0.0, 220.0), 0.3, "sand")
	wg._stamp_sand_track(Vector3(221.0, 0.0, 221.0), 0.3, "caravan_track")

	# 3. Bâtiments émergents 3D architecturés (4 types)
	wg.set_emergent_buildings_3d([
		{"pos_x": 4780.0, "pos_z": -760.0, "struct_type": "adobe_house", "active": true},
		{"pos_x": 4810.0, "pos_z": -790.0, "struct_type": "craft_workshop", "active": true},
		{"pos_x": 4840.0, "pos_z": -820.0, "struct_type": "merchant_stall", "active": true},
		{"pos_x": 4870.0, "pos_z": -850.0, "struct_type": "harvester_outpost", "active": true},
	])
	if wg.get_emergent_buildings_3d_count() != 4:
		_fail("get_emergent_buildings_3d_count() attendu=4, obtenu=%d" % wg.get_emergent_buildings_3d_count())

	# 4. Audio procédural WAV RIFF sans .import
	var wav_paths: Array[String] = [
		"res://assets/audio/sfx/step_sand_01.wav",
		"res://assets/audio/sfx/step_sand_02.wav",
		"res://assets/audio/sfx/step_rock_01.wav",
		"res://assets/audio/sfx/step_rock_02.wav",
		"res://assets/audio/sfx/step_road_01.wav",
		"res://assets/audio/sfx/step_road_02.wav",
		"res://assets/audio/sfx/desert_wind_loop.wav",
		"res://assets/audio/sfx/colony_ambience_loop.wav",
	]
	for wp in wav_paths:
		var loaded: AudioStreamWAV = aud._load_wav_file(wp, wp.ends_with("_loop.wav"))
		if loaded == null or loaded.data.is_empty():
			_fail("WAV introuvable ou vide: %s" % wp)

	aud.play_footstep("sand", false)
	aud.play_footstep("packed_road", true)
	aud.play_footstep("rock", false)
	aud.set_desert_ambience(true)
	aud.set_desert_ambience(false)

	# 5. Vérification des 5 modèles .glb optimisés
	var glb_paths: Array[String] = [
		"res://assets/models/alien_beast_crawler.glb",
		"res://assets/models/gundark_beast.glb",
		"res://assets/models/modular_pillar.glb",
		"res://assets/models/sci_fi_crate.glb",
		"res://assets/models/terminal_console.glb",
	]
	var doc := GLTFDocument.new()
	for gp in glb_paths:
		var st := GLTFState.new()
		var err: Error = doc.append_from_file(ProjectSettings.globalize_path(gp), st)
		if err != OK:
			_fail("GLTFDocument append_from_file échoué (%d) sur %s" % [err, gp])

	print("PRIME_O2_FEELING_SELFTEST_OK: 5 surfaces + 4 archetypes 3D + 8 WAV + 5 GLB")
	wg.queue_free()
	aud.queue_free()
	quit(0)
