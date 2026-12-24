const STEPS = 48; // points per period; enough for a smooth edge at phone size

/** Like a sine from -1 to 1, with a narrow top and a wide bottom. */
function swell(turn: number): number {
  return ((Math.exp(Math.sin(turn) - 1) - Math.exp(-2)) / (1 - Math.exp(-2))) * 2 - 1;
}

/** The edge of the water over two periods: x, y pairs. */
function edge(period: number, amplitude: number, phase: number): [string, number][] {
  const points: [string, number][] = [];
  for (let i = 0; i <= STEPS * 2; i++) {
    const t = (i / STEPS) * 2 * Math.PI;
    // Real swells have sharp crests and flat troughs; a smaller one rides on the first.
    const y = amplitude * (1 - 0.7 * swell(t + phase) - 0.3 * swell(2 * t - phase * 1.7));
    points.push([((i / STEPS) * period).toFixed(1), y]);
  }
  return points;
}

/** One swell that repeats after `period`, so sliding it by one period looks endless. */
export function wavePath(period: number, height: number, amplitude: number, phase: number): string {
  const points = edge(period, amplitude, phase).map(([x, y]) => `${x} ${y.toFixed(1)}`);
  return `M${points.join('L')}L${period * 2} ${height}L0 ${height}Z`;
}

/** The parts of the same edge that lean towards the light (top left), to draw brighter. */
export function litPath(period: number, amplitude: number, phase: number): string {
  const points = edge(period, amplitude, phase);
  const steepest = Math.max(...points.slice(1).map(([, y], i) => points[i]![1] - y));
  let d = '';
  let drawing = false;
  points.slice(1).forEach(([x, y], i) => {
    const [fromX, fromY] = points[i]!;
    const lit = fromY - y > steepest * 0.25; // y grows downwards: this part rises
    if (lit) d += `${drawing ? '' : `M${fromX} ${fromY.toFixed(1)}`}L${x} ${y.toFixed(1)}`;
    drawing = lit;
  });
  return d;
}

/** From colour `a` towards colour `b` (both "#rrggbb"). */
export function mix(a: string, b: string, by: number): string {
  const part = (hex: string, i: number) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
  const one = (i: number) => Math.round(part(a, i) + (part(b, i) - part(a, i)) * by);
  return `#${[0, 1, 2].map((i) => one(i).toString(16).padStart(2, '0')).join('')}`;
}

/** Microphone level in dBFS to 0..1: a quiet room is still, normal speech is full. */
export function loudness(db: number | undefined): number {
  if (db === undefined || !Number.isFinite(db)) return 0;
  return Math.min(1, Math.max(0, (db + 52) / 36));
}
