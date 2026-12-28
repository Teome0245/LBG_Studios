extends Control
## LBG Avatar & Choreo Studio 3D (Godot 4.6 Native)
## Hybride connecté live à .143:8090 + fallback local complet :
##  - Mode 🎨 Avatar CAS (morphologie, teintes cheveux/tenue, poses IK, rotation 360°)
##  - Mode 🎬 Chorégraphe 3D (timeline 3 pistes, 8 presets caméras Aeysa/Studio, lip-sync audio 95 BPM)
##  - CLI / Movie Maker : --mode cas|choreo --stage <id> --avatar <file> --time <s> --play --snapshot <png>

const CAM_PRESETS := {
	"shot1_34":      {"type": "fixed",  "dist": 3.52, "look_y": 0.84, "height": 1.02, "angle": 0.44,  "fov": 28.0, "label": "C1 · 3/4 Intro"},
	"shot2_back":    {"type": "fixed",  "dist": 2.85, "look_y": 0.94, "height": 1.12, "angle": 3.02,  "fov": 30.0, "label": "C2 · Dos Viking"},
	"shot3_profile": {"type": "fixed",  "dist": 2.12, "look_y": 1.24, "height": 1.28, "angle": 1.24,  "fov": 25.0, "label": "C3 · Profil Micro"},
	"shot4_front":   {"type": "mobile", "dist_start": 2.58, "dist_end": 2.38, "look_y_start": 1.08, "look_y_end": 1.12, "angle_start": 0.06, "angle_end": -0.04, "fov": 26.0, "label": "C4 · Face Climax"},
	"full":          {"type": "fixed",  "dist": 3.60, "look_y": 0.88, "height": 1.02, "angle": 0.00,  "fov": 27.0, "label": "Silhouette"},
	"mid":           {"type": "fixed",  "dist": 2.55, "look_y": 1.10, "height": 1.16, "angle": 0.00,  "fov": 26.0, "label": "Plan Américain"},
	"bust":          {"type": "fixed",  "dist": 1.75, "look_y": 1.32, "height": 1.36, "angle": 0.00,  "fov": 24.0, "label": "Portrait Buste"},
	"low_hero":      {"type": "fixed",  "dist": 2.85, "look_y": 0.98, "height": 0.56, "angle": -0.35, "fov": 30.0, "label": "Contre-plongée"},
}

const PRESET_SAVE_PATH := "user://lbg_studio_preset.json"

const STAGE_LIST := [
	{"id": "cyber_viking", "label": "⚔️ Cyber-Nordic Viking"},
	{"id": "tech_stage", "label": "📺 Tech News LBG"},
	{"id": "cyber_concert", "label": "🎸 Concert Cyberpunk"},
	{"id": "mmo_bridge", "label": "🚀 Passerelle Spatiale"},
	{"id": "villa_terrace", "label": "🌴 Terrasse Villa"},
	{"id": "lounge_suite", "label": "🍷 Salon Lounge"},
	{"id": "library_candle", "label": "🕯️ Bibliothèque Bougie"},
	{"id": "classroom_studio", "label": "🎓 Studio / Bureau Clair"},
]

const SCENE_PROFILES := [
	{"label": "🌴 Lia · Villa", "avatar": "Lia_NeonEcho.vrm", "stage": "villa_terrace", "pose": "idolPose", "exp": "idol", "cam": "shot1_34"},
	{"label": "🍷 Lia · Lounge", "avatar": "Lia_NeonEcho.vrm", "stage": "lounge_suite", "pose": "idolPose", "exp": "diva", "cam": "mid"},
	{"label": "🕯️ Lia · Biblio", "avatar": "Compagnon.vrm", "stage": "library_candle", "pose": "idle", "exp": "neutral", "cam": "bust"},
	{"label": "⚔️ Lia · Viking", "avatar": "Compagnon.vrm", "stage": "cyber_viking", "pose": "aeysaSinging", "exp": "diva", "cam": "shot1_34"},
]

const POSE_LIST := [
	{"id": "aeysaSinging", "label": "🔥 Aeysa Viking IK 95 BPM"},
	{"id": "cyberGroove", "label": "⚡ Cyber Groove 128 BPM"},
	{"id": "idolPose", "label": "✨ Idol Pose"},
	{"id": "idle", "label": "🧍 Idle Studio"},
	{"id": "walk", "label": "🚶 Marche Plateau"},
	{"id": "sit", "label": "🪑 Assis Studio"},
]

const EXP_LIST := [
	{"id": "diva", "label": "🎤 Diva Live"},
	{"id": "climax", "label": "🔥 Climax Vocal"},
	{"id": "idol", "label": "✨ Idol Sourire"},
	{"id": "neutral", "label": "😐 Neutre"},
]

var _api: StudioApiClient
var _animator := GroundedIKAnimator.new()
var _avatar: VrmRuntimeLoader.AvatarHandle = null
var _stage_rig: StageSetBuilder.StageRig = null

var _viewport_container: SubViewportContainer
var _sub_viewport: SubViewport
var _world_env: Environment
var _stage_parent: Node3D
var _actors_root: Node3D
var _avatar_slot: Node3D
var _props_root: Node3D
var _cam_markers_root: Node3D
var _cam: Camera3D
var _audio_player: AudioStreamPlayer

# UI Widgets
var _top_bar: PanelContainer
var _status_badge: Label
var _toast_label: Label
var _btn_mode_cas: Button
var _btn_mode_choreo: Button
var _avatar_select: OptionButton
var _stage_select: OptionButton
var _cas_panel: PanelContainer
var _choreo_panel: PanelContainer
var _timeline_drawer: PanelContainer

# CAS Controls
var _slider_height: HSlider
var _slider_head: HSlider
var _anatomy_panel: AnatomyCasPanel = null
var _val_height_lbl: Label
var _val_head_lbl: Label
var _picker_hair: ColorPickerButton
var _picker_outfit: ColorPickerButton
var _slider_hair_bright: HSlider
var _slider_outfit_bright: HSlider
var _val_hair_bright_lbl: Label
var _val_outfit_bright_lbl: Label
var _chk_auto_rotate: CheckButton
var _chk_auto_cam: CheckButton
var _chk_auto_pose: CheckButton
var _chk_cam_follow_avatar: CheckButton
var _chk_show_stage_cams: CheckButton
var _slider_pos_x: HSlider
var _slider_pos_z: HSlider
var _slider_avatar_yaw: HSlider
var _val_pos_lbl: Label
var _placed_cams_box: VBoxContainer
var _actors_box: VBoxContainer
var _props_box: VBoxContainer
var _prop_builtin_select: OptionButton
var _prop_file_dialog: FileDialog
var _slider_prop_x: HSlider
var _slider_prop_y: HSlider
var _slider_prop_z: HSlider
var _slider_prop_yaw: HSlider
var _slider_prop_scale: HSlider
var _val_prop_lbl: Label
var _syncing_prop_sliders: bool = false
var _syncing_actor_ui: bool = false
var _slider_key_energy: HSlider
var _slider_amb_energy: HSlider
var _picker_key_color: ColorPickerButton
var _val_light_lbl: Label
var _syncing_light_ui: bool = false
var _custom_poses_box: VBoxContainer
var _custom_poses: Dictionary = {}

# Choreo Controls
var _slider_speed: HSlider
var _val_speed_lbl: Label
var _btn_play_pause: Button
var _chk_audio: CheckButton
var _lbl_timecode: Label
var _slider_scrub: HSlider
var _track_motions_box: HBoxContainer
var _track_cameras_box: HBoxContainer
var _track_expressions_box: HBoxContainer
var _playhead_bar: ColorRect
var _tracks_overlay_host: Control

# État Studio
var _mode: String = "cas" # "cas" | "choreo"
var _current_stage: String = "cyber_viking"
var _current_avatar_file: String = "Compagnon.vrm"
var _sequence: Dictionary = StudioApiClient.default_sequence()
var _is_playing: bool = false
var _cur_time: float = 0.0
var _duration: float = 20.04
var _auto_rotate: bool = false
var _auto_cam: bool = false
var _auto_pose: bool = false
var _auto_pose_timer: float = 0.0
var _hud_visible: bool = true
var _audio_enabled: bool = true
var _exp_preset: String = "diva"
var _cam_preset: String = "shot1_34"
var _follow_timeline_cam: bool = true
var _is_scrubbing: bool = false

# Déplacement Avatar sur le plateau & Caméras posées
var _avatar_pos_x: float = 0.0
var _avatar_pos_z: float = 0.0
var _avatar_yaw_deg: float = 0.0
var _syncing_pos_sliders: bool = false
var _is_walking: bool = false
var _saved_pose_before_walk: String = "aeysaSinging"
var _cam_follow_avatar: bool = true
var _show_stage_cams: bool = true
var _placed_cameras: Array[Dictionary] = []
var _active_placed_cam_idx: int = -1 # -1 = caméra libre (orbite)
var _fixed_cam_pos: Vector3 = Vector3.ZERO
var _fixed_cam_target: Vector3 = Vector3(0.0, 1.0, 0.0)
var _cam_counter: int = 0

# Multi-acteurs VRM & Props 3D (.glb / natifs)
var _actors: Array[Dictionary] = []
var _active_actor_idx: int = 0
var _actor_counter: int = 0
var _vrm_bytes_cache: Dictionary = {} # filename -> PackedByteArray
var _pending_vrm_targets: Dictionary = {} # filename -> Array[int] (actor ids)
var _pose_sequencer := preload("res://scripts/pose_sequencer.gd").new()
var _loaded_motions: Dictionary = {} # motion_id -> parsed Dictionary (VRMA / BVH)
var _slot_manager := preload("res://scripts/interaction_slot_manager.gd").new()
var _spring_solver := preload("res://scripts/spring_bone_solver.gd").new()
var _morph_ctrl := preload("res://scripts/avatar_morph_controller.gd").new()
var _wardrobe := preload("res://scripts/wardrobe_manager.gd").new()
var _cam_director := preload("res://scripts/camera_director.gd").new()
var _postfx_mgr := preload("res://scripts/postfx_lighting_manager.gd").new()
var _skin_shader_mgr := preload("res://scripts/skin_shader_manager.gd").new()
var _physio_ctrl := preload("res://scripts/avatar_physiology_controller.gd").new()
var _sandbox_director := preload("res://scripts/sandbox_director.gd").new()
var _behavior_ctrl := preload("res://scripts/actor_behavior_controller.gd").new()

var _placed_props: Array[Dictionary] = []
var _active_prop_idx: int = -1
var _prop_counter: int = 0

# Éclairage plateau & Storyboard multi-plans (tournage auto / Movie Maker)
var _light_key_energy: float = 1.25
var _light_amb_energy: float = 0.50
var _light_key_color: Color = Color(0.98, 0.98, 1.0)
var _storyboard_shots: Array[Dictionary] = []
var _storyboard_quit_at_end: bool = false
var _cli_storyboard_path: String = ""
var _last_sb_shot_idx: int = -1

# Orbite Caméra 3D
var _cam_yaw: float = 0.44
var _cam_pitch: float = 0.05
var _cam_dist: float = 3.52
var _cam_look_y: float = 0.84
var _cam_fov: float = 28.0
var _dragging_orbit: bool = false
var _dragging_pan: bool = false

# CLI / Snapshot
var _cli_snapshot_path: String = ""
var _cli_forced_time: float = -1.0
var _cli_forced_play: bool = false
var _cli_no_hud: bool = false
var _cli_capture_seq_dir: String = ""
var _cli_capture_frames: int = 64
var _cli_capture_fps: float = 16.0
var _snapshot_frames_waited: int = 0
var _snapshot_taken: bool = false
var _capture_frames_waited: int = 0
var _capture_index: int = 0
var _capture_in_flight: bool = false

const StudioRemoteServerScript := preload("res://scripts/studio_remote_server.gd")

# Pont HTTP Gladys (temps réel sans vol de souris)
var _control_port: int = 8790
var _control_enabled: bool = true
var _remote_server: Node = null

func _ready() -> void:
	_parse_cli_args()
	_build_ui()
	_init_primary_actor()
	_reload_custom_poses()
	_rebuild_actors_ui()
	_rebuild_props_ui()
	_rebuild_placed_cameras_ui()
	_setup_api()
	_rebuild_stage(_current_stage)
	_apply_camera_preset(_cam_preset, true)
	_set_studio_mode(_mode)

	_api.fetch_models()
	_api.fetch_sequence()
	_request_vrm_for_actor(_actors[0]["id"], _current_avatar_file)
	_api.fetch_audio_aeysa()

	if _cli_storyboard_path != "":
		_load_storyboard_from_file(_cli_storyboard_path)
	if _cli_forced_time >= 0.0:
		_cur_time = _cli_forced_time
	if _cli_forced_play:
		_set_playing(true)
	if _cli_no_hud:
		_set_hud_visible(false)
		if _toast_label != null:
			_toast_label.visible = false

	if _control_enabled:
		_remote_server = StudioRemoteServerScript.new()
		_remote_server.state_provider = Callable(self, "get_remote_state")
		_remote_server.command_handler = Callable(self, "apply_remote_command")
		add_child(_remote_server)
		_remote_server.start_server(_control_port)

func _parse_cli_args() -> void:
	var args := OS.get_cmdline_user_args()
	var i := 0
	while i < args.size():
		var a := args[i]
		match a:
			"--mode":
				if i + 1 < args.size():
					_mode = "choreo" if args[i + 1] == "choreo" else "cas"
					i += 1
			"--stage":
				if i + 1 < args.size():
					_current_stage = args[i + 1]
					i += 1
			"--avatar":
				if i + 1 < args.size():
					_current_avatar_file = args[i + 1]
					i += 1
			"--time":
				if i + 1 < args.size():
					_cli_forced_time = float(args[i + 1])
					i += 1
			"--play":
				_cli_forced_play = true
			"--snapshot":
				if i + 1 < args.size():
					_cli_snapshot_path = args[i + 1]
					i += 1
			"--storyboard":
				if i + 1 < args.size():
					_cli_storyboard_path = args[i + 1]
					i += 1
			"--no-hud":
				_cli_no_hud = true
			"--vue":
				if i + 1 < args.size():
					_cam_preset = args[i + 1]
					_cli_no_hud = true
					i += 1
			"--capture-seq-dir":
				if i + 1 < args.size():
					_cli_capture_seq_dir = args[i + 1]
					i += 1
			"--capture-frames":
				if i + 1 < args.size():
					_cli_capture_frames = maxi(1, int(args[i + 1]))
					i += 1
			"--capture-fps":
				if i + 1 < args.size():
					_cli_capture_fps = maxf(1.0, float(args[i + 1]))
					i += 1
			"--control-port":
				if i + 1 < args.size():
					_control_port = clampi(int(args[i + 1]), 1024, 65535)
					i += 1
			"--no-control-server":
				_control_enabled = false
			_:
				var a_str := String(a)
				if a_str.begins_with("--vue="):
					var vue_name := a_str.substr(6).strip_edges()
					if vue_name != "":
						_cam_preset = vue_name
						_cli_no_hud = true
		i += 1

func _setup_api() -> void:
	_api = StudioApiClient.new()
	add_child(_api)
	_api.status_changed.connect(func(txt: String, online: bool) -> void:
		if _status_badge != null:
			_status_badge.text = txt
			_status_badge.modulate = Color(0.28, 0.98, 0.72) if online else Color(1.0, 0.72, 0.25)
	)
	_api.models_loaded.connect(_on_models_loaded)
	_api.sequence_loaded.connect(_on_sequence_loaded)
	_api.sequence_saved.connect(func(_ok: bool, msg: String) -> void:
		_show_toast(msg)
	)
	_api.vrm_bytes_loaded.connect(_on_vrm_bytes_loaded)
	_api.audio_loaded.connect(func(stream: AudioStreamWAV) -> void:
		_audio_player.stream = stream
		if _is_playing and _audio_enabled:
			_audio_player.play(_cur_time)
	)

func _process(delta: float) -> void:
	if _is_playing:
		_cur_time += delta * _animator.speed_scale
		if _cur_time >= _duration:
			if _storyboard_quit_at_end and not _storyboard_shots.is_empty():
				print("[StudioMain] Storyboard terminé (%.2fs) — sortie propre" % _duration)
				get_tree().quit(0)
				return
			_cur_time = fmod(_cur_time, maxf(0.1, _duration))
			if _audio_enabled and _audio_player.stream != null:
				_audio_player.play(_cur_time)
		if not _storyboard_shots.is_empty():
			_evaluate_storyboard_at(_cur_time)
		else:
			_evaluate_timeline_at(_cur_time)
	else:
		if _cli_forced_time < 0.0 and _mode == "cas":
			_cur_time += delta

	if _auto_rotate and _avatar != null:
		_avatar.root.rotation.y += delta * 0.55

	if _auto_cam:
		_follow_timeline_cam = false
		_cam_yaw += delta * 0.38

	if _auto_pose and _mode == "cas" and not _is_walking:
		_auto_pose_timer += delta
		if _auto_pose_timer >= 4.0:
			_auto_pose_timer = 0.0
			_cycle_next_pose()

	_process_avatar_walk_input(delta)

	# Audio RMS + enveloppe beat 95 BPM — animer TOUS les acteurs sur le plateau
	var rms := _compute_audio_rms(_cur_time)
	for i in range(_actors.size()):
		var act: Dictionary = _actors[i]
		var h: VrmRuntimeLoader.AvatarHandle = act.get("handle")
		var an: GroundedIKAnimator = act.get("animator")
		if h != null and an != null:
			var t_act := _cur_time + float(i) * 0.27
			var exp_a := _exp_preset if i == _active_actor_idx else String(act.get("expression", "neutral"))
			var act_rms: float = maxf(rms, _behavior_ctrl.get_speech_rms(_id_str(act.get("id", "")), _cur_time))
			an.apply(h, t_act, act_rms, exp_a)
	_pose_sequencer.step(
		delta,
		_build_sequencer_actors_map(),
		_cam.global_position if _cam != null else Vector3(0.0, 1.4, 3.0)
	)
	for act in _actors:
		var ah: VrmRuntimeLoader.AvatarHandle = act.get("handle")
		if ah != null:
			_morph_ctrl.apply_persistent_scales(_id_str(act.get("id", "")), ah)
	_apply_slot_transitions(delta)
	_spring_solver.step_all(_build_sequencer_actors_map(), delta, _cur_time)
	_physio_ctrl.step_all(_build_sequencer_actors_map(), delta, _morph_ctrl)
	_apply_camera_director_step(delta)
	_apply_sandbox_step(delta)
	if _stage_rig != null:
		_stage_rig.update(_cur_time, clampf(rms * 1.1, 0.0, 1.0))

	_update_camera_transform(delta)
	_update_transport_ui()

	# Mode snapshot CLI automatisé
	if _cli_snapshot_path != "" and not _snapshot_taken and _avatar != null:
		_snapshot_frames_waited += 1
		if _snapshot_frames_waited >= 6:
			_snapshot_taken = true
			await RenderingServer.frame_post_draw
			var img := get_viewport().get_texture().get_image()
			DirAccess.make_dir_recursive_absolute(_cli_snapshot_path.get_base_dir())
			var err := img.save_png(_cli_snapshot_path)
			print("[StudioMain] Snapshot PNG (%s) err=%d" % [_cli_snapshot_path, err])
			get_tree().quit(0 if err == OK else 1)

	# Mode capture séquence PNG déterministe sans HUD (Animatique -> Wan VACE)
	if _cli_capture_seq_dir != "" and _avatar != null and not _capture_in_flight:
		_capture_frames_waited += 1
		if _capture_frames_waited >= 8:
			_capture_next_seq_frame()

