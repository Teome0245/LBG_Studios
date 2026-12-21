class_name WardrobeManager
extends RefCounted
## Gestionnaire garde-robe modulaire, accessoires osseux, matériaux PBR & profils CAS v2 (Godot 4.6).

const VALID_SLOTS: Array[String] = ["head", "neck", "chest", "leftHand", "rightHand", "hips"]
const VALID_ZONES: Array[String] = ["skin", "hair", "outfit", "accent"]

const ACCESSORIES_GLB_DIR: String = "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/accessories"
const BUILTIN_GLB_FILES: Dictionary = {
	"builtin:cyber_visor": "cyber_visor_v2.glb",
	"builtin:tech_collar": "tech_collar.glb",
	"builtin:shoulder_rig": "shoulder_rig.glb",
	"builtin:holo_wrist": "holo_wrist.glb",
	"builtin:utility_belt": "utility_belt.glb",
	"builtin:studio_headset": "studio_headset.glb",
}

const LIA_WARDROBE_PRESETS: Dictionary = {
	"android_raw": {
		"label": "Androïde brut (Drop 21h30)",
		"description": "Peau cybernétique cyan brute sans équipement",
		"slots": {},
		"materials": {
			"outfit": {"albedo_color": "#0d1824", "roughness": 0.25, "metallic": 0.65, "emission_energy": 0.9, "emission_color": "#0de6ff"},
			"accent": {"albedo_color": "#0de6ff", "emission_energy": 1.8, "emission_color": "#0de6ff"},
		},
	},
	"techwear_cyber": {
		"label": "Techwear Cyber LBG",
		"description": "Harnais ouvert carbone + visière et col LED cyan laissant apparaître la peau cybernétique",
		"slots": {
			"head": "builtin:cyber_visor",
			"neck": "builtin:tech_collar",
			"chest": "builtin:shoulder_rig",
			"hips": "builtin:utility_belt",
		},
		"materials": {
			"outfit": {"albedo_color": "#12161f", "roughness": 0.45, "metallic": 0.40, "emission_energy": 1.1, "emission_color": "#0de6ff"},
		},
	},
	"studio_engineer": {
		"label": "Ingénieure Studio",
		"description": "Micro-casque LBG, harnais léger et holo-console poignet",
		"slots": {
			"head": "builtin:studio_headset",
			"chest": "builtin:shoulder_rig",
			"leftHand": "builtin:holo_wrist",
			"hips": "builtin:utility_belt",
		},
		"materials": {
			"outfit": {"albedo_color": "#1b2230", "roughness": 0.50, "metallic": 0.25, "emission_energy": 0.7, "emission_color": "#0de6ff"},
		},
	},
	"stealth_night": {
		"label": "Stealth Nocturne",
		"description": "Carbone mat discret et accents cyan tamisés",
		"slots": {
			"head": "builtin:cyber_visor",
			"neck": "builtin:tech_collar",
			"rightHand": "builtin:holo_wrist",
		},
		"materials": {
			"outfit": {"albedo_color": "#0a0c10", "roughness": 0.65, "metallic": 0.30, "emission_energy": 0.35, "emission_color": "#09a8cc"},
		},
	},
}

var _equipped: Dictionary = {} # actor_id -> Dictionary(slot -> {meta, attachment_node})
var _materials: Dictionary = {} # actor_id -> Dictionary(zone -> params)
var _mesh_vis: Dictionary = {} # actor_id -> Dictionary(mesh_name -> bool)


static func _to_vec3(raw: Variant) -> Vector3:
	if raw is Vector3:
		return raw
	if raw is Array:
		var arr: Array = raw
		if arr.size() >= 3:
			return Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
	return Vector3.ZERO


static func _add_acc_part(
	parent: Node3D,
	mesh: Mesh,
	mat: Material,
	pos: Vector3,
	rot_deg: Vector3 = Vector3.ZERO
) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.position = pos
	mi.rotation_degrees = rot_deg
	parent.add_child(mi)
	return mi


