# world_ground_3d.gd — Rendu Full 3D Haute Fidélité du Monde Planétaire Lost Heaven
# Rapproche l'esthétique 3D de l'esprit Star Wars Galaxies (SWG Pre-CU / Tatooine / Mos Eisley)
# Génère la ville complète de Lost Heaven (15+ bâtiments architecturés, dômes, cantina, spatioport,
# remparts d'enceinte, voies pavées, évaporateurs d'humidité) à partir des fichiers JSON de la carte.
# Charge le modèle 3D du Compagnon (Compagnon.vrm) pour l'avatar joueur avec caméra 3ème personne.
extends SubViewportContainer
class_name WorldGround3D

signal player_moved_3d(new_pos: Vector3)
signal player_footstep_3d(surface: String, is_sprinting: bool)
signal entity_clicked_3d(entity_id: String, entity_type: String)
signal terrain_clicked_3d(target_pos: Vector3)
signal terrain_right_clicked_3d(screen_pos: Vector2, target_pos: Vector3)
signal camera_mode_changed(mode_name: String)

enum CameraMode {
	THIRD_PERSON, # Caméra 3ème personne immersive (Over-the-shoulder MMO style SWG)
	ISOMETRIC     # Caméra isométrique 3/4 classique orbitale (style T4C / RTS)
}

const _PlanetCatalogScript = preload("res://scripts/planet_sphere/planet_catalog.gd")
const _PlanetMathScript = preload("res://scripts/planet_sphere/planet_math.gd")
const _SphereOrigin64Script = preload("res://scripts/planet_sphere/sphere_origin64.gd")
const _TerrainSamplerScript = preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")
const _CubeSphereTerrainScript = preload("res://scripts/planet_sphere/cube_sphere_terrain.gd")
const _CelestialSkyScript = preload("res://scripts/planet_sphere/celestial_sky_system.gd")

const BUILDINGS_PATH := "res://assets/maps/lost_heaven_buildings.json"
const PROPS_PATH := "res://assets/maps/lost_heaven_props.json"
const VRM_AVATAR_PATH := "res://assets/avatars/Compagnon.vrm"
const NPC_VRM_POOL: Array[String] = [
	"res://assets/avatars/Greeny.vrm",
	"res://assets/avatars/Mia.vrm",
	"res://assets/avatars/Rebecca.vrm",
	"res://assets/avatars/Marie.vrm",
	"res://assets/avatars/NeonNeko.vrm",
	"res://assets/avatars/Saiyan4.vrm",
]
const NPC_CHILD_VRM_POOL: Array[String] = [
	"res://assets/avatars/Child_Girl_Scrapaltai.vrm",
	"res://assets/avatars/Child_Boy_Scrapaltai.vrm",
]
const NPC_ELDER_VRM_POOL: Array[String] = [
	"res://assets/avatars/Elder_Woman_Scrapaltai.vrm",
	"res://assets/avatars/Elder_Man_Scrapaltai.vrm",
]
const MAX_VRM_NPCS_3D: int = 18
const VRM_LOD_DIST_M: float = 95.0
const ENTITY_3D_SYNC_RADIUS_M: float = 320.0

# Ancre géographique de Lost Heaven dans le monde de Scrapaltai
const LH_ANCHOR_X: float = 4749.0
const LH_ANCHOR_Z: float = -737.0

# --- Composants 3D fondamentaux ---
var _viewport: SubViewport = null
var _world_root: Node3D = null
var _camera_rig: Node3D = null
var _spring_arm: SpringArm3D = null
var _camera: Camera3D = null
var _sun_light: DirectionalLight3D = null
var _sun_secondary: DirectionalLight3D = null
var _world_env: WorldEnvironment = null
var _celestial_sky: Node3D = null
var _terrain_root: Node3D = null
var _city_root: Node3D = null
var _dust_particles: CPUParticles3D = null
var _lh_plaza_nodes: Array[Node3D] = []
var _arrival_pad: Node3D = null

# --- Sphère géante multi-planètes unifiée ---
var _current_planet_id: String = "scrapaltai"
var _current_planet_def: Dictionary = {}
var _sphere_origin: RefCounted = null
var _sphere_sampler: RefCounted = null
var _sphere_pivot: Node3D = null
var _sphere_terrain: Node3D = null
var _sphere_beacons_root: Node3D = null
var _sphere_anchor_basis: Basis = Basis.IDENTITY
var _sphere_planet_radius: float = _PlanetMathScript.PLANET_RADIUS_M
var _sphere_anchor_h: float = 0.0
var is_flight_mode: bool = false
var _vrm_version_cache: Dictionary = {}

# --- Panneau compact [F11] intégré ---
var _planet_panel: PanelContainer = null
var _planet_info_label: Label = null
var _planet_panel_btns: Dictionary = {}
var _planet_sites_vbox: VBoxContainer = null
var _flight_btn: Button = null

# --- Gestion du Joueur 3D et du Modèle Compagnon ---
var _player_node: CharacterBody3D = null
var _player_mesh: Node3D = null
var _vrm_avatar: Node3D = null
var _vrm_skeleton: Skeleton3D = null
var _bone_l_arm: int = -1
var _bone_r_arm: int = -1
var _bone_l_forearm: int = -1
var _bone_r_forearm: int = -1
var _bone_l_leg: int = -1
var _bone_r_leg: int = -1
var _bone_l_knee: int = -1
var _bone_r_knee: int = -1
var _bone_spine: int = -1
var _procedural_avatar_nodes: Array = []
var _target_marker: MeshInstance3D = null
var _entities_root: Node3D = null
var _emergent_3d_root: Node3D = null
var _active_entities_3d: Dictionary = {}
var _entity_3d_meta: Dictionary = {} # oid -> {rig, skel, bones, walk_cycle, has_vrm, vrm_path, last_pos}
var _npc_vrm_templates: Dictionary = {} # path -> Node3D template (hors scène, cloné par duplicate)
var _vrm_load_failed: Dictionary = {}
var _emergent_structures_raw: Array = []
var _emergent_mats: Dictionary = {}

# --- Contrôles de Caméra ---
var current_camera_mode: CameraMode = CameraMode.THIRD_PERSON
var camera_pitch: float = -18.0
var camera_yaw: float = 0.0
var camera_zoom: float = 5.5
const MIN_ZOOM_3RD: float = 1.8
const MAX_ZOOM_3RD: float = 14.0
const MIN_ZOOM_ISO: float = 12.0
const MAX_ZOOM_ISO: float = 40.0

# --- Physique & Déplacement Joueur ---
var player_speed: float = 7.5
var player_sprint_speed: float = 11.5
var jump_velocity: float = 6.2
var gravity: float = 18.0
var is_click_moving: bool = false
var click_target_pos: Vector3 = Vector3.ZERO
var is_orbiting_camera: bool = false
var last_mouse_pos: Vector2 = Vector2.ZERO

var _is_left_down: bool = false
var _left_down_pos: Vector2 = Vector2.ZERO
var _left_dragged: bool = false
var _is_right_down: bool = false
var _right_down_pos: Vector2 = Vector2.ZERO
var _right_dragged: bool = false

# Animation procédurale
var _walk_cycle: float = 0.0
var _idle_timer: float = 0.0
var _is_moving: bool = false
var _walk_blend: float = 0.0
var _run_blend: float = 0.0
var _air_blend: float = 0.0
var _flight_tilt_x: float = 0.0
var _flight_tilt_z: float = 0.0

# --- Lissage caméra & frame pacing (anti micro-saccades) ---
var _cam_yaw_cur: float = 0.0
var _cam_pitch_cur: float = -18.0
var _cam_zoom_cur: float = 5.5
var _cam_pos_cur: Vector3 = Vector3.ZERO
var _cam_initialized: bool = false
var _last_atmo_alt: float = -99999.0
var _last_atmo_planet: String = ""
var _last_lod_focus: Vector3 = Vector3(1e9, 1e9, 1e9)
var _lod_check_accum: float = 0.0
var _last_emitted_player_pos: Vector3 = Vector3(1e9, 1e9, 1e9)

# --- Traces persistantes dans le sable & physique par surface ---
const MAX_SAND_TRACKS: int = 160
const TRACK_STEP_DIST: float = 0.85
const TRAIL_CELL_SIZE_M: float = 12.0
var _trail_surface_grid: Dictionary = {}
var _tracks_multimesh: MultiMeshInstance3D = null
var _tracks_data: Array[Dictionary] = []
var _track_cursor: int = 0
var _track_left_foot: bool = true
var _last_track_pos: Vector3 = Vector3.ZERO
var _has_last_track_pos: bool = false


func _init() -> void:
	name = "WorldGround3D"
	set_anchors_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_PASS
	stretch = true
	_setup_viewport_and_world_3d()
	_setup_pbr_atmosphere_and_sky()
	_setup_desert_environment()
	_setup_lost_heaven_city()
	_setup_player_avatar()
	_setup_sand_particles()
	_setup_sand_tracks()
	_entities_root = Node3D.new()
	_entities_root.name = "Entities3D"
	_world_root.add_child(_entities_root)


func _ready() -> void:
	if _viewport == null:
		_setup_viewport_and_world_3d()
		_setup_pbr_atmosphere_and_sky()
		_setup_desert_environment()
		_setup_lost_heaven_city()
		_setup_player_avatar()
		_setup_sand_particles()
		_setup_sand_tracks()
		_entities_root = Node3D.new()
		_entities_root.name = "Entities3D"
		_world_root.add_child(_entities_root)


## 1. Initialisation du SubViewport et de la Hiérarchie Caméra
func _setup_viewport_and_world_3d() -> void:
	_viewport = SubViewport.new()
	_viewport.name = "SubViewport"
	_viewport.size = size if size != Vector2.ZERO else Vector2(1920, 1080)
	_viewport.transparent_bg = false
	_viewport.handle_input_locally = true
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	_viewport.msaa_3d = Viewport.MSAA_DISABLED
	_viewport.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
	add_child(_viewport)

	_world_root = Node3D.new()
	_world_root.name = "World3DRoot"
	_viewport.add_child(_world_root)

	_camera_rig = Node3D.new()
	_camera_rig.name = "Camera3DRig"
	_world_root.add_child(_camera_rig)

	_spring_arm = SpringArm3D.new()
	_spring_arm.name = "CameraSpringArm"
	_spring_arm.spring_length = camera_zoom
	_spring_arm.margin = 0.25
	_spring_arm.position = Vector3(0.0, 1.55, 0.0)
	_camera_rig.add_child(_spring_arm)

	_camera = Camera3D.new()
	_camera.name = "MainCamera3D"
	_camera.fov = 65.0
	_camera.near = 0.25
	_camera.far = 65000.0
	_spring_arm.add_child(_camera)

	_update_camera_settings()


## 2. Éclairage PBR & Ciel Procédural de Scrapaltai (Optimisé 60 FPS)
func _setup_pbr_atmosphere_and_sky() -> void:
	_world_env = WorldEnvironment.new()
	_world_env.name = "WorldEnvScrapaltaiPBR"

	var env := Environment.new()
	var sky := Sky.new()
	var sky_mat := ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = Color(0.24, 0.44, 0.70)
	sky_mat.sky_horizon_color = Color(0.95, 0.72, 0.46)
	sky_mat.sky_curve = 0.12
	sky_mat.ground_bottom_color = Color(0.32, 0.22, 0.16)
	sky_mat.ground_horizon_color = Color(0.88, 0.62, 0.38)
	sky_mat.ground_curve = 0.08
	sky.sky_material = sky_mat

	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.45

	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.78
	env.ssao_enabled = false
	env.glow_enabled = true
	env.glow_intensity = 0.18
	env.glow_bloom = 0.0

	# Brouillard de profondeur standard (très haute fluidité, 0 raymarching GPU)
	env.volumetric_fog_enabled = false
	env.fog_enabled = true
	env.fog_light_color = Color(0.86, 0.65, 0.42)
	env.fog_density = 0.00018
	env.fog_aerial_perspective = 0.45

	_world_env.environment = env
	_world_root.add_child(_world_env)

	# --- Système Solaire Binaire SWG (Tatooine : Tatoo I & Tatoo II) ---
	# Soleil primaire doré dominant (Tatoo I)
	_sun_light = DirectionalLight3D.new()
	_sun_light.name = "ScrapaltaiSunPrimary"
	_sun_light.rotation_degrees = Vector3(-42.0, 38.0, 0.0)
	_sun_light.light_color = Color(1.0, 0.93, 0.82)
	_sun_light.light_energy = 0.92
	_sun_light.shadow_enabled = true
	_sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	_sun_light.directional_shadow_max_distance = 180.0
	_world_root.add_child(_sun_light)

	# Soleil secondaire compagnon (Tatoo II — astre blanc/ambre doux)
	_sun_secondary = DirectionalLight3D.new()
	_sun_secondary.name = "ScrapaltaiSunSecondary"
	_sun_secondary.rotation_degrees = Vector3(-34.0, 56.0, 0.0)
	_sun_secondary.light_color = Color(0.98, 0.84, 0.66)
	_sun_secondary.light_energy = 0.24
	_sun_secondary.shadow_enabled = false # Pas de surcoût de shadow maps
	_world_root.add_child(_sun_secondary)

	# Astres visibles (soleils, lunes, géante gazeuse, anneau orbital, planètes sœurs & étoiles)
	_celestial_sky = _CelestialSkyScript.new()
	_celestial_sky.name = "ScrapaltaiCelestialSky"
	_world_root.add_child(_celestial_sky)


## 3. Relief Désertique & Grande Étendue Sablonneuse (Shader PBR & Rides Éoliennes)
func _setup_desert_environment() -> void:
	_terrain_root = Node3D.new()
	_terrain_root.name = "TerrainEnvironment"
	_world_root.add_child(_terrain_root)

	# Sphère géante CDLOD unifiée (remplace l'ancien MainSandPlane blanc plat et le faux collider plat 640x640)
	_sphere_origin = _SphereOrigin64Script.new()
	_sphere_sampler = _TerrainSamplerScript.new()
	_sphere_pivot = Node3D.new()
	_sphere_pivot.name = "PlanetSpherePivot"
	_sphere_pivot.position = Vector3(0.0, -0.04, 0.0)
	_terrain_root.add_child(_sphere_pivot)

	_sphere_terrain = _CubeSphereTerrainScript.new()
	_sphere_terrain.name = "CubeSphereTerrain"
	_sphere_terrain.enable_colliders = false
	_sphere_pivot.add_child(_sphere_terrain)

	_sphere_beacons_root = Node3D.new()
	_sphere_beacons_root.name = "PlanetBeacons"
	_sphere_pivot.add_child(_sphere_beacons_root)

	# Plateforme d'arrivée générique pour les autres planètes (Arvandor, Khar'Zuun, Mor-Valoth, Terre-One)
	_arrival_pad = Node3D.new()
	_arrival_pad.name = "PlanetArrivalPad"
	_arrival_pad.visible = false
	var ap_mesh := MeshInstance3D.new()
	var ap_cyl := CylinderMesh.new()
	ap_cyl.top_radius = 28.0
	ap_cyl.bottom_radius = 32.0
	ap_cyl.height = 0.25
	ap_mesh.mesh = ap_cyl
	ap_mesh.position = Vector3(0.0, 0.08, 0.0)
	var ap_mat := StandardMaterial3D.new()
	ap_mat.albedo_color = Color(0.28, 0.32, 0.38)
	ap_mat.metallic = 0.72
	ap_mat.roughness = 0.45
	ap_mesh.material_override = ap_mat
	_arrival_pad.add_child(ap_mesh)
	_terrain_root.add_child(_arrival_pad)

	_lh_plaza_nodes.clear()

	# Placette centrale sci-fi d'accueil (Lost Heaven Nexus)
	var plaza := MeshInstance3D.new()
	plaza.name = "LostHeavenPlaza"
	var cyl := CylinderMesh.new()
	cyl.top_radius = 35.0
	cyl.bottom_radius = 35.0
	cyl.height = 0.15
	plaza.mesh = cyl
	plaza.position = Vector3(0.0, 0.08, 0.0)
	var plaza_mat := StandardMaterial3D.new()
	plaza_mat.albedo_color = Color(0.25, 0.28, 0.33)
	plaza_mat.metallic = 0.85
	plaza_mat.roughness = 0.4
	plaza.material_override = plaza_mat
	_terrain_root.add_child(plaza)
	_lh_plaza_nodes.append(plaza)

	# Anneaux d'énergie néon cyan au centre
	var plaza_ring := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 33.5
	torus.outer_radius = 34.5
	plaza_ring.mesh = torus
	plaza_ring.position = Vector3(0.0, 0.16, 0.0)
	var ring_mat := StandardMaterial3D.new()
	ring_mat.albedo_color = Color(0.0, 0.88, 0.96)
	ring_mat.emission_enabled = true
	ring_mat.emission = Color(0.0, 0.88, 0.96)
	ring_mat.emission_energy_multiplier = 1.3
	plaza_ring.material_override = ring_mat
	_terrain_root.add_child(plaza_ring)
	_lh_plaza_nodes.append(plaza_ring)

	# Tour Relais Holographique centrale
	var tower := Node3D.new()
	tower.name = "CentralRelayMast"
	tower.position = Vector3(0.0, 0.0, -22.0)
	var mast := MeshInstance3D.new()
	var mast_cyl := CylinderMesh.new()
	mast_cyl.top_radius = 0.7
	mast_cyl.bottom_radius = 1.6
	mast_cyl.height = 24.0
	mast.mesh = mast_cyl
	mast.position = Vector3(0.0, 12.0, 0.0)
	var mast_mat := StandardMaterial3D.new()
	mast_mat.albedo_color = Color(0.32, 0.36, 0.42)
	mast_mat.metallic = 0.9
	mast.material_override = mast_mat
	tower.add_child(mast)

	var beacon := OmniLight3D.new()
	beacon.light_color = Color(0.0, 0.9, 1.0)
	beacon.light_energy = 3.5
	beacon.omni_range = 40.0
	beacon.position = Vector3(0.0, 24.2, 0.0)
	tower.add_child(beacon)
	_terrain_root.add_child(tower)
	_lh_plaza_nodes.append(tower)

	# Canyons et falaises lointaines (Lost Heaven)
	var mesa_positions := [
		Vector3(-750, 25, -950), Vector3(850, 32, -800),
		Vector3(-1100, 38, 650), Vector3(980, 28, 920),
		Vector3(-450, 20, 1250), Vector3(1200, 42, 200)
	]
	var rock_mat := StandardMaterial3D.new()
	rock_mat.albedo_color = Color(0.58, 0.40, 0.28)
	rock_mat.roughness = 0.96

	var mesas: Array[MeshInstance3D] = []
	for i in range(mesa_positions.size()):
		var mesa := MeshInstance3D.new()
		mesa.name = "Mesa_%d" % i
		var m_cyl := CylinderMesh.new()
		m_cyl.top_radius = randf_range(60.0, 110.0)
		m_cyl.bottom_radius = m_cyl.top_radius * 1.35
		m_cyl.height = randf_range(45.0, 95.0)
		mesa.mesh = m_cyl
		mesa.position = mesa_positions[i]
		mesa.material_override = rock_mat
		_terrain_root.add_child(mesa)
		_lh_plaza_nodes.append(mesa)
		mesas.append(mesa)

	configure_planet_3d("scrapaltai")
	# Coller les mesas sur la vraie courbure/relief sphérique (fondation enfoncée)
	for m in mesas:
		var m_h: float = (m.mesh as CylinderMesh).height
		m.position.y = sample_ground_y_local(m.position.x, m.position.z) + m_h * 0.35
	_build_planet_panel()