func _capture_next_seq_frame() -> void:
	_capture_in_flight = true
	_is_playing = false
	var dt := 1.0 / maxf(1.0, _cli_capture_fps)
	var t_cap := float(_capture_index) * dt
	_cur_time = t_cap
	if not _storyboard_shots.is_empty():
		_evaluate_storyboard_at(_cur_time)
	else:
		_evaluate_timeline_at(_cur_time)
	var rms := _compute_audio_rms(_cur_time)
	for i in range(_actors.size()):
		var act: Dictionary = _actors[i]
		var h: VrmRuntimeLoader.AvatarHandle = act.get("handle")
		var an: GroundedIKAnimator = act.get("animator")
		if h != null and an != null:
			var t_act := _cur_time + float(i) * 0.27
			var exp_a := _exp_preset if i == _active_actor_idx else String(act.get("expression", "neutral"))
			var act_rms: float = maxf(rms, _behavior_ctrl.get_speech_rms(_id_str(act.get("id", "")), _cur_time))
			an.apply(h, t_act, act_rms, exp_a)
	_pose_sequencer.step(
		dt,
		_build_sequencer_actors_map(),
		_cam.global_position if _cam != null else Vector3(0.0, 1.4, 3.0)
	)
	if _stage_rig != null:
		_stage_rig.update(_cur_time, clampf(rms * 1.1, 0.0, 1.0))
	_update_camera_transform(dt)
	await RenderingServer.frame_post_draw
	if _capture_index == 0:
		DirAccess.make_dir_recursive_absolute(_cli_capture_seq_dir)
	var img := get_viewport().get_texture().get_image()
	var frame_path := _cli_capture_seq_dir.path_join("frame_%04d.png" % _capture_index)
	var err := img.save_png(frame_path)
	if err != OK:
		push_warning("[StudioMain] Échec écriture frame %s (err=%d)" % [frame_path, err])
	_capture_index += 1
	_capture_in_flight = false
	if _capture_index >= _cli_capture_frames:
		print("[StudioMain] Capture séquence terminée (%d frames -> %s)" % [_capture_index, _cli_capture_seq_dir])
		get_tree().quit(0)

func _compute_audio_rms(t: float) -> float:
	if _is_playing and _audio_enabled and _audio_player != null and _audio_player.playing:
		var db := AudioServer.get_bus_peak_volume_left_db(0, 0)
		var lin := db_to_linear(db)
		if lin > 0.01:
			return clampf(lin * 1.4, 0.08, 1.0)
	# Enveloppe vocale synthétique calée sur 95 BPM (utile en pause/--time/headless)
	var beat := pow(absf(cos(PI * (t - GroundedIKAnimator.AEYSA_T0) / (60.0 / GroundedIKAnimator.AEYSA_BPM))), 1.4)
	return clampf(0.18 + beat * 0.45 + 0.14 * maxf(0.0, sin(t * 7.5)), 0.08, 0.85)

# =========================================================================
# 1. CONSTRUCTION INTERFACE NATIVE DARK-GLASS GODOT 4.6
# =========================================================================
func _make_panel_style(bg: Color, border: Color, radius: int = 10, bw: int = 1) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(bw)
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = 12
	sb.content_margin_right = 12
	sb.content_margin_top = 10
	sb.content_margin_bottom = 10
	return sb

func _make_btn(text: String, accent: bool = false) -> Button:
	var b := Button.new()
	b.text = text
	b.focus_mode = Control.FOCUS_NONE
	var bg := Color(0.06, 0.24, 0.34, 0.95) if accent else Color(0.09, 0.13, 0.20, 0.92)
	var bd := Color(0.18, 0.88, 1.0, 0.75) if accent else Color(0.24, 0.34, 0.48, 0.65)
	var sb := _make_panel_style(bg, bd, 7, 1)
	sb.content_margin_left = 10; sb.content_margin_right = 10; sb.content_margin_top = 6; sb.content_margin_bottom = 6
	b.add_theme_stylebox_override("normal", sb)
	var sb_h := sb.duplicate() as StyleBoxFlat
	sb_h.bg_color = bg.lightened(0.14)
	sb_h.border_color = Color(0.32, 0.95, 1.0, 0.95)
	b.add_theme_stylebox_override("hover", sb_h)
	b.add_theme_stylebox_override("pressed", sb_h)
	b.add_theme_color_override("font_color", Color(0.92, 0.97, 1.0))
	return b

func _make_section_label(txt: String) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_color_override("font_color", Color(0.42, 0.92, 1.0))
	l.add_theme_font_size_override("font_size", 13)
	return l

func _build_ui() -> void:
	var root_vbox := VBoxContainer.new()
	root_vbox.set_anchors_preset(Control.PRESET_FULL_RECT)
	root_vbox.add_theme_constant_override("separation", 0)
	add_child(root_vbox)

	# --- TOP BAR (54 px) ---
	_top_bar = PanelContainer.new()
	_top_bar.custom_minimum_size = Vector2(0, 54)
	_top_bar.add_theme_stylebox_override("panel", _make_panel_style(Color(0.04, 0.07, 0.13, 0.98), Color(0.15, 0.72, 0.95, 0.40), 0, 1))
	root_vbox.add_child(_top_bar)

	var top_hbox := HBoxContainer.new()
	top_hbox.add_theme_constant_override("separation", 6)
	_top_bar.add_child(top_hbox)

	var title := Label.new()
	title.text = "LBG STUDIO 3D"
	title.add_theme_color_override("font_color", Color(0.35, 0.95, 1.0))
	title.add_theme_font_size_override("font_size", 15)
	top_hbox.add_child(title)

	_status_badge = Label.new()
	_status_badge.text = ".143..."
	_status_badge.add_theme_font_size_override("font_size", 11)
	_status_badge.modulate = Color(1.0, 0.78, 0.30)
	top_hbox.add_child(_status_badge)

	var sp1 := Control.new(); sp1.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_hbox.add_child(sp1)

	_btn_mode_cas = _make_btn("🎨 CAS", true)
	_btn_mode_cas.pressed.connect(func() -> void: _set_studio_mode("cas"))
	top_hbox.add_child(_btn_mode_cas)

	_btn_mode_choreo = _make_btn("🎬 Choréo", false)
	_btn_mode_choreo.pressed.connect(func() -> void: _set_studio_mode("choreo"))
	top_hbox.add_child(_btn_mode_choreo)

	_avatar_select = OptionButton.new()
	_avatar_select.custom_minimum_size = Vector2(150, 0)
	_avatar_select.clip_text = true
	_avatar_select.item_selected.connect(func(idx: int) -> void:
		if _syncing_actor_ui:
			return
		var fn := _avatar_select.get_item_text(idx)
		if fn != "":
			_select_avatar_by_name(fn)
	)
	top_hbox.add_child(_avatar_select)

	_stage_select = OptionButton.new()
	_stage_select.custom_minimum_size = Vector2(145, 0)
	_stage_select.clip_text = true
	for i in range(STAGE_LIST.size()):
		_stage_select.add_item(STAGE_LIST[i]["label"], i)
		if STAGE_LIST[i]["id"] == _current_stage:
			_stage_select.select(i)
	_stage_select.item_selected.connect(func(idx: int) -> void:
		_current_stage = STAGE_LIST[idx]["id"]
		_rebuild_stage(_current_stage)
	)
	top_hbox.add_child(_stage_select)

	var btn_drop_cam := _make_btn("🎥 Cam", false)
	btn_drop_cam.pressed.connect(_place_stage_camera_here)
	top_hbox.add_child(btn_drop_cam)

	var btn_hud := _make_btn("👁 HUD", false)
	btn_hud.pressed.connect(func() -> void: _set_hud_visible(not _hud_visible))
	top_hbox.add_child(btn_hud)

	var btn_snap := _make_btn("📸 PNG", false)
	btn_snap.pressed.connect(_capture_png_interactive)
	top_hbox.add_child(btn_snap)

	var btn_save := _make_btn("💾 Sauver", true)
	btn_save.pressed.connect(func() -> void: _api.save_sequence(_sequence))
	top_hbox.add_child(btn_save)

	# --- CORPS PRINCIPAL : SIDEBAR + VIEWPORT 3D ---
	var body_hbox := HBoxContainer.new()
	body_hbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body_hbox.add_theme_constant_override("separation", 0)
	root_vbox.add_child(body_hbox)

	# Sidebar CAS
	_cas_panel = _build_cas_sidebar()
	body_hbox.add_child(_cas_panel)

	# Sidebar Chorégraphe
	_choreo_panel = _build_choreo_sidebar()
	body_hbox.add_child(_choreo_panel)

	# Viewport 3D central
	var vp_wrap := Control.new()
	vp_wrap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vp_wrap.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body_hbox.add_child(vp_wrap)

	_viewport_container = SubViewportContainer.new()
	_viewport_container.set_anchors_preset(Control.PRESET_FULL_RECT)
	_viewport_container.stretch = true
	_viewport_container.gui_input.connect(_on_viewport_gui_input)
	vp_wrap.add_child(_viewport_container)

	_sub_viewport = SubViewport.new()
	_sub_viewport.own_world_3d = true
	_sub_viewport.msaa_3d = Viewport.MSAA_4X
	_viewport_container.add_child(_sub_viewport)

	_setup_3d_world()

	_toast_label = Label.new()
	_toast_label.set_anchors_preset(Control.PRESET_TOP_WIDE)
	_toast_label.offset_top = 12
	_toast_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_toast_label.add_theme_color_override("font_color", Color(0.45, 1.0, 0.85))
	_toast_label.visible = false
	vp_wrap.add_child(_toast_label)

	# --- TIROIR TIMELINE EN BAS (visible en mode Chorégraphe) ---
	_timeline_drawer = _build_timeline_drawer()
	root_vbox.add_child(_timeline_drawer)

	_audio_player = AudioStreamPlayer.new()
	add_child(_audio_player)

