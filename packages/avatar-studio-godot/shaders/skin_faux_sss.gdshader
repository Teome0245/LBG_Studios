shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

uniform vec4 albedo_color : source_color = vec4(1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, repeat_enable;
uniform float use_albedo_texture : hint_range(0.0, 1.0) = 0.0;

uniform sampler2D normal_texture : hint_normal, filter_linear_mipmap, repeat_enable;
uniform float use_normal_texture : hint_range(0.0, 1.0) = 0.0;
uniform float normal_scale : hint_range(0.0, 2.0) = 1.0;

uniform sampler2D roughness_texture : hint_roughness_g, filter_linear_mipmap, repeat_enable;
uniform float use_roughness_texture : hint_range(0.0, 1.0) = 0.0;
uniform float roughness_value : hint_range(0.05, 1.0) = 0.42;
uniform float specular_value : hint_range(0.0, 1.0) = 0.55;

uniform vec4 sss_color : source_color = vec4(0.95, 0.36, 0.25, 1.0);
uniform float sss_strength : hint_range(0.0, 1.0) = 0.38;
uniform float wrap_amount : hint_range(0.0, 0.8) = 0.35;
uniform float rim_strength : hint_range(0.0, 0.6) = 0.16;

void fragment() {
	vec3 base_col = albedo_color.rgb;
	if (use_albedo_texture > 0.5) {
		base_col *= texture(albedo_texture, UV).rgb;
	}
	ALBEDO = base_col;

	float rough = roughness_value;
	if (use_roughness_texture > 0.5) {
		rough *= texture(roughness_texture, UV).g;
	}
	ROUGHNESS = clamp(rough, 0.05, 1.0);
	SPECULAR = clamp(specular_value, 0.0, 1.0);

	if (use_normal_texture > 0.5) {
		NORMAL_MAP = texture(normal_texture, UV).rgb;
		NORMAL_MAP_DEPTH = normal_scale;
	}
}

void light() {
	vec3 n = normalize(NORMAL);
	vec3 l = normalize(LIGHT);
	vec3 v = normalize(VIEW);

	float ndotl = dot(n, l);
	float wrap = clamp((ndotl + wrap_amount) / (1.0 + wrap_amount), 0.0, 1.0);
	float sss_band = smoothstep(-wrap_amount, 0.25, ndotl) * (1.0 - smoothstep(0.15, 0.75, ndotl)) * sss_strength;
	float rim = pow(1.0 - clamp(dot(n, v), 0.0, 1.0), 3.0) * rim_strength * clamp(wrap + 0.15, 0.0, 1.0);

	vec3 light_term = LIGHT_COLOR * ATTENUATION;
	DIFFUSE_LIGHT += ALBEDO * wrap * light_term / 3.14159265;
	DIFFUSE_LIGHT += sss_color.rgb * ALBEDO * sss_band * light_term;
	DIFFUSE_LIGHT += sss_color.rgb * rim * light_term * 0.65;

	vec3 h = normalize(l + v);
	float ndoth = max(dot(n, h), 0.0);
	float spec_pow = mix(96.0, 8.0, ROUGHNESS * ROUGHNESS);
	float spec = pow(ndoth, spec_pow) * max(ndotl, 0.0) * clamp(specular_value, 0.0, 1.0) * (1.0 - ROUGHNESS * 0.65);
	SPECULAR_LIGHT += spec * light_term * 0.35;
}