## 4. Génération de la Ville Complète de Lost Heaven (Style SWG Mos Eisley / Tatooine)
func _setup_lost_heaven_city() -> void:
	_city_root = Node3D.new()
	_city_root.name = "LostHeavenCity3D"
	_world_root.add_child(_city_root)

	# Matériaux architecturaux SWG Pre-CU (PBR Usé & Relief d'argile)
	var plaster_noise := FastNoiseLite.new()
	plaster_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	plaster_noise.frequency = 0.12
	var plaster_norm := NoiseTexture2D.new()
	plaster_norm.as_normal_map = true
	plaster_norm.bump_strength = 1.4
	plaster_norm.noise = plaster_noise

	var mat_adobe := StandardMaterial3D.new()
	mat_adobe.albedo_color = Color(0.84, 0.72, 0.55) # Grès d'adobe Tatooine chaud
	mat_adobe.roughness = 0.94
	mat_adobe.metallic = 0.02
	mat_adobe.normal_enabled = true
	mat_adobe.normal_texture = plaster_norm
	mat_adobe.uv1_scale = Vector3(12.0, 12.0, 12.0)

	var mat_dome := StandardMaterial3D.new()
	mat_dome.albedo_color = Color(0.90, 0.86, 0.78) # Dôme crépi blanc sable
	mat_dome.roughness = 0.82
	mat_dome.metallic = 0.04
	mat_dome.normal_enabled = true
	mat_dome.normal_texture = plaster_norm
	mat_dome.uv1_scale = Vector3(8.0, 8.0, 8.0)

	var mat_metal := StandardMaterial3D.new()
	mat_metal.albedo_color = Color(0.40, 0.44, 0.48) # Duracier cuivré
	mat_metal.roughness = 0.40
	mat_metal.metallic = 0.88

	var mat_banner := StandardMaterial3D.new()
	mat_banner.albedo_color = Color(0.72, 0.22, 0.16) # Toile bordeaux
	mat_banner.roughness = 0.9

	# 1. Chargement et génération des bâtiments depuis lost_heaven_buildings.json
	if FileAccess.file_exists(BUILDINGS_PATH):
		var f := FileAccess.open(BUILDINGS_PATH, FileAccess.READ)
		var raw: Variant = JSON.parse_string(f.get_as_text())
		f.close()
		if raw is Dictionary and (raw as Dictionary).has("buildings"):
			for b_raw in (raw as Dictionary)["buildings"]:
				if b_raw is Dictionary:
					_spawn_swg_building(b_raw as Dictionary, mat_adobe, mat_dome, mat_metal, mat_banner)

	# 2. Rues pavées et allées marchandes
	_spawn_streets_and_paths()

	# 3. Éléments de décor SWG (Props, caisses, étals, lanternes, évaporateurs)
	_spawn_swg_props(mat_adobe, mat_metal, mat_banner)

	# 4. Chargement de l'enceinte / remparts depuis lost_heaven_props.json
	_spawn_perimeter_fence(mat_adobe, mat_metal)


## Crée un bâtiment complet typé SWG selon son type (Cantina, Spatioport, Marché, Clinique, Banque, etc.)
func _spawn_swg_building(b: Dictionary, mat_adobe: Material, mat_dome: Material, mat_metal: Material, mat_banner: Material) -> void:
	var kind := str(b.get("kind", ""))
	if kind == "hunt_yard" or kind == "salvage_scrap" or kind == "city_gate":
		return

	var bx := float(b.get("x", LH_ANCHOR_X))
	var bz := float(b.get("z", LH_ANCHOR_Z))
	# Normalisation de l'emprise des bâtiments à l'échelle humaine (environ 35% de l'empreinte 2D de zone)
	var raw_size := float(b.get("size_m", 60.0))
	var size_m := clampf(raw_size * 0.35, 18.0, 50.0)
	var label := str(b.get("label", b.get("id", "Bâtiment")))
	var bid := str(b.get("id", ""))

	# Conversion en coordonnées relatives au centre de Lost Heaven
	# Core3: +X=Est, +Z=Nord -> Godot 3D: +X=Est, -Z=Nord
	var lx := bx - LH_ANCHOR_X
	var lz := -(bz - LH_ANCHOR_Z)
	if Vector2(lx, lz).length() > 1600.0:
		return
	var gy := sample_ground_y_local(lx, lz)
	var pos_3d := Vector3(lx, gy, lz)

	var b_node := Node3D.new()
	b_node.name = "Building_%s" % bid.replace("poi:", "")
	b_node.position = pos_3d
	_city_root.add_child(b_node)

	# Socle de fondation profond (-1.6 .. +0.1 m) : aucun coin ne flotte sur la courbure
	var slab := MeshInstance3D.new()
	var slab_box := BoxMesh.new()
	slab_box.size = Vector3(size_m * 0.92, 1.7, size_m * 0.92)
	slab.mesh = slab_box
	slab.position = Vector3(0.0, -0.75, 0.0)
	slab.material_override = mat_metal
	b_node.add_child(slab)

	# Collision physique (évite d'obstruer l'entrée des bâtiments ou l'intérieur du marché)
	if kind != "shops" and kind != "market":
		var body := StaticBody3D.new()
		var col := CollisionShape3D.new()
		var cbox := BoxShape3D.new()
		cbox.size = Vector3(size_m * 0.65, 8.0, size_m * 0.65)
		col.shape = cbox
		col.position = Vector3(0.0, 4.0, 0.0)
		body.add_child(col)
		b_node.add_child(body)

	# Architecture spécifique selon le rôle SWG
	match kind:
		"cantina": # La Perle de Scrapaltai (Cantina de Tatooine avec grande rotonde et dôme)
			var rotunda := MeshInstance3D.new()
			var cyl := CylinderMesh.new()
			cyl.top_radius = size_m * 0.38
			cyl.bottom_radius = size_m * 0.42
			cyl.height = 9.5
			rotunda.mesh = cyl
			rotunda.position = Vector3(0.0, 4.75, 0.0)
			rotunda.material_override = mat_adobe
			b_node.add_child(rotunda)

			var dome := MeshInstance3D.new()
			var sph := SphereMesh.new()
			sph.radius = size_m * 0.34
			sph.height = size_m * 0.30
			dome.mesh = sph
			dome.position = Vector3(0.0, 9.2, 0.0)
			dome.material_override = mat_dome
			b_node.add_child(dome)

			# Détails SWG : Grilles de ventilation et conduits cuivrés sur la rotonde
			_add_cantina_wall_fans(b_node, size_m * 0.40, mat_metal)

			# Enseigne néon holographique de cantina SWG
			_add_cantina_neon_arch(b_node, size_m * 0.42)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.42), mat_metal, Color(1.0, 0.75, 0.2))
			_add_building_label(b_node, "✦ CANTINA LA PERLE ✦", Color(1.0, 0.8, 0.3), 13.5)

		"starport_shuttle": # Terminal Spatioport (Grand hangar courbé avec piste d'atterrissage)
			var hangar := MeshInstance3D.new()
			var hbox := BoxMesh.new()
			hbox.size = Vector3(size_m * 0.75, 14.0, size_m * 0.55)
			hangar.mesh = hbox
			hangar.position = Vector3(0.0, 7.0, 0.0)
			hangar.material_override = mat_metal
			b_node.add_child(hangar)

			# Tour de vigie du spatioport
			var c_tower := MeshInstance3D.new()
			var t_cyl := CylinderMesh.new()
			t_cyl.top_radius = 5.0
			t_cyl.bottom_radius = 6.0
			t_cyl.height = 22.0
			c_tower.mesh = t_cyl
			c_tower.position = Vector3(size_m * 0.30, 11.0, -size_m * 0.20)
			c_tower.material_override = mat_adobe
			b_node.add_child(c_tower)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.28), mat_metal, Color(0.0, 0.9, 1.0))
			_add_building_label(b_node, "✈ TERMINAL SPATIOPORT ✈", Color(0.0, 0.95, 1.0), 16.5)

		"clinic": # Centre Médical / Dispensaire
			var clinic_body := MeshInstance3D.new()
			var c_box := BoxMesh.new()
			c_box.size = Vector3(size_m * 0.70, 8.5, size_m * 0.70)
			clinic_body.mesh = c_box
			clinic_body.position = Vector3(0.0, 4.25, 0.0)
			clinic_body.material_override = mat_dome
			b_node.add_child(clinic_body)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.35), mat_metal, Color(0.0, 0.95, 0.85))
			_add_building_label(b_node, "✚ CENTRE MÉDICAL ✚", Color(0.0, 0.95, 0.85), 11.0)

		"bank": # Banque de Crédits / Coffre blindé
			var bank_body := MeshInstance3D.new()
			var b_box := BoxMesh.new()
			b_box.size = Vector3(size_m * 0.65, 9.0, size_m * 0.65)
			bank_body.mesh = b_box
			bank_body.position = Vector3(0.0, 4.5, 0.0)
			bank_body.material_override = mat_adobe
			b_node.add_child(bank_body)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.33), mat_metal, Color(1.0, 0.85, 0.2))
			_add_building_label(b_node, "⬡ BANQUE DE SCRAPALTAI ⬡", Color(1.0, 0.85, 0.2), 11.5)

		"shops", "market": # Grand Marché & Bazar ouvert
			var market_roof := MeshInstance3D.new()
			var m_box := BoxMesh.new()
			m_box.size = Vector3(size_m * 0.75, 1.2, size_m * 0.75)
			market_roof.mesh = m_box
			market_roof.position = Vector3(0.0, 7.5, 0.0)
			market_roof.material_override = mat_banner
			b_node.add_child(market_roof)

			# Piliers d'angle soutenant la toiture
			var corners := [
				Vector3(-size_m * 0.34, 3.75, -size_m * 0.34),
				Vector3(size_m * 0.34, 3.75, -size_m * 0.34),
				Vector3(-size_m * 0.34, 3.75, size_m * 0.34),
				Vector3(size_m * 0.34, 3.75, size_m * 0.34)
			]
			for c_pos in corners:
				var pil := MeshInstance3D.new()
				var pcyl := CylinderMesh.new()
				pcyl.top_radius = 1.0
				pcyl.bottom_radius = 1.0
				pcyl.height = 7.5
				pil.mesh = pcyl
				pil.position = c_pos
				pil.material_override = mat_adobe
				b_node.add_child(pil)

				var p_body := StaticBody3D.new()
				var p_col := CollisionShape3D.new()
				var p_cshape := CylinderShape3D.new()
				p_cshape.radius = 1.0
				p_cshape.height = 7.5
				p_col.shape = p_cshape
				p_body.position = c_pos
				p_body.add_child(p_col)
				b_node.add_child(p_body)

			_add_building_label(b_node, "◈ GRAND MARCHÉ & BAZAR ◈", Color(1.0, 0.65, 0.2), 10.0)

		"town_hall": # Mairie / Quartier Général Administratif
			var th_body := MeshInstance3D.new()
			var th_box := BoxMesh.new()
			th_box.size = Vector3(size_m * 0.72, 11.0, size_m * 0.72)
			th_body.mesh = th_box
			th_body.position = Vector3(0.0, 5.5, 0.0)
			th_body.material_override = mat_adobe
			b_node.add_child(th_body)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.36), mat_metal, Color(0.9, 0.5, 0.2))
			_add_building_label(b_node, "🏛 MAIRIE DE LOST HEAVEN 🏛", Color(0.95, 0.8, 0.4), 13.0)

		"trainer_artisan", "workshop": # Atelier Mécanique & Fonderie
			var w_body := MeshInstance3D.new()
			var w_box := BoxMesh.new()
			w_box.size = Vector3(size_m * 0.68, 8.0, size_m * 0.68)
			w_body.mesh = w_box
			w_body.position = Vector3(0.0, 4.0, 0.0)
			w_body.material_override = mat_metal
			b_node.add_child(w_body)

			# Tuyaux de vapeur / cheminée industrielle
			var pipe := MeshInstance3D.new()
			var pcyl := CylinderMesh.new()
			pcyl.top_radius = 1.4
			pcyl.bottom_radius = 1.4
			pcyl.height = 14.0
			pipe.mesh = pcyl
			pipe.position = Vector3(size_m * 0.22, 7.0, -size_m * 0.22)
			pipe.material_override = mat_metal
			b_node.add_child(pipe)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.34), mat_metal, Color(1.0, 0.45, 0.1))
			_add_building_label(b_node, "⚙ ATELIER MÉCANIQUE ⚙", Color(1.0, 0.55, 0.2), 10.5)

		_: # Logements & autres blocs d'habitation (Dômes modulaires Mos Eisley)
			var h_body := MeshInstance3D.new()
			var h_box := BoxMesh.new()
			h_box.size = Vector3(size_m * 0.60, 6.5, size_m * 0.60)
			h_body.mesh = h_box
			h_body.position = Vector3(0.0, 3.25, 0.0)
			h_body.material_override = mat_adobe
			b_node.add_child(h_body)

			var h_dome := MeshInstance3D.new()
			var dsph := SphereMesh.new()
			dsph.radius = size_m * 0.24
			dsph.height = size_m * 0.20
			h_dome.mesh = dsph
			h_dome.position = Vector3(0.0, 6.2, 0.0)
			h_dome.material_override = mat_dome
			b_node.add_child(h_dome)

			_add_building_door(b_node, Vector3(0.0, 0.0, size_m * 0.30), mat_metal, Color(0.8, 0.7, 0.5))
			if label != "":
				_add_building_label(b_node, label, Color(0.85, 0.85, 0.85), 8.5)


func _add_building_door(parent: Node3D, pos: Vector3, mat: Material, lamp_col: Color) -> void:
	var door := MeshInstance3D.new()
	var dbox := BoxMesh.new()
	dbox.size = Vector3(3.5, 5.0, 1.2)
	door.mesh = dbox
	door.position = pos
	door.material_override = mat
	parent.add_child(door)

	# Lanterne ambrée / cyan au-dessus de l'entrée
	var lamp := OmniLight3D.new()
	lamp.light_color = lamp_col
	lamp.light_energy = 2.2
	lamp.omni_range = 10.0
	lamp.position = pos + Vector3(0.0, 3.6, 0.8)
	parent.add_child(lamp)