func _build_cas_sidebar() -> PanelContainer:
	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(332, 0)
	panel.add_theme_stylebox_override("panel", _make_panel_style(Color(0.05, 0.08, 0.14, 0.96), Color(0.18, 0.72, 0.92, 0.35), 0, 1))

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	panel.add_child(scroll)

	var pad := MarginContainer.new()
	pad.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pad.add_theme_constant_override("margin_left", 4)
	pad.add_theme_constant_override("margin_right", 14)
	pad.add_theme_constant_override("margin_top", 4)
	pad.add_theme_constant_override("margin_bottom", 8)
	scroll.add_child(pad)

	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override("separation", 10)
	pad.add_child(vb)

	vb.add_child(_make_section_label("PROFILS RAPIDES (1-CLIC)"))
	var prof_grid := GridContainer.new()
	prof_grid.columns = 2
	prof_grid.add_theme_constant_override("h_separation", 6)
	prof_grid.add_theme_constant_override("v_separation", 6)
	vb.add_child(prof_grid)
	for i in range(SCENE_PROFILES.size()):
		var bpr := _make_btn(SCENE_PROFILES[i]["label"], i == 0)
		var pidx := i
		bpr.pressed.connect(func() -> void: _apply_scene_profile(pidx))
		prof_grid.add_child(bpr)

	var slr_row := HBoxContainer.new()
	slr_row.add_theme_constant_override("separation", 6)
	vb.add_child(slr_row)
	var b_save_p := _make_btn("💾 Save", true)
	b_save_p.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_save_p.pressed.connect(_save_studio_preset)
	slr_row.add_child(b_save_p)
	var b_load_p := _make_btn("📂 Load", false)
	b_load_p.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_load_p.pressed.connect(_load_studio_preset)
	slr_row.add_child(b_load_p)
	var b_rst_p := _make_btn("↺ Reset", false)
	b_rst_p.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_rst_p.pressed.connect(_reset_studio_preset)
	slr_row.add_child(b_rst_p)

	vb.add_child(_make_section_label("MORPHOLOGIE AVATAR"))

	_val_height_lbl = Label.new(); _val_height_lbl.text = "Stature : 100%"
	vb.add_child(_val_height_lbl)
	_slider_height = HSlider.new()
	_slider_height.min_value = 0.85; _slider_height.max_value = 1.15; _slider_height.step = 0.01; _slider_height.value = 1.0
	_slider_height.value_changed.connect(func(v: float) -> void:
		_val_height_lbl.text = "Stature : %d%%" % int(round(v * 100.0))
		if _avatar != null: _avatar.set_height_scale(v)
	)
	vb.add_child(_slider_height)

	_val_head_lbl = Label.new(); _val_head_lbl.text = "Échelle Tête : 100%"
	vb.add_child(_val_head_lbl)
	_slider_head = HSlider.new()
	_slider_head.min_value = 0.78; _slider_head.max_value = 1.18; _slider_head.step = 0.01; _slider_head.value = 1.0
	_slider_head.value_changed.connect(func(v: float) -> void:
		_val_head_lbl.text = "Échelle Tête : %d%%" % int(round(v * 100.0))
		if _avatar != null: _avatar.set_head_scale(v)
	)
	vb.add_child(_slider_head)

	_anatomy_panel = AnatomyCasPanel.new()
	_anatomy_panel.setup(_morph_ctrl, _skin_shader_mgr, _show_toast, _physio_ctrl)
	vb.add_child(_anatomy_panel)

	vb.add_child(_make_section_label("TEINTES & LUMINOSITÉ PBR"))
	var color_row := HBoxContainer.new()
	color_row.add_theme_constant_override("separation", 8)
	vb.add_child(color_row)

	var lbl_h := Label.new(); lbl_h.text = "Cheveux:"; color_row.add_child(lbl_h)
	_picker_hair = ColorPickerButton.new()
	_picker_hair.custom_minimum_size = Vector2(56, 28)
	_picker_hair.color = Color.WHITE
	_picker_hair.color_changed.connect(func(_c: Color) -> void: _apply_avatar_tints())
	color_row.add_child(_picker_hair)

	var lbl_o := Label.new(); lbl_o.text = "Tenue:"; color_row.add_child(lbl_o)
	_picker_outfit = ColorPickerButton.new()
	_picker_outfit.custom_minimum_size = Vector2(56, 28)
	_picker_outfit.color = Color.WHITE
	_picker_outfit.color_changed.connect(func(_c: Color) -> void: _apply_avatar_tints())
	color_row.add_child(_picker_outfit)

	_val_hair_bright_lbl = Label.new(); _val_hair_bright_lbl.text = "Luminosité Cheveux : 100%"
	vb.add_child(_val_hair_bright_lbl)
	_slider_hair_bright = HSlider.new()
	_slider_hair_bright.min_value = 0.35; _slider_hair_bright.max_value = 1.65; _slider_hair_bright.step = 0.05; _slider_hair_bright.value = 1.0
	_slider_hair_bright.value_changed.connect(func(v: float) -> void:
		_val_hair_bright_lbl.text = "Luminosité Cheveux : %d%%" % int(round(v * 100.0))
		_apply_avatar_tints()
	)
	vb.add_child(_slider_hair_bright)

	_val_outfit_bright_lbl = Label.new(); _val_outfit_bright_lbl.text = "Luminosité Tenue : 100%"
	vb.add_child(_val_outfit_bright_lbl)
	_slider_outfit_bright = HSlider.new()
	_slider_outfit_bright.min_value = 0.35; _slider_outfit_bright.max_value = 1.65; _slider_outfit_bright.step = 0.05; _slider_outfit_bright.value = 1.0
	_slider_outfit_bright.value_changed.connect(func(v: float) -> void:
		_val_outfit_bright_lbl.text = "Luminosité Tenue : %d%%" % int(round(v * 100.0))
		_apply_avatar_tints()
	)
	vb.add_child(_slider_outfit_bright)

	var btn_reset_tint := _make_btn("Réinitialiser Teintes & Luminosité", false)
	btn_reset_tint.pressed.connect(func() -> void:
		_picker_hair.color = Color.WHITE
		_picker_outfit.color = Color.WHITE
		_slider_hair_bright.value = 1.0
		_slider_outfit_bright.value = 1.0
		_apply_avatar_tints()
	)
	vb.add_child(btn_reset_tint)

	vb.add_child(_make_section_label("POSES & DANSES IK"))
	for p in POSE_LIST:
		var bp := _make_btn(p["label"], p["id"] == "aeysaSinging")
		var pose_id: String = p["id"]
		bp.pressed.connect(func() -> void:
			_apply_sidebar_pose(pose_id)
		)
		vb.add_child(bp)

	var cp_hdr := HBoxContainer.new()
	cp_hdr.add_theme_constant_override("separation", 6)
	vb.add_child(cp_hdr)
	var cp_lbl := _make_section_label("POSES CUSTOM (JSON)")
	cp_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cp_hdr.add_child(cp_lbl)
	var btn_reload_cp := _make_btn("🔄", false)
	btn_reload_cp.pressed.connect(func() -> void:
		var n := _reload_custom_poses()
		_show_toast("%d pose(s) JSON chargée(s)" % n)
	)
	cp_hdr.add_child(btn_reload_cp)

	_custom_poses_box = VBoxContainer.new()
	_custom_poses_box.add_theme_constant_override("separation", 4)
	vb.add_child(_custom_poses_box)

	vb.add_child(_make_section_label("CAMÉRA & AUTOMATISMES"))
	_chk_auto_rotate = CheckButton.new()
	_chk_auto_rotate.text = "Rotation Avatar 360°"
	_chk_auto_rotate.toggled.connect(func(on: bool) -> void: _auto_rotate = on)
	vb.add_child(_chk_auto_rotate)

	_chk_auto_cam = CheckButton.new()
	_chk_auto_cam.text = "Auto Caméra (Orbite)"
	_chk_auto_cam.toggled.connect(func(on: bool) -> void: _auto_cam = on)
	vb.add_child(_chk_auto_cam)

	_chk_auto_pose = CheckButton.new()
	_chk_auto_pose.text = "Auto Pose IK (4 s)"
	_chk_auto_pose.toggled.connect(func(on: bool) -> void:
		_auto_pose = on
		_auto_pose_timer = 0.0
	)
	vb.add_child(_chk_auto_pose)

	var btn_recenter := _make_btn("Recentrer Caméra", false)
	btn_recenter.pressed.connect(func() -> void:
		_active_placed_cam_idx = -1
		_update_placed_camera_markers_visibility()
		_follow_timeline_cam = true
		_apply_camera_preset("shot1_34", true)
	)
	vb.add_child(btn_recenter)

	vb.add_child(_make_section_label("DÉPLACEMENT PLATEAU (ZQSD / FLÈCHES)"))
	_val_pos_lbl = Label.new()
	_val_pos_lbl.text = "Pos X: 0.00m | Z: 0.00m | Angle: 0°"
	_val_pos_lbl.add_theme_font_size_override("font_size", 12)
	vb.add_child(_val_pos_lbl)

	_slider_pos_x = HSlider.new()
	_slider_pos_x.min_value = -4.0; _slider_pos_x.max_value = 4.0; _slider_pos_x.step = 0.05; _slider_pos_x.value = 0.0
	_slider_pos_x.value_changed.connect(func(v: float) -> void:
		if not _syncing_pos_sliders:
			_set_avatar_stage_transform(v, _avatar_pos_z, _avatar_yaw_deg)
	)
	vb.add_child(_slider_pos_x)

	_slider_pos_z = HSlider.new()
	_slider_pos_z.min_value = -2.2; _slider_pos_z.max_value = 3.6; _slider_pos_z.step = 0.05; _slider_pos_z.value = 0.0
	_slider_pos_z.value_changed.connect(func(v: float) -> void:
		if not _syncing_pos_sliders:
			_set_avatar_stage_transform(_avatar_pos_x, v, _avatar_yaw_deg)
	)
	vb.add_child(_slider_pos_z)

	_slider_avatar_yaw = HSlider.new()
	_slider_avatar_yaw.min_value = -180.0; _slider_avatar_yaw.max_value = 180.0; _slider_avatar_yaw.step = 1.0; _slider_avatar_yaw.value = 0.0
	_slider_avatar_yaw.value_changed.connect(func(v: float) -> void:
		if not _syncing_pos_sliders:
			_set_avatar_stage_transform(_avatar_pos_x, _avatar_pos_z, v)
	)
	vb.add_child(_slider_avatar_yaw)

	var move_row := HBoxContainer.new()
	move_row.add_theme_constant_override("separation", 6)
	vb.add_child(move_row)
	var btn_flip := _make_btn("🔄 +180°", false)
	btn_flip.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_flip.pressed.connect(func() -> void:
		_set_avatar_stage_transform(_avatar_pos_x, _avatar_pos_z, wrapf(_avatar_yaw_deg + 180.0, -180.0, 180.0))
	)
	move_row.add_child(btn_flip)
	var btn_center_av := _make_btn("⌖ Centrer", false)
	btn_center_av.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_center_av.pressed.connect(func() -> void:
		_set_avatar_stage_transform(0.0, 0.0, 0.0)
	)
	move_row.add_child(btn_center_av)

	_chk_cam_follow_avatar = CheckButton.new()
	_chk_cam_follow_avatar.text = "🎯 Caméra suit Avatar"
	_chk_cam_follow_avatar.button_pressed = true
	_chk_cam_follow_avatar.toggled.connect(func(on: bool) -> void: _cam_follow_avatar = on)
	vb.add_child(_chk_cam_follow_avatar)

	vb.add_child(_make_section_label("CAMÉRAS POSÉES SUR PLATEAU"))
	var cam_act_row := HBoxContainer.new()
	cam_act_row.add_theme_constant_override("separation", 6)
	vb.add_child(cam_act_row)
	var btn_place_c := _make_btn("🎥 Poser ici", true)
	btn_place_c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_place_c.pressed.connect(_place_stage_camera_here)
	cam_act_row.add_child(btn_place_c)
	var btn_free_c := _make_btn("🔓 Vue Libre", false)
	btn_free_c.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_free_c.pressed.connect(func() -> void:
		_active_placed_cam_idx = -1
		_update_placed_camera_markers_visibility()
		_show_toast("Caméra libre (orbite)")
	)
	cam_act_row.add_child(btn_free_c)

	_chk_show_stage_cams = CheckButton.new()
	_chk_show_stage_cams.text = "👁️ Voir Caméras 3D"
	_chk_show_stage_cams.button_pressed = true
	_chk_show_stage_cams.toggled.connect(func(on: bool) -> void:
		_show_stage_cams = on
		_update_placed_camera_markers_visibility()
	)
	vb.add_child(_chk_show_stage_cams)

	_placed_cams_box = VBoxContainer.new()
	_placed_cams_box.add_theme_constant_override("separation", 4)
	vb.add_child(_placed_cams_box)

	vb.add_child(_make_section_label("MULTI-ACTEURS PLATEAU"))
	var act_btn_row := HBoxContainer.new()
	act_btn_row.add_theme_constant_override("separation", 6)
	vb.add_child(act_btn_row)
	var btn_add_act := _make_btn("➕ Ajouter Acteur", true)
	btn_add_act.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_add_act.pressed.connect(func() -> void:
		var offset_x := 1.15 if (_actors.size() % 2 == 1) else -1.15 * float(int(_actors.size() / 2))
		_add_actor(_current_avatar_file, clampf(offset_x, -3.5, 3.5), 0.0, 0.0, "idle", "neutral")
	)
	act_btn_row.add_child(btn_add_act)

	_actors_box = VBoxContainer.new()
	_actors_box.add_theme_constant_override("separation", 4)
	vb.add_child(_actors_box)

	vb.add_child(_make_section_label("PROPS & DÉCORS 3D (.GLB)"))
	var prop_row1 := HBoxContainer.new()
	prop_row1.add_theme_constant_override("separation", 6)
	vb.add_child(prop_row1)
	_prop_builtin_select = OptionButton.new()
	_prop_builtin_select.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for bp in PropRuntimeLoader.BUILTIN_PROPS:
		_prop_builtin_select.add_item(bp["label"])
	prop_row1.add_child(_prop_builtin_select)
	var btn_add_builtin := _make_btn("➕ Poser", true)
	btn_add_builtin.pressed.connect(func() -> void:
		var sel := maxi(0, _prop_builtin_select.selected)
		var bp: Dictionary = PropRuntimeLoader.BUILTIN_PROPS[sel]
		_spawn_stage_prop(String(bp["id"]), String(bp["label"]), _avatar_pos_x + 1.2, 0.0, _avatar_pos_z - 0.5, 0.0, 1.0)
	)
	prop_row1.add_child(btn_add_builtin)

	var btn_load_glb := _make_btn("📦 Charger fichier .GLB…", false)
	btn_load_glb.pressed.connect(func() -> void:
		if _prop_file_dialog != null:
			_prop_file_dialog.popup_centered_ratio(0.65)
	)
	vb.add_child(btn_load_glb)

	var btn_sit_prop := _make_btn("🪑 Asseoir Acteur sur Prop", false)
	btn_sit_prop.pressed.connect(func() -> void:
		if _active_prop_idx >= 0:
			_sit_actor_on_prop(_active_prop_idx, _active_actor_idx)
		else:
			_show_toast("Sélectionnez ou posez d'abord un prop")
	)
	vb.add_child(btn_sit_prop)

	_props_box = VBoxContainer.new()
	_props_box.add_theme_constant_override("separation", 4)
	vb.add_child(_props_box)

	_val_prop_lbl = Label.new()
	_val_prop_lbl.text = "Prop : aucun sélectionné"
	_val_prop_lbl.add_theme_font_size_override("font_size", 11)
	vb.add_child(_val_prop_lbl)

	_slider_prop_x = HSlider.new(); _slider_prop_x.min_value = -4.5; _slider_prop_x.max_value = 4.5; _slider_prop_x.step = 0.05; _slider_prop_x.value = 0.0
	_slider_prop_x.value_changed.connect(func(v: float) -> void:
		if not _syncing_prop_sliders and _active_prop_idx >= 0:
			var pr: Dictionary = _placed_props[_active_prop_idx]
			_transform_stage_prop(_active_prop_idx, v, float(pr["y"]), float(pr["z"]), float(pr["yaw_deg"]), float(pr["scale"]))
	)
	vb.add_child(_slider_prop_x)

	_slider_prop_y = HSlider.new(); _slider_prop_y.min_value = 0.0; _slider_prop_y.max_value = 3.0; _slider_prop_y.step = 0.05; _slider_prop_y.value = 0.0
	_slider_prop_y.value_changed.connect(func(v: float) -> void:
		if not _syncing_prop_sliders and _active_prop_idx >= 0:
			var pr: Dictionary = _placed_props[_active_prop_idx]
			_transform_stage_prop(_active_prop_idx, float(pr["x"]), v, float(pr["z"]), float(pr["yaw_deg"]), float(pr["scale"]))
	)
	vb.add_child(_slider_prop_y)

	_slider_prop_z = HSlider.new(); _slider_prop_z.min_value = -3.2; _slider_prop_z.max_value = 4.0; _slider_prop_z.step = 0.05; _slider_prop_z.value = 0.0
	_slider_prop_z.value_changed.connect(func(v: float) -> void:
		if not _syncing_prop_sliders and _active_prop_idx >= 0:
			var pr: Dictionary = _placed_props[_active_prop_idx]
			_transform_stage_prop(_active_prop_idx, float(pr["x"]), float(pr["y"]), v, float(pr["yaw_deg"]), float(pr["scale"]))
	)
	vb.add_child(_slider_prop_z)

	_slider_prop_yaw = HSlider.new(); _slider_prop_yaw.min_value = -180.0; _slider_prop_yaw.max_value = 180.0; _slider_prop_yaw.step = 2.0; _slider_prop_yaw.value = 0.0
	_slider_prop_yaw.value_changed.connect(func(v: float) -> void:
		if not _syncing_prop_sliders and _active_prop_idx >= 0:
			var pr: Dictionary = _placed_props[_active_prop_idx]
			_transform_stage_prop(_active_prop_idx, float(pr["x"]), float(pr["y"]), float(pr["z"]), v, float(pr["scale"]))
	)
	vb.add_child(_slider_prop_yaw)

	_slider_prop_scale = HSlider.new(); _slider_prop_scale.min_value = 0.2; _slider_prop_scale.max_value = 3.0; _slider_prop_scale.step = 0.05; _slider_prop_scale.value = 1.0
	_slider_prop_scale.value_changed.connect(func(v: float) -> void:
		if not _syncing_prop_sliders and _active_prop_idx >= 0:
			var pr: Dictionary = _placed_props[_active_prop_idx]
			_transform_stage_prop(_active_prop_idx, float(pr["x"]), float(pr["y"]), float(pr["z"]), float(pr["yaw_deg"]), v)
	)
	vb.add_child(_slider_prop_scale)

	_prop_file_dialog = FileDialog.new()
	_prop_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_prop_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_prop_file_dialog.filters = PackedStringArray(["*.glb, *.gltf ; Modèles 3D GLB/GLTF"])
	_prop_file_dialog.file_selected.connect(func(fpath: String) -> void:
		_spawn_stage_prop(fpath, fpath.get_file().get_basename(), _avatar_pos_x + 1.0, 0.0, _avatar_pos_z, 0.0, 1.0)
	)
	add_child(_prop_file_dialog)

	vb.add_child(_make_section_label("ÉCLAIRAGE PLATEAU"))
	_val_light_lbl = Label.new()
	_val_light_lbl.text = "Clé: 1.25 | Ambiance: 0.50"
	_val_light_lbl.add_theme_font_size_override("font_size", 11)
	vb.add_child(_val_light_lbl)

	var lcol_row := HBoxContainer.new()
	lcol_row.add_theme_constant_override("separation", 8)
	vb.add_child(lcol_row)
	var lbl_lc := Label.new(); lbl_lc.text = "Teinte Clé:"; lcol_row.add_child(lbl_lc)
	_picker_key_color = ColorPickerButton.new()
	_picker_key_color.custom_minimum_size = Vector2(56, 26)
	_picker_key_color.color = _light_key_color
	_picker_key_color.color_changed.connect(func(c: Color) -> void:
		if not _syncing_light_ui:
			_apply_stage_lighting(_light_key_energy, _light_amb_energy, c)
	)
	lcol_row.add_child(_picker_key_color)

	_slider_key_energy = HSlider.new()
	_slider_key_energy.min_value = 0.1; _slider_key_energy.max_value = 2.8; _slider_key_energy.step = 0.05; _slider_key_energy.value = _light_key_energy
	_slider_key_energy.value_changed.connect(func(v: float) -> void:
		if not _syncing_light_ui:
			_apply_stage_lighting(v, _light_amb_energy, _light_key_color)
	)
	vb.add_child(_slider_key_energy)

	_slider_amb_energy = HSlider.new()
	_slider_amb_energy.min_value = 0.05; _slider_amb_energy.max_value = 1.5; _slider_amb_energy.step = 0.05; _slider_amb_energy.value = _light_amb_energy
	_slider_amb_energy.value_changed.connect(func(v: float) -> void:
		if not _syncing_light_ui:
			_apply_stage_lighting(_light_key_energy, v, _light_key_color)
	)
	vb.add_child(_slider_amb_energy)

	vb.add_child(_make_section_label("STUDIO V2 (LOTS 1–5)"))
	var pfx_grid := GridContainer.new()
	pfx_grid.columns = 3
	pfx_grid.add_theme_constant_override("h_separation", 4)
	pfx_grid.add_theme_constant_override("v_separation", 4)
	vb.add_child(pfx_grid)
	for pfx in [["Soft", "soft_studio"], ["Golden", "golden_hour"], ["Neon", "neon_club"], ["Candle", "candle_noir"], ["Cyber", "cyber_rim"]]:
		var bpfx := _make_btn(String(pfx[0]), false)
		var pid_v2: String = String(pfx[1])
		bpfx.pressed.connect(func() -> void:
			apply_remote_command({"action": "apply_lighting_preset", "preset_id": pid_v2})
		)
		pfx_grid.add_child(bpfx)

	var chk_spring := CheckButton.new()
	chk_spring.text = "Physique Cheveux / Vêt."
	chk_spring.button_pressed = true
	chk_spring.toggled.connect(func(on: bool) -> void:
		apply_remote_command({"action": "set_spring_physics", "enabled": on})
	)
	vb.add_child(chk_spring)

	var slot_row := HBoxContainer.new()
	slot_row.add_theme_constant_override("separation", 6)
	vb.add_child(slot_row)
	var b_slot_auto := _make_btn("🪑 Slot Auto", false)
	b_slot_auto.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_slot_auto.pressed.connect(func() -> void:
		var free_slots: Array[Dictionary] = _slot_manager.list_slots()
		for sl in free_slots:
			if String(sl.get("occupied_by", "")) == "":
				apply_remote_command({"action": "assign_actor_slot", "slot_id": String(sl.get("slot_id", ""))})
				return
		_show_toast("Aucun slot libre sur ce décor")
	)
	slot_row.add_child(b_slot_auto)
	var b_slot_rel := _make_btn("🔓 Libérer Slot", false)
	b_slot_rel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_slot_rel.pressed.connect(func() -> void:
		apply_remote_command({"action": "release_actor_slot", "actor_id": _resolve_actor_key({})})
	)
	slot_row.add_child(b_slot_rel)

	var sb_row := HBoxContainer.new()
	sb_row.add_theme_constant_override("separation", 6)
	vb.add_child(sb_row)
	var chk_sb := CheckButton.new()
	chk_sb.text = "Bac à Sable IA"
	chk_sb.button_pressed = _sandbox_director.is_enabled()
	chk_sb.toggled.connect(func(on: bool) -> void:
		apply_remote_command({"action": "set_sandbox_mode", "enabled": on, "autonomy_level": 0.4})
	)
	sb_row.add_child(chk_sb)
	var b_demo_sc := _make_btn("▶ Scénario Démo", true)
	b_demo_sc.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_demo_sc.pressed.connect(func() -> void:
		apply_remote_command({"action": "set_sandbox_mode", "enabled": true, "autonomy_level": 0.35})
		chk_sb.button_pressed = true
		apply_remote_command({
			"action": "run_scenario",
			"scenario_id": "ui_demo_v2",
			"steps": [
				{"type": "set_mood", "mood": "playful", "duration_s": 0.6},
				{"type": "speak", "text": "Studio 3D v2 prêt !", "duration_s": 1.4},
				{"type": "lighting_preset", "preset_id": "neon_club", "duration_s": 0.6},
			],
		})
	)
	sb_row.add_child(b_demo_sc)

	return panel

func _apply_sidebar_pose(pose_id: String) -> void:
	if pose_id == "sit":
		var slots: Array[Dictionary] = _slot_manager.list_slots("sit")
		for sl in slots:
			if String(sl.get("occupied_by", "")) == "":
				apply_remote_command({"action": "assign_actor_slot", "slot_id": String(sl.get("slot_id", ""))})
				return
		if _active_prop_idx >= 0 and _active_prop_idx < _placed_props.size():
			_sit_actor_on_prop(_active_prop_idx, _active_actor_idx)
			return
		var sp_idx := _spawn_stage_prop("builtin:armchair", "Fauteuil Studio", _avatar_pos_x, 0.0, _avatar_pos_z, _avatar_yaw_deg, 1.0)
		if sp_idx >= 0:
			_sit_actor_on_prop(sp_idx, _active_actor_idx)
			return
	_animator.active_pose = pose_id
	_show_toast("Pose active : " + pose_id)

func _build_choreo_sidebar() -> PanelContainer:
	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(315, 0)
	panel.add_theme_stylebox_override("panel", _make_panel_style(Color(0.05, 0.08, 0.14, 0.96), Color(0.18, 0.72, 0.92, 0.35), 0, 1))

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	panel.add_child(scroll)

	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override("separation", 8)
	scroll.add_child(vb)

	vb.add_child(_make_section_label("CHORÉGRAPHIES IK (95 BPM)"))
	for p in POSE_LIST:
		var b := _make_btn(p["label"], p["id"] == "aeysaSinging")
		var pose_id: String = p["id"]
		b.pressed.connect(func() -> void:
			_animator.active_pose = pose_id
			_show_toast("Mouvement : " + p["label"])
		)
		vb.add_child(b)

	vb.add_child(_make_section_label("CAMÉRAS RÉALISATION (8 PRESETS)"))
	var cam_grid := GridContainer.new()
	cam_grid.columns = 2
	cam_grid.add_theme_constant_override("h_separation", 6)
	cam_grid.add_theme_constant_override("v_separation", 6)
	vb.add_child(cam_grid)
	for cid in CAM_PRESETS.keys():
		var bc := _make_btn(CAM_PRESETS[cid]["label"], false)
		var preset_id: String = cid
		bc.pressed.connect(func() -> void:
			_follow_timeline_cam = false
			_apply_camera_preset(preset_id, false)
		)
		cam_grid.add_child(bc)

	vb.add_child(_make_section_label("EXPRESSIONS & LIP-SYNC"))
	var exp_grid := GridContainer.new()
	exp_grid.columns = 2
	exp_grid.add_theme_constant_override("h_separation", 6)
	exp_grid.add_theme_constant_override("v_separation", 6)
	vb.add_child(exp_grid)
	for e in EXP_LIST:
		var be := _make_btn(e["label"], false)
		var eid: String = e["id"]
		be.pressed.connect(func() -> void:
			_exp_preset = eid
			_show_toast("Expression : " + e["label"])
		)
		exp_grid.add_child(be)

	vb.add_child(_make_section_label("VITESSE & RYTHME"))
	_val_speed_lbl = Label.new()
	_val_speed_lbl.text = "Vitesse : 1.00x · 95.0 BPM IK Grounded"
	vb.add_child(_val_speed_lbl)
	_slider_speed = HSlider.new()
	_slider_speed.min_value = 0.5; _slider_speed.max_value = 1.5; _slider_speed.step = 0.05; _slider_speed.value = 1.0
	_slider_speed.value_changed.connect(func(v: float) -> void:
		_animator.speed_scale = v
		_val_speed_lbl.text = "Vitesse : %.2fx · %.1f BPM IK Grounded" % [v, GroundedIKAnimator.AEYSA_BPM * v]
	)
	vb.add_child(_slider_speed)

	return panel

func _build_timeline_drawer() -> PanelContainer:
	var drawer := PanelContainer.new()
	drawer.custom_minimum_size = Vector2(0, 158)
	drawer.add_theme_stylebox_override("panel", _make_panel_style(Color(0.04, 0.06, 0.12, 0.98), Color(0.15, 0.75, 0.95, 0.45), 0, 1))

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 6)
	drawer.add_child(vb)

	# Transport bar
	var tr := HBoxContainer.new()
	tr.add_theme_constant_override("separation", 8)
	vb.add_child(tr)

	_btn_play_pause = _make_btn("▶ Play", true)
	_btn_play_pause.pressed.connect(func() -> void: _set_playing(not _is_playing))
	tr.add_child(_btn_play_pause)

	var btn_stop := _make_btn("⏹ Stop", false)
	btn_stop.pressed.connect(func() -> void:
		_set_playing(false)
		_cur_time = 0.0
		_follow_timeline_cam = true
		_evaluate_timeline_at(0.0)
	)
	tr.add_child(btn_stop)

	_lbl_timecode = Label.new()
	_lbl_timecode.text = "00.00s / 20.04s"
	_lbl_timecode.add_theme_color_override("font_color", Color(0.42, 0.94, 1.0))
	tr.add_child(_lbl_timecode)

	_slider_scrub = HSlider.new()
	_slider_scrub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_slider_scrub.min_value = 0.0; _slider_scrub.max_value = 20.04; _slider_scrub.step = 0.02
	_slider_scrub.drag_started.connect(func() -> void: _is_scrubbing = true)
	_slider_scrub.drag_ended.connect(func(_changed: bool) -> void: _is_scrubbing = false)
	_slider_scrub.value_changed.connect(func(v: float) -> void:
		if _is_scrubbing:
			_cur_time = v
			_follow_timeline_cam = true
			_evaluate_timeline_at(v)
			if _is_playing and _audio_enabled and _audio_player.stream != null:
				_audio_player.play(v)
	)
	tr.add_child(_slider_scrub)

	_chk_audio = CheckButton.new()
	_chk_audio.text = "Audio Aeysa"
	_chk_audio.button_pressed = true
	_chk_audio.toggled.connect(func(on: bool) -> void:
		_audio_enabled = on
		if not on and _audio_player.playing:
			_audio_player.stop()
		elif on and _is_playing and _audio_player.stream != null:
			_audio_player.play(_cur_time)
	)
	tr.add_child(_chk_audio)

	# Zone 3 pistes + Playhead
	_tracks_overlay_host = Control.new()
	_tracks_overlay_host.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vb.add_child(_tracks_overlay_host)

	var tracks_vb := VBoxContainer.new()
	tracks_vb.set_anchors_preset(Control.PRESET_FULL_RECT)
	tracks_vb.add_theme_constant_override("separation", 4)
	_tracks_overlay_host.add_child(tracks_vb)

	_track_motions_box = _make_track_row(tracks_vb, "Mouvements")
	_track_cameras_box = _make_track_row(tracks_vb, "Caméras")
	_track_expressions_box = _make_track_row(tracks_vb, "Expressions")

	_playhead_bar = ColorRect.new()
	_playhead_bar.color = Color(0.22, 0.96, 1.0, 0.95)
	_playhead_bar.size = Vector2(2, 92)
	_playhead_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tracks_overlay_host.add_child(_playhead_bar)

	return drawer

