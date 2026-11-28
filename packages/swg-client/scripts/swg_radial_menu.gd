extends Control
## Interface SWG Pre-CU (2D Top-Down / 3D) — Vrai Menu Radial Circulaire Holo-Teal :
## Anneau réticulé central autour du point cliqué + branches radiales numérotées (1..N)
## disposées en couronne autour de la cible avec animation Tween progressive et retour visuel hover.

signal radial_action_selected(action_id: String, context: Dictionary)

const RING_RADIUS: float = 30.0
const SPOKE_RADIUS: float = 98.0
const ANIM_DURATION: float = 0.22

var _current_options: Array = []
var _current_context: Dictionary = {}
var _btn_nodes: Array = []
var _center_pos: Vector2 = Vector2(180, 140)
var _hovered_index: int = -1
var _open_progress: float = 0.0
var _anim_tween: Tween = null


func _ready() -> void:
	visible = false
	custom_minimum_size = Vector2(360, 280)
	size = Vector2(360, 280)
	mouse_filter = Control.MOUSE_FILTER_IGNORE


func _ensure_ui() -> void:
	pass


func _get_spoke_angles(count: int) -> Array[float]:
	var angles: Array[float] = []
	if count <= 6:
		var base: Array[float] = [-90.0, 0.0, 90.0, 180.0, -45.0, 45.0]
		for i in range(count):
			angles.append(base[i])
	else:
		var step: float = 360.0 / float(count)
		for i in range(count):
			angles.append(-90.0 + float(i) * step)
	return angles