static func _build_builtin_accessory(kind: String) -> Node3D:
	var root := Node3D.new()
	root.name = "Acc_" + kind.replace(":", "_")
	var gold := StandardMaterial3D.new()
	gold.albedo_color = Color(0.92, 0.74, 0.28)
	gold.metallic = 0.85
	gold.roughness = 0.22
	var carbon := StandardMaterial3D.new()
	carbon.albedo_color = Color(0.08, 0.09, 0.12)
	carbon.metallic = 0.35
	carbon.roughness = 0.45
	var neon := StandardMaterial3D.new()
	neon.albedo_color = Color(0.05, 0.90, 1.0)
	neon.emission_enabled = true
	neon.emission = Color(0.05, 0.90, 1.0)
	neon.emission_energy_multiplier = 2.2
	var visor_mat := StandardMaterial3D.new()
	visor_mat.albedo_color = Color(0.05, 0.90, 1.0, 0.48)
	visor_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	visor_mat.emission_enabled = true
	visor_mat.emission = Color(0.05, 0.90, 1.0)
	visor_mat.emission_energy_multiplier = 1.6

	match kind:
		"builtin:glasses":
			for sx in [-0.032, 0.032]:
				var bx := BoxMesh.new()
				bx.size = Vector3(0.052, 0.026, 0.008)
				_add_acc_part(root, bx, neon, Vector3(sx, 0.04, 0.11))
		"builtin:crown":
			var tor := TorusMesh.new()
			tor.inner_radius = 0.075
			tor.outer_radius = 0.095
			_add_acc_part(root, tor, gold, Vector3(0.0, 0.16, 0.0))
		"builtin:necklace":
			var tor_n := TorusMesh.new()
			tor_n.inner_radius = 0.065
			tor_n.outer_radius = 0.082
			_add_acc_part(root, tor_n, gold, Vector3(0.0, 0.02, 0.01))
		"builtin:cyber_visor":
			var frame := BoxMesh.new()
			frame.size = Vector3(0.145, 0.016, 0.045)
			_add_acc_part(root, frame, carbon, Vector3(0.0, 0.055, 0.105))
			var shield := BoxMesh.new()
			shield.size = Vector3(0.138, 0.036, 0.012)
			_add_acc_part(root, shield, visor_mat, Vector3(0.0, 0.040, 0.122))
			for sx in [-0.074, 0.074]:
				var temple := BoxMesh.new()
				temple.size = Vector3(0.010, 0.016, 0.090)
				_add_acc_part(root, temple, carbon, Vector3(sx, 0.050, 0.065))
		"builtin:tech_collar":
			var collar := CylinderMesh.new()
			collar.top_radius = 0.072
			collar.bottom_radius = 0.082
			collar.height = 0.048
			_add_acc_part(root, collar, carbon, Vector3(0.0, 0.018, 0.0))
			var led_ring := TorusMesh.new()
			led_ring.inner_radius = 0.069
			led_ring.outer_radius = 0.075
			_add_acc_part(root, led_ring, neon, Vector3(0.0, 0.041, 0.0))
		"builtin:shoulder_rig":
			for sx in [-0.175, 0.175]:
				var pad := BoxMesh.new()
				pad.size = Vector3(0.085, 0.028, 0.115)
				_add_acc_part(root, pad, carbon, Vector3(sx, 0.115, 0.0), Vector3(0.0, 0.0, -12.0 * signf(sx)))
				var strap := BoxMesh.new()
				strap.size = Vector3(0.022, 0.120, 0.095)
				_add_acc_part(root, strap, carbon, Vector3(sx * 0.65, 0.060, 0.0))
			var spine_mod := BoxMesh.new()
			spine_mod.size = Vector3(0.070, 0.140, 0.028)
			_add_acc_part(root, spine_mod, carbon, Vector3(0.0, 0.050, -0.105))
			var spine_led := BoxMesh.new()
			spine_led.size = Vector3(0.014, 0.105, 0.010)
			_add_acc_part(root, spine_led, neon, Vector3(0.0, 0.052, -0.118))
		"builtin:holo_wrist":
			var cuff := CylinderMesh.new()
			cuff.top_radius = 0.036
			cuff.bottom_radius = 0.038
			cuff.height = 0.055
			_add_acc_part(root, cuff, carbon, Vector3(0.0, 0.0, 0.0))
			var screen := BoxMesh.new()
			screen.size = Vector3(0.048, 0.032, 0.008)
			_add_acc_part(root, screen, neon, Vector3(0.0, 0.0, 0.042), Vector3(-18.0, 0.0, 0.0))
		"builtin:utility_belt":
			var belt := CylinderMesh.new()
			belt.top_radius = 0.128
			belt.bottom_radius = 0.132
			belt.height = 0.044
			_add_acc_part(root, belt, carbon, Vector3(0.0, 0.020, 0.0))
			var buckle := BoxMesh.new()
			buckle.size = Vector3(0.054, 0.032, 0.014)
			_add_acc_part(root, buckle, neon, Vector3(0.0, 0.020, 0.134))
			for sx in [-0.136, 0.136]:
				var pouch := BoxMesh.new()
				pouch.size = Vector3(0.026, 0.058, 0.068)
				_add_acc_part(root, pouch, carbon, Vector3(sx, 0.010, 0.012))
		"builtin:studio_headset":
			var band := TorusMesh.new()
			band.inner_radius = 0.088
			band.outer_radius = 0.098
			_add_acc_part(root, band, carbon, Vector3(0.0, 0.110, -0.010), Vector3(90.0, 0.0, 0.0))
			for sx in [-0.096, 0.096]:
				var cup := CylinderMesh.new()
				cup.top_radius = 0.028
				cup.bottom_radius = 0.028
				cup.height = 0.020
				_add_acc_part(root, cup, carbon, Vector3(sx, 0.035, 0.0), Vector3(0.0, 0.0, 90.0))
			var boom := BoxMesh.new()
			boom.size = Vector3(0.006, 0.006, 0.095)
			_add_acc_part(root, boom, carbon, Vector3(-0.082, 0.005, 0.048), Vector3(12.0, -25.0, 0.0))
			var mic_tip := BoxMesh.new()
			mic_tip.size = Vector3(0.012, 0.012, 0.016)
			_add_acc_part(root, mic_tip, neon, Vector3(-0.058, -0.005, 0.092))
		_:
			var cyl := CylinderMesh.new()
			cyl.top_radius = 0.04
			cyl.bottom_radius = 0.04
			cyl.height = 0.012
			_add_acc_part(root, cyl, neon, Vector3(0.06, 0.04, 0.11), Vector3(90.0, 0.0, 0.0))
	return root