func _make_track_row(parent: VBoxContainer, label_txt: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	row.add_theme_constant_override("separation", 6)
	parent.add_child(row)

	var lbl := Label.new()
	lbl.text = label_txt
	lbl.custom_minimum_size = Vector2(96, 0)
	lbl.add_theme_font_size_override("font_size", 12)
	lbl.add_theme_color_override("font_color", Color(0.75, 0.85, 0.96))
	row.add_child(lbl)

	var lane := HBoxContainer.new()
	lane.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lane.size_flags_vertical = Control.SIZE_EXPAND_FILL
	lane.add_theme_constant_override("separation", 3)
	row.add_child(lane)
	return lane

# =========================================================================
# 2. SCÈNE 3D & CAMÉRA ORBITE
# =========================================================================
func _setup_3d_world() -> void:
	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.025, 0.04, 0.08)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.95, 0.92, 0.90)
	env.ambient_light_energy = 0.42
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.glow_enabled = true
	env.glow_intensity = 0.24
	env.glow_bloom = 0.04
	we.environment = env
	_world_env = env
	_sub_viewport.add_child(we)

	# Fill doux face visage depuis l'avant (+Z -> -Z) pour garder le teint naturel
	var face_fill := DirectionalLight3D.new()
	face_fill.light_color = Color(1.0, 0.96, 0.92)
	face_fill.light_energy = 0.65
	face_fill.rotation_degrees = Vector3(-16.0, -22.0, 0.0)
	_sub_viewport.add_child(face_fill)

	_stage_parent = Node3D.new()
	_stage_parent.name = "StageParent"
	_sub_viewport.add_child(_stage_parent)

	_actors_root = Node3D.new()
	_actors_root.name = "ActorsRoot"
	_sub_viewport.add_child(_actors_root)

	_avatar_slot = Node3D.new()
	_avatar_slot.name = "AvatarSlot"
	_actors_root.add_child(_avatar_slot)

	_props_root = Node3D.new()
	_props_root.name = "StagePropsRoot"
	_sub_viewport.add_child(_props_root)

	_cam_markers_root = Node3D.new()
	_cam_markers_root.name = "PlacedCameraMarkers"
	_sub_viewport.add_child(_cam_markers_root)

	_cam = Camera3D.new()
	_cam.fov = 28.0
	_cam.near = 0.05
	_cam.far = 60.0
	_sub_viewport.add_child(_cam)

func _rebuild_stage(stage_id: String) -> void:
	if _stage_parent == null:
		return
	_stage_rig = StageSetBuilder.build_stage(_stage_parent, stage_id)
	if _world_env != null and _stage_rig != null:
		_world_env.background_color = _stage_rig.bg_color
		_world_env.ambient_light_energy = _stage_rig.ambient_energy
		_light_amb_energy = _stage_rig.ambient_energy
	if _stage_rig != null and _stage_rig.key_light != null:
		_light_key_energy = _stage_rig.key_light.light_energy
		_light_key_color = _stage_rig.key_light.light_color
	_sync_lighting_ui()
	_sync_interaction_slots()

func _on_viewport_gui_input(ev: InputEvent) -> void:
	if ev is InputEventMouseButton:
		var mb := ev as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			_dragging_orbit = mb.pressed
			if mb.pressed:
				_follow_timeline_cam = false
				if _active_placed_cam_idx >= 0:
					_active_placed_cam_idx = -1
					_update_placed_camera_markers_visibility()
		elif mb.button_index == MOUSE_BUTTON_RIGHT:
			_dragging_pan = mb.pressed
			if mb.pressed:
				_follow_timeline_cam = false
				if _active_placed_cam_idx >= 0:
					_active_placed_cam_idx = -1
					_update_placed_camera_markers_visibility()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_cam_dist = maxf(1.15, _cam_dist - 0.18)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_cam_dist = minf(6.50, _cam_dist + 0.18)
	elif ev is InputEventMouseMotion:
		var mm := ev as InputEventMouseMotion
		if _dragging_orbit:
			_cam_yaw -= mm.relative.x * 0.008
			_cam_pitch = clampf(_cam_pitch + mm.relative.y * 0.006, -1.25, 0.85)
		elif _dragging_pan:
			_cam_look_y = clampf(_cam_look_y + mm.relative.y * 0.004, 0.25, 1.75)

func _apply_camera_preset(preset_id: String, immediate: bool = false) -> void:
	_cam_preset = preset_id
	if not CAM_PRESETS.has(preset_id):
		return
	var cfg: Dictionary = CAM_PRESETS[preset_id]
	var target_dist := float(cfg.get("dist", 3.0))
	var target_look_y := float(cfg.get("look_y", 1.0))
	var target_yaw := float(cfg.get("angle", 0.0))
	var target_height := float(cfg.get("height", target_look_y + 0.12))
	var target_pitch := atan2(target_height - target_look_y, maxf(0.4, target_dist))
	var target_fov := float(cfg.get("fov", 28.0))

	if cfg.get("type", "fixed") == "mobile":
		var u := clampf((_cur_time - 13.77) / maxf(0.5, _duration - 13.77), 0.0, 1.0)
		target_dist = lerpf(float(cfg["dist_start"]), float(cfg["dist_end"]), u)
		target_look_y = lerpf(float(cfg["look_y_start"]), float(cfg["look_y_end"]), u)
		target_yaw = lerpf(float(cfg["angle_start"]), float(cfg["angle_end"]), u)
		target_pitch = 0.06

	if immediate:
		_cam_dist = target_dist
		_cam_look_y = target_look_y
		_cam_yaw = target_yaw
		_cam_pitch = target_pitch
		_cam_fov = target_fov
	else:
		_cam_dist = lerpf(_cam_dist, target_dist, 0.18)
		_cam_look_y = lerpf(_cam_look_y, target_look_y, 0.18)
		_cam_yaw = lerp_angle(_cam_yaw, target_yaw, 0.18)
		_cam_pitch = lerpf(_cam_pitch, target_pitch, 0.18)
		_cam_fov = lerpf(_cam_fov, target_fov, 0.18)

func _update_camera_transform(_delta: float) -> void:
	if _cam == null:
		return
	if _active_placed_cam_idx >= 0 and _active_placed_cam_idx < _placed_cameras.size():
		var pc: Dictionary = _placed_cameras[_active_placed_cam_idx]
		var target_pt: Vector3 = Vector3(_avatar_pos_x, _cam_look_y, _avatar_pos_z) if _cam_follow_avatar else pc["target"]
		_cam.fov = float(pc.get("fov", _cam_fov))
		_cam.look_at_from_position(pc["pos"], target_pt, Vector3.UP)
		StageSetBuilder.update_floor_transparency(_stage_rig, (pc["pos"] as Vector3).y)
		return
	if _mode == "choreo" and _follow_timeline_cam:
		_apply_camera_preset(_cam_preset, _cli_forced_time >= 0.0 and not _is_playing)
	var focus_x := _avatar_pos_x if _cam_follow_avatar else 0.0
	var focus_z := _avatar_pos_z if _cam_follow_avatar else 0.0
	var target := Vector3(focus_x, _cam_look_y, focus_z)
	var horiz := _cam_dist * cos(_cam_pitch)
	var pos := Vector3(
		focus_x + horiz * sin(_cam_yaw),
		_cam_look_y + _cam_dist * sin(_cam_pitch),
		focus_z + horiz * cos(_cam_yaw)
	)
	_cam.fov = _cam_fov
	_cam.look_at_from_position(pos, target, Vector3.UP)
	StageSetBuilder.update_floor_transparency(_stage_rig, pos.y)

# =========================================================================
# 3. DONNÉES API .143:8090 & TIMELINE
# =========================================================================
func _on_models_loaded(models: Array) -> void:
	_avatar_select.clear()
	var sel_idx := 0
	for i in range(models.size()):
		var fn := String(models[i])
		_avatar_select.add_item(fn, i)
		if fn == _current_avatar_file:
			sel_idx = i
	if models.size() > 0:
		_avatar_select.select(sel_idx)

func _on_vrm_bytes_loaded(filename: String, bytes: PackedByteArray) -> void:
	_vrm_bytes_cache[filename] = bytes
	var target_ids: Array = _pending_vrm_targets.get(filename, [])
	_pending_vrm_targets.erase(filename)
	if target_ids.is_empty() and _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		target_ids = [_actors[_active_actor_idx]["id"]]
	for aid in target_ids:
		_mount_vrm_bytes_on_actor(int(aid), filename, bytes)

func _request_vrm_for_actor(actor_id: int, filename: String) -> void:
	if filename == "":
		return
	if _vrm_bytes_cache.has(filename):
		_mount_vrm_bytes_on_actor(actor_id, filename, _vrm_bytes_cache[filename])
		return
	if not _pending_vrm_targets.has(filename):
		_pending_vrm_targets[filename] = []
	var arr: Array = _pending_vrm_targets[filename]
	if not arr.has(actor_id):
		arr.append(actor_id)
	_api.fetch_vrm(filename)

func _mount_vrm_bytes_on_actor(actor_id: int, filename: String, bytes: PackedByteArray) -> void:
	var a_idx := _find_actor_index_by_id(actor_id)
	if a_idx < 0:
		return
	var act: Dictionary = _actors[a_idx]
	_spring_solver.reset_actor(_id_str(act.get("id", actor_id)))
	var slot: Node3D = act["slot"]
	for c in slot.get_children():
		c.queue_free()
	var loaded := VrmRuntimeLoader.load_from_bytes(bytes, filename)
	if loaded == null:
		_show_toast("Erreur chargement avatar : " + filename)
		return
	act["handle"] = loaded
	act["avatar_file"] = filename
	slot.add_child(loaded.root)
	loaded.set_height_scale(float(act["height"]))
	loaded.set_head_scale(float(act["head"]))
	loaded.set_hair_tint(act["hair_color"], float(act["hair_brightness"]))
	loaded.set_outfit_tint(act["outfit_color"], float(act["outfit_brightness"]))
	if a_idx == _active_actor_idx:
		_avatar = loaded
		_current_avatar_file = filename
		if _anatomy_panel != null:
			_anatomy_panel.refresh_for_actor(_id_str(act.get("id", "1")), _avatar)
	_rebuild_actors_ui()
	_show_toast("%s chargé : %s" % [String(act["name"]), filename])

func _on_sequence_loaded(seq: Dictionary) -> void:
	_sequence = seq
	_duration = maxf(2.0, float(seq.get("duration", 20.04)))
	if _slider_scrub != null:
		_slider_scrub.max_value = _duration
	_render_timeline_blocks()
	if _cli_forced_time >= 0.0:
		_evaluate_timeline_at(_cli_forced_time)

func _render_timeline_blocks() -> void:
	_fill_track(_track_motions_box, _sequence.get("motions", []), Color(0.08, 0.42, 0.56), "file")
	_fill_track(_track_cameras_box, _sequence.get("cameras", []), Color(0.32, 0.24, 0.62), "name")
	_fill_track(_track_expressions_box, _sequence.get("expressions", []), Color(0.55, 0.22, 0.42), "name")

func _fill_track(box: HBoxContainer, blocks: Array, col: Color, label_key: String) -> void:
	if box == null:
		return
	for c in box.get_children():
		c.queue_free()
	for blk in blocks:
		if not (blk is Dictionary):
			continue
		var s_t := float(blk.get("start", 0.0))
		var e_t := float(blk.get("end", _duration))
		var span := maxf(0.2, e_t - s_t)
		var btn := Button.new()
		btn.text = String(blk.get(label_key, blk.get("preset", "Clip"))).get_basename()
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.size_flags_stretch_ratio = span
		var sb := _make_panel_style(col, col.lightened(0.45), 5, 1)
		sb.content_margin_left = 6; sb.content_margin_right = 6; sb.content_margin_top = 2; sb.content_margin_bottom = 2
		btn.add_theme_stylebox_override("normal", sb)
		btn.add_theme_font_size_override("font_size", 11)
		btn.pressed.connect(func() -> void:
			_cur_time = s_t
			_follow_timeline_cam = true
			_evaluate_timeline_at(s_t)
			if _is_playing and _audio_enabled and _audio_player.stream != null:
				_audio_player.play(s_t)
		)
		box.add_child(btn)

func _evaluate_timeline_at(t: float) -> void:
	for m in _sequence.get("motions", []):
		if m is Dictionary and t >= float(m.get("start", 0.0)) and t <= float(m.get("end", _duration)):
			var fn := String(m.get("file", ""))
			if fn.to_lower().contains("cyber"):
				_animator.active_pose = "cyberGroove"
			elif fn.to_lower().contains("idol"):
				_animator.active_pose = "idolPose"
			else:
				_animator.active_pose = "aeysaSinging"
			break

	for c in _sequence.get("cameras", []):
		if c is Dictionary and t >= float(c.get("start", 0.0)) and t <= float(c.get("end", _duration)):
			_cam_preset = String(c.get("preset", "shot1_34"))
			break

	for e in _sequence.get("expressions", []):
		if e is Dictionary and t >= float(e.get("start", 0.0)) and t <= float(e.get("end", _duration)):
			_exp_preset = String(e.get("preset", "diva"))
			break

func _set_studio_mode(next_mode: String) -> void:
	_mode = "choreo" if next_mode == "choreo" else "cas"
	_cas_panel.visible = _hud_visible and (_mode == "cas")
	_choreo_panel.visible = _hud_visible and (_mode == "choreo")
	_timeline_drawer.visible = _hud_visible and (_mode == "choreo")
	_btn_mode_cas.modulate = Color(1.0, 1.0, 1.0) if _mode == "cas" else Color(0.75, 0.80, 0.88)
	_btn_mode_choreo.modulate = Color(1.0, 1.0, 1.0) if _mode == "choreo" else Color(0.75, 0.80, 0.88)
	if _mode == "cas" and _is_playing:
		_set_playing(false)

func _unhandled_input(ev: InputEvent) -> void:
	if ev is InputEventKey and ev.pressed and not ev.echo:
		var ke := ev as InputEventKey
		if ke.keycode == KEY_H:
			_set_hud_visible(not _hud_visible)
		elif ke.keycode == KEY_ESCAPE and not _hud_visible:
			_set_hud_visible(true)

func _set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	if _top_bar != null:
		_top_bar.visible = vis
	if _cas_panel != null:
		_cas_panel.visible = vis and (_mode == "cas")
	if _choreo_panel != null:
		_choreo_panel.visible = vis and (_mode == "choreo")
	if _timeline_drawer != null:
		_timeline_drawer.visible = vis and (_mode == "choreo")
	_show_toast("HUD affiché" if vis else "Mode cinéma (H ou Échap pour réafficher le HUD)")

func _apply_avatar_tints() -> void:
	var hb := _slider_hair_bright.value if _slider_hair_bright != null else 1.0
	var ob := _slider_outfit_bright.value if _slider_outfit_bright != null else 1.0
	if _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		var act: Dictionary = _actors[_active_actor_idx]
		act["hair_color"] = _picker_hair.color
		act["outfit_color"] = _picker_outfit.color
		act["hair_brightness"] = hb
		act["outfit_brightness"] = ob
		if _slider_height != null: act["height"] = _slider_height.value
		if _slider_head != null: act["head"] = _slider_head.value
	if _avatar == null:
		return
	_avatar.set_hair_tint(_picker_hair.color, hb)
	_avatar.set_outfit_tint(_picker_outfit.color, ob)

func _cycle_next_pose() -> void:
	var cur_idx := 0
	for i in range(POSE_LIST.size()):
		if POSE_LIST[i]["id"] == _animator.active_pose:
			cur_idx = i
			break
	var next_idx := (cur_idx + 1) % POSE_LIST.size()
	_animator.active_pose = POSE_LIST[next_idx]["id"]
	_show_toast("Auto Pose : " + POSE_LIST[next_idx]["label"])

func _select_stage_by_id(stage_id: String) -> void:
	_current_stage = stage_id
	if _stage_select != null:
		for i in range(STAGE_LIST.size()):
			if STAGE_LIST[i]["id"] == stage_id:
				_stage_select.select(i)
				break
	_rebuild_stage(stage_id)

func _select_avatar_by_name(filename: String) -> void:
	if filename == "":
		return
	_current_avatar_file = filename
	if _avatar_select != null:
		_syncing_actor_ui = true
		for i in range(_avatar_select.item_count):
			if _avatar_select.get_item_text(i) == filename:
				_avatar_select.select(i)
				break
		_syncing_actor_ui = false
	if _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		_actors[_active_actor_idx]["avatar_file"] = filename
		_request_vrm_for_actor(int(_actors[_active_actor_idx]["id"]), filename)
	else:
		_api.fetch_vrm(filename)

func _apply_scene_profile(idx: int) -> void:
	var prof: Dictionary = SCENE_PROFILES[idx % SCENE_PROFILES.size()]
	_select_stage_by_id(String(prof["stage"]))
	_animator.active_pose = String(prof["pose"])
	_exp_preset = String(prof["exp"])
	_follow_timeline_cam = false
	_apply_camera_preset(String(prof["cam"]), true)
	var target_avatar := String(prof["avatar"])
	if target_avatar != _current_avatar_file:
		_select_avatar_by_name(target_avatar)
	_show_toast("Profil appliqué : " + String(prof["label"]))

func _save_studio_preset() -> void:
	var saved_cams: Array = []
	for pc in _placed_cameras:
		var p: Vector3 = pc["pos"]
		var tg: Vector3 = pc["target"]
		saved_cams.append({
			"name": pc["name"],
			"pos": [p.x, p.y, p.z],
			"target": [tg.x, tg.y, tg.z],
			"fov": float(pc["fov"]),
			"yaw": float(pc["yaw"]),
			"pitch": float(pc["pitch"]),
			"dist": float(pc["dist"]),
			"look_y": float(pc["look_y"]),
		})
	var saved_actors: Array = []
	for act in _actors:
		var an: GroundedIKAnimator = act["animator"]
		saved_actors.append({
			"name": String(act["name"]),
			"avatar_file": String(act["avatar_file"]),
			"pose": an.active_pose if an != null else "idle",
			"expression": String(act.get("expression", "neutral")),
			"x": float(act["x"]),
			"z": float(act["z"]),
			"yaw_deg": float(act["yaw_deg"]),
			"height": float(act["height"]),
			"head": float(act["head"]),
			"hair_color": (act["hair_color"] as Color).to_html(true),
			"outfit_color": (act["outfit_color"] as Color).to_html(true),
			"hair_brightness": float(act["hair_brightness"]),
			"outfit_brightness": float(act["outfit_brightness"]),
		})
	var saved_props: Array = []
	for pr in _placed_props:
		saved_props.append({
			"name": String(pr["name"]),
			"source": String(pr["source"]),
			"x": float(pr["x"]),
			"y": float(pr["y"]),
			"z": float(pr["z"]),
			"yaw_deg": float(pr["yaw_deg"]),
			"scale": float(pr["scale"]),
		})
	var data := {
		"avatar": _current_avatar_file,
		"stage": _current_stage,
		"pose": _animator.active_pose,
		"exp": _exp_preset,
		"height": _slider_height.value,
		"head": _slider_head.value,
		"hair_color": _picker_hair.color.to_html(true),
		"outfit_color": _picker_outfit.color.to_html(true),
		"hair_brightness": _slider_hair_bright.value,
		"outfit_brightness": _slider_outfit_bright.value,
		"auto_rotate": _auto_rotate,
		"auto_cam": _auto_cam,
		"auto_pose": _auto_pose,
		"avatar_pos_x": _avatar_pos_x,
		"avatar_pos_z": _avatar_pos_z,
		"avatar_yaw_deg": _avatar_yaw_deg,
		"cam_follow_avatar": _cam_follow_avatar,
		"cam_yaw": _cam_yaw,
		"cam_pitch": _cam_pitch,
		"cam_dist": _cam_dist,
		"cam_look_y": _cam_look_y,
		"cam_fov": _cam_fov,
		"placed_cameras": saved_cams,
		"actors": saved_actors,
		"props": saved_props,
	}
	var f := FileAccess.open(PRESET_SAVE_PATH, FileAccess.WRITE)
	if f == null:
		_show_toast("Erreur écriture preset")
		return
	f.store_string(JSON.stringify(data, "  "))
	f.close()
	_show_toast("Preset sauvé (%d acteurs, %d props, %d cams)" % [saved_actors.size(), saved_props.size(), saved_cams.size()])