func build_options_for_context(ctx: Dictionary) -> Array:
	var kind: String = str(ctx.get("kind", "ground")).to_lower()
	var t_name: String = str(ctx.get("name", "")).to_lower()
	var is_dead: bool = bool(ctx.get("is_dead", false)) or bool(ctx.get("is_corpse", false)) or kind == "corpse"
	var opts: Array = []

	if is_dead or kind == "corpse":
		opts.append({"id": "examine", "label": "Examiner Cadavre"})
		opts.append({"id": "loot_corpse", "label": "💰 Fouiller & Piller (Loot)"})
		opts.append({"id": "harvest_meat", "label": "🥩 Dépecer Viande"})
		opts.append({"id": "harvest_hide", "label": "🥋 Dépecer Cuir"})
		opts.append({"id": "harvest_bone", "label": "🦴 Dépecer Os"})
	elif kind == "creature_lair":
		opts.append({"id": "examine", "label": "Examiner Nid"})
		opts.append({"id": "attack_lair", "label": "💥 Attaquer le Nid (Blaster)"})
		opts.append({"id": "survey_fauna", "label": "🔬 Analyser l'Espèce"})
	elif kind == "lair_debris":
		opts.append({"id": "examine", "label": "Examiner Décombres"})
		opts.append({"id": "loot_lair", "label": "💰 Piller Œufs & Butin Rare"})
	elif kind == "pet":
		opts.append({"id": "examine", "label": "Examiner Compagnon"})
		opts.append({"id": "pet_follow", "label": "👣 Suivre Maître"})
		opts.append({"id": "pet_stay", "label": "🛑 Rester sur Place"})
		opts.append({"id": "pet_feed", "label": "🍖 Nourrir Bête"})
		opts.append({"id": "pet_store", "label": "📦 Ranger au Chenil"})
	elif kind == "vendor":
		opts.append({"id": "examine", "label": "Examiner Vendeur"})
		opts.append({"id": "vendor_browse", "label": "🛒 Ouvrir Boutique"})
		opts.append({"id": "vendor_manage", "label": "💼 Gérer Stock / Caisse"})
	elif kind == "structure" or kind == "housing" or kind == "building":
		opts.append({"id": "examine", "label": "Examiner Structure"})
		opts.append({"id": "house_enter", "label": "🚪 Entrer Bâtiment"})
		opts.append({"id": "house_manage", "label": "📜 Droits & ACL"})
		opts.append({"id": "house_maintenance", "label": "💰 Banque & Entretien"})
		opts.append({"id": "house_decorate", "label": "🎨 Décoration 3D"})
	elif kind == "npc" or kind == "player":
		opts.append({"id": "examine", "label": "Examiner"})
		if kind == "npc":
			opts.append({"id": "converse", "label": "Discuter"})
		if "lia" in t_name or "talen" in t_name or "bige" in t_name or "lyra" in t_name or "perle" in t_name or "artiste" in t_name:
			opts.append({"id": "watch_entertainer", "label": "Observer (Soigner Fatigue)"})
		if "odo" in t_name or "med" in t_name or kind == "player":
			opts.append({"id": "treat_wounds", "label": "Soigner Blessures (Méd.)"})
		if "kell" in t_name or "yara" in t_name or "odo" in t_name or "talen" in t_name or "tobin" in t_name or "unar" in t_name or "vorn" in t_name or "dax" in t_name or "ordo" in t_name or "elan" in t_name or "selene" in t_name or "formateur" in t_name or "trainer" in t_name:
			opts.append({"id": "open_skills", "label": "🎓 Entraîner Compétences"})
		if "kren" in t_name or "vao" in t_name or "recruteur" in t_name or "officier" in t_name or "commando" in t_name:
			opts.append({"id": "open_faction_recruiter", "label": "🎖 Recrutement Militaire GCW"})
		if kind == "player":
			opts.append({"id": "tactical_strike", "label": "⚔ Duel Tactique HAM"})
	elif kind == "beast":
		opts.append({"id": "examine", "label": "Examiner Créature"})
		opts.append({"id": "harvest_fauna", "label": "Prélever Ressources"})
		opts.append({"id": "tame_creature", "label": "🐾 Apprivoiser (Tame)"})
		opts.append({"id": "tactical_strike", "label": "⚔ Attaquer (HAM Strike)"})
	else:
		opts.append({"id": "teleport_here", "label": "⚡ Téléporter ici (Dev)"})
		opts.append({"id": "move_here", "label": "Marcher ici"})
		opts.append({"id": "survey_ping", "label": "Sonder Gisement"})
		opts.append({"id": "survey_sample", "label": "Extraire Échantillon"})
		opts.append({"id": "deploy_harvester", "label": "Poser Extracteur"})
		opts.append({"id": "deploy_camp", "label": "⛺ Dresser Camp Scout"})
		opts.append({"id": "posture_kneel", "label": "🧎 Posture: Accroupi"})
		opts.append({"id": "posture_prone", "label": "🛌 Posture: Couché"})
		opts.append({"id": "posture_stand", "label": "🚶 Posture: Debout"})
		opts.append({"id": "open_skills", "label": "Compétences [K]"})

	# Option Dev téléportation toujours accessible sur n'importe quelle cible hors sol
	if kind != "ground":
		opts.append({"id": "teleport_here", "label": "⚡ Téléporter ici (Dev)"})

	return opts


func _make_swg_pill_btn(idx: int, txt: String) -> Button:
	var btn := Button.new()
	btn.text = " %d   %s " % [idx + 1, txt.to_upper()]
	btn.custom_minimum_size = Vector2(150, 24)
	btn.add_theme_font_size_override("font_size", 10)
	btn.add_theme_color_override("font_color", Color(0.86, 0.98, 1.0, 1.0))
	btn.pivot_offset = Vector2(75, 12)

	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.02, 0.16, 0.21, 0.94)
	sb.set_border_width_all(1)
	sb.border_color = Color(0.24, 0.86, 0.96, 0.95)
	sb.set_corner_radius_all(10)
	sb.content_margin_left = 8
	sb.content_margin_right = 8
	sb.content_margin_top = 3
	sb.content_margin_bottom = 3
	btn.add_theme_stylebox_override("normal", sb)

	var sb_h := sb.duplicate() as StyleBoxFlat
	sb_h.bg_color = Color(0.08, 0.42, 0.52, 1.0)
	sb_h.border_color = Color(1.0, 0.88, 0.36, 1.0)
	sb_h.shadow_color = Color(0.24, 0.86, 0.96, 0.4)
	sb_h.shadow_size = 4
	btn.add_theme_stylebox_override("hover", sb_h)

	var captured_idx: int = idx
	btn.mouse_entered.connect(func() -> void:
		_hovered_index = captured_idx
		var tw := btn.create_tween()
		tw.set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
		tw.tween_property(btn, "scale", Vector2(1.06, 1.06), 0.1)
		queue_redraw()
	)
	btn.mouse_exited.connect(func() -> void:
		if _hovered_index == captured_idx:
			_hovered_index = -1
		var tw := btn.create_tween()
		tw.set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
		tw.tween_property(btn, "scale", Vector2(1.0, 1.0), 0.1)
		queue_redraw()
	)

	return btn


