class_name StudioApiClient
extends Node
## Client HTTP asynchrone connecté au serveur LBG Avatar Studio (.143:8090)
## avec repli automatique sur les fichiers locaux du monorepo en mode hors-ligne/CI.

signal models_loaded(models: Array)
signal sequence_loaded(seq: Dictionary)
signal sequence_saved(ok: bool, message: String)
signal vrm_bytes_loaded(filename: String, bytes: PackedByteArray)
signal audio_loaded(stream: AudioStreamWAV)
signal status_changed(text: String, online: bool)

const DEFAULT_BASE_URL := "http://192.168.0.143:8090"

const LOCAL_AVATAR_DIRS := [
	"/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/avatars",
	"/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm",
	"A:/LBG_Studios/tools/studio_content_engine/assets/avatars",
	"A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm",
]
const LOCAL_SEQUENCE_PATH := "/home/lbg/projects/LBG_Studios/tools/studio_content_engine/config/active_choreography.json"
const LOCAL_AUDIO_PATH := "/home/lbg/projects/LBG_Studios/tools/studio_content_engine/output/lia_tiktok_7710865158939102486/tiktok_master_stereo.wav"

var base_url: String = DEFAULT_BASE_URL
var is_online: bool = false

static func default_sequence() -> Dictionary:
	return {
		"track_id": "aeysa_viking_95bpm",
		"duration": 20.04,
		"bpm": 95,
		"motions": [
			{"start": 0.0, "end": 20.04, "file": "Aeysa Viking Live (IK 95 BPM).pose"},
		],
		"cameras": [
			{"start": 0.0, "end": 5.6, "preset": "shot1_34", "name": "3/4 Plein Pied"},
			{"start": 5.6, "end": 8.0, "preset": "shot2_back", "name": "Vue de Dos Public"},
			{"start": 8.0, "end": 13.77, "preset": "shot3_profile", "name": "Profil Micro"},
			{"start": 13.77, "end": 20.04, "preset": "shot4_front", "name": "Face Caméra"},
		],
		"expressions": [
			{"start": 0.0, "end": 8.0, "preset": "diva", "name": "Diva Live"},
			{"start": 8.0, "end": 20.04, "preset": "climax", "name": "Climax Vocal"},
		],
	}

