class_name AnatomyCasPanel
extends VBoxContainer
## Panneau CAS modulaire (Godot 4.6) pour peau faux-SSS et shape keys anatomiques `Body_*`.
## Reste volontairement indépendant du monolithe `studio_main.gd`.

const BODY_CATEGORY_ORDER: Array[String] = [
	"breast",
	"torso",
	"hips_buttocks",
	"stomach_pelvis",
	"digestive",
	"anatomy",
]

const CATEGORY_LABELS: Dictionary = {
	"breast": "Poitrine",
	"torso": "Torse & Taille",
	"hips_buttocks": "Hanches, Fessiers & Cuisses",
	"stomach_pelvis": "Ventre & Bassin",
	"digestive": "Digestion & Respiration",
	"anatomy": "Anatomie",
}

const MORPH_LABELS: Dictionary = {
	"Body_Bust_Incr": "Poitrine · Volume +",
	"Body_Bust_Decr": "Poitrine · Volume -",
	"Body_BreastHeight_Up": "Poitrine · Hauteur +",
	"Body_BreastHeight_Down": "Poitrine · Hauteur -",
	"Body_BreastDist_Incr": "Poitrine · Ecartement +",
	"Body_BreastDist_Decr": "Poitrine · Ecartement -",
	"Body_BreastPoint_Incr": "Poitrine · Projection +",
	"Body_BreastPoint_Decr": "Poitrine · Projection -",
	"Body_Waist_Incr": "Taille · Elargir",
	"Body_Waist_Decr": "Taille · Affiner",
	"Body_TorsoDepth_Incr": "Torse · Profondeur +",
	"Body_Hips_Incr": "Hanches · Largeur +",
	"Body_Hips_Decr": "Hanches · Largeur -",
	"Body_Buttocks_Incr": "Fessiers · Volume +",
	"Body_Buttocks_Decr": "Fessiers · Volume -",
	"Body_Thighs_Incr": "Cuisses · Volume +",
	"Body_Thighs_Decr": "Cuisses · Volume -",
	"Body_Stomach_Incr": "Ventre · Volume +",
	"Body_Pelvis_Curve_Incr": "Bassin · Courbe +",
	"Anat_Throat_Swallow": "Gorge · Déglutition",
	"Anat_Breathing_Chest": "Respiration · Poitrine",
	"Anat_Breathing_Belly": "Respiration · Ventre",
	"Anat_Stomach_Full": "Estomac · Remplissage",
	"Anat_Belly_Distend": "Ventre · Distension",
	"Anat_Pelvic_Relax": "Périnée · Relâchement",
	"Anat_Anal_Open": "Orifice anal · Corps",
	"Anat_Anal_Sphincter_Open": "Sphincter anal · Ouverture",
	"Anat_Anal_Dilate": "Anus · Dilatation",
	"Anat_Anal_Body_Dilate": "Périnée anal · Ouverture",
	"Anat_Vulva_Open": "Vulve · Ouverture",
	"Anat_Vulva_Swelling": "Vulve · Turgescence",
	"Anat_Vaginal_Dilate": "Vagin · Dilatation",
	"Anat_Canal_Depth": "Canal · Profondeur",
	"Anat_Pelvic_Depth_Bulge": "Bas-ventre · Pression",
	"Anat_Clit_Expose": "Clitoris · Exposition",
	"Anat_Phallus_Erect": "Phallus · Érection",
	"Anat_Phallus_Length": "Phallus · Longueur",
	"Anat_Phallus_Girth": "Phallus · Circonférence",
	"Anat_Phallus_Angle_Up": "Phallus · Angle haut",
	"Anat_Phallus_Angle_Down": "Phallus · Angle bas",
	"Anat_Scrotum_Hang": "Scrotum · Relâchement",
}

var _morph_ctrl: AvatarMorphController = null
var _skin_shader_mgr: SkinShaderManager = null
var _physio_ctrl: AvatarPhysiologyController = null
var _toast_cb: Callable = Callable()
var _actor_id: String = "1"
var _handle: VrmRuntimeLoader.AvatarHandle = null

var _chk_skin_sss: CheckButton = null
var _chk_uniform_body: CheckButton = null
var _chk_breathing: CheckButton = null
var _opt_skin_preset: OptionButton = null
var _morphs_box: VBoxContainer = null
var _sliders: Dictionary = {} # blendshape_name -> HSlider
var _value_labels: Dictionary = {} # blendshape_name -> Label
var _syncing_ui: bool = false


