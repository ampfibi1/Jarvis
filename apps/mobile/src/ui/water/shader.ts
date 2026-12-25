// Made by scripts/sync_water.py from water.glsl; do not edit.
export const SHADER = `// A ball of water. The PC (island_art.py), the phone app and the browser (Water.tsx) and the
// website draw the same one. After a change run scripts/sync_water.py.
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform vec2 u_middle;    // of the ball, in units
uniform float u_radius;
uniform float u_clock;    // seconds
uniform float u_time;     // how far the water inside has flowed, from right to left
uniform float u_voice;    // 0 .. 1: somebody speaks (or touches it) and it vibrates
uniform float u_busy;     // 0 .. 1: JARVIS works and slow waves run around it
uniform float u_dense;    // 0 .. 1: dark enough in the middle for a sign
uniform float u_asks;     // 0 .. 1: amber light from the edge
uniform vec3 u_lit, u_deep;  // colours of thin and thick water

float hash(vec2 p) { p = fract(p * vec2(123.34, 345.45)); p += dot(p, p + 34.345); return fract(p.x * p.y); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
// How far the surface is from the middle: never quite round. A voice makes small waves on it.
float surface(vec2 b) {
  float a = atan(b.y, b.x), t = u_clock;
  float hum = sin(6.0 * a + 0.4) * sin(t * 31.0) + 0.8 * sin(9.0 * a + 1.3) * sin(t * 39.0);
  float slow = sin(2.0 * a + t * 2.1) + 0.7 * sin(3.0 * a - t * 3.3);
  return 1.0 + (0.012 + 0.022 * u_busy) * slow + 0.026 * u_voice * hum;
}
void main() {
  vec2 p = gl_FragCoord.xy / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  p -= u_middle;
  float edge = u_radius * surface(p), far = length(p);
  vec2 q = p / edge;
  float l = min(1.0, length(q)), t = u_clock, s = u_time, z = sqrt(max(0.0, 1.0 - l * l));
  // What is seen through it trembles with the vibration.
  q += 0.030 * u_voice * z * vec2(sin(q.y * 11.0 + t * 31.0), sin(q.x * 11.0 - t * 27.0));
  vec2 n = q / max(l, 0.001);
  // Swirls inside, bent by the round surface
  vec2 in_ = q * (1.0 + 0.9 * (1.0 - z)) * 1.5;
  float swirl = noise(in_ * 1.3 + vec2(s * 0.55, noise(in_ * 1.7 + s * 0.4) * 2.2));
  float silk = noise(vec2(in_.x * 1.6 + s * 0.8, in_.y * 5.0 + swirl * 5.0));
  vec3 col = mix(u_deep * 0.80, mix(u_deep, u_lit, 0.55), smoothstep(-0.75, 0.95, q.y + 0.25 * q.x));
  col += u_lit * (smoothstep(0.52, 0.86, silk) * 0.34 + smoothstep(0.55, 0.9, swirl) * 0.16) * (0.35 + 0.65 * z);
  col = mix(col, u_deep * 0.30, smoothstep(0.62, 0.97, l) * (0.80 - 0.55 * smoothstep(-0.1, 0.9, n.y)));
  float low = smoothstep(0.58, 0.82, l) * (1.0 - smoothstep(0.90, 0.985, l)) * smoothstep(0.35, 1.0, dot(n, normalize(vec2(0.35, 1.0))));
  col = mix(col, mix(u_lit, vec3(1.0), 0.75), low * 0.85);
  col = mix(col, mix(u_lit, vec3(1.0), 0.35), smoothstep(0.90, 0.985, l) * (0.30 + 0.45 * smoothstep(0.2, 1.0, dot(n, normalize(vec2(-0.5, -1.0))))));
  // Two windows mirrored on the surface
  col += smoothstep(0.24, 0.08, length((q - vec2(-0.36, -0.52)) * vec2(1.0, 1.7) + 0.05 * sin(t * 2.0 + q.yx * 6.0))) * 0.85;
  col += smoothstep(0.075, 0.02, length(q - vec2(-0.62, -0.18))) * 0.7;
  // Dark and steady behind a sign, so that it can be read
  col = mix(col, u_deep * 0.62, u_dense * smoothstep(0.85, 0.35, l));
  col = mix(col, vec3(1.0, 0.72, 0.25), u_asks * 0.85 * smoothstep(0.66, 0.98, l));
  float alpha = mix(0.90, 0.98, l) * clamp((edge - far) * u_unit + 0.5, 0.0, 1.0);
  gl_FragColor = vec4(min(col, 1.0) * alpha, alpha);
}
`;
