class_name StudioRemoteServer
extends Node
## Serveur HTTP/1.1 JSON non bloquant embarqué pour le pilotage 3D temps réel par Gladys.
## Routes :
##   GET  /health  -> état du service
##   GET  /state   -> état complet de la scène 3D (via state_provider)
##   POST /command -> exécution d'une commande ou d'un batch (via command_handler)

var port: int = 8790
var bind_address: String = "0.0.0.0"
var auth_token: String = ""
var command_handler: Callable = Callable()
var state_provider: Callable = Callable()

var _server := TCPServer.new()
var _listening: bool = false
var _clients: Array[Dictionary] = []

const MAX_BODY_BYTES := 65536
const CLIENT_IDLE_TIMEOUT_MS := 3000

func _ready() -> void:
	var env_tok := OS.get_environment("LBG_STUDIO_TOKEN").strip_edges()
	if env_tok != "":
		auth_token = env_tok

func _exit_tree() -> void:
	stop_server()

func start_server(bind_port: int = 8790) -> bool:
	stop_server()
	port = bind_port
	var err := _server.listen(port, bind_address)
	if err != OK:
		push_warning("StudioRemoteServer: port %d occupé ou indisponible (err=%d)" % [port, err])
		_listening = false
		return false
	_listening = true
	return true

func stop_server() -> void:
	for c in _clients:
		var peer: StreamPeerTCP = c.get("peer")
		if peer != null:
			peer.disconnect_from_host()
	_clients.clear()
	if _listening:
		_server.stop()
		_listening = false

func is_listening() -> bool:
	return _listening

func _process(_delta: float) -> void:
	if not _listening:
		return
	while _server.is_connection_available():
		var peer := _server.take_connection()
		if peer != null:
			peer.set_no_delay(true)
			_clients.append({
				"peer": peer,
				"buf": PackedByteArray(),
				"created_ms": Time.get_ticks_msec(),
			})

	var now_ms := Time.get_ticks_msec()
	var keep: Array[Dictionary] = []
	for c in _clients:
		var peer: StreamPeerTCP = c["peer"]
		peer.poll()
		var st := peer.get_status()
		if st == StreamPeerTCP.STATUS_NONE or st == StreamPeerTCP.STATUS_ERROR:
			continue
		var avail := peer.get_available_bytes()
		if avail > 0:
			var chunk := peer.get_data(mini(avail, MAX_BODY_BYTES))
			if chunk[0] == OK and chunk[1] is PackedByteArray:
				var buf: PackedByteArray = c["buf"]
				buf.append_array(chunk[1])
				c["buf"] = buf
		var handled := _try_process_client(c)
		if handled:
			peer.disconnect_from_host()
			continue
		if now_ms - int(c["created_ms"]) > CLIENT_IDLE_TIMEOUT_MS:
			peer.disconnect_from_host()
			continue
		keep.append(c)
	_clients = keep

func _try_process_client(c: Dictionary) -> bool:
	var buf: PackedByteArray = c["buf"]
	if buf.size() > MAX_BODY_BYTES + 8192:
		_send_json(c["peer"], 413, {"ok": false, "error": "Payload too large"})
		return true

	var raw_str := buf.get_string_from_utf8()
	var hdr_end := raw_str.find("\r\n\r\n")
	if hdr_end < 0:
		return false

	var header_block := raw_str.substr(0, hdr_end)
	var lines := header_block.split("\r\n")
	if lines.is_empty():
		_send_json(c["peer"], 400, {"ok": false, "error": "Empty HTTP request"})
		return true

	var req_parts := lines[0].split(" ")
	if req_parts.size() < 2:
		_send_json(c["peer"], 400, {"ok": false, "error": "Malformed request line"})
		return true

	var method := req_parts[0].to_upper()
	var full_path := req_parts[1]
	var path := full_path.split("?")[0]

	var headers: Dictionary = {}
	for i in range(1, lines.size()):
		var colon := lines[i].find(":")
		if colon > 0:
			var hk := lines[i].substr(0, colon).strip_edges().to_lower()
			var hv := lines[i].substr(colon + 1).strip_edges()
			headers[hk] = hv

	var content_len := int(String(headers.get("content-length", "0")).to_int())
	if content_len > MAX_BODY_BYTES:
		_send_json(c["peer"], 413, {"ok": false, "error": "Content-Length exceeds limit"})
		return true

	# Calcul exact de l'offset octet après \r\n\r\n
	var sep_bytes := "\r\n\r\n".to_utf8_buffer()
	var hdr_byte_end := _find_bytes(buf, sep_bytes)
	if hdr_byte_end < 0:
		return false
	var body_start := hdr_byte_end + 4
	if buf.size() - body_start < content_len:
		return false

	var body_bytes := buf.slice(body_start, body_start + content_len)
	var body_str := body_bytes.get_string_from_utf8()
	_dispatch_http(c["peer"], method, path, headers, body_str)
	return true