func setup(
	morph_ctrl: AvatarMorphController,
	skin_shader_mgr: SkinShaderManager,
	toast_cb: Callable = Callable(),
	physio_ctrl: AvatarPhysiologyController = null
) -> void:
	_morph_ctrl = morph_ctrl
	_skin_shader_mgr = skin_shader_mgr
	_physio_ctrl = physio_ctrl
	_toast_cb = toast_cb
	add_theme_constant_override("separation", 6)

	for c in get_children():
		c.queue_free()
	_sliders.clear()
	_value_labels.clear()

	# --- Section Peau Faux-SSS ---
	add_child(_make_section_title("PEAU FAUX-SSS (PBR)"))
	var skin_row := HBoxContainer.new()
	skin_row.add_theme_constant_override("separation", 6)
	add_child(skin_row)

	_chk_skin_sss = CheckButton.new()
	_chk_skin_sss.text = "Actif"
	_chk_skin_sss.toggled.connect(func(_on: bool) -> void: _on_skin_shader_ui_changed())
	skin_row.add_child(_chk_skin_sss)

	_opt_skin_preset = OptionButton.new()
	_opt_skin_preset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var presets: Array[String] = _skin_shader_mgr.list_presets() if _skin_shader_mgr != null else []
	var default_idx: int = 0
	for i in range(presets.size()):
		_opt_skin_preset.add_item(presets[i])
		if presets[i] == "realistic_warm":
			default_idx = i
	if _opt_skin_preset.item_count > 0:
		_opt_skin_preset.select(default_idx)
	_opt_skin_preset.item_selected.connect(func(_idx: int) -> void: _on_skin_shader_ui_changed())
	skin_row.add_child(_opt_skin_preset)

	_chk_uniform_body = CheckButton.new()
	_chk_uniform_body.text = "Peau corps unie (sans sous-vêt.)"
	_chk_uniform_body.toggled.connect(func(on: bool) -> void: _on_uniform_body_toggled(on))
	add_child(_chk_uniform_body)

	# --- Section Morphs Anatomiques (Body_*) ---
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 6)
	add_child(hdr)
	var lbl := _make_section_title("MORPHS ANATOMIQUES (Body_*)")
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hdr.add_child(lbl)

	var btn_reset := Button.new()
	btn_reset.text = "↺ Reset"
	btn_reset.pressed.connect(reset_body_morphs)
	hdr.add_child(btn_reset)

	_morphs_box = VBoxContainer.new()
	_morphs_box.add_theme_constant_override("separation", 4)
	add_child(_morphs_box)
	_show_empty_label("Aucun avatar actif.")

	# --- Section Physiologie & Digestion ---
	add_child(_make_section_title("PHYSIOLOGIE & DIGESTION"))
	_chk_breathing = CheckButton.new()
	_chk_breathing.text = "Respiration auto"
	_chk_breathing.button_pressed = true
	_chk_breathing.toggled.connect(func(on: bool) -> void:
		if not _syncing_ui and _physio_ctrl != null:
			_physio_ctrl.set_state(_actor_id, {"breathing_enabled": on})
	)
	add_child(_chk_breathing)

	var act_row := HBoxContainer.new()
	act_row.add_theme_constant_override("separation", 6)
	add_child(act_row)
	var btn_ing := Button.new()
	btn_ing.text = "🍎 Ingérer"
	btn_ing.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_ing.pressed.connect(func() -> void:
		if _physio_ctrl != null:
			_physio_ctrl.trigger_ingest(_actor_id, 0.35)
			_notify("Déglutition & remplissage estomac lancés")
	)
	act_row.add_child(btn_ing)
	var btn_el := Button.new()
	btn_el.text = "💨 Vidange"
	btn_el.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn_el.pressed.connect(func() -> void:
		if _physio_ctrl != null:
			_physio_ctrl.trigger_eliminate(_actor_id)
			_notify("Vidange digestive lancée")
	)
	act_row.add_child(btn_el)

	for spec in [
		["stomach_fill", "Estomac", 0.0, 1.0, 0.02],
		["bowel_load", "Transit", 0.0, 1.0, 0.02],
		["arousal", "Excitation / Érection", 0.0, 1.0, 0.02],
		["pelvic_open", "Ouverture pelvienne", 0.0, 1.0, 0.02],
		["anal_open", "Sphincter anal", 0.0, 1.0, 0.02],
		["vaginal_dilate", "Dilatation vaginale", 0.0, 1.0, 0.02],
		["anal_dilate", "Dilatation anale", 0.0, 1.0, 0.02],
		["canal_depth", "Profondeur canal", 0.0, 1.0, 0.02],
		["rhythm_bpm", "Rythme BPM", 0.0, 120.0, 2.0],
	]:
		var key: String = String(spec[0])
		var plbl := Label.new()
		plbl.text = String(spec[1])
		plbl.add_theme_font_size_override("font_size", 11)
		add_child(plbl)
		var psl := HSlider.new()
		psl.min_value = float(spec[2])
		psl.max_value = float(spec[3])
		psl.step = float(spec[4])
		var pkey: String = key
		psl.value_changed.connect(func(v: float) -> void:
			if not _syncing_ui and _physio_ctrl != null:
				_physio_ctrl.set_state(_actor_id, {pkey: v})
		)
		add_child(psl)

	var tgt_row := HBoxContainer.new()
	tgt_row.add_theme_constant_override("separation", 6)
	add_child(tgt_row)
	var tgt_lbl := Label.new()
	tgt_lbl.text = "Cible rythme :"
	tgt_lbl.add_theme_font_size_override("font_size", 11)
	tgt_row.add_child(tgt_lbl)
	var opt_tgt := OptionButton.new()
	opt_tgt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var targets: Array[String] = ["none", "vaginal", "anal", "both"]
	for t in targets:
		opt_tgt.add_item(t)
	opt_tgt.item_selected.connect(func(idx: int) -> void:
		if not _syncing_ui and _physio_ctrl != null:
			_physio_ctrl.set_state(_actor_id, {"rhythm_target": opt_tgt.get_item_text(idx)})
	)
	tgt_row.add_child(opt_tgt)


