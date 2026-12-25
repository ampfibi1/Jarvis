// The water between the ball and the JARVIS window (door.py). It follows water.glsl, whose
// first part stands before this one. As a ball both look the same.
uniform vec2 u_half;      // half of its width and height
uniform float u_corner;   // how round its corners are
uniform float u_scale;    // pixels of the screen per 96-dpi pixel
uniform float u_box;      // 0: a ball, 1: the window
uniform float u_loose;    // how much its edge moves
uniform float u_push;     // how far the water has streamed from the middle to the sides
uniform float u_hole;     // 0: full of water, 1: only the border
uniform float u_fade;     // 1: nothing left

// Height of the spread water. It wells up in the middle and streams away from it: up at the
// top, down at the bottom, to the left on the left and to the right on the right.
float stream(vec2 p) {
  vec2 q = p / mix(vec2(min(u_half.x, u_half.y)), u_half, 0.55);
  float far = length(q) + 0.02;
  vec2 way = q / far;
  float bend = 0.35 * sin(far * 4.0 - u_push * 3.0 + way.x * 2.0);
  way = turn(bend * 0.5) * way;
  float run = log(far + 0.30) * 1.15 - u_push * 0.62;  // the same water, further out
  float currents = wave(vec3(way.x * 0.95, run, way.y * 0.95 + 0.3));
  vec2 at = p / (150.0 * u_scale);
  float ripples = wave(vec3(at * 0.8, 0.4 + 0.3 * u_push));
  return mix(ripples, 0.80 * currents + 0.34 * ripples, smoothstep(0.10, 0.65, far));
}
void main() {
  vec2 p = gl_FragCoord.xy / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  p -= u_middle;
  float small = min(u_half.x, u_half.y);
  // It stops being a ball while it is still nearly round, so that no second outline shows.
  float spread = smoothstep(1.02, 1.35, u_half.x / u_half.y);
  spread = max(spread, smoothstep(0.1, 0.5, u_box));
  vec4 col = vec4(0.0);
  if (spread < 1.0) {
    col = ball(p / u_half, small * u_unit);
    col.rgb *= col.a;
  }
  if (spread > 0.0) {
    vec2 at = p / (105.0 * u_scale);
    float t = u_clock;
    float waves = 0.6 * sin(at.x * 1.7 + t * 5.0) * cos(at.y * 1.3 - t * 3.0) + 0.4 * sin(at.y * 2.9 + at.x * 1.1 + t * 7.0);
    vec2 d = abs(p) - u_half + u_corner;
    float loose = min(8.0 * u_scale, small * 0.09) * u_loose;
    float depth = u_corner + loose * (waves - 0.3) - length(max(d, 0.0)) - min(max(d.x, d.y), 0.0);
    // Round towards its edge, also at the corners
    float rim = min(small, 90.0 * u_scale), bend = max(u_corner, rim);
    d = abs(p) - u_half + bend;
    float lies = bend - length(max(d, 0.0)) - min(max(d.x, d.y), 0.0);
    float l = clamp(1.0 - lies / rim, 0.0, 1.0), z = sqrt(1.0 - l * l);
    vec2 side = max(d.x, d.y) > 0.0 ? max(d, 0.0) : (d.x > d.y ? vec2(1, 0) : vec2(0, 1));
    vec2 to = vec2(p.x < 0.0 ? -1.0 : 1.0, p.y < 0.0 ? -1.0 : 1.0);
    vec3 body = vec3(normalize(side + 0.0001) * to * l, z);
    float e = min(5.0 * u_scale, small * 0.05), h = stream(p);
    vec2 up = vec2(stream(p + vec2(e, 0)) - h, stream(p + vec2(0, e)) - h) / e;
    up *= min(90.0 * u_scale, small);
    vec3 n = normalize(vec3(body.xy * mix(0.8, 0.15, smoothstep(0.7, 1.0, u_box)), max(body.z, 0.3)) - vec3(0.19 * up, 0.0));
    vec4 sheet = look(n, body, h, -h, 0.30 + 0.45 * z);
    sheet.a = mix(sheet.a, 1.0, smoothstep(0.70, 0.98, u_box));  // the window comes unseen
    sheet = mix(sheet, vec4(vec3(1.0, 0.68, 0.20) * (0.38 + 0.75 * dot(sheet.rgb, vec3(0.3, 0.4, 0.3))), sheet.a), u_asks * smoothstep(0.30, 0.90, l));
    sheet.a *= smoothstep(0.0, 1.0, mix(depth * u_unit / 2.2 + 0.2, depth * u_unit + 0.5, smoothstep(0.7, 1.0, u_box)));
    // Then it streams off to the sides and leaves only the border
    float open = step(0.0001, u_hole), soft = mix(34.0, 6.0, u_hole) * u_scale;
    float wide = mix(small * 1.15 + soft, 9.0 * u_scale, u_hole) + 170.0 * u_scale * h * u_hole * (1.0 - u_hole);
    sheet.a *= 1.0 - open * smoothstep(wide - soft, wide, depth);
    sheet.a *= 1.0 - u_fade;
    col = mix(col, vec4(min(sheet.rgb, 1.0) * sheet.a, sheet.a), spread);
  }
  gl_FragColor = vec4(min(col.rgb, vec3(col.a)), col.a);
}
