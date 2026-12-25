// Made by scripts/sync_water.py from water.glsl; do not edit.
export const SHADER = `// A ball of water. The PC (island_art.py), the phone app and the browser (Water.tsx) and the
// website draw the same one. After a change run scripts/sync_water.py.
//
// It is a real body: waves run round it in three dimensions and push its edge in and out, thin
// water lets the background through, and its far side shines through its near side. It has no
// mirror, no lens and no bright rim, so that it never looks like glass.
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform vec2 u_middle;    // of the ball, in units
uniform float u_radius;
uniform float u_clock;    // seconds
uniform float u_time;     // how far the water has flowed, from right to left
uniform float u_voice;    // 0 .. 1: somebody speaks and it vibrates
uniform float u_busy;     // 0 .. 1: JARVIS works and the waves are higher
uniform float u_dense;    // 0 .. 1: dark enough in the middle for a sign
uniform float u_asks;     // 0 .. 1: amber light from the edge
uniform vec3 u_touch;     // where the mouse stirs it (ball units) and how much, 0 .. 1
uniform vec2 u_pull;      // it moves this way and leaves a tail, 0 .. 1 long
uniform vec3 u_lit, u_deep;  // colours of thin and thick water

mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Height of the water at a point in space: long waves, and ripples that ride on them.
float wave(vec3 p) {
  float t = u_clock;
  vec3 k = p * vec3(3.3, 5.7, 3.3);
  k += 0.60 * sin(k.yzx * 0.9 + vec3(0.0, 1.7, 3.1) + t * vec3(0.60, 0.43, 0.66));
  k += 0.42 * sin(k.zxy * 1.7 + vec3(2.3, 0.4, 4.4) - t * vec3(0.75, 0.55, 0.85));
  float a = sin(k.y + 0.8 * sin(k.x)), b = sin(k.x * 1.2 - k.z), c = sin(k.z * 1.1 + k.y * 0.7);
  float h = 0.55 * a + 0.30 * b * c;
  k += 0.35 * sin(k.yzx * 2.3 - t * vec3(1.1, 0.9, 1.2)) + 0.8 * h;
  return h + 0.28 * sin(k.y * 2.7 + 1.2 * sin(k.x * 1.9)) * (0.6 + 0.4 * b);
}
// The same on the ball: the current carries the waves round it, the mouse makes rings.
float sea(vec3 p) {
  float r = length(p.xy - u_touch.xy);
  float rings = u_touch.z * sin(r * 13.0 - u_clock * 12.0) * exp(-1.6 * r) * smoothstep(-0.2, 0.3, p.z);
  p.xz = turn(u_time * 0.5) * p.xz;
  p.xy = turn(0.35) * p.xy;
  return wave(p) + 0.9 * rings;
}
// Its outline, 1 on average: never still and never quite round.
float outline(vec2 d) {
  float t = u_clock, s = u_time * 0.5, a = atan(d.y, d.x);
  float slow = 0.45 * sin(d.x * 2.6 + d.y * 1.3 + s + t * 0.9) + 0.35 * sin(d.y * 3.7 - d.x * 1.9 - t * 1.15) + 0.20 * sin(d.x * 6.1 + d.y * 4.3 + t * 1.7 + s);
  float hum = sin(6.0 * a + 0.4) * sin(t * 31.0) + 0.8 * sin(9.0 * a + 1.3) * sin(t * 39.0);
  float near = length(u_touch.xy) > 0.05 ? max(dot(d, normalize(u_touch.xy)), 0.0) : 0.0;
  float far = length(u_pull), tail = far > 0.001 ? far * pow(max(dot(d, -u_pull / far), 0.0), 5.0) : 0.0, nose = max(dot(d, u_pull), 0.0);
  return 0.95 + (0.060 + 0.035 * u_busy) * (slow + 0.45 * sea(vec3(d, 0.0))) + 0.026 * u_voice * hum
    + u_touch.z * 0.09 * near * near * near * (0.6 + 0.4 * sin(t * 9.0)) + 0.50 * tail - 0.06 * nose;
}
// Colour and opacity. n: the way the surface looks, h: its height, back: the far side's
// height, z: how thick the water is here (0 .. 1), out: the way the whole body looks.
vec4 look(vec3 n, vec3 out_, float h, float back, float z) {
  vec3 sun = normalize(vec3(-0.5, -0.8, 0.5));
  float day = dot(n, sun), full = 1.0 - exp(-1.5 * z * (1.0 + 0.35 * h));
  vec3 col = mix(mix(u_deep, u_lit, 0.78), u_deep * 0.92, full * (0.92 - 0.35 * smoothstep(-0.4, 0.7, h)));
  // Daylight that went through the water comes out below, soft
  float through = smoothstep(0.1, 1.0, -dot(out_, sun)) * (0.5 + 0.5 * z);
  col = mix(col, mix(u_deep, u_lit, 0.85), 0.55 * through + 0.22 * smoothstep(0.0, 0.7, back) * z);
  col *= 0.70 + 0.55 * max(day, -0.45);
  float crest = smoothstep(0.15, 0.85, h + 0.25 * day);
  col = mix(col, u_lit * 1.06, crest * 0.65);
  float gleam = pow(max(dot(n, normalize(sun + vec3(0, 0, 1))), 0.0), 18.0) * smoothstep(-0.1, 0.6, h);
  col += mix(u_lit, vec3(1.0), 0.45) * gleam * 0.34;
  return vec4(col, min(1.0, mix(0.34, 0.88, full) + 0.22 * crest + 0.14 * gleam));
}
// The ball at q (its radius is 1). grain: pixels in its radius.
vec4 ball(vec2 q, float grain) {
  float far = length(q);
  vec2 d = q / max(far, 0.001);
  float edge = outline(d), deep = edge - far, e = 0.04;
  float l = min(far / edge, 1.0), z = sqrt(1.0 - l * l);
  vec3 p = vec3(d * l, z);
  float h = sea(p);
  vec3 up = vec3(sea(p + vec3(e, 0, 0)) - h, sea(p + vec3(0, e, 0)) - h, sea(p + vec3(0, 0, e)) - h) / e;
  vec3 n = normalize(p - 0.16 * (up - p * dot(up, p)));
  vec4 col = look(n, p, h, sea(vec3(p.xy, -z)), z);
  col.rgb = mix(col.rgb, u_deep * 0.5, u_dense * (1.0 - smoothstep(0.35, 0.85, l)));
  col.a = mix(col.a, 0.96, u_dense * (1.0 - smoothstep(0.45, 0.95, l)));
  // Amber water at the edge, with the same waves in it
  float amber = u_asks * smoothstep(0.30, 0.90, l), light = 0.38 + 0.75 * dot(col.rgb, vec3(0.3, 0.4, 0.3));
  col = mix(col, vec4(vec3(1.0, 0.68, 0.20) * light, max(col.a, 0.85)), amber);
  col.a *= smoothstep(0.0, 1.0, deep * grain / 2.2 + 0.2);
  // Drops that leave it while it is stirred, and fall back
  float wild = clamp(max(u_touch.z, length(u_pull)) + 0.6 * u_busy, 0.0, 1.0);
  if (wild > 0.02 && far > 0.8) for (int i = 0; i < 4; i++) {
    float f = float(i), a = 1.9 * f + 0.7 * sin(u_clock * 0.9 + f) - u_clock * 0.35;
    float life = sin(u_clock * (1.7 + 0.3 * f) + 2.4 * f);
    vec2 c = q - (0.98 + 0.09 * life) * vec2(cos(a), sin(a));
    float r = (0.035 + 0.015 * sin(5.0 * f)) * wild, in_ = 1.0 - length(c) / r;
    float shows = smoothstep(0.0, 1.0, in_ * r * grain / 1.5 + 0.3) * 0.85;
    vec3 drop = mix(u_deep, u_lit, 0.55 - 0.45 * c.y / r);
    col = mix(col, vec4(drop, max(col.a, shows)), shows * step(deep, 0.0));
  }
  return col;
}
void main() {
  vec2 p = gl_FragCoord.xy / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  vec4 col = ball((p - u_middle) / u_radius, u_radius * u_unit);
  gl_FragColor = vec4(min(col.rgb, 1.0) * col.a, col.a);
}
`;