func _load_studio_preset() -> void:
	if not FileAccess.file_exists(PRESET_SAVE_PATH):
		_show_toast("Aucun preset sauvegardé")
		return
	var f := FileAccess.open(PRESET_SAVE_PATH, FileAccess.READ)
	if f == null:
		return
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	if not (parsed is Dictionary):
		_show_toast("Preset invalide")
		return
	if parsed.has("stage"):
		_select_stage_by_id(String(parsed["stage"]))
	if parsed.has("pose"):
		_animator.active_pose = String(parsed["pose"])
	if parsed.has("exp"):
		_exp_preset = String(parsed["exp"])
	if parsed.has("height"):
		_slider_height.value = float(parsed["height"])
	if parsed.has("head"):
		_slider_head.value = float(parsed["head"])
	if parsed.has("hair_color"):
		_picker_hair.color = Color.html(String(parsed["hair_color"]))
	if parsed.has("outfit_color"):
		_picker_outfit.color = Color.html(String(parsed["outfit_color"]))
	if parsed.has("hair_brightness"):
		_slider_hair_bright.value = float(parsed["hair_brightness"])
	if parsed.has("outfit_brightness"):
		_slider_outfit_bright.value = float(parsed["outfit_brightness"])
	_apply_avatar_tints()
	if parsed.has("auto_rotate"):
		_chk_auto_rotate.button_pressed = bool(parsed["auto_rotate"])
	if parsed.has("auto_cam"):
		_chk_auto_cam.button_pressed = bool(parsed["auto_cam"])
	if parsed.has("auto_pose"):
		_chk_auto_pose.button_pressed = bool(parsed["auto_pose"])
	if parsed.has("cam_follow_avatar") and _chk_cam_follow_avatar != null:
		_chk_cam_follow_avatar.button_pressed = bool(parsed["cam_follow_avatar"])
	_set_avatar_stage_transform(
		float(parsed.get("avatar_pos_x", 0.0)),
		float(parsed.get("avatar_pos_z", 0.0)),
		float(parsed.get("avatar_yaw_deg", 0.0))
	)
	if parsed.has("cam_yaw"):
		_follow_timeline_cam = false
		_cam_yaw = float(parsed["cam_yaw"])
		_cam_pitch = float(parsed.get("cam_pitch", _cam_pitch))
		_cam_dist = float(parsed.get("cam_dist", _cam_dist))
		_cam_look_y = float(parsed.get("cam_look_y", _cam_look_y))
		_cam_fov = float(parsed.get("cam_fov", _cam_fov))
	if parsed.has("placed_cameras") and parsed["placed_cameras"] is Array:
		_clear_placed_cameras()
		for item in parsed["placed_cameras"]:
			if item is Dictionary and item.has("pos") and item.has("target"):
				var pa: Array = item["pos"]
				var ta: Array = item["target"]
				if pa.size() == 3 and ta.size() == 3:
					_add_placed_camera_entry(
						String(item.get("name", "CAM")),
						Vector3(float(pa[0]), float(pa[1]), float(pa[2])),
						Vector3(float(ta[0]), float(ta[1]), float(ta[2])),
						float(item.get("fov", 28.0)),
						float(item.get("yaw", 0.0)),
						float(item.get("pitch", 0.0)),
						float(item.get("dist", 3.2)),
						float(item.get("look_y", 1.0))
					)
	if parsed.has("actors") and parsed["actors"] is Array and (parsed["actors"] as Array).size() > 0:
		_clear_extra_actors()
		var raw_actors: Array = parsed["actors"]
		for ai in range(raw_actors.size()):
			var ra = raw_actors[ai]
			if not (ra is Dictionary):
				continue
			if ai == 0:
				_select_active_actor(0)
				_set_avatar_stage_transform(float(ra.get("x", 0.0)), float(ra.get("z", 0.0)), float(ra.get("yaw_deg", 0.0)))
				_animator.active_pose = String(ra.get("pose", _animator.active_pose))
				_exp_preset = String(ra.get("expression", _exp_preset))
				_actors[0]["expression"] = _exp_preset
				var av0 := String(ra.get("avatar_file", _current_avatar_file))
				if av0 != "":
					_select_avatar_by_name(av0)
			else:
				_add_actor(
					String(ra.get("avatar_file", _current_avatar_file)),
					float(ra.get("x", 1.1)),
					float(ra.get("z", 0.0)),
					float(ra.get("yaw_deg", 0.0)),
					String(ra.get("pose", "idle")),
					String(ra.get("expression", "neutral")),
					String(ra.get("name", ""))
				)
		_select_active_actor(0)
	elif parsed.has("avatar") and String(parsed["avatar"]) != _current_avatar_file:
		_select_avatar_by_name(String(parsed["avatar"]))
	if parsed.has("props") and parsed["props"] is Array:
		_clear_stage_props()
		for rp in parsed["props"]:
			if rp is Dictionary and rp.has("source"):
				_spawn_stage_prop(
					String(rp["source"]),
					String(rp.get("name", "")),
					float(rp.get("x", 0.0)),
					float(rp.get("y", 0.0)),
					float(rp.get("z", 0.0)),
					float(rp.get("yaw_deg", 0.0)),
					float(rp.get("scale", 1.0))
				)
	_show_toast("Preset Studio chargé")

func _reset_studio_preset() -> void:
	_slider_height.value = 1.0
	_slider_head.value = 1.0
	_picker_hair.color = Color.WHITE
	_picker_outfit.color = Color.WHITE
	_slider_hair_bright.value = 1.0
	_slider_outfit_bright.value = 1.0
	_chk_auto_rotate.button_pressed = false
	_chk_auto_cam.button_pressed = false
	_chk_auto_pose.button_pressed = false
	_set_avatar_stage_transform(0.0, 0.0, 0.0)
	_active_placed_cam_idx = -1
	_update_placed_camera_markers_visibility()
	_apply_avatar_tints()
	_apply_camera_preset("shot1_34", true)
	_show_toast("Studio réinitialisé")

# =========================================================================
# 4. DÉPLACEMENT AVATAR PLATEAU & CAMÉRAS 3D POSABLES
# =========================================================================
func _set_avatar_stage_transform(px: float, pz: float, yaw_deg: float) -> void:
	_avatar_pos_x = clampf(px, -4.0, 4.0)
	_avatar_pos_z = clampf(pz, -2.2, 3.6)
	_avatar_yaw_deg = wrapf(yaw_deg, -180.0, 180.0)
	if _avatar_slot != null:
		_avatar_slot.position = Vector3(_avatar_pos_x, 0.0, _avatar_pos_z)
		_avatar_slot.rotation_degrees.y = _avatar_yaw_deg
	if _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		_actors[_active_actor_idx]["x"] = _avatar_pos_x
		_actors[_active_actor_idx]["z"] = _avatar_pos_z
		_actors[_active_actor_idx]["yaw_deg"] = _avatar_yaw_deg
	_syncing_pos_sliders = true
	if _slider_pos_x != null: _slider_pos_x.value = _avatar_pos_x
	if _slider_pos_z != null: _slider_pos_z.value = _avatar_pos_z
	if _slider_avatar_yaw != null: _slider_avatar_yaw.value = _avatar_yaw_deg
	if _val_pos_lbl != null:
		_val_pos_lbl.text = "Pos X: %.2fm | Z: %.2fm | Angle: %d°" % [_avatar_pos_x, _avatar_pos_z, int(round(_avatar_yaw_deg))]
	_syncing_pos_sliders = false

func _process_avatar_walk_input(delta: float) -> void:
	if _cam == null:
		return
	var ix := 0.0
	var iz := 0.0
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_Z) or Input.is_key_pressed(KEY_UP):
		iz -= 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		iz += 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_Q) or Input.is_key_pressed(KEY_LEFT):
		ix -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		ix += 1.0

	if absf(ix) > 0.01 or absf(iz) > 0.01:
		if not _is_walking:
			_is_walking = true
			if _animator.active_pose != "walk":
				_saved_pose_before_walk = _animator.active_pose
			_animator.active_pose = "walk"
		# Direction relative à la caméra actuelle sur le plan XZ
		var cam_fwd := -_cam.global_transform.basis.z
		cam_fwd.y = 0.0
		cam_fwd = cam_fwd.normalized() if cam_fwd.length_squared() > 1e-4 else Vector3(0, 0, -1)
		var cam_right := _cam.global_transform.basis.x
		cam_right.y = 0.0
		cam_right = cam_right.normalized() if cam_right.length_squared() > 1e-4 else Vector3(1, 0, 0)
		var move_dir := (cam_right * ix - cam_fwd * iz).normalized()
		var speed := 1.65
		var target_yaw := rad_to_deg(atan2(move_dir.x, move_dir.z))
		var cur_yaw_rad := deg_to_rad(_avatar_yaw_deg)
		var next_yaw_deg := rad_to_deg(lerp_angle(cur_yaw_rad, deg_to_rad(target_yaw), clampf(delta * 10.0, 0.0, 1.0)))
		_set_avatar_stage_transform(
			_avatar_pos_x + move_dir.x * speed * delta,
			_avatar_pos_z + move_dir.z * speed * delta,
			next_yaw_deg
		)
	elif _is_walking:
		_is_walking = false
		_animator.active_pose = _saved_pose_before_walk

func _place_stage_camera_here() -> void:
	if _cam == null:
		return
	_cam_counter += 1
	var cam_name := "CAM %d" % _cam_counter
	var pos := _cam.global_position
	var fwd := -_cam.global_transform.basis.z
	var target := pos + fwd * maxf(1.5, _cam_dist)
	_add_placed_camera_entry(cam_name, pos, target, _cam.fov, _cam_yaw, _cam_pitch, _cam_dist, _cam_look_y)
	_show_toast("Caméra posée sur le plateau : " + cam_name)

func _add_placed_camera_entry(cam_name: String, pos: Vector3, target: Vector3, fov: float, yaw: float, pitch: float, dist: float, look_y: float) -> void:
	var marker := _build_stage_camera_marker(cam_name, pos, target)
	_cam_markers_root.add_child(marker)
	_placed_cameras.append({
		"name": cam_name,
		"pos": pos,
		"target": target,
		"fov": fov,
		"yaw": yaw,
		"pitch": pitch,
		"dist": dist,
		"look_y": look_y,
		"node": marker,
	})
	_rebuild_placed_cameras_ui()
	_update_placed_camera_markers_visibility()

func _build_stage_camera_marker(cam_name: String, pos: Vector3, target: Vector3) -> Node3D:
	var root := Node3D.new()
	root.name = "Marker_" + cam_name.replace(" ", "_")

	var body_mat := StandardMaterial3D.new()
	body_mat.albedo_color = Color(0.10, 0.12, 0.16)
	body_mat.roughness = 0.35; body_mat.metallic = 0.72

	var lens_mat := StandardMaterial3D.new()
	lens_mat.albedo_color = Color(0.14, 0.72, 0.96)
	lens_mat.roughness = 0.12; lens_mat.metallic = 0.85
	lens_mat.emission_enabled = true
	lens_mat.emission = Color(0.10, 0.76, 1.0)
	lens_mat.emission_energy_multiplier = 1.6

	var rec_mat := StandardMaterial3D.new()
	rec_mat.albedo_color = Color(1.0, 0.16, 0.22)
	rec_mat.emission_enabled = true
	rec_mat.emission = Color(1.0, 0.12, 0.18)
	rec_mat.emission_energy_multiplier = 2.8

	# Boîtier cinéma orienté vers la cible (-Z local = avant)
	var head := Node3D.new()
	head.name = "CamHead"
	root.add_child(head)

	var body := MeshInstance3D.new()
	var bx := BoxMesh.new(); bx.size = Vector3(0.22, 0.16, 0.30)
	body.mesh = bx; body.material_override = body_mat
	head.add_child(body)

	var lens := MeshInstance3D.new()
	var lc := CylinderMesh.new(); lc.top_radius = 0.055; lc.bottom_radius = 0.072; lc.height = 0.14
	lens.mesh = lc; lens.rotation_degrees.x = 90.0; lens.position = Vector3(0, 0, -0.20)
	lens.material_override = lens_mat
	head.add_child(lens)

	var rec := MeshInstance3D.new()
	var rs := SphereMesh.new(); rs.radius = 0.024; rs.height = 0.048
	rec.mesh = rs; rec.position = Vector3(0.08, 0.095, -0.10)
	rec.material_override = rec_mat
	head.add_child(rec)

	# Frustum (pyramide de visée légère) devant l'objectif
	var im := ImmediateMesh.new()
	var fmat := StandardMaterial3D.new()
	fmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	fmat.albedo_color = Color(0.22, 0.92, 1.0, 0.85)
	fmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	im.surface_begin(Mesh.PRIMITIVE_LINES, fmat)
	var zf := -1.15
	var hw := 0.52
	var hh := 0.30
	var c0 := Vector3(-hw, -hh, zf)
	var c1 := Vector3(hw, -hh, zf)
	var c2 := Vector3(hw, hh, zf)
	var c3 := Vector3(-hw, hh, zf)
	for pt in [c0, c1, c2, c3]:
		im.surface_add_vertex(Vector3(0, 0, -0.24))
		im.surface_add_vertex(pt)
	for edge in [[c0, c1], [c1, c2], [c2, c3], [c3, c0]]:
		im.surface_add_vertex(edge[0])
		im.surface_add_vertex(edge[1])
	im.surface_end()
	var frustum_mi := MeshInstance3D.new()
	frustum_mi.mesh = im
	head.add_child(frustum_mi)

	# Étiquette 3D au-dessus de la caméra
	var lbl := Label3D.new()
	lbl.text = cam_name
	lbl.position = Vector3(0, 0.24, 0)
	lbl.pixel_size = 0.004
	lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	lbl.modulate = Color(0.42, 0.96, 1.0)
	head.add_child(lbl)

	# Trépied vertical jusqu'au sol (y = 0)
	if pos.y > 0.12:
		var tripod := MeshInstance3D.new()
		var tc := CylinderMesh.new(); tc.top_radius = 0.018; tc.bottom_radius = 0.032; tc.height = pos.y
		tripod.mesh = tc
		tripod.position = Vector3(pos.x, pos.y * 0.5, pos.z)
		tripod.material_override = body_mat
		root.add_child(tripod)

	head.look_at_from_position(pos, target, Vector3.UP)
	return root

func _rebuild_placed_cameras_ui() -> void:
	if _placed_cams_box == null:
		return
	for c in _placed_cams_box.get_children():
		c.queue_free()
	if _placed_cameras.is_empty():
		var empty_lbl := Label.new()
		empty_lbl.text = "Aucune caméra posée."
		empty_lbl.add_theme_font_size_override("font_size", 11)
		empty_lbl.modulate = Color(0.65, 0.72, 0.82)
		_placed_cams_box.add_child(empty_lbl)
		return
	for i in range(_placed_cameras.size()):
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 4)
		_placed_cams_box.add_child(row)
		var idx := i
		var b_view := _make_btn("🎥 " + String(_placed_cameras[i]["name"]), i == _active_placed_cam_idx)
		b_view.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b_view.pressed.connect(func() -> void:
			_active_placed_cam_idx = idx
			_follow_timeline_cam = false
			_update_placed_camera_markers_visibility()
			_rebuild_placed_cameras_ui()
			_show_toast("Vue active : " + String(_placed_cameras[idx]["name"]))
		)
		row.add_child(b_view)
		var b_del := _make_btn("✖", false)
		b_del.pressed.connect(func() -> void: _remove_placed_camera(idx))
		row.add_child(b_del)

func _remove_placed_camera(idx: int) -> void:
	if idx < 0 or idx >= _placed_cameras.size():
		return
	var node: Node3D = _placed_cameras[idx].get("node")
	if is_instance_valid(node):
		node.queue_free()
	_placed_cameras.remove_at(idx)
	if _active_placed_cam_idx == idx:
		_active_placed_cam_idx = -1
	elif _active_placed_cam_idx > idx:
		_active_placed_cam_idx -= 1
	_rebuild_placed_cameras_ui()
	_update_placed_camera_markers_visibility()

func _clear_placed_cameras() -> void:
	for pc in _placed_cameras:
		var node: Node3D = pc.get("node")
		if is_instance_valid(node):
			node.queue_free()
	_placed_cameras.clear()
	_active_placed_cam_idx = -1
	_rebuild_placed_cameras_ui()

func _update_placed_camera_markers_visibility() -> void:
	for i in range(_placed_cameras.size()):
		var node: Node3D = _placed_cameras[i].get("node")
		if is_instance_valid(node):
			# Cacher le boîtier de la caméra dans laquelle on regarde actuellement
			node.visible = _show_stage_cams and (i != _active_placed_cam_idx)

# =========================================================================
# 4b. MULTI-ACTEURS VRM & PROPS 3D (.GLB / NATIFS)
# =========================================================================
func _init_primary_actor() -> void:
	_actors.clear()
	_actor_counter = 1
	_actors.append({
		"id": _actor_counter,
		"name": "Acteur 1",
		"avatar_file": _current_avatar_file,
		"slot": _avatar_slot,
		"handle": null,
		"animator": _animator,
		"expression": _exp_preset,
		"x": 0.0,
		"z": 0.0,
		"yaw_deg": 0.0,
		"height": 1.0,
		"head": 1.0,
		"hair_color": Color.WHITE,
		"outfit_color": Color.WHITE,
		"hair_brightness": 1.0,
		"outfit_brightness": 1.0,
	})
	_active_actor_idx = 0

func _find_actor_index_by_id(actor_id: int) -> int:
	for i in range(_actors.size()):
		if int(_actors[i]["id"]) == actor_id:
			return i
	return -1

func _add_actor(filename: String, px: float = 1.15, pz: float = 0.0, yaw_deg: float = 0.0, pose_id: String = "idle", exp_id: String = "neutral", custom_name: String = "") -> int:
	_actor_counter += 1
	var aname := custom_name.strip_edges()
	if aname == "":
		aname = "Acteur %d" % _actor_counter
	var slot := Node3D.new()
	slot.name = "ActorSlot_%d" % _actor_counter
	slot.position = Vector3(clampf(px, -4.0, 4.0), 0.0, clampf(pz, -2.2, 3.6))
	slot.rotation_degrees.y = wrapf(yaw_deg, -180.0, 180.0)
	_actors_root.add_child(slot)

	var anim := GroundedIKAnimator.new()
	anim.active_pose = pose_id
	anim.custom_poses = _custom_poses
	var target_file := filename if filename != "" else _current_avatar_file
	var entry := {
		"id": _actor_counter,
		"name": aname,
		"avatar_file": target_file,
		"slot": slot,
		"handle": null,
		"animator": anim,
		"expression": exp_id,
		"x": slot.position.x,
		"z": slot.position.z,
		"yaw_deg": slot.rotation_degrees.y,
		"height": 1.0,
		"head": 1.0,
		"hair_color": Color.WHITE,
		"outfit_color": Color.WHITE,
		"hair_brightness": 1.0,
		"outfit_brightness": 1.0,
	}
	_actors.append(entry)
	var new_idx := _actors.size() - 1
	_select_active_actor(new_idx)
	_request_vrm_for_actor(_actor_counter, target_file)
	_rebuild_actors_ui()
	return new_idx

func _select_active_actor(idx: int) -> void:
	if idx < 0 or idx >= _actors.size():
		return
	# Sauver l'expression courante sur l'ancien acteur actif
	if _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		_actors[_active_actor_idx]["expression"] = _exp_preset
	_active_actor_idx = idx
	var act: Dictionary = _actors[idx]
	_avatar_slot = act["slot"]
	_avatar = act.get("handle")
	_animator = act["animator"]
	_current_avatar_file = String(act["avatar_file"])
	_exp_preset = String(act.get("expression", "neutral"))
	_is_walking = false

	_syncing_actor_ui = true
	if _avatar_select != null:
		for i in range(_avatar_select.item_count):
			if _avatar_select.get_item_text(i) == _current_avatar_file:
				_avatar_select.select(i)
				break
	if _slider_height != null: _slider_height.value = float(act["height"])
	if _slider_head != null: _slider_head.value = float(act["head"])
	if _picker_hair != null: _picker_hair.color = act["hair_color"]
	if _picker_outfit != null: _picker_outfit.color = act["outfit_color"]
	if _slider_hair_bright != null: _slider_hair_bright.value = float(act["hair_brightness"])
	if _slider_outfit_bright != null: _slider_outfit_bright.value = float(act["outfit_brightness"])
	_syncing_actor_ui = false

	_set_avatar_stage_transform(float(act["x"]), float(act["z"]), float(act["yaw_deg"]))
	if _anatomy_panel != null:
		_anatomy_panel.refresh_for_actor(_id_str(act.get("id", "1")), _avatar)
	_rebuild_actors_ui()

