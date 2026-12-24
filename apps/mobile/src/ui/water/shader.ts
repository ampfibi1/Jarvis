// Made by scripts/sync_water.py from water.glsl; do not edit.
export const SHADER = `// Water: one body without a fixed shape, with threads and drops that leave it.
// Used by the bar on the PC (water_gl.py), the phone app and the browser (Water.tsx).
#ifdef GL_ES
precision highp float;
#endif
uniform vec2 u_size;      // picture, in units
uniform float u_down;     // 1 where rows are counted from the bottom (on screen)
uniform float u_unit;     // pixels per unit
uniform float u_time;     // how far the water has flowed
uniform vec4 u_body;      // middle x, y and half width, half height, in units
uniform vec3 u_lit;       // colour of thin water
uniform vec3 u_deep;      // colour of thick water
uniform float u_wild;     // 0 calm .. 1 splashing
uniform float u_dense;    // 0 clear .. 1 dark enough to read words on
uniform float u_ripple[12];  // how far the water has sloshed up, left to right
uniform vec4 u_drop[12];  // x, y, radius
uniform vec3 u_stem[12];  // where its thread of water comes from: x, y, radius (0: torn off)

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 345.45));
  p += dot(p, p + 34.345);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
// Joins two shapes the way water does: with a smooth neck.
float join(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return min(a, b) - h * h * k * 0.25;
}
float slosh(float a) {
  float at = clamp(a * 0.5 + 0.5, 0.0, 1.0) * 11.0, sum = 0.0;
  for (int i = 0; i < 12; i++) {
    float w = max(0.0, 1.0 - abs(at - float(i)));
    sum += u_ripple[i] * w * w * (3.0 - 2.0 * w);
  }
  return sum;
}

// 0 a drop, 1 a long stream.
float slim() { return clamp(u_body.z / u_body.w - 1.0, 0.0, 2.0) * 0.5; }

// Where the round end begins that x is in; x itself between the two ends.
float straight(float x) {
  float to = max(0.0, u_body.z - u_body.w);
  return clamp(x, -to, to);
}

// The middle of the stream at x, and how far the water reaches up and down from there
// (y grows downwards, 0 is the middle of the body).
vec3 stream(float x) {
  float W = u_body.z, H = u_body.w, t = u_time;
  float f = x * 0.022, own = 1.0 - 0.55 * u_dense;  // words need steady water
  float mid = -slosh(x / W) * H * (1.6 - 0.7 * u_dense) + H * 0.36 * slim() * own *
              (0.75 * sin(f * 1.7 - t * 1.2) + 0.25 * sin(f * 3.1 - t * 1.7 + 1.3));
  own *= smoothstep(-0.4, 2.2, (W - H - abs(x)) / H);  // the round ends keep their shape
  float up = 1.0 + own * (0.66 * noise(vec2(f * 1.7 - t * 0.7, t * 0.25)) - 0.33);
  float down = 1.0 + own * (0.66 * noise(vec2(f * 1.5 - t * 0.55 + 9.0, t * 0.22)) - 0.33);
  return vec3(mid, H * up, H * down);
}

// The upper and lower edge at x. Both ends are round, as on a capsule, and move as one.
vec2 edges(float x) {
  float from = straight(x), out_ = (x - from) / u_body.w;
  vec3 s = stream(from);
  float tip = sqrt(max(0.0, 1.0 - out_ * out_));
  return vec2(s.x - s.y * tip, s.x + s.z * tip);
}

// How far p is outside the water; negative inside.
float shape(vec2 p) {
  float from = straight(p.x), d;
  if (u_body.z < u_body.w * 1.3) {  // a drop: round, and never quite
    float turn = atan(p.y, p.x), t = u_time;
    float r = 1.0 + 0.045 * sin(2.0 * turn + t * 1.7) + 0.035 * sin(3.0 * turn - t * 2.3) +
              0.02 * sin(5.0 * turn + t * 3.1) - 0.5 * slosh(p.x / u_body.z) * sin(turn);
    d = (length(p / u_body.zw) - r) * u_body.w;
  } else if (from != p.x) {
    vec3 s = stream(from);
    float reach = p.y < s.x ? s.y : s.z;
    d = (length(vec2((p.x - from) / u_body.w, (p.y - s.x) / reach)) - 1.0) * min(reach, u_body.w);
  } else {
    vec2 e = edges(p.x);
    vec2 lean = (edges(p.x + 0.8) - e) / 0.8;
    d = max((e.x - p.y) / sqrt(1.0 + lean.x * lean.x), (p.y - e.y) / sqrt(1.0 + lean.y * lean.y));
  }
  for (int i = 0; i < 12; i++) {
    vec4 b = u_drop[i];
    if (b.z <= 0.0) continue;
    vec2 c = p + u_body.xy - b.xy;
    float r = length(c) - b.z;
    vec3 from = u_stem[i];
    if (from.z > 0.0) {
      vec2 thread = from.xy - b.xy;
      float at = clamp(dot(c, thread) / max(0.01, dot(thread, thread)), 0.0, 1.0);
      r = join(r, length(c - thread * at) - mix(b.z * 0.4, from.z, at * at), 1.4);
      d = join(d, r, 7.0);
    } else {
      d = join(d, r, 2.0);
    }
  }
  return d;
}

// Folds in a sheet of water. They run along the stream and meet where it gets thin.
float folds(float x, float side, float layer, float room) {
  float t = u_time, f = x * 0.02 - t * (0.55 - 0.2 * layer) + layer * 31.0;
  float twist = 2.2 * (noise(vec2(f * 1.1, t * 0.12)) - 0.5);
  float v = side * (1.0 - 0.25 * layer) + twist + 0.22 * sin(x * 0.05 - t * 1.4 + layer * 2.0);
  float broad = noise(vec2(f * 1.5, v * 1.5 + 3.0));
  float silk = noise(vec2(f * 1.8 + 7.0, v * 4.2 + broad * 1.8));
  float fine = noise(vec2(f * 2.6 + 21.0, v * 9.0 + broad * 3.0));
  float calm = 1.0 - 0.6 * u_dense;  // behind words mostly the wide folds stay
  return ((6.5 - 1.5 * u_dense) * broad + 2.6 * calm * silk) * smoothstep(1.0, 9.0, room) +
         0.7 * (1.0 - u_dense) * fine * smoothstep(8.0, 22.0, room);
}

float bulge(float d, float R) {
  float s = 1.0 - clamp(-d / R, 0.0, 1.0);
  return sqrt(1.0 - s * s) * R;
}

vec2 foldSlope(vec2 p, float layer, float e) {
  vec3 m = stream(p.x), n = stream(p.x + e);  // not narrower in the round ends
  vec2 a = vec2(m.x - m.y, m.x + m.z), b = vec2(n.x - n.y, n.x + n.z);
  if (u_body.z < u_body.w * 1.3) a = b = vec2(-1.0, 1.0) * u_body.w;  // a drop
  float room = a.y - a.x, side = (2.0 * p.y - a.x - a.y) / max(4.0, room);
  float here = folds(p.x, side, layer, room);
  float right = folds(p.x + e, (2.0 * p.y - b.x - b.y) / max(4.0, b.y - b.x), layer, room);
  float under = folds(p.x, side + 2.0 * e / max(4.0, room), layer, room);
  return vec2(here - right, here - under) / e;
}

void main() {
  vec2 p = vec2(gl_FragCoord.x, gl_FragCoord.y) / u_unit;
  p.y = mix(p.y, u_size.y - p.y, u_down);
  p -= u_body.xy;
  float d = shape(p);
  float cover = clamp(0.5 - d * u_unit, 0.0, 1.0);
  if (cover <= 0.0) {
    gl_FragColor = vec4(0.0);
    return;
  }
  const float e = 0.6;
  float R = min(u_body.w * 0.9, 15.0);
  float h = bulge(d, R);
  vec2 round_ = vec2(h - bulge(shape(p + vec2(e, 0.0)), R), h - bulge(shape(p + vec2(0.0, e)), R)) / e;
  float inside = smoothstep(0.5, R * 0.6, -d);

  // Light on its way to the eye bends at the back of the water, crosses it, and bends again
  // at the front. 'front' and 'back' are the slopes there, 'turn' is the sum.
  vec2 front = round_ * 0.75 + foldSlope(p, 0.0, e) * inside;
  vec2 across = p - front / (1.0 + length(front)) * h * 0.55;
  vec2 back = round_ * 0.45 + foldSlope(across, 1.0, e) * inside * 0.9;
  vec2 turn = front * 0.52 + back * 0.52;
  turn /= sqrt(1.0 + dot(turn, turn));
  float far = length(turn);

  // What it sees there: straight ahead whatever is behind the water, to the sides the dark
  // room, and in it the lamps: a long one low behind the water, a small one up on the left.
  vec3 col = mix(u_lit, vec3(1.0), 0.55);
  float alpha = 0.16;
  float tint = smoothstep(0.10, 0.42, far), dark = smoothstep(0.38, 0.80, far);
  col = mix(col, u_lit, tint);
  alpha = mix(alpha, 0.55, tint);
  col = mix(col, u_deep, dark);
  alpha = mix(alpha, 0.93, dark);
  col = mix(col, u_deep * 0.3, smoothstep(0.80, 0.97, far) * 0.8);
  float low = smoothstep(0.24, 0.40, turn.y) * (1.0 - smoothstep(0.62, 0.80, turn.y)) *
              (1.0 - smoothstep(0.35, 0.75, abs(turn.x)));
  float high = smoothstep(0.16, 0.06, length((turn - vec2(-0.30, -0.42)) * vec2(1.0, 1.5)));
  float lamp = clamp(low * 0.92 + high, 0.0, 1.0);
  col = mix(col, vec3(0.97, 0.99, 1.0), lamp);
  alpha = mix(alpha, 0.88, lamp);

  // Behind words the water is deep: less light comes through, but it still moves.
  float quiet = u_dense * smoothstep(2.0, 9.0, -d);
  vec3 dim = u_deep * (0.92 + 0.30 * tint - 0.40 * dark) + u_lit * (0.03 + 0.14 * tint + 0.16 * lamp);
  col = mix(col, dim, quiet * 0.9);
  alpha = mix(alpha, 0.92, quiet);

  // The surface itself mirrors the lamps in front.
  vec3 n = normalize(vec3(front, 1.0));
  float glint = pow(max(0.0, dot(n, normalize(vec3(-0.36, -0.58, 0.73)))), 140.0) +
                0.8 * pow(max(0.0, dot(n, normalize(vec3(0.34, -0.36, 0.87)))), 400.0);
  glint = clamp(glint, 0.0, 1.0) * (1.0 - 0.5 * quiet);
  col = mix(col, vec3(1.0), glint);
  alpha = max(alpha, glint) * cover;
  gl_FragColor = vec4(col * alpha, alpha);
}
`;