func _add_building_label(parent: Node3D, text: String, col: Color, height_y: float) -> void:
	var lbl := Label3D.new()
	lbl.text = text
	lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	lbl.modulate = col
	lbl.outline_modulate = Color(0.02, 0.04, 0.08, 0.9)
	lbl.font_size = 28
	lbl.outline_size = 6
	lbl.position = Vector3(0.0, height_y, 0.0)
	parent.add_child(lbl)


## Détails SWG Cantina : Grilles d'aération circulaires et conduits de vapeur en cuivre
func _add_cantina_wall_fans(parent: Node3D, radius: float, mat_metal: Material) -> void:
	var copper_mat := StandardMaterial3D.new()
	copper_mat.albedo_color = Color(0.68, 0.42, 0.22) # Cuivre patiné Scrapaltai
	copper_mat.metallic = 0.85
	copper_mat.roughness = 0.35

	for angle_deg in [-50.0, 50.0, 130.0, -130.0]:
		var rad := deg_to_rad(angle_deg)
		var fan_pos := Vector3(sin(rad) * (radius + 0.1), 5.5, cos(rad) * (radius + 0.1))

		# Conduit de descente vertical
		var conduit := MeshInstance3D.new()
		var ccyl := CylinderMesh.new()
		ccyl.top_radius = 0.25
		ccyl.bottom_radius = 0.25
		ccyl.height = 6.0
		conduit.mesh = ccyl
		conduit.position = Vector3(fan_pos.x, 3.0, fan_pos.z)
		conduit.material_override = copper_mat
		parent.add_child(conduit)

		# Grille de ventilateur ronde
		var grill := MeshInstance3D.new()
		var g_cyl := CylinderMesh.new()
		g_cyl.top_radius = 1.1
		g_cyl.bottom_radius = 1.1
		g_cyl.height = 0.3
		grill.mesh = g_cyl
		grill.position = fan_pos
		grill.rotation = Vector3(PI * 0.5, rad, 0.0)
		grill.material_override = mat_metal
		parent.add_child(grill)


## Détails SWG Cantina : Arche au néon holographique au-dessus de l'entrée principale
func _add_cantina_neon_arch(parent: Node3D, radius: float) -> void:
	var neon_node := Node3D.new()
	neon_node.position = Vector3(0.0, 7.2, radius + 0.6)

	var arch := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 3.2
	torus.outer_radius = 3.6
	arch.mesh = torus
	arch.rotation.x = PI * 0.5
	var neon_mat := StandardMaterial3D.new()
	neon_mat.albedo_color = Color(1.0, 0.45, 0.05) # Ambre chaud Cantina
	neon_mat.emission_enabled = true
	neon_mat.emission = Color(1.0, 0.45, 0.05)
	neon_mat.emission_energy_multiplier = 2.4
	arch.material_override = neon_mat
	neon_node.add_child(arch)

	# Lueur volumétrique
	var glow := OmniLight3D.new()
	glow.light_color = Color(1.0, 0.55, 0.1)
	glow.light_energy = 2.8
	glow.omni_range = 14.0
	glow.position = Vector3(0.0, 0.0, 0.5)
	neon_node.add_child(glow)

	parent.add_child(neon_node)


## 5. Construction de l'Enceinte Fortifiée & Remparts de Lost Heaven
func _spawn_perimeter_fence(mat_adobe: Material, mat_metal: Material) -> void:
	# Enceinte Extérieure / Remparts d'Horizon depuis lost_heaven_props.json
	# (Pas de remparts intérieurs artificiels : le centre urbain reste ouvert et accessible comme en 2D)
	if not FileAccess.file_exists(PROPS_PATH):
		return
	var f := FileAccess.open(PROPS_PATH, FileAccess.READ)
	var raw: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if not raw is Dictionary:
		return

	for item in (raw as Dictionary).get("paths", []):
		if not item is Dictionary:
			continue
		var p: Dictionary = item
		if str(p.get("id", "")) != "path:lh_perimeter_fence":
			continue

		var pts: Array = p.get("points", [])
		if pts.size() < 2:
			continue

		var fence_root := Node3D.new()
		fence_root.name = "PerimeterFence3D"
		_city_root.add_child(fence_root)

		# Indices des segments de portes ouvertes selon gate_exits (Est, Ouest, Sud)
		var gate_indices := [7, 13, 14, 22]

		for i in range(pts.size()):
			var p1: Dictionary = pts[i]
			var p2: Dictionary = pts[(i + 1) % pts.size()] # Bouclage

			var x1 := float(p1.get("x", 0.0)) - LH_ANCHOR_X
			var z1 := -(float(p1.get("z", 0.0)) - LH_ANCHOR_Z)
			var x2 := float(p2.get("x", 0.0)) - LH_ANCHOR_X
			var z2 := -(float(p2.get("z", 0.0)) - LH_ANCHOR_Z)
			var y1 := sample_ground_y_local(x1, z1)
			var y2 := sample_ground_y_local(x2, z2)
			var v1 := Vector3(x1, y1, z1)
			var v2 := Vector3(x2, y2, z2)

			var mid := (v1 + v2) * 0.5
			var dist := v1.distance_to(v2)
			if dist <= 0.1 or dist > 350.0:
				continue

			var diff_seg := (v2 - v1).normalized()
			var seg_rot_y := atan2(diff_seg.x, diff_seg.z)

			if i in gate_indices:
				# Arche monumentale de porte ouverte (poteaux enfoncés dans le sol)
				var gate_arch := Node3D.new()
				gate_arch.position = mid
				gate_arch.rotation.y = seg_rot_y

				# Poteaux latéraux métalliques
				for offset_x in [-4.5, 4.5]:
					var post := MeshInstance3D.new()
					var pcyl := CylinderMesh.new()
					pcyl.top_radius = 1.0
					pcyl.bottom_radius = 1.2
					pcyl.height = 7.5
					post.mesh = pcyl
					post.position = Vector3(offset_x, 2.25, 0.0)
					post.material_override = mat_metal
					gate_arch.add_child(post)

				# Linteau supérieur
				var lintel := MeshInstance3D.new()
				var lbox := BoxMesh.new()
				lbox.size = Vector3(11.0, 1.2, 2.2)
				lintel.mesh = lbox
				lintel.position = Vector3(0.0, 6.0, 0.0)
				lintel.material_override = mat_adobe
				gate_arch.add_child(lintel)

				fence_root.add_child(gate_arch)
				continue

			# Segment de rempart SWG Tatooine avec fondation de 1.5 m enfoncée dans le sol
			var wall_seg := MeshInstance3D.new()
			var w_box := BoxMesh.new()
			w_box.size = Vector3(2.4, 5.3, dist)
			wall_seg.mesh = w_box
			wall_seg.position = Vector3(mid.x, mid.y + 1.15, mid.z)
			wall_seg.rotation.y = seg_rot_y
			wall_seg.material_override = mat_adobe
			fence_root.add_child(wall_seg)

			# Collision murale physique fine sur le segment de rempart
			var w_body := StaticBody3D.new()
			var w_col := CollisionShape3D.new()
			var w_cbox := BoxShape3D.new()
			w_cbox.size = Vector3(2.4, 5.3, dist)
			w_col.shape = w_cbox
			w_body.position = Vector3(mid.x, mid.y + 1.15, mid.z)
			w_body.rotation.y = seg_rot_y
			w_body.add_child(w_col)
			fence_root.add_child(w_body)

			# Bastion / Tourelle d'angle cylindrique ancré dans le sol
			var bastion := MeshInstance3D.new()
			var b_cyl := CylinderMesh.new()
			b_cyl.top_radius = 1.6
			b_cyl.bottom_radius = 2.0
			b_cyl.height = 6.3
			bastion.mesh = b_cyl
			bastion.position = Vector3(v1.x, y1 + 1.65, v1.z)
			bastion.material_override = mat_metal
			fence_root.add_child(bastion)
		break


## 5bis. Construction des Rues Pavées et Voies de Circulation
func _spawn_streets_and_paths() -> void:
	if not FileAccess.file_exists(PROPS_PATH):
		return
	var f := FileAccess.open(PROPS_PATH, FileAccess.READ)
	var raw: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if not raw is Dictionary:
		return

	var streets_root := Node3D.new()
	streets_root.name = "CityStreets3D"
	_city_root.add_child(streets_root)

	var road_mat := StandardMaterial3D.new()
	road_mat.albedo_color = Color(0.68, 0.58, 0.45) # Dalles de grès usées
	road_mat.roughness = 0.95
	road_mat.metallic = 0.05

	for item in (raw as Dictionary).get("paths", []):
		if not item is Dictionary:
			continue
		var p: Dictionary = item
		var pid := str(p.get("id", ""))
		if not ("street" in pid or "door" in pid or "plaza_to" in pid):
			continue

		var pts: Array = p.get("points", [])
		if pts.size() < 2:
			continue

		for i in range(pts.size() - 1):
			var p1: Dictionary = pts[i]
			var p2: Dictionary = pts[i + 1]
			var x1 := float(p1.get("x", 0.0)) - LH_ANCHOR_X
			var z1 := -(float(p1.get("z", 0.0)) - LH_ANCHOR_Z)
			var x2 := float(p2.get("x", 0.0)) - LH_ANCHOR_X
			var z2 := -(float(p2.get("z", 0.0)) - LH_ANCHOR_Z)
			var y1 := sample_ground_y_local(x1, z1)
			var y2 := sample_ground_y_local(x2, z2)
			var v1 := Vector3(x1, y1, z1)
			var v2 := Vector3(x2, y2, z2)
			var horiz_dist := Vector2(x2 - x1, z2 - z1).length()
			var dist := v1.distance_to(v2)
			if dist <= 0.2 or dist > 200.0:
				continue

			var mid := Vector3((x1 + x2) * 0.5, (y1 + y2) * 0.5 + 0.05, (z1 + z2) * 0.5)
			var r_box := BoxMesh.new()
			r_box.size = Vector3(8.0, 0.14, dist)
			var road_mesh := MeshInstance3D.new()
			road_mesh.mesh = r_box
			road_mesh.position = mid
			var diff := Vector3(x2 - x1, 0.0, z2 - z1).normalized()
			road_mesh.rotation = Vector3(-atan2(y2 - y1, maxf(0.001, horiz_dist)), atan2(diff.x, diff.z), 0.0)
			road_mesh.material_override = road_mat
			streets_root.add_child(road_mesh)


## 5ter. Éléments de Décor SWG (Caisses, Évapo-condenseurs, Étals, Lanternes)
func _spawn_swg_props(mat_adobe: Material, mat_metal: Material, mat_banner: Material) -> void:
	if not FileAccess.file_exists(PROPS_PATH):
		return
	var f := FileAccess.open(PROPS_PATH, FileAccess.READ)
	var raw: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if not raw is Dictionary:
		return

	var props_root := Node3D.new()
	props_root.name = "CityProps3D"
	_city_root.add_child(props_root)

	var lamp_mat := StandardMaterial3D.new()
	lamp_mat.albedo_color = Color(0.9, 0.8, 0.4)
	lamp_mat.emission_enabled = true
	lamp_mat.emission = Color(1.0, 0.85, 0.3)

	for item in (raw as Dictionary).get("props", []):
		if not item is Dictionary:
			continue
		var p: Dictionary = item
		var pid := str(p.get("id", ""))
		var kind := str(p.get("kind", ""))
		var px := float(p.get("x", 0.0))
		var pz := float(p.get("z", 0.0))
		var lx := px - LH_ANCHOR_X
		var lz := -(pz - LH_ANCHOR_Z)
		var p_pos := Vector3(lx, sample_ground_y_local(lx, lz), lz)

		# Ignorer les props trop lointains (> 400m du centre)
		if Vector2(lx, lz).length() > 400.0 and not ("lh_" in pid):
			continue

		match kind:
			"lamp", "lamp_post":
				var post := MeshInstance3D.new()
				var pcyl := CylinderMesh.new()
				pcyl.top_radius = 0.15
				pcyl.bottom_radius = 0.25
				pcyl.height = 4.5
				post.mesh = pcyl
				post.position = p_pos + Vector3(0.0, 2.25, 0.0)
				post.material_override = mat_metal
				props_root.add_child(post)

				var lantern := MeshInstance3D.new()
				var sph := SphereMesh.new()
				sph.radius = 0.35
				sph.height = 0.5
				lantern.mesh = sph
				lantern.position = p_pos + Vector3(0.0, 4.3, 0.0)
				lantern.material_override = lamp_mat
				props_root.add_child(lantern)

				var light := OmniLight3D.new()
				light.light_color = Color(1.0, 0.85, 0.4)
				light.light_energy = 1.8
				light.omni_range = 10.0
				light.position = p_pos + Vector3(0.0, 4.2, 0.0)
				props_root.add_child(light)

			"crate_stack":
				# Empilement de conteneurs cargo SWG
				for ci in range(3):
					var crate := MeshInstance3D.new()
					var c_mesh := BoxMesh.new()
					c_mesh.size = Vector3(2.2, 1.8, 2.2)
					crate.mesh = c_mesh
					var c_offset := Vector3((ci % 2) * 1.5 - 0.75, 0.9 + (ci / 2) * 1.8, ci * 0.4)
					crate.position = p_pos + c_offset
					crate.material_override = mat_metal
					props_root.add_child(crate)

			"stall":
				# Étal de marchand avec auvent en toile
				var stall := Node3D.new()
				stall.position = p_pos
				var table := MeshInstance3D.new()
				var tbox := BoxMesh.new()
				tbox.size = Vector3(4.0, 1.0, 2.5)
				table.mesh = tbox
				table.position = Vector3(0.0, 0.5, 0.0)
				table.material_override = mat_adobe
				stall.add_child(table)

				var awning := MeshInstance3D.new()
				var abox := BoxMesh.new()
				abox.size = Vector3(4.4, 0.15, 2.8)
				awning.mesh = abox
				awning.position = Vector3(0.0, 2.8, 0.0)
				awning.material_override = mat_banner
				stall.add_child(awning)
				props_root.add_child(stall)

			"moisture_vaporator", _:
				if "vaporator" in pid:
					props_root.add_child(_create_moisture_vaporator(p_pos, mat_metal, mat_adobe))

	# 6 Évaporateurs d'humidité périphériques pour le cachet SWG Tatooine
	var vaporator_coords := [
		Vector3(-45.0, 0.0, -35.0),
		Vector3(55.0, 0.0, -40.0),
		Vector3(-50.0, 0.0, 45.0),
		Vector3(60.0, 0.0, 50.0),
		Vector3(0.0, 0.0, -75.0),
		Vector3(0.0, 0.0, 75.0)
	]
	for vc in vaporator_coords:
		props_root.add_child(_create_moisture_vaporator(vc, mat_metal, mat_adobe))


## Crée un évaporateur d'humidité GX-8 authentique SWG (mât, disques, boîtier base + LED cyan)
func _create_moisture_vaporator(pos: Vector3, mat_metal: Material, mat_adobe: Material) -> Node3D:
	var vap := Node3D.new()
	vap.position = pos

	# Boîtier thermo-électrique cubique à la base
	var base_box := MeshInstance3D.new()
	var bbox := BoxMesh.new()
	bbox.size = Vector3(1.6, 1.4, 1.6)
	base_box.mesh = bbox
	base_box.position = Vector3(0.0, 0.7, 0.0)
	base_box.material_override = mat_metal
	vap.add_child(base_box)

	# Voyant LED cyan de condensation nocturne
	var led := OmniLight3D.new()
	led.light_color = Color(0.0, 0.85, 1.0)
	led.light_energy = 1.2
	led.omni_range = 4.0
	led.position = Vector3(0.0, 1.2, 0.9)
	vap.add_child(led)

	# Mât central
	var mast := MeshInstance3D.new()
	var mcyl := CylinderMesh.new()
	mcyl.top_radius = 0.18
	mcyl.bottom_radius = 0.42
	mcyl.height = 8.5
	mast.mesh = mcyl
	mast.position = Vector3(0.0, 4.95, 0.0)
	mast.material_override = mat_metal
	vap.add_child(mast)

	# 3 Disques de condensation thermo-électriques
	for di in range(3):
		var disc := MeshInstance3D.new()
		var dcyl := CylinderMesh.new()
		dcyl.top_radius = 1.6 - di * 0.28
		dcyl.bottom_radius = 1.6 - di * 0.28
		dcyl.height = 0.2
		disc.mesh = dcyl
		disc.position = Vector3(0.0, 4.0 + di * 1.8, 0.0)
		disc.material_override = mat_adobe
		vap.add_child(disc)

	# Antenne sommitale fine
	var top_ant := MeshInstance3D.new()
	var acyl := CylinderMesh.new()
	acyl.top_radius = 0.04
	acyl.bottom_radius = 0.08
	acyl.height = 2.4
	top_ant.mesh = acyl
	top_ant.position = Vector3(0.0, 10.4, 0.0)
	top_ant.material_override = mat_metal
	vap.add_child(top_ant)

	return vap


