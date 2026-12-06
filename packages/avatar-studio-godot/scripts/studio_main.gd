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
var _avatar_slot: Node3D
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
var _snapshot_frames_waited: int = 0
var _snapshot_taken: bool = false

const StudioRemoteServerScript := preload("res://scripts/studio_remote_server.gd")

# Pont HTTP Gladys (temps réel sans vol de souris)
var _control_port: int = 8790
var _control_enabled: bool = true
var _remote_server: Node = null

func _ready() -> void:
	_parse_cli_args()
	_build_ui()
	_rebuild_placed_cameras_ui()
	_setup_api()
	_rebuild_stage(_current_stage)
	_apply_camera_preset(_cam_preset, true)
	_set_studio_mode(_mode)

	_api.fetch_models()
	_api.fetch_sequence()
	_api.fetch_vrm(_current_avatar_file)
	_api.fetch_audio_aeysa()

	if _cli_forced_time >= 0.0:
		_cur_time = _cli_forced_time
	if _cli_forced_play:
		_set_playing(true)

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
			"--control-port":
				if i + 1 < args.size():
					_control_port = clampi(int(args[i + 1]), 1024, 65535)
					i += 1
			"--no-control-server":
				_control_enabled = false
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
			_cur_time = fmod(_cur_time, maxf(0.1, _duration))
			if _audio_enabled and _audio_player.stream != null:
				_audio_player.play(_cur_time)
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

	# Audio RMS + enveloppe beat 95 BPM
	var rms := _compute_audio_rms(_cur_time)
	if _avatar != null:
		_animator.apply(_avatar, _cur_time, rms, _exp_preset)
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
	top_hbox.add_theme_constant_override("separation", 10)
	_top_bar.add_child(top_hbox)

	var title := Label.new()
	title.text = "LBG STUDIO 3D · GODOT 4.6"
	title.add_theme_color_override("font_color", Color(0.35, 0.95, 1.0))
	title.add_theme_font_size_override("font_size", 16)
	top_hbox.add_child(title)

	_status_badge = Label.new()
	_status_badge.text = "CONNEXION .143..."
	_status_badge.add_theme_font_size_override("font_size", 12)
	_status_badge.modulate = Color(1.0, 0.78, 0.30)
	top_hbox.add_child(_status_badge)

	var sp1 := Control.new(); sp1.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_hbox.add_child(sp1)

	_btn_mode_cas = _make_btn("🎨 Avatar CAS", true)
	_btn_mode_cas.pressed.connect(func() -> void: _set_studio_mode("cas"))
	top_hbox.add_child(_btn_mode_cas)

	_btn_mode_choreo = _make_btn("🎬 Chorégraphe 3D", false)
	_btn_mode_choreo.pressed.connect(func() -> void: _set_studio_mode("choreo"))
	top_hbox.add_child(_btn_mode_choreo)

	_avatar_select = OptionButton.new()
	_avatar_select.custom_minimum_size = Vector2(180, 0)
	_avatar_select.item_selected.connect(func(idx: int) -> void:
		var fn := _avatar_select.get_item_text(idx)
		if fn != "":
			_current_avatar_file = fn
			_api.fetch_vrm(fn)
	)
	top_hbox.add_child(_avatar_select)

	_stage_select = OptionButton.new()
	_stage_select.custom_minimum_size = Vector2(190, 0)
	for i in range(STAGE_LIST.size()):
		_stage_select.add_item(STAGE_LIST[i]["label"], i)
		if STAGE_LIST[i]["id"] == _current_stage:
			_stage_select.select(i)
	_stage_select.item_selected.connect(func(idx: int) -> void:
		_current_stage = STAGE_LIST[idx]["id"]
		_rebuild_stage(_current_stage)
	)
	top_hbox.add_child(_stage_select)

	var btn_drop_cam := _make_btn("🎥 Poser Cam", false)
	btn_drop_cam.pressed.connect(_place_stage_camera_here)
	top_hbox.add_child(btn_drop_cam)

	var btn_hud := _make_btn("👁️ HUD (H)", false)
	btn_hud.pressed.connect(func() -> void: _set_hud_visible(not _hud_visible))
	top_hbox.add_child(btn_hud)

	var btn_snap := _make_btn("📸 PNG", false)
	btn_snap.pressed.connect(_capture_png_interactive)
	top_hbox.add_child(btn_snap)

	var btn_save := _make_btn("💾 Sauver .143", true)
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
	panel.custom_minimum_size = Vector2(305, 0)
	panel.add_theme_stylebox_override("panel", _make_panel_style(Color(0.05, 0.08, 0.14, 0.96), Color(0.18, 0.72, 0.92, 0.35), 0, 1))

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	panel.add_child(scroll)

	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override("separation", 10)
	scroll.add_child(vb)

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
			_animator.active_pose = pose_id
			_show_toast("Pose active : " + pose_id)
		)
		vb.add_child(bp)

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

	return panel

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

	_avatar_slot = Node3D.new()
	_avatar_slot.name = "AvatarSlot"
	_sub_viewport.add_child(_avatar_slot)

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
			_cam_pitch = clampf(_cam_pitch + mm.relative.y * 0.006, -0.45, 0.85)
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
	for c in _avatar_slot.get_children():
		c.queue_free()
	var loaded := VrmRuntimeLoader.load_from_bytes(bytes, filename)
	if loaded == null:
		_show_toast("Erreur chargement avatar : " + filename)
		return
	_avatar = loaded
	_avatar_slot.add_child(_avatar.root)
	_avatar.set_height_scale(_slider_height.value)
	_avatar.set_head_scale(_slider_head.value)
	_apply_avatar_tints()
	_show_toast("Avatar chargé : " + filename)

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
	if _avatar == null:
		return
	var hb := _slider_hair_bright.value if _slider_hair_bright != null else 1.0
	var ob := _slider_outfit_bright.value if _slider_outfit_bright != null else 1.0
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
		for i in range(_avatar_select.item_count):
			if _avatar_select.get_item_text(i) == filename:
				_avatar_select.select(i)
				break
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
	}
	var f := FileAccess.open(PRESET_SAVE_PATH, FileAccess.WRITE)
	if f == null:
		_show_toast("Erreur écriture preset")
		return
	f.store_string(JSON.stringify(data, "  "))
	f.close()
	_show_toast("Preset Studio sauvegardé (%d caméras)" % saved_cams.size())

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
	if parsed.has("avatar") and String(parsed["avatar"]) != _current_avatar_file:
		_select_avatar_by_name(String(parsed["avatar"]))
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
	if _toast_label == null:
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
	var exp_ids: Array = []
	for e in EXP_LIST:
		exp_ids.append(e["id"])

	return {
		"ok": true,
		"mode": _mode,
		"stage": _current_stage,
		"avatar": _current_avatar_file,
		"avatar_loaded": _avatar != null,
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
	}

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

		"set_transform":
			var nx := float(cmd.get("x", _avatar_pos_x))
			var nz := float(cmd.get("z", _avatar_pos_z))
			var nyaw := float(cmd.get("yaw_deg", _avatar_yaw_deg))
			_set_avatar_stage_transform(nx, nz, nyaw)
			return {"ok": true, "action": action, "x": _avatar_pos_x, "z": _avatar_pos_z, "yaw_deg": _avatar_yaw_deg}

		"set_pose":
			var pose_id := String(cmd.get("pose", "")).strip_edges()
			var valid_pose := false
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