func _remove_actor(idx: int) -> bool:
	if _actors.size() <= 1 or idx < 0 or idx >= _actors.size():
		return false
	var slot: Node3D = _actors[idx].get("slot")
	if is_instance_valid(slot):
		slot.queue_free()
	_actors.remove_at(idx)
	var next_idx := clampi(_active_actor_idx if idx > _active_actor_idx else _active_actor_idx - 1, 0, _actors.size() - 1)
	_active_actor_idx = -1
	_select_active_actor(next_idx)
	return true

func _clear_extra_actors() -> void:
	while _actors.size() > 1:
		_remove_actor(_actors.size() - 1)
	_select_active_actor(0)

func _rebuild_actors_ui() -> void:
	if _actors_box == null:
		return
	for c in _actors_box.get_children():
		c.queue_free()
	for i in range(_actors.size()):
		var act: Dictionary = _actors[i]
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 4)
		_actors_box.add_child(row)
		var idx := i
		var short_av := String(act["avatar_file"]).get_basename()
		var b_sel := _make_btn("👤 %s (%s)" % [String(act["name"]), short_av], i == _active_actor_idx)
		b_sel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b_sel.pressed.connect(func() -> void:
			_select_active_actor(idx)
			_show_toast("Acteur actif : " + String(_actors[idx]["name"]))
		)
		row.add_child(b_sel)
		if _actors.size() > 1:
			var b_del := _make_btn("✖", false)
			b_del.pressed.connect(func() -> void: _remove_actor(idx))
			row.add_child(b_del)

func _spawn_stage_prop(source: String, prop_name: String = "", px: float = 1.0, py: float = 0.0, pz: float = 0.0, yaw_deg: float = 0.0, sc: float = 1.0) -> int:
	var node := PropRuntimeLoader.load_prop(source, prop_name)
	if node == null:
		_show_toast("Prop introuvable : " + source)
		return -1
	_prop_counter += 1
	var pname := prop_name.strip_edges()
	if pname == "":
		pname = "Prop %d" % _prop_counter
	_props_root.add_child(node)
	var entry := {
		"id": _prop_counter,
		"name": pname,
		"source": source,
		"node": node,
		"x": clampf(px, -4.5, 4.5),
		"y": clampf(py, 0.0, 3.0),
		"z": clampf(pz, -3.2, 4.0),
		"yaw_deg": wrapf(yaw_deg, -180.0, 180.0),
		"scale": clampf(sc, 0.15, 4.0),
	}
	_placed_props.append(entry)
	var idx := _placed_props.size() - 1
	_transform_stage_prop(idx, entry["x"], entry["y"], entry["z"], entry["yaw_deg"], entry["scale"])
	_select_stage_prop(idx)
	_sync_interaction_slots()
	_show_toast("Prop posé : " + pname)
	return idx

func _transform_stage_prop(idx: int, px: float, py: float, pz: float, yaw_deg: float, sc: float) -> bool:
	if idx < 0 or idx >= _placed_props.size():
		return false
	var pr: Dictionary = _placed_props[idx]
	pr["x"] = clampf(px, -4.5, 4.5)
	pr["y"] = clampf(py, 0.0, 3.0)
	pr["z"] = clampf(pz, -3.2, 4.0)
	pr["yaw_deg"] = wrapf(yaw_deg, -180.0, 180.0)
	pr["scale"] = clampf(sc, 0.15, 4.0)
	var node: Node3D = pr.get("node")
	if is_instance_valid(node):
		node.position = Vector3(pr["x"], pr["y"], pr["z"])
		node.rotation_degrees.y = pr["yaw_deg"]
		var s := float(pr["scale"])
		node.scale = Vector3(s, s, s)
	if idx == _active_prop_idx:
		_sync_prop_sliders_from_active()
	_sync_interaction_slots()
	return true

func _select_stage_prop(idx: int) -> void:
	_active_prop_idx = idx if (idx >= 0 and idx < _placed_props.size()) else -1
	_sync_prop_sliders_from_active()
	_rebuild_props_ui()

func _sync_prop_sliders_from_active() -> void:
	_syncing_prop_sliders = true
	if _active_prop_idx >= 0 and _active_prop_idx < _placed_props.size():
		var pr: Dictionary = _placed_props[_active_prop_idx]
		if _slider_prop_x != null: _slider_prop_x.value = float(pr["x"])
		if _slider_prop_y != null: _slider_prop_y.value = float(pr["y"])
		if _slider_prop_z != null: _slider_prop_z.value = float(pr["z"])
		if _slider_prop_yaw != null: _slider_prop_yaw.value = float(pr["yaw_deg"])
		if _slider_prop_scale != null: _slider_prop_scale.value = float(pr["scale"])
		if _val_prop_lbl != null:
			_val_prop_lbl.text = "%s · X:%.2f Y:%.2f Z:%.2f | %d° | x%.2f" % [
				String(pr["name"]), float(pr["x"]), float(pr["y"]), float(pr["z"]), int(round(float(pr["yaw_deg"]))), float(pr["scale"])
			]
	else:
		if _val_prop_lbl != null:
			_val_prop_lbl.text = "Prop : aucun sélectionné"
	_syncing_prop_sliders = false

func _remove_stage_prop(idx: int) -> bool:
	if idx < 0 or idx >= _placed_props.size():
		return false
	var node: Node3D = _placed_props[idx].get("node")
	if is_instance_valid(node):
		node.queue_free()
	_placed_props.remove_at(idx)
	if _active_prop_idx == idx:
		_active_prop_idx = _placed_props.size() - 1
	elif _active_prop_idx > idx:
		_active_prop_idx -= 1
	_sync_prop_sliders_from_active()
	_rebuild_props_ui()
	_sync_interaction_slots()
	return true

func _clear_stage_props() -> void:
	for pr in _placed_props:
		var node: Node3D = pr.get("node")
		if is_instance_valid(node):
			node.queue_free()
	_placed_props.clear()
	_active_prop_idx = -1
	_sync_prop_sliders_from_active()
	_rebuild_props_ui()
	_sync_interaction_slots()

func _rebuild_props_ui() -> void:
	if _props_box == null:
		return
	for c in _props_box.get_children():
		c.queue_free()
	if _placed_props.is_empty():
		var empty_lbl := Label.new()
		empty_lbl.text = "Aucun prop sur le plateau."
		empty_lbl.add_theme_font_size_override("font_size", 11)
		empty_lbl.modulate = Color(0.65, 0.72, 0.82)
		_props_box.add_child(empty_lbl)
		return
	for i in range(_placed_props.size()):
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 4)
		_props_box.add_child(row)
		var idx := i
		var b_sel := _make_btn("📦 " + String(_placed_props[i]["name"]), i == _active_prop_idx)
		b_sel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b_sel.pressed.connect(func() -> void: _select_stage_prop(idx))
		row.add_child(b_sel)
		var b_del := _make_btn("✖", false)
		b_del.pressed.connect(func() -> void: _remove_stage_prop(idx))
		row.add_child(b_del)

func _reload_custom_poses() -> int:
	_custom_poses = CustomPoseLoader.load_all_poses()
	for act in _actors:
		var an: GroundedIKAnimator = act.get("animator")
		if an != null:
			an.custom_poses = _custom_poses
	if _animator != null:
		_animator.custom_poses = _custom_poses
	if _custom_poses_box != null:
		for c in _custom_poses_box.get_children():
			c.queue_free()
		if _custom_poses.is_empty():
			var empty_lbl := Label.new()
			empty_lbl.text = "Aucune pose dans custom_poses/"
			empty_lbl.add_theme_font_size_override("font_size", 11)
			empty_lbl.modulate = Color(0.65, 0.72, 0.82)
			_custom_poses_box.add_child(empty_lbl)
		else:
			var keys := _custom_poses.keys()
			keys.sort()
			for k in keys:
				var pdef: Dictionary = _custom_poses[k]
				var pid := String(pdef["id"])
				var bp := _make_btn(String(pdef["label"]), false)
				bp.pressed.connect(func() -> void:
					_animator.active_pose = pid
					_show_toast("Pose JSON : " + String(pdef["label"]))
				)
				_custom_poses_box.add_child(bp)
	return _custom_poses.size()

func _sync_lighting_ui() -> void:
	_syncing_light_ui = true
	if _slider_key_energy != null: _slider_key_energy.value = _light_key_energy
	if _slider_amb_energy != null: _slider_amb_energy.value = _light_amb_energy
	if _picker_key_color != null: _picker_key_color.color = _light_key_color
	if _val_light_lbl != null:
		_val_light_lbl.text = "Clé: %.2f | Ambiance: %.2f" % [_light_key_energy, _light_amb_energy]
	_syncing_light_ui = false

func _apply_stage_lighting(key_energy: float, amb_energy: float, key_col: Color, bg_col: Variant = null) -> void:
	_light_key_energy = clampf(key_energy, 0.05, 3.5)
	_light_amb_energy = clampf(amb_energy, 0.02, 2.0)
	_light_key_color = key_col
	if _stage_rig != null and _stage_rig.key_light != null:
		_stage_rig.key_light.light_energy = _light_key_energy
		_stage_rig.key_light.light_color = _light_key_color
	if _world_env != null:
		_world_env.ambient_light_energy = _light_amb_energy
		if bg_col is Color:
			_world_env.background_color = bg_col
	_sync_lighting_ui()

func _sit_actor_on_prop(prop_idx: int, actor_idx: int = -1) -> bool:
	if prop_idx < 0 or prop_idx >= _placed_props.size():
		return false
	var target_a := actor_idx if (actor_idx >= 0 and actor_idx < _actors.size()) else _active_actor_idx
	if target_a < 0 or target_a >= _actors.size():
		return false
	var pr: Dictionary = _placed_props[prop_idx]
	_select_active_actor(target_a)
	var yaw_rad := deg_to_rad(float(pr["yaw_deg"]))
	var fwd_offset := 0.06 * float(pr["scale"])
	var sx := float(pr["x"]) + sin(yaw_rad) * fwd_offset
	var sz := float(pr["z"]) + cos(yaw_rad) * fwd_offset
	_set_avatar_stage_transform(sx, sz, float(pr["yaw_deg"]))
	_animator.active_pose = "sit"
	_show_toast("%s assis sur %s" % [String(_actors[target_a]["name"]), String(pr["name"])])
	return true

func _load_storyboard_from_file(path: String) -> bool:
	if not FileAccess.file_exists(path):
		push_warning("[StudioMain] Storyboard introuvable : " + path)
		return false
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not (parsed is Dictionary):
		push_warning("[StudioMain] Storyboard JSON invalide : " + path)
		return false
	return _load_storyboard_from_dict(parsed)

func _load_storyboard_from_dict(sb: Dictionary) -> bool:
	if sb.has("stage"):
		_select_stage_by_id(String(sb["stage"]))
	if sb.has("hud_visible"):
		_set_hud_visible(bool(sb["hud_visible"]))
	if sb.has("lighting") and sb["lighting"] is Dictionary:
		var lg: Dictionary = sb["lighting"]
		var kc := Color.html(String(lg["key_color"])) if lg.has("key_color") else _light_key_color
		var bg: Variant = Color.html(String(lg["bg_color"])) if lg.has("bg_color") else null
		_apply_stage_lighting(
			float(lg.get("key_energy", _light_key_energy)),
			float(lg.get("ambient_energy", _light_amb_energy)),
			kc,
			bg
		)
	if sb.has("props") and sb["props"] is Array:
		_clear_stage_props()
		for rp in sb["props"]:
			if rp is Dictionary:
				_spawn_stage_prop(
					String(rp.get("source", "builtin:armchair")),
					String(rp.get("name", "")),
					float(rp.get("x", 0.0)),
					float(rp.get("y", 0.0)),
					float(rp.get("z", 0.0)),
					float(rp.get("yaw_deg", 0.0)),
					float(rp.get("scale", 1.0))
				)
	if sb.has("actors") and sb["actors"] is Array and (sb["actors"] as Array).size() > 0:
		_clear_extra_actors()
		var arr: Array = sb["actors"]
		for i in range(arr.size()):
			var ra = arr[i]
			if not (ra is Dictionary):
				continue
			if i == 0:
				_select_active_actor(0)
				_set_avatar_stage_transform(float(ra.get("x", 0.0)), float(ra.get("z", 0.0)), float(ra.get("yaw_deg", 0.0)))
				_animator.active_pose = String(ra.get("pose", "idle"))
				_exp_preset = String(ra.get("expression", "neutral"))
				_actors[0]["expression"] = _exp_preset
				var av0 := String(ra.get("avatar", _current_avatar_file))
				if av0 != "":
					_select_avatar_by_name(av0)
			else:
				_add_actor(
					String(ra.get("avatar", _current_avatar_file)),
					float(ra.get("x", 1.1)),
					float(ra.get("z", 0.0)),
					float(ra.get("yaw_deg", 0.0)),
					String(ra.get("pose", "idle")),
					String(ra.get("expression", "neutral")),
					String(ra.get("name", ""))
				)
		_select_active_actor(0)
	if sb.has("placed_cameras") and sb["placed_cameras"] is Array:
		_clear_placed_cameras()
		for c in sb["placed_cameras"]:
			if c is Dictionary and c.get("pos") is Array and c.get("target") is Array:
				var pa: Array = c["pos"]
				var ta: Array = c["target"]
				if pa.size() == 3 and ta.size() == 3:
					_add_placed_camera_entry(
						String(c.get("name", "CAM")),
						Vector3(float(pa[0]), float(pa[1]), float(pa[2])),
						Vector3(float(ta[0]), float(ta[1]), float(ta[2])),
						float(c.get("fov", 28.0)),
						0.0, 0.0, 3.0, 1.0
					)
	_storyboard_shots.clear()
	_last_sb_shot_idx = -1
	var max_end := 0.0
	if sb.has("shots") and sb["shots"] is Array:
		for s in sb["shots"]:
			if s is Dictionary:
				_storyboard_shots.append(s)
				max_end = maxf(max_end, float(s.get("end", 0.0)))
	if max_end > 0.5:
		_duration = max_end
		if _slider_scrub != null:
			_slider_scrub.max_value = _duration
	_storyboard_quit_at_end = bool(sb.get("quit_at_end", false))
	_cur_time = 0.0
	if not _storyboard_shots.is_empty():
		_evaluate_storyboard_at(0.0)
	if bool(sb.get("auto_play", false)):
		_set_playing(true)
	_show_toast("Storyboard chargé (%d plans, %.1fs)" % [_storyboard_shots.size(), _duration])
	return true

func _evaluate_storyboard_at(t: float) -> void:
	if _storyboard_shots.is_empty():
		return
	var shot_idx := -1
	for i in range(_storyboard_shots.size()):
		var sh: Dictionary = _storyboard_shots[i]
		if t >= float(sh.get("start", 0.0)) and t <= float(sh.get("end", _duration)):
			shot_idx = i
			break
	if shot_idx < 0:
		return
	var shot: Dictionary = _storyboard_shots[shot_idx]
	var changed_shot := (shot_idx != _last_sb_shot_idx)
	_last_sb_shot_idx = shot_idx

	if changed_shot:
		if shot.has("stage") and String(shot["stage"]) != "" and String(shot["stage"]) != _current_stage:
			_select_stage_by_id(String(shot["stage"]))
		if shot.has("placed_cam_idx"):
			var cidx := int(shot["placed_cam_idx"])
			if cidx >= 0 and cidx < _placed_cameras.size():
				_active_placed_cam_idx = cidx
				_follow_timeline_cam = false
				_cam_follow_avatar = bool(shot.get("follow_avatar", false))
				_update_placed_camera_markers_visibility()
		elif shot.has("cam_preset") and CAM_PRESETS.has(String(shot["cam_preset"])):
			_active_placed_cam_idx = -1
			_follow_timeline_cam = false
			_cam_follow_avatar = bool(shot.get("follow_avatar", true))
			_update_placed_camera_markers_visibility()
			_apply_camera_preset(String(shot["cam_preset"]), true)

	var a_idx := clampi(int(shot.get("actor_idx", 0)), 0, maxi(0, _actors.size() - 1))
	if a_idx < _actors.size():
		var act: Dictionary = _actors[a_idx]
		var an: GroundedIKAnimator = act["animator"]
		if shot.has("expression"):
			act["expression"] = String(shot["expression"])
			if a_idx == _active_actor_idx:
				_exp_preset = String(shot["expression"])
		if shot.get("from_pos") is Array and shot.get("to_pos") is Array:
			var fp: Array = shot["from_pos"]
			var tp: Array = shot["to_pos"]
			if fp.size() == 2 and tp.size() == 2:
				var s_t := float(shot.get("start", 0.0))
				var e_t := maxf(s_t + 0.1, float(shot.get("end", s_t + 1.0)))
				var u := clampf((t - s_t) / (e_t - s_t), 0.0, 1.0)
				var nx := lerpf(float(fp[0]), float(tp[0]), u)
				var nz := lerpf(float(fp[1]), float(tp[1]), u)
				var dx := float(tp[0]) - float(fp[0])
				var dz := float(tp[1]) - float(fp[1])
				var nyaw := float(shot.get("yaw_deg", rad_to_deg(atan2(dx, dz)) if (absf(dx) + absf(dz) > 0.01) else float(act["yaw_deg"])))
				var slot: Node3D = act["slot"]
				act["x"] = nx; act["z"] = nz; act["yaw_deg"] = nyaw
				if slot != null:
					slot.position = Vector3(nx, 0.0, nz)
					slot.rotation_degrees.y = nyaw
				if a_idx == _active_actor_idx:
					_avatar_pos_x = nx; _avatar_pos_z = nz; _avatar_yaw_deg = nyaw
				if an != null:
					an.active_pose = String(shot.get("pose", "walk"))
		elif changed_shot:
			if shot.has("pose") and an != null:
				an.active_pose = String(shot["pose"])
			if shot.has("x") or shot.has("z") or shot.has("yaw_deg"):
				var nx := float(shot.get("x", act["x"]))
				var nz := float(shot.get("z", act["z"]))
				var nyaw := float(shot.get("yaw_deg", act["yaw_deg"]))
				var slot: Node3D = act["slot"]
				act["x"] = nx; act["z"] = nz; act["yaw_deg"] = nyaw
				if slot != null:
					slot.position = Vector3(nx, 0.0, nz)
					slot.rotation_degrees.y = nyaw
				if a_idx == _active_actor_idx:
					_avatar_pos_x = nx; _avatar_pos_z = nz; _avatar_yaw_deg = nyaw

func _set_playing(playing: bool) -> void:
	_is_playing = playing
	if _btn_play_pause != null:
		_btn_play_pause.text = "⏸ Pause" if playing else "▶ Play"
	if playing:
		_follow_timeline_cam = true
		if _audio_enabled and _audio_player.stream != null:
			_audio_player.play(_cur_time)
	else:
		if _audio_player.playing:
			_audio_player.stop()

func _update_transport_ui() -> void:
	if _lbl_timecode != null:
		_lbl_timecode.text = "%05.2fs / %05.2fs" % [_cur_time, _duration]
	if _slider_scrub != null and not _is_scrubbing:
		_slider_scrub.value = _cur_time
	if _playhead_bar != null and _tracks_overlay_host != null:
		var lane_x0 := 102.0
		var lane_w := maxf(40.0, _tracks_overlay_host.size.x - lane_x0 - 4.0)
		var ratio := clampf(_cur_time / maxf(0.1, _duration), 0.0, 1.0)
		_playhead_bar.position.x = lane_x0 + ratio * lane_w

func _capture_png_interactive() -> void:
	DirAccess.make_dir_recursive_absolute("user://captures")
	var dt := Time.get_datetime_string_from_system(false, true).replace(":", "-").replace(" ", "_")
	var out_path := "user://captures/lbg_studio_%s.png" % dt
	var prev_markers := _cam_markers_root.visible if _cam_markers_root != null else false
	if _cam_markers_root != null:
		_cam_markers_root.visible = false
	await RenderingServer.frame_post_draw
	var err := get_viewport().get_texture().get_image().save_png(out_path)
	if _cam_markers_root != null:
		_cam_markers_root.visible = prev_markers
	if err == OK:
		_show_toast("Capture enregistrée : " + ProjectSettings.globalize_path(out_path))
	else:
		_show_toast("Erreur capture PNG (%d)" % err)

