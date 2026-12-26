# planet_catalog.gd — Catalogue canon des 5 mondes du Lore LBG (docs/lore/planets/)
# Inclut dimensions sphériques, biomes, sites, soleils (simples/binaires), lunes, géante gazeuse & anneau orbital.
extends RefCounted
class_name PlanetCatalog

const PLANET_ORDER: Array[String] = [
	"scrapaltai",
	"arvandor",
	"khar_zuun",
	"mor_valoth",
	"terre_one",
]

const PLANETS: Dictionary = {
	"scrapaltai": {
		"id": "scrapaltai",
		"name": "Scrapaltaï",
		"subtitle": "Le Berceau de Fer et de Sable",
		"capital": "Lost Heaven",
		"biome": "desert_scrap",
		"seed": 2468787,
		"circumference_m": 128000.0,
		"radius_m": 128000.0 / TAU,
		"gravity": 18.0,
		"has_ocean": false,
		"orbital_ring": false,
		"texture_path": "res://assets/maps/scrapaltai_planet.jpg",
		"map_json_path": "res://assets/maps/scrapaltai_planet_map.json",
		"default_xz": Vector2(4749.0, -737.0),
		"sky_ground": Color(0.84, 0.62, 0.39),
		"fog_color": Color(0.86, 0.65, 0.42),
		"fog_density": 0.00018,
		"atmo_color": Color(0.95, 0.60, 0.28, 0.18),
		"ambient_color": Color(0.86, 0.70, 0.54),
		"ambient_energy": 0.65,
		"globe_color": Color(0.82, 0.56, 0.32),
		"suns": [
			{
				"name": "Tatoo I",
				"color": Color(1.0, 0.94, 0.78),
				"energy": 1.45,
				"angular_radius": 0.042,
				"dir": Vector3(0.55, 0.62, -0.56),
			},
			{
				"name": "Tatoo II",
				"color": Color(1.0, 0.72, 0.42),
				"energy": 0.45,
				"angular_radius": 0.028,
				"dir": Vector3(0.68, 0.50, -0.53),
			},
		],
		"moons": [
			{
				"name": "Séléné-Ferraille",
				"color": Color(0.82, 0.66, 0.50),
				"angular_radius": 0.055,
				"dir": Vector3(-0.48, 0.52, -0.70),
				"orbit_speed": 0.008,
			},
			{
				"name": "Aube-Cendre",
				"color": Color(0.68, 0.70, 0.74),
				"angular_radius": 0.030,
				"dir": Vector3(-0.22, 0.78, 0.58),
				"orbit_speed": 0.015,
			},
		],
		"sites": [],
	},
	"arvandor": {
		"id": "arvandor",
		"name": "Arvandor",
		"subtitle": "Le Joyau Émeraude",
		"capital": "Theed-sur-Mer",
		"biome": "emerald_ocean",
		"seed": 104201,
		"circumference_m": 128000.0,
		"radius_m": 128000.0 / TAU,
		"gravity": 18.0,
		"has_ocean": true,
		"orbital_ring": false,
		"texture_path": "",
		"map_json_path": "",
		"default_xz": Vector2(2000.0, 1200.0),
		"sky_ground": Color(0.48, 0.76, 0.94),
		"fog_color": Color(0.66, 0.85, 0.96),
		"fog_density": 0.00014,
		"atmo_color": Color(0.35, 0.72, 1.0, 0.20),
		"ambient_color": Color(0.76, 0.88, 0.95),
		"ambient_energy": 0.72,
		"globe_color": Color(0.24, 0.68, 0.56),
		"suns": [
			{
				"name": "Sol-Arvandor",
				"color": Color(1.0, 0.98, 0.88),
				"energy": 1.65,
				"angular_radius": 0.046,
				"dir": Vector3(0.42, 0.72, -0.55),
			},
		],
		"moons": [
			{
				"name": "Nacre",
				"color": Color(0.86, 0.91, 0.98),
				"angular_radius": 0.048,
				"dir": Vector3(-0.56, 0.48, -0.67),
				"orbit_speed": 0.009,
			},
		],
		"sites": [
			{"id": "site:theed_sur_mer", "label": "Theed-sur-Mer", "role": "hub_joueur", "x": 2000.0, "z": 1200.0},
			{"id": "site:cascades_arvandor", "label": "Cascades d'Arvandor", "role": "landmark", "x": -9500.0, "z": 6800.0},
			{"id": "site:bassins_royaux", "label": "Bassins Royaux", "role": "village", "x": 14500.0, "z": -7400.0},
			{"id": "site:cercle_diplomates", "label": "Cercle des Diplomates", "role": "capital", "x": -18000.0, "z": -12000.0},
		],
	},
	"khar_zuun": {
		"id": "khar_zuun",
		"name": "Khar'Zuun",
		"subtitle": "La Lune des Arbres Titans",
		"capital": "Canopée Haute",
		"biome": "titan_canopy",
		"seed": 309811,
		"circumference_m": 80000.0,
		"radius_m": 80000.0 / TAU,
		"gravity": 15.2,
		"has_ocean": false,
		"orbital_ring": false,
		"texture_path": "",
		"map_json_path": "",
		"default_xz": Vector2(0.0, 0.0),
		"sky_ground": Color(0.38, 0.56, 0.49),
		"fog_color": Color(0.46, 0.62, 0.55),
		"fog_density": 0.00024,
		"atmo_color": Color(0.28, 0.62, 0.46, 0.22),
		"ambient_color": Color(0.62, 0.78, 0.64),
		"ambient_energy": 0.66,
		"globe_color": Color(0.22, 0.48, 0.30),
		"suns": [
			{
				"name": "Étoile-Sylve",
				"color": Color(1.0, 0.94, 0.76),
				"energy": 1.38,
				"angular_radius": 0.036,
				"dir": Vector3(0.62, 0.56, -0.55),
			},
		],
		"gas_giant": {
			"name": "Tana-Prime",
			"color": Color(0.86, 0.64, 0.44),
			"band_color": Color(0.56, 0.44, 0.62),
			"ring_color": Color(0.92, 0.82, 0.66, 0.55),
			"angular_radius": 0.22,
			"dir": Vector3(-0.35, 0.46, -0.82),
		},
		"moons": [
			{
				"name": "Vespera",
				"color": Color(0.64, 0.76, 0.68),
				"angular_radius": 0.038,
				"dir": Vector3(0.32, 0.68, 0.66),
				"orbit_speed": 0.011,
			},
		],
		"sites": [
			{"id": "site:canopee_haute", "label": "Canopée Haute", "role": "hub_joueur", "x": 0.0, "z": 0.0},
			{"id": "site:passerelles_canopee", "label": "Passerelles de la Canopée", "role": "village", "x": 11000.0, "z": 8000.0},
			{"id": "site:sous_bois_obscur", "label": "Le Sous-Bois Obscur", "role": "outpost", "x": -14000.0, "z": -6000.0},
			{"id": "site:sanctuaire_gardiens", "label": "Sanctuaire des Gardiens", "role": "landmark", "x": 6500.0, "z": -15500.0},
		],
	},
	"mor_valoth": {
		"id": "mor_valoth",
		"name": "Mor-Valoth",
		"subtitle": "Le Monde des Brumes Carmin",
		"capital": "Bastion des Cendres",
		"biome": "crimson_badlands",
		"seed": 666404,
		"circumference_m": 112000.0,
		"radius_m": 112000.0 / TAU,
		"gravity": 19.2,
		"has_ocean": false,
		"orbital_ring": false,
		"texture_path": "",
		"map_json_path": "",
		"default_xz": Vector2(-3000.0, 2000.0),
		"sky_ground": Color(0.42, 0.11, 0.11),
		"fog_color": Color(0.55, 0.16, 0.14),
		"fog_density": 0.00028,
		"atmo_color": Color(0.88, 0.18, 0.14, 0.24),
		"ambient_color": Color(0.82, 0.34, 0.30),
		"ambient_energy": 0.56,
		"globe_color": Color(0.56, 0.16, 0.14),
		"suns": [
			{
				"name": "Naine-Écarlate",
				"color": Color(1.0, 0.42, 0.28),
				"energy": 1.35,
				"angular_radius": 0.068,
				"dir": Vector3(0.48, 0.44, -0.76),
			},
		],
		"moons": [
			{
				"name": "Cendre I",
				"color": Color(0.42, 0.36, 0.38),
				"angular_radius": 0.044,
				"dir": Vector3(-0.62, 0.58, -0.53),
				"orbit_speed": 0.012,
			},
			{
				"name": "Cendre II",
				"color": Color(0.32, 0.28, 0.30),
				"angular_radius": 0.026,
				"dir": Vector3(0.18, 0.80, 0.57),
				"orbit_speed": 0.020,
			},
		],
		"sites": [
			{"id": "site:bastion_cendres", "label": "Bastion des Cendres", "role": "hub_joueur", "x": -3000.0, "z": 2000.0},
			{"id": "site:gouffre_ecarlate", "label": "Le Gouffre Écarlate", "role": "landmark", "x": 12000.0, "z": -9500.0},
			{"id": "site:laboratoires_enfouis", "label": "Laboratoires Enfouis", "role": "outpost", "x": -16000.0, "z": -8000.0},
			{"id": "site:citadelle_brumes", "label": "Citadelle des Brumes", "role": "capital", "x": 8500.0, "z": 16500.0},
		],
	},
	"terre_one": {
		"id": "terre_one",
		"name": "Terre-One",
		"subtitle": "Le Berceau Naval et Industriel",
		"capital": "Coronet-Port",
		"biome": "temperate_naval",
		"seed": 777101,
		"circumference_m": 144000.0,
		"radius_m": 144000.0 / TAU,
		"gravity": 18.0,
		"has_ocean": true,
		"orbital_ring": true,
		"texture_path": "",
		"map_json_path": "",
		"default_xz": Vector2(1500.0, -2500.0),
		"sky_ground": Color(0.46, 0.66, 0.86),
		"fog_color": Color(0.62, 0.76, 0.88),
		"fog_density": 0.00014,
		"atmo_color": Color(0.38, 0.64, 0.98, 0.20),
		"ambient_color": Color(0.78, 0.84, 0.92),
		"ambient_energy": 0.70,
		"globe_color": Color(0.34, 0.52, 0.70),
		"suns": [
			{
				"name": "Helios-One",
				"color": Color(1.0, 0.97, 0.90),
				"energy": 1.60,
				"angular_radius": 0.044,
				"dir": Vector3(0.50, 0.68, -0.54),
			},
		],
		"moons": [
			{
				"name": "Forge-Luna",
				"color": Color(0.70, 0.74, 0.80),
				"angular_radius": 0.042,
				"dir": Vector3(-0.44, 0.58, -0.68),
				"orbit_speed": 0.010,
			},
		],
		"sites": [
			{"id": "site:coronet_port", "label": "Coronet-Port", "role": "hub_joueur", "x": 1500.0, "z": -2500.0},
			{"id": "site:chantiers_flottants", "label": "Chantiers Flottants", "role": "landmark", "x": -11500.0, "z": 10000.0},
			{"id": "site:academie_navale", "label": "Académie Navale", "role": "village", "x": 16000.0, "z": 6000.0},
			{"id": "site:spacioport_central", "label": "Spacioport Central", "role": "capital", "x": -8000.0, "z": -14500.0},
		],
	},
}


static func get_planet_ids() -> Array[String]:
	var out: Array[String] = []
	for pid in PLANET_ORDER:
		out.append(pid)
	return out


static func get_planet(planet_id: String) -> Dictionary:
	var key: String = planet_id.to_lower().strip_edges()
	if PLANETS.has(key):
		return PLANETS[key]
	return PLANETS["scrapaltai"]


static func format_celestial_badge(planet_def: Dictionary) -> String:
	var suns_n: int = (planet_def.get("suns", []) as Array).size()
	var moons_n: int = (planet_def.get("moons", []) as Array).size()
	var parts: Array[String] = []
	parts.append("%d Soleil%s" % [suns_n, "s" if suns_n > 1 else ""])
	if moons_n > 0:
		parts.append("%d Lune%s" % [moons_n, "s" if moons_n > 1 else ""])
	if planet_def.has("gas_giant"):
		var gg: Dictionary = planet_def["gas_giant"]
		parts.append("Géante %s" % str(gg.get("name", "")))
	if bool(planet_def.get("orbital_ring", false)):
		parts.append("Anneau Orbital")
	return " · ".join(parts)