func equip_item(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	slot: String,
	asset_path: String,
	offset: Vector3 = Vector3.ZERO,
	rot_deg: Vector3 = Vector3.ZERO,
	item_scale: float = 1.0
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var sl: String = slot.strip_edges()
	var path_s: String = asset_path.strip_edges()
	if aid == "" or not VALID_SLOTS.has(sl):
		return {"ok": false, "error": "slot invalide (attendu: head|neck|chest|leftHand|rightHand|hips)"}
	if path_s == "":
		return {"ok": false, "error": "asset_path requis"}

	unequip_item(aid, sl)

	var attach_node: BoneAttachment3D = null
	if h != null and h.skeleton != null and h.bones.has(sl):
		var bidx: int = int(h.bones[sl])
		var bone_name: String = h.skeleton.get_bone_name(bidx)
		var item_node: Node3D = null
		if BUILTIN_GLB_FILES.has(path_s):
			var glb_path: String = ACCESSORIES_GLB_DIR.path_join(String(BUILTIN_GLB_FILES[path_s]))
			if FileAccess.file_exists(glb_path):
				item_node = PropRuntimeLoader.load_prop(glb_path, sl)
		if item_node == null:
			item_node = _build_builtin_accessory(path_s) if path_s.begins_with("builtin:") else PropRuntimeLoader.load_prop(path_s, sl)
		if item_node == null:
			return {"ok": false, "error": "accessoire introuvable: " + path_s}
		attach_node = BoneAttachment3D.new()
		attach_node.name = "Wardrobe_%s_%s" % [aid, sl]
		attach_node.bone_name = bone_name
		item_node.position = offset
		item_node.rotation_degrees = rot_deg
		var sc: float = clampf(item_scale, 0.1, 4.0)
		item_node.scale = Vector3(sc, sc, sc)
		attach_node.add_child(item_node)
		h.skeleton.add_child(attach_node)

	if not _equipped.has(aid):
		_equipped[aid] = {}
	var actor_eq: Dictionary = _equipped[aid]
	var meta: Dictionary = {
		"slot": sl,
		"asset_path": path_s,
		"offset": [offset.x, offset.y, offset.z],
		"rot_deg": [rot_deg.x, rot_deg.y, rot_deg.z],
		"scale": clampf(item_scale, 0.1, 4.0),
	}
	actor_eq[sl] = {"meta": meta, "node": attach_node}
	_equipped[aid] = actor_eq
	return {"ok": true, "actor_id": aid, "slot": sl, "item": meta}


func unequip_item(actor_id: String, slot: String) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var sl: String = slot.strip_edges()
	if not _equipped.has(aid):
		return {"ok": true, "removed": false}
	var actor_eq: Dictionary = _equipped[aid]
	if not actor_eq.has(sl):
		return {"ok": true, "removed": false}
	var rec: Dictionary = actor_eq[sl]
	var node: Variant = rec.get("node", null)
	if node is Node and is_instance_valid(node):
		(node as Node).queue_free()
	actor_eq.erase(sl)
	_equipped[aid] = actor_eq
	return {"ok": true, "removed": true, "actor_id": aid, "slot": sl}


func set_mesh_visibility(actor_id: String, h: VrmRuntimeLoader.AvatarHandle, mesh_name: String, visible: bool) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var mname: String = mesh_name.strip_edges()
	if mname == "":
		return {"ok": false, "error": "mesh_name requis"}
	if not _mesh_vis.has(aid):
		_mesh_vis[aid] = {}
	var vis_map: Dictionary = _mesh_vis[aid]
	vis_map[mname] = visible
	_mesh_vis[aid] = vis_map
	var matched: int = 0
	if h != null and h.model_node != null:
		var m_low: String = mname.to_lower()
		for m in h.model_node.find_children("*", "MeshInstance3D", true, false):
			var mi: MeshInstance3D = m as MeshInstance3D
			if mi != null and mi.name.to_lower().contains(m_low):
				mi.visible = visible
				matched += 1
	return {"ok": true, "actor_id": aid, "mesh_name": mname, "visible": visible, "matched": matched}


func set_material_params(actor_id: String, h: VrmRuntimeLoader.AvatarHandle, zone: String, params: Dictionary) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var z: String = zone.strip_edges().to_lower()
	if not VALID_ZONES.has(z):
		return {"ok": false, "error": "zone invalide (attendu: skin|hair|outfit|accent)"}
	if not _materials.has(aid):
		_materials[aid] = {}
	var zmap: Dictionary = _materials[aid]
	var merged: Dictionary = (zmap.get(z, {}) as Dictionary).duplicate()
	for k in params.keys():
		merged[String(k)] = params[k]
	zmap[z] = merged
	_materials[aid] = zmap

	var mats_updated: int = 0
	if h != null:
		var targets: Array[StandardMaterial3D] = _resolve_zone_materials(h, z)
		for mat in targets:
			_apply_params_to_material(mat, merged)
			mats_updated += 1
	return {"ok": true, "actor_id": aid, "zone": z, "materials_updated": mats_updated, "params": merged}


func _resolve_zone_materials(h: VrmRuntimeLoader.AvatarHandle, zone: String) -> Array[StandardMaterial3D]:
	var out: Array[StandardMaterial3D] = []
	if zone == "hair":
		return h.hair_materials
	if zone == "outfit" or zone == "accent":
		return h.body_materials
	if zone == "skin" and h.model_node != null:
		for mi in h.face_meshes:
			if mi != null and mi.mesh != null:
				for s in range(mi.mesh.get_surface_count()):
					var m: Material = mi.get_active_material(s)
					if m is StandardMaterial3D:
						out.append(m as StandardMaterial3D)
	return out


static func _apply_params_to_material(mat: StandardMaterial3D, params: Dictionary) -> void:
	if mat == null:
		return
	if params.has("albedo_color"):
		var raw_c: Variant = params["albedo_color"]
		if raw_c is Color:
			mat.albedo_color = raw_c as Color
		else:
			mat.albedo_color = Color.html(String(raw_c))
	if params.has("roughness"):
		mat.roughness = clampf(float(params["roughness"]), 0.02, 1.0)
	if params.has("metallic"):
		mat.metallic = clampf(float(params["metallic"]), 0.0, 1.0)
	if params.has("emission_energy"):
		var ee: float = clampf(float(params["emission_energy"]), 0.0, 8.0)
		mat.emission_enabled = ee > 0.0
		mat.emission_energy_multiplier = ee
		if params.has("emission_color"):
			mat.emission = Color.html(String(params["emission_color"]))
		elif mat.emission == Color.BLACK and ee > 0.0:
			mat.emission = mat.albedo_color


func save_avatar_profile(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	morph_ctrl: RefCounted,
	profile_name: String,
	base_dir: String = "user://profiles"
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var pname: String = profile_name.strip_edges().replace("/", "_").replace("..", "_")
	if pname == "":
		return {"ok": false, "error": "profile_name requis"}
	var eq_out: Dictionary = {}
	if _equipped.has(aid):
		var actor_eq: Dictionary = _equipped[aid]
		for sl in actor_eq.keys():
			var rec: Dictionary = actor_eq[sl]
			eq_out[String(sl)] = (rec.get("meta", {}) as Dictionary).duplicate(true)
	var morphs_data: Dictionary = morph_ctrl.call("get_actor_morphs", aid) if morph_ctrl != null else {}
	var payload: Dictionary = {
		"version": 2,
		"profile_name": pname,
		"avatar_file": h.filename if h != null else "",
		"morphs": morphs_data,
		"equipped": eq_out,
		"materials": (_materials.get(aid, {}) as Dictionary).duplicate(true),
		"mesh_visibility": (_mesh_vis.get(aid, {}) as Dictionary).duplicate(true),
	}
	DirAccess.make_dir_recursive_absolute(base_dir)
	var fpath: String = base_dir.path_join(pname + ".cas.json")
	var fh: FileAccess = FileAccess.open(fpath, FileAccess.WRITE)
	if fh == null:
		return {"ok": false, "error": "Impossible d'écrire le profil: " + fpath}
	fh.store_string(JSON.stringify(payload, "\t"))
	fh.close()
	return {"ok": true, "path": fpath, "profile_name": pname}


func load_avatar_profile(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	morph_ctrl: RefCounted,
	profile_name: String,
	base_dir: String = "user://profiles"
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var pname: String = profile_name.strip_edges().replace("/", "_").replace("..", "_")
	var fpath: String = base_dir.path_join(pname + ".cas.json")
	if not FileAccess.file_exists(fpath):
		return {"ok": false, "error": "Profil introuvable: " + fpath}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(fpath))
	if not (parsed is Dictionary):
		return {"ok": false, "error": "JSON profil CAS v2 invalide"}
	var data: Dictionary = parsed

	for sl in VALID_SLOTS:
		unequip_item(aid, sl)

	if morph_ctrl != null and data.get("morphs") is Dictionary:
		var md: Dictionary = data["morphs"]
		var bs: Dictionary = md.get("blendshapes", {}) if md.get("blendshapes") is Dictionary else {}
		var sc: Dictionary = md.get("bone_scales", {}) if md.get("bone_scales") is Dictionary else {}
		morph_ctrl.call("reset_morphs", aid, h)
		morph_ctrl.call("set_morphs", aid, h, bs, sc)

	if data.get("materials") is Dictionary:
		var mats: Dictionary = data["materials"]
		for z in mats.keys():
			if mats[z] is Dictionary:
				set_material_params(aid, h, String(z), mats[z] as Dictionary)

	if data.get("equipped") is Dictionary:
		var eq: Dictionary = data["equipped"]
		for sl in eq.keys():
			if eq[sl] is Dictionary:
				var it: Dictionary = eq[sl]
				equip_item(
					aid, h, String(sl), String(it.get("asset_path", "")),
					_to_vec3(it.get("offset", [0.0, 0.0, 0.0])),
					_to_vec3(it.get("rot_deg", [0.0, 0.0, 0.0])),
					float(it.get("scale", 1.0))
				)

	if data.get("mesh_visibility") is Dictionary:
		var mv: Dictionary = data["mesh_visibility"]
		for mn in mv.keys():
			set_mesh_visibility(aid, h, String(mn), bool(mv[mn]))

	return {"ok": true, "actor_id": aid, "profile_name": pname, "path": fpath}


func get_actor_wardrobe(actor_id: String) -> Dictionary:
	var eq_meta: Dictionary = {}
	if _equipped.has(actor_id):
		var actor_eq: Dictionary = _equipped[actor_id]
		for sl in actor_eq.keys():
			var rec: Dictionary = actor_eq[sl]
			eq_meta[String(sl)] = rec.get("meta", {})
	return {
		"equipped": eq_meta,
		"materials": _materials.get(actor_id, {}),
		"mesh_visibility": _mesh_vis.get(actor_id, {}),
	}


func list_wardrobe_presets() -> Dictionary:
	var presets_out: Dictionary = {}
	for key in LIA_WARDROBE_PRESETS.keys():
		var spec: Dictionary = LIA_WARDROBE_PRESETS[key]
		presets_out[String(key)] = {
			"label": String(spec.get("label", key)),
			"description": String(spec.get("description", "")),
			"slots": (spec.get("slots", {}) as Dictionary).duplicate(true),
		}
	return {"ok": true, "presets": presets_out}


func apply_wardrobe_preset(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	preset_name: String
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	var preset_key: String = preset_name.strip_edges()
	if aid == "":
		return {"ok": false, "error": "actor_id requis"}
	if not LIA_WARDROBE_PRESETS.has(preset_key):
		return {"ok": false, "error": "preset inconnu: " + preset_key}

	for sl in VALID_SLOTS:
		unequip_item(aid, sl)

	var spec: Dictionary = LIA_WARDROBE_PRESETS[preset_key]
	var mats_raw: Variant = spec.get("materials", {})
	if mats_raw is Dictionary:
		var mats_map: Dictionary = mats_raw as Dictionary
		for zone in mats_map.keys():
			if mats_map[zone] is Dictionary:
				set_material_params(aid, h, String(zone), (mats_map[zone] as Dictionary).duplicate(true))

	var equipped_slots: Array[String] = []
	var slots_raw: Variant = spec.get("slots", {})
	if slots_raw is Dictionary:
		var slots_map: Dictionary = slots_raw as Dictionary
		for sl in slots_map.keys():
			var asset_path: String = String(slots_map[sl]).strip_edges()
			if asset_path == "":
				continue
			var eq_res: Dictionary = equip_item(aid, h, String(sl), asset_path)
			if not bool(eq_res.get("ok", false)):
				return eq_res
			equipped_slots.append(String(sl))

	return {
		"ok": true,
		"actor_id": aid,
		"preset": preset_key,
		"label": String(spec.get("label", preset_key)),
		"equipped_slots": equipped_slots,
	}


func get_state() -> Dictionary:
	return {
		"actors_with_wardrobe": _equipped.keys(),
		"actors_with_materials": _materials.keys(),
	}