func _capture_png_to_path(out_path: String) -> void:
	var resolved := out_path
	if resolved.begins_with("user://"):
		DirAccess.make_dir_recursive_absolute(resolved.get_base_dir())
	else:
		var abs_dir := resolved.get_base_dir()
		if abs_dir != "":
			DirAccess.make_dir_recursive_absolute(abs_dir)
	var prev_markers := _cam_markers_root.visible if _cam_markers_root != null else false
	if _cam_markers_root != null:
		_cam_markers_root.visible = false
	await RenderingServer.frame_post_draw
	var vp := get_viewport()
	if vp != null:
		var tex := vp.get_texture()
		if tex != null:
			var img := tex.get_image()
			if img != null:
				img.save_png(resolved)
	if _cam_markers_root != null:
		_cam_markers_root.visible = prev_markers

func _show_toast(msg: String) -> void:
	if _cli_no_hud or _toast_label == null:
		return
	_toast_label.text = msg
	_toast_label.visible = true
	var tw := create_tween()
	tw.tween_interval(3.0)
	tw.tween_callback(func() -> void:
		if is_instance_valid(_toast_label):
			_toast_label.visible = false
	)

# =========================================================================
# 5. API PILOTAGE DISTANT GLADYS (HTTP/JSON :8790)
# =========================================================================
func get_remote_state() -> Dictionary:
	var cams_out: Array = []
	for i in range(_placed_cameras.size()):
		var pc: Dictionary = _placed_cameras[i]
		var p: Vector3 = pc["pos"]
		var tg: Vector3 = pc["target"]
		cams_out.append({
			"index": i,
			"name": String(pc.get("name", "CAM")),
			"pos": [snappedf(p.x, 0.001), snappedf(p.y, 0.001), snappedf(p.z, 0.001)],
			"target": [snappedf(tg.x, 0.001), snappedf(tg.y, 0.001), snappedf(tg.z, 0.001)],
			"fov": float(pc.get("fov", 28.0)),
		})
	var stage_ids: Array = []
	for st in STAGE_LIST:
		stage_ids.append(st["id"])
	var pose_ids: Array = []
	for p in POSE_LIST:
		pose_ids.append(p["id"])
	for ck in _custom_poses.keys():
		if not pose_ids.has(String(ck)):
			pose_ids.append(String(ck))
	var exp_ids: Array = []
	for e in EXP_LIST:
		exp_ids.append(e["id"])

	var actors_out: Array = []
	for i in range(_actors.size()):
		var act: Dictionary = _actors[i]
		var an: GroundedIKAnimator = act.get("animator")
		actors_out.append({
			"index": i,
			"name": String(act["name"]),
			"avatar": String(act["avatar_file"]),
			"loaded": act.get("handle") != null,
			"pose": an.active_pose if an != null else "idle",
			"expression": _exp_preset if i == _active_actor_idx else String(act.get("expression", "neutral")),
			"x": snappedf(float(act["x"]), 0.001),
			"z": snappedf(float(act["z"]), 0.001),
			"yaw_deg": snappedf(float(act["yaw_deg"]), 0.1),
		})
	var props_out: Array = []
	for i in range(_placed_props.size()):
		var pr: Dictionary = _placed_props[i]
		props_out.append({
			"index": i,
			"name": String(pr["name"]),
			"source": String(pr["source"]),
			"x": snappedf(float(pr["x"]), 0.001),
			"y": snappedf(float(pr["y"]), 0.001),
			"z": snappedf(float(pr["z"]), 0.001),
			"yaw_deg": snappedf(float(pr["yaw_deg"]), 0.1),
			"scale": snappedf(float(pr["scale"]), 0.01),
		})

	return {
		"ok": true,
		"mode": _mode,
		"stage": _current_stage,
		"avatar": _current_avatar_file,
		"avatar_loaded": _avatar != null,
		"active_actor_idx": _active_actor_idx,
		"actors": actors_out,
		"active_prop_idx": _active_prop_idx,
		"props": props_out,
		"lighting": {
			"key_energy": snappedf(_light_key_energy, 0.01),
			"ambient_energy": snappedf(_light_amb_energy, 0.01),
			"key_color": _light_key_color.to_html(false),
		},
		"storyboard_shots_count": _storyboard_shots.size(),
		"pose": _animator.active_pose,
		"expression": _exp_preset,
		"transform": {
			"x": snappedf(_avatar_pos_x, 0.001),
			"z": snappedf(_avatar_pos_z, 0.001),
			"yaw_deg": snappedf(_avatar_yaw_deg, 0.1),
		},
		"tints": {
			"hair_color": _picker_hair.color.to_html(true) if _picker_hair != null else "#ffffffff",
			"outfit_color": _picker_outfit.color.to_html(true) if _picker_outfit != null else "#ffffffff",
			"hair_brightness": float(_slider_hair_bright.value) if _slider_hair_bright != null else 1.0,
			"outfit_brightness": float(_slider_outfit_bright.value) if _slider_outfit_bright != null else 1.0,
			"height": float(_slider_height.value) if _slider_height != null else 1.0,
			"head": float(_slider_head.value) if _slider_head != null else 1.0,
		},
		"camera": {
			"preset": _cam_preset,
			"yaw": snappedf(_cam_yaw, 0.001),
			"pitch": snappedf(_cam_pitch, 0.001),
			"dist": snappedf(_cam_dist, 0.001),
			"look_y": snappedf(_cam_look_y, 0.001),
			"fov": snappedf(_cam_fov, 0.1),
			"follow_avatar": _cam_follow_avatar,
			"active_placed_cam_idx": _active_placed_cam_idx,
			"placed_cameras": cams_out,
		},
		"playing": _is_playing,
		"time": snappedf(_cur_time, 0.01),
		"duration": snappedf(_duration, 0.01),
		"hud_visible": _hud_visible,
		"available_stages": stage_ids,
		"available_poses": pose_ids,
		"available_expressions": exp_ids,
		"available_cam_presets": CAM_PRESETS.keys(),
		"scene_profiles": SCENE_PROFILES.size(),
		"pose_sequencer": _pose_sequencer.get_state(),
		"interaction_slots": _slot_manager.get_state(),
		"spring_physics": _spring_solver.get_state(),
		"cas_v2": {"morphs": _morph_ctrl.get_state(), "wardrobe": _wardrobe.get_state()},
		"camera_director": _cam_director.get_state(),
		"postfx_lighting": _postfx_mgr.get_state(),
		"sandbox": _sandbox_director.get_state(),
		"behaviors": _behavior_ctrl.get_state(),
	}

func _apply_camera_director_step(delta: float) -> void:
	var dir_st: Dictionary = _cam_director.step(delta)
	if not bool(dir_st.get("playing", false)):
		return
	var tracks: Dictionary = dir_st.get("tracks", {})
	var cam_d: Dictionary = tracks.get("camera", {})
	if not cam_d.is_empty():
		_active_placed_cam_idx = -1
		_follow_timeline_cam = false
		if cam_d.has("yaw"): _cam_yaw = float(cam_d["yaw"])
		if cam_d.has("pitch"): _cam_pitch = clampf(float(cam_d["pitch"]), -1.2, 1.2)
		if cam_d.has("dist"): _cam_dist = clampf(float(cam_d["dist"]), 0.6, 12.0)
		if cam_d.has("look_y"): _cam_look_y = clampf(float(cam_d["look_y"]), 0.2, 2.2)
		if cam_d.has("fov"): _cam_fov = clampf(float(cam_d["fov"]), 15.0, 90.0)

func _apply_sandbox_step(delta: float) -> void:
	var cmds: Array[Dictionary] = _sandbox_director.step_scenario(delta)
	for c in cmds:
		apply_remote_command(c)
	if not _sandbox_director.is_enabled() and not _sandbox_director.is_scenario_running():
		return
	var actors_pos: Dictionary = {}
	for act in _actors:
		actors_pos[_id_str(act.get("id", ""))] = Vector3(float(act.get("x", 0.0)), 0.0, float(act.get("z", 0.0)))
	var obstacles: Array[Dictionary] = []
	for pr in _placed_props:
		obstacles.append({
			"pos": Vector3(float(pr.get("x", 0.0)), 0.0, float(pr.get("z", 0.0))),
			"radius": 0.45 * clampf(float(pr.get("scale", 1.0)), 0.5, 3.0),
		})
	var aut: float = _sandbox_director.get_autonomy_level() if _sandbox_director.is_enabled() else 0.0
	for i in range(_actors.size()):
		var act: Dictionary = _actors[i]
		var aid: String = _id_str(act.get("id", ""))
		if _slot_manager.get_actor_slot(aid) != "":
			continue
		var cur_p: Vector3 = actors_pos.get(aid, Vector3.ZERO) as Vector3
		var upd: Dictionary = _behavior_ctrl.step_actor(aid, cur_p, actors_pos, obstacles, delta, aut)
		var np: Vector3 = upd["position"] as Vector3
		var nyaw: float = float(upd.get("yaw_deg", 0.0))
		act["x"] = np.x
		act["z"] = np.z
		act["yaw_deg"] = nyaw
		var slot: Node3D = act.get("slot") as Node3D
		if slot != null:
			slot.position = Vector3(np.x, 0.0, np.z)
			slot.rotation_degrees.y = nyaw
		if i == _active_actor_idx:
			_avatar_pos_x = np.x
			_avatar_pos_z = np.z
			_avatar_yaw_deg = nyaw
		var an: GroundedIKAnimator = act.get("animator") as GroundedIKAnimator
		if an != null:
			if bool(upd.get("moving", false)):
				an.active_pose = "walk"
			elif an.active_pose == "walk":
				an.active_pose = String(upd.get("pose", "idle"))

func _sync_interaction_slots() -> void:
	_slot_manager.clear_all()
	_slot_manager.register_slots_bulk(StageSetBuilder.get_stage_slots(_current_stage), "stage")
	for pr in _placed_props:
		var pid: int = int(pr.get("id", 0))
		var prefix: String = "prop_%d" % pid
		var wp := Vector3(float(pr.get("x", 0.0)), float(pr.get("y", 0.0)), float(pr.get("z", 0.0)))
		var pslots: Array[Dictionary] = PropRuntimeLoader.get_default_slots_for_prop(
			String(pr.get("source", "")), prefix, wp, float(pr.get("yaw_deg", 0.0)), float(pr.get("scale", 1.0))
		)
		_slot_manager.register_slots_bulk(pslots, prefix)

func _apply_slot_transitions(delta: float) -> void:
	var updates: Array[Dictionary] = _slot_manager.step_transitions(delta)
	for upd in updates:
		var aid: String = _id_str(upd.get("actor_id", ""))
		var aidx: int = _find_actor_index_by_id(int(aid))
		if aidx < 0 or aidx >= _actors.size():
			continue
		var prev_active: int = _active_actor_idx
		_active_actor_idx = aidx
		var pos: Vector3 = upd["position"]
		_set_avatar_stage_transform(pos.x, pos.z, float(upd.get("yaw_deg", 0.0)))
		var an: GroundedIKAnimator = _actors[aidx].get("animator")
		if an != null:
			an.active_pose = String(upd.get("pose", "idle"))
		_active_actor_idx = prev_active
		_select_active_actor(_active_actor_idx)

func _id_str(v: Variant) -> String:
	if v == null:
		return ""
	if v is int or v is float:
		return str(int(v))
	return str(v).strip_edges()

func _build_sequencer_actors_map() -> Dictionary:
	var out: Dictionary = {}
	for act in _actors:
		var h: Variant = act.get("handle", null)
		if h is VrmRuntimeLoader.AvatarHandle:
			out[_id_str(act.get("id", ""))] = h
	return out

func _resolve_actor_key(cmd: Dictionary) -> String:
	var aid: String = _id_str(cmd.get("actor_id", ""))
	if aid != "":
		return aid
	if _active_actor_idx >= 0 and _active_actor_idx < _actors.size():
		return _id_str(_actors[_active_actor_idx].get("id", "1"))
	return "1"

func _resolve_actor_handle(aid: String) -> VrmRuntimeLoader.AvatarHandle:
	var aidx: int = _find_actor_index_by_id(int(aid))
	if aidx >= 0 and aidx < _actors.size():
		var h: Variant = _actors[aidx].get("handle", null)
		if h is VrmRuntimeLoader.AvatarHandle:
			return h as VrmRuntimeLoader.AvatarHandle
	return _avatar