func open_at(screen_pos: Vector2, context: Dictionary) -> void:
	if _anim_tween and _anim_tween.is_valid():
		_anim_tween.kill()

	_current_context = context.duplicate(true)
	_current_options = build_options_for_context(_current_context)
	_hovered_index = -1

	for b in _btn_nodes:
		var btn_ctrl := b as Control
		if is_instance_valid(btn_ctrl):
			btn_ctrl.queue_free()
	_btn_nodes.clear()

	var count: int = _current_options.size()
	var spoke_r: float = SPOKE_RADIUS if count <= 6 else (SPOKE_RADIUS + 32.0)
	var extent: float = spoke_r + 90.0
	custom_minimum_size = Vector2(extent * 2.0, extent * 2.0)
	size = custom_minimum_size
	_center_pos = Vector2(extent, extent)

	position = screen_pos - _center_pos
	visible = true
	mouse_filter = Control.MOUSE_FILTER_STOP
	modulate = Color(1, 1, 1, 0)
	_open_progress = 0.0

	var angles_deg: Array[float] = _get_spoke_angles(count)
	for i in range(count):
		var opt: Dictionary = _current_options[i] as Dictionary
		var ang: float = deg_to_rad(angles_deg[i])
		var dir := Vector2(cos(ang), sin(ang))
		var target_anchor := _center_pos + dir * spoke_r
		var btn := _make_swg_pill_btn(i, str(opt.get("label", opt.get("id", "Action"))))
		var bw: float = 156.0
		var bh: float = 24.0
		var target_pos := target_anchor - Vector2(bw * 0.5, bh * 0.5)
		var start_pos := _center_pos - Vector2(bw * 0.5, bh * 0.5)

		btn.position = start_pos
		btn.scale = Vector2(0.4, 0.4)
		btn.modulate = Color(1, 1, 1, 0)

		var captured_i: int = i
		btn.pressed.connect(func() -> void: trigger_option(captured_i))
		add_child(btn)
		_btn_nodes.append(btn)

	# Animation progressive Tween ouverture
	_anim_tween = create_tween()
	_anim_tween.set_parallel(true)
	_anim_tween.set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)

	# Fondu global du menu
	_anim_tween.tween_property(self, "modulate:a", 1.0, 0.12)
	_anim_tween.tween_method(func(val: float) -> void:
		_open_progress = val
		queue_redraw()
	, 0.0, 1.0, ANIM_DURATION)

	# Déploiement échelonné de chaque bouton pill SWG
	for i in range(_btn_nodes.size()):
		var btn := _btn_nodes[i] as Button
		var ang: float = deg_to_rad(angles_deg[i])
		var dir := Vector2(cos(ang), sin(ang))
		var target_anchor := _center_pos + dir * spoke_r
		var target_pos := target_anchor - Vector2(78.0, 12.0)
		var delay: float = float(i) * 0.02
		_anim_tween.tween_property(btn, "position", target_pos, ANIM_DURATION).set_delay(delay)
		_anim_tween.tween_property(btn, "scale", Vector2(1.0, 1.0), ANIM_DURATION).set_delay(delay)
		_anim_tween.tween_property(btn, "modulate:a", 1.0, 0.15).set_delay(delay)