func _find_bytes(haystack: PackedByteArray, needle: PackedByteArray) -> int:
	if needle.is_empty() or haystack.size() < needle.size():
		return -1
	var limit := haystack.size() - needle.size() + 1
	for i in range(limit):
		var matched := true
		for j in range(needle.size()):
			if haystack[i + j] != needle[j]:
				matched = false
				break
		if matched:
			return i
	return -1

func _dispatch_http(peer: StreamPeerTCP, method: String, path: String, headers: Dictionary, body_str: String) -> void:
	if method == "OPTIONS":
		_send_raw(peer, 204, "No Content", "")
		return

	if auth_token != "":
		var provided := String(headers.get("x-studio-token", "")).strip_edges()
		if provided != auth_token:
			_send_json(peer, 401, {"ok": false, "error": "Unauthorized: invalid X-Studio-Token"})
			return

	if method == "GET" and path == "/health":
		_send_json(peer, 200, {
			"ok": true,
			"service": "lbg_avatar_studio_godot",
			"port": port,
		})
		return

	if method == "GET" and path == "/state":
		if state_provider.is_valid():
			var st = state_provider.call()
			if st is Dictionary:
				_send_json(peer, 200, st)
				return
		_send_json(peer, 503, {"ok": false, "error": "state_provider unavailable"})
		return

	if method == "POST" and path == "/command":
		var parsed = JSON.parse_string(body_str)
		if not (parsed is Dictionary):
			_send_json(peer, 400, {"ok": false, "error": "Invalid JSON body (object expected)"})
			return
		if command_handler.is_valid():
			var res = command_handler.call(parsed)
			if res is Dictionary:
				_send_json(peer, 200, res)
				return
		_send_json(peer, 503, {"ok": false, "error": "command_handler unavailable"})
		return

	_send_json(peer, 404, {"ok": false, "error": "Not found: %s %s" % [method, path]})

func _send_json(peer: StreamPeerTCP, status_code: int, payload: Dictionary) -> void:
	var reason := "OK"
	match status_code:
		400: reason = "Bad Request"
		401: reason = "Unauthorized"
		404: reason = "Not Found"
		413: reason = "Payload Too Large"
		503: reason = "Service Unavailable"
	_send_raw(peer, status_code, reason, JSON.stringify(payload))

func _send_raw(peer: StreamPeerTCP, status_code: int, reason: String, body: String) -> void:
	var body_bytes := body.to_utf8_buffer()
	var hdr := (
		"HTTP/1.1 %d %s\r\n" % [status_code, reason]
		+ "Content-Type: application/json; charset=utf-8\r\n"
		+ "Content-Length: %d\r\n" % body_bytes.size()
		+ "Access-Control-Allow-Origin: *\r\n"
		+ "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
		+ "Access-Control-Allow-Headers: Content-Type, X-Studio-Token\r\n"
		+ "Connection: close\r\n\r\n"
	)
	var packet := hdr.to_utf8_buffer()
	packet.append_array(body_bytes)
	peer.put_data(packet)