func refresh_for_actor(actor_id: String, handle: VrmRuntimeLoader.AvatarHandle) -> void:
	_actor_id = actor_id.strip_edges()
	if _actor_id == "":
		_actor_id = "1"
	_handle = handle

	_syncing_ui = true
	if _skin_shader_mgr != null and _chk_skin_sss != null and _opt_skin_preset != null:
		var actors_state: Dictionary = _skin_shader_mgr.get_state().get("actors", {})
		var st: Dictionary = actors_state.get(_actor_id, {})
		_chk_skin_sss.button_pressed = bool(st.get("enabled", false))
		var active_preset: String = String(st.get("preset", "realistic_warm"))
		for i in range(_opt_skin_preset.item_count):
			if _opt_skin_preset.get_item_text(i) == active_preset:
				_opt_skin_preset.select(i)
				break
		if _chk_uniform_body != null:
			var uni_state: Dictionary = _skin_shader_mgr.get_state().get("uniform_body", {})
			var ust: Dictionary = uni_state.get(_actor_id, {})
			_chk_uniform_body.button_pressed = bool(ust.get("enabled", false))
	_syncing_ui = false

	_clear_morphs_box()
	if _handle == null or _morph_ctrl == null:
		_show_empty_label("Aucun avatar actif.")
		return

	var info: Dictionary = _morph_ctrl.list_morphs(_handle)
	var categories: Dictionary = info.get("categories", {})
	var cur_bs: Dictionary = _morph_ctrl.get_actor_morphs(_actor_id).get("blendshapes", {})
	var built_count: int = 0

	for cat_key in BODY_CATEGORY_ORDER:
		var raw_items: Array = categories.get(cat_key, [])
		var items: Array[String] = []
		for item in raw_items:
			var bname: String = String(item)
			if bname.begins_with("Body_") or bname.begins_with("Anat_") or cat_key == "anatomy" or cat_key == "digestive":
				items.append(bname)
		if items.is_empty():
			continue

		var cat_lbl := Label.new()
		cat_lbl.text = String(CATEGORY_LABELS.get(cat_key, cat_key)).to_upper()
		cat_lbl.add_theme_color_override("font_color", Color(0.35, 0.85, 1.0))
		cat_lbl.add_theme_font_size_override("font_size", 11)
		_morphs_box.add_child(cat_lbl)

		for bname in items:
			var cur_val: float = clampf(float(cur_bs.get(bname, 0.0)), 0.0, 1.0)
			var val_lbl := Label.new()
			val_lbl.text = "%s : %d%%" % [_pretty_label(bname), int(round(cur_val * 100.0))]
			val_lbl.add_theme_font_size_override("font_size", 11)
			_morphs_box.add_child(val_lbl)

			var sl := HSlider.new()
			sl.min_value = 0.0
			sl.max_value = 1.0
			sl.step = 0.02
			sl.value = cur_val
			var bn: String = bname
			sl.value_changed.connect(func(v: float) -> void: _on_morph_slider_changed(bn, v))
			_morphs_box.add_child(sl)

			_sliders[bname] = sl
			_value_labels[bname] = val_lbl
			built_count += 1

	if built_count == 0:
		_show_empty_label("Aucun morph Body_* sur ce modele (utiliser *_StudioHD.vrm).")


func get_slider_count() -> int:
	return _sliders.size()