func fetch_models() -> void:
	var req := HTTPRequest.new()
	req.timeout = 4.0
	add_child(req)
	req.request_completed.connect(func(_res: int, code: int, _hdr: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if code == 200:
			var parsed = JSON.parse_string(body.get_string_from_utf8())
			if parsed is Dictionary and parsed.has("models") and parsed["models"] is Array:
				is_online = true
				status_changed.emit(".143:8090 ONLINE", true)
				models_loaded.emit(_normalize_models_array(parsed["models"]))
				return
		is_online = false
		status_changed.emit("LOCAL OFFLINE", false)
		models_loaded.emit(_scan_local_models())
	)
	var err := req.request(base_url + "/api/models")
	if err != OK:
		req.queue_free()
		is_online = false
		status_changed.emit("LOCAL OFFLINE", false)
		models_loaded.emit(_scan_local_models())

func fetch_sequence() -> void:
	var req := HTTPRequest.new()
	req.timeout = 4.0
	add_child(req)
	req.request_completed.connect(func(_res: int, code: int, _hdr: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if code == 200:
			var parsed = JSON.parse_string(body.get_string_from_utf8())
			if parsed is Dictionary and parsed.has("motions"):
				is_online = true
				status_changed.emit(".143:8090 ONLINE", true)
				sequence_loaded.emit(parsed)
				return
		sequence_loaded.emit(_load_local_sequence())
	)
	var err := req.request(base_url + "/api/choreo/sequence")
	if err != OK:
		req.queue_free()
		sequence_loaded.emit(_load_local_sequence())

func save_sequence(seq: Dictionary) -> void:
	var payload := JSON.stringify(seq, "  ")
	var req := HTTPRequest.new()
	req.timeout = 5.0
	add_child(req)
	req.request_completed.connect(func(_res: int, code: int, _hdr: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if code == 200:
			is_online = true
			status_changed.emit(".143:8090 ONLINE", true)
			sequence_saved.emit(true, "Séquence sauvegardée sur .143:8090")
		else:
			var local_ok := _save_local_sequence(payload)
			if local_ok:
				sequence_saved.emit(true, "Sauvé localement (serveur HTTP %d)" % code)
			else:
				sequence_saved.emit(false, "Échec sauvegarde (HTTP %d)" % code)
	)
	var headers := PackedStringArray(["Content-Type: application/json"])
	var err := req.request(base_url + "/api/choreo/sequence", headers, HTTPClient.METHOD_POST, payload)
	if err != OK:
		req.queue_free()
		var local_ok := _save_local_sequence(payload)
		sequence_saved.emit(local_ok, "Sauvé localement (hors-ligne)" if local_ok else "Échec requête POST")

func fetch_vrm(filename: String) -> void:
	var local_path := find_local_vrm_path(filename)
	if local_path != "":
		var bytes := FileAccess.get_file_as_bytes(local_path)
		if bytes.size() > 0:
			vrm_bytes_loaded.emit(filename, bytes)
			return

	var req := HTTPRequest.new()
	req.timeout = 20.0
	add_child(req)
	req.request_completed.connect(func(_res: int, code: int, _hdr: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if code == 200 and body.size() > 0:
			is_online = true
			status_changed.emit(".143:8090 ONLINE", true)
			vrm_bytes_loaded.emit(filename, body)
		else:
			push_warning("[StudioApiClient] VRM introuvable: %s (HTTP %d)" % [filename, code])
	)
	var err := req.request(base_url + "/overlay/vrm/" + filename.uri_encode())
	if err != OK:
		req.queue_free()
		push_warning("[StudioApiClient] Requête VRM échouée (%d) pour %s" % [err, filename])

func fetch_audio_aeysa() -> void:
	if FileAccess.file_exists(LOCAL_AUDIO_PATH):
		var bytes := FileAccess.get_file_as_bytes(LOCAL_AUDIO_PATH)
		var stream := parse_wav_bytes(bytes)
		if stream != null:
			audio_loaded.emit(stream)
			return

	var req := HTTPRequest.new()
	req.timeout = 12.0
	add_child(req)
	req.request_completed.connect(func(_res: int, code: int, _hdr: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if code == 200 and body.size() > 44:
			var stream := parse_wav_bytes(body)
			if stream != null:
				audio_loaded.emit(stream)
	)
	var err := req.request(base_url + "/api/choreo/audio_aeysa")
	if err != OK:
		req.queue_free()

static func find_local_vrm_path(filename: String) -> String:
	var safe := filename.get_file()
	for d in LOCAL_AVATAR_DIRS:
		var cand: String = d.path_join(safe)
		if FileAccess.file_exists(cand):
			return cand
	return ""

static func parse_wav_bytes(bytes: PackedByteArray) -> AudioStreamWAV:
	if bytes.size() < 44:
		return null
	if bytes.slice(0, 4).get_string_from_ascii() != "RIFF" or bytes.slice(8, 12).get_string_from_ascii() != "WAVE":
		return null

	var channels := 2
	var sample_rate := 44100
	var bits_per_sample := 16
	var data_bytes := PackedByteArray()

	var pos := 12
	while pos + 8 <= bytes.size():
		var chunk_id := bytes.slice(pos, pos + 4).get_string_from_ascii()
		var chunk_size := bytes.decode_u32(pos + 4)
		var payload_start := pos + 8
		var payload_end := mini(payload_start + int(chunk_size), bytes.size())

		if chunk_id == "fmt " and payload_start + 16 <= payload_end:
			channels = int(bytes.decode_u16(payload_start + 2))
			sample_rate = int(bytes.decode_u32(payload_start + 4))
			bits_per_sample = int(bytes.decode_u16(payload_start + 14))
		elif chunk_id == "data":
			data_bytes = bytes.slice(payload_start, payload_end)

		var step := int(chunk_size) + (int(chunk_size) & 1)
		pos = payload_start + step
		if step <= 0:
			break

	if data_bytes.is_empty():
		return null

	var wav := AudioStreamWAV.new()
	wav.mix_rate = sample_rate
	wav.stereo = (channels >= 2)
	if bits_per_sample == 8:
		wav.format = AudioStreamWAV.FORMAT_8_BITS
	else:
		wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.data = data_bytes
	return wav

func _normalize_models_array(raw: Array) -> Array[String]:
	var names: Array[String] = []
	for item in raw:
		var fname := ""
		if item is String:
			fname = item.get_file()
		elif item is Dictionary:
			fname = String(item.get("filename", item.get("name", item.get("id", "")))).get_file()
		if fname != "" and not names.has(fname):
			names.append(fname)
	if names.is_empty():
		return _scan_local_models()
	return names

func _scan_local_models() -> Array[String]:
	var names: Array[String] = []
	for d in LOCAL_AVATAR_DIRS:
		var dir := DirAccess.open(d)
		if dir == null:
			continue
		dir.list_dir_begin()
		var fn := dir.get_next()
		while fn != "":
			if not dir.current_is_dir():
				var low := fn.to_lower()
				if (low.ends_with(".vrm") or low.ends_with(".glb")) and not names.has(fn):
					names.append(fn)
			fn = dir.get_next()
		dir.list_dir_end()
	names.sort()
	if names.has("Compagnon.vrm"):
		names.erase("Compagnon.vrm")
		names.push_front("Compagnon.vrm")
	return names

func _load_local_sequence() -> Dictionary:
	if FileAccess.file_exists(LOCAL_SEQUENCE_PATH):
		var txt := FileAccess.get_file_as_string(LOCAL_SEQUENCE_PATH)
		var parsed = JSON.parse_string(txt)
		if parsed is Dictionary and parsed.has("motions"):
			return parsed
	return default_sequence()

func _save_local_sequence(payload: String) -> bool:
	var dir_path := LOCAL_SEQUENCE_PATH.get_base_dir()
	DirAccess.make_dir_recursive_absolute(dir_path)
	var f := FileAccess.open(LOCAL_SEQUENCE_PATH, FileAccess.WRITE)
	if f == null:
		return false
	f.store_string(payload + "\n")
	f.close()
	return true