## 6. Avatar Joueur 3D (Chargement Direct du Modèle Compagnon.vrm via GLTF)
func _setup_player_avatar() -> void:
	_player_node = CharacterBody3D.new()
	_player_node.name = "Player3D"
	_player_node.position = Vector3(0.0, 0.0, 0.0)

	var col := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.45
	cap.height = 1.85
	col.shape = cap
	col.position = Vector3(0.0, 0.92, 0.0)
	_player_node.add_child(col)

	_player_mesh = Node3D.new()
	_player_mesh.name = "AvatarVisualRig"
	_player_node.add_child(_player_mesh)

	# Tentative de chargement du modèle VRM officiel du Compagnon
	var loaded_vrm := false
	if FileAccess.file_exists(VRM_AVATAR_PATH):
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(VRM_AVATAR_PATH, state) == OK:
			var scn := doc.generate_scene(state)
			if scn != null:
				_vrm_avatar = scn
				_vrm_avatar.name = "CompagnonModel"
				# VRM 1.0 (-Z avant) => 180°, VRM 0.x (+Z avant) => 0°
				_vrm_avatar.scale = Vector3(1.0, 1.0, 1.0)
				_vrm_avatar.rotation_degrees = Vector3(0.0, 180.0 if _vrm_is_vrm1(VRM_AVATAR_PATH) else 0.0, 0.0)
				_player_mesh.add_child(_vrm_avatar)
				loaded_vrm = true

				# Recherche du squelette et liaison des os principaux pour l'animation procédurale
				_vrm_skeleton = _vrm_avatar.find_child("*Skeleton3D*", true, false) as Skeleton3D
				if _vrm_skeleton != null:
					_bone_l_arm = _vrm_skeleton.find_bone("J_Bip_L_UpperArm")
					_bone_r_arm = _vrm_skeleton.find_bone("J_Bip_R_UpperArm")
					_bone_l_forearm = _vrm_skeleton.find_bone("J_Bip_L_LowerArm")
					_bone_r_forearm = _vrm_skeleton.find_bone("J_Bip_R_LowerArm")
					_bone_l_leg = _vrm_skeleton.find_bone("J_Bip_L_UpperLeg")
					_bone_r_leg = _vrm_skeleton.find_bone("J_Bip_R_UpperLeg")
					_bone_l_knee = _vrm_skeleton.find_bone("J_Bip_L_LowerLeg")
					_bone_r_knee = _vrm_skeleton.find_bone("J_Bip_R_LowerLeg")
					_bone_spine = _vrm_skeleton.find_bone("J_Bip_C_Spine")
					# Poser immédiatement les bras le long du corps au repos (sort de la T-pose)
					_apply_avatar_idle_pose(0.0)

	# Fallback : Châssis humanoïde mécatronique stylisé si le VRM est absent
	if not loaded_vrm:
		_build_stylized_fallback_avatar()

	_world_root.add_child(_player_node)

	# Anneau de ciblage néon au sol
	_target_marker = MeshInstance3D.new()
	_target_marker.name = "TargetCircleMarker"
	var t_mesh := TorusMesh.new()
	t_mesh.inner_radius = 0.8
	t_mesh.outer_radius = 1.05
	_target_marker.mesh = t_mesh
	var tm_mat := StandardMaterial3D.new()
	tm_mat.albedo_color = Color(0.0, 0.95, 0.85, 0.9)
	tm_mat.emission_enabled = true
	tm_mat.emission = Color(0.0, 0.95, 0.85)
	tm_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_target_marker.material_override = tm_mat
	_target_marker.visible = false
	_world_root.add_child(_target_marker)


func _build_stylized_fallback_avatar() -> void:
	var armor_mat := StandardMaterial3D.new()
	armor_mat.albedo_color = Color(0.18, 0.28, 0.40)
	armor_mat.metallic = 0.5
	armor_mat.roughness = 0.45

	var torso := MeshInstance3D.new()
	var tbox := BoxMesh.new()
	tbox.size = Vector3(0.65, 0.75, 0.35)
	torso.mesh = tbox
	torso.position = Vector3(0.0, 1.05, 0.0)
	torso.material_override = armor_mat
	_player_mesh.add_child(torso)
	_procedural_avatar_nodes.append(torso)


## 7. Particules de Vent & Poussières de Sable Ambiantes (Optimisé)
func _setup_sand_particles() -> void:
	_dust_particles = CPUParticles3D.new()
	_dust_particles.name = "SandDustParticles"
	_dust_particles.amount = 45
	_dust_particles.lifetime = 4.0
	_dust_particles.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	_dust_particles.emission_box_extents = Vector3(45.0, 5.0, 45.0)
	_dust_particles.direction = Vector3(1.0, -0.1, 0.4).normalized()
	_dust_particles.spread = 22.0
	_dust_particles.initial_velocity_min = 3.5
	_dust_particles.initial_velocity_max = 8.5
	_dust_particles.gravity = Vector3(0.0, -0.3, 0.0)

	var p_mesh := SphereMesh.new()
	p_mesh.radius = 0.08
	p_mesh.height = 0.16
	_dust_particles.mesh = p_mesh

	var p_mat := StandardMaterial3D.new()
	p_mat.albedo_color = Color(0.92, 0.78, 0.55, 0.55)
	p_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	p_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_dust_particles.material_override = p_mat
	_world_root.add_child(_dust_particles)


## Positionnement du joueur aux coordonnées monde de Lost Heaven (X, Z absolus)
func set_player_world_position(world_x: float, world_z: float) -> void:
	if _player_node == null:
		return
	var lx := world_x - LH_ANCHOR_X
	var lz := -(world_z - LH_ANCHOR_Z)
	_player_node.position = Vector3(lx, sample_ground_y_local(lx, lz) + 0.12, lz)
	_player_node.reset_physics_interpolation()
	_update_camera_settings(true)


func get_player_world_position() -> Vector2:
	if _player_node == null:
		return Vector2(LH_ANCHOR_X, LH_ANCHOR_Z)
	return Vector2(LH_ANCHOR_X + _player_node.position.x, LH_ANCHOR_Z - _player_node.position.z)


func toggle_camera_mode() -> void:
	if current_camera_mode == CameraMode.THIRD_PERSON:
		set_camera_mode(CameraMode.ISOMETRIC)
	else:
		set_camera_mode(CameraMode.THIRD_PERSON)


func set_camera_mode(mode: CameraMode) -> void:
	current_camera_mode = mode
	if current_camera_mode == CameraMode.THIRD_PERSON:
		camera_pitch = -16.0
		camera_zoom = 5.5
		if _camera != null:
			_camera.fov = 68.0
		camera_mode_changed.emit("3ème Personne (Over-The-Shoulder)")
	else:
		camera_pitch = -45.0
		camera_zoom = 22.0
		if _camera != null:
			_camera.fov = 48.0
		camera_mode_changed.emit("Isométrique 3/4 (T4C / SWG)")
	_update_camera_settings(true)


func _update_camera_settings(instant: bool = false) -> void:
	if _camera_rig == null or _spring_arm == null:
		return
	if instant or not _cam_initialized:
		_cam_yaw_cur = camera_yaw
		_cam_pitch_cur = camera_pitch
		_cam_zoom_cur = camera_zoom
		if _player_node != null:
			_cam_pos_cur = _player_node.position
			_camera_rig.position = _cam_pos_cur
		_camera_rig.rotation_degrees = Vector3(0.0, _cam_yaw_cur, 0.0)
		_spring_arm.rotation_degrees = Vector3(_cam_pitch_cur, 0.0, 0.0)
		_spring_arm.spring_length = _cam_zoom_cur
		_camera_rig.reset_physics_interpolation()
		_cam_initialized = true


func _process(delta: float) -> void:
	if not visible or _camera_rig == null or _spring_arm == null:
		return
	var dt: float = minf(delta, 0.1)
	if not _cam_initialized:
		_update_camera_settings(true)
	else:
		var t_pos: float = 1.0 - exp(-dt * 14.0)
		var t_rot: float = 1.0 - exp(-dt * 18.0)
		var t_zoom: float = 1.0 - exp(-dt * 12.0)
		if _player_node != null:
			var target_player_pos: Vector3 = _player_node.get_global_transform_interpolated().origin if _player_node.is_inside_tree() else _player_node.position
			_cam_pos_cur = _cam_pos_cur.lerp(target_player_pos, t_pos)
			_camera_rig.position = _cam_pos_cur
		_cam_yaw_cur = lerpf(_cam_yaw_cur, camera_yaw, t_rot)
		_cam_pitch_cur = lerpf(_cam_pitch_cur, camera_pitch, t_rot)
		_cam_zoom_cur = lerpf(_cam_zoom_cur, camera_zoom, t_zoom)
		_camera_rig.rotation_degrees = Vector3(0.0, _cam_yaw_cur, 0.0)
		_spring_arm.rotation_degrees = Vector3(_cam_pitch_cur, 0.0, 0.0)
		_spring_arm.spring_length = _cam_zoom_cur

	_step_entities_smooth(dt)


## 8. Boucle Physique : Gravité, Déplacement ZQSD, Sprint, Saut et Animation
func _physics_process(delta: float) -> void:
	if _player_node == null:
		return

	if not is_flight_mode:
		if not _player_node.is_on_floor():
			_player_node.velocity.y -= gravity * delta
		else:
			_player_node.velocity.y = 0.0

	var move_vec := Vector3.ZERO
	var is_sprinting := Input.is_key_pressed(KEY_SHIFT)
	var cur_speed := player_sprint_speed if is_sprinting else player_speed

	var input_dir := Vector2.ZERO
	if Input.is_action_pressed("ui_up") or Input.is_key_pressed(KEY_Z) or Input.is_key_pressed(KEY_W):
		input_dir.y -= 1.0
	if Input.is_action_pressed("ui_down") or Input.is_key_pressed(KEY_S):
		input_dir.y += 1.0
	if Input.is_action_pressed("ui_left") or Input.is_key_pressed(KEY_Q) or Input.is_key_pressed(KEY_A):
		input_dir.x -= 1.0
	if Input.is_action_pressed("ui_right") or Input.is_key_pressed(KEY_D):
		input_dir.x += 1.0

	var ground_y_now: float = sample_ground_y_local(_player_node.position.x, _player_node.position.z)
	if not is_flight_mode and Input.is_physical_key_pressed(KEY_SPACE) and (_player_node.is_on_floor() or absf(_player_node.position.y - ground_y_now) < 0.18):
		_player_node.velocity.y = jump_velocity

	if input_dir != Vector2.ZERO:
		is_click_moving = false
		input_dir = input_dir.normalized()
		var forward := -_camera_rig.transform.basis.z
		var right := _camera_rig.transform.basis.x
		forward.y = 0.0
		right.y = 0.0
		forward = forward.normalized()
		right = right.normalized()
		move_vec = (forward * -input_dir.y) + (right * input_dir.x)
	elif is_click_moving:
		var to_target := click_target_pos - _player_node.position
		to_target.y = 0.0
		if to_target.length() > 0.4:
			move_vec = to_target.normalized()
		else:
			is_click_moving = false
			if _target_marker != null:
				_target_marker.visible = false

	if _player_node.is_on_floor() and not _has_last_track_pos:
		_last_track_pos = _player_node.position
		_has_last_track_pos = true

	var surface: String = get_surface_at(_player_node.position)
	var surf_phys: Dictionary = _get_surface_physics(surface)
	var eff_speed: float = cur_speed * float(surf_phys["speed_mult"])
	var accel: float = float(surf_phys["accel"])
	var decel: float = float(surf_phys["decel"])

	if is_flight_mode:
		var alt_f: float = maxf(_player_node.position.y, 12.0)
		var f_speed: float = clampf(alt_f * 0.85, 32.0, 12000.0)
		if is_sprinting:
			f_speed *= 2.5
		if Input.is_key_pressed(KEY_CTRL):
			f_speed *= 5.0
		var climb: float = 0.0
		if Input.is_physical_key_pressed(KEY_SPACE):
			climb += 1.0
		if Input.is_key_pressed(KEY_C):
			climb -= 1.0
		var target_vel: Vector3 = move_vec * f_speed + Vector3(0.0, climb * f_speed * 0.75, 0.0)
		var t_vel: float = 1.0 - exp(-delta * 6.5)
		_player_node.velocity = _player_node.velocity.lerp(target_vel, t_vel)
		_player_node.position += _player_node.velocity * delta
		if _player_node.position.y < 1.2:
			_player_node.position.y = 1.2
			if _player_node.velocity.y < 0.0:
				_player_node.velocity.y = 0.0
		var f_horiz: float = Vector2(_player_node.velocity.x, _player_node.velocity.z).length()
		if move_vec != Vector3.ZERO:
			var t_ang := atan2(-move_vec.x, -move_vec.z)
			_player_mesh.rotation.y = lerp_angle(_player_mesh.rotation.y, t_ang, 1.0 - exp(-delta * 12.0))
		_apply_avatar_blended_pose(delta, f_horiz, maxf(1.0, f_speed), is_sprinting, true)
		if _camera != null:
			_camera.near = clampf(maxf(0.0, _player_node.position.y) * 0.015, 0.25, 250.0)
			_camera.far = maxf(65000.0, maxf(0.0, _player_node.position.y) + 65000.0)
		_update_unified_sphere_and_sky(delta)
		return

	if _camera != null:
		_camera.near = 0.25
		_camera.far = 65000.0

	var t_accel: float = 1.0 - exp(-delta * maxf(4.0, accel))
	var t_decel: float = 1.0 - exp(-delta * maxf(4.0, decel))
	if move_vec != Vector3.ZERO:
		_is_moving = true
		_player_node.velocity.x = lerpf(_player_node.velocity.x, move_vec.x * eff_speed, t_accel)
		_player_node.velocity.z = lerpf(_player_node.velocity.z, move_vec.z * eff_speed, t_accel)

		# Orientation rigoureuse face à la destination de marche (vers l'avant)
		var target_angle := atan2(-move_vec.x, -move_vec.z)
		_player_mesh.rotation.y = lerp_angle(_player_mesh.rotation.y, target_angle, 1.0 - exp(-delta * 14.0))

		if _player_node.is_on_floor() or absf(_player_node.position.y - ground_y_now) < 0.22:
			var flat_now := Vector2(_player_node.position.x, _player_node.position.z)
			var flat_last := Vector2(_last_track_pos.x, _last_track_pos.z)
			if not _has_last_track_pos or flat_now.distance_to(flat_last) >= TRACK_STEP_DIST:
				_last_track_pos = _player_node.position
				_has_last_track_pos = true
				if bool(surf_phys["leaves_tracks"]):
					_stamp_sand_track(_player_node.position, _player_mesh.rotation.y, surface)
				player_footstep_3d.emit(surface, is_sprinting)
	else:
		_is_moving = false
		_player_node.velocity.x = lerpf(_player_node.velocity.x, 0.0, t_decel)
		_player_node.velocity.z = lerpf(_player_node.velocity.z, 0.0, t_decel)

	var in_air: bool = not _player_node.is_on_floor() and absf(_player_node.position.y - ground_y_now) >= 0.22
	var horiz_spd: float = Vector2(_player_node.velocity.x, _player_node.velocity.z).length()
	_apply_avatar_blended_pose(delta, horiz_spd, maxf(1.0, eff_speed), is_sprinting, in_air)

	_player_node.move_and_slide()
	if not is_flight_mode:
		var post_gy: float = sample_ground_y_local(_player_node.position.x, _player_node.position.z)
		if _player_node.position.y < post_gy:
			_player_node.position.y = post_gy
			if _player_node.velocity.y < 0.0:
				_player_node.velocity.y = 0.0
	if _player_node.position.distance_squared_to(_last_emitted_player_pos) > 0.0004:
		_last_emitted_player_pos = _player_node.position
		player_moved_3d.emit(_player_node.position)

	_update_unified_sphere_and_sky(delta)

	if _dust_particles != null:
		_dust_particles.position = _player_node.position