func set_body_morph_from_ui(bname: String, val: float) -> bool:
	if not _sliders.has(bname):
		return false
	var clamped: float = clampf(val, 0.0, 1.0)
	var sl: HSlider = _sliders[bname] as HSlider
	sl.value = clamped
	# En headless certains signaux ne se propagent qu'au changement : forcer la synchro si identique
	_on_morph_slider_changed(bname, clamped)
	return true


func set_skin_preset_from_ui(enabled: bool, preset_id: String) -> Dictionary:
	if _skin_shader_mgr == null:
		return {"ok": false, "error": "skin_shader_mgr absent"}
	_syncing_ui = true
	if _opt_skin_preset != null:
		for i in range(_opt_skin_preset.item_count):
			if _opt_skin_preset.get_item_text(i) == preset_id:
				_opt_skin_preset.select(i)
				break
	if _chk_skin_sss != null:
		_chk_skin_sss.button_pressed = enabled
	_syncing_ui = false
	return _skin_shader_mgr.set_skin_shader(_actor_id, _handle, enabled, preset_id)


func set_uniform_body_from_ui(enabled: bool) -> Dictionary:
	if _skin_shader_mgr == null:
		return {"ok": false, "error": "skin_shader_mgr absent"}
	_syncing_ui = true
	if _chk_uniform_body != null:
		_chk_uniform_body.button_pressed = enabled
	_syncing_ui = false
	return _skin_shader_mgr.set_uniform_body_skin(_actor_id, _handle, enabled)


func _on_uniform_body_toggled(on: bool) -> void:
	if _syncing_ui or _skin_shader_mgr == null or _handle == null:
		return
	var res: Dictionary = _skin_shader_mgr.set_uniform_body_skin(_actor_id, _handle, on)
	if bool(res.get("ok", false)):
		_notify("Peau corps unie : %s" % ("ON" if on else "OFF"))


func reset_body_morphs() -> void:
	if _sliders.is_empty():
		return
	var reset_map: Dictionary = {}
	_syncing_ui = true
	for k in _sliders.keys():
		var bname: String = String(k)
		reset_map[bname] = 0.0
		var sl: HSlider = _sliders[bname] as HSlider
		if sl != null:
			sl.value = 0.0
		var vl: Label = _value_labels.get(bname) as Label
		if vl != null:
			vl.text = "%s : 0%%" % _pretty_label(bname)
	_syncing_ui = false
	if _morph_ctrl != null and _handle != null:
		_morph_ctrl.set_morphs(_actor_id, _handle, reset_map, {})
	_notify("Morphs Body_* reinitialises")


func _on_morph_slider_changed(bname: String, val: float) -> void:
	if _syncing_ui:
		return
	var clamped: float = clampf(val, 0.0, 1.0)
	var vl: Label = _value_labels.get(bname) as Label
	if vl != null:
		vl.text = "%s : %d%%" % [_pretty_label(bname), int(round(clamped * 100.0))]
	if _morph_ctrl != null and _handle != null:
		_morph_ctrl.set_morphs(_actor_id, _handle, {bname: clamped}, {})


func _on_skin_shader_ui_changed() -> void:
	if _syncing_ui or _skin_shader_mgr == null or _handle == null:
		return
	var enabled: bool = _chk_skin_sss != null and _chk_skin_sss.button_pressed
	var preset_id: String = "realistic_warm"
	if _opt_skin_preset != null and _opt_skin_preset.selected >= 0:
		preset_id = _opt_skin_preset.get_item_text(_opt_skin_preset.selected)
	var res: Dictionary = _skin_shader_mgr.set_skin_shader(_actor_id, _handle, enabled, preset_id)
	if bool(res.get("ok", false)):
		_notify("Peau faux-SSS : %s" % (preset_id if enabled else "OFF"))


func _clear_morphs_box() -> void:
	if _morphs_box != null:
		for c in _morphs_box.get_children():
			c.queue_free()
	_sliders.clear()
	_value_labels.clear()


func _show_empty_label(msg: String) -> void:
	if _morphs_box == null:
		return
	var lbl := Label.new()
	lbl.text = msg
	lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lbl.add_theme_color_override("font_color", Color(0.62, 0.68, 0.78))
	lbl.add_theme_font_size_override("font_size", 11)
	_morphs_box.add_child(lbl)


func _pretty_label(bname: String) -> String:
	if MORPH_LABELS.has(bname):
		return String(MORPH_LABELS[bname])
	return bname.trim_prefix("Body_").trim_prefix("Anat_").replace("_", " ")


func _make_section_title(text: String) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.add_theme_color_override("font_color", Color(0.45, 0.90, 1.0))
	lbl.add_theme_font_size_override("font_size", 12)
	return lbl


func _notify(msg: String) -> void:
	if _toast_cb.is_valid():
		_toast_cb.call(msg)