func _draw() -> void:
	if not visible:
		return
	var c := _center_pos
	var ring_scale: float = lerp(0.5, 1.0, clampf(_open_progress * 1.2, 0.0, 1.0))
	var cur_ring_r: float = RING_RADIUS * ring_scale

	# Anneau réticulé central SWG (Holo-Teal)
	draw_circle(c, cur_ring_r, Color(0.02, 0.14, 0.18, 0.72 * _open_progress))
	draw_arc(c, cur_ring_r, 0.0, TAU, 48, Color(0.24, 0.88, 0.98, 0.95 * _open_progress), 2.0)
	draw_arc(c, maxf(1.0, cur_ring_r - 5.0), 0.0, TAU, 36, Color(0.18, 0.64, 0.76, 0.65 * _open_progress), 1.0)

	# Réticules cardinaux sur l'anneau
	for a_deg in [0.0, 90.0, 180.0, 270.0]:
		var a: float = deg_to_rad(float(a_deg))
		var d := Vector2(cos(a), sin(a))
		draw_line(c + d * (cur_ring_r - 7.0), c + d * (cur_ring_r + 4.0), Color(0.55, 0.96, 1.0, 0.9 * _open_progress), 1.5)

	# Rayons vectoriels reliant l'anneau central à chaque option radiale
	var count: int = _current_options.size()
	var spoke_r: float = SPOKE_RADIUS if count <= 6 else (SPOKE_RADIUS + 32.0)
	var angles_deg: Array[float] = _get_spoke_angles(count)
	for i in range(count):
		var ang: float = deg_to_rad(angles_deg[i])
		var dir := Vector2(cos(ang), sin(ang))
		var is_hovered: bool = (i == _hovered_index)

		var cur_spoke_len: float = lerp(cur_ring_r, spoke_r - 14.0, _open_progress)
		var p0: Vector2 = c + dir * cur_ring_r
		var p1: Vector2 = c + dir * cur_spoke_len

		var line_color := Color(1.0, 0.88, 0.36, 1.0) if is_hovered else Color(0.24, 0.86, 0.96, 0.85 * _open_progress)
		var line_width: float = 2.5 if is_hovered else 1.5
		draw_line(p0, p1, line_color, line_width)

		var dot_color := Color(1.0, 0.95, 0.5, 1.0) if is_hovered else Color(0.95, 0.82, 0.35, 1.0 * _open_progress)
		var dot_radius: float = 4.5 if is_hovered else 3.0
		draw_circle(p0, dot_radius, dot_color)

	# Libellé de cible central Holo SWG
	var font := ThemeDB.fallback_font
	if font and _open_progress > 0.4:
		var t_name: String = str(_current_context.get("name", "TARGET")).to_upper()
		if t_name.length() > 18:
			t_name = t_name.substr(0, 16) + ".."
		var text_color := Color(0.95, 0.92, 0.65, clampf((_open_progress - 0.4) / 0.6, 0.0, 1.0))
		draw_string(font, c + Vector2(-40, 4), t_name, HORIZONTAL_ALIGNMENT_CENTER, 80, 9, text_color)


func trigger_option(index: int) -> void:
	if index < 0 or index >= _current_options.size():
		return
	var opt: Dictionary = _current_options[index] as Dictionary
	var action_id: String = str(opt.get("id", ""))
	var ctx_copy: Dictionary = _current_context.duplicate(true)
	close_menu()
	radial_action_selected.emit(action_id, ctx_copy)


func close_menu() -> void:
	if _anim_tween and _anim_tween.is_valid():
		_anim_tween.kill()

	# Fermeture avec fondu rapide
	_anim_tween = create_tween()
	_anim_tween.set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	_anim_tween.tween_property(self, "modulate:a", 0.0, 0.08)
	_anim_tween.tween_callback(func() -> void:
		visible = false
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		_hovered_index = -1
		queue_redraw()
	)