## Pose procédurale unifiée avec blend continu Idle ↔ Marche ↔ Sprint ↔ Air/Vol
func _apply_avatar_blended_pose(delta: float, horiz_speed: float, max_walk: float, is_sprinting: bool, in_air: bool) -> void:
	_idle_timer += delta
	var target_walk: float = clampf(horiz_speed / maxf(1.0, max_walk), 0.0, 1.0) if not in_air else 0.0
	var target_run: float = target_walk if (is_sprinting and not in_air) else 0.0
	var target_air: float = 1.0 if in_air else 0.0
	var tb: float = 1.0 - exp(-delta * 10.0)
	_walk_blend = lerpf(_walk_blend, target_walk, tb)
	_run_blend = lerpf(_run_blend, target_run, tb)
	_air_blend = lerpf(_air_blend, target_air, 1.0 - exp(-delta * 8.0))
	_walk_cycle += delta * lerpf(8.5, 13.5, _run_blend) * maxf(0.15, _walk_blend)

	if _vrm_avatar != null:
		var walk_bob: float = absf(sin(_walk_cycle * 2.0)) * 0.055 * _walk_blend
		var idle_bob: float = sin(_idle_timer * 1.6) * 0.012 * (1.0 - _walk_blend) * (1.0 - _air_blend)
		_vrm_avatar.position.y = lerpf(_vrm_avatar.position.y, walk_bob + idle_bob, 1.0 - exp(-delta * 12.0))
		var target_tilt_x: float = lerpf(0.0, -0.22, _air_blend * clampf(horiz_speed / 25.0, 0.0, 1.0))
		var target_tilt_z: float = sin(_walk_cycle) * 0.032 * _walk_blend
		_flight_tilt_x = lerpf(_flight_tilt_x, target_tilt_x, 1.0 - exp(-delta * 8.0))
		_flight_tilt_z = lerpf(_flight_tilt_z, target_tilt_z, 1.0 - exp(-delta * 10.0))
		_vrm_avatar.rotation.x = _flight_tilt_x
		_vrm_avatar.rotation.z = _flight_tilt_z

	if _vrm_skeleton == null:
		return
	var breathe := sin(_idle_timer * 1.8) * 0.025
	var arm_amp: float = lerpf(0.42, 0.62, _run_blend) * _walk_blend
	var leg_amp: float = lerpf(0.50, 0.72, _run_blend) * _walk_blend
	var arm_sw := sin(_walk_cycle) * arm_amp
	var leg_sw := sin(_walk_cycle) * leg_amp
	var air_arm_back := deg_to_rad(18.0) * _air_blend

	if _bone_l_arm >= 0:
		var q_l := Quaternion(Vector3(0, 0, 1), -deg_to_rad(70.0 + breathe * 36.0 * (1.0 - _walk_blend))) * Quaternion(Vector3(1, 0, 0), arm_sw + air_arm_back)
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_arm, q_l)
	if _bone_r_arm >= 0:
		var q_r := Quaternion(Vector3(0, 0, 1), deg_to_rad(70.0 + breathe * 36.0 * (1.0 - _walk_blend))) * Quaternion(Vector3(1, 0, 0), -arm_sw + air_arm_back)
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_arm, q_r)
	if _bone_l_forearm >= 0:
		var fa_l: float = deg_to_rad(lerpf(12.0, 28.0, _walk_blend)) + absf(arm_sw) * 0.22
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_forearm, Quaternion(Vector3(1, 0, 0), fa_l))
	if _bone_r_forearm >= 0:
		var fa_r: float = deg_to_rad(lerpf(12.0, 28.0, _walk_blend)) + absf(arm_sw) * 0.22
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_forearm, Quaternion(Vector3(1, 0, 0), fa_r))
	if _bone_l_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_leg, Quaternion(Vector3(1, 0, 0), -leg_sw + deg_to_rad(10.0) * _air_blend))
	if _bone_r_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_leg, Quaternion(Vector3(1, 0, 0), leg_sw + deg_to_rad(18.0) * _air_blend))
	if _bone_l_knee >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, leg_sw) * 0.65 + deg_to_rad(16.0) * _air_blend))
	if _bone_r_knee >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, -leg_sw) * 0.65 + deg_to_rad(10.0) * _air_blend))
	if _bone_spine >= 0:
		var sp_x: float = deg_to_rad(breathe * 14.0 * (1.0 - _walk_blend) + lerpf(5.0, 11.0, _run_blend) * _walk_blend + 10.0 * _air_blend)
		var sp_y: float = sin(_walk_cycle) * 0.06 * _walk_blend
		_vrm_skeleton.set_bone_pose_rotation(_bone_spine, Quaternion(Vector3(0, 1, 0), sp_y) * Quaternion(Vector3(1, 0, 0), sp_x))


## Pose Procédurale au Repos (Bras le long du corps, respiration naturelle — Fin de la T-Pose)
func _apply_avatar_idle_pose(time: float) -> void:
	if _vrm_skeleton == null:
		return
	var breathe := sin(time * 1.8) * 0.025
	# Bras gauche et droit abaissés le long du corps (~72° autour de Z)
	if _bone_l_arm >= 0:
		var q_l := Quaternion(Vector3(0, 0, 1), -deg_to_rad(70.0 + breathe * 40.0)) * Quaternion(Vector3(1, 0, 0), deg_to_rad(5.0))
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_arm, q_l)
	if _bone_r_arm >= 0:
		var q_r := Quaternion(Vector3(0, 0, 1), deg_to_rad(70.0 + breathe * 40.0)) * Quaternion(Vector3(1, 0, 0), deg_to_rad(5.0))
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_arm, q_r)
	# Avant-bras légèrement fléchis
	if _bone_l_forearm >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_forearm, Quaternion(Vector3(1, 0, 0), deg_to_rad(12.0)))
	if _bone_r_forearm >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_forearm, Quaternion(Vector3(1, 0, 0), deg_to_rad(12.0)))
	# Jambes droites
	if _bone_l_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_leg, Quaternion.IDENTITY)
	if _bone_r_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_leg, Quaternion.IDENTITY)
	if _bone_l_knee >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_knee, Quaternion.IDENTITY)
	if _bone_r_knee >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_knee, Quaternion.IDENTITY)
	# Légère inclinaison colonne vertébrale
	if _bone_spine >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_spine, Quaternion(Vector3(1, 0, 0), deg_to_rad(breathe * 15.0)))


## Pose Procédurale de Course / Marche (Balancement des bras et des jambes)
func _apply_avatar_walk_pose(cycle: float) -> void:
	if _vrm_skeleton == null:
		return
	var arm_swing := sin(cycle) * 0.45
	var leg_swing := sin(cycle) * 0.55

	# Bras en opposition de phase avec les jambes
	if _bone_l_arm >= 0:
		var q_l := Quaternion(Vector3(0, 0, 1), -deg_to_rad(68.0)) * Quaternion(Vector3(1, 0, 0), arm_swing)
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_arm, q_l)
	if _bone_r_arm >= 0:
		var q_r := Quaternion(Vector3(0, 0, 1), deg_to_rad(68.0)) * Quaternion(Vector3(1, 0, 0), -arm_swing)
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_arm, q_r)

	# Avant-bras fléchis pendant la course
	if _bone_l_forearm >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_forearm, Quaternion(Vector3(1, 0, 0), deg_to_rad(25.0) + abs(arm_swing) * 0.2))
	if _bone_r_forearm >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_forearm, Quaternion(Vector3(1, 0, 0), deg_to_rad(25.0) + abs(arm_swing) * 0.2))

	# Jambes alternées
	if _bone_l_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_leg, Quaternion(Vector3(1, 0, 0), -leg_swing))
	if _bone_r_leg >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_leg, Quaternion(Vector3(1, 0, 0), leg_swing))

	# Genoux pliés vers l'arrière
	if _bone_l_knee >= 0:
		var k_l := maxf(0.0, leg_swing) * 0.65
		_vrm_skeleton.set_bone_pose_rotation(_bone_l_knee, Quaternion(Vector3(1, 0, 0), k_l))
	if _bone_r_knee >= 0:
		var k_r := maxf(0.0, -leg_swing) * 0.65
		_vrm_skeleton.set_bone_pose_rotation(_bone_r_knee, Quaternion(Vector3(1, 0, 0), k_r))

	if _bone_spine >= 0:
		_vrm_skeleton.set_bone_pose_rotation(_bone_spine, Quaternion(Vector3(1, 0, 0), deg_to_rad(6.0)))


## 9. Contrôles Souris & Clavier : Clic Gauche Orientation/Marche, Clic Droit Menu Radial, Zoom Molette
func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed:
				_is_left_down = true
				_left_down_pos = mb.position
				_left_dragged = false
			else:
				_is_left_down = false
				if not _left_dragged:
					# Clic gauche franc (< 6px de mouvement) : déplacement vers le point cliqué
					_handle_left_click(mb.position)
		elif mb.button_index == MOUSE_BUTTON_RIGHT:
			if mb.pressed:
				_is_right_down = true
				_right_down_pos = mb.position
				_right_dragged = false
			else:
				_is_right_down = false
				if not _right_dragged:
					# Clic droit franc (< 6px de mouvement) : ouverture du menu radial SWG
					_handle_right_click(mb.position)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_zoom_camera(-1.0)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_zoom_camera(1.0)
	elif event is InputEventMouseMotion:
		var mm := event as InputEventMouseMotion
		var delta_rot: Vector2 = mm.relative
		if _is_left_down:
			if (mm.position - _left_down_pos).length() > 6.0:
				_left_dragged = true
			# Clic gauche glissé : Orbite de caméra libre (Free-look sans faire tourner le corps du personnage)
			camera_yaw -= delta_rot.x * 0.32
			camera_pitch = clampf(camera_pitch - delta_rot.y * 0.25, -78.0, 42.0)
			_update_camera_settings()
		elif _is_right_down:
			if (mm.position - _right_down_pos).length() > 6.0:
				_right_dragged = true
			# Clic droit glissé : Orientation du personnage + caméra dans la direction de visée
			camera_yaw -= delta_rot.x * 0.32
			camera_pitch = clampf(camera_pitch - delta_rot.y * 0.25, -78.0, 42.0)
			_update_camera_settings()
			if _player_mesh != null:
				var look_yaw := deg_to_rad(camera_yaw)
				_player_mesh.rotation.y = look_yaw


func _zoom_camera(dir: float) -> void:
	var step := 0.6 if current_camera_mode == CameraMode.THIRD_PERSON else 2.5
	camera_zoom += dir * step
	if current_camera_mode == CameraMode.THIRD_PERSON:
		camera_zoom = clampf(camera_zoom, MIN_ZOOM_3RD, MAX_ZOOM_3RD)
	else:
		camera_zoom = clampf(camera_zoom, MIN_ZOOM_ISO, MAX_ZOOM_ISO)
	_update_camera_settings()


func _handle_left_click(screen_pos: Vector2) -> void:
	if _camera == null:
		return
	var from := _camera.project_ray_origin(screen_pos)
	var dir := _camera.project_ray_normal(screen_pos)

	if abs(dir.y) > 0.0001:
		var plane_y: float = _player_node.position.y if _player_node != null else 0.0
		var t := (plane_y - from.y) / dir.y
		if t > 0.0:
			var hit_pos := from + dir * t
			hit_pos.y = sample_ground_y_local(hit_pos.x, hit_pos.z)
			click_target_pos = hit_pos
			is_click_moving = true
			if _target_marker != null:
				_target_marker.position = Vector3(hit_pos.x, hit_pos.y + 0.08, hit_pos.z)
				_target_marker.visible = true
			# Aligner immédiatement l'orientation de l'avatar vers le point de destination
			if _player_mesh != null and _player_node != null:
				var to_pt := hit_pos - _player_node.position
				to_pt.y = 0.0
				if to_pt.length() > 0.2:
					_player_mesh.rotation.y = atan2(-to_pt.x, -to_pt.z)
			terrain_clicked_3d.emit(hit_pos)


func _handle_right_click(screen_pos: Vector2) -> void:
	if _camera == null:
		return
	var from := _camera.project_ray_origin(screen_pos)
	var dir := _camera.project_ray_normal(screen_pos)
	var hit_pos := Vector3.ZERO
	if abs(dir.y) > 0.0001:
		var plane_y: float = _player_node.position.y if _player_node != null else 0.0
		var t := (plane_y - from.y) / dir.y
		if t > 0.0:
			hit_pos = from + dir * t
			hit_pos.y = sample_ground_y_local(hit_pos.x, hit_pos.z)
	# Émission vers main.gd pour ouvrir le menu radial SWG
	terrain_right_clicked_3d.emit(screen_pos, hit_pos)


## 10. Synchronisation Dynamique des Entités Monde (PNJ, Joueurs, Drones, Bêtes) en 3D avec modèles VRM du stock
func _pick_vrm_path_for_entity(oid: int, kind: String, lifecycle_stage: String = "maturity") -> String:
	if kind == "player":
		if FileAccess.file_exists(VRM_AVATAR_PATH):
			return VRM_AVATAR_PATH
	var pool: Array[String] = NPC_VRM_POOL
	if kind == "npc":
		if lifecycle_stage == "child":
			pool = NPC_CHILD_VRM_POOL
		elif lifecycle_stage == "elder":
			pool = NPC_ELDER_VRM_POOL
	var available: Array[String] = []
	for p in pool:
		if FileAccess.file_exists(p) and not _vrm_load_failed.has(p):
			available.append(p)
	if available.is_empty() and pool != NPC_VRM_POOL:
		for p in NPC_VRM_POOL:
			if FileAccess.file_exists(p) and not _vrm_load_failed.has(p):
				available.append(p)
	if available.is_empty():
		return VRM_AVATAR_PATH if FileAccess.file_exists(VRM_AVATAR_PATH) else ""
	return available[absi(oid) % available.size()]


func _get_or_load_vrm_template(path: String) -> Node3D:
	if path.is_empty() or _vrm_load_failed.has(path):
		return null
	if _npc_vrm_templates.has(path):
		return _npc_vrm_templates[path] as Node3D
	if not FileAccess.file_exists(path):
		_vrm_load_failed[path] = true
		return null
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(path, state) != OK:
		_vrm_load_failed[path] = true
		return null
	var scn := doc.generate_scene(state) as Node3D
	if scn == null:
		_vrm_load_failed[path] = true
		return null
	_npc_vrm_templates[path] = scn
	return scn


static func _find_bone_any(skel: Skeleton3D, names: Array[String]) -> int:
	if skel == null:
		return -1
	for n in names:
		var idx := skel.find_bone(n)
		if idx >= 0:
			return idx
	return -1


static func _compute_down_arm_sign(skel: Skeleton3D, arm_idx: int, fore_idx: int, fallback: float) -> float:
	if skel == null or arm_idx < 0 or fore_idx < 0:
		return fallback
	var arm_rest := skel.get_bone_global_rest(arm_idx)
	var fore_rest := skel.get_bone_global_rest(fore_idx)
	var limb_world := (fore_rest.origin - arm_rest.origin)
	if limb_world.length_squared() < 0.0001:
		return fallback
	var limb_local := arm_rest.basis.inverse() * limb_world.normalized()
	var y_pos := (arm_rest.basis * (Quaternion(Vector3(0, 0, 1), deg_to_rad(70.0)) * limb_local)).y
	var y_neg := (arm_rest.basis * (Quaternion(Vector3(0, 0, 1), deg_to_rad(-70.0)) * limb_local)).y
	return 1.0 if y_pos < y_neg else -1.0


static func _extract_vrm_bones(skel: Skeleton3D) -> Dictionary:
	var l_arm := _find_bone_any(skel, ["J_Bip_L_UpperArm", "upperarm_l", "UpperArm_L", "LeftUpperArm", "leftUpperArm", "upper_arm.L"])
	var r_arm := _find_bone_any(skel, ["J_Bip_R_UpperArm", "upperarm_r", "UpperArm_R", "RightUpperArm", "rightUpperArm", "upper_arm.R"])
	var l_fore := _find_bone_any(skel, ["J_Bip_L_LowerArm", "lowerarm_l", "LowerArm_L", "LeftLowerArm", "leftLowerArm", "forearm.L"])
	var r_fore := _find_bone_any(skel, ["J_Bip_R_LowerArm", "lowerarm_r", "LowerArm_R", "RightLowerArm", "rightLowerArm", "forearm.R"])
	return {
		"l_arm": l_arm,
		"r_arm": r_arm,
		"l_fore": l_fore,
		"r_fore": r_fore,
		"l_arm_sign": _compute_down_arm_sign(skel, l_arm, l_fore, -1.0),
		"r_arm_sign": _compute_down_arm_sign(skel, r_arm, r_fore, 1.0),
		"l_leg": _find_bone_any(skel, ["J_Bip_L_UpperLeg", "thigh_l", "Thigh_L", "LeftUpperLeg", "leftUpperLeg", "thigh.L"]),
		"r_leg": _find_bone_any(skel, ["J_Bip_R_UpperLeg", "thigh_r", "Thigh_R", "RightUpperLeg", "rightUpperLeg", "thigh.R"]),
		"l_knee": _find_bone_any(skel, ["J_Bip_L_LowerLeg", "calf_l", "Calf_L", "LeftLowerLeg", "leftLowerLeg", "shin.L"]),
		"r_knee": _find_bone_any(skel, ["J_Bip_R_LowerLeg", "calf_r", "Calf_R", "RightLowerLeg", "rightLowerLeg", "shin.R"]),
		"spine": _find_bone_any(skel, ["J_Bip_C_Spine", "spine_01", "Spine_01", "Spine", "spine"]),
	}


