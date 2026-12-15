class_name WardrobeManager
extends RefCounted
## Gestionnaire garde-robe modulaire, accessoires osseux, matériaux PBR & profils CAS v2 (Godot 4.6).

const VALID_SLOTS: Array[String] = ["head", "neck", "chest", "leftHand", "rightHand", "hips"]
const VALID_ZONES: Array[String] = ["skin", "hair", "outfit", "accent"]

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


static func _build_builtin_accessory(kind: String) -> Node3D:
	var root := Node3D.new()
	root.name = "Acc_" + kind.replace(":", "_")
	var gold := StandardMaterial3D.new()
	gold.albedo_color = Color(0.92, 0.74, 0.28)
	gold.metallic = 0.85
	gold.roughness = 0.22
	var neon := StandardMaterial3D.new()
	neon.albedo_color = Color(0.05, 0.90, 1.0)
	neon.emission_enabled = true
	neon.emission = Color(0.05, 0.90, 1.0)
	neon.emission_energy_multiplier = 2.2

	match kind:
		"builtin:glasses":
			for sx in [-0.032, 0.032]:
				var lens := MeshInstance3D.new()
				var bx := BoxMesh.new()
				bx.size = Vector3(0.052, 0.026, 0.008)
				lens.mesh = bx
				lens.position = Vector3(sx, 0.04, 0.11)
				lens.material_override = neon
				root.add_child(lens)
		"builtin:crown":
			var ring := MeshInstance3D.new()
			var tor := TorusMesh.new()
			tor.inner_radius = 0.075
			tor.outer_radius = 0.095
			ring.mesh = tor
			ring.position = Vector3(0.0, 0.16, 0.0)
			ring.material_override = gold
			root.add_child(ring)
		"builtin:necklace":
			var neck := MeshInstance3D.new()
			var tor := TorusMesh.new()
			tor.inner_radius = 0.065
			tor.outer_radius = 0.082
			neck.mesh = tor
			neck.position = Vector3(0.0, 0.02, 0.01)
			neck.material_override = gold
			root.add_child(neck)
		_:
			var badge := MeshInstance3D.new()
			var cyl := CylinderMesh.new()
			cyl.top_radius = 0.04
			cyl.bottom_radius = 0.04
			cyl.height = 0.012
			badge.mesh = cyl
			badge.rotation_degrees = Vector3(90.0, 0.0, 0.0)
			badge.position = Vector3(0.06, 0.04, 0.11)
			badge.material_override = neon
			root.add_child(badge)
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
		var item_node: Node3D = _build_builtin_accessory(path_s) if path_s.begins_with("builtin:") else PropRuntimeLoader.load_prop(path_s, sl)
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


func get_state() -> Dictionary:
	return {
		"actors_with_wardrobe": _equipped.keys(),
		"actors_with_materials": _materials.keys(),
	}