func apply_remote_command(cmd: Dictionary) -> Dictionary:
	var action := String(cmd.get("action", "")).strip_edges().to_lower()
	if action == "":
		return {"ok": false, "error": "Champ 'action' requis"}

	if action == "batch":
		var raw_steps = cmd.get("steps", [])
		if not (raw_steps is Array):
			return {"ok": false, "error": "'steps' doit être un tableau"}
		var results: Array = []
		for step in raw_steps:
			if step is Dictionary:
				results.append(apply_remote_command(step))
			else:
				results.append({"ok": false, "error": "Étape non objet"})
		return {"ok": true, "action": "batch", "results": results, "state": get_remote_state()}

	match action:
		"get_state":
			return get_remote_state()

		"set_mode":
			var m := String(cmd.get("mode", "cas")).strip_edges().to_lower()
			if m != "cas" and m != "choreo":
				return {"ok": false, "error": "mode invalide (attendu: cas|choreo)"}
			_set_studio_mode(m)
			return {"ok": true, "action": action, "mode": _mode}

		"set_stage":
			var st_id := String(cmd.get("stage", "")).strip_edges()
			var valid_stage := false
			for st in STAGE_LIST:
				if String(st["id"]) == st_id:
					valid_stage = true
					break
			if not valid_stage:
				return {"ok": false, "error": "stage inconnu: " + st_id}
			_select_stage_by_id(st_id)
			return {"ok": true, "action": action, "stage": _current_stage}

		"load_avatar":
			var av := String(cmd.get("avatar", "")).strip_edges()
			if av == "":
				return {"ok": false, "error": "Champ 'avatar' requis"}
			_select_avatar_by_name(av)
			return {"ok": true, "action": action, "avatar": _current_avatar_file}

		"add_actor":
			var av_new := String(cmd.get("avatar", _current_avatar_file)).strip_edges()
			var ax := float(cmd.get("x", 1.15))
			var az := float(cmd.get("z", 0.0))
			var ayaw := float(cmd.get("yaw_deg", 0.0))
			var apose := String(cmd.get("pose", "idle")).strip_edges()
			var aexp := String(cmd.get("expression", "neutral")).strip_edges()
			var aname := String(cmd.get("name", "")).strip_edges()
			var a_idx := _add_actor(av_new, ax, az, ayaw, apose, aexp, aname)
			return {"ok": true, "action": action, "index": a_idx, "actors_count": _actors.size()}

		"select_actor":
			var s_idx := int(cmd.get("index", 0))
			if s_idx < 0 or s_idx >= _actors.size():
				return {"ok": false, "error": "index acteur hors bornes: %d" % s_idx}
			_select_active_actor(s_idx)
			return {"ok": true, "action": action, "active_actor_idx": _active_actor_idx}

		"remove_actor":
			var r_idx := int(cmd.get("index", -1))
			if not _remove_actor(r_idx):
				return {"ok": false, "error": "impossible de supprimer l'acteur %d" % r_idx}
			return {"ok": true, "action": action, "actors_count": _actors.size()}

		"clear_extra_actors":
			_clear_extra_actors()
			return {"ok": true, "action": action, "actors_count": _actors.size()}

		"spawn_prop":
			var src := String(cmd.get("source", cmd.get("path", "builtin:armchair"))).strip_edges()
			var pname := String(cmd.get("name", "")).strip_edges()
			var p_idx := _spawn_stage_prop(
				src,
				pname,
				float(cmd.get("x", 1.0)),
				float(cmd.get("y", 0.0)),
				float(cmd.get("z", 0.0)),
				float(cmd.get("yaw_deg", 0.0)),
				float(cmd.get("scale", 1.0))
			)
			if p_idx < 0:
				return {"ok": false, "error": "échec chargement prop: " + src}
			return {"ok": true, "action": action, "index": p_idx, "props_count": _placed_props.size()}

		"transform_prop":
			var tp_idx := int(cmd.get("index", _active_prop_idx))
			if tp_idx < 0 or tp_idx >= _placed_props.size():
				return {"ok": false, "error": "index prop hors bornes: %d" % tp_idx}
			var cur_p: Dictionary = _placed_props[tp_idx]
			_transform_stage_prop(
				tp_idx,
				float(cmd.get("x", cur_p["x"])),
				float(cmd.get("y", cur_p["y"])),
				float(cmd.get("z", cur_p["z"])),
				float(cmd.get("yaw_deg", cur_p["yaw_deg"])),
				float(cmd.get("scale", cur_p["scale"]))
			)
			return {"ok": true, "action": action, "index": tp_idx}

		"remove_prop":
			var rp_idx := int(cmd.get("index", _active_prop_idx))
			if not _remove_stage_prop(rp_idx):
				return {"ok": false, "error": "impossible de supprimer le prop %d" % rp_idx}
			return {"ok": true, "action": action, "props_count": _placed_props.size()}

		"clear_props":
			_clear_stage_props()
			return {"ok": true, "action": action, "props_count": 0}

		"sit_on_prop":
			var sp_idx := int(cmd.get("prop_index", _active_prop_idx))
			var sa_idx := int(cmd.get("actor_index", _active_actor_idx))
			if not _sit_actor_on_prop(sp_idx, sa_idx):
				return {"ok": false, "error": "impossible d'asseoir acteur %d sur prop %d" % [sa_idx, sp_idx]}
			return {"ok": true, "action": action, "prop_index": sp_idx, "actor_index": sa_idx, "pose": "sit"}

		"set_lighting":
			var kc := Color.html(String(cmd["key_color"])) if cmd.has("key_color") else _light_key_color
			var bg: Variant = Color.html(String(cmd["bg_color"])) if cmd.has("bg_color") else null
			_apply_stage_lighting(
				float(cmd.get("key_energy", _light_key_energy)),
				float(cmd.get("ambient_energy", _light_amb_energy)),
				kc,
				bg
			)
			return {"ok": true, "action": action, "key_energy": _light_key_energy, "ambient_energy": _light_amb_energy}

		"load_storyboard":
			var ok_sb := false
			if cmd.has("path"):
				ok_sb = _load_storyboard_from_file(String(cmd["path"]))
			else:
				ok_sb = _load_storyboard_from_dict(cmd)
			if not ok_sb:
				return {"ok": false, "error": "Échec chargement storyboard"}
			return {"ok": true, "action": action, "shots_count": _storyboard_shots.size(), "duration": _duration}

		"clear_storyboard":
			_storyboard_shots.clear()
			_last_sb_shot_idx = -1
			_storyboard_quit_at_end = false
			return {"ok": true, "action": action, "shots_count": 0}

		"set_transform":
			var nx := float(cmd.get("x", _avatar_pos_x))
			var nz := float(cmd.get("z", _avatar_pos_z))
			var nyaw := float(cmd.get("yaw_deg", _avatar_yaw_deg))
			_set_avatar_stage_transform(nx, nz, nyaw)
			return {"ok": true, "action": action, "x": _avatar_pos_x, "z": _avatar_pos_z, "yaw_deg": _avatar_yaw_deg}

		"set_pose":
			var pose_id := String(cmd.get("pose", "")).strip_edges()
			var valid_pose := _custom_poses.has(pose_id)
			if not valid_pose:
				for p in POSE_LIST:
					if String(p["id"]) == pose_id:
						valid_pose = true
						break
			if not valid_pose:
				return {"ok": false, "error": "pose inconnue: " + pose_id}
			_follow_timeline_cam = false
			_animator.active_pose = pose_id
			if _avatar != null:
				_animator.apply(_avatar, _cur_time, 0.0, _exp_preset)
			return {"ok": true, "action": action, "pose": _animator.active_pose}

		"reload_custom_poses":
			var cnt := _reload_custom_poses()
			return {"ok": true, "action": action, "custom_poses_count": cnt, "ids": _custom_poses.keys()}

		"load_sequence":
			var seq_raw: Variant = cmd.get("sequence", cmd)
			if not (seq_raw is Dictionary):
				return {"ok": false, "error": "Champ 'sequence' objet requis"}
			var st: Dictionary = _pose_sequencer.load_sequence(seq_raw as Dictionary)
			return {"ok": true, "action": action, "state": st}

		"play_sequence":
			var st: Dictionary = _pose_sequencer.play_sequence(
				bool(cmd.get("playing", true)),
				bool(cmd.get("loop", true)),
				float(cmd.get("speed", 1.0)),
				float(cmd.get("t_start", -1.0))
			)
			return {"ok": true, "action": action, "state": st}

		"blend_pose":
			var aid: String = _resolve_actor_key(cmd)
			var from_bones: Dictionary = cmd.get("from_bones", {}) if cmd.get("from_bones") is Dictionary else {}
			var to_bones: Dictionary = cmd.get("to_bones", {}) if cmd.get("to_bones") is Dictionary else {}
			if to_bones.is_empty() and cmd.has("pose"):
				var p_id: String = String(cmd.get("pose", "")).strip_edges()
				if _custom_poses.has(p_id):
					var p_def: Dictionary = _custom_poses[p_id]
					if p_def.get("bones") is Dictionary:
						to_bones = p_def["bones"]
			_pose_sequencer.blend_pose(aid, from_bones, to_bones, float(cmd.get("duration_s", 0.35)))
			return {"ok": true, "action": action, "actor_id": aid, "state": _pose_sequencer.get_state()}

		"set_actor_look_at":
			var aid: String = _resolve_actor_key(cmd)
			var t_type: String = String(cmd.get("target_type", "camera"))
			var target_val: Variant = cmd.get("target", null)
			var weight: float = float(cmd.get("weight", 0.65))
			var lk_res: Dictionary = _pose_sequencer.set_actor_look_at(aid, t_type, target_val, weight)
			return {"ok": bool(lk_res.get("ok", true)), "action": action, "look_at": lk_res}

		"import_motion":
			var m_path: String = String(cmd.get("path", "")).strip_edges()
			if m_path == "":
				return {"ok": false, "error": "Champ 'path' requis"}
			var mid: String = String(cmd.get("motion_id", "")).strip_edges()
			var importer := preload("res://scripts/vrma_bvh_importer.gd")
			var motion: Dictionary = importer.load_bvh_file(m_path, mid) if m_path.to_lower().ends_with(".bvh") else importer.load_vrma_file(m_path, mid)
			if not bool(motion.get("ok", false)):
				return {"ok": false, "action": action, "error": String(motion.get("error", "import échoué"))}
			var final_id: String = String(motion.get("id", "motion"))
			_loaded_motions[final_id] = motion
			if bool(cmd.get("autoplay", false)):
				_pose_sequencer.set_actor_motion(_resolve_actor_key(cmd), motion, bool(cmd.get("loop", true)))
			return {"ok": true, "action": action, "motion_id": final_id, "format": motion.get("format", ""), "duration_s": motion.get("duration_s", 0.0)}

		"list_slots":
			var kind_f: String = String(cmd.get("kind", "")).strip_edges()
			return {"ok": true, "action": action, "slots": _slot_manager.list_slots(kind_f)}

		"assign_actor_slot":
			var aid: String = _resolve_actor_key(cmd)
			var sid: String = String(cmd.get("slot_id", "")).strip_edges()
			var walk: bool = bool(cmd.get("walk", false))
			var aidx: int = _find_actor_index_by_id(int(aid))
			var cur_pos := Vector3.ZERO
			if aidx >= 0 and aidx < _actors.size():
				cur_pos = Vector3(float(_actors[aidx].get("x", 0.0)), 0.0, float(_actors[aidx].get("z", 0.0)))
			var res: Dictionary = _slot_manager.assign_actor_slot(aid, sid, walk, cur_pos)
			if not bool(res.get("ok", false)):
				return res
			if not bool(res.get("walking", false)) and aidx >= 0 and aidx < _actors.size():
				var pos_arr: Array = res.get("position", [0.0, 0.0, 0.0])
				var prev_a: int = _active_actor_idx
				_active_actor_idx = aidx
				_set_avatar_stage_transform(float(pos_arr[0]), float(pos_arr[2]), float(res.get("yaw_deg", 0.0)))
				var an: GroundedIKAnimator = _actors[aidx].get("animator")
				if an != null:
					an.active_pose = String(res.get("pose", "idle"))
				_active_actor_idx = prev_a
				_select_active_actor(_active_actor_idx)
			return res

		"release_actor_slot":
			var aid: String = _id_str(cmd.get("actor_id", ""))
			var sid: String = String(cmd.get("slot_id", "")).strip_edges()
			return _slot_manager.release_actor_slot(aid, sid)

		"set_spring_physics":
			var aid: String = _resolve_actor_key(cmd)
			var w_arr: Variant = cmd.get("wind", [0.4, 0.0, 0.15])
			var wind_v := Vector3(0.4, 0.0, 0.15)
			if w_arr is Array and (w_arr as Array).size() >= 3:
				var wa: Array = w_arr
				wind_v = Vector3(float(wa[0]), float(wa[1]), float(wa[2]))
			return _spring_solver.configure_actor(
				aid,
				bool(cmd.get("enabled", true)),
				float(cmd.get("stiffness", 18.0)),
				float(cmd.get("damping", 6.5)),
				wind_v,
				float(cmd.get("gravity_y", -9.81)),
				float(cmd.get("max_angle_deg", 35.0))
			)

		"list_morphs":
			var aid: String = _resolve_actor_key(cmd)
			return _morph_ctrl.list_morphs(_resolve_actor_handle(aid))

		"set_morphs":
			var aid: String = _resolve_actor_key(cmd)
			var bs: Dictionary = cmd.get("blendshapes", {}) if cmd.get("blendshapes") is Dictionary else {}
			var sc: Dictionary = cmd.get("bone_scales", {}) if cmd.get("bone_scales") is Dictionary else {}
			return _morph_ctrl.set_morphs(aid, _resolve_actor_handle(aid), bs, sc)

		"equip_item":
			var aid: String = _resolve_actor_key(cmd)
			var off := _wardrobe._to_vec3(cmd.get("offset", [0.0, 0.0, 0.0]))
			var rot := _wardrobe._to_vec3(cmd.get("rot_deg", [0.0, 0.0, 0.0]))
			return _wardrobe.equip_item(
				aid, _resolve_actor_handle(aid),
				String(cmd.get("slot", "head")),
				String(cmd.get("asset_path", cmd.get("path", ""))),
				off, rot, float(cmd.get("scale", 1.0))
			)

		"unequip_item":
			return _wardrobe.unequip_item(_resolve_actor_key(cmd), String(cmd.get("slot", "head")))

		"list_wardrobe_presets":
			return _wardrobe.list_wardrobe_presets()

		"apply_wardrobe_preset":
			var aid: String = _resolve_actor_key(cmd)
			return _wardrobe.apply_wardrobe_preset(
				aid,
				_resolve_actor_handle(aid),
				String(cmd.get("preset", "techwear_cyber"))
			)

		"set_material_params":
			var aid: String = _resolve_actor_key(cmd)
			var p_dict: Dictionary = cmd.get("params", {}) if cmd.get("params") is Dictionary else {}
			return _wardrobe.set_material_params(aid, _resolve_actor_handle(aid), String(cmd.get("zone", "outfit")), p_dict)

		"list_skin_shader_presets":
			return {"ok": true, "presets": _skin_shader_mgr.list_presets(), "state": _skin_shader_mgr.get_state()}

		"set_skin_shader":
			var aid: String = _resolve_actor_key(cmd)
			var ov_dict: Dictionary = cmd.get("overrides", {}) if cmd.get("overrides") is Dictionary else {}
			return _skin_shader_mgr.set_skin_shader(
				aid,
				_resolve_actor_handle(aid),
				bool(cmd.get("enabled", true)),
				String(cmd.get("preset", "realistic_warm")),
				ov_dict
			)

		"set_uniform_body_skin":
			var aid: String = _resolve_actor_key(cmd)
			return _skin_shader_mgr.set_uniform_body_skin(
				aid,
				_resolve_actor_handle(aid),
				bool(cmd.get("enabled", true)),
				String(cmd.get("color", ""))
			)

		"get_physiology_state":
			return {"ok": true, "state": _physio_ctrl.get_actor_state(_resolve_actor_key(cmd))}

		"set_physiology":
			var aid: String = _resolve_actor_key(cmd)
			var prm: Dictionary = cmd.get("params", cmd) if cmd.get("params") is Dictionary else cmd
			return _physio_ctrl.set_state(aid, prm)

		"trigger_ingest":
			return _physio_ctrl.trigger_ingest(_resolve_actor_key(cmd), float(cmd.get("amount", 0.35)))

		"trigger_eliminate":
			return _physio_ctrl.trigger_eliminate(_resolve_actor_key(cmd))

		"save_avatar_profile":
			var aid: String = _resolve_actor_key(cmd)
			return _wardrobe.save_avatar_profile(aid, _resolve_actor_handle(aid), _morph_ctrl, String(cmd.get("profile_name", "custom")))

		"load_avatar_profile":
			var aid: String = _resolve_actor_key(cmd)
			return _wardrobe.load_avatar_profile(aid, _resolve_actor_handle(aid), _morph_ctrl, String(cmd.get("profile_name", "custom")))

		"set_timeline_keyframe":
			var kf_data: Dictionary = cmd.get("data", {}) if cmd.get("data") is Dictionary else {}
			return _cam_director.set_timeline_keyframe(
				float(cmd.get("t", 0.0)),
				String(cmd.get("track", "camera")),
				kf_data,
				String(cmd.get("easing", "ease_in_out"))
			)

		"play_timeline":
			var st: Dictionary = _cam_director.play_timeline(
				bool(cmd.get("playing", true)),
				float(cmd.get("t", -1.0)),
				float(cmd.get("duration_s", -1.0)),
				bool(cmd.get("loop", true))
			)
			return {"ok": true, "action": action, "state": st}

		"set_dof":
			var f_pos: Variant = cmd.get("focus_actor_pos", null)
			if f_pos == null and cmd.has("focus_actor_id"):
				var fh: VrmRuntimeLoader.AvatarHandle = _resolve_actor_handle(_id_str(cmd.get("focus_actor_id", "1")))
				if fh != null and fh.root != null:
					f_pos = fh.root.global_position + Vector3(0.0, 1.25, 0.0)
			return _postfx_mgr.set_dof(
				_cam,
				bool(cmd.get("enabled", true)),
				float(cmd.get("focus_distance", 2.6)),
				float(cmd.get("blur_amount", 0.08)),
				f_pos
			)

		"apply_lighting_preset":
			var res: Dictionary = _postfx_mgr.apply_lighting_preset(
				String(cmd.get("preset_id", cmd.get("preset", "soft_studio"))),
				_stage_rig,
				_world_env,
				float(cmd.get("intensity", 1.0)),
				String(cmd.get("key_color", ""))
			)
			if bool(res.get("ok", false)):
				_light_key_energy = float(res.get("key_energy", _light_key_energy))
				_light_amb_energy = float(res.get("amb_energy", _light_amb_energy))
				_light_key_color = Color.html(String(res.get("key_color", "#ffffff")))
				_sync_lighting_ui()
			return res

		"render_shot_list":
			var shots_raw: Variant = cmd.get("shots", [])
			if not (shots_raw is Array):
				return {"ok": false, "error": "'shots' doit être un tableau"}
			return _cam_director.build_shot_list_plan(shots_raw as Array, String(cmd.get("output_dir", "user://captures")))

		"set_sandbox_mode":
			return _sandbox_director.set_sandbox_mode(bool(cmd.get("enabled", true)), float(cmd.get("autonomy_level", 0.5)))

		"set_actor_mood":
			var m_aid: String = _resolve_actor_key(cmd)
			var m_res: Dictionary = _behavior_ctrl.set_actor_mood(m_aid, String(cmd.get("mood", "calm")))
			if bool(m_res.get("ok", false)):
				var prof: Dictionary = m_res.get("profile", {}) as Dictionary
				var m_exp: String = String(prof.get("expression", "neutral"))
				var m_idx: int = _find_actor_index_by_id(int(m_aid))
				if m_idx >= 0 and m_idx < _actors.size():
					_actors[m_idx]["expression"] = m_exp
				if m_idx == _active_actor_idx:
					_exp_preset = m_exp
			return m_res

		"set_actor_goal":
			var g_aid: String = _resolve_actor_key(cmd)
			var g_name: String = String(cmd.get("goal", "idle"))
			var g_raw: Variant = cmd.get("params", {})
			var g_params: Dictionary = (g_raw as Dictionary) if g_raw is Dictionary else {}
			var g_res: Dictionary = _behavior_ctrl.set_actor_goal(g_aid, g_name, g_params)
			if bool(g_res.get("ok", false)) and g_name == "use_slot" and String(g_params.get("slot_id", "")) != "":
				_slot_manager.assign_actor_slot(g_aid, String(g_params["slot_id"]))
			return g_res

		"speak_line":
			var s_aid: String = _resolve_actor_key(cmd)
			var s_txt: String = String(cmd.get("text", ""))
			var s_wav: String = String(cmd.get("wav_path", ""))
			var s_dur: float = float(cmd.get("duration_s", 3.5))
			var s_res: Dictionary = _behavior_ctrl.speak_line(s_aid, s_txt, s_wav, s_dur)
			if s_txt != "":
				_show_toast("[%s] %s" % [s_aid, s_txt])
			if s_wav != "" and FileAccess.file_exists(s_wav) and _audio_player != null:
				var wav_stream: AudioStreamWAV = StudioApiClient.parse_wav_bytes(FileAccess.get_file_as_bytes(s_wav))
				if wav_stream != null:
					_audio_player.stream = wav_stream
					_audio_player.play()
			return s_res

		"run_scenario":
			var sc_raw: Variant = cmd.get("scenario", null)
			var sc_payload: Dictionary = (sc_raw as Dictionary) if sc_raw is Dictionary else {
				"id": String(cmd.get("scenario_id", cmd.get("id", "gladys_scenario"))),
				"steps": cmd.get("steps", []),
			}
			return _sandbox_director.run_scenario(sc_payload)

		"set_expression":
			var exp_id := String(cmd.get("expression", "")).strip_edges()
			var valid_exp := false
			for e in EXP_LIST:
				if String(e["id"]) == exp_id:
					valid_exp = true
					break
			if not valid_exp:
				return {"ok": false, "error": "expression inconnue: " + exp_id}
			_exp_preset = exp_id
			if _avatar != null:
				_animator.apply(_avatar, _cur_time, 0.0, _exp_preset)
			return {"ok": true, "action": action, "expression": _exp_preset}

		"set_tints":
			if cmd.has("hair_color") and _picker_hair != null:
				_picker_hair.color = Color.html(String(cmd["hair_color"]))
			if cmd.has("outfit_color") and _picker_outfit != null:
				_picker_outfit.color = Color.html(String(cmd["outfit_color"]))
			if cmd.has("hair_brightness") and _slider_hair_bright != null:
				_slider_hair_bright.value = clampf(float(cmd["hair_brightness"]), 0.2, 2.5)
			if cmd.has("outfit_brightness") and _slider_outfit_bright != null:
				_slider_outfit_bright.value = clampf(float(cmd["outfit_brightness"]), 0.2, 2.5)
			if cmd.has("height") and _slider_height != null:
				_slider_height.value = clampf(float(cmd["height"]), 0.75, 1.25)
			if cmd.has("head") and _slider_head != null:
				_slider_head.value = clampf(float(cmd["head"]), 0.70, 1.30)
			_apply_avatar_tints()
			return {"ok": true, "action": action}

		"set_camera_preset":
			var preset_id := String(cmd.get("preset", "")).strip_edges()
			if not CAM_PRESETS.has(preset_id):
				return {"ok": false, "error": "preset caméra inconnu: " + preset_id}
			_active_placed_cam_idx = -1
			_follow_timeline_cam = false
			_update_placed_camera_markers_visibility()
			_rebuild_placed_cameras_ui()
			_apply_camera_preset(preset_id, true)
			return {"ok": true, "action": action, "preset": _cam_preset}

		"set_camera_orbit":
			_active_placed_cam_idx = -1
			_follow_timeline_cam = false
			if cmd.has("yaw"): _cam_yaw = float(cmd["yaw"])
			if cmd.has("pitch"): _cam_pitch = clampf(float(cmd["pitch"]), -1.2, 1.2)
			if cmd.has("dist"): _cam_dist = clampf(float(cmd["dist"]), 0.6, 12.0)
			if cmd.has("look_y"): _cam_look_y = clampf(float(cmd["look_y"]), 0.2, 2.2)
			if cmd.has("fov"): _cam_fov = clampf(float(cmd["fov"]), 15.0, 90.0)
			if cmd.has("follow_avatar"):
				_cam_follow_avatar = bool(cmd["follow_avatar"])
				if _chk_cam_follow_avatar != null:
					_chk_cam_follow_avatar.button_pressed = _cam_follow_avatar
			_update_placed_camera_markers_visibility()
			_rebuild_placed_cameras_ui()
			_update_camera_transform(0.0)
			return {"ok": true, "action": action}

		"place_camera":
			_cam_counter += 1
			var cam_name := String(cmd.get("name", "CAM %d" % _cam_counter)).strip_edges()
			if cam_name == "":
				cam_name = "CAM %d" % _cam_counter
			var pos := _cam.global_position if _cam != null else Vector3(0.0, 1.2, 3.0)
			var target := Vector3(_avatar_pos_x, _cam_look_y, _avatar_pos_z)
			if cmd.get("pos") is Array and (cmd["pos"] as Array).size() == 3:
				var pa: Array = cmd["pos"]
				pos = Vector3(float(pa[0]), float(pa[1]), float(pa[2]))
			if cmd.get("target") is Array and (cmd["target"] as Array).size() == 3:
				var ta: Array = cmd["target"]
				target = Vector3(float(ta[0]), float(ta[1]), float(ta[2]))
			var fov := clampf(float(cmd.get("fov", _cam_fov)), 15.0, 90.0)
			_add_placed_camera_entry(cam_name, pos, target, fov, _cam_yaw, _cam_pitch, _cam_dist, _cam_look_y)
			var new_idx := _placed_cameras.size() - 1
			if bool(cmd.get("activate", false)):
				_active_placed_cam_idx = new_idx
				_follow_timeline_cam = false
				if not (cmd.get("target") is Array):
					pass
				else:
					_cam_follow_avatar = false
				_update_placed_camera_markers_visibility()
				_rebuild_placed_cameras_ui()
				_update_camera_transform(0.0)
			return {"ok": true, "action": action, "index": new_idx, "name": cam_name}

		"select_camera":
			var idx := int(cmd.get("index", -1))
			if idx < -1 or idx >= _placed_cameras.size():
				return {"ok": false, "error": "index caméra hors bornes: %d" % idx}
			_active_placed_cam_idx = idx
			_follow_timeline_cam = false
			if cmd.has("follow_avatar"):
				_cam_follow_avatar = bool(cmd["follow_avatar"])
			_update_placed_camera_markers_visibility()
			_rebuild_placed_cameras_ui()
			_update_camera_transform(0.0)
			return {"ok": true, "action": action, "active_placed_cam_idx": _active_placed_cam_idx}

		"clear_cameras":
			_clear_placed_cameras()
			return {"ok": true, "action": action}

		"apply_profile":
			var p_idx := int(cmd.get("index", 0))
			if p_idx < 0 or p_idx >= SCENE_PROFILES.size():
				return {"ok": false, "error": "index profil hors bornes"}
			_apply_scene_profile(p_idx)
			return {"ok": true, "action": action, "profile": SCENE_PROFILES[p_idx]["label"]}

		"set_hud":
			_set_hud_visible(bool(cmd.get("visible", true)))
			return {"ok": true, "action": action, "hud_visible": _hud_visible}

		"set_playing":
			if cmd.has("time"):
				_cur_time = maxf(0.0, float(cmd["time"]))
				_evaluate_timeline_at(_cur_time)
			_set_playing(bool(cmd.get("playing", false)))
			return {"ok": true, "action": action, "playing": _is_playing, "time": _cur_time}

		"save_preset":
			_save_studio_preset()
			return {"ok": true, "action": action, "path": ProjectSettings.globalize_path(PRESET_SAVE_PATH)}

		"load_preset":
			_load_studio_preset()
			return {"ok": true, "action": action}

		"reset":
			_reset_studio_preset()
			return {"ok": true, "action": action}

		"capture_snapshot":
			var dt := Time.get_datetime_string_from_system(false, true).replace(":", "-").replace(" ", "_")
			var raw_path := String(cmd.get("path", "")).strip_edges()
			if raw_path == "":
				raw_path = "user://captures/lbg_studio_%s.png" % dt
			_capture_png_to_path(raw_path)
			return {
				"ok": true,
				"action": action,
				"path": ProjectSettings.globalize_path(raw_path),
				"scheduled": true,
			}

		_:
			return {"ok": false, "error": "Action inconnue: " + action}