static func _apply_npc_vrm_pose_blended(skel: Skeleton3D, bones: Dictionary, cycle: float, walk_blend: float, now_s: float) -> void:
	if skel == null or not is_instance_valid(skel):
		return
	var wb: float = clampf(walk_blend, 0.0, 1.0)
	var l_arm: int = int(bones.get("l_arm", -1))
	var r_arm: int = int(bones.get("r_arm", -1))
	var l_fore: int = int(bones.get("l_fore", -1))
	var r_fore: int = int(bones.get("r_fore", -1))
	var l_sign: float = float(bones.get("l_arm_sign", -1.0))
	var r_sign: float = float(bones.get("r_arm_sign", 1.0))
	var l_leg: int = int(bones.get("l_leg", -1))
	var r_leg: int = int(bones.get("r_leg", -1))
	var l_knee: int = int(bones.get("l_knee", -1))
	var r_knee: int = int(bones.get("r_knee", -1))
	var br := sin(now_s * 1.4) * 0.025 * (1.0 - wb)
	var arm_sw := sin(cycle) * 0.42 * wb
	var leg_sw := sin(cycle) * 0.50 * wb
	if l_arm >= 0:
		skel.set_bone_pose_rotation(l_arm, Quaternion(Vector3(0, 0, 1), l_sign * deg_to_rad(lerpf(70.0, 68.0, wb) + br * 35.0)) * Quaternion(Vector3(1, 0, 0), arm_sw + deg_to_rad(5.0 * (1.0 - wb))))
	if r_arm >= 0:
		skel.set_bone_pose_rotation(r_arm, Quaternion(Vector3(0, 0, 1), r_sign * deg_to_rad(lerpf(70.0, 68.0, wb) + br * 35.0)) * Quaternion(Vector3(1, 0, 0), -arm_sw + deg_to_rad(5.0 * (1.0 - wb))))
	if l_fore >= 0:
		skel.set_bone_pose_rotation(l_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(lerpf(10.0, 18.0, wb))))
	if r_fore >= 0:
		skel.set_bone_pose_rotation(r_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(lerpf(10.0, 18.0, wb))))
	if l_leg >= 0:
		skel.set_bone_pose_rotation(l_leg, Quaternion(Vector3(1, 0, 0), -leg_sw))
	if r_leg >= 0:
		skel.set_bone_pose_rotation(r_leg, Quaternion(Vector3(1, 0, 0), leg_sw))
	if l_knee >= 0:
		skel.set_bone_pose_rotation(l_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, leg_sw) * 0.6))
	if r_knee >= 0:
		skel.set_bone_pose_rotation(r_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, -leg_sw) * 0.6))


func _step_entities_smooth(delta: float) -> void:
	if _active_entities_3d.is_empty():
		return
	var now_s := float(Time.get_ticks_msec()) * 0.001
	var t_pos: float = 1.0 - exp(-delta * 9.0)
	var t_yaw: float = 1.0 - exp(-delta * 10.0)
	var t_blend: float = 1.0 - exp(-delta * 8.0)
	for oid in _active_entities_3d.keys():
		var ent_node: Node3D = _active_entities_3d[oid]
		if ent_node == null or not is_instance_valid(ent_node):
			continue
		var meta: Dictionary = _entity_3d_meta.get(oid, {})
		var target_pos: Vector3 = meta.get("target_pos", ent_node.position)
		var prev_pos: Vector3 = ent_node.position
		ent_node.position = ent_node.position.lerp(target_pos, t_pos)
		var delta_v := ent_node.position - prev_pos
		var horiz_step := Vector2(delta_v.x, delta_v.z).length()
		var inst_speed := horiz_step / maxf(0.001, delta)
		var want_wb: float = clampf(inst_speed / 3.5, 0.0, 1.0) if horiz_step > 0.003 else 0.0
		var wb: float = lerpf(float(meta.get("walk_blend", 0.0)), want_wb, t_blend)
		meta["walk_blend"] = wb
		var rig: Node3D = meta.get("rig") as Node3D
		if rig != null and is_instance_valid(rig):
			if horiz_step > 0.006:
				var target_yaw := atan2(-delta_v.x, -delta_v.z)
				rig.rotation.y = lerp_angle(rig.rotation.y, target_yaw, t_yaw)
			meta["walk_cycle"] = float(meta.get("walk_cycle", 0.0)) + delta * lerpf(1.2, 8.5, wb)
			if bool(meta.get("has_vrm", false)):
				var skel: Skeleton3D = meta.get("skel") as Skeleton3D
				var bones: Dictionary = meta.get("bones", {})
				_apply_npc_vrm_pose_blended(skel, bones, float(meta["walk_cycle"]), wb, now_s + float(oid % 13))
				var vnode: Node3D = meta.get("vrm_node") as Node3D
				if vnode != null and is_instance_valid(vnode):
					vnode.position.y = absf(sin(float(meta["walk_cycle"]) * 2.0)) * 0.04 * wb


static func _apply_npc_vrm_pose(skel: Skeleton3D, bones: Dictionary, cycle: float, moving: bool) -> void:
	if skel == null or not is_instance_valid(skel):
		return
	var l_arm: int = int(bones.get("l_arm", -1))
	var r_arm: int = int(bones.get("r_arm", -1))
	var l_fore: int = int(bones.get("l_fore", -1))
	var r_fore: int = int(bones.get("r_fore", -1))
	var l_sign: float = float(bones.get("l_arm_sign", -1.0))
	var r_sign: float = float(bones.get("r_arm_sign", 1.0))
	var l_leg: int = int(bones.get("l_leg", -1))
	var r_leg: int = int(bones.get("r_leg", -1))
	var l_knee: int = int(bones.get("l_knee", -1))
	var r_knee: int = int(bones.get("r_knee", -1))
	if moving:
		var arm_sw := sin(cycle) * 0.42
		var leg_sw := sin(cycle) * 0.50
		if l_arm >= 0:
			skel.set_bone_pose_rotation(l_arm, Quaternion(Vector3(0, 0, 1), l_sign * deg_to_rad(68.0)) * Quaternion(Vector3(1, 0, 0), arm_sw))
		if r_arm >= 0:
			skel.set_bone_pose_rotation(r_arm, Quaternion(Vector3(0, 0, 1), r_sign * deg_to_rad(68.0)) * Quaternion(Vector3(1, 0, 0), -arm_sw))
		if l_fore >= 0:
			skel.set_bone_pose_rotation(l_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(16.0)))
		if r_fore >= 0:
			skel.set_bone_pose_rotation(r_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(16.0)))
		if l_leg >= 0:
			skel.set_bone_pose_rotation(l_leg, Quaternion(Vector3(1, 0, 0), -leg_sw))
		if r_leg >= 0:
			skel.set_bone_pose_rotation(r_leg, Quaternion(Vector3(1, 0, 0), leg_sw))
		if l_knee >= 0:
			skel.set_bone_pose_rotation(l_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, leg_sw) * 0.6))
		if r_knee >= 0:
			skel.set_bone_pose_rotation(r_knee, Quaternion(Vector3(1, 0, 0), maxf(0.0, -leg_sw) * 0.6))
	else:
		var br := sin(cycle * 1.4) * 0.025
		if l_arm >= 0:
			skel.set_bone_pose_rotation(l_arm, Quaternion(Vector3(0, 0, 1), l_sign * deg_to_rad(70.0 + br * 35.0)) * Quaternion(Vector3(1, 0, 0), deg_to_rad(5.0)))
		if r_arm >= 0:
			skel.set_bone_pose_rotation(r_arm, Quaternion(Vector3(0, 0, 1), r_sign * deg_to_rad(70.0 + br * 35.0)) * Quaternion(Vector3(1, 0, 0), deg_to_rad(5.0)))
		if l_fore >= 0:
			skel.set_bone_pose_rotation(l_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(10.0)))
		if r_fore >= 0:
			skel.set_bone_pose_rotation(r_fore, Quaternion(Vector3(1, 0, 0), deg_to_rad(10.0)))
		if l_leg >= 0:
			skel.set_bone_pose_rotation(l_leg, Quaternion.IDENTITY)
		if r_leg >= 0:
			skel.set_bone_pose_rotation(r_leg, Quaternion.IDENTITY)
		if l_knee >= 0:
			skel.set_bone_pose_rotation(l_knee, Quaternion.IDENTITY)
		if r_knee >= 0:
			skel.set_bone_pose_rotation(r_knee, Quaternion.IDENTITY)


func _vrm_scale_for_stage(vrm_path: String, lifecycle_stage: String) -> float:
	if lifecycle_stage == "child":
		if vrm_path.ends_with("Child_Girl_Scrapaltai.vrm"):
			return 1.20 # h_glb≈0.98m → ~1.18m en jeu
		if vrm_path.ends_with("Child_Boy_Scrapaltai.vrm"):
			return 0.97 # h_glb≈1.22m → ~1.19m en jeu
		return 0.68 # fallback si modèle adulte
	if lifecycle_stage == "apprentice":
		return 0.92
	return 1.0


func _apply_stage_visual_adjustments(ent_node: Node3D, kind: String, lifecycle_stage: String) -> void:
	if ent_node == null or kind != "npc":
		return
	var rig: Node3D = ent_node.get_node_or_null("VisualRig") as Node3D
	if rig != null:
		var fb := rig.get_node_or_null("FallbackMesh") as Node3D
		if fb != null:
			var fs := 0.70 if lifecycle_stage == "child" else (0.92 if lifecycle_stage == "apprentice" else 1.0)
			fb.scale = Vector3(fs, fs, fs)
	for ch in ent_node.get_children():
		if ch is Label3D:
			(ch as Label3D).position.y = 1.50 if lifecycle_stage == "child" else 2.15


func _attach_vrm_to_entity_node(root: Node3D, oid: int, kind: String, meta: Dictionary, lifecycle_stage: String = "maturity") -> bool:
	var vrm_path := _pick_vrm_path_for_entity(oid, kind, lifecycle_stage)
	if vrm_path.is_empty():
		return false
	var tmpl := _get_or_load_vrm_template(vrm_path)
	if tmpl == null:
		return false
	var clone := tmpl.duplicate() as Node3D
	if clone == null:
		return false
	var rig: Node3D = meta.get("rig") as Node3D
	if rig == null:
		return false
	var old_vrm: Node = rig.get_node_or_null("VrmModel")
	if old_vrm != null:
		rig.remove_child(old_vrm)
		old_vrm.queue_free()
	clone.name = "VrmModel"
	var sc := _vrm_scale_for_stage(vrm_path, lifecycle_stage)
	clone.scale = Vector3(sc, sc, sc)
	# Fix PNJ qui marchent à reculons : VRM 1.0 => 180°, VRM 0.x => 0°
	clone.rotation_degrees = Vector3(0.0, 180.0 if _vrm_is_vrm1(vrm_path) else 0.0, 0.0)
	var fallback: Node = rig.get_node_or_null("FallbackMesh")
	if fallback != null:
		fallback.visible = false
	rig.add_child(clone)
	_apply_stage_visual_adjustments(root, kind, lifecycle_stage)
	var skel := clone.find_child("*Skeleton3D*", true, false) as Skeleton3D
	var bones := _extract_vrm_bones(skel)
	_apply_npc_vrm_pose(skel, bones, float(oid % 17), false)
	meta["has_vrm"] = true
	meta["vrm_node"] = clone
	meta["skel"] = skel
	meta["bones"] = bones
	meta["vrm_path"] = vrm_path
	meta["lifecycle_stage"] = lifecycle_stage
	return true


func sync_entities_from_manager(entity_mgr: Node, local_possessed_id: int) -> void:
	if entity_mgr == null or not entity_mgr.has_method("get_all_entities"):
		return
	if _entities_root == null:
		return

	var ref_pos := _player_node.position if _player_node != null else Vector3.ZERO
	var max_r2: float = ENTITY_3D_SYNC_RADIUS_M * ENTITY_3D_SYNC_RADIUS_M
	var all_ents: Array = entity_mgr.get_all_entities()
	var current_ids: Dictionary = {}
	var candidates: Array = []

	for e_node in all_ents:
		if e_node == null or not is_instance_valid(e_node):
			continue
		var oid: int = int(e_node.get("object_id"))
		if oid <= 0 or oid == local_possessed_id:
			continue
		var world_pos: Vector3 = e_node.get_world_pos_3d() if e_node.has_method("get_world_pos_3d") else (e_node.get("core3_pos") if e_node.get("core3_pos") != null else Vector3.ZERO)
		var lx_e: float = world_pos.x - LH_ANCHOR_X
		var lz_e: float = -(world_pos.z - LH_ANCHOR_Z)
		var dx_e: float = lx_e - ref_pos.x
		var dz_e: float = lz_e - ref_pos.z
		if dx_e * dx_e + dz_e * dz_e > max_r2:
			continue
		var pos_3d := Vector3(lx_e, sample_ground_y_local(lx_e, lz_e), lz_e)
		var dist := pos_3d.distance_to(ref_pos)
		if dist > ENTITY_3D_SYNC_RADIUS_M:
			continue
		var kind: String = str(e_node.get("kind"))
		var stage_raw: Variant = e_node.get("lifecycle_stage")
		var stage: String = str(stage_raw).strip_edges() if stage_raw != null else "maturity"
		if stage == "":
			stage = "maturity"
		var d_name: String = str(e_node.get_display_name()) if e_node.has_method("get_display_name") else str(e_node.get("label_text"))
		candidates.append({"oid": oid, "kind": kind, "name": d_name, "pos_3d": pos_3d, "dist": dist, "stage": stage})

	candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["dist"]) < float(b["dist"]))

	var active_vrm_count := 0
	var vrm_loaded_this_frame := 0
	var now_s := float(Time.get_ticks_msec()) * 0.001

	for item_v in candidates:
		var item: Dictionary = item_v
		var oid: int = int(item["oid"])
		var kind: String = str(item["kind"])
		var d_name: String = str(item["name"])
		var pos_3d: Vector3 = item["pos_3d"]
		var dist: float = float(item["dist"])
		var stage: String = str(item.get("stage", "maturity"))
		current_ids[oid] = true

		if not _active_entities_3d.has(oid):
			var ent_3d := _create_entity_3d_node(oid, kind, d_name, pos_3d)
			_apply_stage_visual_adjustments(ent_3d, kind, stage)
			_entities_root.add_child(ent_3d)
			_active_entities_3d[oid] = ent_3d
			_entity_3d_meta[oid] = {
				"rig": ent_3d.get_node_or_null("VisualRig"),
				"skel": null,
				"bones": {},
				"walk_cycle": float(oid % 31) * 0.4,
				"walk_blend": 0.0,
				"has_vrm": false,
				"vrm_node": null,
				"last_pos": pos_3d,
				"target_pos": pos_3d,
				"lifecycle_stage": stage,
			}

		var ent_node: Node3D = _active_entities_3d[oid]
		var meta: Dictionary = _entity_3d_meta.get(oid, {})
		if ent_node != null and is_instance_valid(ent_node):
			meta["target_pos"] = pos_3d
			var prev_stage: String = str(meta.get("lifecycle_stage", "maturity"))
			var stage_changed: bool = (kind == "npc" and prev_stage != stage)
			if stage_changed:
				_apply_stage_visual_adjustments(ent_node, kind, stage)
				meta["lifecycle_stage"] = stage

			# Upgrade progressif vers vrai VRM du stock (1 nouveau chargement max/frame pour 0 freeze)
			var wants_vrm := (kind == "npc" or kind == "player") and dist <= VRM_LOD_DIST_M and active_vrm_count < MAX_VRM_NPCS_3D
			if wants_vrm:
				var need_swap := stage_changed and _pick_vrm_path_for_entity(oid, kind, stage) != str(meta.get("vrm_path", ""))
				if bool(meta.get("has_vrm", false)) and not need_swap:
					active_vrm_count += 1
				elif vrm_loaded_this_frame < 1:
					var vp := _pick_vrm_path_for_entity(oid, kind, stage)
					var already_cached := _npc_vrm_templates.has(vp)
					if _attach_vrm_to_entity_node(ent_node, oid, kind, meta, stage):
						active_vrm_count += 1
						if not already_cached:
							vrm_loaded_this_frame += 1

	# Nettoyage des entités hors portée / disparues
	var to_remove: Array = []
	for oid in _active_entities_3d.keys():
		if not current_ids.has(oid):
			to_remove.append(oid)
	for oid in to_remove:
		var n: Node = _active_entities_3d[oid]
		if n != null and is_instance_valid(n):
			n.queue_free()
		_active_entities_3d.erase(oid)
		_entity_3d_meta.erase(oid)


func _get_emergent_mat(key: String, color: Color, roughness: float = 0.88, metallic: float = 0.05, emission_energy: float = 0.0) -> StandardMaterial3D:
	if _emergent_mats.has(key):
		return _emergent_mats[key] as StandardMaterial3D
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = roughness
	mat.metallic = metallic
	if emission_energy > 0.0:
		mat.emission_enabled = true
		mat.emission = color
		mat.emission_energy_multiplier = emission_energy
	_emergent_mats[key] = mat
	return mat


func _add_emergent_part(parent: Node3D, mesh: Mesh, mat: StandardMaterial3D, pos: Vector3) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.position = pos
	parent.add_child(mi)


func get_emergent_buildings_3d_count() -> int:
	if _emergent_3d_root == null:
		return 0
	var count: int = 0
	for ch in _emergent_3d_root.get_children():
		if not ch.is_queued_for_deletion():
			count += 1
	return count


func set_emergent_buildings_3d(structures: Array) -> void:
	"""Instancie les bâtiments émergents PNJ (/v1/world/urbanism) en volumes 3D architecturés."""
	_emergent_structures_raw = structures.duplicate()
	if _world_root == null:
		return
	if _emergent_3d_root == null:
		_emergent_3d_root = Node3D.new()
		_emergent_3d_root.name = "EmergentBuildings3D"
		_world_root.add_child(_emergent_3d_root)
	for ch in _emergent_3d_root.get_children():
		ch.queue_free()

	var m_adobe := _get_emergent_mat("adobe", Color(0.82, 0.72, 0.56), 0.92, 0.02)
	var m_parapet := _get_emergent_mat("parapet", Color(0.73, 0.62, 0.46), 0.94, 0.02)
	var m_wood := _get_emergent_mat("wood", Color(0.28, 0.20, 0.14), 0.9, 0.05)
	var m_metal := _get_emergent_mat("metal", Color(0.45, 0.49, 0.54), 0.48, 0.72)
	var m_awning := _get_emergent_mat("awning", Color(0.78, 0.34, 0.22), 0.85, 0.0)
	var m_lantern := _get_emergent_mat("lantern", Color(1.0, 0.72, 0.26), 0.3, 0.0, 1.8)
	var m_cyan := _get_emergent_mat("cyan_trim", Color(0.12, 0.85, 0.96), 0.25, 0.1, 1.5)

	for s_v in _emergent_structures_raw:
		if not s_v is Dictionary:
			continue
		var st: Dictionary = s_v
		if not bool(st.get("active", true)):
			continue
		var wx: float = float(st.get("pos_x", 0.0))
		var wz: float = float(st.get("pos_z", 0.0))
		var lx_b: float = wx - LH_ANCHOR_X
		var lz_b: float = -(wz - LH_ANCHOR_Z)
		var p3 := Vector3(lx_b, sample_ground_y_local(lx_b, lz_b), lz_b)
		var stype: String = str(st.get("struct_type", "adobe_house"))

		var root := Node3D.new()
		root.name = "Bldg_%s" % stype
		root.position = p3
		root.rotation.y = fmod(absf(wx * 0.031 + wz * 0.017), TAU)
		# Fondation légère (-0.9 .. +0.1 m) pour éviter tout jour sous les bâtiments émergents
		var plinth := BoxMesh.new()
		plinth.size = Vector3(8.2, 1.0, 6.2)
		_add_emergent_part(root, plinth, m_metal, Vector3(0.0, -0.4, 0.0))

		match stype:
			"craft_workshop":
				var body := BoxMesh.new()
				body.size = Vector3(8.5, 4.0, 6.5)
				_add_emergent_part(root, body, m_parapet, Vector3(0.0, 2.0, 0.0))
				var roof := BoxMesh.new()
				roof.size = Vector3(8.9, 0.35, 6.9)
				_add_emergent_part(root, roof, m_metal, Vector3(0.0, 4.15, 0.0))
				var chim := CylinderMesh.new()
				chim.top_radius = 0.42
				chim.bottom_radius = 0.55
				chim.height = 2.4
				_add_emergent_part(root, chim, m_metal, Vector3(2.8, 5.2, -1.8))
				var sign_bar := BoxMesh.new()
				sign_bar.size = Vector3(3.2, 0.32, 0.18)
				_add_emergent_part(root, sign_bar, m_cyan, Vector3(0.0, 3.3, 3.35))
			"merchant_stall":
				var counter := BoxMesh.new()
				counter.size = Vector3(4.6, 1.15, 2.0)
				_add_emergent_part(root, counter, m_wood, Vector3(0.0, 0.58, 0.8))
				var post := CylinderMesh.new()
				post.top_radius = 0.1
				post.bottom_radius = 0.12
				post.height = 3.0
				for px in [-2.2, 2.2]:
					for pz in [-1.8, 1.8]:
						_add_emergent_part(root, post, m_wood, Vector3(px, 1.5, pz))
				var canopy := BoxMesh.new()
				canopy.size = Vector3(5.2, 0.22, 4.4)
				_add_emergent_part(root, canopy, m_awning, Vector3(0.0, 3.05, 0.0))
				var lamp := SphereMesh.new()
				lamp.radius = 0.22
				_add_emergent_part(root, lamp, m_lantern, Vector3(0.0, 2.75, 1.85))
			"harvester_outpost":
				var base := BoxMesh.new()
				base.size = Vector3(5.4, 2.2, 5.4)
				_add_emergent_part(root, base, m_metal, Vector3(0.0, 1.1, 0.0))
				var spire := CylinderMesh.new()
				spire.top_radius = 0.55
				spire.bottom_radius = 1.1
				spire.height = 4.2
				_add_emergent_part(root, spire, m_metal, Vector3(0.0, 4.3, 0.0))
				var beacon := TorusMesh.new()
				beacon.inner_radius = 0.72
				beacon.outer_radius = 0.95
				_add_emergent_part(root, beacon, m_cyan, Vector3(0.0, 6.2, 0.0))
			_:
				var wall := BoxMesh.new()
				wall.size = Vector3(7.0, 3.4, 6.0)
				_add_emergent_part(root, wall, m_adobe, Vector3(0.0, 1.7, 0.0))
				var rim := BoxMesh.new()
				rim.size = Vector3(7.3, 0.35, 6.3)
				_add_emergent_part(root, rim, m_parapet, Vector3(0.0, 3.55, 0.0))
				var door := BoxMesh.new()
				door.size = Vector3(1.2, 2.1, 0.16)
				_add_emergent_part(root, door, m_wood, Vector3(0.0, 1.05, 3.05))
				var torch := SphereMesh.new()
				torch.radius = 0.18
				_add_emergent_part(root, torch, m_lantern, Vector3(1.1, 2.25, 3.15))

		_emergent_3d_root.add_child(root)


func _setup_sand_tracks() -> void:
	if _world_root == null or _tracks_multimesh != null:
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.instance_count = MAX_SAND_TRACKS
	var qm := QuadMesh.new()
	qm.size = Vector2(0.24, 0.42)
	qm.orientation = PlaneMesh.FACE_Y
	mm.mesh = qm

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.vertex_color_use_as_albedo = true
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_PER_VERTEX
	mat.roughness = 1.0
	mat.metallic = 0.0
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	_tracks_multimesh = MultiMeshInstance3D.new()
	_tracks_multimesh.name = "SandFootprintTracks"
	_tracks_multimesh.multimesh = mm
	_tracks_multimesh.material_override = mat
	_tracks_multimesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

	var zero_xf := Transform3D(Basis.from_scale(Vector3.ZERO), Vector3.ZERO)
	_tracks_data.clear()
	for i in range(MAX_SAND_TRACKS):
		mm.set_instance_transform(i, zero_xf)
		mm.set_instance_color(i, Color(0.42, 0.30, 0.18, 0.0))
		_tracks_data.append({"active": false, "xf": zero_xf, "base_col": Color(0.42, 0.30, 0.18, 0.45)})

	_world_root.add_child(_tracks_multimesh)


func set_world_trails_3d(cells: Array) -> void:
	"""Indexe les pistes procédurales (/v1/world/trails) pour physique par surface et empreintes."""
	_trail_surface_grid.clear()
	var prio: Dictionary = {"footpath": 1, "caravan_track": 2, "packed_road": 3}
	for c_v: Variant in cells:
		if not c_v is Dictionary:
			continue
		var c: Dictionary = c_v
		var wx: float = float(c.get("world_x", c.get("x", 0.0)))
		var wz: float = float(c.get("world_z", c.get("z", 0.0)))
		var lx: float = wx - LH_ANCHOR_X
		var lz: float = -(wz - LH_ANCHOR_Z)
		var ttype: String = str(c.get("trail_type", "footpath"))
		var key: String = "%d:%d" % [int(floor(lx / TRAIL_CELL_SIZE_M)), int(floor(lz / TRAIL_CELL_SIZE_M))]
		var prev: String = str(_trail_surface_grid.get(key, ""))
		if int(prio.get(ttype, 0)) >= int(prio.get(prev, 0)):
			_trail_surface_grid[key] = ttype


func get_surface_at(world_pos: Vector3) -> String:
	"""Détermine la surface 3D sous les pieds (plaza, packed_road, caravan_track, rock, sand)."""
	var dist_plaza: float = Vector2(world_pos.x, world_pos.z).length()
	if dist_plaza <= 35.0:
		return "plaza"

	var gx: int = int(floor(world_pos.x / TRAIL_CELL_SIZE_M))
	var gz: int = int(floor(world_pos.z / TRAIL_CELL_SIZE_M))
	var best_trail: String = ""
	var best_rank: int = 0
	var prio: Dictionary = {"footpath": 1, "caravan_track": 2, "packed_road": 3}
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var k: String = "%d:%d" % [gx + dx, gz + dz]
			if _trail_surface_grid.has(k):
				var t: String = str(_trail_surface_grid[k])
				var r: int = int(prio.get(t, 0))
				if r > best_rank:
					best_rank = r
					best_trail = t
	if best_trail == "packed_road" or best_trail == "caravan_track":
		return best_trail

	var mesa_centers: Array[Vector2] = [
		Vector2(-750.0, -950.0), Vector2(850.0, -800.0),
		Vector2(-1100.0, 650.0), Vector2(980.0, 920.0),
		Vector2(-450.0, 1250.0), Vector2(1200.0, 200.0),
	]
	var p2 := Vector2(world_pos.x, world_pos.z)
	for mc in mesa_centers:
		if p2.distance_to(mc) <= 135.0:
			return "rock"
	return "sand"


func _get_surface_physics(surface: String) -> Dictionary:
	match surface:
		"plaza", "packed_road":
			return {"speed_mult": 1.08, "accel": 14.0, "decel": 14.0, "leaves_tracks": false}
		"caravan_track":
			return {"speed_mult": 1.02, "accel": 10.5, "decel": 10.0, "leaves_tracks": true}
		"rock":
			return {"speed_mult": 1.00, "accel": 12.0, "decel": 12.0, "leaves_tracks": false}
		_:
			return {"speed_mult": 0.92, "accel": 6.5, "decel": 6.0, "leaves_tracks": true}


func _stamp_sand_track(pos: Vector3, heading_yaw: float, surface: String) -> void:
	if _tracks_multimesh == null or _tracks_multimesh.multimesh == null:
		return
	var mm: MultiMesh = _tracks_multimesh.multimesh
	var side_sign: float = -1.0 if _track_left_foot else 1.0
	_track_left_foot = not _track_left_foot

	var right_vec := Vector3(cos(heading_yaw), 0.0, -sin(heading_yaw))
	var tx: float = pos.x + right_vec.x * (0.14 * side_sign)
	var tz: float = pos.z + right_vec.z * (0.14 * side_sign)
	var track_pos := Vector3(tx, sample_ground_y_local(tx, tz) + 0.05, tz)
	var basis := Basis(Vector3.UP, heading_yaw)
	var xf := Transform3D(basis, track_pos)
	var col := Color(0.40, 0.28, 0.16, 0.44) if surface == "sand" else Color(0.48, 0.36, 0.24, 0.28)

	var slot: int = _track_cursor % MAX_SAND_TRACKS
	_track_cursor = (_track_cursor + 1) % MAX_SAND_TRACKS
	_tracks_data[slot] = {"active": true, "xf": xf, "base_col": col}
	mm.set_instance_transform(slot, xf)
	mm.set_instance_color(slot, col)

	# Atténuation douce des empreintes anciennes selon l'âge relatif dans le ring buffer
	for age in range(1, MAX_SAND_TRACKS):
		var idx: int = (_track_cursor - 1 - age + MAX_SAND_TRACKS) % MAX_SAND_TRACKS
		var entry: Dictionary = _tracks_data[idx]
		if not bool(entry.get("active", false)):
			continue
		var base_c: Color = entry["base_col"]
		var fade: float = maxf(0.06, 1.0 - (float(age) / float(MAX_SAND_TRACKS)))
		mm.set_instance_color(idx, Color(base_c.r, base_c.g, base_c.b, base_c.a * fade))


func _create_entity_3d_node(oid: int, kind: String, label: String, pos_3d: Vector3) -> Node3D:
	var root := Node3D.new()
	root.name = "Ent3D_%d" % oid
	root.position = pos_3d

	var rig := Node3D.new()
	rig.name = "VisualRig"
	root.add_child(rig)

	var body := MeshInstance3D.new()
	body.name = "FallbackMesh"
	var col_mat := StandardMaterial3D.new()

	if kind == "player":
		var cap := CapsuleMesh.new()
		cap.radius = 0.36
		cap.height = 1.72
		body.mesh = cap
		body.position = Vector3(0.0, 0.86, 0.0)
		col_mat.albedo_color = Color(0.2, 0.55, 1.0)
		col_mat.roughness = 0.4
	elif kind == "npc":
		var cap := CapsuleMesh.new()
		cap.radius = 0.36
		cap.height = 1.72
		body.mesh = cap
		body.position = Vector3(0.0, 0.86, 0.0)
		col_mat.albedo_color = Color(0.76, 0.58, 0.34)
		col_mat.roughness = 0.6
	else:
		var box := BoxMesh.new()
		box.size = Vector3(0.9, 0.9, 0.9)
		body.mesh = box
		body.position = Vector3(0.0, 0.45, 0.0)
		col_mat.albedo_color = Color(0.5, 0.5, 0.55)
		col_mat.roughness = 0.7

	body.material_override = col_mat
	rig.add_child(body)

	# Label 3D au-dessus de la tête
	if label != "":
		var lbl := Label3D.new()
		lbl.text = label
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.no_depth_test = true
		lbl.font_size = 22
		lbl.outline_size = 5
		lbl.outline_modulate = Color(0.05, 0.05, 0.05, 0.95)
		lbl.position = Vector3(0.0, 2.15, 0.0)
		if kind == "player":
			lbl.modulate = Color(0.4, 0.85, 1.0)
		elif kind == "npc":
			lbl.modulate = Color(1.0, 0.82, 0.35)
		else:
			lbl.modulate = Color(0.85, 0.85, 0.85)
		root.add_child(lbl)

	return root


func sample_ground_y_local(lx: float, lz: float) -> float:
	if _sphere_sampler == null or _sphere_pivot == null:
		return 0.0
	var r_anchor: float = _sphere_planet_radius + _sphere_anchor_h
	var v_world := Vector3(lx, r_anchor, lz)
	var unit_dir: Vector3 = (_sphere_anchor_basis * v_world).normalized()
	var r_surf: float = _sphere_planet_radius + _sphere_sampler.sample_height(unit_dir)
	var sq: float = maxf(0.0, r_surf * r_surf - lx * lx - lz * lz)
	return sqrt(sq) - r_anchor + _sphere_pivot.position.y


func get_entity_3d_count() -> int:
	return _active_entities_3d.size()


## --- Fix orientation VRM 0.x (+Z) vs VRM 1.0 (-Z) ---
func _vrm_is_vrm1(vrm_path: String) -> bool:
	if _vrm_version_cache.has(vrm_path):
		return bool(_vrm_version_cache[vrm_path])
	var abs_path := ProjectSettings.globalize_path(vrm_path)
	if not FileAccess.file_exists(abs_path):
		_vrm_version_cache[vrm_path] = true
		return true
	var f := FileAccess.open(abs_path, FileAccess.READ)
	if f == null:
		_vrm_version_cache[vrm_path] = true
		return true
	var file_len: int = f.get_length()
	if file_len < 24:
		f.close()
		_vrm_version_cache[vrm_path] = true
		return true
	f.seek(12)
	var chunk_len: int = int(f.get_32())
	var chunk_type: int = int(f.get_32())
	if chunk_type != 0x4E4F534A or chunk_len <= 0 or chunk_len > file_len - 20:
		f.close()
		_vrm_version_cache[vrm_path] = true
		return true
	var json_str := f.get_buffer(chunk_len).get_string_from_utf8()
	f.close()
	var parsed: Variant = JSON.parse_string(json_str)
	var is_v1 := true
	if parsed is Dictionary:
		var exts: Variant = (parsed as Dictionary).get("extensions", {})
		if exts is Dictionary:
			is_v1 = (exts as Dictionary).has("VRMC_vrm")
	_vrm_version_cache[vrm_path] = is_v1
	return is_v1


## --- Sphère géante multi-planètes unifiée dans WorldGround3D ---
func get_current_planet_id() -> String:
	return _current_planet_id


func get_celestial_summary() -> Dictionary:
	return _celestial_sky.get_celestial_summary() if _celestial_sky != null else {}


func configure_planet_3d(planet_id: String) -> void:
	var pdef: Dictionary = _PlanetCatalogScript.get_planet(planet_id)
	_current_planet_def = pdef
	_current_planet_id = str(pdef.get("id", "scrapaltai"))
	_sphere_planet_radius = float(pdef.get("radius_m", _PlanetMathScript.PLANET_RADIUS_M))

	var is_scrapaltai := (_current_planet_id == "scrapaltai")
	if _city_root != null:
		_city_root.visible = is_scrapaltai
	if _emergent_3d_root != null:
		_emergent_3d_root.visible = is_scrapaltai
	if _entities_root != null:
		_entities_root.visible = is_scrapaltai
	if _dust_particles != null:
		_dust_particles.visible = is_scrapaltai
	for n in _lh_plaza_nodes:
		if n != null:
			n.visible = is_scrapaltai
	if _arrival_pad != null:
		_arrival_pad.visible = not is_scrapaltai

	if _sphere_sampler != null and _sphere_origin != null and _sphere_terrain != null and _sphere_pivot != null:
		_sphere_sampler.configure_planet(pdef)
		var def_xz: Vector2 = pdef.get("default_xz", Vector2(4749.0, -737.0))
		var anchor_dir: Vector3 = _PlanetMathScript.world_xz_to_sphere_dir(def_xz.x, def_xz.y)
		_sphere_anchor_h = _sphere_sampler.sample_height(anchor_dir)
		_sphere_anchor_basis = _PlanetMathScript.basis_from_up(anchor_dir)
		_sphere_origin.set_default_radius(_sphere_planet_radius)
		_sphere_origin.set_origin_from_dir(anchor_dir, _sphere_planet_radius + _sphere_anchor_h)
		_sphere_pivot.basis = _sphere_anchor_basis.inverse()
		_sphere_pivot.position = Vector3(0.0, -0.04, 0.0)
		_sphere_terrain.enable_colliders = false
		_sphere_terrain.setup(_sphere_sampler, _sphere_origin)
		_sphere_terrain.update_lod(Vector3.ZERO, true)
		_rebuild_sphere_beacons(is_scrapaltai)

	# Astres & ambiance ciel
	if _celestial_sky != null:
		_celestial_sky.configure_for_planet(pdef, _PlanetCatalogScript.PLANETS, false, false)

	_apply_planet_atmosphere(0.0, true)

	is_flight_mode = false
	if _player_node != null:
		_player_node.position = Vector3(0.0, 0.5, 0.0)
		_player_node.velocity = Vector3.ZERO
		_player_node.reset_physics_interpolation()
	_update_camera_settings(true)

	_rebuild_planet_sites_list()
	_update_planet_panel_ui()


func teleport_to_site_3d(site: Dictionary) -> void:
	if _sphere_origin == null or _sphere_terrain == null or _sphere_pivot == null:
		return
	var dir: Vector3 = site.get("unit_dir", Vector3.UP)
	var pad_h: float = float(site.get("pad_height_m", 20.0))
	var sid: String = str(site.get("id", ""))
	var is_lh_home: bool = (_current_planet_id == "scrapaltai" and sid == "city:lost_heaven")

	_sphere_anchor_h = pad_h
	_sphere_anchor_basis = _PlanetMathScript.basis_from_up(dir)
	_sphere_origin.set_origin_from_dir(dir, _sphere_planet_radius + pad_h)
	_sphere_pivot.basis = _sphere_anchor_basis.inverse()
	_sphere_pivot.position = Vector3(0.0, -0.04, 0.0)
	_sphere_terrain.reposition_patches()
	_sphere_terrain.update_lod(Vector3.ZERO, true)

	if _city_root != null:
		_city_root.visible = is_lh_home
	if _emergent_3d_root != null:
		_emergent_3d_root.visible = is_lh_home
	if _entities_root != null:
		_entities_root.visible = is_lh_home
	if _dust_particles != null:
		_dust_particles.visible = is_lh_home
	for n in _lh_plaza_nodes:
		if n != null:
			n.visible = is_lh_home
	if _arrival_pad != null:
		_arrival_pad.visible = not is_lh_home

	_rebuild_sphere_beacons(is_lh_home)

	is_flight_mode = false
	if _player_node != null:
		_player_node.position = Vector3(0.0, 0.5, 0.0)
		_player_node.velocity = Vector3.ZERO
		_player_node.reset_physics_interpolation()
		_update_camera_settings(true)
	_apply_planet_atmosphere(0.0, true)
	_update_planet_panel_ui()


func _apply_planet_atmosphere(alt_m: float, force: bool = false) -> void:
	if _world_env == null or _world_env.environment == null or _current_planet_def.is_empty():
		return
	if not force and _last_atmo_planet == _current_planet_id and absf(alt_m - _last_atmo_alt) < 25.0:
		return
	_last_atmo_planet = _current_planet_id
	_last_atmo_alt = alt_m
	var env := _world_env.environment
	var t: float = clampf((alt_m - 1500.0) / 10500.0, 0.0, 1.0)
	var sky_ground: Color = _current_planet_def.get("sky_ground", Color(0.84, 0.62, 0.39))
	var fog_col: Color = _current_planet_def.get("fog_color", sky_ground)
	var base_fog: float = float(_current_planet_def.get("fog_density", 0.00018))
	var base_amb: float = float(_current_planet_def.get("ambient_energy", 0.45))

	if t > 0.05:
		env.background_mode = Environment.BG_COLOR
		env.background_color = sky_ground.lerp(Color(0.01, 0.015, 0.03), t)
	else:
		env.background_mode = Environment.BG_SKY
		if env.sky != null and env.sky.sky_material is ProceduralSkyMaterial:
			var sm := env.sky.sky_material as ProceduralSkyMaterial
			sm.sky_top_color = sky_ground.darkened(0.28)
			sm.sky_horizon_color = sky_ground.lightened(0.08)
			sm.ground_horizon_color = fog_col
			sm.ground_bottom_color = fog_col.darkened(0.55)

	var fog_t: float = clampf((alt_m - 400.0) / 2100.0, 0.0, 1.0)
	env.fog_light_color = fog_col
	env.fog_enabled = (fog_t < 0.98)
	env.fog_density = lerpf(base_fog, 0.0, fog_t)
	env.ambient_light_energy = lerpf(base_amb, 0.25, t)

	if _sun_light != null:
		var suns: Array = _current_planet_def.get("suns", [])
		if not suns.is_empty():
			var s0: Dictionary = suns[0]
			_sun_light.light_color = s0.get("color", Color(1.0, 0.93, 0.82))
			_sun_light.light_energy = minf(1.05, float(s0.get("energy", 0.92)) * 0.65)
	if _sun_secondary != null:
		var suns2: Array = _current_planet_def.get("suns", [])
		_sun_secondary.visible = (suns2.size() > 1)
		if suns2.size() > 1:
			_sun_secondary.light_color = (suns2[1] as Dictionary).get("color", Color(0.98, 0.84, 0.66))


func _rebuild_sphere_beacons(skip_lost_heaven: bool) -> void:
	if _sphere_beacons_root == null or _sphere_sampler == null:
		return
	for c in _sphere_beacons_root.get_children():
		c.queue_free()

	for s in _sphere_sampler.get_settlements():
		var sid: String = str(s.get("id", ""))
		if skip_lost_heaven and sid == "city:lost_heaven":
			continue
		var label_txt: String = str(s.get("label", sid))
		var role: String = str(s.get("role", "landmark"))
		var dir: Vector3 = s.get("unit_dir", Vector3.UP)
		var pad_h: float = float(s.get("pad_height_m", 20.0))
		var col := Color(0.18, 0.92, 1.0) if role == "hub_joueur" else (Color(0.82, 0.48, 1.0) if role == "capital" else Color(1.0, 0.78, 0.30))

		var anchor := Node3D.new()
		anchor.position = _sphere_origin.dir_radius_to_local(dir, _sphere_planet_radius + pad_h)
		anchor.basis = _PlanetMathScript.basis_from_up(dir)
		_sphere_beacons_root.add_child(anchor)

		var spire := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 2.0
		cyl.bottom_radius = 6.0
		cyl.height = 140.0
		spire.mesh = cyl
		var sp_mat := StandardMaterial3D.new()
		sp_mat.albedo_color = col
		sp_mat.emission_enabled = true
		sp_mat.emission = col
		sp_mat.emission_energy_multiplier = 1.2
		spire.material_override = sp_mat
		spire.position = Vector3(0.0, 70.0, 0.0)
		anchor.add_child(spire)

		var lbl := Label3D.new()
		lbl.text = label_txt
		lbl.position = Vector3(0.0, 165.0, 0.0)
		lbl.font_size = 34
		lbl.pixel_size = 0.8
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.modulate = col.lightened(0.25)
		anchor.add_child(lbl)


func _update_unified_sphere_and_sky(delta: float) -> void:
	if _player_node == null:
		return
	var alt_m: float = maxf(0.0, _player_node.position.y)
	if _sphere_terrain != null and _sphere_pivot != null:
		_lod_check_accum += delta
		var focus_in_sphere: Vector3 = _sphere_anchor_basis * (_player_node.position - _sphere_pivot.position)
		var moved_far: bool = focus_in_sphere.distance_to(_last_lod_focus) >= 6.0
		var has_pending: bool = (_lod_check_accum >= 0.06 and int(_sphere_terrain.get_stats()["pending_builds"]) > 0)
		if moved_far or has_pending:
			_lod_check_accum = 0.0
			_last_lod_focus = focus_in_sphere
			_sphere_terrain.update_lod(focus_in_sphere, false)
	if _celestial_sky != null and _sphere_pivot != null and _sphere_origin != null:
		var center_world: Vector3 = _sphere_pivot.position + (_sphere_pivot.basis * _sphere_origin.planet_center_local())
		_celestial_sky.update_frame(delta, _camera_rig.position if _camera_rig != null else _player_node.position, center_world, alt_m)
	_apply_planet_atmosphere(alt_m)


func toggle_flight_mode(enable: Variant = null) -> void:
	if enable == null:
		is_flight_mode = not is_flight_mode
	else:
		is_flight_mode = bool(enable)
	if _player_node != null:
		_player_node.velocity = Vector3.ZERO
	_update_planet_panel_ui()


func teleport_altitude_3d(alt_m: float) -> void:
	if _player_node == null:
		return
	_player_node.position.y = maxf(0.2, alt_m)
	_player_node.velocity = Vector3.ZERO
	_player_node.reset_physics_interpolation()
	toggle_flight_mode(alt_m > 10.0)
	_update_camera_settings(true)
	_apply_planet_atmosphere(alt_m)
	_update_planet_panel_ui()


func toggle_planet_panel(enable: Variant = null) -> void:
	if _planet_panel == null:
		_build_planet_panel()
	if _planet_panel == null:
		return
	if enable == null:
		_planet_panel.visible = not _planet_panel.visible
	else:
		_planet_panel.visible = bool(enable)
	_update_planet_panel_ui()


func _build_planet_panel() -> void:
	if _planet_panel != null or DisplayServer.get_name() == "headless":
		return
	_planet_panel = PanelContainer.new()
	_planet_panel.name = "PlanetSwitcherPanel"
	_planet_panel.position = Vector2(14, 150)
	_planet_panel.custom_minimum_size = Vector2(360, 0)
	_planet_panel.visible = false
	var st := StyleBoxFlat.new()
	st.bg_color = Color(0.04, 0.06, 0.11, 0.88)
	st.border_color = Color(0.95, 0.66, 0.28, 0.78)
	st.set_border_width_all(1)
	st.set_corner_radius_all(8)
	st.set_content_margin_all(10)
	_planet_panel.add_theme_stylebox_override("panel", st)
	add_child(_planet_panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 5)
	_planet_panel.add_child(vbox)

	var hdr := HBoxContainer.new()
	vbox.add_child(hdr)
	var title := Label.new()
	title.text = "MONDES 3D & VOL ORBITAL [F11]"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 13)
	title.add_theme_color_override("font_color", Color(1.0, 0.80, 0.36))
	hdr.add_child(title)
	var btn_x := Button.new()
	btn_x.text = "×"
	btn_x.pressed.connect(func() -> void: toggle_planet_panel(false))
	hdr.add_child(btn_x)

	var prow := HBoxContainer.new()
	prow.add_theme_constant_override("separation", 3)
	vbox.add_child(prow)
	_planet_panel_btns.clear()
	for pid in _PlanetCatalogScript.get_planet_ids():
		var pdef: Dictionary = _PlanetCatalogScript.get_planet(pid)
		var pb := Button.new()
		pb.text = str(pdef.get("name", pid))
		pb.add_theme_font_size_override("font_size", 10)
		pb.toggle_mode = true
		pb.pressed.connect(func() -> void: configure_planet_3d(pid))
		prow.add_child(pb)
		_planet_panel_btns[pid] = pb

	_planet_info_label = Label.new()
	_planet_info_label.add_theme_font_size_override("font_size", 11)
	_planet_info_label.add_theme_color_override("font_color", Color(0.84, 0.90, 0.96))
	_planet_info_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_planet_info_label)

	var arow := HBoxContainer.new()
	arow.add_theme_constant_override("separation", 4)
	vbox.add_child(arow)
	for preset in [["Sol", 1.0], ["400m", 400.0], ["5km", 5000.0], ["Orbite 35km", 35000.0]]:
		var ab := Button.new()
		ab.text = str(preset[0])
		ab.add_theme_font_size_override("font_size", 11)
		var target_alt: float = float(preset[1])
		ab.pressed.connect(func() -> void: teleport_altitude_3d(target_alt))
		arow.add_child(ab)

	_flight_btn = Button.new()
	_flight_btn.text = "Activer Vol Orbital"
	_flight_btn.add_theme_font_size_override("font_size", 11)
	_flight_btn.pressed.connect(func() -> void: toggle_flight_mode())
	vbox.add_child(_flight_btn)

	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(340, 130)
	vbox.add_child(scroll)
	_planet_sites_vbox = VBoxContainer.new()
	_planet_sites_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_planet_sites_vbox)

	_rebuild_planet_sites_list()
	_update_planet_panel_ui()


func _rebuild_planet_sites_list() -> void:
	if _planet_sites_vbox == null or _sphere_sampler == null or _sphere_origin == null or _sphere_pivot == null:
		return
	for c in _planet_sites_vbox.get_children():
		c.queue_free()
	for s in _sphere_sampler.get_settlements():
		var site_copy: Dictionary = s.duplicate()
		var label_txt: String = str(site_copy.get("label", site_copy.get("id", "Site")))
		var btn := Button.new()
		btn.text = label_txt
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.add_theme_font_size_override("font_size", 11)
		btn.pressed.connect(func() -> void: teleport_to_site_3d(site_copy))
		_planet_sites_vbox.add_child(btn)


func _update_planet_panel_ui() -> void:
	if _planet_info_label == null:
		return
	var r_km: float = _sphere_planet_radius / 1000.0
	var c_km: float = float(_current_planet_def.get("circumference_m", 128000.0)) / 1000.0
	var pname: String = str(_current_planet_def.get("name", "Scrapaltaï"))
	_planet_info_label.text = "%s · R=%.2f km · C=%.0f km\n%s" % [
		pname,
		r_km,
		c_km,
		_PlanetCatalogScript.format_celestial_badge(_current_planet_def),
	]
	for pid in _planet_panel_btns.keys():
		(_planet_panel_btns[pid] as Button).set_pressed_no_signal(str(pid) == _current_planet_id)
	if _flight_btn != null:
		_flight_btn.text = "Vol orbital : %s (Espace/C)" % ("ACTIF" if is_flight_mode else "OFF")
